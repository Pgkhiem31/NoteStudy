"""Exponential backoff retry helper for transient Gemini, Supabase, and Cohere failures."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

import httpx

from config.errors import ExternalServiceError

T = TypeVar("T")

_TRANSIENT_HTTP_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})


class TransientHTTPStatusError(Exception):
    """Internal marker for retryable HTTP status responses."""

    def __init__(self, status_code: int, *, retry_after_seconds: float | None = None) -> None:
        super().__init__(f"Transient HTTP {status_code}")
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


def is_transient_error(exc: Exception) -> bool:
    """Return True when an upstream exception is safe to retry with backoff."""
    if isinstance(
        exc,
        (
            TransientHTTPStatusError,
            httpx.TransportError,
        ),
    ):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in _TRANSIENT_HTTP_STATUSES
    return False


async def with_retries(
    operation: Callable[[], Awaitable[T]],
    *,
    service_label_vi: str,
    service_name_en: str,
    max_retries: int,
    base_delay_seconds: float,
    max_delay_seconds: float,
    logger: logging.Logger | None = None,
    rate_limit_retries: int | None = None,
) -> T:
    """Execute an async upstream operation with exponential backoff and clear Vietnamese errors.

    rate_limit_retries, when given, is the retry budget for HTTP 429 instead of max_retries: background work can
    wait out a per-minute limit that a person waiting for an answer should not.
    """
    attempt = 0
    while True:
        try:
            return await operation()
        except ExternalServiceError:
            raise
        except Exception as exc:
            if isinstance(exc, httpx.HTTPStatusError):
                upstream_status = exc.response.status_code
            elif isinstance(exc, TransientHTTPStatusError):
                upstream_status = exc.status_code
            else:
                upstream_status = None
            if not is_transient_error(exc):
                if logger is not None:
                    logger.error(
                        "upstream_non_retryable service=%s error_type=%s",
                        service_name_en,
                        type(exc).__name__,
                    )
                raise ExternalServiceError(
                    f"Lỗi kết nối tới {service_label_vi}. Vui lòng kiểm tra cấu hình và thử lại.",
                    log_message=f"{service_name_en} failed with {type(exc).__name__}",
                    status_code=502,
                ) from exc

            budget = rate_limit_retries if upstream_status == 429 and rate_limit_retries is not None else max_retries
            if attempt >= budget:
                is_timeout = isinstance(exc, httpx.TimeoutException)
                if logger is not None:
                    logger.error(
                        "upstream_exhausted service=%s attempts=%d error_type=%s http_status=%s",
                        service_name_en,
                        attempt + 1,
                        type(exc).__name__,
                        upstream_status,
                    )
                if is_timeout:
                    raise ExternalServiceError(
                        f"Yêu cầu tới {service_label_vi} quá thời gian chờ. Vui lòng thử lại sau.",
                        log_message=f"{service_name_en} timed out after {attempt + 1} attempts",
                        status_code=504,
                    ) from exc
                if upstream_status == 429:
                    raise ExternalServiceError(
                        f"{service_label_vi} đang giới hạn yêu cầu (HTTP 429). Vui lòng thử lại sau.",
                        log_message=f"{service_name_en} rate limited after {attempt + 1} attempts",
                        status_code=503,
                    ) from exc
                raise ExternalServiceError(
                    f"{service_label_vi} đang tạm thời gián đoạn sau nhiều lần thử lại. Vui lòng thử lại sau.",
                    log_message=f"{service_name_en} failed after {attempt + 1} attempts ({type(exc).__name__})",
                    status_code=503,
                ) from exc

            delay = min(max_delay_seconds, base_delay_seconds * (2**attempt))
            if isinstance(exc, TransientHTTPStatusError) and exc.retry_after_seconds is not None:
                delay = max(delay, exc.retry_after_seconds)
            jitter = delay * random.uniform(0.0, 0.25)
            sleep_for = delay + jitter
            if logger is not None:
                logger.warning(
                    "upstream_retry service=%s attempt=%d delay_s=%.2f error_type=%s",
                    service_name_en,
                    attempt + 1,
                    sleep_for,
                    type(exc).__name__,
                )
            await asyncio.sleep(sleep_for)
            attempt += 1

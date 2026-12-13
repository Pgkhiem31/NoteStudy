"""Gemini REST clients for structured generation and text embeddings."""

from __future__ import annotations

import asyncio
import math
import re
import time
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from config.errors import ConfigurationError, ExternalServiceError
from config.logging import get_logger
from config.settings import Settings
from retrieval.models import OverviewBudget
from retrieval.retry import TransientHTTPStatusError, with_retries
from retrieval.structured_json import repair_latex_escapes

T = TypeVar("T", bound=BaseModel)


def _rate_limit_details(response: httpx.Response) -> tuple[float | None, bool]:
    """Read Gemini's retry timing and distinguish daily limits without logging payloads."""
    delays: list[str] = [response.headers.get("Retry-After", "")]
    daily_limited = False
    try:
        data = response.json()
    except ValueError:
        data = {}
    error = data.get("error") if isinstance(data, dict) else None
    details = error.get("details") if isinstance(error, dict) else None
    for detail in details if isinstance(details, list) else []:
        if not isinstance(detail, dict):
            continue
        kind = detail.get("@type")
        if kind == "type.googleapis.com/google.rpc.RetryInfo":
            delays.append(str(detail.get("retryDelay", "")).removesuffix("s"))
        elif kind == "type.googleapis.com/google.rpc.QuotaFailure":
            violations = detail.get("violations")
            daily_limited = daily_limited or any(
                "perday" in str(violation.get("quotaId", "")).casefold()
                for violation in (violations if isinstance(violations, list) else [])
                if isinstance(violation, dict)
            )
    seconds = []
    for value in delays:
        try:
            delay = float(value)
        except ValueError:
            continue
        if 0 < delay <= 120:
            seconds.append(delay)
    return max(seconds, default=None), daily_limited


_COOLDOWN_SECONDS = 20.0  # a per-minute 429 without Retry-After or RetryInfo
# Indexing runs in the background: it waits out per-minute limits (about 8 minutes at most) instead of failing the file.
_INDEXING_RATE_LIMIT_RETRIES = 8


class _GeminiClient:
    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._client = http_client
        self._owns_client = http_client is None
        self._logger = get_logger("notestudy.gemini", level=settings.log_level)
        # After a per-minute 429 every request of this client waits, so parallel batches do not all retry at once.
        self._cooldown_until = 0.0

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _post(
        self, *, model: str, method: str, payload: dict[str, Any], rate_limit_retries: int | None = None
    ) -> dict[str, Any]:
        settings = self._settings
        api_key = (settings.gemini_api_key or "").strip()
        if not api_key:
            raise ConfigurationError("Thiếu GEMINI_API_KEY trong cấu hình NoteStudy.")
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=settings.http_timeout_seconds)
        client = self._client
        url = f"{settings.gemini_base_url}/models/{model}:{method}"

        async def call() -> dict[str, Any]:
            wait = self._cooldown_until - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            response = await client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
            if response.status_code == 429:
                delay, daily_limited = _rate_limit_details(response)
                if daily_limited:
                    raise ExternalServiceError(
                        "Gemini đã hết hạn mức hằng ngày. Hãy thử lại sau khi hạn mức được làm mới.",
                        log_message="Gemini daily quota exhausted",
                        status_code=503,
                    )
                self._cooldown_until = max(self._cooldown_until, time.monotonic() + (delay or _COOLDOWN_SECONDS))
                raise TransientHTTPStatusError(429, retry_after_seconds=delay)
            if response.status_code in {401, 403}:
                raise ExternalServiceError(
                    "Gemini từ chối quyền truy cập. Hãy kiểm tra GEMINI_API_KEY và quyền của dự án.",
                    log_message="Gemini authorization failed",
                )
            if response.status_code == 404:
                setting = "GEMINI_CHAT_MODEL" if method == "generateContent" else "GEMINI_EMBEDDING_MODEL"
                raise ExternalServiceError(
                    f"Gemini không tìm thấy mô hình '{model}' cho yêu cầu này. Hãy kiểm tra {setting}.",
                    log_message=f"Gemini model unavailable for {method} (HTTP 404)",
                )
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ExternalServiceError("Gemini trả về dữ liệu không hợp lệ.")
            return data

        return await with_retries(
            call,
            service_label_vi="Gemini",
            service_name_en=f"gemini_{method}",
            max_retries=settings.max_retries,
            base_delay_seconds=settings.retry_base_delay_seconds,
            max_delay_seconds=settings.retry_max_delay_seconds,
            logger=self._logger,
            rate_limit_retries=rate_limit_retries,
        )


class GeminiChatClient(_GeminiClient):
    """Generate direct responses or JSON validated against a Pydantic schema."""

    # A long context reads a three-file note (~230 excerpts) whole; calls stay well under the HTTP timeout,
    # and four at a time keep the wait near three calls.
    overview_budget = OverviewBudget(batches=12, chunks=28, chars=26_000, parallel=4)

    async def complete_structured(
        self, *, system_prompt: str, user_prompt: str, schema: type[T], think: bool | None = None
    ) -> T:
        text = await self._generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            generation_config={
                "responseMimeType": "application/json",
                "responseJsonSchema": schema.model_json_schema(),
                "temperature": 0,  # same evidence, same claims: keeps runs comparable, like Ollama
            },
            think=think,
        )
        try:
            return schema.model_validate_json(repair_latex_escapes(text))
        except ValidationError as exc:
            raise ExternalServiceError(
                "Phản hồi Gemini không khớp định dạng yêu cầu.",
                log_message="Invalid Gemini structured response",
            ) from exc

    async def complete_text(self, *, system_prompt: str, user_prompt: str, think: bool | None = None) -> str:
        return await self._generate(system_prompt=system_prompt, user_prompt=user_prompt, think=think)

    async def _generate(
        self, *, system_prompt: str, user_prompt: str, generation_config: dict | None = None, think: bool | None = None
    ) -> str:
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        }
        if think is not None and (thinking := thinking_config(self._settings.gemini_chat_model, think)):
            generation_config = {**(generation_config or {}), "thinkingConfig": thinking}
        if generation_config:
            payload["generationConfig"] = generation_config
        response = await self._post(
            model=self._settings.gemini_chat_model, method="generateContent", payload=payload
        )
        feedback = response.get("promptFeedback") or {}
        candidates = response.get("candidates") or []
        if isinstance(feedback, dict) and feedback.get("blockReason"):
            raise ExternalServiceError("Gemini đã từ chối yêu cầu này.")
        if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
            raise ExternalServiceError("Gemini không trả về câu trả lời.")

        candidate = candidates[0]
        if candidate.get("finishReason") not in (None, "STOP"):
            raise ExternalServiceError("Gemini chưa hoàn tất câu trả lời.")
        content = candidate.get("content") or {}
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list):
            raise ExternalServiceError("Gemini không trả về nội dung câu trả lời.")
        text = "".join(
            part["text"]
            for part in parts
            if isinstance(part, dict)
            and isinstance(part.get("text"), str)
            and part.get("thought") is not True
        ).strip()
        if not text:
            raise ExternalServiceError("Gemini không trả về nội dung câu trả lời.")
        return text


def thinking_config(model: str, think: bool) -> dict[str, Any] | None:
    """Gemini 2.5 takes a token budget, Gemini 3 and later a level; Pro models cannot stop thinking, so "off" is
    their lowest setting. Older models cannot think and get nothing."""
    if model.startswith("gemini-2.5"):
        return {"thinkingBudget": -1 if think else (128 if "pro" in model else 0)}
    if re.match(r"gemini-([3-9]|\d\d)", model):
        return {"thinkingLevel": "high" if think else ("low" if "pro" in model else "minimal")}
    return None


class GeminiEmbeddingClient(_GeminiClient):
    """Embed documents and retrieval queries in the configured model's space."""

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return await self._embed(texts, is_query=False, rate_limit_retries=_INDEXING_RATE_LIMIT_RETRIES)

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        if not texts or not all(text.strip() for text in texts):
            raise ExternalServiceError("Không thể tạo vector cho truy vấn rỗng.")
        return await self._embed(texts, is_query=True)

    def _embedding_request(self, text: str, *, is_query: bool) -> dict[str, Any]:
        model = self._settings.gemini_embedding_model
        request: dict[str, Any] = {
            "model": f"models/{model}",
            "outputDimensionality": self._settings.embedding_dimensions,
        }
        if model == "gemini-embedding-2":
            prefix = "task: search result | query: " if is_query else "title: none | text: "
            text = prefix + text
        else:
            request["taskType"] = "RETRIEVAL_QUERY" if is_query else "RETRIEVAL_DOCUMENT"
        request["content"] = {"parts": [{"text": text}]}
        return request

    async def _embed(self, texts: list[str], *, is_query: bool,
                     rate_limit_retries: int | None = None) -> list[list[float]]:
        model = self._settings.gemini_embedding_model
        requests = [self._embedding_request(text, is_query=is_query) for text in texts]
        result = await self._post(
            model=model, method="batchEmbedContents", payload={"requests": requests},
            rate_limit_retries=rate_limit_retries,
        )
        vectors = result.get("embeddings")
        if not isinstance(vectors, list) or len(vectors) != len(texts):
            raise ExternalServiceError("Gemini trả về số lượng vector không khớp yêu cầu.")
        return [self._read_vector(vector) for vector in vectors]

    def _read_vector(self, vector: object) -> list[float]:
        values = vector.get("values") if isinstance(vector, dict) else None
        if (
            not isinstance(values, list)
            or len(values) != self._settings.embedding_dimensions
            or any(type(value) not in (int, float) or not math.isfinite(value) for value in values)
            or not any(values)
        ):
            raise ExternalServiceError("Gemini trả về vector không hợp lệ.")
        return [float(value) for value in values]


"""Structured English-only logging for pipeline stages without queries, snippets, or secrets."""

from __future__ import annotations

import json
import logging
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

_FORBIDDEN_FIELDS = frozenset(
    {
        "query",
        "question",
        "standalone_question",
        "history",
        "text",
        "content",
        "snippet",
        "answer",
        "api_key",
        "token",
        "secret",
        "authorization",
        "supabase_secret_key",
        "supabase_service_role_key",
        "gemini_api_key",
        "cohere_api_key",
    }
)

# Set per question by GraphService.run so every log line of one answer can be found together.
request_id: ContextVar[str | None] = ContextVar("request_id", default=None)


class _JsonStageFormatter(logging.Formatter):
    """Formats structured stage records as single-line JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if request_id.get():
            payload["request_id"] = request_id.get()
        stage_data = getattr(record, "stage_data", None)
        if isinstance(stage_data, dict):
            for key, value in stage_data.items():
                if key.lower() not in _FORBIDDEN_FIELDS:
                    payload[key] = value
        return json.dumps(payload, ensure_ascii=True, default=str)


def get_logger(name: str = "notestudy", level: str = "INFO") -> logging.Logger:
    """Return a configured structured logger."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(_JsonStageFormatter())
        logger.addHandler(handler)
        logger.propagate = False
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    return logger


def log_stage_event(
    logger: logging.Logger,
    stage: str,
    *,
    route: str | None = None,
    counts: dict[str, int] | None = None,
    rerank_scores: list[float] | None = None,
    duration_ms: float | None = None,
    status: str = "ok",
    extra: dict[str, Any] | None = None,
) -> None:
    """Emit a structured English stage log excluding user text and credentials."""
    stage_data: dict[str, Any] = {
        "stage": stage,
        "status": status,
    }
    if route is not None:
        stage_data["route"] = route
    if counts is not None:
        stage_data["counts"] = counts
    if rerank_scores is not None:
        stage_data["rerank_scores"] = [round(float(score), 4) for score in rerank_scores]
    if duration_ms is not None:
        stage_data["duration_ms"] = round(float(duration_ms), 2)
    if extra:
        for key, value in extra.items():
            if key.lower() not in _FORBIDDEN_FIELDS:
                stage_data[key] = value

    logger.info(f"stage={stage} status={status}", extra={"stage_data": stage_data})

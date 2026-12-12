"""Ollama REST client for structured and plain-text chat."""

from __future__ import annotations

import asyncio
from time import monotonic
from typing import Any

import httpx
from pydantic import ValidationError

from config.errors import ExternalServiceError
from config.settings import Settings
from retrieval.context import hints
from retrieval.interfaces import TModel
from retrieval.structured_json import repair_latex_escapes


class OllamaChatClient:
    """Run chat completions through Ollama's native API."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._http = http_client
        self._lock = asyncio.Lock()
        self._expires = 0.0
        self._window = settings.ollama_num_ctx
        self._thinking = settings.ollama_chat_model.startswith("qwen3")

    async def _detect(self) -> None:
        if not self._settings.detect_ollama or monotonic() < self._expires:
            return
        async with self._lock:
            if monotonic() < self._expires:
                return
            url = self._settings.ollama_base_url + "/api/show"
            model = self._settings.ollama_chat_model
            try:
                async def show(client):
                    response = await client.post(url, json={"model": model}, timeout=2)
                    response.raise_for_status()
                    return response.json()

                if self._http is None:
                    async with httpx.AsyncClient(trust_env=False) as client:
                        data = await show(client)
                else:
                    data = await show(self._http)
                info = data.get("model_info") or {}
                lengths = [n for key, n in info.items() if key.endswith(".context_length")
                           and isinstance(n, int) and n >= 512]
                self._window = min([self._settings.ollama_num_ctx, *lengths])
                if isinstance(data.get("capabilities"), list):
                    self._thinking = "thinking" in data["capabilities"]
                self._expires = monotonic() + 600
            except (httpx.HTTPError, ValueError, AttributeError, TypeError):
                self._expires = monotonic() + 60  # keep the last known capabilities when /api/show is unavailable

    async def context_window(self) -> int | None:
        if not self._settings.dynamic_context:
            return None
        await self._detect()
        return self._window

    async def complete_structured(
        self, *, system_prompt: str, user_prompt: str, schema: type[TModel]
    ) -> TModel:
        content = await self._chat(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            format_schema=schema.model_json_schema(),
        )
        try:
            return schema.model_validate_json(repair_latex_escapes(content))
        except ValidationError as exc:
            raise ExternalServiceError(
                "Phản hồi từ Ollama không đúng định dạng yêu cầu.",
                log_message=f"Ollama response failed {schema.__name__} validation",
            ) from exc

    async def complete_text(self, *, system_prompt: str, user_prompt: str) -> str:
        return await self._chat(system_prompt=system_prompt, user_prompt=user_prompt)

    async def _chat(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        format_schema: dict[str, Any] | None = None,
    ) -> str:
        model = self._settings.ollama_chat_model
        await self._detect()
        if self._settings.model_prompt_hints and "<untrusted_pdf_context>" in user_prompt:
            system_prompt = hints(model, system_prompt)
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": {"num_ctx": self._window},
        }
        if self._thinking:
            payload["think"] = False
        if format_schema is not None:
            payload["format"] = format_schema
            payload["options"]["temperature"] = 0
            # Bounds a run-away repetition loop; the longest real answer is under 2,000 tokens.
            payload["options"]["num_predict"] = min(3072, self._window // 2)

        try:
            if self._http is None:
                async with httpx.AsyncClient(
                    timeout=self._settings.ollama_timeout_seconds, trust_env=False
                ) as client:
                    response = await self._post(client, payload)
            else:
                response = await self._post(self._http, payload)
        except httpx.TimeoutException as exc:
            raise ExternalServiceError(
                "Ollama phản hồi quá chậm. Vui lòng thử lại.",
                log_message="Ollama chat timed out",
                status_code=504,
            ) from exc
        except httpx.RequestError as exc:
            raise ExternalServiceError(
                "Không thể kết nối với Ollama. Hãy kiểm tra Ollama đang chạy và thử lại.",
                log_message=f"Ollama chat request failed with {type(exc).__name__}",
                status_code=503,
            ) from exc

        if response.status_code == 404:
            raise ExternalServiceError(
                f"Không tìm thấy mô hình Ollama «{model}». Hãy tải mô hình và kiểm tra địa chỉ Ollama.",
                log_message="Ollama chat returned HTTP 404",
                status_code=503,
            )
        if not response.is_success:
            raise ExternalServiceError(
                "Ollama không thể xử lý yêu cầu hỏi đáp. Hãy kiểm tra cấu hình mô hình và thử lại.",
                log_message=f"Ollama chat returned HTTP {response.status_code}",
            )

        try:
            body = response.json()
            message = body.get("message") if isinstance(body, dict) else None
            content = message.get("content") if isinstance(message, dict) else None
            if model.startswith("qwen3") and isinstance(content, str):
                # Qwen3 can emit a closing thinking tag inside content even with thinking disabled.
                _, marker, final = content.partition("</think>")
                if marker:
                    content = final
                elif content.lstrip().startswith("<think>"):
                    content = ""
            if (
                not isinstance(content, str)
                or not content.strip()
                or body.get("done") is False
                or body.get("done_reason") == "length"
            ):
                raise ValueError("Missing or incomplete assistant content")
        except ValueError as exc:
            raise ExternalServiceError(
                "Ollama trả về câu trả lời trống, chưa hoàn chỉnh hoặc sai định dạng.",
                log_message="Ollama chat response has invalid or incomplete content",
            ) from exc
        return content.strip()

    async def _post(self, client: httpx.AsyncClient, payload: dict[str, Any]) -> httpx.Response:
        return await client.post(
            f"{self._settings.ollama_base_url}/api/chat",
            json=payload,
            timeout=self._settings.ollama_timeout_seconds,
        )

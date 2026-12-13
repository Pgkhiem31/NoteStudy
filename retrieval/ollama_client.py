"""Ollama REST client for structured and plain-text chat."""

from __future__ import annotations

from typing import Any

import httpx
from pydantic import ValidationError

from config.errors import ExternalServiceError
from config.settings import Settings
from retrieval.interfaces import TModel
from retrieval.structured_json import repair_latex_escapes


_THINKING_TOKENS = 6144


class OllamaChatClient:
    """Run chat completions through Ollama's native API."""

    def __init__(self, settings: Settings, http_client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._http = http_client
        self._can_think: dict[str, bool] = {}

    async def complete_structured(
        self, *, system_prompt: str, user_prompt: str, schema: type[TModel], think: bool | None = None
    ) -> TModel:
        content = await self._chat(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            format_schema=schema.model_json_schema(),
            think=think,
        )
        try:
            return schema.model_validate_json(repair_latex_escapes(content))
        except ValidationError as exc:
            raise ExternalServiceError(
                "Phản hồi từ Ollama không đúng định dạng yêu cầu.",
                log_message=f"Ollama response failed {schema.__name__} validation",
            ) from exc

    async def complete_text(self, *, system_prompt: str, user_prompt: str, think: bool | None = None) -> str:
        return await self._chat(system_prompt=system_prompt, user_prompt=user_prompt, think=think)

    async def _thinks(self, model: str) -> bool:
        """Whether the model can think, from Ollama's own list of its capabilities; asked once per model."""
        if model not in self._can_think:
            capabilities = None
            try:
                if self._http is None:
                    async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
                        response = await client.post(f"{self._settings.ollama_base_url}/api/show", json={"model": model})
                else:
                    response = await self._http.post(f"{self._settings.ollama_base_url}/api/show", json={"model": model})
                body = response.json() if response.is_success else None
                capabilities = body.get("capabilities") if isinstance(body, dict) else None
            except (httpx.HTTPError, ValueError):
                pass
            # An older Ollama does not list capabilities: then only the Qwen3 family is known to think.
            self._can_think[model] = ("thinking" in capabilities if isinstance(capabilities, list)
                                      else model.startswith("qwen3"))
        return self._can_think[model]

    async def _chat(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        format_schema: dict[str, Any] | None = None,
        think: bool | None = None,
    ) -> str:
        """think: True when the student asked for it; None or False keep a thinking model from thinking."""
        model = self._settings.ollama_chat_model
        thinks = await self._thinks(model)
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": {"num_ctx": self._settings.ollama_num_ctx},
        }
        if thinks:
            # A model that cannot think gets no flag: Ollama refuses it.
            payload["think"] = bool(think)
        if format_schema is not None:
            payload["format"] = format_schema
            payload["options"]["temperature"] = 0
            # Bounds a run-away repetition loop; the longest real answer is under 2,000 tokens. Thinking tokens
            # count too, so a thinking call gets room for them.
            payload["options"]["num_predict"] = 3072 + (_THINKING_TOKENS if thinks and think else 0)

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
            if thinks and isinstance(content, str):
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

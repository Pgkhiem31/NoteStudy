"""Supabase data and Storage requests authenticated with the student's session."""

from __future__ import annotations

import asyncio
import base64
import json
from typing import Any
from uuid import UUID

import httpx
from fastapi import HTTPException

from config.errors import ConfigurationError, ExternalServiceError
from config.settings import Settings
from ingest.models import DocumentMetadata
from retrieval.models import PersistedBM25Chunk, SearchFilters
from retrieval.supabase_store import SupabaseStore

BUCKET = "notestudy-documents"
# A slow uplink needs minutes for a large file; a dropped upload is safe to resend because it overwrites (x-upsert).
_UPLOAD_TIMEOUT_SECONDS = 120.0
_UPLOAD_ATTEMPTS = 3
_UPLOAD_RETRY_DELAY_SECONDS = 2.0


def publishable_key(settings: Settings) -> str | None:
    key = settings.supabase_publishable_key
    if key and key.startswith("sb_publishable_"):
        return key
    if key:
        try:
            payload = key.split(".")[1]
            decoded = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
            if json.loads(decoded).get("role") == "anon":
                return key
        except (ValueError, IndexError, AttributeError):
            pass
    return None


class AccountStore:
    def __init__(self, settings: Settings, client: httpx.AsyncClient, token: str) -> None:
        self.url = settings.supabase_url
        self.key = publishable_key(settings)
        self.settings = settings
        self.client = client
        self.token = token
        self.user_id: str

    async def authenticate(self) -> None:
        user = await self.request("GET", "/auth/v1/user")
        try:
            self.user_id = str(UUID(user["id"]))
        except (ValueError, KeyError, TypeError):
            raise HTTPException(401, "Phiên đăng nhập không hợp lệ.") from None

    async def request(self, method: str, path: str, *, headers: dict | None = None, **kwargs: Any) -> Any:
        if not self.url or not self.key:
            raise ConfigurationError("Chưa cấu hình Supabase Auth.", log_message="Missing public Supabase settings")
        try:
            response = await self.client.request(
                method, self.url + path,
                headers={"apikey": self.key, "Authorization": "Bearer " + self.token, **(headers or {})},
                **kwargs,
            )
        except httpx.TimeoutException as exc:
            raise ExternalServiceError("Supabase phản hồi quá chậm, có thể do mạng đang yếu. Vui lòng thử lại sau.",
                                       log_message=f"Account Supabase timed out ({type(exc).__name__})",
                                       status_code=504) from None
        except httpx.ConnectError:
            raise ExternalServiceError("Không thể kết nối đến Supabase. Hãy kiểm tra kết nối mạng rồi thử lại.",
                                       log_message="Account Supabase unreachable (ConnectError)",
                                       status_code=503) from None
        except httpx.RequestError as exc:
            raise ExternalServiceError("Kết nối đến Supabase bị ngắt giữa chừng, có thể do mạng không ổn định. "
                                       "Vui lòng thử lại.",
                                       log_message=f"Account Supabase connection dropped ({type(exc).__name__})",
                                       status_code=503) from None
        if response.status_code == 401 or (path == "/auth/v1/user" and response.status_code in (400, 403, 404)):
            raise HTTPException(401, "Phiên đăng nhập đã hết hạn hoặc không hợp lệ.")
        if response.status_code >= 400:
            raise ExternalServiceError("Supabase chưa xử lý được yêu cầu. Vui lòng thử lại.",
                                       log_message=f"Account Supabase status {response.status_code}",
                                       status_code=502)
        if not response.content:
            return None
        if "application/json" in response.headers.get("Content-Type", ""):
            return response.json()
        return response.content

    async def rows(self, relation: str, *, timeout: float | None = None, **params: str | int) -> list[dict]:
        extra = {"timeout": timeout} if timeout is not None else {}
        return await self.request("GET", "/rest/v1/" + relation, params=params, **extra)

    async def pages(self, relation: str, **params: str | int) -> list[dict]:
        rows = []
        while True:
            page = await self.rows(relation, **params, limit=100, offset=len(rows))
            rows.extend(page)
            if len(page) < 100:
                return rows

    async def write(self, method: str, relation: str, *, data: Any = None,
                    params: dict | None = None, ignore_duplicate: bool = False,
                    timeout: float | None = None) -> list[dict]:
        prefer = "return=representation"
        if ignore_duplicate:
            prefer += ",resolution=ignore-duplicates"
        extra = {"timeout": timeout} if timeout is not None else {}
        return await self.request(method, "/rest/v1/" + relation, params=params, json=data,
                                  headers={"Prefer": prefer}, **extra) or []

    def object_path(self, note_id: str, doc_id: str) -> str:
        return f"{self.user_id}/{note_id}/{doc_id}"

    async def save_file(self, note_id: str, doc_id: str, content: bytes) -> None:
        key = self.object_path(note_id, doc_id)
        for attempt in range(1, _UPLOAD_ATTEMPTS + 1):
            try:
                await self.request("POST", f"/storage/v1/object/{BUCKET}/{key}", content=content,
                                   headers={"Content-Type": "application/octet-stream", "x-upsert": "true"},
                                   timeout=_UPLOAD_TIMEOUT_SECONDS)
                return
            except ExternalServiceError as error:
                # 503/504 are network failures; an HTTP error answer from Supabase (502) is not retried.
                if error.status_code not in (503, 504) or attempt == _UPLOAD_ATTEMPTS:
                    raise
            await asyncio.sleep(_UPLOAD_RETRY_DELAY_SECONDS * attempt)

    async def read_file(self, note_id: str, doc_id: str) -> bytes:
        key = self.object_path(note_id, doc_id)
        return await self.request("GET", f"/storage/v1/object/authenticated/{BUCKET}/{key}")

    async def remove_file(self, note_id: str, doc_id: str) -> None:
        await self.request("DELETE", f"/storage/v1/object/{BUCKET}", json={"prefixes": [self.object_path(note_id, doc_id)]})

    async def remove_note_files(self, note_id: str) -> None:
        prefix = f"{self.user_id}/{note_id}"
        previous = []
        while True:
            page = await self.request("POST", f"/storage/v1/object/list/{BUCKET}",
                                      json={"prefix": prefix, "limit": 100,
                                            "sortBy": {"column": "name", "order": "asc"}})
            if not page:
                return
            keys = [f"{prefix}/{row['name']}" for row in page]
            if keys == previous:
                raise ExternalServiceError("Chưa xóa được tệp của NoteStudy.", log_message="Storage deletion made no progress",
                                           status_code=502)
            previous = keys
            removed = await self.request("DELETE", f"/storage/v1/object/{BUCKET}", json={"prefixes": keys})
            if not removed:
                raise ExternalServiceError("Chưa xóa được tệp của NoteStudy.", log_message="Storage deletion made no progress",
                                           status_code=502)


class AccountIndex(SupabaseStore):
    """Use the existing scoring and ingest pipeline with owner-scoped RPCs."""

    def __init__(self, account: AccountStore, note_id: str, attempt: str | None = None) -> None:
        settings = account.settings.model_copy(update={"bm25_page_size": 100})
        super().__init__(settings=settings, http_client=account.client)
        self.account = account
        self.note_id = note_id
        self.attempt = attempt
        self._chunk_pages: dict[tuple[str, int, int], asyncio.Task[list[PersistedBM25Chunk]]] = {}

    async def list_filtered_bm25_chunks(
        self, *, filters: SearchFilters, limit: int, offset: int
    ) -> list[PersistedBM25Chunk]:
        """Read each page once per instance (one question), however many search queries score it.

        Keyword search runs once per search query, at the same time, and each run reads the whole note.
        Sharing the task means the concurrent runs wait for one read instead of each sending their own.
        """
        key = (filters.model_dump_json(), limit, offset)
        if key not in self._chunk_pages:
            self._chunk_pages[key] = asyncio.ensure_future(
                super().list_filtered_bm25_chunks(filters=filters, limit=limit, offset=offset))
        return await self._chunk_pages[key]

    async def get_document(self, doc_id: str) -> DocumentMetadata | None:
        rows = await self.account.rows(
            "ns_files", select="document", note_id=f"eq.{self.note_id}", doc_id=f"eq.{doc_id}", status="eq.ready",
        )
        return DocumentMetadata.model_validate(rows[0]["document"]) if rows and rows[0]["document"] else None

    async def _rpc(self, fn_name: str, payload: dict[str, Any]) -> Any:
        name = {
            "stage_chunks": "ns_stage_chunks",
            "upsert_document_adaptive": "ns_finish_index",
            "list_filtered_chunks_bm25": "ns_list_chunks",
            "match_chunks_vector": "ns_search_vector",
        }[fn_name]
        if fn_name in ("stage_chunks", "upsert_document_adaptive"):
            payload = {**payload, "p_attempt": self.attempt}
        return await self.account.request("POST", f"/rest/v1/rpc/{name}", json={
            "p_note_id": self.note_id, "p_embedding_model": self.account.settings.gemini_embedding_model, **payload,
        })

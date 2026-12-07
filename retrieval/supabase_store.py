"""Supabase PostgREST/RPC client using service_role credentials, parameterized filters, and retries."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from config.errors import ConfigurationError
from config.logging import get_logger
from config.settings import Settings
from ingest.models import ChunkInput, DocumentMetadata
from ingest.tokenizer import VietnameseTokenizer
from retrieval.bm25 import compute_exact_bm25_scores
from retrieval.models import PersistedBM25Chunk, RetrievedChunk, SearchFilters
from retrieval.retry import TransientHTTPStatusError, with_retries


def _parse_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    return None


def _row_to_document_metadata(row: dict[str, Any]) -> DocumentMetadata:
    return DocumentMetadata(
        doc_id=row["doc_id"],
        filename=row["filename"],
        title=row.get("title"),
        tags=list(row.get("tags") or []),
        page_count=int(row["page_count"]),
        chunk_count=int(row["chunk_count"]),
        blank_pages=[int(p) for p in (row.get("blank_pages") or [])],
        uploaded_at=_parse_datetime(row.get("uploaded_at")),
        chunking_version=row.get("chunking_version"),
    )


def _scopes(filters: SearchFilters) -> list[SearchFilters]:
    """One filter per chosen document, since the search functions take a single doc_id."""
    if filters.doc_id or not filters.doc_ids:
        return [filters]
    return [filters.model_copy(update={"doc_id": doc_id, "doc_ids": None}) for doc_id in dict.fromkeys(filters.doc_ids)]


def _format_pgvector(vector: list[float]) -> str:
    return "[" + ",".join(f"{value:.8g}" for value in vector) + "]"


class SupabaseStore:
    """Async Supabase REST/RPC repository + pgvector + exact BM25 store."""

    def __init__(
        self,
        *,
        settings: Settings,
        tokenizer: VietnameseTokenizer | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._tokenizer = tokenizer or VietnameseTokenizer(
            fold_accents=settings.tokenizer_fold_accents,
            include_bigrams=settings.tokenizer_include_bigrams,
        )
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(settings.http_timeout_seconds)
        )
        self._logger = get_logger("notestudy.supabase", settings.log_level)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    def _require_credentials(self) -> tuple[str, str]:
        service_key = (
            self._settings.supabase_secret_key or self._settings.supabase_service_role_key
        )
        if not self._settings.supabase_url or not service_key:
            raise ConfigurationError(
                "Thiếu SUPABASE_URL hoặc khóa backend SUPABASE_SECRET_KEY.",
                log_message="Supabase URL or backend key not configured",
            )
        return self._settings.supabase_url, service_key

    async def _rpc(self, fn_name: str, payload: dict[str, Any]) -> Any:
        return await self._request(
            "POST", f"rpc/{fn_name}_model",
            payload={"p_embedding_model": self._settings.gemini_embedding_model, **payload},
            operation=f"rpc_{fn_name}",
        )

    async def _request(
        self, method: str, resource: str, *, operation: str,
        params: dict[str, str | int] | None = None, payload: Any = None,
    ) -> Any:
        base_url, service_key = self._require_credentials()
        url = f"{base_url}/rest/v1/{resource}"
        headers = {
            "apikey": service_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if not service_key.startswith("sb_secret_"):
            headers["Authorization"] = f"Bearer {service_key}"

        async def _call() -> Any:
            response = await self._client.request(method, url, headers=headers, params=params, json=payload)
            if response.status_code in {408, 425, 429, 500, 502, 503, 504}:
                raise TransientHTTPStatusError(response.status_code)
            response.raise_for_status()
            return response.json() if response.content else None

        return await with_retries(
            _call,
            service_label_vi="Supabase",
            service_name_en=f"supabase_{operation}",
            max_retries=self._settings.max_retries,
            base_delay_seconds=self._settings.retry_base_delay_seconds,
            max_delay_seconds=self._settings.retry_max_delay_seconds,
            logger=self._logger,
        )

    async def get_document(self, doc_id: str) -> DocumentMetadata | None:
        rows = await self._rpc("get_document_index", {"p_doc_id": doc_id})
        if not rows:
            return None
        return _row_to_document_metadata(rows[0])

    async def list_documents(self) -> list[DocumentMetadata]:
        rows = await self._rpc("list_documents", {})
        return [_row_to_document_metadata(row) for row in (rows or [])]

    async def adopt_legacy_documents(self, note_tag: str, tag_prefix: str) -> list[tuple[DocumentMetadata, str]]:
        """Tag the legacy index without modifying its PDF metadata or chunks."""
        documents = []
        after = None
        while True:
            params: dict[str, str | int] = {
                "select": "doc_id,filename,title,tags,page_count,chunk_count,blank_pages,uploaded_at,chunking_version,embedding_model",
                "order": "doc_id.asc", "limit": 100,
            }
            if after is not None:
                params["doc_id"] = f"gt.{after}"
            rows = await self._request("GET", "documents", params=params, operation="scan_legacy_documents")
            if not rows:
                return documents
            for row in rows:
                tags = row.get("tags") or []
                if any(tag.startswith(tag_prefix) and tag != note_tag for tag in tags):
                    continue
                if note_tag not in tags:
                    tags = [*tags, note_tag]
                    await self._request(
                        "PATCH", "documents", params={"doc_id": f"eq.{row['doc_id']}"},
                        payload={"tags": tags}, operation="adopt_legacy_document",
                    )
                documents.append((_row_to_document_metadata({**row, "tags": tags}), row["embedding_model"] or ""))
            after = rows[-1]["doc_id"]

    async def delete_note_documents(self, note_tag: str) -> None:
        """Delete a note's indexes in one request, with chunk cleanup handled by the existing FK."""
        await self._request(
            "DELETE", "documents", params={"tags": "cs.{" + note_tag + "}"},
            operation="delete_note_documents",
        )

    async def delete_note_document(self, note_tag: str, doc_id: str) -> None:
        await self._request(
            "DELETE", "documents", params={"doc_id": f"eq.{doc_id}", "tags": "cs.{" + note_tag + "}"},
            operation="delete_note_document",
        )

    async def upsert_document_with_chunks(
        self,
        *,
        doc_id: str,
        filename: str,
        title: str | None,
        tags: list[str],
        page_count: int,
        blank_pages: list[int],
        chunks: list[ChunkInput],
        chunking_version: str,
    ) -> tuple[DocumentMetadata, bool]:
        serialized_chunks = [
            {
                "chunk_id": chunk.chunk_id,
                "page_number": chunk.page_number,
                "chunk_index": chunk.chunk_index,
                "content": chunk.content,
                "page_end": chunk.page_end or chunk.page_number,
                "section_title": chunk.section_title,
                "chunk_strategy": chunk.chunk_strategy,
                "embedding": _format_pgvector(chunk.embedding),
                "tokens": chunk.tokens,
                "term_freqs": chunk.term_freqs,
                "doc_len": chunk.doc_len,
            }
            for chunk in chunks
        ]
        rows = await self._rpc(
            "upsert_document_adaptive",
            {
                "p_doc_id": doc_id,
                "p_filename": filename,
                "p_title": title,
                "p_tags": tags,
                "p_page_count": page_count,
                "p_blank_pages": blank_pages,
                "p_chunks": serialized_chunks,
                "p_chunking_version": chunking_version,
            },
        )
        if not rows:
            raise RuntimeError("Adaptive index upsert returned no rows")
        row = rows[0]
        return _row_to_document_metadata(row), bool(row.get("is_duplicate", False))

    async def search_vector(
        self,
        *,
        query_embedding: list[float],
        filters: SearchFilters,
        top_k: int,
    ) -> list[RetrievedChunk]:
        scopes = _scopes(filters)
        if len(scopes) > 1:
            # Each document's own top_k holds the overall top_k, so the merge is exact.
            found = [chunk for scope in scopes
                     for chunk in await self.search_vector(query_embedding=query_embedding, filters=scope, top_k=top_k)]
            return sorted(found, key=lambda chunk: (-chunk.score, chunk.chunk_id))[:top_k]
        rows = await self._rpc(
            "match_chunks_vector",
            {
                "query_embedding": _format_pgvector(query_embedding),
                "match_count": top_k,
                "filter_doc_id": filters.doc_id,
                "filter_filename": filters.filename,
                "filter_tags": filters.tags,
            },
        )
        return [
            RetrievedChunk(
                chunk_id=row["chunk_id"],
                doc_id=row["doc_id"],
                filename=row["filename"],
                page_number=int(row["page_number"]),
                chunk_index=int(row["chunk_index"]),
                content=row["content"],
                score=float(row["similarity"]),
                source="vector",
            )
            for row in (rows or [])
        ]

    async def list_filtered_bm25_chunks(
        self,
        *,
        filters: SearchFilters,
        limit: int,
        offset: int,
    ) -> list[PersistedBM25Chunk]:
        scopes = _scopes(filters)
        if len(scopes) > 1:
            found = [chunk for scope in scopes
                     for chunk in await self.list_filtered_bm25_chunks(filters=scope, limit=offset + limit, offset=0)]
            return found[offset:offset + limit]
        rows = await self._rpc(
            "list_filtered_chunks_bm25",
            {
                "filter_doc_id": filters.doc_id,
                "filter_filename": filters.filename,
                "filter_tags": filters.tags,
                "page_limit": limit,
                "page_offset": offset,
            },
        )
        return [
            PersistedBM25Chunk(
                chunk_id=row["chunk_id"],
                doc_id=row["doc_id"],
                filename=row["filename"],
                page_number=int(row["page_number"]),
                chunk_index=int(row["chunk_index"]),
                content=row["content"],
                term_freqs={str(k): int(v) for k, v in (row.get("term_freqs") or {}).items()},
                doc_len=int(row["doc_len"]),
            )
            for row in (rows or [])
        ]

    async def search_bm25(
        self,
        *,
        query_text: str,
        filters: SearchFilters,
        top_k: int,
    ) -> list[RetrievedChunk]:
        tokenized = self._tokenizer.tokenize(query_text)
        if not tokenized.tokens:
            return []

        if self._settings.bm25_execution_mode == "python":
            corpus: list[PersistedBM25Chunk] = []
            page_size = self._settings.bm25_page_size
            for scope in _scopes(filters):
                offset = 0
                while True:
                    page = await self.list_filtered_bm25_chunks(
                        filters=scope,
                        limit=page_size,
                        offset=offset,
                    )
                    if not page:
                        break
                    corpus.extend(page)
                    if len(page) < page_size:
                        break
                    offset += page_size
            return compute_exact_bm25_scores(
                query_tokens=tokenized.tokens,
                corpus=corpus,
                top_k=top_k,
                k1=self._settings.bm25_k1,
                b=self._settings.bm25_b,
            )

        scopes = _scopes(filters)
        if len(scopes) > 1:
            # shortcut: each document is scored with its own corpus statistics, so scores across documents are only
            # roughly comparable; account mode uses python mode, which scores the chosen documents together.
            found = [chunk for scope in scopes
                     for chunk in await self.search_bm25(query_text=query_text, filters=scope, top_k=top_k)]
            return sorted(found, key=lambda chunk: (-chunk.score, chunk.chunk_id))[:top_k]
        rows = await self._rpc(
            "match_chunks_bm25",
            {
                "query_tokens": tokenized.tokens,
                "match_count": top_k,
                "filter_doc_id": filters.doc_id,
                "filter_filename": filters.filename,
                "filter_tags": filters.tags,
                "k1": self._settings.bm25_k1,
                "b": self._settings.bm25_b,
            },
        )
        return [
            RetrievedChunk(
                chunk_id=row["chunk_id"],
                doc_id=row["doc_id"],
                filename=row["filename"],
                page_number=int(row["page_number"]),
                chunk_index=int(row["chunk_index"]),
                content=row["content"],
                score=float(row["bm25_score"]),
                source="keyword",
            )
            for row in (rows or [])
        ]


class SupabaseVectorRetriever:
    """Adapter exposing SupabaseStore vector search as VectorRetriever."""

    def __init__(self, store: SupabaseStore) -> None:
        self._store = store

    async def search(
        self,
        *,
        query_embedding: list[float],
        filters: SearchFilters,
        top_k: int,
    ) -> list[RetrievedChunk]:
        return await self._store.search_vector(
            query_embedding=query_embedding,
            filters=filters,
            top_k=top_k,
        )


class SupabaseBM25Retriever:
    """Adapter exposing SupabaseStore exact BM25 search as KeywordRetriever."""

    def __init__(self, store: SupabaseStore) -> None:
        self._store = store

    async def search(
        self,
        *,
        query_text: str,
        filters: SearchFilters,
        top_k: int,
    ) -> list[RetrievedChunk]:
        return await self._store.search_bm25(
            query_text=query_text,
            filters=filters,
            top_k=top_k,
        )

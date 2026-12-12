"""Search, scoring and indexing over Supabase database functions; subclasses supply the call (_rpc)."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from config.errors import ExternalServiceError
from config.logging import get_logger
from config.settings import Settings
from ingest.models import ChunkInput, DocumentMetadata
from ingest.tokenizer import VietnameseTokenizer
from retrieval.bm25 import compute_exact_bm25_scores
from retrieval.models import PersistedBM25Chunk, RetrievedChunk, SearchFilters


# About half a megabyte per request: a few seconds to send even on a slow uplink, and far under the database's
# statement timeout. One request of 100 chunks was measured to time out on a slow link.
_INDEX_BATCH_CHUNKS = 25
_BATCH_ATTEMPTS = 3
_BATCH_RETRY_DELAY_SECONDS = 2.0


def _row_to_document_metadata(row: dict[str, Any]) -> DocumentMetadata:
    return DocumentMetadata(
        doc_id=row["doc_id"],
        filename=row["filename"],
        title=row.get("title"),
        tags=list(row.get("tags") or []),
        page_count=int(row["page_count"]),
        chunk_count=int(row["chunk_count"]),
        blank_pages=[int(p) for p in (row.get("blank_pages") or [])],
        # Pydantic reads Postgres stamps such as ".12345+00:00"; datetime.fromisoformat on Python 3.10 does not.
        uploaded_at=row.get("uploaded_at"),
        chunking_version=row.get("chunking_version"),
    )


def _scopes(filters: SearchFilters) -> list[SearchFilters]:
    """One filter per chosen document, since the search functions take a single doc_id."""
    if filters.doc_id or not filters.doc_ids:
        return [filters]
    return [filters.model_copy(update={"doc_id": doc_id, "doc_ids": None}) for doc_id in dict.fromkeys(filters.doc_ids)]


def _format_pgvector(vector: list[float]) -> str:
    return "[" + ",".join(f"{value:.8g}" for value in vector) + "]"


def _serialize_chunk(chunk: ChunkInput) -> dict[str, Any]:
    # The token list is not stored: BM25 reads term_freqs only, and it would add about a tenth to every request.
    return {
        "chunk_id": chunk.chunk_id,
        "page_number": chunk.page_number,
        "chunk_index": chunk.chunk_index,
        "content": chunk.content,
        "page_end": chunk.page_end or chunk.page_number,
        "section_title": chunk.section_title,
        "chunk_strategy": chunk.chunk_strategy,
        "embedding": _format_pgvector(chunk.embedding),
        "term_freqs": chunk.term_freqs,
        "doc_len": chunk.doc_len,
    }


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

    async def _rpc(self, fn_name: str, payload: dict[str, Any]) -> Any:
        """Call one of the store's database functions; AccountIndex sends it with the student's session."""
        raise NotImplementedError

    async def _stage_batch(self, doc_id: str, batch: list[dict[str, Any]], *, first: bool) -> None:
        """Send one batch; a dropped connection is retried, which is safe because the database ignores chunks it has."""
        for attempt in range(1, _BATCH_ATTEMPTS + 1):
            try:
                await self._rpc("stage_chunks", {"p_doc_id": doc_id, "p_chunks": batch, "p_first": first})
                return
            except ExternalServiceError as error:
                if error.status_code not in (503, 504) or attempt == _BATCH_ATTEMPTS:
                    raise
            await asyncio.sleep(_BATCH_RETRY_DELAY_SECONDS * attempt)

    async def get_document(self, doc_id: str) -> DocumentMetadata | None:
        rows = await self._rpc("get_document_index", {"p_doc_id": doc_id})
        if not rows:
            return None
        return _row_to_document_metadata(rows[0])

    async def stage_chunks_batch(self, *, doc_id: str, chunks: list[ChunkInput], first: bool) -> None:
        """Stage one batch of enriched chunks; first=True clears stale chunks for this document."""
        serialized = [_serialize_chunk(chunk) for chunk in chunks]
        await self._stage_batch(doc_id, serialized, first=first)

    async def finish_document_index(
        self,
        *,
        doc_id: str,
        filename: str,
        title: str | None,
        tags: list[str],
        page_count: int,
        blank_pages: list[int],
        chunking_version: str,
    ) -> tuple[DocumentMetadata, bool]:
        """Mark the document ready after all staged batches have landed."""
        rows = await self._rpc(
            "upsert_document_adaptive",
            {
                "p_doc_id": doc_id,
                "p_filename": filename,
                "p_title": title,
                "p_tags": tags,
                "p_page_count": page_count,
                "p_blank_pages": blank_pages,
                "p_chunking_version": chunking_version,
            },
        )
        if not rows:
            raise RuntimeError("Adaptive index upsert returned no rows")
        row = rows[0]
        return _row_to_document_metadata(row), bool(row.get("is_duplicate", False))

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
        serialized_chunks = [_serialize_chunk(chunk) for chunk in chunks]
        # One request per batch: its upload and its statement stay short whatever the file length. The file turns
        # ready only in the last request, so search never sees a half-indexed file.
        for start in range(0, max(len(serialized_chunks), 1), _INDEX_BATCH_CHUNKS):
            await self._stage_batch(doc_id, serialized_chunks[start:start + _INDEX_BATCH_CHUNKS], first=start == 0)
        return await self.finish_document_index(
            doc_id=doc_id,
            filename=filename,
            title=title,
            tags=tags,
            page_count=page_count,
            blank_pages=blank_pages,
            chunking_version=chunking_version,
        )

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

"""Swappable retrieval, fusion, reranking, repository, and model provider interfaces."""

from __future__ import annotations

from typing import Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

from ingest.models import ChunkInput, DocumentMetadata
from retrieval.models import (
    PersistedBM25Chunk,
    RerankedChunk,
    RetrievedChunk,
    SearchFilters,
)

TModel = TypeVar("TModel", bound=BaseModel)



@runtime_checkable
class EmbeddingProvider(Protocol):
    """Async embedding provider interface."""

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of document texts."""

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        """Embed search queries in one request."""


@runtime_checkable
class StructuredChatProvider(Protocol):
    """Async structured and plain text chat completion interface."""

    async def complete_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
        think: bool | None = None,
    ) -> TModel:
        """Execute a structured completion validated against a Pydantic model. think: let the model reason first
        (True), keep it from doing so (False), or use its default (None)."""

    async def complete_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        think: bool | None = None,
    ) -> str:
        """Execute a plain Vietnamese text completion."""


@runtime_checkable
class DocumentRepository(Protocol):
    """Persistence contract for indexed PDFs and persisted chunk/BM25 records."""

    async def get_document(self, doc_id: str) -> DocumentMetadata | None:
        """Fetch document metadata by SHA-256 doc_id."""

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
        """Atomically persist document + vectors + BM25 terms, preserving duplicates."""


@runtime_checkable
class VectorRetriever(Protocol):
    """Swappable dense vector similarity retriever."""

    async def search(
        self,
        *,
        query_embedding: list[float],
        filters: SearchFilters,
        top_k: int,
    ) -> list[RetrievedChunk]:
        """Search vector index with metadata filters."""


@runtime_checkable
class KeywordRetriever(Protocol):
    """Swappable keyword/BM25 retriever."""

    async def search(
        self,
        *,
        query_text: str,
        filters: SearchFilters,
        top_k: int,
    ) -> list[RetrievedChunk]:
        """Search persisted lexical corpus with metadata filters."""


@runtime_checkable
class BM25CorpusReader(Protocol):
    """Paginated reader for persisted BM25 chunk records under metadata filters."""

    async def list_filtered_bm25_chunks(
        self,
        *,
        filters: SearchFilters,
        limit: int,
        offset: int,
    ) -> list[PersistedBM25Chunk]:
        """Read one page of filtered persisted BM25 chunk data."""


@runtime_checkable
class RankFusionStrategy(Protocol):
    """Swappable rank fusion interface combining vector and keyword candidates."""

    def fuse(
        self,
        *,
        vector_results: list[list[RetrievedChunk]],
        keyword_results: list[list[RetrievedChunk]],
        max_results: int,
    ) -> list[RetrievedChunk]:
        """Fuse and deduplicate ranked candidate lists, one list per search query."""


@runtime_checkable
class Reranker(Protocol):
    """Swappable reranking interface."""

    async def rerank(
        self,
        *,
        query: str,
        chunks: list[RetrievedChunk],
        top_n: int,
        score_threshold: float | None = None,
    ) -> list[RerankedChunk]:
        """Rerank candidate chunks and return top_n passing optional threshold."""

"""Pytest fixtures and test doubles for offline testing without network access."""

from __future__ import annotations

from typing import TypeVar

import pytest
from pydantic import BaseModel

from config.settings import Settings
from graph.state import (
    ClaimItem,
    GroundedAnswerPayload,
    RewriteResult,
    RouteDecision,
)
from ingest.models import ChunkInput, DocumentMetadata
from retrieval.models import RerankedChunk, RetrievedChunk, SearchFilters

TModel = TypeVar("TModel", bound=BaseModel)


@pytest.fixture
def test_settings() -> Settings:
    """Settings instance configured for fast offline unit/e2e testing."""
    return Settings(
        _env_file=None,
        chunk_size=800,
        chunk_overlap=120,
        vector_top_k=5,
        keyword_top_k=5,
        rrf_k=60,
        rrf_max_results=5,
        rerank_top_n=3,
        max_retries=2,
        retry_base_delay_seconds=0.05,
        retry_max_delay_seconds=0.1,
        http_timeout_seconds=5.0,
    )


class MockEmbeddingProvider:
    """Offline embedding double returning fixed-dimension vectors."""

    def __init__(self, dimensions: int = 8) -> None:
        self.dimensions = dimensions
        self.call_count = 0

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.call_count += len(texts)
        return [[0.1] * self.dimensions for _ in texts]

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        self.call_count += len(texts)
        return [[0.1] * self.dimensions for _ in texts]


class MockStructuredChatProvider:
    """Mock LLM chat provider for routing, rewriting, and structured RAG answering."""

    def __init__(self) -> None:
        self.route_response = RouteDecision(route="pdf", reason="test_mock", answer_language="vi")
        self.rewrite_response = RewriteResult(standalone_question="", is_rewritten=False)
        self.rag_response = GroundedAnswerPayload(
            insufficient_context=False,
            claims=[
                ClaimItem(text="Nội dung kiểm thử mẫu từ tài liệu.", chunk_ids=["C1"])
            ],
        )
        self.direct_text_response = "Xin chào! Đây là câu trả lời trực tiếp từ NoteStudy."

    async def complete_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
    ) -> TModel:
        if schema == RouteDecision:
            return self.route_response  # type: ignore[return-value]
        if schema == RewriteResult:
            if not self.rewrite_response.standalone_question:
                # Default: return question unchanged
                return RewriteResult(standalone_question="câu hỏi kiểm thử", is_rewritten=False)  # type: ignore[return-value]
            return self.rewrite_response  # type: ignore[return-value]
        if schema == GroundedAnswerPayload:
            return self.rag_response  # type: ignore[return-value]
        raise ValueError(f"Unexpected schema: {schema}")

    async def complete_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        return self.direct_text_response


class InMemoryDocumentRepository:
    """In-memory document repository double matching SupabaseStore contract."""

    def __init__(self) -> None:
        self.documents: dict[str, DocumentMetadata] = {}
        self.chunks: dict[str, list[ChunkInput]] = {}

    async def get_document(self, doc_id: str) -> DocumentMetadata | None:
        return self.documents.get(doc_id)

    async def list_documents(self) -> list[DocumentMetadata]:
        return list(self.documents.values())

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
        existing = self.documents.get(doc_id)
        if existing and existing.chunking_version == chunking_version:
            return existing, True

        doc = DocumentMetadata(
            doc_id=doc_id,
            filename=existing.filename if existing else filename,
            title=title,
            tags=tags,
            page_count=page_count,
            chunk_count=len(chunks),
            blank_pages=blank_pages,
            chunking_version=chunking_version,
        )
        self.documents[doc_id] = doc
        self.chunks[doc_id] = chunks
        return doc, False


class MockVectorRetriever:
    """Mock dense vector retriever."""

    def __init__(self, results: list[RetrievedChunk] | None = None) -> None:
        self.results = results or []
        self.last_filters: SearchFilters | None = None

    async def search(
        self,
        *,
        query_embedding: list[float],
        filters: SearchFilters,
        top_k: int,
    ) -> list[RetrievedChunk]:
        self.last_filters = filters
        return self.results[:top_k]


class MockKeywordRetriever:
    """Mock lexical BM25 retriever."""

    def __init__(self, results: list[RetrievedChunk] | None = None) -> None:
        self.results = results or []
        self.last_filters: SearchFilters | None = None

    async def search(
        self,
        *,
        query_text: str,
        filters: SearchFilters,
        top_k: int,
    ) -> list[RetrievedChunk]:
        self.last_filters = filters
        return self.results[:top_k]


class MockReranker:
    """Mock reranker passing through chunks with mock scores."""

    async def rerank(
        self,
        *,
        query: str,
        chunks: list[RetrievedChunk],
        top_n: int,
        score_threshold: float | None = None,
    ) -> list[RerankedChunk]:
        results: list[RerankedChunk] = []
        for idx, chunk in enumerate(chunks[:top_n]):
            score = 0.95 - (idx * 0.1)
            if score_threshold is not None and score < score_threshold:
                continue
            results.append(
                RerankedChunk(
                    chunk_id=chunk.chunk_id,
                    doc_id=chunk.doc_id,
                    filename=chunk.filename,
                    page_number=chunk.page_number,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    rerank_score=score,
                    rrf_score=chunk.score,
                )
            )
        return results

"""Retrieval data models and shared metadata filter schema."""

from __future__ import annotations

from typing import Literal, NamedTuple

from pydantic import BaseModel, Field, field_validator


class SearchFilters(BaseModel):
    """Metadata filters shared across routing, vector search, and BM25 search."""

    doc_id: str | None = None
    doc_ids: list[str] | None = None  # several documents of a note; doc_id wins when both are set
    filename: str | None = None
    tags: list[str] | None = None

    @field_validator("doc_id", "filename", mode="before")
    @classmethod
    def _clean_optional_str(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("tags", "doc_ids", mode="before")
    @classmethod
    def _clean_tags(cls, value: object) -> object:
        if isinstance(value, list):
            cleaned = [str(item).strip() for item in value if str(item).strip()]
            return cleaned or None
        return value

    def has_active_filters(self) -> bool:
        """Return True when any metadata filter constraint is active."""
        return any(
            [
                self.doc_id is not None,
                bool(self.doc_ids),
                self.filename is not None,
                bool(self.tags),
            ]
        )


class PersistedBM25Chunk(BaseModel):
    """Persisted chunk token statistics used for exact BM25 scoring."""

    chunk_id: str
    doc_id: str
    filename: str
    page_number: int = Field(ge=1)
    page_end: int | None = None
    chunk_index: int = Field(ge=0)
    content: str
    term_freqs: dict[str, int]
    doc_len: int = Field(ge=0)


class RetrievedChunk(BaseModel):
    """Candidate chunk returned by vector search, BM25 search, or RRF fusion."""

    chunk_id: str
    doc_id: str
    filename: str
    page_number: int = Field(ge=1)
    page_end: int | None = None
    chunk_index: int = Field(ge=0)
    content: str
    score: float
    source: Literal["vector", "keyword", "rrf"]
    vector_rank: int | None = None
    keyword_rank: int | None = None


class RerankedChunk(BaseModel):
    """Chunk scored and selected by the reranker for grounded answer generation."""

    chunk_id: str
    doc_id: str
    filename: str
    page_number: int = Field(ge=1)
    page_end: int | None = None
    chunk_index: int = Field(ge=0)
    content: str
    rerank_score: float
    rrf_score: float = 0.0


class OverviewBudget(NamedTuple):
    """How much of a note one summary reads: model calls, their size, and how many run at once."""

    batches: int
    chunks: int  # per call
    chars: int  # per call
    parallel: int


# Sized for a local model (qwen3.5:9b with num_ctx 8192 on an 8 GB GPU) that answers one call at a time: each batch
# fits the context, and 25 batches read about 300 chunks before a long note gets sampled.
SMALL_MODEL_OVERVIEW = OverviewBudget(batches=25, chunks=12, chars=7_600, parallel=1)

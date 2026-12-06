"""Data models for PDF extraction, chunking, and document persistence."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ExtractedPage(BaseModel):
    """Single extracted PDF page normalized to Unicode NFC."""

    page_number: int = Field(ge=1)
    text: str
    layout_text: str | None = None


class PdfExtractionResult(BaseModel):
    """Result of pagewise PDF text extraction including blank-page diagnostics."""

    page_count: int = Field(ge=1)
    pages: list[ExtractedPage]
    blank_pages: list[int] = Field(default_factory=list)


class ChunkInput(BaseModel):
    """Fully prepared chunk ready for transactional vector + BM25 persistence."""

    chunk_id: str
    doc_id: str
    filename: str
    page_number: int = Field(ge=1)
    chunk_index: int = Field(ge=0)
    content: str
    page_end: int | None = Field(default=None, ge=1)
    section_title: str | None = None
    chunk_strategy: Literal["fixed", "recursive", "structural", "semantic"] = "fixed"
    embedding: list[float] = Field(default_factory=list)
    tokens: list[str] = Field(default_factory=list)
    term_freqs: dict[str, int] = Field(default_factory=dict)
    doc_len: int = Field(ge=0, default=0)


class DocumentMetadata(BaseModel):
    """Persisted metadata record for an indexed PDF document."""

    doc_id: str
    filename: str
    title: str | None = None
    tags: list[str] = Field(default_factory=list)
    page_count: int = Field(ge=1)
    chunk_count: int = Field(ge=0)
    blank_pages: list[int] = Field(default_factory=list)
    uploaded_at: datetime | None = None
    chunking_version: str | None = None


class IngestResult(BaseModel):
    """Outcome of an ingestion request with Vietnamese status feedback."""

    status: Literal["indexed", "duplicate", "partial_blank"]
    is_duplicate: bool = False
    document: DocumentMetadata
    message: str

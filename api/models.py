"""Pydantic request and response schemas for NoteStudy REST API."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from graph.state import ClaimCitation, SourceCitation
from ingest.models import DocumentMetadata
from retrieval.models import SearchFilters

ChatProviderName = Literal["gemini", "ollama"]


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=30000)


class AskRequest(BaseModel):
    """JSON payload for student questions and follow-ups."""

    question: str = Field(..., min_length=1, max_length=8000, description="Nội dung câu hỏi của sinh viên")
    chat_provider: ChatProviderName = Field(default="gemini", description="Nhà cung cấp mô hình hỏi đáp")
    history: list[ChatTurn] = Field(
        default_factory=list,
        max_length=40,
        description="Lịch sử các lượt trao đổi trước đó (vai trò user / assistant)",
    )
    filters: SearchFilters | None = Field(
        default=None,
        description="Bộ lọc siêu dữ liệu (tài liệu, tên tệp, khoảng trang, thẻ)",
    )


class AskResponse(BaseModel):
    """Structured response containing grounded or direct answer and verified citations."""

    request_id: str = ""  # matches the request_id field of this answer's log lines
    question: str
    chat_provider: ChatProviderName = "gemini"
    route: Literal["pdf", "direct"]
    retrieval_mode: Literal["search", "overview"] = "search"
    standalone_question: str
    is_rewritten: bool
    answer: str
    insufficient_context: bool
    claims: list[ClaimCitation] = Field(default_factory=list)
    sources: list[SourceCitation] = Field(default_factory=list)
    coverage_note: str = ""
    status: str = "ok"


class IngestResponse(BaseModel):
    """Result of uploading and indexing a document."""

    status: Literal["indexed", "duplicate", "partial_blank"]
    is_duplicate: bool
    message: str
    document: DocumentMetadata


class DocumentsListResponse(BaseModel):
    """List of all indexed documents available in the system."""

    documents: list[DocumentMetadata]
    total: int


class ErrorResponse(BaseModel):
    """Standardized Vietnamese error response."""

    detail: str
    status_code: int


class NoteName(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class NoteSummary(BaseModel):
    id: str
    name: str
    created_at: datetime
    updated_at: datetime | None = None
    file_count: int
    deleting: bool = False


class NoteUpload(BaseModel):
    id: str
    filename: str
    created_at: datetime
    status: Literal["queued", "indexing", "ready", "error"]
    error: str | None = None
    document: DocumentMetadata | None = None


class NoteExchange(BaseModel):
    id: int
    question: str
    asked_at: datetime
    answered_at: datetime
    answer: AskResponse


class NoteDetail(BaseModel):
    note: NoteSummary
    history: list[NoteExchange]


class NoteAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=8000)
    chat_provider: ChatProviderName = "gemini"
    doc_id: str | None = Field(default=None, min_length=1, max_length=128)
    # The documents ticked in the note; None or a missing field means all of them.
    doc_ids: list[Annotated[str, Field(min_length=1, max_length=128)]] | None = Field(default=None, min_length=1,
                                                                                     max_length=200)

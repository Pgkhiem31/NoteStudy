"""Pydantic request and response schemas for NoteStudy REST API."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from graph.state import ClaimCitation, SourceCitation
from graph.study import MAX_COUNT, StudyKind, StudyResult
from ingest.models import DocumentMetadata

ChatProviderName = Literal["gemini", "ollama"]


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
    # Let the model think before it answers: slower, sometimes better on multi-step questions. None: model default.
    thinking: bool | None = None
    doc_id: str | None = Field(default=None, min_length=1, max_length=128)
    # The documents ticked in the note; None or a missing field means all of them.
    doc_ids: list[Annotated[str, Field(min_length=1, max_length=128)]] | None = Field(default=None, min_length=1,
                                                                                     max_length=200)


class StudyEntry(BaseModel):
    """One saved quiz, deck or mind map of a note."""

    id: int
    created_at: datetime
    result: StudyResult


class StudyRequest(BaseModel):
    kind: StudyKind
    count: int | None = Field(default=None, ge=1, le=max(MAX_COUNT.values()))
    chat_provider: ChatProviderName = "gemini"
    # The documents ticked in the note; None or a missing field means all of them.
    doc_ids: list[Annotated[str, Field(min_length=1, max_length=128)]] | None = Field(default=None, min_length=1,
                                                                                     max_length=200)

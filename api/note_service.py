"""Coordinate note-scoped indexes and durable upload jobs."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from typing import Protocol

from fastapi import HTTPException

from api.models import NoteSummary, NoteUpload
from api.note_store import LEGACY_NOTE_ID, NOTE_TAG_PREFIX, NoteStore
from config.errors import NoteStudyError, ValidationError
from config.logging import get_logger
from config.settings import Settings
from ingest.models import DocumentMetadata, IngestResult
from ingest.service import IngestService


class NoteIndex(Protocol):
    async def adopt_legacy_documents(self, note_tag: str, tag_prefix: str) -> list[tuple[DocumentMetadata, str]]: ...
    async def delete_note_documents(self, note_tag: str) -> None: ...
    async def delete_note_document(self, note_tag: str, doc_id: str) -> None: ...


def note_tag(note_id: str) -> str:
    return NOTE_TAG_PREFIX + note_id


class NoteService:
    def __init__(self, settings: Settings, index: NoteIndex, ingest: IngestService) -> None:
        settings.notes_db_path.parent.mkdir(parents=True, exist_ok=True)
        self.store = NoteStore(settings.notes_db_path)
        self.model = settings.gemini_embedding_model
        self.index = index
        self.ingest = ingest
        self.logger = get_logger("notestudy.notes", settings.log_level)
        self.locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)  # indexing and deletion
        # Questions and history use their own lock so a long indexing job does not block asking.
        self.ask_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        self.legacy_lock = asyncio.Lock()

    def require(self, note_id: str, *, allow_deleting: bool = False) -> NoteSummary:
        notes = self.store.list_notes(self.model, note_id)
        if not notes:
            raise HTTPException(404, "Không tìm thấy NoteStudy.")
        if notes[0].deleting and not allow_deleting:
            raise HTTPException(409, "NoteStudy đang chờ xóa.")
        return notes[0]

    async def ensure_legacy(self, note_id: str) -> None:
        if note_id != LEGACY_NOTE_ID or self.store.legacy_imported():
            return
        async with self.legacy_lock:
            if not self.store.legacy_imported():
                docs = await self.index.adopt_legacy_documents(note_tag(note_id), NOTE_TAG_PREFIX)
                self.store.record_legacy(docs)

    async def enqueue(self, note_id: str, filename: str, content: bytes, *,
                      title: str | None = None, tags: list[str] | None = None) -> NoteUpload:
        self.require(note_id)
        await self.ensure_legacy(note_id)
        self.require(note_id)
        doc_id = self.ingest.document_id(content, filename, None if note_id == LEGACY_NOTE_ID else note_id)
        safe_tags = [tag for tag in (tags or []) if not tag.startswith(NOTE_TAG_PREFIX)]
        upload_id = self.store.enqueue(
            note_id, doc_id, self.model, filename, content, title, [*safe_tags, note_tag(note_id)]
        )
        upload = self.store.get_upload(note_id, upload_id)
        assert upload is not None
        return upload

    async def process(self, note_id: str, upload_id: str, *, report_error: bool = False) -> IngestResult | None:
        async with self.locks[note_id]:
            notes = self.store.list_notes(self.model, note_id)
            if not notes or notes[0].deleting:
                return None
            row = self.store.start_upload(note_id, upload_id)
            if row is None:
                return None
            try:
                result = await self.ingest.ingest_document(
                    content=row["content"], filename=row["filename"], title=row["title"],
                    tags=json.loads(row["tags"]), note_id=None if note_id == LEGACY_NOTE_ID else note_id,
                )
            except Exception as error:
                self.logger.warning("note_index_failed type=%s", type(error).__name__)
                message = error.user_message if isinstance(error, NoteStudyError) else "Không lập được chỉ mục cho tài liệu."
                self.store.finish_upload(upload_id, error=message)
                if report_error:
                    raise
                return None
            self.store.finish_upload(upload_id, document=result.document)
            return result

    async def recover_pending(self) -> None:
        for note_id, upload_id in self.store.pending_uploads(self.model):
            await self.process(note_id, upload_id)

    async def delete(self, note_id: str) -> None:
        self.require(note_id, allow_deleting=True)
        async with self.locks[note_id], self.ask_locks[note_id]:
            self.require(note_id, allow_deleting=True)
            await self.ensure_legacy(note_id)
            self.store.mark_deleting(note_id)
            await self.index.delete_note_documents(note_tag(note_id))
            self.store.delete(note_id)

    async def delete_upload(self, note_id: str, upload_id: str) -> bool:
        async with self.locks[note_id], self.ask_locks[note_id]:
            self.require(note_id)
            doc_id = self.store.upload_doc_id(note_id, upload_id)
            if doc_id is None:
                return False
            await self.ensure_legacy(note_id)
            await self.index.delete_note_document(note_tag(note_id), doc_id)  # the index first, so a failure keeps the row to retry
            self.store.delete_upload(note_id, upload_id)
            return True

    def ready_documents(self, note_id: str) -> list[DocumentMetadata]:
        return [upload.document for upload in self.store.list_uploads(note_id, self.model)
                if upload.document is not None and upload.status == "ready"]

    def validate_doc(self, note_id: str, *doc_ids: str | None) -> None:
        ready = {doc.doc_id for doc in self.ready_documents(note_id)}
        if any(doc_id is not None and doc_id not in ready for doc_id in doc_ids):
            raise ValidationError("Tài liệu không thuộc NoteStudy này.", log_message="Document outside note scope")

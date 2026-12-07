"""Durable local notebooks, original uploads, and conversations for the single-user app."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from api.models import AskResponse, NoteExchange, NoteSummary, NoteUpload
from ingest.models import DocumentMetadata

LEGACY_NOTE_ID = "00000000-0000-0000-0000-000000000001"
NOTE_TAG_PREFIX = "notestudy-note:"


def note_tag(note_id: str) -> str:
    return NOTE_TAG_PREFIX + note_id


def timestamp() -> datetime:
    return datetime.now(timezone.utc)


class NoteStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS notes (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,
                    deleting INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS uploads (
                    id TEXT PRIMARY KEY, note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                    doc_id TEXT NOT NULL, embedding_model TEXT NOT NULL, filename TEXT NOT NULL,
                    created_at TEXT NOT NULL, status TEXT NOT NULL, error TEXT,
                    content BLOB, document TEXT, title TEXT, tags TEXT NOT NULL DEFAULT '[]',
                    UNIQUE (note_id, doc_id)
                );
                CREATE TABLE IF NOT EXISTS exchanges (
                    id INTEGER PRIMARY KEY, note_id TEXT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
                    question TEXT NOT NULL, asked_at TEXT NOT NULL, answered_at TEXT NOT NULL,
                    provider TEXT NOT NULL, answer TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS exchanges_note_id ON exchanges(note_id, id);
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY);
            """)
            if db.execute("INSERT OR IGNORE INTO settings VALUES ('initialized')").rowcount:
                db.execute(
                    "INSERT INTO notes (id, name, created_at) VALUES (?, ?, ?)",
                    (LEGACY_NOTE_ID, "Tài liệu hiện có", timestamp().isoformat()),
                )

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA secure_delete = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def list_notes(self, model: str, note_id: str | None = None) -> list[NoteSummary]:
        with self.connect() as db:
            rows = db.execute("""
                SELECT n.*, (SELECT count(*) FROM uploads u
                  WHERE u.note_id = n.id AND u.embedding_model = ? AND u.status = 'ready') AS file_count
                FROM notes n WHERE (? IS NULL OR n.id = ?) ORDER BY n.created_at DESC, n.id
            """, (model, note_id, note_id)).fetchall()
        return [NoteSummary.model_validate(dict(row)) for row in rows]

    def create(self, name: str) -> str:
        note_id = str(uuid4())
        with self.connect() as db:
            db.execute("INSERT INTO notes (id, name, created_at) VALUES (?, ?, ?)", (note_id, name, timestamp().isoformat()))
        return note_id

    def rename(self, note_id: str, name: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE notes SET name = ? WHERE id = ?", (name, note_id))

    def mark_deleting(self, note_id: str) -> None:
        with self.connect() as db:
            db.execute("UPDATE notes SET deleting = 1 WHERE id = ?", (note_id,))

    def delete(self, note_id: str) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM notes WHERE id = ?", (note_id,))

    def legacy_imported(self) -> bool:
        with self.connect() as db:
            return db.execute("SELECT 1 FROM settings WHERE key = 'legacy_imported'").fetchone() is not None

    def record_legacy(self, documents: list[tuple[DocumentMetadata, str]]) -> None:
        with self.connect() as db:
            db.executemany("""
                INSERT OR IGNORE INTO uploads (id, note_id, doc_id, embedding_model, filename, created_at, status, document)
                VALUES (?, ?, ?, ?, ?, ?, 'ready', ?)
            """, [
                (str(uuid4()), LEGACY_NOTE_ID, doc.doc_id, model, doc.filename,
                 (doc.uploaded_at or timestamp()).isoformat(), doc.model_dump_json())
                for doc, model in documents
            ])
            db.execute("INSERT OR IGNORE INTO settings VALUES ('legacy_imported')")

    def enqueue(self, note_id: str, doc_id: str, model: str, filename: str,
                content: bytes, title: str | None, tags: list[str]) -> str:
        with self.connect() as db:
            db.execute("""
                INSERT INTO uploads (id, note_id, doc_id, embedding_model, filename, created_at, status, content, title, tags)
                VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?)
                ON CONFLICT (note_id, doc_id) DO UPDATE SET
                    status = 'queued', error = NULL, content = excluded.content,
                    filename = excluded.filename, title = excluded.title, tags = excluded.tags
                WHERE uploads.status IN ('ready', 'error')
            """, (str(uuid4()), note_id, doc_id, model, filename, timestamp().isoformat(), content, title, json.dumps(tags)))
            return db.execute("SELECT id FROM uploads WHERE note_id = ? AND doc_id = ?", (note_id, doc_id)).fetchone()["id"]

    @staticmethod
    def _upload(row: sqlite3.Row) -> NoteUpload:
        data = dict(row)
        data["document"] = json.loads(data["document"]) if data["document"] else None
        return NoteUpload.model_validate(data)

    def list_uploads(self, note_id: str, model: str) -> list[NoteUpload]:
        with self.connect() as db:
            rows = db.execute("""
                SELECT id, filename, created_at, status, error, document FROM uploads
                WHERE note_id = ? AND embedding_model = ? ORDER BY created_at, id
            """, (note_id, model)).fetchall()
        return [self._upload(row) for row in rows]

    def get_upload(self, note_id: str, upload_id: str) -> NoteUpload | None:
        with self.connect() as db:
            row = db.execute("""
                SELECT id, filename, created_at, status, error, document FROM uploads WHERE note_id = ? AND id = ?
            """, (note_id, upload_id)).fetchone()
        return self._upload(row) if row else None

    def delete_upload(self, note_id: str, upload_id: str) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM uploads WHERE note_id = ? AND id = ?", (note_id, upload_id))

    def upload_doc_id(self, note_id: str, upload_id: str) -> str | None:
        with self.connect() as db:
            row = db.execute("SELECT doc_id FROM uploads WHERE note_id = ? AND id = ?", (note_id, upload_id)).fetchone()
        return row["doc_id"] if row else None

    def start_upload(self, note_id: str, upload_id: str) -> sqlite3.Row | None:
        with self.connect() as db:
            updated = db.execute("""
                UPDATE uploads SET status = 'indexing' WHERE note_id = ? AND id = ? AND status = 'queued'
            """, (note_id, upload_id)).rowcount
            if updated:
                return db.execute("SELECT * FROM uploads WHERE id = ?", (upload_id,)).fetchone()
        return None

    def finish_upload(self, upload_id: str, *, document: DocumentMetadata | None = None, error: str | None = None) -> None:
        with self.connect() as db:
            if document:
                db.execute("""
                    UPDATE uploads SET status = 'ready', filename = ?, document = ?, error = NULL WHERE id = ?
                """, (document.filename, document.model_dump_json(), upload_id))
            else:
                db.execute("UPDATE uploads SET status = 'error', error = ? WHERE id = ?", (error, upload_id))

    def retry_upload(self, note_id: str, upload_id: str, model: str) -> bool:
        with self.connect() as db:
            return bool(db.execute("""
                UPDATE uploads SET status = 'queued', error = NULL
                WHERE id = ? AND note_id = ? AND embedding_model = ? AND status = 'error' AND content IS NOT NULL
            """, (upload_id, note_id, model)).rowcount)

    def pending_uploads(self, model: str) -> list[tuple[str, str]]:
        with self.connect() as db:
            db.execute("UPDATE uploads SET status = 'queued' WHERE status = 'indexing' AND embedding_model = ?", (model,))
            rows = db.execute("""
                SELECT u.note_id, u.id FROM uploads u JOIN notes n ON n.id = u.note_id
                WHERE u.embedding_model = ? AND u.status = 'queued' AND n.deleting = 0
                ORDER BY u.created_at, u.id
            """, (model,)).fetchall()
        return [(row["note_id"], row["id"]) for row in rows]

    def exchanges(self, note_id: str) -> list[NoteExchange]:
        with self.connect() as db:
            rows = db.execute("SELECT * FROM exchanges WHERE note_id = ? ORDER BY id", (note_id,)).fetchall()
        return [NoteExchange(
            id=row["id"], question=row["question"], asked_at=row["asked_at"],
            answered_at=row["answered_at"], answer=AskResponse.model_validate_json(row["answer"]),
        ) for row in rows]

    def recent_turns(self, note_id: str, provider: str, limit: int) -> list[dict[str, str]]:
        with self.connect() as db:
            rows = db.execute("""
                SELECT question, answer FROM exchanges WHERE note_id = ? AND provider = ? ORDER BY id DESC LIMIT ?
            """, (note_id, provider, (limit + 1) // 2)).fetchall()
        turns = []
        for row in reversed(rows):
            turns.append({"role": "user", "content": row["question"]})
            answer = json.loads(row["answer"])["answer"]
            if answer:
                turns.append({"role": "assistant", "content": answer[:30_000]})
        return turns[-limit:] if limit else []

    def record_exchange(self, note_id: str, answer: AskResponse, asked_at: datetime) -> NoteExchange:
        answered_at = timestamp()
        with self.connect() as db:
            cursor = db.execute("""
                INSERT INTO exchanges (note_id, question, asked_at, answered_at, provider, answer)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (note_id, answer.question, asked_at.isoformat(), answered_at.isoformat(),
                  answer.chat_provider, answer.model_dump_json()))
        return NoteExchange(id=cursor.lastrowid, question=answer.question, asked_at=asked_at,
                            answered_at=answered_at, answer=answer)

    def clear_history(self, note_id: str) -> None:
        with self.connect() as db:
            db.execute("DELETE FROM exchanges WHERE note_id = ?", (note_id,))

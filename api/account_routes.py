"""Authenticated endpoints for private NoteStudy workspaces."""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath
from typing import Annotated, Callable
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, File, Header, HTTPException, Response, UploadFile
from fastapi.responses import StreamingResponse

from api.account_store import AccountIndex, AccountStore, publishable_key
from api.app import read_document_upload
from api.models import (AskResponse, NoteAskRequest, NoteDetail, NoteExchange, NoteName, NoteSummary, NoteUpload,
                        StudyEntry, StudyRequest)
from config.errors import NoteStudyError
from config.logging import get_logger
from config.settings import Settings
from graph.service import GraphService
from ingest.models import DocumentMetadata
from ingest.service import IngestService
from retrieval.interfaces import EmbeddingProvider
from retrieval.models import SearchFilters

# list_uploads requeues a job untouched for 15 minutes; a live job refreshes updated_at well before that.
_HEARTBEAT_SECONDS = 300
# Quizzes, decks and maps kept per note, newest first.
_STUDY_KEPT = 30
_STREAM_HEARTBEAT = 10


async def _answer_events(make_answer):
    queue = asyncio.Queue()

    async def run():
        try:
            exchange = await make_answer(queue.put_nowait)
            queue.put_nowait({"type": "done", "exchange": exchange.model_dump(mode="json")})
        except NoteStudyError as error:
            queue.put_nowait({"type": "error", "status": error.status_code, "text": error.user_message})
        except asyncio.TimeoutError:
            queue.put_nowait({"type": "error", "status": 504, "text": "Đã hết thời gian chờ câu trả lời."})
        except Exception as error:
            get_logger("notestudy.account").error("account_stream_failed type=%s", type(error).__name__)
            queue.put_nowait({"type": "error", "status": 500, "text": "Không thể hoàn tất câu trả lời."})

    task = asyncio.create_task(run())
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=_STREAM_HEARTBEAT)
            except asyncio.TimeoutError:
                yield "\n"
                continue
            yield json.dumps(event, ensure_ascii=False) + "\n"
            if event["type"] in ("done", "error"):
                break
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def note_tag(note_id: str) -> str:
    """The tag stored with every document of a note, used as a search filter."""
    return "notestudy-note:" + note_id


def timestamp() -> datetime:
    return datetime.now(timezone.utc)


def build_account_router(
    settings: Settings,
    embedder: EmbeddingProvider,
    graph_for: Callable[[str, AccountIndex], GraphService],
    *,
    client: httpx.AsyncClient | None = None,
) -> APIRouter:
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=settings.http_timeout_seconds)
    logger = get_logger("notestudy.account", settings.log_level)
    model = settings.gemini_embedding_model

    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            if owns_client:
                await http.aclose()

    router = APIRouter(lifespan=lifespan)

    async def session(authorization: Annotated[str | None, Header()] = None) -> AccountStore:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.casefold() != "bearer" or not token or any(char.isspace() for char in token):
            raise HTTPException(401, "Bạn cần đăng nhập để mở NoteStudy.")
        account = AccountStore(settings, http, token)
        await account.authenticate()
        return account

    @router.get("/auth/config")
    async def auth_config(response: Response):
        response.headers["Cache-Control"] = "no-store"
        return {"url": settings.supabase_url, "key": publishable_key(settings)}

    async def require_note(account: AccountStore, note_id: str, *, deleting: bool = False) -> dict:
        rows = await account.rows("ns_notes", id=f"eq.{note_id}", limit=1)
        if not rows:
            raise HTTPException(404, "Không tìm thấy NoteStudy.")
        if rows[0]["deleting"] and not deleting:
            raise HTTPException(409, "NoteStudy đang chờ xóa.")
        return rows[0]

    async def files(account: AccountStore, note_id: str, **filters: str) -> list[dict]:
        return await account.pages("ns_files", note_id=f"eq.{note_id}", embedding_model=f"eq.{model}",
                                   order="created_at.asc,id.asc", **filters)

    async def ready_documents(account: AccountStore, note_id: str, doc_id: str | None,
                              doc_ids: list[str] | None) -> list[DocumentMetadata]:
        """The note's indexed documents, narrowed to the chosen ones; a document of another note is an error."""
        documents = [DocumentMetadata.model_validate(row["document"]) for row in
                     await files(account, note_id, status="eq.ready") if row["document"]]
        chosen = {doc_id} if doc_id else set(doc_ids or [])
        if chosen - {doc.doc_id for doc in documents}:
            raise HTTPException(400, "Tài liệu không thuộc NoteStudy này.")
        if doc_ids and not doc_id:
            documents = [doc for doc in documents if doc.doc_id in chosen]
        return documents

    async def process_upload(account: AccountStore, note_id: str, upload_id: str) -> None:
        attempt = str(uuid4())
        where = {"id": f"eq.{upload_id}", "note_id": f"eq.{note_id}"}
        try:
            await require_note(account, note_id)
            rows = await account.write("PATCH", "ns_files", data={"status": "indexing", "attempt": attempt},
                                       params={**where, "status": "eq.queued"})
            if not rows:
                return
            row = rows[0]

            async def heartbeat() -> None:
                while True:
                    await asyncio.sleep(_HEARTBEAT_SECONDS)
                    try:  # any update fires the ns_touch_file trigger, which sets updated_at
                        await account.write("PATCH", "ns_files", data={"attempt": attempt},
                                            params={**where, "attempt": f"eq.{attempt}"})
                    except (NoteStudyError, HTTPException):
                        logger.warning("account_index_heartbeat_failed")

            alive = asyncio.create_task(heartbeat())
            try:
                content = await account.read_file(note_id, row["doc_id"])
                service = IngestService(settings=settings, repository=AccountIndex(account, note_id, attempt),
                                        embedder=embedder)
                await service.ingest_document(content=content, filename=row["filename"], note_id=note_id,
                                              tags=[note_tag(note_id)])
            finally:
                alive.cancel()
        except Exception as error:
            logger.warning("account_index_failed type=%s", type(error).__name__)
            message = error.user_message if isinstance(error, NoteStudyError) else "Không lập được chỉ mục cho tài liệu."
            try:
                await account.write("PATCH", "ns_files", data={"status": "error", "error": message, "attempt": None},
                                    params={**where, "attempt": f"eq.{attempt}"})
            except (NoteStudyError, HTTPException):
                logger.warning("account_upload_recovery_deferred")

    @router.get("/notes", response_model=list[NoteSummary])
    async def list_notes(account: AccountStore = Depends(session)):
        notes = await account.pages("ns_notes", order="updated_at.desc,id.asc")
        if not notes:
            return []
        ready_files = await account.pages("ns_files", select="note_id", status="eq.ready",
                                         embedding_model=f"eq.{model}", order="id.asc")
        counts = Counter(row["note_id"] for row in ready_files)
        return [NoteSummary(**note, file_count=counts[note["id"]]) for note in notes]

    @router.post("/notes", response_model=NoteSummary, status_code=201)
    async def create_note(request: NoteName, account: AccountStore = Depends(session)):
        rows = await account.write("POST", "ns_notes", data={"name": request.name})
        return NoteSummary(**rows[0], file_count=0)

    @router.get("/notes/{note_id}", response_model=NoteDetail)
    async def get_note(note_id: UUID, account: AccountStore = Depends(session)):
        key = str(note_id)
        note = await require_note(account, key)
        history = await account.pages("ns_exchanges", note_id=f"eq.{key}", order="id.asc")
        return NoteDetail(
            note=NoteSummary(**note, file_count=len(await files(account, key, status="eq.ready"))),
            history=[NoteExchange.model_validate(row) for row in history],
        )

    @router.patch("/notes/{note_id}", response_model=NoteSummary)
    async def rename_note(note_id: UUID, request: NoteName, account: AccountStore = Depends(session)):
        key = str(note_id)
        await require_note(account, key)
        rows = await account.write("PATCH", "ns_notes", data={"name": request.name},
                                   params={"id": f"eq.{key}", "deleting": "eq.false"})
        if not rows:
            raise HTTPException(409, "NoteStudy đang chờ xóa.")
        return NoteSummary(**rows[0], file_count=len(await files(account, key, status="eq.ready")))

    @router.delete("/notes/{note_id}", status_code=204)
    async def delete_note(note_id: UUID, account: AccountStore = Depends(session)):
        key = str(note_id)
        await require_note(account, key, deleting=True)
        await account.write("PATCH", "ns_notes", data={"deleting": True}, params={"id": f"eq.{key}"})
        await account.remove_note_files(key)
        await account.write("DELETE", "ns_notes", params={"id": f"eq.{key}", "deleting": "eq.true"})
        return Response(status_code=204)

    @router.get("/notes/{note_id}/uploads", response_model=list[NoteUpload])
    async def list_uploads(note_id: UUID, background: BackgroundTasks, account: AccountStore = Depends(session)):
        key = str(note_id)
        await require_note(account, key)
        stale_before = (timestamp() - timedelta(minutes=15)).isoformat()
        await account.write("PATCH", "ns_files", data={"status": "queued", "attempt": None},
                            params={"note_id": f"eq.{key}", "embedding_model": f"eq.{model}",
                                    "status": "eq.indexing", "updated_at": f"lt.{stale_before}"})
        rows = await files(account, key)
        for row in rows:
            if row["status"] == "queued":
                background.add_task(process_upload, account, key, row["id"])
        return rows

    @router.post("/notes/{note_id}/uploads", response_model=NoteUpload, status_code=202)
    async def upload(note_id: UUID, file: Annotated[UploadFile, File()], background: BackgroundTasks,
                     account: AccountStore = Depends(session)):
        key = str(note_id)
        await require_note(account, key)
        name, content = await read_document_upload(file, settings)
        filename = PurePosixPath(name.replace("\\", "/")).name.strip()
        ingest = IngestService(settings=settings, repository=AccountIndex(account, key), embedder=embedder)
        doc_id = ingest.document_id(content, filename, key)
        existing = await files(account, key, doc_id=f"eq.{doc_id}")
        if existing:
            row = existing[0]
            if row["status"] == "ready":  # an index made by an older chunker is rebuilt in place
                prior = (row["document"] or {}).get("chunking_version")
                if prior != ingest.chunking_version(filename):
                    updated = await account.write("PATCH", "ns_files", data={"status": "queued", "attempt": None},
                                                  params={"note_id": f"eq.{key}", "id": f"eq.{row['id']}",
                                                          "status": "eq.ready", "document->>chunking_version":
                                                          f"eq.{prior}" if prior is not None else "is.null"})
                    if not updated:
                        updated = await files(account, key, id=f"eq.{row['id']}")
                    if not updated:
                        raise HTTPException(409, "Tệp vừa được xóa. Hãy tải lại.")
                    row = updated[0]
            if row["status"] == "queued":
                background.add_task(process_upload, account, key, row["id"])
            return row
        await account.save_file(key, doc_id, content)
        rows = await account.write("POST", "ns_files",
                                   data={"note_id": key, "doc_id": doc_id, "filename": filename, "embedding_model": model},
                                   params={"on_conflict": "user_id,note_id,doc_id"}, ignore_duplicate=True)
        row = rows[0] if rows else (await files(account, key, doc_id=f"eq.{doc_id}"))[0]
        if row["status"] == "queued":
            background.add_task(process_upload, account, key, row["id"])
        return row

    @router.post("/notes/{note_id}/uploads/{upload_id}/retry", response_model=NoteUpload, status_code=202)
    async def retry_upload(note_id: UUID, upload_id: UUID, background: BackgroundTasks,
                           account: AccountStore = Depends(session)):
        key = str(note_id)
        await require_note(account, key)
        existing = await files(account, key, id=f"eq.{upload_id}")
        if not existing:
            raise HTTPException(404, "Không tìm thấy tệp trong NoteStudy này.")
        rows = await account.write("PATCH", "ns_files", data={"status": "queued", "error": None},
                                   params={"id": f"eq.{upload_id}", "note_id": f"eq.{key}", "status": "eq.error"})
        if not rows:
            raise HTTPException(409, "Chưa thể thử lại tệp này.")
        background.add_task(process_upload, account, key, str(upload_id))
        return rows[0]

    @router.delete("/notes/{note_id}/uploads/{upload_id}", status_code=204)
    async def delete_upload(note_id: UUID, upload_id: UUID, account: AccountStore = Depends(session)):
        key = str(note_id)
        await require_note(account, key)
        existing = await files(account, key, id=f"eq.{upload_id}")
        if not existing:
            raise HTTPException(404, "Không tìm thấy tệp trong NoteStudy này.")
        # The row goes first and takes its chunks with it (foreign key); a Storage object left behind only costs space.
        await account.write("DELETE", "ns_files", params={"id": f"eq.{upload_id}", "note_id": f"eq.{key}"})
        await account.write("PATCH", "ns_notes", data={"updated_at": timestamp().isoformat()}, params={"id": f"eq.{key}"})
        try:
            await account.remove_file(key, existing[0]["doc_id"])
        except NoteStudyError:
            logger.warning("account_file_storage_cleanup_failed")
        return Response(status_code=204)

    @router.post("/notes/{note_id}/ask", response_model=NoteExchange)
    async def ask(note_id: UUID, request: NoteAskRequest, account: AccountStore = Depends(session),
                  stream: bool = False):
        key = str(note_id)
        asked_at = timestamp()
        await require_note(account, key)
        question = request.question.strip()
        if not question:
            raise HTTPException(400, "Nội dung câu hỏi không được để trống.")
        documents = await ready_documents(account, key, request.doc_id, request.doc_ids)
        turns = []
        if settings.max_history_turns:
            # Any provider's earlier turns count: switching Gemini/Ollama must not cut the conversation.
            rows = await account.rows("ns_exchanges", note_id=f"eq.{key}",
                                      order="id.desc", limit=(settings.max_history_turns + 1) // 2)
            for row in reversed(rows):
                turns.append({"role": "user", "content": row["question"]})
                if row["answer"]["answer"]:
                    turns.append({"role": "assistant", "content": row["answer"]["answer"][:30_000]})
        graph = graph_for(request.chat_provider, AccountIndex(account, key))

        async def make_answer(emit=None) -> NoteExchange:
            def progress(label: str):
                emit({"type": "stage", "text": label})

            result = await graph.run(
                question=question, history=turns[-settings.max_history_turns:], documents=documents,
                thinking=request.thinking, filters=SearchFilters(doc_id=request.doc_id, doc_ids=request.doc_ids, tags=[note_tag(key)]),
                **({"progress": progress} if emit else {}),
            )
            answer = AskResponse.model_validate({**result, "chat_provider": request.chat_provider})
            if emit:
                for claim in answer.claims:
                    emit({"type": "part", "text": f"{claim.text} {claim.inline_tag}".strip()})
                if not answer.claims:
                    emit({"type": "part", "text": answer.answer})
                progress("Đang lưu câu trả lời")
            try:
                rows = await account.write("POST", "ns_exchanges", data={
                    "note_id": key, "question": question, "provider": request.chat_provider,
                    "asked_at": asked_at.isoformat(), "answer": answer.model_dump(mode="json"),
                })
                if rows:
                    return NoteExchange.model_validate(rows[0])
            except (NoteStudyError, HTTPException, ValueError):
                # A failed insert, including a 401 or malformed response, cannot invalidate the answer.
                pass
            logger.warning("account_ask_save_failed")
            return NoteExchange(id=0, question=question, asked_at=asked_at, answered_at=timestamp(), answer=answer)

        if not stream:
            return await make_answer()
        return StreamingResponse(_answer_events(make_answer), media_type="application/x-ndjson",
                                 headers={"X-Accel-Buffering": "no", "Cache-Control": "no-store"})

    @router.get("/notes/{note_id}/study", response_model=list[StudyEntry])
    async def list_study(note_id: UUID, account: AccountStore = Depends(session)):
        key = str(note_id)
        await require_note(account, key)
        return await account.rows("ns_study", note_id=f"eq.{key}", order="id.desc", limit=_STUDY_KEPT)

    @router.delete("/notes/{note_id}/study/{entry_id}", status_code=204)
    async def delete_study(note_id: UUID, entry_id: int, account: AccountStore = Depends(session)):
        key = str(note_id)
        await require_note(account, key)
        await account.write("DELETE", "ns_study", params={"id": f"eq.{entry_id}", "note_id": f"eq.{key}"})
        return Response(status_code=204)

    @router.post("/notes/{note_id}/study", response_model=StudyEntry)
    async def study(note_id: UUID, request: StudyRequest, account: AccountStore = Depends(session)):
        key = str(note_id)
        await require_note(account, key)
        documents = await ready_documents(account, key, None, request.doc_ids)
        if not documents:
            raise HTTPException(400, "Hãy thêm và chọn ít nhất một tài liệu để tạo bài ôn tập.")
        graph = graph_for(request.chat_provider, AccountIndex(account, key))
        # The earlier items of this kind: "make again" must not repeat them. Best effort: history that cannot be
        # read only means no steering.
        try:
            earlier = await account.rows("ns_study", select="result", note_id=f"eq.{key}", kind=f"eq.{request.kind}",
                                         order="id.desc", limit=2)
        except NoteStudyError:
            earlier = []
        results = [row.get("result") or {} for row in earlier]
        avoid = [item.get("question", "") for result in results for item in result.get("quiz", [])] + [
            item.get("front", "") for result in results for item in result.get("cards", [])]
        avoid = [text for text in avoid if text]
        result = await graph.study(kind=request.kind, count=request.count, filters=SearchFilters(tags=[note_tag(key)]),
                                   doc_ids=[doc.doc_id for doc in documents], avoid=avoid)
        try:
            rows = await account.write("POST", "ns_study", data={
                "note_id": key, "kind": result.kind, "result": result.model_dump(mode="json")})
        except (NoteStudyError, HTTPException):
            # The made material is still worth showing, also after a 401; id 0 tells the page it was not saved.
            logger.warning("account_study_save_failed")
            return StudyEntry(id=0, created_at=timestamp(), result=result)
        try:
            # A cleanup failure must not hide the id of the saved entry.
            old = await account.rows("ns_study", select="id", note_id=f"eq.{key}", order="id.desc",
                                     offset=_STUDY_KEPT, limit=100)
            if old:
                await account.write("DELETE", "ns_study", params={"id": "in.(" + ",".join(str(row["id"]) for row in old) + ")"})
        except (NoteStudyError, HTTPException):
            logger.warning("account_study_prune_failed")
        return rows[0]

    @router.delete("/notes/{note_id}/history", status_code=204)
    async def clear_history(note_id: UUID, account: AccountStore = Depends(session)):
        key = str(note_id)
        await require_note(account, key)
        await account.write("DELETE", "ns_exchanges", params={"note_id": f"eq.{key}"})
        return Response(status_code=204)

    return router

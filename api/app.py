"""FastAPI application factory and REST endpoints for NoteStudy."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from api.models import (
    AskRequest,
    AskResponse,
    DocumentsListResponse,
    ErrorResponse,
    IngestResponse,
    NoteAskRequest,
    NoteDetail,
    NoteExchange,
    NoteName,
    NoteSummary,
    NoteUpload,
)
from api.note_service import NoteService, note_tag
from api.note_store import LEGACY_NOTE_ID, timestamp
from config.errors import (
    ConfigurationError,
    ExternalServiceError,
    NoteStudyError,
    ValidationError,
)
from config.logging import get_logger
from config.settings import Settings, get_settings
from graph.service import GraphService
from ingest.document_extractor import require_supported_document
from ingest.models import DocumentMetadata
from ingest.service import IngestService
from retrieval.interfaces import DocumentRepository
from retrieval.models import SearchFilters

_FRONTEND_DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


async def read_document_upload(file: UploadFile, settings: Settings) -> tuple[str, bytes]:
    filename = file.filename or "tai_lieu.pdf"
    try:
        require_supported_document(filename)
        content = await file.read(settings.max_upload_bytes + 1)
    finally:
        await file.close()
    if len(content) > settings.max_upload_bytes:
        limit = settings.max_upload_bytes // (1024 * 1024)
        raise ValidationError(f"Tệp vượt quá giới hạn {limit} MB.", log_message="Document upload exceeded max_upload_bytes", status_code=413)
    return filename, content


def create_app(
    *,
    settings: Settings | None = None,
    ingest_service: IngestService | None = None,
    graph_service: GraphService | None = None,
    ollama_graph_service: GraphService | None = None,
    repository: DocumentRepository | None = None,
    notes: NoteService | None = None,
    account_router: APIRouter | None = None,
) -> FastAPI:
    """Create and configure the NoteStudy FastAPI application with dependency injection."""
    app_settings = settings or get_settings()
    logger = get_logger("notestudy.api", app_settings.log_level)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        recovery = asyncio.create_task(notes.recover_pending()) if notes is not None else None
        try:
            yield
        finally:
            if recovery is not None:
                recovery.cancel()
                with suppress(asyncio.CancelledError):
                    await recovery

    app = FastAPI(
        title="NoteStudy API",
        description="Hỏi đáp tài liệu PDF, Word và PowerPoint bằng tiếng Việt với trích dẫn.",
        version="0.1.0",
        docs_url="/docs",
        redoc_url=None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def require_same_origin_for_browser_writes(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method in {"POST", "PATCH", "PUT", "DELETE"} and origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse(
                status_code=403,
                content={"detail": "Yêu cầu gửi từ một trang web khác đã bị từ chối.", "status_code": 403},
            )
        response = await call_next(request)
        if account_router is not None and request.url.path.startswith("/notes"):
            response.headers["Cache-Control"] = "private, no-store"
        return response

    # Attach injected or lazy dependencies to application state
    app.state.settings = app_settings
    app.state.ingest_service = ingest_service
    app.state.graph_service = graph_service
    app.state.repository = repository

    # Global Vietnamese error handlers
    @app.exception_handler(NoteStudyError)
    async def handle_notestudy_error(request: Request, exc: NoteStudyError) -> JSONResponse:
        logger.warning(
            "handled_notestudy_error status=%d log_message='%s'",
            exc.status_code,
            exc.log_message,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.user_message, "status_code": exc.status_code},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_pydantic_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        logger.warning("request_validation_error errors_count=%d", len(exc.errors()))
        first_error = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(loc) for loc in first_error.get("loc", [])[1:])
        detail = f"Dữ liệu gửi lên không hợp lệ ở trường «{field}»." if field else "Dữ liệu gửi lên không hợp lệ."
        return JSONResponse(
            status_code=400,
            content={
                "detail": detail,
                "status_code": 400,
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_exception(request: Request, exc: Exception) -> JSONResponse:
        logger.error("unexpected_server_error type=%s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={
                "detail": "Đã xảy ra lỗi nội bộ hệ thống. Vui lòng thử lại sau.",
                "status_code": 500,
            },
        )

    @app.get("/", include_in_schema=False)
    async def serve_ui() -> FileResponse:
        """Serve the single-page Vietnamese NoteStudy workspace UI."""
        index = _FRONTEND_DIST / "index.html"
        if not index.is_file():
            raise HTTPException(status_code=404, detail="Chưa có bản build giao diện. Chạy npm run build trong frontend.")
        return FileResponse(index, media_type="text/html")

    assets = _FRONTEND_DIST / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="frontend-assets")

    if account_router is not None:
        app.include_router(account_router)
        return app

    @app.get("/auth/config")
    async def local_auth_config():
        return {"mode": "local"}

    @app.post(
        "/ingest",
        response_model=IngestResponse,
        summary="Tải lên và lập chỉ mục PDF, DOCX hoặc PPTX",
        responses={400: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
    )
    async def ingest_document(
        file: Annotated[UploadFile, File(description="Tệp PDF, DOCX hoặc PPTX cần lập chỉ mục")],
        title: Annotated[str | None, Form(description="Tiêu đề tài liệu")] = None,
        tags: Annotated[str | None, Form(description="Thẻ phân loại, cách nhau bằng dấu phẩy")] = None,
    ) -> IngestResponse:
        svc: IngestService | None = app.state.ingest_service
        if svc is None:
            raise ConfigurationError(
                "Dịch vụ lập chỉ mục chưa được khởi tạo trên máy chủ.",
                log_message="IngestService not configured on app.state",
            )

        filename, content = await read_document_upload(file, app_settings)
        tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else None
        if notes is None:
            result = await svc.ingest_document(content=content, filename=filename, title=title, tags=tag_list)
        else:
            upload = await notes.enqueue(LEGACY_NOTE_ID, filename, content, title=title, tags=tag_list)
            result = await notes.process(LEGACY_NOTE_ID, upload.id, report_error=True)
            if result is None:
                finished = notes.store.get_upload(LEGACY_NOTE_ID, upload.id)
                if finished is not None and finished.status == "ready" and finished.document is not None:
                    return IngestResponse(status="duplicate", is_duplicate=True, message="Tài liệu đã lập chỉ mục.", document=finished.document)
                raise HTTPException(409, "Tài liệu chưa hoàn tất lập chỉ mục.")

        return IngestResponse(
            status=result.status,
            is_duplicate=result.is_duplicate,
            message=result.message,
            document=result.document,
        )

    async def generate_answer(request: AskRequest, documents: list[DocumentMetadata] | None = None) -> AskResponse:
        cleaned_q = request.question.strip()
        if not cleaned_q:
            raise ValidationError(
                "Nội dung câu hỏi không được để trống.",
                log_message="Empty question rejected",
            )

        graph: GraphService | None = app.state.graph_service
        if request.chat_provider == "ollama":
            graph = ollama_graph_service
            if graph is None:
                raise ExternalServiceError(
                    "Máy chủ chưa cấu hình dịch vụ hỏi đáp Ollama.",
                    log_message="Ollama graph is not configured",
                    status_code=503,
                )
        if graph is None:
            raise ConfigurationError(
                "Dịch vụ hỏi đáp LangGraph chưa được khởi tạo trên máy chủ.",
                log_message="GraphService not configured on app.state",
            )
        logger.info("ask_chat_provider provider=%s", request.chat_provider)
        res = await graph.run(
            question=cleaned_q,
            history=[turn.model_dump() for turn in request.history],
            filters=request.filters,
            documents=documents,
        )

        return AskResponse.model_validate({**res, "chat_provider": request.chat_provider})

    async def answer_in_note(note_service: NoteService, note_id: str, request: NoteAskRequest,
                             filename: str | None = None) -> NoteExchange:
        note_service.require(note_id)
        asked_at = timestamp()
        async with note_service.ask_locks[note_id]:
            note_service.require(note_id)
            await note_service.ensure_legacy(note_id)
            note_service.validate_doc(note_id, request.doc_id, *(request.doc_ids or []))
            history = note_service.store.recent_turns(note_id, request.chat_provider, app_settings.max_history_turns)
            ask = AskRequest(
                question=request.question, chat_provider=request.chat_provider, history=history,
                filters=SearchFilters(doc_id=request.doc_id, doc_ids=request.doc_ids, filename=filename,
                                      tags=[note_tag(note_id)]),
            )
            documents = note_service.ready_documents(note_id) if not (request.doc_id or filename) else None
            if documents is not None and request.doc_ids:
                documents = [doc for doc in documents if doc.doc_id in request.doc_ids]
            answer = await generate_answer(ask, documents=documents)
            return note_service.store.record_exchange(note_id, answer, asked_at)

    @app.post(
        "/ask",
        response_model=AskResponse,
        summary="Đặt câu hỏi và nhận câu trả lời có trích dẫn nguồn",
        responses={code: {"model": ErrorResponse} for code in (400, 500, 502, 503, 504)},
    )
    async def ask_question(request: AskRequest) -> AskResponse:
        if notes is None:
            return await generate_answer(request)
        filters = request.filters or SearchFilters()
        exchange = await answer_in_note(notes, LEGACY_NOTE_ID, NoteAskRequest(
            question=request.question, chat_provider=request.chat_provider, doc_id=filters.doc_id,
        ), filters.filename)
        return exchange.answer

    @app.get(
        "/documents",
        response_model=DocumentsListResponse,
        summary="Liệt kê các tài liệu đã lập chỉ mục",
    )
    async def list_documents() -> DocumentsListResponse:
        if notes is not None:
            notes.require(LEGACY_NOTE_ID)
            await notes.ensure_legacy(LEGACY_NOTE_ID)
            docs = notes.ready_documents(LEGACY_NOTE_ID)
            return DocumentsListResponse(documents=docs, total=len(docs))
        repo: DocumentRepository | None = app.state.repository
        if repo is None:
            return DocumentsListResponse(documents=[], total=0)

        docs = await repo.list_documents()
        return DocumentsListResponse(documents=docs, total=len(docs))

    def note_service() -> NoteService:
        if notes is None:
            raise ConfigurationError("Kho NoteStudy chưa được khởi tạo.", log_message="NoteService not configured")
        return notes

    @app.get("/notes", response_model=list[NoteSummary])
    async def list_notes() -> list[NoteSummary]:
        svc = note_service()
        if svc.store.list_notes(svc.model, LEGACY_NOTE_ID):
            try:
                await svc.ensure_legacy(LEGACY_NOTE_ID)
            except NoteStudyError:
                logger.warning("legacy_note_import_deferred")
        return svc.store.list_notes(svc.model)

    @app.post("/notes", response_model=NoteSummary, status_code=201)
    async def create_note(request: NoteName) -> NoteSummary:
        svc = note_service()
        return svc.require(svc.store.create(request.name))

    @app.get("/notes/{note_id}", response_model=NoteDetail)
    async def get_note(note_id: UUID) -> NoteDetail:
        svc = note_service()
        key = str(note_id)
        return NoteDetail(note=svc.require(key), history=svc.store.exchanges(key))

    @app.patch("/notes/{note_id}", response_model=NoteSummary)
    async def rename_note(note_id: UUID, request: NoteName) -> NoteSummary:
        svc = note_service()
        key = str(note_id)
        svc.require(key)
        svc.store.rename(key, request.name)
        return svc.require(key)

    @app.delete("/notes/{note_id}", status_code=204)
    async def delete_note(note_id: UUID) -> Response:
        await note_service().delete(str(note_id))
        return Response(status_code=204)

    @app.get("/notes/{note_id}/uploads", response_model=list[NoteUpload])
    async def note_uploads(note_id: UUID) -> list[NoteUpload]:
        svc = note_service()
        key = str(note_id)
        svc.require(key)
        await svc.ensure_legacy(key)
        svc.require(key)
        return svc.store.list_uploads(key, svc.model)

    @app.post("/notes/{note_id}/uploads", response_model=NoteUpload, status_code=202)
    async def upload_to_note(
        note_id: UUID, file: Annotated[UploadFile, File()], background: BackgroundTasks,
    ) -> NoteUpload:
        svc = note_service()
        key = str(note_id)
        filename, content = await read_document_upload(file, app_settings)
        upload = await svc.enqueue(key, filename, content)
        background.add_task(svc.process, key, upload.id)
        return upload

    @app.post("/notes/{note_id}/uploads/{upload_id}/retry", response_model=NoteUpload, status_code=202)
    async def retry_note_upload(note_id: UUID, upload_id: UUID, background: BackgroundTasks) -> NoteUpload:
        svc = note_service()
        key, job = str(note_id), str(upload_id)
        svc.require(key)
        if svc.store.get_upload(key, job) is None:
            raise HTTPException(404, "Không tìm thấy tệp trong NoteStudy này.")
        if not svc.store.retry_upload(key, job, svc.model):
            raise HTTPException(409, "Chưa thể thử lại tệp này.")
        background.add_task(svc.process, key, job)
        upload = svc.store.get_upload(key, job)
        assert upload is not None
        return upload

    @app.delete("/notes/{note_id}/uploads/{upload_id}", status_code=204)
    async def delete_note_upload(note_id: UUID, upload_id: UUID) -> Response:
        if not await note_service().delete_upload(str(note_id), str(upload_id)):
            raise HTTPException(404, "Không tìm thấy tệp trong NoteStudy này.")
        return Response(status_code=204)

    @app.post("/notes/{note_id}/ask", response_model=NoteExchange)
    async def ask_note(note_id: UUID, request: NoteAskRequest) -> NoteExchange:
        return await answer_in_note(note_service(), str(note_id), request)

    @app.delete("/notes/{note_id}/history", status_code=204)
    async def clear_note_history(note_id: UUID) -> Response:
        svc = note_service()
        key = str(note_id)
        svc.require(key)
        async with svc.ask_locks[key]:
            svc.require(key)
            svc.store.clear_history(key)
        return Response(status_code=204)

    return app

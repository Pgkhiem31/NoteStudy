"""FastAPI application factory: error handling, the built web UI and the account routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from config.errors import NoteStudyError, ValidationError
from config.logging import get_logger
from config.settings import Settings, get_settings
from ingest.document_extractor import require_supported_document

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


def effective_origin(request: Request, *, trust_proxy_headers: bool = False) -> str:
    """Public origin of this request, honoring reverse-proxy headers only when explicitly configured."""
    if trust_proxy_headers:
        proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
        host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
        if proto in {"http", "https"} and host and not any(ch.isspace() or ch in "/\\@" for ch in host):
            return f"{proto}://{host}"
    return str(request.base_url).rstrip("/")


def create_app(*, settings: Settings | None = None, account_router: APIRouter) -> FastAPI:
    """Create the NoteStudy app around the account routes."""
    app_settings = settings or get_settings()
    logger = get_logger("notestudy.api", app_settings.log_level)

    app = FastAPI(
        title="NoteStudy API",
        description="Hỏi đáp tài liệu PDF, Word và PowerPoint bằng tiếng Việt với trích dẫn.",
        version="0.1.0",
        docs_url="/docs" if app_settings.enable_docs else None,
        redoc_url=None,
    )

    @app.middleware("http")
    async def require_same_origin_for_browser_writes(request: Request, call_next):
        origin = request.headers.get("origin")
        expected = effective_origin(request, trust_proxy_headers=app_settings.trust_proxy_headers)
        if request.method in {"POST", "PATCH", "PUT", "DELETE"} and origin and origin != expected:
            return JSONResponse(
                status_code=403,
                content={"detail": "Yêu cầu gửi từ một trang web khác đã bị từ chối.", "status_code": 403},
            )
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.url.path.startswith(("/notes", "/mail")):
            response.headers["Cache-Control"] = "private, no-store"
        return response

    app.state.settings = app_settings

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

    @app.get("/health", include_in_schema=False)
    async def health() -> dict[str, object]:
        """Liveness & non-secret configuration status check."""
        return {
            "status": "ok",
            "supabase_configured": bool(app_settings.supabase_url and app_settings.supabase_publishable_key),
            "mail_configured": bool(app_settings.google_client_id and app_settings.google_client_secret),
        }

    @app.get("/", include_in_schema=False)
    async def serve_ui() -> FileResponse:
        """Serve the single-page Vietnamese NoteStudy workspace UI."""
        index = _FRONTEND_DIST / "index.html"
        if not index.is_file():
            raise HTTPException(status_code=404, detail="Chưa có bản build giao diện. Chạy npm run build trong frontend.")
        return FileResponse(index, media_type="text/html")

    # NoteStudy legal pages (public, no authentication).
    @app.get("/privacy", include_in_schema=False)
    async def serve_privacy() -> FileResponse:
        page = _FRONTEND_DIST / "privacy.html"
        if not page.is_file():
            raise HTTPException(status_code=404, detail="Chưa có trang chính sách bảo mật.")
        return FileResponse(page, media_type="text/html")

    @app.get("/terms", include_in_schema=False)
    async def serve_terms() -> FileResponse:
        page = _FRONTEND_DIST / "terms.html"
        if not page.is_file():
            raise HTTPException(status_code=404, detail="Chưa có trang điều khoản.")
        return FileResponse(page, media_type="text/html")

    assets = _FRONTEND_DIST / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="frontend-assets")

    app.include_router(account_router)
    return app

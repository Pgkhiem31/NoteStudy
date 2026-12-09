"""Study mailbox: the student connects a Gmail of their choice; school mail is read, explained and asked about."""

from __future__ import annotations

import asyncio
import base64
import html
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr
from typing import Annotated, Literal
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from api.account_store import AccountStore
from config.errors import ExternalServiceError, NoteStudyError
from config.logging import get_logger
from config.settings import Settings
from graph.mail import MailDraft, MailTask, MailText, answer_mail_question, read_mail
from retrieval.interfaces import StructuredChatProvider
from retrieval.models import SMALL_MODEL_OVERVIEW

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
DEFAULT_SENDERS = ["edu", "edu.vn", "classroom.google.com", "instructure.com"]
_SYNC_BATCH = 10  # emails read per sync request, so one request stays within a minute even on the local model
_SYNC_DAYS = 60
_BODY_CHARS = 8_000
_SENDER = re.compile(r"^[a-z0-9@._+-]{2,80}$")
_ACCOUNT_COLUMNS = "email,senders,synced_at"
_MAIL_COLUMNS = "id,gmail_id,sender,subject,sent_at,attachments,category,course,summary,tasks"


class MailConnect(BaseModel):
    code: str = Field(min_length=1, max_length=2_000)
    redirect_uri: str = Field(min_length=1, max_length=300)


class MailSenders(BaseModel):
    senders: list[str] = Field(min_length=1, max_length=20)

    @field_validator("senders")
    @classmethod
    def _clean(cls, senders: list[str]) -> list[str]:
        cleaned = list(dict.fromkeys(sender.strip().lower() for sender in senders if sender.strip()))
        if not cleaned or not all(_SENDER.match(sender) for sender in cleaned):
            raise ValueError("A sender is an address or a domain")
        return cleaned


class MailSync(BaseModel):
    chat_provider: Literal["gemini", "ollama"] = "gemini"


class MailTasks(BaseModel):
    tasks: list[MailTask] = Field(max_length=12)


class MailAsk(BaseModel):
    question: str = Field(min_length=1, max_length=1_000)
    chat_provider: Literal["gemini", "ollama"] = "gemini"


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")


def _strip_html(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h\d)>", "\n", markup)
    return html.unescape(re.sub(r"<[^>]+>", " ", markup))


def parse_message(message: dict) -> MailText:
    """Sender, subject, date, readable text and attachment names of a Gmail API message (format=full)."""
    payload = message.get("payload") or {}
    headers = {header["name"].lower(): header["value"] for header in payload.get("headers") or []}
    plain, markup, files = [], [], []
    stack = [payload]
    while stack:
        part = stack.pop()
        stack.extend(reversed(part.get("parts") or []))
        if part.get("filename"):
            files.append(part["filename"])
            continue
        data = (part.get("body") or {}).get("data")
        if data and part.get("mimeType") == "text/plain":
            plain.append(_decode(data))
        elif data and part.get("mimeType") == "text/html":
            markup.append(_decode(data))
    text = "\n".join(plain) or _strip_html("\n".join(markup))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    body = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    name, address = parseaddr(headers.get("from", ""))
    return MailText(
        gmail_id=message["id"],
        sender=f"{name} <{address}>" if name else address or "(không rõ)",
        subject=" ".join(headers.get("subject", "").split()) or "(không có tiêu đề)",
        sent_at=datetime.fromtimestamp(int(message.get("internalDate", 0)) / 1000, tz=timezone.utc),
        body=(body or message.get("snippet", ""))[:_BODY_CHARS],
        attachments=files[:20],
    )


def build_mail_router(settings: Settings, providers: dict[str, StructuredChatProvider], *,
                      client: httpx.AsyncClient | None = None) -> APIRouter:
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=settings.http_timeout_seconds)
    logger = get_logger("notestudy.mail", settings.log_level)

    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            if owns_client:
                await http.aclose()

    router = APIRouter(prefix="/mail", lifespan=lifespan)

    async def session(authorization: Annotated[str | None, Header()] = None) -> AccountStore:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.casefold() != "bearer" or not token or any(char.isspace() for char in token):
            raise HTTPException(401, "Bạn cần đăng nhập để mở NoteStudy.")
        account = AccountStore(settings, http, token)
        await account.authenticate()
        return account

    def require_google() -> None:
        if not (settings.google_client_id and settings.google_client_secret):
            raise HTTPException(503, "Máy chủ chưa cấu hình kết nối Google (GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET).")

    async def google(method: str, url: str, **kwargs) -> dict:
        try:
            response = await http.request(method, url, **kwargs)
        except httpx.RequestError:
            raise ExternalServiceError("Không kết nối được tới Google. Vui lòng thử lại.",
                                       log_message="Google unreachable", status_code=503) from None
        if response.status_code in (400, 401) and url == TOKEN_URL:
            raise HTTPException(409, "Kết nối Gmail đã hết hạn hoặc bị thu hồi. Hãy ngắt kết nối rồi kết nối lại.")
        if response.status_code == 403:
            raise HTTPException(403, "Google từ chối quyền đọc Gmail. Tài khoản trường có thể chặn ứng dụng bên ngoài.")
        if response.status_code >= 400:
            raise ExternalServiceError("Google chưa xử lý được yêu cầu. Vui lòng thử lại.",
                                       log_message=f"Google status {response.status_code}", status_code=502)
        return response.json() if response.content else {}

    async def linked(account: AccountStore, columns: str = _ACCOUNT_COLUMNS) -> dict:
        rows = await account.rows("ns_mail_accounts", select=columns, limit=1)
        if not rows:
            raise HTTPException(404, "Bạn chưa kết nối Gmail.")
        return rows[0]

    def chat(name: str) -> StructuredChatProvider:
        return providers[name]

    @router.get("")
    async def mailbox(response: Response, account: AccountStore = Depends(session)):
        response.headers["Cache-Control"] = "private, no-store"
        rows = await account.rows("ns_mail_accounts", select=_ACCOUNT_COLUMNS, limit=1)
        mails = await account.rows("ns_mails", select=_MAIL_COLUMNS, order="sent_at.desc", limit=200) if rows else []
        return {"client_id": settings.google_client_id if settings.google_client_secret else None,
                "scope": SCOPE, "account": rows[0] if rows else None, "mails": mails}

    @router.post("/connect")
    async def connect(body: MailConnect, request: Request, account: AccountStore = Depends(session)):
        require_google()
        # Google sends the code back to this page only; a code meant for another address is refused.
        if body.redirect_uri != str(request.base_url).rstrip("/"):
            raise HTTPException(400, "Địa chỉ quay lại không khớp với trang NoteStudy.")
        token = await google("POST", TOKEN_URL, data={
            "code": body.code, "client_id": settings.google_client_id, "client_secret": settings.google_client_secret,
            "redirect_uri": body.redirect_uri, "grant_type": "authorization_code"})
        if SCOPE not in token.get("scope", "").split() or not token.get("refresh_token"):
            raise HTTPException(400, "Bạn cần cho phép NoteStudy đọc Gmail để dùng hộp thư học tập.")
        profile = await google("GET", GMAIL + "/profile", headers={"Authorization": "Bearer " + token["access_token"]})
        old = await account.rows("ns_mail_accounts", select="email,senders", limit=1)
        if old and old[0]["email"] != profile["emailAddress"]:
            # Another Gmail: the emails of the old one go with it.
            await account.write("DELETE", "ns_mail_accounts", params={"user_id": f"eq.{account.user_id}"})
            old = []
        row = {"email": profile["emailAddress"], "refresh_token": token["refresh_token"]}
        if old:
            await account.write("PATCH", "ns_mail_accounts", data=row, params={"user_id": f"eq.{account.user_id}"})
        else:
            await account.write("POST", "ns_mail_accounts", data={**row, "senders": DEFAULT_SENDERS})
        return await linked(account)

    @router.put("/senders")
    async def set_senders(body: MailSenders, account: AccountStore = Depends(session)):
        await linked(account)
        await account.write("PATCH", "ns_mail_accounts", data={"senders": body.senders},
                            params={"user_id": f"eq.{account.user_id}"})
        return await linked(account)

    @router.delete("", status_code=204)
    async def disconnect(account: AccountStore = Depends(session)):
        rows = await account.rows("ns_mail_accounts", select="refresh_token", limit=1)
        if rows:
            try:  # best effort: the saved emails are deleted even if Google cannot be reached
                await http.post("https://oauth2.googleapis.com/revoke", data={"token": rows[0]["refresh_token"]})
            except httpx.RequestError:
                logger.warning("mail_revoke_unreachable")
            await account.write("DELETE", "ns_mail_accounts", params={"user_id": f"eq.{account.user_id}"})
        return Response(status_code=204)

    @router.post("/sync")
    async def sync(body: MailSync, account: AccountStore = Depends(session)):
        require_google()
        row = await linked(account, "senders,refresh_token")
        token = await google("POST", TOKEN_URL, data={
            "refresh_token": row["refresh_token"], "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret, "grant_type": "refresh_token"})
        auth = {"Authorization": "Bearer " + token["access_token"]}
        query = f"newer_than:{_SYNC_DAYS}d from:(" + " OR ".join(row["senders"]) + ")"
        listed = await google("GET", GMAIL + "/messages", headers=auth, params={"q": query, "maxResults": 100})
        ids = [item["id"] for item in listed.get("messages") or []]
        known = set()
        for start in range(0, len(ids), 50):
            part = ids[start:start + 50]
            saved = await account.rows("ns_mails", select="gmail_id", gmail_id="in.(" + ",".join(part) + ")")
            known.update(saved_row["gmail_id"] for saved_row in saved)
        new = [mail_id for mail_id in ids if mail_id not in known]
        provider = chat(body.chat_provider)
        gate = asyncio.Semaphore(getattr(provider, "overview_budget", SMALL_MODEL_OVERVIEW).parallel)

        async def one(mail_id: str) -> dict:
            async with gate:
                message = parse_message(await google("GET", f"{GMAIL}/messages/{quote(mail_id)}",
                                                     headers=auth, params={"format": "full"}))
                try:
                    draft = await read_mail(message, provider)
                except NoteStudyError:
                    # Kept with its subject so the next sync does not stop on the same email again.
                    logger.warning("mail_read_failed")
                    draft = MailDraft(category="other", summary="")
                return {**message.model_dump(mode="json"), **draft.model_dump(mode="json")}

        rows = await asyncio.gather(*(one(mail_id) for mail_id in new[:_SYNC_BATCH]))
        if rows:
            await account.write("POST", "ns_mails", data=rows, ignore_duplicate=True)
        await account.write("PATCH", "ns_mail_accounts", data={"synced_at": datetime.now(timezone.utc).isoformat()},
                            params={"user_id": f"eq.{account.user_id}"})
        return {"added": len(rows), "more": len(new) > _SYNC_BATCH}

    @router.patch("/messages/{mail_id}")
    async def set_tasks(mail_id: int, body: MailTasks, account: AccountStore = Depends(session)):
        rows = await account.write("PATCH", "ns_mails", data={"tasks": [task.model_dump() for task in body.tasks]},
                                   params={"id": f"eq.{mail_id}", "select": _MAIL_COLUMNS})
        if not rows:
            raise HTTPException(404, "Không tìm thấy thư này.")
        return rows[0]

    @router.post("/ask")
    async def ask(body: MailAsk, account: AccountStore = Depends(session)):
        await linked(account)
        mails = await account.rows("ns_mails", select=_MAIL_COLUMNS + ",body", order="sent_at.desc", limit=60)
        if not mails:
            raise HTTPException(400, "Chưa có thư nào. Hãy đồng bộ Gmail trước.")
        # Dates are compared in Vietnam's time, where the student reads them.
        today = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=7)))
        answer, used = await answer_mail_question(body.question, mails, chat(body.chat_provider), today=today)
        return {"answer": answer, "sources": [{key: mail[key] for key in ("id", "gmail_id", "sender", "subject", "sent_at")}
                                              for mail in used]}

    return router

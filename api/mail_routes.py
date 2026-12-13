"""Study mailbox: the student connects a Gmail of their choice; school mail is read, explained and asked about."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html
import json
import mimetypes
import re
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import parseaddr
from typing import Annotated, Literal
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field, field_validator

from api.account_store import AccountStore
from api.app import effective_origin
from config.errors import ExternalServiceError, NoteStudyError
from config.logging import get_logger
from config.settings import Settings
from graph.mail import (VIETNAM_TIME, MailDraft, MailTask, MailText, StudentProfile, answer_mail_question, compose_mail,
                        read_mail, related_mails)
from retrieval.interfaces import StructuredChatProvider
from retrieval.models import SMALL_MODEL_OVERVIEW

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
# Sending goes through the upload address: it takes messages up to 35 MB, attachments included.
GMAIL_SEND = "https://gmail.googleapis.com/upload/gmail/v1/users/me/messages/send"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
SEND_SCOPE = "https://www.googleapis.com/auth/gmail.send"
DEFAULT_SENDERS = ["edu", "edu.vn", "classroom.google.com", "instructure.com"]
_SYNC_BATCH = 10  # emails read per sync request, so one request stays within a minute even on the local model
_SYNC_DAYS = 60
_SYNC_MAX_PAGES = 2
_SYNC_MAX_MESSAGES = 200
_STALE_SENDING_MINUTES = 5
_ATTACH_TIMEOUT_SECONDS = 120.0
_TOKEN_PREFIX = "enc:v1:"
_BODY_CHARS = 8_000
_SENDER = re.compile(r"^[a-z0-9@._+-]{2,80}$")
_ACCOUNT_COLUMNS = "email,senders,synced_at,can_send"
_MAIL_COLUMNS = "id,gmail_id,sender,subject,sent_at,attachments,category,course,summary,tasks"
_DRAFT_COLUMNS = "id,reply_to,recipients,subject,body,instruction,warnings,status,digest,error,gmail_id,sent_at,updated_at"
_ADDRESS = re.compile(r"^[a-z0-9._%+-]{1,64}@[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}$")
_SENDS_PER_DAY = 20  # a student writes a few emails a day; more looks like a loop or a misuse
_ATTACH_COLUMNS = "id,draft_id,name,size,sha256"
_ATTACH_FILES = 5
_ATTACH_BYTES = 10 * 1024 * 1024  # per draft; Gmail takes 25 MB, and base64 makes files a third bigger
_MIME = re.compile(r"^[\w.+-]+/[\w.+-]+$")
# Gmail refuses mail carrying these, so the student hears it when attaching instead of when sending.
_BLOCKED = {"ade", "adp", "apk", "appx", "bat", "cab", "chm", "cmd", "com", "cpl", "dll", "dmg", "exe", "hta", "img",
            "ins", "iso", "isp", "jar", "jnlp", "js", "jse", "lib", "lnk", "mde", "mjs", "msc", "msi", "msix", "msp",
            "mst", "nsh", "pif", "ps1", "scr", "sct", "shb", "sys", "vb", "vbe", "vbs", "vhd", "vxd", "wsc", "wsf", "wsh"}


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


class MailChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2_000)


class MailAsk(BaseModel):
    question: str = Field(min_length=1, max_length=1_000)
    chat_provider: Literal["gemini", "ollama"] = "gemini"
    history: list[MailChatTurn] = Field(default=[], max_length=12)


def _recipients(addresses: list[str]) -> list[str]:
    cleaned = list(dict.fromkeys(address.strip().lower() for address in addresses if address.strip()))
    if not all(_ADDRESS.match(address) for address in cleaned):
        raise ValueError("Each recipient is one email address such as ten@truong.edu.vn")
    return cleaned


class DraftCreate(BaseModel):
    instruction: str = Field(min_length=1, max_length=1_000)
    reply_to: int | None = None
    recipients: list[str] = Field(default=[], max_length=10)
    attachments: list[Annotated[str, Field(max_length=120)]] = Field(default=[], max_length=_ATTACH_FILES)
    sender: StudentProfile = StudentProfile()
    chat_provider: Literal["gemini", "ollama"] = "gemini"
    _check = field_validator("recipients")(classmethod(lambda cls, value: _recipients(value)))


class DraftEdit(BaseModel):
    recipients: list[str] = Field(max_length=10)
    subject: str = Field(max_length=200)
    body: str = Field(max_length=5_000)
    updated_at: str | None = Field(default=None, min_length=1, max_length=64)
    _check = field_validator("recipients")(classmethod(lambda cls, value: _recipients(value)))

    @field_validator("subject")
    @classmethod
    def _one_line(cls, subject: str) -> str:
        if "\r" in subject or "\n" in subject:
            raise ValueError("The subject is one line")
        return subject.strip()


class DraftApprove(BaseModel):
    confirm: bool
    # The attachment rows can change separately from the draft row's timestamp.
    updated_at: str = Field(min_length=1, max_length=64)
    attachment_ids: list[int] = Field(default_factory=list)


class DraftSend(BaseModel):
    digest: str = Field(min_length=64, max_length=64)


def _keystream(enc_key: bytes, nonce: bytes, length: int) -> bytes:
    blocks = bytearray()
    counter = 0
    while len(blocks) < length:
        blocks.extend(hmac.new(enc_key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest())
        counter += 1
    return bytes(blocks[:length])


def encrypt_token(token: str, secret: str | None) -> str:
    """Encrypt a Gmail refresh token with Encrypt-then-MAC (HMAC-SHA256 CTR + tag) when a server secret is set."""
    if not secret:
        return token
    key_bytes = secret.encode("utf-8")
    enc_key = hmac.new(key_bytes, b"notestudy:mail-token:enc:v1", hashlib.sha256).digest()
    mac_key = hmac.new(key_bytes, b"notestudy:mail-token:mac:v1", hashlib.sha256).digest()
    nonce = secrets.token_bytes(16)
    plain = token.encode("utf-8")
    stream = _keystream(enc_key, nonce, len(plain))
    cipher = bytes(a ^ b for a, b in zip(plain, stream))
    tag = hmac.new(mac_key, b"v1" + nonce + cipher, hashlib.sha256).digest()
    return _TOKEN_PREFIX + base64.urlsafe_b64encode(nonce + cipher + tag).decode("ascii")


def decrypt_token(stored: str, secret: str | None) -> str:
    """Decrypt an enc:v1 token, or return legacy plaintext tokens unchanged so existing accounts keep working."""
    if not stored.startswith(_TOKEN_PREFIX):
        return stored
    if not secret:
        raise HTTPException(409, "Khóa giải mã Gmail trên máy chủ đã thay đổi. Hãy ngắt kết nối rồi kết nối lại.")
    try:
        raw = base64.urlsafe_b64decode(stored.removeprefix(_TOKEN_PREFIX).encode("ascii"))
    except ValueError:
        raise HTTPException(409, "Kết nối Gmail không đọc được. Hãy ngắt kết nối rồi kết nối lại.") from None
    if len(raw) < 49:  # 16-byte nonce + >=1 byte cipher + 32-byte tag
        raise HTTPException(409, "Kết nối Gmail không đọc được. Hãy ngắt kết nối rồi kết nối lại.")
    nonce, cipher, tag = raw[:16], raw[16:-32], raw[-32:]
    key_bytes = secret.encode("utf-8")
    enc_key = hmac.new(key_bytes, b"notestudy:mail-token:enc:v1", hashlib.sha256).digest()
    mac_key = hmac.new(key_bytes, b"notestudy:mail-token:mac:v1", hashlib.sha256).digest()
    expected = hmac.new(mac_key, b"v1" + nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise HTTPException(409, "Kết nối Gmail không hợp lệ hoặc khóa máy chủ đã đổi. Hãy ngắt kết nối rồi kết nối lại.")
    stream = _keystream(enc_key, nonce, len(cipher))
    return bytes(a ^ b for a, b in zip(cipher, stream)).decode("utf-8")


def draft_digest(draft: dict) -> str:
    """SHA-256 of what is sent. Approval stores it; sending recomputes it, so any change after approval blocks the send."""
    content = {"recipients": sorted(draft["recipients"]), "subject": draft["subject"], "body": draft["body"],
               "reply_to": draft.get("reply_to")}
    if draft.get("attachments"):  # drafts without files keep the digest they were approved with
        content["attachments"] = sorted([file["name"], file["sha256"]] for file in draft["attachments"])
    return hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def mime_message(draft: dict, *, in_reply_to: str | None = None, files: list[dict] = ()) -> bytes:
    """The draft as an RFC 5322 message with its files; Gmail fills in From."""
    message = EmailMessage()
    message["To"] = ", ".join(draft["recipients"])
    message["Subject"] = draft["subject"]
    if in_reply_to:
        message["In-Reply-To"] = in_reply_to
        message["References"] = in_reply_to
    message.set_content(draft["body"])
    for file in files:
        main, _, sub = file["mime"].partition("/")
        message.add_attachment(file["content"], maintype=main, subtype=sub, filename=file["name"])
    return message.as_bytes(policy=SMTP)


def gmail_upload(message: bytes, thread: str | None) -> tuple[str, bytes]:
    """Content type and body of a multipart upload to GMAIL_SEND: the thread as JSON, then the message."""
    boundary = "notestudy-" + secrets.token_hex(16)
    metadata = json.dumps({"threadId": thread} if thread else {})
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{metadata}\r\n"
            f"--{boundary}\r\nContent-Type: message/rfc822\r\n\r\n").encode() + message + f"\r\n--{boundary}--\r\n".encode()
    return f"multipart/related; boundary={boundary}", body


def _file_name(name: str | None) -> str:
    """The base name of an uploaded file, without control characters; a name Gmail would refuse is a 400."""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", (name or "").replace("\\", "/").rsplit("/", 1)[-1]).strip()
    if not cleaned or len(cleaned) > 120:
        raise HTTPException(400, "Tên tệp cần từ 1 đến 120 ký tự.")
    if cleaned.rsplit(".", 1)[-1].lower() in _BLOCKED:
        raise HTTPException(400, "Gmail không cho gửi kèm loại tệp này (tệp chạy được). Hãy nén hoặc đổi sang PDF.")
    return cleaned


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

    async def access(stored_refresh_token: str) -> dict[str, str]:
        refresh_token = decrypt_token(stored_refresh_token, settings.mail_token_encryption_key)
        token = await google("POST", TOKEN_URL, data={
            "refresh_token": refresh_token, "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret, "grant_type": "refresh_token"})
        return {"Authorization": "Bearer " + token["access_token"]}

    @router.get("")
    async def mailbox(response: Response, account: AccountStore = Depends(session)):
        response.headers["Cache-Control"] = "private, no-store"
        rows = await account.rows("ns_mail_accounts", select=_ACCOUNT_COLUMNS, limit=1)
        if rows:
            stale_before = (datetime.now(timezone.utc) - timedelta(minutes=_STALE_SENDING_MINUTES)).isoformat()
            await account.write(
                "PATCH", "ns_mail_drafts",
                data={"status": "unknown", "error": "Quá trình gửi bị gián đoạn. Hãy xem mục Đã gửi trong Gmail."},
                params={"status": "eq.sending", "updated_at": f"lt.{stale_before}"},
            )
        mails = await account.rows("ns_mails", select=_MAIL_COLUMNS, order="sent_at.desc", limit=200) if rows else []
        drafts = await with_files(account, await account.rows(
            "ns_mail_drafts", select=_DRAFT_COLUMNS, order="updated_at.desc", limit=50)) if rows else []
        return {"client_id": settings.google_client_id if settings.google_client_secret else None,
                "scope": f"{SCOPE} {SEND_SCOPE}", "account": rows[0] if rows else None, "mails": mails, "drafts": drafts}

    @router.post("/connect")
    async def connect(body: MailConnect, request: Request, account: AccountStore = Depends(session)):
        require_google()
        # Google sends the code back to this page only; a code meant for another address is refused.
        expected_origin = effective_origin(request, trust_proxy_headers=settings.trust_proxy_headers)
        if body.redirect_uri != expected_origin:
            raise HTTPException(400, "Địa chỉ quay lại không khớp với trang NoteStudy.")
        token = await google("POST", TOKEN_URL, data={
            "code": body.code, "client_id": settings.google_client_id, "client_secret": settings.google_client_secret,
            "redirect_uri": body.redirect_uri, "grant_type": "authorization_code"})
        granted = token.get("scope", "").split()
        if SCOPE not in granted or not token.get("refresh_token"):
            raise HTTPException(400, "Bạn cần cho phép NoteStudy đọc Gmail để dùng hộp thư học tập.")
        profile = await google("GET", GMAIL + "/profile", headers={"Authorization": "Bearer " + token["access_token"]})
        old = await account.rows("ns_mail_accounts", select="email,senders", limit=1)
        if old and old[0]["email"] != profile["emailAddress"]:
            # Another Gmail: the emails of the old one go with it.
            await account.write("DELETE", "ns_mail_accounts", params={"user_id": f"eq.{account.user_id}"})
            old = []
        # Sending is optional: a student who only allows reading keeps the mailbox without the send button.
        stored_token = encrypt_token(token["refresh_token"], settings.mail_token_encryption_key)
        row = {"email": profile["emailAddress"], "refresh_token": stored_token, "can_send": SEND_SCOPE in granted}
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
                raw_token = decrypt_token(rows[0]["refresh_token"], settings.mail_token_encryption_key)
                await http.post("https://oauth2.googleapis.com/revoke", data={"token": raw_token})
            except (httpx.RequestError, HTTPException):
                logger.warning("mail_revoke_unreachable")
            await account.write("DELETE", "ns_mail_accounts", params={"user_id": f"eq.{account.user_id}"})
        return Response(status_code=204)

    @router.post("/sync")
    async def sync(body: MailSync, account: AccountStore = Depends(session)):
        require_google()
        row = await linked(account, "senders,refresh_token")
        auth = await access(row["refresh_token"])
        query = f"newer_than:{_SYNC_DAYS}d from:(" + " OR ".join(row["senders"]) + ")"
        ids: list[str] = []
        page_token: str | None = None
        for _ in range(_SYNC_MAX_PAGES):
            params: dict[str, object] = {"q": query, "maxResults": 100}
            if page_token:
                params["pageToken"] = page_token
            listed = await google("GET", GMAIL + "/messages", headers=auth, params=params)
            ids.extend(item["id"] for item in listed.get("messages") or [])
            page_token = listed.get("nextPageToken")
            if not page_token or len(ids) >= _SYNC_MAX_MESSAGES:
                break
        ids = list(dict.fromkeys(ids))[:_SYNC_MAX_MESSAGES]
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

        outcomes = await asyncio.gather(*(one(mail_id) for mail_id in new[:_SYNC_BATCH]), return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome, HTTPException) or not isinstance(outcome, (dict, Exception)):
                raise outcome  # the link expired or Google refused: every email would fail the same way
        rows = [outcome for outcome in outcomes if isinstance(outcome, dict)]
        if failed := [outcome for outcome in outcomes if isinstance(outcome, Exception)]:
            # One email Google cannot send or we cannot parse must not stop the others; it is tried again next sync.
            logger.warning("mail_fetch_failed count=%d type=%s", len(failed), type(failed[0]).__name__)
            if not rows:
                if isinstance(failed[0], NoteStudyError):
                    raise failed[0]
                raise ExternalServiceError("Chưa đọc được thư mới từ Gmail. Vui lòng thử lại.",
                                           log_message="Every new email failed to load", status_code=502)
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
        today = datetime.now(timezone.utc).astimezone(VIETNAM_TIME)
        turns = [(turn.role, turn.content) for turn in body.history]
        answer, used = await answer_mail_question(body.question, mails, chat(body.chat_provider), today=today, history=turns)
        return {"answer": answer, "sources": [{key: mail[key] for key in ("id", "gmail_id", "sender", "subject", "sent_at")}
                                              for mail in used]}

    # Drafts: the AI writes, the student edits and approves, then sends. Never sent without both steps.
    async def with_files(account: AccountStore, drafts: list[dict]) -> list[dict]:
        """Each draft with the name, size and hash of its files (the content stays in the database until sending)."""
        if not drafts:
            return drafts
        ids = ",".join(str(draft["id"]) for draft in drafts)
        files = await account.rows("ns_mail_attachments", select=_ATTACH_COLUMNS, draft_id=f"in.({ids})", order="id.asc")
        for draft in drafts:
            draft["attachments"] = [{key: file[key] for key in ("id", "name", "size", "sha256")}
                                    for file in files if file["draft_id"] == draft["id"]]
        return drafts

    async def own_draft(account: AccountStore, draft_id: int) -> dict:
        rows = await account.rows("ns_mail_drafts", select=_DRAFT_COLUMNS, id=f"eq.{draft_id}", limit=1)
        if not rows:
            raise HTTPException(404, "Không tìm thấy thư nháp này.")
        return (await with_files(account, rows))[0]

    async def reopen(account: AccountStore, draft_id: int, changes: dict | None = None,
                     *, updated_at: str | None = None) -> dict:
        """Any change takes the approval back; a draft being sent or already sent cannot change."""
        params = {"id": f"eq.{draft_id}", "status": "in.(draft,approved,failed)", "select": _DRAFT_COLUMNS}
        if updated_at is not None:
            params["updated_at"] = f"eq.{updated_at}"
        rows = await account.write("PATCH", "ns_mail_drafts",
                                   data={**(changes or {}), "status": "draft", "digest": None, "error": ""}, params=params)
        if not rows:
            draft = await own_draft(account, draft_id)
            if updated_at is not None and draft["updated_at"] != updated_at:
                raise HTTPException(409, "Thư vừa được sửa ở nơi khác. Hãy tải lại rồi sửa.")
            raise HTTPException(409, "Thư này đã gửi hoặc đang gửi nên không sửa được.")
        return rows[0]

    @router.post("/drafts")
    async def create_draft(body: DraftCreate, account: AccountStore = Depends(session)):
        await linked(account)
        source = None
        recipients = body.recipients
        if body.reply_to is not None:
            found = await account.rows("ns_mails", select="id,sender,subject,sent_at,body", id=f"eq.{body.reply_to}", limit=1)
            if not found:
                raise HTTPException(404, "Không tìm thấy thư cần trả lời.")
            source = found[0]
            address = parseaddr(source["sender"])[1].lower()
            if not recipients and _ADDRESS.match(address):
                recipients = [address]
        related = []
        if source is None:  # a new email: the saved emails on the same matter tell the course, the assignment, its deadline
            related = related_mails(body.instruction, await account.rows(
                "ns_mails", select="sender,subject,sent_at,course,summary,tasks", order="sent_at.desc", limit=60))
        subject, text, warnings = await compose_mail(body.instruction, source, chat(body.chat_provider), body.attachments,
                                                     profile=body.sender, related=related)
        rows = await account.write("POST", "ns_mail_drafts", data={
            "reply_to": body.reply_to, "recipients": recipients, "subject": subject, "body": text,
            "instruction": body.instruction, "warnings": warnings}, params={"select": _DRAFT_COLUMNS})
        return {**rows[0], "attachments": []}

    @router.get("/drafts/{draft_id}")
    async def get_draft(draft_id: int, account: AccountStore = Depends(session)):
        return await own_draft(account, draft_id)

    @router.patch("/drafts/{draft_id}")
    async def edit_draft(draft_id: int, body: DraftEdit, account: AccountStore = Depends(session)):
        # Editing an approved draft takes the approval back: it has to be read and approved again.
        draft = await reopen(account, draft_id, body.model_dump(exclude={"updated_at"}), updated_at=body.updated_at)
        return (await with_files(account, [draft]))[0]

    @router.post("/drafts/{draft_id}/attachments")
    async def attach(draft_id: int, file: Annotated[UploadFile, File()], account: AccountStore = Depends(session)):
        try:
            name = _file_name(file.filename)
            content = await file.read(_ATTACH_BYTES + 1)
        finally:
            await file.close()
        draft = await own_draft(account, draft_id)
        if not content:
            raise HTTPException(400, "Tệp này trống.")
        if len(draft["attachments"]) >= _ATTACH_FILES:
            raise HTTPException(400, f"Mỗi thư gửi kèm tối đa {_ATTACH_FILES} tệp.")
        if sum(item["size"] for item in draft["attachments"]) + len(content) > _ATTACH_BYTES:
            raise HTTPException(413, f"Tổng dung lượng tệp đính kèm tối đa {_ATTACH_BYTES // (1024 * 1024)} MB.")
        mime = (file.content_type or "").lower()
        if not _MIME.match(mime) or mime == "application/octet-stream":
            mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        # Reopened first: an approval that slips in before the insert cannot cover this file, so its send is refused.
        reopened = await reopen(account, draft_id)
        await account.write("POST", "ns_mail_attachments", data={
            "draft_id": draft_id, "name": name, "mime": mime, "size": len(content),
            "sha256": hashlib.sha256(content).hexdigest(), "content": "\\x" + content.hex()},
            params={"select": "id"}, timeout=_ATTACH_TIMEOUT_SECONDS)
        return (await with_files(account, [reopened]))[0]

    @router.delete("/drafts/{draft_id}/attachments/{file_id}")
    async def detach(draft_id: int, file_id: int, account: AccountStore = Depends(session)):
        reopened = await reopen(account, draft_id)
        await account.write("DELETE", "ns_mail_attachments", params={"id": f"eq.{file_id}", "draft_id": f"eq.{draft_id}"})
        return (await with_files(account, [reopened]))[0]

    @router.post("/drafts/{draft_id}/approve")
    async def approve_draft(draft_id: int, body: DraftApprove, account: AccountStore = Depends(session)):
        if not body.confirm:
            raise HTTPException(403, "Bạn cần xác nhận đã đọc kỹ thư trước khi duyệt.")
        draft = await own_draft(account, draft_id)
        if draft["status"] not in ("draft", "failed"):
            raise HTTPException(409, "Thư này đã được duyệt hoặc đã gửi.")
        if (draft["updated_at"] != body.updated_at
                or sorted(body.attachment_ids) != sorted(file["id"] for file in draft["attachments"])):
            raise HTTPException(409, "Thư vừa được sửa ở nơi khác. Hãy tải lại và đọc lại rồi duyệt.")
        if not draft["recipients"] or not draft["subject"] or not draft["body"].strip():
            raise HTTPException(400, "Thư cần có người nhận, tiêu đề và nội dung trước khi duyệt.")
        if re.search(r"\[[^\]\n]{1,60}\]", draft["subject"] + draft["body"]):
            raise HTTPException(400, "Thư còn chỗ trống trong ngoặc vuông như [Họ và tên]. Hãy điền trước khi duyệt.")
        # Approves exactly the version the student read: an edit since then changes updated_at and the approval fails.
        rows = await account.write("PATCH", "ns_mail_drafts", data={"status": "approved", "digest": draft_digest(draft), "error": ""},
                                   params={"id": f"eq.{draft_id}", "updated_at": f"eq.{draft['updated_at']}",
                                           "status": "in.(draft,failed)", "select": _DRAFT_COLUMNS})
        if not rows:
            raise HTTPException(409, "Thư vừa được sửa ở nơi khác. Hãy đọc lại rồi duyệt.")
        return (await with_files(account, rows))[0]

    @router.post("/drafts/{draft_id}/send")
    async def send_draft(draft_id: int, body: DraftSend, account: AccountStore = Depends(session)):
        require_google()
        row = await linked(account, "refresh_token,can_send")
        if not row["can_send"]:
            raise HTTPException(409, "Gmail này chưa cho phép NoteStudy gửi thư. Hãy kết nối lại và cấp quyền gửi.")
        since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        sent = await account.rows("ns_mail_drafts", select="id", status="eq.sent", sent_at=f"gte.{since}", limit=_SENDS_PER_DAY)
        if len(sent) >= _SENDS_PER_DAY:
            raise HTTPException(429, f"Bạn đã gửi {_SENDS_PER_DAY} thư trong 24 giờ qua. Hãy thử lại sau.")
        draft = await own_draft(account, draft_id)
        if draft["status"] != "approved":
            raise HTTPException(409, "Thư cần được duyệt trước khi gửi." if draft["status"] in ("draft", "failed")
                                else "Thư này đã gửi hoặc đang gửi.")
        digest = draft_digest(draft)
        if not (hmac.compare_digest(digest, draft["digest"] or "") and hmac.compare_digest(digest, body.digest)):
            raise HTTPException(409, "Nội dung thư đã thay đổi sau khi duyệt. Hãy đọc lại và duyệt lần nữa.")
        files = []
        if draft["attachments"]:
            stored = await account.rows("ns_mail_attachments", select="name,mime,content", draft_id=f"eq.{draft_id}",
                                        order="id.asc", timeout=_ATTACH_TIMEOUT_SECONDS)
            files = [{**file, "content": bytes.fromhex(file["content"].removeprefix("\\x"))} for file in stored]
            # The bytes sent are the bytes approved: the digest is checked again over the stored content.
            sent_digest = draft_digest({**draft, "attachments": [
                {"name": file["name"], "sha256": hashlib.sha256(file["content"]).hexdigest()} for file in files]})
            if not hmac.compare_digest(sent_digest, digest):
                raise HTTPException(409, "Tệp đính kèm đã thay đổi sau khi duyệt. Hãy đọc lại và duyệt lần nữa.")
        auth = await access(row["refresh_token"])
        thread, in_reply_to = None, None
        if draft["reply_to"] is not None:
            replied = await account.rows("ns_mails", select="gmail_id", id=f"eq.{draft['reply_to']}", limit=1)
            if replied:
                try:  # threading is a nicety: a deleted original still lets the reply go out
                    meta = await google("GET", f"{GMAIL}/messages/{quote(replied[0]['gmail_id'])}", headers=auth,
                                        params={"format": "metadata", "metadataHeaders": "Message-ID"})
                    thread = meta.get("threadId")
                    in_reply_to = next((h["value"] for h in (meta.get("payload") or {}).get("headers") or []
                                        if h["name"].lower() == "message-id"), None)
                except (HTTPException, NoteStudyError):
                    logger.warning("mail_reply_thread_unavailable")
        # The claim moves approved -> sending in one conditional update, so two clicks cannot send twice.
        claimed = await account.write("PATCH", "ns_mail_drafts", data={"status": "sending"},
                                      params={"id": f"eq.{draft_id}", "status": "eq.approved", "digest": f"eq.{digest}",
                                              "select": "id"})
        if not claimed:
            raise HTTPException(409, "Thư này đã gửi hoặc đang gửi.")
        content_type, upload = gmail_upload(mime_message(draft, in_reply_to=in_reply_to, files=files), thread)
        try:
            response = await http.post(GMAIL_SEND, params={"uploadType": "multipart"}, content=upload,
                                       headers={**auth, "Content-Type": content_type}, timeout=120)
        except httpx.RequestError:
            response = None
        if response is not None and response.status_code < 300:
            outcome = {"status": "sent", "gmail_id": response.json().get("id"), "sent_at": datetime.now(timezone.utc).isoformat()}
        elif response is None or response.status_code >= 500:
            # Google may have sent it; sending again could deliver it twice, so the student checks Gmail instead.
            logger.warning("mail_send_unknown")
            outcome = {"status": "unknown", "error": "Không rõ thư đã đi hay chưa. Hãy xem mục Đã gửi trong Gmail."}
        else:
            logger.warning("mail_send_refused status=%s", response.status_code)
            if response.status_code in (401, 403):
                await account.write("PATCH", "ns_mail_accounts", data={"can_send": False},
                                    params={"user_id": f"eq.{account.user_id}"})
            outcome = {"status": "failed", "digest": None, "error": "Google từ chối quyền gửi. Hãy kết nối lại Gmail."
                       if response.status_code in (401, 403) else f"Google không nhận thư (mã {response.status_code})."}
        rows = await account.write("PATCH", "ns_mail_drafts", data=outcome,
                                   params={"id": f"eq.{draft_id}", "select": _DRAFT_COLUMNS})
        return (await with_files(account, rows))[0]

    @router.delete("/drafts/{draft_id}", status_code=204)
    async def delete_draft(draft_id: int, account: AccountStore = Depends(session)):
        await own_draft(account, draft_id)
        removed = await account.write("DELETE", "ns_mail_drafts", params={"id": f"eq.{draft_id}", "status": "neq.sending"})
        if not removed:
            raise HTTPException(409, "Thư đang được gửi, chưa xóa được.")
        return Response(status_code=204)

    return router

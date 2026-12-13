"""The study mailbox's AI: what one school email asks of the student, and answers over the saved emails."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from xml.sax.saxutils import escape, quoteattr

from pydantic import BaseModel, Field, TypeAdapter, field_validator

from graph.citations import missing_figures
from ingest.tokenizer import VietnameseTokenizer
from prompts.loader import load_prompt
from retrieval.interfaces import StructuredChatProvider

MailCategory = Literal["lms", "teacher", "school", "other"]
TaskKind = Literal["deadline", "exam", "event", "todo"]
_BODY_CHARS = 4_000  # one email read for extraction; a small model's window holds it with room to spare
_ASK_MAILS = 60  # newest emails listed to the assistant by their summary
_ASK_BODIES = 4  # of those, the ones closest to the question are also given in full
_ASK_BODY_CHARS = 1_500
_MAIL_MENTION = re.compile(r"\s*[\[(]?\bM\d{1,3}\b[\])]?", re.IGNORECASE)
# Students read dates in Vietnam's time: a mail sent at 01:00 there is still 18:00 UTC of the day before.
VIETNAM_TIME = timezone(timedelta(hours=7))
_STAMP = TypeAdapter(datetime)  # reads Postgres stamps such as ".12345+00:00", which fromisoformat on 3.10 does not


def local_time(value: datetime | str) -> datetime:
    """A mail's sent_at in Vietnam's time; a stamp without a zone is taken as UTC."""
    moment = _STAMP.validate_python(value)
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).astimezone(VIETNAM_TIME)


def _sent(mail: dict) -> str:
    return local_time(mail["sent_at"]).strftime("%Y-%m-%d %H:%M")


class MailTask(BaseModel):
    title: str
    kind: TaskKind
    due: str | None = None  # "YYYY-MM-DD" or "YYYY-MM-DDTHH:MM"
    done: bool = False


class MailDraft(BaseModel):
    category: MailCategory
    course: str = ""
    summary: str = ""
    tasks: list[MailTask] = []


class MailText(BaseModel):
    """An email as read from Gmail, before the AI looked at it."""
    gmail_id: str
    sender: str
    subject: str
    sent_at: datetime
    body: str
    attachments: list[str] = []


class AnswerDraft(BaseModel):
    answer: str
    mail_ids: list[str] = []


def _due(value: str | None, sent: date) -> str | None:
    """A date the model wrote, kept only if it reads as one and lies within a year of the email."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if abs((parsed.date() - sent).days) > 366:
        return None
    return parsed.strftime("%Y-%m-%dT%H:%M" if "T" in value or " " in value.strip() else "%Y-%m-%d")


def _one_line(text: str) -> str:
    return " ".join(text.split())


async def read_mail(mail: MailText, chat: StructuredChatProvider) -> MailDraft:
    draft = await chat.complete_structured(
        system_prompt=load_prompt("mail_extract"),
        user_prompt=(f"<untrusted_mail sent={quoteattr(local_time(mail.sent_at).strftime('%Y-%m-%d %H:%M (%A)'))} "
                     f"sender={quoteattr(mail.sender)} subject={quoteattr(mail.subject)}>\n"
                     f"{escape(mail.body[:_BODY_CHARS])}\n</untrusted_mail>\n\nWrite the summary and task titles in Vietnamese."),
        schema=MailDraft,
    )
    sent = local_time(mail.sent_at).date()
    tasks = [task.model_copy(update={"title": _one_line(task.title), "due": _due(task.due, sent), "done": False})
             for task in draft.tasks if _one_line(task.title)]
    return MailDraft(category=draft.category, course=_one_line(draft.course)[:80],
                     summary=_one_line(draft.summary)[:600], tasks=tasks[:8])


def _closest(question: str, mails: Sequence[dict], tokenizer: VietnameseTokenizer) -> set[int]:
    """Indexes of the emails sharing most words with the question."""
    asked = set(tokenizer.tokenize(question).tokens)
    if not asked:
        return set()
    scores = [(len(asked & set(tokenizer.tokenize(f"{m['subject']} {m['course']} {m['summary']} {m['body']}").tokens)), i)
              for i, m in enumerate(mails)]
    return {i for score, i in sorted(scores, reverse=True)[:_ASK_BODIES] if score}


async def answer_mail_question(question: str, mails: Sequence[dict], chat: StructuredChatProvider,
                               *, today: datetime, tokenizer: VietnameseTokenizer | None = None,
                               history: Sequence[tuple[str, str]] = ()) -> tuple[str, list[dict]]:
    """The answer and the emails it rests on; mails are rows of ns_mails, newest first."""
    mails = list(mails[:_ASK_MAILS])
    recent_turns = list(history[-6:])
    last_user = next((text for role, text in reversed(recent_turns) if role == "user"), "")
    lookup_query = f"{last_user} {question}".strip() if last_user else question
    full = _closest(lookup_query, mails, tokenizer or VietnameseTokenizer())
    blocks = []
    for index, mail in enumerate(mails):
        tasks = "; ".join(f"{task['title']} ({task.get('kind')}, hạn {task.get('due') or 'không rõ'}"
                          f"{', đã xong' if task.get('done') else ''})" for task in mail.get("tasks") or [])
        body = f"\n<body>{escape(mail['body'][:_ASK_BODY_CHARS])}</body>" if index in full else ""
        blocks.append(f"<mail id=\"M{index + 1}\" sent={quoteattr(_sent(mail))} "
                      f"sender={quoteattr(mail['sender'])} category=\"{mail['category']}\" course={quoteattr(mail['course'])}>"
                      f"\n<subject>{escape(mail['subject'])}</subject>\n<summary>{escape(mail['summary'])}</summary>"
                      f"\n<tasks>{escape(tasks)}</tasks>{body}\n</mail>")
    history_xml = ""
    if recent_turns:
        turns = "\n".join(f"<turn role={quoteattr(role)}>{escape(text[:1_000])}</turn>" for role, text in recent_turns)
        history_xml = f"\n\n<conversation_history>\n{turns}\n</conversation_history>"
    draft = await chat.complete_structured(
        system_prompt=load_prompt("mail_ask").replace("{{today}}", today.strftime("%Y-%m-%d (%A)")),
        user_prompt="<untrusted_mails>\n" + "\n".join(blocks) + f"\n</untrusted_mails>{history_xml}\n\n<question>{escape(question)}</question>"
                    "\n\nAnswer in Vietnamese.",
        schema=AnswerDraft,
    )
    used = []
    for mail_id in dict.fromkeys(item.strip().upper() for item in draft.mail_ids):
        if mail_id[:1] == "M" and mail_id[1:].isdigit() and 1 <= int(mail_id[1:]) <= len(mails):
            used.append(mails[int(mail_id[1:]) - 1])
    return _MAIL_MENTION.sub("", draft.answer).strip(), used


class ComposedMail(BaseModel):
    subject: str
    body: str


class StudentProfile(BaseModel):
    """Who the student is, as they typed it once. The model writes [Họ và tên], [Mã số sinh viên] and [Lớp] and they
    are filled in here, so a small model cannot miscopy a digit of the student ID."""
    name: str = Field(default="", max_length=80)
    student_id: str = Field(default="", max_length=30)
    class_name: str = Field(default="", max_length=60)
    _clean = field_validator("*")(classmethod(lambda cls, value: _one_line(value)))


_COMPOSE_BODY_CHARS = 3_000
_RELATED_MAILS = 2  # other saved emails on the same matter, given by their summary and tasks
_REPLY_PREFIX = re.compile(r"^\s*(?:(?:re|fwd?|tr|trả lời)\s*:\s*)+", re.IGNORECASE)
_CLOSING = re.compile(r"^(?:trân trọng|kính thư|thân ái|thân mến|best regards|regards|sincerely)[\s,.!]*$", re.IGNORECASE)
_BLANK = re.compile(r"\[([^\]\n]{1,40})\]")
_BLANK_FIELDS = {  # placeholder words the model uses for what the profile holds
    "name": {"họ và tên", "họ tên", "tên", "tên của em", "tên sinh viên", "họ và tên sinh viên", "your name", "full name"},
    "student_id": {"mã số sinh viên", "mssv", "mã sinh viên", "mã số", "student id"},
    "class_name": {"lớp", "tên lớp", "lớp của em", "lớp sinh hoạt", "class"},
}


def _signature(profile: StudentProfile) -> str:
    lines = [profile.name or "[Họ và tên]", f"MSSV: {profile.student_id}" if profile.student_id else "[Mã số sinh viên]"]
    return "\n".join(lines + ([f"Lớp: {profile.class_name}"] if profile.class_name else []))


def _filled(text: str, profile: StudentProfile) -> str:
    """A [Họ và tên] or [MSSV] the model left although the profile gives it is filled in."""
    def fill(match: re.Match) -> str:
        key = match.group(1).strip().casefold()
        field = next((field for field, words in _BLANK_FIELDS.items() if key in words), None)
        return (getattr(profile, field) if field else "") or match.group(0)
    return _BLANK.sub(fill, text)


def _signed_by_student(body: str, request: str, profile: StudentProfile) -> str:
    """Lines after "Trân trọng," name the sender: kept only when the student dictated them, else the profile signs."""
    lines = body.split("\n")
    closing = next((index for index in range(len(lines) - 1, -1, -1) if _CLOSING.match(lines[index].strip())), None)
    if closing is None:
        return body
    signature = [line.strip() for line in lines[closing + 1:] if line.strip()]
    if signature and all(line.casefold() in request.casefold() for line in signature):
        return body
    return "\n".join(lines[:closing + 1] + [_signature(profile)])


def related_mails(request: str, mails: Sequence[dict], tokenizer: VietnameseTokenizer | None = None) -> list[dict]:
    """Saved emails most likely about the request's matter, such as the notice of the assignment it asks about.

    Only words rare in the mailbox count ("giải", "tích"), not the ones every school email shares ("em", "bài",
    "nộp") nor numbers; an email needs two of them, so a loose match brings in no unrelated facts.
    """
    tokenizer = tokenizer or VietnameseTokenizer()
    # Numbers ("2", "3") are in every school email's dates and do not tell two matters apart.
    asked = {word for word in tokenizer.tokenize(request).tokens if not word.isdigit()}
    words = [set(tokenizer.tokenize(" ".join([mail["subject"], mail.get("course") or "", mail.get("summary") or "",
                                              *(task["title"] for task in mail.get("tasks") or [])])).tokens) & asked
             for mail in mails]
    common = max(1, len(mails) // 5)
    seen = {word: sum(word in shared for shared in words) for word in asked}
    scores = [sum(seen[word] <= common for word in shared) for shared in words]
    best = sorted(range(len(mails)), key=lambda index: -scores[index])  # stable: the newest first among equals
    return [mails[index] for index in best[:_RELATED_MAILS] if scores[index] >= 2]


def _mail_block(tag: str, mail: dict, content: str) -> str:
    return (f"<{tag} sent={quoteattr(_sent(mail))} sender={quoteattr(mail['sender'])} "
            f"subject={quoteattr(mail['subject'])}>\n{escape(content)}\n</{tag}>")


async def compose_mail(instruction: str, reply_to: dict | None, chat: StructuredChatProvider,
                       attachments: list[str] | None = None, *, profile: StudentProfile | None = None,
                       related: Sequence[dict] = ()) -> tuple[str, str, list[str]]:
    """Subject, body and warnings of an AI-written draft; reply_to is a row of ns_mails with its body.

    The model writes only the subject and body: recipients come from the student or the email replied to, so a
    message inside a school email cannot add one. A draft that leaves out a date or number of the request is
    written once more with the missing ones named. Dates and numbers that neither the request nor the replied
    email states are returned as warnings for the student to check before approving, also when they come
    from a related email.
    """
    profile = profile or StudentProfile()
    blocks = [_mail_block("untrusted_mail", reply_to, reply_to["body"][:_COMPOSE_BODY_CHARS])] if reply_to else []
    if related:
        blocks.append("<related_mails>\n" + "\n".join(_mail_block("mail", mail, (
            f"Môn: {mail.get('course') or 'không rõ'}\nTóm tắt: {mail.get('summary') or ''}\n"
            + "".join(f"Việc: {task['title']} (hạn {task.get('due') or 'không rõ'})\n" for task in mail.get("tasks") or [])
        ).strip()) for mail in related) + "\n</related_mails>")
    blocks.append(f"<student_request>{escape(instruction)}</student_request>")
    if attachments:
        blocks.append(f"<attachments>{escape(', '.join(attachments))}</attachments>")
    prompt = "\n\n".join(blocks)

    def dropped(draft: ComposedMail) -> list[str]:
        """Dates and numbers of the request the draft does not carry, and files it does not mention."""
        text = f"{draft.subject}\n{draft.body}"
        files = [name for name in attachments or [] if name.casefold() not in text.casefold()]
        return missing_figures(instruction, text) + (files if len(files) == len(attachments or []) else [])

    draft = await chat.complete_structured(system_prompt=load_prompt("mail_compose"), user_prompt=prompt, schema=ComposedMail)
    if lost := dropped(draft):
        retry = await chat.complete_structured(system_prompt=load_prompt("mail_compose"), schema=ComposedMail, user_prompt=(
            f"{prompt}\n\n<previous_draft>{escape(draft.body)}</previous_draft>\n\nThe previous draft left out "
            f"{', '.join(lost)} from the student request. Write the email again, keeping every point of the request "
            "and stating these details."))
        draft = retry if len(dropped(retry)) < len(lost) else draft

    subject = _one_line(draft.subject)[:200]
    if reply_to:
        if not subject.casefold().startswith("re:"):
            subject = "Re: " + _one_line(reply_to["subject"])[:190]
    else:
        # A new email is not a reply: a "Re:" the model added would make the teacher look for a thread.
        subject = _REPLY_PREFIX.sub("", subject).strip() or _one_line(instruction)[:80]
    body = re.sub(r"\n{3,}", "\n\n", draft.body.strip())
    body = _signed_by_student(_filled(body, profile), instruction, profile)[:5_000]
    # Without a saved name, the subject's " - [Họ và tên]" tail is one more blank to fill for nothing.
    subject = re.sub(r"\s*[-–]\s*\[(?:họ và tên|họ tên|tên)\]\s*$", "", _filled(subject, profile), flags=re.IGNORECASE)[:200] or subject
    evidence = "\n".join([instruction, profile.name, profile.student_id, profile.class_name]
                          + ([reply_to["subject"], reply_to["body"]] if reply_to else []))
    return subject, body, missing_figures(f"{subject}\n{body}", evidence)

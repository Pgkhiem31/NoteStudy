"""The study mailbox's AI: what one school email asks of the student, and answers over the saved emails."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date, datetime
from typing import Literal
from xml.sax.saxutils import escape, quoteattr

from pydantic import BaseModel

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
        user_prompt=(f"<untrusted_mail sent={quoteattr(mail.sent_at.strftime('%Y-%m-%d %H:%M (%A)'))} "
                     f"sender={quoteattr(mail.sender)} subject={quoteattr(mail.subject)}>\n"
                     f"{escape(mail.body[:_BODY_CHARS])}\n</untrusted_mail>\n\nWrite the summary and task titles in Vietnamese."),
        schema=MailDraft,
    )
    sent = mail.sent_at.date()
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
                               *, today: datetime, tokenizer: VietnameseTokenizer | None = None) -> tuple[str, list[dict]]:
    """The answer and the emails it rests on; mails are rows of ns_mails, newest first."""
    mails = list(mails[:_ASK_MAILS])
    full = _closest(question, mails, tokenizer or VietnameseTokenizer())
    blocks = []
    for index, mail in enumerate(mails):
        tasks = "; ".join(f"{task['title']} ({task.get('kind')}, hạn {task.get('due') or 'không rõ'}"
                          f"{', đã xong' if task.get('done') else ''})" for task in mail.get("tasks") or [])
        body = f"\n<body>{escape(mail['body'][:_ASK_BODY_CHARS])}</body>" if index in full else ""
        blocks.append(f"<mail id=\"M{index + 1}\" sent={quoteattr(str(mail['sent_at'])[:16])} "
                      f"sender={quoteattr(mail['sender'])} category=\"{mail['category']}\" course={quoteattr(mail['course'])}>"
                      f"\n<subject>{escape(mail['subject'])}</subject>\n<summary>{escape(mail['summary'])}</summary>"
                      f"\n<tasks>{escape(tasks)}</tasks>{body}\n</mail>")
    draft = await chat.complete_structured(
        system_prompt=load_prompt("mail_ask").replace("{{today}}", today.strftime("%Y-%m-%d (%A)")),
        user_prompt="<untrusted_mails>\n" + "\n".join(blocks) + f"\n</untrusted_mails>\n\n<question>{escape(question)}</question>"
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


_COMPOSE_BODY_CHARS = 3_000


_REPLY_PREFIX = re.compile(r"^\s*(?:(?:re|fwd?|tr|trả lời)\s*:\s*)+", re.IGNORECASE)
_CLOSING = re.compile(r"^(?:trân trọng|kính thư|thân ái|thân mến|best regards|regards|sincerely)[\s,.!]*$", re.IGNORECASE)
_SIGNATURE = "[Họ và tên]\n[Mã số sinh viên]"


def _signed_by_student(body: str, request: str) -> str:
    """Lines after "Trân trọng," name the sender; a name the student did not give is replaced by placeholders."""
    lines = body.split("\n")
    closing = next((index for index in range(len(lines) - 1, -1, -1) if _CLOSING.match(lines[index].strip())), None)
    if closing is None:
        return body
    signature = [line.strip() for line in lines[closing + 1:] if line.strip()]
    if all("[" in line or line.casefold() in request.casefold() for line in signature) and signature:
        return body
    return "\n".join(lines[:closing + 1] + [_SIGNATURE])


async def compose_mail(instruction: str, reply_to: dict | None, chat: StructuredChatProvider,
                       attachments: list[str] | None = None) -> tuple[str, str, list[str]]:
    """Subject, body and warnings of an AI-written draft; reply_to is a row of ns_mails with its body.

    The model writes only the subject and body: recipients come from the student or the email replied to, so a
    message inside a school email cannot add one. Dates and numbers that neither the request nor the replied
    email states are returned as warnings for the student to check before approving.
    """
    source = ""
    if reply_to:
        source = (f"<untrusted_mail sent={quoteattr(str(reply_to['sent_at'])[:16])} sender={quoteattr(reply_to['sender'])} "
                  f"subject={quoteattr(reply_to['subject'])}>\n{escape(reply_to['body'][:_COMPOSE_BODY_CHARS])}\n</untrusted_mail>\n\n")
    files = f"\n<attachments>{escape(', '.join(attachments))}</attachments>" if attachments else ""
    draft = await chat.complete_structured(
        system_prompt=load_prompt("mail_compose"),
        user_prompt=f"{source}<student_request>{escape(instruction)}</student_request>{files}",
        schema=ComposedMail,
    )
    subject = _one_line(draft.subject)[:200]
    if reply_to:
        if not subject.casefold().startswith("re:"):
            subject = "Re: " + _one_line(reply_to["subject"])[:190]
    else:
        # A new email is not a reply: a "Re:" the model added would make the teacher look for a thread.
        subject = _REPLY_PREFIX.sub("", subject).strip() or _one_line(instruction)[:80]
    body = _signed_by_student(re.sub(r"\n{3,}", "\n\n", draft.body.strip()), instruction)[:5_000]
    evidence = instruction + "\n" + (f"{reply_to['subject']}\n{reply_to['body']}" if reply_to else "")
    return subject, body, missing_figures(f"{subject}\n{body}", evidence)

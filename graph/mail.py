"""The study mailbox's AI: what one school email asks of the student, and answers over the saved emails."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date, datetime
from typing import Literal
from xml.sax.saxutils import escape, quoteattr

from pydantic import BaseModel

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

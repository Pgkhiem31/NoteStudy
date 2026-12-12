"""Unit tests for the small pure helpers of the study mailbox."""

from datetime import date

import pytest
from fastapi import HTTPException

from api.mail_routes import _file_name, draft_digest, gmail_upload, mime_message
from graph.mail import _due

SENT = date(2026, 12, 10)


@pytest.mark.parametrize("value, expected", [
    ("2026-12-15", "2026-12-15"),
    ("2026-12-15T23:59", "2026-12-15T23:59"),
    ("2026-12-15 08:00", "2026-12-15T08:00"),
    ("2027-12-10", "2027-12-10"),  # exactly a year ahead is still allowed
    ("2028-01-01", None),  # more than a year from the email
    ("2024-01-01", None),
    ("sớm", None), ("", None), (None, None),
])
def test_due_keeps_only_plausible_dates(value, expected):
    assert _due(value, SENT) == expected


DRAFT = {"recipients": ["b@x.vn", "a@x.vn"], "subject": "Xin gia hạn", "body": "Em chào thầy", "reply_to": None}


def test_digest_ignores_recipient_order_but_not_content():
    base = draft_digest(DRAFT)
    assert draft_digest({**DRAFT, "recipients": ["a@x.vn", "b@x.vn"]}) == base
    assert len(base) == 64
    for change in ({"subject": "Khác"}, {"body": "Em chào cô"}, {"recipients": ["a@x.vn"]}, {"reply_to": "id-1"}):
        assert draft_digest({**DRAFT, **change}) != base


def test_digest_covers_attachments_and_stays_stable_without_them():
    plain = draft_digest(DRAFT)
    assert draft_digest({**DRAFT, "attachments": []}) == plain  # older drafts keep the digest they were approved with
    one = {"name": "a.pdf", "sha256": "1" * 64}
    two = {"name": "b.pdf", "sha256": "2" * 64}
    assert draft_digest({**DRAFT, "attachments": [one]}) != plain
    assert draft_digest({**DRAFT, "attachments": [one, two]}) == draft_digest({**DRAFT, "attachments": [two, one]})
    assert draft_digest({**DRAFT, "attachments": [{**one, "sha256": "3" * 64}]}) != draft_digest({**DRAFT, "attachments": [one]})


@pytest.mark.parametrize("raw, clean", [
    ("bai tap.pdf", "bai tap.pdf"),
    ("C:\\Users\\sv\\bài tập.pdf", "bài tập.pdf"),
    ("../../etc/passwd.txt", "passwd.txt"),
    ("tên\x00lạ\x1f.docx", "tênlạ.docx"),
])
def test_file_names_lose_paths_and_control_characters(raw, clean):
    assert _file_name(raw) == clean


@pytest.mark.parametrize("raw", [None, "", "   ", "a" * 121 + ".pdf", "setup.exe", "run.BAT", "x.js"])
def test_unusable_file_names_are_refused(raw):
    with pytest.raises(HTTPException) as refused:
        _file_name(raw)
    assert refused.value.status_code == 400


def test_mime_message_carries_the_threading_headers():
    raw = mime_message({**DRAFT, "recipients": ["a@x.vn"]}, in_reply_to="<m1@mail>").decode("utf-8", "replace")
    assert "To: a@x.vn" in raw and "In-Reply-To: <m1@mail>" in raw
    assert "Em chào thầy" in raw or "RW0gY2jDoG8" in raw  # plain or base64 body


def test_gmail_upload_sets_the_thread_only_when_replying():
    kind, body = gmail_upload(b"RAW", "thread-9")
    boundary = kind.split("boundary=")[1]
    assert kind.startswith("multipart/related") and body.count(boundary.encode()) == 3
    assert b'"threadId": "thread-9"' in body and b"RAW" in body
    assert b"threadId" not in gmail_upload(b"RAW", None)[1]

"""Resolve explicit document names against the current notebook's index."""

import re
import unicodedata
from pathlib import Path

from config.errors import ValidationError
from ingest.models import DocumentMetadata

_FILE_EXTENSION = re.compile(r"\w\.(?:pdf|docx|pptx)\b", re.IGNORECASE)
_FILE_PREFIX = re.compile(r"\b(?:tep|file|tai lieu) $")


def _words(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold().replace("đ", "d"))
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.findall(r"[^\W_]+", plain))


def resolve_document(question: str, documents: list[DocumentMetadata], strict: bool = True) -> set[str]:
    """Return explicitly named IDs and ask for a selection if one name identifies several files.

    strict: a file name that matches no file in scope is an error; off for text the student did not type.
    """
    query = _words(question)
    mentions: dict[tuple[int, int], set[str]] = {}
    for document in documents:
        aliases = {_words(document.filename), _words(Path(document.filename).stem), _words(document.title or "")}
        for alias in aliases - {""}:
            for match in re.finditer(rf"\b{re.escape(alias)}\b", query):
                if len(alias) <= 2 and not _FILE_PREFIX.search(query[:match.start()]):
                    continue
                if re.match(r" (?:pdf|docx|pptx)\b", query[match.end():]):
                    continue
                mentions.setdefault(match.span(), set()).add(document.doc_id)

    # A full name can contain the stem of another file, e.g. "Report.pdf" and "Report 2026.pdf".
    spans: list[tuple[int, int]] = []
    ids: set[str] = set()
    for start, end in sorted(mentions, key=lambda span: span[0] - span[1]):
        if any(left <= start and end <= right for left, right in spans):
            continue
        matched = mentions[start, end]
        spans.append((start, end))
        if len(matched) > 1 and not strict:
            continue  # a name the model wrote, not the student: no error over it
        if len(matched) > 1:
            raise ValidationError("Tên này khớp nhiều tệp. Hãy chọn tệp cần hỏi trong thư viện.",
                                  log_message="Ambiguous notebook document name")
        ids.update(matched)

    if strict and not ids and _FILE_EXTENSION.search(question):
        raise ValidationError("Không tìm thấy tệp đã lập chỉ mục theo tên này. Hãy chọn tệp trong thư viện.",
                              log_message="Named notebook document not ready or not found")
    return ids

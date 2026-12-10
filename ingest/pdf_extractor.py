"""Pagewise PDF text extraction using pypdf with NFC normalization and Vietnamese diagnostics."""

from __future__ import annotations

import io
import re
import unicodedata

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from config.errors import ValidationError
from ingest.math_text import plain_math_letters
from ingest.pdf_math import page_pieces, text_with_pdf_math
from ingest.models import ExtractedPage, PdfExtractionResult

_MULTI_BLANK_LINES = re.compile(r"\n{3,}")
_TRAILING_SPACES = re.compile(r"[ \t]+\n")


def normalize_page_text(raw_text: str | None) -> str:
    """Normalize extracted page text to Unicode NFC and clean redundant whitespace."""
    if not raw_text:
        return ""
    text = plain_math_letters(unicodedata.normalize("NFC", raw_text))
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = _TRAILING_SPACES.sub("\n", text)
    text = _MULTI_BLANK_LINES.sub("\n\n", text)
    return text.strip()


def extract_pdf_pages(pdf_bytes: bytes, filename: str = "tai_lieu.pdf") -> PdfExtractionResult:
    """Extract non-blank PDF pages numbered from 1 with clear Vietnamese errors."""
    if not pdf_bytes:
        raise ValidationError(
            f"Tệp '{filename}' rỗng, không thể lập chỉ mục.",
            log_message="Empty PDF upload",
        )
    if b"%PDF-" not in pdf_bytes[:1024]:
        raise ValidationError(
            f"Tệp '{filename}' không đúng định dạng PDF hợp lệ.",
            log_message="Invalid PDF header",
        )

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
    except PdfReadError as exc:
        raise ValidationError(
            f"Không thể đọc tệp PDF '{filename}'. Tệp có thể bị hỏng.",
            log_message=f"PdfReadError: {type(exc).__name__}",
        ) from exc
    except Exception as exc:
        raise ValidationError(
            f"Lỗi khi mở tệp PDF '{filename}'.",
            log_message=f"Unexpected PDF open error: {type(exc).__name__}",
        ) from exc

    if reader.is_encrypted:
        raise ValidationError(
            f"Tệp PDF '{filename}' được bảo vệ bằng mật khẩu. Vui lòng gỡ mật khẩu trước khi tải lên.",
            log_message="Encrypted PDF rejected",
        )

    try:
        total_pages = len(reader.pages)
    except Exception as exc:
        raise ValidationError(
            f"Không thể đọc danh sách trang của tệp PDF '{filename}'.",
            log_message=f"PDF page tree error: {type(exc).__name__}",
        ) from exc
    if total_pages == 0:
        raise ValidationError(
            f"Tệp PDF '{filename}' không có trang nào.",
            log_message="Zero-page PDF rejected",
        )

    extracted_pages: list[ExtractedPage] = []
    blank_pages: list[int] = []

    for page_idx in range(1, total_pages + 1):
        try:
            page = reader.pages[page_idx - 1]
            raw_text = text_with_pdf_math(*page_pieces(page))  # pypdf's text, with formulas as LaTeX
        except Exception as exc:
            raise ValidationError(
                f"Không thể trích xuất văn bản tại trang {page_idx} của '{filename}'.",
                log_message=f"Page {page_idx} extraction error: {type(exc).__name__}",
            ) from exc

        cleaned = normalize_page_text(raw_text)
        if not cleaned:
            blank_pages.append(page_idx)
            continue

        try:
            layout_text = normalize_page_text(page.extract_text(extraction_mode="layout"))
        except (PdfReadError, ValueError, TypeError, AttributeError, KeyError, IndexError, NotImplementedError):
            layout_text = ""
        extracted_pages.append(
            ExtractedPage(page_number=page_idx, text=cleaned, layout_text=layout_text or None)
        )

    if not extracted_pages:
        raise ValidationError(
            f"Tệp PDF '{filename}' không có nội dung văn bản (tất cả {total_pages} trang đều trống hoặc là ảnh quét).",
            log_message="All PDF pages blank",
        )

    return PdfExtractionResult(
        page_count=total_pages,
        pages=extracted_pages,
        blank_pages=blank_pages,
    )

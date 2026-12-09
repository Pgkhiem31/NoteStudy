"""Read PDF, Word, and PowerPoint as ordered text units for the existing index."""

from __future__ import annotations

import re
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from config.errors import ValidationError
from ingest.models import ExtractedPage, PdfExtractionResult
from ingest.pdf_extractor import extract_pdf_pages, normalize_page_text

LOCATION_UNITS = {".pdf": "trang", ".docx": "mục", ".pptx": "slide"}
_MAX_OFFICE_ARCHIVE_BYTES = 128 * 1024 * 1024
_MAX_OFFICE_ARCHIVE_ENTRIES = 10_000


def document_extension(filename: str) -> str:
    return Path(filename).suffix.casefold()


def require_supported_document(filename: str) -> str:
    extension = document_extension(filename)
    if extension not in LOCATION_UNITS:
        raise ValidationError("Chỉ hỗ trợ tệp PDF, Word (.docx) và PowerPoint (.pptx).",
                              log_message="Unsupported document extension")
    return extension


def location_unit(filename: str) -> str:
    return LOCATION_UNITS.get(document_extension(filename), "trang")


def _check_office_archive(content: bytes) -> None:
    with ZipFile(BytesIO(content)) as archive:
        members = archive.infolist()
        if len(members) > _MAX_OFFICE_ARCHIVE_ENTRIES or sum(part.file_size for part in members) > _MAX_OFFICE_ARCHIVE_BYTES:
            raise ValidationError("Tệp Office vượt giới hạn 128 MB sau khi giải nén hoặc chứa quá nhiều thành phần.",
                                  log_message="Office archive exceeds expansion limits", status_code=413)
        if any(part.flag_bits & 1 for part in members):
            raise ValidationError("Tệp Office được bảo vệ bằng mật khẩu. Hãy gỡ mật khẩu trước khi tải lên.",
                                  log_message="Encrypted Office archive")
        if len({part.filename for part in members}) != len(members):
            raise BadZipFile("Duplicate Office ZIP members")


def _word_table(table: Table) -> str:
    rows = []
    for row in table.rows:
        cells = []
        previous = None
        for cell in row.cells:
            if cell._tc is not previous:
                cells.append(" ".join(_word_block_text(block).strip() for block in cell.iter_inner_content()).strip())
            previous = cell._tc
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def _word_block_text(block: Paragraph | Table) -> str:
    return _word_table(block) if isinstance(block, Table) else block.text


def _word_heading(paragraph: Paragraph) -> bool:
    # Word can use arbitrary style IDs. The paragraph or its inherited outline level defines the heading.
    levels = paragraph._p.xpath("./w:pPr/w:outlineLvl/@w:val")
    style = paragraph.style
    visited = set()
    while not levels and style is not None and style.style_id not in visited:
        visited.add(style.style_id)
        levels = style.element.xpath("./w:pPr/w:outlineLvl/@w:val")
        if not levels and any(re.fullmatch(r"heading\s*[1-9]", name or "", re.IGNORECASE)
                              for name in (style.name, style.style_id)):
            return True
        style = style.base_style
    return bool(levels and re.fullmatch("[0-8]", levels[0]))


def _word_units(content: bytes) -> list[str]:
    blocks = []
    for block in Document(BytesIO(content)).iter_inner_content():
        text = normalize_page_text(_word_block_text(block))
        if not text:
            continue
        heading = isinstance(block, Paragraph) and _word_heading(block)
        blocks.append((text, heading))

    if not any(heading for _, heading in blocks):
        return [text for text, _ in blocks]

    sections: list[list[str]] = []
    for text, heading in blocks:
        if heading or not sections:
            sections.append([])
        sections[-1].append(text)
    return ["\n\n".join(section) for section in sections]


def _chart_text(chart) -> Iterator[str]:
    if chart.has_title and chart.chart_title.has_text_frame:
        yield chart.chart_title.text_frame.text
    # Join cached category labels and values by their point index; empty cells leave gaps.
    # Read each series' own cache, including in combination charts.
    for series in chart._chartSpace.xpath("./c:chart/c:plotArea/*/c:ser"):
        names = series.xpath("./c:tx//c:v/text()")
        category_points = series.xpath("./c:cat/*/c:pt | ./c:cat/*/c:strCache/c:pt | ./c:cat/*/c:numCache/c:pt")
        labels = {point.get("idx"): point.findtext("{*}v") for point in category_points}
        for point in series.xpath("./c:val/c:numRef/c:numCache/c:pt | ./c:val/c:numLit/c:pt"):
            label = labels.get(point.get("idx"))
            value = point.findtext("{*}v")
            if label and value:
                yield " | ".join([*names, label, value])


def _shape_text(shapes) -> Iterator[str]:
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _shape_text(shape.shapes)
        elif shape.has_text_frame:
            yield shape.text_frame.text
        elif shape.has_table:
            for row in shape.table.rows:
                yield " | ".join(cell.text for cell in row.cells if not cell.is_spanned)
        elif shape.has_chart:
            yield from _chart_text(shape.chart)


def _slide_units(content: bytes) -> list[str]:
    units = []
    for slide in Presentation(BytesIO(content)).slides:
        parts = list(_shape_text(slide.shapes))
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame
            if notes is not None and notes.text.strip():
                parts.append("Ghi chú thuyết trình: " + notes.text)
        units.append("\n\n".join(part.replace("\v", "\n") for part in parts if part.strip()))
    return units


def extract_document(content: bytes, filename: str) -> PdfExtractionResult:
    extension = require_supported_document(filename)
    if extension == ".pdf":
        return extract_pdf_pages(content, filename=filename)

    try:
        _check_office_archive(content)
        units = _word_units(content) if extension == ".docx" else _slide_units(content)
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(
            f"Không thể đọc tệp '{filename}'. Tệp có thể bị hỏng, được bảo vệ hoặc sai định dạng.",
            log_message=f"Office document extraction failed: {type(exc).__name__}",
        ) from exc

    pages = []
    blank_pages = []
    for number, unit in enumerate(units, 1):
        text = normalize_page_text(unit)
        if text:
            pages.append(ExtractedPage(page_number=number, text=text))
        else:
            blank_pages.append(number)
    if not pages:
        raise ValidationError(f"Tệp '{filename}' không có văn bản để lập chỉ mục.",
                              log_message="Office document has no extractable text")
    return PdfExtractionResult(page_count=len(units), pages=pages, blank_pages=blank_pages)

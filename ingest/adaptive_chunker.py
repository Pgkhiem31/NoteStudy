"""Choose a chunking method for each region of an extracted PDF page."""

from __future__ import annotations

import math
import re
import unicodedata
from bisect import bisect_right
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

from config.errors import ConfigurationError, ExternalServiceError
from ingest.chunker import make_chunk_id, split_page_text
from ingest.models import ChunkInput, ExtractedPage

RegionStrategy = Literal["fixed", "recursive", "structural", "semantic", "table"]

_NUMBERED = re.compile(
    r"^(?:\d{1,2}(?:[.)]|(?:\.[1-9]\d?){1,2})\s+(?=\S)|"
    r"[IVXL]{1,4}[.)]\s+(?=[^\W\d_]))"
)
_HEADING = re.compile(r"^(?:#{1,6}\s+|(?:chương|phần|bài|chapter|section)\s+\d+\s*[:.]?\s*)\S", re.IGNORECASE)
_CODE = re.compile(
    r"^(?:\x60{3}|(?:INFO|DEBUG|WARN|ERROR|FATAL)\b|\d{4}-\d{2}-\d{2}\b|"
    r"\d\d:\d\d:\d\d\b|(?:import|from|def|class|function|const|return)\s+\S)"
)
_COLUMNS = re.compile(r"(?<=\S)(?: {2,}|\t+)(?=\S)")
_TABLE_RULE = re.compile(r"^[\s|:\-]+$")
_PAGE_LABEL = re.compile(r"\d+|(?i:trang|page)\s+\d+|-\s*\d+\s*-|x{1,3}|x{0,2}(?:ix|iv|vi{0,3}|i{1,3})")
_HEADING_CONNECTORS = {"of", "and", "the", "for", "to", "in", "on", "a", "an", "và", "của", "cho", "các", "những"}
_SENTENCE_BREAK = re.compile(r"(?<=[.!?…])\s+")
_PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n")
_WORD_BREAK = re.compile(r"\s+")
# Equations from Word and PowerPoint arrive as $...$ / $$...$$ LaTeX: their "|" is not a table column and a
# long formula is not code, so the layout checks below read each formula as one plain word.
_MATH = re.compile(r"\$\$.+?\$\$|\$[^$\n]+\$")


def _without_math(text: str) -> str:
    return _MATH.sub(lambda match: "x" * len(match.group()), text)  # keeps column positions
_SEMANTIC_SENTENCE_BUDGET = 80


@dataclass
class Region:
    text: str
    strategy: RegionStrategy
    title: str | None
    page_breaks: tuple[int, ...] = ()


def _line_key(line: str) -> str:
    return " ".join(line.casefold().split())


def _has_heading_prefix(line: str) -> bool:
    return bool(_NUMBERED.match(line) or _HEADING.match(line))


def _is_heading(line: str, running_headers: frozenset[str] = frozenset()) -> bool:
    if len(line) <= 120 and _has_heading_prefix(line):
        return True
    return (
        5 <= len(line) <= 80 and line.isupper()
        and not (line.startswith("(") or line[0].isdigit() or line.endswith((".", ",", ";", ":", ")")))
        and len(re.findall(r"\b[^\W\d_]+\b", line)) >= 2
        and _line_key(line) not in running_headers
    )


_PROSE = re.compile(r"[.,;:]$|[.!?…]\s+\S")


def _is_heading_line(line: str) -> bool:
    """A heading, but not a numbered sentence such as "4. Publish the result. A count is a target,"."""
    return _is_heading(line) and not _PROSE.search(_NUMBERED.sub("", line, count=1))


def is_heading_only(text: str) -> bool:
    """True for a chunk of headings alone, such as a table of contents."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return bool(lines) and all(_is_heading_line(line) for line in lines)


# A contents line: some text, then (dots or a pipe or just space) and a page number such as "3", "27" or "iv".
_TOC_ENTRY = re.compile(r"\S(?:\s*\.{3,}\s*|\s*…+\s*|\s*\|\s*|\s+)(?:\d{1,3}|[ivxlc]{1,6})\s*$", re.IGNORECASE)


def is_contents_page_chunk(text: str) -> bool:
    """True for a chunk that only lists headings or "title ... page" lines: a table of contents or a list of figures.

    Such a chunk matches many questions by its words but holds no fact to cite. Three lines and 80% of them
    ending in a page number keep a short list of numbered facts from being taken for one.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return is_heading_only(text) or (
        len(lines) >= 3 and sum(bool(_TOC_ENTRY.search(line)) for line in lines) >= 0.8 * len(lines)
    )


_CONTENTS_WORD = re.compile(r"\b(?:mục lục|table of contents|contents|danh mục|list of (?:figures|tables))\b",
                            re.IGNORECASE)
_CONTENTS_LABEL = re.compile(r"(?:\d{1,2}(?:\.\d{1,2})*\.?|[IVXL]{1,4}\.)\s|(?:figure|table|hình|bảng|chương|chapter|"
                             r"phần|part|phụ lục|appendix)\b", re.IGNORECASE)
_TRAILING_NUMBER = re.compile(r"(\d{1,3})\s*$")


def is_table_of_contents(text: str) -> bool:
    """is_contents_page_chunk, but a short data table such as "Nhóm B | 18" is not taken for contents.

    Its rows end in numbers like contents lines do, so contents also need a sign of their own: a contents word, dot
    leaders, numbered or "Figure/Table" labels, or at least five page numbers that never go down.
    """
    if not is_contents_page_chunk(text):
        return False
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if is_heading_only(text) or _CONTENTS_WORD.search(" ".join(lines[:2])):
        return True
    if sum(bool(_CONTENTS_LABEL.match(line)) for line in lines) * 2 >= len(lines):
        return True
    if sum("..." in line or "…" in line for line in lines) * 2 >= len(lines):
        return True
    pages = [int(match.group(1)) for line in lines if (match := _TRAILING_NUMBER.search(line))]
    return len(pages) >= 5 and pages == sorted(pages)


def _is_table_row(line: str) -> bool:
    return line.count("|") >= 2 or _COLUMNS.search(line) is not None


def _same_table(raw: str, other: str) -> bool:
    """Pipe rows, or rows whose wide gaps line up; justified prose also has wide gaps, but they do not line up."""
    if not (_is_table_row(raw.strip()) and _is_table_row(other.strip())):
        return False
    if raw.count("|") >= 2 or other.count("|") >= 2:
        return True
    starts = [[match.end() for match in _COLUMNS.finditer(line)] for line in (raw, other)]
    shared = sum(any(abs(a - b) <= 1 for b in starts[1]) for a in starts[0])
    return shared * 2 > max(map(len, starts))


def _page_text(page: ExtractedPage) -> str:
    plain = unicodedata.normalize("NFC", page.text).strip()
    layout = unicodedata.normalize("NFC", page.layout_text or "").strip()
    # Layout extraction is used for table whitespace only when it preserves the reading order.
    rows = [line for line in layout.splitlines() if _is_table_row(line.strip())]
    return layout if layout.split() == plain.split() and any(map(_same_table, rows, rows[1:])) else plain


def _partition(text: str, chunk_size: int, running_headers: frozenset[str]) -> list[Region]:
    lines = text.splitlines()
    regions: list[Region] = []
    current: list[str] = []
    strategy: RegionStrategy = "recursive"
    title: str | None = None
    in_code_fence = False
    table_column: int | None = None
    last_row = ""
    has_body = False  # current holds more than heading lines

    def flush() -> None:
        nonlocal has_body
        content = "\n".join(current).strip()
        if content:
            regions.append(Region(content, strategy, title))
        current.clear()
        has_body = False

    for index, text_line in enumerate(lines):
        line = text_line.strip()
        if not line:
            if strategy != "table":
                current.append("")
            continue
        raw = _without_math(text_line)
        columns = list(_COLUMNS.finditer(raw))
        fenced = line.startswith("\x60\x60\x60")
        is_code = in_code_fence or bool(_CODE.match(line))
        if fenced:
            in_code_fence = not in_code_fence
        if (
            strategy == "table"
            and table_column is not None
            and not _is_table_row(raw.strip())
            and len(raw) - len(raw.lstrip()) >= table_column
        ):
            current[-1] += " " + line
            continue
        if is_code or any(len(word) > max(80, chunk_size // 2) for word in _MATH.sub(" ", line).split()):
            kind: RegionStrategy = "fixed"
        elif _is_table_row(raw.strip()) and (
            (strategy == "table" and _same_table(raw, last_row))
            or _same_table(raw, next(
                (_without_math(lines[lookahead]) for lookahead in range(index + 1, min(index + 4, len(lines)))
                 if lines[lookahead].strip()),
                "",
            ))
        ):
            kind = "table"
            last_row = raw
            table_column = columns[-1].end() if columns else None
            if columns:
                line = _COLUMNS.sub(" | ", line)
        elif _is_heading(line, running_headers):
            # Consecutive headings (a table of contents) stay together instead of one chunk per line.
            if has_body:
                flush()
            if _NUMBERED.match(line) and not _is_heading_line(line):
                has_body = True
            else:
                title = line
            strategy = "structural"
            current.append(line)
            continue
        else:
            kind = "structural" if title or strategy == "structural" else "recursive"
            line = " ".join(line.split())  # justified prose on a page with a table keeps its wide gaps

        if current and kind != strategy:
            flush()
        strategy = kind
        current.append(line)
        has_body = True

    flush()
    return regions


def _trim_margin(text: str, headers: frozenset[str], *, leading: bool) -> str:
    lines = text.splitlines(keepends=True)
    removed = 0
    for line in (lines if leading else reversed(lines)):
        key = _line_key(line)
        if key and key not in headers and not _PAGE_LABEL.fullmatch(line.strip()):
            break
        removed += len(line)
    return text[removed:] if leading else text[:len(text) - removed].rstrip()


def _opens_with_heading(text: str, headers: frozenset[str]) -> bool:
    line = text.partition("\n")[0]
    if _is_heading(line, headers):
        return True
    words = line.split()
    return (
        1 <= len(words) <= 6 and not line.endswith((".", ",", ";", ":", "!", "?", "…"))
        and all(word[0].isupper() or word in _HEADING_CONNECTORS for word in words)
    )


def _join_pdf_regions(
    pages: list[ExtractedPage], texts: list[str], regions: list[list[Region]], size: int, headers: frozenset[str],
) -> None:
    joins: list[int] = []
    span = 1
    for i in range(len(pages) - 1):
        if pages[i + 1].page_number != pages[i].page_number + 1:
            span = 1
            continue
        # Trim before classifying so a footer cannot hide a table or a header hide a heading.
        tail = _trim_margin(texts[i], headers, leading=False)
        head = _trim_margin(texts[i + 1], headers, leading=True)
        left = regions[i] if tail == texts[i] else _partition(tail, size, headers)
        right = regions[i + 1] if head == texts[i + 1] else _partition(head, size, headers)
        if len(left) > 1:
            span = 1
        if (
            span == 3 or not left or not right
            or left[-1].strategy in ("table", "fixed") or right[0].strategy in ("table", "fixed")
            or _opens_with_heading(right[0].text, headers)
            or is_contents_page_chunk(left[-1].text) or is_contents_page_chunk(right[0].text)
        ):
            span = 1
            continue
        regions[i], regions[i + 1] = left, right
        texts[i + 1] = head
        joins.append(i)
        span += 1

    # Fold backwards so the first region keeps its strategy and title across a three-page join.
    for i in reversed(joins):
        last = regions[i][-1]
        first = regions[i + 1].pop(0)
        offset = len(last.text) + 1
        separator = "\n" if last.text.endswith((".", "!", "?", ":", "…")) else " "
        last.text += separator + first.text
        last.page_breaks = (offset, *(offset + pos for pos in first.page_breaks))


def _split_recursive(text: str, size: int, overlap: int) -> list[tuple[int, str]]:
    """Prefer paragraph breaks, then sentence breaks, then word breaks."""
    result: list[tuple[int, str]] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            window = text[start:end]
            min_end = max(size // 2, overlap + 1)
            for pattern in (_PARAGRAPH_BREAK, _SENTENCE_BREAK, _WORD_BREAK):
                boundary = max((match.end() for match in pattern.finditer(window)), default=0)
                if boundary >= min_end:
                    end = start + boundary
                    break
        piece = text[start:end].strip()
        if piece:
            result.append((text.index(piece, start, end), piece))
        if end == len(text):
            break
        target = max(start + 1, end - overlap)
        # Start at a word boundary when one exists within the overlap.
        boundary = _WORD_BREAK.search(text, target, end) if overlap else None
        start = boundary.end() if boundary else target
    return result


def _split_table(text: str, size: int, overlap: int) -> list[str]:
    if len(text) <= size:
        return [text]
    rows = text.splitlines()
    header = ""
    if len(rows) > 2 and "|" in rows[0]:
        header_count = 0
        if _TABLE_RULE.fullmatch(rows[1]):
            header_count = 2
        elif re.match(r"^\d+\s*\|", rows[1]) and not re.match(r"^\d+\s*\|", rows[0]):
            header_count = 1
        candidate = "\n".join(rows[:header_count])
        if candidate and all(len(row) + len(candidate) + 1 <= size for row in rows[header_count:]):
            header = candidate
            rows = rows[header_count:]

    result: list[str] = []
    block = header
    for row in rows:
        if len(row) > size:
            if block:
                result.append(block)
            result.extend(split_page_text(row, chunk_size=size, chunk_overlap=overlap))
            block = ""
        elif not block:
            block = row
        elif len(block) + len(row) + 1 <= size:
            block += "\n" + row
        else:
            result.append(block)
            block = f"{header}\n{row}" if header else row
    if block:
        result.append(block)
    return result


def _topic_groups(
    sentences: list[str], vectors: list[list[float]], source: str | None = None,
) -> list[str] | None:
    if len(vectors) != len(sentences) or not vectors or not isinstance(vectors[0], (list, tuple)):
        return None
    dimensions = len(vectors[0])
    normalized: list[list[float]] = []
    for vector in vectors:
        if (
            not isinstance(vector, (list, tuple))
            or not dimensions
            or len(vector) != dimensions
            or any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in vector)
        ):
            return None
        length = math.hypot(*vector)
        if not length or not math.isfinite(length):
            return None
        normalized.append([value / length for value in vector])

    similarities = [
        sum(a * b for a, b in zip(left, right))
        for left, right in pairwise(normalized)
    ]
    average = sum(similarities) / len(similarities)
    spread = math.sqrt(sum((value - average) ** 2 for value in similarities) / len(similarities))
    threshold = average - max(0.10, 0.5 * spread)
    boundaries = [index for index, score in enumerate(similarities, 1) if score < threshold]
    starts = [0, *boundaries]
    ends = [*boundaries, len(sentences)]
    if source is not None:
        # Keep the original separators so offsets in a semantic group still refer to the joined pages.
        offsets = [0, *(match.end() for match in _SENTENCE_BREAK.finditer(source)), len(source)]
        return [source[offsets[start]:offsets[end]].rstrip() for start, end in zip(starts, ends)]
    return [" ".join(sentences[start:end]) for start, end in zip(starts, ends)]


async def chunk_pages_adaptive(
    pages: list[ExtractedPage],
    *,
    doc_id: str,
    filename: str,
    page_count: int | None = None,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
    embed_starts: Callable[[list[str]], Awaitable[list[list[float]]]] | None = None,
) -> list[ChunkInput]:
    """Chunk document regions and retain the page range of each piece."""
    if chunk_size <= 0 or not 0 <= chunk_overlap < chunk_size:
        raise ValueError("Expected a positive chunk size and an overlap in [0, chunk_size)")

    texts = [_page_text(page) for page in pages]
    page_hits: Counter[str] = Counter()
    for text in texts:
        page_hits.update({_line_key(line) for line in text.splitlines() if line.strip()})
    total_pages = page_count if page_count is not None else len(pages)
    running_headers = frozenset(line for line, hits in page_hits.items() if hits >= 3 and hits * 10 >= total_pages * 3)

    chunks: list[ChunkInput] = []
    remaining_sentences = _SEMANTIC_SENTENCE_BUDGET
    carried_title = None
    slides = filename.lower().endswith(".pptx")
    page_regions = [_partition(text, chunk_size, running_headers) for text in texts]
    if filename.lower().endswith(".pdf"):
        _join_pdf_regions(pages, texts, page_regions, chunk_size, running_headers)
    indices: Counter[int] = Counter()
    for page, regions in zip(pages, page_regions):
        open_title = None if slides else carried_title
        for region in regions:
            if region.title is not None:
                open_title = region.title.lstrip("#").strip()
                carried_title = open_title if _has_heading_prefix(region.title) else None
            strategy = region.strategy
            if strategy == "fixed":
                fixed = split_page_text(region.text, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
                pieces = [(0, piece) for piece in fixed]
            elif strategy == "table":
                pieces = [(0, piece) for piece in _split_table(region.text, chunk_size, chunk_overlap)]
                strategy = "structural"
            elif len(region.text) <= chunk_size:
                pieces = [(0, region.text)]
            else:
                groups = None
                if strategy == "recursive" and embed_starts and remaining_sentences >= 5:
                    sentences = [sentence.strip() for sentence in _SENTENCE_BREAK.split(region.text) if sentence.strip()]
                    if 5 <= len(sentences) <= remaining_sentences and all(
                        len(sentence) <= chunk_size for sentence in sentences
                    ):
                        remaining_sentences -= len(sentences)
                        try:
                            groups = _topic_groups(
                                sentences, await embed_starts(sentences), region.text if region.page_breaks else None,
                            )
                        except (ConfigurationError, ExternalServiceError, TypeError, ValueError):
                            pass
                strategy = "semantic" if groups and len(groups) > 1 else "recursive"
                pieces = []
                cursor = 0
                for group in (groups if strategy == "semantic" and groups else [region.text]):
                    offset = region.text.index(group, cursor) if region.page_breaks else 0
                    for start, piece in _split_recursive(group, chunk_size, chunk_overlap):
                        pieces.append((offset + start, piece))
                    cursor = offset + len(group)
            for start, piece in pieces:
                if not piece.strip():
                    continue
                page_number = page.page_number + bisect_right(region.page_breaks, start)
                page_end = page.page_number + bisect_right(region.page_breaks, start + len(piece) - 1)
                chunk_index = indices[page_number]
                chunks.append(
                    ChunkInput(
                        chunk_id=make_chunk_id(doc_id, page_number, chunk_index),
                        doc_id=doc_id,
                        filename=filename,
                        page_number=page_number,
                        page_end=page_end,
                        chunk_index=chunk_index,
                        content=piece.strip(),
                        chunk_strategy=strategy,
                        section_title=open_title,
                    )
                )
                indices[page_number] += 1
    return chunks


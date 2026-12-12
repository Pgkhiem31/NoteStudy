"""Choose a chunking method for each region of an extracted PDF page."""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from itertools import pairwise
from typing import Literal

from config.errors import ConfigurationError, ExternalServiceError
from ingest.chunker import make_chunk_id, split_page_text
from ingest.models import ChunkInput, ExtractedPage

RegionStrategy = Literal["fixed", "recursive", "structural", "semantic", "table"]

_HEADING = re.compile(
    r"^(?:#{1,6}\s+|(?:chương|phần|bài|chapter|section)\s+\d+\s*[:.]?\s*|"
    r"(?:\d+[.):]|\d+(?:\.\d+)+\.?)\s+)\S",
    re.IGNORECASE,
)
_CODE = re.compile(
    r"^(?:\x60{3}|(?:INFO|DEBUG|WARN|ERROR|FATAL)\b|\d{4}-\d{2}-\d{2}\b|"
    r"\d\d:\d\d:\d\d\b|(?:import|from|def|class|function|const|return)\s+\S)"
)
_COLUMNS = re.compile(r"(?<=\S)(?: {2,}|\t+)(?=\S)")
_TABLE_RULE = re.compile(r"^[\s|:\-]+$")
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


def _is_heading(line: str) -> bool:
    return len(line) <= 120 and (
        bool(_HEADING.match(line)) or (line.isupper() and 5 <= len(line) <= 80)
    )


def is_heading_only(text: str) -> bool:
    """True for a chunk of headings alone, such as a table of contents."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return bool(lines) and all(_is_heading(line) for line in lines)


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


def _partition(page: ExtractedPage, chunk_size: int) -> list[Region]:
    plain = unicodedata.normalize("NFC", page.text).strip()
    layout = unicodedata.normalize("NFC", page.layout_text or "").strip()
    # Layout extraction is used for table whitespace only when it preserves the reading order.
    rows = [line for line in layout.splitlines() if _is_table_row(line.strip())]
    text = layout if layout.split() == plain.split() and any(map(_same_table, rows, rows[1:])) else plain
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
        elif _is_heading(line):
            # Consecutive headings (a table of contents) stay together instead of one chunk per line.
            if has_body:
                flush()
            title = line.lstrip("#").strip()
            strategy = "structural"
            current.append(line)
            continue
        else:
            kind = "structural" if title else "recursive"
            line = " ".join(line.split())  # justified prose on a page with a table keeps its wide gaps

        if current and kind != strategy:
            flush()
        strategy = kind
        current.append(line)
        has_body = True

    flush()
    return regions


def _split_recursive(text: str, size: int, overlap: int) -> list[str]:
    """Prefer paragraph breaks, then sentence breaks, then word breaks."""
    result: list[str] = []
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
            result.append(piece)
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


_SENTENCE_END = re.compile(r"[.!?…:]$")
_CROSS_PAGE_PAIR_BUDGET = 24
_CROSS_PAGE_SIMILARITY_THRESHOLD = 0.72


def _normalize_vector(vector: object, expected_dim: int | None = None) -> list[float] | None:
    if not isinstance(vector, (list, tuple)) or not vector:
        return None
    if expected_dim is not None and len(vector) != expected_dim:
        return None
    if any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in vector):
        return None
    length = math.hypot(*vector)
    if not length or not math.isfinite(length):
        return None
    return [value / length for value in vector]


def _cosine_similarity(left: object, right: object) -> float | None:
    norm_left = _normalize_vector(left)
    if norm_left is None:
        return None
    norm_right = _normalize_vector(right, expected_dim=len(norm_left))
    if norm_right is None:
        return None
    return sum(a * b for a, b in zip(norm_left, norm_right))


def _topic_groups(sentences: list[str], vectors: list[list[float]]) -> list[str] | None:
    if len(vectors) != len(sentences) or not vectors or not isinstance(vectors[0], (list, tuple)):
        return None
    dimensions = len(vectors[0])
    normalized: list[list[float]] = []
    for vector in vectors:
        norm = _normalize_vector(vector, expected_dim=dimensions)
        if norm is None:
            return None
        normalized.append(norm)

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
    return [" ".join(sentences[start:end]) for start, end in zip(starts, ends)]


def _is_table_chunk(text: str) -> bool:
    return any(line.count("|") >= 2 for line in text.splitlines())


def _is_mergeable_prose(chunk: ChunkInput) -> bool:
    if chunk.chunk_strategy == "fixed":
        return False
    if _is_table_chunk(chunk.content) or is_heading_only(chunk.content):
        return False
    return True


def _boundary_sentences(prev_text: str, next_text: str) -> tuple[str, str]:
    prev_parts = [part.strip() for part in _SENTENCE_BREAK.split(prev_text.strip()) if part.strip()]
    next_parts = [part.strip() for part in _SENTENCE_BREAK.split(next_text.strip()) if part.strip()]
    return (prev_parts[-1] if prev_parts else prev_text.strip()), (next_parts[0] if next_parts else next_text.strip())


def _overlap_tail(text: str, max_chars: int) -> str:
    if max_chars <= 0 or not text:
        return ""
    if len(text) <= max_chars:
        return text.strip()
    target = len(text) - max_chars
    boundary = _WORD_BREAK.search(text, target)
    start = boundary.end() if boundary else target
    return text[start:].strip()


async def _merge_cross_page_chunks(
    chunks: list[ChunkInput],
    *,
    doc_id: str,
    chunk_size: int,
    chunk_overlap: int,
    embed_starts: Callable[[list[str]], Awaitable[list[list[float]]]] | None,
) -> list[ChunkInput]:
    """Stage 2: reconcile prose chunks split across consecutive page boundaries via syntax or semantics."""
    if len(chunks) < 2:
        return chunks

    eligible_pairs: list[tuple[int, bool]] = []
    semantic_candidates: list[tuple[int, str, str]] = []
    for index in range(len(chunks) - 1):
        prev, nxt = chunks[index], chunks[index + 1]
        if prev.page_end != nxt.page_number - 1:
            continue
        if not (_is_mergeable_prose(prev) and _is_mergeable_prose(nxt)):
            continue
        first_line = next((line.strip() for line in nxt.content.splitlines() if line.strip()), "")
        if _is_heading(first_line):
            continue
        if nxt.section_title is not None and nxt.section_title != prev.section_title:
            continue
        syntactic = not bool(_SENTENCE_END.search(prev.content.rstrip()))
        if syntactic:
            eligible_pairs.append((index, False))
        elif embed_starts and len(semantic_candidates) < _CROSS_PAGE_PAIR_BUDGET:
            left_sentence, right_sentence = _boundary_sentences(prev.content, nxt.content)
            if left_sentence and right_sentence:
                semantic_candidates.append((index, left_sentence, right_sentence))

    semantic_matches: set[int] = set()
    if semantic_candidates and embed_starts:
        flat_texts = [text for _, left, right in semantic_candidates for text in (left, right)]
        try:
            vectors = await embed_starts(flat_texts)
        except (ConfigurationError, ExternalServiceError, TypeError, ValueError):
            vectors = []
        if len(vectors) == len(flat_texts):
            for pair_pos, (chunk_pos, _, _) in enumerate(semantic_candidates):
                score = _cosine_similarity(vectors[pair_pos * 2], vectors[pair_pos * 2 + 1])
                if score is not None and score >= _CROSS_PAGE_SIMILARITY_THRESHOLD:
                    semantic_matches.add(chunk_pos)

    merge_kind: dict[int, bool] = {index: False for index, _ in eligible_pairs}
    for index in semantic_matches:
        merge_kind[index] = True

    if not merge_kind:
        return chunks

    merged: list[ChunkInput] = [chunks[0]]
    changed = False
    for index in range(1, len(chunks)):
        nxt = chunks[index]
        is_semantic = merge_kind.get(index - 1)
        if is_semantic is None:
            merged.append(nxt)
            continue
        prev = merged[-1]
        combined = f"{prev.content} {nxt.content}"
        if len(combined) <= chunk_size:
            merged[-1] = prev.model_copy(
                update={
                    "content": combined,
                    "page_end": nxt.page_end or nxt.page_number,
                    "chunk_strategy": "semantic" if is_semantic else prev.chunk_strategy,
                }
            )
            changed = True
        elif chunk_overlap > 0:
            room = min(chunk_overlap, chunk_size - len(nxt.content) - 1)
            tail = _overlap_tail(prev.content, room)
            if tail:
                merged.append(
                    nxt.model_copy(
                        update={
                            "content": f"{tail} {nxt.content}",
                            "page_number": prev.page_end or prev.page_number,
                            "page_end": nxt.page_end or nxt.page_number,
                            "chunk_strategy": "semantic" if is_semantic else nxt.chunk_strategy,
                        }
                    )
                )
                changed = True
            else:
                merged.append(nxt)
        else:
            merged.append(nxt)

    if not changed:
        return chunks

    per_page_index: dict[int, int] = {}
    reindexed: list[ChunkInput] = []
    for chunk in merged:
        idx = per_page_index.get(chunk.page_number, 0)
        per_page_index[chunk.page_number] = idx + 1
        reindexed.append(
            chunk.model_copy(
                update={
                    "chunk_index": idx,
                    "chunk_id": make_chunk_id(doc_id, chunk.page_number, idx),
                }
            )
        )
    return reindexed


async def chunk_pages_adaptive(
    pages: list[ExtractedPage],
    *,
    doc_id: str,
    filename: str,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
    embed_starts: Callable[[list[str]], Awaitable[list[list[float]]]] | None = None,
    enable_cross_page: bool = True,
) -> list[ChunkInput]:
    """Two-stage chunking: per-page adaptive regions followed by cross-page semantic/syntactic reconciliation."""
    if chunk_size <= 0 or not 0 <= chunk_overlap < chunk_size:
        raise ValueError("Expected a positive chunk size and an overlap in [0, chunk_size)")

    chunks: list[ChunkInput] = []
    remaining_sentences = _SEMANTIC_SENTENCE_BUDGET
    for page in pages:
        chunk_index = 0
        for region in _partition(page, chunk_size):
            strategy = region.strategy
            if strategy == "fixed":
                pieces = split_page_text(region.text, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
            elif strategy == "table":
                pieces = _split_table(region.text, chunk_size, chunk_overlap)
                strategy = "structural"
            elif len(region.text) <= chunk_size:
                pieces = [region.text]
            else:
                groups = None
                if strategy == "recursive" and embed_starts and remaining_sentences >= 5:
                    sentences = [sentence.strip() for sentence in _SENTENCE_BREAK.split(region.text) if sentence.strip()]
                    if 5 <= len(sentences) <= remaining_sentences and all(
                        len(sentence) <= chunk_size for sentence in sentences
                    ):
                        remaining_sentences -= len(sentences)
                        try:
                            groups = _topic_groups(sentences, await embed_starts(sentences))
                        except (ConfigurationError, ExternalServiceError, TypeError, ValueError):
                            pass
                strategy = "semantic" if groups and len(groups) > 1 else "recursive"
                pieces = [
                    piece
                    for group in (groups if strategy == "semantic" and groups else [region.text])
                    for piece in _split_recursive(group, chunk_size, chunk_overlap)
                ]
            for piece in pieces:
                if not piece.strip():
                    continue
                chunks.append(
                    ChunkInput(
                        chunk_id=make_chunk_id(doc_id, page.page_number, chunk_index),
                        doc_id=doc_id,
                        filename=filename,
                        page_number=page.page_number,
                        page_end=page.page_number,
                        chunk_index=chunk_index,
                        content=piece.strip(),
                        chunk_strategy=strategy,
                        section_title=region.title,
                    )
                )
                chunk_index += 1
    if enable_cross_page:
        chunks = await _merge_cross_page_chunks(
            chunks,
            doc_id=doc_id,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            embed_starts=embed_starts,
        )
    return chunks


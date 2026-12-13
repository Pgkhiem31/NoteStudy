"""Server-side allowlisted citation verification, sanitization, and source formatting."""

from __future__ import annotations

import re
from collections.abc import Sequence
from itertools import groupby
from unicodedata import combining, normalize

from config.logging import get_logger
from graph.glossary import vietnamese_names
from graph.state import AnswerLanguage, ClaimCitation, ClaimItem, SourceCitation
from ingest.document_extractor import location_unit
from retrieval.models import PersistedBM25Chunk, RerankedChunk

EvidenceChunk = PersistedBM25Chunk | RerankedChunk
logger = get_logger("notestudy.citations")

DETERMINISTIC_INSUFFICIENT_CONTEXT_MESSAGE = (
    "Tài liệu được chọn không có đủ thông tin để trả lời câu hỏi này."
)
_LOCATION_UNIT = r"\b(?:trang|tr\.|mục|page|section|slide)"
_MODEL_LOCATION_REFERENCE = re.compile(rf"{_LOCATION_UNIT}\s*\d", re.IGNORECASE)
_MODEL_LOCATION_NUMBER = re.compile(rf"{_LOCATION_UNIT}\s*(\d+)", re.IGNORECASE)
_DOCUMENT_EXTENSION = re.compile(r"\.(?:pdf|docx|pptx)\b", re.IGNORECASE)
_EN_LOCATION_UNITS = {"trang": "page", "mục": "section", "slide": "slide"}
# A small model can swap one city for another when translating ("VNU Ho Chi Minh City" -> "ĐHQG Hà Nội").
# A claim naming one of these cities must cite a chunk that names it too, in any of its spellings.
_PLACES = {
    "Hà Nội": ("ha noi", "hanoi"),
    "Hồ Chí Minh": ("ho chi minh", "hcm", "hcmc", "hcmus", "sai gon", "saigon"),
    "Đà Nẵng": ("da nang", "danang"),
    "Hải Phòng": ("hai phong", "haiphong"),
    "Cần Thơ": ("can tho", "cantho"),
}


def _ascii_words(text: str) -> str:
    """Lowercase ASCII words separated and padded by single spaces: "ĐHQG-HCM" -> " dhqg hcm "."""
    folded = "".join(char for char in normalize("NFD", text.casefold().replace("đ", "d")) if not combining(char))
    return " " + " ".join(re.findall(r"[a-z0-9]+", folded)) + " "


def _unsupported_place(claim_text: str, chunks: Sequence[EvidenceChunk], language: AnswerLanguage) -> str | None:
    claim = _ascii_words(claim_text)
    evidence = None
    for place, spellings in _PLACES.items():
        if any(f" {spelling} " in claim for spelling in spellings):
            if evidence is None:
                excerpts = [chunk.content for chunk in chunks]
                if language == "vi":
                    excerpts += [vietnamese_names(excerpt) for excerpt in excerpts]
                evidence = _ascii_words(" ".join(excerpts))
            if not any(f" {spelling} " in evidence for spelling in spellings):
                return place
    return None


_MONTHS = {name: number for number, names in enumerate((
    ("jan", "january"), ("feb", "february"), ("mar", "march"), ("apr", "april"), ("may",), ("jun", "june"),
    ("jul", "july"), ("aug", "august"), ("sep", "sept", "september"), ("oct", "october"), ("nov", "november"),
    ("dec", "december")), start=1) for name in names}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_FORMULA = re.compile(r"\$\$.+?\$\$|\$[^$\n]+\$", re.DOTALL)
_DATE_PATTERNS = (
    (re.compile(r"(?<![\d.,/-])(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)"), (3, 2)),  # 2026-10-10
    (re.compile(r"(?<![\d.,/])(\d{1,2})/(\d{1,2})(?:/\d{2,4})?(?![\d/])"), (1, 2)),  # 10/10/2026, 10/10
    # A hyphen needs the year: "5-7 students" is a range.
    (re.compile(r"(?<![\d.,-])(\d{1,2})-(\d{1,2})-\d{2,4}(?![\d-])"), (1, 2)),
    (re.compile(r"(?<![\d.,])(\d{1,2})\.(\d{1,2})\.\d{4}(?!\d)"), (1, 2)),  # 10.10.2026
    (re.compile(r"\bngày\s*(\d{1,2})\s*tháng\s*(\d{1,2})", re.IGNORECASE), (1, 2)),
    (re.compile(rf"\b({_MONTH})\.?\s+(\d{{1,2}})(?!\d)", re.IGNORECASE), (2, 1)),  # October 10
    (re.compile(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH})\b", re.IGNORECASE), (1, 2)),
)
# Number words a translation may turn into digits ("Three ways" -> "3 cách").
_NUMBER_WORDS = {word: str(number) for number, words in enumerate((
    ("zero", "không"), ("one", "một", "once"), ("two", "hai", "twice"), ("three", "ba"), ("four", "bốn", "tư"),
    ("five", "năm", "lăm"), ("six", "sáu"), ("seven", "bảy"), ("eight", "tám"), ("nine", "chín"),
    ("ten", "mười"), ("eleven",), ("twelve",)), start=0) for word in words}
_LIST_PREFIX = re.compile(r"^\s*\d{1,2}[.)]\s+")


def _dates(text: str) -> set[tuple[int, int]]:
    """(day, month) of each date written in the text."""
    found = set()
    text = _FORMULA.sub(" ", text)  # "$1/2$" is a fraction, not the 1st of February
    for pattern, (day_group, month_group) in _DATE_PATTERNS:
        for match in pattern.finditer(text):
            day, month = match.group(day_group), match.group(month_group)
            month_number = _MONTHS[month.casefold()] if month.casefold() in _MONTHS else int(month)
            if 1 <= int(day) <= 31 and 1 <= month_number <= 12:
                found.add((int(day), month_number))
    return found


def _number_key(number: str) -> str:
    """Normalize decimal and thousands separators while preserving the sign."""
    sign = "-" if number[0] in "-−" else ""
    unsigned = number.lstrip("-−")
    parts = re.split(r"[.,]", unsigned)
    thousands = re.fullmatch(r"[1-9]\d{0,2}[.,]\d{3}", unsigned)
    mixed = re.fullmatch(r"[1-9]\d{0,2}(?:(?:,\d{3})+\.\d+|(?:\.\d{3})+,\d+)", unsigned)
    if (len(parts) == 2 and not thousands) or mixed:
        whole = "".join(parts[:-1]).lstrip("0") or "0"
        fraction = parts[-1].rstrip("0")
        return sign + whole + ("." + fraction if fraction else "")
    return sign + ("".join(parts).lstrip("0") or "0")


def _numbers(text: str, *, standalone: bool = False) -> set[str]:
    """The numbers of the text as _number_key writes them.

    standalone leaves out numbers inside names such as "R5", "G2.2" or "C1", which are labels, not figures.
    """
    # A minus sign is one only when no letter or digit comes before it: "5-7" is a range.
    sign = r"(?:(?<![^\W_])[-−](?=\d))?"
    # Neither a letter nor a digit may touch the number, or "CSC10014" would yield "14".
    pattern = sign + (r"(?<![^\W_])\d+(?:[.,]\d+)*(?![^\W_])" if standalone else r"\d+(?:[.,]\d+)*")
    return {_number_key(number) for number in re.findall(pattern, text)}


# "năm" is five only as a count: not in "năm 2026", "năm học", "hằng năm".
_YEAR_NAM = re.compile(
    r"(?<=\d)\s+năm\b|\b(?:(?:hằng|hàng|mỗi|các|nhiều|những|cả)\s+năm|"
    r"năm(?=\s*\d|\s+(?:học|nay|ngoái|qua|tới|sau|trước)\b))", re.IGNORECASE,
)


_STEP_LABEL = re.compile(r"\b(giai đoạn|bước|step|phase|stage)\s+\d{1,2}\b", re.IGNORECASE)
# "(1) ... (2) ..." or "1) ..." numbers the items of a list written inside one sentence.
_INLINE_ITEM = re.compile(r"(?:(?<=^)|(?<=[\s:;,]))\(?\d{1,2}\)(?=\s+\w)")


def missing_figures(text: str, evidence: str) -> list[str]:
    """Dates ("10/10") and numbers of the text that the evidence does not state, such as a made-up deadline."""
    lines = "\n".join(_LIST_PREFIX.sub("", line) for line in text.splitlines())  # "1. ..." numbers a list
    lines = _STEP_LABEL.sub(r"\1", lines)  # "Giai đoạn 1" numbers the stages too
    lines = _INLINE_ITEM.sub("", lines)
    evidence_dates = _dates(evidence)
    missing = [f"{day}/{month}" for day, month in sorted(_dates(lines) - evidence_dates)]
    # "September 15" supports the 9 of "15 tháng 9".
    stated = _numbers(evidence)
    # "-5 °C" in the evidence also supports "âm 5 độ" (the sign is written as a word); the other way round needs it.
    evidence_numbers = stated | {number.lstrip("-") for number in stated} | {
        str(part) for date in evidence_dates for part in date} | {
        _NUMBER_WORDS[word] for word in re.findall(r"\w+", _YEAR_NAM.sub(" ", evidence).casefold()) if word in _NUMBER_WORDS}
    if not missing:
        missing = sorted(_numbers(lines, standalone=True) - evidence_numbers)
    return missing


def _unsupported_figure(claim_text: str, chunks: Sequence[EvidenceChunk]) -> str | None:
    missing = missing_figures(claim_text, " ".join(chunk.content for chunk in chunks))
    return missing[0] if missing else None


def insufficient_context_message(language: AnswerLanguage) -> str:
    if language == "en":
        return "The selected documents do not contain enough information to answer this question."
    return DETERMINISTIC_INSUFFICIENT_CONTEXT_MESSAGE


def _citation_location(filename: str, page_number: int, page_end: int | None, language: AnswerLanguage) -> str:
    unit = location_unit(filename)
    if language == "en":
        unit = _EN_LOCATION_UNITS[unit]
    if page_end is not None and page_end > page_number:
        plural = "s" if language == "en" else ""
        return f"{unit}{plural} {page_number}–{page_end}"
    return f"{unit} {page_number}"


def verify_claims_and_build_citations(
    *,
    claims: list[ClaimItem],
    reranked_chunks: Sequence[EvidenceChunk],
    language: AnswerLanguage = "vi",
    document_labels: dict[str, str] | None = None,
) -> tuple[list[ClaimCitation], list[SourceCitation], str]:
    """Verify claims against allowlisted chunks and construct server-side citations.

    Security & integrity rules:
    - Only chunk_ids present in `reranked_chunks` are allowlisted.
    - Discard/reject claims with empty text or zero allowlisted chunk references.
    - File and page citations are constructed strictly from chunk metadata, never model text.
    - Construct a final answer combining claims with inline citations and a deduplicated sources section.
    """
    if not claims or not reranked_chunks:
        return [], [], insufficient_context_message(language)

    allowlist = {chunk.chunk_id: chunk for chunk in reranked_chunks}
    verified_claims: list[ClaimCitation] = []
    used_chunk_ids: list[str] = []

    for raw in claims:
        claim_text = (raw.text or "").strip()
        if not claim_text:
            continue

        # Keep only chunk_ids that exist in the allowlist
        valid_chunk_ids = list(dict.fromkeys(cid for cid in raw.chunk_ids if cid in allowlist))
        if not valid_chunk_ids:
            # Reject unsourced or malformed claim
            continue
        # A model-written "trang 3" is a made-up location; "Điều 5 mục 2" copied from the cited text is content.
        # The unit may be translated ("section 2" -> "mục 2"), so the cited text needs any unit with that number.
        cited_text = " ".join(allowlist[cid].content for cid in valid_chunk_ids)
        if any(not re.search(rf"{_LOCATION_UNIT}\s*{number}(?!\d)", cited_text, re.IGNORECASE)
               for number in _MODEL_LOCATION_NUMBER.findall(claim_text)):
            continue
        place = _unsupported_place(claim_text + " " + raw.heading, [allowlist[cid] for cid in valid_chunk_ids], language)
        if place:
            logger.warning("claim_rejected reason=place_not_in_cited_chunks place=%s", place)
            continue
        figure = _unsupported_figure(claim_text, [allowlist[cid] for cid in valid_chunk_ids])
        if figure:
            logger.warning("claim_rejected reason=figure_not_in_cited_chunks figure=%s", figure)
            continue

        citation_labels: dict[str, None] = {}
        for cid in valid_chunk_ids:
            chunk = allowlist[cid]
            location = _citation_location(chunk.filename, chunk.page_number, chunk.page_end, language)
            citation_labels[f"{chunk.filename}, {location}"] = None
            if cid not in used_chunk_ids:
                used_chunk_ids.append(cid)

        inline_tag = " ".join(f"[{label}]" for label in citation_labels)
        heading = " ".join(raw.heading.split())
        if len(heading) > 100 or _MODEL_LOCATION_REFERENCE.search(heading) or _DOCUMENT_EXTENSION.search(heading):
            heading = ""
        verified_claims.append(
            ClaimCitation(
                text=claim_text,
                chunk_ids=valid_chunk_ids,
                citations=list(citation_labels),
                inline_tag=inline_tag,
                heading=heading,
                document=(document_labels or {}).get(allowlist[valid_chunk_ids[0]].doc_id, ""),
            )
        )

    if not verified_claims:
        return [], [], insufficient_context_message(language)

    # Build deduplicated sources list in order of appearance
    by_page: dict[tuple[str, int, int], SourceCitation] = {}
    for cid in used_chunk_ids:
        chunk = allowlist[cid]
        key = (chunk.doc_id, chunk.page_number, chunk.page_end or chunk.page_number)
        if key in by_page:
            by_page[key].passages[cid] = chunk.content
            continue
        # Extract short preview snippet (first 160 characters)
        snippet = chunk.content[:160].strip().replace("\n", " ")
        if len(chunk.content) > 160:
            snippet += "..."
        by_page[key] = SourceCitation(
            doc_id=chunk.doc_id,
            filename=chunk.filename,
            page_number=chunk.page_number,
            page_end=chunk.page_end,
            chunk_id=chunk.chunk_id,
            snippet=snippet,
            passages={cid: chunk.content},
        )
    sources = list(by_page.values())

    # Format final combined text answer
    claim_paragraphs = []
    for number, (document, document_claims) in enumerate(
        groupby(verified_claims, key=lambda claim: claim.document), start=1
    ):
        if document:
            claim_paragraphs.append(f"## {number}. {document}")
        for heading, section_claims in groupby(document_claims, key=lambda claim: claim.heading):
            if heading:
                claim_paragraphs.append(f"{'###' if document else '##'} {heading}")
            claim_paragraphs.extend(f"- {claim.text} {claim.inline_tag}" if document else f"{claim.text} {claim.inline_tag}"
                                    for claim in section_claims)
    answer_body = "\n\n".join(claim_paragraphs)

    source_lines = [
        f"- {src.filename} ({_citation_location(src.filename, src.page_number, src.page_end, language)})"
        for src in sources
    ]
    sources_heading = "Sources" if language == "en" else "Nguồn"
    sources_section = f"\n\n{sources_heading}\n" + "\n".join(source_lines)
    full_answer = f"{answer_body}\n{sources_section}"

    return verified_claims, sources, full_answer

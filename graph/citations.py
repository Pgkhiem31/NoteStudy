"""Server-side allowlisted citation verification, sanitization, and source formatting."""

from __future__ import annotations

import re
from collections.abc import Sequence
from itertools import groupby
from unicodedata import combining, normalize

from config.logging import get_logger
from graph.state import AnswerLanguage, ClaimCitation, ClaimItem, SourceCitation
from ingest.document_extractor import location_unit
from retrieval.models import PersistedBM25Chunk, RerankedChunk

EvidenceChunk = PersistedBM25Chunk | RerankedChunk
logger = get_logger("notestudy.citations")

DETERMINISTIC_INSUFFICIENT_CONTEXT_MESSAGE = (
    "Tài liệu được chọn không có đủ thông tin để trả lời câu hỏi này."
)
_MODEL_LOCATION_REFERENCE = re.compile(r"\b(?:trang|tr\.|mục|page|section|slide)\s*\d", re.IGNORECASE)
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


def _unsupported_place(claim_text: str, chunks: Sequence[EvidenceChunk]) -> str | None:
    claim = _ascii_words(claim_text)
    evidence = None
    for place, spellings in _PLACES.items():
        if any(f" {spelling} " in claim for spelling in spellings):
            evidence = evidence or _ascii_words(" ".join(chunk.content for chunk in chunks))
            if not any(f" {spelling} " in evidence for spelling in spellings):
                return place
    return None


def insufficient_context_message(language: AnswerLanguage) -> str:
    if language == "en":
        return "The selected documents do not contain enough information to answer this question."
    return DETERMINISTIC_INSUFFICIENT_CONTEXT_MESSAGE


def _citation_location(filename: str, number: int, language: AnswerLanguage) -> str:
    unit = location_unit(filename)
    return f"{_EN_LOCATION_UNITS[unit] if language == 'en' else unit} {number}"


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
        if not claim_text or _MODEL_LOCATION_REFERENCE.search(claim_text):
            continue

        # Keep only chunk_ids that exist in the allowlist
        valid_chunk_ids = list(dict.fromkeys(cid for cid in raw.chunk_ids if cid in allowlist))
        if not valid_chunk_ids:
            # Reject unsourced or malformed claim
            continue
        place = _unsupported_place(claim_text + " " + raw.heading, [allowlist[cid] for cid in valid_chunk_ids])
        if place:
            logger.warning("claim_rejected reason=place_not_in_cited_chunks place=%s", place)
            continue

        citation_labels: dict[str, None] = {}
        for cid in valid_chunk_ids:
            chunk = allowlist[cid]
            location = _citation_location(chunk.filename, chunk.page_number, language)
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
    sources: list[SourceCitation] = []
    seen_sources: set[tuple[str, int]] = set()
    for cid in used_chunk_ids:
        chunk = allowlist[cid]
        key = (chunk.doc_id, chunk.page_number)
        if key in seen_sources:
            continue
        seen_sources.add(key)
        # Extract short preview snippet (first 160 characters)
        snippet = chunk.content[:160].strip().replace("\n", " ")
        if len(chunk.content) > 160:
            snippet += "..."
        sources.append(
            SourceCitation(
                doc_id=chunk.doc_id,
                filename=chunk.filename,
                page_number=chunk.page_number,
                chunk_id=chunk.chunk_id,
                snippet=snippet,
            )
        )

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
        f"- {src.filename} ({_citation_location(src.filename, src.page_number, language)})"
        for src in sources
    ]
    sources_heading = "Sources" if language == "en" else "Nguồn"
    sources_section = f"\n\n{sources_heading}\n" + "\n".join(source_lines)
    full_answer = f"{answer_body}\n{sources_section}"

    return verified_claims, sources, full_answer

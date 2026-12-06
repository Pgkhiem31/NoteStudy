"""Deterministic document IDs, stable chunk IDs, and within-page character chunking."""

from __future__ import annotations

import hashlib
import unicodedata

from ingest.models import ChunkInput, ExtractedPage


def compute_doc_id(
    pdf_bytes: bytes, *, embedding_model: str | None = None, note_id: str | None = None,
    office_format: str | None = None,
) -> str:
    """Hash an upload deterministically within its embedding corpus."""
    digest = hashlib.sha256()
    if note_id is not None:
        digest.update(b"notestudy:note:")
        digest.update(note_id.encode("utf-8"))
        digest.update(b"\x00")
    if embedding_model is not None:
        digest.update(b"notestudy:embedding:")
        digest.update(embedding_model.encode("utf-8"))
        digest.update(b"\x00")
    if office_format is not None:
        digest.update(b"notestudy:format:")
        digest.update(office_format.encode("ascii"))
        digest.update(b"\x00")
    digest.update(pdf_bytes)
    return digest.hexdigest()


def make_chunk_id(doc_id: str, page_number: int, chunk_index: int) -> str:
    """Return stable deterministic chunk identifier scoped to document, page, and index."""
    return f"{doc_id}:p{page_number}:c{chunk_index}"


def split_page_text(
    text: str,
    *,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[str]:
    """Split a single page's NFC-normalized text into overlapping character chunks."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be in [0, chunk_size)")

    normalized = unicodedata.normalize("NFC", text).strip()
    if not normalized:
        return []

    if len(normalized) <= chunk_size:
        return [normalized]

    step = chunk_size - chunk_overlap
    chunks: list[str] = []
    start = 0
    text_len = len(normalized)

    while start < text_len:
        end = min(start + chunk_size, text_len)
        piece = normalized[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= text_len:
            break
        start += step

    return chunks


def chunk_pages(
    pages: list[ExtractedPage],
    *,
    doc_id: str,
    filename: str,
    chunk_size: int = 800,
    chunk_overlap: int = 120,
) -> list[ChunkInput]:
    """Chunk extracted pages independently without crossing page boundaries."""
    chunks: list[ChunkInput] = []
    for page in pages:
        page_pieces = split_page_text(
            page.text,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        for chunk_index, content in enumerate(page_pieces):
            chunks.append(
                ChunkInput(
                    chunk_id=make_chunk_id(doc_id, page.page_number, chunk_index),
                    doc_id=doc_id,
                    filename=filename,
                    page_number=page.page_number,
                    chunk_index=chunk_index,
                    content=content,
                )
            )
    return chunks

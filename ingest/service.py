"""Orchestrates document validation, extraction, chunking, concurrent tokenization, async batch embedding, and transactional persistence."""

from __future__ import annotations

import asyncio
import time
import unicodedata
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from config.errors import ValidationError
from config.logging import get_logger, log_stage_event
from config.settings import Settings
from ingest.adaptive_chunker import chunk_pages_adaptive
from ingest.chunker import compute_doc_id
from ingest.document_extractor import extract_document, location_unit, require_supported_document
from ingest.models import ChunkInput, IngestResult
from ingest.tokenizer import TokenizedText, VietnameseTokenizer
from retrieval.interfaces import DocumentRepository, EmbeddingProvider


def _clean_filename(filename: str | None) -> str:
    name = Path((filename or "tai_lieu.pdf").replace("\\", "/")).name.strip()
    name = unicodedata.normalize("NFC", name.replace("\x00", ""))
    return name or "tai_lieu.pdf"


def _index_text(chunk: ChunkInput) -> str:
    if chunk.section_title and not chunk.content.startswith(chunk.section_title):
        return f"{chunk.section_title}\n{chunk.content}"
    return chunk.content


def _clean_tags(tags: Iterable[str] | None) -> list[str]:
    if not tags:
        return []
    seen: dict[str, None] = {}
    for raw in tags:
        cleaned = raw.strip()
        if cleaned:
            seen[cleaned] = None
    return list(seen.keys())


class IngestService:
    """Handles end-to-end atomic indexing with duplicate byte idempotency."""

    def __init__(
        self,
        *,
        settings: Settings,
        repository: DocumentRepository,
        embedder: EmbeddingProvider,
        tokenizer: VietnameseTokenizer | None = None,
    ) -> None:
        self._settings = settings
        self._repository = repository
        self._embedder = embedder
        self._tokenizer = tokenizer or VietnameseTokenizer(
            fold_accents=settings.tokenizer_fold_accents,
            include_bigrams=settings.tokenizer_include_bigrams,
        )
        self._logger = get_logger("notestudy.ingest", settings.log_level)
        self._chunking_version = (
            f"adaptive-v6:{settings.chunk_size}:{settings.chunk_overlap}:"
            f"{int(self._tokenizer.fold_accents)}:{int(self._tokenizer.include_bigrams)}"
        )

    def document_id(self, content: bytes, filename: str, note_id: str | None) -> str:
        extension = require_supported_document(_clean_filename(filename))
        return compute_doc_id(
            content, embedding_model=self._settings.gemini_embedding_model, note_id=note_id,
            office_format=None if extension == ".pdf" else extension,
        )

    def chunking_version(self, filename: str) -> str:
        if require_supported_document(filename) in {".docx", ".pptx"}:
            return self._chunking_version + ":office-v2"
        return self._chunking_version

    async def ingest_document(
        self,
        *,
        content: bytes,
        filename: str,
        title: str | None = None,
        tags: list[str] | None = None,
        note_id: str | None = None,
    ) -> IngestResult:
        """Validate, extract, tokenize, embed, and atomically persist a document."""
        started = time.perf_counter()
        safe_filename = _clean_filename(filename)

        if len(content) > self._settings.max_upload_bytes:
            max_mb = self._settings.max_upload_bytes // (1024 * 1024)
            raise ValidationError(
                f"Tệp '{safe_filename}' vượt quá giới hạn dung lượng {max_mb} MB.",
                log_message="Document upload exceeded max_upload_bytes",
                status_code=413,
            )

        doc_id = self.document_id(content, safe_filename, note_id)

        # Fast-path idempotency check before spending embedding API quota.
        existing = await self._repository.get_document(doc_id)
        version = self.chunking_version(safe_filename)
        if existing is not None and existing.chunking_version == version:
            log_stage_event(
                self._logger,
                "ingest_duplicate",
                counts={"pages": existing.page_count, "chunks": existing.chunk_count},
                duration_ms=(time.perf_counter() - started) * 1000.0,
            )
            return IngestResult(
                status="duplicate",
                is_duplicate=True,
                document=existing,
                message=(
                    f"Tài liệu '{existing.filename}' đã tồn tại trong hệ thống; "
                    "giữ nguyên bản ghi và tên tệp hiện có."
                ),
            )

        extraction = await asyncio.to_thread(extract_document, content, safe_filename)
        chunks = await chunk_pages_adaptive(
            extraction.pages,
            page_count=extraction.page_count,
            doc_id=doc_id,
            filename=existing.filename if existing else safe_filename,
            chunk_size=self._settings.chunk_size,
            chunk_overlap=self._settings.chunk_overlap,
            embed_starts=self._embed_in_batches,
        )
        if not chunks:
            raise ValidationError(
                f"Không tạo được đoạn văn bản nào từ tệp '{safe_filename}'.",
                log_message="Zero chunks generated after document extraction",
            )

        # Run tokenization concurrently and stage embedding batches asynchronously.
        index_texts = [_index_text(chunk) for chunk in chunks]

        def tokenize_chunks() -> list[TokenizedText]:
            return [self._tokenizer.tokenize(text) for text in index_texts]

        tokenized_task = asyncio.to_thread(tokenize_chunks)
        embeddings_task = self._embed_in_batches(index_texts)

        tokenized_list, embeddings = await asyncio.gather(tokenized_task, embeddings_task)

        if len(embeddings) != len(chunks):
            raise RuntimeError("Embedding count mismatch during ingest")

        enriched_chunks: list[ChunkInput] = []
        for chunk, tok, vector in zip(chunks, tokenized_list, embeddings):
            enriched_chunks.append(
                chunk.model_copy(
                    update={
                        "tokens": tok.tokens,
                        "term_freqs": tok.term_freqs,
                        "doc_len": tok.doc_len,
                        "embedding": vector,
                    }
                )
            )

        cleaned_title = title.strip() if title and title.strip() else None
        cleaned_tags = _clean_tags(tags)

        saved_doc, is_duplicate = await self._repository.upsert_document_with_chunks(
            doc_id=doc_id,
            filename=safe_filename,
            title=cleaned_title,
            tags=cleaned_tags,
            page_count=extraction.page_count,
            blank_pages=extraction.blank_pages,
            chunks=enriched_chunks,
            chunking_version=version,
        )

        duration_ms = (time.perf_counter() - started) * 1000.0
        if is_duplicate:
            log_stage_event(
                self._logger,
                "ingest_duplicate_race",
                counts={"pages": saved_doc.page_count, "chunks": saved_doc.chunk_count},
                duration_ms=duration_ms,
            )
            return IngestResult(
                status="duplicate",
                is_duplicate=True,
                document=saved_doc,
                message=(
                    f"Tài liệu '{saved_doc.filename}' đã tồn tại trong hệ thống; "
                    "giữ nguyên bản ghi và tên tệp hiện có."
                ),
            )

        log_stage_event(
            self._logger,
            "ingest_commit",
            counts={
                "pages": saved_doc.page_count,
                "chunks": saved_doc.chunk_count,
                "blank_pages": len(saved_doc.blank_pages),
            },
            duration_ms=duration_ms,
            extra={"chunk_strategies": dict(Counter(chunk.chunk_strategy for chunk in chunks))},
        )

        unit = location_unit(saved_doc.filename)
        if saved_doc.blank_pages:
            blank_str = ", ".join(str(p) for p in saved_doc.blank_pages)
            return IngestResult(
                status="partial_blank",
                is_duplicate=False,
                document=saved_doc,
                message=(
                    f"Đã lập chỉ mục '{saved_doc.filename}' ({saved_doc.chunk_count} đoạn từ "
                    f"{saved_doc.page_count} {unit}). Bỏ qua {unit} trống: {blank_str}."
                ),
            )

        return IngestResult(
            status="indexed",
            is_duplicate=False,
            document=saved_doc,
            message=(
                f"Đã lập chỉ mục thành công '{saved_doc.filename}' "
                f"({saved_doc.page_count} {unit}, {saved_doc.chunk_count} đoạn)."
            ),
        )

    async def _embed_in_batches(self, texts: list[str]) -> list[list[float]]:
        """Embed chunk texts in staged async batches with bounded concurrency."""
        batch_size = self._settings.embedding_batch_size
        batches = [texts[i : i + batch_size] for i in range(0, len(texts), batch_size)]
        semaphore = asyncio.Semaphore(4)

        async def _run_batch(batch: list[str]) -> list[list[float]]:
            async with semaphore:
                return await self._embedder.embed_texts(batch)

        batch_results = await asyncio.gather(*(_run_batch(batch) for batch in batches))
        flattened: list[list[float]] = []
        for result in batch_results:
            flattened.extend(result)
        return flattened

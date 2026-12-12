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

_PIPELINE_STAGE_WORKERS = 2
_DEFAULT_STAGE_BATCH_SIZE = 25


def _clean_filename(filename: str | None) -> str:
    name = Path((filename or "tai_lieu.pdf").replace("\\", "/")).name.strip()
    name = unicodedata.normalize("NFC", name.replace("\x00", ""))
    return name or "tai_lieu.pdf"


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
            f"adaptive-v3:{settings.chunk_size}:{settings.chunk_overlap}:"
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
            doc_id=doc_id,
            filename=existing.filename if existing else safe_filename,
            chunk_size=self._settings.chunk_size,
            chunk_overlap=self._settings.chunk_overlap,
            embed_starts=self._embed_in_batches,
            enable_cross_page=safe_filename.lower().endswith(".pdf"),
        )
        if not chunks:
            raise ValidationError(
                f"Không tạo được đoạn văn bản nào từ tệp '{safe_filename}'.",
                log_message="Zero chunks generated after document extraction",
            )

        # Run tokenization concurrently with embedding; when the repository supports batched staging,
        # pipeline embedding and DB staging so batches upload while later batches are still embedding.
        def tokenize_chunks() -> list[TokenizedText]:
            return [self._tokenizer.tokenize(chunk.content) for chunk in chunks]

        cleaned_title = title.strip() if title and title.strip() else None
        cleaned_tags = _clean_tags(tags)

        if hasattr(self._repository, "stage_chunks_batch") and hasattr(self._repository, "finish_document_index"):
            saved_doc, is_duplicate = await self._pipeline_embed_and_stage(
                doc_id=doc_id,
                filename=safe_filename,
                title=cleaned_title,
                tags=cleaned_tags,
                page_count=extraction.page_count,
                blank_pages=extraction.blank_pages,
                chunks=chunks,
                tokenized_list=await asyncio.to_thread(tokenize_chunks),
                chunking_version=version,
            )
        else:
            tokenized_task = asyncio.to_thread(tokenize_chunks)
            embeddings_task = self._embed_in_batches([chunk.content for chunk in chunks])

            tokenized_list, embeddings = await asyncio.gather(tokenized_task, embeddings_task)

            if len(embeddings) != len(chunks):
                raise RuntimeError("Embedding count mismatch during ingest")

            enriched_chunks: list[ChunkInput] = [
                chunk.model_copy(
                    update={
                        "tokens": tok.tokens,
                        "term_freqs": tok.term_freqs,
                        "doc_len": tok.doc_len,
                        "embedding": vector,
                    }
                )
                for chunk, tok, vector in zip(chunks, tokenized_list, embeddings)
            ]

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

    async def _pipeline_embed_and_stage(
        self,
        *,
        doc_id: str,
        filename: str,
        title: str | None,
        tags: list[str],
        page_count: int,
        blank_pages: list[int],
        chunks: list[ChunkInput],
        tokenized_list: list[TokenizedText],
        chunking_version: str,
    ):
        """Overlap embedding and Supabase batch staging: batch 0 clears stale rows first, then batches 1..N run in parallel."""
        batch_size = max(1, min(self._settings.embedding_batch_size, _DEFAULT_STAGE_BATCH_SIZE))
        batches = [
            (chunks[start : start + batch_size], tokenized_list[start : start + batch_size])
            for start in range(0, len(chunks), batch_size)
        ]

        def _attach(chunk_slice: list[ChunkInput], tok_slice: list[TokenizedText], vectors: list[list[float]]) -> list[ChunkInput]:
            if len(vectors) != len(chunk_slice):
                raise RuntimeError("Embedding count mismatch during ingest")
            return [
                chunk.model_copy(
                    update={
                        "tokens": tok.tokens,
                        "term_freqs": tok.term_freqs,
                        "doc_len": tok.doc_len,
                        "embedding": vector,
                    }
                )
                for chunk, tok, vector in zip(chunk_slice, tok_slice, vectors)
            ]

        first_chunks, first_tokens = batches[0]
        first_vectors = await self._embedder.embed_texts([chunk.content for chunk in first_chunks])
        first_enriched = _attach(first_chunks, first_tokens, first_vectors)

        if len(batches) == 1:
            await self._repository.stage_chunks_batch(doc_id=doc_id, chunks=first_enriched, first=True)
            return await self._repository.finish_document_index(
                doc_id=doc_id,
                filename=filename,
                title=title,
                tags=tags,
                page_count=page_count,
                blank_pages=blank_pages,
                chunking_version=chunking_version,
            )

        first_staged = asyncio.Event()
        queue: asyncio.Queue[list[ChunkInput] | None] = asyncio.Queue(maxsize=_PIPELINE_STAGE_WORKERS * 2)
        worker_count = min(_PIPELINE_STAGE_WORKERS, len(batches) - 1)

        async def _stage_first() -> None:
            await self._repository.stage_chunks_batch(doc_id=doc_id, chunks=first_enriched, first=True)
            first_staged.set()

        async def _produce() -> None:
            for chunk_slice, tok_slice in batches[1:]:
                vectors = await self._embedder.embed_texts([chunk.content for chunk in chunk_slice])
                await queue.put(_attach(chunk_slice, tok_slice, vectors))
            for _ in range(worker_count):
                await queue.put(None)

        async def _consume() -> None:
            await first_staged.wait()
            while True:
                item = await queue.get()
                if item is None:
                    return
                await self._repository.stage_chunks_batch(doc_id=doc_id, chunks=item, first=False)

        tasks = [
            asyncio.create_task(_stage_first()),
            asyncio.create_task(_produce()),
            *(asyncio.create_task(_consume()) for _ in range(worker_count)),
        ]
        try:
            pending = set(tasks)
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_EXCEPTION)
                for finished in done:
                    exc = finished.exception()
                    if exc is not None:
                        for task in pending:
                            task.cancel()
                        await asyncio.gather(*pending, return_exceptions=True)
                        raise exc
        except BaseException:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise

        return await self._repository.finish_document_index(
            doc_id=doc_id,
            filename=filename,
            title=title,
            tags=tags,
            page_count=page_count,
            blank_pages=blank_pages,
            chunking_version=chunking_version,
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

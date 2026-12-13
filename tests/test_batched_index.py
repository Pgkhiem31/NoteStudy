"""A file is indexed in small batches and turns ready only after the last one."""

from unittest.mock import AsyncMock

import pytest

from config.errors import ExternalServiceError
from ingest.models import ChunkInput, ExtractedPage, PdfExtractionResult
from ingest.service import IngestService
from ingest.tokenizer import VietnameseTokenizer
from retrieval.supabase_store import _INDEX_BATCH_CHUNKS, SupabaseStore
from tests.conftest import InMemoryDocumentRepository, MockEmbeddingProvider


class Recorder(SupabaseStore):
    def __init__(self, test_settings, failures=()):
        super().__init__(settings=test_settings)
        self.calls = []
        self.failures = list(failures)  # an error to raise on the next calls, in order

    async def _rpc(self, fn_name, payload):
        if fn_name == "stage_chunks" and self.failures:
            raise self.failures.pop(0)
        self.calls.append((fn_name, payload))
        return [{"doc_id": "d", "filename": "f.pdf", "page_count": 1, "chunk_count": 0}] if fn_name != "stage_chunks" else 1


def chunks(count):
    return [ChunkInput(chunk_id=f"c{i}", doc_id="d", filename="f.pdf", page_number=1, chunk_index=i, content="x",
                       embedding=[0.5, 0.25], tokens=["x"], term_freqs={"x": 1}, doc_len=1) for i in range(count)]


async def index(store, count):
    return await store.upsert_document_with_chunks(doc_id="d", filename="f.pdf", title=None, tags=[], page_count=1,
                                                   blank_pages=[], chunks=chunks(count), chunking_version="v")


async def test_chunks_go_in_batches_and_the_file_is_finished_last(test_settings, monkeypatch):
    monkeypatch.setattr("retrieval.supabase_store._BATCH_RETRY_DELAY_SECONDS", 0)
    store = Recorder(test_settings)
    document, duplicate = await index(store, 2 * _INDEX_BATCH_CHUNKS + 3)
    assert [name for name, _ in store.calls] == ["stage_chunks"] * 3 + ["upsert_document_adaptive"]
    sizes = [len(payload["p_chunks"]) for name, payload in store.calls if name == "stage_chunks"]
    assert sizes == [_INDEX_BATCH_CHUNKS, _INDEX_BATCH_CHUNKS, 3]
    assert [payload["p_first"] for name, payload in store.calls if name == "stage_chunks"] == [True, False, False]
    staged = [chunk for name, payload in store.calls if name == "stage_chunks" for chunk in payload["p_chunks"]]
    assert [chunk["chunk_id"] for chunk in staged] == [f"c{i}" for i in range(2 * _INDEX_BATCH_CHUNKS + 3)]
    assert all("tokens" not in chunk and chunk["embedding"] == "[0.5,0.25]" for chunk in staged)
    assert "p_chunks" not in store.calls[-1][1]  # the closing request carries no chunks
    assert document.filename == "f.pdf" and not duplicate


async def test_a_file_without_chunks_still_clears_the_old_ones_and_finishes(test_settings):
    store = Recorder(test_settings)
    await index(store, 0)
    assert [(name, payload.get("p_first")) for name, payload in store.calls] == [
        ("stage_chunks", True), ("upsert_document_adaptive", None)]


async def test_a_dropped_connection_resends_the_batch_but_a_database_error_does_not(test_settings, monkeypatch):
    monkeypatch.setattr("retrieval.supabase_store._BATCH_RETRY_DELAY_SECONDS", 0)
    store = Recorder(test_settings, failures=[ExternalServiceError("drop", status_code=503)])
    await index(store, 5)
    assert [name for name, _ in store.calls] == ["stage_chunks", "upsert_document_adaptive"]  # sent again, once in the end

    broken = Recorder(test_settings, failures=[ExternalServiceError("bad", status_code=502)])
    with pytest.raises(ExternalServiceError):
        await index(broken, 5)
    assert not broken.calls  # no retry, and the file is never marked ready

    always_down = Recorder(test_settings, failures=[ExternalServiceError("drop", status_code=503)] * 5)
    with pytest.raises(ExternalServiceError):
        await index(always_down, 5)
    assert not [name for name, _ in always_down.calls if name == "upsert_document_adaptive"]


def test_postgres_timestamps_with_five_fraction_digits_are_read():
    # Python 3.10 datetime.fromisoformat rejects ".12345"; about 1 upload in 10 logged account_index_failed.
    from retrieval.supabase_store import _row_to_document_metadata
    row = {"doc_id": "d", "filename": "a.pdf", "page_count": 1, "chunk_count": 1,
           "uploaded_at": "2026-12-06T10:00:00.12345+00:00"}
    assert _row_to_document_metadata(row).uploaded_at.microsecond == 123450


async def test_ingest_indexes_section_titles_and_keeps_citation_text(test_settings, monkeypatch):
    pages = [
        ExtractedPage(page_number=1, text="Preface.\n6. Protocol\nFirst message."),
        ExtractedPage(page_number=2, text="Second message."),
    ]
    extraction = PdfExtractionResult(page_count=2, pages=pages)
    monkeypatch.setattr("ingest.service.extract_document", lambda *_: extraction)
    repository = InMemoryDocumentRepository()
    embedder = MockEmbeddingProvider()
    embed = AsyncMock(wraps=embedder.embed_texts)
    monkeypatch.setattr(embedder, "embed_texts", embed)
    tokenizer = VietnameseTokenizer()
    service = IngestService(settings=test_settings, repository=repository, embedder=embedder, tokenizer=tokenizer)

    # .docx: sections are not joined across pages, so the carried title shows on the second chunk.
    result = await service.ingest_document(content=b"example", filename="notes.docx")
    chunks = repository.chunks[result.document.doc_id]
    expected = ["Preface.", "6. Protocol\nFirst message.", "6. Protocol\nSecond message."]
    assert [text for call in embed.await_args_list for text in call.args[0]] == expected
    assert [c.content for c in chunks] == ["Preface.", expected[1], "Second message."]
    for chunk, text in zip(chunks, expected):
        tokens = tokenizer.tokenize(text)
        assert (chunk.tokens, chunk.term_freqs, chunk.doc_len) == (tokens.tokens, tokens.term_freqs, tokens.doc_len)
    assert result.document.chunking_version.startswith("adaptive-v6:")

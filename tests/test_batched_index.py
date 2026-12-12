"""A file is indexed in small batches and turns ready only after the last one."""

import pytest

from config.errors import ExternalServiceError
from ingest.models import ChunkInput
from retrieval.supabase_store import _INDEX_BATCH_CHUNKS, SupabaseStore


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


async def test_ingest_pipelines_embedding_and_parallel_staging_with_first_batch_barrier(test_settings):
    import asyncio
    from ingest.service import IngestService

    events: list[str] = []
    active_stages = 0
    peak_stages = 0

    class PipelinedStore(SupabaseStore):
        def __init__(self):
            super().__init__(settings=test_settings)
            self.staged_ids: list[str] = []
            self.finished = False

        async def _rpc(self, fn_name, payload):
            nonlocal active_stages, peak_stages
            if fn_name == "stage_chunks":
                first = payload["p_first"]
                events.append(f"stage_start:{'first' if first else 'next'}")
                active_stages += 1
                peak_stages = max(peak_stages, active_stages)
                await asyncio.sleep(0.03)
                active_stages -= 1
                self.staged_ids.extend(c["chunk_id"] for c in payload["p_chunks"])
                events.append(f"stage_end:{'first' if first else 'next'}")
                return len(payload["p_chunks"])
            self.finished = True
            events.append("finish")
            return [{"doc_id": payload["p_doc_id"], "filename": payload["p_filename"],
                     "page_count": payload["p_page_count"], "chunk_count": len(self.staged_ids)}]

    class SlowEmbedder:
        async def embed_texts(self, texts):
            events.append(f"embed:{len(texts)}")
            await asyncio.sleep(0.02)
            return [[0.5, 0.25] for _ in texts]

    store = PipelinedStore()
    service = IngestService(settings=test_settings, repository=store, embedder=SlowEmbedder())
    all_chunks = chunks(60)  # 3 batches: 25 + 25 + 10
    tokenized = [service._tokenizer.tokenize(c.content) for c in all_chunks]
    doc, duplicate = await service._pipeline_embed_and_stage(
        doc_id="d", filename="f.pdf", title=None, tags=[], page_count=3, blank_pages=[],
        chunks=all_chunks, tokenized_list=tokenized, chunking_version="v3",
    )
    assert not duplicate and store.finished and doc.chunk_count == 60
    assert sorted(store.staged_ids) == sorted(c.chunk_id for c in all_chunks)
    # Barrier invariant: p_first=True finishes BEFORE any p_first=False starts.
    first_end = events.index("stage_end:first")
    next_starts = [i for i, e in enumerate(events) if e == "stage_start:next"]
    assert next_starts and all(i > first_end for i in next_starts)
    # Parallelism invariant: batches 1..N run concurrently across 2 workers.
    assert peak_stages == 2
    assert events[-1] == "finish"


async def test_pipeline_cancels_cleanly_and_never_finishes_on_error(test_settings, monkeypatch):
    monkeypatch.setattr("retrieval.supabase_store._BATCH_RETRY_DELAY_SECONDS", 0)
    from ingest.service import IngestService

    store = Recorder(test_settings, failures=[ExternalServiceError("boom", status_code=502)])

    class OkEmbedder:
        async def embed_texts(self, texts):
            return [[0.5, 0.25] for _ in texts]

    service = IngestService(settings=test_settings, repository=store, embedder=OkEmbedder())
    all_chunks = chunks(60)
    tokenized = [service._tokenizer.tokenize(c.content) for c in all_chunks]
    with pytest.raises(ExternalServiceError):
        await service._pipeline_embed_and_stage(
            doc_id="d", filename="f.pdf", title=None, tags=[], page_count=3, blank_pages=[],
            chunks=all_chunks, tokenized_list=tokenized, chunking_version="v3",
        )
    assert not [name for name, _ in store.calls if name == "upsert_document_adaptive"]

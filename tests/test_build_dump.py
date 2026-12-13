"""Check that locally indexed files can be loaded as one eval note."""

import json
from io import BytesIO
from pathlib import Path

from docx import Document

from evals.build_dump import build_dump
from evals.run_eval import DumpStore
from ingest.models import DocumentMetadata
from tests.conftest import MockEmbeddingProvider


async def test_build_dump_loads_in_dump_store(test_settings):
    word = Document()
    word.add_paragraph("The socket report describes the TCP handshake.")
    stream = BytesIO()
    word.save(stream)
    pdf = Path(__file__).with_name("fixtures") / "vietnamese.pdf"
    files = [("Report Socket .pdf", pdf.read_bytes()), ("Handshake.docx", stream.getvalue())]
    embedder = MockEmbeddingProvider(dimensions=3)

    dump = await build_dump(files, settings=test_settings, embedder=embedder)
    assert set(dump) == {"files", "chunks"}
    assert [row["filename"] for row in dump["files"]] == [name for name, _ in files]
    for row in dump["files"]:
        assert set(row) == {"doc_id", "filename", "document"}
        document = DocumentMetadata.model_validate(row["document"])
        assert (document.doc_id, document.filename) == (row["doc_id"], row["filename"])
        assert document.tags == ["notestudy-note:eval"]
        chunks = [c for c in dump["chunks"] if c["chunk_id"].startswith(document.doc_id)]
        assert len(chunks) == document.chunk_count > 0

    for chunk in dump["chunks"]:
        assert set(chunk) == {
            "chunk_id", "page_number", "page_end", "chunk_index", "section_title",
            "chunk_strategy", "content", "embedding", "term_freqs", "doc_len",
        }
        assert chunk["embedding"] == [0.1] * embedder.dimensions
        assert chunk["term_freqs"] and chunk["doc_len"] > 0

    store = DumpStore(test_settings, json.loads(json.dumps(dump)))
    assert {row["_doc"] for row in store.rows} == set(store.files)

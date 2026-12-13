"""Build a DumpStore JSON file through the app's document indexing pipeline."""

import argparse
import asyncio
import json
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

import graph.builder  # noqa: F401 - initialize graph before the ingest/retrieval import cycle
from config.settings import Settings
from ingest.models import ChunkInput, DocumentMetadata
from ingest.service import IngestService
from retrieval.gemini_clients import GeminiEmbeddingClient
from retrieval.interfaces import EmbeddingProvider


class CapturingRepository:
    def __init__(self) -> None:
        self.chunks: list[ChunkInput] = []

    async def get_document(self, doc_id: str) -> None:
        return None

    async def upsert_document_with_chunks(
        self, *, chunks: list[ChunkInput], **metadata
    ) -> tuple[DocumentMetadata, bool]:
        self.chunks = chunks
        return DocumentMetadata(**metadata, chunk_count=len(chunks)), False


async def build_dump(
    files: Iterable[tuple[str, bytes]], *, settings: Settings, embedder: EmbeddingProvider,
    note_id: str = "eval",
) -> dict:
    repository = CapturingRepository()
    service = IngestService(settings=settings, repository=repository, embedder=embedder)
    dump = {"files": [], "chunks": []}
    for filename, content in files:
        result = await service.ingest_document(
            content=content, filename=filename, note_id=note_id, tags=["notestudy-note:eval"],
        )
        document = result.document
        dump["files"].append({
            "doc_id": document.doc_id, "filename": filename, "document": document.model_dump(mode="json"),
        })
        dump["chunks"].extend(
            chunk.model_dump(mode="json", exclude={"doc_id", "filename", "tokens"})
            for chunk in repository.chunks
        )
        counts = Counter(chunk.chunk_strategy for chunk in repository.chunks)
        print(f"{filename}  chunking_version={document.chunking_version}  "
              f"chunks={document.chunk_count}  strategies={dict(counts)}")
    return dump


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", action="append", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--note-id", default="eval")
    args = parser.parse_args()

    settings = Settings()
    dump = await build_dump(
        ((path.name, path.read_bytes()) for path in args.file),
        settings=settings, embedder=GeminiEmbeddingClient(settings=settings), note_id=args.note_id,
    )
    with args.out.open("w", encoding="utf-8") as output:
        json.dump(dump, output, ensure_ascii=False)


if __name__ == "__main__":
    asyncio.run(main())

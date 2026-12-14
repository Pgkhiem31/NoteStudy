"""High-level runner service for NoteStudy LangGraph execution."""

from __future__ import annotations

from collections.abc import Callable
from time import perf_counter
from typing import Any
from uuid import uuid4

from config.logging import request_id
from config.settings import Settings
from graph.builder import build_notestudy_graph
from graph.study import StudyKind, StudyResult, make_study
from graph.state import GraphState
from ingest.models import DocumentMetadata
from retrieval.interfaces import (
    BM25CorpusReader,
    EmbeddingProvider,
    KeywordRetriever,
    RankFusionStrategy,
    Reranker,
    StructuredChatProvider,
    VectorRetriever,
)
from retrieval.models import RerankedChunk, SearchFilters


_STAGES = {
    "route_query": "Đang phân tích câu hỏi",
    "vector_search": "Đang tìm kiếm trong tài liệu",
    "rerank_candidates": "Đang xếp hạng đoạn trích",
    "read_overview": "Đang tổng hợp nội dung",
    "generate_grounded_answer": "Đang soạn và kiểm tra nguồn",
    "generate_direct_answer": "Đang soạn câu trả lời",
}


def _chunk_pages(chunks: list[RerankedChunk]) -> list[tuple[str, int]]:
    return [(chunk.filename, page) for chunk in chunks
            for page in range(chunk.page_number, (chunk.page_end or chunk.page_number) + 1)]


class GraphService:
    """Orchestrates query execution through the compiled LangGraph pipeline."""

    def __init__(
        self,
        *,
        settings: Settings,
        chat_provider: StructuredChatProvider,
        embedder: EmbeddingProvider,
        vector_retriever: VectorRetriever,
        keyword_retriever: KeywordRetriever,
        fusion_strategy: RankFusionStrategy,
        reranker: Reranker,
        corpus_reader: BM25CorpusReader | None = None,
        router_provider: StructuredChatProvider | None = None,
    ) -> None:
        self.settings = settings
        self._chat_provider = chat_provider
        self._corpus_reader = corpus_reader
        self.app = build_notestudy_graph(
            settings=settings,
            chat_provider=chat_provider,
            embedder=embedder,
            vector_retriever=vector_retriever,
            keyword_retriever=keyword_retriever,
            fusion_strategy=fusion_strategy,
            reranker=reranker,
            corpus_reader=corpus_reader,
            router_provider=router_provider,
        )

    async def run(
        self,
        *,
        question: str,
        history: list[dict[str, str]] | None = None,
        filters: SearchFilters | None = None,
        documents: list[DocumentMetadata] | None = None,
        progress: Callable[[str], None] | None = None,
        thinking: bool | None = None,
        timings: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        """Execute a student query and return structured answers, claims, and verified citations.

        When `timings` is given it is filled with seconds per graph node (a node that runs twice adds up).
        Parallel nodes overlap, so the values do not sum to the wall time."""
        initial_state: GraphState = {
            "question": question,
            "history": history or [],
            "metadata_filter": filters or SearchFilters(),
            "thinking": thinking,
        }
        if documents is not None:
            initial_state["documents"] = documents

        rid = uuid4().hex[:12]
        token = request_id.set(rid)
        try:
            if progress is None and timings is None:
                final_state = await self.app.ainvoke(initial_state)
            else:
                # Only task starts drive the UI. Task inputs and intermediate states stay private.
                started: dict[str, float] = {}
                async for mode, data in self.app.astream(initial_state, stream_mode=["tasks", "values"]):
                    if mode == "values":
                        final_state = data
                    elif "input" not in data:  # a task finished
                        if timings is not None and data["id"] in started:
                            timings[data["name"]] = round(
                                timings.get(data["name"], 0.0) + perf_counter() - started.pop(data["id"]), 2)
                    else:
                        started[data["id"]] = perf_counter()
                        if progress is None or data["name"] not in _STAGES:
                            continue
                        if data["name"] == "rerank_candidates" and not data["input"].get("merged_results"):
                            continue
                        if data["name"] == "generate_grounded_answer" and not (
                            data["input"].get("final_chunks") or data["input"].get("overview_batches")
                        ):
                            continue
                        progress(_STAGES[data["name"]])
        finally:
            request_id.reset(token)

        return {
            "request_id": rid,
            "question": question,
            "route": final_state.get("route", "pdf"),
            "route_reason": final_state.get("route_reason", ""),
            "retrieval_mode": final_state.get("retrieval_mode", "search"),
            "standalone_question": final_state.get("rewritten_question") or question,
            "is_rewritten": bool(final_state.get("is_rewritten", False)),
            "answer": final_state.get("answer", ""),
            "insufficient_context": bool(final_state.get("insufficient_context", False)),
            "claims": final_state.get("verified_claims", []),
            "sources": final_state.get("citations", []),
            "coverage_note": final_state.get("coverage_note", ""),
            "status": final_state.get("status", "ok"),
            # Where the model's context and the reranked candidates came from, best first: lets evals score
            # retrieval apart from the answer.
            "context_pages": _chunk_pages(final_state.get("final_chunks") or []),
            "candidate_pages": _chunk_pages(final_state.get("reranked_results") or []),
            # One (file, first page, last page) per chunk, best first: retrieval ranks chunks, not the pages they span.
            "context_spans": [(c.filename, c.page_number, c.page_end or c.page_number) for c in final_state.get("final_chunks") or []],
            "candidate_spans": [(c.filename, c.page_number, c.page_end or c.page_number)
                                for c in final_state.get("reranked_results") or []],
        }

    async def study(self, *, kind: StudyKind, count: int | None, filters: SearchFilters,
                    doc_ids: list[str], avoid: list[str] | None = None) -> StudyResult:
        """Make a quiz, flashcards or mind map from the given files of the note."""
        assert self._corpus_reader is not None
        return await make_study(kind=kind, count=count, chat_provider=self._chat_provider,
                                corpus_reader=self._corpus_reader, filters=filters, doc_ids=doc_ids, avoid=avoid or [])

"""High-level runner service for NoteStudy LangGraph execution."""

from __future__ import annotations

from collections.abc import Callable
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
from retrieval.models import SearchFilters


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
    ) -> dict[str, Any]:
        """Execute a student query and return structured answers, claims, and verified citations."""
        initial_state: GraphState = {
            "question": question,
            "history": history or [],
            "metadata_filter": filters or SearchFilters(),
        }
        if documents is not None:
            initial_state["documents"] = documents

        rid = uuid4().hex[:12]
        token = request_id.set(rid)
        try:
            if progress is None:
                final_state = await self.app.ainvoke(initial_state)
            else:
                sent = set()
                async for state in self.app.astream(initial_state, stream_mode="values"):
                    final_state = state
                    for field, label in (("route", "Đang xử lý câu hỏi"),
                                         ("rewritten_question", "Đang tìm trong tài liệu"),
                                         ("merged_results", "Đang xếp hạng đoạn trích"),
                                         ("overview_batches", "Đang tổng hợp các phần"),
                                         ("final_chunks", "Đang soạn và kiểm tra nguồn")):
                        if field in state and field not in sent:
                            sent.add(field)
                            progress(label)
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
            "context_pages": [(c.filename, c.page_number) for c in final_state.get("final_chunks") or []],
            "context_pages_spans": [[c.page_number, c.page_end or c.page_number]
                                    for c in final_state.get("final_chunks") or []],
            "candidate_pages": [(c.filename, c.page_number) for c in final_state.get("reranked_results") or []],
            "candidate_pages_spans": [[c.page_number, c.page_end or c.page_number]
                                    for c in final_state.get("reranked_results") or []],
        }

    async def study(self, *, kind: StudyKind, count: int | None, filters: SearchFilters,
                    doc_ids: list[str], avoid: list[str] | None = None) -> StudyResult:
        """Make a quiz, flashcards or mind map from the given files of the note."""
        assert self._corpus_reader is not None
        return await make_study(kind=kind, count=count, chat_provider=self._chat_provider,
                                corpus_reader=self._corpus_reader, filters=filters, doc_ids=doc_ids, avoid=avoid or [])

"""Offline pipeline: actual PDF extraction, indexing, Gemini and Ollama answers, stored citation metadata."""

import json
from pathlib import Path

import httpx
import pytest
from httpx import AsyncClient, MockTransport, Request, Response

from api.models import AskResponse
from config.errors import ExternalServiceError
from graph.service import GraphService
from graph.state import ClaimItem, GroundedAnswerPayload, RewriteResult, RouteDecision
from ingest.service import IngestService
from retrieval.fusion import ReciprocalRankFusion
from retrieval.models import RetrievedChunk, SearchFilters
from retrieval.ollama_client import OllamaChatClient
from retrieval.reranker import NoOpReranker
from tests.conftest import (
    InMemoryDocumentRepository,
    MockEmbeddingProvider,
    MockStructuredChatProvider,
)

PDF_PATH = Path(__file__).with_name("fixtures") / "vietnamese.pdf"
EVIDENCE = "Hạn nộp hồ sơ học bổng là ngày 15 tháng 9."


class FixtureSearch:
    def __init__(self, repository, source):
        self.repository = repository
        self.source = source

    async def search(self, *, filters: SearchFilters, top_k: int, **query):
        chunks = self.repository.chunks.get(filters.doc_id, [])
        return [
            RetrievedChunk(
                **chunk.model_dump(exclude={"embedding", "tokens", "term_freqs", "doc_len"}),
                score=0.9,
                source=self.source,
            )
            for chunk in chunks
            if (filters.filename is None or chunk.filename == filters.filename)
        ][:top_k]


async def test_index_ask_and_cite_the_actual_indexed_page(test_settings, monkeypatch):
    test_settings = test_settings.model_copy(update={"ollama_chat_model": "qwen3:4b"})
    repo = InMemoryDocumentRepository()
    embedder = MockEmbeddingProvider()
    chat = MockStructuredChatProvider()
    ollama_calls, thoughts = [], []

    def ollama_response(request: Request) -> Response:
        if request.url.path == "/api/show":
            return Response(200, json={"capabilities": ["completion", "thinking"]})
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)
        assert payload["model"] == test_settings.ollama_chat_model
        assert payload["stream"] is False
        assert payload["options"]["num_ctx"] == test_settings.ollama_num_ctx
        assert [message["role"] for message in payload["messages"]] == ["system", "user"]
        schema = payload.get("format", {}).get("title")
        ollama_calls.append(schema)
        thoughts.append((schema, payload["think"]))
        if schema == "RewriteResult":
            assert "Tôi muốn hỏi về học bổng." in payload["messages"][1]["content"]
        if schema == "GroundedAnswerPayload":
            assert "<untrusted_history>" not in payload["messages"][1]["content"]
            assert chat.rewrite_response.standalone_question in payload["messages"][1]["content"]
        if schema is None:
            return Response(200, json={
                "message": {"content": "Internal model text.</think>\n\nXin chào từ Ollama!"}
            })
        models = {
            "RouteDecision": RouteDecision(
                route="direct" if "Xin chào" in payload["messages"][1]["content"] else "pdf",
                answer_language="vi",
            ),
            "RewriteResult": chat.rewrite_response,
            "GroundedAnswerPayload": chat.rag_response,
        }
        return Response(200, json={"message": {"content": models[schema].model_dump_json()}})

    ollama_http = AsyncClient(transport=MockTransport(ollama_response))

    def make_graph(chat_provider):
        return GraphService(
            settings=test_settings,
            chat_provider=chat_provider,
            embedder=embedder,
            vector_retriever=FixtureSearch(repo, "vector"),
            keyword_retriever=FixtureSearch(repo, "keyword"),
            fusion_strategy=ReciprocalRankFusion(),
            reranker=NoOpReranker(),
        )

    ingest = IngestService(settings=test_settings, repository=repo, embedder=embedder)
    gemini, ollama = make_graph(chat), make_graph(OllamaChatClient(test_settings, ollama_http))
    pdf = PDF_PATH.read_bytes()
    filename = "Học bổng.pdf"
    async with ollama_http:
        upload = await ingest.ingest_document(content=pdf, filename=filename)
        document = upload.document
        assert document.blank_pages == [1]
        assert (document.page_count, document.chunk_count) == (2, 1)
        chunk, = repo.chunks[document.doc_id]
        assert chunk.page_number == 2
        assert chunk.content == EVIDENCE
        assert chunk.term_freqs["bổng"] == 1

        duplicate = await ingest.ingest_document(content=pdf, filename="Khác.pdf")
        assert duplicate.is_duplicate
        assert duplicate.document.filename == filename
        assert embedder.call_count == 1

        # Versions predating adaptive chunking are replaced on re-upload under the same ID.
        doc_id = document.doc_id
        repo.documents[doc_id] = repo.documents[doc_id].model_copy(update={"chunking_version": None})
        reindexed = await ingest.ingest_document(content=pdf, filename="Đổi tên.pdf")
        assert not reindexed.is_duplicate
        assert reindexed.document.doc_id == doc_id
        assert reindexed.document.filename == filename
        assert len(repo.chunks[doc_id]) == 1 and embedder.call_count == 2

        chat.rewrite_response = RewriteResult(
            standalone_question="Hạn nộp hồ sơ học bổng là khi nào?", is_rewritten=True
        )
        chat.rag_response = GroundedAnswerPayload(claims=[
            ClaimItem(text=EVIDENCE, chunk_ids=["C1", "C1"], heading="Hạn nộp"),
            ClaimItem(text="Hạn nộp rơi vào tháng 9.", chunk_ids=["C1"], heading="Hạn nộp"),
            ClaimItem(text="Một chi tiết không có nguồn.", chunk_ids=["C99"], heading="Mục không có nguồn"),
            ClaimItem(text="Ứng viên xem trang 999.", chunk_ids=["C1"]),
        ])
        ask = {
            "question": "Hạn nộp là khi nào?",
            "history": [{"role": "user", "content": "Tôi muốn hỏi về học bổng."}],
            "filters": SearchFilters(doc_id=document.doc_id, filename=filename),
        }
        answer = await gemini.run(**ask)
        assert answer["is_rewritten"]
        assert answer["standalone_question"] == chat.rewrite_response.standalone_question
        assert answer["answer"].split("\n\n")[:2] == ["## Hạn nộp", f"{EVIDENCE} [{filename}, trang 2]"]
        assert answer["answer"].count("## Hạn nộp") == 1
        assert "Mục không có nguồn" not in answer["answer"]
        assert "\nNguồn\n" in answer["answer"]
        assert len(answer["claims"]) == 2 and len(answer["sources"]) == 1
        assert answer["sources"][0].page_number == 2
        assert answer["claims"][0].chunk_ids == [chunk.chunk_id]
        assert [claim.heading for claim in answer["claims"]] == ["Hạn nộp", "Hạn nộp"]
        assert not ollama_calls

        def same_answer(result):  # what the API returns, without the per-request log id
            return AskResponse.model_validate(result).model_dump(exclude={"request_id"})

        assert same_answer(await ollama.run(**ask)) == same_answer(answer)
        assert ollama_calls == ["RouteDecision", "RewriteResult", "GroundedAnswerPayload"]

        timings: dict[str, float] = {}  # timing the run through astream must not change the answer
        assert same_answer(await ollama.run(**ask, timings=timings)) == same_answer(answer)
        assert {"route_query", "rerank_candidates", "generate_grounded_answer"} <= timings.keys()
        del ollama_calls[3:]

        direct = await ollama.run(question="Xin chào")
        assert direct["answer"] == "Xin chào từ Ollama!"
        assert ollama_calls[-2:] == ["RouteDecision", None]
        assert {think for _, think in thoughts} == {False}  # a thinking model never thinks unless the student asks

        # Thinking, when asked for, is only for the calls that write the answer.
        thoughts.clear()
        await ollama.run(**ask, thinking=True)
        await ollama.run(question="Xin chào", thinking=True)
        assert thoughts == [("RouteDecision", False), ("RewriteResult", False), ("GroundedAnswerPayload", True),
                            ("RouteDecision", False), (None, True)]

        async def ollama_offline(*args, **kwargs):
            raise httpx.ConnectError("Simulated connection failure")

        monkeypatch.setattr(ollama_http, "post", ollama_offline)
        with pytest.raises(ExternalServiceError) as unavailable:
            await ollama.run(**ask)
        assert unavailable.value.status_code == 503
        assert "Ollama" in unavailable.value.user_message
        assert same_answer(await gemini.run(**ask)) == same_answer(answer)

        filtered = await gemini.run(**{**ask, "filters": SearchFilters(doc_id=document.doc_id, filename="Khác.pdf")})
        assert filtered["insufficient_context"] and not filtered["sources"]

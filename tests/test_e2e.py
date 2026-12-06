"""Offline API integration with actual PDF extraction and stored citation metadata."""

import json
from pathlib import Path

import httpx
from httpx import ASGITransport, AsyncClient, MockTransport, Request, Response

from api.app import create_app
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


async def test_upload_ask_and_cite_the_actual_indexed_page(test_settings, monkeypatch):
    test_settings = test_settings.model_copy(update={"ollama_chat_model": "qwen3:4b"})
    repo = InMemoryDocumentRepository()
    embedder = MockEmbeddingProvider()
    chat = MockStructuredChatProvider()
    ollama_calls = []

    def ollama_response(request: Request) -> Response:
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)
        assert payload["model"] == test_settings.ollama_chat_model
        assert payload["stream"] is False
        assert payload["options"]["num_ctx"] == test_settings.ollama_num_ctx
        assert [message["role"] for message in payload["messages"]] == ["system", "user"]
        schema = payload.get("format", {}).get("title")
        ollama_calls.append(schema)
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

    app = create_app(
        settings=test_settings,
        ingest_service=IngestService(settings=test_settings, repository=repo, embedder=embedder),
        graph_service=make_graph(chat),
        ollama_graph_service=make_graph(OllamaChatClient(test_settings, ollama_http)),
        repository=repo,
    )
    pdf = PDF_PATH.read_bytes()
    filename = "Học bổng.pdf"
    async with ollama_http, AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert '<html lang="vi">' in (await client.get("/")).text
        assert (await client.get("/documents")).json()["total"] == 0

        upload = await client.post("/ingest", files={"file": (filename, pdf, "application/pdf")})
        assert upload.status_code == 200, upload.text
        document = upload.json()["document"]
        assert document["blank_pages"] == [1]
        assert (document["page_count"], document["chunk_count"]) == (2, 1)
        chunk, = repo.chunks[document["doc_id"]]
        assert chunk.page_number == 2
        assert chunk.content == EVIDENCE
        assert chunk.term_freqs["bổng"] == 1

        duplicate = await client.post("/ingest", files={"file": ("Khác.pdf", pdf, "application/pdf")})
        assert duplicate.json()["is_duplicate"]
        assert duplicate.json()["document"]["filename"] == filename
        assert embedder.call_count == 1
        assert (await client.get("/documents")).json()["total"] == 1

        # Versions predating adaptive chunking are replaced on re-upload under the same ID.
        doc_id = document["doc_id"]
        repo.documents[doc_id] = repo.documents[doc_id].model_copy(update={"chunking_version": None})
        reindexed = await client.post("/ingest", files={"file": ("Đổi tên.pdf", pdf, "application/pdf")})
        assert reindexed.status_code == 200 and not reindexed.json()["is_duplicate"]
        assert reindexed.json()["document"]["doc_id"] == doc_id
        assert reindexed.json()["document"]["filename"] == filename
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
            "filters": {"doc_id": document["doc_id"], "filename": filename},
        }
        response = await client.post("/ask", json=ask)
        assert response.status_code == 200, response.text
        answer = response.json()
        assert answer["is_rewritten"]
        assert answer["standalone_question"] == chat.rewrite_response.standalone_question
        assert answer["answer"].split("\n\n")[:2] == ["## Hạn nộp", f"{EVIDENCE} [{filename}, trang 2]"]
        assert answer["answer"].count("## Hạn nộp") == 1
        assert "Mục không có nguồn" not in answer["answer"]
        assert "\nNguồn\n" in answer["answer"]
        assert len(answer["claims"]) == 2 and len(answer["sources"]) == 1
        assert answer["sources"][0]["page_number"] == 2
        assert answer["claims"][0]["chunk_ids"] == [chunk.chunk_id]
        assert [claim["heading"] for claim in answer["claims"]] == ["Hạn nộp", "Hạn nộp"]
        assert answer["chat_provider"] == "gemini"
        assert not ollama_calls

        ollama = await client.post("/ask", json={**ask, "chat_provider": "ollama"})
        assert ollama.status_code == 200, ollama.text
        assert ollama.json() == {**answer, "chat_provider": "ollama", "request_id": ollama.json()["request_id"]}
        assert ollama_calls == ["RouteDecision", "RewriteResult", "GroundedAnswerPayload"]

        direct = await client.post("/ask", json={"question": "Xin chào", "chat_provider": "ollama"})
        assert direct.status_code == 200
        assert direct.json()["answer"] == "Xin chào từ Ollama!"
        assert ollama_calls[-2:] == ["RouteDecision", None]

        invalid = await client.post("/ask", json={**ask, "chat_provider": "unknown"})
        assert invalid.status_code == 400
        assert "chat_provider" in invalid.json()["detail"]

        async def ollama_offline(*args, **kwargs):
            raise httpx.ConnectError("Simulated connection failure")

        monkeypatch.setattr(ollama_http, "post", ollama_offline)
        unavailable = await client.post("/ask", json={**ask, "chat_provider": "ollama"})
        assert unavailable.status_code == 503
        assert "Ollama" in unavailable.json()["detail"]
        explicit_gemini = await client.post("/ask", json={**ask, "chat_provider": "gemini"})
        assert explicit_gemini.status_code == 200
        assert explicit_gemini.json() == {**answer, "request_id": explicit_gemini.json()["request_id"]}

        filtered = {**ask, "filters": {**ask["filters"], "filename": "Khác.pdf"}}
        answer = (await client.post("/ask", json=filtered)).json()
        assert answer["insufficient_context"] and not answer["sources"]


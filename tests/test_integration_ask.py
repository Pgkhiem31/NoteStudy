"""Integration: HTTP /notes/{id}/ask -> real router, AccountStore, real GraphService and Supabase retrievers.

Only the outside is faked: Supabase answers from two ready files held in memory, and the chat model, embedder and
reranker are test doubles. The tests check what crosses each seam: the file scope sent to the search RPCs, the sources
returned, the exchange that is saved, and the earlier turns that reach the rewriter.
"""

import json

import httpx
import pytest

from api.account_routes import build_account_router
from api.app import create_app
from graph.service import GraphService
from graph.state import GroundedAnswerPayload, RouteDecision
from retrieval.fusion import ReciprocalRankFusion
from retrieval.supabase_store import SupabaseBM25Retriever, SupabaseVectorRetriever
from tests.conftest import MockEmbeddingProvider, MockReranker
from tests.test_notes import NotebookChat

OWNER = "00000000-0000-4000-8000-000000000001"
NOTE = "10000000-0000-4000-8000-000000000001"
STAMP = "2026-12-05T01:00:00Z"
FILES = {"a" * 64: "Mạng.pdf", "b" * 64: "Lịch sử.pdf"}


def chunk_row(doc_id: str, filename: str) -> dict:
    return {"chunk_id": f"{doc_id[:4]}-0", "doc_id": doc_id, "filename": filename, "page_number": 3, "page_end": 3,
            "chunk_index": 0, "content": f"Nội dung của {filename}.", "term_freqs": {"nội": 1, "dung": 1},
            "doc_len": 2, "similarity": 0.9}


def file_row(doc_id: str, filename: str) -> dict:
    document = {"doc_id": doc_id, "filename": filename, "title": filename, "tags": [f"notestudy-note:{NOTE}"],
                "page_count": 5, "blank_pages": [], "chunk_count": 1, "uploaded_at": STAMP,
                "chunking_version": "adaptive-v4:800:120:0:0"}
    return {"id": f"2{doc_id[0]}000000-0000-4000-8000-000000000001", "note_id": NOTE, "status": "ready",
            "created_at": STAMP, "error": None, "document": document}


class Chat(NotebookChat):
    """NotebookChat with the route and the grounded answer steered by the test."""

    def __init__(self):
        super().__init__()
        self.route = "pdf"
        self.insufficient = False

    async def complete_structured(self, *, system_prompt, user_prompt, schema):
        if schema is RouteDecision:
            return RouteDecision(route=self.route, reason="test", answer_language="vi")
        if schema is GroundedAnswerPayload and self.insufficient:
            return GroundedAnswerPayload(insufficient_context=True, claims=[])
        return await super().complete_structured(system_prompt=system_prompt, user_prompt=user_prompt, schema=schema)


@pytest.fixture
async def system(test_settings):
    """The HTTP client plus what the fake Supabase saw (`rpcs`, `saved`)."""
    settings = test_settings.model_copy(update={
        "supabase_url": "https://supabase.test", "supabase_publishable_key": "sb_publishable_test",
        "rerank_top_n": 12})
    chat, rpcs, saved = Chat(), [], []

    def supabase(request: httpx.Request):
        path, method = request.url.path, request.method
        if path == "/auth/v1/user":
            return httpx.Response(200, json={"id": OWNER})
        if path == "/rest/v1/ns_notes":
            return httpx.Response(200, json=[{"id": NOTE, "user_id": OWNER, "name": "N", "created_at": STAMP,
                                              "updated_at": STAMP, "deleting": False}])
        if path == "/rest/v1/ns_files":
            return httpx.Response(200, json=[] if int(request.url.params.get("offset", 0)) else
                                  [file_row(doc_id, name) for doc_id, name in FILES.items()])
        if path == "/rest/v1/ns_exchanges" and method == "POST":
            saved.append(json.loads(request.content))
            return httpx.Response(201, json=[{**saved[-1], "id": len(saved), "answered_at": STAMP}])
        if path == "/rest/v1/ns_exchanges":
            return httpx.Response(200, json=[{"id": number, "question": row["question"], "answer": row["answer"],
                                              "asked_at": STAMP, "answered_at": STAMP}
                                             for number, row in reversed(list(enumerate(saved, 1)))])
        assert path.startswith("/rest/v1/rpc/"), path
        payload = json.loads(request.content)
        rpcs.append((path.rsplit("/", 1)[1], payload["filter_doc_id"]))
        return httpx.Response(200, json=[chunk_row(doc_id, name) for doc_id, name in FILES.items()
                                         if payload["filter_doc_id"] in (None, doc_id)])

    embedder = MockEmbeddingProvider()

    def graph_for(_provider, index):
        return GraphService(
            settings=settings, chat_provider=chat, embedder=embedder,
            vector_retriever=SupabaseVectorRetriever(index), keyword_retriever=SupabaseBM25Retriever(index),
            fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(), corpus_reader=index)

    async with httpx.AsyncClient(transport=httpx.MockTransport(supabase)) as service:
        app = create_app(settings=settings, account_router=build_account_router(settings, embedder, graph_for, client=service))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers={"Authorization": "Bearer owner"}) as http:
            http.chat, http.rpcs, http.saved = chat, rpcs, saved
            yield http


async def ask(client, question="Nội dung là gì?", **extra):
    response = await client.post(f"/notes/{NOTE}/ask", json={"question": question, **extra})
    assert response.status_code == 200, response.text
    return response.json()


async def test_an_unscoped_question_searches_the_whole_note_and_saves_the_exchange(system):
    body = await ask(system)
    assert {source["filename"] for source in body["answer"]["sources"]} == set(FILES.values())
    assert {doc_id for _, doc_id in system.rpcs} == {None}  # no file chosen: the RPCs are not narrowed
    assert system.saved[0]["note_id"] == NOTE and system.saved[0]["answer"]["sources"] == body["answer"]["sources"]


async def test_ticking_one_file_narrows_both_searches_and_the_sources_to_it(system):
    only = "b" * 64
    body = await ask(system, doc_ids=[only])
    assert {source["filename"] for source in body["answer"]["sources"]} == {FILES[only]}
    assert {name for name, _ in system.rpcs} == {"ns_search_vector", "ns_list_chunks"}
    assert {doc_id for _, doc_id in system.rpcs} == {only}


async def test_small_talk_is_answered_without_touching_the_documents(system):
    system.chat.route = "direct"
    body = await ask(system, "Xin chào")
    assert body["answer"]["route"] == "direct" and body["answer"]["sources"] == []
    assert system.rpcs == [] and len(system.saved) == 1  # nothing searched, but the exchange is kept


async def test_an_unanswerable_question_is_saved_as_insufficient_with_no_sources(system):
    system.chat.insufficient = True
    body = await ask(system)
    assert body["answer"]["insufficient_context"] is True and body["answer"]["sources"] == []
    assert system.saved[0]["answer"]["insufficient_context"] is True


async def test_the_next_question_carries_the_saved_turn_to_the_rewriter(system):
    first = await ask(system, "Gói HELLO gửi qua cổng nào?")
    await ask(system, "Còn bao lâu gửi một lần?")
    sent = system.chat.rewrites[-1]
    assert "Gói HELLO gửi qua cổng nào?" in sent
    assert all(claim["text"] in sent for claim in first["answer"]["claims"])  # the answer's text, without its sources
    assert [row["question"] for row in system.saved] == ["Gói HELLO gửi qua cổng nào?", "Còn bao lâu gửi một lần?"]

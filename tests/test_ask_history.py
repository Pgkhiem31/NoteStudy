"""Integration: POST /notes/{id}/ask through the real router, app and AccountStore, with Supabase and the graph faked."""

import asyncio
import json

import httpx
import pytest

from api.account_routes import build_account_router
from config.errors import ExternalServiceError
from api.app import create_app
from tests.conftest import MockEmbeddingProvider

OWNER = "00000000-0000-4000-8000-000000000001"
NOTE = "10000000-0000-4000-8000-000000000001"
STAMP = "2026-12-05T01:00:00Z"
ANSWER = {"question": "Hạn nộp là khi nào?", "route": "direct", "standalone_question": "Hạn nộp là khi nào?",
          "is_rewritten": False, "answer": "Hạn nộp là ngày 15 tháng 9.", "insufficient_context": False}


class Harness:
    """A fake Supabase plus a fake graph; `save_status` decides what the ns_exchanges insert answers."""

    def __init__(self, test_settings):
        self.settings = test_settings.model_copy(update={
            "supabase_url": "https://supabase.test", "supabase_publishable_key": "sb_publishable_test"})
        self.save_status = 201
        self.stored: list[dict] = []
        self.past: list[dict] = []
        self.graph_calls: list[dict] = []

    def supabase(self, request: httpx.Request):
        path, token = request.url.path, request.headers["Authorization"].removeprefix("Bearer ")
        if path == "/auth/v1/user":
            return httpx.Response(200, json={"id": OWNER}) if token == "owner" else httpx.Response(401, json={})
        if path == "/rest/v1/ns_notes":
            note = {"id": NOTE, "user_id": OWNER, "name": "N", "created_at": STAMP, "updated_at": STAMP, "deleting": False}
            return httpx.Response(200, json=[note])
        if path == "/rest/v1/ns_exchanges" and request.method == "POST":
            if self.save_status >= 400:
                return httpx.Response(self.save_status, json={"message": "database unavailable"})
            self.stored.append(json.loads(request.content))
            return httpx.Response(201, json=[{**self.stored[-1], "id": 7, "answered_at": STAMP}])
        if path == "/rest/v1/ns_exchanges":
            self.history_query = dict(request.url.params)
            return httpx.Response(200, json=self.past)
        return httpx.Response(200, json=[])  # ns_files: no documents

    async def run(self, **call):
        self.graph_calls.append(call)
        return {**ANSWER, "question": call["question"]}


@pytest.fixture
async def client(test_settings):
    harness = Harness(test_settings)
    async with httpx.AsyncClient(transport=httpx.MockTransport(harness.supabase)) as service:
        router = build_account_router(harness.settings, MockEmbeddingProvider(),
                                      lambda *_: type("G", (), {"run": lambda _, **call: harness.run(**call)})(), client=service)
        app = create_app(settings=harness.settings, account_router=router)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers={"Authorization": "Bearer owner"}) as http:
            http.harness = harness
            yield http


async def ask(client, question="Hạn nộp là khi nào?", **extra):
    return await client.post(f"/notes/{NOTE}/ask", json={"question": question, **extra})


async def test_a_saved_answer_returns_the_stored_row(client):
    response = await ask(client)
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == 7 and body["answer"]["answer"] == ANSWER["answer"]
    stored = client.harness.stored[0]
    assert stored["note_id"] == NOTE and stored["question"] == ANSWER["question"] and stored["provider"] == "gemini"


@pytest.mark.parametrize("status", [201, 401, 503])
async def test_stream_saves_once_and_preserves_unsaved_answer(client, status):
    client.harness.save_status = status
    response = await client.post(f"/notes/{NOTE}/ask?stream=true",
                                 json={"question": "Hỏi", "chat_provider": "ollama"})
    assert response.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(line) for line in response.text.splitlines() if line]
    assert [e["type"] for e in events] == ["part", "stage", "done"]
    assert events[0]["text"] == ANSWER["answer"] == events[-1]["exchange"]["answer"]["answer"]
    assert events[-1]["exchange"]["id"] == (7 if status == 201 else 0)
    assert len(client.harness.stored) == int(status == 201)
    assert len(client.harness.graph_calls) == 1


@pytest.mark.parametrize(("error", "status"), [
    (ExternalServiceError("Thử lại", log_message="secret", status_code=503), 503),
    (RuntimeError("secret"), 500), (asyncio.TimeoutError(), 504),
])
async def test_stream_failure_does_not_leak_or_save(client, error, status):
    async def broken(**_):
        raise error

    client.harness.run = broken
    response = await client.post(f"/notes/{NOTE}/ask?stream=true", json={"question": "Hỏi"})
    event = json.loads(response.text)
    assert event["type"] == "error" and event["status"] == status
    assert "secret" not in response.text and not client.harness.stored


async def test_stream_heartbeat_and_disconnect_cancel_work(monkeypatch):
    from api import account_routes

    stopped = asyncio.Event()

    async def blocking(emit):
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    monkeypatch.setattr(account_routes, "_STREAM_HEARTBEAT", 0.01)
    events = account_routes._answer_events(blocking)
    assert await anext(events) == "\n"
    await events.aclose()
    assert stopped.is_set()


async def test_disconnected_asgi_request_cancels_graph(client):
    disconnected = asyncio.Event()
    stopped = asyncio.Event()

    async def slow(**call):
        try:
            call["progress"]("Đang phân tích câu hỏi")
            await asyncio.Event().wait()
        finally:
            stopped.set()

    client.harness.run = slow
    body = json.dumps({"question": "Hỏi"}).encode()

    async def receive():
        nonlocal body
        if body:
            data, body = body, b""
            return {"type": "http.request", "body": data}
        await disconnected.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message.get("body"):
            disconnected.set()

    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
             "method": "POST", "path": f"/notes/{NOTE}/ask", "query_string": b"stream=true", "scheme": "http",
             "headers": [(b"authorization", b"Bearer owner"), (b"content-type", b"application/json"), (b"host", b"test")]}
    await asyncio.wait_for(client._transport.app(scope, receive, send), 3)
    await asyncio.wait_for(stopped.wait(), 1)
    assert not client.harness.stored


async def test_a_failed_save_still_returns_the_answer_as_unsaved(client):
    client.harness.save_status = 503
    response = await ask(client)
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == 0  # 0 tells the page it was not saved
    assert body["answer"]["answer"] == ANSWER["answer"] and body["question"] == ANSWER["question"]
    assert client.harness.stored == []


@pytest.mark.parametrize("status", [400, 401, 403, 404, 500, 503])  # 401: the session expired meanwhile
async def test_every_failing_save_status_keeps_the_answer(client, status):
    client.harness.save_status = status
    response = await ask(client)
    assert response.status_code == 200 and response.json()["id"] == 0


async def test_a_failed_save_does_not_hide_a_graph_failure(client):
    async def broken(**_):
        raise RuntimeError("graph bug")

    client.harness.run = broken
    with pytest.raises(RuntimeError, match="graph bug"):  # only a save failure is forgiven, a real bug still surfaces
        await ask(client)


async def test_passages_are_saved_and_old_answers_without_them_still_load(client):
    from api.models import AskResponse

    source = {"doc_id": "d", "filename": "a.pdf", "page_number": 8, "page_end": 9, "chunk_id": "c1",
              "snippet": "TCP...", "passages": {"c1": "TCP bắt tay ba bước.", "c2": "SYN-ACK."}}

    async def cited(**call):
        return {**ANSWER, "route": "pdf", "sources": [source],
                "claims": [{"text": "TCP bắt tay ba bước.", "chunk_ids": ["c1", "c2"], "citations": ["a.pdf, trang 8–9"],
                            "inline_tag": "[a.pdf, trang 8–9]"}]}

    client.harness.run = cited
    body = (await ask(client)).json()
    stored = client.harness.stored[0]["answer"]
    assert body["answer"]["sources"][0]["passages"] == stored["sources"][0]["passages"] == source["passages"]
    assert AskResponse.model_validate(stored).sources[0].passages == source["passages"]
    old = {**stored, "sources": [{k: v for k, v in source.items() if k not in ("passages", "page_end")}]}
    assert AskResponse.model_validate(old).sources[0].passages == {}


async def test_earlier_exchanges_of_any_provider_become_history(client):
    client.harness.past = [{"id": 1, "question": "Môn gì?", "answer": {"answer": "Giải tích 2."}}]
    await ask(client, "Còn hạn nộp?")
    history = client.harness.graph_calls[0]["history"]
    assert history == [{"role": "user", "content": "Môn gì?"}, {"role": "assistant", "content": "Giải tích 2."}]
    assert "provider" not in client.harness.history_query  # switching Gemini/Ollama keeps the conversation


async def test_a_blank_question_is_refused_before_the_graph_runs(client):
    assert (await ask(client, "   ")).status_code == 400
    assert client.harness.graph_calls == []


async def test_a_missing_or_invalid_session_is_refused(client):
    anonymous = await client.post(f"/notes/{NOTE}/ask", json={"question": "Hỏi"}, headers={"Authorization": ""})
    assert anonymous.status_code == 401
    forged = await client.post(f"/notes/{NOTE}/ask", json={"question": "Hỏi"}, headers={"Authorization": "Bearer nope"})
    assert forged.status_code == 401
    assert client.harness.graph_calls == []

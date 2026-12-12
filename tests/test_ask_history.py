"""Integration: POST /notes/{id}/ask through the real router, app and AccountStore, with Supabase and the graph faked."""

import json

import httpx
import pytest

from api.account_routes import build_account_router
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


async def test_a_failed_save_still_returns_the_answer_as_unsaved(client):
    client.harness.save_status = 503
    response = await ask(client)
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == 0  # 0 tells the page it was not saved
    assert body["answer"]["answer"] == ANSWER["answer"] and body["question"] == ANSWER["question"]
    assert client.harness.stored == []


@pytest.mark.parametrize("status", [400, 403, 404, 500, 503])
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

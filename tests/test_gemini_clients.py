"""Offline Gemini HTTP contract tests."""

import json

import httpx
import pytest

from config.errors import ConfigurationError, ExternalServiceError
from config.settings import Settings
from graph.state import GroundedAnswerPayload
from retrieval.gemini_clients import GeminiChatClient, GeminiEmbeddingClient


async def test_gemini_structured_generation_retries_and_ignores_thoughts():
    calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == "offline-key"
        assert not request.url.query
        assert request.url.path.endswith("/models/gemini-3.8-flash:generateContent")
        body = json.loads(request.content)
        assert body["systemInstruction"]["parts"][0]["text"] == "System"
        assert body["contents"][0]["parts"][0]["text"] == "Câu hỏi"
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        assert "claims" in body["generationConfig"]["responseJsonSchema"]["properties"]
        assert body["generationConfig"]["temperature"] == 0
        calls.append(body)
        if len(calls) == 1:
            return httpx.Response(429)
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP",
            "content": {"parts": [
                {"thought": True, "text": "Hidden reasoning"},
                {"text": '{"insufficient_context":true,"claims":[]}'},
            ]},
        }]})

    settings = Settings(
        gemini_api_key="offline-key",
        gemini_chat_model="gemini-3.8-flash",
        retry_base_delay_seconds=0.05,
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        answer = await GeminiChatClient(settings, http).complete_structured(
            system_prompt="System", user_prompt="Câu hỏi", schema=GroundedAnswerPayload,
        )
    assert answer.insufficient_context
    assert len(calls) == 2 and calls[0] == calls[1]


@pytest.mark.parametrize("model", ["gemini-embedding-001", "gemini-embedding-2"])
async def test_gemini_document_and_query_vectors_share_a_model(model):
    calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith(f"/models/{model}:batchEmbedContents")
        bodies = json.loads(request.content)["requests"]
        calls.append(bodies)
        assert all(body["model"] == f"models/{model}" for body in bodies)
        assert all(body["outputDimensionality"] == 1536 for body in bodies)
        return httpx.Response(200, json={"embeddings": [{"values": [0.25] * 1536} for _ in bodies]})

    settings = Settings(gemini_api_key="offline-key", gemini_embedding_model=model)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        client = GeminiEmbeddingClient(settings, http)
        assert len(await client.embed_texts(["Học bổng", "Học phí"])) == 2
        assert [len(v) for v in await client.embed_queries(["Khi nào?", "Hạn nộp?"])] == [1536, 1536]

    document, query = calls[0][0], calls[1][0]
    if model == "gemini-embedding-001":
        assert document["taskType"] == "RETRIEVAL_DOCUMENT"
        assert query["taskType"] == "RETRIEVAL_QUERY"
    else:
        assert "taskType" not in document and "taskType" not in query
        assert document["content"]["parts"][0]["text"] == "title: none | text: Học bổng"
        assert query["content"]["parts"][0]["text"] == "task: search result | query: Khi nào?"


async def test_gemini_key_is_required_at_first_use_and_error_body_is_private():
    client = GeminiChatClient(Settings(gemini_api_key=""))
    with pytest.raises(ConfigurationError) as missing_key:
        await client.complete_text(system_prompt="", user_prompt="Xin chào")
    assert "GEMINI_API_KEY" in missing_key.value.user_message

    async with httpx.AsyncClient(transport=httpx.MockTransport(
        lambda _: httpx.Response(403, json={"error": "private upstream error"})
    )) as http:
        client = GeminiChatClient(Settings(gemini_api_key="offline-key"), http)
        with pytest.raises(ExternalServiceError) as error:
            await client.complete_text(system_prompt="", user_prompt="Xin chào")
    assert "GEMINI_API_KEY" in error.value.user_message
    assert "private upstream error" not in error.value.user_message


async def test_gemini_reports_an_unavailable_chat_model_without_retrying():
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(404, json={"error": "private upstream error"})

    settings = Settings(gemini_api_key="offline-key", gemini_chat_model="unavailable-model")
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        client = GeminiChatClient(settings, http)
        with pytest.raises(ExternalServiceError) as error:
            await client.complete_text(system_prompt="", user_prompt="Xin chào")

    assert "unavailable-model" in error.value.user_message
    assert "GEMINI_CHAT_MODEL" in error.value.user_message
    assert "private upstream error" not in error.value.user_message
    assert len(calls) == 1


class FakeClock:
    """asyncio.sleep and time.monotonic for retry tests: sleeping moves the clock instead of waiting."""

    def __init__(self, monkeypatch):
        self.now, self.waits = 1000.0, []
        monkeypatch.setattr("retrieval.retry.asyncio.sleep", self.sleep)  # the asyncio module, shared
        monkeypatch.setattr("retrieval.gemini_clients.time.monotonic", lambda: self.now)

    async def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds


RATE_LIMITED = {"error": {"details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "30s"}]}}


async def test_embedding_waits_for_gemini_rate_limit_reset(monkeypatch):
    clock = FakeClock(monkeypatch)
    waits = clock.waits
    calls = 0

    def respond(_request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, json={"error": {"details": [
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "30s"}
            ]}})
        return httpx.Response(200, json={"embeddings": [{"values": [0.25] * 1536}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        assert len(await GeminiEmbeddingClient(Settings(gemini_api_key="offline-key"), http).embed_texts(["Mẫu"])) == 1
    assert calls == 2 and len(waits) == 1 and waits[0] >= 30


async def test_a_rate_limit_pauses_every_parallel_batch(monkeypatch):
    """Batches indexed in parallel: after one 429, another batch waits out the pause instead of hitting the limit."""
    clock = FakeClock(monkeypatch)
    sent = []

    def respond(_request):
        sent.append(clock.now)
        if len(sent) == 1:
            return httpx.Response(429, json=RATE_LIMITED)
        return httpx.Response(200, json={"embeddings": [{"values": [0.25] * 1536}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        # No retries: the first batch gives up at once, like a batch that is still waiting its turn elsewhere.
        client = GeminiEmbeddingClient(Settings(gemini_api_key="offline-key", max_retries=0), http)
        with pytest.raises(ExternalServiceError):
            await client.embed_queries(["Câu hỏi"])
        assert len(await client.embed_texts(["Mẫu"])) == 1  # another batch, sent during the pause
    assert sent[1] >= sent[0] + 30  # nothing reached Gemini before the 30 s were over


async def test_indexing_outlasts_a_long_rate_limit_but_questions_do_not(monkeypatch):
    FakeClock(monkeypatch)
    limited = 5  # more 429s in a row than Settings.max_retries (3)

    def respond(_request):
        nonlocal limited
        if limited:
            limited -= 1
            return httpx.Response(429, json=RATE_LIMITED)
        return httpx.Response(200, json={"embeddings": [{"values": [0.25] * 1536}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        client = GeminiEmbeddingClient(Settings(gemini_api_key="offline-key"), http)
        assert len(await client.embed_texts(["Mẫu"])) == 1
        limited = 5
        with pytest.raises(ExternalServiceError) as error:
            await client.embed_queries(["Câu hỏi"])
    assert "429" in error.value.user_message


async def test_ollama_thinks_only_when_asked_and_only_with_a_model_that_can(test_settings):
    import json

    from httpx import AsyncClient, MockTransport, Response

    from retrieval.ollama_client import OllamaChatClient

    sent, shown = [], []
    capabilities = {"qwen3:4b": ["completion", "thinking"], "llama3.2:3b": ["completion"]}

    def reply(request):
        payload = json.loads(request.content)
        if request.url.path == "/api/show":
            shown.append(payload["model"])
            if payload["model"] in capabilities:
                return Response(200, json={"capabilities": capabilities[payload["model"]]})
            return Response(200, json={})  # an older Ollama lists no capabilities
        sent.append(payload)
        return Response(200, json={"message": {"content": "<think>x</think>Xin chào"}, "done": True})

    async with AsyncClient(transport=MockTransport(reply)) as http:
        for model in ("qwen3:4b", "llama3.2:3b", "qwen3.5:4b"):
            client = OllamaChatClient(test_settings.model_copy(update={"ollama_chat_model": model}), http)
            for think in (None, False, True):
                assert await client.complete_text(system_prompt="s", user_prompt="u", think=think) == (
                    "Xin chào" if model != "llama3.2:3b" else "<think>x</think>Xin chào")
    assert [payload.get("think") for payload in sent] == [False, False, True, None, None, None, False, False, True]
    assert shown == ["qwen3:4b", "llama3.2:3b", "qwen3.5:4b"]  # asked once per model


async def test_a_thinking_structured_call_gets_room_for_its_thoughts(test_settings):
    import json

    from httpx import AsyncClient, MockTransport, Response

    from graph.state import RouteDecision
    from retrieval.ollama_client import OllamaChatClient

    sent = []

    def reply(request):
        if request.url.path == "/api/show":
            return Response(200, json={"capabilities": ["completion", "thinking"]})
        sent.append(json.loads(request.content))
        return Response(200, json={"message": {"content": '{"route": "pdf", "answer_language": "vi"}'}, "done": True})

    async with AsyncClient(transport=MockTransport(reply)) as http:
        client = OllamaChatClient(test_settings, http)
        for think in (None, True):
            await client.complete_structured(system_prompt="s", user_prompt="u", schema=RouteDecision, think=think)
    assert [payload["options"]["num_predict"] for payload in sent] == [3072, 3072 + 6144]


def test_gemini_thinking_follows_each_model_family():
    from retrieval.gemini_clients import thinking_config

    assert thinking_config("gemini-3.1-flash-lite", True) == {"thinkingLevel": "high"}
    assert thinking_config("gemini-3.1-flash-lite", False) == {"thinkingLevel": "minimal"}
    assert thinking_config("gemini-3-pro-preview", False) == {"thinkingLevel": "low"}  # Pro cannot stop thinking
    assert thinking_config("gemini-2.5-flash", False) == {"thinkingBudget": 0}
    assert thinking_config("gemini-2.5-flash", True) == {"thinkingBudget": -1}
    assert thinking_config("gemini-2.5-pro", False) == {"thinkingBudget": 128}
    assert thinking_config("gemini-2.0-flash", True) is None  # cannot think: nothing is sent


async def test_ollama_structured_calls_cap_output_length(test_settings):
    import json

    from httpx import AsyncClient, MockTransport, Response

    from graph.state import RouteDecision
    from retrieval.ollama_client import OllamaChatClient

    sent = []

    def reply(request):
        if request.url.path == "/api/show":
            return Response(200, json={"capabilities": ["completion", "thinking"]})
        sent.append(json.loads(request.content))
        return Response(200, json={"message": {"content": '{"route": "pdf", "answer_language": "vi"}'}, "done": True})

    async with AsyncClient(transport=MockTransport(reply)) as http:
        decision = await OllamaChatClient(test_settings, http).complete_structured(
            system_prompt="s", user_prompt="u", schema=RouteDecision)
    assert decision.route == "pdf"
    assert sent[0]["options"]["num_predict"] == 3072 and sent[0]["options"]["temperature"] == 0

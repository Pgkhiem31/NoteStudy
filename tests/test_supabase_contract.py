"""Exercise Supabase requests without credentials or network access."""

import json

import httpx
import pytest

from config.settings import Settings
from retrieval.models import SearchFilters
from retrieval.supabase_store import SupabaseStore


@pytest.mark.parametrize("api_key", ["sb_secret_offline", "legacy-test-token"])
async def test_hybrid_rpc_filters_and_authentication(api_key: str) -> None:
    requests: list[tuple[str, dict]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        requests.append((name, json.loads(request.content)))
        assert request.headers["apikey"] == api_key
        if api_key.startswith("sb_secret_"):
            assert "authorization" not in request.headers
        else:
            assert request.headers["authorization"] == f"Bearer {api_key}"
        if len(requests) == 1:
            return httpx.Response(503)
        return httpx.Response(200, json=[])

    settings = Settings(
        supabase_url="https://offline.example",
        supabase_secret_key=api_key if api_key.startswith("sb_secret_") else None,
        supabase_service_role_key="legacy-test-token",
        max_retries=1,
        retry_base_delay_seconds=0.05,
    )
    filters = SearchFilters(doc_id="d", filename="Tài liệu.pdf", tags=["Học"])
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        store = SupabaseStore(settings=settings, http_client=client)
        assert await store.search_vector(query_embedding=[1.0], filters=filters, top_k=20) == []
        assert await store.search_bm25(query_text="HỌC BỔNG", filters=filters, top_k=20) == []

    assert [name for name, _ in requests] == [
        "match_chunks_vector_model", "match_chunks_vector_model", "match_chunks_bm25_model",
    ]
    assert requests[0] == requests[1]
    assert requests[2][1]["query_tokens"] == ["học", "bổng"]
    expected = {
        "p_embedding_model": "gemini-embedding-001",
        "filter_doc_id": "d",
        "filter_filename": "Tài liệu.pdf",
        "filter_tags": ["Học"],
    }
    for _, payload in requests:
        assert {key: payload[key] for key in expected} == expected

"""Offline regression checks for NS4. Do not use external services."""
import asyncio
import json

import httpx
import pytest

from config.settings import Settings
from evals.run_eval import score
from graph.citations import verify_claims_and_build_citations
from graph.state import ClaimItem
from graph.study import CardDraft, _study_shares, _valid_cards
from ingest.adaptive_chunker import chunk_pages_adaptive
from ingest.models import ExtractedPage
from ingest.tokenizer import VietnameseTokenizer
from retrieval.context import evidence_chars, overview_budget
from retrieval.fusion import ReciprocalRankFusion, weighted_fusion
from retrieval.gemini_clients import GeminiChatClient
from retrieval.models import PersistedBM25Chunk, RetrievedChunk
from retrieval.ollama_client import OllamaChatClient
from retrieval.reranker import NoOpReranker
from retrieval.supabase_store import _page_end


async def split(head, tail="• Các tác nhân gây ô nhiễm môi", number=8, filename="a.pdf", layout=None, bridge=True):
    return await chunk_pages_adaptive(
        [ExtractedPage(page_number=7, text=tail), ExtractedPage(page_number=number, text=head, layout_text=layout)],
        doc_id="a" * 64, filename=filename, bridge=bridge)


async def test_continuation_fits_and_second_page_remains_searchable():
    head = "8\ntrường, biến đổi khí hậu.\nTriển vọng của cộng đồng"
    old = await split(head, bridge=False)
    new = await split(head)
    assert old[0].page_end == 7 and new[0].page_end == 8
    assert new[0].content == old[0].content + " trường, biến đổi khí hậu."
    assert new[1:] == old[1:]
    assert _page_end({"chunk_id": new[0].chunk_id, "page_number": 7}) == 8
    assert _page_end({"chunk_id": old[0].chunk_id, "page_number": 7}) is None
    assert _page_end({"chunk_id": "x:to18", "page_number": 7}) is None


@pytest.mark.parametrize("kwargs", [
    {"head": "tiếp tục.", "tail": "Văn bản có mã " + "a" * 500},
    {"head": "Chương II. Mục mới."}, {"head": "trường | một | hai."},
    {"head": "trường.", "filename": "a.pptx"}, {"head": "trường.", "number": 9},
    {"head": "trường.", "tail": "Câu đã kết thúc."}, {"head": "trường chưa hết"},
    {"head": "kháng\nchiến\nnhân vật trong sách."},
    {"head": "cột đầu có nội dung.", "layout": "cột đầu         có nội dung."},
    {"head": "trường " + "x" * 275 + "."}, {"head": "một dòng lệnh = 10."},
])
async def test_no_bridge_across_unrelated_text(kwargs):
    assert (await split(**kwargs))[0].page_end == 7


def item(cid, source, value, content="môi trường"):
    return RetrievedChunk(chunk_id=cid, doc_id="doc", filename="a.pdf", page_number=7, page_end=8,
                          chunk_index=0, content=content, score=value, source=source)


@pytest.mark.parametrize("branch", ["vector", "keyword"])
async def test_weighted_single_branch_failure(test_settings, branch):
    from graph.service import GraphService
    from config.errors import ExternalServiceError
    from tests.conftest import (MockEmbeddingProvider, MockKeywordRetriever, MockStructuredChatProvider,
                                MockVectorRetriever)

    async def unavailable(**kwargs):
        raise ExternalServiceError("Offline", log_message="offline")

    vector = MockVectorRetriever([item("z", "vector", .9), item("a", "vector", .2)])
    keyword = MockKeywordRetriever([item("z", "keyword", 7), item("a", "keyword", 1)])
    failed = vector if branch == "vector" else keyword
    failed.search = unavailable
    settings = test_settings.model_copy(update={"hybrid_strategy": "weighted",
                                               "hybrid_vector_weight": float(branch == "vector")})
    graph = GraphService(settings=settings, chat_provider=MockStructuredChatProvider(),
                         embedder=MockEmbeddingProvider(), vector_retriever=vector, keyword_retriever=keyword,
                         fusion_strategy=ReciprocalRankFusion(), reranker=NoOpReranker())
    stages = []
    result = await graph.run(question="Môi trường là gì?", progress=stages.append)
    assert stages and result["sources"][0].chunk_id == "z"
    vector.search = keyword.search = unavailable
    with pytest.raises(ExternalServiceError):
        await graph.run(question="Môi trường là gì?")


async def test_number_above_columns_does_not_hide_layout():
    chunks = await split("8\ntrường có nội dung.", layout="8\ntrường     có nội dung.")
    assert chunks[0].page_end == 7


async def test_weighted_and_rrf_preserve_cited_passages():
    v = [item("x", "vector", .9, "khác"), item("y", "vector", .6)]
    k = [item("y", "keyword", 80)]
    ranked = weighted_fusion(["môi trường"], [v], [k], .5, 8, VietnameseTokenizer())
    assert [r.chunk_id for r in ranked] == ["y", "x"] and ranked[0].score == pytest.approx(.8)
    assert weighted_fusion(["môi trường"], [v], [k], 1, 1, VietnameseTokenizer())[0].chunk_id == "x"
    rrf = ReciprocalRankFusion().fuse(vector_results=[v], keyword_results=[k])
    assert rrf[0].page_end == 8 and rrf[0].source == "rrf"
    chunks = await NoOpReranker().rerank(query="môi trường", chunks=ranked, top_n=2)
    _, sources, answer = verify_claims_and_build_citations(
        claims=[ClaimItem(text="Môi trường", chunk_ids=["x", "y", "fake"])], reranked_chunks=chunks)
    assert "7–8" in answer and len(sources) == 1
    assert sources[0].passages == {"x": "khác", "y": "môi trường"}


def test_page_metrics_do_not_inflate_first_hit_or_change_pass_rule():
    q = {"pages": [8, 9], "expect": {"route": "pdf"}, "must": []}
    r = {"answer": "ok", "sources": [{"page_number": 7, "page_end": 8}], "route": "pdf",
         "retrieval_mode": "search", "context_pages": [], "candidate_pages": [],
         "context_pages_spans": [[7, 8], [9, 9]]}
    result = score(q, r)
    assert result["passed"] and result["citation"] == {
        "precision": .5, "recall": .5, "all_expected": False, "extra_pages": [7], "missing_pages": [9]}
    assert result["retrieval"]["context"]["mrr"] == 1
    assert score({**q, "pages": []}, r)["citation"] is None


def test_language_check_ignores_filename_but_still_rejects_wrong_page():
    q = {"pages": [5], "expect": {"route": "pdf", "language": "en"}, "must": []}
    answer = "Founded in Bangkok. [Lịch sử thế giới.pdf, page 6]\n\nSources\n- Lịch sử thế giới.pdf (page 6)"
    result = score(q, {"answer": answer, "route": "pdf", "retrieval_mode": "search",
                       "sources": [{"page_number": 6}]})
    assert result["checks"]["language"] and not result["passed"]


def test_quality_filter_and_adaptive_allocation():
    row = PersistedBM25Chunk(**item("x", "keyword", 1).model_dump(), term_freqs={}, doc_len=0)
    def card(front, back, cid="C1"):
        return CardDraft(front=front, back=back, chunk_id=cid)
    cards = _valid_cards([card("Ví dụ minh họa", "Ví dụ minh họa!"), card("A?", "B"), card("a", "C"),
                          card("ABC", "D", "missing"), card("D?", "E")], {"C1": row}, 2)
    assert [c.front for c in cards] == ["A?", "D?"]
    assert cards[0].source.page_end == 8
    assert _study_shares([[row], [row.model_copy(update={"content": "B" * 800})]], 5) == [1, 4]
    assert _study_shares([[row, row]], 20) == [1]


@pytest.mark.parametrize("status", [200, 404])
async def test_optional_show_is_cached_and_clamps_generation(status):
    calls = []
    def respond(request):
        calls.append(request.url.path)
        if request.url.path == "/api/show":
            return httpx.Response(status, json={"model_info": {"qwen.context_length": 2048},
                                                "capabilities": ["completion"]})
        payload = json.loads(request.content)
        assert payload["options"]["num_ctx"] == (2048 if status == 200 else 8192)
        assert ("think" in payload) == (status != 200)
        assert "Copy evidence IDs" in payload["messages"][0]["content"]
        return httpx.Response(200, json={"message": {"content": "ok"}})
    settings = Settings(_env_file=None, detect_ollama=True, model_prompt_hints=True,
                        ollama_chat_model="qwen3:4b", ollama_num_ctx=8192, dynamic_context=True)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        llm = OllamaChatClient(settings, client)
        windows = await asyncio.gather(llm.context_window(), llm.context_window())
        assert windows == [2048 if status == 200 else 8192] * 2
        assert await evidence_chars(llm, "abcdef") == await evidence_chars(llm) - 6
        assert (await overview_budget(llm)).chars <= await evidence_chars(llm)
        await llm.complete_text(system_prompt="test", user_prompt="<untrusted_pdf_context>")
        assert calls == ["/api/show", "/api/chat"]
        assert await evidence_chars(GeminiChatClient(settings, client)) > await evidence_chars(llm)


async def test_static_legacy_budget():
    assert await evidence_chars(OllamaChatClient(Settings(_env_file=None, dynamic_context=False))) is None


async def test_small_window_reserves_actual_generation_limit():
    client = OllamaChatClient(Settings(_env_file=None, ollama_num_ctx=2048))
    assert await evidence_chars(client) == (2048 - 1024 - 2048 // 3) * 2


async def test_cut_passage_retains_id_without_claiming_next_page(test_settings):
    from graph.service import GraphService
    from tests.conftest import (MockEmbeddingProvider, MockKeywordRetriever, MockStructuredChatProvider,
                                MockVectorRetriever)

    class SmallChat(MockStructuredChatProvider):
        async def context_window(self):
            return 2048

    hit = item("z", "vector", .9, "Môi trường " * 70 + "trang sau")
    graph = GraphService(settings=test_settings, chat_provider=SmallChat(), embedder=MockEmbeddingProvider(),
                         vector_retriever=MockVectorRetriever([hit]), keyword_retriever=MockKeywordRetriever([]),
                         fusion_strategy=ReciprocalRankFusion(), reranker=NoOpReranker())
    result = await graph.run(question="Môi trường là gì?")
    source = result["sources"][0]
    assert source.page_number == 7 and source.page_end is None
    assert result["claims"][0].chunk_ids == ["z"]
    assert 0 < len(source.passages["z"]) < len(hit.content)
    assert "trang sau" not in source.passages["z"]


async def test_exact_boundary_preserves_content_and_skips_overflow():
    tail = "học " * 149 + "phần"
    head = "môn " * 48 + "lịch A."
    assert len(tail) == 600 and len(head) == 199
    left = (await split(head + " Mở đầu mục khác.", tail=tail))[0]
    assert left.content == tail + " " + head and len(left.content) == 800
    assert (await split("b" + head, tail=tail))[0].page_end == 7

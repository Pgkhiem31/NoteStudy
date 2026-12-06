"""Unit tests for Reciprocal Rank Fusion (RRF)."""


from retrieval.fusion import ReciprocalRankFusion
from retrieval.models import RetrievedChunk


def _make_chunk(chunk_id: str, score: float, source: str) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        doc_id="doc1",
        filename="tailieu.pdf",
        page_number=1,
        chunk_index=0,
        content=f"Content for {chunk_id}",
        score=score,
        source=source,  # type: ignore[arg-type]
    )


def test_rrf_deduplication_and_scoring():
    fusion = ReciprocalRankFusion(k=60)

    # Vector results: c1 (rank 1), c2 (rank 2), c3 (rank 3)
    vector_results = [
        _make_chunk("c1", 0.9, "vector"),
        _make_chunk("c2", 0.8, "vector"),
        _make_chunk("c3", 0.7, "vector"),
    ]

    # Keyword results: c2 (rank 1), c4 (rank 2), c1 (rank 3)
    keyword_results = [
        _make_chunk("c2", 15.0, "keyword"),
        _make_chunk("c4", 12.0, "keyword"),
        _make_chunk("c1", 10.0, "keyword"),
    ]

    fused = fusion.fuse(
        vector_results=[vector_results],
        keyword_results=[keyword_results],
        max_results=5,
    )

    # Expected chunks: c2 and c1 appear in both lists, c4 in keyword only, c3 in vector only
    fused_ids = [c.chunk_id for c in fused]
    assert len(fused_ids) == 4
    # c2 score: 1/(60+2) + 1/(60+1) = 1/62 + 1/61 ~ 0.016129 + 0.016393 = 0.03252
    # c1 score: 1/(60+1) + 1/(60+3) = 1/61 + 1/63 ~ 0.016393 + 0.015873 = 0.03226
    # Thus c2 > c1
    assert fused_ids[0] == "c2"
    assert fused_ids[1] == "c1"
    assert "c4" in fused_ids
    assert "c3" in fused_ids
    assert fused[0].source == "rrf"


def test_rrf_max_results_truncation():
    fusion = ReciprocalRankFusion(k=60)
    vector_results = [_make_chunk(f"v_{i}", 1.0 - i * 0.05, "vector") for i in range(10)]
    keyword_results = [_make_chunk(f"k_{i}", 20.0 - i, "keyword") for i in range(10)]

    fused = fusion.fuse(
        vector_results=[vector_results],
        keyword_results=[keyword_results],
        max_results=5,
    )
    assert len(fused) == 5


def test_rrf_sums_lists_from_several_queries():
    fusion = ReciprocalRankFusion(k=60)
    first = [_make_chunk("a", 0.9, "vector"), _make_chunk("b", 0.8, "vector")]
    second = [_make_chunk("b", 0.9, "vector"), _make_chunk("c", 0.8, "vector")]
    fused = fusion.fuse(vector_results=[first, second], keyword_results=[], max_results=5)
    assert [chunk.chunk_id for chunk in fused] == ["b", "a", "c"]
    assert fused[0].score == 1 / 62 + 1 / 61 and fused[0].vector_rank == 1


async def test_cohere_reranker_orders_by_relevance_and_skips_bad_indexes(test_settings):
    import json

    from httpx import AsyncClient, MockTransport, Response

    from retrieval.reranker import CohereReranker

    chunks = [_make_chunk(name, 0.03, "rrf") for name in ("a", "b", "c")]

    def reply(request):
        assert json.loads(request.content)["documents"] == ["Content for a", "Content for b", "Content for c"]
        return Response(200, json={"results": [{"index": 0, "relevance_score": 0.2}, {"index": 2, "relevance_score": 0.9},
                                               {"index": 7, "relevance_score": 1.0}]})

    settings = test_settings.model_copy(update={"cohere_api_key": "test-key"})
    async with AsyncClient(transport=MockTransport(reply)) as http:
        reranked = await CohereReranker(settings=settings, http_client=http).rerank(query="q", chunks=chunks, top_n=3)
    assert [(chunk.chunk_id, chunk.rerank_score) for chunk in reranked] == [("c", 0.9), ("a", 0.2)]


async def test_local_reranker_orders_by_cross_encoder_score(test_settings):
    from retrieval.reranker import LocalReranker

    class FakeCrossEncoder:
        def predict(self, pairs):
            assert pairs[0] == ("q", "Content for a")
            return [0.1, 0.8, 0.5]

    chunks = [_make_chunk(name, 0.03, "rrf") for name in ("a", "b", "c")]
    reranked = await LocalReranker(settings=test_settings, model=FakeCrossEncoder()).rerank(query="q", chunks=chunks, top_n=2)
    assert [(chunk.chunk_id, chunk.rerank_score) for chunk in reranked] == [("b", 0.8), ("c", 0.5)]

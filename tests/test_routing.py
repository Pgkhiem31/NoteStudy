"""Unit tests for LangGraph routing branches (pdf vs direct) and filter propagation."""

import asyncio
from xml.etree import ElementTree

import pytest
from pydantic import ValidationError

from config.errors import ExternalServiceError
from config.errors import ValidationError as NoteStudyValidationError
from graph.service import GraphService
from graph.state import (
    ClaimItem,
    GroundedAnswerPayload,
    OutlineSection,
    OverviewOutline,
    RewriteResult,
    RouteDecision,
)
from ingest.models import DocumentMetadata
from retrieval.fusion import ReciprocalRankFusion
from retrieval.models import PersistedBM25Chunk, RerankedChunk, RetrievedChunk, SearchFilters
from tests.conftest import (
    MockEmbeddingProvider,
    MockKeywordRetriever,
    MockReranker,
    MockStructuredChatProvider,
    MockVectorRetriever,
)


@pytest.mark.parametrize("claim", [{"text": "Ý chính"}, {"text": "Ý chính", "chunk_ids": []}])
def test_grounded_claim_requires_at_least_one_citation(claim):
    with pytest.raises(ValidationError, match="chunk_ids"):
        GroundedAnswerPayload.model_validate({"claims": [claim]})


@pytest.mark.parametrize(("question", "language", "overview"), [
    ("Trình bày các bước truyền một tệp qua TCP.", "vi", False),
    ("Tóm tắt các ý chính", "vi", True),
    ("Explain the TCP control channel in English.", "en", False),
])
async def test_english_source_answer_uses_requested_language_and_keeps_sources(test_settings, question, language, overview):
    original = "The server must respond to every command over TCP."
    translated = "Máy chủ phải phản hồi từng lệnh qua TCP."
    row = PersistedBM25Chunk(chunk_id="p35", doc_id="socket", filename="Socket.docx", page_number=35,
                             chunk_index=0, content=original, term_freqs={}, doc_len=9)
    hit = RetrievedChunk(**row.model_dump(), score=1, source="vector")
    pdf = hit.model_copy(update={"chunk_id": "pdf1", "doc_id": "chapter", "filename": "Chuong 1.pdf"})

    class Corpus:
        async def list_filtered_bm25_chunks(self, *, filters, offset, limit):
            return [row]

    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="pdf", answer_language=language,
                                        retrieval_mode="overview" if overview else "search")
    name = "University of Science and Technology"
    chat.rag_response = GroundedAnswerPayload(claims=[
        ClaimItem(text=original, heading="FTP", chunk_ids=["C1"]),
        ClaimItem(text=name, chunk_ids=["C1"]),
    ])
    if overview:
        chat.rag_response.claims.append(ClaimItem(text="Kênh điều khiển dùng TCP.", chunk_ids=["C1"]))
    else:
        chat.rag_response.claims.append(ClaimItem(text=original, chunk_ids=["C2"]))
    repairs = []

    async def translate(*, system_prompt, user_prompt):
        repairs.append(ElementTree.fromstring(f"<r>{user_prompt}</r>").findtext("excerpt"))
        return translated

    chat.complete_text = translate
    service = GraphService(settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
                           vector_retriever=MockVectorRetriever([hit, pdf]), keyword_retriever=MockKeywordRetriever([hit, pdf]),
                           fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(), corpus_reader=Corpus())
    result = await service.run(question=question)
    assert repairs == ([original] if language == "vi" else [])
    expected = [translated if language == "vi" else original, name]
    # The PDF claim is translated too: before, only Word sources were, and English PDF summaries stayed English.
    expected.append("Kênh điều khiển dùng TCP." if overview else translated if language == "vi" else original)
    assert [c.text for c in result["claims"]] == expected
    assert result["claims"][0].heading == "FTP"
    assert result["claims"][0].chunk_ids == ["p35"]
    assert result["sources"][0].snippet == original


@pytest.mark.parametrize("reply", ["phong hoc phai dat truoc 24 gio", ""])
async def test_a_failed_translation_keeps_the_grounded_answer(test_settings, reply):
    original = "Group study rooms must be booked at least 24 hours in advance."
    hit = RetrievedChunk(chunk_id="s3", doc_id="rules", filename="Rules.docx", page_number=3, chunk_index=0,
                         content=original, score=1, source="vector")
    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="pdf", answer_language="vi")
    chat.rag_response = GroundedAnswerPayload(claims=[ClaimItem(text=original, chunk_ids=["C1"])])

    async def translate(*, system_prompt, user_prompt):
        if not reply:
            raise ExternalServiceError("Ollama lỗi", log_message="down")
        return reply  # unaccented Vietnamese reads as English prose

    chat.complete_text = translate
    service = GraphService(settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
                           vector_retriever=MockVectorRetriever([hit]), keyword_retriever=MockKeywordRetriever([hit]),
                           fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker())
    result = await service.run(question="Phòng học nhóm phải đặt trước bao lâu?")
    assert [claim.text for claim in result["claims"]] == [original]


@pytest.mark.parametrize("threshold", [None, 0.3])  # R10: a threshold for Cohere scores must not drop RRF ones
async def test_a_failed_reranker_falls_back_to_the_rrf_order(test_settings, threshold):
    class OutOfQuota:
        async def rerank(self, **_):
            raise ExternalServiceError("Cohere hết lượt", log_message="cohere_rerank rate limited after 4 attempts")

    hits = [RetrievedChunk(chunk_id=f"k{i}", doc_id="d", filename="a.pdf", page_number=i, chunk_index=0,
                           content=f"Nội dung trang {i} của tài liệu kiểm thử.", score=1, source="keyword")
            for i in (1, 2)]
    hits[1].page_end = 3
    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="pdf", answer_language="vi")
    chat.rag_response = GroundedAnswerPayload(claims=[ClaimItem(text="Ý từ trang 1.", chunk_ids=["C1"])])
    service = GraphService(settings=test_settings.model_copy(update={"rerank_score_threshold": threshold}), chat_provider=chat, embedder=MockEmbeddingProvider(),
                           vector_retriever=MockVectorRetriever(hits), keyword_retriever=MockKeywordRetriever(hits),
                           fusion_strategy=ReciprocalRankFusion(), reranker=OutOfQuota())
    result = await service.run(question="Nội dung trang 1 là gì?")
    assert [claim.text for claim in result["claims"]] == ["Ý từ trang 1."]
    assert result["context_pages"] == [("a.pdf", 1), ("a.pdf", 2), ("a.pdf", 3)]
    assert result["candidate_pages"] == result["context_pages"]


@pytest.mark.asyncio
async def test_routing_pdf_branch_with_filters(test_settings):
    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="pdf", reason="explicit_pdf_question", answer_language="vi")

    embedder = MockEmbeddingProvider()
    chunk = RetrievedChunk(
        chunk_id="doc1:p1:c0",
        doc_id="doc1",
        filename="tailieu.pdf",
        page_number=1,
        chunk_index=0,
        content="Khái niệm cơ bản trong giáo trình tiếng Việt.",
        score=0.9,
        source="vector",
    )
    heading = chunk.model_copy(update={"chunk_id": "doc1:p2:c0", "page_number": 2, "content": "MỤC LỤC\n1. Khái niệm cơ bản"})
    vector_retriever = MockVectorRetriever([heading, chunk])
    keyword_retriever = MockKeywordRetriever([heading, chunk])
    chat.rag_response = GroundedAnswerPayload(
        claims=[ClaimItem(text="Đây là khái niệm cơ bản.", chunk_ids=["C1"])]
    )
    bm25_started = asyncio.Event()
    vector_search = vector_retriever.search
    keyword_search = keyword_retriever.search

    async def concurrent_vector_search(**kwargs):
        await asyncio.wait_for(bm25_started.wait(), timeout=2)
        return await vector_search(**kwargs)

    async def signal_keyword_search(**kwargs):
        bm25_started.set()
        return await keyword_search(**kwargs)

    vector_retriever.search = concurrent_vector_search
    keyword_retriever.search = signal_keyword_search
    fusion = ReciprocalRankFusion(k=test_settings.rrf_k)
    reranker = MockReranker()

    service = GraphService(
        settings=test_settings,
        chat_provider=chat,
        embedder=embedder,
        vector_retriever=vector_retriever,
        keyword_retriever=keyword_retriever,
        fusion_strategy=fusion,
        reranker=reranker,
    )

    filters = SearchFilters(doc_id="doc1", tags=["note"])
    res = await service.run(
        question="Khái niệm cơ bản là gì?",
        filters=filters,
    )

    assert res["route"] == "pdf"
    assert vector_retriever.last_filters is not None
    assert vector_retriever.last_filters.doc_id == "doc1"
    assert vector_retriever.last_filters.tags == ["note"]
    assert keyword_retriever.last_filters == vector_retriever.last_filters
    assert res["insufficient_context"] is False
    assert "[tailieu.pdf, trang 1]" in res["answer"]
    assert "trang 2" not in res["answer"]  # the heading-only chunk never reaches the context
    assert len(res["request_id"]) == 12


@pytest.mark.parametrize(("page_count", "covered_count"), [(0, 0), (7, 7), (15, 15), (330, 300)])
@pytest.mark.parametrize(("question", "language", "location_unit", "sources_heading", "empty_answer_start"), [
    ("Tóm tắt những ý chính trong tài liệu.", "Vietnamese", "trang", "Nguồn", "Tài liệu được chọn"),
    ("Summarize the main ideas in the document.", "English", "page", "Sources", "The selected documents"),
])
async def test_overview_reads_ordered_filtered_chunks_and_cites_each_batch(
    test_settings, page_count, covered_count, question, language, location_unit, sources_heading, empty_answer_start,
):
    class Corpus:
        async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
            assert filters == SearchFilters(doc_id="doc1", tags=["note"])
            assert offset == 0
            return [
                PersistedBM25Chunk(
                    chunk_id=f"p{page}", doc_id="doc1", filename="tailieu.pdf",
                    page_number=page, chunk_index=0, content=f"Ý chính số {page}.",
                    term_freqs={}, doc_len=4,
                )
                for page in reversed(range(2, min(page_count, limit) + 2))
            ]

    class OverviewChat(MockStructuredChatProvider):
        async def complete_structured(self, *, system_prompt, user_prompt, schema):
            if "<untrusted_ideas>" in user_prompt:
                assert schema is OverviewOutline
                raise ExternalServiceError("merge failed")  # the merge step falls back to batch claims
            assert schema is GroundedAnswerPayload
            assert f"values in {language}" in system_prompt
            document = ElementTree.fromstring(f"<request>{user_prompt}</request>")
            assert document.findtext("overview_batch") == "true"
            claims = [
                ClaimItem(text=chunk.text.strip(), heading="Ý chính", chunk_ids=[chunk.attrib["id"]])
                for chunk in document.findall("./untrusted_pdf_context/chunk")
            ]
            return GroundedAnswerPayload(claims=[
                *claims, claims[0], ClaimItem(text="Ý không có nguồn", chunk_ids=["C99"]),
            ])

    chat = OverviewChat()
    embedding = MockEmbeddingProvider()
    vector = MockVectorRetriever([])
    keyword = MockKeywordRetriever([])
    service = GraphService(
        settings=test_settings, chat_provider=chat, embedder=embedding,
        vector_retriever=vector, keyword_retriever=keyword, fusion_strategy=ReciprocalRankFusion(),
        reranker=MockReranker(), corpus_reader=Corpus(),
    )
    result = await service.run(
        question=question,
        filters=SearchFilters(doc_id="doc1", tags=["note"]),
        history=[{"role": "assistant", "content": "An earlier answer in English."}],
    )

    assert result["route"] == "pdf"
    assert embedding.call_count == 0
    assert vector.last_filters is None and keyword.last_filters is None
    # one batch holds 12 chunks and adds its share of the file's 16 ideas; a failed merge keeps 16 spread evenly
    sizes = [min(12, covered_count - start) for start in range(0, covered_count, 12)]
    per_batch = max(3, -(-16 // len(sizes))) if len(sizes) > 1 else 12
    shown = min(16, sum(min(per_batch, size) for size in sizes))
    assert len(result["claims"]) == shown
    assert len(result["sources"]) == shown
    assert result["insufficient_context"] == (covered_count == 0)
    assert "Ý không có nguồn" not in result["answer"]
    assert bool(result["coverage_note"]) == (covered_count < page_count)
    if covered_count:
        first_page = result["sources"][0].page_number
        assert f"[tailieu.pdf, {location_unit} {first_page}]" in result["answer"]
        assert f"\n{sources_heading}\n" in result["answer"]
    else:
        assert result["answer"].startswith(empty_answer_start)
    pages = [source.page_number for source in result["sources"]]
    assert pages == sorted(pages)
    if 0 < shown == page_count:
        assert pages == list(range(2, page_count + 2))


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "language_code", "language", "selected"), [
    ("Chào bạn, bạn làm được gì?", "vi", "Vietnamese", True),  # small talk stays direct inside a notebook
    ("Tóm tắt lịch sử toán học.", "vi", "Vietnamese", False),  # general knowledge only without a selected file
    ("Summarize the history of mathematics.", "en", "English", False),
])
async def test_routing_direct_branch_zero_retrieval(test_settings, question, language_code, language, selected):
    class DirectChat(MockStructuredChatProvider):
        async def complete_text(self, *, system_prompt, user_prompt):
            assert f"natural {language}" in system_prompt
            return self.direct_text_response

    chat = DirectChat()
    chat.route_response = RouteDecision(route="direct", reason="general_knowledge", answer_language=language_code)
    chat.direct_text_response = "Xin chào! Tôi có thể giúp gì cho việc học của bạn hôm nay?"

    embedder = MockEmbeddingProvider()
    vector_retriever = MockVectorRetriever([])
    keyword_retriever = MockKeywordRetriever([])
    fusion = ReciprocalRankFusion(k=test_settings.rrf_k)
    reranker = MockReranker()

    service = GraphService(
        settings=test_settings,
        chat_provider=chat,
        embedder=embedder,
        vector_retriever=vector_retriever,
        keyword_retriever=keyword_retriever,
        fusion_strategy=fusion,
        reranker=reranker,
    )

    res = await service.run(
        question=question,
        filters=SearchFilters(doc_id="selected-document") if selected else SearchFilters(),
    )

    assert res["route"] == "direct"
    assert res["answer"] == chat.direct_text_response
    assert res["claims"] == []
    assert res["sources"] == []
    assert embedder.call_count == 0
    assert vector_retriever.last_filters is None
    assert keyword_retriever.last_filters is None


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "reads_overview"), [
    ("Nêu toàn bộ diễn biến của chiến dịch và vai trò của hậu cần", False),
    ("ACK khác NACK thế nào?", False),
    ("Tóm tắt chương 2", True),
    ("tom tat chuong 2", True),
    ("Give me an outline of chapter 3", True),
])
async def test_llm_overview_mode_requires_summary_cue(test_settings, question, reads_overview):
    calls = []

    class Corpus:
        async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
            calls.append(limit)
            return []

    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="pdf", answer_language="vi", retrieval_mode="overview")
    vector = MockVectorRetriever([])
    service = GraphService(
        settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
        vector_retriever=vector, keyword_retriever=MockKeywordRetriever([]),
        fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(), corpus_reader=Corpus(),
    )
    await service.run(question=question, filters=SearchFilters())

    assert bool(calls) == reads_overview
    assert (vector.last_filters is not None) == (not reads_overview)


@pytest.mark.asyncio
async def test_overview_skips_batches_without_claims(test_settings):
    class Corpus:
        async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
            return [
                PersistedBM25Chunk(
                    chunk_id=f"p{page}", doc_id="doc1", filename="tailieu.pdf", page_number=page,
                    chunk_index=0, content="x" * 5000, term_freqs={}, doc_len=1,
                )
                for page in range(1, 5)
            ]

    class BatchChat(MockStructuredChatProvider):
        calls = 0

        async def complete_structured(self, *, system_prompt, user_prompt, schema):
            if schema is not GroundedAnswerPayload:
                return await super().complete_structured(
                    system_prompt=system_prompt, user_prompt=user_prompt, schema=schema
                )
            if "<untrusted_ideas>" in user_prompt:
                raise ExternalServiceError("merge failed")
            BatchChat.calls += 1
            if BatchChat.calls == 1:
                return GroundedAnswerPayload(insufficient_context=True)
            if BatchChat.calls == 2:
                return GroundedAnswerPayload()
            return GroundedAnswerPayload(claims=[ClaimItem(text="Ý từ lô cuối.", chunk_ids=["C1"])])

    service = GraphService(
        settings=test_settings, chat_provider=BatchChat(), embedder=MockEmbeddingProvider(),
        vector_retriever=MockVectorRetriever([]), keyword_retriever=MockKeywordRetriever([]),
        fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(), corpus_reader=Corpus(),
    )
    result = await service.run(question="Tóm tắt tài liệu", filters=SearchFilters())

    assert BatchChat.calls == 4
    assert [claim.text for claim in result["claims"]] == ["Ý từ lô cuối."]
    assert result["insufficient_context"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("pages", [1, 3])
async def test_overview_merges_batch_ideas_with_real_chunk_citations(test_settings, pages):
    class Corpus:
        async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
            return [
                PersistedBM25Chunk(
                    chunk_id=f"p{page}", doc_id="doc1", filename="tailieu.pdf", page_number=page,
                    chunk_index=0, content="x" * 5000, term_freqs={}, doc_len=1,
                )
                for page in range(1, pages + 1)
            ]

    reduce_prompts = []

    class MergeChat(MockStructuredChatProvider):
        async def complete_structured(self, *, system_prompt, user_prompt, schema):
            document = ElementTree.fromstring(f"<request>{user_prompt}</request>")
            if document.find("untrusted_ideas") is not None:
                reduce_prompts.append(user_prompt)
                ids = [idea.attrib["id"] for idea in document.findall("./untrusted_ideas/idea")]
                # the last idea is picked; an unknown id and a repeated id are ignored
                return OverviewOutline(title="Tài liệu", sections=[
                    OutlineSection(heading="Chủ đề", idea_ids=[ids[-1], "I99", ids[-1]]),
                ])
            page = document.find("./untrusted_pdf_context/chunk").attrib["page"]
            return GroundedAnswerPayload(claims=[ClaimItem(text=f"Cùng một ý, cách viết V{page}.", chunk_ids=["C1"])])

    service = GraphService(
        settings=test_settings, chat_provider=MergeChat(), embedder=MockEmbeddingProvider(),
        vector_retriever=MockVectorRetriever([]), keyword_retriever=MockKeywordRetriever([]),
        fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(), corpus_reader=Corpus(),
    )
    result = await service.run(question="Tóm tắt tài liệu", filters=SearchFilters())

    assert len(reduce_prompts) == (pages > 1)
    assert [claim.text for claim in result["claims"]] == [f"Cùng một ý, cách viết V{pages}."]
    assert [claim.heading for claim in result["claims"]] == (["Chủ đề"] if pages > 1 else [""])
    assert [source.chunk_id for source in result["sources"]] == [f"p{pages}"]


@pytest.mark.asyncio
async def test_router_provider_handles_routing_and_rewrite_only(test_settings):
    router = MockStructuredChatProvider()
    router.rewrite_response = RewriteResult(standalone_question="Câu hỏi độc lập?", is_rewritten=True)
    answer = MockStructuredChatProvider()
    answer.route_response = RouteDecision(route="direct", answer_language="vi")  # must be ignored
    answer.rewrite_response = RewriteResult(standalone_question="Sai mô hình", is_rewritten=True)
    chunk = RetrievedChunk(
        chunk_id="c1", doc_id="doc1", filename="tailieu.pdf", page_number=1, chunk_index=0,
        content="Nội dung.", score=0.9, source="vector",
    )
    keyword = MockKeywordRetriever([chunk])
    queries = []
    keyword_search = keyword.search

    async def record_query(**kwargs):
        queries.append(kwargs["query_text"])
        return await keyword_search(**kwargs)

    keyword.search = record_query
    service = GraphService(
        settings=test_settings, chat_provider=answer, router_provider=router, embedder=MockEmbeddingProvider(),
        vector_retriever=MockVectorRetriever([chunk]), keyword_retriever=keyword,
        fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(),
    )
    result = await service.run(question="Còn bước sau?", history=[{"role": "user", "content": "Bước đầu là gì?"}])

    assert result["route"] == "pdf"
    assert queries == ["Câu hỏi độc lập?", "Còn bước sau?"]  # the original is searched beside the rewrite
    assert result["insufficient_context"] is False


def test_log_lines_carry_the_request_id():
    import json
    import logging

    from config.logging import _JsonStageFormatter, request_id

    record = logging.LogRecord("notestudy.graph", logging.INFO, __file__, 1, "stage=x status=ok", None, None)
    token = request_id.set("abc123")
    try:
        assert json.loads(_JsonStageFormatter().format(record))["request_id"] == "abc123"
    finally:
        request_id.reset(token)
    assert "request_id" not in json.loads(_JsonStageFormatter().format(record))


def test_history_keeps_questions_and_shortens_long_answers():
    from graph.builder import _format_history_xml

    history = [{"role": "user", "content": "Q" * 2_000}, {"role": "assistant", "content": "A" * 7_000}] * 5
    xml = _format_history_xml(history)
    assert xml.count("Q") == 10_000 and xml.count("A") == 5 * 1_500


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "mode", "expected"), [
    ("Kiến trúc và phát hiện?", "search",
     ["Kiến trúc và phát hiện?", "Kiến trúc là gì?", "Phát hiện thế nào?", "Architecture and discovery?"]),
    ("Tóm tắt kiến trúc và phát hiện", "overview", ["Tóm tắt kiến trúc và phát hiện"]),
])
async def test_each_router_sub_question_and_english_query_gets_its_own_search(test_settings, question, mode, expected):
    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="pdf", answer_language="vi", retrieval_mode=mode,
                                        sub_questions=["Kiến trúc là gì?", " ", "Phát hiện thế nào?"],
                                        english_query=" Architecture and discovery? ")
    chunk = RetrievedChunk(chunk_id="c1", doc_id="doc1", filename="tailieu.pdf", page_number=1, chunk_index=0,
                           content="Nội dung.", score=0.9, source="vector")
    keyword = MockKeywordRetriever([chunk])
    queries = []
    keyword_search = keyword.search

    async def record_query(**kwargs):
        queries.append(kwargs["query_text"])
        return await keyword_search(**kwargs)

    keyword.search = record_query
    service = GraphService(
        settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
        vector_retriever=MockVectorRetriever([chunk]), keyword_retriever=keyword,
        fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(),
    )
    await service.run(question=question)
    # An overview keeps no sub-questions; without a corpus reader it falls back to one plain search here.
    assert queries == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(("with_documents", "expected"), [(True, "true"), (False, "false")])
async def test_router_treats_notebook_documents_as_selected_scope(test_settings, with_documents, expected):
    from ingest.models import DocumentMetadata

    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="direct", answer_language="vi")
    prompts = []
    route = chat.complete_structured

    async def record(**kwargs):
        if kwargs["schema"] is RouteDecision:
            prompts.append(kwargs["user_prompt"])
        return await route(**kwargs)

    chat.complete_structured = record
    service = GraphService(
        settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
        vector_retriever=MockVectorRetriever([]), keyword_retriever=MockKeywordRetriever([]),
        fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(),
    )
    documents = [DocumentMetadata(doc_id="d1", filename="tailieu.pdf", title="Tài liệu", page_count=1,
                                  chunk_count=1, uploaded_at="2026-12-06T00:00:00Z")] if with_documents else None
    await service.run(question="Tin nhắn có được mã hóa không?", documents=documents)
    assert f"<scope_selected>{expected}</scope_selected>" in prompts[0]


@pytest.mark.parametrize(("question", "expected"), [
    ("Theo nghiên cứu của Shatz (2026), bao nhiêu phần trăm sinh viên trì hoãn?", True),
    ("Trả lời bằng tiếng Anh: Shatz (2026) khảo sát bao nhiêu sinh viên?", False),
    ("What is the default TCP port?", False),
    ("Explain the WASSUP frame in Report Socket.pdf", False),
])
def test_vietnamese_questions_keep_a_vietnamese_answer(question, expected):
    from graph.builder import _written_in_vietnamese

    assert _written_in_vietnamese(question) is expected


@pytest.mark.asyncio
async def test_overview_keeps_other_batches_when_one_batch_fails(test_settings):
    from config.errors import ExternalServiceError
    from graph.state import GroundedAnswerPayload
    from retrieval.models import PersistedBM25Chunk

    rows = [PersistedBM25Chunk(chunk_id=f"c{i}", doc_id="doc1", filename="tailieu.pdf", page_number=i + 1,
                               chunk_index=0, content=f"Ý {i}. " + "x" * 5_000, term_freqs={"y": 1}, doc_len=1)
            for i in range(2)]

    class Corpus:
        async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
            return rows[offset:offset + limit]

    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="pdf", answer_language="vi", retrieval_mode="overview")
    batch_calls = []
    complete = chat.complete_structured

    async def flaky(**kwargs):
        if kwargs["schema"] is not GroundedAnswerPayload:
            return await complete(**kwargs)
        if "<untrusted_ideas>" in kwargs["user_prompt"]:  # the merge step after several batches
            return GroundedAnswerPayload(claims=[ClaimItem(text="Ý từ lô hai.", chunk_ids=["I1"])])
        batch_calls.append(1)
        if len(batch_calls) == 1:
            raise ExternalServiceError("timeout")
        return GroundedAnswerPayload(claims=[ClaimItem(text="Ý từ lô hai.", chunk_ids=["C1"])])

    chat.complete_structured = flaky
    service = GraphService(
        settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
        vector_retriever=MockVectorRetriever([]), keyword_retriever=MockKeywordRetriever([]),
        fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(), corpus_reader=Corpus(),
    )
    res = await service.run(question="Tóm tắt tài liệu")
    assert len(batch_calls) == 2
    assert [claim.text for claim in res["claims"]] == ["Ý từ lô hai."]


@pytest.mark.asyncio
async def test_overview_reports_the_error_when_every_batch_fails(test_settings):
    from config.errors import ExternalServiceError
    from graph.state import GroundedAnswerPayload
    from retrieval.models import PersistedBM25Chunk

    rows = [PersistedBM25Chunk(chunk_id=f"c{i}", doc_id="doc1", filename="tailieu.pdf", page_number=i + 1,
                               chunk_index=0, content=f"Ý {i}. " + "x" * 5_000, term_freqs={"y": 1}, doc_len=1)
            for i in range(2)]

    class Corpus:
        async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
            return rows[offset:offset + limit]

    chat = MockStructuredChatProvider()
    complete = chat.complete_structured

    async def offline(**kwargs):
        if kwargs["schema"] is GroundedAnswerPayload:
            raise ExternalServiceError("Không thể kết nối với Ollama.")
        return await complete(**kwargs)

    chat.complete_structured = offline
    service = GraphService(
        settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
        vector_retriever=MockVectorRetriever([]), keyword_retriever=MockKeywordRetriever([]),
        fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(), corpus_reader=Corpus(),
    )
    with pytest.raises(ExternalServiceError):
        await service.run(question="Tóm tắt tài liệu")


@pytest.mark.asyncio
@pytest.mark.parametrize(("material", "english_fused"), [
    ("Mỗi máy phát gói HELLO tới cổng UDP 9999 sau mỗi ba giây.", False),
    ("Each email moves through DRAFT, APPROVED, SENDING and SENT states.", True),
])
async def test_english_query_is_fused_only_for_english_material(test_settings, material, english_fused):
    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="pdf", answer_language="vi", english_query="Which states exist?")
    main = RetrievedChunk(chunk_id="main", doc_id="doc1", filename="tailieu.pdf", page_number=1, chunk_index=0,
                          content=material, score=0.9, source="keyword")
    english_only = main.model_copy(update={"chunk_id": "english-only", "content": "Only the English query finds this."})

    class Keyword:
        async def search(self, *, query_text, filters, top_k):
            return [english_only] if query_text == "Which states exist?" else [main]

    class Spy(ReciprocalRankFusion):
        def fuse(self, *, vector_results, keyword_results, max_results=20):
            self.ids = {chunk.chunk_id for results in keyword_results for chunk in results}
            return super().fuse(vector_results=vector_results, keyword_results=keyword_results, max_results=max_results)

    spy = Spy()
    service = GraphService(
        settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
        vector_retriever=MockVectorRetriever([main]), keyword_retriever=Keyword(),
        fusion_strategy=spy, reranker=MockReranker(),
    )
    await service.run(question="Có những trạng thái nào?")
    assert ("english-only" in spy.ids) is english_fused


@pytest.mark.asyncio
async def test_keyword_search_answers_when_the_embedding_service_fails(test_settings):
    class QuotaExhausted(MockEmbeddingProvider):
        async def embed_queries(self, texts):
            raise ExternalServiceError("Gemini đã hết hạn mức hằng ngày.", log_message="Gemini daily quota exhausted")

    chunk = RetrievedChunk(chunk_id="doc1:p3:c0", doc_id="doc1", filename="tailieu.pdf", page_number=3, chunk_index=0,
                           content="Mỗi máy phát gói HELLO tới cổng UDP 9999.", score=1.0, source="keyword")
    service = GraphService(
        settings=test_settings, chat_provider=MockStructuredChatProvider(), embedder=QuotaExhausted(),
        vector_retriever=MockVectorRetriever([chunk]), keyword_retriever=MockKeywordRetriever([chunk]),
        fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(),
    )
    result = await service.run(question="Gói HELLO gửi tới cổng nào?")
    assert [source.page_number for source in result["sources"]] == [3]
    assert result["claims"]


@pytest.mark.asyncio
@pytest.mark.parametrize("ticked", [["team", "dc"], None])  # None: every file ticked, so no doc_ids are sent
async def test_overview_of_several_files_reads_and_merges_each_file(test_settings, ticked):
    sizes = {"team": 300, "dc": 38}  # the first file alone used to fill the whole budget
    reads = []

    class Corpus:
        async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
            reads.append(filters.doc_id)
            return [
                PersistedBM25Chunk(
                    chunk_id=f"{filters.doc_id}-{index}", doc_id=filters.doc_id, filename=f"{filters.doc_id}.pdf",
                    page_number=index + 1, chunk_index=0, content="x" * 400, term_freqs={}, doc_len=1,
                )
                for index in range(min(sizes[filters.doc_id], limit))
            ]

    batch_docs, reduce_docs = [], []

    class MergeChat(MockStructuredChatProvider):
        async def complete_structured(self, *, system_prompt, user_prompt, schema):
            document = ElementTree.fromstring(f"<request>{user_prompt}</request>")
            if document.find("untrusted_ideas") is not None:
                ideas = document.findall("./untrusted_ideas/idea")
                files = {idea.text.split()[0] for idea in ideas}
                reduce_docs.append(files)
                return OverviewOutline(title="Tóm tắt" if files == {"team.pdf"} else "# trang 1", sections=[
                    OutlineSection(heading="Ý", idea_ids=[idea.attrib["id"] for idea in ideas]),
                ])
            chunks = document.findall("./untrusted_pdf_context/chunk")
            files = {chunk.attrib["file"] for chunk in chunks}
            batch_docs.append(files)
            return GroundedAnswerPayload(claims=[
                ClaimItem(text=f"{chunk.attrib['file']} ý {chunk.attrib['id']}", chunk_ids=[chunk.attrib["id"]])
                for chunk in chunks
            ])

    service = GraphService(
        settings=test_settings, chat_provider=MergeChat(), embedder=MockEmbeddingProvider(),
        vector_retriever=MockVectorRetriever([]), keyword_retriever=MockKeywordRetriever([]),
        fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(), corpus_reader=Corpus(),
    )
    documents = [DocumentMetadata(doc_id=doc, filename=f"{doc}.pdf", page_count=size, chunk_count=size)
                 for doc, size in sizes.items()]
    result = await service.run(question="Tóm tắt tài liệu", filters=SearchFilters(doc_ids=ticked),
                               documents=documents)

    assert reads == ["team", "dc"]
    assert all(len(files) == 1 for files in batch_docs)  # a batch never mixes files
    assert sorted(len([1 for files in batch_docs if files == {f"{doc}.pdf"}]) for doc in sizes) == [4, 21]
    assert sorted(map(sorted, reduce_docs)) == [["dc.pdf"], ["team.pdf"]]
    cited = {source.chunk_id.split("-")[0] for source in result["sources"]}
    assert cited == {"team", "dc"}
    # one section per file, in file order; a title with Markdown or a page number falls back to the file name
    labels = list(dict.fromkeys(claim.document for claim in result["claims"]))
    assert labels == ["dc.pdf", "Tóm tắt (team.pdf)"]
    assert "## 1. dc.pdf" in result["answer"] and "## 2. Tóm tắt (team.pdf)" in result["answer"]


@pytest.mark.asyncio
async def test_overview_batches_of_a_long_context_model_run_together_and_keep_reading_order(test_settings):
    from retrieval.models import OverviewBudget

    rows = [PersistedBM25Chunk(chunk_id=f"c{i}", doc_id="doc1", filename="tailieu.pdf", page_number=i + 1,
                               chunk_index=0, content=f"Ý số {i + 1}.", term_freqs={"y": 1}, doc_len=1)
            for i in range(4)]

    class Corpus:
        async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
            return rows[offset:offset + limit]

    class ParallelChat(MockStructuredChatProvider):
        overview_budget = OverviewBudget(batches=4, chunks=1, chars=10_000, parallel=4)

        def __init__(self):
            super().__init__()
            self.running = self.most = 0

        async def complete_structured(self, *, system_prompt, user_prompt, schema):
            if schema is not GroundedAnswerPayload or "<overview_batch>" not in user_prompt:
                return await super().complete_structured(system_prompt=system_prompt, user_prompt=user_prompt,
                                                         schema=schema)
            text = ElementTree.fromstring(f"<r>{user_prompt}</r>").find(".//chunk").text.strip()
            page = int(text[5:-1])
            self.running += 1
            self.most = max(self.most, self.running)
            await asyncio.sleep(0.01 * (5 - page))  # later pages answer first
            self.running -= 1
            return GroundedAnswerPayload(claims=[ClaimItem(text=text, chunk_ids=["C1"])])

    chat = ParallelChat()
    chat.route_response = RouteDecision(route="pdf", answer_language="vi", retrieval_mode="overview")
    service = GraphService(
        settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
        vector_retriever=MockVectorRetriever([]), keyword_retriever=MockKeywordRetriever([]),
        fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(), corpus_reader=Corpus(),
    )
    result = await service.run(question="Tóm tắt tài liệu")
    assert chat.most == 4
    assert [claim.text for claim in result["claims"]] == [f"Ý số {page}." for page in range(1, 5)]


@pytest.mark.parametrize(("text", "english"), [
    ("A booking lasts at most 3 hours", True),
    ("Study room booking duration", True),
    ("University of Science and Technology", False),  # a name keeps its words
    ("Session setup", False),
    ("Phân rã theo chức năng (By function)", False),
])
def test_short_english_clauses_are_found_for_translation(text, english):
    from graph.builder import _has_english_prose
    assert _has_english_prose(text) == english


@pytest.mark.parametrize(("language", "words"), [("vi", "chỉ tìm theo từ khóa"), ("en", "keyword search only")])
async def test_keyword_only_answers_say_semantic_search_was_unavailable(test_settings, language, words):
    hit = RetrievedChunk(chunk_id="k1", doc_id="d", filename="a.pdf", page_number=1, chunk_index=0,
                         content="Nội dung kiểm thử mẫu từ tài liệu.", score=1, source="keyword")

    class QuotaEmbedder(MockEmbeddingProvider):
        async def embed_queries(self, texts):
            raise ExternalServiceError("Hết hạn mức", log_message="Gemini daily quota exhausted")

    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="pdf", answer_language=language)
    service = GraphService(settings=test_settings, chat_provider=chat, embedder=QuotaEmbedder(),
                           vector_retriever=MockVectorRetriever([]), keyword_retriever=MockKeywordRetriever([hit]),
                           fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker())
    question = "What does the file say?" if language == "en" else "Nội dung là gì?"
    result = await service.run(question=question)
    assert result["claims"]
    assert words in result["coverage_note"]


@pytest.mark.parametrize(("language", "words"), [("vi", "1/3 phần (1 đoạn) không đọc được"), ("en", "1/3 parts (1 excerpts) could not be read")])
async def test_overview_says_which_batches_could_not_be_read(test_settings, language, words):
    from retrieval.models import OverviewBudget

    rows = [PersistedBM25Chunk(chunk_id=f"c{i}", doc_id="doc1", filename="tailieu.pdf", page_number=i + 1,
                               chunk_index=0, content=f"Ý số {i + 1}.", term_freqs={"y": 1}, doc_len=1)
            for i in range(3)]

    class Corpus:
        async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
            return rows[offset:offset + limit]

    class FlakyChat(MockStructuredChatProvider):
        overview_budget = OverviewBudget(batches=3, chunks=1, chars=10_000, parallel=1)

        async def complete_structured(self, *, system_prompt, user_prompt, schema):
            if schema is not GroundedAnswerPayload or "<overview_batch>" not in user_prompt:
                return await super().complete_structured(system_prompt=system_prompt, user_prompt=user_prompt, schema=schema)
            text = ElementTree.fromstring(f"<r>{user_prompt}</r>").find(".//chunk").text.strip()
            if text == "Ý số 2.":
                raise ExternalServiceError("timeout")
            return GroundedAnswerPayload(claims=[ClaimItem(text=text, chunk_ids=["C1"])])

    chat = FlakyChat()
    chat.route_response = RouteDecision(route="pdf", answer_language=language, retrieval_mode="overview")
    service = GraphService(
        settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
        vector_retriever=MockVectorRetriever([]), keyword_retriever=MockKeywordRetriever([]),
        fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(), corpus_reader=Corpus(),
    )
    result = await service.run(question="Tóm tắt tài liệu" if language == "vi" else "Summarize the document")
    assert [claim.text for claim in result["claims"]] == ["Ý số 1.", "Ý số 3."]
    assert words in result["coverage_note"]


@pytest.mark.parametrize("question", [
    "Hãy vẽ luồng xử lí hiện tại ở phần hỏi đáp từ lúc người dùng upload file cho tới khi nhận được answer",
    "Tóm tắt lịch sử toán học.",
    "Thủ đô của nước Pháp là gì?",
])
async def test_inside_a_notebook_only_small_talk_is_answered_without_the_documents(test_settings, question):
    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="direct", reason="about_the_assistant", answer_language="vi")
    vector_retriever = MockVectorRetriever([])
    service = GraphService(settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
                           vector_retriever=vector_retriever, keyword_retriever=MockKeywordRetriever([]),
                           fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker())
    res = await service.run(question=question, filters=SearchFilters(doc_id="selected-document"))
    assert res["route"] == "pdf" and "direct_overridden_in_notebook" in res["route_reason"]
    assert vector_retriever.last_filters is not None  # it searched the notebook
    assert res["insufficient_context"] and res["sources"] == []  # nothing found: says so instead of guessing


@pytest.mark.parametrize(("question", "small_talk"), [
    ("Xin chào, bạn giúp được tôi những gì?", True), ("chao ban", True), ("Cảm ơn nhé!", True),
    ("Hello, what can you do?", True), ("Bạn là ai?", True),
    ("Chào thầy, cho em hỏi hạn nộp bài tập lớn là khi nào và nộp ở đâu, gửi qua email hay nộp trên hệ thống ạ?", False),
    ("Luồng xử lý của hệ thống là gì?", False), ("Hi-Fi là gì?", False),
])
def test_small_talk_is_recognized_with_or_without_accents(question, small_talk):
    from graph.builder import _is_small_talk
    assert _is_small_talk(question) == small_talk


HISTORY_WITH_CITATIONS = [
    {"role": "user", "content": "Tóm tắt giới hạn hàm hai biến"},
    {"role": "assistant", "content": "## 1. Giải tích (Chuong 1.pdf)\n\n- Giới hạn dọc theo hai đường. [Chuong 1.pdf, trang 34]"
                                     "\n\n## 2. Chuong 2.pdf\n\n- Đạo hàm riêng. [Chuong 2.pdf, trang 3]"
                                     "\n\n\nNguồn\n- Chuong 1.pdf (trang 34)\n- Chuong 2.pdf (trang 3)"},
]


async def test_earlier_answers_reach_the_rewriter_without_file_names(test_settings):
    prompts = []

    class Recording(MockStructuredChatProvider):
        async def complete_structured(self, *, system_prompt, user_prompt, schema):
            if schema is RewriteResult:
                prompts.append(user_prompt)
            return await super().complete_structured(system_prompt=system_prompt, user_prompt=user_prompt, schema=schema)

    service = GraphService(settings=test_settings, chat_provider=Recording(), embedder=MockEmbeddingProvider(),
                           vector_retriever=MockVectorRetriever([]), keyword_retriever=MockKeywordRetriever([]),
                           fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker())
    await service.run(question="Còn đạo hàm thì sao?", history=HISTORY_WITH_CITATIONS)
    assert "Giới hạn dọc theo hai đường." in prompts[0] and "Đạo hàm riêng." in prompts[0]
    assert ".pdf" not in prompts[0] and "Nguồn" not in prompts[0]


async def test_a_file_name_the_rewriter_adds_neither_narrows_nor_breaks_the_ticked_scope(test_settings):
    """Seen on the app: the rewriter copied "Chuong 1.pdf" from history into "summarize the file", so a two-file
    summary became Chuong 1 only, and with only Chuong 2 ticked the question failed with "file not found"."""
    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="pdf", answer_language="vi")
    chat.rewrite_response = RewriteResult(standalone_question="Tóm tắt các ý chính trong Chuong 1.pdf", is_rewritten=True)
    vector_retriever = MockVectorRetriever([])
    service = GraphService(settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
                           vector_retriever=vector_retriever, keyword_retriever=MockKeywordRetriever([]),
                           fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker())
    chapter_two = [DocumentMetadata(doc_id="c2", filename="Chuong 2.pdf", page_count=39, chunk_count=44)]
    result = await service.run(question="Giới hạn được định nghĩa thế nào?", history=HISTORY_WITH_CITATIONS,
                               filters=SearchFilters(doc_ids=["c2"]), documents=chapter_two)
    assert result["status"] in ("ok", "insufficient_context")  # no "file not found" error
    assert vector_retriever.last_filters.doc_ids == ["c2"]
    with pytest.raises(NoteStudyValidationError):  # a name the student typed is still checked
        await service.run(question="Tóm tắt Chuong 1.pdf", filters=SearchFilters(doc_ids=["c2"]), documents=chapter_two)


@pytest.mark.parametrize(("question", "summary"), [
    ("Hãy tóm tắt những ý chính có trên file", True), ("Tóm tắt tài liệu", True), ("tóm tắt tệp này", True),
    ("Tóm tắt những ý chính của tài liệu này", True), ("Tóm tắt chương 2 về đạo hàm", False),
])
def test_whole_file_summary_requests_skip_the_rewriter(question, summary):
    from graph.builder import _document_summary_language
    assert (_document_summary_language(question) == "vi") == summary


def test_every_document_keeps_a_batch_when_documents_outnumber_the_budget():
    """R6: 12 files on a 10-batch budget used to leave the last two out of the summary."""
    from graph.builder import _share_overview_batches

    assert _share_overview_batches([3] * 12, 10) == [1] * 12
    assert _share_overview_batches([0, 2], 1) == [0, 1]
    assert _share_overview_batches([1, 5, 9], 10) == [1, 4, 5]


def test_long_past_questions_are_cut_like_past_answers():
    """R7: five pasted 8,000-character questions used to fill the small model's window before the new question."""
    from graph.builder import _HISTORY_ANSWER_CHARS, _HISTORY_QUESTION_CHARS, _format_history_xml

    history = [{"role": "user", "content": "q" * 8_000}, {"role": "assistant", "content": "a" * 8_000}] * 5
    formatted = _format_history_xml(history)
    assert formatted.count("q" * _HISTORY_QUESTION_CHARS + "…") == 5 and "q" * (_HISTORY_QUESTION_CHARS + 1) not in formatted
    assert "a" * (_HISTORY_ANSWER_CHARS + 1) not in formatted
    assert "Ngắn?" in _format_history_xml([{"role": "user", "content": "Ngắn?"}])
    escaped = _format_history_xml([{"role": "user", "content": "&" * 8_000}])
    assert "&amp;" * (_HISTORY_QUESTION_CHARS // 5) + "…" in escaped
    assert len(escaped) < _HISTORY_QUESTION_CHARS + 100


async def test_an_english_query_equal_to_the_question_keeps_its_results(test_settings):
    """R2: on Vietnamese material, an English question echoed as english_query lost its only result list."""
    question = "Which port does the HELLO packet use?"
    main = RetrievedChunk(chunk_id="main", doc_id="d", filename="tailieu.pdf", page_number=1, chunk_index=0,
                          content="Mỗi máy phát gói HELLO tới cổng UDP 9999 sau mỗi ba giây.", score=0.9, source="keyword")
    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="pdf", answer_language="en", english_query=question)
    service = GraphService(settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
                           vector_retriever=MockVectorRetriever([main]), keyword_retriever=MockKeywordRetriever([main]),
                           fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker())
    result = await service.run(question=question)
    assert result["candidate_pages"] == [("tailieu.pdf", 1)] and not result["insufficient_context"]


async def test_context_keeps_a_numeric_table_and_skips_contents(test_settings):
    hits = [
        RetrievedChunk(chunk_id=str(i), doc_id="d", filename="tailieu.pdf", page_number=i, chunk_index=0,
                       content=content, score=0.9, source="keyword")
        for i, content in enumerate([
            "Nhóm A | 12\nNhóm B | 18\nNhóm C | 24",
            "Giới thiệu ........ 5\nKiến trúc hệ thống ........ 7\nKết luận ........ 12",
        ], 1)
    ]
    service = GraphService(settings=test_settings, chat_provider=MockStructuredChatProvider(),
                           embedder=MockEmbeddingProvider(), vector_retriever=MockVectorRetriever(hits),
                           keyword_retriever=MockKeywordRetriever(hits), fusion_strategy=ReciprocalRankFusion(),
                           reranker=MockReranker())
    result = await service.run(question="Nhóm B có bao nhiêu thành viên?")
    assert result["context_pages"] == [("tailieu.pdf", 1)]


@pytest.mark.parametrize(("question", "route", "mode", "expected"), [
    ("Xin chào", "direct", "search", ["Đang soạn câu trả lời"]),
    ("Tóm tắt tài liệu", "pdf", "overview", ["Đang tổng hợp nội dung", "Đang soạn và kiểm tra nguồn"]),
])
async def test_progress_tracks_only_executed_nodes(test_settings, question, route, mode, expected):
    class Corpus:
        async def list_filtered_bm25_chunks(self, **kwargs):
            return [PersistedBM25Chunk(chunk_id="c", doc_id="d", filename="a.pdf", page_number=1,
                                       chunk_index=0, content="Tài liệu", term_freqs={}, doc_len=1)]

    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route=route, retrieval_mode=mode, answer_language="vi")
    graph = GraphService(settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
                         vector_retriever=MockVectorRetriever([]), keyword_retriever=MockKeywordRetriever([]),
                         fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(), corpus_reader=Corpus())
    stages = []
    streamed = await graph.run(question=question, progress=stages.append)
    normal = await graph.run(question=question)
    assert stages == ["Đang phân tích câu hỏi", *expected]
    assert {k: v for k, v in streamed.items() if k != "request_id"} == {
        k: v for k, v in normal.items() if k != "request_id"}


async def test_a_sub_question_also_sent_as_english_query_keeps_its_results(test_settings):
    """R2: when the router puts one query in both sub_questions and english_query, its only hits were dropped."""
    english = "Which UDP port does HELLO use?"
    vietnamese = RetrievedChunk(chunk_id="vi", doc_id="d", filename="tailieu.pdf", page_number=1, chunk_index=0,
                                content="Hệ thống gồm nhiều máy trong cùng mạng nội bộ.", score=0.9, source="keyword")
    target = RetrievedChunk(chunk_id="port", doc_id="d", filename="tailieu.pdf", page_number=4, chunk_index=0,
                            content="HELLO packets go to UDP port 9999.", score=0.9, source="keyword")

    class ByQuery(MockKeywordRetriever):
        async def search(self, *, query_text, filters, top_k):
            return [target] if query_text == english else [vietnamese]

    chat = MockStructuredChatProvider()
    chat.route_response = RouteDecision(route="pdf", answer_language="vi", sub_questions=[english], english_query=english)
    service = GraphService(settings=test_settings, chat_provider=chat, embedder=MockEmbeddingProvider(),
                           vector_retriever=MockVectorRetriever([]), keyword_retriever=ByQuery(),
                           fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker())
    result = await service.run(question="Hệ thống dùng cổng nào cho gói HELLO?")
    assert ("tailieu.pdf", 4) in result["candidate_pages"]

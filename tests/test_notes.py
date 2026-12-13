"""A note's question is scoped to the files it names, at the graph level used by the account routes."""

from pathlib import Path
from xml.etree import ElementTree

import pytest

from api.account_routes import note_tag
from config.errors import ValidationError
from graph.service import GraphService
from graph.state import ClaimItem, GroundedAnswerPayload, RewriteResult
from graph.study import CardDraft, CardsPayload, ConceptDraft, ConceptsPayload
from ingest.service import IngestService
from retrieval.fusion import ReciprocalRankFusion
from retrieval.models import PersistedBM25Chunk, RetrievedChunk, SearchFilters
from tests.conftest import InMemoryDocumentRepository, MockEmbeddingProvider, MockReranker, MockStructuredChatProvider

PDF = Path(__file__).with_name("fixtures") / "vietnamese.pdf"


class ScopedSearch:
    """Search and chunk listing over an in-memory index, honoring the note tag and chosen files."""

    def __init__(self, index):
        self.index = index
        self.listed = set()

    def _chunks(self, filters):
        assert filters.tags and len(filters.tags) == 1
        return [
            (doc_id, chunk)
            for doc_id, document in self.index.documents.items()
            if filters.tags[0] in document.tags and filters.doc_id in (None, doc_id)
            and doc_id in (filters.doc_ids or [doc_id])
            for chunk in self.index.chunks[doc_id]
        ]

    async def search(self, *, filters, top_k, **_query):
        return [
            RetrievedChunk(
                chunk_id=chunk.chunk_id, doc_id=doc_id, filename=chunk.filename,
                page_number=chunk.page_number, chunk_index=chunk.chunk_index,
                content=chunk.content, score=0.9, source="vector",
            )
            for doc_id, chunk in self._chunks(filters)
        ][:top_k]

    async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
        self.listed.update(doc_id for doc_id, _ in self._chunks(filters))
        return [PersistedBM25Chunk.model_validate(chunk.model_dump())
                for _, chunk in self._chunks(filters)][offset:offset + limit]


class NotebookChat(MockStructuredChatProvider):
    """Answers with one claim per supplied chunk, so the sources show which files were searched."""

    def __init__(self):
        super().__init__()
        self.rewrites = []

    async def complete_structured(self, *, system_prompt, user_prompt, schema):
        if schema is RewriteResult:
            self.rewrites.append(user_prompt)
        if schema is ConceptsPayload:
            return ConceptsPayload(concepts=[ConceptDraft(name="Ý chính", definition="Một ý.", chunk_id="C1")])
        if schema is CardsPayload:
            return CardsPayload(items=[CardDraft(front="Hỏi", back="Đáp", chunk_id="C1")])
        if schema is GroundedAnswerPayload:
            prompt = ElementTree.fromstring(f"<request>{user_prompt}</request>")
            return GroundedAnswerPayload(claims=[
                ClaimItem(text=f"Ý từ đoạn D{index}.", chunk_ids=[chunk.attrib["id"]])
                for index, chunk in enumerate(prompt.findall("./untrusted_pdf_context/chunk"), 1)
            ])
        return await super().complete_structured(system_prompt=system_prompt, user_prompt=user_prompt, schema=schema)


async def test_note_question_scopes_named_document_for_search_and_overview(test_settings):
    settings = test_settings.model_copy(update={"rerank_top_n": 12})
    index = InMemoryDocumentRepository()
    embedder = MockEmbeddingProvider()
    ingest = IngestService(settings=settings, repository=index, embedder=embedder)
    chat = NotebookChat()
    search = ScopedSearch(index)
    graph = GraphService(settings=settings, chat_provider=chat, embedder=embedder, vector_retriever=search,
                         keyword_retriever=search, fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(),
                         corpus_reader=search)
    tag = note_tag("note")
    filenames = ["Đạo hàm.pdf", "Đạo hàm nâng cao.pdf", "Tích phân.pdf"]
    pdf = PDF.read_bytes()
    documents = [
        (await ingest.ingest_document(content=pdf + f"\n% {number}".encode(), filename=filename, tags=[tag],
                                      note_id="note")).document
        for number, filename in enumerate(filenames)
    ]
    doc_ids = {document.filename: document.doc_id for document in documents}

    async def sources(question, history=None, **scope):
        result = await graph.run(question=question, history=history, documents=documents,
                                 filters=SearchFilters(tags=[tag], **scope))
        return {source.filename for source in result["sources"]}

    assert await sources("Nội dung trong tệp Đạo hàm.pdf là gì?") == {filenames[0]}
    assert await sources("Nội dung các tài liệu là gì?") == set(filenames)
    # R5: two named files leave the third ticked file out, in search and in overview.
    assert await sources("So sánh Đạo hàm.pdf và Tích phân.pdf") == {filenames[0], filenames[2]}

    chat.route_response.retrieval_mode = "overview"
    assert await sources("Tom tat file DAO_HAM_NANG_CAO") == {filenames[1]}
    # R11: the same idea in two files stays in each file's summary.
    assert await sources("Tóm tắt các tài liệu") == set(filenames)
    search.listed.clear()
    await sources("Tóm tắt Đạo hàm.pdf và Tích phân.pdf")
    assert search.listed == {doc_ids[filenames[0]], doc_ids[filenames[2]]}
    overview = await graph.run(question="Tom tat file DAO_HAM_NANG_CAO", documents=documents,
                               filters=SearchFilters(tags=[tag]))
    assert overview["retrieval_mode"] == "overview"
    chat.rewrite_response = RewriteResult(standalone_question="Ví dụ trong Đạo hàm nâng cao.pdf là gì?",
                                          is_rewritten=True)
    history = [{"role": "user", "content": "Tóm tắt Đạo hàm nâng cao.pdf"}]
    assert await sources("Tệp đó có ví dụ nào?", history=history) == {filenames[1]}
    # A file chosen in the library wins over a name in the question.
    assert await sources("Tóm tắt Đạo hàm.pdf", doc_id=doc_ids[filenames[2]]) == {filenames[2]}
    with pytest.raises(ValidationError):
        await sources("Tóm tắt Tài liệu khác.pdf")


def test_an_ambiguous_name_is_an_error_only_when_the_student_wrote_it():
    """B5: two files share a name; the model's rewritten question naming it must not fail the request."""
    from graph.document_scope import resolve_document
    from ingest.models import DocumentMetadata

    twins = [DocumentMetadata(doc_id=doc_id, filename="Bài tập.pdf", page_count=1, chunk_count=1) for doc_id in ("a", "b")]
    with pytest.raises(ValidationError):
        resolve_document("Tóm tắt Bài tập.pdf", twins)
    assert resolve_document("Tóm tắt Bài tập.pdf", twins, strict=False) == set()
    other = DocumentMetadata(doc_id="c", filename="Bài.pdf", page_count=1, chunk_count=1)
    assert resolve_document("Tóm tắt Bài tập.pdf", [*twins, other], strict=False) == set()

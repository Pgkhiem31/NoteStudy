"""Notebook API and background uploads with an in-memory index and durable SQLite."""

import asyncio
from pathlib import Path
from xml.etree import ElementTree

import httpx

from api.app import create_app
from api.note_service import NoteService, note_tag
from api.note_store import LEGACY_NOTE_ID
from graph.service import GraphService
from graph.state import ClaimItem, GroundedAnswerPayload, RewriteResult
from ingest.service import IngestService
from retrieval.fusion import ReciprocalRankFusion
from retrieval.models import PersistedBM25Chunk, RetrievedChunk
from tests.conftest import InMemoryDocumentRepository, MockEmbeddingProvider, MockReranker, MockStructuredChatProvider

PDF = Path(__file__).with_name("fixtures") / "vietnamese.pdf"


class NotebookIndex(InMemoryDocumentRepository):
    async def adopt_legacy_documents(self, tag, prefix):
        imported = []
        for doc_id, document in self.documents.items():
            if any(value.startswith(prefix) and value != tag for value in document.tags):
                continue
            document = document.model_copy(update={"tags": list(dict.fromkeys([*document.tags, tag]))})
            self.documents[doc_id] = document
            imported.append((document, "gemini-embedding-001"))
        return imported

    async def delete_note_document(self, tag, doc_id):
        if tag in self.documents[doc_id].tags:
            del self.documents[doc_id]
            del self.chunks[doc_id]

    async def delete_note_documents(self, tag):
        for doc_id in [key for key, doc in self.documents.items() if tag in doc.tags]:
            del self.documents[doc_id]
            del self.chunks[doc_id]


class ScopedSearch:
    def __init__(self, index):
        self.index = index

    async def search(self, *, filters, top_k, **_query):
        assert filters.tags and len(filters.tags) == 1
        return [
            RetrievedChunk(
                chunk_id=chunk.chunk_id, doc_id=doc_id, filename=chunk.filename,
                page_number=chunk.page_number, chunk_index=chunk.chunk_index,
                content=chunk.content, score=0.9, source="vector",
            )
            for doc_id, document in self.index.documents.items()
            if filters.tags[0] in document.tags and filters.doc_id in (None, doc_id)
            and doc_id in (filters.doc_ids or [doc_id])
            for chunk in self.index.chunks[doc_id]
        ][:top_k]

    async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
        assert filters.tags and len(filters.tags) == 1
        return [
            PersistedBM25Chunk.model_validate(chunk.model_dump())
            for doc_id, document in self.index.documents.items()
            if filters.tags[0] in document.tags and filters.doc_id in (None, doc_id)
            and doc_id in (filters.doc_ids or [doc_id])
            for chunk in self.index.chunks[doc_id]
        ][offset:offset + limit]


class NotebookChat(MockStructuredChatProvider):
    def __init__(self):
        super().__init__()
        self.rewrites = []

    async def complete_structured(self, *, system_prompt, user_prompt, schema):
        if schema is RewriteResult:
            self.rewrites.append(user_prompt)
        if schema is GroundedAnswerPayload:
            prompt = ElementTree.fromstring(f"<request>{user_prompt}</request>")
            return GroundedAnswerPayload(claims=[
                ClaimItem(text=f"Ý từ đoạn {index}.", chunk_ids=[chunk.attrib["id"]])
                for index, chunk in enumerate(prompt.findall("./untrusted_pdf_context/chunk"), 1)
            ])
        return await super().complete_structured(system_prompt=system_prompt, user_prompt=user_prompt, schema=schema)


async def test_notebook_question_scopes_named_document_for_search_and_overview(test_settings, tmp_path):
    settings = test_settings.model_copy(update={"notes_db_path": tmp_path / "scope.sqlite3", "rerank_top_n": 12})
    index = NotebookIndex()
    embedder = MockEmbeddingProvider()
    ingest = IngestService(settings=settings, repository=index, embedder=embedder)
    notes = NoteService(settings, index, ingest)
    chat = NotebookChat()
    search = ScopedSearch(index)
    graph = GraphService(settings=settings, chat_provider=chat, embedder=embedder, vector_retriever=search,
                         keyword_retriever=search, fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(),
                         corpus_reader=search)
    app = create_app(settings=settings, graph_service=graph, ingest_service=ingest, repository=index, notes=notes)
    filenames = ["Đạo hàm.pdf", "Đạo hàm nâng cao.pdf", "Tích phân.pdf"]
    pdf = PDF.read_bytes()

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        note = (await client.post("/notes", json={"name": "Toán"})).raise_for_status().json()
        endpoint = f"/notes/{note['id']}"
        for index_number, filename in enumerate(filenames):
            content = pdf + f"\n% {index_number}".encode()
            upload = await client.post(endpoint + "/uploads", files={"file": (filename, content)})
            upload.raise_for_status()
        uploads = (await client.get(endpoint + "/uploads")).raise_for_status().json()
        async with notes.locks[note["id"]]:  # an indexing job holds this lock; asking must not wait for it
            asked = await asyncio.wait_for(client.post(endpoint + "/ask", json={"question": "Nội dung là gì?"}), 5)
            assert asked.status_code == 200
        doc_ids = {item["filename"]: item["document"]["doc_id"] for item in uploads}

        async def sources(question, **scope):
            response = await client.post(endpoint + "/ask", json={"question": question, **scope})
            answer = response.raise_for_status().json()["answer"]
            return {source["filename"] for source in answer["sources"]}

        assert await sources("Nội dung trong tệp Đạo hàm.pdf là gì?") == {filenames[0]}
        assert await sources("Nội dung các tài liệu là gì?") == set(filenames)

        chat.route_response.retrieval_mode = "overview"
        assert await sources("Tom tat file DAO_HAM_NANG_CAO") == {filenames[1]}
        overview = await client.post(endpoint + "/ask", json={"question": "Tom tat file DAO_HAM_NANG_CAO"})
        assert overview.json()["answer"]["retrieval_mode"] == "overview"
        chat.rewrite_response = RewriteResult(standalone_question="Ví dụ trong Đạo hàm nâng cao.pdf là gì?",
                                              is_rewritten=True)
        assert await sources("Tệp đó có ví dụ nào?") == {filenames[1]}
        assert await sources("Tóm tắt Đạo hàm.pdf", doc_id=doc_ids[filenames[2]]) == {filenames[2]}
        missing = await client.post(endpoint + "/ask", json={"question": "Tóm tắt Tài liệu khác.pdf"})
        assert missing.status_code == 400


async def test_notebook_lifecycle_with_multiple_pdfs_and_persistent_history(test_settings, tmp_path):
    settings = test_settings.model_copy(update={"notes_db_path": tmp_path / "notes.sqlite3"})
    index = NotebookIndex()
    embedder = MockEmbeddingProvider()
    ingest = IngestService(settings=settings, repository=index, embedder=embedder)
    pdf = PDF.read_bytes()
    legacy = await ingest.ingest_pdf(pdf_bytes=pdf, filename="Tài liệu cũ.pdf")
    chat = NotebookChat()
    retriever = ScopedSearch(index)
    graph = GraphService(
        settings=settings, chat_provider=chat, embedder=embedder, vector_retriever=retriever,
        keyword_retriever=retriever, fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(),
    )

    def make_app():
        service = NoteService(settings, index, ingest)
        app = create_app(settings=settings, graph_service=graph, ingest_service=ingest, repository=index, notes=service)
        return service, app

    notes, app = make_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        # A one-time import adopts existing indexes without regenerating them.
        catalog = (await client.get("/notes")).json()
        assert catalog[0]["id"] == LEGACY_NOTE_ID and catalog[0]["file_count"] == 1
        assert (await client.get("/documents")).json()["total"] == 1
        first = (await client.post("/notes", json={"name": "  Giải tích  "})).json()
        second = (await client.post("/notes", json={"name": "Kinh tế"})).json()
        alpha, beta = "/notes/" + first["id"], "/notes/" + second["id"]
        assert first["name"] == "Giải tích"
        assert (await client.patch(alpha, headers={"Origin": "http://external"}, json={"name": "Sai"})).status_code == 403
        assert (await client.patch(alpha, json={"name": "Giải tích 1"})).json()["name"] == "Giải tích 1"

        for url, filename, content in [
            (alpha, "Giới hạn.pdf", pdf),
            (alpha, "Đạo hàm.pdf", pdf + b"\n% separate copy"),
            (beta, "Riêng.pdf", pdf),
        ]:
            response = await client.post(url + "/uploads", files={"file": (filename, content, "application/pdf")})
            assert response.status_code == 202, response.text
            assert response.json()["status"] == "queued"
        alpha_files = (await client.get(alpha + "/uploads")).json()
        beta_files = (await client.get(beta + "/uploads")).json()
        assert {item["filename"] for item in alpha_files} == {"Giới hạn.pdf", "Đạo hàm.pdf"}
        assert all(item["status"] == "ready" for item in alpha_files)
        beta_document = beta_files[0]["document"]
        assert beta_document["doc_id"] != legacy.document.doc_id
        assert beta_document["doc_id"] not in {item["document"]["doc_id"] for item in alpha_files}

        denied = await client.post(alpha + "/ask", json={"question": "Hỏi tệp khác", "doc_id": beta_document["doc_id"]})
        assert denied.status_code == 400
        response = await client.post(alpha + "/ask", json={"question": "Các ý chung là gì?"})
        assert response.status_code == 200, response.text
        exchange = response.json()
        assert {source["filename"] for source in exchange["answer"]["sources"]} == {"Giới hạn.pdf", "Đạo hàm.pdf"}
        assert exchange["asked_at"] <= exchange["answered_at"]
        assert (await client.get(beta)).json()["history"] == []

        failure = await client.post(beta + "/uploads", files={"file": ("Hỏng.pdf", b"not a pdf", "application/pdf")})
        job = failure.json()
        beta_jobs = (await client.get(beta + "/uploads")).json()
        assert next(item for item in beta_jobs if item["id"] == job["id"])["status"] == "error"

        # A job acknowledged before a restart can be resumed from its saved bytes.
        queued = await notes.enqueue(second["id"], "Tiếp tục.pdf", pdf + b"\n% restart")
        assert queued.status == "queued"

    restarted, app = make_app()
    await restarted.recover_pending()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        detail = (await client.get(alpha)).json()
        assert detail["note"]["name"] == "Giải tích 1"
        assert detail["history"] == [exchange]
        assert (await client.post(alpha + "/ask", json={"question": "Còn gì nữa?"})).status_code == 200
        assert "Các ý chung là gì?" in chat.rewrites[-1]
        assert (await client.delete(alpha + "/history")).status_code == 204
        assert (await client.get(alpha)).json()["history"] == []
        assert len((await client.get(alpha + "/uploads")).json()) == 2

        # Ticked documents scope a question; a removed document leaves the note and its index.
        kept, removed = (await client.get(alpha + "/uploads")).json()
        scoped = await client.post(alpha + "/ask", json={"question": "Các ý chung là gì?",
                                                         "doc_ids": [kept["document"]["doc_id"]]})
        assert {source["filename"] for source in scoped.json()["answer"]["sources"]} == {kept["filename"]}
        outside = await client.post(alpha + "/ask", json={"question": "Hỏi", "doc_ids": [beta_document["doc_id"]]})
        assert outside.status_code == 400
        assert (await client.delete(f"{alpha}/uploads/{removed['id']}")).status_code == 204
        assert (await client.delete(f"{alpha}/uploads/{removed['id']}")).status_code == 404
        assert [item["id"] for item in (await client.get(alpha + "/uploads")).json()] == [kept["id"]]
        assert removed["document"]["doc_id"] not in index.documents
        assert restarted.store.get_upload(second["id"], queued.id).status == "ready"

        assert (await client.delete(alpha)).status_code == 204
        assert (await client.get(alpha)).status_code == 404
        assert restarted.store.list_uploads(first["id"], restarted.model) == []
        assert all(note_tag(first["id"]) not in document.tags for document in index.documents.values())
        assert beta_document["doc_id"] in index.documents
        assert legacy.document.doc_id in index.documents

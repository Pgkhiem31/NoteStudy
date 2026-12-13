"""Verify the account API authenticates before accessing user data."""

import asyncio
import json
from uuid import UUID

import httpx
import pytest

from api.account_routes import build_account_router
from api.app import create_app
from graph.service import GraphService
from retrieval.fusion import ReciprocalRankFusion
from retrieval.supabase_store import SupabaseBM25Retriever, SupabaseVectorRetriever
from tests.conftest import MockEmbeddingProvider, MockReranker
from tests.test_notes import NotebookChat, PDF

OWNER = "00000000-0000-4000-8000-000000000001"
OTHER = "00000000-0000-4000-8000-000000000002"
NOTE = "10000000-0000-4000-8000-000000000001"


async def test_private_note_routes_use_verified_supabase_session(test_settings):
    settings = test_settings.model_copy(update={
        "supabase_url": "https://supabase.test", "supabase_publishable_key": "sb_publishable_test",
        "supabase_secret_key": "sb_secret_server_only",
    })
    calls = []
    note = {
        "id": NOTE, "user_id": OWNER, "name": "Riêng",
        "created_at": "2026-12-05T01:00:00Z", "updated_at": "2026-12-05T01:03:00Z", "deleting": False,
    }

    def supabase(request: httpx.Request):
        path = request.url.path
        token = request.headers["Authorization"].removeprefix("Bearer ")
        calls.append((request.method, path, token))
        assert request.headers["apikey"] == settings.supabase_publishable_key
        if path == "/auth/v1/user":
            user = {"owner": OWNER, "other": OTHER}.get(token)
            return httpx.Response(200, json={"id": user}) if user else httpx.Response(401, json={})
        if path == "/rest/v1/ns_notes":
            if request.method == "POST":
                assert json.loads(request.content) == {"name": "Note mới"}
                return httpx.Response(201, json=[{**note, "name": "Note mới"}])
            if request.method == "PATCH":
                return httpx.Response(200, json=[{**note, "deleting": True}])
            if request.method == "DELETE":
                assert request.url.params["deleting"] == "eq.true"
                return httpx.Response(200, json=[note])
            return httpx.Response(200, json=[note] if token == "owner" else [])
        if path == "/storage/v1/object/list/notestudy-documents":
            assert json.loads(request.content)["prefix"] == f"{OWNER}/{NOTE}"
            removed = ("DELETE", "/storage/v1/object/notestudy-documents", "owner") in calls
            return httpx.Response(200, json=[] if removed else [{"name": "one.pdf"}])
        if path == "/storage/v1/object/notestudy-documents":
            assert json.loads(request.content) == {"prefixes": [f"{OWNER}/{NOTE}/one.pdf"]}
            return httpx.Response(200, json=[{"name": "one.pdf"}])
        assert path in {"/rest/v1/ns_exchanges", "/rest/v1/ns_files"}
        return httpx.Response(200, json=[])

    async with httpx.AsyncClient(transport=httpx.MockTransport(supabase)) as service:
        router = build_account_router(settings, MockEmbeddingProvider(), lambda *_: None, client=service)
        app = create_app(settings=settings, account_router=router)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get("/auth/config")).json() == {
                "url": "https://supabase.test", "key": "sb_publishable_test",
            }
            assert (await client.get("/notes")).status_code == 401
            assert calls == []
            assert (await client.get("/notes", headers={"Authorization": "Bearer invalid"})).status_code == 401
            assert calls == [("GET", "/auth/v1/user", "invalid")]

            owner = {"Authorization": "Bearer owner"}
            other = {"Authorization": "Bearer other"}
            assert (await client.get("/notes", headers=other)).json() == []
            assert (await client.get(f"/notes/{NOTE}", headers=other)).status_code == 404
            assert (await client.delete(f"/notes/{NOTE}", headers=other)).status_code == 404
            private_notes = (await client.get("/notes", headers=owner)).json()
            assert UUID(private_notes[0]["id"]) == UUID(NOTE)
            assert private_notes[0]["updated_at"] == note["updated_at"]
            created = await client.post("/notes", json={"name": "Note mới", "user_id": OTHER}, headers=owner)
            assert created.status_code == 201
            sent = len(calls)
            cross_site = await client.patch(f"/notes/{NOTE}", json={"name": "Sai"},
                                            headers={**owner, "Origin": "http://external"})
            assert cross_site.status_code == 403 and len(calls) == sent  # refused before Supabase is called
            assert (await client.patch(f"/notes/{NOTE}", json={"name": "Đổi tên"}, headers=owner)).status_code == 200
            assert (await client.delete(f"/notes/{NOTE}/history", headers=owner)).status_code == 204
            assert ("DELETE", "/rest/v1/ns_exchanges", "owner") in calls
            assert (await client.delete(f"/notes/{NOTE}", headers=owner)).status_code == 204
            assert calls.index(("DELETE", "/storage/v1/object/notestudy-documents", "owner")) < calls.index(
                ("DELETE", "/rest/v1/ns_notes", "owner"))


@pytest.mark.parametrize("filename", ["Bài học.pdf", "Bài học.docx"])
async def test_private_upload_indexes_and_answers_with_scoped_user_token(test_settings, monkeypatch, filename):
    from tests.test_office_ingest import _bytes, _word

    monkeypatch.setattr("api.account_routes._HEARTBEAT_SECONDS", 0.01)
    heartbeats = []
    settings = test_settings.model_copy(update={
        "supabase_url": "https://supabase.test", "supabase_publishable_key": "sb_publishable_test",
    })
    stamp = "2026-12-05T01:00:00Z"
    files = []
    objects = {}
    chunks = []
    staged = []
    saved = []
    study_deletes = []
    saving_fails = False
    study_save_status = 404
    prune_fails = False
    word = filename.endswith(".docx")
    content = _bytes(_word()) if word else PDF.read_bytes()
    embedder = MockEmbeddingProvider()
    embed_texts = embedder.embed_texts

    async def slow_embed(texts):
        await asyncio.sleep(0.05)  # long enough for a few heartbeats
        return await embed_texts(texts)

    embedder.embed_texts = slow_embed

    def supabase(request: httpx.Request):
        assert request.headers["Authorization"] == "Bearer owner"
        path, method = request.url.path, request.method
        if path == "/auth/v1/user":
            return httpx.Response(200, json={"id": OWNER})
        if path == "/rest/v1/ns_notes":
            return httpx.Response(200, json=[
                {"id": NOTE, "user_id": OWNER, "name": "Toán", "created_at": stamp, "updated_at": stamp, "deleting": False}
            ])
        if path.startswith("/storage/"):
            key = path.split("/notestudy-documents/", 1)[1]
            assert key.startswith(f"{OWNER}/{NOTE}/")
            if method == "POST":
                objects[key] = request.content
                return httpx.Response(200, json={"Key": key})
            assert "/object/authenticated/" in path
            return httpx.Response(200, content=objects[key])
        if path == "/rest/v1/ns_files":
            assert method == "POST" or request.url.params["note_id"] == f"eq.{NOTE}"
            data = json.loads(request.content) if request.content else {}
            if method == "POST":
                files.append({**data, "id": "20000000-0000-4000-8000-000000000001", "status": "queued",
                              "created_at": stamp, "error": None, "document": None})
                return httpx.Response(201, json=files)
            matches = files if request.url.params.get("status", "eq.queued") == "eq.queued" else [
                row for row in files if "eq." + row["status"] == request.url.params["status"]
            ]
            if method == "PATCH":
                prior = request.url.params.get("document->>chunking_version")
                if prior:
                    matches = [row for row in matches if prior == "eq." + row["document"]["chunking_version"]]
                if set(data) == {"attempt"} and request.url.params.get("attempt") == f"eq.{data['attempt']}":
                    heartbeats.append(data["attempt"])
                for row in matches:
                    row.update(data)
            return httpx.Response(200, json=matches)
        if path == "/rest/v1/ns_study":
            params = request.url.params
            if method == "POST":
                if saving_fails:
                    return httpx.Response(study_save_status, json={"message": "relation does not exist"})
                data = json.loads(request.content)
                assert data["note_id"] == NOTE and data["kind"] == data["result"]["kind"]
                saved.append({**data, "id": len(saved) + 1, "created_at": stamp})
                return httpx.Response(201, json=[saved[-1]])
            assert "id" in params or params["note_id"] == f"eq.{NOTE}"
            if method == "DELETE":
                if prune_fails:
                    return httpx.Response(401, json={"message": "JWT expired"})
                study_deletes.append(dict(params))
                return httpx.Response(204)
            if "offset" in params:  # the rows past the newest ones kept
                return httpx.Response(200, json=[{"id": 1}, {"id": 2}] if len(saved) > 30 else [])
            return httpx.Response(200, json=list(reversed(saved)))
        if path == "/rest/v1/ns_exchanges":
            if method == "POST":
                if saving_fails:
                    return httpx.Response(503, json={"message": "database unavailable"})
                data = json.loads(request.content)
                assert data["note_id"] == NOTE
                return httpx.Response(201, json=[{**data, "id": 1, "answered_at": stamp}])
            return httpx.Response(200, json=[])
        data = json.loads(request.content)
        assert data["p_note_id"] == NOTE
        if path.endswith("/ns_stage_chunks"):
            assert data["p_attempt"] == files[0]["attempt"] and files[0]["status"] == "indexing"
            assert all("tokens" not in chunk for chunk in data["p_chunks"])  # never stored, so never sent
            if data["p_first"]:
                staged.clear()
            staged.extend(data["p_chunks"])
            return httpx.Response(200, json=len(data["p_chunks"]))
        if path.endswith("/ns_finish_index"):
            assert data["p_attempt"] == files[0]["attempt"] and "p_chunks" not in data
            doc = {field: data["p_" + field] for field in ("doc_id", "filename", "title", "tags",
                                                          "page_count", "blank_pages", "chunking_version")}
            doc.update(chunk_count=len(staged), uploaded_at=stamp)
            files[0].update(document=doc, status="ready")
            chunks.extend({**chunk, "doc_id": doc["doc_id"], "filename": doc["filename"], "similarity": 0.9}
                          for chunk in staged)
            return httpx.Response(200, json=[doc])
        assert path.endswith(("/ns_search_vector", "/ns_list_chunks"))
        assert data["filter_doc_id"] == files[0]["doc_id"]
        assert data["filter_tags"] == ["notestudy-note:" + NOTE]
        return httpx.Response(200, json=chunks)

    def graph_for(_provider, index):
        return GraphService(
            settings=settings, chat_provider=NotebookChat(), embedder=embedder,
            vector_retriever=SupabaseVectorRetriever(index), keyword_retriever=SupabaseBM25Retriever(index),
            fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(), corpus_reader=index,
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(supabase)) as service:
        router = build_account_router(settings, embedder, graph_for, client=service)
        app = create_app(settings=settings, account_router=router)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers={"Authorization": "Bearer owner"}) as client:
            upload = await client.post(f"/notes/{NOTE}/uploads", files={"file": (filename, content)})
            assert upload.status_code == 202 and upload.json()["status"] == "queued"
            assert files[0]["status"] == "ready"
            assert heartbeats and set(heartbeats) == {files[0]["attempt"]}
            answer = await client.post(f"/notes/{NOTE}/ask", json={"question": f"Nội dung {filename} là gì?"})
            assert answer.status_code == 200
            assert {source["filename"] for source in answer.json()["answer"]["sources"]} == {filename}
            streamed = await client.post(f"/notes/{NOTE}/ask?stream=true", json={"question": f"Nội dung {filename} là gì?"})
            events = [json.loads(line) for line in streamed.text.splitlines() if line]
            assert [e["text"] for e in events if e["type"] == "stage"] == [
                "Đang phân tích câu hỏi", "Đang tìm kiếm trong tài liệu", "Đang xếp hạng đoạn trích",
                "Đang soạn và kiểm tra nguồn", "Đang lưu câu trả lời"]
            assert events[-1]["type"] == "done"
            final = events[-1]["exchange"]["answer"]
            assert final["sources"] == answer.json()["answer"]["sources"]
            assert [e["text"] for e in events if e["type"] == "part"] == [
                c["text"] + " " + c["inline_tag"] for c in final["claims"]]
            assert final["claims"] and final["sources"][0]["passages"]
            assert (await client.post(f"/notes/{NOTE}/ask?stream=true",
                                      json={"question": "Hỏi", "doc_ids": ["f" * 64]})).status_code == 400
            outside = await client.post(f"/notes/{NOTE}/ask", json={"question": "Hỏi", "doc_ids": ["f" * 64]})
            assert outside.status_code == 400  # a file of another note
            cards = await client.post(f"/notes/{NOTE}/study", json={"kind": "flashcards", "count": 3})
            assert cards.status_code == 200
            assert cards.json()["id"] == 1
            page = 1 if word else 2
            assert cards.json()["result"]["cards"] == [{"front": "Hỏi", "back": "Đáp",
                                                        "source": {"filename": filename, "page_number": page, "page_end": page}}]
            kept = await client.get(f"/notes/{NOTE}/study")  # saved: it is still there after a reload
            assert [(entry["id"], entry["result"]["kind"]) for entry in kept.json()] == [(1, "flashcards")]
            assert (await client.delete(f"/notes/{NOTE}/study/1")).status_code == 204
            assert study_deletes == [{"id": "eq.1", "note_id": f"eq.{NOTE}"}]
            saving_fails = True  # e.g. sql/005 not run yet: the made cards are still returned, as unsaved
            kept_answer = await client.post(f"/notes/{NOTE}/ask", json={"question": f"Nội dung {filename} là gì?"})
            assert kept_answer.status_code == 200 and kept_answer.json()["id"] == 0  # the answer survives a failed save
            assert kept_answer.json()["answer"]["answer"]
            unsaved = await client.post(f"/notes/{NOTE}/study", json={"kind": "flashcards"})
            assert unsaved.status_code == 200 and unsaved.json()["id"] == 0 and unsaved.json()["result"]["cards"]
            study_save_status = 401  # the session expired while the cards were made: still returned, as unsaved
            expired = await client.post(f"/notes/{NOTE}/study", json={"kind": "flashcards"})
            assert expired.status_code == 200 and expired.json()["id"] == 0
            saving_fails = False
            saved.clear()
            saved.extend({"id": number} for number in range(1, 32))  # the 31st save pushes the oldest two out
            await client.post(f"/notes/{NOTE}/study", json={"kind": "flashcards"})
            assert study_deletes[-1] == {"id": "in.(1,2)"}
            prune_fails = True  # saved, then the cleanup failed: still reported as saved
            pruned = await client.post(f"/notes/{NOTE}/study", json={"kind": "flashcards"})
            assert pruned.status_code == 200 and pruned.json()["id"] == len(saved)
            prune_fails = False
            assert (await client.post(f"/notes/{NOTE}/study", json={"kind": "flashcards", "doc_ids": ["f" * 64]})).status_code == 400
            assert (await client.post(f"/notes/{NOTE}/study", json={"kind": "poem"})).status_code == 400
            assert (await client.post(f"/notes/{NOTE}/study", json={"kind": "quiz", "count": 99})).status_code == 400
            version = files[0]["document"]["chunking_version"]  # PDF and Word both rebuild an older index
            files[0]["document"]["chunking_version"] = "adaptive-v1:800:120:0:0"
            upgraded = await client.post(f"/notes/{NOTE}/uploads", files={"file": (filename, content)})
            assert upgraded.json()["status"] == "queued" and files[0]["status"] == "ready"
            assert files[0]["document"]["chunking_version"] == version
            assert upgraded.json()["id"] == upload.json()["id"]
            duplicate = await client.post(f"/notes/{NOTE}/uploads", files={"file": (filename, content)})
            assert duplicate.json()["status"] == "ready" and len(files) == 1


async def test_supabase_network_failures_get_distinct_messages(test_settings):
    import pytest
    from api.account_store import AccountStore
    from config.errors import ExternalServiceError

    settings = test_settings.model_copy(update={"supabase_url": "https://example.supabase.co",
                                                "supabase_publishable_key": "sb_publishable_test"})
    for failure, status, words in [
        (httpx.WriteTimeout("slow"), 504, "quá chậm"),
        (httpx.ConnectError("down"), 503, "Không thể kết nối"),
        (httpx.RemoteProtocolError("dropped"), 503, "ngắt giữa chừng"),
    ]:
        def fail(request, failure=failure):
            raise failure
        async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as client:
            with pytest.raises(ExternalServiceError) as caught:
                await AccountStore(settings, client, "token").rows("ns_notes")
        assert caught.value.status_code == status and words in caught.value.user_message



async def test_file_upload_is_resent_after_a_dropped_connection(test_settings, monkeypatch):
    from api import account_store
    from config.errors import ExternalServiceError

    monkeypatch.setattr(account_store, "_UPLOAD_RETRY_DELAY_SECONDS", 0)
    settings = test_settings.model_copy(update={"supabase_url": "https://example.supabase.co",
                                                "supabase_publishable_key": "sb_publishable_test"})

    async def upload(*answers):
        """Answer each try in turn; return the write timeout of every try and the error raised, if any."""
        timeouts = []

        def respond(request):
            timeouts.append(request.extensions["timeout"]["write"])
            answer = answers[len(timeouts) - 1]
            if isinstance(answer, Exception):
                raise answer
            return httpx.Response(answer, json={})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond), timeout=25) as client:
            store = account_store.AccountStore(settings, client, "token")
            store.user_id = "user"
            try:
                await store.save_file("note", "doc", b"%PDF")
            except ExternalServiceError as error:
                return timeouts, error
        return timeouts, None

    timeouts, error = await upload(httpx.RemoteProtocolError("dropped"), httpx.WriteTimeout("slow"), 200)
    assert error is None and timeouts == [120.0] * 3
    timeouts, error = await upload(*[httpx.ConnectError("down")] * 3)
    assert len(timeouts) == 3 and error.status_code == 503
    timeouts, error = await upload(500)  # an error answer from Supabase is not resent
    assert len(timeouts) == 1 and error.status_code == 502


async def test_deleting_a_file_removes_its_row_then_its_stored_bytes(test_settings):
    settings = test_settings.model_copy(update={"supabase_url": "https://supabase.test",
                                                "supabase_publishable_key": "sb_publishable_test"})
    upload_id = "20000000-0000-4000-8000-000000000001"
    stamp = "2026-12-05T01:00:00Z"
    row = {"id": upload_id, "note_id": NOTE, "doc_id": "doc-a", "filename": "Bài 1.pdf", "status": "ready",
           "created_at": stamp, "error": None, "document": None}
    files, calls = [row], []

    def supabase(request: httpx.Request):
        path, method = request.url.path, request.method
        calls.append((method, path))
        if path == "/auth/v1/user":
            return httpx.Response(200, json={"id": OWNER})
        if path == "/rest/v1/ns_notes":
            return httpx.Response(200, json=[{"id": NOTE, "user_id": OWNER, "name": "Toán", "created_at": stamp,
                                              "updated_at": stamp, "deleting": False}])
        if path == "/rest/v1/ns_files":
            matches = [item for item in files if request.url.params.get("id") in (None, "eq." + item["id"])]
            if method == "DELETE":
                files[:] = [item for item in files if item not in matches]
            return httpx.Response(200, json=matches)
        assert (method, path) == ("DELETE", "/storage/v1/object/notestudy-documents")
        assert json.loads(request.content) == {"prefixes": [f"{OWNER}/{NOTE}/doc-a"]}
        return httpx.Response(200, json=[{"name": "doc-a"}])

    async with httpx.AsyncClient(transport=httpx.MockTransport(supabase)) as service:
        router = build_account_router(settings, MockEmbeddingProvider(), lambda *_: None, client=service)
        app = create_app(settings=settings, account_router=router)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                     headers={"Authorization": "Bearer owner"}) as client:
            assert (await client.delete(f"/notes/{NOTE}/uploads/{upload_id}")).status_code == 204
            assert files == []
            assert calls.index(("DELETE", "/rest/v1/ns_files")) < calls.index(
                ("DELETE", "/storage/v1/object/notestudy-documents"))
            assert (await client.delete(f"/notes/{NOTE}/uploads/{upload_id}")).status_code == 404

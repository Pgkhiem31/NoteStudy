"""System test: the real app (api.main) against the real Supabase, Gemini, Cohere and Ollama, as one user's session.

Skipped unless NOTESTUDY_SYSTEM=1. Needs SYSTEST_EMAIL and SYSTEST_PASSWORD (an existing email account of the app) in
.env or the environment, and Ollama running for the chosen provider (SYSTEST_PROVIDER, default ollama).
It creates one note named __systest__, and deletes it again, and any left over from a crashed run, at the end.
Run: NOTESTUDY_SYSTEM=1 python -X utf8 -m pytest tests/test_system.py -v -s
"""

import asyncio
import os
import uuid

import httpx
import pytest
from dotenv import dotenv_values

from tests.test_e2e import PDF_PATH

pytestmark = [pytest.mark.system,
              pytest.mark.skipif(os.environ.get("NOTESTUDY_SYSTEM") != "1", reason="set NOTESTUDY_SYSTEM=1 to run against live services")]

NOTE_NAME = "__systest__"
FILENAME = "Học bổng.pdf"
SETTINGS = {**dotenv_values(".env"), **os.environ}


@pytest.fixture
async def app_client():
    from api.main import app, settings  # builds the real clients, as the server does

    if not (SETTINGS.get("SYSTEST_EMAIL") and SETTINGS.get("SYSTEST_PASSWORD")):
        pytest.skip("no SYSTEST_EMAIL / SYSTEST_PASSWORD")
    async with httpx.AsyncClient(timeout=30) as supabase:
        login = await supabase.post(f"{settings.supabase_url}/auth/v1/token", params={"grant_type": "password"},
                                    headers={"apikey": settings.supabase_publishable_key},
                                    json={"email": SETTINGS["SYSTEST_EMAIL"], "password": SETTINGS["SYSTEST_PASSWORD"]})
    assert login.status_code == 200, f"login failed ({login.status_code}): check SYSTEST_EMAIL / SYSTEST_PASSWORD"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=300,
                                 headers={"Authorization": f"Bearer {login.json()['access_token']}"}) as client:
        yield client


async def drop_test_notes(client):
    for note in (await client.get("/notes")).json():
        if note["name"] == NOTE_NAME:
            await client.delete(f"/notes/{note['id']}")


async def refused_without_a_session_or_for_a_stranger_note(app_client):
    anonymous = httpx.AsyncClient(transport=app_client._transport, base_url="http://test")
    forged = httpx.AsyncClient(transport=app_client._transport, base_url="http://test", headers={"Authorization": "Bearer x.y.z"})
    async with anonymous, forged:
        assert (await anonymous.get("/notes")).status_code == 401
        assert (await forged.get("/notes")).status_code == 401
        assert (await forged.post("/notes", json={"name": NOTE_NAME})).status_code == 401
    unknown = str(uuid.uuid4())
    assert (await app_client.get(f"/notes/{unknown}")).status_code == 404
    assert (await app_client.post(f"/notes/{unknown}/ask", json={"question": "Hỏi"})).status_code == 404


async def test_a_note_goes_from_upload_to_cited_answers_to_deletion(app_client):
    # One test, one event loop: api.main keeps HTTP connections that belong to the loop they were first used in.
    await refused_without_a_session_or_for_a_stranger_note(app_client)
    provider = SETTINGS.get("SYSTEST_PROVIDER", "ollama")
    await drop_test_notes(app_client)
    note = (await app_client.post("/notes", json={"name": NOTE_NAME})).json()
    note_id = note["id"]
    try:
        upload = await app_client.post(f"/notes/{note_id}/uploads", files={"file": (FILENAME, PDF_PATH.read_bytes())})
        assert upload.status_code == 202
        for _ in range(60):  # indexing runs in the background: Gemini embeds, Supabase stores
            rows = (await app_client.get(f"/notes/{note_id}/uploads")).json()
            if rows[0]["status"] in ("ready", "error"):
                break
            await asyncio.sleep(2)
        assert rows[0]["status"] == "ready", rows[0]["error"]
        assert rows[0]["document"]["page_count"] == 2
        assert (await app_client.get("/notes")).json()[0]["file_count"] == 1

        first = await app_client.post(f"/notes/{note_id}/ask", json={
            "question": "Hạn nộp hồ sơ học bổng là khi nào?", "chat_provider": provider})
        assert first.status_code == 200, first.text
        answer = first.json()
        assert answer["id"] > 0, "the exchange was not saved"  # id 0 means the save failed
        assert not answer["answer"]["insufficient_context"] and "15" in answer["answer"]["answer"]
        assert [(s["filename"], s["page_number"]) for s in answer["answer"]["sources"]][:1] == [(FILENAME, 2)]

        second = await app_client.post(f"/notes/{note_id}/ask", json={
            "question": "Vậy là tháng mấy?", "chat_provider": provider})  # only makes sense after the first answer
        assert second.status_code == 200, second.text
        assert second.json()["id"] > answer["id"] and "9" in second.json()["answer"]["answer"]

        detail = (await app_client.get(f"/notes/{note_id}")).json()
        assert [row["question"] for row in detail["history"]] == [
            "Hạn nộp hồ sơ học bổng là khi nào?", "Vậy là tháng mấy?"]
    finally:
        assert (await app_client.delete(f"/notes/{note_id}")).status_code == 204
    assert (await app_client.get(f"/notes/{note_id}")).status_code == 404
    assert note_id not in {row["id"] for row in (await app_client.get("/notes")).json()}

"""Exercise Office extraction and indexing through the normal notebook upload route."""

from io import BytesIO

import httpx
import pytest
from docx import Document
from pptx import Presentation
from pptx.util import Inches

from api.app import create_app
from api.note_service import NoteService
from config.errors import ValidationError
from graph.service import GraphService
from ingest.document_extractor import extract_document
from ingest.service import IngestService
from retrieval.fusion import ReciprocalRankFusion
from tests.conftest import MockEmbeddingProvider, MockReranker
from tests.test_notes import NotebookChat, NotebookIndex, ScopedSearch


def _bytes(document):
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def _word():
    word = Document()
    word.add_heading("Thí nghiệm", level=1)
    word.add_paragraph("Mẫu được giữ ở nhiệt độ phòng.")
    table = word.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Mẫu A"
    table.cell(0, 1).text = "12 hạt"
    word.add_heading("Kết quả", level=1)
    word.add_paragraph("Mẫu A nảy mầm vào ngày thứ ba.")
    return word


def _slides():
    presentation = Presentation()
    for text in ("Mẫu B được tưới hằng ngày.", None, "Mẫu B có 8 hạt nảy mầm."):
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        if text:
            box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
            box.text_frame.text = text
    slide = presentation.slides[2]
    table = slide.shapes.add_table(1, 2, Inches(1), Inches(3), Inches(4), Inches(1)).table
    table.cell(0, 0).text = "Mẫu B"
    table.cell(0, 1).text = "8 hạt"
    slide.notes_slide.notes_text_frame.text = "Đo vào ngày thứ bảy."
    return presentation


def test_office_units_keep_tables_notes_and_original_slide_positions():
    word = extract_document(_bytes(_word()), "Bài tập.DOCX")
    assert word.page_count == 2
    assert "Mẫu A | 12 hạt" in word.pages[0].text
    assert word.pages[1].text.startswith("Kết quả")

    slides = extract_document(_bytes(_slides()), "Bài giảng.pptx")
    assert slides.page_count == 3 and slides.blank_pages == [2]
    assert [unit.page_number for unit in slides.pages] == [1, 3]
    assert "Mẫu B | 8 hạt" in slides.pages[1].text
    assert "Đo vào ngày thứ bảy." in slides.pages[1].text


def test_office_rejects_wrong_formats_and_oversized_expansion(monkeypatch):
    word = _bytes(_word())
    with pytest.raises(ValidationError):
        extract_document(word, "Không phải PowerPoint.pptx")
    with pytest.raises(ValidationError):
        extract_document(_bytes(Document()), "Rỗng.docx")
    monkeypatch.setattr("ingest.document_extractor._MAX_OFFICE_ARCHIVE_BYTES", 100)
    with pytest.raises(ValidationError) as failure:
        extract_document(word, "Tài liệu.docx")
    assert failure.value.status_code == 413


async def test_notebook_indexes_office_files_and_cites_their_locations(test_settings, tmp_path):
    settings = test_settings.model_copy(update={"notes_db_path": tmp_path / "office.sqlite3", "rerank_top_n": 5})
    index = NotebookIndex()
    embedder = MockEmbeddingProvider()
    ingest = IngestService(settings=settings, repository=index, embedder=embedder)
    notes = NoteService(settings, index, ingest)
    search = ScopedSearch(index)
    graph = GraphService(
        settings=settings, chat_provider=NotebookChat(), embedder=embedder, vector_retriever=search,
        keyword_retriever=search, fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(),
    )
    app = create_app(settings=settings, graph_service=graph, ingest_service=ingest, repository=index, notes=notes)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        note = (await client.post("/notes", json={"name": "Thí nghiệm"})).raise_for_status().json()
        endpoint = f"/notes/{note['id']}"
        word = _bytes(_word())
        for filename, content in [("Báo cáo.DOCX", word), ("Bài giảng.pptx", _bytes(_slides()))]:
            queued = await client.post(endpoint + "/uploads", files={"file": (filename, content)})
            assert queued.status_code == 202 and queued.json()["status"] == "queued"

        # An incorrect extension must not replace the successful job for the same bytes.
        bad = await client.post(endpoint + "/uploads", files={"file": ("Đổi sai đuôi.pptx", word)})
        assert bad.status_code == 202
        files = (await client.get(endpoint + "/uploads")).raise_for_status().json()
        assert {item["filename"]: item["status"] for item in files} == {
            "Báo cáo.DOCX": "ready", "Bài giảng.pptx": "ready", "Đổi sai đuôi.pptx": "error",
        }
        answer = (await client.post(endpoint + "/ask", json={"question": "Kết quả là gì?"})).raise_for_status().json()["answer"]
        assert "[Báo cáo.DOCX, mục 2]" in answer["answer"]
        assert "[Bài giảng.pptx, slide 3]" in answer["answer"]

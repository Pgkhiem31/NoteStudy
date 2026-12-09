"""Exercise Office extraction, indexing and section/slide citations."""

from io import BytesIO

import pytest
from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches

from api.account_routes import note_tag
from config.errors import ValidationError
from graph.service import GraphService
from ingest.document_extractor import extract_document
from ingest.service import IngestService
from retrieval.fusion import ReciprocalRankFusion
from retrieval.models import SearchFilters
from tests.conftest import InMemoryDocumentRepository, MockEmbeddingProvider, MockReranker
from tests.test_notes import NotebookChat, ScopedSearch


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


def test_word_custom_heading_keeps_body_and_table_in_same_section():
    word = Document()
    base = word.styles.add_style("Custom outline", WD_STYLE_TYPE.PARAGRAPH)
    level = OxmlElement("w:outlineLvl")
    level.set(qn("w:val"), "1")
    base.element.get_or_add_pPr().append(level)
    derived = word.styles.add_style("Imported style", WD_STYLE_TYPE.PARAGRAPH)
    derived.base_style = base
    word.add_paragraph("Control Channel", style=derived)
    word.add_paragraph("Commands use TCP.")
    word.add_paragraph("Data Channel", style=derived)
    word.add_paragraph("Files use UDP.")
    word.add_table(rows=1, cols=1).cell(0, 0).text = "Payload size: 512 bytes"
    pages = extract_document(_bytes(word), "Socket.docx").pages
    assert [p.text.splitlines()[0] for p in pages] == ["Control Channel", "Data Channel"]
    assert "TCP" in pages[0].text and "UDP" in pages[1].text and "512 bytes" in pages[1].text


def test_slide_chart_preserves_series_and_point_labels_across_missing_values():
    slides = Presentation()
    slide = slides.slides.add_slide(slides.slide_layouts[6])
    data = CategoryChartData()
    data.categories = ["Morning", "Noon", "Evening"]
    data.add_series("Packets", (8, None, 21))
    data.add_series("Retries", (1, 2, 0))
    chart = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0), Inches(0),
                                   Inches(5), Inches(3), data).chart
    chart.chart_title.text_frame.text = "Network measurements"
    [page] = extract_document(_bytes(slides), "Measurements.pptx").pages
    assert page.page_number == 1 and "Network measurements" in page.text
    assert "Packets | Evening | 21" in page.text and "Packets | Noon" not in page.text
    assert "Retries | Noon | 2" in page.text and "Retries | Evening | 0" in page.text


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


async def test_office_files_are_indexed_and_cited_by_section_and_slide(test_settings):
    settings = test_settings.model_copy(update={"rerank_top_n": 5})
    index = InMemoryDocumentRepository()
    embedder = MockEmbeddingProvider()
    ingest = IngestService(settings=settings, repository=index, embedder=embedder)
    search = ScopedSearch(index)
    graph = GraphService(
        settings=settings, chat_provider=NotebookChat(), embedder=embedder, vector_retriever=search,
        keyword_retriever=search, fusion_strategy=ReciprocalRankFusion(), reranker=MockReranker(),
    )
    tag = note_tag("note")
    word = _bytes(_word())
    documents = [
        (await ingest.ingest_document(content=content, filename=filename, tags=[tag], note_id="note")).document
        for filename, content in [("Báo cáo.DOCX", word), ("Bài giảng.pptx", _bytes(_slides()))]
    ]
    # An incorrect extension fails without replacing the indexed file with the same bytes.
    with pytest.raises(ValidationError):
        await ingest.ingest_document(content=word, filename="Đổi sai đuôi.pptx", tags=[tag], note_id="note")
    assert {document.filename for document in index.documents.values()} == {"Báo cáo.DOCX", "Bài giảng.pptx"}

    answer = await graph.run(question="Kết quả là gì?", documents=documents, filters=SearchFilters(tags=[tag]))
    assert "[Báo cáo.DOCX, mục 2]" in answer["answer"]
    assert "[Bài giảng.pptx, slide 3]" in answer["answer"]

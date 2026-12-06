"""Unit tests for deterministic document ID, chunk IDs, and within-page character chunking."""


from ingest.chunker import (
    chunk_pages,
    compute_doc_id,
    make_chunk_id,
    split_page_text,
)
from ingest.models import ExtractedPage


def test_compute_doc_id_deterministic():
    data1 = b"%PDF-1.4 sample content for sha256"
    data2 = b"%PDF-1.4 sample content for sha256"
    data3 = b"%PDF-1.4 different content"

    id1 = compute_doc_id(data1)
    id2 = compute_doc_id(data2)
    id3 = compute_doc_id(data3)

    assert id1 == id2
    assert id1 != id3
    assert len(id1) == 64


def test_same_pdf_gets_a_stable_id_in_each_embedding_corpus():
    pdf = b"%PDF-1.4"
    gemini_id = compute_doc_id(pdf, embedding_model="gemini-embedding-001")
    assert gemini_id == compute_doc_id(pdf, embedding_model="gemini-embedding-001")
    assert gemini_id != compute_doc_id(pdf)
    assert gemini_id != compute_doc_id(pdf, embedding_model="gemini-embedding-2")


def test_make_chunk_id_stable():
    cid1 = make_chunk_id("doc123", 1, 0)
    cid2 = make_chunk_id("doc123", 1, 0)
    cid3 = make_chunk_id("doc123", 2, 0)

    assert cid1 == "doc123:p1:c0"
    assert cid1 == cid2
    assert cid1 != cid3


def test_split_page_text_short():
    text = "Đoạn văn ngắn tiếng Việt dưới 800 ký tự."
    chunks = split_page_text(text, chunk_size=800, chunk_overlap=120)
    assert len(chunks) == 1
    assert chunks[0] == text


def test_split_page_text_overlap():
    # Construct a string with 1500 chars
    base = "Câu văn tiếng Việt có độ dài vừa đủ để kiểm tra việc cắt đoạn. "
    text = (base * 30)[:1500]

    chunk_size = 500
    chunk_overlap = 100
    chunks = split_page_text(text, chunk_size=chunk_size, chunk_overlap=chunk_overlap)

    assert len(chunks) >= 3
    # First chunk should have at most chunk_size chars
    assert len(chunks[0]) <= chunk_size
    # Check that overlap exists between chunk 0 and chunk 1
    step = chunk_size - chunk_overlap
    expected_overlap = text[step:chunk_size]
    assert expected_overlap in chunks[0]
    assert expected_overlap in chunks[1]


def test_chunk_pages_never_crosses_page_boundaries():
    pages = [
        ExtractedPage(page_number=1, text="Nội dung thuộc trang 1 của bài giảng."),
        ExtractedPage(page_number=2, text="Nội dung thuộc trang 2 của bài giảng."),
    ]
    doc_id = "test_doc"
    chunks = chunk_pages(pages, doc_id=doc_id, filename="giao_trinh.pdf", chunk_size=800, chunk_overlap=120)

    assert len(chunks) == 2
    assert chunks[0].page_number == 1
    assert chunks[0].chunk_id == "test_doc:p1:c0"
    assert "trang 1" in chunks[0].content

    assert chunks[1].page_number == 2
    assert chunks[1].chunk_id == "test_doc:p2:c0"
    assert "trang 2" in chunks[1].content

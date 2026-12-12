"""Verify automatic strategy selection and preservation of source text."""

from config.errors import ExternalServiceError
from ingest.adaptive_chunker import chunk_pages_adaptive
from ingest.models import ExtractedPage


async def _chunk(text, *, layout=None, embed=None, size=150):
    return await chunk_pages_adaptive(
        [ExtractedPage(page_number=4, text=text, layout_text=layout)],
        doc_id="example", filename="Ví dụ.pdf", chunk_size=size, chunk_overlap=20, embed_starts=embed,
    )


async def test_preserves_heading_table_and_log_in_a_mixed_page():
    heading = "2.1 Giao thức\nNội dung mô tả cơ chế truyền tệp.\n"
    rows = ["Bước  Khung       Xử lý", "1     file_start  Gửi tên và kích thước", "2     file_ready  Báo sẵn sàng"]
    log = "2026-11-30 INFO File indexed"
    plain = heading + "\n".join(" ".join(row.split()) for row in rows) + "\n" + log
    layout = heading + "\n".join(rows) + "\n" + log
    chunks = await _chunk(plain, layout=layout)
    assert [chunk.chunk_strategy for chunk in chunks] == ["structural", "structural", "fixed"]
    assert "file_start" in chunks[1].content and "file_ready" in chunks[1].content
    assert chunks[1].section_title == "2.1 Giao thức"
    assert [chunk.chunk_id for chunk in chunks] == [f"example:p4:c{i}" for i in range(3)]
    assert all(chunk.page_end == chunk.page_number == 4 for chunk in chunks)


async def test_semantic_split_and_fallback_preserve_all_sentences():
    sentences = [
        "Socket truyền bản tin đầu tiên.",
        "Máy nhận kiểm tra bản tin đó.",
        "Phiên TCP giữ kết nối mạng.",
        "Cây trong vườn cần ánh sáng.",
        "Lá cây hấp thụ ánh sáng.",
        "Nước giúp cây tiếp tục phát triển.",
    ]
    text = " ".join(sentences)

    async def embed(inputs):
        assert inputs == sentences
        return [[1.0, 0.0]] * 3 + [[0.0, 1.0]] * 3

    semantic = await _chunk(text, embed=embed)
    assert [chunk.chunk_strategy for chunk in semantic] == ["semantic", "semantic"]
    assert semantic[0].content == " ".join(sentences[:3])
    assert semantic[1].content == " ".join(sentences[3:])

    async def unavailable(_):
        raise ExternalServiceError("Tạm gián đoạn")

    fallback = await _chunk(text, embed=unavailable)
    assert {chunk.chunk_strategy for chunk in fallback} == {"recursive"}
    assert all(sentence in " ".join(chunk.content for chunk in fallback) for sentence in sentences)
    assert all(len(chunk.content) <= 150 for chunk in fallback)


async def test_layout_table_keeps_wrapped_cell_text_with_its_row():
    layout = (
        "1. Giao thức\n\n"
        "Bước      Khung        Ý nghĩa\n\n"
        "1         file_start    Gửi dữ liệu\n"
        "                        qua TCP.\n\n"
        "2         file_ack      Xác nhận hoàn tất.\n"
        "Tiếp theo là nội dung thuyết minh."
    )
    plain = "\n".join(" ".join(line.split()) for line in layout.splitlines())
    chunks = await _chunk(plain, layout=layout)
    table = next(chunk for chunk in chunks if "file_start" in chunk.content)
    assert table.chunk_strategy == "structural"
    assert "Gửi dữ liệu qua TCP." in table.content
    assert "file_ack" in table.content


async def test_budget_exhaustion_does_not_truncate_the_end_of_a_page():
    text = " ".join(f"Câu thử nghiệm thứ {index} có nội dung đầy đủ." for index in range(90))

    async def must_not_call(_):
        raise AssertionError("Too many sentences for the semantic embedding budget")

    chunks = await _chunk(text, embed=must_not_call)
    assert {chunk.chunk_strategy for chunk in chunks} == {"recursive"}
    assert "Câu thử nghiệm thứ 89" in chunks[-1].content
    assert all(len(chunk.content) <= 150 for chunk in chunks)


async def test_table_of_contents_stays_in_one_chunk():
    toc = "MỤC LỤC\n1. Tổng Quan\n1.1 Mô hình Peer-To-Peer\n1.2 Kiến trúc hệ thống\n2. Mô hình luồng"
    chunks = await _chunk(toc + "\n2.1 Dữ liệu dùng chung\nDanh sách thiết bị được bảo vệ bằng khóa.", size=800)
    assert [chunk.content for chunk in chunks] == [toc + "\n2.1 Dữ liệu dùng chung\nDanh sách thiết bị được bảo vệ bằng khóa."]
    split = await _chunk("1. Tổng Quan\nNội dung một.\n2. Kiến trúc\nNội dung hai.", size=800)
    assert [chunk.section_title for chunk in split] == ["1. Tổng Quan", "2. Kiến trúc"]



async def test_justified_prose_is_not_split_into_table_cells():
    layout = (
        "Students  and  knowledge  workers  often  distribute  essential  information\n"
        "specifications, policy   documents, task  spreadsheets, and email drafts. Finding\n"
        "whether  a  requirement  has  been  completed,  and  preparing  a  reliable report."
    )
    plain = "\n".join(" ".join(line.split()) for line in layout.splitlines())
    chunks = await _chunk(plain, layout=layout, size=800)
    assert "|" not in " ".join(chunk.content for chunk in chunks)
    assert "Students and knowledge workers" in chunks[0].content


async def test_two_stage_merges_unfinished_sentence_across_pages_without_embedding():
    pages = [
        ExtractedPage(page_number=1, text="Giao thức TCP đảm bảo thứ tự gói tin bằng cơ chế xác nhận và"),
        ExtractedPage(page_number=2, text="truyền lại các gói bị mất trong quá trình gửi."),
    ]

    async def must_not_call(_):
        raise AssertionError("Syntactic continuation should not need embedding")

    chunks = await chunk_pages_adaptive(
        pages, doc_id="net", filename="net.pdf", chunk_size=300, chunk_overlap=40, embed_starts=must_not_call,
    )
    assert len(chunks) == 1
    assert chunks[0].page_number == 1 and chunks[0].page_end == 2
    assert "xác nhận và truyền lại" in chunks[0].content
    assert chunks[0].chunk_id == "net:p1:c0"


async def test_two_stage_merges_same_topic_across_pages_and_keeps_different_topics_split():
    pages = [
        ExtractedPage(page_number=1, text="TCP thiết lập kết nối ba bước trước khi truyền dữ liệu."),
        ExtractedPage(page_number=2, text="Nhờ cơ chế ACK, TCP phát hiện và gửi lại gói tin thất lạc."),
        ExtractedPage(page_number=3, text="Sinh học phân tử nghiên cứu cấu trúc ADN trong tế bào."),
    ]

    async def embed(inputs):
        # Pair 0 (page 1 -> page 2): high similarity; Pair 1 (page 2 -> page 3): orthogonal
        vectors = []
        for text in inputs:
            vectors.append([1.0, 0.0] if "TCP" in text else [0.0, 1.0])
        return vectors

    chunks = await chunk_pages_adaptive(
        pages, doc_id="mix", filename="mix.pdf", chunk_size=300, chunk_overlap=40, embed_starts=embed,
    )
    assert len(chunks) == 2
    assert (chunks[0].page_number, chunks[0].page_end, chunks[0].chunk_strategy) == (1, 2, "semantic")
    assert "ba bước" in chunks[0].content and "gói tin thất lạc" in chunks[0].content
    assert (chunks[1].page_number, chunks[1].page_end) == (3, 3)


async def test_two_stage_uses_cross_page_overlap_when_combined_exceeds_chunk_size_and_respects_headings():
    pages = [
        ExtractedPage(page_number=1, text="Đoạn một giải thích chi tiết về tầng vận chuyển trong mạng máy tính hiện đại và"),
        ExtractedPage(page_number=2, text="cách kiểm soát tắc nghẽn khi lưu lượng tăng đột ngột trên đường truyền."),
        ExtractedPage(page_number=3, text="2. Giao thức UDP\nUDP không thiết lập kết nối trước khi gửi."),
    ]
    chunks = await chunk_pages_adaptive(
        pages, doc_id="ov", filename="ov.pdf", chunk_size=110, chunk_overlap=30, embed_starts=None,
    )
    assert len(chunks) == 3
    assert all(len(chunk.content) <= 110 for chunk in chunks)
    # Chunk 1 gets overlap from page 1 and spans p1..p2; page 3 heading is NOT merged.
    assert chunks[1].page_number == 1 and chunks[1].page_end == 2
    assert "hiện đại và" in chunks[1].content and "cách kiểm soát" in chunks[1].content
    assert chunks[2].page_number == 3 and chunks[2].page_end == 3 and chunks[2].section_title == "2. Giao thức UDP"

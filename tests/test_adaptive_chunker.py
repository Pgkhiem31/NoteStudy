"""Verify automatic strategy selection and preservation of source text."""

import unicodedata

import pytest

from config.errors import ExternalServiceError
from ingest.adaptive_chunker import chunk_pages_adaptive, is_heading_only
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


def test_contents_pages_are_recognized_but_numbered_facts_are_not():
    from ingest.adaptive_chunker import is_contents_page_chunk as is_toc

    assert is_toc("I. Introduction | 1\n1.1 Problem Statement | 1\n1.2 Project Objectives | 2")
    assert is_toc("Figure 2.1. Functional decomposition. | 6\nFigure 2.2. Storage boundaries. | 8\nTable 1.1. Solutions. | 4")
    assert is_toc("Giới thiệu ........ 5\nKiến trúc hệ thống ........ 7\nKết luận ........ 12")
    assert is_toc("MỤC LỤC\n1. Tổng quan\n1.1 Mô hình")  # headings only, as before
    assert not is_toc("Cổng UDP mặc định là 9999.\nChu kỳ gửi HELLO là 3 giây.\nThiết bị bị loại sau 10 giây")  # facts, one ends in a number
    assert not is_toc("Chỉ có hai dòng | 1\nHai dòng | 2")  # too short to be sure
    assert not is_toc("Một đoạn văn bình thường nói về hệ thống.")


def test_a_short_data_table_is_kept_as_evidence_but_contents_are_skipped():
    """R3: the context filter dropped "Nhóm B | 18" as if it were a contents line."""
    from ingest.adaptive_chunker import is_table_of_contents as skip

    assert not skip("Nhóm A | 12\nNhóm B | 18\nNhóm C | 24")
    assert not skip("Ngưỡng | 30\nĐộ trễ tối đa | 250\nSố lần thử | 3\nKích thước khối | 64")
    assert skip("I. Introduction | 1\n1.1 Problem Statement | 1\n1.2 Project Objectives | 2")
    assert skip("Figure 2.1. Functional decomposition. | 6\nFigure 2.2. Storage boundaries. | 8\nTable 1.1. Solutions. | 4")
    assert skip("Giới thiệu ........ 5\nKiến trúc hệ thống ........ 7\nKết luận ........ 12")
    assert skip("MỤC LỤC\n1. Tổng quan\n1.1 Mô hình")
    # A contents page continued past a chunk break: plain titles, page numbers that never go down.
    assert skip("Team Responsibilities | 25\nResults Achieved | 25\nNext-Phase Plan | 27\nDifficulties and Risks | 27\n"
                "References | 29")


def test_a_numbered_sentence_is_body_text_not_a_heading():
    assert not is_heading_only("4. Publish the usable result. A requested count is a target. When there are fewer,")
    assert not is_heading_only("3. Produce candidates. The provider proposes claims and quotations.")
    assert is_heading_only("MỤC LỤC\n1. Tổng Quan\n1.1 Mô hình Peer-To-Peer\n2. Kiến trúc hệ thống")


async def test_numbers_in_prose_and_a_numbered_step_do_not_set_titles():
    prose = "192.168.73.255. Hai gói đến.\n10.10.10.10 responds.\n2026 là năm mới.\n3.07 giây đã qua."
    step = "4. Publish the usable result. A requested count is a target,"
    chunks = await _chunk(f"{prose}\n{step}")
    assert [(c.content, c.chunk_strategy, c.section_title) for c in chunks] == [
        (prose, "recursive", None), (step, "structural", None),
    ]


@pytest.mark.parametrize(("line", "expected_title"), [
    ("3.15 giây là thời gian chờ.", None),
    ("2.5 GB bộ nhớ được dùng.", None),
    ("6. Các bước tiếp theo:", None),
    ("6. Những khó khăn gặp phải", "6. Những khó khăn gặp phải"),
    ("I. Introduction", "I. Introduction"),
    ("II) Requirements", "II) Requirements"),
    ("I. Introduction 1", "I. Introduction 1"),
    ("IV. Development continued.", None),
    ("I think so.", None),
    ("iv. Development Process", None),
    ("IV. 2026", None),
])
async def test_numbered_titles_agree_with_heading_only(line, expected_title):
    chunk, = await _chunk(line)
    assert chunk.section_title == expected_title
    assert is_heading_only(line) == (expected_title is not None)


@pytest.mark.parametrize("heading", [
    "6. Title", "6) Title", "6.2 Title", "6.2.1 Title", "12.23 Title",
    "Chương 1 Mở đầu", "Phần 2 Tổng quan", "Bài 3 Ví dụ", "Chapter 2 Topics", "Section 5 Details", "# Title",
])
async def test_section_headings_set_titles(heading):
    chunk, = await _chunk(heading + "\nBody text.")
    assert chunk.section_title == heading.lstrip("#").strip()


async def test_uppercase_titles_require_two_words_and_exclude_fragments():
    fragments = ["(UI).", "APPROVED.", "APPROVED", "(USER INTERFACE", "3 USER INTERFACE",
                 "USER INTERFACE.", "USER INTERFACE,", "USER INTERFACE;", "USER INTERFACE:", "USER INTERFACE)"]
    body = "\n".join(fragments)
    chunks = await _chunk(body + "\nGIỚI THIỆU\nNội dung.", size=800)
    assert [(c.section_title, c.content) for c in chunks] == [
        (None, body), ("GIỚI THIỆU", "GIỚI THIỆU\nNội dung."),
    ]


@pytest.mark.parametrize(("hits", "page_count", "running"), [(3, 10, True), (3, 11, False), (2, 6, False)])
async def test_running_headers_count_distinct_pages_after_normalization(hits, page_count, running):
    header = "BÁO CÁO CUỐI KỲ"
    variant = unicodedata.normalize("NFD", header.lower().replace(" ", "  "))
    texts = [header + "\n" + header, variant, header][:hits]
    pages = [ExtractedPage(page_number=2 * i + 1, text=text) for i, text in enumerate(texts)]
    chunks = await chunk_pages_adaptive(pages, doc_id="d", filename="report.pdf", page_count=page_count)
    assert chunks[0].content == texts[0]
    assert chunks[0].section_title == (None if running else header)


async def test_a_numbered_step_keeps_its_wrapped_lines_in_one_chunk():
    step = ("4. Verify each claim in two stages. Align the quote with the source.\n"
            "Then check the claim against the quote\nbefore publishing.")
    chunk, = await _chunk(step)
    assert (chunk.content, chunk.chunk_strategy, chunk.section_title) == (step, "structural", None)


@pytest.mark.parametrize(("filename", "inherited"), [("notes.docx", "6. Title"), ("slides.PPTX", None)])
async def test_title_carries_to_leading_regions_until_the_next_heading(filename, inherited):
    pages = [
        ExtractedPage(page_number=1, text="6. Title\nOpening text."),
        ExtractedPage(page_number=2, text="Continued text.\nINFO log entry\n6.2 Details\nMore text."),
        ExtractedPage(page_number=3, text="7) Summary\nFinal text."),
    ]
    chunks = await chunk_pages_adaptive(pages, doc_id="d", filename=filename)
    assert [(c.page_number, c.section_title) for c in chunks] == [
        (1, "6. Title"), (2, inherited), (2, inherited), (2, "6.2 Details"), (3, "7) Summary"),
    ]


async def test_roman_chapter_replaces_the_inherited_subsection():
    subsection = "3.2.3 Algorithm Design"
    chapter = "IV. Development Process"
    pages = [
        ExtractedPage(page_number=1, text=f"{subsection}\nAlgorithm details."),
        ExtractedPage(page_number=2, text="The algorithm continues here."),
        ExtractedPage(page_number=3, text=f"{chapter}\nDevelopment details."),
        ExtractedPage(page_number=4, text="The process continues here."),
    ]
    chunks = await chunk_pages_adaptive(pages, doc_id="d", filename="report.pdf")
    assert [(c.page_number, c.page_end, c.section_title) for c in chunks] == [
        (1, 2, subsection), (3, 4, chapter),
    ]


@pytest.mark.parametrize(("heading", "inherited"), [
    ("BÁO CÁO CUỐI KỲ", None),
    ("# BÁO CÁO CUỐI KỲ", "BÁO CÁO CUỐI KỲ"),
    ("1. TỔNG QUAN", "1. TỔNG QUAN"),
    ("CHAPTER 1 OVERVIEW", "CHAPTER 1 OVERVIEW"),
])
async def test_only_explicit_headings_carry_across_pages(heading, inherited):
    pages = [
        ExtractedPage(page_number=1, text=f"{heading}\nOpening text.\nINFO first log"),
        ExtractedPage(page_number=2, text="Continued text.\nINFO second log"),
    ]
    chunks = await chunk_pages_adaptive(pages, doc_id="d", filename="report.pdf")
    title = heading.lstrip("#").strip()
    assert [(c.page_number, c.section_title) for c in chunks] == [
        (1, title), (1, title), (2, inherited), (2, inherited),
    ]


async def _pages(*texts, filename="notes.pdf", size=800, overlap=0, embed=None):
    return await chunk_pages_adaptive(
        [ExtractedPage(page_number=i, text=text) for i, text in enumerate(texts, 1)],
        doc_id="d", filename=filename, chunk_size=size, chunk_overlap=overlap, embed_starts=embed,
    )


@pytest.mark.parametrize(("tail", "head", "separator"), [
    ("Bản tin được gửi qua", "cổng UDP 9999 sau mỗi ba giây.", " "),
    ("Hệ thống ghi lại mỗi", "lượt truyền. Thư mục nhận tệp hoàn", " "),
    ("The next words are", "One Two Three Four Five Six Seven", " "),
    ("The next word is", "References…", " "),
    ("Bản tin đã đến.", "Máy nhận gửi xác nhận.", "\n"),
])
async def test_pdf_prose_continues_across_pages(tail, head, separator):
    chunk, = await _pages(tail, head)
    assert (chunk.content, chunk.page_number, chunk.page_end) == (tail + separator + head, 1, 2)


@pytest.mark.parametrize(("tail", "head"), [
    ("Opening text.", "6. Những khó khăn\nNew section."),
    ("Opening text.", "A | B | C\n1 | 2 | 3"),
    ("A | B | C\n1 | 2 | 3", "Continued text."),
    ("INFO log entry", "Continued text."),
])
async def test_pdf_boundary_requires_prose_and_no_new_heading(tail, head):
    chunks = await _pages(tail, head)
    assert [(c.content, c.page_number, c.page_end) for c in chunks] == [(tail, 1, 1), (head, 2, 2)]


async def test_workspaceai_front_matter_stays_on_separate_pages():
    chunks = await _pages(
        "WorkspaceAI\nTP.HCM, ngày 04 tháng 12 năm 2026",
        "Table of Contents\nIntroduction ... 1\nArchitecture ... 4\nResults ... 9\ni",
        "List of Figures\nSystem overview ... 5\nStorage layout ... 7\nii",
        "List of Tables\nEvaluation results ... 10",
    )
    assert [(c.page_number, c.page_end) for c in chunks] == [(1, 1), (2, 2), (3, 3), (4, 4)]


@pytest.mark.parametrize("contents_first", [True, False])
async def test_pdf_contents_region_blocks_join_on_either_side(contents_first):
    entries = "introduction ... 1\nsystem overview ... 4\nconclusion ... 8"
    prose = "the explanation continues here."
    pages = (entries + "\ni", prose) if contents_first else (prose, entries)
    chunks = await _pages(*pages)
    assert [(c.page_number, c.page_end) for c in chunks] == [(1, 1), (2, 2)]


@pytest.mark.parametrize("heading", ["References", "Team Responsibilities", "Next-Phase Plan", "Kế Hoạch của Nhóm"])
async def test_pdf_unnumbered_opening_heading_blocks_join(heading):
    chunks = await _pages("Opening text.", f"ii\n{heading}\nBody text.")
    assert [(c.page_number, c.page_end) for c in chunks] == [(1, 1), (2, 2)]


@pytest.mark.parametrize("line", ["I", "I agree", "xxxi", "iiv"])
async def test_pdf_join_preserves_nonlabels_at_the_margin(line):
    chunk, = await _pages(f"Text\n{line}", "continues here.")
    assert (chunk.content, chunk.page_end) == (f"Text\n{line} continues here.", 2)


@pytest.mark.parametrize("label", ["12", "Trang 12", "Page 12", "- 12 -", "i", "ii", "iv", "xii", "xxix", "xxx"])
async def test_pdf_join_strips_boundary_lines_before_partitioning(label):
    header = "# Network report"
    chunks = await _pages(f"Sent via\n{label}\n{header}", f"{header}\n{label}\nthe network.",
                          f"{header}\n6. Next section\nBody.")
    assert (chunks[0].content, chunks[0].section_title, chunks[0].page_end) == ("Sent via the network.", None, 2)


@pytest.mark.parametrize("filename", ["notes.DOCX", "slides.pptx"])
async def test_office_prose_stays_on_its_section_or_slide(filename):
    chunks = await _pages("Sent via", "the network.", filename=filename)
    assert [(c.content, c.page_number, c.page_end) for c in chunks] == [("Sent via", 1, 1), ("the network.", 2, 2)]


async def test_overlapping_pieces_cite_their_own_pages_and_use_per_page_indices():
    words = [f"word{i:02}" for i in range(30)]
    chunks = await _pages("INFO start\n" + " ".join(words[:13]), " ".join(words[13:]) + "\nINFO end",
                          size=43, overlap=14)
    seen = set()
    ranges = set()
    indices = {1: 0, 2: 0}
    for chunk in chunks:
        if chunk.content.startswith("INFO"):
            first = last = 1 if chunk.content == "INFO start" else 2
        else:
            tokens = chunk.content.split()
            start = words.index(tokens[0])
            stop = start + len(tokens)
            assert tokens == words[start:stop]
            seen.update(tokens)
            first, last = (1 if start < 13 else 2), (1 if stop <= 13 else 2)
            ranges.add((first, last))
        assert (chunk.page_number, chunk.page_end) == (first, last)
        assert chunk.chunk_id == f"d:p{first}:c{indices[first]}"
        indices[first] += 1
    assert seen == set(words)
    assert ranges == {(1, 1), (1, 2), (2, 2)}


async def test_pdf_region_spans_at_most_three_pages():
    chunks = await _pages("one", "two", "three", "four", "five")
    assert [(c.content, c.page_number, c.page_end) for c in chunks] == [
        ("one two three", 1, 3), ("four five", 4, 5),
    ]


async def test_semantic_group_preserves_the_page_break_and_cites_its_range():
    sentences = [f"Tone {letter}." for letter in "ABCDEF"]

    async def embed(inputs):
        assert inputs == sentences
        return [[1, 0]] * 4 + [[0, 1]] * 2

    chunks = await _pages(" ".join(sentences[:2]), " ".join(sentences[2:]), size=32, embed=embed)
    assert [(c.content, c.page_number, c.page_end, c.chunk_strategy) for c in chunks] == [
        ("Tone A. Tone B.\nTone C. Tone D.", 1, 2, "semantic"), ("Tone E. Tone F.", 2, 2, "semantic"),
    ]

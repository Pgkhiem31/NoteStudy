import pytest

from graph.citations import verify_claims_and_build_citations
from graph.state import ClaimItem
from retrieval.models import PersistedBM25Chunk

COVER = "VIETNAM NATIONAL UNIVERSITY HO CHI MINH CITY\nUNIVERSITY OF SCIENCE\nFACULTY OF INFORMATION TECHNOLOGY"


@pytest.mark.parametrize(("claim", "kept"), [
    ("Báo cáo của sinh viên Đại học Quốc gia Hà Nội.", False),  # the city was swapped while translating
    ("Báo cáo của sinh viên Đại học Quốc gia Hanoi.", False),
    ("Báo cáo của sinh viên ĐHQG-HCM.", True),
    ("Báo cáo của sinh viên Vietnam National University Ho Chi Minh City.", True),
    ("Báo cáo của sinh viên Thành phố Hồ Chí Minh.", True),
    ("Báo cáo của Khoa Công nghệ Thông tin.", True),  # names no city: nothing to check
    ("Phương pháp Hanoian không phải tên thành phố.", True),  # whole words only
])
def test_a_claim_naming_a_city_its_chunks_do_not_name_is_rejected(claim, kept):
    chunk = PersistedBM25Chunk(chunk_id="c1", doc_id="d", filename="report.pdf", page_number=1, chunk_index=0,
                               content=COVER, term_freqs={}, doc_len=1)
    claims, sources, _ = verify_claims_and_build_citations(
        claims=[ClaimItem(text=claim, chunk_ids=["c1"])], reranked_chunks=[chunk])
    assert bool(claims) == kept
    assert bool(sources) == kept


@pytest.mark.parametrize(("language", "single", "span"), [
    ("vi", "trang 9", "trang 9–10"), ("en", "page 9", "pages 9–10"),
])
def test_sources_and_inline_tags_distinguish_page_ranges(language, single, span):
    chunks = [PersistedBM25Chunk(chunk_id=str(i), doc_id="d", filename="a.pdf", page_number=9, page_end=end,
                                 chunk_index=i, content="Evidence", term_freqs={}, doc_len=1)
              for i, end in enumerate((10, None, 10, 9))]
    claims, sources, answer = verify_claims_and_build_citations(
        claims=[ClaimItem(text="Evidence", chunk_ids=[c.chunk_id for c in chunks])],
        reranked_chunks=chunks, language=language)
    assert claims[0].inline_tag == f"[a.pdf, {span}] [a.pdf, {single}]"
    assert [(s.page_number, s.page_end) for s in sources] == [(9, 10), (9, None)]
    assert [list(s.passages) for s in sources] == [["0", "2"], ["1", "3"]]
    assert answer.endswith(f"- a.pdf ({span})\n- a.pdf ({single})")


def test_passages_include_only_verified_evidence_and_old_sources_still_load():
    from graph.state import SourceCitation

    chunks = [PersistedBM25Chunk(chunk_id=cid, doc_id=cid, filename=f"{cid}.pdf", page_number=1,
                                 chunk_index=0, content=cid * 200, term_freqs={}, doc_len=1)
              for cid in "abc"]
    claims, sources, _ = verify_claims_and_build_citations(
        claims=[ClaimItem(text="Evidence", chunk_ids=["a", "outside", "b"]),
                ClaimItem(text="Có 999 người", chunk_ids=["c"])], reranked_chunks=chunks)
    assert [claim.chunk_ids for claim in claims] == [["a", "b"]]
    assert [source.passages for source in sources] == [{"a": "a" * 200}, {"b": "b" * 200}]
    old = SourceCitation.model_validate(sources[0].model_dump(exclude={"passages"}))
    assert old.passages == {} and old.snippet == "a" * 160 + "..."


def test_passages_map_each_claim_to_its_own_verified_chunks():
    def chunk(cid, doc, page, end=None, name="Report.pdf"):
        return PersistedBM25Chunk(chunk_id=cid, doc_id=doc, filename=name, page_number=page, page_end=end,
                                  chunk_index=0, content=f"Nội dung {cid} có 42 cổng", term_freqs={}, doc_len=1)

    chunks = [chunk("a1", "A", 8, 9), chunk("a2", "A", 8, 9), chunk("a3", "A", 8, 10), chunk("a4", "A", 12),
              chunk("b1", "B", 8, 9), chunk("w1", "W", 24, 25, "WorkspaceAI.pdf")]
    claims, sources, _ = verify_claims_and_build_citations(claims=[
        ClaimItem(text="Một nguồn có 42 cổng.", chunk_ids=["a1"]),
        ClaimItem(text="Nhiều nguồn, nhiều tài liệu.", chunk_ids=["a2", "a3", "w1", "ghost"]),
        ClaimItem(text="Dùng lại nguồn cũ.", chunk_ids=["a1", "b1", "a4"]),
        ClaimItem(text="Có 77 cổng.", chunk_ids=["a4"]),  # figure not in evidence: still rejected
        ClaimItem(text="Không nguồn hợp lệ.", chunk_ids=["ghost"]),
    ], reranked_chunks=chunks)
    assert [c.chunk_ids for c in claims] == [["a1"], ["a2", "a3", "w1"], ["a1", "b1", "a4"]]
    # Same name, other doc_id, or same start with another end: separate sources; same span: one source, every passage.
    assert [(s.doc_id, s.page_number, s.page_end, list(s.passages)) for s in sources] == [
        ("A", 8, 9, ["a1", "a2"]), ("A", 8, 10, ["a3"]), ("W", 24, 25, ["w1"]), ("B", 8, 9, ["b1"]), ("A", 12, None, ["a4"])]
    assert claims[1].inline_tag == "[Report.pdf, trang 8–9] [Report.pdf, trang 8–10] [WorkspaceAI.pdf, trang 24–25]"
    assert all(text == next(c.content for c in chunks if c.chunk_id == cid)
               for s in sources for cid, text in s.passages.items())
    assert sum(len(s.passages) for s in sources) == 6  # a chunk shared by claims is sent once


def test_a_city_named_by_the_glossary_translation_is_supported():
    """R8: the chunk says only "HUST"; the model was given "Trường Đại học Bách khoa Hà Nội" and wrote that."""
    chunk = PersistedBM25Chunk(chunk_id="c1", doc_id="d", filename="cv.pdf", page_number=1, chunk_index=0,
                               content="Graduated from HUST in 2020.", term_freqs={}, doc_len=1)
    claims, _, _ = verify_claims_and_build_citations(
        claims=[ClaimItem(text="Tốt nghiệp Trường Đại học Bách khoa Hà Nội năm 2020.", chunk_ids=["c1"])],
        reranked_chunks=[chunk])
    assert claims
    claims, _, _ = verify_claims_and_build_citations(
        claims=[ClaimItem(text="Tốt nghiệp ở Đà Nẵng năm 2020.", chunk_ids=["c1"])], reranked_chunks=[chunk])
    assert not claims
    claims, _, _ = verify_claims_and_build_citations(
        claims=[ClaimItem(text="Graduated in Hanoi in 2020.", chunk_ids=["c1"])],
        reranked_chunks=[chunk], language="en")
    assert not claims


def test_glossary_writes_english_names_in_vietnamese():
    from graph.glossary import vietnamese_names

    text = vietnamese_names(COVER + "\nHo  Chi Minh City, October 2026. Hanoian.")
    assert text == (  # a spelling may span lines, as on this cover page
        "Trường Đại học Khoa học Tự nhiên, Đại học Quốc gia Thành phố Hồ Chí Minh (ĐHQG-HCM)\n"
        "Khoa Công nghệ Thông tin\nThành phố Hồ Chí Minh, October 2026. Hanoian."  # whole words only
    )
    longest = vietnamese_names("Hanoi University of Science and Technology")
    assert longest == "Trường Đại học Bách khoa Hà Nội"
    for other in ["Tokyo University of Science", "Hong Kong University of Science and Technology", "a UIT program"]:
        assert vietnamese_names(other) == other  # not a Vietnamese school


def test_only_vietnamese_answers_get_glossary_names():
    from graph.builder import _format_pdf_context_xml

    chunk = PersistedBM25Chunk(chunk_id="c1", doc_id="d", filename="report.pdf", page_number=1, chunk_index=0,
                               content=COVER, term_freqs={}, doc_len=1)
    assert 'page="1-2"' in _format_pdf_context_xml({"C1": chunk.model_copy(update={"page_end": 2})})
    assert 'page="1"' in _format_pdf_context_xml({"C1": chunk})
    assert "ĐHQG-HCM" in _format_pdf_context_xml({"C1": chunk}, use_vietnamese_names=True)
    assert "VIETNAM NATIONAL UNIVERSITY" in _format_pdf_context_xml({"C1": chunk})


@pytest.mark.parametrize(("claim", "kept"), [
    ("Theo Điều 5 mục 2, sinh viên được miễn học phí.", True),  # the location is content of the cited text
    ("Sinh viên điền mục 3 của biểu mẫu.", True),  # "section 3" translated
    ("Quy định này nằm ở trang 4.", False),  # a location the model made up
    ("Theo mục 2 và trang 9, sinh viên được miễn học phí.", False),
])
def test_a_location_is_kept_only_when_the_cited_text_has_it(claim, kept):
    chunk = PersistedBM25Chunk(chunk_id="c1", doc_id="d", filename="quy_che.pdf", page_number=1, chunk_index=0,
                               content="Điều 5 mục 2: sinh viên được miễn học phí. Fill in section 3 of the form.",
                               term_freqs={}, doc_len=1)
    claims, _, _ = verify_claims_and_build_citations(
        claims=[ClaimItem(text=claim, chunk_ids=["c1"])], reranked_chunks=[chunk])
    assert bool(claims) == kept


@pytest.mark.parametrize(("claim", "kept"), [
    ("Hạn nộp báo cáo cuối kỳ là ngày 10/10/2026.", False),  # qwen3:4b made this deadline up
    ("Hạn nộp là ngày 15 tháng 9.", True),  # "September 15" in the chunk
    ("Hạn nộp là 15/9.", True),
    ("Nhóm có 5-7 sinh viên.", True),  # a range, not 5 July
    ("Đồ án kéo dài 10 tuần, phí trễ 2.000 đồng mỗi ngày.", True),  # "2,000" in the chunk
    ("Có 3 cách phân rã.", True),  # "three" in the chunk
    ("Tiêu chí R5 yêu cầu cơ chế dự phòng.", True),  # R5 is a label
    ("Môn CSC20099 có nhóm 5-7 sinh viên.", True),  # a course code is a label, not the number 99
    ("1. Mỗi nhóm nộp báo cáo.", True),  # a list number
    ("Phí trễ là 5.000 đồng mỗi ngày.", False),
])
def test_a_date_or_number_is_kept_only_when_the_cited_text_states_it(claim, kept):
    chunk = PersistedBM25Chunk(
        chunk_id="c1", doc_id="d", filename="rules.pdf", page_number=1, chunk_index=0, term_freqs={}, doc_len=1,
        content="Teams of 5–7 students work for 10 weeks. The report is due September 15. A late day costs "
                "2,000 VND. There are three ways to decompose. R5 asks for a fallback path.")
    claims, _, _ = verify_claims_and_build_citations(
        claims=[ClaimItem(text=claim, chunk_ids=["c1"])], reranked_chunks=[chunk])
    assert bool(claims) == kept


@pytest.mark.parametrize(("claim", "kept"), [
    ("Quy trình có 5 giai đoạn.", False),  # R4: "năm 2026" is a year, not five
    ("Quy trình có năm giai đoạn.", True),  # a word, not a figure
    ("Nhiệt độ là -6 °C.", False),  # the chunk says 6, not minus 6
    ("Nhiệt độ là 6 °C.", True),
    ("Thời gian phản hồi là 3.15 giây.", True),
    ("Thời gian phản hồi là 315 giây.", False),  # a decimal is not the number without its mark
    ("Bộ nhớ cần 2,5 GB.", True),  # the same decimal written the Vietnamese way
    ("Bộ nhớ cần 25 GB.", False),
    ("Mỗi học kỳ có 3 bài kiểm tra.", True),
])
def test_signs_decimals_and_years_are_read_as_written(claim, kept):
    chunk = PersistedBM25Chunk(
        chunk_id="c1", doc_id="d", filename="report.pdf", page_number=1, chunk_index=0, term_freqs={}, doc_len=1,
        content="Năm 2026, hệ thống chạy ở 6 °C. Phản hồi mất 3.15 giây và cần 2.5 GB. Có 3 bài kiểm tra mỗi học kỳ.")
    claims, _, _ = verify_claims_and_build_citations(
        claims=[ClaimItem(text=claim, chunk_ids=["c1"])], reranked_chunks=[chunk])
    assert bool(claims) == kept


@pytest.mark.parametrize(("claim", "evidence", "missing"), [
    ("-6 °C", "6 °C", ["-6"]),
    ("125 giây", "0.125 giây", ["125"]),
    ("0,125 giây", "0.125 giây", []),
    ("1234.5 giây", "1.234,50 giây", []),
    ("Có 5 giai đoạn.", "Dự án kéo dài 4 năm.", ["5"]),
])
def test_numeric_evidence_keeps_the_value_and_sign(claim, evidence, missing):
    from graph.citations import missing_figures

    assert missing_figures(claim, evidence) == missing


@pytest.mark.parametrize(("claim", "missing"), [
    ("Giai đoạn 1: khớp trích dẫn với đoạn văn.", []),
    ("Step 2 checks the claim against the passage.", []),
    ("Giai đoạn 1 kéo dài 30 ngày.", ["30"]),
    ("F1 kiểm chứng qua hai giai đoạn: (1) khớp trích dẫn; (2) kiểm tra claim.", []),
    ("Hai bước: 1) khớp trích dẫn, 2) kiểm tra claim.", []),
    ("Hàm f(1) bằng 3.", ["1", "3"]),  # f(1) is not a list marker
])
def test_stage_numbers_are_labels_not_figures(claim, missing):
    """R13: "Giai đoạn 1" was taken for a figure the cited chunk did not state."""
    from graph.citations import missing_figures

    evidence = "4. Verify each claim in two stages. Align the quote to the retrieved passage."
    assert missing_figures(claim, evidence) == missing

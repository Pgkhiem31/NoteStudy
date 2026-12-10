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

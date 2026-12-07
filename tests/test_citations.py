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

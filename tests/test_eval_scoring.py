"""The eval scorer must count ideas, catch fabrication and check route, mode, language and citations."""

import re

import yaml

import pytest

from evals.run_eval import QUESTIONS, citation_table, language_of, retrieval_metrics, score

QUESTION = {
    "expect": {"route": "pdf", "mode": "search", "language": "vi", "insufficient": False},
    "pages": [6, 7],
    "must": [{"idea": "9999", "any": ["9999"]}, {"idea": "3 giây", "any": [r"(3|ba)\s*giây"]}],
    "must_not": [r"\baes\b"],
}


def result(answer, pages=(6,), **extra):
    return {"answer": answer, "route": "pdf", "retrieval_mode": "search", "insufficient_context": False,
            "claims": [{"text": answer}], "sources": [{"page_number": p} for p in pages], **extra}


def test_full_answer_passes():
    scored = score(QUESTION, result("Gói HELLO gửi tới cổng UDP 9999 mỗi ba  giây."))
    assert scored["passed"] and scored["idea_score"] == 1.0


def test_cited_range_credits_interior_and_end_pages():
    answer = result("x", sources=[{"page_number": 5, "page_end": 7}])
    for expected in (6, 7):
        scored = score({**QUESTION, "pages": [expected]}, answer)
        assert scored["checks"]["cites_expected_page"]
        assert scored["cited_pages"] == [5, 6, 7]


def test_missing_idea_wrong_page_and_fabrication_fail():
    scored = score(QUESTION, result("Cổng 9999, mã hóa AES.", pages=(2,)))
    assert not scored["passed"]
    assert scored["missed"] == ["3 giây"] and scored["fabricated"] == [r"\baes\b"]
    assert not scored["checks"]["cites_expected_page"]


def test_min_hits_and_abstention():
    lenient = {**QUESTION, "min_hits": 1}
    assert score(lenient, result("Gói gửi tới cổng 9999 định kỳ."))["passed"]
    abstain = {**QUESTION, "expect": {**QUESTION["expect"], "insufficient": True}, "must": [], "pages": []}
    assert score(abstain, result("Tài liệu không đề cập.", insufficient_context=True, claims=[]))["passed"]
    assert not score(abstain, result("Tin nhắn được mã hóa."))["passed"]


def test_language_detection():
    assert language_of("Cổng TCP mặc định là 5000.") == "vi"
    assert language_of("The default TCP port is 5000.") == "en"
    # The prose decides: a Vietnamese file name in a citation does not make an English answer Vietnamese,
    # and enum names quoted in a Vietnamese answer do not make it English.
    english = ("By 2021, Vietnam had established diplomatic relations with 189 countries. "
               "[Cẩm nang kiến thức Lịch sử 12 cho học sinh mất gốc.pdf, page 23]\n\n\nSources\n"
               "- Cẩm nang kiến thức Lịch sử 12 cho học sinh mất gốc.pdf (page 23) ")
    assert language_of(english) == "en"
    states = ("DRAFT, APPROVED, SENDING, SENT, FAILED và DELIVERY_UNKNOWN [WorkspaceAI_Report.pdf, trang 14]\n\n\n"
              "Nguồn\n- WorkspaceAI_Report.pdf (trang 14)")
    assert language_of(states) == "vi"
    assert language_of("Có 2 thư mới từ LMS.") == "vi"


def test_retrieval_is_scored_apart_from_the_answer():
    found = retrieval_metrics(QUESTION, result("x", context_pages=[("a.pdf", 2), ("a.pdf", 7)],
                                               candidate_pages=[("a.pdf", 2), ("a.pdf", 7), ("a.pdf", 6)]))
    assert found["context"] == {"recall": 0.5, "rank": 2, "mrr": 0.5}  # page 7 of the expected 6 and 7
    assert found["candidates"] == {"recall": 1.0, "rank": 2, "mrr": 0.5}
    missed = retrieval_metrics(QUESTION, result("x", context_pages=[("a.pdf", 1)], candidate_pages=[]))
    assert missed["context"] == {"recall": 0.0, "rank": None, "mrr": 0.0}
    assert retrieval_metrics({**QUESTION, "pages": []}, result("x", context_pages=[], candidate_pages=[])) is None
    assert retrieval_metrics(QUESTION, result("x", retrieval_mode="overview", context_pages=[], candidate_pages=[])) is None
    assert retrieval_metrics(QUESTION, result("x")) is None  # an old run without the pages


def cite(expected, sources, **question):
    q = {**QUESTION, "doc": "a.pdf", "pages": expected, **question}
    return score(q, result("x", sources=[{"filename": "a.pdf", **src} for src in sources]))["citation"]


@pytest.mark.parametrize(("expected", "sources", "metrics"), [
    ([8, 9, 10], [{"page_number": 8, "page_end": 9}, {"page_number": 12}],
     {"precision": 0.6667, "recall": 0.6667, "f1": 0.6667, "all_expected": False, "exact_match": False,
      "missing_pages": [10], "extra_pages": [12]}),
    ([8, 9], [{"page_number": 8}, {"page_number": 9}, {"page_number": 8, "page_end": 9}],  # duplicates count once
     {"precision": 1.0, "recall": 1.0, "f1": 1.0, "all_expected": True, "exact_match": True,
      "missing_pages": [], "extra_pages": []}),
    ([8, 9, 10], [{"page_number": 8, "page_end": 10}], {"cited_pages": [8, 9, 10], "exact_match": True}),  # 3 pages
    ([8, 9], [{"page_number": 8}], {"precision": 1.0, "recall": 0.5, "f1": 0.6667, "all_expected": False}),
    ([8], [{"page_number": 8}, {"page_number": 3}], {"precision": 0.5, "recall": 1.0, "all_expected": True,
                                                     "exact_match": False, "extra_pages": [3]}),
    ([8], [{"page_number": 2}], {"precision": 0.0, "recall": 0.0, "f1": 0.0, "missing_pages": [8]}),
    ([8], [], {"precision": 0.0, "recall": 0.0, "f1": 0.0, "cited_pages": []}),
    ([8], [{"page_number": 8, "page_end": 6}], {"cited_pages": [8], "exact_match": True, "invalid_ranges": ["a.pdf 8-6"]}),
    ([8], [{"page_number": 8, "page_end": None}], {"exact_match": True}),
])
def test_citation_pages_against_declared_pages(expected, sources, metrics):
    citation = cite(expected, sources)
    assert {key: citation[key] for key in metrics} == metrics


def test_a_page_of_another_document_is_not_the_expected_page():
    q = {**QUESTION, "doc": "a.pdf", "pages": [8]}
    citation = score(q, result("x", sources=[{"filename": "b.pdf", "page_number": 8}]))["citation"]
    assert citation["recall"] == 0.0 and citation["extra_pages"] == ["b.pdf#8"] and citation["missing_pages"] == [8]


def test_no_citation_score_without_declared_pages_abstention_or_direct():
    assert cite([], [{"page_number": 8}]) is None
    assert cite([8], [], expect={**QUESTION["expect"], "insufficient": True}) is None
    assert cite([8], [], expect={"route": "direct"}) is None


def test_citation_metrics_leave_the_pass_rule_alone():
    q = {**QUESTION, "doc": "a.pdf", "pages": [6, 7]}
    scored = score(q, result("Gói HELLO gửi tới cổng UDP 9999 mỗi ba giây.", sources=[{"page_number": 6}, {"page_number": 30}]))
    assert scored["passed"] and set(scored["checks"]) == {"route", "ideas", "no_fabrication", "mode", "language",
                                                          "answered", "cites_expected_page"}
    assert scored["citation"]["f1"] < 1


def test_a_chunk_spanning_pages_keeps_its_chunk_rank():
    spans = dict(context_spans=[("a.pdf", 1, 3), ("a.pdf", 6, 7)], candidate_spans=[("a.pdf", 6, 9)])
    found = retrieval_metrics(QUESTION, result("x", context_pages=[], candidate_pages=[], **spans))
    assert found["context"] == {"recall": 1.0, "rank": 2, "mrr": 0.5}  # 2nd chunk, though the 4th page
    assert found["candidates"] == {"recall": 1.0, "rank": 1, "mrr": 1.0}


def test_citation_table_macro_averages_questions_and_counts_exclusions():
    questions = {"A": {**QUESTION, "id": "A", "doc": "a.pdf", "pages": [8]},
                 "B": {**QUESTION, "id": "B", "doc": "a.pdf", "pages": [8, 9]},
                 "C": {**QUESTION, "id": "C", "doc": "a.pdf", "pages": []}}
    rows = [{"id": "A", "score": {"passed": True, "cited_pages": [8]}},  # an old row: no sources
            {"id": "A", "score": {"passed": False, "cited_pages": [3]}},  # A averages to F1 0.5
            {"id": "B", "sources": [{"filename": "a.pdf", "page_number": 8}], "score": {"passed": True, "cited_pages": [8]}},
            {"id": "C", "score": {"passed": True, "cited_pages": []}}, {"id": "B", "error": "boom"}]
    total = citation_table(rows, questions).splitlines()[-1].split(" | ")
    # Câu 2, pass 3/4, F1 mean of A 0.5 and B 0.6667, exact (0.5 + 0) / 2, missing 1 + 1, extra 1, 1 excluded, 1 error
    assert total[1:4] == ["2", "3/4", "-"] and total[7] == "58.3%" and total[9] == "25.0%"
    assert total[10:] == ["2", "1", "1", "1 |"]


def test_question_file_is_well_formed():
    questions = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))["questions"]
    ids = [q["id"] for q in questions]
    assert len(ids) == len(set(ids))
    kinds = {"fact", "procedure", "why", "multi", "follow_up", "summary", "abstain", "direct", "english"}
    for q in questions:
        assert q["kind"] in kinds and q["doc"] and q["question"], q["id"]
        assert q["expect"]["route"] in ("pdf", "direct"), q["id"]
        for idea in q["must"]:
            assert idea["any"], q["id"]
            for pattern in idea["any"]:
                re.compile(pattern)
        for pattern in q.get("must_not", []):
            re.compile(pattern)
        assert q.get("min_hits", len(q["must"])) <= len(q["must"]), q["id"]
        # A searched answer that must hold facts has to say where they are.
        if q["expect"]["route"] == "pdf" and q["expect"].get("mode") == "search" and q["must"]:
            assert q["pages"], q["id"]

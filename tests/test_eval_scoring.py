"""The eval scorer must count ideas, catch fabrication and check route, mode, language and citations."""

from evals.run_eval import language_of, retrieval_metrics, score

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

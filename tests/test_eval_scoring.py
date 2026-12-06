"""The eval scorer must count ideas, catch fabrication and check route, mode, language and citations."""

from evals.run_eval import language_of, score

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

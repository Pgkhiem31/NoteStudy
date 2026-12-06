"""Unit tests for VietnameseTokenizer and true exact BM25 scoring."""

from ingest.tokenizer import VietnameseTokenizer
from retrieval.bm25 import compute_exact_bm25_scores
from retrieval.models import PersistedBM25Chunk


def test_vietnamese_tokenizer_nfc_and_casefold():
    tokenizer = VietnameseTokenizer(fold_accents=False, include_bigrams=False)
    text = "Học máy VÀ Trí Tuệ Nhân Tạo"
    res = tokenizer.tokenize(text)

    assert "học" in res.tokens
    assert "máy" in res.tokens
    assert "và" in res.tokens
    assert "trí" in res.tokens
    assert "tuệ" in res.tokens
    assert res.doc_len == 7
    assert res.term_freqs["học"] == 1


def test_vietnamese_tokenizer_accent_folding():
    tokenizer = VietnameseTokenizer(fold_accents=True, include_bigrams=False)
    text = "Đại học Bách Khoa"
    res = tokenizer.tokenize(text)

    # Đ -> d, ạ -> a, etc.
    assert "dai" in res.tokens
    assert "hoc" in res.tokens
    assert "bach" in res.tokens
    assert "khoa" in res.tokens


def test_vietnamese_tokenizer_bigrams():
    tokenizer = VietnameseTokenizer(fold_accents=False, include_bigrams=True)
    text = "máy tính"
    res = tokenizer.tokenize(text)

    assert "máy" in res.tokens
    assert "tính" in res.tokens
    assert "máy_tính" in res.tokens


def test_compute_exact_bm25_scores():
    corpus = [
        PersistedBM25Chunk(
            chunk_id="c1",
            doc_id="d1",
            filename="f1.pdf",
            page_number=1,
            chunk_index=0,
            content="khái niệm học máy cơ bản",
            term_freqs={"khái": 1, "niệm": 1, "học": 1, "máy": 1, "cơ": 1, "bản": 1},
            doc_len=6,
        ),
        PersistedBM25Chunk(
            chunk_id="c2",
            doc_id="d1",
            filename="f1.pdf",
            page_number=2,
            chunk_index=0,
            content="lịch sử phát triển học máy và trí tuệ nhân tạo học máy",
            term_freqs={"lịch": 1, "sử": 1, "phát": 1, "triển": 1, "học": 2, "máy": 2, "và": 1, "trí": 1, "tuệ": 1, "nhân": 1, "tạo": 1},
            doc_len=11,
        ),
        PersistedBM25Chunk(
            chunk_id="c3",
            doc_id="d1",
            filename="f1.pdf",
            page_number=3,
            chunk_index=0,
            content="toán giải tích và hình học phẳng",
            term_freqs={"toán": 1, "giải": 1, "tích": 1, "và": 1, "hình": 1, "học": 1, "phẳng": 1},
            doc_len=7,
        ),
    ]

    query_tokens = ["học", "máy"]
    results = compute_exact_bm25_scores(
        query_tokens=query_tokens,
        corpus=corpus,
        top_k=2,
    )

    assert len(results) == 2
    # c1 and c2 contain both 'học' and 'máy', whereas c3 only contains 'học'
    result_ids = [r.chunk_id for r in results]
    assert "c3" not in result_ids
    assert results[0].score > 0
    assert results[0].source == "keyword"

"""True exact BM25 scoring over persisted Vietnamese token term frequencies."""

from __future__ import annotations

import math
from collections.abc import Sequence

from retrieval.models import PersistedBM25Chunk, RetrievedChunk


def compute_exact_bm25_scores(
    *,
    query_tokens: Sequence[str],
    corpus: Sequence[PersistedBM25Chunk],
    top_k: int = 20,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[RetrievedChunk]:
    """Compute exact Okapi BM25 scores over a filtered persisted corpus."""
    if not corpus or not query_tokens or top_k <= 0:
        return []

    unique_terms = list(dict.fromkeys(term for term in query_tokens if term))
    if not unique_terms:
        return []

    total_docs = len(corpus)
    avgdl = max(sum(doc.doc_len for doc in corpus) / total_docs, 1.0)

    df_by_term: dict[str, int] = {
        term: sum(1 for doc in corpus if doc.term_freqs.get(term, 0) > 0)
        for term in unique_terms
    }
    idf_by_term: dict[str, float] = {
        term: math.log(((total_docs - df + 0.5) / (df + 0.5)) + 1.0)
        for term, df in df_by_term.items()
    }

    scored: list[RetrievedChunk] = []
    for doc in corpus:
        score = 0.0
        norm_factor = 1.0 - b + b * (doc.doc_len / avgdl)
        for term in unique_terms:
            tf = float(doc.term_freqs.get(term, 0))
            if tf <= 0.0:
                continue
            denom = tf + k1 * norm_factor
            if denom <= 0.0:
                continue
            score += idf_by_term[term] * ((tf * (k1 + 1.0)) / denom)

        if score > 0.0:
            scored.append(
                RetrievedChunk(
                    chunk_id=doc.chunk_id,
                    doc_id=doc.doc_id,
                    filename=doc.filename,
                    page_number=doc.page_number,
                    page_end=doc.page_end,
                    chunk_index=doc.chunk_index,
                    content=doc.content,
                    score=score,
                    source="keyword",
                )
            )

    scored.sort(key=lambda item: (-item.score, item.chunk_id))
    return scored[:top_k]


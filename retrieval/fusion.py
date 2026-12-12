"""Reciprocal Rank Fusion (RRF) implementation for hybrid vector + BM25 retrieval."""

from __future__ import annotations

from dataclasses import dataclass, field

from ingest.tokenizer import VietnameseTokenizer
from retrieval.models import RetrievedChunk


@dataclass
class _FusionAccumulator:
    chunk: RetrievedChunk
    rrf_score: float = 0.0
    vector_rank: int | None = None
    keyword_rank: int | None = None
    best_rank: int = field(default=10**9)


class ReciprocalRankFusion:
    """Combines vector and keyword lists via RRF(d) = sum(1 / (k + rank)) with deduplication."""

    def __init__(self, *, k: int = 60) -> None:
        if k <= 0:
            raise ValueError("RRF constant k must be positive")
        self.k = k

    def fuse(
        self,
        *,
        vector_results: list[list[RetrievedChunk]],
        keyword_results: list[list[RetrievedChunk]],
        max_results: int = 20,
    ) -> list[RetrievedChunk]:
        """Deduplicate by chunk_id and rank descending by RRF score summed over every ranked list."""
        if max_results <= 0:
            return []

        accumulators: dict[str, _FusionAccumulator] = {}
        for rank_field, lists in (("vector_rank", vector_results), ("keyword_rank", keyword_results)):
            for results in lists:
                seen: set[str] = set()
                for item in results:
                    if item.chunk_id in seen:
                        continue
                    seen.add(item.chunk_id)
                    rank = len(seen)
                    acc = accumulators.setdefault(item.chunk_id, _FusionAccumulator(chunk=item))
                    acc.rrf_score += 1.0 / (self.k + rank)
                    previous = getattr(acc, rank_field)
                    setattr(acc, rank_field, rank if previous is None else min(previous, rank))
                    acc.best_rank = min(acc.best_rank, rank)

        ordered = sorted(
            accumulators.values(),
            key=lambda entry: (-entry.rrf_score, entry.best_rank, entry.chunk.chunk_id),
        )

        return [
            RetrievedChunk(
                chunk_id=entry.chunk.chunk_id,
                doc_id=entry.chunk.doc_id,
                filename=entry.chunk.filename,
                page_number=entry.chunk.page_number,
                page_end=entry.chunk.page_end,
                chunk_index=entry.chunk.chunk_index,
                content=entry.chunk.content,
                score=entry.rrf_score,
                source="rrf",
                vector_rank=entry.vector_rank,
                keyword_rank=entry.keyword_rank,
            )
            for entry in ordered[:max_results]
        ]


def weighted_fusion(queries: list[str], vectors: list[list[RetrievedChunk]], keywords: list[list[RetrievedChunk]],
                    weight: float, limit: int, tokenizer: VietnameseTokenizer) -> list[RetrievedChunk]:
    """Keep each chunk's best single-query score. Raw BM25 and cosine scores have different units."""
    best: dict[str, RetrievedChunk] = {}
    for i, query in enumerate(queries):
        terms = set(tokenizer.tokenize(query).tokens)
        vec = {c.chunk_id: (rank, c) for rank, c in enumerate(vectors[i] if i < len(vectors) else [], 1)}
        key = {c.chunk_id: (rank, c) for rank, c in enumerate(keywords[i] if i < len(keywords) else [], 1)}
        for cid in vec.keys() | key.keys():
            vr, v = vec.get(cid, (None, None))
            kr, k = key.get(cid, (None, None))
            item = v or k
            assert item is not None
            cosine = max(0, min(1, v.score)) if v else 0
            coverage = len(terms.intersection(tokenizer.tokenize(item.content).tokens)) / max(1, len(terms)) if k else 0
            if not vec or not key:
                # Keep the surviving retriever's order, even at weight 0 or 1.
                score = 1 / (vr or kr)
            else:
                score = weight * cosine + (1 - weight) * coverage
            if cid not in best or score > best[cid].score:
                best[cid] = item.model_copy(update={"source": "weighted", "score": score,
                                                     "vector_rank": vr, "keyword_rank": kr})
    return sorted(best.values(), key=lambda c: (-c.score, c.chunk_id))[:max(0, limit)]

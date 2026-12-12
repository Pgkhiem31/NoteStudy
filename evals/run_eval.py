"""Run evals/questions.yaml through the real NoteStudy graph and score each answer.

Chunks come from JSON dumps of the account index (ns_files + ns_chunks rows, with embeddings), so the
run needs no Supabase access; embeddings and chat use the configured Gemini/Ollama clients.
Retrieval follows account mode: BM25 in python mode, vector search ordered like ns_search_vector.

Usage:
  python -m evals.run_eval --dump a.json --dump b.json --provider ollama --provider gemini \
      --runs 2 --out results.jsonl [--only S01,W03] [--label baseline]
Settings come from the environment and .env as usual (for example RERANK_TOP_N, LOCAL_RERANK_MODEL).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
import time
import unicodedata
from collections import defaultdict
from pathlib import Path

import yaml

from config.settings import Settings
from graph.builder import _without_sources
from graph.service import GraphService
from ingest.models import DocumentMetadata
from retrieval.fusion import ReciprocalRankFusion
from retrieval.gemini_clients import GeminiChatClient, GeminiEmbeddingClient
from retrieval.models import PersistedBM25Chunk, RetrievedChunk, SearchFilters
from retrieval.ollama_client import OllamaChatClient
from retrieval.reranker import CohereReranker, LocalReranker, NoOpReranker
from retrieval.supabase_store import _page_end
from retrieval.supabase_store import SupabaseBM25Retriever, SupabaseStore, SupabaseVectorRetriever

QUESTIONS = Path(__file__).with_name("questions.yaml")
_VIETNAMESE = set("ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ")


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).lower().split())


def language_of(text: str) -> str:
    letters = [ch for ch in normalize(text) if ch.isalpha()]
    vietnamese = sum(ch in _VIETNAMESE for ch in letters)
    return "vi" if letters and vietnamese / len(letters) > 0.02 else "en"


def retrieval_metrics(question: dict, result: dict) -> dict | None:
    """Did the expected pages reach the model (`context`) or at least the reranked candidates? None when not applicable.

    Recall is the share of expected pages present; rank is the 1-based place of the first expected page (MRR = 1/rank).
    """
    expected = set(question["pages"])
    if not expected or result["route"] != "pdf" or result["retrieval_mode"] != "search" or "context_pages" not in result:
        return None
    metrics = {}
    for name, key in (("context", "context_pages"), ("candidates", "candidate_pages")):
        spans = result.get(key + "_spans") or [[page] for _, page in result[key]]
        pages = [page for span in spans for page in span]
        rank = next((i for i, span in enumerate(spans, 1) if expected.intersection(span)), None)
        metrics[name] = {"recall": round(len(expected & set(pages)) / len(expected), 3), "rank": rank,
                         "mrr": round(1 / rank, 3) if rank else 0.0}
    return metrics


def score(question: dict, result: dict) -> dict:
    """Check one answer against the question's expectations; `passed` needs every check to hold."""
    expect = question["expect"]
    answer = normalize(result["answer"])
    hits = [m["idea"] for m in question["must"] if any(re.search(p, answer, re.I) for p in m["any"])]
    missed = [m["idea"] for m in question["must"] if m["idea"] not in hits]
    min_hits = question.get("min_hits", len(question["must"]))
    bad = [p for p in question.get("must_not", []) if re.search(p, answer, re.I)]
    pages = sorted({page for src in result["sources"]
                    for page in (src["page_number"], src.get("page_end") or src["page_number"])})
    expected = set(question["pages"])
    overlap = len(expected.intersection(pages))
    citation = {
        "precision": round(overlap / max(len(pages), 1), 3),
        "recall": round(overlap / len(expected), 3),
        "all_expected": overlap == len(expected),
        "extra_pages": sorted(set(pages) - expected),
        "missing_pages": sorted(expected - set(pages)),
    } if expected else None
    checks = {
        "route": result["route"] == expect["route"],
        "ideas": len(hits) >= min_hits,
        "no_fabrication": not bad,
    }
    if "mode" in expect and expect["route"] == "pdf":
        checks["mode"] = result["retrieval_mode"] == expect["mode"]
    if "language" in expect and result["answer"].strip():
        checks["language"] = language_of(_without_sources(result["answer"])) == expect["language"]
    if expect.get("insufficient") is True:
        checks["abstained"] = result["insufficient_context"] or not result["claims"]
    elif expect.get("insufficient") is False:
        checks["answered"] = not result["insufficient_context"] and bool(result["claims"])
    if question["pages"]:
        checks["cites_expected_page"] = bool(set(pages) & set(question["pages"]))
    return {
        "passed": all(checks.values()), "checks": checks, "retrieval": retrieval_metrics(question, result), "idea_score": round(len(hits) / len(question["must"]), 3)
        if question["must"] else None, "hits": hits, "missed": missed, "fabricated": bad, "cited_pages": pages, "citation": citation,
    }


class DumpStore(SupabaseStore):
    """Serves the two account-mode retrieval RPCs from dumped rows of one note."""

    def __init__(self, settings: Settings, data: dict) -> None:
        super().__init__(settings=settings)
        self.files = {f["doc_id"]: f for f in data["files"]}
        self.rows = sorted(data["chunks"], key=lambda r: (r["page_number"], r["chunk_index"], r["chunk_id"]))
        for row in self.rows:
            vector = json.loads(row["embedding"]) if isinstance(row["embedding"], str) else row["embedding"]
            row["_vec"], row["_norm"] = vector, math.sqrt(sum(x * x for x in vector))
            row["_doc"] = next(doc for doc in self.files if row["chunk_id"].startswith(doc))

    def _rows(self, filters: SearchFilters) -> list[dict]:
        return [row for row in self.rows if filters.doc_id in (None, row["_doc"])
                and filters.filename in (None, self.files[row["_doc"]]["filename"])]

    def _chunk(self, row: dict, score: float, source: str) -> RetrievedChunk:
        return RetrievedChunk(chunk_id=row["chunk_id"], doc_id=row["_doc"], filename=self.files[row["_doc"]]["filename"],
                              page_number=row["page_number"], page_end=_page_end(row), chunk_index=row["chunk_index"], content=row["content"],
                              score=score, source=source)

    async def search_vector(self, *, query_embedding, filters, top_k):
        query_norm = math.sqrt(sum(x * x for x in query_embedding))
        scored = sorted(
            ((sum(a * b for a, b in zip(query_embedding, row["_vec"])) / (query_norm * row["_norm"]), row)
             for row in self._rows(filters)),
            key=lambda item: (-item[0], item[1]["chunk_id"]),  # ns_search_vector: distance, then chunk_id
        )
        return [self._chunk(row, similarity, "vector") for similarity, row in scored[:min(top_k, 100)]]

    async def list_filtered_bm25_chunks(self, *, filters, limit, offset):
        return [PersistedBM25Chunk(chunk_id=row["chunk_id"], doc_id=row["_doc"],
                                   filename=self.files[row["_doc"]]["filename"], page_number=row["page_number"], page_end=_page_end(row),
                                   chunk_index=row["chunk_index"], content=row["content"],
                                   term_freqs=row["term_freqs"], doc_len=row["doc_len"])
                for row in self._rows(filters)[offset:offset + min(limit, 2000)]]


class CachedEmbedder:
    """Embeds each distinct query once per run so repeated questions do not spend Gemini quota."""

    def __init__(self, inner) -> None:
        self.inner, self.cache = inner, {}

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        missing = [text for text in dict.fromkeys(texts) if text not in self.cache]
        if missing:
            self.cache.update(zip(missing, await self.inner.embed_queries(missing)))
        return [self.cache[text] for text in texts]


def build_graph(settings: Settings, provider: str, store: DumpStore, embedder, reranker) -> GraphService:
    chat = OllamaChatClient(settings=settings) if provider == "ollama" else GeminiChatClient(settings=settings)
    router = chat
    if provider == "ollama" and settings.ollama_router_model:
        router = OllamaChatClient(settings=settings.model_copy(update={"ollama_chat_model": settings.ollama_router_model}))
    return GraphService(settings=settings, chat_provider=chat, router_provider=router, embedder=embedder,
                        vector_retriever=SupabaseVectorRetriever(store), keyword_retriever=SupabaseBM25Retriever(store),
                        fusion_strategy=ReciprocalRankFusion(k=settings.rrf_k), reranker=reranker, corpus_reader=store)


def summarize(rows: list[dict]) -> None:
    by = defaultdict(list)
    for row in rows:
        by[(row["label"], row["provider"])].append(row)
    for (label, provider), group in by.items():
        scored = [row for row in group if "score" in row]
        passed = sum(row["score"]["passed"] for row in scored)
        ideas = [row["score"]["idea_score"] for row in scored if row["score"]["idea_score"] is not None]
        print(f"\n== {label or '-'} / {provider}: passed {passed}/{len(scored)} runs, "
              f"ideas {sum(ideas) / max(len(ideas), 1):.0%}, errors {len(group) - len(scored)}, "
              f"median {sorted(r['seconds'] for r in group)[len(group) // 2]:.1f}s")
        citations = [r["score"]["citation"] for r in scored if r["score"].get("citation")]
        if citations:
            print("   citation pages", len(citations), {k: round(sum(c[k] for c in citations) / len(citations), 3)
                                                       for k in ("precision", "recall", "all_expected")})
        found = [row["score"]["retrieval"] for row in scored if row["score"].get("retrieval")]
        if found:
            mean = lambda part, key: sum(r[part][key] for r in found) / len(found)  # noqa: E731
            print(f"   retrieval over {len(found)} search runs: context recall {mean('context', 'recall'):.0%} "
                  f"MRR {mean('context', 'mrr'):.2f}; candidates recall {mean('candidates', 'recall'):.0%} "
                  f"MRR {mean('candidates', 'mrr'):.2f}")
            # Split the failures: the evidence never reached the model, or it did and the answer still failed.
            failed = [row["score"] for row in scored if row["score"].get("retrieval") and not row["score"]["passed"]]
            lost = sum(s["retrieval"]["context"]["recall"] < 1 for s in failed)
            print(f"   of {len(failed)} failed search runs: {lost} missed expected pages in the context (retrieval), "
                  f"{len(failed) - lost} had them (generation or checks)")
        kinds = defaultdict(list)
        for row in scored:
            kinds[row["kind"]].append(row["score"]["passed"])
        print("   by kind: " + ", ".join(f"{k} {sum(v)}/{len(v)}" for k, v in sorted(kinds.items())))
        for row in group:
            if "error" in row:
                print(f"   {row['id']} run {row['run']}: ERROR {row['error'][:120]}")
            elif not row["score"]["passed"]:
                failed = [name for name, ok in row["score"]["checks"].items() if not ok]
                print(f"   {row['id']} run {row['run']}: failed {failed} missed {row['score']['missed']}")


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", action="append", required=True, help="note dump JSON (files + chunks), one per note")
    ap.add_argument("--provider", action="append", choices=["ollama", "gemini"], required=True)
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default="", help="comma-separated question ids")
    ap.add_argument("--label", default="")
    ap.add_argument("--questions", default=str(QUESTIONS))
    args = ap.parse_args()

    settings = Settings().model_copy(update={"bm25_page_size": 100})  # as AccountIndex
    questions = yaml.safe_load(open(args.questions, encoding="utf-8"))["questions"]
    if args.only:
        wanted = set(args.only.split(","))
        questions = [q for q in questions if q["id"] in wanted]
    notes = {}
    for path in args.dump:
        data = json.load(open(path, encoding="utf-8"))
        store = DumpStore(settings, data)
        for f in data["files"]:
            notes[f["filename"]] = (store, [DocumentMetadata.model_validate(f["document"]) for f in data["files"]])
    embedder = CachedEmbedder(GeminiEmbeddingClient(settings=settings))
    # Same choice as api/main.py: Cohere, then a local cross-encoder, else RRF order.
    if settings.cohere_api_key:
        reranker = CohereReranker(settings=settings)
    elif settings.local_rerank_model:
        reranker = LocalReranker(settings=settings)
    else:
        reranker = NoOpReranker()
    config = {"hybrid_strategy": settings.hybrid_strategy, "vector_weight": settings.hybrid_vector_weight,
              "dynamic_context": settings.dynamic_context, "model_prompt_hints": settings.model_prompt_hints,
              "detect_ollama": settings.detect_ollama, "label": args.label, "rerank_top_n": settings.rerank_top_n, "reranker": type(reranker).__name__,
              "ollama_model": settings.ollama_chat_model, "gemini_model": settings.gemini_chat_model}

    rows = []
    for provider in args.provider:
        graphs = {name: build_graph(settings, provider, store, embedder, reranker) for name, (store, _) in notes.items()}
        for question in questions:
            store, documents = notes[question["doc"]]
            for run in range(1, args.runs + 1):
                row = {**config, "provider": provider, "id": question["id"], "kind": question["kind"], "run": run}
                started = time.time()
                try:
                    result = await graphs[question["doc"]].run(
                        question=question["question"], history=question.get("history", []),
                        filters=SearchFilters(), documents=documents,
                    )
                    sources = [s.model_dump() if hasattr(s, "model_dump") else s for s in result["sources"]]
                    result = {**result, "sources": sources, "claims": [c.model_dump() for c in result["claims"]]}
                    row.update(score=score(question, result), route=result["route"], mode=result["retrieval_mode"],
                               standalone=result["standalone_question"], answer=result["answer"],
                               request_id=result["request_id"], context_pages=result.get("context_pages"))
                except Exception as exc:  # one failing question must not stop the whole run
                    row["error"] = f"{type(exc).__name__}: {exc}"
                row["seconds"] = round(time.time() - started, 1)
                rows.append(row)
                with open(args.out, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                status = "ERROR" if "error" in row else ("pass" if row["score"]["passed"] else "FAIL")
                print(f"{provider} {question['id']} run {run}: {status} {row['seconds']}s", flush=True)
    summarize(rows)


if __name__ == "__main__":
    asyncio.run(main())

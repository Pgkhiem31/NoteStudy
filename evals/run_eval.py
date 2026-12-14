"""Run evals/questions.yaml through the real NoteStudy graph and score each answer.

Chunks come from JSON dumps of the account index (ns_files + ns_chunks rows, with embeddings), so the
run needs no Supabase access; embeddings and chat use the configured Gemini/Ollama clients.
Retrieval follows account mode: BM25 in python mode, vector search ordered like ns_search_vector.

Usage:
  python -m evals.run_eval --dump a.json --dump b.json --provider ollama --provider gemini \
      --runs 2 --out results.jsonl [--only S01,W03] [--label baseline]
  python -m evals.run_eval --report results.jsonl [--report older.jsonl]   # citation table offline, no model calls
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
from graph.service import GraphService
from ingest.models import DocumentMetadata
from retrieval.fusion import ReciprocalRankFusion
from retrieval.gemini_clients import GeminiChatClient, GeminiEmbeddingClient
from retrieval.models import PersistedBM25Chunk, RetrievedChunk, SearchFilters
from retrieval.ollama_client import OllamaChatClient
from retrieval.reranker import CohereReranker, LocalReranker, NoOpReranker
from retrieval.supabase_store import SupabaseBM25Retriever, SupabaseStore, SupabaseVectorRetriever

QUESTIONS = Path(__file__).with_name("questions.yaml")
_VIETNAMESE = set("ăâđêôơưáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ")


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).lower().split())


# Not prose: the source list, "[file, trang 3]" citations (file names keep their own language) and code names
# such as DRAFT or DELIVERY_UNKNOWN, which a Vietnamese answer quotes as they are.
_SOURCES_LIST = re.compile(r"\n\s*(?:Nguồn|Sources)\s*\n.*\Z", re.DOTALL)
_CITATION = re.compile(r"\[[^\[\]]*\b(?:trang|page|pages|slide|mục|section)\b[^\[\]]*\]", re.IGNORECASE)
_CODE_NAME = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b|\b[A-Z]{2,}[0-9]*\b")


def language_of(text: str) -> str:
    """The language of the answer's prose; text with no prose left is judged whole."""
    prose = _CODE_NAME.sub(" ", _CITATION.sub(" ", _SOURCES_LIST.sub("", unicodedata.normalize("NFC", text))))
    letters = [ch for ch in normalize(prose) if ch.isalpha()] or [ch for ch in normalize(text) if ch.isalpha()]
    vietnamese = sum(ch in _VIETNAMESE for ch in letters)
    return "vi" if letters and vietnamese / len(letters) > 0.02 else "en"


def expected_sources(question: dict) -> set[tuple[str | None, int]]:
    """A list describes one file. A mapping specifies required pages for each file in the note."""
    pages = question["pages"]
    if isinstance(pages, dict):
        return {(name, page) for name, numbers in pages.items() for page in numbers}
    return {(question.get("doc"), page) for page in pages}


def retrieval_metrics(question: dict, result: dict) -> dict | None:
    """Did the expected pages reach the model (`context`) or at least the reranked candidates? None when not applicable.

    Recall is the share of expected pages present; rank is the 1-based place of the first expected page (MRR = 1/rank).
    """
    expected = expected_sources(question)
    if not expected or result["route"] != "pdf" or result["retrieval_mode"] != "search" or "context_pages" not in result:
        return None
    metrics = {}
    for name, key in (("context", "context"), ("candidates", "candidate")):
        # One span per chunk, so rank stays the chunk's rank however many pages it covers; older results: one per page.
        spans = result.get(key + "_spans") or [(filename, page, page) for filename, page in result[key + "_pages"]]
        hits = [
            {(doc, page) for doc, page in expected
             if doc in (None, filename) and start <= page <= max(start, end)}
            for filename, start, end in spans
        ]
        rank = next((i for i, hit in enumerate(hits, 1) if hit), None)
        metrics[name] = {"recall": round(len(set().union(*hits)) / len(expected), 3), "rank": rank,
                         "mrr": round(1 / rank, 3) if rank else 0.0}
    return metrics


def cited_pages(sources: list[dict], doc: str | None) -> tuple[set[tuple[str | None, int]], list[str]]:
    """(file, page) of every page the final sources cover, and the sources whose page_end is before page_number."""
    pages, invalid = set(), []
    for source in sources:
        start, end = source["page_number"], source.get("page_end") or source["page_number"]
        if end < start:
            invalid.append(f"{source.get('filename', doc)} {start}-{end}")
            end = start
        pages.update((source.get("filename", doc), page) for page in range(start, end + 1))
    return pages, invalid


def citation_metrics(question: dict, cited: set[tuple[str | None, int]], invalid: list[str] = ()) -> dict | None:
    """How the cited pages match the declared ones; None without declared pages or when the answer should abstain.

    A page is (file, page), so page 8 of another file is never page 8 of the question's document.
    """
    expect = question["expect"]
    if not question["pages"] or expect.get("route") != "pdf" or expect.get("insufficient") is True:
        return None
    doc = question.get("doc")
    expected = expected_sources(question)
    hit = cited & expected
    precision = len(hit) / len(cited) if cited else 0.0
    recall = len(hit) / len(expected)

    def labels(pages):  # this document's pages as numbers, another file's as "file#page"
        return [page if name == doc else f"{name}#{page}" for name, page in sorted(pages, key=lambda p: (p[0] != doc, str(p[0]), p[1]))]

    return {"expected_pages": labels(expected), "cited_pages": labels(cited),
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(2 * precision * recall / (precision + recall), 4) if precision + recall else 0.0,
            "all_expected": expected <= cited, "exact_match": cited == expected,
            "missing_pages": labels(expected - cited), "extra_pages": labels(cited - expected),
            "invalid_ranges": list(invalid)}


def score(question: dict, result: dict) -> dict:
    """Check one answer against the question's expectations; `passed` needs every check to hold."""
    expect = question["expect"]
    answer = normalize(result["answer"])
    hits = [m["idea"] for m in question["must"] if any(re.search(p, answer, re.I) for p in m["any"])]
    missed = [m["idea"] for m in question["must"] if m["idea"] not in hits]
    min_hits = question.get("min_hits", len(question["must"]))
    bad = [p for p in question.get("must_not", []) if re.search(p, answer, re.I)]
    pages = sorted({page for source in result["sources"]
                    for page in range(source["page_number"], (source.get("page_end") or source["page_number"]) + 1)})
    checks = {
        "route": result["route"] == expect["route"],
        "ideas": len(hits) >= min_hits,
        "no_fabrication": not bad,
    }
    if "mode" in expect and expect["route"] == "pdf":
        checks["mode"] = result["retrieval_mode"] == expect["mode"]
    if "language" in expect and result["answer"].strip():
        checks["language"] = language_of(result["answer"]) == expect["language"]
    if expect.get("insufficient") is True:
        checks["abstained"] = result["insufficient_context"] or not result["claims"]
    elif expect.get("insufficient") is False:
        checks["answered"] = not result["insufficient_context"] and bool(result["claims"])
    citation = citation_metrics(question, *cited_pages(result["sources"], question.get("doc")))
    if isinstance(question["pages"], dict):
        checks["cites_all_sources"] = bool(citation and citation["all_expected"])
    elif question["pages"]:
        checks["cites_expected_page"] = bool(set(pages) & set(question["pages"]))
    return {
        "passed": all(checks.values()), "checks": checks, "retrieval": retrieval_metrics(question, result), "idea_score": round(len(hits) / len(question["must"]), 3)
        if question["must"] else None, "hits": hits, "missed": missed, "fabricated": bad, "cited_pages": pages,
        "citation": citation,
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
                              page_number=row["page_number"], chunk_index=row["chunk_index"], content=row["content"],
                              page_end=row.get("page_end"), score=score, source=source)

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
                                   filename=self.files[row["_doc"]]["filename"], page_number=row["page_number"],
                                   page_end=row.get("page_end"), chunk_index=row["chunk_index"], content=row["content"],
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
        steps = defaultdict(list)
        for row in group:
            for node, sec in row.get("timings", {}).items():
                steps[node].append(sec)
        if steps:  # per graph node: median / max seconds over the runs that reached it
            print("   per step (median/max s): " + ", ".join(
                f"{node} {sorted(v)[len(v) // 2]:.1f}/{max(v):.1f}" for node, v in steps.items()))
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


def rescore_citation(row: dict, question: dict) -> dict | None:
    """The row's citation metrics, recomputed offline: from its sources, or for results saved before sources were
    kept, from `score.cited_pages`, which counts every cited page as a page of the question's document."""
    if "sources" in row:
        return citation_metrics(question, *cited_pages(row["sources"], question.get("doc")))
    return citation_metrics(question, {(question.get("doc"), page) for page in row["score"]["cited_pages"]})


def citation_table(rows: list[dict], questions: dict[str, dict]) -> str:
    """Markdown table per document and overall. Citation figures are macro-averages over questions with declared
    pages (each question's runs averaged first); missing/extra pages are summed over runs."""
    def mean(values):
        return f"{sum(values) / len(values):.1%}" if values else "-"

    groups = defaultdict(list)
    for row in rows:
        question = questions.get(row["id"])
        if question:
            groups[question["doc"]].append((row, question))
    lines = ["| Dataset | Câu | Pass | Candidate Recall | Context Recall | Citation Precision | Citation Recall | "
             "Citation F1 | All Expected | Exact Match | Trang thiếu | Trang ngoài chuẩn | Không có nguồn chuẩn | Lỗi |",
             "|" + "---|" * 14]
    for name, group in [*sorted(groups.items()), ("Tổng", [item for g in groups.values() for item in g])]:
        scored = [(row, q) for row, q in group if "score" in row]
        per_question, retrieval, missing, extra, excluded = defaultdict(list), [], 0, 0, set()
        for row, question in scored:
            citation = rescore_citation(row, question)
            if citation is None:
                excluded.add(question["id"])
                continue
            per_question[question["id"]].append(citation)
            missing += len(citation["missing_pages"])
            extra += len(citation["extra_pages"])
            if row["score"].get("retrieval"):
                retrieval.append(row["score"]["retrieval"])

        def macro(key):
            return mean([sum(float(c[key]) for c in runs) / len(runs) for runs in per_question.values()])
        passed = sum(row["score"]["passed"] for row, _ in scored)
        lines.append(f"| {name} | {len(per_question)} | {passed}/{len(scored)} | "
                     f"{mean([r['candidates']['recall'] for r in retrieval])} | {mean([r['context']['recall'] for r in retrieval])} | "
                     f"{macro('precision')} | {macro('recall')} | {macro('f1')} | {macro('all_expected')} | "
                     f"{macro('exact_match')} | {missing} | {extra} | {len(excluded)} | {len(group) - len(scored)} |")
    return "\n".join(lines)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", action="append", help="note dump JSON (files + chunks), one per note")
    ap.add_argument("--provider", action="append", choices=["ollama", "gemini"])
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--out")
    ap.add_argument("--report", action="append", help="print the citation table of a results .jsonl, run nothing")
    ap.add_argument("--only", default="", help="comma-separated question ids")
    ap.add_argument("--label", default="")
    ap.add_argument("--thinking", choices=["on", "off"], help="let the model think before it answers (default: model default)")
    ap.add_argument("--questions", default=str(QUESTIONS))
    args = ap.parse_args()

    questions = yaml.safe_load(open(args.questions, encoding="utf-8"))["questions"]
    if args.report:
        by_id = {q["id"]: q for q in questions}
        for path in args.report:
            rows = [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]
            print(f"\n{path}: {len(rows)} rows\n" + citation_table(rows, by_id))
        return
    if not (args.dump and args.provider and args.out):
        ap.error("--dump, --provider and --out are required unless --report is given")
    settings = Settings().model_copy(update={"bm25_page_size": 100})  # as AccountIndex
    if args.only:
        wanted = set(args.only.split(","))
        questions = [q for q in questions if q["id"] in wanted]
    notes = {}
    for path in args.dump:
        data = json.load(open(path, encoding="utf-8"))
        store = DumpStore(settings, data)
        for f in data["files"]:
            notes[f["filename"]] = (store, [DocumentMetadata.model_validate(f["document"]) for f in data["files"]])
    # Questions about a document with no dump this run are skipped by name, so a run on some notes still works.
    if skipped := sorted({q["doc"] for q in questions} - notes.keys()):
        print("skipped (no dump): " + ", ".join(skipped), flush=True)
    questions = [q for q in questions if q["doc"] in notes]
    for question in questions:
        if isinstance(question["pages"], dict):
            _, documents = notes[question["doc"]]
            missing = question["pages"].keys() - {doc.filename for doc in documents}
            if missing:
                ap.error(f"{question['id']}: include {sorted(missing)} in the same dump as {question['doc']}")
    embedder = CachedEmbedder(GeminiEmbeddingClient(settings=settings))
    # Same choice as api/main.py: Cohere, then a local cross-encoder, else RRF order.
    if settings.cohere_api_key:
        reranker = CohereReranker(settings=settings)
    elif settings.local_rerank_model:
        reranker = LocalReranker(settings=settings)
    else:
        reranker = NoOpReranker()
    config = {"label": args.label, "rerank_top_n": settings.rerank_top_n, "reranker": type(reranker).__name__,
              "ollama_model": settings.ollama_chat_model, "gemini_model": settings.gemini_chat_model,
              "thinking": args.thinking}
    thinking = None if args.thinking is None else args.thinking == "on"

    rows = []
    for provider in args.provider:
        graphs = {name: build_graph(settings, provider, store, embedder, reranker) for name, (store, _) in notes.items()}
        for question in questions:
            store, documents = notes[question["doc"]]
            for run in range(1, args.runs + 1):
                row = {**config, "provider": provider, "id": question["id"], "doc": question["doc"],
                       "kind": question["kind"], "run": run}
                started = time.time()
                timings: dict[str, float] = {}
                try:
                    result = await graphs[question["doc"]].run(
                        question=question["question"], history=question.get("history", []),
                        filters=SearchFilters(), documents=documents, thinking=thinking, timings=timings,
                    )
                    sources = [s.model_dump() if hasattr(s, "model_dump") else s for s in result["sources"]]
                    result = {**result, "sources": sources, "claims": [c.model_dump() for c in result["claims"]]}
                    row.update(score=score(question, result), route=result["route"], mode=result["retrieval_mode"],
                               standalone=result["standalone_question"], answer=result["answer"],
                               request_id=result["request_id"], context_pages=result.get("context_pages"),
                               sources=[{key: source.get(key) for key in ("doc_id", "filename", "page_number", "page_end")}
                                        for source in sources])
                except Exception as exc:  # one failing question must not stop the whole run
                    row["error"] = f"{type(exc).__name__}: {exc}"
                row["seconds"] = round(time.time() - started, 1)
                row["timings"] = timings
                rows.append(row)
                with open(args.out, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                status = "ERROR" if "error" in row else ("pass" if row["score"]["passed"] else "FAIL")
                print(f"{provider} {question['id']} run {run}: {status} {row['seconds']}s", flush=True)
    summarize(rows)
    print("\n" + citation_table(rows, {q["id"]: q for q in questions}))


if __name__ == "__main__":
    asyncio.run(main())

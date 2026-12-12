"""Compare single-PDF BM25 retrieval with PDF_BRIDGE off/on, offline, without LLM calls."""
import argparse
import asyncio
import json
from pathlib import Path
from statistics import mean

import yaml

from ingest.adaptive_chunker import chunk_pages_adaptive, is_contents_page_chunk
from ingest.models import PdfExtractionResult
from ingest.pdf_extractor import extract_pdf_pages
from ingest.tokenizer import VietnameseTokenizer
from retrieval.bm25 import compute_exact_bm25_scores
from retrieval.models import PersistedBM25Chunk


async def measure(doc, questions, bridge):
    chunks = await chunk_pages_adaptive(doc.pages, doc_id="d" * 64, filename="input.pdf", bridge=bridge)
    tok = VietnameseTokenizer()
    corpus = []
    for c in chunks:
        t = tok.tokenize(c.content)
        corpus.append(PersistedBM25Chunk(**c.model_dump(exclude={"term_freqs", "doc_len"}),
                                         term_freqs=t.term_freqs, doc_len=t.doc_len))
    recalls, rr, missing = [], [], {}
    for q in questions:
        if not q.get("pages") or q["expect"].get("mode") != "search":
            continue
        ranked = compute_exact_bm25_scores(query_tokens=tok.tokenize(q["question"]).tokens, corpus=corpus, top_k=20)
        top = [r for r in ranked if not is_contents_page_chunk(r.content)][:8]
        gold = set(q["pages"])
        spans = [{r.page_number, r.page_end} for r in top]
        got = gold.intersection(set().union(*spans))
        recalls.append(len(got) / len(gold))
        rr.append(next((1 / i for i, span in enumerate(spans, 1) if span & gold), 0))
        if got != gold:
            missing[q["id"]] = sorted(gold - got)
    if not recalls:
        raise ValueError("No search question with expected pages")
    return {"bridge": bridge, "pages": len(doc.pages), "chunks": len(chunks),
            "extended_pages": [c.page_number for c in chunks if c.page_end != c.page_number],
            "questions": len(questions), "eligible": len(recalls), "hits": sum(bool(r) for r in recalls),
            "all_pages": recalls.count(1), "recall_at_8": mean(recalls), "mrr_at_8": mean(rr), "misses": missing}


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document", type=Path, help="One PDF or a cached PdfExtractionResult JSON")
    parser.add_argument("yaml", type=Path, help="Single-document questions")
    args = parser.parse_args()
    data = args.document.read_bytes()
    doc = (PdfExtractionResult.model_validate_json(data) if args.document.suffix.lower() == ".json"
           else extract_pdf_pages(data, args.document.name))
    questions = yaml.safe_load(args.yaml.read_text(encoding="utf8"))["questions"]
    if len({q.get("doc") for q in questions}) > 1:
        parser.error("Provide questions for one document only")
    for flag in (False, True):
        print(json.dumps(await measure(doc, questions, flag), ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())

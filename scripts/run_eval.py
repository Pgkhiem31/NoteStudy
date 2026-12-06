"""Send the fixed evaluation questions to a running NoteStudy server and save raw results as JSON.

Usage: python scripts/run_eval.py [--base-url http://127.0.0.1:8000] [--providers gemini ollama] [--out eval.json]
No automatic scoring: compare the output files by hand.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import httpx
import yaml

QUESTIONS = Path(__file__).resolve().parents[1] / "tests" / "eval" / "questions.yaml"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--providers", nargs="+", default=["gemini", "ollama"], choices=["gemini", "ollama"])
    parser.add_argument("--out", type=Path, default=Path(f"eval-{datetime.now():%Y%m%d-%H%M%S}.json"))
    parser.add_argument("--timeout", type=float, default=600.0)
    args = parser.parse_args()

    questions = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))["questions"]
    results = []
    with httpx.Client(base_url=args.base_url, timeout=args.timeout, trust_env=False) as client:
        for provider in args.providers:
            for item in questions:
                row = {**item, "chat_provider": provider}
                try:
                    response = client.post("/ask", json={"question": item["question"], "chat_provider": provider})
                    response.raise_for_status()
                    data = response.json()
                    row.update(
                        route=data["route"], retrieval_mode=data.get("retrieval_mode"),
                        citations=len(data["sources"]), claims=len(data["claims"]),
                        insufficient_context=data["insufficient_context"], answer=data["answer"],
                    )
                except httpx.HTTPError as exc:  # keep going so one failure does not lose the whole run
                    row["error"] = f"{type(exc).__name__}: {exc}"
                results.append(row)
                print(f"{provider} {item['id']}: {row.get('retrieval_mode', row.get('error'))}")

    args.out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(results)} results to {args.out}")


if __name__ == "__main__":
    main()

"""Run the whole test suite and keep the evidence: python tests/record_run.py [--note "why"].

Each run is saved under reports/test-history/<UTC time>_<commit>/ (JUnit XML, full pytest output, frontend check
output, summary.json) and one line is appended to reports/test-history/history.csv.
"""

import argparse
import csv
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "reports" / "test-history"
FIELDS = ["run", "commit", "branch", "dirty", "tests", "failures", "errors", "skipped", "seconds", "frontend", "note"]


def run(command: list[str], cwd: Path = ROOT, shell: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, shell=shell, capture_output=True, text=True, encoding="utf-8", errors="replace")


def git(*args: str) -> str:
    return run(["git", *args]).stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--note", default="")
    parser.add_argument("--no-frontend", action="store_true", help="skip tsc and the Vite build")
    options = parser.parse_args()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    commit = git("rev-parse", "--short", "HEAD")
    folder = HISTORY / f"{stamp}_{commit}"
    folder.mkdir(parents=True)

    pytest = run([sys.executable, "-m", "pytest", "-q", f"--junitxml={folder / 'junit.xml'}"])
    (folder / "pytest.txt").write_text(pytest.stdout + pytest.stderr, encoding="utf-8")
    suite = ET.parse(folder / "junit.xml").getroot()
    suite = suite if suite.tag == "testsuite" else suite[0]

    frontend = "skipped"
    if not options.no_frontend:
        check = run("npx tsc --noEmit && npx vite build", cwd=ROOT / "frontend", shell=True)
        (folder / "frontend.txt").write_text(check.stdout + check.stderr, encoding="utf-8")
        frontend = "pass" if check.returncode == 0 else "fail"

    row = {
        "run": stamp, "commit": commit, "branch": git("branch", "--show-current"),
        "dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
        "tests": suite.get("tests"), "failures": suite.get("failures"), "errors": suite.get("errors"),
        "skipped": suite.get("skipped"), "seconds": suite.get("time"), "frontend": frontend, "note": options.note,
    }
    (folder / "summary.json").write_text(json.dumps(row, ensure_ascii=False, indent=2), encoding="utf-8")
    index = HISTORY / "history.csv"
    fresh = not index.exists()
    with index.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, FIELDS)
        if fresh:
            writer.writeheader()
        writer.writerow(row)
    print(json.dumps(row))
    return 0 if pytest.returncode == 0 and frontend != "fail" else 1


if __name__ == "__main__":
    raise SystemExit(main())

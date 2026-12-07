"""Replace English names in excerpts with their official Vietnamese names, from prompts/glossary.yaml."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

_GLOSSARY = Path(__file__).resolve().parent.parent / "prompts" / "glossary.yaml"


@lru_cache(maxsize=1)
def _glossary() -> tuple[re.Pattern[str] | None, dict[str, str]]:
    terms = (yaml.safe_load(_GLOSSARY.read_text(encoding="utf-8")) or {}).get("terms") or []
    names: dict[str, str] = {}
    for term in terms:
        for spelling in term["en"]:
            names[" ".join(spelling.casefold().split())] = term["vi"]
    if not names:
        return None, names
    # Longest first, so "Hanoi University of Science and Technology" wins over "University of Science".
    spellings = sorted(names, key=len, reverse=True)
    pattern = r"(?<!\w)(?:" + "|".join(r"\s+".join(map(re.escape, s.split())) for s in spellings) + r")(?!\w)"
    return re.compile(pattern, re.IGNORECASE), names


def vietnamese_names(text: str) -> str:
    """Write each English name the glossary knows as its Vietnamese name.

    The name is replaced, not annotated: a small model restates an added note as a fact of the document.
    """
    pattern, names = _glossary()
    if pattern is None:
        return text
    return pattern.sub(lambda match: names[" ".join(match.group(0).casefold().split())], text)

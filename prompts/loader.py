"""Prompt template loader with caching."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

_PROMPTS_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=16)
def load_prompt(name: str) -> str:
    """Load a UTF-8 prompt template by stem name from the prompts directory."""
    safe_name = Path(name).name
    path = _PROMPTS_DIR / f"{safe_name}.md"
    if not path.is_file():
        raise FileNotFoundError(f"Prompt template not found: {safe_name}")
    return path.read_text(encoding="utf-8").strip()

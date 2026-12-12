"""Prompt template loader with caching."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

_PROMPTS_DIR = Path(__file__).resolve().parent


def _profile_path(name: str, profile: str | None) -> Path | None:
    """`<name>.<profile>.md`, a provider's own version of a prompt, when that file exists."""
    if not profile:
        return None
    path = _PROMPTS_DIR / f"{Path(name).name}.{Path(profile).name}.md"
    return path if path.is_file() else None


@lru_cache(maxsize=32)
def load_prompt(name: str, profile: str | None = None) -> str:
    """Load a UTF-8 prompt template by stem name; a provider's own version wins over the shared one."""
    safe_name = Path(name).name
    path = _profile_path(safe_name, profile) or _PROMPTS_DIR / f"{safe_name}.md"
    if not path.is_file():
        raise FileNotFoundError(f"Prompt template not found: {safe_name}")
    return path.read_text(encoding="utf-8").strip()

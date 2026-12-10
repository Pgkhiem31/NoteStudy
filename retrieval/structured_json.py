"""JSON from a model that writes LaTeX with single backslashes."""

from __future__ import annotations

import re

# A backslash that starts no JSON escape: "\sqrt", "\sum", "\alpha", "\le" made the whole answer unreadable.
_INVALID = re.compile(r'(?<!\\)((?:\\\\)*)\\(?!["\\/bfnrt]|u[0-9a-fA-F]{4})')
# Escapes JSON accepts but a model meant as LaTeX: "\frac" read as a form feed and "rac", "\theta" as a tab.
# A real form feed, backspace, tab or carriage return is never followed by two lowercase letters in answers.
_LATEX_LOOKALIKE = re.compile(r"(?<!\\)((?:\\\\)*)\\([bfrt])(?=[a-z]{2}|o(?![a-zA-Z]))")  # \to has one letter
# "\n" is a real line break far more often; only these LaTeX commands start with it.
_LATEX_N = re.compile(r"(?<!\\)((?:\\\\)*)\\(n(?:eq|abla|ot|eg|exists|leq|geq|mid|parallel|subseteq|cong|sim|ewline|u|i)"
                      r"(?![a-zA-Z]))")


def repair_latex_escapes(text: str) -> str:
    """Raw JSON with each LaTeX backslash doubled, so it parses and the formula survives."""
    text = _INVALID.sub(r"\1\\\\", text)
    text = _LATEX_LOOKALIKE.sub(r"\1\\\\\2", text)
    return _LATEX_N.sub(r"\1\\\\\2", text)

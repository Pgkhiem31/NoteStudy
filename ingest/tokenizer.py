"""Vietnamese-aware text tokenizer for persisted BM25 indexing and querying."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

_TOKEN_PATTERN = re.compile(r"[^\W_]+", flags=re.UNICODE)


@dataclass(frozen=True)
class TokenizedText:
    """Token sequence and term statistics for BM25 persistence and scoring."""

    tokens: list[str]
    term_freqs: dict[str, int]
    doc_len: int


def _fold_vietnamese_accents(text: str) -> str:
    """Fold Vietnamese diacritics (including đ -> d) while returning NFC output."""
    replaced = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", replaced)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", stripped)


class VietnameseTokenizer:
    """Unicode NFC + casefold Vietnamese tokenizer with optional accent folding and bigrams."""

    def __init__(
        self,
        *,
        fold_accents: bool = False,
        include_bigrams: bool = False,
    ) -> None:
        self.fold_accents = fold_accents
        self.include_bigrams = include_bigrams

    def normalize(self, text: str) -> str:
        """Normalize text with Unicode NFC, casefold, and optional accent folding."""
        normalized = unicodedata.normalize("NFC", text or "").casefold()
        if self.fold_accents:
            normalized = _fold_vietnamese_accents(normalized)
        return normalized

    def tokenize(self, text: str) -> TokenizedText:
        """Tokenize text into unigrams (and optional bigrams) with term frequency counts."""
        normalized = self.normalize(text)
        unigrams = _TOKEN_PATTERN.findall(normalized)
        tokens = list(unigrams)

        if self.include_bigrams and len(unigrams) >= 2:
            for idx in range(len(unigrams) - 1):
                tokens.append(f"{unigrams[idx]}_{unigrams[idx + 1]}")

        counts = dict(Counter(tokens))
        return TokenizedText(
            tokens=tokens,
            term_freqs=counts,
            doc_len=len(tokens),
        )

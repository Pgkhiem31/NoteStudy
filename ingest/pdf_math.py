"""Formulas in PDF pages as LaTeX, rebuilt from the position, size and font of each piece of text.

pypdf's text loses the layout of a formula: x² reads "x2", x₀ reads "x0" and the limit under "lim" moves to its
own line. Exponents, indices and limits are set in a smaller font above or below the line, so each such piece
becomes ^{…} or _{…}; pieces set in a math font (TeX's CMMI/CMSY/CMEX, Cambria Math…) are wrapped in $…$.
A page without a math font keeps pypdf's text unchanged.

Not rebuilt: a displayed fraction sets its numerator and denominator in the normal size, and pypdf joins the
denominator of one fraction with the numerator of the next, so their order is kept as pypdf reads it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_MATH_FONT = re.compile(r"^(?:CMMI|CMSY|CMEX|CMBSY|MSBM|MSAM|EUFM|EUSM|RSFS|TXMI|TXSY|TXEX|PXMI|PXSY|PXEX|LMMATH)"
                        r"|MATH|^SYMBOL", re.IGNORECASE)
_BLACKBOARD = re.compile(r"^MSBM", re.IGNORECASE)
# Upright TeX fonts set both prose and the digits, brackets and "lim" of a formula.
_NEUTRAL_FONT = re.compile(r"^(?:CMR|CMBX|LMROMAN)", re.IGNORECASE)
_OPERATORS = ("lim", "sin", "cos", "tan", "cot", "sec", "csc", "ln", "log", "exp", "max", "min", "sup", "inf", "det",
              "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh", "gcd")
_OPERATOR = re.compile(r"\b(" + "|".join(sorted(_OPERATORS, key=len, reverse=True)) + r")\b")
_MATH_WORDS = set(_OPERATORS) | {"dx", "dy", "dz", "dt", "dA", "dV", "mod"}
_ESCAPE = {"{": r"\{", "}": r"\}", "\\": r"\backslash ", "#": r"\#", "%": r"\%", "&": r"\&", "$": r"\$", "_": r"\_",
           "^": r"\^{}", "∆": r"\Delta "}
_SCRIPT_RATIO = 0.85  # TeX sets scripts at 70-75% of the text size (7 or 8 pt beside 10 or 11 pt)
_BIG_FONT = re.compile(r"^(?:CMEX|TXEX|PXEX)", re.IGNORECASE)
_BIG = re.compile(r"[∑∏∐∫∬∭∮⋃⋂⋁⋀]")
_BIG_COMMANDS = {"∑": r"\sum", "∏": r"\prod", "∐": r"\coprod", "∫": r"\int", "∬": r"\iint", "∭": r"\iiint",
                 "∮": r"\oint", "⋃": r"\bigcup", "⋂": r"\bigcap", "⋁": r"\bigvee", "⋀": r"\bigwedge"}
_GLYPH_BEFORE = re.compile(r"[\w)\]}|′'∑∏∫∮⋃⋂]\s*$")


@dataclass
class Piece:
    text: str
    x: float
    y: float
    size: float
    font: str


@dataclass
class _Script:
    kind: str  # "up", "down", or "frac" once a numerator is read and its denominator follows
    parts: list[str] = field(default_factory=list)
    numerator: str = ""


def page_pieces(page) -> tuple[str, list[Piece]]:
    """pypdf's text of the page, and the pieces it was joined from with their place, size and font."""
    pieces: list[Piece] = []

    def visit(text, cm, tm, font, size):
        a, b, c, d = cm[:4]
        x, y = tm[4] * a + tm[5] * c + cm[4], tm[4] * b + tm[5] * d + cm[5]
        scale = abs(tm[3] * d) or abs(tm[0] * a) or 1
        name = str((font or {}).get("/BaseFont", "")).lstrip("/").split("+")[-1]
        pieces.append(Piece(text, x, y, size * scale, name))

    return page.extract_text(visitor_text=visit), pieces


def _kind(piece: Piece) -> str:
    if _MATH_FONT.search(piece.font):
        return "math"
    words = re.findall(r"[^\W\d_]{2,}", piece.text)
    if _NEUTRAL_FONT.match(piece.font) and all(word in _MATH_WORDS for word in words):
        return "neutral"
    return "text"


def _latex(piece: Piece) -> str:
    # Private-use characters are pieces of tall brackets a font gives no meaning: KaTeX cannot draw them.
    text = "".join(_ESCAPE.get(char, char) for char in piece.text if not "\ue000" <= char <= "\uf8ff")
    text = _OPERATOR.sub(r"\\\1 ", text)
    return rf"\mathbb{{{text.strip()}}}" if _BLACKBOARD.match(piece.font) and text.strip() else text


def text_with_pdf_math(text: str, pieces: list[Piece]) -> str:
    """The page text with formulas as $…$ LaTeX; unchanged when the page sets nothing in a math font."""
    if "".join(piece.text for piece in pieces) != text or not any(
            piece.text.strip() and _MATH_FONT.search(piece.font) for piece in pieces):
        return text

    limits = _operator_limits(pieces)
    taken = {index for lower, upper in limits.values() for index in lower + upper}
    out: list[str] = []      # finished text
    run: list[str] = []      # the formula being read, without its $
    run_has_math = False
    breaks: list[str] = []   # line breaks pypdf put before the next piece; kept or dropped when it comes
    base: Piece | None = None  # last full-size piece of the line: scripts sit above or below it
    script: _Script | None = None
    held: list[str] = []     # big operators with their limits, placed once the line they belong to is known

    def close_script() -> None:
        nonlocal script
        if script:
            body = "".join(script.parts).strip()
            run.append(rf"\frac{{{script.numerator}}}{{{body}}}" if script.kind == "frac"
                       else ("^{" if script.kind == "up" else "_{") + body + "}")
            script = None

    def close_run() -> None:
        nonlocal run_has_math
        close_script()
        formula = "".join(run)
        if run_has_math and formula.strip():
            lead, core, trail = re.fullmatch(r"(\s*)(.*?)(\s*)", formula, re.DOTALL).groups()
            out.append(f"{lead}${core}${trail}")
        else:
            out.append(formula)
        run.clear()
        run_has_math = False

    def place(piece: Piece, tolerance: float) -> None:
        """Keeps pypdf's line breaks before the piece only when it starts another line; then places held operators."""
        nonlocal run_has_math
        if breaks:
            if base is not None and abs(piece.y - base.y) < tolerance * base.size:
                breaks.clear()
            else:
                close_run()
                out.append("\n")
                breaks.clear()
        if held:
            run.extend(held)
            held.clear()
            run_has_math = True

    for index, piece in enumerate(pieces):
        if not piece.text or index in taken:
            continue
        if not piece.text.strip():
            breaks.append(piece.text)
            continue
        kind = _kind(piece)
        if index in limits:  # ∑, ∫…: TeX places the glyph by its top, so its height says nothing about the line
            close_script()
            lower, upper = limits[index]
            held.append(_big_operator(piece.text) + _limit("_", lower, pieces) + _limit("^", upper, pieces) + " ")
            continue
        rise = piece.y - base.y if base else 0.0
        if (kind != "text" and base is not None and not held and piece.size < _SCRIPT_RATIO * base.size
                and 0.1 * base.size < abs(rise) < 1.6 * base.size):
            breaks.clear()  # "lim\n(x,y)→(a,b)\n": the limit belongs to the line of "lim"
            direction = "up" if rise > 0 else "down"
            if script and script.kind == "up" and direction == "down" and not _GLYPH_BEFORE.search("".join(run)):
                script = _Script("frac", numerator="".join(script.parts).strip())  # stacked with nothing to raise
            elif script and script.kind != direction and script.kind != "frac":
                close_script()
            if script is None:
                script = _Script(direction)
            script.parts.append(_latex(piece))
            run_has_math = True
            continue

        close_script()
        big_glyph = _BIG_FONT.match(piece.font) is not None  # a tall bracket: placed by its top too
        place(piece, 1.5 if big_glyph else 0.2)
        if kind == "text":
            close_run()
            out.append(piece.text)
        else:
            run.append(_latex(piece))
            run_has_math = run_has_math or kind == "math"
            if piece.text.endswith("\n"):
                close_run()
        if not big_glyph:
            base = None if piece.text.endswith("\n") else piece
    if held:
        run.extend(held)
        run_has_math = True
    close_run()
    out.extend(breaks[:1])
    return "".join(out)


def _big_operator(text: str) -> str:
    latex = re.sub(r"∫\s*∫\s*∫", r"\\iiint", re.sub(r"∫\s*∫(?!\s*∫)", r"\\iint", text.strip()))
    return "".join(_BIG_COMMANDS.get(char, char) for char in latex)


def _limit(mark: str, indexes: list[int], pieces: list[Piece]) -> str:
    body = "".join(_latex(pieces[index]) for index in indexes).strip()
    return f"{mark}{{{body}}}" if body else ""


def _operator_limits(pieces: list[Piece]) -> dict[int, tuple[list[int], list[int]]]:
    """For each ∑, ∫… glyph, the small pieces set right above it (just before it in the text) and below it (just after)."""
    found: dict[int, tuple[list[int], list[int]]] = {}
    for index, op in enumerate(pieces):
        if not (_BIG_FONT.match(op.font) and _BIG.search(op.text)):
            continue
        width = max(1, len(op.text.strip())) * op.size

        def near(piece: Piece) -> bool:
            return (bool(piece.text.strip()) and piece.size < _SCRIPT_RATIO * op.size
                    and op.x - op.size <= piece.x <= op.x + width + op.size and abs(piece.y - op.y) < 3 * op.size)

        upper, lower = [], []
        at = index - 1
        while at >= 0 and (not pieces[at].text.strip() or (near(pieces[at]) and pieces[at].y > op.y - 0.2 * op.size)):
            if pieces[at].text.strip():
                upper.insert(0, at)
            at -= 1
        at = index + 1
        while at < len(pieces) and (not pieces[at].text.strip() or (near(pieces[at]) and pieces[at].y < op.y - 0.5 * op.size)):
            if pieces[at].text.strip():
                lower.append(at)
            at += 1
        found[index] = (lower, upper)
    return found

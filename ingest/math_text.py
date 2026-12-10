"""Equations in Word and PowerPoint files as LaTeX text, so search, answers and the page can use them.

Office stores an equation as OMML (`m:oMath`). Its text without structure loses the meaning: "b2-4ac" for
b² − 4ac and "a+bc" for (a+b)/c. Each OMML element becomes its LaTeX form instead: `$...$` inside a
sentence and `$$...$$` for an equation on its own line, which the answer page draws with KaTeX.
"""

from __future__ import annotations

import re
import unicodedata

M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
OMATH, OMATH_PARA = M + "oMath", M + "oMathPara"

_ESCAPES = {"\\": r"\backslash ", "{": r"\{", "}": r"\}", "#": r"\#", "%": r"\%", "&": r"\&", "$": r"\$",
            "_": r"\_", "^": r"\^{}", "~": r"\sim "}
_NARY = {"∑": r"\sum", "∏": r"\prod", "∐": r"\coprod", "∫": r"\int", "∬": r"\iint", "∭": r"\iiint", "∮": r"\oint",
         "⋃": r"\bigcup", "⋂": r"\bigcap", "⋁": r"\bigvee", "⋀": r"\bigwedge"}
_ACCENTS = {"̂": r"\hat", "̃": r"\tilde", "̄": r"\bar", "̅": r"\overline", "̇": r"\dot",
            "̈": r"\ddot", "⃗": r"\vec", "̌": r"\check", "́": r"\acute", "̀": r"\grave"}
_FENCES = {"(": "(", ")": ")", "[": "[", "]": "]", "{": r"\{", "}": r"\}", "|": "|", "‖": r"\|", "⟨": r"\langle",
           "⟩": r"\rangle", "⌊": r"\lfloor", "⌋": r"\rfloor", "⌈": r"\lceil", "⌉": r"\rceil", "": "."}
_MATH_LETTER = re.compile("[\U0001D400-\U0001D7FFℎ]")


def plain_math_letters(text: str) -> str:
    """𝑥, 𝐀 and ℎ from math fonts read as x, A and h, so a formula copied from a PDF matches the question."""
    return _MATH_LETTER.sub(lambda match: unicodedata.normalize("NFKC", match.group()), text)


def _prop(element, path: str, default: str | None = None) -> str | None:
    """The m:val of a property such as "m:dPr/m:begChr"; an empty value is kept (an invisible fence)."""
    found = element.find(path.replace("m:", M))
    return default if found is None else found.get(M + "val", default)


def _child(element, name: str):
    return element.find(M + name)


def _arg(element, name: str) -> str:
    found = _child(element, name)
    return "" if found is None else _latex(found)


def _text(run) -> str:
    text = plain_math_letters("".join(t.text or "" for t in run.iter(M + "t")))
    return "".join(_ESCAPES.get(char, char) for char in text)


def _latex(element) -> str:
    """LaTeX for one OMML element and everything inside it."""
    tag = element.tag
    if tag == M + "r":
        return _text(element)
    if tag == M + "f":
        num, den = _arg(element, "num"), _arg(element, "den")
        kind = _prop(element, "m:fPr/m:type", "bar")
        return f"{num}/{den}" if kind == "lin" else rf"\binom{{{num}}}{{{den}}}" if kind == "noBar" else rf"\frac{{{num}}}{{{den}}}"
    if tag == M + "sSup":
        return f"{{{_arg(element, 'e')}}}^{{{_arg(element, 'sup')}}}"
    if tag == M + "sSub":
        return f"{{{_arg(element, 'e')}}}_{{{_arg(element, 'sub')}}}"
    if tag == M + "sSubSup":
        return f"{{{_arg(element, 'e')}}}_{{{_arg(element, 'sub')}}}^{{{_arg(element, 'sup')}}}"
    if tag == M + "sPre":
        return f"{{}}_{{{_arg(element, 'sub')}}}^{{{_arg(element, 'sup')}}}{{{_arg(element, 'e')}}}"
    if tag == M + "rad":
        degree = "" if _prop(element, "m:radPr/m:degHide") in ("1", "on", "true") else _arg(element, "deg")
        return (rf"\sqrt[{degree}]" if degree else r"\sqrt") + f"{{{_arg(element, 'e')}}}"
    if tag == M + "nary":
        symbol = _prop(element, "m:naryPr/m:chr", "∫")
        command = _NARY.get(symbol, symbol)
        limits = "" if _prop(element, "m:naryPr/m:subHide") in ("1", "on", "true") else f"_{{{_arg(element, 'sub')}}}"
        limits += "" if _prop(element, "m:naryPr/m:supHide") in ("1", "on", "true") else f"^{{{_arg(element, 'sup')}}}"
        return f"{command}{limits.replace('_{}', '').replace('^{}', '')} {_arg(element, 'e')}"
    if tag == M + "d":
        begin, end = (_prop(element, "m:dPr/m:begChr", "("), _prop(element, "m:dPr/m:endChr", ")"))
        begin, end = _FENCES.get(begin, begin), _FENCES.get(end, end)
        separator = _prop(element, "m:dPr/m:sepChr", "|")
        parts = [_latex(part) for part in element.findall(M + "e")]
        return rf"\left{begin} {(' ' + _FENCES.get(separator, separator) + ' ').join(parts)} \right{end}"
    if tag == M + "func":
        return rf"\operatorname{{{_arg(element, 'fName')}}} {_arg(element, 'e')}"
    if tag == M + "limLow":
        return f"{{{_arg(element, 'e')}}}_{{{_arg(element, 'lim')}}}"
    if tag == M + "limUpp":
        return f"{{{_arg(element, 'e')}}}^{{{_arg(element, 'lim')}}}"
    if tag == M + "acc":
        accent = _ACCENTS.get(_prop(element, "m:accPr/m:chr", "\u0302"), r"\hat")  # Python 3.10: no "\\" in f-strings
        return accent + f"{{{_arg(element, 'e')}}}"
    if tag == M + "bar":
        position = _prop(element, "m:barPr/m:pos", "bot")
        return (r"\overline" if position == "top" else r"\underline") + f"{{{_arg(element, 'e')}}}"
    if tag == M + "groupChr":
        below = _prop(element, "m:groupChrPr/m:pos", "bot") == "bot"
        return (r"\underbrace" if below else r"\overbrace") + f"{{{_arg(element, 'e')}}}"
    if tag == M + "eqArr":
        return r"\begin{aligned}" + r" \\ ".join(_latex(row) for row in element.findall(M + "e")) + r"\end{aligned}"
    if tag == M + "m":
        rows = [" & ".join(_latex(cell) for cell in row.findall(M + "e")) for row in element.findall(M + "mr")]
        return r"\begin{matrix}" + r" \\ ".join(rows) + r"\end{matrix}"
    if tag.endswith("Pr") or tag in (M + "ctrlPr", M + "phant"):  # properties and invisible spacing hold no math
        return ""
    return "".join(_latex(child) for child in element)


def omml_latex(element) -> str:
    """LaTeX of an m:oMath or m:oMathPara, with spacing tidied."""
    math = [element] if element.tag == OMATH else element.findall(OMATH)
    return re.sub(r"\s+", " ", r" \\ ".join(_latex(part) for part in math)).strip()


def has_math(element) -> bool:
    return next(element.iter(OMATH), None) is not None


def text_with_math(element) -> str:
    """Text of a Word or slide paragraph in reading order, with each equation as $...$ or, alone, $$...$$."""
    parts: list[str] = []

    def walk(node) -> None:
        for child in node:
            tag = child.tag
            if not isinstance(tag, str) or tag in (_W + "del", _W + "instrText", _W + "delText", _MC + "Fallback"):
                continue  # deleted tracked changes, field codes and picture fallbacks are not the text
            if tag == OMATH_PARA:
                parts.append(f"\n$${omml_latex(child)}$$\n")
            elif tag == OMATH:
                parts.append(f"${omml_latex(child)}$")
            elif tag in (_W + "t", _A + "t"):
                parts.append(child.text or "")
            elif tag == _W + "tab":
                parts.append("\t")
            elif tag in (_W + "br", _W + "cr", _A + "br"):
                parts.append("\n")
            else:
                walk(child)

    walk(element)
    return "".join(parts).strip()

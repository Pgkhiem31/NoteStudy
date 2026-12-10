"""Formulas in math files: read from Word and PowerPoint, kept through chunking, answers and citation checks."""

import json
from io import BytesIO

import pytest
from docx import Document
from lxml import etree
from pptx import Presentation
from pptx.util import Inches

from graph.builder import _has_english_prose
from graph.citations import missing_figures
from ingest.adaptive_chunker import chunk_pages_adaptive
from ingest.document_extractor import extract_document
from ingest.models import ExtractedPage
from ingest.pdf_extractor import normalize_page_text
from ingest.pdf_math import Piece, text_with_pdf_math
from retrieval.structured_json import repair_latex_escapes

M = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def _r(text):
    return f"<m:r><m:t>{text}</m:t></m:r>"


def _math(xml, para=False):
    math = f'<m:oMath xmlns:m="{M}">{xml}</m:oMath>'
    return etree.fromstring(f'<m:oMathPara xmlns:m="{M}">{math}</m:oMathPara>' if para else math)


QUADRATIC = (_r("x=") + "<m:f><m:num>" + _r("-b±") + '<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/><m:e>'
             + "<m:sSup><m:e>" + _r("b") + "</m:e><m:sup>" + _r("2") + "</m:sup></m:sSup>" + _r("-4ac")
             + "</m:e></m:rad></m:num><m:den>" + _r("2a") + "</m:den></m:f>")
SUM = ('<m:nary><m:naryPr><m:chr m:val="∑"/></m:naryPr><m:sub>' + _r("i=1") + "</m:sub><m:sup>" + _r("n")
       + "</m:sup><m:e>" + _r("i") + "</m:e></m:nary>" + _r("=") + '<m:d><m:dPr><m:begChr m:val="|"/>'
       + '<m:endChr m:val="|"/></m:dPr><m:e>' + _r("x") + "</m:e></m:d>")


def _saved(document) -> bytes:
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def test_word_equations_are_read_as_latex_in_reading_order():
    word = Document()
    sentence = word.add_paragraph("Nghiệm là ")
    sentence._p.append(_math(QUADRATIC))
    sentence.add_run(" với a khác 0.")
    word.add_paragraph()._p.append(_math(SUM, para=True))
    word.add_paragraph("Đoạn không có công thức.")
    text = "\n".join(page.text for page in extract_document(_saved(word), "toan.docx").pages)
    # python-docx's text dropped both equations: the sentence read "Nghiệm là  với a khác 0."
    assert r"Nghiệm là $x=\frac{-b±\sqrt{{b}^{2}-4ac}}{2a}$ với a khác 0." in text
    assert r"$$\sum_{i=1}^{n} i=\left| x \right|$$" in text and "Đoạn không có công thức." in text


def test_a_slide_text_box_holding_an_equation_is_not_lost():
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = "Định lý Pythagoras"
    box = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(1))
    box.text_frame.text = "Trong tam giác vuông:"
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    paragraph = etree.fromstring(f'<a:p xmlns:a="{a}" xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main">'
                                 f"<a14:m>{etree.tostring(_math(SUM, para=True)).decode()}</a14:m></a:p>")
    box.text_frame._txBody.append(paragraph)
    # PowerPoint saves such a box inside mc:AlternateContent, with a picture as the fallback.
    mc = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    tree, shape = box._element.getparent(), box._element
    alternate = etree.SubElement(tree, f"{{{mc}}}AlternateContent")
    choice = etree.SubElement(alternate, f"{{{mc}}}Choice", Requires="a14")
    etree.SubElement(alternate, f"{{{mc}}}Fallback")
    tree.remove(shape)
    choice.append(shape)
    text = extract_document(_saved(deck), "toan.pptx").pages[0].text
    assert "Trong tam giác vuông:" in text and r"$$\sum_{i=1}^{n} i=\left| x \right|$$" in text


def test_math_font_letters_from_pdfs_read_as_plain_letters():
    assert normalize_page_text("Hàm 𝑓(𝑥) = 𝐴𝑥 + ℎ") == "Hàm f(x) = Ax + h"


async def test_a_formula_with_bars_is_prose_not_a_table():
    page = ExtractedPage(page_number=1, text="Bất đẳng thức tam giác:\n$$\\left| a+b \\right| \\le |a| + |b|$$\nLuôn đúng.")
    chunks = await chunk_pages_adaptive([page], doc_id="d", filename="toan.docx", chunk_size=800, chunk_overlap=0)
    assert [chunk.chunk_strategy for chunk in chunks] == ["recursive"]
    assert r"$$\left| a+b \right| \le |a| + |b|$$" in chunks[0].content


@pytest.mark.parametrize(("raw", "expected"), [
    # Single backslashes: "\s" is not a JSON escape, so the whole answer failed to parse.
    (r'{"t": "$x=\frac{-b\pm\sqrt{\Delta}}{2a}$"}', r"$x=\frac{-b\pm\sqrt{\Delta}}{2a}$"),
    (r'{"t": "$\theta \to 0$, $a \neq b$, $\beta \le 1$"}', r"$\theta \to 0$, $a \neq b$, $\beta \le 1$"),
    # Text the model escaped correctly, and real line breaks, are left alone.
    (r'{"t": "$\\frac{1}{2}$\nEm \"trích\"\tá"}', '$\\frac{1}{2}$\nEm "trích"\tá'),
])
def test_latex_in_model_json_is_read_as_written(raw, expected):
    assert json.loads(repair_latex_escapes(raw))["t"] == expected


def test_formulas_are_not_dates_or_english_prose():
    evidence = r"Xác suất là $\frac{1}{2}$ khi đồng xu cân đối."
    assert missing_figures(r"Xác suất bằng $1/2$.", evidence) == []  # a fraction, not the 1st of February
    assert not _has_english_prose(r"Ta có $\frac{\partial f}{\partial x} = \lim_{h \to 0} \frac{f(x+h) - f(x)}{h}$")


def _pdf_math(pieces):
    return text_with_pdf_math("".join(piece.text for piece in pieces), pieces)


@pytest.mark.parametrize("pieces, expected", [
    # A smaller piece raised above the line is a power.
    ([Piece("Ta có ", 100, 500, 11, "VNSS1095"), Piece("x", 130, 500, 11, "CMMI10"),
      Piece("2", 136, 504, 8, "CMR8"), Piece(" + 1 = 0", 141, 500, 11, "CMR10")],
     "Ta có $x^{2} + 1 = 0$"),
    # The limit under "lim" sits on its own line in the text and comes back as a subscript.
    ([Piece("Nếu ", 80, 500, 11, "VNSS1095"), Piece("lim", 100, 500, 11, "CMR10"), Piece("\n", 0, 0, 11, ""),
      Piece("(x,y)→(a,b)", 98, 493, 8, "CMMI8"), Piece("\n", 0, 0, 11, ""),
      Piece("f", 125, 500, 11, "CMMI10"), Piece(" = L", 130, 500, 11, "CMR10")],
     "Nếu $\\lim _{(x,y)→(a,b)}f = L$"),
    # The upper limit of a sum comes before the glyph in the stream, the lower one after it.
    ([Piece("V ≈ ", 80, 500, 11, "CMMI10"), Piece("m", 104, 516, 8, "CMMI8"), Piece("∑", 100, 511, 11, "CMEX10"),
      Piece("i=1", 101, 490, 8, "CMMI8"), Piece("a", 115, 500, 11, "CMMI10"), Piece("i", 120, 498, 8, "CMMI8")],
     "$V ≈ \\sum_{i=1}^{m} a_{i}$"),
    # Without a math font the page text stays exactly as pypdf read it.
    ([Piece("Chương 1 không có công thức", 100, 500, 11, "VNSS1095")], "Chương 1 không có công thức"),
])
def test_pdf_formulas_are_rebuilt_as_latex(pieces, expected):
    assert _pdf_math(pieces) == expected


def test_pdf_text_is_kept_when_the_pieces_do_not_match_it():
    pieces = [Piece("x", 130, 500, 11, "CMMI10"), Piece("2", 136, 504, 8, "CMR8")]
    assert text_with_pdf_math("x2 khác", pieces) == "x2 khác"

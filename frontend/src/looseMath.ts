// A model sometimes writes LaTeX without its $…$: "lim_{(x,y)→(a,b)} f(x,y) = L" or "Σ_{i=1}^m f(x_i)".
// Each such stretch is wrapped in $…$ so KaTeX draws it; text that already has a $ is left as written.

const OPERATORS = "lim|sin|cos|tan|cot|ln|log|exp|max|min|sup|inf|det|arcsin|arccos|arctan";
// A token that is certainly a formula: a script with braces, a LaTeX command, or a symbol only formulas use.
const STRONG = /[_^]\{|[_^][\w(]|\\[a-zA-Z]+|[∑∫∬∮∂∞≤≥≠≈∈∉⊂∪∩∀∃√∇]|[Σ∏][_^]/;
// Vietnamese and other non-ASCII letters, except Greek and the formula symbols, belong to prose.
const PROSE_LETTER = /[À-ɏḀ-ỿ]/;

const MATH_WORD = new RegExp(`^(?:${OPERATORS}|d[a-zA-Z])$`);
// A word on its own (plain letters) must be an operator or a d-word to count; inside a formula
// token such as "f(x∗ij," short letter runs are indexes, and only runs of three or more are prose.
const PLAIN_WORD = /^[(]?[A-Za-z]+[)]?[.,;:!?]*$/;
// snake_case names from code ("file_name", "max_val", also in brackets as "(frame file_start)."): a part of
// three or more letters that is no operator.
const CODE_NAME = /^[("'[]?[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+[)"'\]]?[.,;:!?]*$/;

function mathy(token: string) {
  if (PROSE_LETTER.test(token)) return false;
  if (CODE_NAME.test(token)) {
    return token.split(/[_.,;:!?()"'[\]]/).every((part) => part.length < 3 || MATH_WORD.test(part));
  }
  if (STRONG.test(token)) return true;
  const words = token.match(PLAIN_WORD.test(token) ? /[A-Za-z]{2,}/g : /[A-Za-z]{3,}/g) ?? [];
  return words.every((word) => MATH_WORD.test(word));
}

function toLatex(formula: string) {
  return formula
    .replace(new RegExp(`(?<![\\\\A-Za-z])(${OPERATORS})(?![A-Za-z])`, "g"), "\\$1")
    .replace(/Σ(?=[_^])/g, "\\sum").replace(/∏(?=[_^])/g, "\\prod");
}

export function wrapLooseMath(text: string) {
  if (text.includes("$") || !STRONG.test(text)) return text;
  const tokens = text.split(/(\s+)/);  // words at even indexes, the spaces between them at odd ones
  const keep = tokens.map((token, index) => index % 2 === 0 && token !== "" && mathy(token));
  // The name on the left of "=" ("fave = 1/A(D) ∫∫_D …") belongs to the formula when it is a plain ASCII name.
  for (let index = 2; index < tokens.length; index += 2) {
    if (keep[index] && !keep[index - 2] && /^[=≈≤≥<>]/.test(tokens[index])
      && /^[A-Za-z][A-Za-z0-9]*$/.test(tokens[index - 2])) keep[index - 2] = true;
  }
  const result: string[] = [];
  for (let start = 0; start < tokens.length;) {
    if (!keep[start]) { result.push(tokens[start]); start++; continue; }
    let end = start;
    while (end + 2 < tokens.length && keep[end + 2]) end += 2;
    const span = tokens.slice(start, end + 1).join("");
    if (!STRONG.test(span)) { result.push(span); start = end + 1; continue; }
    // Sentence punctuation after the formula stays outside it.
    const [, core, tail] = span.match(/^(.*?)([.,;:!?]*)$/s) ?? [span, span, ""];
    result.push(`$${toLatex(core)}$${tail}`);
    start = end + 1;
  }
  return result.join("");
}

// Markdown line by line: a list, heading or quote marker stays in front, and fenced code is left alone.
const LINE_MARKER = /^(\s*(?:[-*+]\s+|\d+[.)]\s+|#{1,6}\s+|>\s*)*)(.*)$/s;

export function wrapLooseMathLines(text: string) {
  let inCode = false;
  return text.split("\n").map((line) => {
    if (/^\s*(```|~~~)/.test(line)) inCode = !inCode;
    if (inCode || line.includes("`")) return line;
    const [, marker, rest] = line.match(LINE_MARKER) ?? ["", "", line];
    return marker + wrapLooseMath(rest);
  }).join("\n");
}

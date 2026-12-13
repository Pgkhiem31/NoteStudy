import type { Components } from "react-markdown";
import Markdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkMath from "remark-math";
import "katex/dist/katex.min.css";

// What KaTeX draws: HTML for the eye, MathML for screen readers, SVG for roots and long arrows.
const MATH_ELEMENTS = [
  "span", "math", "semantics", "annotation", "mrow", "mi", "mn", "mo", "ms", "mtext", "mspace", "msup", "msub",
  "msubsup", "mfrac", "msqrt", "mroot", "mover", "munder", "munderover", "mtable", "mtr", "mtd", "mstyle", "mpadded",
  "mphantom", "menclose", "mmultiscripts", "mprescripts", "none", "svg", "path", "line",
];

/** remark-math reads $…$ and $$…$$; models also write \(…\) and \[…\]. */
function withDollarMath(text: string) {
  return text.replace(/\\\[([\s\S]+?)\\\]/g, (_, math: string) => "$$" + math + "$$")
    .replace(/\\\(([\s\S]+?)\\\)/g, (_, math: string) => "$" + math + "$")
    .replace(/\$\$[\s\S]+?\$\$|\$[^$\n]+\$/g, withIndexZero);
}

// Models copy "x_{0}" from the notes as "x0", which KaTeX draws as x times 0. A lone small letter
// followed by 0 is a starting point (x0, y0, t0), so it gets its subscript back. x1, x2 stay as written:
// they may be an index or an old square.
const withIndexZero = (math: string) => math.replace(/(^|[^\\A-Za-z])([a-z])(0)(?!\d|\.\d)/g, "$1$2_{$3}");

// Names models sometimes invent for big operators (\bigint, \bigintdouble…); KaTeX would print them in red.
const modelMacros = {
  "\\bigint": "\\int", "\\bigintdouble": "\\iint", "\\biginttriple": "\\iiint", "\\bigoint": "\\oint",
};

/** Markdown with LaTeX drawn by KaTeX. Loaded only for text that has a formula: KaTeX is most of its size. */
export default function MathMarkdown({ text, allowed, components }: { text: string; allowed: string[]; components?: Components }) {
  // throwOnError false: a formula KaTeX cannot read shows as its source in red instead of breaking the page.
  return <Markdown skipHtml unwrapDisallowed remarkPlugins={[remarkMath]}
    rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: "ignore", macros: modelMacros }]]}
    allowedElements={[...allowed, ...MATH_ELEMENTS]} components={components}>
    {withDollarMath(text)}
  </Markdown>;
}

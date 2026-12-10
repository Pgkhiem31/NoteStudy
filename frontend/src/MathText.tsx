import { lazy, Suspense } from "react";
import type { PropsWithChildren } from "react";
import { wrapLooseMathLines } from "./looseMath";

export const MathMarkdown = lazy(() => import("./MathMarkdown"));

/** True when the text may hold a LaTeX formula: $…$, $$…$$, \(…\) or \[…\]. */
export const hasMath = (text: string) => /\$|\\\(|\\\[/.test(text);
const Inline = ({ children }: PropsWithChildren) => <>{children} </>;

/** Text that may hold formulas, drawn with KaTeX; text without any stays exactly as it was. */
export function MathText({ text, block = false }: { text: string; block?: boolean }) {
  const math = wrapLooseMathLines(text);
  if (!hasMath(math)) return <>{text}</>;
  return <Suspense fallback={text}>
    <MathMarkdown text={math} allowed={["p", "strong", "em", "code", "br"]} components={block ? undefined : { p: Inline }} />
  </Suspense>;
}

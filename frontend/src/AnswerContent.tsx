import { createContext, Suspense, useContext, useLayoutEffect, useRef, useState } from "react";
import type { PropsWithChildren } from "react";
import Markdown from "react-markdown";
import type { Answer, Provider } from "./api";
import { documentLocation } from "./api";
import { wrapLooseMathLines } from "./looseMath";
import { hasMath, MathMarkdown, MathText } from "./MathText";

const providers: Record<Provider, string> = { gemini: "Gemini", ollama: "Ollama" };

function AnswerHeading({ children }: PropsWithChildren) {
  return <h4>{children}</h4>;
}

const SourceContext = createContext<{ ids: Set<string>; active: string[]; show: (ids: string[]) => void } | null>(null);

function ClaimText({ claim }: { claim: Answer["claims"][number] }) {
  const sources = useContext(SourceContext);
  const ids = claim.chunk_ids ?? [];
  return (
    <>
      <MathText text={claim.text} />
      {claim.inline_tag && (sources && ids.some(id => sources.ids.has(id))
        ? <button type="button" className="citation-tag" title="Xem đoạn trích gốc"
            aria-pressed={sources.active.length > 0 && sources.active.join() === ids.join()}
            onClick={() => sources.show(ids)}>{claim.inline_tag}</button>
        : <span className="citation-tag">{claim.inline_tag}</span>)}
    </>
  );
}

function groupBy<T>(items: T[], key: (item: T) => string) {
  const groups: { key: string; items: T[] }[] = [];
  for (const item of items) {
    const current = groups.at(-1);
    if (current?.key === key(item)) current.items.push(item);
    else groups.push({ key: key(item), items: [item] });
  }
  return groups;
}

function GroundedSections({ claims, bullets }: { claims: Answer["claims"]; bullets: boolean }) {
  return groupBy(claims, (claim) => claim.heading?.trim() ?? "").map((section, index) => (
    <div className="answer-section" key={index}>
      {section.key && <h4>{section.key}</h4>}
      {section.items.length === 1 && !bullets ? <p><ClaimText claim={section.items[0]} /></p> : (
        <ul>{section.items.map((claim, claimIndex) => <li key={claimIndex}><ClaimText claim={claim} /></li>)}</ul>
      )}
    </div>
  ));
}

// A summary of several files gets one numbered section per file.
function GroundedAnswer({ claims }: { claims: Answer["claims"] }) {
  const documents = groupBy(claims, (claim) => claim.document?.trim() ?? "");
  if (documents.length === 1 && !documents[0].key) return <GroundedSections claims={claims} bullets={false} />;
  return documents.map((document, index) => (
    <section className="answer-document" key={index}>
      {document.key && <h4 className="answer-document-title">{index + 1}. {document.key}</h4>}
      <GroundedSections claims={document.items} bullets />
    </section>
  ));
}

const ANSWER_ELEMENTS = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "strong", "em", "blockquote", "code", "pre", "br"];
const ANSWER_COMPONENTS = { h1: AnswerHeading, h2: AnswerHeading, h3: AnswerHeading, h4: AnswerHeading, h5: AnswerHeading, h6: AnswerHeading };

function AnswerMarkdown({ text }: { text: string }) {
  const plain = <Markdown skipHtml unwrapDisallowed allowedElements={ANSWER_ELEMENTS} components={ANSWER_COMPONENTS}>{text}</Markdown>;
  const math = wrapLooseMathLines(text);
  if (!hasMath(math)) return plain;
  return <Suspense fallback={plain}><MathMarkdown text={math} allowed={ANSWER_ELEMENTS} components={ANSWER_COMPONENTS} /></Suspense>;
}

export function AnswerContent({ answer }: { answer: Answer }) {
  const tray = useRef<HTMLDivElement>(null);
  const ids = new Set(answer.sources?.flatMap(source => Object.keys(source.passages ?? {})));
  // The chunks of the citation last clicked in this answer; a new array each click, so clicking again scrolls again.
  const [active, setActive] = useState<string[]>([]);
  useLayoutEffect(() => {
    let first: HTMLElement | undefined;
    for (const item of tray.current?.querySelectorAll<HTMLElement>(".cited-passage") ?? []) {
      item.closest("details")!.open = true;
      first ??= item;
    }
    first?.focus({ preventScroll: true });
    first?.scrollIntoView({ block: "start", behavior: "instant" });
  }, [active]);
  const show = (selected: string[]) => setActive([...selected]);
  return (
    <>
      <div className="message-role">
        {providers[answer.chat_provider] ? "NoteStudy · " + providers[answer.chat_provider] : "NoteStudy"}
      </div>
      <h3 className="answer-title">Câu trả lời</h3>
      {answer.coverage_note && <p className="answer-coverage">{answer.coverage_note}</p>}
      <div className="answer-body">
        {answer.claims?.length ? <SourceContext.Provider value={{ ids, active, show }}>
          <GroundedAnswer claims={answer.claims} />
        </SourceContext.Provider> : (
          <AnswerMarkdown text={answer.answer || "Không có câu trả lời."} />
        )}
      </div>
      {answer.sources?.length > 0 && (
        <div className="sources-tray" ref={tray}>
          <h4 className="sources-title">Nguồn trong tài liệu</h4>
          {answer.sources.map((source, index) => {
            const label = <><span className="page-marker">{documentLocation(source, true)}</span><span>{source.filename}</span></>;
            const passages = Object.entries(source.passages ?? {});
            return passages.length || source.snippet ? (
              <details className="source-item" key={index}>
                <summary className="source-summary">{label}</summary>
                {passages.length ? passages.map(([id, text]) => (
                  <blockquote key={id} data-chunk={id} tabIndex={-1} aria-current={active.includes(id) || undefined}
                    className={active.includes(id) ? "source-snippet cited-passage" : "source-snippet"}>
                    <MathText text={text} block />
                  </blockquote>
                )) : <blockquote className="source-snippet"><MathText text={source.snippet!} block /></blockquote>}
              </details>
            ) : (
              <div className="source-item" key={index}><div className="source-summary">{label}</div></div>
            );
          })}
        </div>
      )}
    </>
  );
}

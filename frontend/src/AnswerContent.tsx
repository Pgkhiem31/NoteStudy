import type { PropsWithChildren } from "react";
import Markdown from "react-markdown";
import type { Answer, Provider } from "./api";
import { documentLocationUnit } from "./api";

const providers: Record<Provider, string> = { gemini: "Gemini", ollama: "Ollama" };

function AnswerHeading({ children }: PropsWithChildren) {
  return <h4>{children}</h4>;
}

function ClaimText({ claim }: { claim: Answer["claims"][number] }) {
  return (
    <>
      {claim.text}
      {claim.inline_tag && <span className="citation-tag">{claim.inline_tag}</span>}
    </>
  );
}

function GroundedSections({ claims }: { claims: Answer["claims"] }) {
  const sections: { heading: string; claims: Answer["claims"] }[] = [];
  for (const claim of claims) {
    const heading = claim.heading?.trim() ?? "";
    const current = sections.at(-1);
    if (current?.heading === heading) {
      current.claims.push(claim);
    } else {
      sections.push({ heading, claims: [claim] });
    }
  }
  return sections.map((section, index) => (
    <div className="answer-section" key={index}>
      {section.heading && <h4>{section.heading}</h4>}
      {section.claims.length === 1 ? <p><ClaimText claim={section.claims[0]} /></p> : (
        <ul>{section.claims.map((claim, claimIndex) => <li key={claimIndex}><ClaimText claim={claim} /></li>)}</ul>
      )}
    </div>
  ));
}

export function AnswerContent({ answer }: { answer: Answer }) {
  return (
    <>
      <div className="message-role">
        {providers[answer.chat_provider] ? "NoteStudy · " + providers[answer.chat_provider] : "NoteStudy"}
      </div>
      <h3 className="answer-title">Câu trả lời</h3>
      {answer.coverage_note && <p className="answer-coverage">{answer.coverage_note}</p>}
      <div className="answer-body">
        {answer.claims?.length ? <GroundedSections claims={answer.claims} /> : (
          <Markdown
            skipHtml
            unwrapDisallowed
            allowedElements={["h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "strong", "em", "blockquote", "code", "pre", "br"]}
            components={{ h1: AnswerHeading, h2: AnswerHeading, h3: AnswerHeading, h4: AnswerHeading, h5: AnswerHeading, h6: AnswerHeading }}
          >
            {answer.answer || "Không có câu trả lời."}
          </Markdown>
        )}
      </div>
      {answer.sources?.length > 0 && (
        <div className="sources-tray">
          <h4 className="sources-title">Nguồn trong tài liệu</h4>
          {answer.sources.map((source, index) => {
            const unit = documentLocationUnit(source.filename);
            const label = <><span className="page-marker">{unit[0].toUpperCase() + unit.slice(1)} {source.page_number}</span><span>{source.filename}</span></>;
            return source.snippet ? (
              <details className="source-item" key={index}>
                <summary className="source-summary">{label}</summary>
                <blockquote className="source-snippet">{source.snippet}</blockquote>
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

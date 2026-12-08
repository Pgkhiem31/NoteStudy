import { useState } from "react";
import { ApiError, documentLocationUnit, study } from "./api";
import type { Provider, StudyKind, StudyResult, StudySource } from "./api";
import { ButtonLabel, LoadingStatus } from "./Loading";

const kinds: { kind: StudyKind; label: string; hint: string; counts: number[] }[] = [
  { kind: "quiz", label: "Quiz", hint: "Câu hỏi trắc nghiệm có giải thích", counts: [3, 5, 10] },
  { kind: "flashcards", label: "Flashcard", hint: "Thẻ ghi nhớ hai mặt", counts: [5, 10, 20] },
  { kind: "mindmap", label: "Mindmap", hint: "Sơ đồ các chủ đề chính", counts: [] },
];

const where = ({ filename, page_number }: StudySource) => `${filename}, ${documentLocationUnit(filename)} ${page_number}`;

function Quiz({ items }: { items: StudyResult["quiz"] }) {
  const [picked, setPicked] = useState<Record<number, number>>({});
  const done = Object.keys(picked).length === items.length;
  const right = items.filter((item, index) => picked[index] === item.answer).length;
  return <div className="study-quiz">
    {items.map((item, index) => {
      const choice = picked[index];
      return <fieldset key={index} className="study-question" disabled={choice !== undefined}>
        <legend>{index + 1}. {item.question}</legend>
        {item.options.map((option, optionIndex) => {
          const state = choice === undefined ? "" : optionIndex === item.answer ? " correct" : optionIndex === choice ? " wrong" : "";
          return <button type="button" key={optionIndex} className={"study-option" + state}
            onClick={() => setPicked((current) => ({ ...current, [index]: optionIndex }))}>
            <span className="study-option-key" aria-hidden="true">{"ABCD"[optionIndex]}</span>{option}
            {state && <span className="sr-only">{state === " correct" ? " (đáp án đúng)" : " (bạn đã chọn)"}</span>}
          </button>;
        })}
        {choice !== undefined && <p className="study-explain" role="status">
          <strong>{choice === item.answer ? "Đúng. " : "Chưa đúng. "}</strong>{item.explanation}
          <span className="study-source">{where(item.source)}</span>
        </p>}
      </fieldset>;
    })}
    {done && <p className="study-score" role="status">Bạn đúng {right}/{items.length} câu.{" "}
      <button type="button" className="btn btn-quiet" onClick={() => setPicked({})}>Làm lại</button></p>}
  </div>;
}

function Cards({ items }: { items: StudyResult["cards"] }) {
  const [index, setIndex] = useState(0);
  const [back, setBack] = useState(false);
  const card = items[index];
  const go = (next: number) => { setIndex(next); setBack(false); };
  return <div className="study-cards">
    <button type="button" className={"flashcard" + (back ? " is-back" : "")} aria-live="polite" onClick={() => setBack(!back)}>
      <span className="flashcard-side">{back ? "Mặt sau" : "Mặt trước"}</span>
      <span className="flashcard-text">{back ? card.back : card.front}</span>
      {back ? <span className="study-source">{where(card.source)}</span> : <span className="doc-meta">Bấm để lật thẻ</span>}
    </button>
    <div className="study-cards-nav">
      <button type="button" className="btn btn-secondary" disabled={index === 0} onClick={() => go(index - 1)}>Thẻ trước</button>
      <span className="doc-meta">{index + 1} / {items.length}</span>
      <button type="button" className="btn btn-secondary" disabled={index === items.length - 1} onClick={() => go(index + 1)}>Thẻ sau</button>
    </div>
  </div>;
}

function Mindmap({ result }: { result: StudyResult }) {
  return <div className="study-map">
    <p className="study-map-root">{result.title || "Nội dung tài liệu"}</p>
    <ul className="study-map-branches">
      {result.branches.map((branch, index) => <li key={index}>
        <details open>
          <summary>{branch.label}</summary>
          <ul>{branch.points.map((point, pointIndex) => <li key={pointIndex}>{point}</li>)}</ul>
          <span className="study-source">{where(branch.source)}</span>
        </details>
      </li>)}
    </ul>
  </div>;
}

export function StudyPanel({ noteId, provider, onProvider, docIds, documentCount, hidden }: {
  noteId: string; provider: Provider; onProvider: (provider: Provider) => void; docIds?: string[]; documentCount: number;
  hidden: boolean;
}) {
  const [kind, setKind] = useState<StudyKind>("quiz");
  const [counts, setCounts] = useState<Partial<Record<StudyKind, number>>>({});
  const [results, setResults] = useState<Partial<Record<StudyKind, StudyResult>>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const current = kinds.find((item) => item.kind === kind)!;
  const count = counts[kind] ?? current.counts[1];
  const result = results[kind];

  async function generate() {
    setBusy(true);
    setError("");
    try {
      const made = await study(noteId, kind, count, provider, docIds);
      setResults((all) => ({ ...all, [kind]: made }));
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Không thể kết nối đến máy chủ NoteStudy.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="chat-history study-panel" hidden={hidden}>
    <div className="reading-column">
      <div className="study-kinds" role="radiogroup" aria-label="Loại bài ôn tập">
        {kinds.map((item) => <button type="button" key={item.kind} role="radio" aria-checked={item.kind === kind}
          className={"study-kind" + (item.kind === kind ? " active" : "")} disabled={busy} onClick={() => setKind(item.kind)}>
          <strong>{item.label}</strong><span>{item.hint}</span>
        </button>)}
      </div>
      <div className="study-controls">
        {current.counts.length > 0 && <label className="model-field">Số lượng
          <select value={count} disabled={busy} onChange={(event) => setCounts({ ...counts, [kind]: Number(event.currentTarget.value) })}>
            {current.counts.map((value) => <option key={value} value={value}>{value}</option>)}
          </select>
        </label>}
        <label className="model-field">Mô hình
          <select value={provider} disabled={busy} onChange={(event) => onProvider(event.currentTarget.value === "ollama" ? "ollama" : "gemini")}>
            <option value="gemini">Gemini</option><option value="ollama">Ollama (cục bộ)</option>
          </select>
        </label>
        <button type="button" className="btn" disabled={busy || documentCount === 0} onClick={() => void generate()}>
          <ButtonLabel pending={busy ? "Đang tạo " + current.label : undefined}>{result ? "Tạo lại" : "Tạo " + current.label}</ButtonLabel>
        </button>
        {documentCount === 0 && <span className="doc-meta">Hãy tick ít nhất một tài liệu.</span>}
      </div>
      {error && <p className="status-bar error" role="alert">{error}</p>}
      {busy && <LoadingStatus className="message-card assistant-msg answer-loading" label={"Đang tạo " + current.label} />}
      {result && !busy && <section className="message-card assistant-msg study-result" aria-label={current.label}>
        {kind === "quiz" && <Quiz key={result.excerpts + result.quiz[0]?.question} items={result.quiz} />}
        {kind === "flashcards" && <Cards key={result.excerpts + result.cards[0]?.front} items={result.cards} />}
        {kind === "mindmap" && <Mindmap result={result} />}
        <p className="doc-meta">Tạo từ {result.excerpts} đoạn rải đều trong các tài liệu đã chọn. Bấm “Tạo lại” để có thêm bản mới.</p>
      </section>}
    </div>
  </div>;
}

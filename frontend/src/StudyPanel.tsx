import { useEffect, useRef, useState } from "react";
import type { CSSProperties, KeyboardEvent } from "react";
import { ApiError, deleteStudy, documentLocation, listStudy, study } from "./api";
import type { Provider, StudyEntry, StudyKind, StudyResult, StudySource } from "./api";
import { ButtonLabel, LoadingStatus, WorkingStatus } from "./Loading";
import { Mindmap } from "./Mindmap";
import { ModelPicker } from "./ModelPicker";
import { StudyIcon } from "./StudyIcon";
import { ActionDialog } from "./NoteManagement";
import { MathText } from "./MathText";
import { progressKey, readProgress, saveProgress } from "./progress";

// max matches MAX_COUNT in graph/study.py.
const kinds: { kind: StudyKind; label: string; hint: string; count?: { unit: string; initial: number; max: number } }[] = [
  { kind: "quiz", label: "Quiz", hint: "Câu hỏi trắc nghiệm có giải thích", count: { unit: "câu", initial: 5, max: 10 } },
  { kind: "flashcards", label: "Flashcard", hint: "Thẻ ghi nhớ hai mặt", count: { unit: "thẻ", initial: 10, max: 20 } },
  { kind: "mindmap", label: "Mindmap", hint: "Sơ đồ các chủ đề chính" },
];

const where = (source: StudySource) => `${source.filename}, ${documentLocation(source)}`;
const dateFormat = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });
const FLIP_MS = 600;

function describe(result: StudyResult) {
  const files = new Set([...result.quiz, ...result.cards, ...result.branches].map((item) => item.source.filename)).size;
  const size = result.kind === "quiz" ? `${result.quiz.length} câu` : result.kind === "flashcards"
    ? `${result.cards.length} thẻ` : `${result.branches.length} nhánh`;
  return `${size} · ${files} tệp`;
}

function useProgress(storage: string, size: number, quiz?: StudyResult["quiz"]) {
  const [progress, setProgress] = useState(() => readProgress(storage, size, quiz));
  const [saved, setSaved] = useState(true);
  function update(items: Record<number, number>, position = 0) {
    setProgress({ items, position });
    setSaved(saveProgress(storage, size, { items, position }));
  }
  const warning = !saved && <p className="doc-meta" role="status">Trình duyệt không lưu được tiến độ vừa thay đổi.</p>;
  return { ...progress, update, warning };
}

const firstOpen = (picked: Record<number, number>, size: number) => {
  const index = Array.from({ length: size }, (_, i) => i).find((i) => picked[i] === undefined);
  return index ?? size;
};

/** One question at a time; a row of numbered steps shows which are right, wrong or left. `size` as the index is the result. */
function Quiz({ items, storage }: { items: StudyResult["quiz"]; storage: string }) {
  const { items: picked, update, warning } = useProgress(storage, items.length, items);
  const [index, setIndex] = useState(() => firstOpen(picked, items.length));
  const heading = useRef<HTMLHeadingElement>(null);
  const moved = useRef(false);
  useEffect(() => { if (moved.current) heading.current?.focus(); }, [index]);
  const go = (next: number) => { moved.current = true; setIndex(next); };
  const completed = Object.keys(picked).length;
  const right = items.filter((item, i) => picked[i] === item.answer).length;
  const item = items[index];
  const choice = picked[index];
  const stateOf = (i: number) => picked[i] === undefined ? "open" : picked[i] === items[i].answer ? "right" : "wrong";
  const stateText = { open: "chưa làm", right: "đúng", wrong: "sai" };
  return <div className="study-quiz">
    <div className="quiz-top">
      <span className="quiz-count" role="status">{completed}/{items.length} câu · đúng {right}</span>
      <button type="button" className="btn btn-quiet" disabled={!completed} onClick={() => { update({}); go(0); }}>Làm lại</button>
    </div>
    <ol className="quiz-steps" aria-label="Các câu hỏi">
      {items.map((_, i) => <li key={i}>
        <button type="button" className={"quiz-step " + stateOf(i)} aria-current={i === index ? "step" : undefined}
          aria-label={`Câu ${i + 1}, ${stateText[stateOf(i)]}`} onClick={() => go(i)}>{i + 1}</button>
      </li>)}
    </ol>
    {warning}
    {item ? <section key={index} className="quiz-card" aria-labelledby="quizQuestion">
      <p className="quiz-eyebrow">Câu {index + 1} / {items.length}</p>
      <h3 id="quizQuestion" ref={heading} tabIndex={-1}><MathText text={item.question} /></h3>
      <div className="quiz-options" role="group" aria-labelledby="quizQuestion">
        {item.options.map((option, optionIndex) => {
          const state = choice === undefined ? "" : optionIndex === item.answer ? "correct" : optionIndex === choice ? "wrong" : "faded";
          return <button type="button" key={optionIndex} className={"study-option " + state} disabled={choice !== undefined}
            onClick={() => update({ ...picked, [index]: optionIndex })}>
            <span className="study-option-key" aria-hidden="true">
              {state === "correct" ? <StudyIcon name="check" /> : state === "wrong" ? <StudyIcon name="cross" /> : "ABCD"[optionIndex]}
            </span>
            <span className="study-option-text"><MathText text={option} /></span>
            {(state === "correct" || state === "wrong") &&
              <span className="sr-only">{state === "correct" ? " (đáp án đúng)" : " (bạn đã chọn)"}</span>}
          </button>;
        })}
      </div>
      {choice !== undefined && <div className={"study-explain " + (choice === item.answer ? "right" : "wrong")} role="status">
        <strong>{choice === item.answer ? "Chính xác!" : "Chưa đúng."}</strong> <MathText text={item.explanation} />
        <span className="study-source">{where(item.source)}</span>
      </div>}
      <div className="quiz-nav">
        <button type="button" className="btn btn-secondary" disabled={index === 0} onClick={() => go(index - 1)}>Câu trước</button>
        {index < items.length - 1
          ? <button type="button" className={"btn " + (choice === undefined ? "btn-secondary" : "")} onClick={() => go(index + 1)}>
            {choice === undefined ? "Bỏ qua" : "Câu tiếp"}</button>
          : <button type="button" className="btn" disabled={completed < items.length} onClick={() => go(items.length)}>
            Xem kết quả</button>}
      </div>
    </section> : <section className="quiz-card quiz-result" aria-labelledby="quizQuestion">
      <div className="quiz-ring" style={{ "--score": right / (items.length || 1) } as CSSProperties} aria-hidden="true">
        <span>{right}/{items.length}</span>
      </div>
      <h3 id="quizQuestion" ref={heading} tabIndex={-1}>Bạn đúng {right}/{items.length} câu</h3>
      <p className="doc-meta">{right === items.length ? "Tuyệt vời, bạn nắm chắc phần này."
        : "Bấm vào số câu ở trên để xem lại các câu sai."}</p>
      <div className="quiz-nav">
        <button type="button" className="btn btn-secondary" onClick={() => go(0)}>Xem lại từ đầu</button>
        <button type="button" className="btn" onClick={() => { update({}); go(0); }}>Làm lại</button>
      </div>
    </section>}
  </div>;
}

function Cards({ items, storage }: { items: StudyResult["cards"]; storage: string }) {
  const { items: known, position, update, warning } = useProgress(storage, items.length);
  const [index, setIndex] = useState(position);
  const [back, setBack] = useState(false);
  const pending = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(pending.current), []);
  const card = items[index];
  // A card that is turned over turns back first, then the next one appears, so its answer is never seen early.
  const go = (next: number) => {
    window.clearTimeout(pending.current);
    update(known, next);
    if (!back) { setIndex(next); return; }
    setBack(false);
    pending.current = window.setTimeout(() => setIndex(next), FLIP_MS / 2);
  };
  const remembered = Object.keys(known).length;
  const reset = () => {
    window.clearTimeout(pending.current);
    setBack(false);
    setIndex(0);
    update({});
  };
  // Left and right arrows move between cards, as the buttons below do.
  const onKey = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "ArrowLeft" && index > 0) go(index - 1);
    else if (event.key === "ArrowRight" && index < items.length - 1) go(index + 1);
    else return;
    event.preventDefault();
  };
  return <div className="study-cards" onKeyDown={onKey}>
    <div className="quiz-top">
      <span className="quiz-count" role="status">Thẻ {index + 1}/{items.length} · đã nhớ {remembered}</span>
      <button type="button" className="btn btn-quiet" disabled={!remembered && index === 0} onClick={reset}>Học lại</button>
    </div>
    <div className="card-meter" aria-hidden="true"><span style={{ inlineSize: `${(remembered / items.length) * 100}%` }} /></div>
    {warning}
    <button type="button" className={"flashcard" + (back ? " is-back" : "")} style={{ "--flip": FLIP_MS + "ms" } as CSSProperties}
      aria-label={back ? "Mặt sau. Bấm để lật lại" : "Mặt trước. Bấm để xem đáp án"} onClick={() => setBack(!back)}>
      <span className="flashcard-inner">
        <span className="flashcard-face flashcard-front" aria-hidden={back}>
          <span className="flashcard-side">Câu hỏi</span>
          <span className="flashcard-text"><MathText text={card.front} /></span>
          <span className="flashcard-hint"><StudyIcon name="sync" />Bấm để lật thẻ</span>
        </span>
        <span className="flashcard-face flashcard-back" aria-hidden={!back}>
          <span className="flashcard-side">Đáp án</span>
          <span className="flashcard-text"><MathText text={card.back} /></span>
          <span className="study-source">{where(card.source)}</span>
        </span>
      </span>
      {known[index] && <span className="flashcard-badge" aria-hidden="true"><StudyIcon name="check" />Đã nhớ</span>}
    </button>
    <div className="study-cards-nav">
      <button type="button" className="btn btn-secondary card-arrow" aria-label="Thẻ trước" disabled={index === 0}
        onClick={() => go(index - 1)}><StudyIcon name="back" /></button>
      <button type="button" className="btn btn-secondary card-known" aria-pressed={!!known[index]} disabled={position !== index}
        onClick={() => {
          const next = { ...known };
          if (next[index]) delete next[index];
          else next[index] = 1;
          update(next, index);
        }}><StudyIcon name="check" />{known[index] ? "Đã nhớ" : "Đánh dấu đã nhớ"}</button>
      <button type="button" className="btn btn-secondary card-arrow" aria-label="Thẻ sau" disabled={index === items.length - 1}
        onClick={() => go(index + 1)}><StudyIcon name="back" /></button>
    </div>
  </div>;
}

export function StudyPanel({ userId, noteId, provider, onProvider, docIds, documentCount, hidden }: {
  userId: string;
  noteId: string; provider: Provider; onProvider: (provider: Provider) => void; docIds?: string[]; documentCount: number;
  hidden: boolean;
}) {
  const [kind, setKind] = useState<StudyKind>("quiz");
  const [counts, setCounts] = useState<Partial<Record<StudyKind, string>>>({});
  const [entries, setEntries] = useState<StudyEntry[]>([]);
  const [picked, setPicked] = useState<Partial<Record<StudyKind, number>>>({});
  const [historyState, setHistoryState] = useState<"loading" | "ready" | "failed">("loading");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<StudyEntry | null>(null);
  const unsaved = useRef(0);

  // The saved ones come back after a reload or on another device.
  useEffect(() => {
    const request = new AbortController();
    setHistoryState("loading");
    listStudy(noteId, request.signal).then((saved) => {
      if (request.signal.aborted) return;
      // Kept: items made while the list was loading (saved or not), which the list may not hold yet.
      setEntries((current) => {
        const listed = new Set(saved.map((entry) => entry.id));
        return [...current.filter((entry) => !listed.has(entry.id)), ...saved];
      });
      setHistoryState("ready");
    }).catch(() => { if (!request.signal.aborted) setHistoryState("failed"); });
    return () => request.abort();
  }, [noteId]);

  const current = kinds.find((item) => item.kind === kind)!;
  const countText = counts[kind] ?? String(current.count?.initial ?? "");
  const count = current.count ? Number(countText) : undefined;
  const countOk = !current.count || (Number.isInteger(count) && count! >= 1 && count! <= current.count.max);
  const ofKind = entries.filter((entry) => entry.result.kind === kind);
  const shown = ofKind.find((entry) => entry.id === picked[kind]) ?? ofKind[0];
  const storage = shown ? progressKey(userId, noteId, shown) : "";

  async function generate() {
    setBusy(true);
    setError("");
    try {
      const made = await study(noteId, kind, count, provider, docIds);
      // The server answers id 0 when the material could not be saved; it stays on this page under its own id.
      const entry = made.id === 0 ? { ...made, id: --unsaved.current } : made;
      setEntries((all) => [entry, ...all.filter((existing) => existing.id !== entry.id)]);
      setPicked((all) => ({ ...all, [kind]: entry.id }));
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : "Không thể kết nối đến máy chủ NoteStudy.");
    } finally {
      setBusy(false);
    }
  }

  return <div className="chat-history study-panel" hidden={hidden} style={kind === "mindmap" ? { "--measure": "1080px" } as CSSProperties : undefined}>
    <div className="reading-column">
      <div className="study-kinds" role="radiogroup" aria-label="Loại bài ôn tập">
        {kinds.map((item) => <button type="button" key={item.kind} role="radio" aria-checked={item.kind === kind}
          className={"study-kind" + (item.kind === kind ? " active" : "")} disabled={busy} onClick={() => setKind(item.kind)}>
          <strong>{item.label}</strong><span>{item.hint}</span>
        </button>)}
      </div>
      <div className="study-controls">
        {current.count && <label className="model-field">Số {current.count.unit} (1–{current.count.max})
          <input className="input-field study-count" type="number" inputMode="numeric" min={1} max={current.count.max} step={1} value={countText} disabled={busy}
            aria-invalid={!countOk} aria-describedby={countOk ? undefined : "study-count-error"}
            onChange={(event) => setCounts({ ...counts, [kind]: event.currentTarget.value })} />
        </label>}
        <div className="model-field"><span aria-hidden="true">Mô hình</span>
          <ModelPicker value={provider} onChange={onProvider} disabled={busy} />
        </div>
        <button type="button" className="btn" disabled={busy || documentCount === 0 || !countOk} onClick={() => void generate()}>
          <ButtonLabel pending={busy ? "Đang tạo " + current.label : undefined}>{"Tạo " + current.label + (ofKind.length ? " mới" : "")}</ButtonLabel>
        </button>
        {documentCount === 0 && <span className="doc-meta">Hãy tick ít nhất một tài liệu.</span>}
        {!countOk && current.count && <span id="study-count-error" className="doc-meta danger-text" role="alert">
          Nhập số nguyên từ 1 đến {current.count.max}.</span>}
      </div>
      {error && <p className="status-bar error" role="alert">{error}</p>}
      {historyState === "failed" && <p className="status-bar error" role="alert">Chưa tải được các bài đã tạo trước đó.</p>}
      {ofKind.length > 0 && <section className="study-history" aria-label={"Các " + current.label + " đã tạo"}>
        <h2>Đã tạo</h2>
        <ul>
          {ofKind.map((entry) => <li key={entry.id} className={entry.id === shown?.id ? "active" : undefined}>
            <button type="button" className="study-history-item" aria-pressed={entry.id === shown?.id} disabled={busy}
              onClick={() => setPicked({ ...picked, [kind]: entry.id })}>
              <strong>{dateFormat.format(new Date(entry.created_at))}</strong>
              <span>{describe(entry.result)}{entry.id < 0 && " · chưa lưu"}</span>
            </button>
            {entry.id > 0 && <button type="button" className="btn btn-quiet danger-text" disabled={busy}
              aria-label={"Xóa bài tạo lúc " + dateFormat.format(new Date(entry.created_at))} onClick={() => setRemoving(entry)}>Xóa</button>}
          </li>)}
        </ul>
      </section>}
      {historyState === "loading" && !busy && ofKind.length === 0 && <LoadingStatus className="loading-center" label="Đang tải các bài đã tạo" />}
      {busy && <WorkingStatus className="message-card assistant-msg answer-loading" label={"Đang tạo " + current.label + "…"} />}
      {shown && !busy && <section className="message-card assistant-msg study-result" aria-label={current.label}>
        {shown.id < 0 && <p className="status-bar error" role="status">Bài này chưa được lưu vào lịch sử nên sẽ mất khi bạn tải lại trang. Hãy thử tạo lại sau.</p>}
        {kind === "quiz" && <Quiz key={storage || shown.id} storage={storage} items={shown.result.quiz} />}
        {(() => {
          const made = kind === "quiz" ? shown.result.quiz.length : shown.result.cards.length;
          const asked = shown.result.requested_count;
          return current.count && asked != null && made < asked &&
            <p className="doc-meta" role="status">Đã tạo {made}/{asked} {current.count.unit} có nguồn hợp lệ. Bấm "Tạo {current.label} mới" để thử thêm.</p>;
        })()}
        {kind === "flashcards" && <Cards key={storage || shown.id} storage={storage} items={shown.result.cards} />}
        {kind === "mindmap" && <Mindmap key={shown.id} result={shown.result} />}
        <p className="doc-meta">Tạo từ {shown.result.excerpts} đoạn rải đều trong các tài liệu đã chọn.</p>
      </section>}
    </div>
    {removing && <ActionDialog title="Xóa bài ôn tập này?" description={"Bài tạo lúc " + dateFormat.format(new Date(removing.created_at)) + " (" + describe(removing.result) + ") sẽ bị xóa khỏi lịch sử."}
      danger submitLabel="Xóa" onClose={() => setRemoving(null)} onSubmit={async () => {
        await deleteStudy(noteId, removing.id);
        saveProgress(progressKey(userId, noteId, removing), 0);
        setEntries((all) => all.filter((entry) => entry.id !== removing.id));
      }} />}
  </div>;
}

import { useState } from "react";
import { askMail } from "../api";
import type { MailAnswer, Provider } from "../api";
import { ButtonLabel } from "../Loading";
import { StudyIcon } from "../StudyIcon";
import { errorText, gmailLink, senderName, timeFormat } from "./format";

const presets = ["Tuần này tôi có hạn nộp hoặc lịch thi nào?", "Tóm tắt thông báo quan trọng trong tuần.", "Giáo viên có dặn gì mới không?"];

/** Questions about the saved emails; every answer links back to the emails it used. */
export function MailAssistant({ email, provider }: { email: string; provider: Provider }) {
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState<MailAnswer | null>(null);
  const [error, setError] = useState("");

  async function ask(text: string) {
    if (!text.trim() || asking) return;
    setAsking(true);
    setError("");
    setQuestion(text);
    try {
      setAnswer(await askMail(text.trim(), provider));
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setAsking(false);
    }
  }

  return <section className="mail-card mail-assistant" aria-labelledby="askTitle">
    <div className="mail-card__head"><h2 id="askTitle"><StudyIcon name="spark" />Hỏi trợ lý hộp thư</h2></div>
    <form className="mail-ask" onSubmit={(event) => { event.preventDefault(); void ask(question); }}>
      <input className="input-field" aria-label="Câu hỏi về hộp thư" placeholder="Ví dụ: Lịch thi môn Giải tích là khi nào?"
        value={question} maxLength={1000} onChange={(event) => setQuestion(event.currentTarget.value)} />
      <button type="submit" className="btn" disabled={asking || !question.trim()}>
        <ButtonLabel pending={asking ? "Đang trả lời" : undefined}><StudyIcon name="send" />Hỏi</ButtonLabel>
      </button>
    </form>
    <div className="mail-presets">{presets.map((preset) =>
      <button type="button" key={preset} className="mail-chip" disabled={asking} onClick={() => void ask(preset)}>{preset}</button>)}</div>
    {error && <p className="status-bar error" role="alert">{error}</p>}
    {answer && !asking && <div className="mail-answer" role="status">
      <p>{answer.answer}</p>
      {answer.sources.length > 0 && <ul className="mail-sources">{answer.sources.map((source) => <li key={source.id}>
        <a href={gmailLink(email, source.gmail_id)} target="_blank" rel="noreferrer">{source.subject}</a>
        <span className="doc-meta">{senderName(source.sender)} · {timeFormat.format(new Date(source.sent_at))}</span>
      </li>)}</ul>}
    </div>}
  </section>;
}

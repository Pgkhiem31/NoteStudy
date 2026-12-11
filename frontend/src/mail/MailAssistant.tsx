import { useState } from "react";
import { askMail } from "../api";
import type { MailAnswer, MailChatTurn, Provider } from "../api";
import { ButtonLabel } from "../Loading";
import { StudyIcon } from "../StudyIcon";
import { errorText, gmailLink, senderName, timeFormat } from "./format";

const presets = ["Tuần này tôi có hạn nộp hoặc lịch thi nào?", "Tóm tắt thông báo quan trọng trong tuần.", "Giáo viên có dặn gì mới không?"];

interface Exchange {
  question: string;
  answer: MailAnswer;
}

/** Multi-turn questions about the saved emails; every answer links back to the emails it used. */
export function MailAssistant({ email, provider }: { email: string; provider: Provider }) {
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [turns, setTurns] = useState<Exchange[]>([]);
  const [error, setError] = useState("");

  async function ask(text: string) {
    const cleaned = text.trim();
    if (!cleaned || asking) return;
    setAsking(true);
    setError("");
    setQuestion("");
    const history: MailChatTurn[] = turns.slice(-3).flatMap((turn) => [
      { role: "user", content: turn.question },
      { role: "assistant", content: turn.answer.answer.slice(0, 2000) },
    ]);
    try {
      const answer = await askMail(cleaned, provider, history);
      setTurns((current) => [...current, { question: cleaned, answer }]);
    } catch (failure) {
      setError(errorText(failure));
      setQuestion(cleaned);
    } finally {
      setAsking(false);
    }
  }

  return <section className="mail-card mail-assistant" aria-labelledby="askTitle">
    <div className="mail-card__head">
      <h2 id="askTitle"><StudyIcon name="spark" />Hỏi trợ lý hộp thư</h2>
      {turns.length > 0 && <button type="button" className="btn btn-quiet" disabled={asking} onClick={() => setTurns([])}>Xóa hội thoại</button>}
    </div>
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
    {turns.length > 0 && <div className="mail-chat" role="log" aria-live="polite">
      {turns.map((turn, index) => <div key={index} className="mail-chat__turn">
        <p className="mail-chat__q">{turn.question}</p>
        <div className="mail-answer">
          <p>{turn.answer.answer}</p>
          {turn.answer.sources.length > 0 && <ul className="mail-sources">{turn.answer.sources.map((source) => <li key={source.id}>
            <a href={gmailLink(email, source.gmail_id)} target="_blank" rel="noreferrer">{source.subject}</a>
            <span className="doc-meta">{senderName(source.sender)} · {timeFormat.format(new Date(source.sent_at))}</span>
          </li>)}</ul>}
        </div>
      </div>)}
    </div>}
  </section>;
}

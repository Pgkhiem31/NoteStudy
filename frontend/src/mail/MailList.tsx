import { useState } from "react";
import type { FormEvent } from "react";
import type { Mail, MailCategory, MailTask } from "../api";
import { StudyIcon } from "../StudyIcon";
import { categories, dueText, gmailLink, senderName, taskKinds, timeFormat } from "./format";
import type { ToggleTask } from "./MailDeadlines";

const filters = ["all", "lms", "teacher", "school", "other"] as const;
const kindOptions = ["deadline", "exam", "event", "todo"] as const;

/** The read emails with their summary and tasks; "Học tập" hides the ones the AI put under "Khác". */
export function MailList({ mails, email, fresh, onToggle, onUpdateTasks, onReply }: {
  mails: Mail[]; email: string; fresh: ReadonlySet<number>; onToggle: ToggleTask;
  onUpdateTasks: (mail: Mail, tasks: MailTask[]) => void;
  onReply: (mail: Mail) => void;
}) {
  const [filter, setFilter] = useState<MailCategory | "all">("all");
  const [addingId, setAddingId] = useState<number | null>(null);
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState<MailTask["kind"]>("deadline");
  const [due, setDue] = useState("");

  const count = (key: (typeof filters)[number]) => mails.filter((mail) => key === "all" ? mail.category !== "other" : mail.category === key).length;
  const shown = mails.filter((mail) => filter === "all" ? mail.category !== "other" : mail.category === filter);

  function addTask(event: FormEvent, mail: Mail) {
    event.preventDefault();
    const cleaned = title.trim();
    if (!cleaned || mail.tasks.length >= 12) return;
    onUpdateTasks(mail, [...mail.tasks, { title: cleaned, kind, due: due || null, done: false }]);
    setTitle("");
    setDue("");
    setAddingId(null);
  }

  return <section className="mail-card mail-inbox" aria-labelledby="listTitle">
    <div className="mail-card__head">
      <h2 id="listTitle"><StudyIcon name="mail" />Thư đã đọc</h2>
      <div className="mail-filters" role="group" aria-label="Lọc theo loại thư">
        {filters.map((key) => <button type="button" key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>
          {key === "all" ? "Học tập" : categories[key]}<span>{count(key)}</span></button>)}
      </div>
    </div>
    {mails.length === 0 ? <p className="mail-empty">Chưa có thư. NoteStudy đang tự đọc thư 60 ngày gần đây từ những người gửi đã chọn.</p>
      : shown.length === 0 ? <p className="mail-empty">Không có thư nào trong mục này.</p>
      : <ul className="mail-list">{shown.map((mail) => <li key={mail.id} className={"mail-item mail-item--" + mail.category}>
          <span className="mail-avatar" aria-hidden="true">{senderName(mail.sender).slice(0, 1).toUpperCase()}</span>
          <div className="mail-item__body">
            <div className="mail-item__meta">
              {fresh.has(mail.id) && <span className="mail-new">Mới</span>}
              <span className="mail-tag">{categories[mail.category]}</span>
              {mail.course && <span className="mail-course">{mail.course}</span>}
              <time dateTime={mail.sent_at}>{timeFormat.format(new Date(mail.sent_at))}</time>
            </div>
            <h3><a href={gmailLink(email, mail.gmail_id)} target="_blank" rel="noreferrer">{mail.subject}</a></h3>
            <p className="doc-meta">{senderName(mail.sender)}</p>
            {mail.summary && <p className="mail-summary">{mail.summary}</p>}
            {mail.tasks.length > 0 && <ul className="mail-tasks">{mail.tasks.map((task, index) => <li key={index} className="mail-task-row">
              <label className={task.done ? "is-done" : undefined}>
                <input type="checkbox" checked={task.done} onChange={() => onToggle(mail, index)} />
                <span>{task.title}{task.due && <span className="doc-meta"> · {taskKinds[task.kind]} {dueText(task.due)}</span>}</span>
              </label>
              <button type="button" className="btn btn-quiet mail-task-remove" aria-label={`Xóa việc: ${task.title}`}
                onClick={() => onUpdateTasks(mail, mail.tasks.filter((_, at) => at !== index))}>×</button>
            </li>)}</ul>}
            {addingId === mail.id && <form className="mail-task-form" onSubmit={(event) => addTask(event, mail)}>
              <input className="input-field" placeholder="Tên việc cần làm / hạn nộp" value={title} maxLength={160}
                onChange={(event) => setTitle(event.currentTarget.value)} required />
              <select className="input-field" aria-label="Loại việc" value={kind}
                onChange={(event) => setKind(event.currentTarget.value as MailTask["kind"])}>
                {kindOptions.map((option) => <option key={option} value={option}>{taskKinds[option]}</option>)}
              </select>
              <input className="input-field" type="date" aria-label="Ngày hạn" value={due}
                onChange={(event) => setDue(event.currentTarget.value)} />
              <button type="submit" className="btn btn-secondary">Lưu</button>
              <button type="button" className="btn btn-quiet" onClick={() => setAddingId(null)}>Hủy</button>
            </form>}
            {mail.attachments.length > 0 && <p className="mail-files">{mail.attachments.map((name) => <span key={name}>{name}</span>)}</p>}
            <div className="mail-item__actions">
              <button type="button" className="btn btn-quiet mail-reply" onClick={() => onReply(mail)}><StudyIcon name="send" />Soạn trả lời</button>
              {mail.tasks.length < 12 && addingId !== mail.id && <button type="button" className="btn btn-quiet mail-reply"
                onClick={() => { setAddingId(mail.id); setTitle(""); setKind("deadline"); setDue(""); }}>+ Thêm việc</button>}
            </div>
          </div>
        </li>)}</ul>}
  </section>;
}

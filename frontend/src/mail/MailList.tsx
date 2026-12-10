import { useState } from "react";
import type { Mail, MailCategory } from "../api";
import { StudyIcon } from "../StudyIcon";
import { categories, dueText, gmailLink, senderName, taskKinds, timeFormat } from "./format";
import type { ToggleTask } from "./MailDeadlines";

const filters = ["all", "lms", "teacher", "school", "other"] as const;

/** The read emails with their summary and tasks; "Học tập" hides the ones the AI put under "Khác". */
export function MailList({ mails, email, onToggle, onReply }: { mails: Mail[]; email: string; onToggle: ToggleTask; onReply: (mail: Mail) => void }) {
  const [filter, setFilter] = useState<MailCategory | "all">("all");
  const count = (key: (typeof filters)[number]) => mails.filter((mail) => key === "all" ? mail.category !== "other" : mail.category === key).length;
  const shown = mails.filter((mail) => filter === "all" ? mail.category !== "other" : mail.category === filter);
  return <section className="mail-card mail-inbox" aria-labelledby="listTitle">
    <div className="mail-card__head">
      <h2 id="listTitle"><StudyIcon name="mail" />Thư đã đọc</h2>
      <div className="mail-filters" role="group" aria-label="Lọc theo loại thư">
        {filters.map((key) => <button type="button" key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>
          {key === "all" ? "Học tập" : categories[key]}<span>{count(key)}</span></button>)}
      </div>
    </div>
    {mails.length === 0 ? <p className="mail-empty">Chưa có thư. Bấm “Đồng bộ thư” để đọc thư 60 ngày gần đây.</p>
      : shown.length === 0 ? <p className="mail-empty">Không có thư nào trong mục này.</p>
      : <ul className="mail-list">{shown.map((mail) => <li key={mail.id} className={"mail-item mail-item--" + mail.category}>
          <span className="mail-avatar" aria-hidden="true">{senderName(mail.sender).slice(0, 1).toUpperCase()}</span>
          <div className="mail-item__body">
            <div className="mail-item__meta">
              <span className="mail-tag">{categories[mail.category]}</span>
              {mail.course && <span className="mail-course">{mail.course}</span>}
              <time dateTime={mail.sent_at}>{timeFormat.format(new Date(mail.sent_at))}</time>
            </div>
            <h3><a href={gmailLink(email, mail.gmail_id)} target="_blank" rel="noreferrer">{mail.subject}</a></h3>
            <p className="doc-meta">{senderName(mail.sender)}</p>
            {mail.summary && <p className="mail-summary">{mail.summary}</p>}
            {mail.tasks.length > 0 && <ul className="mail-tasks">{mail.tasks.map((task, index) => <li key={index}>
              <label className={task.done ? "is-done" : undefined}>
                <input type="checkbox" checked={task.done} onChange={() => onToggle(mail, index)} />
                <span>{task.title}{task.due && <span className="doc-meta"> · {taskKinds[task.kind]} {dueText(task.due)}</span>}</span>
              </label></li>)}</ul>}
            {mail.attachments.length > 0 && <p className="mail-files">{mail.attachments.map((name) => <span key={name}>{name}</span>)}</p>}
            <button type="button" className="btn btn-quiet mail-reply" onClick={() => onReply(mail)}><StudyIcon name="send" />Soạn trả lời</button>
          </div>
        </li>)}</ul>}
  </section>;
}

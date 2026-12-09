import type { Mail } from "../api";
import { StudyIcon } from "../StudyIcon";
import { daysLeft, dueText, leftText, taskKinds } from "./format";

export type ToggleTask = (mail: Mail, index: number) => void;

/** Open tasks with a date, nearest first, from yesterday on; ticking one marks it done. */
export function MailDeadlines({ mails, onToggle }: { mails: Mail[]; onToggle: ToggleTask }) {
  const open = mails.flatMap((mail) => mail.tasks.map((task, index) => ({ mail, task, index, days: task.due ? daysLeft(task.due) : NaN })))
    .filter(({ task, days }) => !task.done && days >= -1)
    .sort((a, b) => a.task.due!.localeCompare(b.task.due!))
    .slice(0, 12);
  return <section className="mail-card mail-deadlines" aria-labelledby="dueTitle">
    <div className="mail-card__head">
      <h2 id="dueTitle"><StudyIcon name="calendar" />Sắp đến hạn</h2>
      {open.length > 0 && <span className="mail-count">{open.length}</span>}
    </div>
    {open.length === 0
      ? <p className="mail-empty">Không có hạn nộp hay lịch thi nào sắp tới trong các thư đã đọc.</p>
      : <ol className="mail-timeline">{open.map(({ mail, task, index, days }) => {
          const tone = days <= 1 ? "urgent" : days <= 3 ? "soon" : "later";
          return <li key={mail.id + ":" + index} className={"mail-due mail-due--" + tone}>
            <input type="checkbox" checked={task.done} aria-label={"Đánh dấu xong: " + task.title} onChange={() => onToggle(mail, index)} />
            <div>
              <strong>{task.title}</strong>
              <span className="doc-meta">{taskKinds[task.kind]}{mail.course && " · " + mail.course} · {dueText(task.due!)}</span>
            </div>
            <span className="mail-left">{leftText(days)}</span>
          </li>;
        })}</ol>}
  </section>;
}

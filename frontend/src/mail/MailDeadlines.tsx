import type { Mail, MailTask } from "../api";
import { StudyIcon } from "../StudyIcon";
import { daysLeft, dueText, leftText, taskKinds } from "./format";

export type ToggleTask = (mail: Mail, index: number) => void;

const escapeIcs = (value: string) => value.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r?\n/g, "\\n");

function exportDeadlinesIcs(items: { mail: Mail; task: MailTask; index: number }[]) {
  const stamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
  const events = items.map(({ mail, task, index }) => {
    const due = task.due!;
    const hasTime = due.length > 10;
    const dtStart = hasTime
      ? `DTSTART:${due.replace(/[-:]/g, "").slice(0, 13)}00`
      : `DTSTART;VALUE=DATE:${due.replace(/-/g, "").slice(0, 8)}`;
    const summary = `[${taskKinds[task.kind]}] ${mail.course ? mail.course + " - " : ""}${task.title}`;
    const desc = `Từ email: ${mail.subject} (${mail.sender})`;
    return [
      "BEGIN:VEVENT",
      `UID:notestudy-${mail.id}-${index}@notestudy.local`,
      `DTSTAMP:${stamp}`,
      dtStart,
      `SUMMARY:${escapeIcs(summary)}`,
      `DESCRIPTION:${escapeIcs(desc)}`,
      "END:VEVENT",
    ].join("\r\n");
  });
  const ics = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//NoteStudy//StudyMail//VI", ...events, "END:VCALENDAR"].join("\r\n") + "\r\n";
  const url = URL.createObjectURL(new Blob([ics], { type: "text/calendar;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "notestudy-deadlines.ics";
  link.click();
  URL.revokeObjectURL(url);
}

/** Open tasks with a date, nearest first, from yesterday on; ticking one marks it done. */
export function MailDeadlines({ mails, onToggle }: { mails: Mail[]; onToggle: ToggleTask }) {
  const open = mails.flatMap((mail) => mail.tasks.map((task, index) => ({ mail, task, index, days: task.due ? daysLeft(task.due) : NaN })))
    .filter(({ task, days }) => !task.done && days >= -1)
    .sort((a, b) => a.task.due!.localeCompare(b.task.due!))
    .slice(0, 12);
  return <section className="mail-card mail-deadlines" aria-labelledby="dueTitle">
    <div className="mail-card__head">
      <h2 id="dueTitle"><StudyIcon name="calendar" />Sắp đến hạn</h2>
      <div className="mail-deadlines__tools">
        {open.length > 0 && <button type="button" className="btn btn-quiet" onClick={() => exportDeadlinesIcs(open)}>Xuất lịch .ics</button>}
        {open.length > 0 && <span className="mail-count">{open.length}</span>}
      </div>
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

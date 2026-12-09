import { useEffect, useState } from "react";
import { getMailbox } from "../api";
import type { Mailbox } from "../api";
import { StudyIcon } from "../StudyIcon";
import { daysLeft, leftText } from "./format";

/** The mailbox's own band on the home page: the nearest deadlines when a Gmail is connected, the pitch otherwise. */
export function MailEntry() {
  const [box, setBox] = useState<Mailbox | null>(null);
  useEffect(() => {
    const request = new AbortController();
    getMailbox(request.signal).then(setBox).catch(() => {});  // the band still links to the mailbox page
    return () => request.abort();
  }, []);

  const open = (box?.mails ?? []).flatMap((mail) => mail.tasks.map((task) => ({ task, course: mail.course })))
    .filter(({ task }) => task.due && !task.done && daysLeft(task.due) >= 0)
    .sort((a, b) => a.task.due!.localeCompare(b.task.due!));
  const account = box?.account;

  return <section className="mail-entry" aria-labelledby="mailEntryTitle">
    <div className="mail-entry__text">
      <span className="mail-entry__eyebrow"><StudyIcon name="mail" />{account ? account.email : "Mới · Hộp thư học tập"}</span>
      <h2 id="mailEntryTitle">{account
        ? open.length ? `${open.length} việc đang chờ trong hộp thư` : "Hộp thư học tập của bạn"
        : "Gom hạn nộp từ Gmail về một chỗ"}</h2>
      <p>{account
        ? "Thông báo LMS, thư giáo viên và thư của trường, đã tóm tắt và xếp theo ngày."
        : "Kết nối Gmail bạn chọn. NoteStudy đọc thư học tập, rút ra hạn nộp, lịch thi và trả lời câu hỏi của bạn."}</p>
      <a className="btn btn-lg btn-light" href="#mail">{account ? "Mở hộp thư" : "Kết nối Gmail"}</a>
    </div>
    <ol className="mail-entry__list" aria-label="Hạn gần nhất">
      {(open.length ? open.slice(0, 3) : []).map(({ task, course }, index) => {
        const days = daysLeft(task.due!);
        return <li key={index} className={days <= 1 ? "is-urgent" : days <= 3 ? "is-soon" : undefined}>
          <span><b>{task.title}</b>{course && <small>{course}</small>}</span><em>{leftText(days)}</em>
        </li>;
      })}
      {open.length === 0 && <li className="mail-entry__placeholder">
        <StudyIcon name="calendar" /><span>{account ? "Chưa có hạn nộp nào sắp tới." : "Hạn nộp và lịch thi sẽ hiện ở đây."}</span>
      </li>}
    </ol>
  </section>;
}

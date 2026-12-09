import { ApiError } from "../api";
import type { MailCategory, MailTask } from "../api";

export const categories: Record<MailCategory, string> = { lms: "LMS", teacher: "Giáo viên", school: "Nhà trường", other: "Khác" };
export const taskKinds: Record<MailTask["kind"], string> = { deadline: "Hạn nộp", exam: "Lịch thi", event: "Sự kiện", todo: "Việc cần làm" };
export const timeFormat = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });
const dayFormat = new Intl.DateTimeFormat("vi-VN", { weekday: "short", day: "2-digit", month: "2-digit" });
const clockFormat = new Intl.DateTimeFormat("vi-VN", { hour: "2-digit", minute: "2-digit" });

export const errorText = (failure: unknown) =>
  failure instanceof ApiError ? failure.message : "Không thể kết nối đến máy chủ NoteStudy.";

export const gmailLink = (email: string, gmailId: string) =>
  "https://mail.google.com/mail/?authuser=" + encodeURIComponent(email) + "#all/" + encodeURIComponent(gmailId);

/** Local midnight of a "YYYY-MM-DD" or "YYYY-MM-DDTHH:MM" due date. */
const dayOf = (due: string) => new Date(due.slice(0, 10) + "T00:00");

export function daysLeft(due: string, now = new Date()) {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((dayOf(due).getTime() - today.getTime()) / 86_400_000);
}

export function dueText(due: string) {
  const day = dayFormat.format(dayOf(due));
  return due.length > 10 ? `${day}, ${clockFormat.format(new Date(due))}` : day;
}

export function leftText(days: number) {
  return days < 0 ? "Quá hạn" : days === 0 ? "Hôm nay" : days === 1 ? "Ngày mai" : `Còn ${days} ngày`;
}

export const senderName = (sender: string) => sender.replace(/\s*<.*>$/, "") || sender;

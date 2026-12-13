import { accessToken } from "./auth";
import { readAnswerStream, type AnswerUpdate } from "./answerStream";

export type Provider = "gemini" | "ollama";

export function documentLocationUnit(filename: string) {
  const name = filename.toLowerCase();
  if (name.endsWith(".docx")) return "mục";
  if (name.endsWith(".pptx")) return "slide";
  return "trang";
}

export function documentLocation({ filename, page_number, page_end }: StudySource, capitalize = false) {
  const unit = documentLocationUnit(filename);
  const span = page_end != null && page_end > page_number;
  const label = capitalize ? unit[0].toUpperCase() + unit.slice(1) : unit;
  return `${label} ${span ? `${page_number}–${page_end}` : page_number}`;
}

export interface StudyDocument {
  doc_id: string;
  filename: string;
  page_count: number;
  chunk_count: number;
}

export interface Answer {
  answer: string;
  chat_provider: Provider;
  coverage_note?: string;
  claims: { text: string; chunk_ids?: string[]; inline_tag?: string; heading?: string; document?: string }[];
  sources: (StudySource & { snippet?: string | null; passages?: Record<string, string> })[];
}

export interface Note {
  id: string;
  name: string;
  created_at: string;
  updated_at: string | null;
  file_count: number;
  deleting: boolean;
}

export interface NoteUpload {
  id: string;
  filename: string;
  created_at: string;
  status: "queued" | "indexing" | "ready" | "error";
  error: string | null;
  document: StudyDocument | null;
}

export interface NoteExchange {
  id: number;
  question: string;
  asked_at: string;
  answered_at: string;
  answer: Answer;
}

export interface NoteDetail {
  note: Note;
  history: NoteExchange[];
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function fetchResponse(path: string, init?: RequestInit, refreshForIndexing = false) {
  const headers = new Headers(init?.headers);
  const token = await accessToken(refreshForIndexing);
  if (token) headers.set("Authorization", "Bearer " + token);
  const response = await fetch(path, { ...init, headers, cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(typeof body?.detail === "string" ? body.detail : "Không thể kết nối đến NoteStudy.", response.status);
  }
  return response;
}

async function request<T>(path: string, init?: RequestInit, refreshForIndexing = false): Promise<T> {
  const response = await fetchResponse(path, init, refreshForIndexing);
  return response.status === 204 ? undefined as T : response.json();
}

function json(method: string, body: object): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

const notePath = (id: string) => "/notes/" + encodeURIComponent(id);

export const listNotes = (signal?: AbortSignal) => request<Note[]>("/notes", { signal });
export const createNote = (name: string) => request<Note>("/notes", json("POST", { name }));
export const renameNote = (id: string, name: string) => request<Note>(notePath(id), json("PATCH", { name }));
export const deleteNote = (id: string) => request<void>(notePath(id), { method: "DELETE" });
export const getNote = (id: string, signal?: AbortSignal) => request<NoteDetail>(notePath(id), { signal });
export const clearNoteHistory = (id: string) => request<void>(notePath(id) + "/history", { method: "DELETE" });
export const listUploads = (id: string, signal?: AbortSignal) =>
  request<NoteUpload[]>(notePath(id) + "/uploads", { signal }, true);

export function uploadDocument(id: string, file: File) {
  const body = new FormData();
  body.append("file", file);
  return request<NoteUpload>(notePath(id) + "/uploads", { method: "POST", body }, true);
}

export function retryUpload(id: string, uploadId: string) {
  return request<NoteUpload>(notePath(id) + "/uploads/" + encodeURIComponent(uploadId) + "/retry", { method: "POST" }, true);
}

export function deleteUpload(id: string, uploadId: string) {
  return request<void>(notePath(id) + "/uploads/" + encodeURIComponent(uploadId), { method: "DELETE" });
}

/** docIds: the ticked documents, or undefined for all of them. */
export async function ask(id: string, question: string, chatProvider: Provider, docIds?: string[],
  update?: (event: AnswerUpdate) => void, signal?: AbortSignal, thinking = false): Promise<NoteExchange> {
  const init = json("POST", { question, chat_provider: chatProvider, doc_ids: docIds, thinking });
  const response = await fetchResponse(notePath(id) + (update ? "/ask?stream=true" : "/ask"), { ...init, signal });
  if (!response.headers.get("content-type")?.includes("application/x-ndjson")) return response.json();
  if (!response.body) throw new ApiError("Không nhận được câu trả lời.", 502);
  return readAnswerStream(response.body, (text, status) => new ApiError(text, status), update);
}

export type StudyKind = "quiz" | "flashcards" | "mindmap";
export interface StudySource { filename: string; page_number: number; page_end?: number | null }
export interface StudyResult {
  requested_count?: number | null;
  kind: StudyKind;
  title: string;
  excerpts: number;
  quiz: { question: string; options: string[]; answer: number; explanation: string; source: StudySource }[];
  cards: { front: string; back: string; source: StudySource }[];
  branches: { label: string; points: string[]; source: StudySource }[];
}

export interface StudyEntry { id: number; created_at: string; result: StudyResult }

export const listStudy = (id: string, signal?: AbortSignal) => request<StudyEntry[]>(notePath(id) + "/study", { signal });
export const deleteStudy = (id: string, entryId: number) => request<void>(notePath(id) + "/study/" + entryId, { method: "DELETE" });

/** Makes and saves study material from the ticked documents (docIds), or from all of them when undefined.
 *  An entry with id 0 was made but could not be saved. */
export function study(id: string, kind: StudyKind, count: number | undefined, chatProvider: Provider, docIds?: string[]) {
  return request<StudyEntry>(notePath(id) + "/study", json("POST", { kind, count, chat_provider: chatProvider, doc_ids: docIds }));
}

export type MailCategory = "lms" | "teacher" | "school" | "other";
export interface MailTask { title: string; kind: "deadline" | "exam" | "event" | "todo"; due: string | null; done: boolean }
export interface Mail {
  id: number; gmail_id: string; sender: string; subject: string; sent_at: string; attachments: string[];
  category: MailCategory; course: string; summary: string; tasks: MailTask[];
}
export interface MailAccount { email: string; senders: string[]; synced_at: string | null; can_send: boolean }
export type DraftStatus = "draft" | "approved" | "sending" | "sent" | "failed" | "unknown";
export interface MailAttachment { id: number; name: string; size: number; sha256: string }
export interface MailDraft {
  id: number; reply_to: number | null; recipients: string[]; subject: string; body: string; instruction: string;
  warnings: string[]; status: DraftStatus; digest: string | null; error: string | null; gmail_id: string | null;
  sent_at: string | null; updated_at: string; attachments: MailAttachment[];
}
export interface Mailbox { client_id: string | null; scope: string; account: MailAccount | null; mails: Mail[]; drafts: MailDraft[] }
export interface MailAnswer { answer: string; sources: Pick<Mail, "id" | "gmail_id" | "sender" | "subject" | "sent_at">[] }
export interface MailChatTurn { role: "user" | "assistant"; content: string }

// A server older than the page may leave out newer fields; the page reads them as empty instead of failing.
const withFiles = (draft: MailDraft): MailDraft => ({ ...draft, attachments: draft.attachments ?? [] });
const draftRequest = (path: string, init?: RequestInit) => request<MailDraft>(path, init).then(withFiles);
export const getMailbox = (signal?: AbortSignal) => request<Mailbox>("/mail", { signal })
  .then((box) => ({ ...box, drafts: (box.drafts ?? []).map(withFiles) }));
export const connectMail = (code: string, redirectUri: string) =>
  request<MailAccount>("/mail/connect", json("POST", { code, redirect_uri: redirectUri }));
export const setMailSenders = (senders: string[]) => request<MailAccount>("/mail/senders", json("PUT", { senders }));
export const disconnectMail = () => request<void>("/mail", { method: "DELETE" });
export const syncMail = (chatProvider: Provider) =>
  request<{ added: number; more: boolean }>("/mail/sync", json("POST", { chat_provider: chatProvider }));
export const setMailTasks = (id: number, tasks: MailTask[]) => request<Mail>("/mail/messages/" + id, json("PATCH", { tasks }));
const draftPath = (id: number) => "/mail/drafts/" + id;
/** attachments: names of the files the student will attach, so the AI can mention them. */
/** Who writes: the AI puts it in the greeting line and the signature instead of [blanks]. */
export interface MailSender { name: string; student_id: string; class_name: string }
export const createMailDraft = (instruction: string, replyTo: number | null, recipients: string[], attachments: string[],
  sender: MailSender, chatProvider: Provider) =>
  draftRequest("/mail/drafts", json("POST", { instruction, reply_to: replyTo, recipients, attachments, sender, chat_provider: chatProvider }));
export const getMailDraft = (id: number) => draftRequest(draftPath(id));
export const editMailDraft = (id: number, edit: Pick<MailDraft, "recipients" | "subject" | "body" | "updated_at">) =>
  draftRequest(draftPath(id), json("PATCH", edit));
export const approveMailDraft = (id: number, updatedAt: string, attachmentIds: number[]) =>
  draftRequest(draftPath(id) + "/approve", json("POST", { confirm: true, updated_at: updatedAt, attachment_ids: attachmentIds }));
export const sendMailDraft = (id: number, digest: string) => draftRequest(draftPath(id) + "/send", json("POST", { digest }));
export function attachMailFile(id: number, file: File) {
  const body = new FormData();
  body.append("file", file);
  return draftRequest(draftPath(id) + "/attachments", { method: "POST", body });
}
export const detachMailFile = (id: number, fileId: number) => draftRequest(draftPath(id) + "/attachments/" + fileId, { method: "DELETE" });
export const deleteMailDraft = (id: number) => request<void>(draftPath(id), { method: "DELETE" });
export const askMail = (question: string, chatProvider: Provider, history: MailChatTurn[] = []) =>
  request<MailAnswer>("/mail/ask", json("POST", { question, chat_provider: chatProvider, history }));

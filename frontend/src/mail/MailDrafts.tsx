import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { approveMailDraft, attachMailFile, createMailDraft, deleteMailDraft, detachMailFile, editMailDraft, getMailDraft, sendMailDraft } from "../api";
import type { DraftStatus, Mail, MailDraft, MailSender, Provider } from "../api";
import { authClient } from "../auth";
import { ButtonLabel } from "../Loading";
import { ActionDialog } from "../NoteManagement";
import { StudyIcon } from "../StudyIcon";
import { errorText, gmailLink, senderName, timeFormat } from "./format";

const statusText: Record<DraftStatus, string> = {
  draft: "Nháp", approved: "Đã duyệt", sending: "Đang gửi", sent: "Đã gửi", failed: "Gửi lỗi", unknown: "Chưa rõ",
};
// Same rule as the server's approval check: a [blank] left by the AI must be filled first.
const PLACEHOLDER = /\[[^\]\n]{1,60}\]/g;
const splitAddresses = (text: string) => text.split(/[,;\s]+/).map((part) => part.trim().toLowerCase()).filter(Boolean);
export const COMPOSE_FIELD = "mailComposeInstruction";
// Same limits as the server: five files and 10 MB per email.
const MAX_FILES = 5;
const MAX_BYTES = 10 * 1024 * 1024;
const sizeText = (bytes: number) => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

const NO_SENDER: MailSender = { name: "", student_id: "", class_name: "" };
const text = (value: unknown) => (typeof value === "string" ? value : "");

/** Kept in the account's metadata so it follows the student to another device; the sign-up name comes first. */
async function savedSender(): Promise<MailSender> {
  const meta = (await authClient()?.auth.getSession())?.data.session?.user.user_metadata ?? {};
  const saved = meta.mail_sender ?? {};
  return { name: text(saved.name) || text(meta.full_name) || text(meta.name), student_id: text(saved.student_id), class_name: text(saved.class_name) };
}

/** Why these files cannot be added to the ones already there, or "" when they can. */
function fileProblem(current: { size: number }[], added: File[]) {
  if (current.length + added.length > MAX_FILES) return `Mỗi thư gửi kèm tối đa ${MAX_FILES} tệp.`;
  if ([...current, ...added].reduce((total, file) => total + file.size, 0) > MAX_BYTES) return "Tổng dung lượng tệp đính kèm tối đa 10 MB.";
  if (added.some((file) => file.size === 0)) return "Có tệp trống.";
  return "";
}

function FileList({ files, disabled, onRemove }: {
  files: { name: string; size: number }[]; disabled?: boolean; onRemove?: (index: number) => void;
}) {
  if (!files.length) return null;
  return <ul className="mail-attachments" aria-label="Tệp đính kèm">{files.map((file, index) => <li key={index + file.name}>
    <span className="mail-attachments__name">{file.name}</span><span className="doc-meta">{sizeText(file.size)}</span>
    {onRemove && <button type="button" className="btn btn-quiet" disabled={disabled} onClick={() => onRemove(index)}
      aria-label={`Bỏ tệp ${file.name}`}>Bỏ</button>}
  </li>)}</ul>;
}

function FilePicker({ id, disabled, onPick }: { id: string; disabled?: boolean; onPick: (files: File[]) => void }) {
  return <label className={"btn btn-secondary mail-file-pick" + (disabled ? " is-disabled" : "")} htmlFor={id}>
    Đính kèm tệp
    <input id={id} type="file" multiple disabled={disabled} className="sr-only"
      onChange={(event) => { onPick([...(event.currentTarget.files ?? [])]); event.currentTarget.value = ""; }} />
  </label>;
}

interface DraftsProps {
  drafts: MailDraft[];
  mails: Mail[];
  email: string;
  provider: Provider;
  canSend: boolean;
  replyTo: Mail | null;
  onClearReply: () => void;
  onGrant: (() => void) | null;
  /** Replaces one draft, or removes it when next is null; a new draft goes first. */
  onChange: (id: number, next: MailDraft | null) => void;
  /** After a send: Google may have taken back the send permission. */
  onSent: () => void;
}

/** AI drafts an email; the student edits it, approves exactly that text, then sends it. Nothing is sent without both steps. */
export function MailDrafts({ drafts, mails, email, provider, canSend, replyTo, onClearReply, onGrant, onChange, onSent }: DraftsProps) {
  const [instruction, setInstruction] = useState("");
  // An error that must outlive the card remounting with a newer draft, e.g. after some files were attached.
  const [notices, setNotices] = useState<Record<number, string>>({});
  const [recipients, setRecipients] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [openId, setOpenId] = useState<number | null>(null);
  const [sender, setSender] = useState(NO_SENDER);
  const [savedAs, setSavedAs] = useState("");
  useEffect(() => {
    let active = true;
    void savedSender().then((saved) => { if (active) { setSender(saved); setSavedAs(JSON.stringify(saved)); } });
    return () => { active = false; };
  }, []);
  const senderLine = [sender.name, sender.student_id, sender.class_name].filter(Boolean).join(" · ");

  async function compose(event: FormEvent) {
    event.preventDefault();
    if (busy || !instruction.trim()) return;
    setBusy("AI đang soạn");
    setError("");
    const who = { name: sender.name.trim(), student_id: sender.student_id.trim(), class_name: sender.class_name.trim() };
    if (JSON.stringify(who) !== savedAs) {
      // Best effort: the draft is written with these details even if they cannot be kept for next time.
      setSavedAs(JSON.stringify(who));
      void authClient()?.auth.updateUser({ data: { mail_sender: who } }).catch(() => undefined);
    }
    try {
      let draft = await createMailDraft(instruction.trim(), replyTo?.id ?? null, splitAddresses(recipients), files.map((file) => file.name), who, provider);
      onChange(draft.id, draft);
      setOpenId(draft.id);  // the new draft opens for reading; the older ones stay folded
      setInstruction("");
      setRecipients("");
      onClearReply();
      const picked = files;
      setFiles([]);
      for (const [index, file] of picked.entries()) {
        setBusy(`Đang tải tệp ${index + 1}/${picked.length}`);
        try {
          draft = await attachMailFile(draft.id, file);
          onChange(draft.id, draft);
        } catch (failure) {
          setError(`Chưa đính kèm được ${file.name}: ${errorText(failure)} Bạn có thể thêm lại trong bản nháp.`);
        }
      }
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy("");
    }
  }

  function pick(added: File[]) {
    const problem = fileProblem(files, added);
    setError(problem);
    if (!problem) setFiles((current) => [...current, ...added]);
  }

  return <div className="mail-compose-layout">
    <section className="mail-card mail-compose" aria-labelledby="composeTitle">
    <div className="mail-card__head"><h2 id="composeTitle"><StudyIcon name="send" />Soạn thư với AI</h2></div>
    {!canSend && <p className="mail-note">
      <StudyIcon name="shield" />Gmail này chưa cho phép NoteStudy gửi thư. Bạn vẫn soạn và duyệt nháp được.
      {onGrant && <button type="button" className="btn btn-secondary" onClick={onGrant}>Cấp quyền gửi</button>}
    </p>}
    <form className="mail-compose__form" onSubmit={(event) => void compose(event)}>
      {replyTo && <p className="mail-replying">
        <span>Trả lời <b>{replyTo.subject}</b> · {senderName(replyTo.sender)}</span>
        <button type="button" className="btn btn-quiet" onClick={onClearReply} aria-label="Bỏ trả lời thư này">Bỏ</button>
      </p>}
      <label htmlFor="mailComposeTo">Người nhận</label>
      <input id="mailComposeTo" className="input-field" value={recipients} disabled={Boolean(busy)}
        placeholder={replyTo ? "Để trống để trả lời người gửi" : "giaovien@truong.edu.vn"}
        onChange={(event) => setRecipients(event.currentTarget.value)} />
      <label htmlFor={COMPOSE_FIELD}>Nội dung muốn gửi</label>
      <textarea id={COMPOSE_FIELD} className="input-field" rows={5} maxLength={1000} value={instruction} disabled={Boolean(busy)}
        aria-describedby="mailComposeHint"
        placeholder={"Viết các ý bạn muốn nói, ví dụ:\nEm bị ốm từ thứ Hai nên chưa nộp được bài tập tuần 3, xin thầy cho nộp đến thứ Sáu. Em gửi kèm giấy khám bệnh."}
        onChange={(event) => setInstruction(event.currentTarget.value)} />
      <p id="mailComposeHint" className="doc-meta">AI viết đủ từng ý thành thư hoàn chỉnh và đặt tiêu đề. Với thư mới, AI tìm trong hộp thư các thư cùng việc (môn học, bài tập, hạn nộp) để viết cho rõ. Chi tiết còn thiếu sẽ để trong [ngoặc vuông] cho bạn điền.</p>
      <details className="mail-sender">
        <summary>Người gửi: {senderLine || "chưa điền, AI sẽ để chỗ trống"}</summary>
        <div className="mail-sender__fields">
          <label>Họ và tên<input className="input-field" value={sender.name} maxLength={80} disabled={Boolean(busy)} autoComplete="name"
            onChange={(event) => setSender({ ...sender, name: event.currentTarget.value })} /></label>
          <label>Mã số sinh viên<input className="input-field" value={sender.student_id} maxLength={30} disabled={Boolean(busy)}
            onChange={(event) => setSender({ ...sender, student_id: event.currentTarget.value })} /></label>
          <label>Lớp<input className="input-field" value={sender.class_name} maxLength={60} disabled={Boolean(busy)}
            onChange={(event) => setSender({ ...sender, class_name: event.currentTarget.value })} /></label>
        </div>
        <p className="doc-meta">Lưu trong tài khoản NoteStudy của bạn, dùng cho lời giới thiệu và chữ ký của mọi thư.</p>
      </details>
      <FileList files={files} disabled={Boolean(busy)} onRemove={(index) => setFiles((current) => current.filter((_, at) => at !== index))} />
      <div className="mail-draft__actions">
        <button type="submit" className="btn" disabled={Boolean(busy) || !instruction.trim()}>
          <ButtonLabel pending={busy || undefined}><StudyIcon name="spark" />Soạn nháp</ButtonLabel>
        </button>
        <FilePicker id="mailComposeFiles" disabled={Boolean(busy)} onPick={pick} />
      </div>
      <p className="doc-meta">AI chỉ soạn nháp. Thư chỉ được gửi sau khi bạn đọc lại, duyệt và bấm gửi. Tối đa {MAX_FILES} tệp, tổng 10 MB.</p>
    </form>
    {error && <p className="status-bar error" role="alert">{error}</p>}
    </section>
    <aside className="mail-card mail-history" aria-labelledby="historyTitle">
      <div className="mail-card__head">
        <h2 id="historyTitle"><StudyIcon name="mail" />Thư đã soạn</h2>
        {drafts.length > 0 && <span className="mail-count">{drafts.length}</span>}
      </div>
      {drafts.length === 0 ? <p className="mail-empty">Thư bạn soạn sẽ nằm ở đây. Bấm vào một thư để đọc, sửa, duyệt hoặc gửi.</p>
        : <ul className="mail-history__list">{drafts.map((draft) => {
          const open = draft.id === openId;
          return <li key={draft.id} className={"mail-history__item mail-draft--" + draft.status + (open ? " is-open" : "")}>
            <button type="button" className="mail-history__row" aria-expanded={open} aria-controls={`mailDraft${draft.id}`}
              onClick={() => setOpenId(open ? null : draft.id)}>
              <span className="mail-tag">{statusText[draft.status]}</span>
              <span className="mail-history__subject">{draft.subject || "(Chưa có tiêu đề)"}</span>
              <time dateTime={draft.sent_at ?? draft.updated_at}>{timeFormat.format(new Date(draft.sent_at ?? draft.updated_at))}</time>
            </button>
            {open && <DraftCard key={draft.id + draft.updated_at} id={`mailDraft${draft.id}`} draft={draft} email={email} canSend={canSend}
              source={mails.find((mail) => mail.id === draft.reply_to)} onChange={onChange} onSent={onSent}
              notice={notices[draft.id] ?? ""} onNotice={(text) => setNotices((all) => ({ ...all, [draft.id]: text }))} />}
          </li>;
        })}</ul>}
    </aside>
  </div>;
}

function DraftCard({ id, draft, source, email, canSend, onChange, onSent, notice, onNotice }: {
  id: string; draft: MailDraft; source?: Mail; email: string; canSend: boolean;
  onChange: DraftsProps["onChange"]; onSent: () => void; notice: string; onNotice: (text: string) => void;
}) {
  const [editing, setEditing] = useState(draft.status === "draft" || draft.status === "failed");
  const [to, setTo] = useState(draft.recipients.join(", "));
  const [subject, setSubject] = useState(draft.subject);
  const [body, setBody] = useState(draft.body);
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [asking, setAsking] = useState<"send" | "delete" | null>(null);

  const dirty = to !== draft.recipients.join(", ") || subject !== draft.subject || body !== draft.body;
  const blanks = [...new Set((subject + "\n" + body).match(PLACEHOLDER) ?? [])];

  async function run(label: string, action: () => Promise<MailDraft>) {
    setBusy(label);
    setError("");
    if (notice) onNotice("");
    try {
      onChange(draft.id, await action());  // a new updated_at remounts the card with the saved text
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy("");
    }
  }
  const save = () => editMailDraft(draft.id, { recipients: splitAddresses(to), subject, body, updated_at: draft.updated_at });

  // Saved first when edited: a file change reloads the card from the server.
  async function addFiles(added: File[]) {
    const problem = fileProblem(draft.attachments, added);
    if (problem) { setError(problem); return; }
    await run("Đang tải tệp", async () => {
      let next = dirty ? await save() : draft;
      for (const [index, file] of added.entries()) {
        try {
          next = await attachMailFile(draft.id, file);
        } catch (failure) {
          const remaining = added.slice(index + 1).map((item) => item.name).join(", ");
          onNotice(`${errorText(failure)} Không xác nhận đính kèm được ${file.name}.${remaining ? ` Chưa thử: ${remaining}.` : ""}`);
          return await getMailDraft(draft.id).catch(() => next);
        }
      }
      return next;
    });
  }

  return <div id={id} className="mail-draft">
    {source && <p className="doc-meta">Trả lời thư: <b>{source.subject}</b></p>}
    {draft.warnings.length > 0 && <p className="mail-warning" role="note">
      AI đã viết {draft.warnings.join(", ")}, mà nội dung bạn nhập và thư được trả lời không nêu (có thể lấy từ thư khác trong hộp thư). Hãy kiểm tra lại.</p>}
    {draft.error && <p className="status-bar error">{draft.error}</p>}

    {editing ? <div className="mail-draft__form">
      <label>Người nhận<input className="input-field" value={to} disabled={Boolean(busy)} onChange={(event) => setTo(event.currentTarget.value)} /></label>
      <label>Tiêu đề<input className="input-field" value={subject} maxLength={200} disabled={Boolean(busy)} onChange={(event) => setSubject(event.currentTarget.value)} /></label>
      <label>Nội dung<textarea className="input-field" rows={10} value={body} maxLength={5000} disabled={Boolean(busy)} onChange={(event) => setBody(event.currentTarget.value)} /></label>
      {blanks.length > 0 && <p className="mail-warning">Còn chỗ cần điền: {blanks.join(", ")}</p>}
      <FileList files={draft.attachments} disabled={Boolean(busy)} onRemove={(index) => void run("Đang bỏ tệp", async () => {
        if (dirty) await save();
        return detachMailFile(draft.id, draft.attachments[index].id);
      })} />
      <label className="mail-confirm">
        <input type="checkbox" checked={checked} disabled={Boolean(busy)} onChange={(event) => setChecked(event.currentTarget.checked)} />
        Tôi đã đọc lại thư và muốn gửi đúng nội dung này
      </label>
      <div className="mail-draft__actions">
        <button type="button" className="btn" disabled={Boolean(busy) || !checked || blanks.length > 0 || !to.trim() || !subject.trim() || !body.trim()}
          onClick={() => void run("Đang duyệt", async () => {
            const shown = dirty ? await save() : draft;
            return approveMailDraft(draft.id, shown.updated_at, draft.attachments.map((file) => file.id));
          })}>
          <ButtonLabel pending={busy === "Đang duyệt" ? busy : undefined}>Duyệt thư</ButtonLabel>
        </button>
        <button type="button" className="btn btn-secondary" disabled={Boolean(busy) || !dirty} onClick={() => void run("Đang lưu", save)}>
          <ButtonLabel pending={busy === "Đang lưu" ? busy : undefined}>Lưu nháp</ButtonLabel>
        </button>
        <FilePicker id={`mailDraftFiles${draft.id}`} disabled={Boolean(busy)} onPick={(added) => void addFiles(added)} />
        {draft.status === "approved" && <button type="button" className="btn btn-quiet" disabled={Boolean(busy)} onClick={() => setEditing(false)}>Thôi sửa</button>}
        <button type="button" className="btn btn-quiet danger-text" disabled={Boolean(busy)} onClick={() => setAsking("delete")}>Xóa</button>
      </div>
    </div> : <div className="mail-draft__locked">
      <p className="doc-meta">Tới: {draft.recipients.join(", ")}</p>
      <h3>{draft.subject}</h3>
      <p className="mail-draft__body">{draft.body}</p>
      <FileList files={draft.attachments} />
      <div className="mail-draft__actions">
        {draft.status === "approved" && <>
          <button type="button" className="btn" disabled={!canSend || Boolean(busy)} onClick={() => setAsking("send")}
            title={canSend ? undefined : "Cần cấp quyền gửi trước"}><StudyIcon name="send" />Gửi thư</button>
          <button type="button" className="btn btn-secondary" disabled={Boolean(busy)} onClick={() => setEditing(true)}>Sửa (bỏ duyệt)</button>
        </>}
        {draft.status === "sent" && draft.gmail_id &&
          <a className="btn btn-secondary" href={gmailLink(email, draft.gmail_id)} target="_blank" rel="noreferrer">Xem trong Gmail</a>}
        {draft.status !== "sending" && draft.status !== "approved" &&
          <button type="button" className="btn btn-quiet danger-text" onClick={() => setAsking("delete")}>Xóa khỏi danh sách</button>}
      </div>
    </div>}
    {(error || notice) && <p className="status-bar error" role="alert">{error || notice}</p>}

    {asking === "send" && <ActionDialog title="Gửi thư này?" submitLabel="Gửi ngay"
      description={`Thư “${draft.subject}” sẽ được gửi từ ${email} tới ${draft.recipients.join(", ")}. Gửi rồi thì không thu hồi được.`}
      onClose={() => setAsking(null)} onSubmit={async () => {
        const sent = await sendMailDraft(draft.id, draft.digest ?? "");
        onChange(draft.id, sent);
        onSent();
      }} />}
    {asking === "delete" && <ActionDialog title="Xóa thư này khỏi NoteStudy?" danger submitLabel="Xóa"
      description={draft.status === "sent" ? "Thư đã gửi vẫn nằm trong Gmail của bạn." : "Bản nháp sẽ mất."}
      onClose={() => setAsking(null)} onSubmit={async () => {
        await deleteMailDraft(draft.id);
        onChange(draft.id, null);
      }} />}
  </div>;
}

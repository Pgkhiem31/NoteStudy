import { AppNav, mailHref } from "../AppNav";
import type { MailView } from "../AppNav";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ApiError, connectMail, disconnectMail, getMailbox, setMailSenders, setMailTasks, syncMail } from "../api";
import type { Mail, MailDraft, MailTask, Mailbox, Provider } from "../api";
import { ButtonLabel, LoadingStatus } from "../Loading";
import { ActionDialog, Brand } from "../NoteManagement";
import { StudyIcon } from "../StudyIcon";
import { errorText, timeFormat } from "./format";
import { MailAssistant } from "./MailAssistant";
import { MAIL_RETURN, MailConnect, startConnect } from "./MailConnect";
import { COMPOSE_FIELD, MailDrafts } from "./MailDrafts";
import { MailDeadlines } from "./MailDeadlines";
import { MailList } from "./MailList";
import "./mail.css";

export { MAIL_RETURN, MAIL_STATE } from "./MailConnect";

/** The study mailbox page: loads the mailbox, finishes a Google sign-in, and lays out its parts. */
export function MailWorkspace({ view }: { view: MailView }) {
  const [box, setBox] = useState<Mailbox | null>(null);
  const [loadError, setLoadError] = useState("");
  const [error, setError] = useState("");
  const [provider, setProvider] = useState<Provider>("gemini");
  const [syncing, setSyncing] = useState("");
  const [senders, setSenders] = useState("");
  const [leaving, setLeaving] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [replyTo, setReplyTo] = useState<Mail | null>(null);

  useEffect(() => {
    const request = new AbortController();
    // Back from Google: main.tsx kept the code; it is exchanged once, then forgotten.
    const returned = sessionStorage.getItem(MAIL_RETURN);
    sessionStorage.removeItem(MAIL_RETURN);
    const connecting = returned === null ? Promise.resolve() : returned.startsWith("error:")
      ? Promise.reject(new ApiError("Bạn chưa cho phép NoteStudy đọc Gmail.", 400))
      : connectMail(returned, window.location.origin).then(() => undefined);
    connecting.catch((failure) => setError(errorText(failure)))
      .then(() => getMailbox(request.signal))
      .then((loaded) => { if (!request.signal.aborted) { setBox(loaded); setSenders(loaded.account?.senders.join(", ") ?? ""); } })
      .catch((failure) => { if (!request.signal.aborted) setLoadError(errorText(failure)); });
    return () => request.abort();
  }, [retryKey]);

  async function sync() {
    setError("");
    let added = 0;
    try {
      for (let more = true; more;) {
        setSyncing(`Đang đọc thư mới${added ? ` (đã thêm ${added})` : ""}`);
        const result = await syncMail(provider);
        added += result.added;
        more = result.more;
      }
      setBox(await getMailbox());
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setSyncing("");
    }
  }

  async function saveSenders(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const account = await setMailSenders(senders.split(/[,\s]+/).filter(Boolean));
      setBox((current) => current && { ...current, account });
      setSenders(account.senders.join(", "));
    } catch (failure) {
      setError(errorText(failure));
    }
  }

  async function saveTasks(mail: Mail, tasks: MailTask[]) {
    const put = (next: Mail) => setBox((current) => current && { ...current, mails: current.mails.map((item) => item.id === mail.id ? next : item) });
    put({ ...mail, tasks });
    try {
      await setMailTasks(mail.id, tasks);
    } catch (failure) {
      setError(errorText(failure));
      put(mail);
    }
  }

  function toggleTask(mail: Mail, index: number) {
    const tasks = mail.tasks.map((task, at) => at === index ? { ...task, done: !task.done } : task);
    void saveTasks(mail, tasks);
  }

  function putDraft(id: number, next: MailDraft | null) {
    setBox((current) => current && { ...current, drafts: next === null
      ? current.drafts.filter((draft) => draft.id !== id)
      : current.drafts.some((draft) => draft.id === id)
        ? current.drafts.map((draft) => draft.id === id ? next : draft) : [next, ...current.drafts] });
  }

  function reply(mail: Mail) {
    setReplyTo(mail);
    window.location.hash = mailHref("compose");
  }

  // Opening "Soạn thư" for a reply puts the cursor where the student says what to write.
  useEffect(() => {
    if (view === "compose" && replyTo) document.getElementById(COMPOSE_FIELD)?.focus();
  }, [view, replyTo]);

  const header = <header className="app-header">
    <div className="workspace-navigation"><Brand /></div>
    <AppNav route={{ page: "mail", view }} />
  </header>;
  if (!box) {
    return <>{header}<main className="mail-page">
      {loadError ? <div className="mail-card" role="alert"><p>{loadError}</p>
        <button type="button" className="btn btn-secondary" onClick={() => { setLoadError(""); setRetryKey((key) => key + 1); }}>Tải lại</button></div>
        : <LoadingStatus className="loading-center" label="Đang mở hộp thư học tập" />}
    </main></>;
  }
  const account = box.account;
  const waiting = box.drafts.filter((draft) => draft.status === "draft" || draft.status === "approved").length;
  return <>{header}<main className="mail-page">
    {error && <p className="mail-alert" role="alert">{error}</p>}
    {!account ? <MailConnect clientId={box.client_id} scope={box.scope} /> : <>
      <section className="mail-hero" aria-labelledby="mailTitle">
        <div>
          <span className="mail-eyebrow"><StudyIcon name="mail" />{account.email}</span>
          <h1 id="mailTitle">Hộp thư học tập</h1>
          <p>{account.synced_at ? "Đồng bộ lần cuối " + timeFormat.format(new Date(account.synced_at)) : "Chưa đồng bộ lần nào."}</p>
        </div>
        <div className="mail-hero__actions">
          <label className="model-field">Mô hình
            <select value={provider} disabled={Boolean(syncing)} onChange={(event) => setProvider(event.currentTarget.value === "ollama" ? "ollama" : "gemini")}>
              <option value="gemini">Gemini</option><option value="ollama">Ollama (cục bộ)</option>
            </select>
          </label>
          <button type="button" className="btn btn-light" disabled={Boolean(syncing)} onClick={() => void sync()}>
            <ButtonLabel pending={syncing || undefined}><StudyIcon name="sync" />Đồng bộ thư</ButtonLabel>
          </button>
        </div>
      </section>
      <nav className="view-tabs mail-tabs" aria-label="Chức năng hộp thư">
        {([["inbox", "Quản lý thư"], ["compose", "Soạn thư"]] as const).map(([key, label]) =>
          <a key={key} href={mailHref(key)} aria-current={view === key ? "page" : undefined} className={view === key ? "active" : ""}>
            {label}{key === "compose" && waiting > 0 && <span className="mail-tabs__count" aria-label={`${waiting} thư chờ duyệt hoặc gửi`}>{waiting}</span>}
          </a>)}
      </nav>
      {view === "inbox" ? <div className="mail-grid">
        <aside className="mail-side">
          <MailDeadlines mails={box.mails} onToggle={(mail, index) => void toggleTask(mail, index)} />
          <details className="mail-card mail-settings">
            <summary><StudyIcon name="filter" />Người gửi được đọc</summary>
            <form onSubmit={(event) => void saveSenders(event)}>
              <label htmlFor="mailSenders">Địa chỉ hoặc tên miền, cách nhau bằng dấu phẩy</label>
              <input id="mailSenders" className="input-field" value={senders} onChange={(event) => setSenders(event.currentTarget.value)} />
              <div><button type="submit" className="btn btn-secondary">Lưu bộ lọc</button>
                <button type="button" className="btn btn-quiet danger-text" onClick={() => setLeaving(true)}>Ngắt kết nối Gmail</button></div>
            </form>
          </details>
        </aside>
        <div className="mail-main">
          <MailAssistant email={account.email} provider={provider} />
          <MailList mails={box.mails} email={account.email} onToggle={toggleTask} onUpdateTasks={(mail, tasks) => void saveTasks(mail, tasks)} onReply={reply} />
        </div>
      </div> : <MailDrafts drafts={box.drafts} mails={box.mails} email={account.email} provider={provider} canSend={account.can_send}
        replyTo={replyTo} onClearReply={() => setReplyTo(null)} onChange={putDraft}
        onGrant={box.client_id ? () => startConnect(box.client_id!, box.scope) : null}
        onSent={() => void getMailbox().then((loaded) => setBox((current) => current && { ...current, account: loaded.account })).catch(() => {})} />}
    </>}
    {leaving && <ActionDialog title="Ngắt kết nối Gmail?" danger submitLabel="Ngắt kết nối"
      description="NoteStudy sẽ thu hồi quyền truy cập Gmail và xóa mọi thư, tóm tắt, hạn nộp và thư nháp đã lưu."
      onClose={() => setLeaving(false)} onSubmit={async () => {
        await disconnectMail();
        setBox((current) => current && { ...current, account: null, mails: [], drafts: [] });
      }} />}
  </main></>;
}

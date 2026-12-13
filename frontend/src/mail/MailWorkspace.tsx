import { AppNav, mailHref } from "../AppNav";
import type { MailView } from "../AppNav";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ApiError, connectMail, disconnectMail, getMailbox, setMailSenders, setMailTasks } from "../api";
import type { Mail, MailDraft, MailTask, Mailbox, Provider } from "../api";
import { LoadingStatus } from "../Loading";
import { ActionDialog, Brand } from "../NoteManagement";
import { StudyIcon } from "../StudyIcon";
import { errorText, timeFormat } from "./format";
import { MailAssistant } from "./MailAssistant";
import { MAIL_RETURN, MailConnect, startConnect } from "./MailConnect";
import { COMPOSE_FIELD, MailDrafts } from "./MailDrafts";
import { MailDeadlines } from "./MailDeadlines";
import { MailList } from "./MailList";
import { MAIL_SYNC_EVERY_MS, markMailSeen, requestMailSync, saveProvider, savedProvider, takeMailbox, useMailState } from "./mailSync";
import "./mail.css";

export { MAIL_RETURN, MAIL_STATE } from "./MailConnect";

/** The study mailbox page: loads the mailbox, finishes a Google sign-in, and lays out its parts. */
export function MailWorkspace({ view }: { view: MailView }) {
  const [box, setBox] = useState<Mailbox | null>(null);
  const [loadError, setLoadError] = useState("");
  const [error, setError] = useState("");
  const [provider, setProvider] = useState<Provider>(savedProvider);
  const [senders, setSenders] = useState("");
  const [leaving, setLeaving] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [replyTo, setReplyTo] = useState<Mail | null>(null);
  const pendingTasks = useRef(new Map<number, { tasks: MailTask[]; saved: MailTask[]; queue: Promise<void> }>());
  const [fresh, setFresh] = useState<ReadonlySet<number>>(new Set());
  const { box: latest, unseen, syncing, error: syncError } = useMailState();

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
      .then((loaded) => {
        if (request.signal.aborted) return;
        setBox(loaded);
        setSenders(loaded.account?.senders.join(", ") ?? "");
        takeMailbox(loaded);
        if (loaded.account) requestMailSync();  // opening the mailbox reads new mail at once
      })
      .catch((failure) => { if (!request.signal.aborted) setLoadError(errorText(failure)); });
    return () => request.abort();
  }, [retryKey]);

  // Mail read in the background joins the list; mail already shown keeps its unsaved task edits.
  useEffect(() => {
    if (!latest) return;
    setBox((current) => {
      if (!current) return current;
      const shown = new Map(current.mails.map((mail) => [mail.id, mail]));
      return { ...current, account: latest.account, mails: latest.mails.map((mail) => shown.get(mail.id) ?? mail) };
    });
  }, [latest]);

  // Mail that arrives while the inbox is open counts as seen, and keeps a "Mới" label until the page closes.
  useEffect(() => {
    if (view !== "inbox" || unseen.length === 0) return;
    const ids = markMailSeen();
    setFresh((current) => new Set([...current, ...ids]));
  }, [view, unseen]);

  function chooseProvider(next: Provider) {
    setProvider(next);
    saveProvider(next);
  }

  async function saveSenders(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const account = await setMailSenders(senders.split(/[,\s]+/).filter(Boolean));
      setBox((current) => current && { ...current, account });
      setSenders(account.senders.join(", "));
      requestMailSync(true);  // read mail from the new senders now
    } catch (failure) {
      setError(errorText(failure));
    }
  }

  // Send full lists in order. If an older write fails, the newest list still carries its edits.
  function queueTasks(mail: Mail, change: (tasks: MailTask[]) => MailTask[]) {
    const pending = pendingTasks.current.get(mail.id) ?? { tasks: mail.tasks, saved: mail.tasks, queue: Promise.resolve() };
    const show = (tasks: MailTask[]) => {
      pending.tasks = tasks;
      setBox((current) => current && { ...current, mails: current.mails.map((item) => item.id === mail.id ? { ...item, tasks } : item) });
    };
    const tasks = change(pending.tasks);
    show(tasks);
    const run = pending.queue.then(async () => {
      if (pending.tasks !== tasks) return;
      try {
        pending.saved = (await setMailTasks(mail.id, tasks)).tasks;
      } catch (failure) {
        if (pending.tasks === tasks) {
          setError(errorText(failure));
          show(pending.saved);
        }
      }
    });
    pending.queue = run;
    pendingTasks.current.set(mail.id, pending);
    void run.then(() => { if (pending.queue === run) pendingTasks.current.delete(mail.id); });
  }

  const saveTasks = (mail: Mail, tasks: MailTask[]) => queueTasks(mail, () => tasks);

  function toggleTask(mail: Mail, index: number) {
    const flip = (tasks: MailTask[]) => tasks.map((task, at) => at === index ? { ...task, done: !task.done } : task);
    queueTasks(mail, flip);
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
    {(error || (account && syncError)) && <p className="mail-alert" role="alert">{error || syncError}</p>}
    {!account ? <MailConnect clientId={box.client_id} scope={box.scope} /> : <>
      <section className="mail-hero" aria-labelledby="mailTitle">
        <div>
          <span className="mail-eyebrow"><StudyIcon name="mail" />{account.email}</span>
          <h1 id="mailTitle">Hộp thư học tập</h1>
          <p role="status">{syncing ? "Đang đọc thư mới…"
            : account.synced_at ? "Đồng bộ lần cuối " + timeFormat.format(new Date(account.synced_at)) : "Đang chờ lần đồng bộ đầu tiên."}
            {" "}NoteStudy tự đọc thư mới mỗi {MAIL_SYNC_EVERY_MS / 60_000} phút khi đang mở.</p>
        </div>
        <div className="mail-hero__actions">
          <label className="model-field">Mô hình
            <select value={provider} onChange={(event) => chooseProvider(event.currentTarget.value === "ollama" ? "ollama" : "gemini")}>
              <option value="gemini">Gemini</option><option value="ollama">Ollama (cục bộ)</option>
            </select>
          </label>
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
          <MailList mails={box.mails} email={account.email} fresh={fresh} onToggle={toggleTask} onUpdateTasks={(mail, tasks) => void saveTasks(mail, tasks)} onReply={reply} />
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

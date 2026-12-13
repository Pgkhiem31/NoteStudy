import { useSyncExternalStore } from "react";
import { ApiError, getMailbox, syncMail } from "../api";
import type { Mail, Mailbox, Provider } from "../api";
import { errorText } from "./format";

/** Mail is synced only here, in the background, on every signed-in page; the student never has to press a button. */

export const MAIL_SYNC_EVERY_MS = 5 * 60_000;
const FIRST_SYNC_MS = 5_000;
const MIN_GAP_MS = 60_000;  // opening the mailbox syncs at once unless a sync ran within this time
const PROVIDER_KEY = "notestudy:mail-provider";
const seenKey = (userId: string) => `notestudy:mail-seen:${userId}`;

export function savedProvider(): Provider {
  return localStorage.getItem(PROVIDER_KEY) === "ollama" ? "ollama" : "gemini";
}

export function saveProvider(provider: Provider) {
  localStorage.setItem(PROVIDER_KEY, provider);
}

interface MailState {
  /** The latest mailbox read, so an open mailbox page can show mail found in the background. */
  box: Mailbox | null;
  /** Mail added since the student last opened the inbox. */
  unseen: Mail[];
  /** Shown once per batch of new mail until dismissed. */
  notice: string;
  /** A sync is reading mail now. */
  syncing: boolean;
  /** Why the last sync failed; cleared by the next one that works. */
  error: string;
}

let userId = "";
let state: MailState = { box: null, unseen: [], notice: "", syncing: false, error: "" };
const listeners = new Set<() => void>();

function update(next: Partial<MailState>) {
  state = { ...state, ...next };
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export const useMailState = () => useSyncExternalStore(subscribe, () => state);

const newest = (mails: Mail[]) => mails.reduce((top, mail) => Math.max(top, mail.id), 0);

/** Record a freshly read mailbox: mail above the "seen" mark is new. The first read only sets the mark. */
export function takeMailbox(box: Mailbox) {
  const stored = userId ? localStorage.getItem(seenKey(userId)) : null;
  if (stored === null) {
    if (userId) localStorage.setItem(seenKey(userId), String(newest(box.mails)));
    update({ box, unseen: [] });
    return;
  }
  const seen = Number(stored) || 0;
  const unseen = box.mails.filter((mail) => mail.id > seen);
  const found = unseen.filter((mail) => !state.unseen.some((known) => known.id === mail.id));
  const notice = found.length === 0 ? state.notice
    : found.length === 1 ? `Thư mới: ${found[0].subject || "(không tiêu đề)"}` : `Có ${unseen.length} thư mới`;
  update({ box, unseen, notice });
}

/** The student has the inbox open: everything shown counts as seen. Returns the ids that were new. */
export function markMailSeen(): number[] {
  const fresh = state.unseen.map((mail) => mail.id);
  if (userId && state.box) localStorage.setItem(seenKey(userId), String(newest(state.box.mails)));
  if (fresh.length || state.notice) update({ unseen: [], notice: "" });
  return fresh;
}

export const dismissMailNotice = () => update({ notice: "" });

let running: Promise<number> | null = null;

/** Read all new mail, one batch per request. A second caller joins the run in progress. */
function syncMailbox(provider: Provider): Promise<number> {
  running ??= (async () => {
    let added = 0;
    update({ syncing: true });
    try {
      for (let more = true; more;) {
        const result = await syncMail(provider);
        added += result.added;
        more = result.more;
      }
      update({ error: "" });
      return added;
    } finally {
      running = null;
      update({ syncing: false });
    }
  })();
  return running;
}

let syncNow: ((force: boolean) => void) | null = null;

/** Sync now rather than at the next round: when the mailbox opens (unless one ran a moment ago) or the senders change. */
export const requestMailSync = (force = false) => syncNow?.(force);

/** Gmail is not linked, the link expired or Google refused: retrying will not help. (503 may be a passing outage.) */
const stops = (failure: unknown) => failure instanceof ApiError && [403, 404, 409].includes(failure.status);

/** Start the background sync for a signed-in user; returns the stop function. */
export function watchMail(user: string): () => void {
  userId = user;
  update({ box: null, unseen: [], notice: "", syncing: false, error: "" });
  let stopped = false;
  let last = 0;

  async function tick() {
    if (stopped || document.visibilityState !== "visible") return;
    last = Date.now();
    try {
      if (!state.box?.account) {
        const box = await getMailbox();
        if (stopped) return;
        takeMailbox(box);
      }
      if (!state.box?.account) return;  // no Gmail linked: check again next time
      const added = await syncMailbox(savedProvider());
      if (stopped) return;
      if (added > 0) {
        const box = await getMailbox();
        if (!stopped) takeMailbox(box);
      } else if (state.box?.account) {
        // Nothing new: only the time of the last sync changes, no need to read the whole mailbox again.
        update({ box: { ...state.box, account: { ...state.box.account, synced_at: new Date().toISOString() } } });
      }
    } catch (failure) {
      if (stopped) return;
      update({ error: errorText(failure) });  // shown on the mailbox page
      if (stops(failure)) stop();
    }
  }

  const soon = (force: boolean) => { if (force || Date.now() - last >= MIN_GAP_MS) void tick(); };
  const onVisible = () => { if (Date.now() - last >= MAIL_SYNC_EVERY_MS) void tick(); };
  const first = window.setTimeout(() => soon(false), FIRST_SYNC_MS);  // skipped if the mailbox page already synced
  const every = window.setInterval(() => void tick(), MAIL_SYNC_EVERY_MS);
  document.addEventListener("visibilitychange", onVisible);
  syncNow = soon;

  function stop() {
    if (syncNow === soon) syncNow = null;  // a newer watcher may own it already
    stopped = true;
    window.clearTimeout(first);
    window.clearInterval(every);
    document.removeEventListener("visibilitychange", onVisible);
  }
  return stop;
}

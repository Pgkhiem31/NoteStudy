import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import type { Session } from "@supabase/supabase-js";
import { authClient, loadAuth } from "./auth";
import { Landing } from "./Landing";
import { MailWorkspace } from "./mail/MailWorkspace";
import { NoteWorkspace } from "./NoteWorkspace";

function activeNote() {
  if (window.location.hash === "#mail") return "mail";
  const match = window.location.hash.match(/^#note\/([a-f\d]{8}(?:-[a-f\d]{4}){3}-[a-f\d]{12})$/i);
  return match?.[1];
}

export function App() {
  const [noteId, setNoteId] = useState(activeNote);
  const shownNote = useRef(noteId);
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [signingOut, setSigningOut] = useState(false);
  useEffect(() => {
    const onNavigate = () => {
      const next = activeNote();
      if (next === shownNote.current) return;  // a jump to a section of the same page scrolls instead
      shownNote.current = next;
      const swap = () => flushSync(() => setNoteId(next));
      if (document.startViewTransition && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
        document.startViewTransition(swap);
      } else swap();
      window.scrollTo({ top: 0, behavior: "instant" });
    };
    window.addEventListener("hashchange", onNavigate);
    return () => window.removeEventListener("hashchange", onNavigate);
  }, []);
  useEffect(() => {
    let active = true;
    let unsubscribe: (() => void) | undefined;
    void loadAuth().then(async () => {
      if (!active) return;
      const auth = authClient()?.auth;
      if (auth) {
        const { data } = auth.onAuthStateChange((_event, nextSession) => {
          if (active) setSession(nextSession);
        });
        unsubscribe = () => data.subscription.unsubscribe();
        const { data: initial, error: failure } = await auth.getSession();
        if (active) {
          setSession(initial.session);
          if (failure || new URLSearchParams(window.location.search).has("error")) {
            setError("Phiên đăng nhập chưa hoàn tất. Hãy đăng nhập lại.");
          }
        }
      }
    }).catch(() => {
      if (active) setError("Không tải được cấu hình đăng nhập. Hãy tải lại trang.");
    }).finally(() => {
      if (active) setReady(true);
    });
    return () => { active = false; unsubscribe?.(); };
  }, []);

  async function signOut() {
    if (signingOut) return;
    setSigningOut(true);
    try {
      const result = await authClient()?.auth.signOut({ scope: "local" });
      if (result?.error) throw result.error;
      setError("");
      window.location.hash = "";
    } catch {
      setError("Chưa thể đăng xuất. Hãy thử lại.");
    } finally {
      setSigningOut(false);
    }
  }

  if (ready && session && noteId === "mail") return <MailWorkspace key={session.user.id} />;
  if (ready && session && noteId) {
    return <NoteWorkspace key={session.user.id + noteId} noteId={noteId} />;
  }
  return <Landing key={session?.user.id ?? "visitor"} signedIn={Boolean(session)} ready={ready}
    error={error} signingOut={signingOut} signOut={() => void signOut()} />;
}

import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import type { Session } from "@supabase/supabase-js";
import { authClient, loadAuth } from "./auth";
import { AppNav, parseRoute, routeKey, type Route } from "./AppNav";
import { Landing } from "./Landing";
import { MailWatch } from "./mail/MailNotice";
import { MailWorkspace } from "./mail/MailWorkspace";
import { Brand, NoteManagement } from "./NoteManagement";
import { NoteWorkspace } from "./NoteWorkspace";

export function App() {
  const [route, setRoute] = useState<Route>(() => parseRoute());
  const shownRoute = useRef(routeKey(route));
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [signingOut, setSigningOut] = useState(false);
  useEffect(() => {
    const onNavigate = () => {
      const next = parseRoute();
      const key = routeKey(next);
      if (key === shownRoute.current) return;  // a jump to a section of the same page scrolls instead
      // Switching tabs of one note or of the mailbox keeps the page; only the shown panel changes.
      const panels = next.page === "note" ? `note/${next.noteId}/` : next.page === "mail" ? "mail/" : null;
      const samePage = panels !== null && shownRoute.current.startsWith(panels);
      shownRoute.current = key;
      const swap = () => flushSync(() => setRoute(next));
      if (samePage) { swap(); return; }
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

  let page;
  if (ready && session && route.page === "mail") page = <MailWorkspace key={session.user.id} view={route.view} />;
  else if (ready && session && route.page === "note") {
    page = <NoteWorkspace key={session.user.id + ":" + route.noteId} userId={session.user.id} noteId={route.noteId} view={route.view} />;
  } else if (ready && session && route.page === "notes") {
    page = <>
      <header className="app-header">
        <div className="workspace-navigation"><Brand /></div>
        <AppNav route={route} />
      </header>
      <main className="notes-page" key={session.user.id}><NoteManagement /></main>
    </>;
  } else {
    page = <Landing key={session?.user.id ?? "visitor"} signedIn={Boolean(session)} ready={ready}
      error={error} signingOut={signingOut} signOut={() => void signOut()} />;
  }
  // New mail is read in the background on every signed-in page. No key here: the pages use the user id as theirs, and
  // a sibling with the same key left the old page on screen. The watcher restarts on its own when userId changes.
  return <>{page}{ready && session && <MailWatch userId={session.user.id} />}</>;
}

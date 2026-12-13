import { useMailState } from "./mail/mailSync";
import { StudyIcon } from "./StudyIcon";

export type MailView = "inbox" | "compose";

export type Route =
  | { page: "home" }
  | { page: "notes" }
  | { page: "mail"; view: MailView }
  | { page: "note"; noteId: string; view: "chat" | "study" };

export function parseRoute(hash = window.location.hash): Route {
  if (hash === "#mail") return { page: "mail", view: "inbox" };
  if (hash === "#mail/compose") return { page: "mail", view: "compose" };
  if (hash === "#notes") return { page: "notes" };
  const match = hash.match(/^#note\/([a-f\d]{8}(?:-[a-f\d]{4}){3}-[a-f\d]{12})(\/study)?$/i);
  if (match) return { page: "note", noteId: match[1], view: match[2] ? "study" : "chat" };
  return { page: "home" };
}

/** The page and panel a route shows; section links of the landing page (#faq) keep the same page. */
export function routeKey(route: Route) {
  return route.page === "note" ? `note/${route.noteId}/${route.view}` : route.page === "mail" ? `mail/${route.view}` : route.page;
}

export const mailHref = (view: MailView) => view === "compose" ? "#mail/compose" : "#mail";

export function noteHref(noteId: string, view: "chat" | "study" = "chat") {
  return `#note/${noteId}${view === "study" ? "/study" : ""}`;
}

const ITEMS = [
  { id: "home", label: "Trang chủ", icon: "logo", href: "#" },
  { id: "notes", label: "Sổ tay", icon: "library", href: "#notes" },
  { id: "mail", label: "Hộp thư", icon: "mail", href: "#mail" },
] as const;

/** Feature bar shown on every signed-in page. Inside a note, "Sổ tay" is the current item. */
export function AppNav({ route }: { route: Route }) {
  const current = route.page === "note" ? "notes" : route.page;
  const unseen = useMailState().unseen.length;
  return (
    <nav className="app-nav" aria-label="Chức năng">
      {ITEMS.map((item) => (
        <a key={item.id} href={item.href} className="app-nav__item" aria-current={item.id === current ? "page" : undefined}>
          <StudyIcon name={item.icon} /><span>{item.label}</span>
          {item.id === "mail" && unseen > 0 && <span className="app-nav__count" aria-label={`${unseen} thư mới`}>{unseen > 99 ? "99+" : unseen}</span>}
        </a>
      ))}
    </nav>
  );
}

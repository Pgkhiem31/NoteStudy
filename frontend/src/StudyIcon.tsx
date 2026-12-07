import type { ReactNode } from "react";

const icons = {
  logo: <><path d="M4.5 4.5h5a3 3 0 0 1 3 3v12a3 3 0 0 0-3-3h-5z" /><path d="M12.5 7.5a3 3 0 0 1 3-3h4v12h-4a3 3 0 0 0-3 3M7 8h2.5m-2.5 3h2.5" /></>,
  library: <><rect x="3" y="4" width="5" height="16" rx="1" /><rect x="8" y="4" width="5" height="16" rx="1" /><path d="m14 6 4-1 3 14-4 1z" /></>,
  filter: <><path d="M4 7h16M4 17h16" /><rect x="7" y="4" width="4" height="6" rx="1" fill="var(--ice)" /><rect x="13" y="14" width="4" height="6" rx="1" fill="var(--ice)" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  summary: <><path d="M7 3h7l4 4v14H6V3zM14 3v5h4M9 12h6m-6 4h6" /></>,
  explain: <><circle cx="10.5" cy="10.5" r="5.5" /><path d="m15 15 4 4M8 10.5h5m-2.5-2.5v5" /></>,
  quiz: <><path d="M6 6h3m4 0h5M6 12h3m4 0h5M6 18h3m4 0h5" /><circle cx="4" cy="6" r=".5" /><circle cx="4" cy="12" r=".5" /><circle cx="4" cy="18" r=".5" /></>,
  send: <path d="M12 19V5m-5 5 5-5 5 5" />,
  trash: <><path d="M4 7h16M10 11v6m4-6v6M6 7l1 13h10l1-13M9 7V4h6v3" /></>,
} satisfies Record<string, ReactNode>;

export function StudyIcon({ name }: { name: keyof typeof icons }) {
  return <svg className="icon" aria-hidden="true" viewBox="0 0 24 24">{icons[name]}</svg>;
}

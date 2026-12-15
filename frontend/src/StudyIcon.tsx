import type { ReactNode } from "react";
import brandLogo from "./assets/logo.png";

const icons = {
  search: <><circle cx="10.5" cy="10.5" r="7" /><path d="m16 16 5 5" /></>,
  logo: <><path d="M4.5 4.5h5a3 3 0 0 1 3 3v12a3 3 0 0 0-3-3h-5z" /><path d="M12.5 7.5a3 3 0 0 1 3-3h4v12h-4a3 3 0 0 0-3 3M7 8h2.5m-2.5 3h2.5" /></>,
  library: <><rect x="3" y="4" width="5" height="16" rx="1" /><rect x="8" y="4" width="5" height="16" rx="1" /><path d="m14 6 4-1 3 14-4 1z" /></>,
  filter: <><path d="M4 7h16M4 17h16" /><rect x="7" y="4" width="4" height="6" rx="1" fill="var(--ice)" /><rect x="13" y="14" width="4" height="6" rx="1" fill="var(--ice)" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  summary: <><path d="M7 3h7l4 4v14H6V3zM14 3v5h4M9 12h6m-6 4h6" /></>,
  explain: <><circle cx="10.5" cy="10.5" r="5.5" /><path d="m15 15 4 4M8 10.5h5m-2.5-2.5v5" /></>,
  quiz: <><path d="M6 6h3m4 0h5M6 12h3m4 0h5M6 18h3m4 0h5" /><circle cx="4" cy="6" r=".5" /><circle cx="4" cy="12" r=".5" /><circle cx="4" cy="18" r=".5" /></>,
  send: <path d="M12 19V5m-5 5 5-5 5 5" />,
  brain: <><path d="M12 5.5A2.5 2.5 0 0 0 7.2 4.6 2.5 2.5 0 0 0 5 8a3 3 0 0 0-.6 5.3A2.8 2.8 0 0 0 7 17.5a2.5 2.5 0 0 0 5 .5z" />
    <path d="M12 5.5a2.5 2.5 0 0 1 4.8-.9A2.5 2.5 0 0 1 19 8a3 3 0 0 1 .6 5.3 2.8 2.8 0 0 1-2.6 4.2 2.5 2.5 0 0 1-5 .5M12 5.5V18" />
    <path d="M8.5 9.5a2 2 0 0 0 2 1.5M15.5 9.5a2 2 0 0 1-2 1.5M9 14.5h1.5m4.5 0h-1.5" /></>,
  back: <path d="m14.5 6-6 6 6 6" />,
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  cross: <path d="M6.5 6.5l11 11m0-11-11 11" />,
  stop: <rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor" />,
  trash: <><path d="M4 7h16M10 11v6m4-6v6M6 7l1 13h10l1-13M9 7V4h6v3" /></>,
  mail: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="m4 7 8 6 8-6" /></>,
  calendar: <><rect x="4" y="5" width="16" height="15" rx="2" /><path d="M4 10h16M8 3v4m8-4v4" /></>,
  sync: <><path d="M20 11a8 8 0 0 0-14.7-4.4L4 8m0-5v5h5M4 13a8 8 0 0 0 14.7 4.4L20 16m0 5v-5h-5" /></>,
  spark: <path d="M12 3v4m0 10v4M3 12h4m10 0h4M6 6l2.5 2.5m7 7L18 18M6 18l2.5-2.5m7-7L18 6" />,
  shield: <><path d="M12 3 5 6v5c0 4.5 3 8.5 7 10 4-1.5 7-5.5 7-10V6z" /><path d="m9 12 2 2 4-4" /></>,
  cards: <><rect x="3" y="7" width="13" height="13" rx="2" /><path d="M8 4h11a2 2 0 0 1 2 2v11" /></>,
} satisfies Record<string, ReactNode>;

export function StudyIcon({ name }: { name: keyof typeof icons }) {
  if (name === "logo") return <img className="icon icon--logo" src={brandLogo} alt="" aria-hidden="true" />;
  return <svg className="icon" aria-hidden="true" viewBox="0 0 24 24">{icons[name]}</svg>;
}

import { createRoot } from "react-dom/client";
import { App } from "./App";
import { ErrorBoundary } from "./ErrorBoundary";
import { MAIL_RETURN, MAIL_STATE } from "./mail/MailWorkspace";
import "./styles.css";
import "./landing.css";

// Google sends the student back here with ?code&state after they choose a Gmail. The code is set aside before the
// sign-in library starts, which would otherwise take it for its own.
const returned = new URLSearchParams(window.location.search);
if (returned.get("state") && returned.get("state") === sessionStorage.getItem(MAIL_STATE)) {
  sessionStorage.removeItem(MAIL_STATE);
  sessionStorage.setItem(MAIL_RETURN, returned.get("code") ?? "error:" + (returned.get("error") ?? "denied"));
  window.history.replaceState(null, "", window.location.pathname + "#mail");
}

createRoot(document.getElementById("root")!).render(<ErrorBoundary><App /></ErrorBoundary>);

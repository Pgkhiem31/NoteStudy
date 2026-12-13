import pdfLogo from "./assets/logos/pdf.svg";
import wordLogo from "./assets/logos/word.svg";
import powerpointLogo from "./assets/logos/powerpoint.svg";

const logos: Record<string, string> = { pdf: pdfLogo, docx: wordLogo, pptx: powerpointLogo };

/** The PDF, Word or PowerPoint logo for a file name; nothing for other types. Decorative: the name says the type. */
export function FileIcon({ name }: { name: string }) {
  const logo = logos[name.split(".").pop()?.toLowerCase() ?? ""];
  return logo ? <img className="file-icon" src={logo} alt="" aria-hidden="true" /> : <span className="file-icon" aria-hidden="true" />;
}

/**
 * Where an upload stands: a bar that runs while the file is being sent or indexed, a still track while it waits,
 * nothing on error. The words carry the state, so the bar is decorative.
 */
export function FileProgress({ status, label }: { status: "waiting" | "busy" | "ready" | "error"; label: string }) {
  return <div className={"file-progress " + status}>
    {(status === "waiting" || status === "busy") && <span className="file-bar" aria-hidden="true" />}
    <span className="file-state">
      {status === "busy" ? <span className="working-text">{label}</span> : label}
    </span>
  </div>;
}

/** Placeholder rows, shaped like the files, while the library loads. */
export function DocSkeleton() {
  return <div className="doc-skeleton" role="status">
    <span className="sr-only">Đang tải tài liệu</span>
    {[0, 1, 2].map((row) => <span key={row} className="doc-skeleton-row" aria-hidden="true"><i /><b /></span>)}
  </div>;
}

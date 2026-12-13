import type { ReactNode } from "react";

export function Spinner() {
  return <span className="spinner" aria-hidden="true" />;
}

export function LoadingStatus({ label, className, visible }: { label: string; className?: string; visible?: boolean }) {
  return <p className={className} role="status"><Spinner /><span className={visible ? undefined : "sr-only"}>{label}</span></p>;
}

export function ButtonLabel({ pending, children }: { pending?: string; children: ReactNode }) {
  return <span className="button-label">
    <span className={pending ? "button-label-hidden" : undefined} aria-hidden={pending ? true : undefined}>{children}</span>
    {pending && <span className="button-spinner"><Spinner /><span className="sr-only">{pending}</span></span>}
  </span>;
}

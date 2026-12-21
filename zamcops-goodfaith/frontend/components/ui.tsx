"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { tone } from "@/lib/format";

export function PageHead({ eyebrow, title, lead, actions }: { eyebrow?: string; title: string; lead?: string; actions?: ReactNode }) {
  return (
    <header className="page-head">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {lead && <p>{lead}</p>}
      </div>
      {actions && <div className="row">{actions}</div>}
    </header>
  );
}

export const Badge = ({ status, label }: { status: string; label?: string }) => (
  <span className={`badge ${tone(status)}`}>{label ?? status.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase())}</span>
);

/** Nothing to list: say what is missing and, where there is one, the next step. */
export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="pf-empty">
      <h2 className="st-h">{title}</h2>
      {children && <p className="st-empty">{children}</p>}
      {action}
    </div>
  );
}

export function Field({ label, hint, error, children, htmlFor }: { label: string; hint?: ReactNode; error?: string; children: ReactNode; htmlFor: string }) {
  return (
    <div className="field">
      <label htmlFor={htmlFor}>{label}</label>
      {children}
      {hint && !error && <span className="hint">{hint}</span>}
      {error && <span className="err" role="alert">{error}</span>}
    </div>
  );
}

export const Alert = ({ kind = "", children }: { kind?: "" | "red" | "green"; children: ReactNode }) => (
  <div className={`callout ${kind}`} role={kind === "red" ? "alert" : "status"}>{children}</div>
);

export const LinkBtn = ({ href, children, kind = "" }: { href: string; children: ReactNode; kind?: string }) => (
  <Link href={href} className={`btn ${kind}`}>{children}</Link>
);

export const Loading = () => <p className="st-empty" role="status">One moment…</p>;
export const LoadError = ({ message = "Could not load this.", retry }: { message?: string; retry?: () => void }) => (
  <Alert kind="red"><div className="row spread"><span>{message || "Could not load this."}</span>{retry && <button className="btn small ghost" onClick={retry}>Try again</button>}</div></Alert>
);

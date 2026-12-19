"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft, Check, X, Ban, RotateCcw, Music2, FileText, Disc3,
  Paperclip, Trash2, IdCard, MapPin, Wallet, Users, FilePlus2,
  KeyRound, Copy, Bell, Download,
} from "lucide-react";
import { Panel, Th, Td, StatusBadge } from "@/components/admin/widgets";
import { Field, Input, Select, Textarea } from "@/components/zam/Input";
import { FilePicker } from "@/components/zam/FilePicker";
import { ApplicationPanel, AdminDocDownload } from "@/components/admin/ApplicationPanel";
import { RegisterCard } from "@/components/admin/RegisterCard";
import { useAdminData } from "@/lib/adminClient";
import { formatDate } from "@/lib/format";
import { uploadFor } from "@/lib/works";
import { Avatar } from "@/components/zam/Misc";
import { toast } from "sonner";
import type { MemberDocType, UploadFile } from "@/types";

const DOC_TYPES: MemberDocType[] = [
  "Clearance Letter",
  "Work Declaration",
  "Deed of Assignment",
  "Contract",
  "ID Document",
  "Other",
];

export default function AdminMemberDetailPage() {
  const { id } = useParams<{ id: string }>();
  const {
    members, singles, works, albums, uploads, memberDocuments,
    setMemberStatus, attachDocument, removeDocument, resetMemberPassword, verifyMemberEmail, setMemberExpiry, sendNotice, loading, reload,
  } = useAdminData();

  const member = members.find((m) => m.id === id);
  const mSingles = singles.filter((s) => s.ownerId === id);
  const mWorks = works.filter((w) => w.ownerId === id);
  const mAlbums = albums.filter((a) => a.ownerId === id);
  const mUploads = uploads.filter((u) => u.ownerId === id);
  const mDocs = memberDocuments.filter((d) => d.ownerId === id);

  // The scanned NRC/passport a member attaches under Profile → Document
  // uploads, matched the same way a work's studio letter is (lib/works.ts) —
  // `member.nrcOrPassport` above is only the ID number they typed, not this.
  const nrcUpload = member
    ? uploadFor(
        { ownerId: member.id, title: member.fullName },
        uploads,
        "Document",
        member.nrcDocument,
        "NRC / Passport copy",
      )
    : undefined;

  const [busy, setBusy] = useState(false);
  const [tempPassword, setTempPassword] = useState("");
  const [copied, setCopied] = useState(false);
  const act = async (status: string) => {
    setBusy(true);
    await setMemberStatus(id, status);
    setBusy(false);
  };

  const doReset = async () => {
    if (!window.confirm("Issue a temporary password for this member? Their current password stops working immediately.")) return;
    setBusy(true);
    const res = await resetMemberPassword(id);
    setBusy(false);
    if (res.ok) {
      setTempPassword(res.tempPassword);
      setCopied(false);
    }
  };

  const copyTemp = async () => {
    try {
      await navigator.clipboard.writeText(tempPassword);
      setCopied(true);
    } catch {
      /* clipboard unavailable — staff can select the text */
    }
  };

  if (loading && !member) {
    return <div className="grid h-64 place-items-center"><span className="h-7 w-7 animate-spin rounded-full border-2 border-zam-line border-t-zam-orange" /></div>;
  }
  if (!member) {
    return (
      <div className="py-16 text-center text-zam-muted">
        <p>Member not found.</p>
        <Link href="/admin/members" className="mt-3 inline-block text-zam-orange">← Back to members</Link>
      </div>
    );
  }

  const s = member.membershipStatus;

  return (
    <div className="space-y-6">
      <Link href="/admin/members" className="inline-flex items-center gap-1.5 text-sm font-semibold text-zam-muted hover:text-zam-ink">
        <ArrowLeft size={16} /> All members
      </Link>

      {/* Header */}
      <div className="card flex flex-wrap items-center justify-between gap-4 p-5">
        <div className="flex items-center gap-4">
          <Avatar name={member.stageName || member.fullName} src={member.profilePhoto || undefined} size={56} />
          <div>
            <h1 className="text-xl font-extrabold text-zam-ink">{member.fullName}</h1>
            <p className="text-sm text-zam-muted">
              {member.stageName ? `${member.stageName} · ` : ""}{member.role} · <span className="font-mono">{member.memberNumber}</span>
            </p>
            <div className="mt-1.5"><StatusBadge status={s} /></div>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {(s === "Pending" || s === "Rejected") && <Btn tone="approve" busy={busy} onClick={() => act("Active")} icon={<Check size={15} />} label="Approve" />}
          {s === "Pending" && <Btn tone="reject" busy={busy} onClick={() => act("Rejected")} icon={<X size={15} />} label="Reject" />}
          {s === "Active" && <Btn tone="reject" busy={busy} onClick={() => act("Suspended")} icon={<Ban size={15} />} label="Suspend" />}
          {(s === "Suspended" || s === "Lapsed") && <Btn tone="approve" busy={busy} onClick={() => act("Active")} icon={<RotateCcw size={15} />} label="Reactivate" />}
          {!member.emailVerified && (
            <button
              onClick={async () => {
                setBusy(true);
                try { await verifyMemberEmail(member.id); } finally { setBusy(false); }
              }}
              disabled={busy}
              title="Use when the member's code never arrived"
              className="inline-flex items-center gap-1.5 rounded-xl bg-zam-canvas px-4 py-2 text-sm font-semibold text-zam-muted transition hover:bg-zam-canvas disabled:opacity-40"
            >
              <Check size={15} /> Confirm email
            </button>
          )}
          <button
            onClick={doReset}
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-xl bg-zam-canvas px-4 py-2 text-sm font-semibold text-zam-muted transition hover:bg-zam-canvas disabled:opacity-40"
          >
            <KeyRound size={15} /> Reset password
          </button>
        </div>
      </div>

      {tempPassword && (
        <div className="card flex flex-wrap items-center gap-3 border border-zam-amber/40 p-4">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-zam-amber/15 text-zam-amber"><KeyRound size={16} /></span>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold text-zam-ink">Temporary password issued — shown only once</p>
            <p className="text-xs text-zam-muted">
              Verify the member's identity, share it securely, and ask them to change it under Settings after signing in.
            </p>
          </div>
          <code className="rounded-lg bg-zam-canvas px-3 py-1.5 font-mono text-base font-bold tracking-wider text-zam-ink">{tempPassword}</code>
          <button
            onClick={copyTemp}
            className="inline-flex items-center gap-1.5 rounded-lg bg-zam-canvas px-3 py-1.5 text-xs font-semibold text-zam-muted hover:bg-zam-canvas"
          >
            <Copy size={13} /> {copied ? "Copied" : "Copy"}
          </button>
          <button
            onClick={() => setTempPassword("")}
            className="rounded-lg px-2 py-1.5 text-xs font-semibold text-zam-muted hover:text-zam-ink"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Profile */}
      <RegisterCard memberId={member.id} searchHint={member.stageName || member.fullName} />

      <Panel title="Profile">
        <div className="grid gap-x-8 gap-y-1 p-5 sm:grid-cols-2 lg:grid-cols-3">
          <Group icon={<IdCard size={14} />} title="Identity">
            <Row label="Full name" value={member.fullName} />
            <Row label="Pseudonym" value={member.stageName} />
            <Row label="NRC / passport" value={member.nrcOrPassport} />
            <FileRow label="NRC / passport scan" fileName={member.nrcDocument} uploadId={nrcUpload?.id} />
            <Row label="Date of birth" value={member.dateOfBirth} />
            <Row label="Gender" value={member.gender} />
          </Group>
          <Group icon={<MapPin size={14} />} title="Contact & location">
            <Row label="Email" value={member.email} />
            <Row label="Phone" value={member.phone} />
            <Row label="Province" value={member.province} />
            <Row label="District" value={member.district} />
            <Row label="Address" value={member.address} />
          </Group>
          <Group icon={<Wallet size={14} />} title="Payout">
            <Row label="Bank" value={member.bankName} />
            <Row label="Account" value={member.bankAccount} />
            <Row label="Mobile money" value={member.mobileMoneyNumber} />
            <Row label="Joined" value={formatDate(member.joinedAt)} />
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="text-zam-muted">Paid up until</span>
              <span className="inline-flex flex-wrap items-center justify-end gap-2 text-right font-medium text-zam-ink">
                <span>{member.membershipExpiresAt ? formatDate(member.membershipExpiresAt) : "Not recorded"}</span>
                <input
                  type="date"
                  aria-label="Set paid-up date"
                  defaultValue={member.membershipExpiresAt?.slice(0, 10) ?? ""}
                  onBlur={async (e) => {
                    if (e.target.value === (member.membershipExpiresAt?.slice(0, 10) ?? "")) return;
                    setBusy(true);
                    try { await setMemberExpiry(member.id, e.target.value); } finally { setBusy(false); }
                  }}
                  className="rounded-lg border border-zam-line px-2 py-1 text-xs"
                />
              </span>
            </div>
          </Group>
          <Group icon={<Users size={14} />} title="Next of kin">
            <Row label="Name" value={member.nextOfKinName} />
            <Row label="Phone" value={member.nextOfKinPhone} />
          </Group>
        </div>
      </Panel>

      {/* Official membership application — review, internal fields, approval */}
      <ApplicationPanel ownerId={id} onDecided={reload} />

      <MemberNoticePanel memberId={id} memberName={member.fullName} sendNotice={sendNotice} />

      {/* Songs / Works / Albums */}
      <div className="grid gap-6 lg:grid-cols-3">
        <ListPanel title="Submitted Songs" icon={<Music2 size={15} />} count={mSingles.length}
          rows={mSingles.map((x) => ({ id: x.id, main: x.title, sub: x.genre, status: x.status }))} />
        <ListPanel title="Work Declarations" icon={<FileText size={15} />} count={mWorks.length}
          rows={mWorks.map((x) => ({ id: x.id, main: x.title, sub: `${x.workType} · ${x.genre}`, status: x.status }))} />
        <ListPanel title="Albums" icon={<Disc3 size={15} />} count={mAlbums.length}
          rows={mAlbums.map((x) => ({ id: x.id, main: x.title, sub: `${x.tracks.length} tracks`, status: x.status }))} />
      </div>

      {/* Documents — official (generated/attached) and everything the artist
          has lodged with a submission (receipts, artwork, lyric sheets,
          masters), both here rather than staff having to find the latter by
          searching the site-wide Uploaded Files list for this one member. */}
      <DocumentsPanel
        docs={mDocs}
        onAttach={(p) => attachDocument({ ownerId: id, ...p })}
        onRemove={removeDocument}
      />
      <MemberUploadsPanel uploads={mUploads} />
    </div>
  );
}

function MemberNoticePanel({
  memberId,
  memberName,
  sendNotice,
}: {
  memberId: string;
  memberName: string;
  sendNotice: (payload: {
    title: string;
    message: string;
    href?: string;
    audience: "one" | "active" | "all";
    memberId?: string;
  }) => Promise<{ ok: true; sent: number } | { ok: false; error: string }>;
}) {
  const [title, setTitle] = useState("");
  const [message, setMessage] = useState("");
  const [href, setHref] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    const res = await sendNotice({ title, message, href, audience: "one", memberId });
    setBusy(false);
    if (!res.ok) {
      toast.error(res.error);
      return;
    }
    toast.success(`Notice sent to ${memberName}.`);
    setTitle("");
    setMessage("");
    setHref("");
  };

  return (
    <Panel title="Send an in-app notice">
      <form onSubmit={submit} className="space-y-3 p-5">
        <p className="flex items-center gap-1.5 text-sm text-zam-muted">
          <Bell size={14} /> Lands in {memberName}&apos;s Notifications (email/SMS follow their preferences).
        </p>
        <Field label="Title" required>
          <Input placeholder="Short subject" value={title} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <Field label="Message" required>
          <Textarea rows={3} placeholder="What should they know?" value={message} onChange={(e) => setMessage(e.target.value)} />
        </Field>
        <Field label="Open this page when tapped">
          <Select value={href} onChange={(e) => setHref(e.target.value)}>
            <option value="">No link</option>
            <option value="/support">Support</option>
            <option value="/works">Works</option>
            <option value="/documents">Documents</option>
            <option value="/royalties">Royalties</option>
            <option value="/application">Membership application</option>
            <option value="/settings">Settings</option>
          </Select>
        </Field>
        <button
          type="submit"
          disabled={busy || title.trim().length < 3 || message.trim().length < 8}
          className="inline-flex items-center gap-1.5 rounded-xl bg-zam-orange px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-zam-orange-dark disabled:opacity-40"
        >
          <Bell size={14} /> {busy ? "Sending…" : "Send notice"}
        </button>
      </form>
    </Panel>
  );
}

function Btn({ tone, busy, onClick, icon, label }: { tone: "approve" | "reject"; busy: boolean; onClick: () => void; icon: React.ReactNode; label: string }) {
  const tones = { approve: "bg-emerald-400/15 text-zam-green hover:bg-emerald-400/25", reject: "bg-red-400/15 text-zam-red hover:bg-red-400/25" };
  return (
    <button onClick={onClick} disabled={busy} className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-sm font-semibold transition disabled:opacity-40 ${tones[tone]}`}>
      {icon} {label}
    </button>
  );
}

function Group({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <div className="py-2">
      <p className="mb-1.5 flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-zam-muted">{icon} {title}</p>
      <div className="space-y-1">{children}</div>
    </div>
  );
}

function Row({ label, value }: { label: string; value?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 text-sm">
      <span className="text-zam-muted">{label}</span>
      <span className="text-right font-medium text-zam-ink">{value?.trim() ? value : "—"}</span>
    </div>
  );
}

// Like Row, but for a lodged file rather than a text value: a link to open it
// plus a download icon when the bytes are on file, "not uploaded" in red when
// a filename was recorded but nothing matches it, and "—" when nothing was
// ever lodged at all — a reviewer needs to tell those two apart.
function FileRow({ label, fileName, uploadId }: { label: string; fileName?: string; uploadId?: string }) {
  const name = fileName?.trim();
  return (
    <div className="flex items-baseline justify-between gap-3 text-sm">
      <span className="text-zam-muted">{label}</span>
      {!name ? (
        <span className="text-right font-medium text-zam-ink">—</span>
      ) : uploadId ? (
        <span className="flex items-center gap-1.5">
          <a
            href={`/api/admin/files/${uploadId}`}
            target="_blank"
            rel="noreferrer"
            className="max-w-[180px] truncate text-right font-semibold text-zam-orange hover:underline"
          >
            {name}
          </a>
          <a
            href={`/api/admin/files/${uploadId}?download=1`}
            title={`Download ${name}`}
            className="text-zam-muted hover:text-zam-ink"
          >
            <Download size={12} />
          </a>
        </span>
      ) : (
        <span className="text-right text-xs font-semibold text-zam-red">{name} — not uploaded</span>
      )}
    </div>
  );
}

function ListPanel({ title, icon, count, rows }: { title: string; icon: React.ReactNode; count: number; rows: { id: string; main: string; sub: string; status: string }[] }) {
  return (
    <Panel title={`${title} (${count})`}>
      {rows.length === 0 ? (
        <p className="px-5 py-6 text-center text-sm text-zam-muted">Nothing submitted yet.</p>
      ) : (
        <div className="divide-y divide-zam-line">
          {rows.map((r) => (
            <div key={r.id} className="flex items-center justify-between gap-3 px-5 py-3">
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-zam-canvas text-zam-blue">{icon}</span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold text-zam-ink">{r.main}</p>
                <p className="truncate text-xs text-zam-muted">{r.sub}</p>
              </div>
              <StatusBadge status={r.status} />
            </div>
          ))}
        </div>
      )}
    </Panel>
  );
}

function DocumentsPanel({
  docs,
  onAttach,
  onRemove,
}: {
  docs: { id: string; docType: string; fileName: string; reference?: string; note?: string; uploadedAt: string; hasFile?: boolean; generated?: boolean }[];
  onAttach: (p: { docType: string; fileName: string; reference?: string; note?: string }) => Promise<{ ok: boolean; error?: string }>;
  onRemove: (id: string) => void;
}) {
  const [docType, setDocType] = useState<MemberDocType>("Clearance Letter");
  const [fileName, setFileName] = useState("");
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    if (!fileName.trim()) return setError("Choose a file to attach.");
    setBusy(true);
    const res = await onAttach({ docType, fileName, reference, note });
    setBusy(false);
    if (!res.ok) return setError(res.error || "Could not attach.");
    setFileName(""); setReference(""); setNote(""); setDocType("Clearance Letter");
  };

  return (
    <Panel title={`Official Documents (${docs.length})`}>
      <div className="grid gap-6 p-5 lg:grid-cols-2">
        {/* Existing docs */}
        <div className="space-y-2">
          {docs.length === 0 && <p className="text-sm text-zam-muted">No documents attached yet.</p>}
          {docs.map((d) => (
            <div key={d.id} className="flex items-center gap-3 rounded-xl bg-zam-canvas px-3 py-2.5 ring-1 ring-zam-line">
              <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-zam-blue-soft text-zam-blue"><FileText size={16} /></span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold text-zam-ink">{d.docType}</p>
                <p className="truncate text-xs text-zam-muted">
                  {d.fileName}{d.reference ? ` · ${d.reference}` : ""} · {formatDate(d.uploadedAt)}
                </p>
                {d.note && <p className="truncate text-xs text-zam-muted/70">{d.note}</p>}
              </div>
              <AdminDocDownload id={d.id} hasFile={d.hasFile} />
              <button onClick={() => onRemove(d.id)} className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-zam-muted hover:bg-red-400/15 hover:text-zam-red" aria-label="Remove document">
                <Trash2 size={15} />
              </button>
            </div>
          ))}
        </div>

        {/* Attach form */}
        <form onSubmit={submit} className="space-y-3 rounded-2xl bg-zam-canvas p-4 ring-1 ring-zam-line">
          <p className="flex items-center gap-1.5 text-sm font-bold text-zam-ink"><FilePlus2 size={15} /> Attach a document</p>
          <Field label="Document type">
            <Select value={docType} onChange={(e) => setDocType(e.target.value as MemberDocType)}>
              {DOC_TYPES.map((t) => <option key={t}>{t}</option>)}
            </Select>
          </Field>
          <FilePicker label="File" kind="document" value={fileName} onChange={(n) => setFileName(n ?? "")} hint="PDF or scanned document" />
          <div className="grid grid-cols-2 gap-3">
            <Field label="Reference"><Input placeholder="e.g. DOA-2026-014" value={reference} onChange={(e) => setReference(e.target.value)} /></Field>
            <Field label="Note"><Input placeholder="Optional" value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          </div>
          {error && <p className="text-xs font-medium text-zam-red">{error}</p>}
          <button type="submit" disabled={busy} className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-zam-orange py-2.5 text-sm font-semibold text-white hover:bg-zam-orange-dark disabled:opacity-50">
            <Paperclip size={15} /> {busy ? "Attaching…" : "Attach document"}
          </button>
        </form>
      </div>
    </Panel>
  );
}

// Every file this artist has lodged with a submission — studio letters,
// affirmation letters, artwork, lyric sheets, audio masters — grouped by kind
// with a play/download action on each. Reviewing a submission already links
// to the file it needs (the Works and Albums pages), but there was nowhere to
// see everything one member has ever lodged in one place: finding it meant
// searching the site-wide Uploaded Files list, one row per file across every
// member, for this member's rows specifically.
function MemberUploadsPanel({ uploads }: { uploads: UploadFile[] }) {
  const GROUPS: { label: string; type: UploadFile["fileType"] }[] = [
    { label: "Studio receipts & documents", type: "Document" },
    { label: "Audio masters", type: "Audio" },
    { label: "Artwork", type: "Cover Art" },
    { label: "Lyric sheets", type: "Lyrics" },
  ];

  return (
    <Panel title={`Artist's Uploaded Files (${uploads.length})`}>
      {uploads.length === 0 ? (
        <p className="px-5 py-6 text-center text-sm text-zam-muted">Nothing uploaded yet.</p>
      ) : (
        <div className="divide-y divide-zam-line">
          {GROUPS.map(({ label, type }) => {
            const rows = uploads.filter((u) => u.fileType === type);
            if (rows.length === 0) return null;
            return (
              <div key={type} className="px-5 py-3.5">
                <p className="mb-2 text-xs font-bold uppercase tracking-wide text-zam-muted">
                  {label} ({rows.length})
                </p>
                <div className="space-y-2">
                  {rows.map((u) => (
                    <div
                      key={u.id}
                      className="flex flex-wrap items-center gap-3 rounded-xl bg-zam-canvas px-3 py-2.5 ring-1 ring-zam-line"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-semibold text-zam-ink">{u.fileName}</p>
                        <p className="truncate text-xs text-zam-muted">
                          {u.linkedTo ? `${u.linkedTo} · ` : ""}
                          {formatDate(u.uploadedAt)}
                          {u.fileSize ? ` · ${(u.fileSize / 1024 / 1024).toFixed(2)} MB` : ""}
                        </p>
                        {u.fileType === "Audio" && u.hasFile && (
                          <audio
                            controls
                            preload="none"
                            src={`/api/admin/files/${u.id}`}
                            className="mt-1.5 h-8 w-full max-w-[280px]"
                          />
                        )}
                        {u.rejectionReason && (
                          <p className="mt-0.5 truncate text-[11px] text-zam-red">{u.rejectionReason}</p>
                        )}
                      </div>
                      <StatusBadge status={u.status} />
                      {u.hasFile ? (
                        <a
                          href={`/api/admin/files/${u.id}?download=1`}
                          title={`Download ${u.fileName}`}
                          className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-zam-muted transition hover:bg-zam-line/60 hover:text-zam-ink"
                        >
                          <Download size={15} />
                        </a>
                      ) : (
                        <span className="shrink-0 text-[11px] italic text-zam-muted">No file</span>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </Panel>
  );
}

"use client";
import { MemberCard } from "@/components/MemberCard";
import { ActivationCard } from "@/components/ActivationCard";
import { lockState } from "@/components/Shell";
import Link from "next/link";
import { useState } from "react";
import { Cover } from "@/components/Cover";
import { Alert, Badge, LinkBtn, Loading, LoadError, PageHead } from "@/components/ui";
import { download } from "@/lib/api";
import { date, dateTime, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { startPayment } from "@/lib/pay";
import { useSession } from "@/lib/session";
import type { Dashboard, Work } from "@/lib/types";

const ACTION_LINK: Record<string, string> = {
  confirm_credits: "/rights",
  complete_application: "/membership", pay_registration: "/payments", renew: "/membership", first_work: "/works/new", register_work: "/works/new", fix_rejected: "/works?status=REJECTED",
};

export default function Home() {
  const { member } = useSession();
  const { data: d, error, loading, reload } = useApi<Dashboard>("/me/dashboard/");
  const [err, setErr] = useState("");
  const recent = useApi<Work[]>(member?.status === "ACTIVE" ? "/works/" : null).data;
  if (loading) return <Loading />;
  if (error || !d) return <LoadError message={error || "Could not load your dashboard."} retry={reload} />;
  const m = d.member;
  const active = m.status === "ACTIVE";
  const isMember = active && !!m.is_member;
  if (member && lockState(member) === "locked") {
    return (
      <>
        <PageHead eyebrow={m.category_label} title={`Welcome, ${m.name.split(" ")[0]}`} lead="Your account is locked until the activation fee is paid. Nothing else is available until then." />
        <ActivationCard amount={m.fee_due} deadline={m.registration_deadline} lapsed={m.status === "LAPSED"} />
      </>
    );
  }

  return (
    <>
      <PageHead eyebrow={m.category_label} title={`Welcome, ${m.name.split(" ")[0]}`} />
      {err && <Alert kind="red">{err}</Alert>}
      {((member?.legacy_import && m.status === "PENDING_PAYMENT") || d.next_actions.some((a) => a.code === "pay_activation")) && <ActivationCard amount={m.fee_due} deadline={m.registration_deadline} lapsed={m.status === "LAPSED"} />}

      <section className="hero" aria-label="Membership">
        <div className="row spread">
          <div>
            <div className="eyebrow">Membership</div>
            <h2>{isMember ? "Active member" : active ? "Registration in progress" : m.status_label}</h2>
          </div>
          <Badge status={m.phase === "ACTIVE" ? "ACTIVE" : m.phase} label={m.phase.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase())} />
        </div>
        {active && !isMember ? (
          <p>{!m.fee_paid ? "Pay your activation fee to unlock your account." : `Get your first work approved by ${date(m.registration_deadline)} to become a member.`}</p>
        ) : active ? (
          <p>
            {m.days_left !== null && m.days_left >= 0 ? `Your membership runs until ${date(m.expires_on)} — ${m.days_left} day${m.days_left === 1 ? "" : "s"} left.` : "Your membership needs renewing."}
          </p>
        ) : (
          <p>{m.status === "DRAFT" ? "Finish your profile and documents to apply." : m.status === "PENDING_PAYMENT" ? "Your application is waiting for the registration fee." : m.status === "SUBMITTED" ? "ZAMCOPS is reviewing your application." : "See My Membership for details."}</p>
        )}
        <div className="meta">
          <div>Member number<b className="num">{m.number ?? "Issued on approval"}</b></div>
          <div>Registered<b>{date(m.registered_on)}</b></div>
          <div>Valid until<b>{date(m.expires_on)}</b></div>
        </div>
        {isMember && member && <div style={{ margin: "14px 0" }}><MemberCard member={member} />{!member.has_photo && <p className="small muted">Add your photo in <a href="/membership"><b>My Membership</b></a> to get your ID card.</p>}</div>}
        {isMember && <div className="row"><button className="btn copper" onClick={() => download("/me/certificate.pdf", "ZAMCOPS-certificate.pdf").catch((e) => setErr(e.message))}>Download certificate</button></div>}
      </section>

      {d.next_actions.length > 0 && (
        <section style={{ marginTop: 18 }} aria-label="What to do next" className="grid">
          {d.next_actions.map((a) => (
            <div key={a.code} className="callout row spread">
              <div><b>{a.label}</b>{a.missing && a.missing.length > 0 && <div className="small muted">Still needed: {a.missing.join(", ")}</div>}</div>
              <LinkBtn href={ACTION_LINK[a.code] ?? "/home"} kind="small">Go</LinkBtn>
            </div>
          ))}
        </section>
      )}

      <section className="grid g4" style={{ marginTop: 18 }} aria-label="Works">
        {[["Registered works", d.works.total], ["Approved", d.works.approved], ["In review", d.works.pending], ["Drafts", d.works.draft]].map(([l, v]) => (
          <Link key={l as string} href="/works" className="card stat" style={{ textDecoration: "none" }}><div className="v num">{v}</div><div className="l">{l}</div></Link>
        ))}
      </section>

      {recent && recent.length > 0 && (
        <section style={{ marginTop: 22 }} aria-label="Recent works">
          <div className="row spread" style={{ marginBottom: 10 }}><h2 style={{ fontSize: 20, margin: 0 }}>Your works</h2><Link href="/works" className="small"><u>See all</u></Link></div>
          <div className="rail">
            {recent.slice(0, 8).map((w) => (
              <Link key={w.id} href={`/works/${w.id}`} className="sleeve">
                <Cover workId={w.id} title={w.title} has={w.has_artwork} />
                <span className="tag"><Badge status={w.status} label={w.status_label} /></span>
                <h3>{w.title}</h3>
              </Link>
            ))}
          </div>
        </section>
      )}

      <div className="grid g2" style={{ marginTop: 18, alignItems: "start" }}>
        <section className="card">
          <h2>Payments due</h2>
          {d.outstanding_payments.count === 0 ? <p className="muted">Nothing outstanding.</p> : (
            <>
              <p className="muted small" style={{ marginTop: -6 }}>{d.outstanding_payments.count} pending · <b className="num">{kwacha(d.outstanding_payments.total)}</b> total</p>
              {d.outstanding_payments.items.map((p) => (
                <div key={p.reference} className="row spread" style={{ padding: "8px 0", borderTop: "1px solid var(--line)" }}>
                  <div><b>{p.purpose_label}</b><div className="small muted num">{p.reference}</div></div>
                  <button className="btn small copper" onClick={() => startPayment(p.reference).catch((e) => setErr(e.message))}>Pay {kwacha(p.amount)}</button>
                </div>
              ))}
            </>
          )}
        </section>
        <section className="card">
          <h2>Recent activity</h2>
          {d.activity.length === 0 ? <p className="muted">Activity from your account will appear here.</p> : (
            <ul className="feed">
              {d.activity.slice(0, 6).map((a, i) => (
                <li key={i}><span className="dot" /><div><b>{a.title}</b>{a.detail && <div className="small muted">{a.detail}</div>}</div><span className="small muted">{dateTime(a.at)}</span></li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {d.catalogues !== null && <p className="muted small" style={{ marginTop: 14 }}>{d.catalogues} catalogue{d.catalogues === 1 ? "" : "s"} · <Link href="/catalogues"><u>Manage catalogues</u></Link></p>}
      {member?.duplicate_flag && <Alert>Your details are being checked against an existing record. ZAMCOPS will contact you if anything is needed.</Alert>}
    </>
  );
}

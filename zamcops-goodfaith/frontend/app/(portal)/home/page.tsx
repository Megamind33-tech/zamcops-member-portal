"use client";
import { ActivationCard } from "@/components/ActivationCard";
import { lockState } from "@/components/Shell";
import Link from "next/link";
import { useState } from "react";
import { Cover } from "@/components/Cover";
import { Portrait } from "@/components/Portrait";
import { RoyaltyLine } from "@/components/Royalties";
import { Alert, Badge, LinkBtn, Loading, LoadError, PageHead } from "@/components/ui";
import { download } from "@/lib/api";
import { date, dateTime, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { startPayment } from "@/lib/pay";
import { useSession } from "@/lib/session";
import type { Artist, Dashboard, Royalties, Work } from "@/lib/types";

const words = (k: string) => k.replace(/_/g, " ").replace(/\bnational id number\b/, "ID number").replace(/\bid document\b/, "ID document");

const ACTION_LINK: Record<string, string> = {
  confirm_credits: "/rights",
  complete_application: "/membership", sign_application: "/membership#signature", pay_registration: "/payments", renew: "/membership", first_work: "/works/new", register_work: "/works/new", fix_rejected: "/works?status=REJECTED",
};

export default function Home() {
  const { member } = useSession();
  const { data: d, error, loading, reload } = useApi<Dashboard>("/me/dashboard/");
  const [err, setErr] = useState("");
  const recent = useApi<Work[]>(member?.status === "ACTIVE" ? "/works/" : null).data;
  const unlocked = !!member && lockState(member) !== "locked";
  const roy = useApi<Royalties>(unlocked ? "/me/royalties/" : null).data;
  const roster = useApi<Artist[]>(unlocked && member?.category === "PUBLISHER" && member.status === "ACTIVE" ? "/me/artists/" : null).data;
  if (loading) return <Loading />;
  if (error || !d) return <LoadError message={error || "Could not load your dashboard."} retry={reload} />;
  const m = d.member;
  const first = d.next_actions[0];
  const more = d.next_actions.slice(1);
  const active = m.status === "ACTIVE";
  const isMember = active && !!m.is_member;
  if (member && lockState(member) === "locked") {
    return (
      <>
        <PageHead eyebrow={m.category_label} title={`Welcome, ${m.name.split(" ")[0]}`} lead="Pay the activation fee to unlock." />
        <ActivationCard amount={m.fee_due} deadline={m.registration_deadline} lapsed={m.status === "LAPSED"} />
      </>
    );
  }

  return (
    <>
      <PageHead eyebrow={m.category_label} title={`Welcome, ${m.name.split(" ")[0]}`} />
      {err && <Alert kind="red">{err}</Alert>}
      {((member?.legacy_import && m.status === "PENDING_PAYMENT") || d.next_actions.some((a) => a.code === "pay_activation")) && <ActivationCard amount={m.fee_due} deadline={m.registration_deadline} lapsed={m.status === "LAPSED"} />}

      <div className="phones">
        <section className="phone" aria-label="Your profile">
          <div className="pf-hero">
            <Portrait name={m.name} has={!!member?.has_photo} bleed />
            <div className="pf-text">
              <h2 className="pf-name">{m.name}</h2>
              <div className="pf-stats">
                <div><span>Works</span><b className="num">{d.works.total}</b></div>
                <div><span>Approved</span><b className="num">{d.works.approved}</b></div>
                <div><span>In review</span><b className="num">{d.works.pending}</b></div>
                {isMember && <Link href="/works/new" className="pf-round" aria-label="Register a work"><span aria-hidden>+</span></Link>}
              </div>
            </div>
          </div>
          <p className="pf-line">
            {active && !isMember ? (!m.fee_paid ? "Pay your activation fee to unlock your account." : `Get your first work approved by ${date(m.registration_deadline)} to become a member.`)
              : isMember ? (m.days_left !== null && m.days_left >= 0 ? `Active member · No. ${m.number} · valid until ${date(m.expires_on)}` : "Your membership needs renewing.")
              : m.status === "DRAFT" ? "Finish your profile and documents to apply."
              : m.status === "PENDING_PAYMENT" ? "Your application is waiting for the registration fee."
              : m.status === "SUBMITTED" ? "ZAMCOPS is reviewing your application." : m.status_label}
          </p>
          {isMember && <button className="pf-link" onClick={() => download("/me/certificate.pdf", "ZAMCOPS-certificate.pdf").catch((e) => setErr(e.message))}>Download certificate</button>}
          {!member?.has_photo && <Link className="pf-link" href="/membership#photo">Add your photo</Link>}
          <div className="pf-btns">
            {first ? <Link className="pf-btn primary" href={ACTION_LINK[first.code] ?? "/home"}>{first.label.length > 26 ? "Continue" : first.label}</Link>
              : isMember ? <Link className="pf-btn primary" href="/works/new">Register a work</Link> : <Link className="pf-btn primary" href="/membership">My membership</Link>}
            <Link className="pf-btn" href="/royalties">View statistics</Link>
          </div>
          {isMember && (
            <nav className="quick" aria-label="Quick actions">
              {m.category === "PUBLISHER" ? <>
                <Link href="/artists"><i aria-hidden>☺</i><span>Artists</span></Link>
                <Link href="/catalogues"><i aria-hidden>♫</i><span>Songs</span></Link>
              </> : <>
                <Link href="/works/new"><i aria-hidden>＋</i><span>New song</span></Link>
                <Link href="/works"><i aria-hidden>♪</i><span>My songs</span></Link>
              </>}
              <Link href="/royalties"><i aria-hidden>K</i><span>Money</span></Link>
              <Link href="/payments"><i aria-hidden>✓</i><span>Payments</span></Link>
            </nav>
          )}
          {recent && recent.length > 0 && (
            <>
              <div className="pf-row">
                {recent.slice(0, 8).map((w) => (
                  <Link key={w.id} href={`/works/${w.id}`} className="pf-album">
                    <Cover workId={w.id} title={w.title} has={w.has_artwork} />
                    <b>{w.title}</b><span>{new Date(w.created_at).getFullYear()}</span>
                  </Link>
                ))}
              </div>
              <div className="pf-head"><h2>Most recent</h2><Link href="/works" className="pf-pill">See all</Link></div>
              {recent.slice(0, 3).map((w) => (
                <Link key={w.id} href={`/works/${w.id}`} className="pf-item">
                  <span className="pf-thumb"><Cover workId={w.id} title={w.title} has={w.has_artwork} /></span>
                  <span><b>{w.title}</b><small className="num">{w.reference}</small></span>
                  <Badge status={w.status} label={w.status_label} />
                </Link>
              ))}
            </>
          )}
        </section>

        <section className="phone" aria-label="Statistics">
          <div className="st-top"><span aria-hidden>‹</span><b>Statistic</b><span aria-hidden>⋯</span></div>
          <h2 className="st-h">Payments due</h2>
          {d.outstanding_payments.count === 0 ? <p className="st-empty">You are all paid up. Nothing is waiting on you.</p> : d.outstanding_payments.items.map((p) => (
            <div key={p.reference} className="pf-item">
              <span className="pf-thumb coin" aria-hidden>K</span>
              <span><b>{p.purpose_label}</b><small className="num">{p.reference}</small></span>
              <button className="pf-buy" onClick={() => startPayment(p.reference).catch((e) => setErr(e.message))}>Pay {kwacha(p.amount)}</button>
            </div>
          ))}
          {roy ? (
            <>
              <div className="st-card">
                <div className="row spread"><b>Royalties</b><span aria-hidden>⋯</span></div>
                <div className="fig num">{kwacha(roy.earned)}</div>
                <div className="s">{Number(roy.available) > 0 ? `${kwacha(roy.available)} available to collect` : "Nothing to collect yet"} · {kwacha(roy.collected)} paid out</div>
                {roy.can_request && <Link href="/royalties#request" className="st-card-btn">Request payout</Link>}
              </div>
              <RoyaltyLine quarters={roy.quarters} />
            </>
          ) : <p className="st-empty">Royalty statistics appear here once your account is active.</p>}
        </section>

      {roster && (
        <section aria-label="Your artists" className="phone">
          <div className="pf-head row spread"><h2>Your artists</h2><Link href="/artists" className="small"><u>Manage roster</u></Link></div>
          <p className="muted small" style={{ margin: "4px 0 14px" }}>{roster.length === 0 ? "Add the artists you represent, then register their works on their behalf." : `${roster.length} artist${roster.length === 1 ? "" : "s"} · ${roster.reduce((n, a) => n + a.works, 0)} works registered for them.`}</p>
          <div className="avatars">
            {roster.slice(0, 9).map((a) => (
              <Link key={a.id} href={`/artists/${a.id}`}><span className="avatar">{a.display_name.charAt(0).toUpperCase()}</span>{a.display_name}</Link>
            ))}
            <Link href="/artists" className="add"><span className="avatar">+</span>Add artist</Link>
          </div>
        </section>
      )}

      {more.length > 0 && (
        <section className="phone" aria-label="Also to do">
          <div className="pf-head"><h2>Also to do</h2></div>
          {more.map((a) => (
            <div key={a.code} className="row spread" style={{ padding: "12px 0", borderBottom: "1px solid var(--line)" }}>
              <div><b>{a.label}</b>{a.missing && a.missing.length > 0 && <div className="small muted">Still needed: {a.missing.map(words).join(", ")}</div>}</div>
              <LinkBtn href={ACTION_LINK[a.code] ?? "/home"} kind="small ghost">Open</LinkBtn>
            </div>
          ))}
        </section>
      )}

        <section className="phone">
          <div className="pf-head"><h2>Recent activity</h2></div>
          {d.activity.length === 0 ? <p className="muted">Quiet so far. When you register a work or a payment clears, it will show up here.</p> : (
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

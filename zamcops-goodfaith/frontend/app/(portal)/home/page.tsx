"use client";
import { ActivationCard } from "@/components/ActivationCard";
import { lockState } from "@/components/Shell";
import Link from "next/link";
import { useState } from "react";
import { Cover } from "@/components/Cover";
import { Portrait } from "@/components/Portrait";
import { QuarterBars, RoyaltyCards } from "@/components/Royalties";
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

      <section className="stagehero" aria-label="You">
        <Portrait name={m.name} has={!!member?.has_photo} />
        <div className="stage-text">
          <div className="eyebrow">{m.category === "PUBLISHER" ? "Music publisher" : m.category_label}</div>
          <h1>{m.name}</h1>
          <p>
            {active && !isMember ? (!m.fee_paid ? "Pay your activation fee to unlock your account." : `Get your first work approved by ${date(m.registration_deadline)} to become a member.`)
              : isMember ? (m.days_left !== null && m.days_left >= 0 ? `Your membership runs until ${date(m.expires_on)}, ${m.days_left} day${m.days_left === 1 ? "" : "s"} from now.` : "Your membership needs renewing.")
              : m.status === "DRAFT" ? "Finish your profile and documents to apply."
              : m.status === "PENDING_PAYMENT" ? "Your application is waiting for the registration fee."
              : m.status === "SUBMITTED" ? "ZAMCOPS is reviewing your application." : m.status_label}
          </p>
          <div className="chips">
            <span className="chip"><Badge status={m.phase === "ACTIVE" ? "ACTIVE" : m.phase} label={isMember ? "Active member" : active ? "Registration in progress" : m.status_label} /></span>
            <span className="chip">No. <b className="num">{m.number ?? "issued on approval"}</b></span>
            {m.expires_on && <span className="chip">Valid until <b>{date(m.expires_on)}</b></span>}
          </div>
          <div className="actions">
            {isMember && m.category === "PUBLISHER" && <LinkBtn href="/artists" kind="glass">My artists</LinkBtn>}
            {roy?.can_request && <LinkBtn href="/royalties#request" kind="glass">Request payout</LinkBtn>}
            {!member?.has_photo && <LinkBtn href="/membership#photo" kind="glass">Add your photo</LinkBtn>}
            {isMember && <button className="btn glass" onClick={() => download("/me/certificate.pdf", "ZAMCOPS-certificate.pdf").catch((e) => setErr(e.message))}>Certificate</button>}
          </div>
        </div>
        <div className="sh-side">
          {roy && <><div className="k">Available to collect</div><div className="fig">{kwacha(roy.available)}</div><div className="s">{Number(roy.available) > 0 ? "Collected for you and ready to be paid." : "Nothing yet. Royalties collected for you will show here."}</div></>}
          {first ? (
            <div className="next"><b>{first.label}</b>{first.missing && first.missing.length > 0 && <>Still needed: {first.missing.map(words).join(", ")}<br /></>}<LinkBtn href={ACTION_LINK[first.code] ?? "/home"} kind="glow">Continue</LinkBtn></div>
          ) : isMember ? (
            <div className="next"><b>You are up to date.</b><LinkBtn href="/works/new" kind="glow">Register a work</LinkBtn></div>
          ) : null}
        </div>
      </section>

      {roy && (
        <section aria-label="Royalties" style={{ marginTop: 22 }}>
          <div className="row spread" style={{ marginBottom: -4 }}><h2 style={{ fontSize: 20, margin: 0 }}>Your royalties</h2><Link href="/royalties" className="small"><u>Statements and payouts</u></Link></div>
          <RoyaltyCards r={roy} skipMain />
          <div className="card" style={{ marginTop: 14 }}>
            <div className="row spread"><b>Earned by quarter</b><span className="small muted">Last six quarters</span></div>
            <QuarterBars quarters={roy.quarters} />
          </div>
        </section>
      )}

      {roster && (
        <section aria-label="Your artists" className="card" style={{ marginTop: 18 }}>
          <div className="row spread"><h2 style={{ margin: 0 }}>Your artists</h2><Link href="/artists" className="small"><u>Manage roster</u></Link></div>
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
        <section style={{ marginTop: 22 }} aria-label="Also to do">
          <div className="eyebrow">Also to do</div>
          {more.map((a) => (
            <div key={a.code} className="row spread" style={{ padding: "12px 0", borderBottom: "1px solid var(--line)" }}>
              <div><b>{a.label}</b>{a.missing && a.missing.length > 0 && <div className="small muted">Still needed: {a.missing.map(words).join(", ")}</div>}</div>
              <LinkBtn href={ACTION_LINK[a.code] ?? "/home"} kind="small ghost">Open</LinkBtn>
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
          {d.outstanding_payments.count === 0 ? <p className="muted">You are all paid up. Nothing is waiting on you.</p> : (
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

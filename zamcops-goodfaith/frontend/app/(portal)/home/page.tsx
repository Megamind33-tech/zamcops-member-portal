"use client";
import { IconCoin } from "@/components/icons";
import { HeldWorks } from "@/components/HeldWorks";
import { ActivationCard } from "@/components/ActivationCard";
import { canRegister, lockState } from "@/components/Shell";
import Link from "next/link";
import { useState } from "react";
import { Cover } from "@/components/Cover";
import { Portrait } from "@/components/Portrait";
import { RoyaltyChart } from "@/components/Royalties";
import { Alert, LinkBtn, Loading, LoadError, PageHead } from "@/components/ui";
import { download } from "@/lib/api";
import { date, dateTime, kwacha } from "@/lib/format";
import { useApi } from "@/lib/hooks";
import { startPayment } from "@/lib/pay";
import { useSession } from "@/lib/session";
import type { Artist, Dashboard, Royalties, Work } from "@/lib/types";

const words = (k: string) => k.replace(/_/g, " ").replace(/\bnational id number\b/, "ID number").replace(/\bid document\b/, "ID document").replace(/\bid back document\b/, "back of your NRC");

const ACTION_LINK: Record<string, string> = {
  confirm_credits: "/rights", fix_application: "/membership", two_factor: "/account#two-factor",
  complete_details: "/membership#details", complete_application: "/membership", sign_application: "/membership#signature", pay_registration: "/payments", renew: "/membership", first_work: "/works/new", register_work: "/works/new", fix_rejected: "/works?status=REJECTED",
};

export default function Home() {
  const { member } = useSession();
  const { data: d, error, loading, reload } = useApi<Dashboard>("/me/dashboard/");
  const [err, setErr] = useState("");
  const recent = useApi<Work[]>(member && canRegister(member) ? "/works/" : null).data;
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
        <HeldWorks />
      </>
    );
  }

  const applicant = (active || m.status === "SUBMITTED") && !isMember;
  const status = applicant ? (!m.fee_paid ? "Pay your activation fee to unlock your account." : d.works.pending > 0 ? "Applicant. ZAMCOPS is reviewing your works. Once one is approved, you are given membership." : `Applicant. Register your first work and have it approved by ${date(m.registration_deadline)} to be given membership.`)
    : isMember ? (m.days_left !== null && m.days_left >= 0 ? `${m.status_label}, ${m.category_label.toLowerCase()} ${m.number}. Valid until ${date(m.expires_on)}.` : `Your membership ended on ${date(m.expires_on)}. Renew by ${date(m.closes_on)} to keep your account open.`)
    : m.status === "LAPSED" ? `Your membership ended on ${date(m.expires_on)}. Your works and royalties are safe. Renew to open everything again.`
    : m.status === "DRAFT" ? "Finish your profile and documents to apply."
    : m.status === "PENDING_PAYMENT" && m.fee_paid ? "Your fee is paid. ZAMCOPS is finishing your activation."
    : m.status === "PENDING_PAYMENT" ? "Your application is waiting for the registration fee."
    : m.status === "REJECTED" ? "ZAMCOPS needs you to correct something on your application. You do not pay again."
    : m.status_label;
  const hello = (
    <header className="hello">
      <Portrait name={m.name} has={!!member?.has_photo} />
      <div>
        <h1>Welcome, {m.name.split(" ")[0]}</h1>
        <p>{status}</p>
      </div>
      <div className="row">
        {!member?.has_photo && <Link className="btn ghost" href="/membership#photo">Add your photo</Link>}
        {isMember && <button className="btn ghost" onClick={() => download("/me/certificate.pdf", "ZAMCOPS-certificate.pdf").catch((e) => setErr(e.message))}>Download certificate</button>}
      </div>
    </header>
  );
  return (
    <div className="page">
      {hello}
      {err && <Alert kind="red">{err}</Alert>}
      {((member?.legacy_import && m.status === "PENDING_PAYMENT") || d.next_actions.some((a) => a.code === "pay_activation")) && <ActivationCard amount={m.fee_due} deadline={m.registration_deadline} lapsed={m.status === "LAPSED"} />}

      {first && (
        <section className="next" aria-label="Next step">
          <div><h2>{first.label}</h2>{first.missing && first.missing.length > 0 ? <p>Still needed: {first.missing.map(words).join(", ")}</p> : <p>This is your next step.</p>}</div>
          <Link className="btn" href={ACTION_LINK[first.code] ?? "/home"}>{first.code === "register_work" || first.code === "first_work" ? "Register your music" : first.code === "renew" ? "Renew membership" : "Continue"}</Link>
        </section>
      )}

      <div className={d.catalogues === null ? "stats three" : "stats"}>
        <div><span>Works</span><b className="num">{d.works.total}</b></div>
        <div><span>Approved</span><b className="num">{d.works.approved}</b></div>
        <div><span>In review</span><b className="num">{d.works.pending}</b></div>
        {d.catalogues !== null && <Link href="/catalogues"><span>Catalogues</span><b className="num">{d.catalogues}</b></Link>}
      </div>

      <div className="cols">
        <div>
          {recent && recent.length > 0 && (
            <section className="panel" aria-label="Your works">
              <div className="panel-head"><h2>Your latest works</h2><Link href="/works" className="text-link">See all works</Link></div>
              <div className="shelf">
                {recent.slice(0, 4).map((w) => (
                  <Link key={w.id} href={`/works/${w.id}`} className="sleeve">
                    <Cover workId={w.id} title={w.title} has={w.has_artwork} />
                    <b>{w.title}</b><span>{w.status_label}</span>
                  </Link>
                ))}
              </div>
            </section>
          )}
          {roy && <section className="panel" aria-label="Royalties by quarter"><div className="panel-head"><h2>Royalties by quarter</h2><Link href="/royalties" className="text-link">See statements</Link></div><RoyaltyChart quarters={roy.quarters} /></section>}
      {roster && (
        <section aria-label="Your artists" className="panel">
          <div className="panel-head"><h2>Your artists</h2><Link href="/artists" className="text-link">Manage artists</Link></div>
          <p className="muted small">{roster.length === 0 ? "Add the artists you represent, then register their works on their behalf." : `${roster.reduce((n, a) => n + a.works, 0)} works registered for ${roster.length} artist${roster.length === 1 ? "" : "s"}.`}</p>
          <div className="avatars">
            {roster.slice(0, 9).map((a) => (
              <Link key={a.id} href={`/artists/${a.id}`}><span className="avatar">{a.display_name.charAt(0).toUpperCase()}</span>{a.display_name}</Link>
            ))}
            <Link href="/artists" className="add"><span className="avatar">+</span>Add artist</Link>
          </div>
        </section>
      )}

        </div>
        <div>
          {roy && (
            <section className="balance" aria-label="Royalties">
              <h2 className="k">Available to collect</h2>
              <div className="fig num">{kwacha(roy.available)}</div>
              <p className="s">{kwacha(roy.earned)} earned, {kwacha(roy.collected)} paid out</p>
              {roy.can_request && <Link href="/royalties#request" className="btn">Request a payout</Link>}
            </section>
          )}
          <section className="panel" aria-label="Payments due">
            <h2>Payments due</h2>
            {d.outstanding_payments.count === 0 ? <p className="muted">You are all paid up.</p> : d.outstanding_payments.items.map((p) => (
              <div key={p.reference} className="entry">
                <span className="thumb coin" aria-hidden><IconCoin /></span>
                <span><b>{p.purpose_label}</b><small className="num">{p.reference}</small></span>
                <button className="btn small" onClick={() => startPayment(p.reference).catch((e) => setErr(e.message))}>Pay {kwacha(p.amount)}</button>
              </div>
            ))}
          </section>
      {more.length > 0 && (
        <section className="panel" aria-label="Also to do">
          <div className="panel-head"><h2>Also to do</h2></div>
          {more.map((a) => (
            <div key={a.code} className="row spread lined">
              <div><b>{a.label}</b>{a.missing && a.missing.length > 0 && <div className="small muted">Still needed: {a.missing.map(words).join(", ")}</div>}</div>
              <LinkBtn href={ACTION_LINK[a.code] ?? "/home"} kind="small ghost">Open</LinkBtn>
            </div>
          ))}
        </section>
      )}

        <section className="panel">
          <div className="panel-head"><h2>Recent activity</h2></div>
          {d.activity.length === 0 ? <p className="muted">Quiet so far. When you register a work or a payment clears, it will show up here.</p> : (
            <ul className="feed">
              {d.activity.slice(0, 6).map((a, i) => (
                <li key={i}><span className="dot" /><div><b>{a.title}</b>{a.detail && <div className="small muted">{a.detail}</div>}</div><span className="small muted">{dateTime(a.at)}</span></li>
              ))}
            </ul>
          )}
        </section>
        </div>
      </div>
      {member?.duplicate_flag && <Alert>Your details are being checked against an existing record. ZAMCOPS will contact you if anything is needed.</Alert>}
    </div>
  );
}

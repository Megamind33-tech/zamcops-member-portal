import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";
import { IconNext } from "@/components/icons";
import { PublicFrame } from "@/components/PublicFrame";

export const metadata: Metadata = {
  title: "ZAMCOPS Member Portal | Register works and follow your royalties",
  description: "The member portal of the Zambian Music Copyright Protection Society (ZAMCOPS), for composers, authors and music publishers. Register works, see your WIPO Connect record, follow royalty statements, and manage a late relative's estate.",
};

/** Drawn examples of real screens. Every name in them is made up and the caption says so. */
function WorkExample() {
  return (
    <figure className="demo o">
      <div className="card">
        <div className="top work">
          <div className="cover c0" aria-hidden>
            <svg viewBox="0 0 100 100" className="cover-disc"><circle cx="50" cy="50" r="42" fill="#0e0c0a" />{[38, 34, 30, 26].map((r) => <circle key={r} cx="50" cy="50" r={r} fill="none" stroke="#fff" strokeOpacity=".16" strokeWidth=".6" />)}<circle cx="50" cy="50" r="21" fill="var(--label)" /></svg>
          </div>
          <div><b className="demo-title">Your song title</b><p className="muted small">Waiting for a co-writer to confirm</p></div>
        </div>
        <div className="rec-row"><span><b>You</b><small className="muted">Composer and author, 60%</small></span><span className="badge green">Confirmed</span></div>
        <div className="rec-row"><span><b>Your co-writer</b><small className="muted">Author, 40%</small></span><span className="badge gold">Asked to confirm</span></div>
      </div>
      <figcaption>An example of how a work looks in your account</figcaption>
    </figure>
  );
}

function PayoutExample() {
  return (
    <figure className="demo g">
      <div className="card">
        <b className="demo-title">Where should we send it?</b>
        <div className="rec-row"><span><b>Mobile money</b><small className="muted">MTN, Airtel or Zamtel</small></span><span className="badge green">Chosen</span></div>
        <div className="rec-row"><span><b>Bank account</b><small className="muted">With your bank and account number</small></span></div>
      </div>
      <figcaption>An example of asking for a payout</figcaption>
    </figure>
  );
}

const SERVICES: { id: string; title: string; text: string; points: string[]; art: ReactNode }[] = [
  {
    id: "works", title: "Register your works", art: <WorkExample />,
    text: "Put each song on record with its title, covers, writers and the share each writer holds.",
    points: ["Co-writers who are members confirm their own share.", "Officers review every work and tell you what to fix.", "Publishers register for the artists they represent."],
  },
  {
    id: "wipo", title: "See your WIPO Connect record",
    art: <figure className="land-photo"><Image src="/photos/congas.jpg" alt="Musician playing conga drums" width={1600} height={1067} sizes="(max-width: 860px) 100vw, 620px" /></figure>,
    text: "WIPO Connect is the system where ZAMCOPS keeps its members and their music. Link your record to see your names, numbers and works in it.",
    points: ["Link it with your IPI number or WIPO ID.", "We email a code to the address ZAMCOPS holds, so only you can link it.", "If something is wrong, send the correction from the same page."],
  },
  {
    id: "royalties", title: "Follow your royalties", art: <PayoutExample />,
    text: "Read your statements song by song, including past distributions, and ask for your available balance to be paid out.",
    points: ["Choose MTN, Airtel or Zamtel mobile money, or a bank account.", "See each payout request and its status.", "Tell finance if a past payment never reached you."],
  },
];

const WAYS = [
  ["/register", "I am new to ZAMCOPS", "Apply as a composer, author or publisher"],
  ["/open-account", "I am already a member", "Open your account with your IPI number or WIPO ID"],
  ["/claim", "ZAMCOPS added me", "Claim the account an officer set up for you"],
  ["/login", "I have an account", "Sign in with your email and password"],
];

/** Public front page. A server component with no data fetching, so everything on it reads without JavaScript. */
export default function Landing() {
  return (
    <PublicFrame wide>
      <main>
        <section className="land-hero">
          <div className="land-in">
            <div className="land-txt">
              <h1>ZAMCOPS member portal</h1>
              <p className="lead">The online portal of the Zambian Music Copyright Protection Society, where composers, authors and music publishers register works, follow royalties and manage their membership.</p>
              <div className="row">
                <Link href="/register" className="btn">Join ZAMCOPS</Link>
                <Link href="/login" className="btn ghost">Sign in</Link>
              </div>
            </div>
            <div className="disc"><Image src="/photos/singer-mic.jpg" alt="Singer performing into a microphone" fill sizes="(max-width: 860px) 112vw, 56vw" preload /></div>
          </div>
        </section>

        <div className="land-in land-sec">
          {SERVICES.map((s) => (
            <section key={s.id} className="land-row" aria-labelledby={s.id}>
              <div>
                <h2 id={s.id}>{s.title}</h2>
                <p>{s.text}</p>
                <ul>{s.points.map((p) => <li key={p}>{p}</li>)}</ul>
              </div>
              {s.art}
            </section>
          ))}
        </div>

        <section className="band" aria-labelledby="estates">
          <div className="land-in">
            <div>
              <h2 id="estates" className="land-h">When a member dies</h2>
              <p>Family members can claim the estate. Once ZAMCOPS approves it, they manage the works and receive their share of the royalties as heirs. You use your own account, never your relative&apos;s.</p>
              <Link href="/register" className="btn">Create your account</Link>
            </div>
            <div>
              <h3>ZAMCOPS needs three documents</h3>
              <ul><li>Death certificate</li><li>Proof of relationship</li><li>Letters of administration</li></ul>
              <p>You can send the claim first and add documents later. All three are needed before it can be approved.</p>
            </div>
          </div>
        </section>

        <section className="land-in land-sec" aria-labelledby="start">
          <h2 id="start" className="land-h">Find your way in</h2>
          <ul className="ways">
            {WAYS.map(([href, title, text]) => <li key={href}><Link href={href}><b>{title}</b><span>{text}</span><IconNext /></Link></li>)}
          </ul>
        </section>

        <section className="land-in land-contact" aria-labelledby="contact">
          <h2 id="contact" className="land-h">Contact</h2>
          <div className="contacts">
            <div>
              <h3>ZAMCOPS</h3>
              <p>For your membership, works, royalties and licensing.</p>
              <address>
                <span>3rd Floor, Anchor House, Cairo Road, Lusaka, Zambia</span>
                <span>P.O. Box 51259, Lusaka</span>
                <a href="tel:+260211229270">+260 211 229270</a>
                <a href="mailto:info@zamcops.org">info@zamcops.org</a>
                <a href="https://zamcops.org">Visit the ZAMCOPS website, zamcops.org</a>
              </address>
            </div>
            <div>
              <h3>Orange Mobility Solutions</h3>
              <p>Built this portal and maintains it for ZAMCOPS.</p>
              <address>
                <a href="tel:+260976092585">+260 976 092585</a>
                <a href="mailto:chansamax198@gmail.com">chansamax198@gmail.com</a>
              </address>
            </div>
          </div>
        </section>
      </main>
      <footer className="land-foot">
        <div className="land-in">
          <span>ZAMCOPS Member Portal, built and maintained by Orange Mobility Solutions</span>
          <span>Photos: Hassan Kibwana and Ayoola Salako / Unsplash</span>
          <Link href="/staff/login">Staff sign in</Link>
        </div>
      </footer>
    </PublicFrame>
  );
}

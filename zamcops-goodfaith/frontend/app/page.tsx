import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import type { ReactNode } from "react";
import { IconNext } from "@/components/icons";
import { LandFooter } from "@/components/LandFooter";
import { MusicArt } from "@/components/MusicArt";
import { PublicFrame } from "@/components/PublicFrame";
import { SleeveArt, sleeveIndex } from "@/components/SleeveArt";

export const metadata: Metadata = {
  title: "ZAMCOPS Member Portal | Register works and follow your royalties",
  description: "The member portal of the Zambian Music Copyright Protection Society (ZAMCOPS), for composers, authors and music publishers. Register works, follow royalty statements, and manage a late relative's estate.",
};

/** Examples of what a member sees. The songs, writers and amounts are made up and the captions say so. */
function WorkExample() {
  return (
    <figure className="demo o">
      <div className="lp">
        <div className="lp-disc mv mv-spin" aria-hidden><span>Ng&apos;oma</span></div>
        <div className="lp-sleeve">
          <Image src="/photos/congas-sleeve.jpg" alt="Record sleeve showing hands playing red conga drums" fill sizes="(max-width: 860px) 60vw, 360px" />
          <b aria-hidden>Ng&apos;oma</b>
        </div>
      </div>
      <div className="lp-notes">
        <p className="lp-title">Writers and shares</p>
        <div className="split" aria-hidden><i /><i /></div>
        <ul className="split-key">
          <li><b className="num">60%</b><span>Chanda M.<small>Composer and author. Confirmed</small></span></li>
          <li><b className="num">40%</b><span>Mutale K.<small>Author. Asked to confirm</small></span></li>
        </ul>
      </div>
      <MusicArt shape="cd" className="art-bl" />
      <figcaption>An example. The song and writers are made up.</figcaption>
    </figure>
  );
}

const SLIP = [["Ng'oma", "K 412.50"], ["Mvula", "K 268.00"], ["Ulendo", "K 96.75"]];

function PayoutExample() {
  return (
    <figure className="demo g">
      <MusicArt shape="headphones" className="art-tr" />
      <MusicArt shape="bars" className="art-bl" />
      <div className="slip-wrap">
        <div className="slip">
          <p className="slip-head">Royalty statement</p>
          <ul>
            {SLIP.map(([title, amount], i) => (
              <li key={title}>
                <span className={`cover c${sleeveIndex(title)}`} aria-hidden>{i === 0 ? <Image src="/photos/congas-sleeve.jpg" alt="" width={112} height={112} /> : <SleeveArt title={title} />}</span>
                <b>{title}</b><span className="num">{amount}</span>
              </li>
            ))}
          </ul>
          <p className="slip-total"><span>Available</span><b className="num">K 777.25</b></p>
          <p className="slip-to">Pay to mobile money, number ending 214</p>
        </div>
      </div>
      <figcaption>An example. The songs and amounts are made up.</figcaption>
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
            <MusicArt shape="notes" className="hero-notes" />
            <MusicArt shape="phone" className="hero-phone" />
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
          <div className="start-top">
            <h2 id="start" className="land-h">Find your way in</h2>
            <div className="art-row"><MusicArt shape="cd" /><MusicArt shape="phone" /><MusicArt shape="headphones" /><MusicArt shape="drum" /></div>
          </div>
          <ul className="ways">
            {WAYS.map(([href, title, text]) => <li key={href}><Link href={href}><b>{title}</b><span>{text}</span><IconNext /></Link></li>)}
          </ul>
        </section>
      </main>
      <LandFooter />
    </PublicFrame>
  );
}

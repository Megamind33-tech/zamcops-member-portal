import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { LandFooter } from "@/components/LandFooter";
import { MusicArt } from "@/components/MusicArt";
import { PublicFrame } from "@/components/PublicFrame";

export const metadata: Metadata = {
  title: "ZAMCOPS Member Portal | Register your songs and follow your royalties",
  description: "The member portal of the Zambian Music Copyright Protection Society (ZAMCOPS), for composers, authors and music publishers.",
};

const SIDES = [
  { id: "works", side: "Side A", name: "Your songs", tracks: [
    ["Register a song", "Title, writers, publisher and cover, all in one place."],
    ["Agree the split", "Your co-writers confirm their own share."],
    ["Get it checked", "A ZAMCOPS officer looks at every song."],
  ] },
  { id: "royalties", side: "Side B", name: "Your royalties", tracks: [
    ["Read your statement", "See what each song earned."],
    ["Ask to be paid", "MTN, Airtel, Zamtel or your bank."],
    ["Chase a missing payment", "Finance can look into past payments too."],
  ] },
];

const WAYS = [
  ["/register", "Join ZAMCOPS", "For composers, authors and publishers"],
  ["/open-account", "I’m a member, but I’ve never signed in", "Have your IPI number or WIPO ID ready"],
  ["/claim", "ZAMCOPS set up an account for me", "Claim it and choose a password"],
  ["/login", "Sign in", "With your email and password"],
];

export default function Landing() {
  return (
    <PublicFrame wide>
      <main>
        <section className="land-hero">
          <div className="land-in">
            <div className="land-txt">
              <h1>You wrote it. <span>Put your name on it.</span></h1>
              <p className="lead">ZAMCOPS is the Zambian Music Copyright Protection Society. Register your songs and follow your royalties here.</p>
              <div className="row">
                <Link href="/register" className="btn">Join ZAMCOPS</Link>
                <Link href="/login" className="btn ghost">Sign in</Link>
              </div>
            </div>
            <div className="disc turning">
              <Image src="/photos/singer-mic.jpg" alt="Singer performing into a microphone" fill sizes="(max-width: 860px) 112vw, 56vw" preload />
              <i className="disc-shine" aria-hidden />
              <label className="disc-label">
                <input type="checkbox" aria-label="Pause the record" />
                <svg viewBox="0 0 200 200" aria-hidden focusable="false">
                  <g className="disc-print">
                    <path id="ring" d="M100 100m-71 0a71 71 0 1 1 142 0a71 71 0 1 1-142 0" fill="none" />
                    <text><textPath href="#ring" textLength="436">ZAMCOPS LUSAKA ZAMBIA </textPath></text>
                  </g>
                  <circle cx="100" cy="100" r="34" />
                  <path className="is-on" d="M89 86v28M111 86v28" />
                  <path className="is-off" d="M91 83v34l27-17z" />
                </svg>
              </label>
            </div>
            <MusicArt shape="phone" className="hero-phone" />
          </div>
        </section>

        <section className="land-in record-side" aria-label="What you can do here">
          <div className="lp">
            <div className="lp-disc mv mv-spin" aria-hidden />
            <div className="lp-sleeve"><Image src="/photos/congas-sleeve.jpg" alt="Hands playing red conga drums" fill sizes="(max-width: 860px) 78vw, 480px" /></div>
          </div>
          <div className="sides">
            {SIDES.map((s) => (
              <section key={s.id} aria-labelledby={s.id}>
                <h2 id={s.id}><span>{s.side}</span> {s.name}</h2>
                <ol>{s.tracks.map(([title, text]) => <li key={title}><b>{title}</b><span>{text}</span></li>)}</ol>
              </section>
            ))}
          </div>
        </section>

        <section className="door" aria-labelledby="start">
          <div className="door-pic"><Image src="/photos/drummer.jpg" alt="Drummer in red playing tall wooden drums outdoors" fill sizes="(max-width: 860px) 100vw, 50vw" /></div>
          <div className="door-txt">
            <h2 id="start" className="land-h">Come in</h2>
            <ul>{WAYS.map(([href, title, text]) => <li key={href}><Link href={href}><b>{title}</b><span>{text}</span></Link></li>)}</ul>
          </div>
        </section>

        <section className="land-in estate" aria-labelledby="estates">
          <h2 id="estates" className="land-h">Songs outlive the people who write them</h2>
          <div>
            <p>If a member of your family has died, you can ask ZAMCOPS to pass their songs and royalties on to you.</p>
            <p>You will need the death certificate, proof that you are related, and letters of administration.</p>
            <Link href="/register" className="btn ghost">Start with your own account</Link>
          </div>
        </section>
      </main>
      <LandFooter />
    </PublicFrame>
  );
}

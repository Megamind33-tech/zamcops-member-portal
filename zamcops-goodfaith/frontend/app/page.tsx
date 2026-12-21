import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { PublicFrame } from "@/components/PublicFrame";

export const metadata: Metadata = {
  title: "ZAMCOPS | Register your music and collect your royalties",
  description: "The Zambia Copyright Protection Society portal for composers, authors and music publishers. Register works, see your WIPO Connect record, follow royalty statements, and manage a late relative's estate.",
};

const SERVICES = [
  {
    id: "works", title: "Register your works", photo: "/photos/stage-keys.jpg", alt: "Keyboard player performing on stage with a band", credit: "Trésor Kande",
    text: "Put each song on record with its title, covers, writers and the share each writer holds.",
    points: ["Co-writers who are members confirm their own share.", "Officers review every work and tell you what to fix.", "Publishers register for the artists they represent."],
  },
  {
    id: "wipo", title: "See your WIPO Connect record", photo: "/photos/congas.jpg", alt: "Musician playing conga drums", credit: "Ayoola Salako",
    text: "WIPO Connect is the system where ZAMCOPS keeps its members and their music. Link your record to see your names, numbers and works in it.",
    points: ["Link it with your IPI number or WIPO ID.", "We email a code to the address ZAMCOPS holds, so only you can link it.", "If something is wrong, send the correction from the same page."],
  },
  {
    id: "royalties", title: "Follow your royalties", photo: "/photos/sax-stage.jpg", alt: "Saxophone player performing under stage lights", credit: "Ayoola Salako",
    text: "Read your statements song by song, including past distributions, and ask for your available balance to be paid out.",
    points: ["Choose MTN, Airtel or Zamtel mobile money, or a bank account.", "See each payout request and its status.", "Tell finance if a past payment never reached you."],
  },
];

/** Public front page. A server component with no data fetching, so everything on it reads without JavaScript. */
export default function Landing() {
  return (
    <PublicFrame wide>
      <main>
        <section className="land-hero">
          <Image src="/photos/singer-mic.jpg" alt="Singer performing into a microphone" fill sizes="100vw" preload className="land-photo" />
          <div className="land-hero-txt">
            <p>Zambia Copyright Protection Society</p>
            <h1>Your music, on record and in your name.</h1>
            <p className="lead">For composers, authors and music publishers. Register your works, follow your royalties, and keep your membership in one account.</p>
            <div className="row">
              <Link href="/register" className="btn">Join ZAMCOPS</Link>
              <Link href="/login" className="btn ghost">Sign in</Link>
            </div>
          </div>
        </section>

        <div className="land-wrap">
          {SERVICES.map((s) => (
            <section key={s.id} className="land-row" aria-labelledby={s.id}>
              <div>
                <h2 id={s.id}>{s.title}</h2>
                <p>{s.text}</p>
                <ul>{s.points.map((p) => <li key={p}>{p}</li>)}</ul>
              </div>
              <figure>
                <Image src={s.photo} alt={s.alt} width={1600} height={1067} sizes="(max-width: 860px) 100vw, 560px" />
                <figcaption>Photo: {s.credit} / Unsplash</figcaption>
              </figure>
            </section>
          ))}

          <section className="land-panel" aria-labelledby="estates">
            <div>
              <h2 id="estates">When a member dies</h2>
              <p>Family members can claim the estate. Once ZAMCOPS approves it, they manage the works and receive their share of the royalties as heirs. You use your own account, never your relative&apos;s.</p>
              <Link href="/register" className="btn">Create your account</Link>
            </div>
            <div>
              <h3>ZAMCOPS needs three documents</h3>
              <ul><li>Death certificate</li><li>Proof of relationship</li><li>Letters of administration</li></ul>
              <p>You can send the claim first and add documents later. All three are needed before it can be approved.</p>
            </div>
          </section>

          <section className="land-start" aria-labelledby="start">
            <h2 id="start">Find your way in</h2>
            <ul>
              <li><Link href="/register"><b>I am new to ZAMCOPS</b><span>Apply as a composer, author or publisher</span></Link></li>
              <li><Link href="/open-account"><b>I am already a member</b><span>Open your account with your IPI number or WIPO ID</span></Link></li>
              <li><Link href="/claim"><b>ZAMCOPS added me</b><span>Claim the account an officer set up for you</span></Link></li>
              <li><Link href="/login"><b>I have an account</b><span>Sign in with your email and password</span></Link></li>
            </ul>
          </section>
        </div>
      </main>
      <footer className="land-foot">
        <span>ZAMCOPS · Zambia Copyright Protection Society</span>
        <span>Main photo: Hassan Kibwana / Unsplash</span>
        <Link href="/staff/login">Staff sign in</Link>
      </footer>
    </PublicFrame>
  );
}

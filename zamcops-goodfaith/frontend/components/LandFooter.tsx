import Link from "next/link";
import { SHAPES, type Shape } from "@/components/MusicArt";

const INK = "#1d0f03";
const PLACES: [Shape, number, number][] = [["headphones", 38, 8], ["record", 440, 20], ["phone", 678, 92], ["cd", 40, 262], ["notes", 290, 200], ["drum", 512, 287]];

/** The drawings scattered over the wave, with dots and dashes between them. */
function MusicShapes() {
  return (
    <svg className="foot-art" viewBox="0 0 820 480" aria-hidden focusable="false">
      {PLACES.map(([k, x, y]) => <g key={k} transform={`translate(${x} ${y})`}>{SHAPES[k].art}</g>)}
      <g fill="#fff"><circle className="mv mv-pop" cx="420" cy="42" r="13" /><circle className="mv mv-pop b1" cx="640" cy="258" r="11" /><circle className="mv mv-pop b2" cx="262" cy="252" r="9" /></g>
      <g fill={INK}><circle className="mv mv-pop b3" cx="470" cy="284" r="10" /><circle className="mv mv-pop b1" cx="28" cy="236" r="8" /></g>
      <g strokeWidth="8"><path d="m700 40 20-22" stroke={INK} /><path d="m246 390 20 20" stroke="#0a5c3d" /><path d="m712 356 18 20" stroke="#fff" /><path d="m20 330 20-20" stroke="#fff" /></g>
    </svg>
  );
}

const LINKS = [["#works", "Register your works"], ["#royalties", "Your royalties"], ["#estates", "When a member dies"], ["/login", "Sign in"], ["/staff/login", "Staff sign in"]];

/** The landing page's closing call and footer: an orange field that runs over a wave into a green one with the links and contacts. */
export function LandFooter() {
  return (
    <footer className="foot">
      <div className="foot-top">
        <div className="land-in">
          <div className="foot-call">
            <h2 className="land-h">Put your next song on record</h2>
            <Link href="/register" className="btn">Join ZAMCOPS</Link>
          </div>
          <MusicShapes />
        </div>
        <svg className="foot-wave" viewBox="0 0 1600 330" preserveAspectRatio="none" aria-hidden focusable="false">
          <path d="M0 226C70 208 180 200 300 246 420 294 500 326 640 322 900 314 1060 160 1290 62 1410 12 1510 0 1600 4V331H0z" />
        </svg>
      </div>
      <div className="foot-base">
        <div className="land-in">
          <div className="foot-brand">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/brand/zamcops-wordmark.png" alt="ZAMCOPS" width={204} height={48} />
            <p>Zambian Music Copyright Protection Society, member portal</p>
            <a className="btn" href="https://zamcops.org">Visit zamcops.org</a>
          </div>
          <nav aria-label="Footer">
            <ul>{LINKS.map(([href, label]) => <li key={href}><Link href={href}>{label}</Link></li>)}</ul>
          </nav>
          <div className="foot-contacts">
            <section aria-labelledby="contact">
              <h3 id="contact">Contact ZAMCOPS</h3>
              <address>
                <span>3rd Floor, Anchor House, Cairo Road, Lusaka, Zambia</span>
                <span>P.O. Box 51259, Lusaka</span>
                <a href="tel:+260211229270">+260 211 229270</a>
                <a href="mailto:info@zamcops.org">info@zamcops.org</a>
              </address>
            </section>
            <section aria-labelledby="maker">
              <h3 id="maker">Orange Mobility Solutions</h3>
              <address>
                <span>Built this portal and maintains it for ZAMCOPS.</span>
                <a href="tel:+260976092585">+260 976 092585</a>
                <a href="mailto:chansamax198@gmail.com">chansamax198@gmail.com</a>
              </address>
            </section>
          </div>
          <small>Photos: Hassan Kibwana and Ayoola Salako / Unsplash</small>
          <label className="still"><input type="checkbox" id="still" /> Stop the moving drawings</label>
        </div>
      </div>
    </footer>
  );
}

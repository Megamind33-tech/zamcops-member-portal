import Link from "next/link";

const INK = "#1d0f03";
const GREEN = "#0a5c3d";
const GOLD = "#ffc94d";

/** A record, a sound wave, a note, a drum, level bars and a plectrum: flat shapes with a hard dark shadow. Decoration only. */
function MusicShapes() {
  const wave = "M60 150c30-70 70-70 92-12s62 58 92-12 62-70 92-12";
  const pick = "M0-62c34 0 62 14 62 36 0 34-38 88-62 88s-62-54-62-88c0-22 28-36 62-36z";
  return (
    <svg className="foot-art" viewBox="0 0 820 470" aria-hidden focusable="false">
      {/* sound wave */}
      <path d={wave} transform="translate(12 16)" fill="none" stroke={INK} strokeWidth="54" />
      <path d={wave} fill="none" stroke={INK} strokeWidth="54" />
      <path d={wave} fill="none" stroke="#fff" strokeWidth="38" />
      {/* record */}
      <circle cx="568" cy="150" r="108" fill={GREEN} />
      <circle cx="548" cy="132" r="108" fill={INK} />
      {[92, 78, 64, 50].map((r) => <circle key={r} cx="548" cy="132" r={r} fill="none" stroke="#fff" strokeOpacity=".28" strokeWidth="2" />)}
      <circle cx="548" cy="132" r="36" fill={GOLD} />
      <circle cx="548" cy="132" r="8" fill={INK} />
      {/* plectrum */}
      <g transform="translate(738 236) rotate(18)">
        <path d={pick} transform="translate(12 10)" fill={INK} />
        <path d={pick} fill={GOLD} stroke={INK} strokeWidth="8" strokeLinejoin="round" />
      </g>
      {/* level bars */}
      {[[0, 70], [34, 120], [68, 92], [102, 140]].map(([x, h]) => (
        <g key={x} transform={`translate(${76 + x} ${386 - h})`}>
          <rect x="8" y="8" width="24" height={h} fill={INK} />
          <rect width="24" height={h} fill={GREEN} stroke={INK} strokeWidth="6" />
        </g>
      ))}
      {/* two joined notes */}
      <g transform="translate(300 238) rotate(-8)">
        {[["translate(11 11)", INK], ["", "#fff"]].map(([t, fill]) => (
          <g key={fill} transform={t} fill={fill} stroke={INK} strokeWidth="7" strokeLinejoin="round">
            <path d="M34 0 128-18V20L52 34V118H34z M110 22h18v78h-18z" />
            <ellipse cx="26" cy="120" rx="28" ry="20" transform="rotate(-18 26 120)" />
            <ellipse cx="102" cy="102" rx="28" ry="20" transform="rotate(-18 102 102)" />
          </g>
        ))}
      </g>
      {/* drum */}
      <g transform="translate(520 288)" strokeLinejoin="round">
        <path d="M12 26 40 112 30 166H122L112 112 140 26z" transform="translate(12 10)" fill={INK} />
        <path d="M0 26 32 112 22 166H114L104 112 136 26z" fill={GREEN} stroke={INK} strokeWidth="7" />
        <path d="M10 44 32 88 50 46 68 90 86 46 104 88 126 44" fill="none" stroke={GOLD} strokeWidth="7" />
        <ellipse cx="68" cy="24" rx="68" ry="20" fill="#fff" stroke={INK} strokeWidth="7" />
      </g>
      {/* confetti */}
      <g fill="#fff"><circle cx="420" cy="42" r="13" /><circle cx="770" cy="92" r="11" /><circle cx="262" cy="252" r="9" /></g>
      <g fill={INK}><circle cx="466" cy="262" r="10" /><circle cx="28" cy="236" r="8" /></g>
      <g strokeWidth="8"><path d="m690 40 20-22" stroke={INK} /><path d="m250 384 20 20" stroke={GREEN} /><path d="m712 356 18 20" stroke="#fff" /><path d="m20 330 20-20" stroke="#fff" /></g>
    </svg>
  );
}

const LINKS = [["#works", "Register your works"], ["#wipo", "Your WIPO Connect record"], ["#royalties", "Your royalties"], ["#estates", "When a member dies"], ["/login", "Sign in"], ["/staff/login", "Staff sign in"]];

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
        </div>
      </div>
    </footer>
  );
}

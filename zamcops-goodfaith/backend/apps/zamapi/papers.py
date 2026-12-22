"""ZAMCOPS's official papers: the letter of clearance for one song or a whole album, and the certificate of membership.

One look for all three: silver paper with the ZAMCOPS print, a silver edge with fine lettering, and a silver medal carrying the logo's own mark."""
import io
from decimal import Decimal
from math import cos, pi, sin

from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

from . import engraving as en
from . import pdfs

H = colors.HexColor
INK, GREY, RULE = H("#16181A"), H("#55595E"), H("#B9BDC2")
SILVER = [H("#F7F8F9"), H("#C3C7CC"), H("#8E9399"), H("#E9EBED"), H("#A6ABB1"), H("#F4F5F6")]
STEEL = [H("#2A2D31"), H("#6F757C"), H("#33373B"), H("#7C828A"), H("#2A2D31")]
W, HT = A4
EDGE = 15 * mm  # the silver edge on the right
L, R = 17 * mm, W - EDGE - 11 * mm
FULL = R - L


def _steps(n):
    return [i / (n - 1) for i in range(n)]


def _gradient(c, x0, y0, x1, y1, tones):
    c.linearGradient(x0, y0, x1, y1, tones, _steps(len(tones)))


def _steel_text(c, x, y, text, size):
    """Heavy lettering with a metal sheen."""
    c.saveState()
    t = c.beginText(x, y)
    t.setFont("Black", size)
    t.setTextRenderMode(7)
    t.textOut(text)
    c.drawText(t)
    wide = c.stringWidth(text, "Black", size)
    _gradient(c, x, y + size, x + wide, y - size * 0.3, STEEL)
    c.restoreState()


def _paper(c):
    c.setFillColor(colors.white)
    c.rect(0, 0, W, HT, stroke=0, fill=1)
    c.setStrokeColor(H("#DDE0E3"))
    c.setLineWidth(0.25)
    for i in range(-14, 116):  # fine water lines, drawn once per page
        base = i * 2.6 * mm
        p = c.beginPath()
        for s in range(61):
            x = (W - EDGE) * s / 60
            y = base + 7 * mm * sin(2 * pi * s / 60 * 1.15 + i * 0.021) + 3 * mm * sin(2 * pi * s / 60 * 2.6 + i * 0.05)
            p.moveTo(x, y) if s == 0 else p.lineTo(x, y)
        c.drawPath(p, stroke=1, fill=0)
    pdfs.draw_print(c, W, HT)
    # silver edge
    x = W - EDGE
    c.saveState()
    p = c.beginPath()
    p.rect(x, 0, EDGE, HT)
    c.clipPath(p, stroke=0, fill=0)
    _gradient(c, x, HT, W, 0, [SILVER[1], SILVER[0], SILVER[2], SILVER[3], SILVER[1], SILVER[0], SILVER[2], SILVER[1]])
    c.restoreState()
    c.setFillColor(INK)
    c.rect(x, 0, 3.2 * mm, HT, stroke=0, fill=1)
    c.saveState()
    p = c.beginPath()
    p.rect(x, 0, 3.2 * mm, HT)
    c.clipPath(p, stroke=0, fill=0)
    c.translate(x + 2.2 * mm, 0)
    c.rotate(90)
    c.setFillColor(H("#D5D8DB"))
    c.setFont("Barlow-SemiBold", 4.6)
    c.drawString(2 * mm, 0, "ZAMCOPS  •  Zambian Music Copyright Protection Society  •  " * 9)
    c.restoreState()


def _toothed(c, cx, cy, r, teeth=72, deep=0.95):
    p = c.beginPath()
    for i in range(teeth * 2):
        q = r if i % 2 else r * deep
        a = pi * i / teeth
        p.moveTo(cx + q * cos(a), cy + q * sin(a)) if i == 0 else p.lineTo(cx + q * cos(a), cy + q * sin(a))
    p.close()
    return p


def _disc(c, cx, cy, r):
    p = c.beginPath()
    p.circle(cx, cy, r)
    return p


def _filled(c, path, cx, cy, r, tones, turn=1):
    c.saveState()
    c.clipPath(path, stroke=0, fill=0)
    _gradient(c, cx - r, cy + r * turn, cx + r, cy - r * turn, tones)
    c.restoreState()


def medal(c, cx, cy, r, ribbons=True):
    """A silver medal with the logo's mark in the middle. The ribbon tails carry the colours of the logo."""
    if ribbons:
        for lean, tone in ((-1, H("#1E7A4C")), (1, H("#E8590C"))):
            c.saveState()
            c.translate(cx + lean * r * 0.34, cy - r * 0.6)
            c.rotate(lean * 16)
            wide, long = r * 0.62, r * 1.35
            p = c.beginPath()
            p.moveTo(-wide / 2, 0)
            p.lineTo(wide / 2, 0)
            p.lineTo(wide / 2, -long)
            p.lineTo(0, -long + wide * 0.42)
            p.lineTo(-wide / 2, -long)
            p.close()
            c.setFillColor(tone)
            c.drawPath(p, stroke=0, fill=1)
            c.setFillColor(colors.white)
            c.setFillAlpha(0.35)
            for k in (-0.36, 0.28):
                c.rect(wide * k, -long + wide * 0.42, wide * 0.07, long - wide * 0.42, stroke=0, fill=1)
            c.restoreState()
    _filled(c, _toothed(c, cx, cy, r), cx, cy, r, SILVER)
    _filled(c, _disc(c, cx, cy, r * 0.88), cx, cy, r, SILVER[::-1], turn=-1)
    _filled(c, _disc(c, cx, cy, r * 0.84), cx, cy, r, [H("#FFFFFF"), H("#CDD1D5"), H("#EEF0F1")])
    c.setStrokeColor(H("#7D838A"))
    c.setLineWidth(0.35)
    for q in (0.84, 0.56):
        c.circle(cx, cy, r * q, stroke=1, fill=0)
    c.setFillColor(H("#2F3337"))
    en._around(c, "ZAMBIAN MUSIC COPYRIGHT", cx, cy, r * 0.655, "Barlow-Bold", r * 0.128, pi / 2)
    en._around(c, "PROTECTION SOCIETY", cx, cy, r * 0.745, "Barlow-Bold", r * 0.128, -pi / 2, inside=True)
    _mark(c, cx, cy, r * 0.5)


def _mark(c, cx, cy, r):
    """The O of the logo with its ribbons, centred in a circle of radius r."""
    width = r * 1.28
    x, y = cx - width * 0.5, cy - width * 0.70
    for name, tone in (("thin", en.LEAF), ("middle", en.RED), ("thick", en.GREEN)):
        c.setFillColor(tone)
        c.drawPath(en._path(c, [(x + a * width, y + b * width) for a, b in en._ribbons()[name]], close=True), stroke=0, fill=1)
    ox, oy = x + 0.5095 * width, y + 0.9265 * width
    c.setFillColor(en.ORANGE)
    c.circle(ox, oy, 0.42 * width, stroke=0, fill=1)
    c.setFillColor(H("#F4F5F6"))
    c.circle(ox, oy, 0.15 * width, stroke=0, fill=1)


def _head(c, number, when):
    pdfs._logo(c, L, HT - 31 * mm, 46 * mm)
    c.setFillColor(GREY)
    c.setFont("Barlow", 8)
    for n, line in enumerate(["Zambian Music Copyright Protection Society", "3rd Floor, Anchor House, Cairo Road", "P.O. Box 51259, Lusaka, Zambia"]):
        c.drawString(L + 52 * mm, HT - (20.5 + n * 3.9) * mm, line)
    medal(c, R - 14 * mm, HT - 29 * mm, 16.5 * mm)


def _title(c, words, number, when, y):
    size = 31
    while c.stringWidth(words, "Black", size) > FULL - 36 * mm:
        size -= 0.5
    _steel_text(c, L, y, words, size)
    c.setFillColor(INK)
    c.setFont("Barlow-Bold", 10.5)
    c.drawString(L, y - 6.5 * mm, f"No. {number}")
    c.setFont("Barlow", 10)
    c.drawString(L + c.stringWidth(f"No. {number}", "Barlow-Bold", 10.5) + 6 * mm, y - 6.5 * mm, f"Issued {when:%d %B %Y}")


def _para(c, text, y, size=10, lead=13.6, color=INK, x=L, width=FULL, align=4):
    q = Paragraph(text, ParagraphStyle("p", fontName="Barlow", fontSize=size, leading=lead, textColor=color, alignment=align))
    _, h = q.wrap(width, HT)
    q.drawOn(c, x, y - h)
    return y - h


def _strong(text):
    from xml.sax.saxutils import escape

    return f'<font name="Barlow-Bold">{escape(str(text))}</font>'


def _script(c, name, y, size=34, center=None):
    text, font, z = pdfs._fit_text(c, name, "Script", size, FULL - (0 if center else 36 * mm), 16)
    c.setFillColor(INK)
    c.setFont(font, z if font == "Script" else z * 0.7)
    c.drawCentredString(center, y, text) if center else c.drawString(L, y, text)


def _headline(c, small, big, under, y, size=27):
    """The registered thing itself, centred and heavy. Long titles take two lines. Returns the y below it."""
    mid = (L + R) / 2
    c.setFillColor(INK)
    c.setFont("Barlow-Bold", 11)
    c.drawCentredString(mid, y, small)
    font = pdfs._face(big, "Black")
    while size > 13 and c.stringWidth(big, font, size) > FULL:
        size -= 0.5
    lines = simpleSplit(big, font, size, FULL)
    while len(lines) > 2 and size > 8:
        size -= 0.5
        lines = simpleSplit(big, font, size, FULL)
    c.setFont(font, size)
    y -= 2.2 * mm
    for line in lines:
        y -= size * 0.98
        c.drawCentredString(mid, y, line)
    if not under:
        return y - 1 * mm
    c.setFont("Barlow-SemiBold", 10)
    c.drawCentredString(mid, y - 6 * mm, under)
    return y - 6 * mm


def _foot(c, url, scan, page=""):
    """Code to scan, embossed seal, signature: always in the same place."""
    base = 11.5 * mm
    c.setFillColor(colors.white)
    c.setStrokeColor(RULE)
    c.setLineWidth(0.5)
    c.rect(L, base + 4 * mm, 25 * mm, 25 * mm, stroke=1, fill=1)
    c.drawImage(pdfs._qr(url), L + 1 * mm, base + 5 * mm, 23 * mm, 23 * mm)
    c.setFillColor(GREY)
    c.setFont("Barlow", 7.5)
    c.drawString(L, base, scan)
    medal(c, (L + R) / 2 + 2 * mm, base + 15.5 * mm, 14.5 * mm, ribbons=False)
    pdfs._sign_block(c, R - 52 * mm, base + 11.5 * mm, 52 * mm)
    if page:
        c.setFillColor(GREY)
        c.setFont("Barlow", 7.5)
        c.drawRightString(R, 7 * mm, page)


def _tick(c, x, y, size=3.4 * mm):
    c.setStrokeColor(INK)
    c.setLineWidth(0.8)
    c.rect(x, y, size, size, stroke=1, fill=0)
    c.setLineWidth(1.3)
    c.lines([(x + size * 0.2, y + size * 0.52, x + size * 0.43, y + size * 0.25), (x + size * 0.43, y + size * 0.25, x + size * 0.84, y + size * 0.8)])


def _writers(work):
    """(name, role, member number, share) for each writer. One person in two roles is one line with one share."""
    shares = {}
    for k in work.claims.all():
        if k.kind == "COPYRIGHT_OWNERSHIP" and k.is_current:
            shares[k.holder_id] = shares.get(k.holder_id, Decimal("0")) + k.percentage
    people = {}
    for x in work.contributions.select_related("party__member"):
        p = people.setdefault(x.party.id, {"party": x.party, "roles": []})
        if x.get_role_display() not in p["roles"]:
            p["roles"].append(x.get_role_display())
    out = []
    for pk, p in people.items():
        party = p["party"]
        number = (party.member.member_number or "Not yet issued") if party.is_member else "Not a member"
        out.append((party.name, ", ".join(p["roles"]), number, f"{shares.get(pk, Decimal('0')).normalize():f}%"))
    return out


def clearance_letter(works, number, url, holder, member_number, when, album="", declared=True, on_behalf="") -> bytes:
    """One letter for one registration: a single song, or an album with every approved song on it."""
    pdfs._fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"ZAMCOPS letter of clearance {number}")
    page = 1
    count = f"{pdfs._words(len(works))} ({len(works)}) musical work{'s' if len(works) != 1 else ''}"

    _paper(c)
    _head(c, number, when)
    _title(c, "Letter of Clearance", number, when, HT - 49 * mm)
    c.setFillColor(INK)
    c.setFont("Barlow-SemiBold", 9.5)
    c.drawString(L, HT - 63 * mm, "This letter is issued to")
    _script(c, holder, HT - 75.5 * mm)
    c.setFont("Barlow-Bold", 10.5)
    c.drawString(L, HT - 85.5 * mm, f"ZAMCOPS member number {member_number}" if member_number else "ZAMCOPS")
    behalf = f" on behalf of {_strong(on_behalf)}" if on_behalf else ""
    y = _para(c, f"To whom it may concern. It is certified that the {'album' if album else 'musical work'} named below, submitted by {_strong(holder)}{behalf}, was examined by ZAMCOPS and that "
              f"{f'its {count} are' if album else 'it is'} registered in the ZAMCOPS repertoire, with the writers and ownership shares declared in this letter.", HT - 88.5 * mm)
    small, big = (f"Registered album, {len(works)} song{'s' if len(works) != 1 else ''}", album) if album else ("Registered song" if works[0].get_work_type_display() == "Song" else "Registered work", works[0].title)
    y = _headline(c, small, big, "" if album else works[0].reference, y - (8 if album else 10) * mm, size=24 if album else 27)

    # one row per song, the same table for one song and for ten
    roomy = 1.4 if len(works) <= 3 else 1.15 if len(works) <= 6 else 1.0
    text, lead, pad = 8.2 * roomy, 3.7 * mm * roomy, 1.05 * mm * roomy ** 2
    cols = [L, L + 7 * mm, L + 59 * mm, L + 99 * mm, L + 121 * mm, R]
    end = 64 * mm  # the declaration and the signature need this much

    def head(y):
        c.setFillColor(INK)
        c.rect(L, y - 6 * mm, FULL, 6 * mm, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Barlow-SemiBold", 8)
        for x, word in zip(cols, ["No.", "Song and reference", "Writer", "Role", "Member number"], strict=False):
            c.drawString(x + 1.2 * mm, y - 4.1 * mm, word)
        c.drawRightString(R - 1.2 * mm, y - 4.1 * mm, "Share")
        return y - 6 * mm

    def new_page():
        nonlocal page
        c.setFillColor(GREY)
        c.setFont("Barlow", 7.5)
        c.drawRightString(R, 7 * mm, f"No. {number}, page {page}. Continues on page {page + 1}.")
        c.showPage()
        page += 1
        _paper(c)
        pdfs._logo(c, L, HT - 27 * mm, 34 * mm)
        c.setFillColor(INK)
        c.setFont("Barlow-Bold", 10)
        c.drawRightString(R, HT - 22 * mm, f"Letter of Clearance No. {number}")
        return head(HT - 33 * mm)

    y = head(y - (4 if album else 8) * mm)
    rows = []
    for i, w in enumerate(works, 1):
        people = _writers(w)
        for k in range(0, max(len(people), 1), 20):  # a song with very many writers may cross a page
            rows.append((i, w, people[k:k + 20], k > 0))
    for at, (i, w, people, more) in enumerate(rows):
        tall = max(2, len(people)) * lead + 2 * pad
        last = at == len(rows) - 1
        if y - tall < (end if last else 14 * mm):
            y = new_page()
        if at % 2 == 1:
            c.setFillColor(H("#EDEFF1"))
            c.setFillAlpha(0.7)
            c.rect(L, y - tall, FULL, tall, stroke=0, fill=1)
            c.setFillAlpha(1)
        line = y - pad - lead * 0.74
        c.setFillColor(INK)
        c.setFont("Barlow-Bold", text)
        c.drawString(cols[0] + 1.2 * mm, line, "" if more else str(i))
        t, f, z = pdfs._fit_text(c, w.title, "Barlow-Bold", text * 1.08, cols[2] - cols[1] - 3 * mm, 6)
        c.setFont(f, z)
        c.drawString(cols[1] + 1.2 * mm, line, t)
        c.setFillColor(GREY)
        c.setFont("Barlow", text * 0.92)
        iswc = getattr(w, "iswc", None)
        c.drawString(cols[1] + 1.2 * mm, line - lead, "continued" if more else f"{w.reference}{f', ISWC {iswc.iswc}' if iswc and iswc.iswc else ''}")
        for n, (name, role, num, share) in enumerate(people):
            at_y = line - n * lead
            for x, x2, value, face in ((cols[2], cols[3], name, "Barlow-SemiBold"), (cols[3], cols[4], role, "Barlow"), (cols[4], cols[5] - 13 * mm, num, "Barlow-SemiBold")):
                v, f, z = pdfs._fit_text(c, value, face, text, x2 - x - 2 * mm, 5)
                c.setFillColor(INK)
                c.setFont(f, z)
                c.drawString(x + 1.2 * mm, at_y, v)
            c.setFont("Barlow-Bold", text * 1.05)
            c.drawRightString(R - 1.2 * mm, at_y, share)
        y -= tall
        c.setStrokeColor(RULE)
        c.setLineWidth(0.4)
        c.line(L, y, R, y)

    # what the member confirmed, and where ZAMCOPS's responsibility ends
    top = 60.5 * mm
    c.setFillColor(INK)
    c.setFont("Barlow-Bold", 9)
    c.drawString(L + (5.2 * mm if declared else 0), top, "Declaration by the member")
    if declared:
        _tick(c, L, top - 0.6 * mm)
    said = (f"When registering, {_strong(holder)} confirmed that everything submitted is true, accurate and complete, and that nobody else's rights were left out." if declared
            else f"This registration rests on the information that {_strong(holder)} gave to ZAMCOPS.")
    _para(c, f"{said} ZAMCOPS relied on this and is not responsible for any claim, dispute or loss that comes from information that was false, incomplete or left out. "
          "This letter confirms registration only. It is not a licence to use the music, and it does not transfer any right. The code below shows whether it is still valid.", top - 1.8 * mm, size=8, lead=10.4, color=H("#33373B"))
    _foot(c, url, "Scan to check this letter", f"No. {number}, page {page} of {page}" if page > 1 else "")
    c.showPage()
    c.save()
    return buf.getvalue()


def certificate(member) -> bytes:
    pdfs._fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"ZAMCOPS membership certificate {member.member_number}")
    _paper(c)
    _head(c, "", None)
    mid = (L + R) / 2
    _steel_text(c, L, HT - 58 * mm, "Certificate", 44)
    c.setFillColor(INK)
    c.setFont("Black", 17)
    c.drawString(L, HT - 66.5 * mm, "of Membership")
    c.setFont("Barlow-SemiBold", 11)
    c.drawString(L, HT - 84 * mm, "This certificate is awarded to")
    text, font, z = pdfs._fit_text(c, member.legal_name, "Script", 54, FULL, 22)
    c.setFont(font, z if font == "Script" else z * 0.65)
    c.drawString(L, HT - 104 * mm, text)
    c.setStrokeColor(RULE)
    c.setLineWidth(0.8)
    c.line(L, HT - 111 * mm, R, HT - 111 * mm)
    kind = member.get_category_display()
    _para(c, f"It is certified that {_strong(member.legal_name)} has been admitted to the Zambian Music Copyright Protection Society as a registered {_strong(kind)}, "
          "and is entitled to the rights and bound by the duties of membership for as long as this membership is valid.", HT - 117 * mm, size=11.5, lead=16.5)
    _headline(c, "ZAMCOPS member number", member.member_number, f"Registered {kind}", HT - 158 * mm, size=37)
    for x, label, value in ((mid - 38 * mm, "Member since", member.registered_on), (mid + 38 * mm, "Valid until", member.expires_on)):
        c.setFillColor(GREY)
        c.setFont("Barlow", 10)
        c.drawCentredString(x, HT - 201 * mm, label)
        c.setFillColor(INK)
        c.setFont("Barlow-Bold", 14)
        c.drawCentredString(x, HT - 207.5 * mm, f"{value:%d %B %Y}")
    _foot(c, f"{settings.PUBLIC_SITE_URL.rstrip('/')}/verify/{member.member_number}", "Scan to check this membership")
    c.showPage()
    c.save()
    return buf.getvalue()

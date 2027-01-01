"""ZAMCOPS's official papers: the letter of clearance for one song or a whole album, the certificate of membership and the payment receipt.

One look for all of them: silver paper with the ZAMCOPS print, a silver edge with fine lettering, and a silver seal carrying the logo's own mark.
The General Manager signs the letters of clearance, the Board Secretary the certificate."""
import base64
import io
import json
from decimal import Decimal
from functools import lru_cache
from math import cos, pi, sin
from pathlib import Path
from xml.sax.saxutils import escape

from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.graphics.barcode import code128
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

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


@lru_cache(maxsize=1)
def _ribbons():
    """The outlines of the three ribbons under the O of the logo."""
    return json.loads((Path(__file__).parent / "assets" / "mark-ribbons.json").read_text())


def _around(c, text, cx, cy, r, font, size, middle, inside=False):
    """Text on a circle, centred on the angle `middle`. `inside` reads along the bottom."""
    way = 1 if inside else -1
    a = middle - way * c.stringWidth(text, font, size) / r / 2
    c.setFont(font, size)
    for ch in text:
        half = c.stringWidth(ch, font, size) / r / 2
        a += way * half
        c.saveState()
        c.translate(cx + r * cos(a), cy + r * sin(a))
        c.rotate((a + way * pi / 2) * 180 / pi)
        c.drawCentredString(0, 0, ch)
        c.restoreState()
        a += way * half


def seal(c, cx, cy, r):
    """A silver seal with the society's name around the logo's mark."""
    _filled(c, _toothed(c, cx, cy, r), cx, cy, r, SILVER)
    _filled(c, _disc(c, cx, cy, r * 0.88), cx, cy, r, SILVER[::-1], turn=-1)
    _filled(c, _disc(c, cx, cy, r * 0.84), cx, cy, r, [H("#FFFFFF"), H("#CDD1D5"), H("#EEF0F1")])
    c.setStrokeColor(H("#7D838A"))
    c.setLineWidth(0.35)
    for q in (0.84, 0.56):
        c.circle(cx, cy, r * q, stroke=1, fill=0)
    c.setFillColor(H("#2F3337"))
    _around(c, "ZAMBIAN MUSIC COPYRIGHT", cx, cy, r * 0.655, "Barlow-Bold", r * 0.128, pi / 2)
    _around(c, "PROTECTION SOCIETY", cx, cy, r * 0.745, "Barlow-Bold", r * 0.128, -pi / 2, inside=True)
    _mark(c, cx, cy, r * 0.5)


def _mark(c, cx, cy, r):
    """The O of the logo with its ribbons, centred in a circle of radius r."""
    width = r * 1.28
    x, y = cx - width * 0.5, cy - width * 0.70
    for name, tone in (("thin", H("#2F8F63")), ("middle", H("#B3261E")), ("thick", H("#0B3B2A"))):
        c.setFillColor(tone)
        p = c.beginPath()
        for n, (a, b) in enumerate(_ribbons()[name]):
            (p.lineTo if n else p.moveTo)(x + a * width, y + b * width)
        p.close()
        c.drawPath(p, stroke=0, fill=1)
    ox, oy = x + 0.5095 * width, y + 0.9265 * width
    c.setFillColor(pdfs.ORANGE)
    c.circle(ox, oy, 0.42 * width, stroke=0, fill=1)
    c.setFillColor(H("#F4F5F6"))
    c.circle(ox, oy, 0.15 * width, stroke=0, fill=1)


def _head(c):
    pdfs._logo(c, L, HT - 31 * mm, 46 * mm)
    c.setFillColor(GREY)
    c.setFont("Barlow", 8)
    for n, line in enumerate(["Zambian Music Copyright Protection Society", "3rd Floor, Anchor House, Cairo Road", "P.O. Box 51259, Lusaka, Zambia"]):
        c.drawRightString(R, HT - (20.5 + n * 3.9) * mm, line)


def _title(c, words, number, when, y):
    size = 38
    while c.stringWidth(words, "Black", size) > FULL:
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
    return f'<font name="Barlow-Bold">{escape(str(text))}</font>'


def _script(c, name, y, size=34):
    text, font, z = pdfs._fit_text(c, name, "Script", size, FULL, 16)
    c.setFillColor(INK)
    c.setFont(font, z if font == "Script" else z * 0.7)
    c.drawString(L, y, text)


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
    under, font, z = pdfs._fit_text(c, under, "Barlow-SemiBold", 10, FULL, 7)
    c.setFont(font, z)
    c.drawCentredString(mid, y - 6 * mm, under)
    return y - 6 * mm


def _sign(c, x, y, width, office="BOARD_SECRETARY"):
    """The Board Secretary's signature and name when a super administrator has uploaded them. Until then an empty line: never invented."""
    from apps.memberships.models import OfficialSignature

    o = OfficialSignature.get(office)
    role = OfficialSignature.Office(office).label
    if o:
        img = ImageReader(io.BytesIO(base64.b64decode(o.image.split(",", 1)[-1])))
        iw, ih = img.getSize()
        k = min(width / iw, 16 * mm / ih)
        c.drawImage(img, x, y + 1 * mm, iw * k, ih * k, mask="auto")
    c.setStrokeColor(INK)
    c.setLineWidth(0.4)
    c.line(x, y, x + width, y)
    title = (o and o.officer_title) or role
    lines = [(o.officer_name, "Barlow-Bold", 10, INK), (f"{title}, ZAMCOPS", "Barlow", 9, GREY)] if o else [(role, "Barlow-Bold", 10, INK), ("ZAMCOPS", "Barlow", 9, GREY)]
    for n, (text, font, size, tone) in enumerate(lines):
        text, font, size = pdfs._fit_text(c, text, font, size, width, 6)
        c.setFillColor(tone)
        c.setFont(font, size)
        c.drawString(x, y - (5 + n * 4.5) * mm, text)


def _foot(c, url, scan, page="", signed=True):
    """Code to scan, seal, signature: always in the same place."""
    base = 11.5 * mm
    c.setFillColor(colors.white)
    c.setStrokeColor(RULE)
    c.setLineWidth(0.5)
    c.rect(L, base + 4 * mm, 25 * mm, 25 * mm, stroke=1, fill=1)
    c.drawImage(pdfs._qr(url), L + 1 * mm, base + 5 * mm, 23 * mm, 23 * mm)
    c.setFillColor(GREY)
    c.setFont("Barlow", 7.5)
    c.drawString(L, base, scan)
    seal(c, (L + R) / 2 + 2 * mm, base + 15.5 * mm, 14.5 * mm)
    if signed:
        _sign(c, R - 52 * mm, base + 11.5 * mm, 52 * mm)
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


NAVY = H("#14396E")
AFFILIATION = ["(Non-profit making, affiliated to the International Confederation of Societies of Authors and Composers (CISAC)",
               "and the Ministry of Commerce, Trade and Industry)"]
NOTES = ["This letter does not in any way guarantee air play. All music users, including broadcasting stations, have the right to play what they want to play.",
         "All CDs, tapes etc. must have the required copyright information (i.e. names of composers, publisher/producer, performers, arrangers etc.) "
         "inscribed before they are submitted to broadcasting stations."]


def _letterhead(c):
    pdfs._logo(c, L, HT - 27 * mm, 38 * mm)
    x, width = L + 42 * mm, FULL - 42 * mm
    c.setFillColor(NAVY)
    size = 20
    while c.stringWidth("ZAMBIAN MUSIC COPYRIGHT PROTECTION SOCIETY", "Black", size) > width:
        size -= 0.25
    c.setFont("Black", size)
    c.drawString(x, HT - 19 * mm, "ZAMBIAN MUSIC COPYRIGHT PROTECTION SOCIETY")
    c.setFont("Barlow-SemiBold", 7.6)
    for n, line in enumerate(AFFILIATION):
        c.drawString(x, HT - (23.6 + n * 3.4) * mm, line)
    c.setFillColor(pdfs.ORANGE)
    c.rect(L, HT - 33 * mm, FULL, 1.1 * mm, stroke=0, fill=1)
    c.setFillColor(NAVY)
    c.setFont("Barlow-SemiBold", 9)
    for n, line in enumerate(["Tel: +260 211 229270", "Cell: +260 762 319506 / +260 776 5555564", "Email: info@zamcops.org", "www.zamcops.org.zm"]):
        c.drawString(L, HT - (38.5 + n * 4.1) * mm, line)
    for n, line in enumerate(["Anchor House, 3rd Floor,", "Cairo Road, Lusaka", "P.O. Box 51259, Lusaka, Zambia"]):
        c.drawRightString(R, HT - (38.5 + n * 4.1) * mm, line)


def _letterfoot(c, number, url, page, pages_note):
    """The slogan and logo of the Society's letterhead, with the code to scan, the bar code and the seal."""
    c.setFillColor(pdfs.ORANGE)
    c.rect(L, 40 * mm, FULL, 1.1 * mm, stroke=0, fill=1)
    c.setFillColor(NAVY)
    c.setFont("Barlow-Bold", 11.5)
    c.drawString(L, 34.5 * mm, "“Protecting the creator through copyright”")
    pdfs._logo(c, R - 34 * mm, 27 * mm, 34 * mm)
    c.drawImage(pdfs._qr(url), L, 8 * mm, 22 * mm, 22 * mm)
    c.setFillColor(INK)
    bar = code128.Code128(number, barHeight=11 * mm, barWidth=0.235 * mm, quiet=0)
    bar.drawOn(c, L + 27 * mm, 15 * mm)
    c.setFillColor(GREY)
    c.setFont("PlexMono", 7.2)
    c.drawString(L + 27 * mm, 11.6 * mm, number)
    c.setFont("Barlow", 7.2)
    c.drawString(L + 27 * mm, 8 * mm, "Scan the code to check this letter")
    seal(c, R - 17 * mm, 16.5 * mm, 10.5 * mm)
    if pages_note:
        c.drawRightString(R - 32 * mm, 8 * mm, f"Page {page}. {pages_note}")


def _people(work):
    """Each person who was declared on the song, with the part they played."""
    parts = [f"{escape(name)} ({roles.replace(' (music)', '').replace(' (lyrics)', '')})" for name, roles, *_ in _writers(work)]
    parts += [f"{escape(str(p))} (Performer)" for p in (getattr(work, "performers", None) or [])]
    return ", ".join(parts)


def clearance_letter(works, number, url, holder, member_number, when, album="", declared=True, on_behalf="", note="") -> bytes:
    """One letter for one registration, worded as the Society's own letter: a single song, or an album with every approved song."""
    pdfs._fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"ZAMCOPS letter of clearance {number}")
    page, many = 1, len(works) > 1
    left, width = L + 6 * mm, FULL - 12 * mm

    def para(text, y, **kw):
        return _para(c, text, y, size=11, lead=15, x=kw.pop("x", left), width=kw.pop("width", width), align=0)

    def room(y, need):
        nonlocal page
        if y - need >= 45 * mm:
            return y
        _letterfoot(c, number, url, page, "Continues on the next page.")
        c.showPage()
        page += 1
        _paper(c)
        _letterhead(c)
        return HT - 62 * mm

    _paper(c)
    _letterhead(c)
    day = when.day
    end = "th" if 11 <= day % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    y = para(f"{day}<super>{end}</super> {when:%B, %Y}", HT - 60 * mm)
    c.setFillColor(INK)
    c.setFont("Barlow-Bold", 13.5)
    mid = (L + R) / 2
    y -= 8 * mm
    c.drawCentredString(mid, y, "TO WHOM IT MAY CONCERN")
    half = c.stringWidth("TO WHOM IT MAY CONCERN", "Barlow-Bold", 13.5) / 2
    c.setLineWidth(0.9)
    c.setStrokeColor(INK)
    c.line(mid - half, y - 1.6 * mm, mid + half, y - 1.6 * mm)
    behalf = f" on behalf of {_strong(on_behalf)}" if on_behalf else ""
    member = f" (member number {escape(member_number)})," if member_number else ""
    what = f"songs on the album {_strong(album)} listed below" if album else f"song{'s' if many else ''} listed below"
    y = para(f"{_strong(holder)}, a ZAMCOPS member{member} has officially registered{behalf} as the Composer/Author/Arranger of the {what}.", y - 7 * mm)
    y -= 5 * mm
    for i, w in enumerate(works, 1):
        who = _people(w)
        y = room(y, 14 * mm)
        y = para(f"{i}.&nbsp;&nbsp;{_strong(w.title)}", y, x=left + 5 * mm, width=width - 5 * mm)
        y = _para(c, who, y - 0.3 * mm, size=9.5, lead=12.4, color=H("#33373B"), x=left + 10 * mm, width=width - 10 * mm, align=0) - 2.4 * mm

    y = room(y, 100 * mm)
    y -= 2 * mm
    y = para(_strong("Notes"), y)
    for text in NOTES:
        c.setFillColor(INK)
        c.circle(left + 7 * mm, y - 4.8 * mm, 0.8 * mm, stroke=0, fill=1)
        y = para(text, y - 1.5 * mm, x=left + 13 * mm, width=width - 13 * mm)
    y = para("Any assistance rendered to this member will be appreciated.", y - 5 * mm)
    y = para("Yours faithfully,", y - 4 * mm)
    _sign(c, left, y - 19 * mm, 55 * mm, "GENERAL_MANAGER")
    _letterfoot(c, number, url, page, "End of letter." if page > 1 else "")
    c.showPage()
    c.save()
    return buf.getvalue()


def certificate(member) -> bytes:
    pdfs._fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"ZAMCOPS membership certificate {member.member_number}")
    _paper(c)
    _head(c)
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


def verify_url(kind, reference) -> str:
    return f"{settings.PUBLIC_SITE_URL.rstrip('/')}/verify/{kind}/{reference}"


def letter_number(item) -> str:
    return f"ZAMCOPS/CL/{item.reference}"


def song_letter(work) -> bytes:
    """Only for an APPROVED song. It says what was registered and who declared which share. It is not a licence."""
    note = f", from the album {work.album.title}" if work.album_id else ""
    if alts := [a.title for a in work.alt_titles.all()]:
        note += f", also known as {'; '.join(alts)}"
    who = work.submitted_by
    return clearance_letter([work], letter_number(work), verify_url("work", work.reference), who.legal_name, who.member_number, work.reviewed_at or work.created_at,
                            declared=bool(work.declared_at), on_behalf=work.on_behalf_of.name if work.on_behalf_of_id else "", note=note)


def album_letter(album, songs) -> bytes:
    """One letter for the album, with the approved `songs` only."""
    who = album.member
    return clearance_letter(songs, letter_number(album), verify_url("work", album.reference), who.legal_name, who.member_number, max(w.reviewed_at or w.created_at for w in songs),
                            album=album.title, declared=all(w.declared_at for w in songs))


def receipt(payment) -> bytes:
    from django.utils import timezone

    from apps.payments.statements import LUSAKA

    pdfs._fonts()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    r, m = payment.receipt, payment.member
    c.setTitle(f"ZAMCOPS receipt {r.number}")
    _paper(c)
    _head(c)
    when = timezone.localtime(payment.verified_at or r.issued_at, LUSAKA)
    _title(c, "Receipt", r.number, when, HT - 52 * mm)
    kwacha = payment.currency == "ZMW"
    amount = f"K{payment.amount:,.2f}" if kwacha else f"{payment.currency} {payment.amount:,.2f}"
    y = _headline(c, "Amount received", amount, pdfs.amount_in_words(payment.amount) if kwacha else "", HT - 78 * mm, size=44)
    rows = [("Status", "Paid in full" if payment.status == "SUCCEEDED" else payment.get_status_display()), ("Received from", m.legal_name), ("ZAMCOPS member number", m.member_number), ("Category", m.get_category_display()),
            ("Payment for", payment.get_purpose_display()), ("Title", payment.about), ("Membership years", str(payment.years) if payment.purpose.startswith("MEMBERSHIP") and payment.years > 1 else ""),
            ("Payment reference", payment.reference), ("Time", f"{when:%H:%M}")]
    y -= 12 * mm
    c.setFillColor(INK)
    c.rect(L, y - 6 * mm, FULL, 6 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Barlow-SemiBold", 8)
    c.drawString(L + 2 * mm, y - 4.1 * mm, "Payment details")
    y -= 6 * mm
    style = ParagraphStyle("v", fontName="Barlow-SemiBold", fontSize=10.5, leading=13.5, textColor=INK)
    for n, (label, value) in enumerate((k, v) for k, v in rows if v):
        q = Paragraph(escape(str(value)), style)
        _, h = q.wrap(FULL - 56 * mm, 100 * mm)
        tall = h + 4.4 * mm
        if n % 2:
            c.setFillColor(H("#EDEFF1"))
            c.setFillAlpha(0.7)
            c.rect(L, y - tall, FULL, tall, stroke=0, fill=1)
            c.setFillAlpha(1)
        c.setFillColor(GREY)
        c.setFont("Barlow", 10)
        c.drawString(L + 2 * mm, y - 2.2 * mm - 10.2, label)
        q.drawOn(c, L + 54 * mm, y - 2.2 * mm - h)
        y -= tall
        c.setStrokeColor(RULE)
        c.setLineWidth(0.4)
        c.line(L, y, R, y)
    _foot(c, verify_url("receipt", r.number), "Scan to check this receipt", signed=False)
    c.setFillColor(INK)
    c.setFont("Barlow-Bold", 10)
    c.drawString(R - 52 * mm, 36 * mm, "Check this receipt")
    _para(c, "Scan the code with a phone camera. A real receipt opens on the ZAMCOPS website with the same number and amount. No signature is needed.", 34 * mm, size=8.5, lead=11.5, color=GREY, x=R - 52 * mm, width=52 * mm, align=0)
    c.showPage()
    c.save()
    return buf.getvalue()

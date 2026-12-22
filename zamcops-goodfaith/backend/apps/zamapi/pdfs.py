"""Membership certificate and payment receipt PDFs (reportlab). Both carry a QR to the public verify page."""
import io
from pathlib import Path

import qrcode
from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

ORANGE = colors.HexColor("#E8590C")
INK = colors.HexColor("#1c1b18")
MUTED = colors.HexColor("#6a665d")


def _qr(url: str) -> ImageReader:
    img = qrcode.make(url, box_size=6, border=1)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return ImageReader(buf)


LOGO = Path(__file__).parent / "assets" / "zamcops-wordmark.png"


def _logo(c, x, y, width):
    """The ZAMCOPS wordmark (transparent PNG supplied by ZAMCOPS, 485 px wide so it stays sharp up to ~40 mm). Returns its height, or 0 if missing."""
    if not LOGO.exists():
        return 0
    img = ImageReader(str(LOGO))
    iw, ih = img.getSize()
    c.drawImage(img, x, y, width, width * ih / iw, mask="auto")
    return width * ih / iw


_logo_tight = _logo


PRINT = Path(__file__).parent / "assets" / "zamcops-print.png"
_print = {}


def _print_images():
    """ZAMCOPS's background print, supplied as an A4 portrait sheet, and one mark cut out of it for other shapes."""
    if not _print:
        from PIL import Image, ImageDraw

        sheet = Image.open(PRINT).convert("RGBA")
        _print["sheet"] = ImageReader(sheet.copy())
        ImageDraw.Draw(sheet).ellipse((508, 746, 926, 1164), fill=(0, 0, 0, 0))  # the neighbour that reaches into the cut
        _print["mark"] = ImageReader(sheet.crop((820, 262, 1340, 972)))
    return _print


def draw_print(c, w, h):
    """The print, across the whole page. It is see-through, so it can go under the text or over a finished form."""
    p = _print_images()
    if h > w:
        c.drawImage(p["sheet"], 0, 0, w, h, mask="auto")
        return
    mw, mh = h * 0.36, h * 0.36 * 710 / 520
    for x, y in ((0.17, 0.70), (0.50, 0.70), (0.83, 0.70), (0.335, 0.31), (0.665, 0.31)):
        c.drawImage(p["mark"], w * x - mw / 2, h * y - mh / 2, mw, mh, mask="auto")


def with_print(pdf: bytes) -> bytes:
    """The same document with the print on every page."""
    from pypdf import PdfReader, PdfWriter

    out, sheets = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf))), {}
    for page in out.pages:
        size = float(page.mediabox.width), float(page.mediabox.height)
        if size not in sheets:
            buf = io.BytesIO()
            c = canvas.Canvas(buf, pagesize=size)
            draw_print(c, *size)
            c.save()
            sheets[size] = PdfReader(buf).pages[0]
        page.merge_page(sheets[size])
    buf = io.BytesIO()
    out.write(buf)
    return buf.getvalue()


def _gm_signature():
    """(image, name, title) of the General Manager if a super administrator has uploaded the signature; otherwise None. Never invented."""
    from apps.memberships.models import OfficialSignature

    o = OfficialSignature.get(OfficialSignature.Office.GENERAL_MANAGER)
    return (o.image, o.officer_name, o.officer_title or "General Manager") if o else None


def _sign_block(c, x, y, width=58 * mm, fallback_title="Authorised officer"):
    """A signature line with the General Manager's mark above it when on file, and their name and title beneath."""
    gm = _gm_signature()
    if gm:
        img = ImageReader(io.BytesIO(__import__("base64").b64decode(gm[0].split(",", 1)[-1])))
        iw, ih = img.getSize()
        sc = min(width / iw, 16 * mm / ih)
        c.drawImage(img, x, y + 1 * mm, iw * sc, ih * sc, mask="auto")
    c.setStrokeColor(INK)
    c.setLineWidth(0.4)
    c.line(x, y, x + width, y)
    c.setFillColor(INK)
    c.setFont("Barlow-Bold", 10)
    c.drawString(x, y - 5 * mm, gm[1] if gm else fallback_title)
    c.setFont("Barlow", 9)
    c.setFillColor(MUTED)
    c.drawString(x, y - 9.5 * mm, (gm[2] if gm else "Repertoire Department") + ", ZAMCOPS")


def _verify_url(number: str) -> str:
    return f"{settings.PUBLIC_SITE_URL.rstrip('/')}/verify/{number}"


def membership_certificate(member) -> bytes:
    buf = io.BytesIO()
    w, h = landscape(A4)
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.setTitle(f"ZAMCOPS membership certificate {member.member_number}")
    from . import guilloche as gl

    _fonts()
    c.setFillColor(colors.HexColor("#FFFBF4"))
    c.rect(0, 0, w, h, stroke=0, fill=1)
    draw_print(c, w, h)
    c.saveState()
    c.setStrokeAlpha(0.35)
    _stroke_lines(c, [[(x, y * 26 * mm + 14 * mm) for x, y in l] for l in gl.waves(w, 1.0, bands=26)], colors.HexColor("#BFDCCB"), 0.14, clip=(0, 0, w, 40 * mm))
    c.restoreState()
    c.setFillColor(CARD_INK)
    c.rect(0, h - 9 * mm, w, 9 * mm, stroke=0, fill=1)
    c.rect(0, 0, w, 9 * mm, stroke=0, fill=1)
    c.setStrokeColor(ORANGE)
    c.setLineWidth(3)
    c.rect(12 * mm, 12 * mm, w - 24 * mm, h - 24 * mm)
    c.setLineWidth(0.6)
    c.rect(16 * mm, 16 * mm, w - 32 * mm, h - 32 * mm)
    if not _logo(c, w / 2 - 28 * mm, h - 50 * mm, 56 * mm):
        c.setFillColor(ORANGE)
        c.setFont("Barlow-Bold", 30)
        c.drawCentredString(w / 2, h - 42 * mm, "ZAMCOPS")
    c.setFillColor(MUTED)
    c.setFont("Barlow", 11)
    c.drawCentredString(w / 2, h - 58 * mm, "Zambian Music Copyright Protection Society")
    c.setFillColor(INK)
    c.setFont("BarlowCond", 32)
    c.drawCentredString(w / 2, h - 75 * mm, "Certificate of Membership")
    c.setFont("Barlow", 12)
    c.drawCentredString(w / 2, h - 90 * mm, "This certifies that")
    c.setFont("BarlowCond", 38)
    c.drawCentredString(w / 2, h - 106 * mm, member.legal_name)
    c.setFont("Barlow", 12)
    c.drawCentredString(w / 2, h - 120 * mm, f"is a registered {member.get_category_display()} of ZAMCOPS")
    c.setFont("Barlow-Bold", 14)
    c.drawCentredString(w / 2, h - 134 * mm, f"Membership number {member.member_number}")
    c.setFont("Barlow", 11)
    c.setFillColor(MUTED)
    c.drawCentredString(w / 2, h - 146 * mm, f"Member since {member.registered_on:%d %B %Y} · Valid until {member.expires_on:%d %B %Y}")
    _sign_block(c, 30 * mm, 46 * mm, fallback_title="Authorised officer")
    c.drawImage(_qr(_verify_url(member.member_number)), w - 62 * mm, 24 * mm, 34 * mm, 34 * mm)
    c.setFont("Barlow", 8)
    c.drawRightString(w - 28 * mm, 20 * mm, "Scan to verify this certificate")
    c.drawString(28 * mm, 24 * mm, "Validity is confirmed only by the verification page, which reflects the current membership status.")
    c.showPage()
    c.save()
    return buf.getvalue()


_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "x x twenty thirty forty fifty sixty seventy eighty ninety".split()


def _words(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else "")
    for size, name in ((1_000_000, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= size:
            rest = n % size
            return f"{_words(n // size)} {name}" + (f"{' and' if rest < 100 else ''} {_words(rest)}" if rest else "")


def amount_in_words(amount) -> str:
    kwacha, ngwee = divmod(round(amount * 100), 100)
    t = f"{_words(int(kwacha))} kwacha" + (f" and {_words(int(ngwee))} ngwee" if ngwee else "") + " only"
    return t[0].upper() + t[1:]


def payment_receipt(payment) -> bytes:
    from xml.sax.saxutils import escape

    from django.utils import timezone
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, Table, TableStyle

    from apps.payments.statements import LUSAKA

    _fonts()
    buf = io.BytesIO()
    w, h = A4
    c = canvas.Canvas(buf, pagesize=A4)
    r, m = payment.receipt, payment.member
    left, right, rule = 20 * mm, w - 20 * mm, colors.HexColor("#DDD6C6")
    c.setTitle(f"ZAMCOPS receipt {r.number}")
    draw_print(c, w, h)
    _logo(c, left, h - 34 * mm, 48 * mm)
    c.setFillColor(MUTED)
    c.setFont("Barlow", 8.5)
    c.drawString(left, h - 40 * mm, "Zambian Music Copyright Protection Society")
    c.drawRightString(right, h - 40 * mm, "Lusaka, Zambia")
    c.setFillColor(ORANGE)
    c.rect(left, h - 45 * mm, right - left, 0.9 * mm, stroke=0, fill=1)
    c.setFillColor(INK)
    c.setFont("BarlowCond", 34)
    c.drawString(left, h - 64 * mm, "Receipt")
    c.setFont("PlexMono-SemiBold", 11)
    c.drawRightString(right, h - 59 * mm, r.number)
    when = timezone.localtime(payment.verified_at or r.issued_at, LUSAKA)
    c.setFillColor(MUTED)
    c.setFont("Barlow", 9.5)
    c.drawRightString(right, h - 64.5 * mm, f"{when:%d %B %Y, %H:%M}")
    # the amount, on the dark band the certificate and letter also carry
    top, band = h - 74 * mm, 34 * mm
    c.setFillColor(CARD_INK)
    c.roundRect(left, top - band, right - left, band, 2.5 * mm, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#9DB5A8"))
    c.setFont("Barlow", 10)
    c.drawString(left + 8 * mm, top - 9 * mm, "Amount received")
    c.setFillColor(colors.white)
    c.setFont("BarlowCond", 36)
    c.drawString(left + 8 * mm, top - 22 * mm, f"K{payment.amount:,.2f}" if payment.currency == "ZMW" else f"{payment.currency} {payment.amount:,.2f}")
    c.setFillColor(colors.HexColor("#CFD9D2"))
    c.setFont("Barlow", 10)
    if payment.currency == "ZMW":
        c.drawString(left + 8 * mm, top - 29 * mm, amount_in_words(payment.amount))
    status = "Paid in full" if payment.status == "SUCCEEDED" else payment.get_status_display()
    c.setFont("Barlow-Bold", 11)
    sw = c.stringWidth(status, "Barlow-Bold", 11) + 9 * mm
    c.setFillColor(ORANGE)
    c.roundRect(right - 8 * mm - sw, top - 21.5 * mm, sw, 8.5 * mm, 4.25 * mm, stroke=0, fill=1)
    c.setFillColor(CARD_INK)
    c.drawCentredString(right - 8 * mm - sw / 2, top - 18.6 * mm, status)
    # who and what
    k_, v_ = ParagraphStyle("k", fontName="Barlow", fontSize=10, leading=14, textColor=MUTED), ParagraphStyle("v", fontName="Barlow-SemiBold", fontSize=11, leading=14, textColor=INK)
    rows = [("Received from", m.legal_name), ("Membership number", m.member_number), ("Category", m.get_category_display()), ("Payment for", payment.get_purpose_display()), ("Title", payment.about),
            ("Membership years", str(payment.years) if payment.purpose.startswith("MEMBERSHIP") and payment.years > 1 else ""), ("Payment reference", payment.reference)]
    t = Table([[Paragraph(k, k_), Paragraph(escape(str(v)), v_)] for k, v in rows if v], colWidths=[52 * mm, right - left - 52 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, rule), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    _, th = t.wrap(right - left, 150 * mm)
    t.drawOn(c, left, top - band - 7 * mm - th)
    # proof
    c.setFillColor(colors.white)
    c.setStrokeColor(rule)
    c.roundRect(left, 22 * mm, 34 * mm, 34 * mm, 2 * mm, stroke=1, fill=1)
    c.drawImage(_qr(f"{settings.PUBLIC_SITE_URL.rstrip('/')}/verify/receipt/{r.number}"), left + 2 * mm, 24 * mm, 30 * mm, 30 * mm)
    c.setFillColor(INK)
    c.setFont("Barlow-Bold", 11)
    c.drawString(left + 41 * mm, 48 * mm, "Check this receipt")
    c.setFillColor(MUTED)
    c.setFont("Barlow", 9.5)
    for n, line in enumerate(["Scan the code with a phone camera. A genuine receipt opens on the", "ZAMCOPS website with the same number and amount.", "Issued after the payment was confirmed. No signature is needed."]):
        c.drawString(left + 41 * mm, (42.5 - n * 5) * mm, line)
    c.setFillColor(CARD_INK)
    c.rect(0, 0, w, 10 * mm, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#9DB5A8"))
    c.setFont("Barlow", 8)
    c.drawString(left, 4 * mm, f"{settings.PUBLIC_SITE_URL.rstrip('/').split('://')[-1]}/verify/receipt/{r.number}")
    c.showPage()
    c.save()
    return buf.getvalue()


FONTS = Path(__file__).parent / "assets" / "fonts"
_fonts_ready = False


def _fonts():
    """Open-source fonts (SIL OFL): Barlow for text, Barlow Condensed for names, IBM Plex Mono for numbers."""
    global _fonts_ready
    if _fonts_ready:
        return
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for name, file in [("Barlow", "Barlow-Regular.ttf"), ("Barlow-SemiBold", "Barlow-SemiBold.ttf"), ("Barlow-Bold", "Barlow-Bold.ttf"),
                       ("BarlowCond", "BarlowCondensed-SemiBold.ttf"), ("PlexMono", "IBMPlexMono-Regular.ttf"), ("PlexMono-SemiBold", "IBMPlexMono-SemiBold.ttf")]:
        pdfmetrics.registerFont(TTFont(name, str(FONTS / file)))
    _fonts_ready = True


CARD_INK = colors.HexColor("#0D1914")
CARD_PAPER = colors.HexColor("#FBF7EF")


def _stroke_lines(c, lines, color, width, clip=None):
    c.saveState()
    if clip:
        p = c.beginPath()
        p.rect(*clip)
        c.clipPath(p, stroke=0, fill=0)
    c.setStrokeColor(color)
    c.setLineWidth(width)
    for pts in lines:
        p = c.beginPath()
        p.moveTo(*pts[0])
        for x, y in pts[1:]:
            p.lineTo(x, y)
        c.drawPath(p, stroke=1, fill=0)
    c.restoreState()


def _microtext(c, x, y, width, text, font="Barlow-SemiBold", size=2.1, color=MUTED):
    c.setFillColor(color)
    c.setFont(font, size)
    unit = text + "  "
    n = int(width / c.stringWidth(unit, font, size)) + 1
    c.drawString(x, y, (unit * n))


def _mrz(m) -> tuple[str, str]:
    clean = lambda t: "".join(ch if ch.isalnum() else "<" for ch in t.upper().replace(" ", "<"))
    l1 = ("ZAMCOPS<<" + clean(m.legal_name)).ljust(40, "<")[:40]
    exp = f"{m.expires_on:%y%m%d}" if m.expires_on else "000000"
    l2 = (clean(m.member_number or "") + "<" + (m.ipi_number or "0") + "<<" + exp).ljust(40, "<")[:40]
    return l1, l2


def _alpha(c, stroke=None, fill=None):
    if stroke is not None:
        c.setStrokeAlpha(stroke)
    if fill is not None:
        c.setFillAlpha(fill)


def _card_front(c, m, w, h):
    """Credit-card sized (85.6 x 54 mm). Dark guilloche field, portrait with ghost image, machine-readable strip."""
    from . import guilloche as gl

    _fonts()
    GREEN, SAGE = colors.HexColor("#2F8F63"), colors.HexColor("#9DB5A8")
    c.setFillColor(colors.HexColor("#0A1612"))
    c.rect(0, 0, w, h, stroke=0, fill=1)
    c.saveState()
    _alpha(c, stroke=0.22)
    _stroke_lines(c, gl.rosette(w * 0.93, h * 0.52, 66 * mm), ORANGE, 0.14, clip=(0, 0, w, h))
    _alpha(c, stroke=0.22)
    _stroke_lines(c, gl.rosette(w * 0.05, h * 1.0, 56 * mm), GREEN, 0.13, clip=(0, 0, w, h))
    _alpha(c, stroke=0.2)
    _stroke_lines(c, [[(x, y * 15 * mm) for x, y in l] for l in gl.waves(w, 1.0, bands=24)], GREEN, 0.14, clip=(0, 0, w, 15 * mm))
    c.restoreState()
    # wordmark and title
    _logo(c, 4 * mm, h - 10.6 * mm, 25 * mm)
    c.setFillColor(SAGE)
    c.setFont("Barlow-SemiBold", 4.5)
    c.drawRightString(w - 4 * mm, h - 5.3 * mm, "ZAMBIAN MUSIC COPYRIGHT PROTECTION SOCIETY")
    c.setFillColor(ORANGE)
    c.setFont("Barlow-Bold", 4.7)
    c.drawRightString(w - 4 * mm, h - 8.9 * mm, "MEMBER IDENTITY CARD")
    c.setStrokeColor(colors.white)
    c.saveState()
    _alpha(c, stroke=0.18)
    c.setLineWidth(0.25)
    c.line(4 * mm, h - 12.4 * mm, w - 4 * mm, h - 12.4 * mm)
    c.restoreState()
    # portrait in a rounded frame
    px, py, pw, ph = 4 * mm, 9.6 * mm, 25 * mm, 31.25 * mm
    img = None
    if m.photo:
        with m.photo.open("rb") as fh:
            img = ImageReader(io.BytesIO(fh.read()))
    c.saveState()
    pth = c.beginPath()
    pth.roundRect(px, py, pw, ph, 1.8 * mm)
    c.clipPath(pth, stroke=0, fill=0)
    c.setFillColor(colors.HexColor("#1B2B24"))
    c.rect(px, py, pw, ph, stroke=0, fill=1)
    if img:
        c.drawImage(img, px, py, pw, ph, preserveAspectRatio=False)
    c.restoreState()
    c.setStrokeColor(ORANGE)
    c.setLineWidth(0.7)
    c.roundRect(px - 0.7 * mm, py - 0.7 * mm, pw + 1.4 * mm, ph + 1.4 * mm, 2.2 * mm, stroke=1, fill=0)
    if img:  # ghost portrait: a licence security feature
        c.saveState()
        _alpha(c, fill=0.3)
        c.drawImage(img, w - 13.4 * mm, 26 * mm, 8.8 * mm, 11 * mm, preserveAspectRatio=False)
        c.restoreState()
    x1, x2 = 34 * mm, 58 * mm

    def field(x, y, label, value, font="Barlow-Bold", size=7.4, color=colors.white, gap=3.2):
        c.setFillColor(SAGE)
        c.setFont("Barlow-SemiBold", 4)
        c.drawString(x, y + gap * mm, label)
        c.setFillColor(color)
        c.setFont(font, size)
        c.drawString(x, y, value)

    name = m.legal_name.upper()
    size = 14
    while c.stringWidth(name, "BarlowCond", size) > w - x1 - 17 * mm and size > 6:
        size -= 0.5
    field(x1, 33 * mm, "NAME", name, "BarlowCond", size, gap=5)
    field(x1, 25.6 * mm, "CATEGORY", m.get_category_display().upper(), "Barlow-Bold", 7.6, ORANGE)
    field(x2, 25.6 * mm, "ZAMCOPS NO.", m.member_number, "PlexMono-SemiBold", 7.2)
    field(x1, 18.4 * mm, "IPI NO.", m.ipi_number or "NOT YET ASSIGNED", "PlexMono-SemiBold" if m.ipi_number else "Barlow-SemiBold", 7.2 if m.ipi_number else 6)
    field(x2, 18.4 * mm, "VALID UNTIL", f"{m.expires_on:%d.%m.%Y}" if m.expires_on else "—", "PlexMono-SemiBold", 7.0)
    field(x1, 11.4 * mm, "MEMBER SINCE", f"{m.registered_on:%d.%m.%Y}" if m.registered_on else "—", "PlexMono-SemiBold", 7.0)
    # machine-readable strip
    c.setFillColor(colors.HexColor("#060E0B"))
    c.rect(0, 0, w, 6.6 * mm, stroke=0, fill=1)
    c.setFillColor(ORANGE)
    c.rect(0, 6.6 * mm, w, 0.45 * mm, stroke=0, fill=1)
    l1, l2 = _mrz(m)
    c.setFillColor(SAGE)
    c.setFont("PlexMono", 5.3)
    c.drawString(3.6 * mm, 3.8 * mm, l1)
    c.drawString(3.6 * mm, 1.5 * mm, l2)


def _card_back(c, m, w, h):
    from . import guilloche as gl

    _fonts()
    GREEN, SAGE = colors.HexColor("#2F8F63"), colors.HexColor("#9DB5A8")
    c.setFillColor(colors.HexColor("#0A1612"))
    c.rect(0, 0, w, h, stroke=0, fill=1)
    c.saveState()
    _alpha(c, stroke=0.25)
    _stroke_lines(c, gl.rosette(w * 0.2, h * 0.5, 84 * mm), GREEN, 0.15, clip=(0, 0, w, h))
    _alpha(c, stroke=0.25)
    _stroke_lines(c, gl.rosette(w * 0.98, h * 0.05, 50 * mm), ORANGE, 0.15, clip=(0, 0, w, h))
    c.restoreState()
    c.setFillColor(ORANGE)
    c.rect(0, h - 1.2 * mm, w, 1.2 * mm, stroke=0, fill=1)
    _logo(c, 4.5 * mm, h - 12.5 * mm, 28 * mm)
    c.setFillColor(colors.white)
    c.setFont("Barlow-Bold", 8)
    c.drawString(4.5 * mm, h - 20 * mm, "This card identifies a ZAMCOPS member.")
    c.setFillColor(colors.HexColor("#CFD9D2"))
    c.setFont("Barlow", 5.6)
    for i, t in enumerate(["It is not proof of current membership on its own.", "Scan the code or visit the address below to confirm the",
                           "member's status, which is checked live.", "If found, please return it to ZAMCOPS, Lusaka, Zambia."]):
        c.drawString(4.5 * mm, h - (25 + i * 3.3) * mm, t)
    c.setFillColor(colors.HexColor("#F0B98A"))
    c.setFont("PlexMono-SemiBold", 5.6)
    c.drawString(4.5 * mm, 12.6 * mm, _verify_url(m.member_number).replace("https://", "").replace("http://", ""))
    c.setFillColor(SAGE)
    c.setFont("Barlow-SemiBold", 4.4)
    c.drawString(4.5 * mm, 8.4 * mm, f"ZAMCOPS NO. {m.member_number}" + (f"   ·   IPI {m.ipi_number}" if m.ipi_number else ""))
    c.setFillColor(colors.white)
    c.roundRect(w - 27 * mm, 6 * mm, 22 * mm, 22 * mm, 1.6 * mm, stroke=0, fill=1)
    c.drawImage(_qr(_verify_url(m.member_number)), w - 26 * mm, 7 * mm, 20 * mm, 20 * mm)
    _microtext(c, 0, 2.4 * mm, w, "ZAMCOPS · ZAMBIAN MUSIC COPYRIGHT PROTECTION SOCIETY ·", color=colors.HexColor("#4E6B5C"))


def membership_card(member) -> bytes:
    buf = io.BytesIO()
    w, h = 85.6 * mm, 54 * mm
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.setTitle(f"ZAMCOPS ID card {member.member_number}")
    _card_front(c, member, w, h)
    c.showPage()
    _card_back(c, member, w, h)
    c.showPage()
    c.save()
    return buf.getvalue()


def membership_card_png(member, side: str = "front") -> bytes:
    """The card as a picture, rendered from the very same PDF so the screen preview matches the print exactly."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(membership_card(member))
    img = pdf[1 if side == "back" else 0].render(scale=4).to_pil().convert("RGB")
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


def clearance_number(work) -> str:
    return f"ZAMCOPS/CL/{work.reference}"


def work_clearance_letter(work) -> bytes:
    """Letter of Clearance: ZAMCOPS's confirmation that a work was reviewed and registered. Only issued for APPROVED works.

    It states what was registered and who declared which share. It is not a licence, and it does not assert an ISWC that has not been allocated."""
    from decimal import Decimal

    _fonts()
    buf = io.BytesIO()
    w, h = A4
    c = canvas.Canvas(buf, pagesize=A4)
    ref = clearance_number(work)
    c.setTitle(f"ZAMCOPS letter of clearance {ref}")
    # letterhead: the ZAMCOPS print, wordmark, orange rule
    draw_print(c, w, h)
    _logo(c, 20 * mm, h - 34 * mm, 48 * mm)
    c.setFillColor(MUTED)
    c.setFont("Barlow", 8.5)
    c.drawString(20 * mm, h - 40 * mm, "Zambian Music Copyright Protection Society")
    c.drawRightString(w - 20 * mm, h - 24 * mm, "Lusaka, Zambia")
    c.setFillColor(ORANGE)
    c.rect(20 * mm, h - 45 * mm, w - 40 * mm, 0.9 * mm, stroke=0, fill=1)
    # heading
    c.setFillColor(INK)
    c.setFont("BarlowCond", 30)
    c.drawString(20 * mm, h - 62 * mm, "Letter of Clearance")
    c.setFillColor(MUTED)
    c.setFont("Barlow-SemiBold", 9)
    c.drawString(20 * mm, h - 69 * mm, "REGISTRATION OF A MUSICAL WORK")
    c.setFillColor(INK)
    c.setFont("PlexMono-SemiBold", 9)
    c.drawRightString(w - 20 * mm, h - 62 * mm, ref)
    c.setFont("Barlow", 9)
    c.setFillColor(MUTED)
    when = work.reviewed_at or work.created_at
    c.drawRightString(w - 20 * mm, h - 68 * mm, f"Issued {when:%d %B %Y}")
    # body
    y = h - 84 * mm
    c.setFillColor(INK)
    c.setFont("Barlow", 10.5)
    who = work.submitted_by
    intro = (f"To whom it may concern. The Zambian Music Copyright Protection Society (ZAMCOPS) confirms that the musical work described below was submitted by "
             f"{who.legal_name} (ZAMCOPS member no. {who.member_number or 'on file'}), was reviewed by ZAMCOPS, and has been registered in the ZAMCOPS repertoire.")
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Paragraph, Table, TableStyle

    st = ParagraphStyle("b", fontName="Barlow", fontSize=10.5, leading=15, textColor=INK)
    p = Paragraph(intro, st)
    _, ph = p.wrap(w - 40 * mm, 100 * mm)
    p.drawOn(c, 20 * mm, y - ph)
    y -= ph + 8 * mm
    iswc = getattr(work, "iswc", None)
    rows = [("Title", work.title)]
    alts = [a.title for a in work.alt_titles.all()]
    if alts:
        rows.append(("Other titles", "; ".join(alts)))
    rows += [("ZAMCOPS work reference", work.reference), ("Type", work.get_work_type_display()), ("Language", work.language or "—")]
    if work.album_id:
        rows.append(("Released on", f"“{work.album.title}” (album)"))
    if work.on_behalf_of_id:
        rows.append(("Registered on behalf of", work.on_behalf_of.name))
    rows += [("ISWC", iswc.iswc if iswc and iswc.iswc else "Not yet allocated"), ("Registered on", f"{when:%d %B %Y}")]
    t = Table([[Paragraph(f'<font color="#6a665d" size="8">{k.upper()}</font>', st), Paragraph(f"<b>{v}</b>", st)] for k, v in rows], colWidths=[48 * mm, w - 40 * mm - 48 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#DDD6C6")), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    _, th = t.wrap(w - 40 * mm, 200 * mm)
    t.drawOn(c, 20 * mm, y - th)
    y -= th + 9 * mm
    # ownership as declared and accepted
    c.setFont("Barlow-Bold", 11)
    c.drawString(20 * mm, y, "Registered writers and declared ownership shares")
    y -= 3 * mm
    shares = {}
    for k in work.claims.all():
        if k.kind == "COPYRIGHT_OWNERSHIP" and k.is_current:
            shares[k.holder_id] = shares.get(k.holder_id, Decimal("0")) + k.percentage
    data = [["WRITER", "ROLE", "ZAMCOPS MEMBER", "SHARE"]]
    for ctb in work.contributions.select_related("party"):
        pty = ctb.party
        data.append([pty.name, ctb.get_role_display(), "Yes" if pty.is_member else "No", f"{shares.get(pty.id, Decimal('0')).normalize():f}%"])
    wt = Table(data, colWidths=[62 * mm, 48 * mm, 32 * mm, 28 * mm - 0.1 * mm])
    wt.setStyle(TableStyle([("FONT", (0, 0), (-1, 0), "Barlow-SemiBold", 7.5), ("TEXTCOLOR", (0, 0), (-1, 0), MUTED), ("FONT", (0, 1), (-1, -1), "Barlow", 10),
                            ("ALIGN", (3, 0), (3, -1), "RIGHT"), ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#DDD6C6")),
                            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    _, wh = wt.wrap(w - 40 * mm, 200 * mm)
    wt.drawOn(c, 20 * mm, y - wh)
    y -= wh + 9 * mm
    note = ParagraphStyle("n", fontName="Barlow", fontSize=9, leading=13, textColor=MUTED)
    n = Paragraph("This letter confirms registration of the work and the ownership shares declared to ZAMCOPS at the date of issue. It is not a licence to use the work, "
                  "and it does not transfer or create any right. It is issued electronically and is valid without a signature; its validity is confirmed only by the verification page reached by the code below, which shows the current status of the registration.", note)
    _, nh = n.wrap(w - 40 * mm - 40 * mm, 100 * mm)
    n.drawOn(c, 20 * mm, y - nh)
    _sign_block(c, 20 * mm, 52 * mm)
    c.drawImage(_qr(_work_verify_url(work.reference)), w - 52 * mm, 28 * mm, 32 * mm, 32 * mm)
    c.setFont("Barlow", 7.5)
    c.drawRightString(w - 20 * mm, 24 * mm, "Scan to verify this letter")
    c.setFillColor(CARD_INK)
    c.rect(0, 0, w, 10 * mm, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#9DB5A8"))
    c.setFont("Barlow", 7.5)
    c.drawString(20 * mm, 4 * mm, f"{ref}  ·  {_work_verify_url(work.reference).replace('https://', '').replace('http://', '')}")
    c.showPage()
    c.save()
    return buf.getvalue()


def _work_verify_url(reference: str) -> str:
    return f"{settings.PUBLIC_SITE_URL.rstrip('/')}/verify/work/{reference}"


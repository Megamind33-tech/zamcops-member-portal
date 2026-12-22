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

from . import engraving as en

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


def _qr_box(c, url, x, y, size):
    c.setFillColor(colors.white)
    c.setStrokeColor(en.GREEN)
    c.setLineWidth(0.6)
    c.rect(x, y, size, size, stroke=1, fill=1)
    c.drawImage(_qr(url), x + 1.2 * mm, y + 1.2 * mm, size - 2.4 * mm, size - 2.4 * mm)


def membership_certificate(member) -> bytes:
    _fonts()
    buf = io.BytesIO()
    w, h = landscape(A4)
    mid = w / 2
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.setTitle(f"ZAMCOPS membership certificate {member.member_number}")
    c.setFillColor(en.CREAM)
    c.rect(0, 0, w, h, stroke=0, fill=1)
    draw_print(c, w, h)
    # clear paper around the print, then the engraved border
    out, t = 8 * mm, 11 * mm
    c.setFillColor(en.CREAM)
    for box in ((0, 0, w, out + t), (0, h - out - t, w, out + t), (0, 0, out + t, h), (w - out - t, 0, out + t, h)):
        c.rect(*box, stroke=0, fill=1)
    en.frame(c, out, out, w - 2 * out, h - 2 * out, t)

    _logo(c, mid - 25 * mm, h - 41 * mm, 50 * mm)
    c.setFillColor(MUTED)
    c.setFont("Caslon", 11)
    c.drawCentredString(mid, h - 47 * mm, "Zambian Music Copyright Protection Society")
    c.setFillColor(en.GREEN)
    c.setFont("BarlowCond", 46)
    c.drawCentredString(mid, h - 65 * mm, "Certificate of Membership")
    c.setFillColor(INK)
    c.setFont("Caslon-Italic", 14)
    c.drawCentredString(mid, h - 76 * mm, "This certifies that")
    name, font, size = _fit_text(c, member.legal_name, "CaslonDisplay", 44, 205 * mm)
    c.setFont(font, size)
    c.drawCentredString(mid, h - 92.5 * mm, name)
    c.setStrokeColor(ORANGE)
    c.setLineWidth(0.8)
    for a, b in ((mid - 75 * mm, mid - 4 * mm), (mid + 4 * mm, mid + 75 * mm)):
        c.line(a, h - 98.5 * mm, b, h - 98.5 * mm)
    c.setFillColor(ORANGE)
    c.circle(mid, h - 98.5 * mm, 1.7 * mm, stroke=0, fill=1)
    c.setFillColor(en.CREAM)
    c.circle(mid, h - 98.5 * mm, 0.6 * mm, stroke=0, fill=1)
    c.setFillColor(INK)
    c.setFont("Caslon", 13)
    c.drawCentredString(mid, h - 107 * mm, f"is a registered {member.get_category_display()} of ZAMCOPS")
    # the number that identifies the member, and the dates
    pw, ph, py = 176 * mm, 17 * mm, h - 130 * mm
    c.setFillColor(en.GREEN)
    c.rect(mid - pw / 2, py, pw, ph, stroke=0, fill=1)
    for cx, label, value, f, z in ((mid - 58 * mm, "Member since", f"{member.registered_on:%d %B %Y}", "Caslon", 12), (mid, "ZAMCOPS member number", member.member_number, "PlexMono-SemiBold", 17),
                                   (mid + 58 * mm, "Valid until", f"{member.expires_on:%d %B %Y}", "Caslon", 12)):
        c.setFillColor(colors.HexColor("#B9D3C5"))
        c.setFont("Barlow", 8.5)
        c.drawCentredString(cx, py + 11.4 * mm, label)
        c.setFillColor(colors.white)
        c.setFont(f, z)
        c.drawCentredString(cx, py + 4.6 * mm, value)
    en.seal(c, mid - 17.5 * mm, 25.5 * mm, 35 * mm)
    _sign_block(c, 34 * mm, 45 * mm, fallback_title="Authorised officer")
    _qr_box(c, _verify_url(member.member_number), w - 64 * mm, 36 * mm, 30 * mm)
    c.setFillColor(MUTED)
    c.setFont("Barlow", 8)
    c.drawCentredString(w - 49 * mm, 31.5 * mm, "Scan to check that this")
    c.drawCentredString(w - 49 * mm, 28 * mm, "membership is valid today")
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
    _letter_band(c, h - 49 * mm, w)
    c.setFillColor(en.GREEN)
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
    c.setFillColor(en.GREEN)
    c.rect(left, top - band, right - left, band, stroke=0, fill=1)
    en.rosette(c, right - 4 * mm, top - band / 2, 62 * mm, ORANGE, clip=(left, top - band, right - left, band), alpha=0.5)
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
    _letter_foot(c, w, f"{settings.PUBLIC_SITE_URL.rstrip('/').split('://')[-1]}/verify/receipt/{r.number}")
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
                       ("BarlowCond", "BarlowCondensed-SemiBold.ttf"), ("Black", "ArchivoBlack-Regular.ttf"), ("Script", "GreatVibes-Regular.ttf"), ("Caslon", "LibreCaslonText-Regular.ttf"), ("Caslon-Italic", "LibreCaslonText-Italic.ttf"),
                       ("Caslon-Bold", "LibreCaslonText-Bold.ttf"), ("CaslonDisplay", "LibreCaslonDisplay-Regular.ttf"), ("PlexMono", "IBMPlexMono-Regular.ttf"), ("PlexMono-SemiBold", "IBMPlexMono-SemiBold.ttf")]:
        pdfmetrics.registerFont(TTFont(name, str(FONTS / file)))
    _fonts_ready = True


def _face(text: str, font: str) -> str:
    """`font`, or Barlow when a name has a letter that font lacks, so no letter is ever lost."""
    from reportlab.pdfbase import pdfmetrics

    have = pdfmetrics.getFont(font).face.charToGlyph
    return font if all(ord(ch) in have for ch in text) else "Barlow-SemiBold"


def _fit_text(c, text: str, font: str, size: float, width: float, least: float = 11) -> tuple[str, str, float]:
    """(text, font, size) that fits on one line; only a title that is still too long at the smallest size is cut."""
    font = _face(text, font)
    while size > least and c.stringWidth(text, font, size) > width:
        size -= 0.5
    if c.stringWidth(text, font, size) > width:
        while text and c.stringWidth(text + "…", font, size) > width:
            text = text[:-1]
        text = text.rstrip() + "…"
    return text, font, size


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


def _letter_band(c, y, w):
    """The engraved band under a letterhead, edge to edge."""
    en.band(c, 0, y, w, 6 * mm)
    c.setFillColor(en.GREEN)
    c.rect(0, y + 6 * mm, w, 0.5 * mm, stroke=0, fill=1)
    c.rect(0, y - 0.5 * mm, w, 0.5 * mm, stroke=0, fill=1)


def _letter_foot(c, w, left_text, right_text=""):
    c.setFillColor(en.GREEN)
    c.rect(0, 0, w, 10 * mm, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#CFE0D6"))
    c.setFont("Barlow", 8)
    c.drawString(20 * mm, 4 * mm, left_text)
    c.drawRightString(w - 20 * mm, 4 * mm, right_text)


def work_clearance_letter(work) -> bytes:
    """Letter of Clearance: ZAMCOPS's confirmation that a work was reviewed and registered. Only issued for APPROVED works.

    It states what was registered and who declared which share. It is not a licence, and it does not assert an ISWC that has not been allocated."""
    from decimal import Decimal
    from xml.sax.saxutils import escape

    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.utils import simpleSplit
    from reportlab.platypus import Paragraph, Table, TableStyle

    _fonts()
    buf = io.BytesIO()
    w, h = A4
    left, right = 20 * mm, w - 20 * mm
    full = right - left
    c = canvas.Canvas(buf, pagesize=A4)
    ref, url = clearance_number(work), _work_verify_url(work.reference)
    c.setTitle(f"ZAMCOPS letter of clearance {ref}")
    when = work.reviewed_at or work.created_at
    pages = [1]

    def paper():
        draw_print(c, w, h)
        _logo(c, left, h - 33 * mm, 52 * mm)
        c.setFillColor(MUTED)
        c.setFont("Barlow", 8.5)
        for n, line in enumerate(["Zambian Music Copyright Protection Society", "3rd Floor, Anchor House, Cairo Road", "P.O. Box 51259, Lusaka, Zambia"]):
            c.drawRightString(right, h - (22 + n * 4.4) * mm, line)
        _letter_band(c, h - 46 * mm, w)
        _letter_foot(c, w, url.split("://")[-1], ref if pages[0] == 1 else f"{ref}, page {pages[0]}")

    def para(text, y, font="Caslon", size=11, lead=16, color=INK, width=full):
        q = Paragraph(text, ParagraphStyle("p", fontName=font, fontSize=size, leading=lead, textColor=color))
        _, ph = q.wrap(width, 200 * mm)
        q.drawOn(c, left, y - ph)
        return y - ph

    def styled(text, font):
        return f'<font name="{_face(text, font)}">{escape(text)}</font>'

    paper()
    c.setFillColor(en.GREEN)
    c.setFont("BarlowCond", 40)
    c.drawString(left, h - 66 * mm, "Letter of Clearance")
    c.setFillColor(INK)
    c.setFont("PlexMono-SemiBold", 9.5)
    c.drawRightString(right, h - 61 * mm, ref)
    c.setFillColor(MUTED)
    c.setFont("Caslon", 10)
    c.drawRightString(right, h - 66.5 * mm, f"{when:%d %B %Y}")
    who = work.submitted_by
    y = para("To whom it may concern,", h - 74 * mm)
    y = para(f"ZAMCOPS has reviewed the musical work named below and registered it in its repertoire. It was submitted by {styled(who.legal_name, 'Caslon-Bold')}"
             + (f", ZAMCOPS member number {styled(who.member_number, 'Caslon-Bold')}." if who.member_number else "."), y - 2 * mm)
    # the work itself
    ph = 37 * mm
    y -= 6 * mm + ph
    c.setFillColor(en.GREEN)
    c.rect(left, y, full, ph, stroke=0, fill=1)
    en.rosette(c, right - 4 * mm, y + ph / 2, 62 * mm, ORANGE, clip=(left, y, full, ph), alpha=0.7)
    c.setStrokeColor(colors.HexColor("#F3B587"))
    c.setLineWidth(0.4)
    c.rect(left + 1.4 * mm, y + 1.4 * mm, full - 2.8 * mm, ph - 2.8 * mm)
    room = full - 44 * mm
    title, font, size = _fit_text(c, work.title, "CaslonDisplay", 30, room, 19)
    c.setFillColor(colors.white)
    if title == work.title:
        c.setFont(font, size)
        c.drawString(left + 8 * mm, y + 21.5 * mm, title)
    else:  # a long title takes two lines, smaller until it fits
        size = 16
        while len(lines := simpleSplit(work.title, font, size, room)) > 2 and size > 7:
            size -= 0.5
        c.setFont(font, size)
        for n, line in enumerate(lines[:2]):
            c.drawString(left + 8 * mm, y + (26 - n * 6.5) * mm, line)
    iswc = getattr(work, "iswc", None)
    x = left + 8 * mm
    for label, value, step in (("Work reference", work.reference, 43), ("ISWC", iswc.iswc if iswc and iswc.iswc else "Not yet allocated", 37), ("Type", work.get_work_type_display(), 28), ("Registered", f"{when:%d %b %Y}", 0)):
        c.setFillColor(colors.HexColor("#B9D3C5"))
        c.setFont("Barlow", 8)
        c.drawString(x, y + 12.2 * mm, label)
        c.setFillColor(colors.white)
        value, f, z = _fit_text(c, value, "Barlow-SemiBold", 10.5, (step or 30) * mm - 3 * mm, 7)
        c.setFont(f, z)
        c.drawString(x, y + 7.2 * mm, value)
        x += step * mm
    more = []
    if alts := [a.title for a in work.alt_titles.all()]:
        more.append(f"Also known as {escape('; '.join(alts))}.")
    if work.album_id:
        more.append(f"Released on the album {escape(work.album.title)}.")
    if work.on_behalf_of_id:
        more.append(f"Registered on behalf of {escape(work.on_behalf_of.name)}.")
    if work.language:
        more.append(f"Language: {escape(work.language)}.")
    if more:
        y = para(" ".join(more), y - 3.5 * mm, font="Barlow", size=9.5, lead=13, color=MUTED)
    # who wrote it and who owns it
    y -= 11 * mm
    c.setFillColor(en.GREEN)
    c.setFont("BarlowCond", 18)
    c.drawString(left, y, "Registered writers and declared ownership shares")
    y -= 3 * mm
    shares = {}
    for k in work.claims.all():
        if k.kind == "COPYRIGHT_OWNERSHIP" and k.is_current:
            shares[k.holder_id] = shares.get(k.holder_id, Decimal("0")) + k.percentage
    cell = ParagraphStyle("w", fontName="Caslon", fontSize=11.5, leading=14.5, textColor=INK)
    data, listed = [["Name", "Role", "ZAMCOPS member number", "Share"]], set()
    for ctb in work.contributions.select_related("party__member"):
        pty = ctb.party
        share = "" if pty.id in listed else f"{shares.get(pty.id, Decimal('0')).normalize():f}%"  # one person in two roles still has one share
        listed.add(pty.id)
        number = (pty.member.member_number or "Number not yet issued") if pty.is_member else "Not a member"
        data.append([Paragraph(styled(pty.name, "Caslon-Bold"), cell), Paragraph(escape(ctb.get_role_display()), ParagraphStyle("r", parent=cell, fontName="Barlow", fontSize=10)), number, share])
    base = [("FONT", (0, 0), (-1, 0), "Barlow-SemiBold", 8.5), ("TEXTCOLOR", (0, 0), (-1, 0), MUTED), ("FONT", (2, 1), (2, -1), "PlexMono-SemiBold", 9.5), ("FONT", (3, 1), (3, -1), "Barlow-Bold", 13), ("ALIGN", (3, 0), (3, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, 0), 1, en.GREEN), ("LINEBELOW", (0, 1), (-1, -1), 0.3, colors.HexColor("#C9C2B2")), ("LEFTPADDING", (0, 0), (0, -1), 0), ("RIGHTPADDING", (3, 0), (3, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]
    table = Table(data, colWidths=[62 * mm, 38 * mm, 48 * mm, full - 148 * mm], repeatRows=1, style=TableStyle(base))
    close = 91 * mm  # the note, signature, seal and code need this much at the foot of the last page
    while True:
        _, th = table.wrap(full, 1000 * mm)
        if y - th >= close:
            break
        room = y - 16 * mm
        if th <= room:  # every row fits but the foot does not: take the last rows over with it, so it never stands alone
            room = max(th - 30 * mm, 24 * mm)
        part = table.split(full, room)
        if len(part) > 1:
            _, th = part[0].wrap(full, 1000 * mm)
            part[0].drawOn(c, left, y - th)
            table = part[1]
        c.showPage()
        pages[0] += 1
        paper()
        title, font, size = _fit_text(c, work.title, "Caslon-Bold", 13, full, 9)
        c.setFillColor(en.GREEN)
        c.setFont(font, size)
        c.drawString(left, h - 57 * mm, title)
        y = h - 62 * mm
    table.drawOn(c, left, y - th)
    y -= th
    para("This letter confirms the registration and the shares declared to ZAMCOPS on the date above. It is not a licence to use the work, and it does not transfer or create any right. "
         "It is valid without a signature. Scan the code to see the current status of the registration.", y - 5 * mm, font="Barlow", size=9, lead=13, color=MUTED)
    _sign_block(c, left, 34 * mm)
    en.seal(c, w / 2 - 3 * mm, 15 * mm, 37 * mm)
    _qr_box(c, url, right - 30 * mm, 26 * mm, 30 * mm)
    c.setFillColor(MUTED)
    c.setFont("Barlow", 8)
    c.drawCentredString(right - 15 * mm, 21.5 * mm, "Scan to check this letter")
    c.showPage()
    c.save()
    return buf.getvalue()


def _work_verify_url(reference: str) -> str:
    return f"{settings.PUBLIC_SITE_URL.rstrip('/')}/verify/work/{reference}"


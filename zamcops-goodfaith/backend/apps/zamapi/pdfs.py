"""Shared PDF pieces (logo, print, fonts, codes) and the membership card. The letters, certificate and receipt are in papers.py."""
import io
from pathlib import Path

import qrcode
from django.conf import settings
from reportlab.lib import colors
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


def _verify_url(number: str) -> str:
    return f"{settings.PUBLIC_SITE_URL.rstrip('/')}/verify/{number}"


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
                       ("BarlowCond", "BarlowCondensed-SemiBold.ttf"), ("Black", "ArchivoBlack-Regular.ttf"), ("Script", "GreatVibes-Regular.ttf"),
                       ("PlexMono", "IBMPlexMono-Regular.ttf"), ("PlexMono-SemiBold", "IBMPlexMono-SemiBold.ttf")]:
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

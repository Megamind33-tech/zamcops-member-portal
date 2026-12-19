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


LOGO = Path(__file__).parent / "assets" / "zamcops-logo.png"


def _logo(c, x, y, width):
    """The official ZAMCOPS logo (the file ZAMCOPS supplied). Falls back to nothing if the file is missing."""
    if LOGO.exists():
        img = ImageReader(str(LOGO))
        iw, ih = img.getSize()
        c.drawImage(img, x, y, width, width * ih / iw, mask="auto")
        return True
    return False


def _verify_url(number: str) -> str:
    return f"{settings.PUBLIC_SITE_URL.rstrip('/')}/verify/{number}"


def membership_certificate(member) -> bytes:
    buf = io.BytesIO()
    w, h = landscape(A4)
    c = canvas.Canvas(buf, pagesize=(w, h))
    c.setTitle(f"ZAMCOPS membership certificate {member.member_number}")
    c.setStrokeColor(ORANGE)
    c.setLineWidth(3)
    c.rect(12 * mm, 12 * mm, w - 24 * mm, h - 24 * mm)
    c.setLineWidth(0.6)
    c.rect(16 * mm, 16 * mm, w - 32 * mm, h - 32 * mm)
    if not _logo(c, w / 2 - 30 * mm, h - 60 * mm, 60 * mm):
        c.setFillColor(ORANGE)
        c.setFont("Helvetica-Bold", 30)
        c.drawCentredString(w / 2, h - 42 * mm, "ZAMCOPS")
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 11)
    c.drawCentredString(w / 2, h - 64 * mm, "Zambia Copyright Protection Society")
    c.setFillColor(INK)
    c.setFont("Times-Roman", 26)
    c.drawCentredString(w / 2, h - 75 * mm, "Certificate of Membership")
    c.setFont("Helvetica", 12)
    c.drawCentredString(w / 2, h - 90 * mm, "This certifies that")
    c.setFont("Times-Bold", 28)
    c.drawCentredString(w / 2, h - 106 * mm, member.legal_name)
    c.setFont("Helvetica", 12)
    c.drawCentredString(w / 2, h - 120 * mm, f"is a registered {member.get_category_display()} of ZAMCOPS")
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(w / 2, h - 134 * mm, f"Membership number {member.member_number}")
    c.setFont("Helvetica", 11)
    c.setFillColor(MUTED)
    c.drawCentredString(w / 2, h - 146 * mm, f"Member since {member.registered_on:%d %B %Y} · Valid until {member.expires_on:%d %B %Y}")
    c.drawImage(_qr(_verify_url(member.member_number)), w - 62 * mm, 24 * mm, 34 * mm, 34 * mm)
    c.setFont("Helvetica", 8)
    c.drawRightString(w - 28 * mm, 20 * mm, "Scan to verify this certificate")
    c.drawString(28 * mm, 24 * mm, "Validity is confirmed only by the verification page, which reflects the current membership status.")
    c.showPage()
    c.save()
    return buf.getvalue()


def payment_receipt(payment) -> bytes:
    buf = io.BytesIO()
    w, h = A4
    c = canvas.Canvas(buf, pagesize=A4)
    r = payment.receipt
    m = payment.member
    c.setTitle(f"ZAMCOPS receipt {r.number}")
    if not _logo(c, 20 * mm, h - 46 * mm, 50 * mm):
        c.setFillColor(ORANGE)
        c.setFont("Helvetica-Bold", 24)
        c.drawString(25 * mm, h - 30 * mm, "ZAMCOPS")
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 10)
    c.drawString(25 * mm, h - 50 * mm, "Zambia Copyright Protection Society")
    c.setFillColor(INK)
    c.setFont("Helvetica-Bold", 16)
    c.drawRightString(w - 25 * mm, h - 30 * mm, "RECEIPT")
    c.setFont("Helvetica", 11)
    c.drawRightString(w - 25 * mm, h - 37 * mm, r.number)
    rows = [
        ("Received from", m.legal_name + (f" ({m.member_number})" if m.member_number else "")),
        ("Category", m.get_category_display()),
        ("Payment for", payment.get_purpose_display() + (f" — {payment.catalogue.name}" if payment.catalogue_id else "")),
        ("Payment reference", payment.reference),
        ("Date", f"{payment.verified_at:%d %B %Y %H:%M}" if payment.verified_at else "—"),
        ("Provider", payment.provider),
    ]
    y = h - 65 * mm
    for k, v in rows:
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 10)
        c.drawString(25 * mm, y, k)
        c.setFillColor(INK)
        c.setFont("Helvetica", 11)
        c.drawString(75 * mm, y, str(v))
        y -= 9 * mm
    c.setStrokeColor(colors.HexColor("#cccccc"))
    c.line(25 * mm, y + 3 * mm, w - 25 * mm, y + 3 * mm)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(25 * mm, y - 8 * mm, "Amount received")
    c.drawRightString(w - 25 * mm, y - 8 * mm, f"{payment.currency} {payment.amount:,.2f}")
    c.setFont("Helvetica", 9)
    c.setFillColor(MUTED)
    c.drawString(25 * mm, 30 * mm, "This receipt is issued only after the payment was confirmed with the payment provider.")
    c.drawImage(_qr(f"{settings.PUBLIC_SITE_URL.rstrip('/')}/verify/receipt/{r.number}"), w - 55 * mm, 22 * mm, 28 * mm, 28 * mm)
    c.showPage()
    c.save()
    return buf.getvalue()

"""The society's own forms, filled in.

ZAMCOPS supplies its forms as PDFs (individual / publisher application forms and the Deed of Assignment). Nothing here redraws a form: a field is a
coordinate on a page plus a value, and the only marks made are the ones a clerk makes with a pen — writing on a dotted line, ticking a box, signing above
a rule. This is a port of the engine in the live portal (lib/formOverlay.ts and lib/officialForms/*), using the same templates and the same slot map
(assets/forms/slots.json, read out of the templates themselves). Coordinates are PDF points, origin bottom-left.
"""
import base64
import io
import json
import re
from datetime import date, datetime
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from reportlab.lib.colors import Color
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader

from .pdfs import with_print

ASSETS = Path(__file__).parent / "assets" / "forms"
INK = Color(0.05, 0.05, 0.12)
_slots = None


def slots_sheet(template: str) -> dict:
    global _slots
    if _slots is None:
        _slots = json.loads((ASSETS / "slots.json").read_text())
    return _slots.get(template, {"anchors": {}, "pages": []})


def blank_form(template: str) -> bytes:
    return with_print((ASSETS / f"{template}.pdf").read_bytes())


# ------------------------------------------------------------------ the stamping engine
def _fit(text, font, size, max_width, minimum=7.5):
    if not max_width or max_width <= 0:
        return size
    s = size
    while s > minimum and stringWidth(text, font, s) > max_width:
        s -= 0.25
    return max(s, minimum)


def _wrap(text, size, widths):
    words = []
    for i, para in enumerate(re.split(r"\r?\n", text)):
        if i:
            words.append("\n")
        words += [w for w in para.strip().split() if w]
    out, i = [], 0
    for width in widths:
        if i >= len(words):
            break
        if words[i] == "\n":
            i += 1
            if i >= len(words):
                break
        line = ""
        while i < len(words) and words[i] != "\n":
            nxt = f"{line} {words[i]}" if line else words[i]
            if line and stringWidth(nxt, "Helvetica", size) > width:
                break
            line = nxt
            i += 1
        out.append(line)
    return out if i >= len(words) else None


def _image(data: str):
    m = re.match(r"^data:image/(png|jpe?g);base64,(.*)$", (data or "").strip(), re.I | re.S)
    raw = m.group(2) if m else (data or "").strip()
    try:
        buf = base64.b64decode(raw)
    except Exception:
        return None
    if not (buf[:2] == b"\x89P" or buf[:2] == b"\xff\xd8"):
        return None
    try:
        return ImageReader(io.BytesIO(buf))
    except Exception:
        return None


def stamp_form(template: str, stamps: list[dict]) -> bytes:
    reader = PdfReader(str(ASSETS / f"{template}.pdf"))
    by_page: dict[int, list[dict]] = {}
    paragraphs = []
    for st in stamps:
        if st.get("kind") == "paragraph":
            paragraphs.append(st)
        else:
            by_page.setdefault(st["page"], []).append(st)
    # a paragraph is wrapped across several rules, each on its own page
    for st in paragraphs:
        text = st["text"].strip()
        if not text or not st["lines"]:
            continue
        widths = [max(10, ln["width"]) for ln in st["lines"]]
        size, floor = st.get("size", 11), st.get("minSize", 8)
        wrapped = _wrap(text, size, widths)
        while wrapped is None and size > floor:
            size = max(floor, size - 0.5)
            wrapped = _wrap(text, size, widths)
        if wrapped is None:
            wrapped = (_wrap(text, size, [w * 4 for w in widths]) or [])[: len(widths)]
            if wrapped:
                while wrapped[-1] and stringWidth(wrapped[-1] + " …", "Helvetica", size) > widths[len(wrapped) - 1]:
                    wrapped[-1] = re.sub(r"\s*\S+$", "", wrapped[-1])
                wrapped[-1] += " …"
        for n, line in enumerate(wrapped):
            box = st["lines"][n]
            if line:
                by_page.setdefault(box["page"], []).append({"kind": "text", "page": box["page"], "x": box["x"], "y": box["y"], "text": line, "size": size})
    writer = PdfWriter(clone_from=reader)
    for n, page in enumerate(writer.pages, start=1):
        items = by_page.get(n)
        if items:
            w, h = float(page.mediabox.width), float(page.mediabox.height)
            buf = io.BytesIO()
            c = canvas.Canvas(buf, pagesize=(w, h))
            for st in items:
                kind = st.get("kind", "text")
                if kind == "cover":
                    c.setFillColorRGB(1, 1, 1)
                    c.rect(st["x"], st["y"], st["width"], st["height"], stroke=0, fill=1)
                elif kind == "tick":
                    hh = st.get("size", 9)
                    c.setStrokeColor(INK)
                    c.setLineWidth(max(1, hh / 8))
                    c.line(st["x"], st["y"] + hh * 0.42, st["x"] + hh * 0.34, st["y"])
                    c.line(st["x"] + hh * 0.34, st["y"], st["x"] + hh * 0.92, st["y"] + hh)
                elif kind == "image":
                    img = _image(st["data"])
                    if img:
                        iw, ih = img.getSize()
                        sc = min(st["maxWidth"] / iw, st["maxHeight"] / ih, 1)
                        c.drawImage(img, st["x"], st["y"], iw * sc, ih * sc, mask="auto")
                else:
                    text = str(st.get("text") or "")
                    if not text.strip():
                        continue
                    font = "Helvetica-Bold" if st.get("bold") else "Helvetica"
                    size = _fit(text, font, st.get("size", 10), st.get("maxWidth"), st.get("minSize", 7.5))
                    width = stringWidth(text, font, size)
                    c.setFillColor(INK)
                    c.setFont(font, size)
                    c.drawString(st["x"] - (width / 2 if st.get("align") == "center" else 0), st["y"], text)
            c.save()
            buf.seek(0)
            page.merge_page(PdfReader(buf).pages[0])
    out = io.BytesIO()
    writer.write(out)
    return with_print(out.getvalue())


# ------------------------------------------------------------------ slot-based writer (port of the Sheet class)
INSET, RISE, GAP, VALUE_SIZE, MIN_SIZE, TIGHT_RULE, TIGHT_MIN = 2, 2, 8, 11, 8, 120, 6


class Sheet:
    def __init__(self, template: str, payload: dict, signature: str = "", signed_on: str = ""):
        self.template, self.payload, self.signature, self.signed_on = template, payload, signature, signed_on
        self.anchors = slots_sheet(template)["anchors"]
        self.stamps: list[dict] = []
        self.missing: list[str] = []

    def at(self, id_):
        s = self.anchors.get(id_)
        if not s:
            self.missing.append(f"{self.template}:{id_}")
        return s

    def value(self, key):
        v = self.payload.get(key)
        return "" if v is None else str(v).strip()

    def text(self, id_, value, size=None, width=None):
        if not value:
            return
        s = self.at(id_)
        if not s:
            return
        room = (width or (s["x1"] - s["x"])) - INSET * 2
        self.stamps.append({"page": s["p"], "x": s["x"] + INSET, "y": s["y"] + RISE, "text": value, "size": size or VALUE_SIZE, "maxWidth": room,
                            "minSize": TIGHT_MIN if room < TIGHT_RULE else MIN_SIZE})

    def field(self, id_, key, **kw):
        self.text(id_, self.value(key), **kw)

    def date_field(self, id_, key):
        raw = self.value(key)
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", raw)
        self.text(id_, f"{m.group(3)}/{m.group(2)}/{m.group(1)}" if m else raw)

    def para(self, ids, value):
        if not value:
            return
        lines = [{"page": s["p"], "x": s["x"] + INSET, "y": s["y"] + RISE, "width": s["x1"] - s["x"] - INSET * 2} for s in (self.at(i) for i in ids) if s]
        if lines:
            self.stamps.append({"kind": "paragraph", "lines": lines, "text": value, "size": VALUE_SIZE, "minSize": MIN_SIZE})

    def para_field(self, ids, key):
        self.para(ids, self.value(key))

    def tick(self, box_id, on):
        if not on:
            return
        b = self.at(box_id)
        if not b:
            return
        w, h = max(1, b["x1"] - b["x"]), max(1, b.get("y1", b["y"]) - b["y"])
        size = min(h * 0.72, w * 0.66)
        self.stamps.append({"kind": "tick", "page": b["p"], "x": b["x"] + (w - size * 0.92) / 2, "y": b["y"] + (h - size) / 2, "size": size})

    def signature_at(self, sig_id, date_id):
        s = self.at(sig_id)
        if s and self.signature:
            self.stamps.append({"kind": "image", "page": s["p"], "x": s["x"] + INSET, "y": s["y"], "data": self.signature,
                                "maxWidth": max(96, s["x1"] - s["x"] - INSET * 2), "maxHeight": 60})
        self.text(date_id, self.signed_on)


def _individual(s: Sheet):
    s.field("p1.485.145", "surname")
    s.field("p1.443.153", "firstName")
    s.field("p1.422.163", "pseudonyms")
    s.date_field("p1.360.163", "dateOfBirth")
    s.field("p1.319.156", "nationality")
    s.field("p1.298.161", "passportNo")
    s.field("p1.298.368", "nrcNumber")
    s.para_field(["p1.216.207", "p1.195.99"], "resAddress")
    s.para_field(["p1.174.139"], "postalAddress")
    s.field("p1.154.119", "cell")
    s.field("p1.154.350", "email")
    caps = s.payload.get("capacities", [])
    s.tick("box.p2.444.153", "author" in caps or "composer" in caps)
    s.para_field(["p2.216.99", "p2.195.99", "p2.174.99"], "otherInfo")
    s.signature_at("p3.317.151", "p3.317.432")


def _publisher(s: Sheet):
    s.para_field(["p1.470.140", "p1.442.63"], "corporateName")
    s.field("p1.304.135", "country")
    s.field("p1.222.220", "commercialRegistrationNumber")
    s.para_field(["p1.111.171", "p1.84.135", "p1.56.135", "p2.717.135"], "headquartersAddress")
    s.field("p1.111.377", "cell")
    s.field("p1.56.386", "hqEmail")
    s.para_field(["p2.690.150", "p2.662.135", "p2.634.135", "p2.607.135"], "correspondenceAddress")
    s.text("p2.538.63", s.value("corporateName"))
    s.para(["p2.358.110", "p2.331.98"], s.value("managers"))
    s.para_field(["p2.303.98", "p2.276.98"], "biography")
    s.signature_at("p3.200.147", "p3.200.428")


def application_form(member, signature: str = "") -> bytes:
    """The society's own Individual / Publisher application form, filled in from the member's record. Office boxes (internal number, IPI name and base
    numbers, file, subscription) are left empty: the office writes those. Composers and authors use the Individual form."""
    is_pub = member.category == "PUBLISHER"
    name = (member.legal_name or "").strip()
    parts = name.split()
    nrc = member.national_id_number if member.national_id_type == "NRC" else ""
    passport = member.national_id_number if member.national_id_type == "PASSPORT" else ""
    signed = member.privacy_consent_at.strftime("%d/%m/%Y") if member.privacy_consent_at else ""
    if is_pub:
        reps = "; ".join(f"{r.full_name} ({r.position})" for r in member.representatives.all())
        payload = {"corporateName": name, "country": member.nationality or "Zambia", "commercialRegistrationNumber": member.registration_number,
                   "headquartersAddress": member.physical_address, "cell": member.phone, "hqEmail": member.email, "correspondenceAddress": member.postal_address,
                   "managers": reps, "biography": member.biography}
        sheet = Sheet("publisher", payload, signature, signed)
        _publisher(sheet)
    else:
        payload = {"surname": parts[-1] if len(parts) > 1 else name, "firstName": " ".join(parts[:-1]), "pseudonyms": member.stage_name,
                   "dateOfBirth": member.date_of_birth.isoformat() if member.date_of_birth else "", "nationality": member.nationality,
                   "nrcNumber": nrc, "passportNo": passport, "resAddress": member.physical_address, "postalAddress": member.postal_address,
                   "cell": member.phone, "email": member.email, "capacities": ["composer" if member.category == "COMPOSER" else "author"],
                   "otherInfo": member.biography}
        sheet = Sheet("individual", payload, signature, signed)
        _individual(sheet)
    return stamp_form(sheet.template, sheet.stamps)


# ------------------------------------------------------------------ the Deed of Assignment (port of lib/officialForms/deedOfAssignment.ts)
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def _ordinal(d):
    if 11 <= d % 100 <= 13:
        return f"{d}th"
    return f"{d}{['th', 'st', 'nd', 'rd'][d % 10] if d % 10 < 4 else 'th'}"


def deed_of_assignment(member, made_on: date | datetime, assignor_signature: str = "", society_signature: str = "", society_name: str = "") -> bytes:
    """The Deed of Assignment: the member's mandate to ZAMCOPS. The clauses are printed; only the date, the assignor's name and address and the two
    marks at the foot of page 3 are written — what a member and the Society's officer add with a pen."""
    name = f"{member.legal_name} ({member.member_number})" if member.member_number else member.legal_name
    signed_on = made_on.strftime("%d/%m/%Y")
    st = [{"page": 1, "x": 285, "y": 548, "text": name, "size": 11, "bold": True, "align": "center", "maxWidth": 350}]
    addr = (member.physical_address or "").replace("\n", ", ").strip()
    if addr:
        st.append({"page": 1, "x": 285, "y": 531.5, "text": addr, "size": 8.5, "align": "center", "maxWidth": 350})
    st += [{"page": 1, "x": 320, "y": 599, "text": _ordinal(made_on.day), "size": 10, "maxWidth": 40},
           {"page": 1, "x": 420, "y": 599, "text": MONTHS[made_on.month - 1], "size": 10, "maxWidth": 62},
           {"page": 1, "x": 497, "y": 599, "text": str(made_on.year)[-2:], "size": 10, "maxWidth": 18}]
    if assignor_signature:
        st.append({"kind": "image", "page": 3, "x": 222, "y": 303, "data": assignor_signature, "maxWidth": 300, "maxHeight": 100})
    st.append({"page": 3, "x": 212, "y": 288, "text": member.legal_name, "size": 8, "maxWidth": 290})
    st.append({"page": 3, "x": 212, "y": 276, "text": f"Date: {signed_on}", "size": 7.5, "maxWidth": 150})
    if society_signature:
        st.append({"kind": "image", "page": 3, "x": 222, "y": 192, "data": society_signature, "maxWidth": 300, "maxHeight": 100})
        if society_name:
            st.append({"page": 3, "x": 212, "y": 177, "text": society_name, "size": 8, "maxWidth": 80})
        st.append({"page": 3, "x": 212, "y": 165, "text": f"Date: {signed_on}", "size": 7.5, "maxWidth": 150})
    return stamp_form("deed", st)

"""Engraved ornament for official papers: borders, bands and the ZAMCOPS seal. All line work, so it prints sharp at any size."""
import json
from functools import lru_cache
from math import cos, pi, sin
from pathlib import Path

from reportlab.lib import colors

from . import guilloche as gl

GREEN = colors.HexColor("#0B3B2A")
LEAF = colors.HexColor("#2F8F63")
ORANGE = colors.HexColor("#E8590C")
CREAM = colors.HexColor("#FFFBF4")
RED = colors.HexColor("#B3261E")


def _path(c, pts, close=False):
    p = c.beginPath()
    p.moveTo(*pts[0])
    for xy in pts[1:]:
        p.lineTo(*xy)
    if close:
        p.close()
    return p


def band(c, x, y, length, height, vertical=False, line=0.22, one=LEAF, two=ORANGE):
    """Two fans of fine lines crossing like a braid, the way a share certificate is edged. Fits whole turns, so both ends meet."""
    turns = max(round(length / (height * 3.2)), 1)
    steps, n = turns * 36, 11
    c.saveState()
    c.setLineWidth(line)
    for color, shift in ((one, 0.0), (two, pi / 2)):
        c.setStrokeColor(color)
        for i in range(n):
            amp = cos(pi * i / (n - 1)) * height * 0.46
            pts = []
            for s in range(steps + 1):
                along, across = length * s / steps, height / 2 + amp * sin(2 * pi * turns * s / steps + shift)
                pts.append((x + across, y + along) if vertical else (x + along, y + across))
            c.drawPath(_path(c, pts), stroke=1, fill=0)
    c.restoreState()


def rosette(c, cx, cy, size, color, width=0.16, clip=None, alpha=1.0, lines=24):
    c.saveState()
    if clip:
        p = c.beginPath()
        p.rect(*clip)
        c.clipPath(p, stroke=0, fill=0)
    c.setStrokeColor(color)
    c.setStrokeAlpha(alpha)
    c.setLineWidth(width)
    for pts in gl.rosette(cx, cy, size, lines=lines):
        c.drawPath(_path(c, pts), stroke=1, fill=0)
    c.restoreState()


def frame(c, x, y, w, h, t):
    """An engraved border `t` wide, with a dark block and a rosette at each corner."""
    band(c, x + t, y, w - 2 * t, t)
    band(c, x + t, y + h - t, w - 2 * t, t)
    band(c, x, y + t, h - 2 * t, t, vertical=True)
    band(c, x + w - t, y + t, h - 2 * t, t, vertical=True)
    c.setStrokeColor(GREEN)
    c.setLineWidth(1.4)
    c.rect(x, y, w, h)
    c.rect(x + t, y + t, w - 2 * t, h - 2 * t)
    c.setLineWidth(0.4)
    c.rect(x + t + 3.4, y + t + 3.4, w - 2 * t - 6.8, h - 2 * t - 6.8)
    for cx in (x, x + w - t):
        for cy in (y, y + h - t):
            c.setFillColor(GREEN)
            c.rect(cx, cy, t, t, stroke=0, fill=1)
            rosette(c, cx + t / 2, cy + t / 2, t * 0.88, colors.HexColor("#F3B587"), 0.2, lines=9)


@lru_cache(maxsize=1)
def _ribbons():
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


def seal(c, x, y, width):
    """The ZAMCOPS mark as a seal: the disc is a record with the society's name in its groove, the ribbons are the logo's own. (x, y) is the bottom left."""
    for name, color in (("thin", LEAF), ("middle", RED), ("thick", GREEN)):
        c.setFillColor(color)
        c.drawPath(_path(c, [(x + px * width, y + py * width) for px, py in _ribbons()[name]], close=True), stroke=0, fill=1)
    cx, cy, r = x + 0.5095 * width, y + 0.9265 * width, 0.42 * width
    teeth = 120
    c.setFillColor(ORANGE)
    c.drawPath(_path(c, [(cx + (r if i % 2 else r * 0.955) * cos(pi * i / teeth), cy + (r if i % 2 else r * 0.955) * sin(pi * i / teeth)) for i in range(teeth * 2)], close=True), stroke=0, fill=1)
    c.setFillColor(GREEN)
    c.circle(cx, cy, r * 0.9, stroke=0, fill=1)
    c.setFillColor(CREAM)
    _around(c, "ZAMBIAN MUSIC COPYRIGHT", cx, cy, r * 0.73, "Barlow-Bold", r * 0.122, pi / 2)
    _around(c, "PROTECTION SOCIETY", cx, cy, r * 0.82, "Barlow-Bold", r * 0.122, -pi / 2, inside=True)
    c.setStrokeColor(colors.HexColor("#7FB79C"))
    c.setLineWidth(0.2)
    for k in range(8):
        c.circle(cx, cy, r * (0.44 + k * 0.03), stroke=1, fill=0)
    c.setFillColor(ORANGE)
    c.circle(cx, cy, r * 0.4, stroke=0, fill=1)
    c.setFillColor(CREAM)
    c.circle(cx, cy, r * 0.15, stroke=0, fill=1)

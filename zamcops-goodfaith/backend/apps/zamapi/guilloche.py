"""Guilloche security patterns for the ID card: families of epitrochoid curves, the same geometry banknote and licence designers use.

Pure maths, no dependencies. `rosette()` returns polylines in the unit square, so the PDF and the web card draw exactly the same pattern.
"""
from math import cos, pi, sin


def curve(R: float, r: float, d: float, phase: float = 0.0, steps: int = 600, turns: int | None = None):
    k = (R - r) / r
    if turns is None:
        a, b = int(round(R)), int(round(r))
        from math import gcd
        turns = b // gcd(a, b)
    pts = []
    for i in range(steps * turns + 1):
        t = 2 * pi * turns * i / (steps * turns)
        pts.append(((R - r) * cos(t + phase) + d * cos(k * t + phase), (R - r) * sin(t + phase) - d * sin(k * t + phase)))
    return pts


def rosette(cx: float, cy: float, size: float, lines: int = 40, R: float = 60, r: float = 10, d0: float = 16, spread: float = 8):
    """A dense rosette centred on (cx, cy): `lines` phase-shifted curves of slowly varying depth."""
    out = []
    scale = size / (2 * (R - r + d0 + spread))
    for i in range(lines):
        d = d0 + spread * (i / lines)
        pts = curve(R, r, d, phase=2 * pi * i / lines / 6)
        out.append([(cx + x * scale, cy + y * scale) for x, y in pts])
    return out


def waves(width: float, height: float, bands: int = 26, amp: float = 0.07, freq: float = 7.0, steps: int = 240):
    """Interlaced sine bands (the 'wave' guilloche seen across the bottom of licences)."""
    out = []
    for b in range(bands):
        off = b / bands
        ph = b * 0.19
        out.append([(width * i / steps, height * (0.5 + amp * sin(freq * 2 * pi * i / steps + ph) * (1 + off) + (off - 0.5) * 0.18)) for i in range(steps + 1)])
    return out

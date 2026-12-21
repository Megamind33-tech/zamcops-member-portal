"""ISWC / IPI handling. The check-digit maths is Django Music Publisher's
(`music_publisher.validators`, MIT) — see the notes on the functions below."""
import re

from django.core.exceptions import ValidationError


def check_iswc_digit(iswc, weight):
    """ISWC / IPI Base checksum. Algorithm from Django Music Publisher (MIT licence,
    Copyright Matija Kolaric), `music_publisher/validators.py`. Re-implemented here because
    DMP pins Django 5.2 and this project runs Django 6."""
    digits = re.sub(r"\D", r"", iswc)
    total = weight
    for i, d in enumerate(digits[:9]):
        total += (i + 1) * int(d)
    if (10 - total % 10) % 10 != int(digits[9]):
        raise ValidationError("Not valid: {}.".format(iswc))


def check_ipi_digit(all_digits):
    """IPI Name checksum (same source and licence as above)."""
    total = 0
    for i, digit in enumerate(all_digits[:-2]):
        total += int(digit) * (10 - i)
    total %= 101
    if total != 0:
        total = (101 - total) % 100
    if "{:02d}".format(total) != all_digits[-2:]:
        raise ValidationError("Not a valid IPI name number {}.".format(all_digits))

_ISWC_RE = re.compile(r"^T[-.\s]?(\d{3})[-.\s]?(\d{3})[-.\s]?(\d{3})[-.\s]?(\d)$", re.I)


def clean_iswc(value: str) -> str:
    """Return the canonical `T-123.456.789-C` form, or raise ValidationError.

    This only VALIDATES an ISWC someone already has. ZAMCOPS never invents one:
    official numbers are allocated through the ISWC agency and recorded by an officer.
    """
    raw = (value or "").strip()
    m = _ISWC_RE.match(raw)
    if not m:
        raise ValidationError("An ISWC looks like T-123.456.789-0.")
    digits = "".join(m.groups())
    check_iswc_digit(digits, 1)
    return f"T-{digits[0:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9]}"


def clean_ipi(value: str) -> str:
    """Return the 11-digit IPI name number, or raise ValidationError."""
    digits = re.sub(r"\D", "", value or "")
    if not digits:
        return ""
    if not 9 <= len(digits) <= 11:
        raise ValidationError("An IPI name number has up to 11 digits.")
    digits = digits.zfill(11)
    check_ipi_digit(digits)
    return digits


_ISRC_RE = re.compile(r"^([A-Z]{2})([A-Z0-9]{3})(\d{2})(\d{5})$")


def clean_isrc(value: str) -> str:
    """Return the 12-character ISRC (e.g. ZMA012500001), or raise ValidationError.
    Accepts the printed form ZM-A01-25-00001 or the prefix 'ISRC'."""
    raw = re.sub(r"[\s\-.]", "", (value or "").upper())
    if raw.startswith("ISRC"):
        raw = raw[4:]
    if not _ISRC_RE.match(raw):
        raise ValidationError("An ISRC looks like ZM-A01-25-00001: country, registrant, year, 5-digit number.")
    return raw


def format_isrc(value: str) -> str:
    v = value or ""
    return f"{v[0:2]}-{v[2:5]}-{v[5:7]}-{v[7:12]}" if len(v) == 12 else v

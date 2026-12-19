"""ISWC / IPI handling. The check-digit maths is Django Music Publisher's
(`music_publisher.validators`, MIT) — reused, not rewritten."""
import re

from django.core.exceptions import ValidationError
from music_publisher.validators import check_ipi_digit, check_iswc_digit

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

import hashlib
import re
import unicodedata


def normalize_phone(raw: str) -> str:
    """Zambian numbers to +260XXXXXXXXX; anything else kept as +digits."""
    digits = re.sub(r"\D", "", raw or "")
    if not digits:
        return ""
    if digits.startswith("260"):
        pass
    elif digits.startswith("0") and len(digits) == 10:
        digits = "260" + digits[1:]
    elif len(digits) == 9:
        digits = "260" + digits
    return "+" + digits


def normalize_name(raw: str) -> str:
    """Order- and accent-insensitive key, so "Mulenga Chanda" matches "chanda  mulenga"."""
    ascii_ = unicodedata.normalize("NFKD", raw or "").encode("ascii", "ignore").decode().lower()
    return " ".join(sorted(re.sub(r"[^a-z0-9 ]+", "", ascii_).split()))


def identity_hash(id_type: str, id_number: str) -> str:
    """Stable fingerprint of a national ID for duplicate checks, so the check
    needs no plaintext comparison and survives spacing/case differences."""
    n = re.sub(r"[^A-Za-z0-9]", "", id_number or "").upper()
    return hashlib.sha256(f"{(id_type or '').upper()}:{n}".encode()).hexdigest() if n else ""

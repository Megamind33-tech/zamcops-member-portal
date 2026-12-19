"""Validation for everything a member uploads.

Extension AND content are checked (an `.pdf` that is really an executable is
refused), the size is capped per kind, and a malware-scanner hook runs last.
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible
from django.utils.module_loading import import_string

KINDS = {
    "document": {
        "ext": {"pdf", "doc", "docx", "jpg", "jpeg", "png", "txt", "rtf", "csv", "xlsx"},
    },
    "image": {"ext": {"jpg", "jpeg", "png", "webp"}},
    "audio": {"ext": {"mp3", "wav", "m4a", "aac", "flac", "ogg", "opus", "amr", "wma", "aiff", "aif"}},
}


class UploadRejected(ValidationError):
    pass


def _head(f, n=16):
    pos = f.tell() if hasattr(f, "tell") else 0
    f.seek(0)
    data = f.read(n)
    f.seek(pos)
    return data


def _looks_like(ext: str, head: bytes) -> bool:
    if ext == "pdf":
        return head.startswith(b"%PDF")
    if ext in ("jpg", "jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if ext == "png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == "webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if ext in ("docx", "xlsx"):
        return head.startswith(b"PK\x03\x04")
    if ext == "doc":
        return head.startswith(b"\xd0\xcf\x11\xe0")
    if ext == "wav":
        return head[:4] == b"RIFF"
    if ext == "mp3":
        return head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xe3")
    if ext == "flac":
        return head.startswith(b"fLaC")
    if ext in ("ogg", "opus"):
        return head.startswith(b"OggS")
    if ext in ("m4a", "aac", "amr", "wma", "aiff", "aif"):
        return True  # containers vary too much to sniff safely
    return True  # text-like formats


def no_scan(file):
    """Default scanner: does nothing. Replace via settings.MALWARE_SCANNER."""
    return None


def validate_upload(file, kind: str = "document"):
    spec = KINDS[kind]
    name = getattr(file, "name", "") or ""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in spec["ext"]:
        raise UploadRejected(f"This file type is not accepted here. Allowed: {', '.join(sorted(spec['ext']))}.")
    limit = settings.UPLOAD_MAX_BYTES[kind]
    if file.size > limit:
        raise UploadRejected(f"The file is too large (limit {limit // (1024 * 1024)} MB).")
    if file.size == 0:
        raise UploadRejected("The file is empty.")
    if not _looks_like(ext, _head(file)):
        raise UploadRejected("The file's contents do not match its type.")
    import_string(settings.MALWARE_SCANNER)(file)
    return file


@deconstructible
class validator_for:
    """Field validator for an upload kind. A class (not a lambda) so migrations can serialise it."""

    def __init__(self, kind: str):
        self.kind = kind

    def __call__(self, f):
        return validate_upload(f, self.kind)

    def __eq__(self, other):
        return isinstance(other, validator_for) and other.kind == self.kind

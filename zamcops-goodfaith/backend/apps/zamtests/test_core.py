from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings

from apps.zcore import audit, ratelimit
from apps.zcore.identifiers import clean_ipi, clean_iswc
from apps.zcore.models import AuditLog, Sequence
from apps.zcore.uploads import UploadRejected, validate_upload


class UploadTests(TestCase):
    def f(self, name, data):
        return SimpleUploadedFile(name, data)

    def test_accepts_real_files(self):
        validate_upload(self.f("a.pdf", b"%PDF-1.7 x"), "document")
        validate_upload(self.f("a.png", b"\x89PNG\r\n\x1a\nxx"), "image")
        validate_upload(self.f("a.mp3", b"ID3\x04xxxx"), "audio")

    def test_rejects_wrong_extension_empty_and_disguised_files(self):
        for name, data, kind in [("a.exe", b"MZ", "document"), ("a.pdf", b"", "document"), ("a.pdf", b"MZ\x90\x00", "document"),
                                 ("a.png", b"%PDF", "image"), ("a.pdf", b"%PDF", "audio"), ("noext", b"x", "document")]:
            with self.assertRaises(ValidationError, msg=name):
                validate_upload(self.f(name, data), kind)

    @override_settings(UPLOAD_MAX_BYTES={"document": 10, "image": 10, "audio": 10})
    def test_size_limit(self):
        with self.assertRaises(ValidationError):
            validate_upload(self.f("a.pdf", b"%PDF" + b"x" * 20), "document")

    def test_malware_scanner_hook_can_block(self):
        with override_settings(MALWARE_SCANNER="apps.zamtests.test_core.block_all"):
            with self.assertRaises(ValidationError):
                validate_upload(self.f("a.pdf", b"%PDF-1"), "document")


def block_all(file):
    raise UploadRejected("Scanner says no.")


class IdentifierTests(TestCase):
    def test_iswc(self):
        self.assertEqual(clean_iswc("T-034.524.680-1"), "T-034.524.680-1")
        for bad in ("", "T-034.524.680-2", "034.524.680-1", "T-034.524-1"):
            with self.assertRaises(ValidationError):
                clean_iswc(bad)

    def test_ipi(self):
        self.assertEqual(clean_ipi(""), "")
        with self.assertRaises(ValidationError):
            clean_ipi("12")


class MiscTests(TestCase):
    def test_sequences_are_gap_free_and_independent(self):
        self.assertEqual([Sequence.next("a"), Sequence.next("a"), Sequence.next("b")], [1, 2, 1])

    def test_audit_log_records_actor_and_object(self):
        from .helpers import make_member

        m = make_member()
        audit.log(m.user, "x.test", m, "hello")
        e = AuditLog.objects.get(action="x.test")
        self.assertEqual((e.actor, e.object_id), (m.user, str(m.pk)))

    def test_audit_log_cannot_be_edited_in_admin(self):
        from django.contrib.admin.sites import site

        from .helpers import make_member

        ma = site._registry[AuditLog]
        self.assertFalse(ma.has_change_permission(None) or ma.has_add_permission(None) or ma.has_delete_permission(None))

    def test_rate_limiter(self):
        cache.clear()
        self.assertEqual([ratelimit.hit("k", 3, 60) for _ in range(5)], [True, True, True, False, False])
        cache.clear()

    def test_private_storage_never_gives_a_url(self):
        from django.core.files.storage import storages

        with self.assertRaises(ValueError):
            storages["private"].url("x")

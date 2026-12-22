"""Production must refuse to start in a state that lets members skip paying."""
import os
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase

BACKEND = Path(__file__).resolve().parents[2]


def load_prod_settings(**env):
    base = {k: v for k, v in os.environ.items() if k not in {"MOCK_PROVIDER_ENABLED", "DJANGO_SETTINGS_MODULE"}}
    base.update(DJANGO_SETTINGS_MODULE="config.settings.prod", DJANGO_SECRET_KEY="x" * 60, DJANGO_CACHE_URL="locmemcache://", **env)
    return subprocess.run(
        [sys.executable, "-c", "import django; django.setup(); from django.conf import settings; print(settings.MOCK_PROVIDER_ENABLED)"],
        cwd=BACKEND, env=base, capture_output=True, text=True, timeout=120,
    )


class ProductionGuardTests(SimpleTestCase):
    def test_production_refuses_to_start_with_the_mock_gateway_on(self):
        r = load_prod_settings(MOCK_PROVIDER_ENABLED="True")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("MOCK_PROVIDER_ENABLED must be False in production", r.stderr)

    def test_production_starts_with_the_mock_gateway_off(self):
        r = load_prod_settings(MOCK_PROVIDER_ENABLED="False")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "False")

    def test_production_is_not_switched_to_the_mock_by_an_argument_named_test(self):
        base = {k: v for k, v in os.environ.items() if k not in {"MOCK_PROVIDER_ENABLED", "DJANGO_SETTINGS_MODULE"}}
        base.update(DJANGO_SETTINGS_MODULE="config.settings.prod", DJANGO_SECRET_KEY="x" * 60, DJANGO_CACHE_URL="locmemcache://")
        code = "import sys; sys.argv=['gunicorn','--name','test']; import django; django.setup(); from django.conf import settings; print(settings.MOCK_PROVIDER_ENABLED)"
        r = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=base, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "False")

    def test_production_does_not_answer_the_unused_record_label_addresses(self):
        base = {k: v for k, v in os.environ.items() if k not in {"MOCK_PROVIDER_ENABLED", "DJANGO_SETTINGS_MODULE"}}
        base.update(DJANGO_SETTINGS_MODULE="config.settings.prod", DJANGO_SECRET_KEY="x" * 60, DJANGO_CACHE_URL="locmemcache://")
        code = """import django; django.setup()
from django.urls import Resolver404, resolve
for a in ("catalog/artists/", "export/", "contracts/contracts/", "publishing/works/", "dam/assets/", "workflow/tasks/", "audit/events/", "notifications/"):
    try: resolve("/api/" + a); print("open", a)
    except Resolver404: pass
for a in ("/api/health/", "/api/auth/login/", "/api/zam/me/"): resolve(a)
print("done")"""
        r = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=base, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "done")

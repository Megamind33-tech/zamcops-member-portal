from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from apps.accounts.authentication import COOKIE_NAME
from apps.accounts.models import User

PW = "Str0ng-Passw0rd-xyz"
HDR = {"HTTP_X_REQUESTED_WITH": "zamcops"}


class SessionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.u = User.objects.create_user(username="m@example.com", email="m@example.com", password=PW)
        self.staff = User.objects.create_user(username="s@example.com", email="s@example.com", password=PW, is_staff=True)

    def login(self, name="m@example.com"):
        c = APIClient()
        r = c.post("/api/auth/login/", {"username": name, "password": PW}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        return c, r

    def test_login_sets_httponly_cookie(self):
        c, r = self.login()
        ck = r.cookies[COOKIE_NAME]
        self.assertTrue(ck["httponly"])
        self.assertEqual(ck["samesite"], "Lax")
        self.assertEqual(c.get("/api/auth/me/").status_code, 200)

    def test_cookie_post_needs_header(self):
        c, _ = self.login()
        self.assertEqual(c.post("/api/auth/logout/").status_code, 403)
        self.assertEqual(c.post("/api/auth/logout/", **HDR).status_code, 200)

    def test_logout_clears_cookie_and_token(self):
        c, _ = self.login()
        r = c.post("/api/auth/logout/", **HDR)
        self.assertEqual(r.cookies[COOKIE_NAME]["max-age"], 0)
        self.assertFalse(Token.objects.filter(user=self.u).exists())
        self.assertEqual(APIClient().get("/api/auth/me/").status_code, 401)

    def test_member_token_expires(self):
        c, r = self.login()
        Token.objects.filter(user=self.u).update(created=timezone.now() - timedelta(days=8))
        r2 = c.get("/api/auth/me/")
        self.assertEqual(r2.status_code, 401)
        self.assertIn("expired", r2.json()["detail"])
        self.assertFalse(Token.objects.filter(user=self.u).exists())

    def test_header_token_expires_too(self):
        _, r = self.login()
        key = r.data["token"]
        Token.objects.filter(user=self.u).update(created=timezone.now() - timedelta(days=8))
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f"Token {key}")
        self.assertEqual(c.get("/api/auth/me/").status_code, 401)

    def test_staff_lifetime_is_shorter(self):
        c, _ = self.login("s@example.com")
        Token.objects.filter(user=self.staff).update(created=timezone.now() - timedelta(hours=13))
        self.assertEqual(c.get("/api/auth/me/").status_code, 401)
        c2, _ = self.login()
        Token.objects.filter(user=self.u).update(created=timezone.now() - timedelta(hours=13))
        self.assertEqual(c2.get("/api/auth/me/").status_code, 200)

    def test_register_issues_fresh_token_and_cookie(self):
        old = Token.objects.create(user=self.u)
        Token.objects.filter(pk=old.pk).update(created=timezone.now() - timedelta(days=30))
        c = APIClient()
        r = c.post("/api/auth/login/", {"username": "m@example.com", "password": PW}, format="json")
        self.assertNotEqual(r.data["token"], old.key)
        self.assertIn(COOKIE_NAME, r.cookies)

"""Expiring token authentication with an HttpOnly session cookie.

The browser never sees the token: sign-in sets it in an HttpOnly cookie. The
Authorization header still works for non-browser clients. Every token has an
absolute lifetime (shorter for staff) counted from when it was issued.
"""
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework import exceptions
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.authtoken.models import Token

from apps.zcore.access import refuse_closed_page

COOKIE_NAME = "zamcops_session"
CSRF_HEADER = "HTTP_X_REQUESTED_WITH"
CSRF_VALUE = "zamcops"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def token_lifetime(user) -> timedelta:
    if user.is_staff:
        return timedelta(hours=getattr(settings, "SESSION_STAFF_HOURS", 12))
    return timedelta(days=getattr(settings, "SESSION_MEMBER_DAYS", 7))


def issue_token(user) -> Token:
    """Replace any existing token (including an expired one) with a fresh one."""
    Token.objects.filter(user=user).delete()
    return Token.objects.create(user=user)


def set_session_cookie(response, token: Token, user):
    response.set_cookie(
        COOKIE_NAME,
        token.key,
        max_age=int(token_lifetime(user).total_seconds()),
        httponly=True,
        secure=not settings.DEBUG,
        samesite="Lax",
        path="/",
    )
    return response


def clear_session_cookie(response):
    response.delete_cookie(COOKIE_NAME, path="/", samesite="Lax")
    return response


class PageCheck:
    """However an officer signs in, the pages closed for them stay closed."""

    def authenticate(self, request):
        result = super().authenticate(request)
        if result:
            refuse_closed_page(request, result[0])
        return result


class CheckedSessionAuthentication(PageCheck, SessionAuthentication):
    pass


class CookieTokenAuthentication(TokenAuthentication):
    keyword = "Token"

    def authenticate(self, request):
        if request.META.get("HTTP_AUTHORIZATION"):
            return super().authenticate(request)  # header clients: not cookie-borne, so no CSRF concern
        key = request.COOKIES.get(COOKIE_NAME)
        if not key:
            return None
        result = self.authenticate_credentials(key)
        if request.method not in SAFE_METHODS and request.META.get(CSRF_HEADER) != CSRF_VALUE:
            raise exceptions.PermissionDenied("Missing request header.")
        return result

    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        if timezone.now() - token.created > token_lifetime(user):
            token.delete()
            raise exceptions.AuthenticationFailed("Your session has expired. Please sign in again.")
        return user, token


class ExpiringTokenAuthentication(PageCheck, CookieTokenAuthentication):
    pass

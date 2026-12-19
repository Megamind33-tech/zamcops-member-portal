import time
from functools import wraps

from django.core.cache import cache
from django.http import HttpResponse


def client_ip(request):
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return fwd.split(",")[0].strip() or request.META.get("REMOTE_ADDR", "?")


def hit(key: str, limit: int, window: int) -> bool:
    """True if this call is within the limit. Counts per fixed window."""
    bucket = f"rl:{key}:{int(time.time() // window)}"
    cache.add(bucket, 0, window)
    try:
        return cache.incr(bucket) <= limit
    except ValueError:  # expired between add and incr
        cache.set(bucket, 1, window)
        return True


def ratelimit(scope: str, limit: int, window: int, methods=("POST",)):
    """View decorator: throttle by client IP. Only the given methods count."""

    def deco(view):
        @wraps(view)
        def wrapped(request, *a, **kw):
            if request.method in methods and not hit(f"{scope}:{client_ip(request)}", limit, window):
                return HttpResponse("Too many attempts. Please wait a few minutes and try again.", status=429)
            return view(request, *a, **kw)

        return wrapped

    return deco

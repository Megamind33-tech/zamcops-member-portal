from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.core.views import health_check

_admin_open = admin.site.has_permission
# The admin site knows roles, not closed pages, so an officer with a closed page does not use it at all.
admin.site.has_permission = lambda request: _admin_open(request) and (request.user.is_superuser or not request.user.closed_pages)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health_check, name="health-check"),
    path("api/auth/", include("apps.accounts.urls")),
    path("api/zam/", include("apps.zamapi.urls")),
]

# Came with the record-label project this portal was built from. No page here uses them, so the live portal does not answer them.
if settings.LABEL_API_ENABLED:
    urlpatterns += [path("api/", include("apps.core.urls"))]
    urlpatterns += [path(f"api/{a}/", include(f"apps.{a}.urls")) for a in ("catalog", "audit", "contracts", "publishing", "notifications", "workflow", "dam")]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

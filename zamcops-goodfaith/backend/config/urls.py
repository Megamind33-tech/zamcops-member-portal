from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

_admin_open = admin.site.has_permission
# The admin site knows roles, not closed pages, so an officer with a closed page does not use it at all.
admin.site.has_permission = lambda request: _admin_open(request) and (request.user.is_superuser or not request.user.closed_pages)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("apps.core.urls")),
    path("api/auth/", include("apps.accounts.urls")),
    path("api/catalog/", include("apps.catalog.urls")),
    path("api/audit/", include("apps.audit.urls")),
    path("api/contracts/", include("apps.contracts.urls")),
    path("api/publishing/", include("apps.publishing.urls")),
    path("api/notifications/", include("apps.notifications.urls")),
    path("api/workflow/", include("apps.workflow.urls")),
    path("api/zam/", include("apps.zamapi.urls")),
    path("api/dam/", include("apps.dam.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

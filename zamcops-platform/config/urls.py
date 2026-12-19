from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "ZAMCOPS staff"
admin.site.site_title = "ZAMCOPS"
admin.site.index_title = "Membership & repertoire"

urlpatterns = [
    path("staff/", include("portal.staff_urls")),
    path("staff/", admin.site.urls),
    path("payments/", include("payments.urls")),
    path("", include("portal.urls")),
]

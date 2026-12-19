from django.urls import path

from . import views

app_name = "payments"
urlpatterns = [
    path("pay/<str:reference>/", views.pay, name="pay"),
    path("status/<str:reference>/", views.status, name="status"),
    path("receipt/<str:reference>/", views.receipt, name="receipt"),
    path("webhook/", views.webhook, name="webhook"),
    path("mock/<str:reference>/", views.mock_gateway, name="mock_gateway"),
]

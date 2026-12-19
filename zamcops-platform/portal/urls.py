from django.contrib.auth import views as auth
from django.urls import path, reverse_lazy

from . import views

app_name = "portal"
urlpatterns = [
    path("", views.home, name="home"),
    path("privacy/", views.privacy, name="privacy"),
    path("join/<slug:slug>/", views.register, name="register"),
    path("login/", auth.LoginView.as_view(template_name="portal/login.html", redirect_authenticated_user=True), name="login"),
    path("logout/", auth.LogoutView.as_view(), name="logout"),
    path("password-reset/", auth.PasswordResetView.as_view(template_name="portal/password_reset.html", email_template_name="portal/password_reset_email.txt", success_url=reverse_lazy("portal:password_reset_done")), name="password_reset"),
    path("password-reset/sent/", auth.PasswordResetDoneView.as_view(template_name="portal/password_reset_done.html"), name="password_reset_done"),
    path("password-reset/<uidb64>/<token>/", auth.PasswordResetConfirmView.as_view(template_name="portal/password_reset_confirm.html", success_url=reverse_lazy("portal:login")), name="password_reset_confirm"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("application/", views.application, name="application"),
    path("renew/", views.renew, name="renew"),
    path("card/", views.card, name="card"),
    path("verify/<str:number>/", views.verify, name="verify"),
    path("notifications/", views.notifications, name="notifications"),
    path("payments/", views.payments_list, name="payments"),
    path("works/", views.works, name="works"),
    path("works/new/", views.work_new, name="work_new"),
    path("works/<int:pk>/", views.work, name="work"),
    path("catalogues/", views.catalogues, name="catalogues"),
    path("catalogues/template.csv", views.catalogue_template, name="catalogue_template"),
    path("catalogues/problems.csv", views.catalogue_errors, name="catalogue_errors"),
    path("catalogues/<int:pk>/", views.catalogue, name="catalogue"),
]

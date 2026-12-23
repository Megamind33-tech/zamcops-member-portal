"""Emails about songs and albums. Sent in the background, so a slow mail server never holds up a submission."""
import smtplib

from celery import shared_task
from django.conf import settings

RETRY = {"autoretry_for": (smtplib.SMTPException, OSError), "retry_backoff": 60, "max_retries": 4}


def _send(member, title, body, link):
    from apps.zcore.mail_design import send_notice

    if member.email and not member.email.endswith(".invalid"):
        send_notice(member.email, title, title, body, link=(link[0], settings.PUBLIC_SITE_URL.rstrip("/") + link[1]))


@shared_task(**RETRY)
def email_invoice(payment_id: int):
    from apps.payments.models import Payment

    p = Payment.objects.select_related("member", "work", "album").get(pk=payment_id)
    if p.status != Payment.Status.PENDING:
        return
    n = p.album.tracks.count() if p.album_id else 1
    _send(p.member, f"Your ZAMCOPS invoice for {p.about}",
          f"{p.about}, {n} {'song' if n == 1 else 'songs'}. Amount to pay: K{p.amount:,.2f}. Invoice number: {p.reference}. Your songs go to ZAMCOPS for review as soon as this is paid.",
          ("Pay with mobile money", f"/pay/{p.reference}"))


@shared_task(**RETRY)
def email_about_album(album_id: int, title: str, body: str):
    from .models import Album

    a = Album.objects.select_related("member").get(pk=album_id)
    _send(a.member, title, body, ("Open it", f"/albums/{a.pk}"))

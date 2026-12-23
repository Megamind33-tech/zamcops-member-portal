"""Emails about songs and albums. Sent in the background, so a slow mail server never holds up a submission."""
import smtplib

from celery import shared_task
from django.conf import settings
from django.core.exceptions import ValidationError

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


@shared_task(**RETRY)
def email_member(member_id: int, title: str, body: str, button: str, path: str):
    from apps.memberships.models import Member

    _send(Member.objects.get(pk=member_id), title, body, (button, path))


@shared_task
def fetch_song_details(work_ids: list[int]):
    """After songs are sent: each one's own cover and recording code, so officers and radio reports can recognise it."""
    from . import cases, releases
    from . import services as svc
    from .models import Recording, Work

    for w in Work.objects.filter(pk__in=work_ids).exclude(shop_key="").select_related("album"):
        d = releases.track(w.shop_key)
        if d["isrc"] and not w.isrc_recordings.exists():
            other = Recording.objects.filter(isrc=d["isrc"]).select_related("work").first()
            if other:
                w.duplicate_flag = f"{w.duplicate_flag + '. ' if w.duplicate_flag else ''}Same recording as {other.work.reference}"
                w.save(update_fields=["duplicate_flag"])
            else:
                try:
                    cases.add_recording(w, None, isrc=d["isrc"], performer=d["artist"] or "Not given", release_year=d["year"])
                except (svc.RepertoireError, ValueError, ValidationError):
                    pass  # a code the shop has wrong is simply not kept
        if w.album_id and w.album.is_profile and not w.artwork_thumb and (picture := releases.cover(d["cover"])):
            try:
                svc.make_thumbnail(w, picture)
            except svc.RepertoireError:
                pass  # the submission's own picture is shown instead

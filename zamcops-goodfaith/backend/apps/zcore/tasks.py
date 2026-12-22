from celery import shared_task
from django.conf import settings


@shared_task
def send_mailing(mailing_id: int):
    from .mailing import run

    # Kept under an hour: Redis hands a longer-waiting task out a second time.
    if run(mailing_id) == "wait" and not getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        send_mailing.apply_async((mailing_id,), countdown=1800)

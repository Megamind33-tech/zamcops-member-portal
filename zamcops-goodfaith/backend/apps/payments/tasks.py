from celery import shared_task


@shared_task(ignore_result=True)
def check_payment(payment_id: int):
    """A safety net for a member who closed the page before Lenco's notice arrived."""
    from .models import Payment
    from .services import verify_and_confirm

    p = Payment.objects.filter(pk=payment_id, status=Payment.Status.PENDING).first()
    if p:
        verify_and_confirm(p)

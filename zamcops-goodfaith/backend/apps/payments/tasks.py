from celery import shared_task


@shared_task(ignore_result=True)
def check_payment(payment_id: int):
    """A safety net for a member who closed the page before Lenco's notice arrived."""
    from .models import Payment
    from .services import verify_and_confirm

    p = Payment.objects.filter(pk=payment_id, status=Payment.Status.PENDING).first()
    if p:
        verify_and_confirm(p)


@shared_task(ignore_result=True)
def move_service_fees():
    from .shares import move_all

    move_all()

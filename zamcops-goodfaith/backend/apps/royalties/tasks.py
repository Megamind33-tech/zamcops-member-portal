from celery import shared_task


@shared_task(ignore_result=True)
def run_payout_batch(batch_id: int):
    from .payouts import run

    run(batch_id)

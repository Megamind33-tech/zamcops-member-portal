from celery import shared_task


@shared_task(ignore_result=True)
def run_payout_batch(batch_id: int):
    from .payouts import run

    run(batch_id)


@shared_task(ignore_result=True)
def run_bank_transfer(pk: int):
    from .bank import run

    run(pk)

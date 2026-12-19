from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.ratelimit import ratelimit

from . import services
from .models import Payment
from .providers.mock import MockProvider


def _own(request, reference) -> Payment:
    p = get_object_or_404(Payment, reference=reference)
    if p.member.user_id != request.user.id:
        raise Http404
    return p


@login_required
def pay(request, reference):
    """Send the member to the provider. Nothing is marked paid here."""
    p = _own(request, reference)
    if p.status != Payment.Status.PENDING:
        return redirect("payments:status", reference=p.reference)
    payment, init = services.start_payment(p.member, p.purpose, p.catalogue, amount=p.amount)
    return redirect(init.redirect_url) if init.redirect_url else render(request, "portal/pay_instructions.html", {"payment": payment, "init": init})


@login_required
def status(request, reference):
    """Where the provider sends the browser back to. The browser's claim is ignored:
    we ask the provider server-side before showing a result."""
    p = _own(request, reference)
    if p.status in {Payment.Status.PENDING, Payment.Status.FAILED}:
        p = services.verify_and_confirm(p, actor=request.user)
    return render(request, "portal/payment_status.html", {"payment": p})


@login_required
def receipt(request, reference):
    p = _own(request, reference)
    if not hasattr(p, "receipt"):
        raise Http404
    return render(request, "portal/receipt.html", {"payment": p})


@csrf_exempt
@require_POST
@ratelimit("webhook", limit=120, window=60)
def webhook(request):
    p = services.handle_webhook(request.body, request.headers)
    return HttpResponse(status=200 if p else 400)


# --- the mock provider's "gateway page" (development / tests only) ----------
@login_required
def mock_gateway(request, reference):
    if not settings.MOCK_PROVIDER_ENABLED:
        raise Http404
    p = _own(request, reference)
    if request.method == "POST":
        MockProvider.settle(p.reference, succeed=request.POST.get("outcome") == "pay")
        return redirect("payments:status", reference=p.reference)
    return render(request, "portal/mock_gateway.html", {"payment": p})

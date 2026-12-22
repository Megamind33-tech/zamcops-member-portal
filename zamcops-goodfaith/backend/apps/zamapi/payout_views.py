"""Staff: money out. Finance releases an amount and sees who is paid; the distributions officer pays members from it."""
from django.conf import settings
from django.db.models import Count, F, Q, Sum
from django.shortcuts import get_object_or_404
from rest_framework.response import Response

from apps.payments.providers.lenco import LencoError
from apps.royalties import payouts as po
from apps.royalties.models import PayoutBatch, PayoutItem, PayoutRelease, PayoutRequest
from apps.royalties.services import RoyaltyError

from .extra_views import D, _payout_dict
from .staff import DISTRIBUTION, FINANCE, _can, _page, staff_only
from .views import bad


@staff_only(FINANCE)
def balance(request):
    """What the ZAMCOPS payment account holds now."""
    if not settings.LENCO_API_KEY or not settings.LENCO_MAIN_ACCOUNT:
        return Response({"available": None})
    try:
        return Response({"available": D(po.lenco_balance())})
    except RoyaltyError:
        return Response({"available": None})


@staff_only(FINANCE)
def money_out(request):
    """Paid to members, or on its way. The service fee is on its own statement, for super administrators."""
    qs = PayoutRequest.objects.filter(status__in=["PAID", "SENDING"]).select_related("member")
    if q := request.query_params.get("q", "").strip():
        qs = qs.filter(Q(reference__icontains=q) | Q(member__legal_name__icontains=q) | Q(member__member_number__icontains=q))
    return _page(request, qs.order_by(F("processed_at").desc(nulls_first=True), "-id"), lambda r: _payout_dict(r, True))


def _who(u):
    return (u.get_full_name() or u.email) if u else ""


def _run_dict(b: PayoutBatch, user, items=False) -> dict:
    s = b.items.aggregate(n=Count("id", filter=~Q(state="REMOVED")), total=Sum("amount", filter=~Q(state="REMOVED")), paid_n=Count("id", filter=Q(state="PAID")), paid=Sum("amount", filter=Q(state="PAID")),
                          failed=Count("id", filter=Q(state="FAILED")))
    d = {"id": b.pk, "status": b.status, "status_label": b.get_status_display(), "created_by": _who(b.created_by), "created_at": b.created_at, "approved_by": _who(b.approved_by), "approved_at": b.approved_at,
         "count": s["n"], "total": D(s["total"] or 0), "paid_count": s["paid_n"], "paid": D(s["paid"] or 0), "failed": s["failed"], "can_pay": _can(user, DISTRIBUTION)}
    if items:
        d["blocked"] = po.why_not_pay(b, user)
        rows = [i for i in b.items.select_related("payout__member") if i.state != "REMOVED"]
        d["items"] = [{"id": i.pk, "state": i.state, "state_label": i.get_state_display(), "note": i.note, "checked_name": i.checked_name, "name_differs": i.name_differs, "reference": i.reference,
                       "member_name": i.payout.member.display_name, "legal_name": i.payout.member.legal_name, "member_number": i.payout.member.member_number, "amount": D(i.amount), "method_label": i.payout.get_method_display(),
                       "is_bank": i.payout.method == "BANK", "account_name": i.payout.account_name, "account_number": i.payout.account_number, "bank_name": i.payout.bank_name} for i in rows]
        d["banks"] = []
        if b.status == "READY" and any(i.state == "PROBLEM" and i.payout.method == "BANK" for i in rows):
            try:
                d["banks"] = po.banks()
            except LencoError:
                pass
    return d


def _ids(v) -> list[int]:
    if not isinstance(v, list):
        return []
    try:
        return [int(x) for x in v]
    except (TypeError, ValueError):
        raise RoyaltyError("Choose members from the list.") from None


def _release_dict(r: PayoutRelease, user) -> dict:
    return {"id": r.pk, "amount": D(r.amount), "left": D(po.left(r)), "note": r.note, "created_by": _who(r.created_by), "created_at": r.created_at, "closed": bool(r.closed_at), "mine": r.created_by_id == user.pk}


@staff_only(FINANCE)
def releases(request):
    """The finance officer agrees an amount, or stops one."""
    if request.method != "POST":
        return bad("POST only.", 405)
    d = request.data
    try:
        if d.get("stop"):
            po.close_release(int(d["stop"]), request.user, request)
            return Response({"ok": True})
        r = po.release(request.user, d.get("amount"), str(d.get("note") or ""), str(d.get("password") or ""), str(d.get("code") or ""), request)
    except RoyaltyError as e:
        return bad(str(e), 409)
    except (ValueError, TypeError):
        return bad("Choose a release from the list.")
    return Response(_release_dict(r, request.user), status=201)


@staff_only(DISTRIBUTION)
def priority(request, pk):
    if request.method != "POST":
        return bad("POST only.", 405)
    try:
        po.set_priority(pk, request.data.get("on") is True, request.user, request)
    except RoyaltyError as e:
        return bad(str(e), 409)
    return Response({"ok": True})


@staff_only(FINANCE, DISTRIBUTION)
def runs(request):
    if request.method == "POST":
        if not _can(request.user, DISTRIBUTION):
            return bad("Only the distributions officer chooses who is paid.", 403)
        d = request.data
        try:
            b = po.prepare(request.user, _ids([d.get("release") or 0])[0], _ids(d.get("requests")), str(d.get("statement") or ""), _ids(d.get("members")), request)
        except RoyaltyError as e:
            return bad(str(e), 409)
        return Response(_run_dict(b, request.user), status=201)
    free = PayoutRequest.objects.filter(status="REQUESTED").exclude(items__state__in=PayoutItem.LIVE).select_related("member").prefetch_related("items").order_by("-priority", "requested_at")
    given = PayoutRelease.objects.select_related("created_by")
    return Response({"on": po.payouts_on(), "can_release": _can(request.user, FINANCE), "can_pay": _can(request.user, DISTRIBUTION),
                     "releases": [_release_dict(r, request.user) for r in given.filter(closed_at=None)], "asked": D(free.aggregate(t=Sum("amount"))["t"] or 0),
                     "requests": [{**_payout_dict(r, True), "priority": r.priority} for r in free[:po.MAX_ITEMS]], "statements": po.statements(),
                     "runs": [_run_dict(b, request.user) for b in PayoutBatch.objects.select_related("created_by", "approved_by")[:15]]})


@staff_only(FINANCE, DISTRIBUTION)
def statement(request, code):
    return Response([{"member_id": r["member"].pk, "name": r["member"].display_name, "member_number": r["member"].member_number, "amount": D(r["amount"]), "why_not": r["why_not"],
                      "to": f"{r['last'].get_method_display()} {r['last'].account_hint}" if r["last"] else ""} for r in po.statement_members(code)])


@staff_only(FINANCE, DISTRIBUTION)
def run_detail(request, pk):
    return Response(_run_dict(get_object_or_404(PayoutBatch, pk=pk), request.user, True))


@staff_only(FINANCE, DISTRIBUTION)
def run_action(request, pk, action):
    if request.method != "POST":
        return bad("POST only.", 405)
    if action != "cancel" and not _can(request.user, DISTRIBUTION):  # finance may stop a payment, not make one
        return bad("Only the distributions officer can do that.", 403)
    b, d = get_object_or_404(PayoutBatch, pk=pk), request.data
    try:
        if action == "approve":
            po.approve(b.pk, request.user, str(d.get("password") or ""), str(d.get("code") or ""), d.get("names_ok") is True, request)
        elif action == "cancel":
            po.cancel(b.pk, request.user, request)
        elif action == "remove":
            po.remove(b.pk, d.get("item"), request.user, request)
        elif action == "recheck":
            po.recheck(b, d.get("item"), str(d.get("bank_id") or ""))
        elif action == "refresh":
            po.schedule(b.pk, 0)
        else:
            return bad("Unknown action.", 404)
    except RoyaltyError as e:
        return bad(str(e), 409)
    except LencoError:
        return bad("The payment system did not answer. Try again in a few minutes.", 502)
    except (ValueError, TypeError):
        return bad("Choose a line from the list.")
    return Response(_run_dict(PayoutBatch.objects.get(pk=pk), request.user, True))

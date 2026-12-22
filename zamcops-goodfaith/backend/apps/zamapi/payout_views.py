"""Staff: the ZAMCOPS Lenco account (super administrators) and paying members from it (finance)."""
from django.conf import settings
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from rest_framework.response import Response

from apps.payments.providers.lenco import LencoError, call
from apps.royalties import payouts as po
from apps.royalties.models import PayoutBatch, PayoutItem, PayoutRequest
from apps.royalties.services import RoyaltyError

from .extra_views import D, _payout_dict
from .staff import FINANCE, staff_only
from .views import bad


@staff_only()  # it lists every movement, the service fee included
def lenco_account(request):
    """Balance and money in and out of the ZAMCOPS account only, straight from Lenco. Nothing can be sent from here."""
    if not settings.LENCO_API_KEY or not settings.LENCO_MAIN_ACCOUNT:
        return Response({"connected": False})
    try:
        page = max(int(request.query_params.get("page") or 1), 1)
    except ValueError:
        page = 1
    kind = request.query_params.get("type")
    acc = settings.LENCO_MAIN_ACCOUNT
    try:
        b = call("GET", f"/accounts/{acc}/balance")["data"]
        t = call("GET", f"/transactions?accountId={acc}&page={page}" + (f"&type={kind}" if kind in {"credit", "debit"} else ""))
        meta = t.get("meta") or {}
        # Checked again here: only this account's lines may ever be shown.
        rows = [{"id": str(x.get("id") or n), "amount": str(x.get("amount")), "type": x.get("type"), "narration": x.get("narration") or "", "at": x.get("datetime")}
                for n, x in enumerate(t["data"]) if x.get("accountId") == acc]
        return Response({"connected": True, "available": str(b["availableBalance"]), "ledger": str(b.get("ledgerBalance") or b["availableBalance"]),
                         "page": page, "pages": int(meta.get("pageCount") or 1), "results": rows})
    except (LencoError, KeyError, TypeError, ValueError, AttributeError):
        return bad("Lenco did not answer. Try again in a few minutes.", 502)


def _who(u):
    return (u.get_full_name() or u.email) if u else ""


def _run_dict(b: PayoutBatch, user, items=False) -> dict:
    s = b.items.aggregate(n=Count("id", filter=~Q(state="REMOVED")), total=Sum("amount", filter=~Q(state="REMOVED")), paid_n=Count("id", filter=Q(state="PAID")), paid=Sum("amount", filter=Q(state="PAID")),
                          failed=Count("id", filter=Q(state="FAILED")))
    d = {"id": b.pk, "status": b.status, "status_label": b.get_status_display(), "created_by": _who(b.created_by), "created_at": b.created_at, "approved_by": _who(b.approved_by), "approved_at": b.approved_at,
         "count": s["n"], "total": D(s["total"] or 0), "paid_count": s["paid_n"], "paid": D(s["paid"] or 0), "failed": s["failed"], "mine": b.created_by_id == user.pk}
    if items:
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


@staff_only(FINANCE)
def runs(request):
    if request.method == "POST":
        d = request.data
        try:
            b = po.prepare(request.user, _ids(d.get("requests")), str(d.get("statement") or ""), _ids(d.get("members")), request)
        except RoyaltyError as e:
            return bad(str(e), 409)
        return Response(_run_dict(b, request.user), status=201)
    free = PayoutRequest.objects.filter(status="REQUESTED").exclude(items__state__in=PayoutItem.LIVE).select_related("member").prefetch_related("items").order_by("requested_at")
    return Response({"on": po.payouts_on(), "requests": [_payout_dict(r, True) for r in free[:po.MAX_ITEMS]], "statements": po.statements(),
                     "runs": [_run_dict(b, request.user) for b in PayoutBatch.objects.select_related("created_by", "approved_by")[:15]]})


@staff_only(FINANCE)
def statement(request, code):
    return Response([{"member_id": r["member"].pk, "name": r["member"].display_name, "member_number": r["member"].member_number, "amount": D(r["amount"]), "why_not": r["why_not"],
                      "to": f"{r['last'].get_method_display()} {r['last'].account_hint}" if r["last"] else ""} for r in po.statement_members(code)])


@staff_only(FINANCE)
def run_detail(request, pk):
    return Response(_run_dict(get_object_or_404(PayoutBatch, pk=pk), request.user, True))


@staff_only(FINANCE)
def run_action(request, pk, action):
    if request.method != "POST":
        return bad("POST only.", 405)
    b, d = get_object_or_404(PayoutBatch, pk=pk), request.data
    try:
        if action == "approve":
            po.approve(b.pk, request.user, str(d.get("code") or ""), d.get("names_ok") is True, request)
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
        return bad("Lenco did not answer. Try again in a few minutes.", 502)
    except (ValueError, TypeError):
        return bad("Choose a line from the list.")
    return Response(_run_dict(PayoutBatch.objects.get(pk=pk), request.user, True))

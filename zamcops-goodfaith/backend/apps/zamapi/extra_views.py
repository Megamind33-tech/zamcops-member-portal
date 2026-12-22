"""Artists roster (publishers), royalties (members and finance staff) and the document pack."""
import io
import zipfile
from decimal import Decimal
from urllib.parse import quote

from django.db.models import Count, Q, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.memberships.models import Member
from apps.repertoire import services as svc
from apps.repertoire.models import RosterArtist
from apps.royalties import services as roy
from apps.royalties.models import PayoutItem, PayoutRequest, RoyaltyEntry
from apps.zcore import audit

from . import papers, pdfs
from .permissions import IsUnlockedMember, IsUnlockedPublisher, is_expired
from .staff import FINANCE, staff_only
from .views import _data_url, _member, bad, work_dict

def D(v) -> str:
    """Money goes out as an exact decimal string with two places: SUM() can return 250.5 for K250.50."""
    return str(Decimal(str(v)).quantize(Decimal("0.01")))


# ------------------------------------------------------------------ publisher: artists
def _artist_dict(a: RosterArtist) -> dict:
    counts = {r["status"]: r["n"] for r in svc.roster_works(a).values("status").annotate(n=Count("id", distinct=True))}
    member = a.party.member
    return {
        "id": a.id, "party_id": a.party_id, "name": a.party.name, "stage_name": a.stage_name, "display_name": a.display_name,
        "is_member": member is not None, "member_number": member.member_number if member else None,
        "email": a.party.email if not member else "", "phone": a.phone, "notes": a.notes, "added": a.created_at,
        "works": sum(counts.values()), "approved": counts.get("APPROVED", 0), "pending": counts.get("SUBMITTED", 0), "draft": counts.get("DRAFT", 0),
    }


@api_view(["GET", "POST"])
@permission_classes([IsUnlockedPublisher])
def my_artists(request):
    """The publisher's roster. Adding someone here never makes them a ZAMCOPS member."""
    m = _member(request)
    if request.method == "POST":
        d = request.data
        try:
            pid = int(d.get("party_id")) if d.get("party_id") else None
            a = svc.add_roster_artist(m, name=str(d.get("name") or ""), party_id=pid, stage_name=str(d.get("stage_name") or ""),
                                      phone=str(d.get("phone") or ""), notes=str(d.get("notes") or ""), email=str(d.get("email") or ""))
        except (svc.RepertoireError, ValueError) as e:
            return bad(str(e) if isinstance(e, svc.RepertoireError) else "That member could not be found.", 409)
        audit.log(request.user, "roster.add", a, a.display_name, request)
        return Response(_artist_dict(a), status=201)
    return Response([_artist_dict(a) for a in m.roster.select_related("party__member")])


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsUnlockedPublisher])
def my_artist(request, pk):
    m = _member(request)
    a = get_object_or_404(m.roster.select_related("party__member"), pk=pk)
    if request.method == "DELETE":
        audit.log(request.user, "roster.remove", a, a.display_name, request)
        a.delete()  # the person and the works stay; only the roster entry goes
        return Response(status=204)
    if request.method == "PATCH":
        for f, n in (("stage_name", 200), ("phone", 40), ("notes", 300)):
            if f in request.data:
                setattr(a, f, str(request.data[f] or "").strip()[:n])
        a.save()
    d = _artist_dict(a)
    d["recent_works"] = [work_dict(w) for w in svc.roster_works(a).order_by("-created_at")[:20]]
    return Response(d)


# ------------------------------------------------------------------ member: royalties
def _entry_dict(e: RoyaltyEntry) -> dict:
    return {"id": e.id, "period": e.period, "amount": D(e.amount), "description": e.description, "posted_at": e.created_at}


def _payout_dict(r: PayoutRequest, staff: bool = False) -> dict:
    d = {"id": r.id, "amount": D(r.amount), "status": r.status, "status_label": r.get_status_display(), "method": r.method, "method_label": r.get_method_display(),
         "account_name": r.account_name, "account_hint": r.account_hint, "bank_name": r.bank_name, "requested_at": r.requested_at, "processed_at": r.processed_at,
         "reference": r.reference, "reject_reason": r.reject_reason}
    if staff:
        d.update({"member_id": r.member_id, "member_name": r.member.display_name, "member_number": r.member.member_number, "account_number": r.account_number,
                  "run": next((i.batch_id for i in r.items.all() if i.state in PayoutItem.LIVE), None)})
    return d


def _reason_cannot_request(m: Member, available) -> str | None:
    if is_expired(m):
        return "Your membership has ended. Your royalties are safe: renew your membership to collect them."
    if not m.is_member:
        return "Payouts open once your membership is complete: fee paid and your first work approved."
    if available <= 0:
        return "There is nothing to collect yet. When ZAMCOPS posts royalties for you, they appear here."
    return None


@api_view(["GET"])
@permission_classes([IsUnlockedMember])
def my_royalties(request):
    m = _member(request)
    b = roy.balance(m)
    series = roy.quarter_series(m, 6)
    cur = series[-1]
    last = m.payout_requests.exclude(status=PayoutRequest.Status.CANCELLED).first()
    return Response({
        "currency": "ZMW", "earned": D(b["earned"]), "collected": D(b["collected"]), "requested": D(b["requested"]), "available": D(b["available"]),
        "this_quarter": {"label": cur["label"], "amount": D(cur["amount"])},
        "quarters": [{"label": q["label"], "amount": D(q["amount"])} for q in series],
        "entries": [_entry_dict(e) for e in m.royalty_entries.all()[:25]],
        "payouts": [_payout_dict(r) for r in m.payout_requests.all()[:20]],
        "can_request": _reason_cannot_request(m, b["available"]) is None, "cannot_request_reason": _reason_cannot_request(m, b["available"]),
        "defaults": {"method": last.method, "account_name": last.account_name, "account_number": last.account_number, "bank_name": last.bank_name} if last else None,
    })


@api_view(["POST"])
@permission_classes([IsUnlockedMember])
def my_payout_request(request):
    m = _member(request)
    d = request.data
    try:
        r = roy.request_payout(m, d.get("amount"), str(d.get("method") or ""), str(d.get("account_name") or ""), str(d.get("account_number") or ""), str(d.get("bank_name") or ""))
    except roy.RoyaltyError as e:
        return bad(str(e), 409)
    return Response(_payout_dict(r), status=201)


@api_view(["POST"])
@permission_classes([IsUnlockedMember])
def my_payout_cancel(request, pk):
    m = _member(request)
    r = get_object_or_404(m.payout_requests, pk=pk)
    try:
        r = roy.cancel_payout(r, m)
    except roy.RoyaltyError as e:
        return bad(str(e), 409)
    return Response(_payout_dict(r))


# ------------------------------------------------------------------ staff: royalties (finance officers)
@staff_only(FINANCE)
def staff_royalties(request):
    posted = RoyaltyEntry.objects.aggregate(t=Sum("amount"))["t"] or 0
    by = dict(PayoutRequest.objects.values_list("status").annotate(t=Sum("amount")))
    open_qs = PayoutRequest.objects.filter(status="REQUESTED").select_related("member").prefetch_related("items").order_by("requested_at")
    return Response({
        "totals": {"posted": D(posted), "paid": D(by.get("PAID") or 0), "awaiting": D(by.get("REQUESTED") or 0), "awaiting_count": open_qs.count(),
                   "still_owed": D(posted - (by.get("PAID") or 0))},
        "open": [_payout_dict(r, True) for r in open_qs[:100]],
        "recent_payouts": [_payout_dict(r, True) for r in PayoutRequest.objects.filter(status__in=["PAID", "REJECTED"]).select_related("member").prefetch_related("items")[:15]],
        "recent_entries": [{**_entry_dict(e), "member_name": e.member.display_name, "member_number": e.member.member_number} for e in RoyaltyEntry.objects.select_related("member")[:20]],
    })


@staff_only(FINANCE)
def staff_royalty_lookup(request):
    q = (request.query_params.get("q") or "").strip()
    if len(q) < 2:
        return Response([])
    qs = Member.objects.exclude(member_number__isnull=True).exclude(member_number="").filter(Q(member_number__icontains=q) | Q(legal_name__icontains=q) | Q(stage_name__icontains=q))[:8]
    return Response([{"member_number": m.member_number, "name": m.display_name, "category": m.get_category_display(), "available": D(roy.balance(m)["available"])} for m in qs])


@staff_only(FINANCE)
def staff_royalty_entry(request):
    if request.method != "POST":
        return bad("POST only.", 405)
    d = request.data
    m = Member.objects.filter(member_number__iexact=str(d.get("member_number") or "").strip()).first()
    if not m:
        return bad("No member has that number.", 404)
    try:
        e = roy.post_entry(m, d.get("year"), d.get("quarter"), d.get("amount"), str(d.get("description") or ""), request.user)
    except roy.RoyaltyError as e:
        return bad(str(e), 409)
    return Response({**_entry_dict(e), "member_name": m.display_name, "member_number": m.member_number}, status=201)


@staff_only(FINANCE)
@parser_classes([MultiPartParser])
def staff_royalty_import(request):
    if request.method != "POST":
        return bad("POST only.", 405)
    f = request.FILES.get("file")
    if not f:
        return bad("Choose a CSV file.")
    if f.size > 5 * 1024 * 1024:
        return bad("That file is over 5 MB.", 413)
    try:
        res = roy.import_csv(f.read(), request.user)
    except roy.RoyaltyError as e:
        return bad(str(e), 400)
    res["total"] = D(res["total"])
    return Response(res, status=201 if res["posted"] else 200)


@staff_only(FINANCE)
def staff_payout_pay(request, pk):
    if request.method != "POST":
        return bad("POST only.", 405)
    r = get_object_or_404(PayoutRequest.objects.select_related("member"), pk=pk)
    try:
        r = roy.mark_paid(r, request.user, str(request.data.get("reference") or ""))
    except roy.RoyaltyError as e:
        return bad(str(e), 409)
    return Response(_payout_dict(r, True))


@staff_only(FINANCE)
def staff_payout_reject(request, pk):
    if request.method != "POST":
        return bad("POST only.", 405)
    r = get_object_or_404(PayoutRequest.objects.select_related("member"), pk=pk)
    try:
        r = roy.reject_payout(r, request.user, str(request.data.get("reason") or ""))
    except roy.RoyaltyError as e:
        return bad(str(e), 409)
    return Response(_payout_dict(r, True))


# ------------------------------------------------------------------ the document pack
@api_view(["GET"])
@permission_classes([IsUnlockedMember])
def my_documents_pack(request):
    """Everything the member can download now, in one zip. Each form carries the signatures it needs:
    the application form the applicant's; the Deed of Assignment the applicant's and the Board Secretary's;
    the certificate the Board Secretary's. Anything not yet available is listed, never faked."""
    from apps.memberships.models import OfficialSignature

    from . import officialforms as of

    m = _member(request)
    files, missing = {}, []
    sig = _data_url(m.signature) if m.signature else ""
    if sig:
        files["1-ZAMCOPS-application-form.pdf"] = of.application_form(m, sig)
    else:
        missing.append("Application form: draw your signature first (My Membership → Your signature).")
    active = m.status == Member.Status.ACTIVE and bool(m.member_number)
    if active and sig:
        off = OfficialSignature.get(OfficialSignature.Office.BOARD_SECRETARY)
        files["2-ZAMCOPS-deed-of-assignment.pdf"] = of.deed_of_assignment(m, m.registered_on or timezone.localdate(), sig, off.image if off else "", off.officer_name if off else "")
    else:
        missing.append("Deed of Assignment: available once your membership is approved and you have signed.")
    if m.is_member:
        files["3-ZAMCOPS-membership-certificate.pdf"] = papers.certificate(m)
        if m.photo:
            files["4-ZAMCOPS-membership-card.pdf"] = pdfs.membership_card(m)
    else:
        missing.append("Membership certificate and ID card: issued once your first work is approved.")
    if not files:
        return bad("Nothing is ready to download yet. " + " ".join(missing), 409)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    audit.log(request.user, "documents.pack", m, ", ".join(sorted(files)), request)
    r = HttpResponse(buf.getvalue(), content_type="application/zip")
    r["Content-Disposition"] = f'attachment; filename="ZAMCOPS-documents-{m.member_number or m.id}.zip"'
    r["X-Documents-Missing"] = quote(" | ".join(missing)) if missing else ""
    r["Access-Control-Expose-Headers"] = "Content-Disposition, X-Documents-Missing"
    return r

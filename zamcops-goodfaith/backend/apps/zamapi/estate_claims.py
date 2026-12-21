"""Successors' estate claims: the successor's own pages and the staff queue."""
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.wipo import estate_claims as ec
from apps.wipo.models import EstateClaim

from .cases import _send
from .permissions import IsMember, has_staff_role
from .staff import FINANCE, MEMBERSHIP, PUBLISHER, _page, staff_only
from .views import _member, bad
from .wipo import _record_payload


def _claim(c: EstateClaim, staff=False, finance=False) -> dict:
    p = c.party
    d = {"id": c.id, "status": c.status, "status_label": c.get_status_display(), "name": c.name, "relationship": c.relationship,
         "phone": c.phone, "email": c.email, "date_of_death": c.date_of_death, "note": c.note, "share": str(c.share) if c.share is not None else None,
         "decision_note": c.decision_note, "decided_at": c.decided_at, "created_at": c.created_at, "from_kyc": bool(c.kyc_id),
         "owner": {"id": p.id, "name": p.sort_name, "main_id": p.main_id, "birth_date": p.birth_date} if p else None,
         "documents": {f: bool(getattr(c, f)) for f in ec.DOCS}, "missing": ec.missing(c) if c.status == EstateClaim.Status.PENDING else []}
    if staff:
        d["claimant"] = {"id": c.claimant.id, "name": c.claimant.legal_name, "number": c.claimant.member_number} if c.claimant_id else None
        d["estate_id"] = c.heir.estate_id if c.heir_id else None
        k = c.kyc
        d["kyc"] = {"stage_name": k.stage_name, "group_name": k.group_name, "kind": k.kind, "birth_date": k.birth_date,
                    "address": ", ".join(x for x in [k.home_address, k.town] if x), "submitted_at": k.submitted_at} if k else None
        if finance:
            d["id_number"] = c.id_number
    return d


def _run(fn):
    try:
        return fn()
    except ec.ClaimError as e:
        return bad(str(e), 409)
    except Exception as e:  # noqa: BLE001 - file validation
        from django.core.exceptions import ValidationError

        if isinstance(e, ValidationError):
            return bad("; ".join(e.messages), 400)
        raise


# ------------------------------------------------------------------ successor
@api_view(["GET", "POST"])
@permission_classes([IsMember])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def my_estates(request):
    """GET: my claims and the estates I manage. POST (multipart): claim a late owner's estate {code, relationship, date_of_death, note, files}."""
    m = _member(request)
    if request.method == "POST":
        r = _run(lambda: ec.submit(m, request.data.get("code", ""), request.data, request.FILES, request))
        return r if hasattr(r, "status_code") else Response(_claim(r), status=201)
    claims = EstateClaim.objects.filter(claimant=m).select_related("party")
    return Response({"claims": [_claim(c) for c in claims],
                     "managed": [{"claim_id": c.id, "name": c.party.sort_name, "main_id": c.party.main_id, "share": str(c.share)}
                                 for c in claims if c.status == EstateClaim.Status.APPROVED]})


@api_view(["GET", "POST"])
@permission_classes([IsMember])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def my_estate(request, pk):
    """GET: the late owner's record, once my claim is approved. POST (multipart): add documents to my pending claim."""
    m = _member(request)
    c = get_object_or_404(EstateClaim.objects.select_related("party"), pk=pk, claimant=m)
    if request.method == "POST":
        r = _run(lambda: ec.add_documents(c, m, request.data, request.FILES, request))
        return r if hasattr(r, "status_code") else Response(_claim(r))
    if c.status != EstateClaim.Status.APPROVED:
        return Response({"claim": _claim(c)})
    payload = _record_payload(request, c.party)
    payload.pop("fields", None)
    payload["corrections"] = []
    return Response({"claim": _claim(c), **payload})


# ------------------------------------------------------------------ staff
@staff_only(MEMBERSHIP, PUBLISHER, FINANCE)
def staff_estate_claims(request):
    qs = EstateClaim.objects.select_related("party", "claimant", "heir", "kyc")
    if st := request.query_params.get("status", "PENDING"):
        if st != "ALL":
            qs = qs.filter(status=st)
    if pid := request.query_params.get("owner"):
        qs = qs.filter(party_id=pid)
    if q := request.query_params.get("q", "").strip():
        from django.db.models import Q

        qs = qs.filter(Q(name__icontains=q) | Q(party__sort_name__icontains=q) | Q(party__main_id__iexact=q) | Q(phone__icontains=q))
    finance = has_staff_role(request.user, FINANCE)
    r = _page(request, qs, lambda c: _claim(c, True, finance))
    r.data["counts"] = {s: EstateClaim.objects.filter(status=s).count() for s in EstateClaim.Status.values}
    r.data["can_decide"] = has_staff_role(request.user, MEMBERSHIP, PUBLISHER)
    return r


@staff_only(MEMBERSHIP, PUBLISHER)
def staff_estate_claim_action(request, pk, action):
    if request.method != "POST":
        return bad("POST only.", 405)
    c = get_object_or_404(EstateClaim.objects.select_related("party", "claimant"), pk=pk)
    fn = {"approve": lambda: ec.approve(c, request.user, request.data.get("share"), request.data.get("note", ""), request),
          "owner": lambda: ec.set_owner(c, request.user, request.data.get("code", ""), request),
          "reject": lambda: ec.reject(c, request.user, request.data.get("note", ""), request)}.get(action)
    if not fn:
        return bad("Unknown action.", 404)
    r = _run(fn)
    return r if hasattr(r, "status_code") else Response(_claim(r, True, has_staff_role(request.user, FINANCE)))


@staff_only(MEMBERSHIP, PUBLISHER, FINANCE)
def staff_estate_claim_file(request, pk, which):
    from django.http import Http404

    c = get_object_or_404(EstateClaim, pk=pk)
    if which not in ec.DOCS:
        raise Http404
    return _send(request, getattr(c, which), c.party or c.claimant)

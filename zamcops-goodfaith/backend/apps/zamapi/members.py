"""The members register for staff: every registered member in one searchable list, with their IPI, works and WIPO Connect link."""
import csv

from django.db.models import Count, Exists, OuterRef, Q
from django.http import HttpResponse
from rest_framework.response import Response

from apps.memberships.models import Member
from apps.wipo.models import WipoName
from apps.memberships.details import incomplete
from apps.wipo.services import joined_on, works_of
from apps.zcore import audit

from .claimed import paid_and_waiting, waiting_marks
from .staff import MEMBERSHIP, PUBLISHER, _member_scope, _page, staff_only

REGISTERED = ["ACTIVE", "SUSPENDED", "LAPSED", "DECEASED"]


def _qs(request):
    linked = WipoName.objects.filter(member=OuterRef("pk"), match=WipoName.Match.CONFIRMED)
    scope = Member.objects.filter(_member_scope(request.user))
    qs = (scope
          .annotate(works=Count("submitted_works", distinct=True), wipo=Exists(linked)))
    p = request.query_params
    st = p.get("status", "MEMBERS")
    waiting = Q(pk__in=paid_and_waiting(scope).values("pk"))  # claimed their account and paid; ZAMCOPS or a first work is what is left
    qs = (qs.filter(Q(status="ACTIVE") | waiting) if st == "MEMBERS" else qs.filter(Q(status__in=REGISTERED) | waiting) if st == "REGISTERED"
          else qs if st == "ALL" else qs.filter(status=st))
    if c := p.get("category"):
        qs = qs.filter(category=c)
    if p.get("ipi") == "yes":
        qs = qs.exclude(ipi_number="")
    elif p.get("ipi") == "no":
        qs = qs.filter(ipi_number="")
    if p.get("wipo") == "yes":
        qs = qs.filter(wipo=True)
    elif p.get("wipo") == "no":
        qs = qs.filter(wipo=False)
    if p.get("details") == "missing":  # only those who can add them: active, with the fee paid
        qs = qs.filter(pk__in=scope.filter(incomplete(), status="ACTIVE", fee_paid_at__isnull=False).values("pk"))
    if q := p.get("q", "").strip():
        qs = qs.filter(Q(legal_name__icontains=q) | Q(stage_name__icontains=q) | Q(member_number__icontains=q) | Q(ipi_number=q.replace(" ", "").replace("-", ""))
                       | Q(email__icontains=q) | Q(phone__icontains=q) | Q(national_id_number__iexact=q))
    return qs.order_by("legal_name", "id")


def _row(m, waiting="", wipo_works=0, joined=None):
    return {"id": m.id, "name": m.legal_name, "stage_name": m.stage_name, "member_number": m.member_number, "category": m.category, "category_label": m.get_category_display(),
            "status": m.status, "status_label": m.standing, "ipi_number": m.ipi_number, "phone": m.phone, "email": m.email,
            "registered_on": m.registered_on, "joined_on": joined, "expires_on": m.expires_on, "works": m.works, "wipo_works": wipo_works, "wipo_linked": m.wipo, "waiting": waiting}


@staff_only(MEMBERSHIP, PUBLISHER)
def members(request):
    scope = Member.objects.filter(_member_scope(request.user))
    counts = dict(scope.values_list("status").annotate(n=Count("id")))
    r = _page(request, _qs(request), lambda m: m)
    marks = waiting_marks([m.id for m in r.data["results"]])
    held = works_of([m.id for m in r.data["results"]])
    joined = joined_on(r.data["results"])
    r.data["results"] = [_row(m, marks.get(m.id, ""), held.get(m.id, 0), joined.get(m.id)) for m in r.data["results"]]
    waiting = paid_and_waiting(scope).count()
    r.data["counts"] = {"MEMBERS": counts.get("ACTIVE", 0) + waiting, "WAITING": waiting, "ACTIVE": counts.get("ACTIVE", 0), "SUSPENDED": counts.get("SUSPENDED", 0), "LAPSED": counts.get("LAPSED", 0), "DECEASED": counts.get("DECEASED", 0),
                        "REGISTERED": sum(counts.get(s, 0) for s in REGISTERED) + waiting, "ALL": sum(counts.values()),
                        "no_ipi": scope.filter(status="ACTIVE", ipi_number="").count()}
    return r


@staff_only(MEMBERSHIP, PUBLISHER)
def members_export(request):
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="zamcops-members.csv"'
    w = csv.writer(resp)
    w.writerow(["Member number", "Legal name", "Stage name", "Category", "Status", "IPI", "Phone", "Email", "Registered with ZAMCOPS", "Portal membership since", "Expires", "Works in the portal", "Works in WIPO Connect", "WIPO Connect linked"])
    n = 0
    rows = list(_qs(request))
    marks = waiting_marks([m.id for m in rows])
    held = works_of([m.id for m in rows])
    joined = joined_on(rows)
    for m in rows:
        w.writerow([m.member_number or "", m.legal_name, m.stage_name, m.get_category_display(), marks.get(m.id) or m.standing, m.ipi_number, m.phone, m.email,
                    joined.get(m.id) or "", m.registered_on or "", m.expires_on or "", m.works, held.get(m.id, 0), "yes" if m.wipo else "no"])
        n += 1
    audit.log(request.user, "member.export", None, f"Exported {n} members", request)
    return resp

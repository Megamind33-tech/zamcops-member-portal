"""API for the WIPO Connect link: members see past statements; officers match names and decide claims; finance runs a sync."""
from collections import OrderedDict

from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.memberships.models import Member
from apps.wipo import services as ws
from apps.wipo import sync
from apps.wipo.models import StatementClaim, StatementLine, SyncRun, WipoName
from apps.wipo.source import SourceError, configured, open_source

from .permissions import IsActiveMember, has_staff_role
from .staff import FINANCE, MEMBERSHIP, PUBLISHER, REPERTOIRE, _page, staff_only
from .views import _member, bad


def _guard(fn):
    try:
        return fn()
    except ws.WipoError as e:
        return bad(str(e), 409)


def _k(v):
    return f"{v:.2f}"


def _line(l: StatementLine):
    c = l.claims.order_by("-created_at").first()
    return {"id": l.id, "work_title": l.work_title, "iswc": l.iswc, "roles": l.roles, "amount": _k(l.amount), "state": l.state,
            "claim": {"status": c.status, "status_label": c.get_status_display(), "note": c.note, "decision_note": c.decision_note, "decided_at": c.decided_at} if c else None}


# ------------------------------------------------------------------ member
@api_view(["GET"])
@permission_classes([IsActiveMember])
def my_statements(request):
    m = _member(request)
    lines = ws.member_lines(m).prefetch_related("claims").order_by("-distribution__closed_date", "-amount")
    groups = OrderedDict()
    for l in lines:
        d = l.distribution
        g = groups.setdefault(d.id, {"id": d.id, "code": d.code, "name": d.label, "start_date": d.start_date, "end_date": d.end_date,
                                     "closed_date": d.closed_date, "total": 0, "open": 0, "lines": []})
        g["total"] += l.amount
        g["open"] += l.state == StatementLine.State.OPEN
        g["lines"].append(_line(l))
    out = list(groups.values())
    for g in out:
        g["total"] = _k(g["total"])
    linked = WipoName.objects.filter(member=m, match=WipoName.Match.CONFIRMED).exists()
    return Response({"linked": linked, "distributions": out})


@api_view(["POST"])
@permission_classes([IsActiveMember])
def my_statement_action(request, pk, action):
    m = _member(request)
    if action == "received":
        r = _guard(lambda: ws.mark_received(m, pk, True))
    elif action == "undo":
        r = _guard(lambda: ws.mark_received(m, pk, False))
    elif action == "claim":
        r = _guard(lambda: ws.claim(m, pk, request.data.get("note", ""), request))
        if not isinstance(r, Response):
            r = r.line
    else:
        return bad("Unknown action.", 404)
    if isinstance(r, Response):
        return r
    return Response(_line(r))


@api_view(["POST"])
@permission_classes([IsActiveMember])
def my_distribution_received(request, pk):
    return Response({"updated": ws.mark_distribution_received(_member(request), pk)})


# ------------------------------------------------------------------ staff: link status and sync
def _run(r: SyncRun | None):
    if not r:
        return None
    return {"started_at": r.started_at, "finished_at": r.finished_at, "ok": r.ok, "names": r.names, "distributions": r.distributions,
            "lines": r.lines, "suggested": r.suggested, "members": r.members, "works": r.works, "error": r.error}


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
def staff_wipo(request):
    if request.method == "POST":
        try:
            src = open_source()
        except SourceError as e:
            return bad(str(e), 503)
        try:
            r = sync.run(src, request.user)
        finally:
            src.close()
        if not r.ok:
            return bad(r.error or "The sync failed.", 502)
    counts = dict(WipoName.objects.values_list("match").annotate(n=Count("id")))
    return Response({
        "configured": configured(), "last_run": _run(SyncRun.objects.first()),
        "names": sum(counts.values()), "matches": counts,
        "linked_members": WipoName.objects.filter(match=WipoName.Match.CONFIRMED).values("member").distinct().count(),
        "lines": StatementLine.objects.count(), "claims_open": StatementClaim.objects.filter(status=StatementClaim.Status.OPEN).count(),
        "distributions": [{"id": d["distribution__id"], "code": d["distribution__code"], "name": d["distribution__name"], "closed_date": d["distribution__closed_date"],
                           "lines": d["n"], "total": _k(d["t"] or 0), "linked": _k(d["lt"] or 0)}
                          for d in StatementLine.objects.values("distribution__id", "distribution__code", "distribution__name", "distribution__closed_date")
                          .annotate(n=Count("id"), t=Sum("amount"), lt=Sum("amount", filter=Q(wipo_name__match=WipoName.Match.CONFIRMED)))
                          .order_by("-distribution__closed_date")],
    })


def _name(w: WipoName):
    agg = w.lines.aggregate(n=Count("id"), t=Sum("amount"))
    m = w.member
    return {"id": w.id, "name_id": w.name_id, "party_id": w.party_id, "type": "Company" if w.party_type == "L" else "Person",
            "full_name": w.full_name, "ipi": w.ipi, "match": w.match, "match_label": w.get_match_display(),
            "member": {"id": m.id, "name": m.legal_name, "number": m.member_number, "ipi": m.ipi_number} if m else None,
            "lines": agg["n"], "total": _k(agg["t"] or 0)}


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
def staff_wipo_names(request):
    if f := request.query_params.get("find_member", "").strip():
        hits = Member.objects.filter(Q(legal_name__icontains=f) | Q(stage_name__icontains=f) | Q(member_number__iexact=f) | Q(ipi_number=f))[:8]
        return Response([{"id": x.id, "name": x.legal_name, "number": x.member_number, "ipi": x.ipi_number} for x in hits])
    qs = WipoName.objects.select_related("member")
    st = request.query_params.get("match", "SUGGESTED")
    if st == "WITH_MONEY":
        qs = qs.filter(match=WipoName.Match.NONE, lines__isnull=False).distinct()
    elif st != "ALL":
        qs = qs.filter(match=st)
    if q := request.query_params.get("q", "").strip():
        qs = qs.filter(Q(name__icontains=q) | Q(first_name__icontains=q) | Q(ipi=q.replace(" ", "")))
    return _page(request, qs.order_by("name", "first_name"), _name)


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE)
def staff_wipo_name_action(request, pk, action):
    w = get_object_or_404(WipoName, pk=pk)
    if action == "confirm":
        member = get_object_or_404(Member, pk=request.data["member_id"]) if request.data.get("member_id") else None
        r = _guard(lambda: ws.confirm(w, request.user, member, request))
    elif action == "reject":
        r = _guard(lambda: ws.reject(w, request.user, request))
    else:
        return bad("Unknown action.", 404)
    if isinstance(r, Response):
        return r
    w.refresh_from_db()
    return Response(_name(w))


# ------------------------------------------------------------------ staff: claims
def _claim(c: StatementClaim):
    l, d, m = c.line, c.line.distribution, c.member
    return {"id": c.id, "status": c.status, "status_label": c.get_status_display(), "note": c.note, "created_at": c.created_at,
            "decision_note": c.decision_note, "decided_at": c.decided_at,
            "member": {"id": m.id, "name": m.legal_name, "number": m.member_number},
            "distribution": {"code": d.code, "name": d.label, "closed_date": d.closed_date},
            "line": {"work_title": l.work_title, "iswc": l.iswc, "roles": l.roles, "amount": _k(l.amount), "wipo_name": l.wipo_name.full_name}}


@staff_only(FINANCE)
def staff_wipo_claims(request):
    qs = StatementClaim.objects.select_related("line__distribution", "line__wipo_name", "member")
    st = request.query_params.get("status", "OPEN")
    if st != "ALL":
        qs = qs.filter(status=st)
    return _page(request, qs.order_by("created_at" if st == "OPEN" else "-created_at"), _claim)


@staff_only(FINANCE)
def staff_wipo_claim_action(request, pk, action):
    c = get_object_or_404(StatementClaim, pk=pk)
    if action not in ("accept", "decline"):
        return bad("Unknown action.", 404)
    r = _guard(lambda: ws.decide(c, request.user, action == "accept", request.data.get("note", ""), request))
    if isinstance(r, Response):
        return r
    return Response(_claim(r))


# ------------------------------------------------------------------ staff: browse distributions and statements
@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
def staff_wipo_distribution(request, pk):
    """One WIPO Connect distribution: its totals and every rights holder paid in it, largest first."""
    from apps.wipo.models import WipoDistribution

    d = get_object_or_404(WipoDistribution, pk=pk)
    lines = StatementLine.objects.filter(distribution=d)
    agg = lines.aggregate(t=Sum("amount"), n=Count("id"), h=Count("wipo_name", distinct=True), w=Count("work_id", distinct=True))
    qs = lines.values("wipo_name").annotate(n=Count("id"), t=Sum("amount"))
    if q := request.query_params.get("q", "").strip():
        qs = qs.filter(Q(wipo_name__name__icontains=q) | Q(wipo_name__first_name__icontains=q) | Q(wipo_name__ipi=q.replace(" ", "")) | Q(work_title__icontains=q))
    qs = qs.order_by("-t", "wipo_name")
    names = {}

    def row(r):
        w = names.get(r["wipo_name"])
        return {"name_id": r["wipo_name"], "full_name": w.full_name if w else "", "ipi": w.ipi if w else "", "type": ("Company" if w and w.party_type == "L" else "Person"),
                "member": {"id": w.member.id, "name": w.member.legal_name} if w and w.member_id and w.match == WipoName.Match.CONFIRMED else None,
                "lines": r["n"], "total": _k(r["t"] or 0)}

    page = max(int(request.query_params.get("page", 1) or 1), 1)
    total = qs.count()
    chunk = list(qs[(page - 1) * 30: page * 30])
    names.update({w.id: w for w in WipoName.objects.select_related("member").filter(id__in=[r["wipo_name"] for r in chunk])})
    return Response({"distribution": {"id": d.id, "code": d.code, "name": d.label, "status": d.status, "start_date": d.start_date, "end_date": d.end_date, "closed_date": d.closed_date,
                                      "total": _k(agg["t"] or 0), "lines": agg["n"], "holders": agg["h"], "works": agg["w"]},
                     "total": total, "page": page, "pages": max((total + 29) // 30, 1), "results": [row(r) for r in chunk]})


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
def staff_wipo_statement(request, pk):
    """A rights holder's statement: every line, grouped by distribution. ?distribution= narrows it to one."""
    w = get_object_or_404(WipoName.objects.select_related("member"), pk=pk)
    lines = StatementLine.objects.filter(wipo_name=w).select_related("distribution").prefetch_related("claims").order_by("-distribution__closed_date", "-amount")
    if d := request.query_params.get("distribution"):
        lines = lines.filter(distribution_id=d)
    groups = OrderedDict()
    for l in lines:
        g = groups.setdefault(l.distribution_id, {"id": l.distribution_id, "code": l.distribution.code, "name": l.distribution.label, "closed_date": l.distribution.closed_date, "total": 0, "lines": []})
        g["total"] += l.amount
        g["lines"].append(_line(l))
    out = list(groups.values())
    for g in out:
        g["total"] = _k(g["total"])
    return Response({"holder": _name(w), "distributions": out})


# ------------------------------------------------------------------ staff: WIPO Connect members, their works, corrections
def _party_row(p):
    names = getattr(p, "_names", None)
    if names is None:
        names = list(WipoName.objects.filter(party_id=p.party_id).select_related("member").order_by("id"))
    linked = next((n.member for n in names if n.match == WipoName.Match.CONFIRMED and n.member_id), None)
    return {"id": p.id, "party_id": p.party_id, "main_id": p.main_id, "name": p.sort_name or (names[0].full_name if names else f"Party {p.party_id}"),
            "type": "Company" if p.party_type == "L" else "Person", "ipi": next((n.ipi for n in names if n.ipi), ""),
            "society": p.society, "affiliation_start": p.affiliation_start, "status": p.status, "deceased": bool(p.death_date),
            "works": getattr(p, "_works", None), "open_corrections": getattr(p, "_open", None),
            "member": {"id": linked.id, "name": linked.legal_name, "number": linked.member_number} if linked else None}


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
def staff_wipo_members(request):
    from apps.wipo.models import WipoCorrection, WipoParty, WipoShare

    qs = WipoParty.objects.all()
    t = request.query_params.get("type", "")
    if t in ("N", "L"):
        qs = qs.filter(party_type=t)
    if request.query_params.get("deceased") == "yes":
        qs = qs.filter(death_date__isnull=False)
    if request.query_params.get("corrections") == "open":
        qs = qs.filter(corrections__status=WipoCorrection.Status.OPEN).distinct()
    if q := request.query_params.get("q", "").strip():
        pids = WipoName.objects.filter(Q(name__icontains=q) | Q(first_name__icontains=q) | Q(ipi=q.replace(" ", ""))).values("party_id")
        qs = qs.filter(Q(party_id__in=pids) | Q(sort_name__icontains=q) | Q(main_id__iexact=q) | Q(ipi_base__iexact=q))
    qs = qs.order_by("sort_name", "party_id")
    page = max(int(request.query_params.get("page", 1) or 1), 1)
    total = qs.count()
    chunk = list(qs[(page - 1) * 30: page * 30])
    pids = [p.party_id for p in chunk]
    names = {}
    for n in WipoName.objects.filter(party_id__in=pids).select_related("member").order_by("id"):
        names.setdefault(n.party_id, []).append(n)
    works = dict(WipoShare.objects.filter(party_id__in=pids).values("party_id").annotate(n=Count("work", distinct=True)).values_list("party_id", "n"))
    opens = dict(WipoCorrection.objects.filter(party__in=chunk, status=WipoCorrection.Status.OPEN).values("party").annotate(n=Count("id")).values_list("party", "n"))
    for p in chunk:
        p._names, p._works, p._open = names.get(p.party_id, []), works.get(p.party_id, 0), opens.get(p.id, 0)
    return Response({"total": total, "page": page, "pages": max((total + 29) // 30, 1), "results": [_party_row(p) for p in chunk],
                     "counts": {"members": WipoParty.objects.count(), "persons": WipoParty.objects.filter(party_type="N").count(),
                                "companies": WipoParty.objects.filter(party_type="L").count(), "deceased": WipoParty.objects.filter(death_date__isnull=False).count(),
                                "open_corrections": WipoCorrection.objects.filter(status=WipoCorrection.Status.OPEN).count()}})


def _correction(c):
    from apps.wipo.services import PARTY_FIELDS, WORK_FIELDS

    fields = PARTY_FIELDS if c.kind == "PARTY" else WORK_FIELDS
    who = lambda u: (u.get_full_name() or u.username) if u else ""  # noqa: E731
    return {"id": c.id, "kind": c.kind, "field": c.field, "field_label": fields.get(c.field, c.field), "current_value": c.current_value,
            "proposed_value": c.proposed_value, "reason": c.reason, "status": c.status, "status_label": c.get_status_display(),
            "raised_by": who(c.raised_by), "raised_at": c.raised_at, "closed_by": who(c.closed_by), "closed_at": c.closed_at, "close_note": c.close_note,
            "party": {"id": c.party.id, "name": c.party.sort_name, "main_id": c.party.main_id} if c.party_id else None,
            "work": {"id": c.work.id, "title": c.work.title, "main_id": c.work.main_id, "iswc": c.work.iswc} if c.work_id else None}


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
def staff_wipo_member(request, pk):
    from apps.wipo.models import WipoParty, WipoShare
    from apps.wipo.services import PARTY_FIELDS

    p = get_object_or_404(WipoParty, pk=pk)
    names = list(WipoName.objects.filter(party_id=p.party_id).select_related("member").order_by("id"))
    shares = WipoShare.objects.filter(party_id=p.party_id).select_related("work").order_by("work__title", "work_id")
    works = OrderedDict()
    for s in shares:
        w = works.setdefault(s.work_id, {"id": s.work.id, "work_id": s.work.work_id, "main_id": s.work.main_id, "title": s.work.title, "iswc": s.work.iswc,
                                         "status": s.work.status, "roles": [], "shares": []})
        if s.role and s.role not in w["roles"]:
            w["roles"].append(s.role)
        if s.share is not None:
            w["shares"].append({"right_type": s.right_type, "share": f"{s.share:.2f}"})
    stmt = StatementLine.objects.filter(wipo_name__party_id=p.party_id).aggregate(n=Count("id"), t=Sum("amount"))
    return Response({
        **_party_row(p), "names": [{"id": n.id, "name_id": n.name_id, "full_name": n.full_name, "ipi": n.ipi, "match": n.match, "match_label": n.get_match_display()} for n in names],
        "sex": p.sex, "birth_date": p.birth_date, "death_date": p.death_date, "birth_place": p.birth_place, "affiliation_end": p.affiliation_end,
        "ipi_base": p.ipi_base, "addresses": p.addresses, "contacts": p.contacts, "identifiers": p.identifiers, "synced_at": p.synced_at,
        "works_list": list(works.values()), "statement": {"lines": stmt["n"], "total": _k(stmt["t"] or 0), "name_id": names[0].id if names else None},
        "corrections": [_correction(c) for c in p.corrections.select_related("raised_by", "closed_by", "party", "work")],
        "fields": [{"code": k, "label": v} for k, v in PARTY_FIELDS.items()],
    })


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
def staff_wipo_work(request, pk):
    from apps.wipo.models import WipoParty, WipoWork
    from apps.wipo.services import WORK_FIELDS

    w = get_object_or_404(WipoWork, pk=pk)
    members = dict(WipoParty.objects.filter(party_id__in=w.shares.values("party_id")).values_list("party_id", "id"))
    return Response({"id": w.id, "work_id": w.work_id, "main_id": w.main_id, "title": w.title, "other_titles": w.other_titles, "iswc": w.iswc,
                     "status": w.status, "registration_date": w.registration_date, "synced_at": w.synced_at,
                     "shares": [{"holder": s.holder, "name_id": s.name_id, "role": s.role, "is_publisher": s.is_publisher, "right_type": s.right_type,
                                 "share": f"{s.share:.2f}" if s.share is not None else None, "member_id": members.get(s.party_id)} for s in w.shares.all()],
                     "corrections": [_correction(c) for c in w.corrections.select_related("raised_by", "closed_by", "party", "work")],
                     "fields": [{"code": k, "label": v} for k, v in WORK_FIELDS.items()]})


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
def staff_wipo_corrections(request):
    from apps.wipo.models import WipoCorrection, WipoParty, WipoWork

    if request.method == "POST":
        if not has_staff_role(request.user, MEMBERSHIP, PUBLISHER, REPERTOIRE):
            return bad("Only membership, publisher and repertoire officers record corrections.", 403)
        kind = request.data.get("kind")
        if kind == "PARTY":
            obj = get_object_or_404(WipoParty, pk=request.data.get("id"))
        elif kind == "WORK":
            obj = get_object_or_404(WipoWork, pk=request.data.get("id"))
        else:
            return bad("Say whether this corrects a member or a work.")
        r = _guard(lambda: ws.raise_correction(request.user, kind, obj, request.data.get("field", ""), request.data.get("proposed_value", ""), request.data.get("reason", ""), request))
        return r if isinstance(r, Response) else Response(_correction(r), status=201)
    qs = WipoCorrection.objects.select_related("raised_by", "closed_by", "party", "work")
    st = request.query_params.get("status", "OPEN")
    if st != "ALL":
        qs = qs.filter(status=st)
    return _page(request, qs.order_by("raised_at" if st == "OPEN" else "-raised_at"), _correction)


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE)
def staff_wipo_correction_action(request, pk, action):
    from apps.wipo.models import WipoCorrection

    c = get_object_or_404(WipoCorrection, pk=pk)
    if action not in ("done", "reject"):
        return bad("Unknown action.", 404)
    r = _guard(lambda: ws.close_correction(c, request.user, action == "done", request.data.get("note", ""), request))
    return r if isinstance(r, Response) else Response(_correction(r))

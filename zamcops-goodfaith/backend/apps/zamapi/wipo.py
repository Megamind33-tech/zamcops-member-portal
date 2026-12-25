"""API for the WIPO Connect link: members see past statements; officers match names and decide claims; finance runs a sync."""
from collections import OrderedDict

from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.memberships.models import Member
from apps.zcore import audit
from apps.wipo import changes
from apps.wipo import groups as _groups
from apps.wipo import services as ws
from apps.wipo import sync
from apps.wipo.models import StatementClaim, StatementLine, SyncRun, WipoName, WipoParty
from apps.wipo.source import SourceError, configured, open_source

from .permissions import IsActiveMember, IsMember, has_staff_role, work_scope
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
    counts = dict(WipoName.objects.filter(party_id__in=WipoParty.objects.values("party_id")).values_list("match").annotate(n=Count("id")))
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
    # only names of ZAMCOPS members: names of NS holders and other societies stay out of the portal
    qs = WipoName.objects.select_related("member").filter(party_id__in=WipoParty.objects.values("party_id"))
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


# ------------------------------------------------------------------ staff: WIPO Connect rights owners, works, corrections
def _size(request, default=50):
    try:
        n = int(request.query_params.get("size", default))
    except ValueError:
        n = default
    return n if n in (25, 50, 100) else default


def _paged(request, qs, size):
    page = max(int(request.query_params.get("page", 1) or 1), 1)
    total = qs.count()
    pages = max((total + size - 1) // size, 1)
    page = min(page, pages)
    return page, pages, total, list(qs[(page - 1) * size: page * size])


def _party_row(p, names=None, works=None, opens=None):
    if names is None:
        names = list(WipoName.objects.filter(party_id=p.party_id).select_related("member").order_by("id"))
    linked = next((n.member for n in names if n.match == WipoName.Match.CONFIRMED and n.member_id), None)
    intl = [f"{i['type']}: {i['value']}" for i in p.identifiers if i["type"] in ("IPBN", "WIPOCOS")]
    return {"id": p.id, "party_id": p.party_id, "main_id": p.main_id, "name": p.sort_name or (names[0].full_name if names else f"Party {p.party_id}"),
            "type": "Company" if p.party_type == "L" else "Person", "type_code": p.party_type or "N",
            "names": [{"full_name": n.full_name, "name_type": n.name_type, "main_id": n.main_id, "ipi": n.ipi} for n in names],
            "ipi": next((n.ipi for n in names if n.ipi), ""), "international": intl, "birth_date": p.birth_date, "death_date": p.death_date,
            "society": p.society, "affiliation_start": p.affiliation_start, "status": p.status, "deceased": bool(p.death_date),
            "works": works, "open_corrections": opens,
            "member": {"id": linked.id, "name": linked.legal_name, "number": linked.member_number} if linked else None}


PARTY_SORT = {"name": ("sort_name", "party_id"), "-name": ("-sort_name", "-party_id"), "main_id": ("main_id",), "-main_id": ("-main_id",),
              "birth": ("birth_date", "sort_name"), "-birth": ("-birth_date", "sort_name"), "since": ("affiliation_start", "sort_name"), "-since": ("-affiliation_start", "sort_name")}


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
def staff_wipo_members(request):
    from apps.wipo.models import WipoCorrection, WipoParty, WipoShare

    qp = request.query_params
    qs = WipoParty.objects.all()
    if (t := qp.get("type", "")) in ("N", "L"):
        qs = qs.filter(party_type=t)
    if st := qp.get("status", ""):
        qs = qs.filter(status=st)
    if qp.get("deceased") == "yes":
        qs = qs.filter(death_date__isnull=False)
    if qp.get("corrections") == "open":
        qs = qs.filter(corrections__status=WipoCorrection.Status.OPEN).distinct()
    if (lk := qp.get("linked")) in ("yes", "no"):
        lp = WipoName.objects.filter(match=WipoName.Match.CONFIRMED).values("party_id")
        qs = qs.filter(party_id__in=lp) if lk == "yes" else qs.exclude(party_id__in=lp)
    if q := qp.get("q", "").strip():
        compact = q.replace(" ", "")
        pids = WipoName.objects.filter(Q(name__icontains=q) | Q(first_name__icontains=q) | Q(ipi=compact) | Q(main_id__iexact=q)).values("party_id")
        qs = qs.filter(Q(party_id__in=pids) | Q(sort_name__icontains=q) | Q(main_id__iexact=q) | Q(ipi_base__iexact=compact) | Q(search_text__contains=q.upper()))
    qs = qs.order_by(*PARTY_SORT.get(qp.get("sort", "name"), PARTY_SORT["name"]))
    size = _size(request)
    page, pages, total, chunk = _paged(request, qs, size)
    pids = [p.party_id for p in chunk]
    names = {}
    for n in WipoName.objects.filter(party_id__in=pids).select_related("member").order_by("id"):
        names.setdefault(n.party_id, []).append(n)
    works = dict(WipoShare.objects.filter(party_id__in=pids).values("party_id").annotate(n=Count("work", distinct=True)).values_list("party_id", "n"))
    opens = dict(WipoCorrection.objects.filter(party__in=chunk, status=WipoCorrection.Status.OPEN).values("party").annotate(n=Count("id")).values_list("party", "n"))
    return Response({"total": total, "page": page, "pages": pages, "size": size,
                     "results": [_party_row(p, names.get(p.party_id, []), works.get(p.party_id, 0), opens.get(p.id, 0)) for p in chunk],
                     "statuses": sorted(x for x in WipoParty.objects.values_list("status", flat=True).distinct() if x),
                     "counts": {"members": WipoParty.objects.count(), "persons": WipoParty.objects.filter(party_type="N").count(),
                                "companies": WipoParty.objects.filter(party_type="L").count(), "deceased": WipoParty.objects.filter(death_date__isnull=False).count(),
                                "open_corrections": WipoCorrection.objects.filter(status=WipoCorrection.Status.OPEN).count()}})


def _can_write(kind: str, field: str) -> bool:
    from apps.wipo import writer
    return writer.enabled() and field in writer.writable(kind)


def _edit_meta(kind: str, obj) -> dict:
    """What the edit forms need: every field with its current value and whether saving writes into WIPO Connect."""
    from apps.wipo import writer
    from apps.wipo.services import PARTY_FIELDS, WORK_FIELDS, current_value

    fields = PARTY_FIELDS if kind == "PARTY" else WORK_FIELDS
    return {"write_enabled": writer.enabled(),
            "editable": [{"code": k, "label": v, "current": current_value(kind, obj, k), "direct": _can_write(kind, k)} for k, v in fields.items() if k != "other"]}


def _correction(c):
    fields, song = ws.fields_of(c.kind), c.kind == "SONG"
    who = lambda u: (u.get_full_name() or u.username) if u else ""  # noqa: E731
    return {"id": c.id, "kind": c.kind, "field": c.field, "field_label": fields.get(c.field, c.field), "current_value": c.current_value,
            "proposed_value": c.proposed_value, "reason": c.reason, "status": c.status, "status_label": {"OPEN": "To decide", "DONE": "Changed", "REJECTED": "Not changed"}[c.status] if song else c.get_status_display(),
            "asked": bool(c.raised_by and not c.raised_by.is_staff), "written": c.written, "recalculating": c.written and c.kind == "WORK" and c.field == "shares" and not c.recalculated_at, "writable": c.status == "OPEN" and (c.field != "other" if song else _can_write(c.kind, c.field)),
            "raised_by": who(c.raised_by), "raised_at": c.raised_at, "closed_by": who(c.closed_by), "closed_at": c.closed_at, "close_note": c.close_note,
            "party": {"id": c.party.id, "name": c.party.sort_name, "main_id": c.party.main_id} if c.party_id else None,
            "work": {"id": c.work.id, "title": c.work.title, "main_id": c.work.main_id, "iswc": c.work.iswc} if c.work_id else None,
            "song": {"id": c.song.id, "title": c.song.title, "reference": c.song.reference} if c.song_id else None}


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
def staff_wipo_member(request, pk):
    """A rights owner as WIPO Connect holds them: main details, names, affiliations, contacts, distribution history and corrections. Works: staff_wipo_works?party=."""
    from apps.wipo.models import WipoParty, WipoShare
    from apps.wipo.services import PARTY_FIELDS

    p = get_object_or_404(WipoParty, pk=pk)
    names = list(WipoName.objects.filter(party_id=p.party_id).select_related("member").order_by("id"))
    hist = (StatementLine.objects.filter(wipo_name__party_id=p.party_id)
            .values("distribution_id", "distribution__code", "distribution__name", "distribution__status", "distribution__closed_date")
            .annotate(n=Count("id"), w=Count("work_id", distinct=True), t=Sum("amount")).order_by("-distribution__closed_date"))
    history = [{"id": h["distribution_id"], "code": h["distribution__code"], "name": h["distribution__name"] or h["distribution__code"], "status": h["distribution__status"],
                "closed_date": h["distribution__closed_date"], "lines": h["n"], "works": h["w"], "total": _k(h["t"] or 0)} for h in hist]
    works = WipoShare.objects.filter(party_id=p.party_id).values("work").distinct().count()
    return Response({
        **_party_row(p, names, works),
        "names": [{"id": n.id, "name_id": n.name_id, "full_name": n.full_name, "name": n.name, "first_name": n.first_name, "name_type": n.name_type,
                   "main_id": n.main_id, "ipi": n.ipi, "match": n.match, "match_label": n.get_match_display()} for n in names],
        "sex": p.sex, "birth_place": p.birth_place, "affiliation_end": p.affiliation_end, "ipi_base": p.ipi_base,
        "addresses": p.addresses, "contacts": p.contacts, "identifiers": p.identifiers, "affiliations": p.affiliations, "synced_at": p.synced_at,
        "history": history, "history_total": _k(sum((StatementLine.objects.filter(wipo_name__party_id=p.party_id).aggregate(t=Sum("amount"))["t"] or 0, 0))),
        "statement_name_id": names[0].id if names else None,
        "corrections": [_correction(c) for c in p.corrections.select_related("raised_by", "closed_by", "party", "work")],
        "successors": _successors(request, p),
        "groups": _groups.for_party(p),
        "fields": [{"code": k, "label": v} for k, v in PARTY_FIELDS.items()], **_edit_meta("PARTY", p),
    })


def _holders(w, members):
    seen, out = set(), []
    for s in w.shares.all():
        key = (s.name_id, s.role)
        if key in seen:
            continue
        seen.add(key)
        out.append({"holder": s.holder or f"Name {s.name_id}", "name_number": s.name_number, "role": s.role, "is_publisher": s.is_publisher, "member_id": members.get(s.party_id)})
    return out


WORK_SORT = {"title": ("title", "work_id"), "-title": ("-title", "-work_id"), "main_id": ("main_id",), "-main_id": ("-main_id",),
             "registered": ("registration_date", "title"), "-registered": ("-registration_date", "title")}


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
def staff_wipo_works(request):
    """Works on which ZAMCOPS members hold shares. Search title, WIPO id, ISWC, any identifier or a rights owner's name; ?party= narrows to one member."""
    from apps.wipo.models import WipoCorrection, WipoParty, WipoShare, WipoWork

    qp = request.query_params
    qs = WipoWork.objects.all()
    if pk := qp.get("party"):
        p = get_object_or_404(WipoParty, pk=pk)
        qs = qs.filter(shares__party_id=p.party_id)
        if role := qp.get("role", ""):
            qs = qs.filter(shares__party_id=p.party_id, shares__role=role)
    if st := qp.get("status", ""):
        qs = qs.filter(status=st)
    if qp.get("iswc") == "no":
        qs = qs.filter(iswc="")
    elif qp.get("iswc") == "yes":
        qs = qs.exclude(iswc="")
    if qp.get("corrections") == "open":
        qs = qs.filter(corrections__status=WipoCorrection.Status.OPEN)
    if q := qp.get("q", "").strip():
        compact = q.replace(" ", "").replace("-", "").replace(".", "")
        holders = WipoShare.objects.filter(Q(holder__icontains=q) | Q(name_number__iexact=q)).values("work_id")
        qs = qs.filter(Q(title__icontains=q) | Q(main_id__iexact=q) | Q(iswc__iexact=compact) | Q(iswc__iexact=q)
                       | Q(search_text__contains=q.upper()) | Q(id__in=holders) | (Q(work_id=int(q)) if q.isdigit() else Q()))
    qs = qs.distinct().order_by(*WORK_SORT.get(qp.get("sort", "title"), WORK_SORT["title"]))
    size = _size(request)
    page, pages, total, chunk = _paged(request, qs, size)
    from django.db.models import Prefetch

    chunk = list(WipoWork.objects.filter(id__in=[w.id for w in chunk]).prefetch_related(Prefetch("shares", queryset=WipoShare.objects.order_by("is_publisher", "holder"))))
    order = {w: i for i, w in enumerate([x.id for x in qs[(page - 1) * size: page * size]])}
    chunk.sort(key=lambda w: order.get(w.id, 0))
    members = dict(WipoParty.objects.filter(party_id__in=WipoShare.objects.filter(work__in=chunk).values("party_id")).values_list("party_id", "id"))
    opens = dict(WipoCorrection.objects.filter(work__in=chunk, status=WipoCorrection.Status.OPEN).values("work").annotate(n=Count("id")).values_list("work", "n"))
    rows = [{"id": w.id, "work_id": w.work_id, "main_id": w.main_id, "title": w.title, "other_titles": w.other_titles, "iswc": w.iswc,
             "identifiers": w.identifiers, "status": w.status, "registration_date": w.registration_date, "holders": _holders(w, members),
             "open_corrections": opens.get(w.id, 0)} for w in chunk]
    return Response({"total": total, "page": page, "pages": pages, "size": size, "results": rows,
                     "statuses": sorted(x for x in WipoWork.objects.values_list("status", flat=True).distinct() if x),
                     "counts": {"works": WipoWork.objects.count(), "no_iswc": WipoWork.objects.filter(iswc="").count()}})


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
def staff_wipo_work(request, pk):
    """A work as WIPO Connect holds it: titles, identifiers, dates and the ownership view (each holder's share per right type)."""
    from apps.wipo.models import WipoParty, WipoWork
    from apps.wipo.services import WORK_FIELDS

    w = get_object_or_404(WipoWork, pk=pk)
    shares = list(w.shares.order_by("is_publisher", "holder", "role"))
    members = dict(WipoParty.objects.filter(party_id__in=[s.party_id for s in shares if s.party_id]).values_list("party_id", "id"))
    rtypes, rows = [], OrderedDict()
    for s in shares:
        rt = s.right_type or "—"
        if rt not in rtypes:
            rtypes.append(rt)
        r = rows.setdefault((s.name_id, s.role), {"holder": s.holder or f"Name {s.name_id}", "name_number": s.name_number, "role": s.role,
                                                   "is_publisher": s.is_publisher, "member_id": members.get(s.party_id), "shares": {}})
        if s.share is not None:
            r["shares"][rt] = f"{s.share:.2f}"
    totals = {rt: f"{sum(float(r['shares'].get(rt, 0)) for r in rows.values()):.2f}" for rt in rtypes}
    stmt = StatementLine.objects.filter(work_id=w.work_id).values("distribution__code", "distribution__name", "distribution__closed_date").annotate(t=Sum("amount"), n=Count("id")).order_by("-distribution__closed_date")
    return Response({"id": w.id, "work_id": w.work_id, "main_id": w.main_id, "title": w.title, "other_titles": w.other_titles, "iswc": w.iswc,
                     "identifiers": w.identifiers, "dates": w.dates, "status": w.status, "registration_date": w.registration_date, "synced_at": w.synced_at,
                     "right_types": rtypes, "shares_direct": _can_write("WORK", "shares"), "sharing": _sharing("WORK", w), "ownership": list(rows.values()), "totals": totals,
                     "history": [{"code": h["distribution__code"], "name": h["distribution__name"] or h["distribution__code"], "closed_date": h["distribution__closed_date"],
                                  "lines": h["n"], "total": _k(h["t"] or 0)} for h in stmt],
                     "corrections": [_correction(c) for c in w.corrections.select_related("raised_by", "closed_by", "party", "work")],
                     "fields": [{"code": k, "label": v} for k, v in WORK_FIELDS.items()], **_edit_meta("WORK", w)})


def corrections_for(user):
    """Corrections an officer may see. Songs registered in the portal follow the Works page: only for officers who have it, and only the works they look after."""
    from apps.repertoire.models import Work
    from apps.wipo.models import WipoCorrection
    from apps.zcore.access import can_open

    songs = Q(song__in=Work.objects.filter(work_scope(user))) if can_open(user, "works") else Q(pk__in=[])
    return WipoCorrection.objects.filter(Q(song=None) | songs)


def asked_for(user):
    """What members have asked to be changed, and nobody has decided yet."""
    return corrections_for(user).filter(status="OPEN", raised_by__is_staff=False)


def late_shares(user):
    """Shares the portal wrote over a day ago that WIPO Connect is still not paying on."""
    from datetime import timedelta

    from django.utils import timezone

    return corrections_for(user).filter(kind="WORK", field="shares", written=True, recalculated_at=None, closed_at__lt=timezone.now() - timedelta(hours=26))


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
    qs = corrections_for(request.user).select_related("raised_by", "closed_by", "party", "work", "song")
    st = request.query_params.get("status", "OPEN")
    if st == "ASKED":
        qs, st = asked_for(request.user).select_related("raised_by", "closed_by", "party", "work", "song"), "OPEN"
    elif st == "LATE":
        qs = late_shares(request.user).select_related("raised_by", "closed_by", "party", "work", "song")
    elif st != "ALL":
        qs = qs.filter(status=st)
    return _page(request, qs.order_by("raised_at" if st == "OPEN" else "-raised_at"), _correction)


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE)
def staff_wipo_correction_action(request, pk, action):
    from apps.wipo.models import WipoCorrection

    c = get_object_or_404(WipoCorrection, pk=pk, song=None)
    if action == "apply":
        r = _guard(lambda: ws.apply_correction(c, request.user, request))
        return r if isinstance(r, Response) else Response(_correction(r))
    if action not in ("done", "reject"):
        return bad("Unknown action.", 404)
    r = _guard(lambda: ws.close_correction(c, request.user, action == "done", request.data.get("note", ""), request))
    return r if isinstance(r, Response) else Response(_correction(r))


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE)
def staff_wipo_edit(request):
    """Change one field of a rights owner or a work: written into WIPO Connect when the server allows it, else queued as a correction."""
    from apps.wipo.models import WipoParty, WipoWork

    if request.method != "POST":
        return bad("Use POST.", 405)
    kind = request.data.get("kind")
    model = WipoParty if kind == "PARTY" else WipoWork if kind == "WORK" else None
    if model is None:
        return bad("Say whether this changes a rights owner or a work.")
    obj = get_object_or_404(model, pk=request.data.get("id"))
    r = _guard(lambda: ws.edit_field(request.user, kind, obj, request.data.get("field", ""), request.data.get("value", ""), request.data.get("reason", ""), request))
    return r if isinstance(r, Response) else Response(_correction(r), status=201)


# ------------------------------------------------------------------ member: their own WIPO Connect record
def _my_party(m):
    from apps.wipo.models import WipoParty

    n = WipoName.objects.filter(member=m, match=WipoName.Match.CONFIRMED).first()
    return WipoParty.objects.filter(party_id=n.party_id).first() if n else None


@api_view(["GET"])
@permission_classes([IsMember])
def my_wipo(request):
    """The member's own record in WIPO Connect, once linked; otherwise whether a link is waiting for ZAMCOPS."""
    m = _member(request)
    p = _my_party(m)
    if not p:
        pending = WipoName.objects.filter(member=m, match=WipoName.Match.SUGGESTED).exists()
        return Response({"status": "pending" if pending else "none"})
    return Response(_record_payload(request, p))


def _record_payload(request, p) -> dict:
    """A rights owner's record as members see it: their own, or a late relative's estate they manage."""
    from apps.wipo.models import WipoCorrection, WipoShare, WipoWork
    from apps.wipo.services import work_problems

    names = list(WipoName.objects.filter(party_id=p.party_id).order_by("id"))
    q = (request.query_params.get("q") or "").strip()
    show = request.query_params.get("show") or ""
    wids = WipoShare.objects.filter(party_id=p.party_id).values("work")
    works = WipoWork.objects.filter(id__in=wids)
    problems = work_problems(works)
    counts = {"all": works.count(), "problems": len(problems), "no_iswc": works.filter(iswc="").count()}
    if show == "problems":
        works = works.filter(id__in=list(problems))
    elif show == "no_iswc":
        works = works.filter(iswc="")
    if q:
        works = works.filter(Q(title__icontains=q) | Q(main_id__icontains=q) | Q(iswc__icontains=q) | Q(search_text__contains=q.upper()))
    my_roles = {}
    for s_ in WipoShare.objects.filter(party_id=p.party_id).values("work_id", "role", "right_type", "share"):
        r = my_roles.setdefault(s_["work_id"], {"roles": set(), "shares": {}})
        if s_["role"]:
            r["roles"].add(s_["role"])
        if s_["right_type"] and s_["share"] is not None:
            r["shares"][s_["right_type"]] = f"{s_['share']:.2f}"
    page = max(1, int(request.query_params.get("page") or 1))
    total = works.count()
    rows = [{"id": w.id, "main_id": w.main_id, "title": w.title, "other_titles": w.other_titles, "iswc": w.iswc, "status": w.status,
             "registration_date": w.registration_date, "roles": sorted(my_roles.get(w.id, {}).get("roles", [])), "shares": my_roles.get(w.id, {}).get("shares", {})}
            for w in works.order_by("title")[(page - 1) * 25: page * 25]]
    reports: dict = {}
    for c in WipoCorrection.objects.filter(raised_by=request.user, work_id__in=[r["id"] for r in rows]).order_by("-raised_at"):
        reports.setdefault(c.work_id, []).append({"id": c.id, "text": c.proposed_value, "status": c.status, "close_note": c.close_note})
    for r in rows:
        r["problems"], r["reports"] = problems.get(r["id"], []), reports.get(r["id"], [])
    earned = StatementLine.objects.filter(wipo_name__party_id=p.party_id).aggregate(t=Sum("amount"))["t"] or 0
    mine = p.corrections.filter(raised_by=request.user).select_related("raised_by", "closed_by", "party", "work")
    return {"status": "linked", "groups": _groups.for_party(p), "record": {
        "main_id": p.main_id, "type": "Legal entity" if p.party_type == "L" else "Natural person", "status": p.status, "society": p.society,
        "member_since": p.affiliation_start, "birth_date": p.birth_date, "death_date": p.death_date, "birth_place": p.birth_place, "ipi_base": p.ipi_base,
        "names": [{"full_name": n.full_name, "name_type": n.name_type, "main_id": n.main_id, "ipi": n.ipi} for n in names],
        "identifiers": p.identifiers, "contacts": p.contacts, "addresses": p.addresses, "affiliations": p.affiliations, "synced_at": p.synced_at},
        "earned": _k(earned), "works": {"total": total, "page": page, "pages": max(1, (total + 24) // 25), "results": rows, "counts": counts},
        "corrections": [_correction(c) for c in mine],
        "fields": [{"code": k, "label": v} for k, v in ws.PARTY_FIELDS.items()]}


@api_view(["POST"])
@permission_classes([IsMember])
def my_wipo_connect(request):
    m = _member(request)
    if request.data.get("otp"):
        r = _guard(lambda: ws.confirm_link_code(m, request.data.get("otp", ""), request))
    else:
        try:
            r = _guard(lambda: ws.connect_with_code(m, request.data.get("code", ""), request))
        except OSError:
            return bad("We could not send the email just now. Try again later, or contact ZAMCOPS.", 503)
    return r if isinstance(r, Response) else Response(r)


@api_view(["POST"])
@permission_classes([IsActiveMember])
def my_wipo_correction(request):
    """A member asks ZAMCOPS to correct their own record. An officer reviews it and writes it into WIPO Connect."""
    m = _member(request)
    p = _my_party(m)
    if not p:
        return bad("Link your WIPO Connect record first.")
    if request.data.get("work"):
        return _report_work(request, p)
    r = _guard(lambda: ws.raise_correction(request.user, "PARTY", p, request.data.get("field", ""), request.data.get("proposed_value", ""), request.data.get("reason", ""), request))
    return r if isinstance(r, Response) else Response(_correction(r), status=201)


def _sharing(kind: str, obj) -> dict:
    """What the form for writers and shares starts from."""
    rights, rows = changes.share_rows(kind, obj)
    roles = changes.SONG_ROLES if kind == "SONG" else changes.WIPO_ROLES
    return {"rights": rights, "rows": rows, "total": str(changes._to_share(obj)) if kind == "SONG" else "100", "roles": [{"code": k, "label": v} for k, v in roles.items()]}


def _mine(user, kind: str, obj) -> list:
    """What this member asked about this work, newest first."""
    return [{"id": c.id, "field_label": ws.fields_of(kind)[c.field], "proposed_value": c.proposed_value, "status": c.status, "raised_at": c.raised_at, "close_note": c.close_note}
            for c in ws.target(kind, obj).filter(raised_by=user).order_by("-raised_at")[:20]]


def _ask(request, kind: str, obj):
    r = _guard(lambda: changes.ask(request.user, kind, obj, request.data.get("changes"), request.data.get("reason", ""), request))
    return r if isinstance(r, Response) else Response({"requests": _mine(request.user, kind, obj)}, status=201)


@api_view(["GET", "POST"])
@permission_classes([IsMember])
def my_wipo_work(request, pk):
    """GET: one of the member's own works as WIPO Connect holds it. POST {changes, reason}: ask ZAMCOPS to correct it."""
    from apps.wipo.models import WipoWork

    m = _member(request)
    p = _my_party(m)
    if not p:  # never look for shares without an owner
        return bad("That work is not on your record.", 404)
    w = get_object_or_404(WipoWork.objects.filter(shares__party_id=p.party_id).distinct(), pk=pk)
    may = IsActiveMember().has_permission(request, None)
    if request.method == "POST":
        return _ask(request, "WORK", w) if may else bad("Your account must be active before you can ask for a change.", 403)
    return Response({"id": w.id, "main_id": w.main_id, "title": w.title, "other_titles": w.other_titles, "iswc": w.iswc, "status": w.status, "registration_date": w.registration_date,
                     "synced_at": w.synced_at, "problems": ws.work_problems(WipoWork.objects.filter(pk=w.pk)).get(w.pk, []), "sharing": _sharing("WORK", w),
                     "can_ask": may, "requests": _mine(request.user, "WORK", w)})


@api_view(["GET", "POST"])
@permission_classes([IsMember])
def my_song_changes(request, pk):
    """The same for a song the member registered in the portal, once it is approved."""
    from apps.repertoire.models import Work

    m = _member(request)
    w = get_object_or_404(Work, pk=pk, submitted_by=m, status__in=["APPROVED", "IMPORTED"])
    may = IsActiveMember().has_permission(request, None)
    if request.method == "POST":
        return _ask(request, "SONG", w) if may else bad("Your account must be active before you can ask for a change.", 403)
    return Response({"title": w.title, "language": w.language, "other_titles": [t.title for t in w.alt_titles.order_by("id")], "sharing": _sharing("SONG", w), "can_ask": may,
                     "requests": _mine(request.user, "SONG", w)})


@staff_only(REPERTOIRE, PUBLISHER)
def staff_song_changes(request, pk, cid=None, action=None):
    """An approved song: GET what can be changed and its history. POST {field, value, reason} changes it now; POST …/<id>/apply|done|reject/ answers a member."""
    from apps.repertoire.models import Work

    w = get_object_or_404(Work.objects.filter(work_scope(request.user)), pk=pk)
    if request.method == "POST":
        if cid is None:
            r = _guard(lambda: changes.edit_song(request.user, w, request.data.get("field", ""), request.data.get("value"), request.data.get("reason", ""), request))
        else:
            c = get_object_or_404(w.corrections, pk=cid)
            if action == "apply":
                r = _guard(lambda: ws.apply_correction(c, request.user, request))
            elif action == "reject" or (action == "done" and c.field == "other"):
                r = _guard(lambda: ws.close_correction(c, request.user, action == "done", request.data.get("note", ""), request))
            else:
                return bad("Unknown action.", 404)
        if isinstance(r, Response):
            return r
        w.refresh_from_db()
    return Response({"title": w.title, "language": w.language, "other_titles": [t.title for t in w.alt_titles.order_by("id")], "sharing": _sharing("SONG", w),
                     "can_edit": w.status in ("APPROVED", "IMPORTED"), "corrections": [_correction(c) for c in w.corrections.select_related("raised_by", "closed_by", "song", "party", "work")]})


@staff_only(MEMBERSHIP, PUBLISHER)
def staff_member_works(request, pk):
    """Every work of one member: those they registered in the portal and those WIPO Connect holds for them. ?from=wipo|portal, ?q=, ?page="""
    from apps.repertoire.models import Work
    from apps.wipo.models import WipoCorrection, WipoWork
    from apps.zcore.access import can_open

    from .staff import _member_scope

    m = get_object_or_404(Member.objects.filter(_member_scope(request.user)), pk=pk)
    parties = WipoName.objects.filter(member=m, match=WipoName.Match.CONFIRMED).values("party_id")
    held, songs = WipoWork.objects.filter(shares__party_id__in=parties).distinct(), Work.objects.filter(submitted_by=m).select_related("iswc")
    counts = {"wipo": held.count(), "portal": songs.count()}
    kind = request.query_params.get("from") or ("wipo" if counts["wipo"] else "portal")
    opens = Q(corrections__status=WipoCorrection.Status.OPEN)
    q = request.query_params.get("q", "").strip()
    if kind == "wipo":
        if q:
            held = held.filter(Q(title__icontains=q) | Q(main_id__icontains=q) | Q(iswc__icontains=q) | Q(search_text__contains=q.upper()))
        page, pages, total, chunk = _paged(request, held.order_by("title", "work_id"), 25)
        waiting = set(WipoWork.objects.filter(opens, pk__in=[w.pk for w in chunk]).values_list("pk", flat=True))
        rows = [{"id": w.id, "title": w.title, "number": w.main_id, "iswc": w.iswc, "status": w.status, "status_label": w.status.replace("_", " ").capitalize(), "waiting": w.pk in waiting} for w in chunk]
    else:
        if q:
            songs = songs.filter(Q(title__icontains=q) | Q(reference__icontains=q))
        page, pages, total, chunk = _paged(request, songs.order_by("-id"), 25)
        waiting = set(Work.objects.filter(opens, pk__in=[w.pk for w in chunk]).values_list("pk", flat=True))
        rows = [{"id": w.id, "title": w.title, "number": w.reference, "iswc": w.iswc.iswc if hasattr(w, "iswc") else "", "status": w.status, "status_label": w.get_status_display(), "waiting": w.pk in waiting} for w in chunk]
    may = can_open(request.user, "wipo") if kind == "wipo" else can_open(request.user, "works") and Work.objects.filter(work_scope(request.user), submitted_by=m).exists()
    return Response({"from": kind, "counts": counts, "total": total, "page": page, "pages": pages, "can_open": may, "results": rows})


def _report_work(request, p):
    """What is wrong with one of the member's own works, in their words. An officer decides what to change."""
    from apps.wipo.models import WipoCorrection, WipoWork

    w = WipoWork.objects.filter(pk=str(request.data["work"]) if str(request.data["work"]).isdigit() else 0, shares__party_id=p.party_id).first()
    if not w:
        return bad("That work is not on your record.", 404)
    text = str(request.data.get("proposed_value") or "").strip()[:1000]
    if len(text) < 5:
        return bad("Say what is wrong with this work.")
    if WipoCorrection.objects.filter(work=w, raised_by=request.user, status=WipoCorrection.Status.OPEN).exists():
        return bad("You have already reported this work. ZAMCOPS is checking it.", 409)
    r = _guard(lambda: ws.raise_correction(request.user, "WORK", w, "other", text, "Reported by the member", request))
    return r if isinstance(r, Response) else Response(_correction(r), status=201)


# ------------------------------------------------------------------ opening an account with an IPI number or WIPO ID (public)
from rest_framework.permissions import AllowAny  # noqa: E402

from apps.zcore.ratelimit import client_ip  # noqa: E402


@api_view(["POST"])
@permission_classes([AllowAny])
def open_account_start(request):
    try:
        return Response(ws.start_open_account(request.data.get("code") or "", client_ip(request)))
    except ws.WipoError as e:
        return bad(str(e), 409)
    except OSError:
        return bad("We could not send the email just now. Try again later, or contact ZAMCOPS.", 503)


@api_view(["POST"])
@permission_classes([AllowAny])
def open_account_finish(request):
    from apps.zamapi import serializers as S
    from apps.accounts.authentication import issue_token, set_session_cookie
    from apps.accounts.email_codes import trust_device

    if not request.data.get("consent"):
        return bad("You need to agree to the privacy notice to continue.")
    try:
        m = ws.finish_open_account(request.data.get("code") or "", request.data.get("otp") or "", request.data.get("password") or "", request)
    except ws.WipoError as e:
        return bad(str(e), 409)
    token = issue_token(m.user)
    return trust_device(set_session_cookie(Response({"token": token.key, "member": S.MemberSerializer(m).data}), token, m.user), m.user)


# ------------------------------------------------------------------ KYC form responses
def _successors(request, p) -> list:
    from apps.wipo.models import KycRecord

    finance = has_staff_role(request.user, FINANCE)
    out = []
    for r in KycRecord.objects.filter(party=p, status=KycRecord.Status.SUCCESSOR).order_by("-submitted_at"):
        d = {"id": r.id, "name": r.full_name, "title": r.title, "kind": r.kind, "email": r.email, "phone": r.mobile, "submitted_at": r.submitted_at,
             "address": ", ".join(x for x in [r.home_address, r.town, r.country] if x), "postal_address": r.postal_address}
        if finance:
            d.update({"id_number": r.id_number, "mobile_money": r.mobile_money, "bank": " · ".join(x for x in [r.bank_name, r.bank_account, r.bank_branch] if x)})
        out.append(d)
    return out



def _kyc(r, finance: bool, parties: dict) -> dict:
    p = r.party
    out = {"id": r.id, "row": r.row, "submitted_at": r.submitted_at, "kind": r.kind, "name": r.full_name, "last_name": r.last_name, "first_name": r.first_name,
           "stage_name": r.stage_name, "birth_date": r.birth_date, "nationality": r.nationality, "email": r.email, "mobile": r.mobile,
           "postal_address": r.postal_address, "town": r.town, "home_address": r.home_address, "country": r.country, "group_name": r.group_name,
           "status": r.status, "status_label": r.get_status_display(), "match_note": r.match_note, "changes": r.changes, "wipo_error": r.wipo_error,
           "applied_at": r.applied_at,
           "party": {"id": p.id, "name": p.sort_name, "main_id": p.main_id, "birth_date": p.birth_date} if p else None,
           "candidates": [parties[c] for c in r.candidates if c in parties]}
    if finance:
        out.update({"id_number": r.id_number, "mobile_money": r.mobile_money, "bank_name": r.bank_name, "bank_account": r.bank_account,
                    "bank_branch": r.bank_branch, "kin_name": r.kin_name, "kin_phone": r.kin_phone, "kin_relationship": r.kin_relationship})
    return out


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE)
@parser_classes([MultiPartParser])
def staff_kyc(request):
    """GET: the KYC responses (?status=, ?q=). POST a .xlsx file: import and match it (members' staff only)."""
    from apps.wipo import kyc
    from apps.wipo.models import KycRecord

    if request.method == "POST":
        if not has_staff_role(request.user, MEMBERSHIP, PUBLISHER, REPERTOIRE):
            return bad("Only membership, publishing or repertoire staff can import KYC responses.", 403)
        f = request.FILES.get("file")
        if not f:
            return bad("Choose the KYC responses Excel file.")
        if f.size > 15 * 1024 * 1024:
            return bad("That file is over 15 MB.", 413)
        try:
            rows = kyc.read(f, f.name)
        except kyc.KycError as e:
            return bad(str(e))
        res = kyc.import_rows(rows)
        audit.log(request.user, "wipo.kyc.import", None, f"Imported {res['new']} new KYC response(s) from {f.name}", request)
        return Response(res, status=201)
    qs = KycRecord.objects.select_related("party")
    if st := request.query_params.get("status", ""):
        qs = qs.filter(status=st)
    if request.query_params.get("problems") == "1":
        qs = qs.exclude(wipo_error="")
    if q := request.query_params.get("q", "").strip():
        qs = qs.filter(Q(last_name__icontains=q) | Q(first_name__icontains=q) | Q(stage_name__icontains=q) | Q(email__icontains=q) | Q(mobile__icontains=q) | Q(party__main_id__iexact=q))
    finance = has_staff_role(request.user, FINANCE)
    size = 30
    page, pages, total, chunk = _paged(request, qs, size)
    ids = {c for r in chunk for c in r.candidates}
    parties = {p.id: {"id": p.id, "name": p.sort_name, "main_id": p.main_id, "birth_date": p.birth_date} for p in WipoParty.objects.filter(id__in=ids)}
    return Response({"total": total, "page": page, "pages": pages, "results": [_kyc(r, finance, parties) for r in chunk],
                     "counts": {s: KycRecord.objects.filter(status=s).count() for s in KycRecord.Status.values},
                     "problems": KycRecord.objects.exclude(wipo_error="").count(),
                     "can_apply": has_staff_role(request.user, MEMBERSHIP, PUBLISHER, REPERTOIRE), "finance": finance})


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE)
def staff_kyc_apply(request):
    """POST: apply the next batch of exact matches (call again while `left` > 0)."""
    from apps.wipo import kyc

    if request.method != "POST":
        return bad("POST only.", 405)
    return Response(kyc.apply_matched(request.user, 100, request))


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE)
def staff_kyc_action(request, pk):
    """POST {party: id or WIPO ID}: this response belongs to that owner; apply it. Add as=successor: it is from the successor
    of that (deceased) owner; kept with them, nothing of theirs is changed. POST {} on a matched or applied one: apply again."""
    from apps.wipo import kyc
    from apps.wipo.models import KycRecord

    if request.method != "POST":
        return bad("POST only.", 405)
    r = get_object_or_404(KycRecord.objects.select_related("party"), pk=pk)
    want = str(request.data.get("party") or "").strip()
    try:
        if want:
            p = WipoParty.objects.filter(main_id__iexact=want).first() or (WipoParty.objects.filter(pk=int(want)).first() if want.isdigit() else None)
            if not p:
                n = WipoName.objects.filter(main_id__iexact=want).first()
                p = WipoParty.objects.filter(party_id=n.party_id).first() if n else None
            if not p:
                return bad("No ZAMCOPS rights owner has that WIPO ID.", 404)
            r = kyc.mark_successor(r, p, request.user, request) if request.data.get("as") == "successor" else kyc.choose(r, p, request.user, request)
        else:
            r = kyc.apply(r, request.user, request=request)
    except kyc.KycError as e:
        return bad(str(e))
    parties = {}
    return Response(_kyc(r, has_staff_role(request.user, FINANCE), parties))


# ------------------------------------------------------------------ groups an owner belongs to
def _group_response(fn):
    try:
        fn()
    except _groups.GroupError as e:
        return bad(str(e))
    return None


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE)
def staff_wipo_groups(request, pk, gid=None):
    """POST {name, joined_on, status, note} adds a group to this owner; with gid changes it; {delete: true} removes it."""
    if request.method != "POST":
        return bad("POST only.", 405)
    p = get_object_or_404(WipoParty, pk=pk)
    err = _group_response(lambda: _groups.save(p, request.user, request.data, gid, "STAFF", request))
    return err or Response({"groups": _groups.for_party(p)})


@api_view(["POST"])
@permission_classes([IsMember])
def my_wipo_groups(request, gid=None):
    """The member adds, changes or removes a group on their own linked record."""
    p = _my_party(_member(request))
    if not p:
        return bad("Link your WIPO Connect record first.", 409)
    err = _group_response(lambda: _groups.save(p, request.user, request.data, gid, "MEMBER", request))
    return err or Response({"groups": _groups.for_party(p)})

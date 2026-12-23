"""API for recordings (ISRC), dispute cases, publisher transfers, estates and IPI numbers."""
from datetime import date

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.memberships import estates as est
from apps.memberships.models import Estate, Heir, Member
from apps.repertoire import cases
from apps.repertoire import services as svc
from apps.repertoire.models import Dispute, DisputeEntry, Party, PublisherTransfer, Recording, Work
from apps.zcore import audit
from apps.zcore.access import can_open
from apps.zcore.identifiers import clean_ipi

from .permissions import IsActiveMember, has_staff_role
from .staff import FINANCE, GM, MEMBERSHIP, PUBLISHER, REPERTOIRE, _can, _page, staff_only
from .views import _member, _own_work, bad, work_dict


def _guard(fn):
    def run(*a, **kw):
        try:
            return fn(*a, **kw)
        except (svc.RepertoireError, est.EstateError) as e:
            return bad(str(e), 409)
        except DjangoValidationError as e:
            return bad("; ".join(e.messages), 400)

    return run


def _date(v, what="date"):
    try:
        return date.fromisoformat(str(v or "").strip())
    except ValueError:
        raise svc.RepertoireError(f"Enter the {what} as a date.")


def _send(request, f, obj):
    if not f:
        raise Http404
    audit.log(request.user, "file.view", obj, f.name, request)
    resp = FileResponse(f.open("rb"))
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, no-store"
    resp["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return resp


# ------------------------------------------------------------------ ISRC recordings (member)
@api_view(["POST"])
@permission_classes([IsActiveMember])
def work_isrc(request, pk):
    """Add a released recording. Allowed at any time: recordings are often released after the song is registered."""
    w = _own_work(request, pk)
    d = request.data
    run = _guard(lambda: cases.add_recording(w, request.user, isrc=d.get("isrc", ""), performer=d.get("performer", ""), title=d.get("title", ""),
                                             release_year=d.get("release_year") or None, label=d.get("label", "")))
    r = run()
    if isinstance(r, Response):
        return r
    return Response(work_dict(w, True), status=201)


@api_view(["POST"])
@permission_classes([IsActiveMember])
def work_isrc_remove(request, pk, rid):
    w = _own_work(request, pk)
    cases.remove_recording(get_object_or_404(Recording, pk=rid, work=w), request.user)
    return Response(work_dict(w, True))


# ------------------------------------------------------------------ disputes (member)
def _proofs(request):
    """The evidence in a form: files under "evidence" with their kinds in "evidence_kind", links under "link" with "link_kind"."""
    d = request.data
    many = d.getlist if hasattr(d, "getlist") else (lambda k: d.get(k) or [])
    files, kinds = request.FILES.getlist("evidence"), many("evidence_kind")
    links, link_kinds = [x for x in many("link") if str(x).strip()], many("link_kind")
    out = [cases.proof(kinds[i] if i < len(kinds) else "", file=f) for i, f in enumerate(files)]
    out += [cases.proof(link_kinds[i] if i < len(link_kinds) else "", link=x) for i, x in enumerate(links)]
    if f := request.FILES.get("file"):
        out.append(cases.proof(file=f))
    return out


def _entry(e: DisputeEntry, base: str):
    return {"proof": e.proof, "proof_label": e.get_proof_display() if e.proof else "", "link": e.link,
            "id": e.id, "kind": e.kind, "kind_label": e.get_kind_display(), "text": e.text, "author": e.author_label, "at": e.created_at,
            "file": f"{base}{e.id}/" if e.file else None, "file_name": e.file.name.rsplit("/", 1)[-1] if e.file else None}


EVIDENCE = Count("entries", filter=Q(entries__kind="EVIDENCE"), distinct=True)


def _dispute(d: Dispute, detail=False, base="/me/disputes/files/", user=None):
    today = timezone.localdate()
    out = {"id": d.id, "reference": d.reference, "work": {"id": d.work_id, "reference": d.work.reference, "title": d.work.title}, "status": d.status, "status_label": d.get_status_display(),
           "reason": d.reason, "deadline": d.deadline, "overdue": d.is_open and d.deadline < today, "days_left": (d.deadline - today).days, "outcome": d.outcome,
           "outcome_label": d.get_outcome_display() if d.outcome else "", "decision": d.decision, "decided_at": d.decided_at, "created_at": d.created_at,
           "raised_by_staff": d.raised_by_staff, "mine": bool(user) and d.raised_by_id == user.id, "ground": d.ground, "ground_label": d.get_ground_display() if d.ground else "",
           "evidence": d.evidence_count if hasattr(d, "evidence_count") else d.entries.filter(kind="EVIDENCE").count()}
    if detail:
        out["entries"] = [_entry(e, base) for e in d.entries.all()]
        out["claims"] = [{"id": c.id, "holder": c.holder.name, "holder_ipi": "" if c.holder.on_register and base.startswith("/me/") else c.holder.ipi_number, "kind_label": c.get_kind_display(), "percentage": str(c.percentage),
                          "rights_category": c.rights_category, "verification": c.verification, "current": c.is_current} for c in d.claims.select_related("holder")]
        out["contribution"] = {"name": d.contribution.party.name, "role": d.contribution.get_role_display()} if d.contribution_id else None
    return out


@api_view(["GET", "POST"])
@permission_classes([IsActiveMember])
def my_disputes(request):
    m = _member(request)
    if request.method == "GET":
        return Response([_dispute(d, user=request.user) for d in cases.member_disputes(m).order_by("-created_at")])
    d = request.data
    ref = str(d.get("work_reference") or "").strip().upper()
    if ref:
        w = Work.objects.filter(reference=ref).exclude(status=Work.Status.DRAFT).first()
        if not w:
            return bad("No registered song has that reference. It looks like ZW-0000123.", 404)
    else:
        w = get_object_or_404(Work, pk=d.get("work_id"))
        party = svc.party_for_member(m)
        if w.submitted_by_id != m.id and not (w.claims.filter(holder=party).exists() or w.contributions.filter(party=party).exists()):
            return bad("Give the song's reference to dispute a song you are not on.", 403)
        if w.status == Work.Status.DRAFT:
            return bad("This song has not been sent to ZAMCOPS yet. Correct it on the song's page.", 409)
    already = cases.open_cases_on([w.pk]).filter(raised_by=request.user).first()
    if already:
        return bad(f"You already have an open case on this song: {already.reference}. Add to that case.", 409)
    if w.submitted_by_id == m.id and not d.get("claim_ids"):
        return bad("Pick the claims you disagree with.", 400)
    current = w.claims.filter(superseded_at__isnull=True).exclude(verification="REJECTED")
    ids = [int(i) for i in (d.getlist("claim_ids") if hasattr(d, "getlist") else d.get("claim_ids") or [])]
    claims = list(current.filter(pk__in=ids)) if ids else list(current.exclude(kind="ADMIN_MANDATE"))
    r = _guard(lambda: cases.open_dispute(w, request.user, d.get("reason", ""), claims=claims, proofs=_proofs(request), ground=str(d.get("ground") or "")))()
    if isinstance(r, Response):
        return r
    return Response(_dispute(r, True, user=request.user), status=201)


def _my_case(request, pk) -> Dispute:
    d = get_object_or_404(Dispute.objects.select_related("work", "contribution__party"), pk=pk)
    if not cases.member_in_case(d, _member(request)):
        raise Http404
    return d


@api_view(["GET", "POST"])
@permission_classes([IsActiveMember])
def my_dispute(request, pk):
    d = _my_case(request, pk)
    if request.method == "POST":
        r = _guard(lambda: cases.add_entry(d, request.user, DisputeEntry.Kind.STATEMENT, request.data.get("text", ""), _proofs(request)))()
        if isinstance(r, Response):
            return r
    return Response(_dispute(d, True, user=request.user))


@api_view(["POST"])
@permission_classes([IsActiveMember])
def my_dispute_withdraw(request, pk):
    d = _my_case(request, pk)
    r = _guard(lambda: cases.withdraw(d, request.user, request.data.get("note", "")))()
    if isinstance(r, Response):
        return r
    d.refresh_from_db()
    return Response(_dispute(d, True, user=request.user))


@api_view(["GET"])
@permission_classes([IsActiveMember])
def my_dispute_file(request, entry_id):
    e = get_object_or_404(DisputeEntry.objects.select_related("dispute__work"), pk=entry_id)
    if not cases.member_in_case(e.dispute, _member(request)):
        raise Http404
    return _send(request, e.file, e.dispute)


# ------------------------------------------------------------------ transfers (member)
def _transfer(t: PublisherTransfer, viewer: Member | None = None, staff=False):
    out = {"id": t.id, "reference": t.reference, "status": t.status, "status_label": t.get_status_display(), "effective_date": t.effective_date, "note": t.note,
           "from": {"name": t.from_publisher.display_name, "number": t.from_publisher.member_number}, "to": {"name": t.to_publisher.display_name, "number": t.to_publisher.member_number},
           "works": [{"id": w.id, "reference": w.reference, "title": w.title} for w in t.works.all()], "decision_note": t.decision_note, "created_at": t.created_at,
           "decided_at": t.decided_at, "claims_moved": t.claims_moved}
    if viewer:
        out["direction"] = "out" if t.from_publisher_id == viewer.pk else "in"
    if staff:
        out["agreement"] = f"/staff/transfers/{t.id}/agreement/"
        out["open_disputes"] = cases.open_cases_on(t.works.values("pk")).count()
    return out


@api_view(["GET", "POST"])
@permission_classes([IsActiveMember])
def my_transfers(request):
    m = _member(request)
    if not m.is_publisher:
        return bad("Transfers are for publishers.", 403)
    if request.method == "GET":
        qs = PublisherTransfer.objects.filter(Q(from_publisher=m) | Q(to_publisher=m)).select_related("from_publisher", "to_publisher").prefetch_related("works")
        return Response({"transfers": [_transfer(t, m) for t in qs],
                         "songs": [{"id": w.id, "reference": w.reference, "title": w.title, "status": w.status} for w in cases.transferable_works(m)]})
    d = request.data
    receiver = Member.objects.filter(member_number=str(d.get("to_member_number") or "").strip().upper()).first()
    if not receiver:
        return bad("No member has that number.", 404)
    ids = d.getlist("work_ids") if hasattr(d, "getlist") else d.get("work_ids") or []
    r = _guard(lambda: cases.request_transfer(m, receiver, ids, _date(d.get("effective_date"), "effective date"), request.FILES.get("agreement"), d.get("note", "")))()
    if isinstance(r, Response):
        return r
    return Response(_transfer(r, m), status=201)


@api_view(["GET"])
@permission_classes([IsActiveMember])
def publisher_search(request):
    q = (request.query_params.get("q") or "").strip()
    if len(q) < 3:
        return Response([])
    me = _member(request)
    qs = Member.objects.filter(category="PUBLISHER", status=Member.Status.ACTIVE).exclude(pk=me.pk).filter(
        Q(legal_name__icontains=q) | Q(stage_name__icontains=q) | Q(member_number__iexact=q))[:8]
    return Response([{"name": x.display_name, "member_number": x.member_number} for x in qs])


@api_view(["POST"])
@permission_classes([IsActiveMember])
def my_transfer_action(request, pk, action):
    m = _member(request)
    t = get_object_or_404(PublisherTransfer.objects.filter(Q(from_publisher=m) | Q(to_publisher=m)), pk=pk)
    fn = {"accept": lambda: cases.answer_transfer(t, m, True), "decline": lambda: cases.answer_transfer(t, m, False, request.data.get("note", "")),
          "cancel": lambda: cases.cancel_transfer(t, m)}.get(action)
    if not fn:
        return bad("Unknown action.", 404)
    r = _guard(fn)()
    if isinstance(r, Response):
        return r
    t.refresh_from_db()
    return Response(_transfer(t, m))


# ------------------------------------------------------------------ staff: disputes
STAFF_FILES = "/staff/disputes/files/"


LIVE_CASE = [Dispute.Status.OPEN, Dispute.Status.UNDER_REVIEW]


def _staff_case(request, d):
    """The general manager reads every case; deciding one stays with the repertoire and publisher officers."""
    return Response({**_dispute(d, True, STAFF_FILES), "can_decide": _can(request.user, REPERTOIRE, PUBLISHER), "can_open_work": can_open(request.user, "works")})


@staff_only(REPERTOIRE, PUBLISHER, GM)
def staff_disputes_summary(request):
    today = timezone.localdate()
    live = Dispute.objects.filter(status__in=LIVE_CASE)
    return Response({"open": live.count(), "late": live.filter(deadline__lt=today).count(), "no_evidence": live.exclude(entries__kind="EVIDENCE").count(),
                     "decided": Dispute.objects.filter(status=Dispute.Status.RESOLVED, decided_at__year=today.year).count()})


@staff_only(REPERTOIRE, PUBLISHER, GM)
def staff_disputes(request):
    qs = Dispute.objects.select_related("work").annotate(evidence_count=EVIDENCE)
    st = request.query_params.get("status", "OPEN")
    if st == "OPEN":
        qs = qs.filter(status__in=[Dispute.Status.OPEN, Dispute.Status.UNDER_REVIEW]).order_by("deadline", "id")
    elif st == "OVERDUE":
        qs = qs.filter(status__in=[Dispute.Status.OPEN, Dispute.Status.UNDER_REVIEW], deadline__lt=timezone.localdate()).order_by("deadline")
    elif st == "NO_EVIDENCE":
        qs = qs.filter(status__in=LIVE_CASE, evidence_count=0).order_by("deadline", "id")
    elif st != "ALL":
        qs = qs.filter(status=st)
    if q := request.query_params.get("q", "").strip():
        qs = qs.filter(Q(reference__icontains=q) | Q(work__reference__icontains=q) | Q(work__title__icontains=q))
    return _page(request, qs, lambda d: _dispute(d, base=STAFF_FILES))


@staff_only(REPERTOIRE, PUBLISHER, GM)
def staff_dispute(request, pk):
    d = get_object_or_404(Dispute.objects.select_related("work", "contribution__party"), pk=pk)
    if request.method == "POST":
        if not _can(request.user, REPERTOIRE, PUBLISHER):
            return bad("You can read this case. A repertoire or publisher officer writes in it and decides it.", 403)
        r = _guard(lambda: cases.add_entry(d, request.user, DisputeEntry.Kind.NOTE, request.data.get("text", ""), _proofs(request)))()
        if isinstance(r, Response):
            return r
    return _staff_case(request, d)


@staff_only(REPERTOIRE, PUBLISHER)
def staff_dispute_action(request, pk, action):
    d = get_object_or_404(Dispute, pk=pk)
    data = request.data
    ids = data.getlist("reject_claim_ids") if hasattr(data, "getlist") else data.get("reject_claim_ids") or []
    fn = {"review": lambda: cases.start_review(d, request.user),
          "extend": lambda: cases.extend_deadline(d, request.user, _date(data.get("deadline"), "new deadline"), data.get("reason", "")),
          "decide": lambda: cases.decide(d, request.user, data.get("outcome", ""), data.get("decision", ""), ids)}.get(action)
    if not fn:
        return bad("Unknown action.", 404)
    r = _guard(fn)()
    if isinstance(r, Response):
        return r
    d.refresh_from_db()
    return _staff_case(request, d)


@staff_only(REPERTOIRE, PUBLISHER, GM)
def staff_dispute_file(request, entry_id):
    e = get_object_or_404(DisputeEntry.objects.select_related("dispute"), pk=entry_id)
    return _send(request, e.file, e.dispute)


# ------------------------------------------------------------------ staff: transfers
@staff_only(PUBLISHER)
def staff_transfers(request):
    qs = PublisherTransfer.objects.select_related("from_publisher", "to_publisher").prefetch_related("works")
    st = request.query_params.get("status", "AWAITING_STAFF")
    if st != "ALL":
        qs = qs.filter(status=st)
    return _page(request, qs, lambda t: _transfer(t, staff=True))


@staff_only(PUBLISHER)
def staff_transfer_action(request, pk, action):
    t = get_object_or_404(PublisherTransfer, pk=pk)
    note = request.data.get("note", "")
    fn = {"approve": lambda: cases.approve_transfer(t, request.user, note), "reject": lambda: cases.reject_transfer(t, request.user, note)}.get(action)
    if not fn:
        return bad("Unknown action.", 404)
    r = _guard(fn)()
    if isinstance(r, Response):
        return r
    t.refresh_from_db()
    return Response(_transfer(t, staff=True))


@staff_only(PUBLISHER)
def staff_transfer_agreement(request, pk):
    t = get_object_or_404(PublisherTransfer, pk=pk)
    return _send(request, t.agreement, t)


# ------------------------------------------------------------------ staff: IPI on any party
@staff_only(REPERTOIRE, PUBLISHER, MEMBERSHIP)
def staff_party_ipi(request, pk):
    p = get_object_or_404(Party, pk=pk)
    if request.method == "GET":
        return Response({"id": p.id, "name": p.name, "ipi_number": p.ipi_number, "is_publisher": p.is_publisher})
    try:
        ipi = clean_ipi(str(request.data.get("ipi_number") or ""))
    except DjangoValidationError as e:
        return bad("; ".join(e.messages), 400)
    if ipi and Party.objects.filter(ipi_number=ipi).exclude(pk=p.pk).exists():
        other = Party.objects.filter(ipi_number=ipi).exclude(pk=p.pk).first()
        return bad(f"That IPI number already belongs to {other.name}. One IPI number is one person or company.", 409)
    old = p.ipi_number
    p.ipi_number = ipi
    p.save(update_fields=["ipi_number"])
    if p.member_id:
        p.member.ipi_number, p.member.ipi_issued_at, p.member.ipi_issued_by = ipi, timezone.now() if ipi else None, request.user if ipi else None
        p.member.save(update_fields=["ipi_number", "ipi_issued_at", "ipi_issued_by"])
    audit.log(request.user, "party.ipi", p, f"{p.name}: {old or '—'} → {ipi or '—'}", request)
    return Response({"id": p.id, "name": p.name, "ipi_number": p.ipi_number})


# ------------------------------------------------------------------ staff: estates
def _money(v):
    return f"{v:.2f}"


def _estate(e: Estate, detail=False):
    m = e.member
    out = {"id": e.id, "member": {"id": m.id, "name": m.legal_name, "number": m.member_number, "category": m.get_category_display()}, "date_of_death": e.date_of_death,
           "executor_name": e.executor_name, "executor_phone": e.executor_phone, "recorded_at": e.recorded_at, "rights_passed_at": e.rights_passed_at,
           "heirs_total": str(est.heirs_total(e)), "heir_count": e.heirs.count()}
    if detail:
        from apps.royalties import services as roy

        b = roy.balance(m)
        sug = est.suggested_amounts(e)
        party = getattr(m, "party", None)
        out.update({
            "notes": e.notes, "balance": {k: _money(v) for k, v in b.items()},
            "certificate": f"/staff/estates/{e.id}/file/certificate/", "letters": f"/staff/estates/{e.id}/file/letters/" if e.letters_of_administration else None,
            "heirs": [{"id": h.id, "name": h.name, "relationship": h.relationship, "share": str(h.share), "phone": h.phone, "email": h.email,
                       "proof": f"/staff/estates/{e.id}/file/heir-{h.id}/" if h.proof else None, "suggested": _money(sug.get(h.id, 0)),
                       "paid": _money(sum((p.amount for p in h.payouts.filter(status="PAID")), 0))} for h in e.heirs.all()],
            "claims_held": party.claims.filter(superseded_at__isnull=True).exclude(kind="ADMIN_MANDATE").exclude(verification="REJECTED").count() if party else 0,
            "payouts": [{"id": p.id, "heir": p.heir.name if p.heir_id else "(member)", "amount": _money(p.amount), "method": p.get_method_display(), "reference": p.reference,
                         "at": p.processed_at} for p in m.payout_requests.filter(status="PAID").select_related("heir").order_by("-processed_at")[:30]],
        })
    return out


@staff_only(MEMBERSHIP, PUBLISHER, FINANCE)
def staff_estates(request):
    if request.method == "GET":
        if q := request.query_params.get("find", "").strip():
            hits = Member.objects.exclude(status=Member.Status.DECEASED).filter(Q(legal_name__icontains=q) | Q(stage_name__icontains=q) | Q(member_number__iexact=q))[:8]
            return Response([{"id": x.id, "name": x.legal_name, "number": x.member_number, "status_label": x.get_status_display()} for x in hits])
        return _page(request, Estate.objects.select_related("member").order_by("-recorded_at"), _estate)
    if not has_staff_role(request.user, MEMBERSHIP, PUBLISHER):
        return bad("Your role does not include recording a death.", 403)
    d = request.data
    member = get_object_or_404(Member, pk=d.get("member_id"))
    r = _guard(lambda: est.record_death(member, request.user, date_of_death=_date(d.get("date_of_death"), "date of death"), certificate=request.FILES.get("certificate"),
                                        executor_name=d.get("executor_name", ""), executor_phone=d.get("executor_phone", ""), notes=d.get("notes", ""),
                                        letters=request.FILES.get("letters")))()
    if isinstance(r, Response):
        return r
    return Response(_estate(r, True), status=201)


@staff_only(MEMBERSHIP, PUBLISHER, FINANCE)
def staff_estate(request, pk):
    return Response(_estate(get_object_or_404(Estate.objects.select_related("member"), pk=pk), True))


@staff_only(MEMBERSHIP, PUBLISHER, FINANCE)
def staff_estate_action(request, pk, action):
    e = get_object_or_404(Estate.objects.select_related("member"), pk=pk)
    d, u = request.data, request.user
    if action == "pay_heir":
        if not has_staff_role(u, FINANCE):
            return bad("Only finance officers record payments.", 403)
        h = get_object_or_404(Heir, pk=d.get("heir_id"), estate=e)
        fn = lambda: est.pay_heir(h, u, amount=d.get("amount"), method=d.get("method", ""), account_name=d.get("account_name", ""),  # noqa: E731
                                  account_number=d.get("account_number", ""), bank_name=d.get("bank_name", ""), reference=d.get("reference", ""))
    else:
        if not has_staff_role(u, MEMBERSHIP, PUBLISHER):
            return bad("Your role does not include managing heirs.", 403)
        fn = {"add_heir": lambda: est.add_heir(e, u, name=d.get("name"), relationship=d.get("relationship"), share=d.get("share"), phone=d.get("phone", ""),
                                               email=d.get("email", ""), national_id_number=d.get("national_id_number", ""), proof=request.FILES.get("proof")),
              "remove_heir": lambda: est.remove_heir(get_object_or_404(Heir, pk=d.get("heir_id"), estate=e), u),
              "pass_rights": lambda: est.pass_rights(e, u)}.get(action)
    if not fn:
        return bad("Unknown action.", 404)
    r = _guard(fn)()
    if isinstance(r, Response):
        return r
    e.refresh_from_db()
    return Response(_estate(e, True))


@staff_only(MEMBERSHIP, PUBLISHER, FINANCE)
def staff_estate_file(request, pk, which):
    e = get_object_or_404(Estate, pk=pk)
    if which == "certificate":
        f = e.death_certificate
    elif which == "letters":
        f = e.letters_of_administration
    elif which.startswith("heir-") and which[5:].isdigit():
        f = get_object_or_404(Heir, pk=int(which[5:]), estate=e).proof
    else:
        raise Http404
    return _send(request, f, e.member)



# ------------------------------------------------------------------ staff: issue a member's IPI number
@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE)
def staff_member_ipi(request, pk):
    """ZAMCOPS issues IPI numbers. Any officer (or a super admin) records the number for a member;
    replacing one that was already issued needs a written reason."""
    from apps.zcore.models import Notification

    m = get_object_or_404(Member, pk=pk)
    if request.method == "GET":
        return Response({"ipi_number": m.ipi_number, "ipi_issued_at": m.ipi_issued_at})
    try:
        ipi = clean_ipi(str(request.data.get("ipi_number") or ""))
    except DjangoValidationError as e:
        return bad("; ".join(e.messages), 400)
    if not ipi:
        return bad("Enter the IPI number to issue.", 400)
    reason = str(request.data.get("reason") or "").strip()
    if m.ipi_number and m.ipi_number != ipi and not reason:
        return bad("This member already has an IPI number. Say why it is being replaced.", 409)
    party = svc.party_for_member(m)
    clash = Party.objects.filter(ipi_number=ipi).exclude(pk=party.pk).first() or Member.objects.filter(ipi_number=ipi).exclude(pk=m.pk).first()
    if clash:
        return bad(f"IPI {ipi} already belongs to {getattr(clash, 'name', None) or clash.legal_name}. One IPI number is one person or company.", 409)
    old = m.ipi_number
    m.ipi_number, m.ipi_issued_at, m.ipi_issued_by = ipi, timezone.now(), request.user
    m.save(update_fields=["ipi_number", "ipi_issued_at", "ipi_issued_by"])
    party.ipi_number = ipi
    party.save(update_fields=["ipi_number"])
    audit.log(request.user, "member.ipi_issue", m, f"{m.member_number or m.legal_name}: {old or '—'} → {ipi}" + (f" ({reason})" if reason else ""), request)
    Notification.objects.create(user=m.user, title="Your IPI number", body=f"ZAMCOPS has issued your IPI name number: {ipi}. It identifies you on every song, here and abroad.", url="/membership")
    return Response({"ipi_number": m.ipi_number, "ipi_issued_at": m.ipi_issued_at})

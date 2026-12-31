"""ZAMCOPS officer API. Every endpoint: signed-in staff user + an officer role + two-factor enabled.
It calls the same services the Django admin uses, so rules (e.g. a dispute blocks approval) are identical."""
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.memberships import details
from apps.memberships import services as ms
from apps.memberships.models import Member, MemberDocument, SongDiscount
from apps.memberships.normalize import normalize_name
from apps.payments import services as pay
from apps.payments import statements
from apps.payments.models import Payment
from apps.repertoire import credits
from apps.repertoire import iswc as iswc_mod
from apps.repertoire import services as svc
from apps.repertoire.models import CatalogueSubmission, ISWCRecord, RightsClaim, Work
from apps.zcore import audit
from apps.zcore.access import PAGES, can_open
from apps.zcore.models import AuditLog
from apps.zcore.roles import ROLE_LABELS, role_names

from .permissions import has_staff_role, work_scope
from .views import bad, work_dict

MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE, DISTRIBUTION, GM = "MEMBERSHIP_OFFICER", "PUBLISHER_OFFICER", "REPERTOIRE_OFFICER", "FINANCE_OFFICER", "DISTRIBUTION_OFFICER", "GENERAL_MANAGER"


def staff_only(*roles):
    """Staff with one of `roles` (SUPER_ADMIN always passes) and two-factor enabled. Empty roles = super admin only."""

    def deco(view):
        @api_view(["GET", "POST"])
        @permission_classes([IsAuthenticated])
        @wraps(view)
        def wrapped(request, *a, **kw):
            u = request.user
            if not u.is_staff:
                return bad("This area is for ZAMCOPS staff.", 403)
            if not role_names(u):
                return bad("Your account has no role yet, so no page is open to you. Ask a super administrator to choose your role under Users.", 403)
            if not has_staff_role(u, *roles):
                return bad("Your role does not include this area.", 403)
            if not u.is_2fa_enabled:
                return Response({"detail": "Turn on two-factor sign-in to use the staff console.", "code": "2fa_required"}, status=403)
            return view(request, *a, **kw)

        return wrapped

    return deco


def _can(user, *roles):
    return has_staff_role(user, *roles)


def _member_scope(user):
    """Which member categories this officer may review."""
    names = set(role_names(user))
    if "SUPER_ADMIN" in names or {MEMBERSHIP, PUBLISHER} <= names:
        return Q()
    if PUBLISHER in names:
        return Q(category="PUBLISHER")
    if MEMBERSHIP in names:
        return ~Q(category="PUBLISHER")
    return Q(pk__in=[])


_work_scope = work_scope


def _page(request, qs, mapper, size=30):
    page = max(int(request.query_params.get("page", 1) or 1), 1)
    total = qs.count()
    rows = qs[(page - 1) * size: page * size]
    return Response({"total": total, "page": page, "pages": max((total + size - 1) // size, 1), "results": [mapper(x) for x in rows]})


# ------------------------------------------------------------------ who am I / overview
@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def staff_me(request):
    u = request.user
    if not u.is_staff:
        return bad("This area is for ZAMCOPS staff.", 403)
    if request.method == "PATCH":
        before = u.shown_name
        try:
            u.set_name(request.data.get("name"))
        except ValueError as e:
            return bad(str(e))
        u.save(update_fields=["first_name", "last_name"])
        audit.log(u, "user.set_name", u, f"Changed their name from {before} to {u.shown_name}", request)
    names = role_names(u)
    return Response({"name": u.shown_name, "email": u.email, "roles": [{"code": n, "label": ROLE_LABELS.get(n, n)} for n in names],
                     "two_factor": u.is_2fa_enabled,
                     "areas": {**{page: can_open(u, page) for page in PAGES}, **{page: bool(u.is_superuser) for page in ("audit", "users", "signatures")},
                               "wipo_names": can_open(u, "wipo") and _can(u, MEMBERSHIP, PUBLISHER, REPERTOIRE), "wipo_claims": can_open(u, "wipo") and _can(u, FINANCE),
                               "estate_manage": can_open(u, "estates") and _can(u, MEMBERSHIP, PUBLISHER), "estate_pay": can_open(u, "estates") and _can(u, FINANCE)}})


# each figure on the overview, and the page it belongs to
FIGURES = {"applications_waiting": "applications", "imports_ready_to_activate": "members", "works_waiting": "works", "works_disputed": "works", "disputes_open": "disputes",
           "disputes_overdue": "disputes", "transfers_waiting": "transfers", "iswc_requests": "iswc", "catalogues_waiting": "catalogues", "payments_pending": "payments",
           "payments_failed": "payments", "payouts_waiting": "pay_members", "changes_asked": "wipo", "shares_late": "wipo"}


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE, DISTRIBUTION)
def overview(request):
    u = request.user
    out = {}
    if _can(u, MEMBERSHIP, PUBLISHER):
        out["applications_waiting"] = Member.objects.filter(_member_scope(u), status="SUBMITTED").count()
        out["imports_ready_to_activate"] = Member.objects.filter(_member_scope(u), legacy_import=True, status="PENDING_PAYMENT", payments__purpose="ACTIVATION",
                                                                 payments__status__in=["SUCCEEDED", "PARTIALLY_REFUNDED"]).distinct().count()
    if _can(u, REPERTOIRE, PUBLISHER):
        sc = _work_scope(u)
        out["works_waiting"] = Work.objects.filter(sc, status="SUBMITTED").count()
        out["works_disputed"] = Work.objects.filter(sc, status="SUBMITTED", claims__verification="DISPUTED", claims__superseded_at__isnull=True).distinct().count()
    if _can(u, REPERTOIRE, PUBLISHER, GM):
        from django.utils import timezone

        from apps.repertoire.models import Dispute
        live = Dispute.objects.filter(status__in=["OPEN", "UNDER_REVIEW"])
        out["disputes_open"] = live.count()
        out["disputes_overdue"] = live.filter(deadline__lt=timezone.localdate()).count()
    if _can(u, MEMBERSHIP, PUBLISHER, REPERTOIRE):
        from .wipo import asked_for, late_shares
        out["changes_asked"], out["shares_late"] = asked_for(u).count(), late_shares(u).count()
    if _can(u, PUBLISHER):
        from apps.repertoire.models import PublisherTransfer
        out["transfers_waiting"] = PublisherTransfer.objects.filter(status="AWAITING_STAFF").count()
    if _can(u, REPERTOIRE, PUBLISHER):
        out["iswc_requests"] = ISWCRecord.objects.filter(_work_scope(u, "work__"), state="PENDING").count()
    if _can(u, PUBLISHER):
        out["catalogues_waiting"] = CatalogueSubmission.objects.filter(works__status="SUBMITTED").distinct().count()
    if _can(u, FINANCE):
        out["payments_pending"] = Payment.objects.filter(status="PENDING").count()
        out["payments_failed"] = Payment.objects.filter(status="FAILED").count()
    if _can(u, DISTRIBUTION, FINANCE):
        from apps.royalties.models import PayoutRequest
        out["payouts_waiting"] = PayoutRequest.objects.filter(status="REQUESTED").count()
    return Response({k: n for k, n in out.items() if can_open(u, FIGURES[k])})


@staff_only(MEMBERSHIP, PUBLISHER, REPERTOIRE, FINANCE, DISTRIBUTION)
def overview_pulse(request):
    """The rest of the overview: how things are growing, how long the oldest item has waited, and for a super administrator the latest activity."""
    from django.db.models import Min

    from apps.payments import growth
    from apps.repertoire.models import Dispute, PublisherTransfer
    from apps.royalties.models import PayoutRequest

    u = request.user
    out, oldest = {}, {}

    def first(key, qs, field):
        oldest[key] = qs.aggregate(t=Min(field))["t"]

    if can_open(u, "payments"):
        out["money"] = growth.money("in", 6)
        first("payments_pending", Payment.objects.filter(status="PENDING"), "created_at")
    if can_open(u, "pay_members"):
        first("payouts_waiting", PayoutRequest.objects.filter(status="REQUESTED"), "requested_at")
    if can_open(u, "applications"):
        mine = Member.objects.filter(_member_scope(u))
        out["members"] = growth.counted(mine, "confirmed_at", 6)
        first("applications_waiting", mine.filter(status="SUBMITTED"), "submitted_at")
    if can_open(u, "works"):
        works = Work.objects.filter(_work_scope(u))
        out["works"] = growth.counted(works, "submitted_at", 6)
        first("works_waiting", works.filter(status="SUBMITTED"), "submitted_at")
    if can_open(u, "disputes"):
        first("disputes_open", Dispute.objects.filter(status__in=["OPEN", "UNDER_REVIEW"]), "created_at")
    if can_open(u, "iswc"):
        first("iswc_requests", ISWCRecord.objects.filter(_work_scope(u, "work__"), state="PENDING"), "requested_at")
    if can_open(u, "transfers"):
        first("transfers_waiting", PublisherTransfer.objects.filter(status="AWAITING_STAFF"), "created_at")
    if can_open(u, "wipo") and _can(u, MEMBERSHIP, PUBLISHER, REPERTOIRE):
        from .wipo import asked_for
        first("changes_asked", asked_for(u), "raised_at")
    if u.is_superuser:
        out["activity"] = [{"id": a.id, "at": a.created_at, "actor": a.actor_label or "The portal", "summary": a.summary or a.action} for a in AuditLog.objects.all()[:6]]
    return Response({**out, "oldest": {k: t for k, t in oldest.items() if t}})


# ------------------------------------------------------------------ applications
def _app_row(m: Member):
    return {"id": m.id, "name": m.legal_name, "category": m.category, "category_label": m.get_category_display(), "status": m.status, "status_label": m.standing, "works_waiting": m.submitted_works.filter(status="SUBMITTED").count(),
            "email": m.email, "phone": m.phone, "registered_on": m.registered_on, "duplicate": bool(ms.find_duplicates(m).exists()) if m.status == "SUBMITTED" else False,
            "member_number": m.member_number, "docs_unchecked": m.documents.filter(review="PENDING").count()}


@staff_only(MEMBERSHIP, PUBLISHER)
def applications(request):
    qs = Member.objects.filter(_member_scope(request.user)).exclude(status="DRAFT")
    st = request.query_params.get("status", "SUBMITTED")
    if st != "ALL":
        qs = qs.filter(status=st)
    if q := request.query_params.get("q", "").strip():
        qs = qs.filter(Q(legal_name__icontains=q) | Q(member_number__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q))
    return _page(request, qs.order_by("-id"), _app_row)


def _wipo_summary(m: Member) -> dict:
    from django.db.models import Sum

    from apps.wipo.models import StatementLine, WipoName
    from apps.wipo.services import works_of

    names = list(WipoName.objects.filter(member=m, match=WipoName.Match.CONFIRMED).values_list("name", "first_name", "ipi"))
    agg = StatementLine.objects.filter(wipo_name__member=m, wipo_name__match=WipoName.Match.CONFIRMED).aggregate(t=Sum("amount"), n=Count("id"),
                                                                                                                open=Count("id", filter=Q(state="OPEN")), claimed=Count("id", filter=Q(state="CLAIMED")))
    return {"linked": bool(names), "works": works_of([m.pk]).get(m.pk, 0), "names": [" ".join(p for p in [f, n] if p) + (f" (IPI {i})" if i else "") for n, f, i in names],
            "lines": agg["n"], "total": f"{agg['t'] or 0:.2f}", "open": agg["open"], "claimed": agg["claimed"]}


def _sources(user, m: Member) -> dict | None:
    """The member's details side by side. An officer whose WIPO Connect or KYC page is closed does not get that column."""
    from apps.wipo.kyc import compare

    out = compare(m)
    if out:
        out["wipo"], out["kyc"] = can_open(user, "wipo"), can_open(user, "kyc")
        for r in out["rows"]:
            for part in ("wipo", "kyc"):
                if not out[part]:
                    r[part], r["differ"] = "", False
    return out if out and (out["wipo"] or out["kyc"]) else None


def _get_member(request, pk) -> Member:
    return get_object_or_404(Member.objects.filter(_member_scope(request.user)), pk=pk)


@staff_only(MEMBERSHIP, PUBLISHER)
def application_detail(request, pk):
    from apps.wipo.services import joined_on, joined_wrong

    m = _get_member(request, pk)
    audit.log(request.user, "member.view", m, m.legal_name, request)
    fields = ["legal_name", "stage_name", "email", "phone", "physical_address", "postal_address", "nationality", "date_of_birth", "national_id_type", "national_id_number",
              "ipi_number", "biography", "author_category", "contribution_notes", "registration_number", "contact_person", "publisher_identifier", "rejection_reason"]
    d = {**_app_row(m), **{f: getattr(m, f) for f in fields}, "expires_on": m.expires_on, "joined_on": joined_on([m]).get(m.pk), "joined_wrong": joined_wrong(m), "has_photo": bool(m.photo), "has_signature": bool(m.signature), "missing": ms.missing_fields(m) if m.status in {"DRAFT", "PENDING_PAYMENT"} else [],
         "documents": [{"id": x.id, "type": x.doc_type, "type_label": x.get_doc_type_display(), "review": x.review, "uploaded_at": x.uploaded_at} for x in m.documents.all()],
         "representatives": [{"name": r.full_name, "position": r.position, "phone": r.phone} for r in m.representatives.all()],
         "payments": [{"reference": p.reference, "purpose": p.get_purpose_display(), "amount": str(p.amount), "status": p.status, "status_label": p.get_status_display()} for p in m.payments.all()],
         "possible_duplicates": [{"id": x.id, "name": x.legal_name, "member_number": x.member_number, "status": x.get_status_display()} for x in ms.find_duplicates(m)[:5]],
         "needs_id_back": m.needs_id_back, "can_activate": ms.ready_to_activate(m), "fee_paid": bool(m.fee_paid_at),
         "works_to_review": [{"id": w.id, "title": w.title, "reference": w.reference} for w in Work.objects.filter(_work_scope(request.user), submitted_by=m, status="SUBMITTED").order_by("submitted_at", "id")[:10]] if can_open(request.user, "works") else [],
         "still_needed": [details.LABELS[k] for k in details.still_needed(m)] if m.status == "ACTIVE" else [],
         "works_count": m.submitted_works.count(), "can_issue_ipi": bool(m.ipi_number) or svc.has_approved_work(m), "wipo": _wipo_summary(m), "sources": _sources(request.user, m)}
    return Response(d)


@staff_only(MEMBERSHIP, PUBLISHER)
def application_action(request, pk, action):
    m = _get_member(request, pk)
    try:
        if action == "reject":  # there is no approve: the first approved work gives the membership
            ms.reject(m, request.user, request.data.get("reason", ""), request)
        elif action == "reopen":
            ms.reopen(m, request.user, request)
        elif action == "ask-id-back":
            ms.ask_for_id_back(m, request.user, request)
        elif action == "ask-details":
            details.ask(m, request.user, request)
        else:
            return bad("Unknown action.", 404)
    except ms.MembershipError as e:
        return bad(str(e), 409)
    m.refresh_from_db()
    return Response(_app_row(m))


@staff_only(MEMBERSHIP, PUBLISHER)
@transaction.atomic
def member_name(request, pk):
    """Correct a member's name after they can no longer edit it. It prints on their card and certificates, so it needs a reason and they are told."""
    from apps.zcore.models import Notification

    if request.method != "POST":
        return bad("Use POST.", 405)
    _get_member(request, pk)
    m = Member.objects.select_for_update().get(pk=pk)
    legal = " ".join(str(request.data.get("legal_name") or "").split())
    stage = " ".join(str(request.data.get("stage_name") or "").split())
    reason = str(request.data.get("reason") or "").strip()
    if not any(c.isalpha() for c in legal) or len(legal) > 200 or len(stage) > 200:
        return bad("Write the member's legal name, as on their ID.")
    if not reason:
        return bad("Say why the name is being corrected.")
    if (legal, stage) == (m.legal_name, m.stage_name):
        return bad("That is already the name we have.", 409)
    old, old_stage = m.legal_name, m.stage_name
    m.legal_name, m.stage_name = legal, stage
    m.save(update_fields=["legal_name", "stage_name", "name_key"])
    party = svc.party_for_member(m)
    if party.name != legal:
        party.name = legal
        party.save()
    changes = [f"{a or 'none'} → {b or 'none'}" for a, b in ((old, legal), (old_stage, stage)) if a != b]
    audit.log(request.user, "member.set_name", m, f"{m.member_number or 'Member'}: {'; '.join(changes)} ({reason})", request)
    Notification.objects.create(user=m.user, title="Your name was corrected", body=f"ZAMCOPS now has your name as {legal}{f', stage name {stage}' if stage else ''}. If this is wrong, contact ZAMCOPS at once.", url="/membership")
    return Response({"legal_name": legal, "stage_name": stage})


@staff_only(MEMBERSHIP, PUBLISHER)
def document_review(request, pk):
    from apps.zcore.models import Notification

    d = get_object_or_404(MemberDocument.objects.select_related("member"), pk=pk)
    _get_member(request, d.member_id)
    r = request.data.get("review")
    if r not in {"VERIFIED", "REJECTED", "PENDING"}:
        return bad("review must be VERIFIED, REJECTED or PENDING.")
    d.review = r
    d.save(update_fields=["review"])
    if r == "REJECTED":
        Notification.objects.create(user=d.member.user, title="A document needs replacing", body=f"ZAMCOPS could not accept your {d.get_doc_type_display()}. Add a new one under My Membership.")
    audit.log(request.user, "member_document.review", d, f"{d.get_doc_type_display()}: {r}", request)
    return Response({"id": d.id, "review": d.review})


@staff_only(MEMBERSHIP, PUBLISHER)
def document_delete(request, pk):
    """Take away a wrong or unreadable document so the member can add a new one. A verified one stays."""
    from apps.zcore.models import Notification

    if request.method != "POST":
        return bad("POST only.", 405)
    d = get_object_or_404(MemberDocument.objects.select_related("member"), pk=pk)
    _get_member(request, d.member_id)
    if d.review == "VERIFIED":
        return bad("This document is verified. It cannot be deleted.", 409)
    label, member, stored = d.get_doc_type_display(), d.member, d.file
    audit.log(request.user, "member_document.delete", member, f"Deleted: {label} (document {d.pk})", request)
    d.delete()
    stored.delete(save=False)
    Notification.objects.create(user=member.user, title="A document was removed", body=f"ZAMCOPS removed your {label}. Add a new one under My Membership.")
    return Response({"deleted": True})


# ------------------------------------------------------------------ works
def _work_row(w: Work):
    disputed = w.claims.filter(verification="DISPUTED", superseded_at__isnull=True).exists()
    return {"id": w.id, "reference": w.reference, "title": w.title, "status": w.status, "status_label": w.get_status_display(), "submitted_by": w.submitted_by.display_name,
            "submitted_at": w.submitted_at, "duplicate": bool(w.duplicate_flag), "disputed": disputed, "has_artwork": w.has_front, "album": w.album.title if w.album_id else None,
            "ownership": svc.reconcile(w)["status"], "catalogue": w.catalogue.name if w.catalogue_id else None}


@staff_only(REPERTOIRE, PUBLISHER)
def works(request):
    qs = Work.objects.select_related("submitted_by", "catalogue").filter(_work_scope(request.user))
    st = request.query_params.get("status", "SUBMITTED")
    if st != "ALL":
        qs = qs.filter(status=st)
    if q := request.query_params.get("q", "").strip():
        qs = qs.filter(Q(title__icontains=q) | Q(reference__icontains=q) | Q(contributions__party__name__icontains=q)).distinct()
    return _page(request, qs.order_by("submitted_at", "id") if st == "SUBMITTED" else qs.order_by("-id"), _work_row)


@staff_only(REPERTOIRE, PUBLISHER)
def work_detail(request, pk):
    w = get_object_or_404(Work.objects.select_related("submitted_by", "iswc").filter(_work_scope(request.user)), pk=pk)
    d = work_dict(w, True)
    d.pop("editable", None)
    for row, c in zip(d["contributions"], w.contributions.select_related("party__member"), strict=True):
        m = c.party.member
        row["ipi"] = c.party.ipi_number or (m.ipi_number if m else "")
    d["documents"] = [{"id": x.id, "doc_type": x.doc_type, "label": x.get_doc_type_display(), "description": x.description, "uploaded_at": x.uploaded_at} for x in w.documents.all()]
    d["recordings"] = [{"id": x.id, "format": x.format} for x in w.recordings.all()]
    d["album_receipt"] = bool(w.album_id and w.album.receipt)
    d["release"] = _release(w.album) if w.album_id else None
    d["listen_url"], d["credits"] = w.listen_url, credits.for_officer(w)
    d["submitted_by_name"] = w.submitted_by.display_name
    d["submitted_by_number"] = w.submitted_by.member_number
    d["gives_membership"] = w.submitted_by.is_applicant
    d["sent_back"] = w.submitted_by.status == "REJECTED"
    d["override_note"] = w.ownership_override_note
    ipis = dict(w.claims.values_list("holder_id", "holder__ipi_number"))
    d["claims"] = [{**c, "history": False, "holder_ipi": ipis.get(c["holder_id"], "")} for c in d["claims"]]
    d["superseded"] = [{"holder": c.holder.name, "kind": c.get_kind_display(), "percentage": str(c.percentage), "verification": c.verification} for c in w.claims.filter(superseded_at__isnull=False)]
    audit.log(request.user, "work.view", w, w.reference, request)
    return Response(d)


def _release(a) -> dict:
    """What an officer needs to hear a release and check its songs. The same link sent by someone else is worth a look."""
    from django.db.models import Q as Any

    from apps.repertoire.models import Album

    same = Any(link_key=a.link_key) if a.link_key else Any(pk__in=[])
    if a.release_key:
        same |= Any(release_key=a.release_key)
    others = Album.objects.filter(same, submitted_at__isnull=False).exclude(pk=a.pk).select_related("member")[:5]
    if a.is_profile:  # a member may send the rest of their own profile later
        others = [o for o in others if o.member_id != a.member_id]
    names = {normalize_name(a.member.legal_name), normalize_name(a.member.stage_name)}
    return {"id": a.id, "profile": a.is_profile, "other_name": a.is_profile and normalize_name(a.artist) not in names, "artist": a.artist, "release_url": a.release_url, "audio_url": a.audio_url, "songs_sent": a.tracks.count(), "songs_listed": a.songs_listed,
            "songs_counted": a.songs_counted, "songs_missing": a.songs_missing, "audio_asked_at": a.audio_asked_at,
            "songs": [{"id": t.id, "title": t.title, "status": t.status, "status_label": t.get_status_display()} for t in a.tracks.exclude(status="DRAFT").order_by("id")],
            "also_sent_by": [{"member": o.member.display_name, "reference": o.reference, "mine": o.member_id == a.member_id} for o in others]}


@staff_only(REPERTOIRE, PUBLISHER)
def work_album(request, pk):
    """action=count with songs: the full number found on the release. action=audio: ask the member for the recordings."""
    w = get_object_or_404(Work.objects.filter(_work_scope(request.user)).select_related("album"), pk=pk, album__isnull=False)
    if request.method != "POST":
        return bad("Send this as a POST.", 405)
    try:
        if request.data.get("action") == "count":
            n = str(request.data.get("songs") or "")
            if not n.isdigit():
                return bad("Enter how many songs are on the release.")
            svc.count_songs(w.album, request.user, int(n), request)
        elif request.data.get("action") == "audio":
            svc.ask_for_audio(w.album, request.user, request)
        else:
            return bad("Unknown action.", 404)
    except svc.RepertoireError as e:
        return bad(str(e), 409)
    return Response(_release(w.album))


@staff_only(REPERTOIRE, PUBLISHER)
def work_action(request, pk, action):
    w = get_object_or_404(Work.objects.filter(_work_scope(request.user)), pk=pk)
    was_applicant = w.submitted_by.is_applicant
    try:
        if action == "approve":
            svc.approve_work(w, request.user, request.data.get("note", ""), request)
        elif action == "reject":
            svc.reject_work(w, request.user, request.data.get("reason", ""), request)
        else:
            return bad("Unknown action.", 404)
    except svc.RepertoireError as e:
        return bad(str(e), 409)
    w.refresh_from_db()
    number = w.submitted_by.member_number if was_applicant and w.submitted_by.is_member else None
    return Response({**_work_row(w), "membership_given": number})


@staff_only(REPERTOIRE, PUBLISHER)
def claim_action(request, pk, action):
    c = get_object_or_404(RightsClaim.objects.filter(_work_scope(request.user, "work__")), pk=pk)
    note = request.data.get("note", "")
    try:
        {"verify": lambda: svc.verify_claim(c, request.user, request),
         "dispute": lambda: svc.dispute_claim(c, request.user, note, request),
         "reject": lambda: svc.reject_claim(c, request.user, note, request),
         "resolve": lambda: svc.resolve_dispute(c, request.user, note, request)}[action]()
    except KeyError:
        return bad("Unknown action.", 404)
    except svc.RepertoireError as e:
        return bad(str(e), 409)
    c.refresh_from_db()
    return Response({"id": c.id, "verification": c.verification})


# ------------------------------------------------------------------ ISWC
@staff_only(REPERTOIRE, PUBLISHER)
def iswc_queue(request):
    st = request.query_params.get("state", "PENDING")
    qs = ISWCRecord.objects.select_related("work", "work__submitted_by").filter(_work_scope(request.user, "work__"))
    if st != "ALL":
        qs = qs.filter(state=st)
    return _page(request, qs.order_by("requested_at", "id"), lambda r: {
        "id": r.id, "work_id": r.work_id, "reference": r.work.reference, "title": r.work.title, "state": r.state, "state_label": r.get_state_display(), "iswc": r.iswc,
        "requested_at": r.requested_at, "submitted_by": r.work.submitted_by.display_name, "duplicate": r.duplicate_flag,
        "payload": iswc_mod.request_payload(r.work) if r.state == "PENDING" else None})


@staff_only(REPERTOIRE, PUBLISHER)
def iswc_action(request, pk, action):
    r = get_object_or_404(ISWCRecord.objects.filter(_work_scope(request.user, "work__")), pk=pk)
    try:
        if action == "assign":
            iswc_mod.record_assigned(r, request.data.get("number", ""), request.user, request.data.get("agency_reference", ""), request)
        elif action == "reject":
            iswc_mod.record_rejected(r, request.data.get("reason", ""), request.user, request)
        else:
            return bad("Unknown action.", 404)
    except iswc_mod.ISWCError as e:
        return bad(str(e), 409)
    r.refresh_from_db()
    return Response({"id": r.id, "state": r.state, "iswc": r.iswc})


# ------------------------------------------------------------------ payments (finance)
def _pay_row(p: Payment):
    return {"reference": p.reference, "member": p.member.display_name, "member_number": p.member.member_number, "purpose": p.get_purpose_display(), "amount": str(p.amount),
            "currency": p.currency, "status": p.status, "status_label": p.get_status_display(), "created_at": p.created_at, "verified_at": p.verified_at,
            "receipt": p.receipt.number if hasattr(p, "receipt") else None, "refundable": str(p.refundable), "failure_reason": p.failure_reason}


@staff_only(FINANCE)
def payments(request):
    qs = Payment.objects.select_related("member")
    if st := request.query_params.get("status"):
        qs = qs.filter(status=st)
    if q := request.query_params.get("q", "").strip():
        qs = qs.filter(Q(reference__icontains=q) | Q(member__legal_name__icontains=q) | Q(member__member_number__icontains=q))
    return _page(request, qs.order_by("-created_at"), _pay_row)


@staff_only(FINANCE)
def payment_action(request, reference, action):
    p = get_object_or_404(Payment, reference=reference)
    try:
        if action == "verify":
            p = pay.verify_and_confirm(p, actor=request.user) if p.status in {"PENDING", "FAILED"} else p
        elif action == "refund":
            try:
                amt = Decimal(str(request.data.get("amount", "")))
            except InvalidOperation:
                return bad("Enter the amount to refund.")
            pay.record_refund(p, amt, request.data.get("reason", ""), request.user, request.data.get("external_reference", ""))
            p.refresh_from_db()
        else:
            return bad("Unknown action.", 404)
    except pay.PaymentError as e:
        return bad(str(e), 409)
    return Response(_pay_row(p))


@staff_only()  # super admin only: private to ZAMCOPS management
def service_fees(request):
    """The month's service fee statement. POST records that ZAMCOPS has paid it."""
    try:
        month = statements.parse_month(request.data.get("month") if request.method == "POST" else request.query_params.get("month"))
        if request.method == "POST":
            statements.settle(month, request.data.get("reference"), request.user, request)
    except pay.PaymentError as e:
        return bad(str(e), 409)
    return Response(statements.statement(month))


@staff_only()
def song_discounts(request):
    """Money off for whole profiles. POST replaces the list: {rules: [{min_songs, percent}]}. An empty list turns it off."""
    if request.method == "POST":
        rules = {}
        try:
            for r in request.data.get("rules") or []:
                n, p = int(str(r.get("min_songs"))), Decimal(str(r.get("percent"))).quantize(Decimal("0.1"))
                if not 2 <= n <= 200 or not 1 <= p <= 90 or n in rules:
                    raise ValueError
                rules[n] = p
        except (ValueError, ArithmeticError, AttributeError, TypeError):
            return bad("Give each discount its own number of songs, from 2 to 200, and a percentage from 1 to 90.")
        if len(rules) > 5:
            return bad("Use at most 5 discounts.")
        with transaction.atomic():
            SongDiscount.objects.all().delete()
            SongDiscount.objects.bulk_create(SongDiscount(min_songs=n, percent=p) for n, p in sorted(rules.items()))
            audit.log(request.user, "discount.set", None, ", ".join(f"{p}% from {n} songs" for n, p in sorted(rules.items())) or "No discount", request)
    return Response([{"min_songs": d.min_songs, "percent": f"{d.percent.normalize():f}"} for d in SongDiscount.objects.all()])


@staff_only()
def service_fees_csv(request):
    import csv

    from django.http import HttpResponse

    try:
        month = statements.parse_month(request.query_params.get("month"))
    except pay.PaymentError as e:
        return bad(str(e), 409)
    r = HttpResponse(content_type="text/csv")
    r["Content-Disposition"] = f'attachment; filename="service-fees-{month:%Y-%m}.csv"'
    out = csv.writer(r)
    out.writerow(["date", "payment_reference", "member_number", "payment_for", "years", "member_paid", "service_fee", "moved_on", "move_reference"])
    for sign, at, qs in zip((1, -1), ("accrued_at", "reversed_at"), statements.entries(month)):
        for e in qs.order_by(at):
            p = e.payment
            out.writerow([getattr(e, at).astimezone(statements.LUSAKA).date(), p.reference, e.member.member_number or "", p.get_purpose_display() + (" (refunded)" if sign < 0 else ""), p.years, p.amount * sign, e.amount * sign, e.moved_at.astimezone(statements.LUSAKA).date() if e.moved_at and sign > 0 else "", e.move_reference if sign > 0 else ""])
    for b in statements.runs(month).order_by("finished_at"):
        paid = b.items.filter(state="PAID")
        out.writerow([b.finished_at.astimezone(statements.LUSAKA).date(), f"Payment run {b.pk}", "", f"Paying {paid.count()} members in bulk", "", "", b.service_fee, b.moved_at.astimezone(statements.LUSAKA).date() if b.moved_at else "", b.move_reference])
    audit.log(request.user, "servicefee.export", None, f"{month:%Y-%m}", request)
    return r


# ------------------------------------------------------------------ audit (super admin only)
@staff_only()
def audit_log(request):
    qs = AuditLog.objects.all()
    if a := request.query_params.get("action"):
        qs = qs.filter(action__startswith=a)
    if q := request.query_params.get("q", "").strip():
        qs = qs.filter(Q(summary__icontains=q) | Q(actor_label__icontains=q) | Q(object_id__icontains=q))
    return _page(request, qs, lambda a: {"id": a.id, "at": a.created_at, "actor": a.actor_label or "system", "action": a.action, "object": f"{a.object_type} {a.object_id}".strip(), "summary": a.summary}, size=50)


# ------------------------------------------------------------------ exports and publisher catalogues
EXPORT_COLUMNS = ["reference", "album", "title", "alternative_titles", "type", "language", "status", "ownership", "writers_and_shares", "publishers", "iswc", "isrc", "submitted_by", "member_number", "catalogue", "submitted_at"]


def _export_rows(qs):
    for w in qs.select_related("submitted_by", "catalogue", "iswc", "album").prefetch_related("alt_titles", "contributions__party"):
        shares = {}
        for k in w.claims.filter(kind="COPYRIGHT_OWNERSHIP", superseded_at__isnull=True).select_related("holder"):
            shares[k.holder.name] = shares.get(k.holder.name, Decimal("0")) + k.percentage
        yield [w.reference, w.album.title if w.album_id else "", w.title, " | ".join(a.title for a in w.alt_titles.all()), w.work_type, w.language, w.status, svc.reconcile(w)["status"],
               " | ".join(f"{c.party.name}{' [IPI ' + c.party.ipi_number + ']' if c.party.ipi_number else ''} ({c.get_role_display()}) {shares.get(c.party.name, 0)}%" for c in w.contributions.all()),
               " | ".join(f"{k.holder.name}{' [IPI ' + k.holder.ipi_number + ']' if k.holder.ipi_number else ''} {k.percentage}%{' (admin)' if k.kind == 'ADMIN_MANDATE' else ''}"
                          for k in w.claims.filter(kind__in=["PUBLISHER_OWNERSHIP", "ADMIN_MANDATE"], superseded_at__isnull=True).exclude(verification="REJECTED").select_related("holder")),
               w.iswc.iswc if getattr(w, "iswc", None) else "", " | ".join(r.isrc for r in w.isrc_recordings.all()), w.submitted_by.display_name, w.submitted_by.member_number or "", w.catalogue.name if w.catalogue_id else "",
               w.submitted_at.date().isoformat() if w.submitted_at else ""]


def _csv_response(name, qs, request, what):
    import csv

    from django.http import HttpResponse

    r = HttpResponse(content_type="text/csv")
    r["Content-Disposition"] = f'attachment; filename="{name}"'
    out = csv.writer(r)
    out.writerow(EXPORT_COLUMNS)
    n = 0
    for row in _export_rows(qs):
        out.writerow(row)
        n += 1
    audit.log(request.user, "work.export", None, f"{what}: {n} works", request)
    return r


def _status_filter(qs, request):
    st = request.query_params.get("status", "ALL")
    return qs if st == "ALL" else qs.filter(status=st)


@staff_only(REPERTOIRE, PUBLISHER)
def works_export(request):
    qs = _status_filter(Work.objects.filter(_work_scope(request.user)), request).order_by("id")
    return _csv_response("zamcops-works.csv", qs, request, f"works {request.query_params.get('status', 'ALL')}")


@staff_only(PUBLISHER)
def catalogues(request):
    qs = CatalogueSubmission.objects.select_related("publisher").order_by("-submitted_at", "-id")
    if st := request.query_params.get("status"):
        qs = qs.filter(status=st)
    if q := request.query_params.get("q", "").strip():
        qs = qs.filter(Q(name__icontains=q) | Q(publisher__legal_name__icontains=q) | Q(publisher__member_number__icontains=q))

    def row(c):
        counts = {r["status"]: r["n"] for r in c.works.values("status").annotate(n=Count("id"))}
        return {"id": c.id, "name": c.name, "publisher": c.publisher.display_name, "publisher_number": c.publisher.member_number, "status": c.status, "status_label": c.get_status_display(),
                "songs": c.song_count, "submitted": counts.get("SUBMITTED", 0), "approved": counts.get("APPROVED", 0), "rejected": counts.get("REJECTED", 0), "submitted_at": c.submitted_at}

    return _page(request, qs, row)


@staff_only(PUBLISHER)
def catalogue_detail(request, pk):
    c = get_object_or_404(CatalogueSubmission.objects.select_related("publisher"), pk=pk)
    st = request.query_params.get("status", "ALL")
    qs = c.works.select_related("submitted_by", "catalogue")
    if st != "ALL":
        qs = qs.filter(status=st)
    counts = {r["status"]: r["n"] for r in c.works.values("status").annotate(n=Count("id"))}
    page = _page(request, qs.order_by("id"), _work_row, size=50)
    page.data.update({"id": c.id, "name": c.name, "publisher": c.publisher.display_name, "publisher_number": c.publisher.member_number, "status": c.status,
                      "status_label": c.get_status_display(), "counts": {"SUBMITTED": counts.get("SUBMITTED", 0), "APPROVED": counts.get("APPROVED", 0), "REJECTED": counts.get("REJECTED", 0), "ALL": sum(counts.values())}})
    return page


@staff_only(PUBLISHER)
def catalogue_export(request, pk):
    c = get_object_or_404(CatalogueSubmission, pk=pk)
    qs = _status_filter(c.works.all(), request).order_by("id")
    return _csv_response(f"catalogue-{c.pk}.csv", qs, request, f"catalogue {c.name} {request.query_params.get('status', 'ALL')}")


# ------------------------------------------------------------------ CSV import of existing members and works (staff only, metadata only)
def _import_scope(user):
    names = set(role_names(user))
    if "SUPER_ADMIN" in names or {MEMBERSHIP, PUBLISHER} <= names:
        return lambda category: True
    if PUBLISHER in names:
        return lambda category: category == "PUBLISHER"
    return lambda category: category != "PUBLISHER"


@staff_only(MEMBERSHIP, PUBLISHER)
def import_template(request):
    from django.http import HttpResponse

    from apps.repertoire import legacy

    r = HttpResponse(legacy.template_csv(), content_type="text/csv")
    r["Content-Disposition"] = 'attachment; filename="zamcops-member-import-template.csv"'
    return r


@staff_only(MEMBERSHIP, PUBLISHER)
def import_upload(request):
    from django.core.cache import cache

    from apps.repertoire import legacy

    if request.method != "POST":
        return bad("POST a .csv or .xlsx file.", 405)
    f = request.FILES.get("file")
    if not f:
        return bad("Choose a .csv or .xlsx file.")
    if f.size > 5 * 1024 * 1024:
        return bad("That file is over 5 MB. Split it into smaller batches.", 413)
    res = legacy.import_csv(f.name, f.read(), request.user, request, _import_scope(request.user))
    cache.set(f"imp_staff_err:{request.user.id}", res.error_csv() if res.errors else "", 3600)
    return Response({"members_created": res.members_created, "members_linked": res.members_linked, "works_held": res.works_held, "works_registered": res.works_registered,
                     "errors": [{"row": r, "title": t, "problem": e} for r, t, e in res.errors]})


@staff_only(MEMBERSHIP, PUBLISHER)
def import_errors(request):
    from django.core.cache import cache
    from django.http import Http404, HttpResponse

    data = cache.get(f"imp_staff_err:{request.user.id}")
    if not data:
        raise Http404
    r = HttpResponse(data, content_type="text/csv")
    r["Content-Disposition"] = 'attachment; filename="import-problems.csv"'
    return r


def _awaiting_row(m: Member):
    paid = m.payments.filter(purpose="ACTIVATION", status__in=["SUCCEEDED", "PARTIALLY_REFUNDED"]).order_by("-verified_at").first()
    return {"id": m.id, "name": m.legal_name, "category": m.category, "category_label": m.get_category_display(), "email": m.email, "phone": m.phone,
            "works": m.submitted_works.filter(status="IMPORTED").count(), "paid": bool(paid), "paid_at": paid.verified_at if paid else None, "payment_reference": paid.reference if paid else None,
            "signed_in_once": m.user.has_usable_password()}


@staff_only(MEMBERSHIP, PUBLISHER)
def import_awaiting(request):
    qs = Member.objects.filter(_member_scope(request.user), legacy_import=True, status="PENDING_PAYMENT").select_related("user")
    paid = request.query_params.get("paid")
    ok = Q(payments__purpose="ACTIVATION", payments__status__in=["SUCCEEDED", "PARTIALLY_REFUNDED"])
    if paid == "1":
        qs = qs.filter(ok).distinct()
    elif paid == "0":
        qs = qs.exclude(pk__in=Member.objects.filter(ok).values("pk"))
    if q := request.query_params.get("q", "").strip():
        qs = qs.filter(Q(legal_name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q))
    return _page(request, qs.order_by("-id"), _awaiting_row)


@staff_only(MEMBERSHIP, PUBLISHER)
def import_activate(request, pk):
    m = get_object_or_404(Member.objects.filter(_member_scope(request.user)), pk=pk)
    try:
        m, n = ms.activate_imported(m, request.user, request)
        ms.admit_existing(m, request.user, request)
    except ms.MembershipError as e:
        return bad(str(e), 409)
    return Response({"id": m.id, "member_number": m.member_number, "works_registered": n})

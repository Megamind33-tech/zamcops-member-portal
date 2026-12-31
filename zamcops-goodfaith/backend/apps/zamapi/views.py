"""ZAMCOPS member API. Business rules live in the services of memberships/payments/repertoire;
these views only authenticate, authorise (own records only), validate and serialise."""
import re
from datetime import timedelta
from decimal import Decimal
from urllib.parse import quote

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from apps.accounts.authentication import issue_token, set_session_cookie
from apps.accounts.email_codes import trust_device
from rest_framework.decorators import api_view, parser_classes, permission_classes, throttle_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from apps.accounts.models import Role, User
from apps.zcore.identifiers import format_isrc
from apps.memberships import details
from apps.memberships import services as ms
from apps.memberships.models import Category, Member, MemberDocument, Tariff
from apps.payments import services as pay
from apps.payments.models import MockCharge, Payment
from apps.payments.providers.mock import MockProvider
from apps.repertoire import credits, people
from apps.repertoire import catalogue as cat
from apps.repertoire import iswc as iswc_mod
from apps.repertoire import services as svc
from apps.memberships.tariffs import MAX_YEARS, block_price, membership_price
from apps.repertoire.models import (Album, AlternativeTitle, CatalogueSubmission, Contribution, Party, RightsClaim, Work)
from apps.zcore import audit
from apps.zcore.models import Notification

from . import papers, pdfs, serializers as S
from .permissions import IsActiveMember, IsMember, SeesOwnWorks, IsUnlockedMember, IsPublisherMember, has_staff_role, is_expired, work_scope

MULTI = [MultiPartParser, FormParser, JSONParser]


class RegisterThrottle(AnonRateThrottle):
    rate = "20/hour"


def bad(msg, code=400):
    return Response({"detail": msg}, status=code)


def _member(request) -> Member:
    return request.user.member


# ------------------------------------------------------------------ public
@api_view(["GET"])
@permission_classes([AllowAny])
def tariffs(request):
    out = {}
    for c in Category.values:
        try:
            out[c] = {"first": str(Tariff.current("MEMBERSHIP_FIRST", c).amount), "renewal": str(membership_price(c, renewal=True)),
                      "max_years": MAX_YEARS if c == Category.PUBLISHER else 1}
        except Exception:
            out[c] = None
    try:
        b = Tariff.current("CATALOGUE_BLOCK")
        block = {"amount": str(block_price()), "block_size": b.block_size}
    except Exception:
        block = None
    try:
        existing = str(Tariff.current("ACTIVATION").amount)
    except Exception:
        existing = None
    return Response({"currency": settings.PAYMENT_CURRENCY, "membership": out, "existing_member_fee": existing, "registration_window_months": settings.REGISTRATION_WINDOW_MONTHS,
                    "fees_refundable": False, "catalogue": block, "iswc_billing_enabled": iswc_mod.billing_enabled()})


@api_view(["GET"])
@permission_classes([AllowAny])
def verify_member(request, number):
    """Public: name, category and validity only."""
    m = Member.objects.filter(member_number=number).first()
    if not m:
        return Response({"found": False}, status=404)
    valid = m.is_member and m.expires_on and m.expires_on >= timezone.localdate()
    return Response({"found": True, "valid": bool(valid), "name": m.legal_name, "category": m.get_category_display(),
                     "member_number": m.member_number, "valid_until": m.expires_on if valid else None})


@api_view(["GET"])
@permission_classes([AllowAny])
def verify_receipt(request, number):
    from apps.payments.models import Receipt

    r = Receipt.objects.select_related("payment").filter(number=number).first()
    if not r:
        return Response({"found": False}, status=404)
    return Response({"found": True, "number": r.number, "issued_at": r.issued_at, "amount": str(r.payment.amount), "currency": r.payment.currency,
                     "purpose": r.payment.get_purpose_display()})


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([RegisterThrottle])
def register(request):
    s = S.RegisterSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    d = s.validated_data
    try:
        with transaction.atomic():
            user = User.objects.create_user(username=d["email"], email=d["email"], password=d["password"], role=Role.MEMBER)
            m = Member.objects.create(user=user, category=d["category"], legal_name=d["legal_name"], email=d["email"], phone=d["phone"])
            ms.record_consent(m)
            svc.party_for_member(m)
    except IntegrityError:
        return bad("Those details match an existing member. Sign in, or contact ZAMCOPS.", 409)
    audit.log(user, "member.register", m, d["category"], request)
    token = issue_token(user)
    return trust_device(set_session_cookie(Response({"token": token.key, "member": S.MemberSerializer(m).data}, status=201), token, user), user)


# ------------------------------------------------------------------ me
OPEN_APPLICATION = {Member.Status.DRAFT, Member.Status.PENDING_PAYMENT, Member.Status.REJECTED}  # REJECTED: sent back to be corrected


@api_view(["GET", "PATCH"])
@permission_classes([IsMember])
@parser_classes(MULTI)
def me(request):
    m = _member(request)
    if request.method == "PATCH":
        if m.status not in OPEN_APPLICATION and (not request.data or set(request.data) - set(details.can_fill(m))):
            return bad("Your details can no longer be edited online. Contact ZAMCOPS to change them.", 409)
        s = S.MemberSerializer(m, data=request.data, partial=True, context={"strict": True})
        s.is_valid(raise_exception=True)
        try:
            s.save()
        except IntegrityError:
            return bad("Those details match another member.", 409)
        m.refresh_from_db()
    # same gate as submit_application: a member who is waiting to pay must still have everything the submit checks
    open_application = m.status in OPEN_APPLICATION
    return Response({**S.MemberSerializer(m).data, "phase": ms.current_status(m), "missing": ms.missing_fields(m) if open_application else [],
                     "still_needed": details.still_needed(m) if m.status == Member.Status.ACTIVE else [], "can_fill": details.can_fill(m)})


@api_view(["GET", "POST"])
@permission_classes([IsUnlockedMember])
@parser_classes(MULTI)
def my_documents(request):
    m = _member(request)
    if request.method == "POST":
        wanted = m.status == Member.Status.ACTIVE and details.DOCS.get(request.data.get("doc_type")) in details.still_needed(m)
        if m.status not in OPEN_APPLICATION | {Member.Status.SUBMITTED} and not wanted:
            return bad("Documents can no longer be added online.", 409)
        s = S.MemberDocumentSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save(member=m)
        return Response(s.data, status=201)
    return Response(S.MemberDocumentSerializer(m.documents.all(), many=True).data)


@api_view(["GET", "POST"])
@permission_classes([IsUnlockedMember])
def my_representatives(request):
    m = _member(request)
    if not m.is_publisher:
        raise Http404
    if request.method == "POST":
        s = S.RepresentativeSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        s.save(member=m)
        return Response(s.data, status=201)
    return Response(S.RepresentativeSerializer(m.representatives.all(), many=True).data)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([])
def claim_account(request):
    """A member ZAMCOPS added from a CSV import takes over their account: same email AND phone as on the list, then a code sent to
    that email and a password. An email and a phone number are easy to find out, so they are never enough alone."""
    from django.contrib.auth.password_validation import validate_password

    from apps.accounts import email_codes
    from apps.memberships.normalize import normalize_phone
    from apps.zcore.ratelimit import client_ip, hit

    email = (request.data.get("email") or "").strip().lower()
    phone = normalize_phone(request.data.get("phone") or "")
    if not hit(f"claim:{client_ip(request)}", 60, 3600):
        return bad("Too many attempts. Try again later.", 429)
    m = Member.objects.select_related("user").filter(email__iexact=email, legacy_import=True, phone_normalized=phone).first()
    if not m or m.user.has_usable_password():
        return bad("We could not match those details to an account ZAMCOPS prepared for you. Check the email and phone number, or register as a new member.", 404)
    if not request.data.get("otp"):
        try:
            to = email_codes.send("claim", m.user, "Your ZAMCOPS portal code", "Open your member account", "Enter this code in the portal to open your account.",
                                  "If you did not ask for it, ignore this email: nobody can open your account without this code.")
        except email_codes.CodeError as e:
            return bad(str(e), 429)
        except OSError:
            return bad("We could not send the email just now. Try again later, or contact ZAMCOPS.", 503)
        return Response({"status": "code_sent", "to": to})
    if not request.data.get("consent"):
        return bad("You need to agree to the privacy notice to continue.")
    pw = request.data.get("password") or ""
    try:
        validate_password(pw, m.user)
        email_codes.check("claim", m.user, request.data.get("otp"))
    except DjangoValidationError as e:
        return bad(" ".join(e.messages))
    except email_codes.CodeError as e:
        return bad(str(e), 409)
    m.user.set_password(pw)
    m.user.save(update_fields=["password"])
    ms.record_consent(m)
    audit.log(m.user, "member.claim_account", m, "", request)
    token = issue_token(m.user)
    return email_codes.trust_device(set_session_cookie(Response({"token": token.key, "member": S.MemberSerializer(m).data}), token, m.user), m.user)


@api_view(["POST"])
@permission_classes([IsMember])
def activation_pay(request):
    from apps.payments.models import Payment as P
    from apps.payments.services import PaymentError, start_payment

    m = _member(request)
    lapsed_again = m.status == Member.Status.LAPSED and not m.confirmed_at  # window ran out: the fee is forfeited and is paid again
    owes = m.fee_paid_at is None or lapsed_again
    if not owes or m.status in {Member.Status.REJECTED, Member.Status.SUSPENDED}:
        return bad("There is no activation fee to pay on this account.", 409)
    if m.status in {Member.Status.DRAFT, Member.Status.SUBMITTED} and not m.legacy_import and not lapsed_again:
        return bad("Your registration fee is paid when you submit your application.", 409)
    if m.status == Member.Status.PENDING_PAYMENT and not m.legacy_import:
        return bad("Your registration fee is paid when you submit your application.", 409)
    try:
        p, _ = start_payment(m, P.Purpose.ACTIVATION, amount=ms.registration_fee(m).amount)
    except PaymentError as e:
        return bad(str(e), 409)
    return Response(payment_dict(p), status=201)


@api_view(["POST"])
@permission_classes([IsMember])
def submit_application(request):
    m = _member(request)
    try:
        m.refresh_from_db()
        p = ms.submit_application(m, request.data.get("years"))
    except ms.MembershipError as e:
        return bad(str(e), 409)
    if p is None:  # fee already received for this window; nothing more to pay
        return Response({"submitted": True, "status": "SUBMITTED"}, status=201)
    return Response(payment_dict(p), status=201)


@api_view(["POST"])
@permission_classes([IsMember])
def renew(request):
    try:
        p = ms.start_renewal(_member(request), request.data.get("years"))
    except ms.MembershipError as e:
        return bad(str(e), 409)
    return Response(payment_dict(p), status=201)


@api_view(["GET"])
@permission_classes([IsUnlockedMember])
def certificate(request):
    m = _member(request)
    if m.status != Member.Status.ACTIVE or not m.member_number:
        return bad("A certificate is issued once your first work is approved and you are given membership.", 409)
    if not m.is_member:
        return bad("A certificate is issued once your first work is approved — until then you are not yet a member.", 409)
    audit.log(request.user, "certificate.download", m, m.member_number, request)
    r = HttpResponse(papers.certificate(m), content_type="application/pdf")
    r["Content-Disposition"] = f'attachment; filename="ZAMCOPS-certificate-{m.member_number}.pdf"'
    return r


@api_view(["GET"])
@permission_classes([IsUnlockedMember])
def my_notifications(request):
    qs = request.user.zam_notifications.order_by("-created_at")[:50]
    return Response([{"id": n.id, "title": n.title, "body": n.body, "created_at": n.created_at, "read": bool(n.read_at)} for n in qs])


@api_view(["GET"])
@permission_classes([IsMember])
def dashboard(request):
    m = _member(request)
    today = timezone.localdate()
    counts = {r["status"]: r["n"] for r in m.submitted_works.values("status").annotate(n=Count("id"))}
    days_left = (m.expires_on - today).days if m.expires_on else None
    outstanding = m.payments.filter(status="PENDING")
    feed = [{"at": n.created_at, "kind": "notification", "title": n.title, "detail": n.body} for n in m.user.zam_notifications.all()[:8]]
    feed += [{"at": p.created_at, "kind": "payment", "title": f"{p.get_purpose_display()} — {p.get_status_display().lower()}", "detail": p.reference} for p in m.payments.all()[:6]]
    feed += [{"at": w.created_at, "kind": "work", "title": f"{w.title} — {w.get_status_display().lower()}", "detail": w.reference} for w in m.submitted_works.all()[:6]]
    feed.sort(key=lambda x: x["at"], reverse=True)
    next_actions = []
    if m.status == "DRAFT":
        next_actions.append({"code": "complete_application", "label": "Complete your application", "missing": ms.missing_fields(m)})
    if m.status == "REJECTED":
        next_actions.append({"code": "fix_application", "label": "Correct your application and send it again"})
    if m.status == "PENDING_PAYMENT" and not m.fee_paid_at:
        next_actions.append({"code": "pay_registration", "label": "Pay your registration fee"})
    if m.status in {"ACTIVE", "LAPSED"} and (not m.fee_paid_at or (m.status == "LAPSED" and not m.confirmed_at)):
        next_actions.insert(0, {"code": "pay_activation", "label": f"Pay your activation fee (K{ms.registration_fee(m).amount:.0f}) to unlock your account"})
    gaps = [k for k in details.still_needed(m) if k != "signature"] if m.status == "ACTIVE" and m.fee_paid_at else []
    if gaps:
        next_actions.append({"code": "complete_details", "label": "Complete your details", "missing": [details.LABELS[k] for k in gaps]})
    if m.fee_paid_at and not m.confirmed_at and m.status in {"ACTIVE", "SUBMITTED"} and not counts.get("SUBMITTED"):
        next_actions.append({"code": "first_work", "label": f"Get your first work approved by {m.registration_deadline:%d %B %Y} to be given membership"})
    if m.status in {"ACTIVE", "LAPSED"} and ms.current_status(m) in {"DUE_SOON", "GRACE", "LAPSED"}:
        next_actions.append({"code": "renew", "label": "Renew your membership"})
    if not m.signature and m.status != "REJECTED" and not (m.legacy_import and m.status == "PENDING_PAYMENT"):  # they sign once activated
        next_actions.append({"code": "sign_application", "label": "Sign your application, so your forms can be issued"})
    if (m.status == "ACTIVE" and m.fee_paid_at) or m.is_applicant:
        next_actions.append({"code": "register_work", "label": "Register a work"})
    if m.status == "ACTIVE":
        n = sum(1 for c in svc.collaboration_requests(m) if c.confirmation == "PENDING")
        if n:
            next_actions.insert(0, {"code": "confirm_credits", "label": f"{n} work{'s' if n != 1 else ''} list{'s' if n == 1 else ''} you as a co-writer — confirm your credit"})
    if m.is_member and not m.user.is_2fa_enabled:
        next_actions.append({"code": "two_factor", "label": "Protect your account with an authenticator app (recommended)"})
    if counts.get("REJECTED"):
        next_actions.append({"code": "fix_rejected", "label": "Fix works that need changes"})
    return Response({
        "member": {"name": m.display_name, "category": m.category, "category_label": m.get_category_display(), "number": m.member_number,
                   "status": m.status, "status_label": m.standing, "full_member_on": m.full_member_on, "phase": ms.current_status(m),
                   "registered_on": m.registered_on, "expires_on": m.expires_on, "days_left": days_left,
                   "closes_on": ms.closes_on(m),
                   "fee_paid": bool(m.fee_paid_at), "is_member": m.is_member,
                   "fee_due": str(ms.registration_fee(m).amount) if (not m.fee_paid_at or (m.status == "LAPSED" and not m.confirmed_at)) else None, "registration_deadline": m.registration_deadline},
        "works": {"total": sum(counts.values()), "approved": counts.get("APPROVED", 0), "pending": counts.get("SUBMITTED", 0),
                  "draft": counts.get("DRAFT", 0), "rejected": counts.get("REJECTED", 0)},
        "outstanding_payments": {"count": outstanding.count(), "total": str(outstanding.aggregate(t=Sum("amount"))["t"] or 0),
                                 "items": [payment_dict(p) for p in outstanding[:5]]},
        "activity": feed[:10],
        "next_actions": next_actions,
        "catalogues": m.catalogues.count() if m.is_publisher else None,
        "credit_requests": sum(1 for c in svc.collaboration_requests(m) if c.confirmation == "PENDING") if m.status == "ACTIVE" else 0,
        "id_on_file": bool(m.identity_hash),
    })


@api_view(["GET"])
@permission_classes([IsActiveMember])
def my_rights(request):
    """Current rights claims across the member's works, with the member's own share marked."""
    m = _member(request)
    me = svc.party_for_member(m)
    out = []
    for w in m.submitted_works.select_related("iswc").prefetch_related("claims__holder"):
        claims = [c for c in w.claims.all() if c.is_current]
        out.append({"id": w.id, "reference": w.reference, "title": w.title, "status": w.status, "status_label": w.get_status_display(),
                    "ownership": svc.reconcile(w)["status"],
                    "claims": [{"id": c.id, "holder": c.holder.name, "mine": c.holder_id == me.id, "kind": c.kind, "kind_label": c.get_kind_display(),
                                "rights_category": c.get_rights_category_display(), "territory": c.territory, "percentage": str(c.percentage),
                                "verification": c.verification, "conflict": c.conflict} for c in claims]})
    return Response(out)


# ------------------------------------------------------------------ payments
def payment_dict(p: Payment) -> dict:
    return {"reference": p.reference, "purpose": p.purpose, "purpose_label": p.get_purpose_display(), "amount": str(p.amount), "years": p.years,
            "currency": p.currency, "status": p.status, "status_label": p.get_status_display(), "created_at": p.created_at,
            "verified_at": p.verified_at, "failure_reason": p.failure_reason, "has_receipt": hasattr(p, "receipt"),
            "about": p.about, "waiting": p.status == "PENDING" and bool(p.charge_sent_at)}


def _own_payment(request, reference) -> Payment:
    return get_object_or_404(Payment.objects.select_related("member"), reference=reference, member=_member(request))


@api_view(["GET"])
@permission_classes([IsMember])
def payments_list(request):
    return Response([payment_dict(p) for p in _member(request).payments.select_related("receipt", "catalogue", "work", "album")])


@api_view(["GET"])
@permission_classes([IsMember])
def payment_detail(request, reference):
    return Response(payment_dict(_own_payment(request, reference)))


@api_view(["POST"])
@permission_classes([IsMember])
def payment_pay(request, reference):
    """Begin (or resume) payment. Returns where to send the member; nothing is marked paid."""
    p = _own_payment(request, reference)
    if p.status != Payment.Status.PENDING:
        return Response({"payment": payment_dict(p), "redirect_url": ""})
    try:
        p, init = pay.start_payment(p.member, p.purpose, p.catalogue, amount=p.amount, years=p.years, work=p.work, album=p.album, blocks=p.blocks)
    except pay.PaymentError as e:
        return bad(str(e), 409)
    return Response({"payment": payment_dict(p), "redirect_url": init.redirect_url, "instructions": init.instructions})


@api_view(["POST"])
@permission_classes([IsMember])
def payment_verify(request, reference):
    """Ask the provider, server-side, what became of this payment. The browser's claim is never consulted."""
    p = _own_payment(request, reference)
    if p.status in {Payment.Status.PENDING, Payment.Status.FAILED}:
        p = pay.verify_and_confirm(p, actor=request.user)
    return Response(payment_dict(p))


@api_view(["POST"])
@permission_classes([IsMember])
def payment_mobile_money(request, reference):
    """Send the approval prompt to the member's phone. Nothing is paid until the provider says so."""
    try:
        p = pay.request_mobile_money(_own_payment(request, reference), request.data.get("phone"), str(request.data.get("operator") or ""))
    except pay.PaymentError as e:
        return bad(str(e), 409)
    return Response(payment_dict(p))


@api_view(["POST"])
@permission_classes([IsMember])
def payment_retry(request, reference):
    try:
        return Response(payment_dict(pay.retry_payment(_own_payment(request, reference))))
    except pay.PaymentError as e:
        return bad(str(e), 409)


@api_view(["POST"])
@permission_classes([IsMember])
def payment_resend(request, reference):
    """No answer on the phone: a payment the member can send again. It charges nothing by itself."""
    try:
        return Response(payment_dict(pay.resend_payment(_own_payment(request, reference))))
    except pay.PaymentError as e:
        return bad(str(e), 409)


@api_view(["POST"])
@permission_classes([IsMember])
def payment_mock_settle(request, reference):
    """Development only: stand in for the gateway's own page."""
    if not settings.MOCK_PROVIDER_ENABLED:
        raise Http404
    p = _own_payment(request, reference)
    try:
        MockProvider.settle(p.reference, succeed=request.data.get("outcome") == "pay")
    except MockCharge.DoesNotExist:
        return bad("This payment has not been started at the gateway yet.", 409)
    return Response(payment_dict(p))


@api_view(["GET"])
@permission_classes([IsMember])
def payment_receipt_pdf(request, reference):
    p = _own_payment(request, reference)
    if not hasattr(p, "receipt"):
        raise Http404
    r = HttpResponse(papers.receipt(p), content_type="application/pdf")
    r["Content-Disposition"] = f'attachment; filename="ZAMCOPS-receipt-{p.receipt.number}.pdf"'
    return r


@api_view(["POST"])
@permission_classes([AllowAny])
@parser_classes([JSONParser])
def payment_webhook(request):
    return Response(status=200 if pay.handle_webhook(request.body, request.headers) else 400)


# ------------------------------------------------------------------ works
def invite_text(name: str) -> dict:
    """Advice for a co-writer who is not a member yet. Nothing is sent on anyone's behalf; the member shares it themselves."""
    url = settings.PUBLIC_SITE_URL.rstrip("/") + "/register"
    msg = (f"Hi {name.split()[0]}, I listed you as a co-writer on a song I registered with ZAMCOPS. "
           f"Open your account at {url} with your full name exactly as on your NRC, and confirm your share. "
           f"If you do not, ZAMCOPS goes ahead with the share I gave, your royalties cannot be paid to you, and changing it later needs proof.")
    return {"message": msg, "whatsapp": "https://wa.me/?text=" + quote(msg), "register_url": url}


def work_dict(w: Work, detail=False) -> dict:
    iswc = getattr(w, "iswc", None)
    d = {"id": w.id, "reference": w.reference, "title": w.title, "work_type": w.work_type, "status": w.status, "status_label": w.get_status_display(),
         "language": w.language, "created_at": w.created_at, "rejection_reason": w.rejection_reason, "duplicate_flag": w.duplicate_flag,
         "catalogue": w.catalogue_id, "has_artwork": w.has_front, "has_artwork_back": w.has_back, "album": {"id": w.album_id, "title": w.album.title, "submitted": bool(w.album.submitted_at)} if w.album_id else None, "iswc": {"state": iswc.state, "state_label": iswc.get_state_display(), "iswc": iswc.iswc} if iswc else None}
    if detail:
        r = svc.reconcile(w)
        d.update({
            "lyrics": w.lyrics, "youtube_url": w.youtube_url, "existing_cwr_reference": w.existing_cwr_reference, "editable": w.status in {"DRAFT", "REJECTED"}, "fee": str(svc.registration_fee(w)),
            "alt_titles": [a.title for a in w.alt_titles.all()],
            "on_behalf_of": w.on_behalf_of.name if w.on_behalf_of_id else None,
            "contributions": [{"id": c.id, "party_id": c.party_id, "name": c.party.name, "is_member": c.party.is_member, "on_register": c.party.on_register, "ipi": "" if c.party.on_register else c.party.ipi_number, "role": c.role, "role_label": c.get_role_display(),
                               "confirmation": c.confirmation, "confirmation_label": c.get_confirmation_display(), "dispute_note": c.dispute_note,
                               "share": str(sum((k.percentage for k in w.claims.all() if k.holder_id == c.party_id and k.kind == "COPYRIGHT_OWNERSHIP" and k.is_current), Decimal("0"))),
                               "invite": None if c.party.is_member else invite_text(c.party.name)} for c in w.contributions.select_related("party")],
            "me_party_id": svc.party_for_member(w.submitted_by).id, "studio_receipt": w.has_receipt, "needs_cover": w.work_type in ("SONG", "INSTRUMENTAL"),
            "claims": [{"id": c.id, "holder": c.holder.name, "holder_id": c.holder_id, "holder_ipi": "" if c.holder.on_register else c.holder.ipi_number, "kind": c.kind, "kind_label": c.get_kind_display(), "rights_category": c.rights_category,
                        "territory": c.territory, "percentage": str(c.percentage), "verification": c.verification, "conflict": c.conflict,
                        "current": c.is_current, "effective_from": c.effective_from, "effective_to": c.effective_to, "dispute_note": c.dispute_note}
                       for c in w.claims.select_related("holder")],
            "ownership": r, "album_letter": bool(w.album_id and svc.album_letter_songs(w.album)),
            "documents": [{"id": x.id, "doc_type": x.doc_type, "description": x.description} for x in w.documents.all()],
            "recordings": [{"id": x.id, "format": x.format, "duration_seconds": x.duration_seconds} for x in w.recordings.all()],
            "isrc_recordings": [{"id": x.id, "isrc": x.isrc, "isrc_display": format_isrc(x.isrc), "title": x.title or w.title, "performer": x.performer, "release_year": x.release_year,
                                 "label": x.label, "duration_seconds": x.duration_seconds} for x in w.isrc_recordings.all()],
            "disputes": [{"id": x.id, "reference": x.reference, "status": x.status, "status_label": x.get_status_display(), "deadline": x.deadline, "outcome": x.outcome}
                         for x in w.disputes.all()],
        })
    return d


def _own_work(request, pk) -> Work:
    return get_object_or_404(Work.objects.select_related("iswc"), pk=pk, submitted_by=_member(request))


def _editable(w):
    if w.status not in {Work.Status.DRAFT, Work.Status.REJECTED}:
        raise svc.RepertoireError("This work has been submitted and can no longer be edited.")


@api_view(["GET", "POST"])
@permission_classes([SeesOwnWorks])
def works(request):
    m = _member(request)
    if request.method == "POST":
        s = S.WorkWriteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        extra = {}
        if m.is_publisher and d.get("on_behalf_of_party"):
            pid = d["on_behalf_of_party"]
            who = Party.objects.filter(pk=pid, rosters__publisher=m).first() or Party.objects.filter(pk=pid, member__status=Member.Status.ACTIVE).exclude(member=m).first()
            if not who:
                return bad("Choose one of your artists, or search for an active ZAMCOPS member.", 409)
            extra["on_behalf_of"] = who
        try:
            w = svc.create_work(m, d["title"], work_type=d["work_type"], language=d["language"], lyrics=d["lyrics"],
                                existing_cwr_reference=d["existing_cwr_reference"], youtube_url=svc.clean_youtube(d["youtube_url"]), **extra)
        except svc.RepertoireError as e:
            return bad(str(e), 409)
        for t in d["alt_titles"]:
            if t.strip():
                AlternativeTitle.objects.create(work=w, title=t.strip())
        if not m.is_publisher:
            svc.add_contribution(w, svc.party_for_member(m), "COMPOSER" if m.category == "COMPOSER" else "AUTHOR")
        return Response(work_dict(w, True), status=201)
    qs = m.submitted_works.select_related("iswc")
    if request.query_params.get("status"):
        qs = qs.filter(status=request.query_params["status"])
    if q := request.query_params.get("q"):
        qs = qs.filter(title__icontains=q) | m.submitted_works.filter(reference__icontains=q) | m.submitted_works.filter(contributions__party__name__icontains=q)
    return Response([work_dict(w) for w in qs.distinct()])


@api_view(["GET"])
@permission_classes([SeesOwnWorks])
def work_detail(request, pk):
    d = work_dict(_own_work(request, pk), True)
    if is_expired(_member(request)):
        d["editable"] = False
    return Response(d)


def _guard(fn):
    def wrapper(request, *a, **kw):
        try:
            return fn(request, *a, **kw)
        except (svc.RepertoireError, iswc_mod.ISWCError, pay.PaymentError) as e:
            return bad(str(e), 409)
        except DjangoValidationError as e:
            return bad("; ".join(e.messages), 400)

    wrapper.__name__ = fn.__name__
    return wrapper


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def work_youtube(request, pk):
    """Set or clear the song's YouTube link. Allowed until the work is approved."""
    w = _own_work(request, pk)
    if w.status == Work.Status.APPROVED:
        raise svc.RepertoireError("This work is approved; ask ZAMCOPS to change its link.")
    w.youtube_url = svc.clean_youtube(str(request.data.get("youtube_url") or ""))
    w.save(update_fields=["youtube_url"])
    return Response(work_dict(w, True))


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def work_add_contribution(request, pk):
    w = _own_work(request, pk)
    _editable(w)
    s = S.ContributionWriteSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    d = s.validated_data
    svc.add_contribution(w, svc.find_or_create_party(d["name"], d["ipi"]), d["role"])
    return Response(work_dict(w, True), status=201)


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def work_add_claim(request, pk):
    w = _own_work(request, pk)
    _editable(w)
    s = S.ClaimWriteSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    d = s.validated_data
    agreement = d.pop("agreement", None)
    if agreement and agreement.work_id != w.id:
        return bad("That agreement belongs to another work.")
    holder = svc.find_or_create_party(d.pop("holder"))
    src = RightsClaim.Source.PUBLISHER if _member(request).is_publisher else RightsClaim.Source.MEMBER
    extra = {k: v for k, v in d.items() if k in ("effective_from", "effective_to") and v}
    svc.add_claim(w, d["kind"], holder, d["percentage"], d["rights_category"], d["territory"], src, request.user, agreement=agreement, **extra)
    return Response(work_dict(w, True), status=201)


@api_view(["DELETE"])
@permission_classes([IsActiveMember])
@_guard
def work_delete_claim(request, pk, claim_id):
    w = _own_work(request, pk)
    _editable(w)
    c = get_object_or_404(RightsClaim, pk=claim_id, work=w, superseded_at__isnull=True)
    if c.verification == "VERIFIED":
        return bad("A verified claim can only be changed by ZAMCOPS.", 409)
    c.delete()
    svc.reconcile(w)
    return Response(work_dict(w, True))


@api_view(["POST"])
@permission_classes([IsActiveMember])
@parser_classes(MULTI)
@_guard
def work_add_document(request, pk):
    w = _own_work(request, pk)
    _editable(w)
    s = S.WorkDocumentSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    s.save(work=w)
    return Response(work_dict(w, True), status=201)


@api_view(["POST"])
@permission_classes([IsActiveMember])
@parser_classes(MULTI)
@_guard
def work_add_recording(request, pk):
    w = _own_work(request, pk)
    _editable(w)
    s = S.RecordingSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    s.save(work=w)
    return Response(work_dict(w, True), status=201)


TICK_FIRST = "Tick the box to confirm that everything you are submitting is true and complete."


def declared(request) -> bool:
    return request.data.get("declared") in (True, "true")


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def work_submit(request, pk):
    w = _own_work(request, pk)
    if w.album_id and not w.album.submitted_at:
        return bad("This track belongs to an album. Submit the whole album from its page.", 409)
    svc.check_song_files(w)
    svc.check_can_submit(w)
    if not declared(request):
        return bad(TICK_FIRST)
    svc.declare(w, request.user, request)
    if svc.registration_fee(w):
        return Response({"payment": payment_dict(svc.start_registration_payment(_member(request), w))}, status=201)
    svc.submit_work(w)
    svc.notify_collaborators(w)
    w.refresh_from_db()
    return Response(work_dict(w, True))


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def work_iswc(request, pk):
    """action=declare (needs `iswc`) or action=request (approved works only)."""
    w = _own_work(request, pk)
    act = request.data.get("action")
    if act == "declare":
        iswc_mod.declare_existing(w, request.data.get("iswc", ""), request.user)
    elif act == "request":
        iswc_mod.request_allocation(w, request.user)
    else:
        return bad("action must be 'declare' or 'request'.")
    w = _own_work(request, pk)
    return Response(work_dict(w, True))


# ------------------------------------------------------------------ catalogues
def catalogue_dict(c: CatalogueSubmission, detail=False) -> dict:
    d = {"id": c.id, "name": c.name, "status": c.status, "status_label": c.get_status_display(), "song_count": c.song_count,
         "fee_total": str(c.fee_total), "paid_total": str(c.paid_total), "fee_outstanding": str(c.fee_outstanding),
         "next_price_step_at": ((c.song_count // 10) + 1) * 10 + 1 if c.song_count else 1,
         "calculation": f"ceil({c.song_count} / 10) × K{block_price()} = K{c.fee_total}" if c.song_count else "Add songs to see the fee"}
    if detail:
        d["works"] = [work_dict(w) for w in c.works.select_related("iswc")[:500]]
        d["status_counts"] = {r["status"]: r["n"] for r in c.works.values("status").annotate(n=Count("id"))}
        d["has_import_errors"] = bool(cache.get(f"imp_err:{c.id}"))
    return d


def _own_catalogue(request, pk):
    return get_object_or_404(CatalogueSubmission, pk=pk, publisher=_member(request))


@api_view(["GET", "POST"])
@permission_classes([IsPublisherMember])
def catalogues(request):
    m = _member(request)
    if request.method == "POST":
        s = S.CatalogueWriteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        c = CatalogueSubmission.objects.create(publisher=m, name=s.validated_data["name"])
        return Response(catalogue_dict(c, True), status=201)
    return Response([catalogue_dict(c) for c in m.catalogues.all()])


@api_view(["GET"])
@permission_classes([IsPublisherMember])
def catalogue_detail(request, pk):
    return Response(catalogue_dict(_own_catalogue(request, pk), True))


@api_view(["POST"])
@permission_classes([IsPublisherMember])
@parser_classes([MultiPartParser])
def catalogue_import(request, pk):
    c = _own_catalogue(request, pk)
    f = request.FILES.get("file")
    if not f:
        return bad("Choose a .csv or .xlsx file.")
    if f.size > 5 * 1024 * 1024:
        return bad("That file is over 5 MB. Split it into smaller batches.", 413)
    res = cat.import_works(c, f.name, f.read(), request.user)
    cache.set(f"imp_err:{c.id}", res.error_csv() if res.errors else "", 3600)
    return Response({"created": res.created, "errors": [{"row": r, "title": t, "problem": e} for r, t, e in res.errors], "catalogue": catalogue_dict(c, True)})


@api_view(["GET"])
@permission_classes([IsPublisherMember])
def catalogue_errors(request, pk):
    c = _own_catalogue(request, pk)
    data = cache.get(f"imp_err:{c.id}")
    if not data:
        raise Http404
    r = HttpResponse(data, content_type="text/csv")
    r["Content-Disposition"] = 'attachment; filename="import-problems.csv"'
    return r


@api_view(["GET"])
@permission_classes([IsPublisherMember])
def catalogue_template(request):
    r = HttpResponse(cat.template_csv(), content_type="text/csv")
    r["Content-Disposition"] = 'attachment; filename="zamcops-worklist-template.csv"'
    return r


@api_view(["GET"])
@permission_classes([IsPublisherMember])
def catalogue_report(request, pk):
    """Downloadable catalogue report (CSV): every work with its review status and ISWC state."""
    import csv

    c = _own_catalogue(request, pk)
    r = HttpResponse(content_type="text/csv")
    r["Content-Disposition"] = f'attachment; filename="catalogue-{c.pk}-report.csv"'
    w = csv.writer(r)
    w.writerow(["reference", "title", "status", "rejection_reason", "iswc_state", "iswc", "ownership"])
    for x in c.works.select_related("iswc"):
        i = getattr(x, "iswc", None)
        w.writerow([x.reference, x.title, x.status, x.rejection_reason, i.state if i else "", i.iswc if i else "", svc.reconcile(x)["status"]])
    return r


@api_view(["POST"])
@permission_classes([IsPublisherMember])
@_guard
def catalogue_pay(request, pk):
    c = _own_catalogue(request, pk)
    if c.song_count and not declared(request):
        return bad(TICK_FIRST)
    p = cat.start_payment_for(c)
    c.works.filter(status=Work.Status.DRAFT).update(declared_at=timezone.now())
    audit.log(request.user, "declaration.accept", c, c.name, request)
    return Response(payment_dict(p), status=201)


# ------------------------------------------------------------------ staff file access
def _serve(request, obj, perm, field="file"):
    if not request.user.is_staff or not request.user.has_perm(perm):
        return bad("You do not have access to this file.", 403)
    f = getattr(obj, field)
    if not f:
        raise Http404
    audit.log(request.user, "file.view", obj, f.name, request)
    resp = FileResponse(f.open("rb"))
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, no-store"
    resp["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return resp


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def staff_member_document(request, pk):
    d = get_object_or_404(MemberDocument.objects.select_related("member"), pk=pk)
    if d.member.is_publisher and not has_staff_role(request.user, "PUBLISHER_OFFICER"):
        return bad("Publisher files are handled by publisher officers.", 403)
    if not d.member.is_publisher and not has_staff_role(request.user, "MEMBERSHIP_OFFICER"):
        return bad("Member files are handled by membership officers.", 403)
    return _serve(request, d, "memberships.view_memberdocument")


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def staff_work_document(request, pk):
    from apps.repertoire.models import WorkDocument

    d = get_object_or_404(WorkDocument.objects.filter(work_scope(request.user, "work__")), pk=pk)
    return _serve(request, d, "repertoire.view_workdocument")


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def staff_recording(request, pk):
    from apps.repertoire.models import RecordingReference

    r = get_object_or_404(RecordingReference.objects.filter(work_scope(request.user, "work__")), pk=pk)
    return _serve(request, r, "repertoire.view_recordingreference")


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def staff_artwork(request, pk):
    """Front or back cover (?side=back) for officers whose scope includes the work."""
    w = get_object_or_404(Work.objects.filter(work_scope(request.user)), pk=pk)
    back = request.query_params.get("side") == "back"
    if w.album_id and not (w.artwork_back if back else w.artwork):
        return _serve(request, w.album, "repertoire.view_work", "artwork_back" if back else "artwork")
    return _serve(request, w, "repertoire.view_work", "artwork_back" if back else "artwork")


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def staff_album_receipt(request, pk):
    """The studio receipt uploaded once for an album, for officers whose scope includes one of its tracks."""
    from apps.repertoire.models import Album

    a = get_object_or_404(Album, pk=pk)
    if not Work.objects.filter(work_scope(request.user), album=a).exists():
        raise Http404
    return _serve(request, a, "repertoire.view_work", "receipt")


# ------------------------------------------------------------------ co-writers, cover art
NRC_RE = re.compile(r"^\s*\d{5,6}\s*/\s*\d{2}\s*/\s*\d\s*$")


def _member_hit(m: Member) -> dict:
    return {"party_id": svc.party_for_member(m).id, "name": m.legal_name, "stage_name": m.stage_name, "category": m.category,
            "category_label": m.get_category_display(), "member_number": m.member_number}


@api_view(["GET"])
@permission_classes([IsActiveMember])
def member_search(request):
    """Find people to credit, by legal or stage name (partial, 3+ letters) or by exact NRC number.
    Active members; with ?register=1 also everyone on the ZAMCOPS register. Reveals names, category and member number — never the NRC, IPI or any contact detail."""
    from apps.memberships.normalize import identity_hash, normalize_name

    from apps.zcore.ratelimit import hit

    q = (request.query_params.get("q") or "").strip()
    me = _member(request)
    if len(q) < 3:
        return Response({"results": [], "kind": "none"})
    if not hit(f"msearch:{request.user.id}", 60, 600):
        return bad("Too many searches. Wait a few minutes and try again.", 429)
    base = Member.objects.filter(status=Member.Status.ACTIVE).exclude(pk=me.pk)
    if NRC_RE.match(q):
        if not hit(f"nrclookup:{request.user.id}", 15, 3600):
            return bad("Too many ID lookups this hour. Search by name instead, or try later.", 429)
        found = base.filter(identity_hash=identity_hash("NRC", q)).first()
        audit.log(request.user, "member.nrc_lookup", me, "hit" if found else "miss", request)
        return Response({"kind": "nrc", "results": [_member_hit(found)] if found else []})
    key = normalize_name(q)
    members, register = people.find(q, me)
    rows = [_member_hit(m) for m in members]
    if request.query_params.get("register"):
        rows += [{**r, "party_id": None, "category": "", "category_label": "On the ZAMCOPS register", "member_number": None} for r in register]
    return Response({"kind": "name", "results": rows, "exact_key": key})


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def work_collaborator(request, pk):
    """Credit one person and give their share in a single step. party_id = a member found by search; name = someone not yet a member."""
    w = _own_work(request, pk)
    me = svc.party_for_member(_member(request))
    pct = request.data.get("percentage")
    role = request.data.get("role")
    if role not in Contribution.Role.values:
        return bad("Choose what they did on the work.")
    try:
        pct = Decimal(str(pct))
    except Exception:
        return bad("Enter their share as a number, e.g. 50.")
    if not Decimal("0") < pct <= Decimal("100"):
        return bad("A share must be between 0 and 100.")
    pid = request.data.get("party_id")
    if request.data.get("register_id"):
        party = people.register_party(request.data["register_id"])
    elif pid:
        party = Party.objects.filter(pk=pid).select_related("member").first()
        if not party or (party.id != me.id and not (party.member_id and party.member.status == Member.Status.ACTIVE)):
            return bad("That person is not an active ZAMCOPS member.")
    else:
        name = (request.data.get("name") or "").strip()
        if len(name) < 3:
            return bad("Enter their full name.")
        party = svc.nonmember_party(name)
    c = svc.set_collaborator(w, party, role, pct, request.user)
    out = work_dict(w, True)
    adv = None if party.is_member else invite_text(party.name)
    audit.log(request.user, "work.collaborator", w, f"{party.name} {role} {pct}%", request)
    return Response({**out, "advice": adv, "added": c.id}, status=201)


@api_view(["DELETE"])
@permission_classes([IsActiveMember])
@_guard
def work_collaborator_delete(request, pk, contribution_id):
    w = _own_work(request, pk)
    c = get_object_or_404(Contribution, pk=contribution_id, work=w)
    svc.remove_collaborator(w, c)
    return Response(work_dict(w, True))


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsActiveMember])
@parser_classes([MultiPartParser])
@_guard
def work_artwork(request, pk):
    from apps.repertoire.models import Work as W

    m = _member(request)
    w = get_object_or_404(W, pk=pk)
    mine = w.submitted_by_id == m.id
    credited = w.contributions.filter(party__member=m).exists() and w.status != "DRAFT"
    if not (mine or credited):
        raise Http404
    side = "back" if (request.data.get("side") or request.query_params.get("side")) == "back" else "front"
    if request.method == "GET":
        src = w.album if w.album_id else w
        f = src.artwork_back if side == "back" else src.artwork_thumb
        if not f and w.album_id:
            f = w.artwork_back if side == "back" else w.artwork_thumb
        if not f:
            raise Http404
        r = FileResponse(f.open("rb"), content_type="image/jpeg")
        r["Cache-Control"] = "private, max-age=3600"
        return r
    if not mine:
        raise Http404
    _editable(w)
    if w.album_id:
        return bad("This track is on an album. Covers are set once, on the album.", 409)
    if request.method == "DELETE":
        if side == "back":
            w.artwork_back.delete(save=False)
            w.artwork_back = None
            w.save(update_fields=["artwork_back"])
        else:
            w.artwork.delete(save=False)
            w.artwork_thumb.delete(save=False)
            w.artwork = w.artwork_thumb = None
            w.save(update_fields=["artwork", "artwork_thumb"])
        return Response(work_dict(w, True))
    f = request.FILES.get("file")
    if not f:
        return bad("Choose a picture.")
    from apps.zcore.uploads import validate_upload

    validate_upload(f, "image")
    f.seek(0)
    svc.make_thumbnail(w, f, side)
    return Response(work_dict(w, True))


@api_view(["GET"])
@permission_classes([IsActiveMember])
def collaborations(request):
    m = _member(request)
    mine = svc.party_for_member(m)
    out = []
    for c in svc.collaboration_requests(m):
        w = c.work
        share = sum((k.percentage for k in w.claims.all() if k.holder_id == c.party_id and k.kind == "COPYRIGHT_OWNERSHIP" and k.is_current), Decimal("0"))
        out.append({"id": c.id, "work_id": w.id, "title": w.title, "reference": w.reference, "has_artwork": bool(w.artwork_thumb),
                    "listed_by": w.submitted_by.display_name, "role": c.role, "role_label": c.get_role_display(), "share": str(share),
                    "confirmation": c.confirmation, "confirmation_label": c.get_confirmation_display(),
                    "needs_match": c.party_id != mine.id, "listed_as": c.party.name, "dispute_note": c.dispute_note, "work_status": w.status,
                    "until": timezone.localdate(since) + timedelta(days=credits.ANSWER_DAYS) if (since := c.told_at or w.submitted_at) else None})
    return Response(out)


@api_view(["GET"])
@permission_classes([IsActiveMember])
def performer_notices(request):
    """Songs that name this member as a performer only."""
    return Response([{"id": n.id, "title": n.work.title, "reference": n.work.reference, "listed_by": n.work.submitted_by.display_name, "until": timezone.localdate(n.told_at) + timedelta(days=credits.ANSWER_DAYS)}
                     for n in credits.notices(_member(request))])


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def performer_notice_answer(request, pk):
    m = _member(request)
    if request.data.get("wrote") not in (True, False):
        return bad("Choose one of the two answers.")
    case = credits.answer_notice(m, get_object_or_404(credits.PerformerNotice, pk=pk, member=m), request.data["wrote"], str(request.data.get("note") or ""))
    return Response({"case": case.pk if case else None})


@api_view(["POST"])
@permission_classes([IsActiveMember])
@_guard
def collaboration_respond(request, contribution_id):
    c = get_object_or_404(Contribution, pk=contribution_id)
    svc.respond_to_credit(_member(request), c, request.data.get("action", ""), request.data.get("note", ""))
    case = c.disputes.filter(status__in=["OPEN", "UNDER_REVIEW"]).values_list("pk", flat=True).first()
    return Response({"ok": True, "confirmation": Contribution.objects.get(pk=c.pk).confirmation, "case": case})


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsUnlockedMember])
@parser_classes([MultiPartParser])
def me_photo(request):
    """The member's own portrait, used on the membership ID card. Private: only the member and the officers reviewing them can see it."""
    m = _member(request)
    if request.method == "GET":
        if not m.photo:
            raise Http404
        r = FileResponse(m.photo.open("rb"), content_type="image/jpeg")
        r["Cache-Control"] = "private, no-store"
        return r
    if request.method == "DELETE":
        if m.photo:
            m.photo.delete(save=False)
            m.photo = None
            m.save(update_fields=["photo"])
        return Response(status=204)
    f = request.FILES.get("file")
    if not f:
        return bad("Choose a photo.")
    if f.size > 25 * 1024 * 1024:
        return bad("That photo is over 25 MB. Choose a smaller one, or take it again at a lower quality.", 413)
    try:
        ms.set_photo(m, f)
    except ms.MembershipError as e:
        return bad(str(e))
    audit.log(request.user, "member.photo", m, "", request)
    return Response({"has_photo": True})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def staff_member_photo(request, pk):
    m = get_object_or_404(Member, pk=pk)
    if m.is_publisher and not has_staff_role(request.user, "PUBLISHER_OFFICER"):
        return bad("Publisher files are handled by publisher officers.", 403)
    if not m.is_publisher and not has_staff_role(request.user, "MEMBERSHIP_OFFICER"):
        return bad("Member files are handled by membership officers.", 403)
    return _serve(request, m, "memberships.view_member", field="photo")


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def staff_member_signature(request, pk):
    """The member's drawn signature. Shared with ZAMCOPS (members are told it is private to them and ZAMCOPS)."""
    m = get_object_or_404(Member, pk=pk)
    if m.is_publisher and not has_staff_role(request.user, "PUBLISHER_OFFICER"):
        return bad("Publisher files are handled by publisher officers.", 403)
    if not m.is_publisher and not has_staff_role(request.user, "MEMBERSHIP_OFFICER"):
        return bad("Member files are handled by membership officers.", 403)
    return _serve(request, m, "memberships.view_member", field="signature")


@api_view(["GET"])
@permission_classes([IsUnlockedMember])
def membership_card(request):
    m = _member(request)
    if m.status != Member.Status.ACTIVE or not m.member_number:
        return bad("Your ID card is issued once your membership is approved.", 409)
    if not m.is_member:
        return bad("Your ID card is issued once your first work is approved.", 409)
    if not m.photo:
        return bad("Add your photo first — it is printed on the card.", 409)
    audit.log(request.user, "card.download", m, m.member_number, request)
    r = HttpResponse(pdfs.membership_card(m), content_type="application/pdf")
    r["Content-Disposition"] = f'attachment; filename="ZAMCOPS-ID-{m.member_number}.pdf"'
    return r


@api_view(["GET"])
@permission_classes([IsUnlockedMember])
def membership_card_image(request):
    m = _member(request)
    if not m.is_member or not m.photo:
        raise Http404
    side = "back" if request.query_params.get("side") == "back" else "front"
    r = HttpResponse(pdfs.membership_card_png(m, side), content_type="image/png")
    r["Cache-Control"] = "private, no-store"
    return r


def _letter(pdf: bytes, reference: str):
    r = HttpResponse(pdf, content_type="application/pdf")
    r["Content-Disposition"] = f'attachment; filename="ZAMCOPS-clearance-{reference}.pdf"'
    return r


def _album_letter(request, album):
    songs = svc.album_letter_songs(album)
    if not songs:
        return bad("The album's letter of clearance is issued once ZAMCOPS has decided on every song. An approved song has its own letter now.", 409)
    audit.log(request.user, "clearance.download", album, album.reference, request)
    return _letter(papers.album_letter(album, songs), album.reference)


def _clearable(w: Work) -> bool:
    return w.status == Work.Status.APPROVED


@api_view(["GET"])
@permission_classes([IsUnlockedMember])
def work_clearance(request, pk):
    """The Letter of Clearance for an approved work: the submitter, or a credited member of the work."""
    m = _member(request)
    w = get_object_or_404(Work.objects.select_related("submitted_by", "album", "on_behalf_of"), pk=pk)
    if not (w.submitted_by_id == m.id or w.contributions.filter(party__member=m).exists()):
        raise Http404
    if not _clearable(w):
        return bad("A letter of clearance is issued once ZAMCOPS approves the work.", 409)
    audit.log(request.user, "clearance.download", w, w.reference, request)
    return _letter(papers.song_letter(w), w.reference)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def staff_work_clearance(request, pk):
    if not request.user.is_staff:
        return bad("Staff only.", 403)
    w = get_object_or_404(Work.objects.filter(work_scope(request.user)).select_related("submitted_by", "album", "on_behalf_of"), pk=pk)
    if not _clearable(w):
        return bad("A letter of clearance exists only for approved works.", 409)
    audit.log(request.user, "clearance.download", w, w.reference, request)
    return _letter(papers.song_letter(w), w.reference)


@api_view(["GET"])
@permission_classes([IsUnlockedMember])
def album_clearance(request, pk):
    """One Letter of Clearance for the whole album, for the member who registered it."""
    return _album_letter(request, get_object_or_404(Album, pk=pk, member=_member(request)))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def staff_album_clearance(request, pk):
    """The same letter for staff, reached from any song on the album that they may see."""
    if not request.user.is_staff:
        return bad("Staff only.", 403)
    w = get_object_or_404(Work.objects.filter(work_scope(request.user), album__isnull=False).select_related("album__member"), pk=pk)
    return _album_letter(request, w.album)


def _verify_album(reference):
    a = Album.objects.select_related("member").filter(pk=int(reference[3:]), submitted_at__isnull=False).first()
    songs = [t for t in a.tracks.order_by("id") if _clearable(t)] if a else []
    if not songs or a.reference != reference:
        return Response({"found": False}, status=404)
    return Response({"found": True, "valid": True, "reference": a.reference, "title": a.title, "clearance_number": papers.letter_number(a), "registered_on": max(t.reviewed_at or t.created_at for t in songs),
                     "registered_by": a.member.legal_name, "member_number": a.member.member_number, "songs": [{"reference": t.reference, "title": t.title} for t in songs]})


@api_view(["GET"])
@permission_classes([AllowAny])
def verify_clearance(request, reference):
    if re.fullmatch(r"ZA-[0-9]{6,9}", reference):
        return _verify_album(reference)
    w = Work.objects.select_related("submitted_by").filter(reference=reference).first()
    if not w or w.status in {Work.Status.DRAFT, Work.Status.IMPORTED}:
        return Response({"found": False}, status=404)
    return Response({"found": True, "valid": _clearable(w), "reference": w.reference, "title": w.title, "clearance_number": papers.letter_number(w),
                     "registered_on": w.reviewed_at, "registered_by": w.submitted_by.legal_name, "member_number": w.submitted_by.member_number})


def _data_url(fieldfile) -> str:
    """A stored signature image as the data URL the form engine stamps."""
    import base64

    if not fieldfile:
        return ""
    with fieldfile.open("rb") as fh:
        return "data:image/png;base64," + base64.b64encode(fh.read()).decode()


@api_view(["GET"])
@permission_classes([AllowAny])
def blank_membership_form(request, category):
    """The society's own printable application form (Individual for composers and authors, Publisher for publishers), blank."""
    from . import officialforms as of

    cat = category.upper()
    if cat not in {Category.COMPOSER, Category.AUTHOR, Category.PUBLISHER}:
        raise Http404
    tpl = "publisher" if cat == Category.PUBLISHER else "individual"
    r = HttpResponse(of.blank_form(tpl), content_type="application/pdf")
    r["Content-Disposition"] = f'attachment; filename="ZAMCOPS-membership-form-{cat.lower()}.pdf"'
    return r


@api_view(["GET"])
@permission_classes([IsUnlockedMember])
def my_application_form(request):
    """The society's application form, filled in from what the member has entered and signed by them. It is not issued unsigned."""
    from . import officialforms as of

    m = _member(request)
    if not m.signature:
        return bad("Draw your signature first (My Membership → Your signature). The application form is issued signed.", 409)
    audit.log(request.user, "form.download", m, m.category, request)
    r = HttpResponse(of.application_form(m, _data_url(m.signature)), content_type="application/pdf")
    r["Content-Disposition"] = f'attachment; filename="ZAMCOPS-application-{m.member_number or m.id}.pdf"'
    return r


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsUnlockedMember])
@parser_classes([JSONParser, MultiPartParser])
def me_signature(request):
    """The member's own mark: drawn once on screen, kept privately, and stamped on the forms they sign."""
    import base64
    import io as _io

    from django.core.files.base import ContentFile
    from PIL import Image

    m = _member(request)
    if request.method == "GET":
        if not m.signature:
            raise Http404
        r = FileResponse(m.signature.open("rb"), content_type="image/png")
        r["Cache-Control"] = "private, no-store"
        return r
    if request.method == "DELETE":
        if m.signature:
            m.signature.delete(save=False)
            m.signature = None
            m.save(update_fields=["signature"])
        return Response(status=204)
    raw = request.data.get("image") or ""
    if hasattr(request.data, "get") and request.FILES.get("file"):
        data = request.FILES["file"].read()
    else:
        try:
            data = base64.b64decode(raw.split(",", 1)[-1])
        except Exception:
            return bad("That signature could not be read.")
    if not data or len(data) > 1_500_000:
        return bad("That signature image is empty or too large.")
    try:
        img = Image.open(_io.BytesIO(data))
        img.load()
    except Exception:
        return bad("That signature could not be read. Draw it again or upload a PNG.")
    img = img.convert("RGBA")
    if img.getbbox() is None or not img.getchannel("A").getbbox():
        return bad("The signature is blank. Draw it with your finger or mouse.")
    img = img.crop(img.getchannel("A").getbbox()) if img.getchannel("A").getextrema()[0] < 255 else img
    img.thumbnail((900, 300))
    out = _io.BytesIO()
    img.save(out, "PNG", optimize=True)
    if m.signature:
        m.signature.delete(save=False)
    m.signature.save(f"{m.pk}.png", ContentFile(out.getvalue()), save=False)
    m.save(update_fields=["signature"])
    audit.log(request.user, "member.signature", m, "", request)
    return Response({"has_signature": True})


@api_view(["GET"])
@permission_classes([IsUnlockedMember])
def my_deed(request):
    """Deed of Assignment: the member's mandate to ZAMCOPS on the society's own deed. Needs an active membership and the member's signature;
    the Society's counter-signature is stamped only if the Board Secretary's signature is on file."""
    from apps.memberships.models import OfficialSignature

    from . import officialforms as of

    m = _member(request)
    if m.status != Member.Status.ACTIVE or not m.member_number:
        return bad("The Deed of Assignment is issued once your membership is approved.", 409)
    if not m.signature:
        return bad("Add your signature first (My Membership → Your signature). It is signed on the deed.", 409)
    off = OfficialSignature.get(OfficialSignature.Office.BOARD_SECRETARY)
    audit.log(request.user, "deed.download", m, m.member_number, request, society_signed=bool(off))
    pdf = of.deed_of_assignment(m, m.registered_on or timezone.localdate(), _data_url(m.signature), off.image if off else "", off.officer_name if off else "")
    r = HttpResponse(pdf, content_type="application/pdf")
    r["Content-Disposition"] = f'attachment; filename="ZAMCOPS-deed-of-assignment-{m.member_number}.pdf"'
    r["X-Society-Signed"] = "1" if off else "0"
    return r


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
@parser_classes([JSONParser])
def staff_official_signatures(request):
    """Super administrators keep the Society's signatures (General Manager, Board Secretary). The images are never returned."""
    from apps.memberships.models import OfficialSignature

    u = request.user
    if not (u.is_staff and u.is_superuser and getattr(u, "is_2fa_enabled", False)):
        return bad("Only a super administrator with two-factor sign-in can manage official signatures.", 403)
    if request.method == "POST":
        import base64
        import io as _io

        from PIL import Image

        office = request.data.get("office")
        if office not in OfficialSignature.Office.values:
            return bad("Choose the General Manager or the Board Secretary.")
        name = (request.data.get("officer_name") or "").strip()
        if not name:
            return bad("The officer's name is required; it is printed under the signature.")
        try:
            img = Image.open(_io.BytesIO(base64.b64decode((request.data.get("image") or "").split(",", 1)[-1])))
            img.load()
            img = img.convert("RGBA")
        except Exception:
            return bad("That signature image could not be read. Upload a transparent PNG.")
        img.thumbnail((1200, 400))
        out = _io.BytesIO()
        img.save(out, "PNG", optimize=True)
        OfficialSignature.objects.update_or_create(office=office, defaults={"officer_name": name, "officer_title": (request.data.get("officer_title") or "").strip(),
                                                   "image": "data:image/png;base64," + base64.b64encode(out.getvalue()).decode(), "updated_by": u.shown_name})
        audit.log(u, "official_signature.set", None, office, request)
    return Response([{"office": o.office, "office_label": o.get_office_display(), "officer_name": o.officer_name, "officer_title": o.officer_title, "updated_at": o.updated_at, "updated_by": o.updated_by}
                     for o in OfficialSignature.objects.all()])

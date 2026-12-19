from functools import wraps

import segno
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from core import audit
from core.models import Notification, User
from core.ratelimit import ratelimit
from memberships import services as ms
from memberships.models import Category, Member, Tariff
from memberships.tariffs import catalogue_fee
from repertoire import catalogue as cat
from repertoire import iswc as iswc_mod
from repertoire import services as svc
from repertoire.models import AlternativeTitle, CatalogueSubmission, Contribution, Party, RightsClaim, Work

from . import forms

SLUGS = {"composer": Category.COMPOSER, "author": Category.AUTHOR, "publisher": Category.PUBLISHER}


def member_required(view):
    @wraps(view)
    @login_required
    def wrapped(request, *a, **kw):
        m = getattr(request.user, "member", None)
        if m is None:
            return redirect("portal:home")
        request.member = m
        return view(request, *a, **kw)

    return wrapped


def active_required(view):
    @wraps(view)
    @member_required
    def wrapped(request, *a, **kw):
        if request.member.status != Member.Status.ACTIVE:
            messages.info(request, "This is available once your membership is approved and active.")
            return redirect("portal:dashboard")
        return view(request, *a, **kw)

    return wrapped


def publisher_required(view):
    @wraps(view)
    @active_required
    def wrapped(request, *a, **kw):
        if not request.member.is_publisher:
            raise Http404
        return view(request, *a, **kw)

    return wrapped


def _fees():
    out = {}
    for c in Category.values:
        try:
            out[c] = {"first": Tariff.current("MEMBERSHIP_FIRST", c).amount, "renewal": Tariff.current("MEMBERSHIP_RENEWAL", c).amount}
        except Exception:
            out[c] = None
    return out


def privacy(request):
    from django.conf import settings

    return render(request, "portal/privacy.html", {"version": settings.PRIVACY_NOTICE_VERSION})


def home(request):
    try:
        block = Tariff.current("CATALOGUE_BLOCK")
    except Exception:
        block = None
    return render(request, "portal/home.html", {"fees": _fees(), "block": block})


@ratelimit("register", limit=20, window=3600)
def register(request, slug):
    category = SLUGS.get(slug) or None
    if not category:
        raise Http404
    if request.user.is_authenticated and hasattr(request.user, "member"):
        return redirect("portal:dashboard")
    form = forms.RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            with transaction.atomic():
                user = User.objects.create_user(email=d["email"], password=d["password"])
                m = Member.objects.create(user=user, category=category, legal_name=d["legal_name"], email=d["email"], phone=d["phone"])
                ms.record_consent(m)
                svc.party_for_member(m)
        except IntegrityError:
            form.add_error(None, "Those details match an existing member. Sign in, or contact ZAMCOPS.")
        else:
            login(request, user, backend="core.auth.EmailBackend")
            audit.log(user, "member.register", m, category, request)
            messages.success(request, "Account created. Your progress is saved — finish your application whenever you like.")
            return redirect("portal:application")
    return render(request, "portal/register.html", {"form": form, "category": category, "slug": slug, "fees": _fees()[category]})


@member_required
def dashboard(request):
    m = request.member
    today = timezone.localdate()
    counts = {r["status"]: r["n"] for r in m.submitted_works.values("status").annotate(n=Count("id"))}
    total = sum(counts.values())
    bar = [(k, label, counts.get(k, 0), round(100 * counts.get(k, 0) / total) if total else 0)
           for k, label in (("APPROVED", "Approved"), ("SUBMITTED", "In review"), ("DRAFT", "Draft"), ("REJECTED", "Needs changes"))]
    days_left = term_pct = None
    if m.expires_on and m.registered_on:
        days_left = (m.expires_on - today).days
        span = max((m.expires_on - (m.periods.first().starts_on if m.periods.exists() else m.registered_on)).days, 1)
        term_pct = max(0, min(100, round(100 * (span - max(days_left, 0)) / span)))
    # one merged, newest-first activity feed built from real records
    feed = [(n.created_at, "bell", n.title, n.body) for n in m.user.notifications.all()[:8]]
    feed += [(p.created_at, "pay", f"{p.get_purpose_display()} — K{p.amount:.0f} {p.get_status_display().lower()}", p.reference) for p in m.payments.all()[:6]]
    feed += [(w.created_at, "music", f"{w.title} — {w.get_status_display().lower()}", w.reference) for w in m.submitted_works.all()[:6]]
    feed.sort(key=lambda x: x[0], reverse=True)
    ctx = {
        "m": m, "phase": ms.current_status(m), "days_left": days_left, "term_pct": term_pct,
        "payments": m.payments.all()[:5], "works": m.submitted_works.all()[:5], "work_total": total, "work_bar": bar,
        "counts": counts, "activity": feed[:8],
        "open_payment": m.payments.filter(status="PENDING").first(),
        "catalogues": m.catalogues.all()[:5] if m.is_publisher else [],
        "iswcs": [w for w in m.submitted_works.select_related("iswc").all()[:50] if hasattr(w, "iswc")][:6],
        "missing": ms.missing_fields(m) if m.status == Member.Status.DRAFT else [],
        "paid_total": sum(p.amount for p in m.payments.filter(status__in=["SUCCEEDED", "PARTIALLY_REFUNDED"])),
    }
    return render(request, "portal/dashboard.html", ctx)


@member_required
def application(request):
    m = request.member
    if m.status not in {Member.Status.DRAFT, Member.Status.PENDING_PAYMENT}:
        return redirect("portal:dashboard")
    publisher = m.is_publisher
    Form = forms.PublisherProfileForm if publisher else forms.PersonProfileForm
    kw = {} if publisher else {"author": m.category == Category.AUTHOR}
    form = Form(request.POST or None, request.FILES or None, instance=m, **kw)
    doc_form = forms.DocumentForm(publisher=publisher)
    rep_form = forms.RepresentativeForm()
    if request.method == "POST" and request.POST.get("_do") == "save":
        if form.is_valid():
            form.save()
            messages.success(request, "Saved. You can come back and finish later.")
            return redirect("portal:application")
    elif request.method == "POST" and request.POST.get("_do") == "doc":
        doc_form = forms.DocumentForm(request.POST, request.FILES, publisher=publisher)
        if doc_form.is_valid():
            d = doc_form.save(commit=False)
            d.member = m
            d.save()
            messages.success(request, "Document uploaded.")
            return redirect("portal:application")
    elif request.method == "POST" and request.POST.get("_do") == "rep" and publisher:
        rep_form = forms.RepresentativeForm(request.POST)
        if rep_form.is_valid():
            r = rep_form.save(commit=False)
            r.member = m
            r.save()
            return redirect("portal:application")
    elif request.method == "POST" and request.POST.get("_do") == "submit":
        if form.is_valid():
            form.save()
            try:
                p = ms.submit_application(m)
            except ms.MembershipError as e:
                messages.error(request, str(e))
            else:
                return redirect("payments:pay", reference=p.reference)
    return render(request, "portal/application.html", {
        "m": m, "form": form, "doc_form": doc_form, "rep_form": rep_form, "docs": m.documents.all(), "reps": m.representatives.all(),
        "missing": ms.missing_fields(m), "fee": Tariff.current("MEMBERSHIP_FIRST", m.category).amount,
    })


@member_required
def renew(request):
    m = request.member
    try:
        fee = Tariff.current("MEMBERSHIP_RENEWAL", m.category).amount
    except Exception:
        fee = None
    if request.method == "POST":
        try:
            p = ms.start_renewal(m)
        except ms.MembershipError as e:
            messages.error(request, str(e))
        else:
            return redirect("payments:pay", reference=p.reference)
    return render(request, "portal/renew.html", {"m": m, "fee": fee, "phase": ms.current_status(m)})


@active_required
def card(request):
    m = request.member
    url = request.build_absolute_uri(reverse("portal:verify", args=[m.member_number]))
    qr = segno.make(url, error="m").svg_inline(scale=4, border=1)
    return render(request, "portal/card.html", {"m": m, "qr": qr, "phase": ms.current_status(m)})


def verify(request, number):
    """Public: confirms a card is genuine and current. Shows name, category and validity only — nothing private."""
    m = Member.objects.filter(member_number=number).first()
    valid = bool(m and m.status == Member.Status.ACTIVE and m.expires_on and m.expires_on >= timezone.localdate())
    return render(request, "portal/verify.html", {"m": m, "valid": valid, "number": number}, status=200 if m else 404)


@member_required
def notifications(request):
    qs = request.user.notifications.order_by("-created_at")
    return render(request, "portal/notifications.html", {"items": qs[:50]})


@member_required
def payments_list(request):
    return render(request, "portal/payments.html", {"payments": request.member.payments.select_related("receipt")})


# ------------------------------------------------------------------ works
def _own_work(request, pk) -> Work:
    return get_object_or_404(Work, pk=pk, submitted_by=request.member)


@active_required
def works(request):
    return render(request, "portal/works.html", {"works": request.member.submitted_works.select_related("iswc").all()})


@active_required
def work_new(request):
    m = request.member
    form = forms.WorkForm(request.POST or None, publisher=m.is_publisher)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        extra = {}
        if m.is_publisher and d.get("on_behalf_of"):
            extra["on_behalf_of"] = svc.find_or_create_party(d["on_behalf_of"])
        w = svc.create_work(m, d["title"], work_type=d["work_type"], language=d["language"], lyrics=d["lyrics"],
                            existing_cwr_reference=d["existing_cwr_reference"], **extra)
        for line in (d.get("alt_titles") or "").splitlines():
            if line.strip():
                AlternativeTitle.objects.create(work=w, title=line.strip())
        if not m.is_publisher:  # a composer/author is, by default, a creator of their own work
            role = {"COMPOSER": "COMPOSER", "AUTHOR": "AUTHOR"}[m.category]
            svc.add_contribution(w, svc.party_for_member(m), role)
        return redirect("portal:work", pk=w.pk)
    return render(request, "portal/work_new.html", {"form": form})


@active_required
def work(request, pk):
    w = _own_work(request, pk)
    editable = w.status in {Work.Status.DRAFT, Work.Status.REJECTED}
    forms_ = {
        "contrib": forms.ContributionForm(), "claim": forms.ClaimForm(), "doc": forms.WorkDocForm(),
        "audio": forms.AudioForm(), "iswc": forms.ISWCForm(),
    }
    if request.method == "POST":
        act = request.POST.get("_do")
        try:
            if act == "contrib" and editable:
                f = forms.ContributionForm(request.POST)
                if f.is_valid():
                    d = f.cleaned_data
                    svc.add_contribution(w, svc.find_or_create_party(d["name"], d["ipi"]), d["role"])
                    return redirect("portal:work", pk=w.pk)
                forms_["contrib"] = f
            elif act == "claim" and editable:
                f = forms.ClaimForm(request.POST)
                if f.is_valid():
                    d = f.cleaned_data
                    holder = svc.find_or_create_party(d["holder"])
                    src = RightsClaim.Source.PUBLISHER if request.member.is_publisher else RightsClaim.Source.MEMBER
                    svc.add_claim(w, d["kind"], holder, d["percentage"], d["rights_category"], d["territory"], src, request.user)
                    return redirect("portal:work", pk=w.pk)
                forms_["claim"] = f
            elif act == "claim_delete" and editable:
                c = get_object_or_404(RightsClaim, pk=request.POST.get("id"), work=w, superseded_at__isnull=True)
                if c.verification != "VERIFIED":
                    c.delete()
                    svc.reconcile(w)
                return redirect("portal:work", pk=w.pk)
            elif act == "doc" and editable:
                f = forms.WorkDocForm(request.POST, request.FILES)
                if f.is_valid():
                    d = f.save(commit=False)
                    d.work = w
                    d.save()
                    return redirect("portal:work", pk=w.pk)
                forms_["doc"] = f
            elif act == "audio" and editable:
                f = forms.AudioForm(request.POST, request.FILES)
                if f.is_valid():
                    a = f.save(commit=False)
                    a.work = w
                    a.save()
                    return redirect("portal:work", pk=w.pk)
                forms_["audio"] = f
            elif act == "iswc" and not hasattr(w, "iswc"):
                f = forms.ISWCForm(request.POST)
                if f.is_valid():
                    iswc_mod.declare_existing(w, f.cleaned_data["iswc"], request.user)
                    return redirect("portal:work", pk=w.pk)
                forms_["iswc"] = f
            elif act == "submit":
                svc.submit_work(w)
                messages.success(request, "Submitted for review.")
                return redirect("portal:work", pk=w.pk)
            elif act == "request_iswc":
                iswc_mod.request_allocation(w, request.user)
                messages.success(request, "ISWC allocation requested. An officer will submit it to the agency.")
                return redirect("portal:work", pk=w.pk)
        except (svc.RepertoireError, iswc_mod.ISWCError, ValidationError) as e:
            messages.error(request, "; ".join(getattr(e, "messages", [str(e)])))
    rec = getattr(w, "iswc", None)
    return render(request, "portal/work.html", {
        "w": w, "editable": editable, "forms": forms_, "claims": w.claims.select_related("holder").all(),
        "contribs": w.contributions.select_related("party"), "recon": svc.reconcile(w), "iswc": rec,
        "docs": w.documents.all(), "audio": w.recordings.all(), "alts": w.alt_titles.all(),
    })


# -------------------------------------------------------------- catalogues
@publisher_required
def catalogues(request):
    form = forms.CatalogueForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        c = CatalogueSubmission.objects.create(publisher=request.member, name=form.cleaned_data["name"])
        return redirect("portal:catalogue", pk=c.pk)
    return render(request, "portal/catalogues.html", {"items": request.member.catalogues.all(), "form": form, "block": Tariff.current("CATALOGUE_BLOCK")})


@publisher_required
def catalogue(request, pk):
    c = get_object_or_404(CatalogueSubmission, pk=pk, publisher=request.member)
    form, result = forms.ImportForm(), None
    if request.method == "POST":
        act = request.POST.get("_do")
        if act == "import":
            form = forms.ImportForm(request.POST, request.FILES)
            if form.is_valid():
                f = form.cleaned_data["file"]
                if f.size > 5 * 1024 * 1024:
                    messages.error(request, "That file is over 5 MB. Split it into smaller batches.")
                else:
                    result = cat.import_works(c, f.name, f.read(), request.user)
                    request.session["import_errors"] = result.error_csv() if result.errors else ""
                    messages.success(request, f"{result.created} work(s) added.") if result.created else None
        elif act == "pay":
            try:
                p = cat.start_payment_for(c)
                return redirect("payments:pay", reference=p.reference)
            except svc.RepertoireError as e:
                messages.error(request, str(e))
    return render(request, "portal/catalogue.html", {
        "c": c, "form": form, "result": result, "works": c.works.all()[:200],
        "next_block_at": ((c.song_count // 10) + 1) * 10, "has_errors": bool(request.session.get("import_errors")),
    })


@publisher_required
def catalogue_template(request):
    r = HttpResponse(cat.template_csv(), content_type="text/csv")
    r["Content-Disposition"] = 'attachment; filename="zamcops-worklist-template.csv"'
    return r


@publisher_required
def catalogue_errors(request):
    data = request.session.get("import_errors") or ""
    if not data:
        raise Http404
    r = HttpResponse(data, content_type="text/csv")
    r["Content-Disposition"] = 'attachment; filename="import-problems.csv"'
    return r

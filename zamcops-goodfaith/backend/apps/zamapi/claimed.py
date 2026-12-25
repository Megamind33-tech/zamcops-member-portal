"""People on the ZAMCOPS register: who has claimed their portal account, who has not, and what each one is waiting for."""
import csv
from collections import Counter

from django.db.models import Exists, OuterRef, Q, Subquery
from django.http import HttpResponse
from rest_framework.response import Response

from apps.memberships.models import Member
from apps.payments.models import Payment
from apps.wipo import invites
from apps.wipo.models import WipoName, WipoParty
from apps.zcore import audit
from apps.zcore.access import can_open
from apps.zcore.roles import role_names

from .staff import MEMBERSHIP, PUBLISHER, _member_scope, _page, staff_only

S = Member.Status
CONFIRMED = WipoName.objects.filter(member=OuterRef("pk"), match=WipoName.Match.CONFIRMED)
CLAIMED = ~Q(user__password__startswith="!") & ~Q(user__password="")
# The fee is in and the activation is left
PAID = Q(fee_paid_at__isnull=False, status=S.PENDING_PAYMENT)
UNPAID = Q(status=S.LAPSED) | Q(fee_paid_at__isnull=True, status__in=[S.PENDING_PAYMENT, S.ACTIVE])
STAGES = {"paid": PAID, "unpaid": UNPAID, "active": Q(status=S.ACTIVE, fee_paid_at__isnull=False)}

# code: (what is holding them up, who has to act)
REASONS = {
    "activate": ("Paid, but not activated yet", "ZAMCOPS"),
    "failed": ("Tried to pay, but the payment failed", "Member"),
    "started": ("Started a payment and did not finish it", "Member"),
    "not_tried": ("Claimed, but has not tried to pay", "Member"),
    "window": ("Ran out of time to finish registering, and must pay again", "Member"),
    "renew": ("Membership ended and was not renewed", "Member"),
    "no_work": ("Active. No approved work in the portal yet", "Member"),
    "done": ("Active", ""),
    # not claimed yet
    "invite": ("Not invited yet", "ZAMCOPS"),
    "remind": ("Invited over a week ago. Can be reminded", "ZAMCOPS"),
    "sent": ("Invited in the last week", "Member"),
    "queued": ("Invitation is waiting to go out", "ZAMCOPS"),
    "enough": ("Had an invitation and 2 reminders. Call them", "ZAMCOPS"),
    "no_email": ("No email address on the register", "ZAMCOPS"),
    "shared": ("Shares an email address with another member", "ZAMCOPS"),
    "taken": ("Has another account with this email, not linked to this record", "ZAMCOPS"),
    "failed_email": ("The email address does not work", "ZAMCOPS"),
    "stopped": ("Asked for no more emails. Call them", "ZAMCOPS"),
    "no_number": ("No IPI number or WIPO Connect ID", "ZAMCOPS"),
    "imported": ("Added by ZAMCOPS, has not claimed the account", "Member"),
}


def on_register(qs):
    """Members imported from WIPO Connect or added by ZAMCOPS. Anyone who registers through the portal is an applicant and is not here."""
    return qs.filter(legacy_import=True)


def paid_and_waiting(scope):
    """They claimed the account and paid, so they are listed as members while the last step is done."""
    return on_register(scope).filter(CLAIMED, PAID)


def reason(m) -> str:
    """What a claimed account is waiting for: a key of REASONS. Reads the marks added by _claimed."""
    if m.status == S.LAPSED:
        return "renew" if m.confirmed_at else "window"
    if m.fee_paid_at:
        return "activate" if m.status == S.PENDING_PAYMENT else "done" if m.confirmed_at else "no_work"
    if m.last_payment in (Payment.Status.FAILED, Payment.Status.CANCELLED):
        return "failed"
    if m.last_payment == Payment.Status.PENDING:
        return "started"
    return "not_tried"


def _claimed(qs):
    last = Payment.objects.filter(member=OuterRef("pk"), purpose__in=["ACTIVATION", "MEMBERSHIP_FIRST"]).order_by("-id")
    return on_register(qs).filter(CLAIMED).annotate(last_payment=Subquery(last.values("status")[:1]))


def _row(m, why):
    text, who = REASONS[why]
    return {"id": m.id, "name": m.legal_name, "number": m.member_number or m.ipi_number, "category_label": m.get_category_display(), "phone": m.phone, "email": m.email,
            "claimed_on": m.privacy_consent_at if m.user.has_usable_password() else None, "paid_on": m.fee_paid_at, "why": why, "text": text, "who": who, "link": f"/staff/applications/{m.id}"}


def _claimed_rows(scope, stage):
    qs = _claimed(scope).filter(STAGES[stage]).select_related("user").order_by("-fee_paid_at" if stage != "unpaid" else "-privacy_consent_at", "-id")
    return [_row(m, reason(m)) for m in qs]


def _unclaimed_rows(user, scope):
    qs = scope.filter(legacy_import=True, status=S.PENDING_PAYMENT, user__is_active=True).exclude(CLAIMED)
    out = []
    if can_open(user, "wipo"):
        qs = qs.annotate(wipo=Exists(CONFIRMED)).filter(wipo=False)  # the linked ones are in the directory
        names = set(role_names(user))
        kinds = {t for t, r in (("N", MEMBERSHIP), ("L", PUBLISHER)) if r in names or "SUPER_ADMIN" in names}
        types = dict(WipoParty.objects.values_list("id", "party_type"))
        for i, state, _ in invites.directory():
            company = types.get(i.party_id) == "L"
            if state == "opened" or ("L" if company else "N") not in kinds:
                continue
            why = "failed_email" if state == "failed" else state
            text, who = REASONS[why]
            out.append({"id": f"w{i.party_id}", "name": i.name, "number": i.ipi or i.wipo_id, "category_label": "Publisher" if company else "Composer or author", "phone": "", "email": i.email,
                        "claimed_on": None, "paid_on": None, "why": why, "text": text, "who": who, "link": f"/staff/rights-owners/{i.party_id}"})
    out += [_row(m, "imported") for m in qs.select_related("user")]
    return sorted(out, key=lambda r: r["name"].lower())


def _rows(request):
    scope = Member.objects.filter(_member_scope(request.user))
    stage = request.query_params.get("stage", "paid")
    return _unclaimed_rows(request.user, scope) if stage == "unclaimed" else _claimed_rows(scope, stage if stage in STAGES else "paid")


def _pick(request, rows):
    if why := request.query_params.get("why"):
        rows = [r for r in rows if r["why"] == why]
    if q := request.query_params.get("q", "").strip().lower():
        digits = q.replace(" ", "")
        rows = [r for r in rows if q in r["name"].lower() or q in r["email"].lower() or digits in r["phone"].replace(" ", "") or digits in (r["number"] or "").lower()]
    return rows


class _List(list):
    def count(self):  # what _page asks a queryset for
        return len(self)


@staff_only(MEMBERSHIP, PUBLISHER)
def claimed(request):
    rows = _rows(request)
    r = _page(request, _List(_pick(request, rows)), lambda x: x)
    base = _claimed(Member.objects.filter(_member_scope(request.user)))
    r.data["counts"] = {k: base.filter(f).count() for k, f in STAGES.items()}
    r.data["counts"]["unclaimed"] = len(rows) if request.query_params.get("stage") == "unclaimed" else len(_unclaimed_rows(request.user, Member.objects.filter(_member_scope(request.user))))
    r.data["reasons"] = [{"why": k, "text": REASONS[k][0], "count": n} for k, n in Counter(x["why"] for x in rows).most_common()]
    return r


@staff_only(MEMBERSHIP, PUBLISHER)
def claimed_export(request):
    rows = _pick(request, _rows(request))
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="zamcops-claimed-accounts.csv"'
    w = csv.writer(resp)
    w.writerow(["Name", "Number", "Category", "Phone", "Email", "Claimed on", "Paid on", "Where they are", "Who has to act"])
    for r in rows:
        w.writerow([r["name"], r["number"] or "", r["category_label"], r["phone"], r["email"], f"{r['claimed_on']:%Y-%m-%d}" if r["claimed_on"] else "",
                    f"{r['paid_on']:%Y-%m-%d}" if r["paid_on"] else "", r["text"], r["who"]])
    audit.log(request.user, "member.export_claimed", None, f"Exported {len(rows)} people ({request.query_params.get('stage', 'paid')})", request)
    return resp


def waiting_marks(ids) -> dict[int, str]:
    """For the members list: what each of these is waiting for, in words."""
    return {m.id: REASONS[reason(m)][0] for m in _claimed(Member.objects.filter(pk__in=ids)).filter(PAID)}


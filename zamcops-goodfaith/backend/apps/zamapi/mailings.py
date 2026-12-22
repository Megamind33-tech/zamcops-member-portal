"""Staff bulk email, and the public link that stops it."""
from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.zcore import audit
from apps.zcore import mailing as ml
from apps.zcore.models import EmailOptOut, EmailStop, Mailing, MailingRecipient
from apps.zcore.ratelimit import hit

from .staff import MEMBERSHIP, _page, staff_only
from .views import bad


def _row(m: Mailing, tally: dict) -> dict:
    n = {s.lower(): tally.get(s, 0) for s in MailingRecipient.Status.values}
    return {"id": m.id, "subject": m.subject, "body": m.body, "audience": m.audience, "audience_label": ml.AUDIENCES.get(m.audience, m.audience),
            "status": m.status, "status_label": m.get_status_display(), "problem": m.problem, "created_at": m.created_at, "started_at": m.started_at,
            "finished_at": m.finished_at, "by": (m.sent_by or m.created_by).shown_name if (m.sent_by or m.created_by) else "", "total": sum(tally.values()),
            "counts": n, "stalled": ml.stalled(m)}


def _tallies(ids) -> dict:
    out: dict = {}
    for r in MailingRecipient.objects.filter(mailing_id__in=ids).order_by().values("mailing_id", "status").annotate(n=Count("id")):
        out.setdefault(r["mailing_id"], {})[r["status"]] = r["n"]
    return out


def _one(m: Mailing) -> dict:
    d = _row(m, _tallies([m.id]).get(m.id, {}))
    d["failed"] = list(m.recipients.filter(status=MailingRecipient.Status.FAILED).values("id", "name", "email", "error")[:100])
    return d


@staff_only(MEMBERSHIP)
def mailings(request):
    if request.method == "POST":
        try:
            return Response(_one(ml.save_draft(None, request.user, request.data, request)), status=201)
        except ml.MailingError as e:
            return bad(str(e))
    qs = Mailing.objects.select_related("sent_by", "created_by")
    r = _page(request, qs, lambda m: m)
    t = _tallies([m.id for m in r.data["results"]])
    r.data["results"] = [_row(m, t.get(m.id, {})) for m in r.data["results"]]
    size = ml.sizes()
    r.data.update(ready=ml.ready(), daily_limit=ml.daily_limit(), left_today=ml.left_today(), opted_out=EmailOptOut.objects.count() + EmailStop.objects.count(), test_to=request.user.email,
                  audiences=[{"key": k, "label": v, "count": size["audiences"][k]} for k, v in ml.AUDIENCES.items()], invites=size["invites"])
    return r


@staff_only(MEMBERSHIP)
def invited(request):
    """Who has been invited, how often, and whether they have opened their account."""
    from apps.wipo.invites import people_sent

    rows = people_sent()
    counts = {k: sum(r["state"] == k for r in rows) for k in ("waiting", "opened", "failed", "queued")}
    if state := request.query_params.get("state"):
        rows = [r for r in rows if r["state"] == state]
    if q := (request.query_params.get("q") or "").strip().lower():
        rows = [r for r in rows if q in r["name"].lower() or q in r["email"]]
    size, page = 30, max(int(request.query_params.get("page", 1) or 1), 1)
    return Response({"total": len(rows), "page": page, "pages": max((len(rows) + size - 1) // size, 1), "results": rows[(page - 1) * size: page * size], "counts": counts})


@staff_only(MEMBERSHIP)
def mailing(request, pk):
    m = get_object_or_404(Mailing, pk=pk)
    if request.method == "POST":
        try:
            m = ml.save_draft(m, request.user, request.data, request)
        except ml.MailingError as e:
            return bad(str(e))
    return Response(_one(m))


@staff_only(MEMBERSHIP)
def mailing_action(request, pk, action):
    if request.method != "POST":
        return bad("POST only.", 405)
    m = get_object_or_404(Mailing, pk=pk)
    try:
        if action == "test":
            if not hit(f"mail-test:{request.user.pk}", 10, 3600):
                return bad("Too many test emails. Try again in an hour.", 429)
            ml.send_test(m, request.user)
        elif action == "send":
            m = ml.start(m, request.user, request.data.get("count"), request, request.data.get("limit"))
        elif action == "stop":
            m = ml.stop(m, request.user, request)
        elif action == "resume":
            m = ml.resume(m, request.user, request)
        elif action == "delete":
            if m.status != Mailing.Status.DRAFT:
                return bad("Only a draft can be deleted.", 409)
            audit.log(request.user, "email.delete", m, f"Deleted the draft “{m.subject}”", request)
            m.delete()
            return Response({"deleted": True})
        else:
            return bad("Unknown action.", 404)
    except ml.MailingError as e:
        return bad(str(e), 409)
    m.refresh_from_db()
    return Response(_one(m))


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def unsubscribe(request):
    """One click from the mail app, or the button on /unsubscribe. The signed link is the proof; nothing about the person is shown."""
    who = ml.read_token(request.query_params.get("t") or request.data.get("t") or "")
    from apps.accounts.models import User

    out = str(request.data.get("undo") or "") != "1"
    if isinstance(who, dict):
        found = ml.set_party_stop(who["party"], out)
    elif found := bool(who and User.objects.filter(pk=who).exists()):
        ml.set_opt_out(who, out)
    if not found:
        return bad("This link is not complete. Open it again from the email.")
    return Response({"unsubscribed": out})

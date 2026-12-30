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
            "finished_at": m.finished_at, "picked": bool(m.chosen), "by": (m.sent_by or m.created_by).shown_name if (m.sent_by or m.created_by) else "", "total": sum(tally.values()),
            "counts": n, "stalled": ml.stalled(m)}


def _tallies(ids) -> dict:
    out: dict = {}
    for r in MailingRecipient.objects.filter(mailing_id__in=ids).order_by().values("mailing_id", "status").annotate(n=Count("id")):
        out.setdefault(r["mailing_id"], {})[r["status"]] = r["n"]
    return out


def _person(p) -> dict:
    return {"id": p[0], "name": p[1], "email": p[2], "number": p[3]}


def _chosen(m: Mailing, group=None) -> list[dict]:
    """The people picked for a draft who can still get it."""
    if not m.chosen or m.status != Mailing.Status.DRAFT:
        return []
    picked = set(m.chosen)
    return [_person(p) for p in (ml.group(m.audience) if group is None else group) if p[0] in picked]


def _one(m: Mailing) -> dict:
    d = _row(m, _tallies([m.id]).get(m.id, {}))
    d["failed"] = list(m.recipients.filter(status=MailingRecipient.Status.FAILED).values("id", "name", "email", "error")[:100])
    d["chosen"] = _chosen(m)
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
    rows = r.data["results"]
    t = _tallies([m.id for m in rows])
    groups = {k: ml.group(k) for k in {m.audience for m in rows if m.chosen and m.status == Mailing.Status.DRAFT}}
    r.data["results"] = [{**_row(m, t.get(m.id, {})), "chosen": _chosen(m, groups.get(m.audience))} for m in rows]
    size = ml.sizes()
    r.data.update(ready=ml.ready(), daily_limit=ml.daily_limit(), left_today=ml.left_today(), opted_out=EmailOptOut.objects.count() + EmailStop.objects.count(), test_to=request.user.email,
                  audiences=[{"key": k, "label": v, "count": size["audiences"][k]} for k, v in ml.AUDIENCES.items()], invites=size["invites"])
    return r


# what the page groups the rights owners into; the rest cannot be emailed, each with its reason
SHOW = {"invite": ("invite",), "remind": ("remind",), "sent": ("sent", "queued", "remind", "enough"), "opened": ("opened",), "no_email": ("no_email",), "cannot": ("no_email", "shared", "taken", "failed", "stopped", "no_number")}


@staff_only(MEMBERSHIP)
def people(request):
    """The people behind the numbers, with a search: a group (?audience=), one sending (?mailing=), or every rights owner and where they stand (?show=)."""
    from apps.wipo.invites import STATES, directory

    qp, extra = request.query_params, {}
    if pk := qp.get("mailing"):
        m = get_object_or_404(Mailing, pk=pk if pk.isdigit() else 0)
        rows = [{"id": r.id, "name": r.name, "email": r.email, "number": "", "state": r.status, "label": r.error or r.get_status_display()} for r in m.recipients.all()]
    elif key := qp.get("audience"):
        try:
            rows = [_person(p) for p in ml.group(key)]
        except ml.MailingError as e:
            return bad(str(e))
    else:
        found = directory()
        extra["counts"] = {k: sum(s in states for _, s, _ in found) for k, states in SHOW.items()} | {"all": len(found)}
        want = SHOW.get(qp.get("show", ""))
        rows = sorted(({"id": i.party_id, "name": i.name, "email": i.email, "number": i.ipi or i.wipo_id, "wipo_id": i.wipo_id, "state": s, "label": STATES[s], "times": h.times if h else 0, "last": h.last if h else None}
                       for i, s, h in found if not want or s in want), key=lambda r: r["name"].casefold())
    for word in (qp.get("q") or "").casefold().split():  # every word, in any order: "Banda John" finds John Banda
        rows = [r for r in rows if word in f"{r['name']} {r['email']} {r['number']} {r.get('wipo_id', '')}".casefold()]
    size, raw = 30, qp.get("page", "1")
    page = max(int(raw) if raw.isdigit() else 1, 1)
    return Response({"total": len(rows), "page": page, "pages": max((len(rows) + size - 1) // size, 1), "results": rows[(page - 1) * size: page * size], **extra})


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

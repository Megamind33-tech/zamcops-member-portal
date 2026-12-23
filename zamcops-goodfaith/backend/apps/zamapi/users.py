"""User management for the super administrator: see every account, add staff (invited by email), set roles,
suspend or restore access, and reset a password or two-factor. Every change is audited."""
import logging
import secrets

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.authtoken.models import Token
from rest_framework.response import Response

from apps.accounts import recovery, staff_invites
from apps.accounts.models import Role
from apps.zcore import audit
from apps.zcore.access import PAGES, pages_for
from apps.zcore.roles import ROLE_LABELS, ROLE_PERMISSIONS, sync_roles

from .staff import _page, staff_only
from .views import bad

log = logging.getLogger(__name__)
User = get_user_model()
OFFICER_ROLES = list(ROLE_PERMISSIONS)


def _kind(u):
    if u.is_superuser or u.is_staff:
        return "staff"
    return "member" if hasattr(u, "member") else "other"


def _roles(u):
    if u.is_superuser:
        return ["SUPER_ADMIN"]
    return [g for g in u.groups.values_list("name", flat=True) if g in OFFICER_ROLES]


def _give_roles(u, roles):
    """Exactly these officer roles. A role missing from the database is created, never silently skipped."""
    if Group.objects.filter(name__in=roles).count() != len(set(roles)):
        sync_roles()
    u.groups.remove(*Group.objects.filter(name__in=OFFICER_ROLES))
    u.groups.add(*Group.objects.filter(name__in=roles))


def _row(u):
    m = getattr(u, "member", None) if hasattr(u, "member") else None
    return {
        "id": u.id, "email": u.email or u.username, "name": u.get_full_name() or (m.display_name if m else "") or u.username,
        "kind": _kind(u), "active": u.is_active, "two_factor": u.is_2fa_enabled, "invited": staff_invites.is_invited(u),
        "roles": [{"code": r, "label": ROLE_LABELS.get(r, r)} for r in _roles(u)], "kept_roles": [g.name for g in u.groups.all() if g.name in OFFICER_ROLES], "closed_pages": u.closed_pages,
        "helps_recovery": u.helps_recovery,
        "last_login": u.last_login, "joined": u.date_joined,
        "member": {"id": m.id, "number": m.member_number, "category": m.get_category_display(), "status": m.get_status_display()} if m else None,
    }


def _closed(d, roles, now=()):
    """The pages to keep closed, as sent or as they are now. Second value: True if that would leave nothing to open."""
    sent = d.get("closed_pages")
    closed = [p for p in PAGES if p in (sent if isinstance(sent, list) else now)]
    return closed, not set(pages_for(roles)) - set(closed)


def _closed_note(closed, roles):
    names = [PAGES[p][0] for p in closed if p in pages_for(roles)]
    return f". Closed pages: {', '.join(names)}" if names else ""


NOTHING_OPEN = "Leave at least one page open, or suspend the account instead."


def _active_supers():
    return User.objects.filter(is_superuser=True, is_active=True).count()


def _invite(u, by) -> None:
    staff_invites.send(u, by, [ROLE_LABELS.get(r, r) for r in _roles(u)])


def _temp_password():
    return secrets.token_urlsafe(12)


@staff_only()
def users(request):
    """GET: list accounts (kind=staff|member, q=search). POST: add a staff account."""
    if request.method == "POST":
        return _create_staff(request)
    qs = User.objects.select_related("member").order_by("-is_superuser", "-is_staff", "email")
    kind = request.query_params.get("kind", "")
    if kind == "staff":
        qs = qs.filter(Q(is_staff=True) | Q(is_superuser=True))
    elif kind == "member":
        qs = qs.filter(member__isnull=False)
    if (st := request.query_params.get("active")) in {"0", "1"}:
        qs = qs.filter(is_active=st == "1")
    if q := request.query_params.get("q", "").strip():
        qs = qs.filter(Q(email__icontains=q) | Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q)
                       | Q(member__legal_name__icontains=q) | Q(member__member_number__icontains=q))
    resp = _page(request, qs, _row, size=40)
    resp.data["roles"] = [{"code": r, "label": ROLE_LABELS[r]} for r in OFFICER_ROLES]
    resp.data["pages_list"] = [{"code": c, "label": label, "group": group, "roles": [r for r in OFFICER_ROLES if c in pages_for([r])]} for c, (label, group, _) in PAGES.items()]
    resp.data["counts"] = {"staff": User.objects.filter(Q(is_staff=True) | Q(is_superuser=True)).count(),
                           "member": User.objects.filter(member__isnull=False).count(),
                           "suspended": User.objects.filter(is_active=False).count()}
    resp.data["recovery_helpers"] = recovery.seniors().count()
    return resp


@transaction.atomic
def _create_staff(request):
    d = request.data
    email = str(d.get("email", "")).strip().lower()
    name = str(d.get("name", "")).strip()
    roles = [r for r in (d.get("roles") or []) if r in OFFICER_ROLES]
    if "@" not in email or "." not in email.split("@")[-1]:
        return bad("Enter a valid email address.")
    if not roles:
        return bad("Choose at least one role.")
    closed, nothing = _closed(d, roles)
    if nothing:
        return bad(NOTHING_OPEN)
    if User.objects.filter(Q(email__iexact=email) | Q(username__iexact=email)).exists():
        return bad("An account with this email already exists.", 409)
    u = User(username=email, email=email, role=Role.STAFF, is_staff=True, closed_pages=closed)
    try:
        u.set_name(name)
    except ValueError as e:
        return bad(str(e))
    u.set_unusable_password()  # they choose their own from the emailed link
    u.save()
    _give_roles(u, roles)
    audit.log(request.user, "user.created", u, f"Added staff account {email} ({', '.join(roles)}){_closed_note(closed, roles)}", request, roles=roles, closed_pages=closed)
    try:
        _invite(u, request.user)
        sent = True
    except OSError:
        log.exception("Invitation to officer %s", u.pk)
        sent = False
    return Response({"user": _row(u), "sent": sent}, status=201)


@staff_only()
def user_detail(request, pk):
    u = get_object_or_404(User.objects.select_related("member"), pk=pk)
    from apps.zcore.models import AuditLog
    history = AuditLog.objects.filter(Q(object_type=User._meta.label, object_id=str(u.pk)) | Q(actor=u)).order_by("-created_at")[:20]
    out = _row(u)
    out["history"] = [{"at": a.created_at, "actor": a.actor_label or "system", "action": a.action, "summary": a.summary} for a in history]
    return Response(out)


@staff_only()
@transaction.atomic
def user_action(request, pk, action):
    if request.method != "POST":
        return bad("Use POST.", 405)
    u = get_object_or_404(User.objects.select_for_update(), pk=pk)
    me = request.user
    if u.pk == me.pk and action in {"suspend", "set_roles", "revoke_super", "reset_2fa", "invite"}:
        return bad("You cannot change your own access here. Ask another super administrator.", 409)
    extra = {}
    if action == "set_roles":
        if not (u.is_staff or u.is_superuser):
            return bad("Roles are for staff accounts. Members keep their member access.", 409)
        roles = [r for r in (request.data.get("roles") or []) if r in OFFICER_ROLES]
        if not roles and not u.is_superuser:
            return bad("Choose at least one role, or suspend the account instead.")
        closed, nothing = _closed(request.data, roles, u.closed_pages)
        if nothing and not u.is_superuser:
            return bad(NOTHING_OPEN)
        u.closed_pages = closed
        _give_roles(u, roles)
        summary = f"Set roles of {u.email} to {', '.join(roles) or 'none'}{_closed_note(closed, roles)}"
        extra["roles"], extra["closed_pages"] = roles, closed
    elif action == "set_name":
        if not (u.is_staff or u.is_superuser):
            return bad("Correct a member's name on their member page.", 409)
        before = u.shown_name
        try:
            u.set_name(request.data.get("name"))
        except ValueError as e:
            return bad(str(e))
        summary = f"Changed the name of {u.email} from {before} to {u.shown_name}"
    elif action == "set_helper":
        if not (u.is_staff or u.is_superuser):
            return bad("Only officers can help with lost passwords.", 409)
        u.helps_recovery = request.data.get("on") is True
        summary = f"{u.email} {'now helps' if u.helps_recovery else 'no longer helps'} officers who lose their password"
    elif action == "grant_super":
        if not u.is_staff:
            return bad("Only staff accounts can become super administrators.", 409)
        if not u.is_2fa_enabled:
            return bad("This officer must turn on two-factor sign-in first.", 409)
        u.is_superuser = True
        summary = f"Made {u.email} a super administrator"
    elif action == "revoke_super":
        if u.is_superuser and _active_supers() <= 1:
            return bad("This is the only active super administrator.", 409)
        # They must keep a role, or every page of the console closes for them.
        sent = request.data.get("roles")
        roles = [r for r in (sent if isinstance(sent, list) else [g.name for g in u.groups.all()]) if r in OFFICER_ROLES]
        if not roles:
            return bad("Choose the role they will have instead. Without one, every page is closed to them.", 409)
        closed, nothing = _closed(request.data, roles, u.closed_pages)
        if nothing:
            return bad(NOTHING_OPEN)
        u.is_superuser, u.closed_pages = False, closed
        _give_roles(u, roles)
        summary = f"Removed super administrator from {u.email}. Roles now: {', '.join(roles)}{_closed_note(closed, roles)}"
        extra["roles"], extra["closed_pages"] = roles, closed
    elif action == "suspend":
        if u.is_superuser and _active_supers() <= 1:
            return bad("This is the only active super administrator.", 409)
        u.is_active = False
        Token.objects.filter(user=u).delete()
        summary = f"Suspended {u.email}"
    elif action == "restore":
        u.is_active = True
        summary = f"Restored {u.email}"
    elif action == "invite":
        if not u.is_staff or not u.is_active or u.is_2fa_enabled:
            return bad("Only an officer who has not finished setting up can be invited.", 409)
        try:
            _invite(u, me)
        except OSError:
            log.exception("Invitation to officer %s", u.pk)
            transaction.set_rollback(True)
            return bad("The email could not be sent just now, so nothing changed. Try again in a few minutes.", 503)
        Token.objects.filter(user=u).delete()
        summary = f"Sent {u.email} an invitation to set up their account"
    elif action == "reset_password":
        pw = _temp_password()
        u.set_password(pw)
        Token.objects.filter(user=u).delete()
        extra["temporary_password"] = pw
        summary = f"Reset the password of {u.email}"
    elif action == "reset_2fa":
        u.is_2fa_enabled, u.totp_secret, u.backup_codes = False, "", []
        Token.objects.filter(user=u).delete()
        summary = f"Reset two-factor for {u.email}"
    else:
        return bad("Unknown action.", 404)
    u.save()
    audit.log(me, f"user.{action}", u, summary, request, **{k: v for k, v in extra.items() if k != "temporary_password"})
    out = {"user": _row(u)}
    if "temporary_password" in extra:
        out["temporary_password"] = extra["temporary_password"]
    return Response(out)

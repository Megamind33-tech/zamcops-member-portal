from .models import AuditLog


def _ip(request):
    if request is None:
        return None
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (fwd.split(",")[0].strip() or request.META.get("REMOTE_ADDR")) or None


def _label(actor):
    email = getattr(actor, "email", "") if actor else ""
    name = actor.get_full_name() if email else ""
    return f"{name} ({email})" if name else email or "system"


def log(actor, action, obj=None, summary="", request=None, **data):
    """Record one action. `actor` may be a User, or None for the system."""
    return AuditLog.objects.create(
        actor=actor if getattr(actor, "pk", None) else None,
        actor_label=_label(actor)[:200],
        action=action,
        object_type=obj._meta.label if obj is not None else "",
        object_id=str(obj.pk) if obj is not None and obj.pk is not None else "",
        summary=summary[:400],
        data={k: (str(v) if not isinstance(v, (int, float, bool, type(None), dict, list)) else v) for k, v in data.items()},
        ip_address=_ip(request),
    )

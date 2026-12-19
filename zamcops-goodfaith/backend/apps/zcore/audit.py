from .models import AuditLog


def _ip(request):
    if request is None:
        return None
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (fwd.split(",")[0].strip() or request.META.get("REMOTE_ADDR")) or None


def log(actor, action, obj=None, summary="", request=None, **data):
    """Record one action. `actor` may be a User, or None for the system."""
    return AuditLog.objects.create(
        actor=actor if getattr(actor, "pk", None) else None,
        actor_label=(getattr(actor, "email", "") or "system") if actor else "system",
        action=action,
        object_type=obj._meta.label if obj is not None else "",
        object_id=str(obj.pk) if obj is not None and obj.pk is not None else "",
        summary=summary[:400],
        data={k: (str(v) if not isinstance(v, (int, float, bool, type(None), dict, list)) else v) for k, v in data.items()},
        ip_address=_ip(request),
    )

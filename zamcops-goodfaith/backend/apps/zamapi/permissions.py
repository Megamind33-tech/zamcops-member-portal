from django.db.models import Q
from rest_framework.permissions import BasePermission

from apps.memberships.models import Member
from apps.zcore.roles import role_names


class IsMember(BasePermission):
    message = "A ZAMCOPS member account is required."

    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and hasattr(request.user, "member"))


class IsActiveMember(IsMember):
    message = "Available once your membership is approved and active."

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        m = request.user.member
        if m.status == Member.Status.ACTIVE and not m.fee_paid_at:
            self.message = "Pay your activation fee to unlock this. It is non-refundable and must be paid within your 3-month registration window."
            return False
        return m.status == Member.Status.ACTIVE


class IsPublisherMember(IsActiveMember):
    message = "Only music publishers can use catalogues."

    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.user.member.is_publisher


def has_staff_role(user, *roles) -> bool:
    names = set(role_names(user))
    return "SUPER_ADMIN" in names or bool(names & set(roles))


def work_scope(user, prefix="") -> Q:
    """Works an officer may see. Repertoire officers: composers' and authors' works. Publisher officers: only works
    from publisher members (their catalogues). Super admin, or both roles, sees all. `prefix` for related lookups."""
    names = set(role_names(user))
    f = f"{prefix}submitted_by__category"
    if "SUPER_ADMIN" in names or {"REPERTOIRE_OFFICER", "PUBLISHER_OFFICER"} <= names:
        return Q()
    if "PUBLISHER_OFFICER" in names:
        return Q(**{f: "PUBLISHER"})
    if "REPERTOIRE_OFFICER" in names:
        return ~Q(**{f: "PUBLISHER"})
    return Q(pk__in=[])

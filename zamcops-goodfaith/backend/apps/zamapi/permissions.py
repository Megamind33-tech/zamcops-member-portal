from django.db.models import Q
from rest_framework.permissions import BasePermission

from apps.memberships.models import Member
from apps.zcore.roles import role_names


class IsMember(BasePermission):
    message = "A ZAMCOPS member account is required."

    def has_permission(self, request, view):
        return bool(request.user.is_authenticated and hasattr(request.user, "member"))


def is_locked(m) -> bool:
    """True while the member still has to pay before they can do anything in the portal (except pay)."""
    return (
        (m.status == Member.Status.ACTIVE and not m.fee_paid_at)
        or (m.status == Member.Status.LAPSED and not m.confirmed_at)
        or (m.legacy_import and m.status == Member.Status.PENDING_PAYMENT and not m.fee_paid_at)
    )


RENEW_FIRST = "Your membership has ended. Renew it to use this again."


def is_expired(m) -> bool:
    """A full member whose membership ran out and was not renewed in time. They can look at what they have and renew."""
    return m.status == Member.Status.LAPSED and bool(m.confirmed_at)


class IsUnlockedMember(IsMember):
    """A member who owes the activation fee can see and pay it, and nothing else."""
    message = "Pay your activation fee to unlock your account. It is non-refundable and must be paid within your 3-month registration window."

    def has_permission(self, request, view):
        return super().has_permission(request, view) and not is_locked(request.user.member)


class IsActiveMember(IsMember):
    """Active members, and applicants who have paid: they send in their works to be given membership."""
    message = "Available once your registration fee is paid."

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        m = request.user.member
        if m.status == Member.Status.ACTIVE and not m.fee_paid_at:
            self.message = "Pay your activation fee to unlock this. It is non-refundable and must be paid within your 3-month registration window."
            return False
        if is_expired(m):
            self.message = RENEW_FIRST
        return m.status == Member.Status.ACTIVE or m.is_applicant


class SeesOwnWorks(IsActiveMember):
    """Active members, and members whose membership has ended: they still see their works, but change nothing."""

    def has_permission(self, request, view):
        ok = super().has_permission(request, view)
        return ok or (request.method == "GET" and IsMember.has_permission(self, request, view) and is_expired(request.user.member))


class IsPublisherMember(IsActiveMember):
    message = "Only music publishers can use catalogues."

    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.user.member.is_publisher


class IsUnlockedPublisher(IsUnlockedMember):
    """A publisher can build their roster while applying; it needs no approval, only that the account is not locked."""
    message = "Only music publishers have a roster."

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

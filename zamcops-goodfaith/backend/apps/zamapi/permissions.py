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
        return super().has_permission(request, view) and request.user.member.status == Member.Status.ACTIVE


class IsPublisherMember(IsActiveMember):
    message = "Only music publishers can use catalogues."

    def has_permission(self, request, view):
        return super().has_permission(request, view) and request.user.member.is_publisher


def has_staff_role(user, *roles) -> bool:
    names = set(role_names(user))
    return "SUPER_ADMIN" in names or bool(names & set(roles))

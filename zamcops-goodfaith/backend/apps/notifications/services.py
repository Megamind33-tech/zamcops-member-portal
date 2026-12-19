from __future__ import annotations

from apps.accounts.models import Role
from apps.catalog.models import LabelMembership

from .models import Notification, NotificationKind

FINANCE_ROLES = (Role.MANAGER, Role.FINANCE, Role.ADMIN)


def create_notification(
    *,
    user,
    label_id: int,
    kind: str,
    title: str,
    body: str = "",
    link_path: str = "",
    resource_type: str = "",
    resource_id: int | None = None,
) -> Notification:
    return Notification.objects.create(
        user=user,
        label_id=label_id,
        kind=kind,
        title=title[:255],
        body=body,
        link_path=link_path,
        resource_type=resource_type,
        resource_id=resource_id,
    )


def notify_label_roles(
    *,
    label_id: int,
    roles: tuple[str, ...] | list[str],
    kind: str,
    title: str,
    body: str = "",
    link_path: str = "",
    resource_type: str = "",
    resource_id: int | None = None,
    exclude_user_id: int | None = None,
) -> list[Notification]:
    memberships = LabelMembership.objects.filter(
        label_id=label_id,
        user__role__in=roles,
        user__is_active=True,
    ).select_related("user")
    created: list[Notification] = []
    for membership in memberships:
        if exclude_user_id and membership.user_id == exclude_user_id:
            continue
        created.append(
            create_notification(
                user=membership.user,
                label_id=label_id,
                kind=kind,
                title=title,
                body=body,
                link_path=link_path,
                resource_type=resource_type,
                resource_id=resource_id,
            )
        )
    return created

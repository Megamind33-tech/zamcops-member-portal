"""Groups a rights owner belongs to: added from the KYC form, by staff, or by the member themselves."""
import re
from datetime import date

from apps.zcore import audit

from .models import GroupMembership, WipoParty


class GroupError(Exception):
    pass


def clean_name(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip(" .,-")[:200]


def as_dict(g: GroupMembership) -> dict:
    return {"id": g.id, "name": g.name, "joined_on": g.joined_on, "status": g.status, "status_label": g.get_status_display(),
            "source": g.source, "note": g.note, "updated_at": g.updated_at}


def for_party(party: WipoParty) -> list[dict]:
    return [as_dict(g) for g in party.groups.all()]


def from_kyc(party: WipoParty, name: str) -> GroupMembership | None:
    """The group named on a KYC form; kept once per owner (names compared without case)."""
    name = clean_name(name)
    if not name or name.lower() in ("n/a", "na", "none", "nil", "no", "-"):
        return None
    g = party.groups.filter(name__iexact=name).first()
    return g or GroupMembership.objects.create(party=party, name=name, source="KYC")


def save(party: WipoParty, actor, data: dict, gid=None, source="STAFF", request=None) -> GroupMembership | None:
    """Create, change or (data["delete"]) remove one group of this owner."""
    g = None
    if gid:
        g = party.groups.filter(pk=gid).first()
        if not g:
            raise GroupError("That group is not on this record.")
        if data.get("delete"):
            audit.log(actor, "wipo.group.remove", party, f"Removed group {g.name}", request)
            g.delete()
            return None
    name = clean_name(data.get("name", g.name if g else ""))
    if not name:
        raise GroupError("Write the group's name.")
    if party.groups.filter(name__iexact=name).exclude(pk=g.pk if g else None).exists():
        raise GroupError("That group is already on this record.")
    status = data.get("status") or (g.status if g else GroupMembership.Status.ACTIVE)
    if status not in GroupMembership.Status.values:
        raise GroupError("Choose whether the group is active, disbanded, or the member has left.")
    joined = data.get("joined_on", g.joined_on if g else None)
    if isinstance(joined, str):
        joined = joined.strip()
        try:
            joined = date.fromisoformat(joined[:10]) if joined else None
        except ValueError as e:
            raise GroupError("Write the joining date as YYYY-MM-DD.") from e
    if joined and joined > date.today():
        raise GroupError("The joining date cannot be in the future.")
    g = g or GroupMembership(party=party, source=source)
    g.name, g.status, g.joined_on, g.updated_by = name, status, joined, actor if getattr(actor, "pk", None) else None
    g.note = clean_name(data.get("note", g.note))
    g.save()
    audit.log(actor, "wipo.group.save", party, f"Group {g.name}: {g.get_status_display()}{f', joined {g.joined_on}' if g.joined_on else ''}", request)
    return g

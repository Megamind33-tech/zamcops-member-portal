import csv
import io
import json
import zipfile
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.catalog.models import Artist, Label, Release, Track
from apps.audit.models import AuditEvent
from apps.contracts.models import Contract
from apps.publishing.models import MusicalWork, WorkShare

EXPORT_VERSION = "1.0"


def _serialize(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _row(obj: object, fields: tuple[str, ...]) -> dict[str, Any]:
    return {field: _serialize(getattr(obj, field)) for field in fields}


def _user_label_ids(user: User) -> list[int]:
    return list(user.label_memberships.values_list("label_id", flat=True))


def _includes_financial(user: User) -> bool:
    return user.role in {Role.MANAGER, Role.FINANCE, Role.ADMIN}


def _includes_splits(user: User) -> bool:
    return user.role in {Role.MANAGER, Role.FINANCE, Role.ARTIST, Role.ADMIN}


def _includes_payments(user: User) -> bool:
    return user.role in {Role.MANAGER, Role.FINANCE, Role.ARTIST, Role.ADMIN}


def _includes_contracts(user: User) -> bool:
    return user.role in {Role.MANAGER, Role.FINANCE, Role.AR, Role.ARTIST, Role.ADMIN}


def _includes_publishing(user: User) -> bool:
    return user.role in {Role.MANAGER, Role.FINANCE, Role.AR, Role.ARTIST, Role.ADMIN}


def export_scope(user: User) -> str:
    if _includes_financial(user):
        return "full"
    if user.role == Role.ARTIST:
        return "artist"
    return "catalog"


def build_export_payload(user: User, label: Label) -> dict[str, Any]:
    label_ids = _user_label_ids(user)
    if label.id not in label_ids:
        raise PermissionError("Label not accessible.")

    payload: dict[str, Any] = {
        "export_version": EXPORT_VERSION,
        "exported_at": timezone.now().isoformat(),
        "scope": export_scope(user),
        "label": _row(label, ("id", "name", "slug", "created_at", "updated_at")),
        "catalog": _export_catalog(user, label),
    }

    if _includes_contracts(user):
        payload["contracts"] = _export_contracts(user, label)
    if _includes_publishing(user):
        payload["publishing"] = _export_publishing(user, label)
    if _includes_financial(user):
        payload["audit"] = _export_audit(label)

    return payload


def _export_catalog(user: User, label: Label) -> dict[str, list[dict[str, Any]]]:
    artists = Artist.objects.filter(label=label)
    releases = Release.objects.filter(label=label).select_related("primary_artist")
    tracks = Track.objects.filter(release__label=label).select_related("release")

    if user.role == Role.ARTIST and hasattr(user, "artist_profile"):
        artist = user.artist_profile
        artists = artists.filter(pk=artist.pk)
        releases = releases.filter(primary_artist=artist)
        tracks = tracks.filter(release__primary_artist=artist)

    return {
        "artists": [
            _row(a, ("id", "name", "slug", "user_id", "created_at", "updated_at"))
            for a in artists
        ],
        "releases": [
            {
                **_row(r, ("id", "title", "release_type", "upc", "release_date", "created_at", "updated_at")),
                "primary_artist_id": r.primary_artist_id,
            }
            for r in releases
        ],
        "tracks": [
            {
                **_row(t, ("id", "title", "isrc", "iswc", "track_number", "duration_seconds", "created_at", "updated_at")),
                "release_id": t.release_id,
            }
            for t in tracks
        ],
    }


def _export_contracts(user: User, label: Label) -> list[dict[str, Any]]:
    contracts = Contract.objects.filter(label=label).select_related("artist")
    if user.role == Role.ARTIST and hasattr(user, "artist_profile"):
        contracts = contracts.filter(artist=user.artist_profile)

    return [
        {
            **_row(
                c,
                (
                    "id",
                    "title",
                    "contract_type",
                    "status",
                    "start_date",
                    "end_date",
                    "term_notes",
                    "created_at",
                    "updated_at",
                ),
            ),
            "artist_id": c.artist_id,
            "filename": c.file.name.rsplit("/", 1)[-1] if c.file else "",
        }
        for c in contracts
    ]


def _export_publishing(user: User, label: Label) -> dict[str, list[dict[str, Any]]]:
    works = MusicalWork.objects.filter(label=label).prefetch_related("tracks", "shares")
    if user.role == Role.ARTIST and hasattr(user, "artist_profile"):
        artist = user.artist_profile
        works = works.filter(
            Q(shares__artist=artist) | Q(tracks__release__primary_artist=artist)
        ).distinct()

    work_list = list(works)
    work_ids = [w.id for w in work_list]
    shares = WorkShare.objects.filter(work_id__in=work_ids).select_related("work")

    return {
        "works": [
            {
                **_row(
                    w,
                    (
                        "id",
                        "title",
                        "iswc",
                        "registration_status",
                        "target_pro",
                        "notes",
                        "created_at",
                        "updated_at",
                    ),
                ),
                "track_ids": list(w.tracks.values_list("id", flat=True)),
            }
            for w in work_list
        ],
        "shares": [
            {
                **_row(
                    s,
                    (
                        "id",
                        "contributor_name",
                        "artist_id",
                        "role",
                        "percentage",
                        "ipi_cae",
                        "pro_affiliation",
                        "created_at",
                        "updated_at",
                    ),
                ),
                "work_id": s.work_id,
            }
            for s in shares
        ],
    }


def _export_audit(label: Label) -> dict[str, list[dict[str, Any]]]:
    events = AuditEvent.objects.filter(label=label).select_related("actor")
    return {
        "events": [
            {
                **_row(
                    event,
                    (
                        "id",
                        "actor_id",
                        "action",
                        "resource_type",
                        "resource_id",
                        "summary",
                        "created_at",
                    ),
                ),
                "actor_username": event.actor.username if event.actor_id else None,
                "metadata": event.metadata,
            }
            for event in events
        ],
    }


def payload_to_json(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")


def _write_csv(rows: list[dict[str, Any]]) -> bytes:
    if not rows:
        return b""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()), extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        flat = {}
        for key, value in row.items():
            if isinstance(value, (dict, list)):
                flat[key] = json.dumps(value, sort_keys=True)
            else:
                flat[key] = value
        writer.writerow(flat)
    return buffer.getvalue().encode("utf-8")


def payload_to_csv_zip(payload: dict[str, Any]) -> bytes:
    label_slug = payload["label"]["slug"]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", payload_to_json(payload))

        catalog = payload.get("catalog", {})
        for name, rows in catalog.items():
            archive.writestr(f"catalog/{name}.csv", _write_csv(rows))

        contracts = payload.get("contracts", [])
        if contracts:
            archive.writestr("contracts/contracts.csv", _write_csv(contracts))

        publishing = payload.get("publishing", {})
        for name, rows in publishing.items():
            archive.writestr(f"publishing/{name}.csv", _write_csv(rows))


        audit = payload.get("audit", {})
        for name, rows in audit.items():
            archive.writestr(f"audit/{name}.csv", _write_csv(rows))

    buffer.seek(0)
    return buffer.read()


def export_filename(label: Label, export_format: str) -> str:
    stamp = timezone.now().strftime("%Y%m%d")
    if export_format == "json":
        return f"goodfaith-{label.slug}-{stamp}.json"
    return f"goodfaith-{label.slug}-{stamp}.zip"

"""Copy names and closed-distribution statements from WIPO Connect, then suggest member matches by IPI number.
Running it again is safe: rows are updated in place and what members answered (received / claimed) is kept."""
from collections import defaultdict
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.memberships.models import Member
from apps.zcore.identifiers import clean_ipi

from .models import StatementLine, SyncRun, WipoDistribution, WipoName
from .source import Source

NOT_DELETED = "COALESCE({t}.deleted, 0) = 0"

NAMES_SQL = (
    "SELECT n.id_name, n.fk_interested_party, ip.type, n.name, n.first_name, n.ipi_name_nr "
    "FROM name n JOIN interested_party ip ON ip.id_interested_party = n.fk_interested_party "
    f"WHERE {NOT_DELETED.format(t='n')} AND {NOT_DELETED.format(t='ip')}"
)
DISTRIBUTIONS_SQL = (
    "SELECT d.id_distribution, d.code, d.name, s.code AS status, d.start_date, d.end_date, d.closed_date "
    "FROM distribution d JOIN distribution_status s ON s.id_distribution_status = d.fk_status WHERE s.code IN ({codes})"
)
# WIPO Connect's own distribution total (view_distribution_summary.sum_distribution) is the sum of
# estimated_amount over DISTRIBUTABLE shares. sum_amount is the whole pool a share was cut from, and
# NO_SOCIETY / INCOMPLETE / UNKNOWN shares are not paid out, so neither belongs on a statement.
LINES_SQL = (
    "SELECT was.fk_distribution, was.fk_name, was.fk_work, SUM(COALESCE(was.estimated_amount, 0)) AS amount, "
    "GROUP_CONCAT(DISTINCT r.code) AS roles "
    "FROM work_allocation_share was LEFT JOIN role r ON r.id_role = was.fk_role "
    "WHERE was.fk_distribution IN ({ids}) AND was.fk_name IS NOT NULL "
    "AND was.amount_type = 'DISTRIBUTABLE' "
    "GROUP BY was.fk_distribution, was.fk_name, was.fk_work"
)
ISWC_SQL = (
    "SELECT wi.fk_work, wi.value FROM work_identifier wi JOIN identifier i ON i.id_identifier = wi.fk_identifier "
    "WHERE i.code = 'ISWC' AND wi.fk_work IN ({ids})"
)


def _statuses() -> list[str]:
    return list(getattr(settings, "WIPO_STATEMENT_STATUSES", ["CLOSED"]))


def _s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bytes):
        v = v.decode("utf-8", "replace")
    return str(v).strip()


def _ipi(v) -> str:
    v = _s(v)
    if not v:
        return ""
    try:
        return clean_ipi(v)
    except Exception:
        return ""


def _date(v):
    if v is None or v == "":
        return None
    if hasattr(v, "date") and callable(v.date):
        return v.date()
    if hasattr(v, "year"):
        return v
    from datetime import date

    return date.fromisoformat(str(v)[:10])


def _chunks(seq, n=1000):
    seq = list(seq)
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _titles(src: Source, work_ids) -> dict:
    """WIPO Connect keeps titles in its own table; the query is a setting so it can follow WIPO Connect's schema. A failure leaves titles blank."""
    sql = getattr(settings, "WIPO_TITLE_SQL", "")
    out = {}
    if not sql:
        return out
    for part in _chunks(work_ids):
        try:
            for r in src.rows(sql.format(ids=",".join(str(int(i)) for i in part))):
                vals = list(r.values())
                out.setdefault(int(vals[0]), _s(vals[1]))
        except Exception:
            return out
    return out


def sync_names(src: Source) -> int:
    rows = src.rows(NAMES_SQL)
    existing = {w.name_id: w for w in WipoName.objects.all()}
    new, changed = [], []
    for r in rows:
        nid = int(r["id_name"])
        vals = dict(party_id=int(r["fk_interested_party"]), party_type=_s(r["type"])[:1], name=_s(r["name"])[:255],
                    first_name=_s(r["first_name"])[:255], ipi=_ipi(r["ipi_name_nr"]))
        w = existing.get(nid)
        if w is None:
            new.append(WipoName(name_id=nid, **vals))
        elif any(getattr(w, k) != v for k, v in vals.items()):
            for k, v in vals.items():
                setattr(w, k, v)
            changed.append(w)
    WipoName.objects.bulk_create(new, batch_size=1000)
    WipoName.objects.bulk_update(changed, ["party_id", "party_type", "name", "first_name", "ipi"], batch_size=1000)
    return len(rows)


def sync_distributions(src: Source) -> list[WipoDistribution]:
    codes = ",".join("'%s'" % c.replace("'", "") for c in _statuses())
    out = []
    for r in src.rows(DISTRIBUTIONS_SQL.format(codes=codes)):
        d, _ = WipoDistribution.objects.update_or_create(distribution_id=int(r["id_distribution"]), defaults=dict(
            code=_s(r["code"])[:60], name=_s(r["name"])[:255], status=_s(r["status"])[:30],
            start_date=_date(r["start_date"]), end_date=_date(r["end_date"]), closed_date=_date(r["closed_date"])))
        out.append(d)
    return out


def sync_lines(src: Source, dists: list[WipoDistribution]) -> int:
    if not dists:
        return 0
    by_id = {d.distribution_id: d for d in dists}
    names = dict(WipoName.objects.values_list("name_id", "id"))
    rows = src.rows(LINES_SQL.format(ids=",".join(str(i) for i in by_id)))
    work_ids = {int(r["fk_work"]) for r in rows if r["fk_work"] is not None}
    iswcs = {}
    for part in _chunks(work_ids):
        for r in src.rows(ISWC_SQL.format(ids=",".join(str(i) for i in part))):
            iswcs.setdefault(int(r["fk_work"]), _s(r["value"])[:15])
    titles = _titles(src, work_ids)
    existing = {(l.distribution_id, l.wipo_name_id, l.work_id): l for l in StatementLine.objects.filter(distribution__in=dists)}
    new, changed, n, seen = [], [], 0, set()
    for r in rows:
        amt = Decimal(str(r["amount"] or 0)).quantize(Decimal("0.01"))
        if amt <= 0 or r["fk_work"] is None:
            continue
        name_pk = names.get(int(r["fk_name"]))
        if name_pk is None:
            continue
        d = by_id[int(r["fk_distribution"])]
        wid = int(r["fk_work"])
        vals = dict(work_title=titles.get(wid, "")[:255], iswc=iswcs.get(wid, ""), roles=_s(r["roles"])[:60], amount=amt)
        n += 1
        seen.add((d.id, name_pk, wid))
        line = existing.get((d.id, name_pk, wid))
        if line is None:
            new.append(StatementLine(distribution=d, wipo_name_id=name_pk, work_id=wid, **vals))
        elif any(getattr(line, k) != v for k, v in vals.items()):
            for k, v in vals.items():
                setattr(line, k, v)
            changed.append(line)
    # Lines that WIPO Connect no longer pays are removed, unless a member already acted on them.
    stale = [l.pk for k, l in existing.items() if k not in seen and l.state == StatementLine.State.OPEN and not l.claims.exists()]
    StatementLine.objects.filter(pk__in=stale).delete()
    StatementLine.objects.bulk_create(new, batch_size=1000)
    StatementLine.objects.bulk_update(changed, ["work_title", "iswc", "roles", "amount"], batch_size=1000)
    return n


def suggest_matches() -> int:
    """A WIPO Connect name whose IPI equals a member's ZAMCOPS-issued IPI is suggested to an officer. Nothing is linked until an officer confirms."""
    by_ipi = defaultdict(list)
    for m in Member.objects.exclude(ipi_number="").only("id", "ipi_number"):
        by_ipi[m.ipi_number].append(m.id)
    changed = []
    for w in WipoName.objects.filter(match=WipoName.Match.NONE).exclude(ipi=""):
        ids = by_ipi.get(w.ipi)
        if ids and len(ids) == 1:
            w.member_id, w.match = ids[0], WipoName.Match.SUGGESTED
            changed.append(w)
    WipoName.objects.bulk_update(changed, ["member", "match"], batch_size=1000)
    return len(changed)


def run(src: Source, actor=None) -> SyncRun:
    run_ = SyncRun.objects.create(started_by=actor if getattr(actor, "pk", None) else None)
    try:
        with transaction.atomic():
            run_.names = sync_names(src)
            dists = sync_distributions(src)
            run_.distributions = len(dists)
            run_.lines = sync_lines(src, dists)
            run_.suggested = suggest_matches()
        run_.ok = True
    except Exception as e:
        run_.error = f"{e.__class__.__name__}: {e}"[:2000]
    run_.finished_at = timezone.now()
    run_.save()
    return run_

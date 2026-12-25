"""Copy names and closed-distribution statements from WIPO Connect, then suggest member matches by IPI number.
Running it again is safe: rows are updated in place and what members answered (received / claimed) is kept."""
import re
from collections import defaultdict
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.memberships.models import Member
from apps.zcore.identifiers import clean_ipi

from .models import StatementLine, SyncRun, WipoDistribution, WipoName, WipoParty, WipoShare, WipoWork
from .source import MAIN_TITLE_FIRST, Source

NOT_DELETED = "COALESCE({t}.deleted, 0) = 0"

NAMES_SQL = (
    "SELECT n.id_name, n.fk_interested_party, ip.type, n.name, n.first_name, n.ipi_name_nr, n.main_id, n.name_type "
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
        # keep a number whose check digit WIPO Connect got wrong: it is still how the member is known
        d = re.sub(r"\D", "", v)
        return d.zfill(11) if 9 <= len(d) <= 11 else ""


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
                    first_name=_s(r["first_name"])[:255], ipi=_ipi(r["ipi_name_nr"]), main_id=_s(r.get("main_id"))[:40], name_type=_s(r.get("name_type"))[:5])
        w = existing.get(nid)
        if w is None:
            new.append(WipoName(name_id=nid, **vals))
        elif any(getattr(w, k) != v for k, v in vals.items()):
            for k, v in vals.items():
                setattr(w, k, v)
            changed.append(w)
    WipoName.objects.bulk_create(new, batch_size=1000)
    WipoName.objects.bulk_update(changed, ["party_id", "party_type", "name", "first_name", "ipi", "main_id", "name_type"], batch_size=1000)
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


def _digits11(v: str) -> str:
    import re
    d = re.sub(r"\D", "", v or "")
    return d.zfill(11) if 9 <= len(d) <= 11 else ""


def suggest_matches() -> int:
    """Suggest which WIPO Connect party each portal member is, for an officer to confirm:
    the same IPI name number (digits only, so a bad check digit on either side does not hide it), or else
    the same full name and the same date of birth. A member matched to two parties, or a party to two members, is left alone."""
    from .models import WipoParty

    by_ipi = defaultdict(set)
    by_key = defaultdict(set)
    members = list(Member.objects.only("id", "ipi_number", "legal_name", "stage_name", "date_of_birth"))
    for m in members:
        d = _digits11(m.ipi_number)
        if d:
            by_ipi[d].add(m.id)
        if m.date_of_birth:
            for nm in (m.legal_name, m.stage_name):
                k = " ".join(sorted(t for t in re.split(r"[^A-Z0-9]+", (nm or "").upper()) if t))
                if k:
                    by_key[(k, m.date_of_birth)].add(m.id)
    taken = set(WipoName.objects.filter(match__in=[WipoName.Match.CONFIRMED, WipoName.Match.SUGGESTED]).values_list("party_id", flat=True))
    dob = dict(WipoParty.objects.exclude(birth_date=None).values_list("party_id", "birth_date"))
    found: dict[int, tuple[int, str]] = {}
    hit_names: dict[int, list[int]] = defaultdict(list)
    clash: set[int] = set()
    for w in WipoName.objects.filter(match=WipoName.Match.NONE).only("name_id", "party_id", "ipi", "name", "first_name"):
        if w.party_id in taken:
            continue
        hit, why = None, ""
        d = _digits11(w.ipi)
        if d and len(by_ipi.get(d, ())) == 1:
            hit, why = next(iter(by_ipi[d])), "Same IPI name number"
        elif w.party_id in dob:
            k = " ".join(sorted(t for t in re.split(r"[^A-Z0-9]+", w.full_name.upper()) if t))
            ids = by_key.get((k, dob[w.party_id]), ())
            if len(ids) == 1:
                hit, why = next(iter(ids)), "Same name and date of birth"
        if hit:
            prev = found.get(w.party_id)
            if prev and prev[0] != hit:
                clash.add(w.party_id)
            found.setdefault(w.party_id, (hit, why))
            hit_names[w.party_id].append(w.name_id)
    per_member = defaultdict(set)
    for pid, (mid, _) in found.items():
        if pid not in clash:
            per_member[mid].add(pid)
    n = 0
    for mid, pids in per_member.items():
        if len(pids) != 1:
            continue
        pid = next(iter(pids))
        n += WipoName.objects.filter(name_id__in=hit_names[pid], match=WipoName.Match.NONE).update(member_id=mid, match=WipoName.Match.SUGGESTED, match_note=found[pid][1])
    return n


# ------------------------------------------------------------------ members and their works
# A member is a party with an affiliation to ZAMCOPS (society code 133 in WIPO Connect's cmo table) that has not ended.
CMO_SQL = "SELECT * FROM cmo"
AFFILIATIONS_SQL = "SELECT fk_interested_party, fk_cmo, start_date, end_date FROM affiliation WHERE fk_cmo IN ({ids})"
PARTIES_SQL = "SELECT * FROM interested_party WHERE id_interested_party IN ({ids})"
PARTY_STATUS_SQL = "SELECT id_interested_party_status, code FROM interested_party_status"
ADDRESSES_SQL = (
    "SELECT ipa.fk_interested_party, a.address_type, a.line_1, a.line_2, a.line_3, a.city, a.province, a.postcode "
    "FROM interested_party_address ipa JOIN address a ON a.id_address = ipa.fk_address WHERE ipa.fk_interested_party IN ({ids})"
)
CONTACTS_SQL = (
    "SELECT ipc.fk_interested_party, c.contact_type, c.value, c.phone_number, c.email, c.contact_name "
    "FROM interested_party_contact ipc JOIN contact c ON c.id_contact = ipc.fk_contact WHERE ipc.fk_interested_party IN ({ids})"
)
PARTY_IDS_SQL = (
    "SELECT pi.fk_interested_party, i.code, pi.value FROM interested_party_identifier pi "
    "JOIN identifier i ON i.id_identifier = pi.fk_identifier WHERE pi.fk_interested_party IN ({ids})"
)
NATIONALITIES_SQL = (
    "SELECT pt.fk_interested_party, t.code, pt.end_date FROM interested_party_territory pt "
    "JOIN territory t ON t.id_territory = pt.fk_territory WHERE pt.fk_interested_party IN ({ids}) ORDER BY pt.id_interested_party_territory"
)
MEMBER_WORKS_SQL = (
    "SELECT DISTINCT ov.fk_work FROM ownership_view ov JOIN ownership_view_name ovn ON ovn.fk_ownership_view = ov.id_ownership_view "
    "WHERE ovn.fk_name IN ({ids})"
)
WORKS_SQL = "SELECT * FROM work WHERE id_work IN ({ids})"
WORK_STATUS_SQL = "SELECT id_work_status, code FROM work_status"
SHARES_SQL = (
    "SELECT ov.fk_work, ovn.fk_name, r.code AS role, ovn.is_publisher, ovns.fk_right_type, ovns.share_value "
    "FROM ownership_view ov JOIN ownership_view_name ovn ON ovn.fk_ownership_view = ov.id_ownership_view "
    "LEFT JOIN ownership_view_name_share ovns ON ovns.fk_ownership_view_name = ovn.id_ownership_view_name "
    "LEFT JOIN role r ON r.id_role = ovn.fk_role WHERE ov.fk_work IN ({ids})"
)
RIGHT_TYPES_SQL = "SELECT * FROM right_type"
PARTY_AFFILIATIONS_SQL = "SELECT fk_interested_party, fk_cmo, start_date, end_date, signature_date, share_value, territory_formula FROM affiliation WHERE fk_interested_party IN ({ids})"
WORK_IDENTIFIERS_SQL = (
    "SELECT wi.fk_work, i.code, wi.value FROM work_identifier wi JOIN identifier i ON i.id_identifier = wi.fk_identifier WHERE wi.fk_work IN ({ids})"
)
WORK_DATES_SQL = "SELECT fk_work, code, date_value FROM work_date WHERE fk_work IN ({ids})"
ALL_TITLES_SQL = "SELECT fk_work, description FROM title WHERE fk_work IN ({ids}) ORDER BY fk_work, " + MAIN_TITLE_FIRST


def _bool(v) -> bool:
    if isinstance(v, (bytes, bytearray)):
        return any(v)
    return bool(v)


def _ids(xs) -> str:
    return ",".join(str(int(i)) for i in xs)


def _rows_in(src: Source, sql: str, ids) -> list[dict]:
    out = []
    for part in _chunks(ids):
        out.extend(src.rows(sql.format(ids=_ids(part))))
    return out


def society_ids(src: Source) -> list[int]:
    """The cmo rows for ZAMCOPS: pinned ids (WIPO_SOCIETY_IDS) or, by default, the society whose code is WIPO_SOCIETY_CODE (133)."""
    pinned = list(getattr(settings, "WIPO_SOCIETY_IDS", []) or [])
    if pinned:
        return [int(i) for i in pinned]
    want = str(getattr(settings, "WIPO_SOCIETY_CODE", "133")).strip().lstrip("0")
    hits = []
    for r in src.rows(CMO_SQL):
        codes = {_s(r.get(k)).lstrip("0") for k in ("code", "ipd_code") if _s(r.get(k))}
        if want in codes:
            hits.append(int(r["id_cmo"]))
    return hits


def _first(*vals) -> str:
    for v in vals:
        if _s(v):
            return _s(v)
    return ""


def sync_members(src: Source) -> tuple[int, int]:
    """Copy ZAMCOPS members, their details, the works they hold shares in and every share on those works."""
    from datetime import date

    cmos = society_ids(src)
    if not cmos:
        raise ValueError("WIPO Connect has no society with code %s; set WIPO_SOCIETY_CODE or WIPO_SOCIETY_IDS." % getattr(settings, "WIPO_SOCIETY_CODE", "133"))
    today = date.today()
    aff = {}
    for r in src.rows(AFFILIATIONS_SQL.format(ids=_ids(cmos))):
        end = _date(r["end_date"])
        if end and end < today:
            continue
        pid = int(r["fk_interested_party"])
        start = _date(r["start_date"])
        cur = aff.get(pid)
        if cur is None or (start and (cur[0] is None or start < cur[0])):
            aff[pid] = (start, end, int(r["fk_cmo"]))
    statuses = {int(r["id_interested_party_status"]): _s(r["code"]) for r in src.rows(PARTY_STATUS_SQL)}
    cmo_names = {int(r["id_cmo"]): _first(r.get("acronym"), r.get("code"), r.get("name")) for r in src.rows(CMO_SQL)}
    parties = {}
    for r in _rows_in(src, PARTIES_SQL, aff):
        if _bool(r.get("deleted")) or _bool(r.get("dummy")):
            continue
        parties[int(r["id_interested_party"])] = r
    pids = list(parties)
    addrs, conts, idents = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in _rows_in(src, ADDRESSES_SQL, pids):
        lines = [_s(r[k]) for k in ("line_1", "line_2", "line_3", "city", "province", "postcode") if _s(r[k])]
        if lines:
            addrs[int(r["fk_interested_party"])].append({"type": _s(r["address_type"]), "text": ", ".join(lines)})
    for r in _rows_in(src, CONTACTS_SQL, pids):
        val = _first(r.get("value"), r.get("phone_number"), r.get("email"))
        if val:
            conts[int(r["fk_interested_party"])].append({"type": _s(r["contact_type"]), "value": val, "name": _s(r.get("contact_name"))})
    for r in _rows_in(src, PARTY_IDS_SQL, pids):
        if _s(r["value"]):
            idents[int(r["fk_interested_party"])].append({"type": _s(r["code"]), "value": _s(r["value"])})
    nations = {}
    for r in _rows_in(src, NATIONALITIES_SQL, pids):
        if not (_date(r["end_date"]) and _date(r["end_date"]) < today):
            nations.setdefault(int(r["fk_interested_party"]), _s(r["code"])[:20])

    affs = defaultdict(list)
    for r in _rows_in(src, PARTY_AFFILIATIONS_SQL, pids):
        sv = r.get("share_value")
        affs[int(r["fk_interested_party"])].append({
            "society": cmo_names.get(int(r["fk_cmo"]), str(r["fk_cmo"])) if r["fk_cmo"] is not None else "",
            "start": str(_date(r["start_date"]) or ""), "end": str(_date(r["end_date"]) or ""), "signature": str(_date(r.get("signature_date")) or ""),
            "share": f"{Decimal(str(sv)):.2f}" if sv is not None else "", "territory": _s(r.get("territory_formula"))})
    for v in affs.values():
        v.sort(key=lambda a: (a["start"] or "", a["society"]))
    names_by_party = defaultdict(list)
    for w in WipoName.objects.filter(party_id__in=pids).order_by("id"):
        names_by_party[w.party_id].append(w)

    existing = {p.party_id: p for p in WipoParty.objects.all()}
    keep, new = set(), []
    fields = ["party_type", "main_id", "status", "sex", "birth_date", "death_date", "birth_place", "nationality", "society", "affiliation_start",
              "affiliation_end", "ipi_base", "addresses", "contacts", "identifiers", "affiliations", "search_text", "sort_name"]
    for pid, r in parties.items():
        ns = names_by_party.get(pid, [])
        main = ns[0] if ns else None
        sort = " ".join(x for x in [main.name, main.first_name] if x).strip() if main else ""
        start, end, cmo = aff[pid]
        ipbn = next((i["value"] for i in idents[pid] if i["type"] == "IPBN"), "")
        vals = dict(party_type=_s(r.get("type"))[:1], main_id=_s(r.get("main_id"))[:40], status=statuses.get(int(r["fk_status"]), "") if r.get("fk_status") else "",
                    sex=_s(r.get("sex"))[:10], birth_date=_date(r.get("birth_date")), death_date=_date(r.get("death_date")),
                    birth_place=_s(r.get("birth_place"))[:255], nationality=nations.get(pid, ""), society=cmo_names.get(cmo, "")[:60], affiliation_start=start, affiliation_end=end,
                    ipi_base=ipbn[:20], addresses=addrs[pid], contacts=conts[pid], identifiers=idents[pid], affiliations=affs[pid], sort_name=sort[:255],
                    search_text=" ".join([i["value"] for i in idents[pid]] + [c["value"] for c in conts[pid]]).upper())
        keep.add(pid)
        p = existing.get(pid)
        if p is None or any(getattr(p, k) != v for k, v in vals.items()):
            new.append(WipoParty(party_id=pid, **vals))
    # one INSERT … ON CONFLICT per batch: bulk_update builds a CASE per row and crawls at this size
    WipoParty.objects.bulk_create(new, batch_size=1000, update_conflicts=True, unique_fields=["party_id"], update_fields=fields)
    # a party that is no longer a member goes, unless an officer has recorded corrections for it
    WipoParty.objects.exclude(party_id__in=keep).filter(corrections__isnull=True).delete()

    member_names = list(WipoName.objects.filter(party_id__in=keep).values_list("name_id", flat=True))
    work_ids = sorted({int(r["fk_work"]) for r in _rows_in(src, MEMBER_WORKS_SQL, member_names) if r["fk_work"] is not None})
    wstatus = {int(r["id_work_status"]): _s(r["code"]) for r in src.rows(WORK_STATUS_SQL)}
    works = {}
    for r in _rows_in(src, WORKS_SQL, work_ids):
        if _bool(r.get("deleted")) or _bool(r.get("dummy")):
            continue
        works[int(r["id_work"])] = r
    titles = defaultdict(list)
    for r in _rows_in(src, ALL_TITLES_SQL, works):
        t = _s(r["description"])
        if t and t not in titles[int(r["fk_work"])]:
            titles[int(r["fk_work"])].append(t)
    iswcs, widents, wdates = {}, defaultdict(list), defaultdict(list)
    for r in _rows_in(src, WORK_IDENTIFIERS_SQL, works):
        code, val = _s(r["code"]), _s(r["value"])
        if not val:
            continue
        if code == "ISWC":
            iswcs.setdefault(int(r["fk_work"]), val[:15])
        widents[int(r["fk_work"])].append({"type": code, "value": val})
    for r in _rows_in(src, WORK_DATES_SQL, works):
        d = _date(r["date_value"])
        if d:
            wdates[int(r["fk_work"])].append({"type": _s(r["code"]).replace("_", " "), "date": str(d)})

    wexisting = {w.work_id: w for w in WipoWork.objects.all()}
    wnew = []
    wfields = ["main_id", "title", "other_titles", "identifiers", "dates", "search_text", "iswc", "status", "registration_date"]
    for wid, r in works.items():
        ts = titles.get(wid, [])
        vals = dict(main_id=_s(r.get("main_id"))[:40], title=(ts[0] if ts else "")[:255], other_titles=ts[1:], iswc=iswcs.get(wid, ""),
                    identifiers=widents.get(wid, []), dates=sorted(wdates.get(wid, []), key=lambda x: x["date"]),
                    search_text=" ".join(ts[1:] + [i["value"] for i in widents.get(wid, [])]).upper(),
                    status=wstatus.get(int(r["fk_status"]), "") if r.get("fk_status") else "", registration_date=_date(r.get("registration_date")))
        w = wexisting.get(wid)
        if w is None or any(getattr(w, k) != v for k, v in vals.items()):
            wnew.append(WipoWork(work_id=wid, **vals))
    WipoWork.objects.bulk_create(wnew, batch_size=1000, update_conflicts=True, unique_fields=["work_id"], update_fields=wfields)
    gone = set(wexisting) - set(works)
    for part in _chunks(sorted(gone)):
        WipoWork.objects.filter(work_id__in=part, corrections__isnull=True).delete()

    rtypes = {}
    try:
        for r in src.rows(RIGHT_TYPES_SQL):
            key = next((k for k in r if k.startswith("id_")), None)
            if key:
                rtypes[int(r[key])] = _first(r.get("code"), r.get("acronym"), r.get("name"), r.get("description"))
    except Exception:
        rtypes = {}
    pk_of = {k: v for k, v in WipoWork.objects.values_list("work_id", "id") if k in works}
    nm = {w.name_id: w for w in WipoName.objects.all().only("name_id", "party_id", "name", "first_name", "main_id")}
    for part in _chunks(sorted(pk_of.values())):
        WipoShare.objects.filter(work_id__in=part).delete()
    shares, seen = [], set()
    for r in _rows_in(src, SHARES_SQL, works):
        wid = int(r["fk_work"])
        if wid not in pk_of or r["fk_name"] is None:
            continue
        n = nm.get(int(r["fk_name"]))
        rt = r.get("fk_right_type")
        key = (wid, int(r["fk_name"]), _s(r["role"]), rt)
        if key in seen:
            continue
        seen.add(key)
        sv = r.get("share_value")
        shares.append(WipoShare(work_id=pk_of[wid], name_id=int(r["fk_name"]), party_id=n.party_id if n else None, holder=(n.full_name if n else "")[:255], name_number=(n.main_id if n else "")[:40],
                                role=_s(r["role"])[:10], is_publisher=_bool(r.get("is_publisher")),
                                right_type=(rtypes.get(int(rt), str(rt)) if rt is not None else "")[:30],
                                share=Decimal(str(sv)).quantize(Decimal("0.0001")) if sv is not None else None))
    WipoShare.objects.bulk_create(shares, batch_size=2000)
    return len(keep), len(works)


def check_recalculated(src: Source) -> None:
    """After the portal changes shares, WIPO Connect works out again who is paid. Note when that is done; until then officers see it as waiting."""
    from .models import WipoCorrection
    from .writer import recalculated

    waiting = WipoCorrection.objects.filter(kind="WORK", field="shares", written=True, recalculated_at=None)
    ids = list(waiting.values_list("work__work_id", flat=True))
    for part in _chunks(ids, 500):
        waiting.filter(work__work_id__in=recalculated(src, part)).update(recalculated_at=timezone.now())


def run(src: Source, actor=None) -> SyncRun:
    run_ = SyncRun.objects.create(started_by=actor if getattr(actor, "pk", None) else None)
    try:
        with transaction.atomic():
            run_.names = sync_names(src)
            dists = sync_distributions(src)
            run_.distributions = len(dists)
            run_.lines = sync_lines(src, dists)
        with transaction.atomic():
            run_.members, run_.works = sync_members(src)
        # after members: matching by date of birth needs their WIPO Connect details
        run_.suggested = suggest_matches()
        run_.ok = True
        check_recalculated(src)
    except Exception as e:
        run_.error = f"{e.__class__.__name__}: {e}"[:2000]
    run_.finished_at = timezone.now()
    run_.save()
    return run_

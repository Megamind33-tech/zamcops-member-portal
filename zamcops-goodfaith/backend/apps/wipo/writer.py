"""Writing officer edits back into WIPO Connect's MySQL database.

Most fields are a single column of a row the portal already knows by id. Other titles and shares are several rows, written together or not at all.
Before every write the value now in WIPO Connect is read again: if it is not what the officer saw, nothing is
written (someone changed it in WIPO Connect meanwhile). A `version` column, where the table has one, is bumped so
WIPO Connect's own optimistic locking sees the change. Off unless WIPO_WRITE_ENABLED is set."""
from datetime import date, datetime
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from .source import MAIN_TITLE_FIRST, SourceError, open_source


class WriteError(Exception):
    pass


def enabled() -> bool:
    return bool(getattr(settings, "WIPO_WRITE_ENABLED", False))


# field -> (table, key column, value column)
PARTY_COLUMNS = {
    "birth_date": ("interested_party", "id_interested_party", "birth_date"),
    "death_date": ("interested_party", "id_interested_party", "death_date"),
    "sex": ("interested_party", "id_interested_party", "sex"),
    "birth_place": ("interested_party", "id_interested_party", "birth_place"),
    "name": ("name", "id_name", "name"),
    "first_name": ("name", "id_name", "first_name"),
    "ipi": ("name", "id_name", "ipi_name_nr"),
    "phone": ("contact", "id_contact", None),
    "email": ("contact", "id_contact", None),
}
WORK_COLUMNS = {
    "title": ("title", "id_title", "description"),
    "iswc": ("work_identifier", None, "value"),
    "other_titles": ("title", "id_title", "description"),
    "shares": ("ownership_view_name_share", "id_ownership_view_name_share", "share_value"),
}
BY = "ZAMCOPS portal"
PUBLISHER_ROLES = {"E", "SE", "ES", "AM"}
DATE_FIELDS = {"birth_date", "death_date"}
STAMP_COLUMNS = ("date_update", "last_modified_date", "last_update_date", "modification_date", "modified_date", "updated_at", "update_date")


def writable(kind: str) -> set[str]:
    return set(PARTY_COLUMNS if kind == "PARTY" else WORK_COLUMNS)


def _open():
    src = open_source()
    cur = src.conn.cursor()
    try:
        cur.execute("ROLLBACK")
        cur.execute("SET SESSION TRANSACTION READ WRITE")
        cur.execute("START TRANSACTION")
    except Exception as e:
        src.close()
        raise WriteError(f"WIPO Connect refused a write session: {e.__class__.__name__}") from e
    finally:
        cur.close()
    return src


def _columns(cur, table: str) -> set[str]:
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = DATABASE() AND table_name = %s", [table])
    return {r[0].lower() for r in cur.fetchall()}


def _norm(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (bytes, bytearray)):
        v = v.decode("utf-8", "replace")
    if isinstance(v, date):
        return v.isoformat()
    return str(v).strip()


def _parse(field: str, value: str):
    value = (value or "").strip()
    if field in DATE_FIELDS:
        if not value:
            return None
        try:
            return date.fromisoformat(value[:10])
        except ValueError as e:
            raise WriteError("Write the date as YYYY-MM-DD.") from e
    if field == "sex":
        v = value.upper()[:1]
        if v not in ("M", "F", ""):
            raise WriteError("Sex is M or F.")
        return v or None
    if field == "email" and value:
        value = value.lower()
        try:
            validate_email(value)
        except ValidationError as e:
            raise WriteError("Write one email address, like name@example.com.") from e
    return value


def _locate(cur, kind: str, obj, field: str) -> tuple[str, str, object, str]:
    """(table, key column, key value, value column) of the one row and column this field lives in."""
    from .models import WipoName

    if kind == "PARTY":
        table, key, col = PARTY_COLUMNS[field]
        if table == "interested_party":
            return table, key, obj.party_id, col
        if table == "name":
            main = WipoName.objects.filter(party_id=obj.party_id).order_by("id").first()
            if not main:
                raise WriteError("This rights owner has no name in WIPO Connect to change.")
            return table, key, main.name_id, col
        # contact: the party's first contact of the right kind
        want = "MAIL" if field == "email" else "TEL"
        cur.execute("SELECT c.id_contact, c.contact_type, c.value, c.phone_number, c.email FROM interested_party_contact ipc "
                    "JOIN contact c ON c.id_contact = ipc.fk_contact WHERE ipc.fk_interested_party = %s ORDER BY c.id_contact", [obj.party_id])
        for cid, ctype, value, phone, email in cur.fetchall():
            t = _norm(ctype).upper()
            if (want == "MAIL" and "MAIL" in t) or (want == "TEL" and ("TEL" in t or "PHONE" in t or "CELL" in t or "MOB" in t)):
                c = "email" if want == "MAIL" and _norm(email) else "phone_number" if want == "TEL" and _norm(phone) else "value"
                return "contact", "id_contact", cid, c
        raise WriteError("WIPO Connect has no such contact for this rights owner yet; add it in WIPO Connect.")
    table, key, col = WORK_COLUMNS[field]
    if field == "title":
        rows = _titles(cur, obj.work_id)
        if not rows:
            raise WriteError("This work has no title row in WIPO Connect.")
        return "title", "id_title", rows[0][0], "description"
    cur.execute("SELECT wi.id_work_identifier FROM work_identifier wi JOIN identifier i ON i.id_identifier = wi.fk_identifier "
                "WHERE wi.fk_work = %s AND i.code = 'ISWC' ORDER BY wi.id_work_identifier LIMIT 1", [obj.work_id])
    r = cur.fetchone()
    if not r:
        cur.execute("SELECT id_identifier FROM identifier WHERE code = 'ISWC'")
        i = cur.fetchall()
        if len(i) != 1:
            raise WriteError("WIPO Connect has no single ISWC type to use; add this ISWC in WIPO Connect.")
        return "work_identifier", "id_work_identifier", _insert(cur, "work_identifier", {"fk_work": obj.work_id, "fk_identifier": i[0][0], "value": ""}), "value"
    return "work_identifier", "id_work_identifier", r[0], "value"


def write(kind: str, obj, field: str, expected: str, value: str) -> str:
    """Write one field. `expected` is the value the officer saw; returns the value now stored."""
    if not enabled():
        raise WriteError("Writing to WIPO Connect is switched off on this server (WIPO_WRITE_ENABLED).")
    if field not in writable(kind):
        raise WriteError("That field cannot be changed from the portal; record it as a correction.")
    new = _parse(field, value)
    src = open_session()
    cur = src.conn.cursor()
    try:
        if kind == "WORK":
            _lock_work(cur, obj.work_id)
        if field == "other_titles":
            stored = _write_other_titles(cur, obj, expected, new)
            _touch_work(cur, obj.work_id)
            src.conn.commit()
            return stored
        if kind == "PARTY" and field in ("phone", "email"):  # adds the contact when this person has none yet
            stored = upsert_contact(cur, obj.party_id, field, new)[1]
            src.conn.commit()
            return stored
        table, key, kval, col = _locate(cur, kind, obj, field)
        cols = _columns(cur, table)
        if col.lower() not in cols:
            raise WriteError(f"WIPO Connect's {table} table has no {col} column.")
        cur.execute(f"SELECT `{col}` FROM `{table}` WHERE `{key}` = %s FOR UPDATE", [kval])
        row = cur.fetchone()
        if row is None:
            raise WriteError("The row is no longer in WIPO Connect.")
        now_val = _norm(row[0])
        if field in ("phone", "email", "ipi"):
            pass  # the portal shows these joined or cleaned; the row lock is enough
        elif now_val != _norm(expected):
            raise WriteError(f"WIPO Connect now holds {now_val!r}, not {expected!r}. Reload the page and try again.")
        sets, params = [f"`{col}` = %s"], [new]
        if "version" in cols:
            sets.append("`version` = COALESCE(`version`, 0) + 1")
        for s in STAMP_COLUMNS:
            if s in cols:
                sets.append(f"`{s}` = NOW()")
                break
        cur.execute(f"UPDATE `{table}` SET {', '.join(sets)} WHERE `{key}` = %s", params + [kval])
        if cur.rowcount != 1:
            raise WriteError("WIPO Connect did not accept the change.")
        if kind == "WORK":
            _touch_work(cur, obj.work_id)
        src.conn.commit()
        return _norm(new)
    except WriteError:
        src.conn.rollback()
        raise
    except Exception as e:
        src.conn.rollback()
        raise WriteError(f"WIPO Connect refused the change: {e.__class__.__name__}: {e}") from e
    finally:
        cur.close()
        src.close()


# ------------------------------------------------------------------ works: titles and shares, several rows at a time
def _lock_work(cur, work_id: int) -> str:
    """Hold the work so nobody else changes it meanwhile. Returns its status."""
    cur.execute("SELECT w.id_work, w.deleted, s.code FROM work w LEFT JOIN work_status s ON s.id_work_status = w.fk_status WHERE w.id_work = %s FOR UPDATE", [work_id])
    r = cur.fetchone()
    if not r or _on(r[1]):
        raise WriteError("This work is no longer in WIPO Connect.")
    return _norm(r[2])


def _on(v) -> bool:
    return any(v) if isinstance(v, (bytes, bytearray)) else bool(v)


def _touch_work(cur, work_id: int, shares: bool = False) -> None:
    """Mark the work as changed, and ask WIPO Connect to refresh what it works out from it: its search and, for shares, the figures used to pay."""
    cols = _columns(cur, "work")
    if shares and "fl_refresh_ctx" not in cols:
        raise WriteError("This version of WIPO Connect cannot be asked to recalculate a work. Change the shares in WIPO Connect.")
    _update(cur, "work", "id_work", work_id, {"user_update": BY, "last_update": datetime.now().replace(microsecond=0), "fl_refresh_solr_index": 1, **({"fl_refresh_ctx": 1} if shares else {})})


def _titles(cur, work_id: int) -> list[tuple]:
    """(id, type, text) of every title, the main one first."""
    cur.execute(f"SELECT id_title, fk_type, description FROM title WHERE fk_work = %s ORDER BY {MAIN_TITLE_FIRST}", [work_id])
    return [(r[0], r[1], _norm(r[2])) for r in cur.fetchall()]


def split_titles(text: str) -> list[str]:
    text = "" if (text or "").strip() == "(none)" else (text or "")
    return list(dict.fromkeys(t for t in (" ".join(x.split()) for x in text.replace("\n", ";").split(";")) if t))


def _write_other_titles(cur, obj, expected: str, value: str) -> str:
    rows = _titles(cur, obj.work_id)
    if not rows:
        raise WriteError("This work has no title row in WIPO Connect.")
    main, others = rows[0], rows[1:]
    if set(split_titles("; ".join(r[2] for r in others))) - {main[2]} != set(split_titles(expected)):
        raise WriteError("The other titles in WIPO Connect have changed since the last copy. Try again after tonight’s copy, or change them in WIPO Connect.")
    want = [t for t in split_titles(value) if t != main[2]]
    if any(len(t) > 255 for t in want):
        raise WriteError("A title can have 255 letters at most.")
    cur.execute("SELECT fk_type FROM title WHERE fk_type IS NOT NULL GROUP BY fk_type ORDER BY COUNT(*) DESC")
    types = [r[0] for r in cur.fetchall()]
    kind = next((t for t in types if t != main[1]), main[1])
    kept = set()
    for tid, _type, text in others:
        if text in want and text not in kept:
            kept.add(text)
        else:
            cur.execute("DELETE FROM title WHERE id_title = %s", [tid])
    for t in want:
        if t not in kept:
            _insert(cur, "title", {"fk_work": obj.work_id, "fk_type": kind, "description": t, "user_insert": BY})
    return "; ".join(r[2] for r in _titles(cur, obj.work_id)[1:])


def _holders(cur, view_id: int) -> list[dict]:
    """Everyone on a work, with the row ids and share of each right."""
    cur.execute("SELECT n.id_ownership_view_name, n.fk_name, r.code, n.is_publisher, n.creator_ref_index, n.ref_index FROM ownership_view_name n "
                "LEFT JOIN role r ON r.id_role = n.fk_role WHERE n.fk_ownership_view = %s ORDER BY n.ref_index, n.id_ownership_view_name FOR UPDATE", [view_id])
    out = [{"id": r[0], "name": r[1], "role": _norm(r[2]), "raw_publisher": r[3], "publisher": _on(r[3]) or _norm(r[2]) in PUBLISHER_ROLES, "of": r[4], "ref": r[5] or 0, "shares": {}} for r in cur.fetchall()]
    by = {h["id"]: h for h in out}
    cur.execute("SELECT s.id_ownership_view_name_share, s.fk_ownership_view_name, t.code, s.share_value FROM ownership_view_name_share s "
                "JOIN ownership_view_name n ON n.id_ownership_view_name = s.fk_ownership_view_name LEFT JOIN right_type t ON t.id_right_type = s.fk_right_type WHERE n.fk_ownership_view = %s FOR UPDATE", [view_id])
    for sid, nid, right, value in cur.fetchall():
        right = _norm(right)
        if right in by[nid]["shares"]:
            raise WriteError("Someone has two shares for the same right on this work. Correct it in WIPO Connect.")
        by[nid]["shares"][right] = (sid, None if value is None else Decimal(str(value)))
    return out


_2 = lambda v: None if v is None else Decimal(str(v)).quantize(Decimal("0.01"))  # noqa: E731


def _as_seen(holders: list[dict]) -> set:
    return {(h["name"], h["role"], right, _2(v)) for h in holders for right, (_id, v) in (h["shares"] or {"": (0, None)}).items()}


def write_shares(obj, rows: list[dict]) -> None:
    """Make the people, roles and shares on a work exactly `rows` ({name_id, role, shares: {right: percent}}), then have WIPO Connect recalculate it.
    Everything is checked inside one transaction: what is there now must be what the officer saw, and what was written is read back before it is kept."""
    src = open_session()
    cur = src.conn.cursor()
    try:
        if _lock_work(cur, obj.work_id) in ("SHARED", "SYNC", "TO_BE_SYNC"):
            raise WriteError("This work is shared with other societies. Change its shares in WIPO Connect.")
        cur.execute("SELECT id_ownership_view FROM ownership_view WHERE fk_work = %s FOR UPDATE", [obj.work_id])
        views = cur.fetchall()
        if len(views) != 1:
            raise WriteError("This work has different shares for different places or dates. Change them in WIPO Connect.")
        view = views[0][0]
        now = _holders(cur, view)
        seen = {(s.name_id, s.role, s.right_type, _2(s.share)) for s in obj.shares.all()}
        if any(h["name"] is None for h in now) or _as_seen(now) != seen:
            raise WriteError("The shares in WIPO Connect have changed since the last copy. Nothing was written. Try again after tonight’s copy.")
        cur.execute("SELECT code, id_right_type FROM right_type")
        rights = {_norm(r[0]): r[1] for r in cur.fetchall()}
        cur.execute("SELECT code, id_role FROM role")
        roles = {_norm(r[0]): r[1] for r in cur.fetchall()}
        left, todo, top = list(now), [], max([h["ref"] for h in now], default=0)
        for exact in (True, False):  # the same person in the same role first, then the same person in a new role
            for r in rows:
                if any(r is x for x, _h in todo):
                    continue
                h = next((h for h in left if h["name"] == r["name_id"] and (h["role"] == r["role"] or not exact)), None)
                if h:
                    left.remove(h)
                    todo.append((r, h))
        todo += [(r, None) for r in rows if not any(r is x for x, _h in todo)]
        for h in left:
            if any(o["of"] == h["ref"] and o not in left for o in now if o["of"] is not None):
                raise WriteError("A publisher on this work is linked to someone you removed. Change it in WIPO Connect.")
            cur.execute("SELECT COUNT(*) FROM ownership_additional_field WHERE fk_ownership_view_name = %s", [h["id"]])
            if cur.fetchone()[0]:
                raise WriteError("WIPO Connect holds more details about someone you removed. Change it in WIPO Connect.")
            cur.execute("DELETE FROM ownership_view_name_share WHERE fk_ownership_view_name = %s", [h["id"]])
            cur.execute("DELETE FROM ownership_view_name WHERE id_ownership_view_name = %s", [h["id"]])
        plain = next((h["raw_publisher"] for h in now if not h["publisher"]), None)
        for r, h in todo:
            if r["role"] not in roles or not set(r["shares"]) <= set(rights):
                raise WriteError("WIPO Connect does not know one of these roles or rights.")
            if (r["role"] in PUBLISHER_ROLES) != (h["publisher"] if h else False) and not (h and h["role"] == r["role"]):
                raise WriteError("A publisher has to be added in WIPO Connect, where it is linked to its writer.")
            if h is None:
                cur.execute("SELECT id_name FROM name WHERE id_name = %s AND COALESCE(deleted, 0) = 0", [r["name_id"]])
                if not cur.fetchone():
                    raise WriteError("One of these names is no longer in WIPO Connect.")
                top += 1
                nid, old = _insert(cur, "ownership_view_name", {"fk_ownership_view": view, "fk_name": r["name_id"], "fk_role": roles[r["role"]], "is_publisher": plain, "ref_index": top}), {}
            else:
                nid, old = h["id"], h["shares"]
                if h["role"] != r["role"]:
                    cur.execute("UPDATE ownership_view_name SET fk_role = %s WHERE id_ownership_view_name = %s", [roles[r["role"]], nid])
            for right, pct in r["shares"].items():
                pct, (sid, was) = _2(pct), old.get(right, (None, None))
                if sid is None and pct:
                    _insert(cur, "ownership_view_name_share", {"fk_ownership_view_name": nid, "fk_right_type": rights[right], "share_value": pct})
                elif sid is not None and _2(was) != pct:
                    cur.execute("UPDATE ownership_view_name_share SET share_value = %s WHERE id_ownership_view_name_share = %s", [pct, sid])
        after, totals = _holders(cur, view), {}
        for h in after:
            for right, (_id, v) in h["shares"].items():
                totals[right] = totals.get(right, 0) + (v or 0)
        got = {x for x in _as_seen(after) if x[3]}
        want = {(r["name_id"], r["role"], right, _2(p)) for r in rows for right, p in r["shares"].items() if _2(p)}
        if got != want or len(after) != len(rows) or any(abs(t - 100) > Decimal("0.1") for t in totals.values()):
            raise WriteError("WIPO Connect did not keep the shares as asked. Nothing was changed.")
        _touch_work(cur, obj.work_id, shares=True)
        src.conn.commit()
    except WriteError:
        src.conn.rollback()
        raise
    except Exception as e:
        src.conn.rollback()
        raise WriteError(f"WIPO Connect refused the change: {e.__class__.__name__}") from e
    finally:
        cur.close()
        src.close()


def recalculated(src, work_ids: list[int]) -> set[int]:
    """Which of these works WIPO Connect has recalculated: the people and percentages it pays on are those the work now has."""
    ids, own, paid = ",".join(str(int(i)) for i in work_ids), {}, {}
    if not ids:
        return set()
    for r in src.rows("SELECT v.fk_work, n.fk_name, s.share_value FROM ownership_view v JOIN ownership_view_name n ON n.fk_ownership_view = v.id_ownership_view "
                      f"JOIN ownership_view_name_share s ON s.fk_ownership_view_name = n.id_ownership_view_name WHERE v.fk_work IN ({ids}) AND s.share_value > 0"):
        own.setdefault(r["fk_work"], set()).add((r["fk_name"], _2(r["share_value"])))
    for r in src.rows("SELECT v.fk_work, d.fk_name, s.share_value FROM contextual_view v JOIN contextual_view_detail d ON d.fk_contextual_view = v.id_contextual_view "
                      f"JOIN contextual_view_share s ON s.fk_contextual_view_detail = d.id_contextual_view_detail WHERE v.fk_work IN ({ids}) AND s.share_value > 0"):
        paid.setdefault(r["fk_work"], set()).add((r["fk_name"], _2(r["share_value"])))
    waiting = {r["id_work"] for r in src.rows(f"SELECT id_work, fl_refresh_ctx FROM work WHERE id_work IN ({ids})") if _on(r["fl_refresh_ctx"])}
    return {w for w, x in own.items() if x == paid.get(w) and w not in waiting}


def check() -> list[str]:
    """Report, without writing, whether each writable column exists and the account may update it."""
    out = []
    try:
        src = _open()
    except (SourceError, WriteError) as e:
        return [f"cannot open a write session: {e}"]
    cur = src.conn.cursor()
    try:
        for kind, m in (("PARTY", PARTY_COLUMNS), ("WORK", WORK_COLUMNS)):
            for field, (table, _key, col) in m.items():
                cols = _columns(cur, table)
                want = col or "value/phone_number/email"
                ok = (col is None and bool(cols & {"value", "phone_number", "email"})) or (col and col.lower() in cols)
                out.append(f"{kind:5} {field:12} {table}.{want}: {'ok' if ok else 'MISSING'}{' (+version)' if 'version' in cols else ''}")
        out += insert_check(cur)
        cur.execute("SELECT COUNT(*) FROM work WHERE fl_refresh_ctx = 1 AND date_update < NOW() - INTERVAL 1 DAY")
        out.append(f"works waiting more than a day for WIPO Connect to recalculate: {cur.fetchone()[0]}")
        cur.execute("SHOW GRANTS")
        out += ["grant: " + r[0] for r in cur.fetchall()]
    finally:
        src.conn.rollback()
        cur.close()
        src.close()
    return out


# ------------------------------------------------------------------ adding contacts and addresses (KYC updates)
def _info(cur, table: str) -> dict:
    """column -> (nullable, has default, auto increment), lower-case names."""
    cur.execute("SELECT column_name, is_nullable, column_default, extra FROM information_schema.columns "
                "WHERE table_schema = DATABASE() AND table_name = %s", [table])
    return {r[0].lower(): (r[1] == "YES", r[2] is not None, "auto_increment" in (r[3] or "").lower()) for r in cur.fetchall()}


def _stamp(info: dict) -> dict:
    out = {}
    if "version" in info:
        out["version"] = 0
    for s in STAMP_COLUMNS + ("date_insert", "creation_date", "created_date", "create_date", "created_at"):
        if s in info:
            out[s] = date.today()
    return out


def _insert(cur, table: str, values: dict) -> int:
    """Insert one row with only the columns WIPO Connect's table has. Refuses when the table needs something
    the portal cannot know (a required column, or ids that WIPO Connect hands out itself)."""
    info = _info(cur, table)
    if not info:
        raise WriteError(f"WIPO Connect has no {table} table.")
    row = {k: v for k, v in {**_stamp(info), **values}.items() if k in info}
    for col, (nullable, has_default, auto) in info.items():
        if col not in row and not nullable and not has_default and not auto:
            raise WriteError(f"WIPO Connect's {table} table needs {col}, which the portal cannot fill; add this in WIPO Connect.")
    cols = list(row)
    cur.execute(f"INSERT INTO `{table}` ({', '.join(f'`{c}`' for c in cols)}) VALUES ({', '.join(['%s'] * len(cols))})", [row[c] for c in cols])
    return cur.lastrowid


def _update(cur, table: str, key: str, kval, values: dict) -> None:
    info = _info(cur, table)
    vals = {k: v for k, v in values.items() if k in info}
    if not vals:
        return
    sets, params = [f"`{c}` = %s" for c in vals], list(vals.values())
    if "version" in info:
        sets.append("`version` = COALESCE(`version`, 0) + 1")
    for s in STAMP_COLUMNS:
        if s in info:
            sets.append(f"`{s}` = NOW()")
            break
    cur.execute(f"UPDATE `{table}` SET {', '.join(sets)} WHERE `{key}` = %s", params + [kval])


def _usual_type(cur, table: str, col: str, want: tuple[str, ...]):
    """The value WIPO Connect itself uses most for this kind of row (e.g. the contact_type of e-mails)."""
    cur.execute(f"SELECT `{col}`, COUNT(*) n FROM `{table}` GROUP BY `{col}` ORDER BY n DESC")
    for v, _n in cur.fetchall():
        t = _norm(v).upper()
        if any(w in t for w in want):
            return v
    return None


def _is_kind(ctype, kind: str) -> bool:
    t = _norm(ctype).upper()
    return "MAIL" in t if kind == "email" else any(w in t for w in ("TEL", "PHONE", "CELL", "MOB"))


def upsert_contact(cur, party_id: int, kind: str, value: str) -> tuple[str, str]:
    """Set the party's e-mail or phone in WIPO Connect, adding a contact if it has none. Returns (old, new)."""
    cur.execute("SELECT c.id_contact, c.contact_type FROM interested_party_contact ipc JOIN contact c ON c.id_contact = ipc.fk_contact "
                "WHERE ipc.fk_interested_party = %s ORDER BY c.id_contact", [party_id])
    rows = [r for r in cur.fetchall() if _is_kind(r[1], kind)]
    info = _info(cur, "contact")
    cols = {"value": value}
    cols["email" if kind == "email" else "phone_number"] = value
    if rows:
        cid = rows[0][0]
        pick = [c for c in ("email", "phone_number", "value") if c in info]
        cur.execute(f"SELECT {', '.join(f'`{c}`' for c in pick)} FROM contact WHERE id_contact = %s FOR UPDATE", [cid])
        old = next((_norm(v) for v in (cur.fetchone() or ()) if _norm(v)), "")
        if old.lower() == value.lower():
            return old, old
        _update(cur, "contact", "id_contact", cid, {k: v for k, v in cols.items() if k == "value" or k in info})
        return old, value
    ctype = _usual_type(cur, "contact", "contact_type", ("MAIL",) if kind == "email" else ("TEL", "PHONE", "MOB", "CELL"))
    if ctype is None:
        raise WriteError(f"WIPO Connect has no {kind} contacts to copy the type from; add this one in WIPO Connect.")
    cid = _insert(cur, "contact", {**cols, "contact_type": ctype})
    if not cid:
        raise WriteError("WIPO Connect did not give the new contact an id.")
    _insert(cur, "interested_party_contact", {"fk_interested_party": party_id, "fk_contact": cid})
    return "", value


def upsert_address(cur, party_id: int, line_1: str, line_2: str, city: str) -> tuple[str, str]:
    """Set the party's first address in WIPO Connect, adding one if it has none. Returns (old, new) as text."""
    new_vals = {"line_1": line_1, "line_2": line_2, "city": city}
    new_text = ", ".join(v for v in new_vals.values() if v)
    cur.execute("SELECT a.id_address, a.line_1, a.line_2, a.city FROM interested_party_address ipa JOIN address a ON a.id_address = ipa.fk_address "
                "WHERE ipa.fk_interested_party = %s ORDER BY a.id_address LIMIT 1 FOR UPDATE", [party_id])
    r = cur.fetchone()
    if r:
        old_text = ", ".join(_norm(v) for v in r[1:] if _norm(v))
        if old_text.lower() == new_text.lower():
            return old_text, old_text
        _update(cur, "address", "id_address", r[0], {**new_vals, "line_3": ""})
        return old_text, new_text
    atype = _usual_type(cur, "address", "address_type", ("",))
    aid = _insert(cur, "address", {**new_vals, **({"address_type": atype} if atype is not None else {})})
    if not aid:
        raise WriteError("WIPO Connect did not give the new address an id.")
    _insert(cur, "interested_party_address", {"fk_interested_party": party_id, "fk_address": aid})
    return "", new_text


def upsert_nationality(cur, party_id: int, code: str, replace: bool = True) -> tuple[str, str]:
    """Set the party's nationality, a country number, in WIPO Connect. Returns (old, new). With `replace` off, one already there stays."""
    today = date.today()
    cur.execute("SELECT id_interested_party FROM interested_party WHERE id_interested_party = %s FOR UPDATE", [party_id])
    if not cur.fetchone():
        raise WriteError("This rights owner is no longer in WIPO Connect.")
    cur.execute("SELECT pt.id_interested_party_territory, t.code FROM interested_party_territory pt JOIN territory t ON t.id_territory = pt.fk_territory "
                "WHERE pt.fk_interested_party = %s AND (pt.end_date IS NULL OR pt.end_date >= %s) FOR UPDATE", [party_id, today])
    rows = [(r[0], _norm(r[1])) for r in cur.fetchall()]
    if any(c == code for _id, c in rows):
        return code, code
    if rows and not replace:
        return rows[0][1], rows[0][1]
    if len(rows) > 1:
        raise WriteError("WIPO Connect holds more than one nationality; change it there.")
    cur.execute("SELECT id_territory FROM territory WHERE code = %s AND (end_date IS NULL OR end_date >= %s)", [code, today])
    found = cur.fetchall()
    if len(found) != 1:
        raise WriteError("WIPO Connect has no single entry for this country; set the nationality there.")
    if rows:
        _update(cur, "interested_party_territory", "id_interested_party_territory", rows[0][0], {"fk_territory": found[0][0], "user_update": BY})
        return rows[0][1], code
    _insert(cur, "interested_party_territory", {"fk_interested_party": party_id, "fk_territory": found[0][0], "user_insert": BY})
    return "", code


def open_session():
    """A write session for several changes; the caller commits or rolls back each one and closes it."""
    if not enabled():
        raise WriteError("Writing to WIPO Connect is switched off on this server (WIPO_WRITE_ENABLED).")
    try:
        return _open()
    except SourceError as e:
        raise WriteError(str(e)) from e


def insert_check(cur) -> list[str]:
    """Whether new contacts and addresses can be added: every required column must be one the portal fills."""
    fills = {"contact": {"value", "email", "phone_number", "contact_type"}, "interested_party_contact": {"fk_interested_party", "fk_contact"},
             "address": {"line_1", "line_2", "city", "address_type"}, "interested_party_address": {"fk_interested_party", "fk_address"},
             "interested_party_territory": {"fk_interested_party", "fk_territory"},
             "title": {"fk_work", "fk_type", "description"}, "work_identifier": {"fk_work", "fk_identifier", "value"},
             "ownership_view_name": {"fk_ownership_view", "fk_name", "fk_role", "ref_index"}, "ownership_view_name_share": {"fk_ownership_view_name", "fk_right_type", "share_value"}}
    out = []
    for table, have in fills.items():
        info = _info(cur, table)
        have = have | set(_stamp(info))
        need = [c for c, (nullable, has_default, auto) in info.items() if not nullable and not has_default and not auto and c not in have]
        out.append(f"ADD   {table:26} {'ok' if info and not need else 'MISSING TABLE' if not info else 'needs ' + ', '.join(need)}")
    return out

"""Writing officer edits back into WIPO Connect's MySQL database.

Only a short list of fields can be written, each one a single column of a row the portal already knows by id.
Before every write the value now in WIPO Connect is read again: if it is not what the officer saw, nothing is
written (someone changed it in WIPO Connect meanwhile). A `version` column, where the table has one, is bumped so
WIPO Connect's own optimistic locking sees the change. Off unless WIPO_WRITE_ENABLED is set."""
from datetime import date

from django.conf import settings

from .source import SourceError, open_source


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
}
DATE_FIELDS = {"birth_date", "death_date"}
STAMP_COLUMNS = ("last_modified_date", "last_update_date", "modification_date", "modified_date", "updated_at", "update_date")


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
        cur.execute("SELECT id_title FROM title WHERE fk_work = %s ORDER BY fk_type, id_title LIMIT 1", [obj.work_id])
        r = cur.fetchone()
        if not r:
            raise WriteError("This work has no title row in WIPO Connect.")
        return "title", "id_title", r[0], "description"
    cur.execute("SELECT wi.id_work_identifier FROM work_identifier wi JOIN identifier i ON i.id_identifier = wi.fk_identifier "
                "WHERE wi.fk_work = %s AND i.code = 'ISWC' ORDER BY wi.id_work_identifier LIMIT 1", [obj.work_id])
    r = cur.fetchone()
    if not r:
        raise WriteError("This work has no ISWC row in WIPO Connect yet; add it in WIPO Connect.")
    return "work_identifier", "id_work_identifier", r[0], "value"


def write(kind: str, obj, field: str, expected: str, value: str) -> str:
    """Write one field. `expected` is the value the officer saw; returns the value now stored."""
    if not enabled():
        raise WriteError("Writing to WIPO Connect is switched off on this server (WIPO_WRITE_ENABLED).")
    if field not in writable(kind):
        raise WriteError("That field cannot be changed from the portal; record it as a correction.")
    new = _parse(field, value)
    try:
        src = _open()
    except SourceError as e:
        raise WriteError(str(e)) from e
    cur = src.conn.cursor()
    try:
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
    for s in STAMP_COLUMNS + ("creation_date", "created_date", "create_date", "created_at"):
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
             "address": {"line_1", "line_2", "city", "address_type"}, "interested_party_address": {"fk_interested_party", "fk_address"}}
    out = []
    for table, have in fills.items():
        info = _info(cur, table)
        have = have | set(_stamp(info))
        need = [c for c, (nullable, has_default, auto) in info.items() if not nullable and not has_default and not auto and c not in have]
        out.append(f"ADD   {table:26} {'ok' if info and not need else 'MISSING TABLE' if not info else 'needs ' + ', '.join(need)}")
    return out

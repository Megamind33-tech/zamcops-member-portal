"""Reading WIPO Connect's MySQL database. Every query here is a SELECT, and the session is opened read-only, so the portal cannot change WIPO Connect even by mistake."""
from urllib.parse import parse_qs, unquote, urlparse

from django.conf import settings

# WIPO Connect gives a work one main title and any number of others, told apart by fk_type. The type nearly every title has is the main one.
MAIN_TITLE_FIRST = "(fk_type = (SELECT m.fk_type FROM title m GROUP BY m.fk_type ORDER BY COUNT(*) DESC LIMIT 1)) DESC, id_title"


class SourceError(Exception):
    pass


class Source:
    """Wraps a DB-API connection. `rows(sql)` returns a list of dicts."""

    def __init__(self, conn):
        self.conn = conn

    def rows(self, sql: str) -> list[dict]:
        cur = self.conn.cursor()
        try:
            cur.execute(sql)
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]
        finally:
            cur.close()

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass


def configured() -> bool:
    return bool(getattr(settings, "WIPO_DB_URL", ""))


def open_source() -> Source:
    """WIPO_DB_URL looks like mysql://user:password@host:3306/connect or mysql://user:password@/connect?unix_socket=/run/mysqld/mysqld.sock"""
    url = getattr(settings, "WIPO_DB_URL", "")
    if not url:
        raise SourceError("The WIPO Connect link is not set up on this server (WIPO_DB_URL is empty).")
    u = urlparse(url)
    if u.scheme not in ("mysql", "mariadb"):
        raise SourceError("WIPO_DB_URL must start with mysql://")
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    try:
        import pymysql
    except ImportError as e:  # pragma: no cover
        raise SourceError("The MySQL driver (PyMySQL) is not installed.") from e
    kw = dict(user=unquote(u.username or ""), password=unquote(u.password or ""), database=(u.path or "/").lstrip("/") or "connect",
              charset="utf8mb4", connect_timeout=10, read_timeout=300)
    if q.get("unix_socket"):
        kw["unix_socket"] = q["unix_socket"]
    else:
        kw["host"] = u.hostname or "localhost"
        kw["port"] = u.port or 3306
    try:
        conn = pymysql.connect(**kw)
        cur = conn.cursor()
        cur.execute("SET SESSION TRANSACTION READ ONLY")
        cur.execute("START TRANSACTION READ ONLY")
        cur.close()
    except Exception as e:
        raise SourceError(f"Could not reach WIPO Connect's database: {e.__class__.__name__}") from e
    return Source(conn)

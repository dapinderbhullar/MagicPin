"""Render Postgres adapter. All statements are fixed application SQL."""

from contextlib import contextmanager
import sqlite3
from pg8000 import dbapi
from urllib.parse import urlsplit, unquote

SCHEMA = """
CREATE TABLE IF NOT EXISTS contexts(scope text,id text,version bigint,data text,stamp text,PRIMARY KEY(scope,id));
CREATE TABLE IF NOT EXISTS chats(id text PRIMARY KEY,data text);
CREATE TABLE IF NOT EXISTS sends(trigger text PRIMARY KEY,recipient text,key text,body text,
  UNIQUE(recipient,key), UNIQUE(recipient,body));
CREATE TABLE IF NOT EXISTS blocked(recipient text PRIMARY KEY);
"""


class Session:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=()):
        cursor = self.conn.cursor()
        cursor.execute(sql.replace("?", "%s"), params)
        return cursor


@contextmanager
def postgres(url, write):
    u = urlsplit(url)
    try:
        conn = dbapi.connect(
            user=unquote(u.username or ""),
            password=unquote(u.password or ""),
            host=u.hostname,
            port=u.port or 5432,
            database=unquote(u.path.lstrip("/")),
            timeout=5,
        )
        try:
            db = Session(conn)
            if not write:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            db.execute("SET LOCAL statement_timeout = 6000")
            db.execute("SET LOCAL lock_timeout = 3000")
            if write:
                db.execute("SELECT pg_advisory_xact_lock(8140521)")
            yield db
            conn.commit()
        finally:
            conn.close()
    except (dbapi.Error, OSError) as exc:
        raise sqlite3.OperationalError(
            "Database unavailable: " + type(exc).__name__
        ) from None

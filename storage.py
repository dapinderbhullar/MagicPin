import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

POSTGRES = os.getenv("VERA_POSTGRES_URL")
DB = Path(os.getenv("VERA_DB", "state/vera.sqlite3"))


@contextmanager
def transaction(write=True):
    if POSTGRES:
        from pgstore import postgres

        with postgres(POSTGRES, write) as session:
            yield session
        return
    db = sqlite3.connect(DB, timeout=2)
    try:
        with db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
    finally:
        db.close()


def init():
    if POSTGRES:
        from pgstore import SCHEMA

        with transaction() as db:
            for sql in SCHEMA.split(";"):
                if sql.strip():
                    db.execute(sql)
        return
    if os.getenv("RENDER") == "true":
        raise RuntimeError("Set VERA_POSTGRES_URL from the Render database")
    DB.parent.mkdir(parents=True, exist_ok=True)
    with transaction(False) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] > 1:
            raise RuntimeError("Unsupported database schema")
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS contexts(scope,id,version,data,stamp,PRIMARY KEY(scope,id));
        CREATE TABLE IF NOT EXISTS chats(id PRIMARY KEY,data);
        CREATE TABLE IF NOT EXISTS sends(trigger PRIMARY KEY,recipient,key,body,
          UNIQUE(recipient,key), UNIQUE(recipient,body));
        CREATE TABLE IF NOT EXISTS blocked(recipient PRIMARY KEY);
        PRAGMA user_version=1;
        """)
        if db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
            raise RuntimeError("WAL unavailable")


def put(db, x):
    key = x.scope, x.context_id
    old = db.execute(
        "SELECT version,stamp FROM contexts WHERE scope=? AND id=?", key
    ).fetchone()
    if old and old[0] > x.version:
        return dict(accepted=False, reason="stale_version", current_version=old[0])
    if old and old[0] == x.version:
        stamp = old[1]
    else:
        stamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")
        db.execute(
            "INSERT INTO contexts VALUES(?,?,?,?,?) ON CONFLICT(scope,id) DO UPDATE SET version=excluded.version,data=excluded.data,stamp=excluded.stamp",
            (*key, x.version, json.dumps(x.payload, allow_nan=False), stamp),
        )
    return dict(
        accepted=True,
        ack_id=f"ack_{x.scope}_{x.context_id}_v{x.version}",
        stored_at=stamp,
    )


def get(db, scope, key):
    row = db.execute(
        "SELECT data FROM contexts WHERE scope=? AND id=?", (scope, key)
    ).fetchone()
    return json.loads(row[0]) if row else {}


def recipient(mid, cid):
    return json.dumps([mid, cid])


def blocked(db, r):
    return bool(db.execute("SELECT 1 FROM blocked WHERE recipient=?", (r,)).fetchone())


def save(db, key, state):
    db.execute(
        "INSERT INTO chats VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
        (key, json.dumps(state)),
    )

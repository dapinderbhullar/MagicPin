import os
import sqlite3
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

import llm
from boundary import RequestBoundary
from composer import compose as compose
from conversation import end, respond
from engine import INVALID, tick
from models import KEYS, Push, Reply, Tick
from storage import POSTGRES, init, put, transaction

START = time.monotonic()


@asynccontextmanager
async def lifespan(app):
    init()
    yield


app = FastAPI(
    title="Vera", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
)


app.add_middleware(RequestBoundary)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    reason = (
        "invalid_scope"
        if any(e["loc"][-1:] == ("scope",) for e in exc.errors())
        else "invalid_request"
    )
    return JSONResponse(
        dict(
            accepted=False,
            reason=reason,
            details="Check required fields and payload identity",
        ),
        400,
    )


@app.exception_handler(sqlite3.OperationalError)
async def unavailable(request, exc):
    return JSONResponse(dict(reason="storage_unavailable"), 503)


@app.get("/v1/metadata")
def metadata():
    env = os.getenv
    provider = llm.configured()
    return dict(
        team_name=env("TEAM_NAME", ""),
        team_members=[
            s.strip() for s in env("TEAM_MEMBERS", "").split(",") if s.strip()
        ],
        model=(provider.name + "/" + provider.model + " + local v2")
        if provider
        else env("MODEL", "local deterministic rules v2"),
        approach=env("APPROACH", "Four-context retrieval and evidence-based rules"),
        contact_email=env("CONTACT_EMAIL", ""),
        version=env("VERSION", "2.0.0"),
        submitted_at=env("SUBMITTED_AT", ""),
    )


@app.get("/v1/healthz")
def health():
    with transaction(False) as db:
        counts = dict.fromkeys(KEYS, 0)
        counts.update(db.execute("SELECT scope,count(*) FROM contexts GROUP BY scope"))
        return dict(
            status="ok",
            uptime_seconds=int(time.monotonic() - START),
            contexts_loaded=counts,
        )


@app.post("/v1/context")
def context(x: Push):

    def store():
        with transaction() as db:
            result = put(db, x)
            return JSONResponse(result, 200 if result["accepted"] else 409)

    try:
        return store()
    except ValueError:
        return JSONResponse(dict(accepted=False, reason="invalid_payload"), 400)


@app.post("/v1/tick")
def proactive(x: Tick):
    provider = llm.configured()
    edits = {}
    if provider:
        jobs = {}
        with transaction(False) as db:
            if not POSTGRES:
                db.execute("BEGIN")
            tick(db, x, preview=jobs)
        edits = llm.batch(provider, jobs)
    with transaction() as db:
        return tick(db, x, edits=edits)


@app.post("/v1/reply")
def reply(x: Reply):
    with transaction() as db:
        try:
            return respond(db, x)
        except INVALID:
            return end("Insufficient verified context")


@app.post("/v1/teardown")
def teardown():
    with transaction() as db:
        if not POSTGRES:
            db.execute("PRAGMA secure_delete=ON")
        for table in ("contexts", "chats", "sends", "blocked"):
            db.execute(f"DELETE FROM {table}")
    if not POSTGRES:
        with transaction(False) as db:
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app, host="0.0.0.0", port=int(os.getenv("PORT", "8080")), access_log=False
    )

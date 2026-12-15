import json
import sqlite3
import time

import llm
from composer import plan
from evaluation import evaluate
from policy import consent, instant
from prompts import PLAYBOOK
from storage import blocked, get, recipient, save

INVALID = (KeyError, ValueError, AttributeError, TypeError, IndexError, OverflowError)


def eligible(cat, m, t, c, now):
    if (
        not cat
        or not m
        or cat["slug"] != m["category_slug"]
        or cat["slug"] not in PLAYBOOK
    ):
        return False
    if m["merchant_id"] != t["merchant_id"] or instant(t["expires_at"]) <= now:
        return False
    if t.get("starts_at") and instant(t["starts_at"]) > now:
        return False
    p = t.get("payload", {})
    if p.get("category", cat["slug"]) != cat["slug"]:
        return False
    if p.get("category_relevance") and cat["slug"] not in p["category_relevance"]:
        return False
    if t["kind"] == "chronic_refill_due" and cat["slug"] != "pharmacies":
        return False
    if (
        t["kind"] == "renewal_due"
        and p.get("placeholder")
        and m.get("subscription", {}).get("days_remaining", 0) > 30
    ):
        return False
    if t["scope"] == "customer":
        return consent(c, t, now)
    return not c and t["kind"] not in (
        "appointment_tomorrow",
        "recall_due",
        "chronic_refill_due",
        "trial_followup",
        "customer_lapsed_soft",
        "customer_lapsed_hard",
    )


def tick(db, x, *, preview=None, edits=None):
    started = time.monotonic()
    actions = []
    triggers = []
    byte_budget = 12_000_000
    for key in dict.fromkeys(x.available_triggers):
        row = db.execute(
            "SELECT data FROM contexts WHERE scope='trigger' AND id=?", (key,)
        ).fetchone()
        if row:
            byte_budget -= len(row[0])
            if byte_budget < 0:
                break
            triggers.append(json.loads(row[0]))
    for t in sorted(filter(bool, triggers), key=lambda v: -v.get("urgency", 1)):
        if (
            len(actions) >= 20
            or time.monotonic() - started > 5
            or (preview is not None and len(preview) >= 4)
        ):
            break
        mid, cid, tid = t["merchant_id"], t.get("customer_id"), t["id"]
        r = recipient(mid, cid)
        if (
            blocked(db, r)
            or db.execute(
                "SELECT 1 FROM sends WHERE trigger=? OR (recipient=? AND key=?)",
                (tid, r, t["suppression_key"]),
            ).fetchone()
        ):
            continue
        m = get(db, "merchant", mid)
        cat = get(db, "category", m.get("category_slug"))
        c = get(db, "customer", cid) if cid else None
        try:
            if not eligible(cat, m, t, c, x.now):
                continue
            a, _ = plan(cat, m, t, c, x.now)
            if evaluate(a, cat, m, t, c, x.now)[1]:
                continue
            conv = f"conv_{cid or mid}_{tid}"
            if db.execute("SELECT 1 FROM chats WHERE id=?", (conv,)).fetchone():
                continue
            if preview is not None or edits:
                key = llm.fingerprint(a, cat, m, t, c, x.now.isoformat())
                if preview is not None:
                    preview[key] = (a, cat, m, t, c, x.now)
                    continue
                if key in edits and not evaluate(edits[key], cat, m, t, c, x.now)[1]:
                    a = edits[key]
            inserted = db.execute(
                "INSERT INTO sends VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
                (tid, r, t["suppression_key"], a["body"]),
            )
            if not inserted.rowcount:
                continue
        except INVALID + (sqlite3.IntegrityError,):
            continue
        save(
            db,
            conv,
            dict(recipient=r, trigger=tid, kind=t["kind"], sent=[a["body"]], turns=[]),
        )
        actions.append(
            dict(
                conversation_id=conv,
                merchant_id=mid,
                customer_id=cid,
                trigger_id=tid,
                **a,
            )
        )
    return dict(actions=actions)

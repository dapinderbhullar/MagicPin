"""Read-only default checks and an explicit two-step staging exercise."""

import json
import sys
import time
import uuid
from datetime import UTC, datetime
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


def check(base, phase="check", require_identity=True):
    parsed = urlsplit(base)
    if (
        not parsed.hostname
        or parsed.username
        or parsed.query
        or parsed.fragment
        or parsed.path.strip("/")
        or (
            parsed.scheme != "https"
            and parsed.hostname not in ("127.0.0.1", "localhost")
        )
    ):
        raise ValueError("Provide HTTPS origin or loopback URL")
    times = {}

    def call(route, body=None, code=200):
        req = Request(
            base.rstrip("/") + "/v1/" + route,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"},
        )
        start = time.monotonic()
        try:
            res = urlopen(req, timeout=25)
        except HTTPError as exc:
            res = exc
        with res:
            assert res.status == code, (route, res.status)
            assert res.geturl() == req.full_url
            obj = json.load(res)
        elapsed = time.monotonic() - start
        assert elapsed < 30
        times[route] = max(times.get(route, 0), round(elapsed * 1000, 1))
        return obj

    health = call("healthz")
    assert health["status"] == "ok"
    meta = call("metadata")
    required = "team_name team_members contact_email submitted_at version model approach".split()
    missing = [k for k in required if not meta.get(k)]
    if require_identity:
        assert not missing, missing
        assert (
            isinstance(meta["team_members"], list)
            and "@" in meta["contact_email"]
            and datetime.fromisoformat(meta["submitted_at"]).tzinfo
        )
    assert not call("context", {}, 400)["accepted"]
    stamp = datetime.now(UTC).isoformat()
    assert call("tick", dict(now=stamp, available_triggers=[])) == {"actions": []}
    key = uuid.uuid4().hex
    assert (
        call(
            "reply",
            dict(
                conversation_id=key,
                merchant_id=key,
                customer_id=None,
                from_role="merchant",
                message="No thanks",
                received_at=stamp,
                turn_number=2,
            ),
        )["action"]
        == "end"
    )
    if phase in ("seed", "resume"):
        from dataset import load

        data = load()
        t = next(
            t
            for t in data["trigger"].values()
            if t["kind"] == "research_digest" and t["payload"].get("top_item_id")
        )
        mid = t["merchant_id"]
        slug = data["merchant"][mid]["category_slug"]
        tid = t["id"]
        stamp = "2026-04-26T10:00:00Z"
        payload = dict(now=stamp, available_triggers=[tid])
        conv = f"conv_{mid}_{tid}"
        if phase == "seed":
            assert not any(health["contexts_loaded"].values()), (
                "Requires empty staging database"
            )
            for s, id_ in [("category", slug), ("merchant", mid), ("trigger", tid)]:
                assert call(
                    "context",
                    dict(
                        scope=s,
                        context_id=id_,
                        payload=data[s][id_],
                        version=1,
                        delivered_at=stamp,
                    ),
                )["accepted"]
            (a,) = call("tick", payload)["actions"]
            assert (
                a["conversation_id"] == conv
                and a["body"]
                and a["send_as"] == "vera"
                and a["template_params"]
            )
        else:
            assert all(
                health["contexts_loaded"][s] == 1
                for s in ("category", "merchant", "trigger")
            )
        assert call("tick", payload) == {"actions": []}
        result = call(
            "reply",
            dict(
                conversation_id=conv,
                merchant_id=mid,
                customer_id=None,
                from_role="merchant",
                message="Later" if phase == "seed" else "Yes, send it",
                received_at=stamp,
                turn_number=2 if phase == "seed" else 3,
            ),
        )
        if phase == "seed":
            assert result["action"] == "wait"
        else:
            assert result["action"] == "send" and "JIDA" in result["body"]
    print(phase, "max latency (ms)", times, "missing identity", missing)
    return times


if __name__ == "__main__":
    check(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "check")

import json
from pathlib import Path

from composer import REFERENCE, compose
from engine import eligible
from evaluation import evaluate
from models import KEYS, Push


def load(root=Path("expanded")):
    data = {}
    for scope, folder, count in zip(
        KEYS, ("categories", "merchants", "customers", "triggers"), (5, 50, 200, 100)
    ):
        group = data[scope] = {}
        for file in sorted((root / folder).glob("*.json")):
            p = json.loads(file.read_text(encoding="utf8"))
            Push(
                scope=scope,
                context_id=file.stem,
                payload=p,
                version=1,
                delivered_at=REFERENCE,
            )
            group[file.stem] = p
        assert len(group) == count, (folder, len(group))
    for m in data["merchant"].values():
        assert m["category_slug"] in data["category"]
    for c in data["customer"].values():
        assert c["merchant_id"] in data["merchant"]
    for t in data["trigger"].values():
        assert t["merchant_id"] in data["merchant"]
        if t.get("customer_id"):
            assert data["customer"][t["customer_id"]]["merchant_id"] == t["merchant_id"]
    return data


def report():
    data = load()
    pairs = json.loads(Path("expanded/test_pairs.json").read_text())["pairs"]
    assert len(pairs) == 30
    ids = {p["trigger_id"]: p["test_id"] for p in pairs}
    results = {}
    for tid, t in data["trigger"].items():
        m = data["merchant"][t["merchant_id"]]
        c = data["customer"].get(t.get("customer_id"))
        cat = data["category"][m["category_slug"]]
        allowed = eligible(cat, m, t, c, REFERENCE)
        try:
            action = compose(cat, m, t, c)
            scores, issues = evaluate(action, cat, m, t, c, REFERENCE)
        except (IndexError, ValueError, KeyError) as exc:
            action = dict(
                body="",
                cta="none",
                send_as="merchant_on_behalf" if c else "vera",
                suppression_key=t["suppression_key"],
                rationale="Withheld: " + str(exc),
            )
            scores, issues = {}, [str(exc)]
        if not allowed:
            reason = "routing policy"
            if c:
                from policy import SCOPES

                reason = (
                    "missing "
                    + SCOPES.get(t["kind"], "purpose-specific")
                    + " permission"
                )
                if c.get("state") == "churned":
                    reason += " and churned state"
                if (
                    t["kind"].startswith("customer_lapsed")
                    and c.get("state") == "active"
                ):
                    reason += " and active state"
                if t["kind"] == "chronic_refill_due" and cat["slug"] != "pharmacies":
                    reason = "refill event outside pharmacy category and missing refill consent"
            if t["kind"] == "renewal_due":
                reason = "renewal more than 30 days away"
            issues.append(reason)
            action["rationale"] = "Offline only. Withhold due to " + reason + "."
        results[tid] = dict(
            test_id=ids.get(tid),
            category=cat["slug"],
            merchant=m["identity"]["name"],
            trigger=tid,
            **action,
            internal_estimates=scores,
            validation_failures=issues,
            routing="eligible" if allowed and not issues else "blocked",
        )
    with open("submission.jsonl", "w", encoding="utf8") as f:
        for p in pairs:
            row = results[p["trigger_id"]]
            fields = (
                "test_id",
                "body",
                "cta",
                "send_as",
                "suppression_key",
                "rationale",
            )
            print(json.dumps({k: row[k] for k in fields}, ensure_ascii=False), file=f)
    Path("evaluation.json").write_text(
        json.dumps(list(results.values()), indent=2, ensure_ascii=False),
        encoding="utf8",
    )
    for row in results.values():
        if row["test_id"] or row["validation_failures"]:
            print(
                row["test_id"],
                row["routing"][:2],
                row.get("body"),
                row["validation_failures"],
            )


if __name__ == "__main__":
    report()

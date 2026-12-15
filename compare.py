import json
from pathlib import Path

old = {
    r["trigger"]: r
    for r in json.loads(Path("baseline.json").read_text(encoding="utf8"))
}
rows = json.loads(Path("evaluation.json").read_text(encoding="utf8"))
assert len(rows) == len(old) == 100
changed = [r for r in rows if r["body"] != old[r["trigger"]]["body"]]
lines = [
    "# Local draft review",
    "",
    f"{len(changed)} of 100 drafts changed, including {sum(bool(r['test_id']) for r in changed)} canonical pairs. No external judge feedback was available. The five values below are local diagnostics in order of specificity, category fit, merchant fit, trigger relevance and engagement. They can miss semantic improvements. Eligibility precedes deduplication.",
    "",
    "The prior drafts overused generic plans, attached unrelated metrics to milestones and implied an earlier visit on a future date. The revision uses decision-specific questions and separates projected and recorded dates. Identical events can yield identical drafts. The live ledger suppresses repeats.",
    "",
    "## Six blocked pairs",
    "",
    "All six belong to the correct merchant and have only promotional_offers consent. A reminder preference does not grant purpose-specific consent. T03 and T04 lack appointment_reminders and a confirmed time. T08 is a dentist refill mismatch without refill_reminders. T14 is churned and T15 is active despite a lapse event. Both lack winback_offers. T29 lacks recall_reminders. No alternate record can legitimately supply permission.",
    "",
    "| Pair / trigger | Before | After | Before → after | Routing |",
    "|---|---|---|---|---|",
]


def scores(r):
    return "/".join(map(str, r["internal_estimates"].values()))


for r in sorted(rows, key=lambda r: r["test_id"] or "Z" + r["trigger"]):
    o = old[r["trigger"]]
    lines.append(
        f"| {r['test_id'] or '–'} / {r['trigger']} | {o['body']} | {r['body']} | {scores(o)} → {scores(r)} | {r['routing']} {' '.join(r['validation_failures'])} |"
    )
Path("BEFORE_AFTER.md").write_text("\n".join(lines) + "\n", encoding="utf8")
print(lines[2])

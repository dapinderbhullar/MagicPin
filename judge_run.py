"""Run supplied simulator on disposable state, then score offline drafts separately."""

import io
import json
import os
import re
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from dataclasses import asdict
from pathlib import Path
from statistics import mean

from dataset import load
from live import URL, server
from simulate import judge


def clean(s):
    for key in ("LLM_API_KEY", "VERA_LLM_API_KEY"):
        if os.getenv(key):
            s = s.replace(os.environ[key], "[redacted]")
    return re.sub(r"\x1b\[[0-9;]*m", "", s)


def run():
    judge.BOT_URL = URL
    results = dict(
        provider=judge.LLM_PROVIDER,
        official_score=None,
        dimensions=None,
        canonical=[],
        full_evaluation=None,
    )
    with tempfile.TemporaryDirectory() as tmp, server(tmp) as env:

        def invoke(args, cwd="."):
            r = subprocess.run(
                [sys.executable, *args],
                cwd=cwd,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf8",
                errors="replace",
            )
            return dict(exit=r.returncode, output=clean(r.stdout))

        results["cli"] = invoke(["judge_simulator.py"], "official")
        results["replays"] = invoke(["simulate.py", "--replays"])
        ready = bool(judge.LLM_API_KEY or judge.LLM_PROVIDER == "ollama")
        if ready:
            # Separate state for full evaluation, so replay STOP cannot affect scoring.
            from live import call

            call("teardown", {})
            env["TEST_SCENARIO"] = "full_evaluation"
            results["full_evaluation"] = invoke(["simulate.py"])
    if ready and not results["full_evaluation"]["exit"]:
        ds = load()
        loader = judge.DatasetLoader(judge.DATASET_DIR)
        assert loader.load()
        scorer = judge.LLMScorer(judge.create_provider(), loader)
        pairs = json.loads(Path("expanded/test_pairs.json").read_text())["pairs"]
        drafts = [
            json.loads(line)
            for line in Path("submission.jsonl").read_text(encoding="utf8").splitlines()
        ]
        for pair, draft in zip(pairs, drafts, strict=True):
            assert pair["test_id"] == draft["test_id"]
            t = ds["trigger"][pair["trigger_id"]]
            m = ds["merchant"][t["merchant_id"]]
            with redirect_stdout(io.StringIO()) as buf:
                score = scorer.score(
                    draft,
                    ds["category"][m["category_slug"]],
                    m,
                    t,
                    ds["customer"].get(t.get("customer_id")),
                )
            fallback = score.specificity_reason.startswith("Fallback:")
            results["canonical"].append(
                dict(
                    id=pair["test_id"],
                    fallback=fallback,
                    score=None if fallback else asdict(score),
                    total=None if fallback else score.total,
                    log=clean(buf.getvalue()),
                )
            )
            if fallback:
                break
        rows = results["canonical"]
        if len(rows) == 30 and all(r["score"] for r in rows):
            results["offline_mean"] = mean(r["total"] for r in rows)
            results["offline_dimensions"] = {
                k: mean(r["score"][k] for r in rows)
                for k in (
                    "specificity",
                    "category_fit",
                    "merchant_fit",
                    "decision_quality",
                    "engagement_compulsion",
                )
            }
    results["status"] = (
        "missing provider credential"
        if not ready
        else (
            "complete offline batch"
            if "offline_mean" in results
            else "incomplete, inspect output"
        )
    )
    Path("official_judge_results.json").write_text(
        clean(json.dumps(results, indent=2, ensure_ascii=False)), encoding="utf8"
    )
    print(results["status"], results.get("offline_mean"))
    print(results["replays"]["output"][-175:])


if __name__ == "__main__":
    run()

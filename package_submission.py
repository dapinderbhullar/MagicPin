"""Release allowlist. Run from project root."""

import json
import re
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED


def build():
    with ZipFile("magicpin-ai-challenge.zip") as original:
        for name in original.namelist():
            if not name.endswith("/"):
                assert original.read(name) == (Path("official") / name).read_bytes(), (
                    name
                )
    sources = "bot boundary compare composer conversation dataset engine evaluation judge_run live llm models policy prompts simulate smoke storage test_deployment test_safety test_vera package_submission pgstore".split()
    docs = "README PLAN OPERATIONS FINAL_AUDIT DEPLOYMENT_REPORT OFFICIAL_JUDGE_REPORT BEFORE_AFTER VERIFICATION".split()
    files = (
        [s + ".py" for s in sources]
        + [s + ".md" for s in docs]
        + ".gitignore .env.example requirements.txt render.yaml submission.jsonl evaluation.json official_judge_results.json baseline.json tests.log".split()
    )
    pairs = json.loads(Path("expanded/test_pairs.json").read_text())["pairs"]
    rows = [
        json.loads(s)
        for s in Path("submission.jsonl").read_text(encoding="utf8").splitlines()
    ]
    assert len(rows) == len(pairs) == 30 and all(
        r["body"].strip() and r["test_id"] == p["test_id"] for r, p in zip(rows, pairs)
    )
    assert len(json.loads(Path("evaluation.json").read_text(encoding="utf8"))) == 100
    for f in files:
        text = Path(f).read_text(encoding="utf8")
        assert not re.search(
            r"(?:gsk_|sk-|ghp_|AIza)[A-Za-z0-9_-]{18,}|-----BEGIN [A-Z ]*PRIVATE KEY-----",
            text,
        ), f
        if f == ".env.example":
            assert not re.search(r"(?m)^\w*API_KEY=.+$", text)
    with ZipFile("vera-submission.zip", "w", ZIP_DEFLATED) as z:
        for f in files:
            z.write(f)
    with ZipFile("vera-submission.zip") as z:
        assert z.testzip() is None and z.namelist() == files
    print(
        len(files),
        "files, original challenge intact, 30 drafts, 100 diagnostics, archive CRC passed",
    )


if __name__ == "__main__":
    build()

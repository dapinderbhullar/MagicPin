# Verification · 15 December 2026

Baseline rerun before edits passed 18 tests. The final Python 3.14.7 run passed **39 tests** in 17.183 seconds. There were 15 unit and editor checks, 21 HTTP and security checks, and 3 deployment checks. Zero failures. See tests.log and FINAL_AUDIT.md for coverage.

The official generator's 355 records resolved across the four scopes. The simulated hour processed 68 unique actions across five categories with a maximum of 20 per tick. The regular HTTP harness includes concurrent pushes, repeated opening ticks and a real process restart. Its longest tick, 2278.4 ms, includes a deliberate SQLite lock and expected 503. Other observed maxima were 1102.2 ms context, 1073.6 ms health including startup, 37.2 ms reply and 29.3 ms metadata. These measurements are local, with no real-time soak or live-provider benchmark.

The staging rehearsal repeated the five routes across two processes using the same SQLite file. The supplied simulator CLI exited 1 for missing LLM_API_KEY. All unscored replay methods passed independently. See OFFICIAL_JUDGE_REPORT.md. External editor calls were simulated by test doubles including late responses, unapproved text and consent revocation. No paid provider ran.

evaluation.json holds 100 local assessments at 2026-04-26T10:00:00Z, with 72 individually eligible and 28 blocked before deduplication. submission.jsonl contains 30 nonempty offline drafts. Six remain withheld. BEFORE_AFTER.md lists every comparison. The dataset includes later dates, conflicting manufacturer labels and events lacking detailed payloads. No diagnostic estimate represents a competition score.

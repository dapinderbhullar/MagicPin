# Vera · merchant engagement assistant

Vera returns WhatsApp-style actions for magicpin’s synthetic judge. Python, FastAPI and SQLite run locally with no provider key. Replies can produce a draft or request for review. No messages, bookings or payments are sent externally.

## Run
Use Python 3.14.7. From the project root, activate a virtual environment and run

```sh
python -m pip install -r requirements.txt
python bot.py
```

The process listens on 0.0.0.0 and uses PORT (default 8080). Open http://127.0.0.1:8080/docs for request schemas. Export variables listed in .env.example through the shell or hosting dashboard. The app does not load .env automatically. Set TEAM_NAME, comma-separated TEAM_MEMBERS, CONTACT_EMAIL and an ISO UTC SUBMITTED_AT before submitting.

## How it works
POST /v1/context stores full versioned category, merchant, trigger and optional customer objects independently. POST /v1/tick joins the latest objects, checks consent and timing, then ranks by urgency. The planner selects sourced facts, a category-specific recommendation and a single question. Validation and unique SQLite records guard against invalid or repeated sends. POST /v1/reply tracks turns and switches to the proposed action on acceptance. GET /v1/healthz and GET /v1/metadata report readiness and identity.

The public Python entry point is bot.compose(category, merchant, trigger, customer=None). It produces an offline draft. Only the tick pipeline decides whether to send. The local rule engine favors auditability and consistent latency. Unseen intent phrasing and regional languages remain harder than with a multilingual model. Reliable appointment inventory, catalog validity and event timestamps would most improve precision.

## Verify
Stop the local server before running tests on port 8080. Extract the supplied ZIP into official/ if absent. Run from the project root

```sh
python -X utf8 official/dataset/generate_dataset.py --seed-dir official/dataset --out expanded
python -X utf8 dataset.py
python -X utf8 -m unittest -v
python -X utf8 live.py
```

The tests use disposable databases. The generator and simulator are external challenge inputs. The local evaluation writes submission.jsonl and evaluation.json. For the simulator's LLM, export LLM_PROVIDER, LLM_API_KEY and optionally LLM_MODEL, then run python -X utf8 simulate.py against a fresh local server. For the complete local evaluation workflow use python -X utf8 judge_run.py. The separate optional tick editor uses VERA_LLM_PROVIDER (groq or openai), VERA_LLM_API_KEY and VERA_LLM_MODEL. It defaults to off. Offline compose stays deterministic. See [audit](FINAL_AUDIT.md) and [checklist](PLAN.md).

## Deploy
Render uses the free PostgreSQL service through pg8000. The current database expires on January 14, 2027. Local runs default to SQLite.
Use render.yaml to reproduce the Render Blueprint. Enter the four identity values and verify both web and Postgres plans are Free (database expires after 30 days) before deploying. Run python smoke.py with the assigned HTTPS base URL. See [operations and examples](OPERATIONS.md) and [verification](VERIFICATION.md).

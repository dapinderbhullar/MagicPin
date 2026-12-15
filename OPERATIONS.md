# Operations and API

## Project map

| Module | Responsibility |
| --- | --- |
| bot.py, models.py | FastAPI, metadata, typed envelopes, lifespan and start command |
| storage.py | SQLite WAL, context versions, chat state, blocked recipients and suppression |
| engine.py, policy.py | Relationship checks, time, consent, active offers, routing and priority |
| prompts.py, composer.py | Versioned category playbooks, evidence selection, template parameters and acceptance steps |
| conversation.py | Intent classification, reply transitions and turn history |
| evaluation.py, dataset.py | Local quality checks, official dataset loader, pair export |
| test_vera.py, live.py | Unit, live HTTP, process restart and simulator tests |
| simulate.py, smoke.py | Simulator configuration and deployment probes |

## Lifecycle

The database starts empty so initial judge pushes are authoritative. Each push replaces one complete snapshot. A repeat version preserves the first acknowledgment and timestamp. Older versions get HTTP 409. A malformed scope or envelope gets 400. Context bodies over 512000 bytes get 413. Supported timestamps include a UTC offset. Generated files are never preloaded into production.

Locally, one SQLite BEGIN IMMEDIATE transaction covers each write decision and state change. WAL allows concurrent health reads. On Render use the managed database and one free web service. A trigger ID can send once. The suppression key and identical text are each unique per merchant and recipient. Higher urgency wins, ties preserve input order. A tick processes at most 20 sends. Unsent triggers may be offered again. Retries after a lost HTTP response can suppress delivery because the transaction commits before the response reaches the judge.

First touches use the simulated template {{1}} — {{2}} {{3}} for greeting, evidence and CTA. Replies are synchronous responses to a fresh inbound message, which opens the 24-hour window. Wait never schedules a free-form send. There is no Meta registration or real delivery. STOP blocks future outreach to that recipient until teardown. An ordinary decline closes its conversation. Repeated automated replies end immediately. Merchant-only standalone replays can start without a previous tick. Customer conversations require a matching prior trigger and current permission.

## Example session

Run with an empty local service. The following synthetic examples are for contract testing only. Use the official generator for evaluation.

```python
import json
from urllib.request import Request, urlopen
base = "http://127.0.0.1:8080/v1/"
now = "2026-04-26T10:00:00Z"
def post(path, **data):
    req = Request(base + path, json.dumps(data).encode(), {"Content-Type":"application/json"})
    with urlopen(req) as res:
        return json.load(res)
def push(scope, key, /, **payload):
    return post("context", scope=scope, context_id=key, version=1, delivered_at=now, payload=payload)

push("category", "salons", slug="salons")
push("merchant", "demo", merchant_id="demo", category_slug="salons",
     identity={"name":"Demo Salon"}, performance={"calls":12,"window_days":7})
push("trigger", "event", id="event", merchant_id="demo", scope="merchant",
     kind="perf_dip", urgency=3, suppression_key="demo-week",
     expires_at="2026-04-27T00:00:00Z",
     payload={"metric":"calls","delta_pct":-0.2,"window":"7d"})
first = post("tick", now=now, available_triggers=["event"])["actions"][0]
print(first)
print(post("reply", conversation_id=first["conversation_id"], merchant_id="demo",
           customer_id=None, from_role="merchant", message="Later", received_at=now, turn_number=2))
print(post("tick", now=now, available_triggers=["event"]))
```

Expected reply and duplicate tick responses

```json
{"action":"wait","wait_seconds":1800,"rationale":"Give the requested time"}
{"actions":[]}
```

A first action includes conversation_id, merchant_id, nullable customer_id, trigger_id, send_as, template_name, template_params, body, cta, suppression_key and rationale. The full examples are in the supplied official/examples/api-call-examples.md. Live schemas are available under /openapi.json.

## Simulator

The unmodified official/judge_simulator.py hardcodes localhost:8080, a blank provider key and scenario all. Its main function requires a live provider even for unscored scenarios. live.py attempts that CLI then separately invokes the official all scenario methods with no scoring request. No mock provider is installed. The wrapper simulate.py sets configuration in memory before invoking the same main function. Keep credentials only in the local environment. Use BOT_URL for a different local port. Set TEST_SCENARIO to full_evaluation to request scoring with the configured provider. The simulator sends host UTC for ticks and only pushes seed data in this mode. Expired seeds can yield zero actions and it omits customer pushes. Never weaken expiry checks to force a score. The deterministic local report uses the brief's simulated time instead.

## Render deployment

1. Use a repository with the runtime modules, requirements.txt and render.yaml. The service does not need challenge data, logs, a local database or keys. Keep the original archive outside source control.
2. In Render create a Blueprint connected to that repository. The [Blueprint reference](https://render.com/docs/blueprint-spec) describes the service definition. Select Free web and Free Postgres in Singapore. Render injects VERA_POSTGRES_URL via an internal connection. pgstore.py serializes writes with a transaction advisory lock. SQLite WAL remains the local default. [Free limits](https://render.com/docs/free) include sleep after 15 idle minutes and Postgres expiry after 30 days. Warm the service before judging. Never configure hosted credentials in local tests.
3. Fill the identity variables listed in README. Keep the simulator credentials off Render. Check build and startup logs, then copy the assigned HTTPS origin. Run python smoke.py followed by that origin as the sole argument. This checks both GETs, an empty tick, an unknown conversation and rejection of malformed context without loading test data. Confirm the health counts are zero before warmup.
4. Submit the verified HTTPS origin without /v1. Keep the instance running during judging. For a private staging rehearsal, run the example against staging and wipe staging before reuse.
5. POST /v1/teardown with an empty JSON object at the end if the judge does not do so. It clears all application records and checkpoints the WAL on SQLite. Confirm zero counts, retire the service and delete the database and any retained snapshots under the provider's policy. No automatic time-based purge is assumed.

The judge contract has no authentication. All write routes, including teardown, are publicly callable if deployed without perimeter controls. Use synthetic challenge data only. Restrict ingress to judge addresses if provided, limit the exposure window and use a separate deployment per run. Do not use this service for real customer data.


## Optional editor and evaluation

Set VERA_LLM_PROVIDER to groq or openai and VERA_LLM_API_KEY in the hosting secret store. VERA_LLM_MODEL defaults to llama-3.3-70b-versatile or gpt-4o-mini respectively. Select a model supporting JSON object mode and max_completion_tokens. See the [Groq API reference](https://console.groq.com/docs/api-reference). The defaults in .env.example give temperature zero, 320 output tokens, a two-second HTTP timeout, one retry and a four-second total waiting budget. Limits are 512 output tokens, 6000 serialized prompt characters, one retry and six seconds waiting. Up to four high-priority candidates per tick can use the editor. A timed-out network worker can finish later. It cannot write to storage. Other messages use the local composer.

The editor chooses approved statement order and CTA wording through a JSON object with body placeholders, cta and send_as. Unknown objects fall back. Local code fills the other fields, rechecks the context fingerprint and revalidates policy within a write transaction. Provider I/O runs outside that transaction. Inputs include voice, trigger type, urgency, merchant evidence and offer presence, recent engagement labels, language and coarse customer state and consent when relevant. Names, appointment dates and service details for customers stay local. No response cache is retained because versions and consent can change. Usage logging is limited to provider and token count. The external simulator has separate credentials and sends the official scoring prompt.

Run python -X utf8 judge_run.py with the local server stopped. See OFFICIAL_JUDGE_REPORT.md. Run python -X utf8 compare.py after dataset.py to refresh the comparison from baseline.json. Only the ZIP includes the offline assessment files. Keep these out of the deployment repository.

## Public staging verification

Use the project workspace with expanded data. Set the HTTPS origin in the BASE_URL shell variable. Run python smoke.py with that URL for the default non-mutating probes. For staging run the following PowerShell commands on an empty dedicated instance, restarting in the hosting dashboard between commands.

    python smoke.py $env:BASE_URL seed
    python smoke.py $env:BASE_URL resume

The seed phase uses the supplied event clock. Resume checks counts, suppression and a reply referencing the original digest. Never run the seed phase during scoring. Clear staging with the teardown endpoint and check zero counts before warmup. Keep CORS disabled. A browser origin policy does not authenticate direct judge requests. Use the challenge interface only for synthetic records.

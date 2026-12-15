# Vera | Magicpin Merchant Assistant

**A stateful FastAPI service for the Magicpin AI Challenge.** Vera turns business events into WhatsApp-style messages for merchants and their customers. It returns proposed actions to the challenge harness. It does not send messages, book appointments, publish offers, or process payments.

[Quick start](#quick-start) · [Working example](#working-example) · [API reference](#api-reference) · [Architecture](#architecture) · [Configuration](#configuration) · [Testing](#testing) · [Deployment](#deployment) · [Troubleshooting](#troubleshooting)

| Component | Implementation |
|---|---|
| Runtime | Python 3.14, FastAPI, Pydantic, Uvicorn |
| Categories | Dentists, salons, restaurants, gyms, pharmacies |
| Storage | SQLite with write-ahead logging locally, PostgreSQL on Render |
| Composition | Deterministic rules by default, optional Groq editing |
| Verification | 39 local tests covering routing, conversations, safety, concurrency and recovery |

## Quick start

The API runs without a provider key or the official dataset. Use Python 3.14 in a virtual environment. The Render build pins Python 3.14.7.

```sh
git clone https://github.com/dapinderbhullar/MagicPin.git
cd MagicPin
python -m venv .venv
```

Activate the environment with the command for your shell.

| Shell | Command |
|---|---|
| Windows PowerShell | `.\.venv\Scripts\Activate.ps1` |
| Windows Command Prompt | `.venv\Scripts\activate.bat` |
| macOS or Linux | `source .venv/bin/activate` |

```sh
python -m pip install -r requirements.txt
python bot.py
```

Open [the local health endpoint](http://127.0.0.1:8080/v1/healthz). A fresh database returns zero counts. Restarting the service preserves existing records.

```json
{
  "status": "ok",
  "uptime_seconds": 0,
  "contexts_loaded": {
    "category": 0,
    "merchant": 0,
    "customer": 0,
    "trigger": 0
  }
}
```

> **Use synthetic data only.** The challenge API accepts unauthenticated writes and includes a destructive teardown endpoint. Run examples against your own local instance, separate from any active evaluation.

## Working example

A salon has recorded 12 calls in seven days. A performance event reports a 20% decrease. Vera uses both facts to offer a rebooking plan, then waits when the merchant asks for more time.

<details>
<summary><strong>Run the complete conversation with Python's standard library</strong></summary>

Keep the server running. Execute the following in a second Python session. Each run creates unique merchant and trigger IDs, so the example can be repeated without clearing the database.

```python
import json
from urllib.request import Request, urlopen
from uuid import uuid4

base = "http://127.0.0.1:8080/v1/"
now = "2026-04-26T10:00:00Z"
run = uuid4().hex[:12]
merchant_id = f"salon_{run}"
trigger_id = f"calls_{run}"

def post(route, **payload):
    request = Request(
        base + route,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=30) as response:
        return json.load(response)

def push(scope, key, payload):
    result = post("context", scope=scope, context_id=key, version=1,
                  delivered_at=now, payload=payload)
    assert result["accepted"]

push("category", "salons", {"slug": "salons"})
push("merchant", merchant_id, {
    "merchant_id": merchant_id,
    "category_slug": "salons",
    "identity": {"name": "Demo Salon", "languages": ["en"]},
    "performance": {"calls": 12, "window_days": 7},
})
push("trigger", trigger_id, {
    "id": trigger_id,
    "scope": "merchant",
    "merchant_id": merchant_id,
    "customer_id": None,
    "kind": "perf_dip",
    "source": "internal",
    "urgency": 3,
    "suppression_key": f"weekly_calls_{run}",
    "expires_at": "2026-04-27T00:00:00Z",
    "payload": {"metric": "calls", "delta_pct": -0.20, "window": "7d"},
})

tick = {"now": now, "available_triggers": [trigger_id]}
action, = post("tick", **tick)["actions"]
print(action["body"])
assert post("tick", **tick) == {"actions": []}

reply = post("reply", conversation_id=action["conversation_id"],
             merchant_id=merchant_id, customer_id=None, from_role="merchant",
             message="Later", received_at="2026-04-26T10:02:00Z", turn_number=2)
print(reply)
assert reply["action"] == "wait" and reply["wait_seconds"] == 1800
```

With the default configuration and a fresh category record, the example prints the following message.

> Demo Salon — Calls -20% over 7d. 12 calls in 7 days. Want a rebooking plan? YES / STOP

The repeated tick returns no actions. A wait decision tells the harness how long to pause. Vera does not schedule an outbound message.

</details>

## API reference

Send UTF-8 JSON with `Content-Type: application/json`. Use timezone-aware ISO 8601 timestamps, such as `2026-04-26T10:00:00Z`. Eligibility uses the simulated clock provided in the request.

| Method | Endpoint | Request | Result |
|---|---|---|---|
| POST | `/v1/context` | `scope`, `context_id`, `version`, `payload`, `delivered_at` | Acknowledgment or version conflict |
| POST | `/v1/tick` | `now`, `available_triggers` | Zero to 20 actions, ordered by urgency |
| POST | `/v1/reply` | Conversation, sender, message, time and turn number | `send`, `wait` or `end` |
| GET | `/v1/healthz` | No body | Status, uptime and record counts by scope |
| GET | `/v1/metadata` | No body | Public team identity, model, approach, version and submission time |

<details>
<summary><strong>Context identities, versions and relationships</strong></summary>

| Scope | Payload identity matching `context_id` | Relevant fields |
|---|---|---|
| `category` | `slug` | Voice, vocabulary, peer statistics, digest, catalog and trends |
| `merchant` | `merchant_id` | `category_slug`, identity, performance, subscription, offers, history and signals |
| `trigger` | `id` | Recipient scope, merchant ID, optional customer ID, kind, event payload, urgency, suppression key and expiry |
| `customer` | `customer_id` | Merchant ID, identity, relationship, state, preferences and consent |

Each record is keyed by `(scope, context_id)`. Send a **complete snapshot** with a nonnegative integer version. A greater version atomically replaces the prior snapshot. An equal version returns the original acknowledgment even if the new payload differs. A lower version returns HTTP 409.

```json
{"accepted": false, "reason": "stale_version", "current_version": 3}
```

In a trigger push, the outer `scope` is `trigger`. The inner `payload.scope` identifies the recipient as `merchant` or `customer`. Customer triggers require a matching customer ID and merchant relationship.

</details>

<details>
<summary><strong>Action fields and conversation decisions</strong></summary>

A tick accepts up to 2,000 trigger IDs. Urgency ranges from 1 to 5, with higher values first. The application skips missing, expired, ineligible and previously sent events. An empty `actions` list is a successful response.

| Action fields | Purpose |
|---|---|
| `conversation_id`, `trigger_id`, `merchant_id`, `customer_id` | Link the event to the conversation. Merchant-facing actions have a null customer ID. |
| `send_as` | `vera` for merchants or `merchant_on_behalf` for customers |
| `template_name`, `template_params` | Simulated first-contact template and parameters |
| `body`, `cta` | Rendered message and primary call to action |
| `suppression_key`, `rationale` | Duplicate prevention and a short explanation of the decision |

For replies, reuse the returned IDs. Set `from_role` to `merchant` or `customer`, supply `message` and `received_at`, and increase `turn_number` for each inbound turn.

| Decision | Additional fields | Typical behavior |
|---|---|---|
| `send` | `body`, `cta`, `rationale` | Answer a question or provide the requested draft |
| `wait` | `wait_seconds`, `rationale` | Respect a request for time |
| `end` | `rationale` | Close after a decline, automatic reply, opt-out or invalid conversation |

A decline ends the current conversation. An explicit STOP also blocks future outreach to the recipient. The harness is responsible for delivery and timing.

</details>

<details>
<summary><strong>Errors and cleanup</strong></summary>

| HTTP status | Meaning | Recommended action |
|---|---|---|
| 400 | Invalid JSON, identifier, timestamp, scope or payload | Check the request against [models.py](models.py) |
| 409 | A newer version is already stored | Reconcile with `current_version` before sending another snapshot |
| 413 | The request exceeds 512,000 bytes | Reduce the payload size |
| 415 | Unsupported media type | Set the JSON content type |
| 503 | Storage is unavailable or a lock timed out | Check database connectivity and retry with backoff |

**Destructive operation:** `POST /v1/teardown` clears all contexts, conversations, suppression records and opt-outs in the configured database. Use it only after an isolated test has ended. Verify that all four health counts return to zero.

</details>

## Architecture

```mermaid
flowchart TD
    A[Context updates] --> B[(Versioned context store)]
    C[Tick] --> D[Resolve trigger and recipient]
    B --> D
    D --> E{Eligible and unsent?}
    E -->|No| F[Skip event]
    E -->|Yes| G[Compose from verified facts]
    G --> H[Optional wording selection]
    H --> I[Validate and record action]
    I --> J[Return action to harness]
    J --> K[Inbound reply]
    K --> L[Check consent and conversation state]
    L --> M[Send, wait or end]
```

**Composition.** The category defines vocabulary and relevant business decisions. The merchant supplies facts such as calls, views and active offers. The trigger determines why the message is timely. Customer context adds language, history, preferences and permission where applicable.

**Consent.** Permission must cover the specific purpose. Promotional consent alone cannot authorize a recall, appointment or refill reminder. A revoked opt-in, incompatible channel or mismatched merchant prevents delivery. See [policy.py](policy.py) for the complete mapping.

**Consistency.** SQLite serializes writes with `BEGIN IMMEDIATE`. PostgreSQL uses a transaction-level advisory lock. A trigger ID can be sent once. Suppression keys and identical bodies are also checked per recipient. If a response is lost after commit, repeating the tick may return an empty list.

**Optional editing.** Groq can select from approved wording and ordering choices. Vera retains control of factual content, recipient, permission and sender. Provider requests run outside the write transaction. The final decision checks current context again and falls back to the deterministic draft on timeout, invalid output or a changed snapshot.

<details>
<summary><strong>Source map</strong></summary>

| Area | Files |
|---|---|
| HTTP service and validation | [bot.py](bot.py), [models.py](models.py), [boundary.py](boundary.py) |
| Eligibility and routing | [engine.py](engine.py), [policy.py](policy.py) |
| Composition and editing | [composer.py](composer.py), [prompts.py](prompts.py), [llm.py](llm.py) |
| Conversation state and replies | [conversation.py](conversation.py) |
| Persistence | [storage.py](storage.py), [pgstore.py](pgstore.py) |
| Dataset and local diagnostics | [dataset.py](dataset.py), [evaluation.py](evaluation.py) |
| Simulator and deployment checks | [live.py](live.py), [simulate.py](simulate.py), [judge_run.py](judge_run.py), [smoke.py](smoke.py) |
| Release packaging | [package_submission.py](package_submission.py) |

The Python entry point `bot.compose(category, merchant, trigger, customer=None)` produces an offline draft. Use the tick endpoint for permission, timing and duplicate checks before delivery.

</details>

## Configuration

Use [.env.example](.env.example) as a reference. Export values in the shell or set them in the hosting dashboard. The application does not automatically load an environment file. Never commit credentials.

| Variable | Default | Purpose |
|---|---|---|
| `PORT` | `8080` | HTTP port on `0.0.0.0` |
| `VERA_DB` | `state/vera.sqlite3` | Local SQLite database path |
| `VERA_POSTGRES_URL` | Unset | PostgreSQL connection string. Takes precedence over SQLite and is required on Render. |
| `TEAM_NAME`, `TEAM_MEMBERS` | Empty | Public display name and comma-separated member names |
| `CONTACT_EMAIL`, `SUBMITTED_AT` | Empty | Public contact address and submission timestamp with timezone |
| `MODEL`, `APPROACH`, `VERSION` | Built-in metadata | Model description, method and release version |

<details>
<summary><strong>Optional editor and evaluator settings</strong></summary>

| Variable | Default | Purpose |
|---|---|---|
| `VERA_LLM_PROVIDER` | `off` | Set to `groq` to enable editing on eligible ticks |
| `VERA_LLM_API_KEY` | Unset | Editor credential supplied through a secret store |
| `VERA_LLM_MODEL` | `llama-3.3-70b-versatile` | Model used by the editor |
| `VERA_LLM_TEMPERATURE` | `0` | Sampling temperature |
| `VERA_LLM_TOKENS` | `320` | Maximum completion tokens per request |
| `VERA_LLM_TIMEOUT` | `2` | Per-request timeout in seconds |
| `VERA_LLM_RETRIES` | `1` | Additional attempts, capped at one |
| `VERA_LLM_BUDGET` | `4` | Maximum seconds the tick waits for the editor batch, capped at six |

The editor considers up to four candidates per tick. Enabling it permits selected synthetic context to be sent to the provider. The simulator uses separate settings for `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL`, `BOT_URL` and `TEST_SCENARIO`. Keep evaluator credentials out of the hosted service.

</details>

## Testing

The test suite requires the original `magicpin-ai-challenge.zip`, distributed separately. Place the archive at the repository root. Stop any local service on port 8080 before running the suite. Run these commands from the project root without hosted database credentials.

```sh
python -m zipfile -e magicpin-ai-challenge.zip official
python -X utf8 official/dataset/generate_dataset.py --seed-dir official/dataset --out expanded
python -X utf8 dataset.py
python -X utf8 -m unittest -v
```

The generator produces **5 categories, 50 merchants, 200 customers and 100 triggers**. The loader validates identities and relationships before exporting the 30 canonical drafts. These records are test inputs. The running service starts with an empty database and receives its context through the API.

| Command | What it verifies or produces |
|---|---|
| `python -X utf8 dataset.py` | Writes `submission.jsonl` and `evaluation.json` with offline drafts, routing decisions and local estimates |
| `python -X utf8 -m unittest -v` | Tests context replacement, consent, multi-turn replies, duplicate prevention, concurrency, editor failures and restart recovery |
| `python -X utf8 live.py` | Attempts the supplied CLI and runs the unscored warmup and replay scenarios |
| `python -X utf8 judge_run.py` | Runs the evaluator workflow and saves `official_judge_results.json`. Credentialed runs may incur provider charges. |
| `python -X utf8 package_submission.py` | Checks the original archive and canonical drafts, then builds and verifies `vera-submission.zip` |

**Interpreting results.** Local estimates are diagnostic. The supplied simulator's default replay suite checks behavior without assigning a composition score. Full evaluation uses the host clock, so expired seed events can produce zero actions. The separate offline batch uses the supplied scorer and stops if the scorer returns a fallback. Offline drafts can be withheld by the live consent policy.

## Deployment

The [Render Blueprint](render.yaml) defines a free Python web service and a free PostgreSQL database in Singapore. Render injects the internal connection string through `VERA_POSTGRES_URL`. External database connections are disabled in the Blueprint.

1. Connect the repository to Render and select **New → Blueprint**.
2. Review `render.yaml` on the deployment branch. Confirm both resources use the free plan.
3. Populate the four identity fields in the dashboard. They are visible through `/v1/metadata`.
4. Deploy and wait for `/v1/healthz` to report `ok`. The build runs `python -m pip install -r requirements.txt` and the start command is `python bot.py`.
5. Run `python smoke.py <BASE_URL>` with the assigned base URL, without a `/v1` suffix. The default check exercises the five routes without inserting context records.

<details>
<summary><strong>Verify persistence across a redeploy</strong></summary>

Use an empty, isolated staging database and generate the official dataset locally first. Replace `$BASE_URL` with the HTTPS origin or set it as a shell variable. In PowerShell, use `$env:BASE_URL`.

```sh
python smoke.py "$BASE_URL" seed
```

Wait for a service restart or a new deployment to become healthy, then run the second phase.

```sh
python smoke.py "$BASE_URL" resume
```

The first phase inserts three official contexts, initiates a conversation and checks duplicate suppression. The second verifies that the records survived, the trigger remains suppressed and the conversation can continue. Clear only your staging records after the exercise. Never seed an active judge session.

</details>

**Free-tier limits.** The web service can sleep after 15 minutes of inactivity. A cold start can exceed the judge's 30-second deadline. Check health before the evaluation window and confirm the database expiry in Render. Free PostgreSQL instances expire after 30 days. See [Render's free-tier documentation](https://render.com/docs/free).

## Troubleshooting

| Symptom | What to check |
|---|---|
| `/docs`, `/redoc` or `/openapi.json` returns 404 | Interactive documentation is disabled. Use the [API reference](#api-reference) and [request models](models.py). |
| The first tick returns no actions | Verify the trigger ID, simulated time, merchant and category links, consent, prior sends and suppression key. |
| A changed payload has no effect | Increment the version and resend the complete snapshot. |
| Tests cannot load the dataset | Confirm `official/judge_simulator.py` and `expanded/test_pairs.json` exist. Run the generator from the repository root. |
| The local server cannot bind to its port | Stop the process using 8080 or change `PORT` for manual use. The test harness reserves 8080. |
| Render cannot start the service | Check the database status and the injected connection string. Hosted startup rejects a missing database URL. |
| The simulator reports no score | Check evaluator credentials, provider availability, event expiry and the selected scenario. Review the captured output before interpreting a result. |

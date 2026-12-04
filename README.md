# Self-healing agent harness

A FastAPI prompt endpoint wakes a durable Deep Agents execution. The agent uses
LangChain's model/tool iteration: plan, choose an action, call a tool, observe its
result, and continue until it returns a structured result or needs user input.
PostgreSQL stores sessions, checkpoints, incidents, and coding-work records.

The API and agent worker are separate processes. HTTP requests admit work and
return `202`; disconnecting does not stop the agent. The worker constructs the
native `create_deep_agent` graph with planning, bounded tools, a domain analyst,
and an incident-manager sub-agent. This repository does not implement a substitute
model loop or expose private chain-of-thought.

## Start locally

Requires Python 3.12 or 3.13, uv, and PostgreSQL 17 (or Docker for the included
database). Run these commands from the repository root:

```sh
uv sync --frozen
cp config/example.json config/local.json
cp .env.example .env
```

Edit `.env`: set your model/provider credential, API token, claim secret, and
database password/URL. The example model is configurable through `HARNESS_MODEL`.
Keep the database URL password consistent with `POSTGRES_PASSWORD`.

```sh
docker compose up -d --wait postgres
uv run --env-file .env self-healing-api
```

In a second terminal, start the worker:

```sh
uv run --env-file .env self-healing-worker
```

Equivalent entry points are:

```sh
uv run --env-file .env python -m self_healing
uv run --env-file .env python -m self_healing.api.worker
# Or use uvicorn directly to configure host/port/workers:
uv run --env-file .env uvicorn self_healing.api.app:create_app --factory
```

FastAPI docs are at `http://127.0.0.1:8000/docs`; `GET /healthz` confirms startup.
The API/worker apply the additive application schema on startup and require the
configured database role to have schema-creation rights. Restricted-role,
version-tracked migration deployment remains follow-up work.

## Wake the agent

Use the token you configured; replace the illustrative value below:

```sh
curl -X POST http://127.0.0.1:8000/v1/triggers \
  -H 'Authorization: Bearer YOUR_API_TOKEN' \
  -H 'Idempotency-Key: investigate-checkout-001' \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"Investigate checkout failures and register supported incidents"}'
```

The configured preset supplies target/source/environment. The agent collects the
example logs itself; no upload is required. Replace the example file source with
your configured read-only MCP source for actual investigations. Example fixture
data is not production telemetry. Real provider execution requires a valid model
credential; tests instead inject scripted model responses into the same graph.

The acknowledgement contains `session_id`, `run_id`, `status_url`, and
`events_url`. Read progress/results or subscribe to SSE:

```sh
curl http://127.0.0.1:8000/v1/runs/RUN_ID -H 'Authorization: Bearer YOUR_API_TOKEN'
curl -N http://127.0.0.1:8000/v1/runs/RUN_ID/events -H 'Authorization: Bearer YOUR_API_TOKEN'
curl http://127.0.0.1:8000/v1/incidents -H 'Authorization: Bearer YOUR_API_TOKEN'
```

Public events report model steps and completed tools, not private model reasoning.
Completed results include `record_refs` and `work_refs` read from committed audit
and work records, rather than identifiers inferred from model prose.
Repeat an HTTP intent with the same idempotency key/payload to recover its original
run. Use a new key for a new task. Principals with multiple scopes must select an
authorized `X-Harness-Scope` header.

For another turn, send the same trigger envelope to
`POST /v1/sessions/SESSION_ID/runs`. If a run waits for input, its status response
contains a pending request id/version; answer it through
`POST /v1/runs/RUN_ID/responses` with `request_id`, `expected_version`, and `answer`,
plus authentication and a fresh idempotency key. The same graph/thread resumes.
Cancellation is `POST /v1/runs/RUN_ID/cancellation` and stops at a safe point.

Incident-manager tools resolve collected evidence references, calculate exact
fingerprints in code, and commit incidents/occurrences and eligible coding-work
records transactionally. Pull work using `/v1/coding-work`; atomic claim endpoints
use the configured claim secret. Push delivery and progress callbacks are still
tracked in [TODO.md](TODO.md). Work creation is not a claim of external delivery.

## Verify

```sh
uv run pytest tests/unit -q
uv run ruff check src tests
uv run ruff format --check src tests
```

Integration tests require a **disposable** database whose name ends in `_test`:

```sh
docker run --name self-healing-test-postgres \
  -e POSTGRES_USER=harness -e POSTGRES_PASSWORD=harness-test \
  -e POSTGRES_DB=harness_test -p 127.0.0.1:55432:5432 -d postgres:17-alpine
uv run pytest tests/integration -q
```

Override `HARNESS_TEST_DATABASE_URL` for another disposable test database.
Fixtures truncate their test tables; never use a production URL. The end-to-end
tests use the real API, worker, native graph, delegation, tools, and PostgreSQL,
with scripted model responses; no paid calls or production telemetry are needed.

See [specifications](spec/README.md) for the full intended V1 and
[TODO.md](TODO.md) for functionality still outstanding. This runnable investigation
path does not imply that every V1 lifecycle/integration contract is complete.

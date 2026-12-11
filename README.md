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

## Codex project commands

Repository-local skills in `.agents/skills/` provide these Codex commands:

| Command | Workflow |
| --- | --- |
| `$plan` | Inspect progress and plan the next slice using agent-skills planning-and-task-breakdown. |
| `$verify` | Start Docker services and smoke-test the live API and agent harness over HTTP. |
| `$specs` | Inspect specifications or draft a requested change using agent-skills spec-driven-development. |
| `$install` | Build Docker images, prepare missing configuration, and run automated quality checks and tests. |

The referenced `agent-skills` plugin must be available in Codex. Add a task after
the command to focus it, for example `$plan finish coding handoff` or
`$specs add callback authentication`. In Codex CLI or the IDE extension, type `$`
or use `/skills` to select a workflow. Restart Codex if new skills do not appear.
These commands are instructions for Codex; verification and installation run
only when invoked.

## Install and run with Docker

Requires Docker with Docker Compose and a running Docker engine. Host Python and
uv are optional. `$install` prepares missing configuration files, builds the
shared API/worker image from `uv.lock`, and checks entry points, lint, formatting,
unit/integration tests, and package builds in a separate checks image. It uses a
disposable test database and leaves application services stopped. Start manual
setup from the repository root with:

```sh
test -e .env || cp .env.example .env
test -e config/local.json || cp config/example.json config/local.json
docker compose config --quiet
docker compose --profile install-checks build api checks
docker compose run --rm --no-deps api self-healing-api --help
docker compose run --rm --no-deps worker self-healing-worker --help
```

Run the automated installation checks listed below before runtime verification.

Edit `.env` to set `OPENAI_API_KEY` (or your selected provider's credential),
`HARNESS_API_TOKEN`, `HARNESS_CLAIM_SECRET`, and `POSTGRES_PASSWORD`. Select the
provider/model with `HARNESS_MODEL`. Compose derives the application database URL
from `POSTGRES_PASSWORD` using the internal hostname `postgres`. For an external
database or a password with URL-reserved characters, set
`HARNESS_DOCKER_DATABASE_URL` with the URL-encoded password. Custom configuration
should use `HARNESS_DATABASE_URL` as its `database_url_env`.

Start the stack when ready:

```sh
docker compose up -d --wait
docker compose logs -f api worker
```

`$verify` starts this stack and checks API health, authentication, and a small
live investigation through the configured model provider. It polls the admitted
run to completion and checks tool execution and structured results. This creates
durable run/evidence records and incurs normal provider charges. It leaves the
stack running and reports a provider failure separately from container health.

The API is at `http://127.0.0.1:8000`. Both application services wait for a healthy
PostgreSQL 17 container, mount `config/` read-only, and share a persistent artifact
volume at `/app/data/artifacts`. Keep `artifact_root` at `data/artifacts` (or that
absolute path) to use the shared volume. The image runs as a non-root user and
excludes local configuration and credentials from its build context.
`docker compose down` stops the stack while retaining database and artifact
volumes. Changing `POSTGRES_PASSWORD` after database initialization also requires
updating that database role's password.

The dependency layering follows the [uv Docker guide](https://docs.astral.sh/uv/guides/integration/docker/#intermediate-layers),
and database readiness uses [Compose health dependencies](https://docs.docker.com/compose/how-tos/startup-order/).

## Use Replicate

Set these values in `.env` to use Replicate for the coordinator and its specialists:

```dotenv
HARNESS_MODEL=replicate:ibm-granite/granite-4.1-8b
REPLICATE_API_TOKEN=your-replicate-token
```

`OPENAI_API_KEY` is unnecessary when Replicate is selected. Keep the API token,
claim secret, and database settings configured as above. Compose passes `.env`
to both application services. Rebuild after updating dependencies, then recreate
the services to pick up your environment changes:

```sh
docker compose build api
docker compose up -d --wait
```

The adapter uses the [LangChain Replicate chat integration](https://github.com/ibm-granite-community/langchain-replicate#tool-calling),
locked to an upstream Git commit because it is not published on the package
registry. The image includes Git to install that dependency. Choose a compatible
chat model that accepts messages and tools and returns chat-completion output;
arbitrary text or image prediction models cannot drive this agent. The example
above is the integration's documented tool-calling model. Model versions can be
pinned with `replicate:owner/name:version`.

The adapter accepts nullable prediction versions during creation, polling, and
cancellation, without changing the SDK globally. Models that do not expose both
`messages` and `tools` inputs are rejected before prediction creation. In
particular, Replicate's `openai/gpt-4.1` endpoint exposes messages but no native
tools input, so it cannot drive this harness through this adapter. Use a compatible
tool-calling endpoint, such as the integration's documented Granite model, or an
OpenAI provider identifier with an OpenAI credential.

Credentials are read from `REPLICATE_API_TOKEN` at execution time and stay out of
stored run configuration. Provider tests use simulated HTTP responses to verify
tool execution and structured results; they do not verify live model quality or
account access. Existing provider identifiers such as `openai:gpt-4.1` continue
to use LangChain's normal model selection.

## Switch between Replicate and local Ollama

Select either provider through the same `HARNESS_MODEL` setting in `.env`:

| Provider | `HARNESS_MODEL` | Credential |
| --- | --- | --- |
| Replicate Granite | `replicate:ibm-granite/granite-4.1-8b` | `REPLICATE_API_TOKEN` |
| Local Ollama Gemma | `ollama:gemma4:12b` | No provider key required |

For local Gemma, run Ollama on the host with `gemma4:12b` installed, and set:

```dotenv
HARNESS_MODEL=ollama:gemma4:12b
OLLAMA_BASE_URL=http://host.docker.internal:11434
OLLAMA_NUM_CTX=16384
OLLAMA_NUM_PREDICT=2048
OLLAMA_THINK=false
```

`host.docker.internal` reaches the host from Docker Desktop. For host-based
development, use `http://127.0.0.1:11434` instead. On Linux Docker Engine, configure
a `host.docker.internal:host-gateway` extra host mapping and make Ollama reachable
on that interface. The model must support native tool calling; check its
capabilities using Ollama's `/api/show` endpoint. The context size is configurable
because the coordinator's tool definitions and evidence need room beyond a short
chat prompt. Larger values require more local memory.
Thinking output is disabled by default for local agent execution; set
`OLLAMA_THINK=true` to enable it on models that support it, at the cost of longer
generation times.
Each local model response is limited to 2048 generated tokens by default; raise
`OLLAMA_NUM_PREDICT` when a task needs a larger structured result.

After changing provider settings, recreate the application services so both
processes receive the new environment:

```sh
docker compose up -d --wait --force-recreate api worker
```

`$verify` then runs the live HTTP smoke investigation with that provider. Model
selection is saved when a run is admitted; existing runs keep their original
model. The native [ChatOllama integration](https://docs.langchain.com/oss/python/integrations/chat/ollama#tool-calling)
keeps the same agent graph, evidence tools, and structured results for local runs.
The harness adapter preserves Ollama's `tool_name` on tool results so local models
can associate collected evidence with the original function call.

Live verification completed successfully with Replicate Granite 4.1 8B. Local
`gemma4:12b` called the evidence tool, but its smoke investigation did not return
the required structured result. Ollama provider support is available; this Gemma
model's full investigation path remains unverified. Protocol regression tests
use simulated provider responses and do not establish live model reliability.

## Optional host development

Requires Python 3.12 or 3.13, uv, and PostgreSQL 17 (or Docker for the included
database). Run these commands from the repository root:

```sh
uv sync --frozen --group dev
test -e config/local.json || cp config/example.json config/local.json
test -e .env || cp .env.example .env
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

## Automated installation checks

These checks belong to `$install`. The `install-checks` profile isolates the test
runner and a disposable `harness_test` PostgreSQL database from the running
application. Host Python and uv are unnecessary:

```sh
docker compose run --rm --no-deps checks ruff check src tests
docker compose run --rm --no-deps checks ruff format --check src tests
docker compose run --rm --no-deps checks pytest tests/unit -q -p no:cacheprovider
docker compose --profile install-checks up -d --wait postgres-test
docker compose run --rm checks pytest tests/integration -q -p no:cacheprovider
docker compose run --rm --no-deps checks uv build --out-dir /tmp/dist
docker compose rm --stop --force postgres-test
```

Always remove `postgres-test` after checks, including after failures. Its storage
is temporary. Application database and artifact volumes are preserved.
For optional host development, equivalent checks are:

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

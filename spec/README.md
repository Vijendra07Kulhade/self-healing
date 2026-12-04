# V1 specification review

Status: module map approved 2026-12-02; the detailed specifications linked below
are proposed. These are design contracts, not descriptions of implemented code.
Review revision: 2026-12-03, with shared data contracts and an end-to-end acceptance
matrix added to the existing module specifications.

Read the [shared contracts](contracts.md) for cross-module field definitions and
the [acceptance specification](acceptance.md) for observable V1 success criteria.

## Objective

A FastAPI prompt/preset endpoint wakes a durable Deep Agents loop. It collects
its own evidence, delegates bounded analysis, manages incidents/defects, and
hands actionable work to an external coding harness. Log investigation and
curated BigQuery quality analysis share the same runtime. No evidence upload is
required to start a run.

## Specifications and source placement

| Module id | Specification | Planned source |
| --- | --- | --- |
| `configuration` | [Configuration](SPEC-configuration.md) | `src/self_healing/configuration/` |
| `capability-execution` | [Capabilities](SPEC-capability-execution.md) | `src/self_healing/capabilities/` |
| `session-state` | [Sessions and durable execution](SPEC-session-state.md) | `src/self_healing/sessions/` |
| `agent-runtime` | [Agent runtime](SPEC-agent-runtime.md) | `src/self_healing/runtime/` |
| `trigger-ingress` | [Trigger admission](SPEC-trigger-ingress.md) | `src/self_healing/triggers/` |
| `incident-records` | [Incidents, defects, and work records](SPEC-incident-records.md) | `src/self_healing/incidents/` |
| `log-analysis` | [Log investigation](SPEC-log-analysis.md) | `src/self_healing/domains/log_analysis/` |
| `customer-quality` | [Customer quality](SPEC-customer-quality.md) | `src/self_healing/domains/customer_quality/` |
| `coding-handoff` | [Coding handoff](SPEC-coding-handoff.md) | `src/self_healing/coding_handoff/` |
| `http-api` | [FastAPI interface](SPEC-http-api.md) | `src/self_healing/api/` |

The [approved capability map](capability-map.md) owns dependency direction.
Provider modules own the interfaces described in their specifications. Examples
below use conceptual typed values; they do not promise an existing SDK class.
Shared contracts and acceptance scenarios supplement those provider interfaces;
they do not introduce additional modules or an implementation plan.

## Common technical and style contract

- Python with FastAPI/Pydantic at HTTP edges; Deep Agents/LangChain/LangGraph for
  agent construction and checkpoints; PostgreSQL for durable application data.
  Exact package/runtime versions and compatible checkpoint/MCP integrations must
  be pinned and exercised during implementation. No production dependency is
  selected solely because an unverified example happens to import it.
- Four-space indentation; snake_case modules, functions, and JSON fields;
  PascalCase typed models; 100-character source line limit. Proposed tooling:
  uv, Ruff, pytest. SQL uses bound parameters and versioned migrations.
- UUID resource ids, UTC timestamps, explicit schema versions, optimistic record
  versions, and structured errors. Scope ids identify configured access domains;
  they do not presume a full multi-tenant product.
- Separate evidence observations, causal hypotheses, and committed record
  effects. Never treat model text or external data as trusted authorization.
- Public operations return typed results. Business failures carry stable codes
  such as `ACCESS_DENIED`, `VERSION_CONFLICT`, `APPROVAL_REQUIRED`,
  `SOURCE_UNAVAILABLE`, `BUDGET_EXHAUSTED`, and `EFFECT_UNKNOWN`.

Example of intended style, not implemented code:

```python
async def register_occurrence(
    request: OccurrenceInput,
    context: MutationContext,
) -> OccurrenceResult:
    """Commit a retry-safe occurrence and its related record effects."""
```

## Planned verification commands

These commands become executable when packaging and tests exist; none is
reported as passing at this documentation stage.

```sh
uv sync --extra dev
uv run pytest tests/unit tests/acceptance -q
uv run pytest tests/integration -m postgres -q
uv run pytest tests/integration -m live -q
uv run ruff check .
uv run ruff format --check src tests
uv build
uv run uvicorn self_healing.api.app:create_app --factory
uv run python -m self_healing.api.worker
```

Deterministic tests use stub models, sources, and the external coding harness.
PostgreSQL integration tests use a disposable test database and real concurrent
transactions. Live integrations are opt-in; no default test requires paid model
calls, production data, or production write credentials. No arbitrary coverage
percentage is assumed; specified success and failure paths must be exercised.

## Shared rules

- Always: validate external inputs/results, enforce granted scope at execution,
  keep credentials outside prompts, record provenance, audit record effects,
  preserve retry identities, and return partial results honestly.
- Ask the product user at runtime: missing essential scope, gated tool actions,
  incident resolution, record merging, and any ungranted lifecycle operation.
- Never: run an unrestricted shell, edit target-agent code here, treat coding
  completion as incident resolution, invent metric definitions, or silently
  merge uncertain matches.
- Implementation must not weaken permissions, lifecycle gates, or duplicate
  protections to satisfy a failing check. Review changes to these contracts
  before implementing changed behavior.

## Integration inputs still needed

Concrete log tool/MCP names and source schemas; curated BigQuery query/result
contracts; quality metric/baseline/cohort definitions; target-agent/repository
mapping; model/provider choice; authentication issuer/principal mapping; coding
harness destination and supported claim/callback contract; operational retention
and deployment settings. Missing configuration disables the affected integration
or yields a precise clarification/result; it does not block designing the seams.

## Deferred

Target code edits, deployment, and remediation remain external. Built-in
scheduling, arbitrary event-bus connectors, dynamic model routing, recursive
delegation, remote skill installation, and multi-host object-storage deployment
are outside V1. Detailed implementation plans/tasks follow specification review.

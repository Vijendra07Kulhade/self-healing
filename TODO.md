# Next changes

Build checkpoint: 2026-12-03. The repository contains the agreed specifications
and a tested implementation foundation. It is **not yet a runnable FastAPI
service or a completed V1 harness**. Continue the approved scope rather than
restarting design. [Detailed task tracking](tasks/todo.md),
[implementation plan](tasks/plan.md), [specifications](spec/README.md), and
[27 acceptance scenarios](spec/acceptance.md) are the reference documents.

## Current implementation

- Validated configuration and shared typed models.
- PostgreSQL schema, retry-safe admission, run claims/fencing, events, budgets,
  clarification responses, cancellation, and scoped session reads.
- Configured file/MCP evidence collection with server-owned artifact storage.
- Conservative log signatures and configured curated-data metric calculations.
- Transactional incident occurrences, active-episode matching, recurrence,
  initial coding-work/outbox creation, and atomic coding-work claims.
- Native Deep Agents graph with analyst/incident-manager slots, planning,
  fenced PostgreSQL checkpoints, and a deterministic model integration test.

These are implemented subsets; the checkboxes below identify missing work.

## Next working slice: prompt to persisted investigation

- [ ] Implement the FastAPI application factory and lifespan resources.
- [ ] Add verified bearer-token/principal/scope dependencies using configured
  environment secret references; do not introduce anonymous fallback.
- [ ] Bind `/v1/triggers`, sessions/runs/status, clarification/approval responses,
  cancellation, artifacts, and progress polling/SSE to the existing modules.
- [ ] Add the worker entry point with claim/heartbeat/shutdown coordination.
- [ ] Compose domain registrations and incident-manager tools. The runtime's
  default domain tool factory is currently empty; record persistence must be
  wired explicitly rather than left to model prose.
- [ ] Prove prompt-only HTTP submission → autonomous collection → validated
  findings → incident/work creation with deterministic fixtures and PostgreSQL.

## Complete incident management and external handoff

- [ ] Add defect creation/update, incident/defect linking, permitted lifecycle
  transitions, merge handling, and immutable audit history.
- [ ] Wire operation/version-specific approvals to guarded mutations in the same
  transaction; verify denial, replay, stale versions, and competing transitions.
- [ ] Promote blocked work when actionable context becomes available; preserve
  work lineage when incidents later link to defects.
- [ ] Implement outbox leasing, bounded push retries, pull/claim endpoints, and
  authenticated idempotent coding-harness progress callbacks.
- [ ] Configure the claim-signing secret at composition time. Coding claim
  tests inject a test-only secret; production must receive its own secret.
- [ ] Keep coding completion separate from incident resolution and quality
  verification. Never run target-agent code changes in this harness.

## Strengthen restart and execution guarantees

- [ ] Journal semantic tool/operation identities and budget reservations so graph
  replay does not double-charge or repeat effects after a lost checkpoint.
- [ ] Reconcile graph completion versus run-result persistence after a crash;
  clear/consume resume intents before subsequent recovery decisions.
- [ ] Test actual worker/process termination, stale checkpoint writes, approval
  consumption, cancellation races, and unknown external outcomes.
- [ ] Ensure heartbeat failure stops new actions; retain partial findings and
  committed effects on cancellation, budget exhaustion, and other failures.
- [ ] Finish immutable run snapshots for skill/source/metric versions and test
  recovery after configuration changes. Resolve source configs from the saved
  snapshot without requiring the source to remain in the live settings map.

## Finish capability and quality workflows

- [ ] Add container-only diagnostic scripts with bounded mounts, network,
  process/memory/time/output limits, and no host-shell fallback.
- [ ] Complete native skill/resource loading limits, version pinning, and named
  command bindings; test child grants and progressive instruction loading.
- [ ] Validate configured MCP input/result schemas, pagination/completeness,
  credential handling, and malformed/error tool results for both transports.
- [ ] Wire curated BigQuery collection and metric evaluation into the quality
  domain; configure actual query references, metric/cohort/baseline definitions,
  and target mappings without inventing production values.
- [ ] Validate all supporting/contradicting evidence references, causal status,
  source provenance, and target/version compatibility before storing findings.

## Delivery and operational readiness

- [ ] Add version-tracked application migrations, restricted database roles,
  configured retention/cleanup, and artifact orphan reconciliation.
- [ ] Add example configuration/environment files, Compose setup, and a README
  with API/worker startup and local test instructions.
- [ ] Build and inspect the wheel, including packaged migration files.
- [ ] Expand coverage to the full acceptance matrix, review permissions and
  concurrency rules, and record any remaining live-integration limitations.

## Reproduce the current checks

```sh
uv sync
uv run pytest tests/unit -q
uv run pytest tests/integration -q
uv run ruff check src tests
uv run ruff format --check src tests
```

Integration tests default to
`postgresql://harness:harness-test@127.0.0.1:55432/harness_test` or use
`HARNESS_TEST_DATABASE_URL`. Fixtures require a database name ending in `_test`
before truncating test tables. Never point these tests at a production database.
The current test container is named `self-healing-test-postgres` and uses
`postgres:17-alpine`; its credentials are local disposable test values.

Last verification at this checkpoint: 18 tests passed, including real PostgreSQL
checks. Tests are not evidence that the unfinished endpoints/features above exist.

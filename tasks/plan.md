# Implementation plan — V1

Source: approved specifications under [spec/](../spec/README.md). User authorized
building on 2026-12-03. Work proceeds in tested slices; progress lives in
[todo.md](todo.md). No deployment, live data collection, or external coding work
is initiated merely by building this repository.

## Construction order

1. Package and validate configuration/contracts; establish deterministic tests.
2. Durable PostgreSQL admission, scoped FastAPI trigger/status access, and workers.
3. Native Deep Agents execution with persisted checkpoints, bounded capabilities,
   clarification/approval and resume.
4. Log collection/classification, deterministic fingerprints, incident/defect
   operations and retry-safe work creation.
5. Shared push/pull work claims, delivery and callbacks.
6. Curated-data quality evaluation using configured metrics and tool contracts.
7. End-to-end recovery/concurrency checks, packaging, configuration examples and
   operating instructions.

Use native SDK construction and checkpoint interfaces verified against the
installed dependency set. Configure unknown source/metric/destination values,
and fail explicitly when an enabled integration is incomplete. Production uses
PostgreSQL; deterministic model/source adapters are injected only by tests.

## Verification

Write meaningful failing tests before each behavior. Unit/HTTP fixtures need no
paid model calls. Exercise uniqueness, atomic mutations, and races against real
PostgreSQL when a disposable local server is available. Container isolation
requires Docker. Report unavailable verification explicitly; never replace a
required production guarantee with an in-memory fake.

## Risks

Framework drift: inspect installed signatures/source and lock compatible versions.
Unknown effect on retry: persist identities before dispatch and reconcile effects.
Missing source/metric/auth configuration: validate and supply examples without
inventing credentials or production datasets. Recovery: fence ownership before
checkpoint/domain mutations and retain stable operation identities.

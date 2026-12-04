# V1 implementation progress

Each task adds a focused behavior with its regression checks. Do not mark a task
complete merely because scaffolding or an unverified adapter exists.

- [ ] T01 Package/configuration — validated snapshots, redacted errors, contracts;
  verify configuration and contract unit tests. Dependencies: none.
- [x] T02 Durable admission — PostgreSQL migrations, idempotent triggers/sessions;
  verify HTTP admission, concurrency and payload conflicts. Depends: T01.
- [ ] T03 Worker ownership — claim/heartbeat/events/budget/resume projections;
  verify stale owner, cancellation and recoverable work. Depends: T02.
- [x] T04 Native agent — Deep Agents graph/checkpoints/tools/child definitions;
  verify scripted-model collection and bounded delegation. Depends: T03.
- [ ] T05 User interaction — clarification/approval/steering endpoints and resume;
  verify exact version-bound response behavior and approval consumption. Depends: T04.
- [ ] T06 Log investigation — bounded configured sources and conservative signatures;
  verify equivalence/distinction fixtures and insufficient evidence. Depends: T04.
- [ ] T07 Incident operations — transactional occurrence/defect/lifecycle/audit/work;
  verify replay, recurrence and concurrency using PostgreSQL. Depends: T03,T06.
- [ ] T08 External coding work — push/pull claims, outbox retries and callbacks;
  verify stub receiver, simultaneous claims and event replay. Depends: T07.
- [ ] T09 Curated quality — configured retrieval/metrics/baselines and findings;
  verify known calculations, incompatible cohorts and work creation. Depends: T04,T07.
- [ ] T10 Capabilities — MCP grants, progressive skills, bounded artifacts/scripts;
  verify permissions, size/path/transport limits and no host fallback. Depends: T04.
- [ ] T11 Delivery review — acceptance checks, clean build/lint, examples and README;
  record exact verification and unresolved operational configuration. Depends: T01–T10.

Checkpoint after each verified slice: relevant tests pass, no disabled checks,
application still imports/builds, and spec contracts remain intact.

2026-12-04: added runnable FastAPI/worker entry points and a full HTTP-to-native-
graph-to-incident test, including actual specialist delegation. The root
[TODO.md](../TODO.md) distinguishes completed endpoint wiring from pending
lifecycle, recovery-hardening, quality and push/callback features.

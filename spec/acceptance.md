# V1 acceptance specification

Status: proposed for review, 2026-12-03. These are required observable outcomes,
not an implementation task list or a report of tests already passing.
See [shared contracts](contracts.md) and the [module index](README.md).

## Test environment and evidence

Use deterministic scripted model responses, configured source/MCP fixtures, a
disposable PostgreSQL database, and a stub external coding harness. Container
isolation checks require a test container runtime. Live service/model checks are
opt-in and separate from repeatable acceptance checks.

For each case retain its HTTP response/status, public run/event trace, relevant
record/operation ids and database counts, and external stub execution identities.
Assertions must cross the provider module's interface. Concurrency guarantees
must be demonstrated with real PostgreSQL transactions, not an in-memory fake.

## Acceptance matrix

| Id | Given / action | Required observable result | Responsible modules |
| --- | --- | --- | --- |
| A01 | A permitted caller submits only a prompt, with configured defaults. | `202` returns durable session/run ids; no upload or explicit session creation is required. | `http-api`, `trigger-ingress`, `session-state` |
| A02 | A log preset supplies source/target/time defaults. The caller supplies no logs. | The agent queries allowed sources, collects bounded evidence, and returns findings with resolvable provenance. | `log-analysis`, `agent-runtime`, `capability-execution` |
| A03 | A prompt omits essential service/environment context not available in defaults. | The run waits for typed clarification; an authorized response resumes the same run/thread without guessing scope. | `agent-runtime`, `session-state`, `http-api` |
| A04 | A quality preset identifies a curated BigQuery source and complete metric contract. | The agent retrieves curated rows, evaluates the configured metric, and returns target/cohort/baseline evidence and supported candidates. | `customer-quality`, `capability-execution`, `agent-runtime` |
| A05 | The metric definition is missing or the cohort/sample comparison is invalid. | No fabricated score/improvement or forced causal label; return a precise unavailable/insufficient-evidence outcome or clarification. | `configuration`, `customer-quality` |
| A06 | Source fixtures return valid empty results, denied access, malformed results, or timeout. | Those outcomes remain distinguishable; any follow-up collection stays within authorized sources and budget. | `capability-execution`, both domains |
| A07 | Fixtures cover each of the ten causal labels, multiple factors, and ambiguous logs. | Validated evidence-backed labels; insufficient evidence can have no label. A timeout or low score alone does not imply `model_defect`. | `log-analysis`, `customer-quality` |
| A08 | The parent delegates classification/quality analysis and record management. | Children receive selected context and subset tools, return typed outputs, and cannot delegate again. | `agent-runtime`, domain registrations |
| A09 | A selected skill asks for an ungranted tool or contains instruction-like external data. | Execution grants remain unchanged; denial is explicit and no unauthorized effect occurs. | `capability-execution`, `agent-runtime` |
| A10 | A diagnostic script requests a forbidden mount/network path or the sandbox is unavailable. | Restrictions are enforced; no host-shell fallback. Allowed execution retains bounded output/provenance. | `capability-execution` |
| A11 | The same trigger source event is delivered concurrently with different HTTP keys. | Exactly one admission/run; conflicting semantic payloads are rejected, and an HTTP retry returns the original ids. | `trigger-ingress`, `session-state`, `http-api` |
| A12 | A second turn arrives while the session is running or waiting for a user. | No second active run; conflicting submission returns `409`. After completion a new turn uses the same session thread. | `session-state`, `http-api` |
| A13 | A client disconnects and later reconnects, or the API process restarts. | Durable work continues; ordered progress can be replayed/deduplicated, or cursor expiry directs the client to current state. | `session-state`, `http-api` |
| A14 | A worker crashes after a committed incident write but before its next checkpoint. | Recovery keeps the same run, replays the operation result without another occurrence/work item, and fences stale owners. | `session-state`, `agent-runtime`, `incident-records` |
| A15 | Child calls/retries reach the shared execution budget, including across resume. | No fresh budget on resume; stop with `budget_exhausted`, useful partial findings, and committed effects. | `session-state`, `agent-runtime`, `capability-execution` |
| A16 | The same source event is ingested again, including after resolution. | No additional occurrence/incident/work effect; byte hashes alone are not used as occurrence identity. | `log-analysis`, `incident-records` |
| A17 | Distinct source events share an exact supported signature in an active episode. | One incident with distinct occurrences; concurrent ingestion does not create another active episode. | `incident-records` |
| A18 | A genuinely new matching occurrence happens after resolution; or known late evidence arrives. | Recurrence creates a new linked episode; late evidence attaches to its unambiguous original episode. Ambiguous event timing requires review. | `incident-records`, `log-analysis` |
| A19 | Two failures differ in preserved diagnostic structure or environment/service. | They remain distinct under versioned fingerprints; changed rule versions do not silently match old digests. | `log-analysis`, `incident-records` |
| A20 | The agent requests resolution or merging with missing, rejected, stale, or valid approval. | Only the valid operation/version-specific decision permits the atomic mutation; denied/stale requests cause no record effect. | `session-state`, `incident-records`, `http-api` |
| A21 | A new record is actionable, or target/evidence context is missing. | Record and work/outbox commit together; actionable work is eligible, incomplete work stays blocked with reasons. | `incident-records` |
| A22 | Push notification is retried after a lost acknowledgement while a pull worker also sees the item. | One work identity and one successful coding claim; duplicate delivery does not start another coding execution. | `coding-handoff`, `incident-records`, `http-api` |
| A23 | A later defect links to an incident already handed off. | Existing work/execution lineage is preserved; no independent coding job is created solely by the new link. | `incident-records` |
| A24 | Coding callbacks are duplicated, conflict in payload/version, or report success. | Exact replay returns its result; conflicts are rejected. Progress is retained without automatic incident resolution or claimed score improvement. | `coding-handoff`, `incident-records`, `http-api` |
| A25 | A target-agent verification run follows coding completion. | Metric/cohort/target lineage is retained; only a compatible measured comparison supports reporting observed improvement. | `customer-quality`, `trigger-ingress` |
| A26 | A caller requests another scope's run, record, artifact, stream, approval, or work claim. | Access is denied without leaking credentials, raw evidence, or protected resource details. | `http-api`, provider modules |
| A27 | Cancellation races an in-flight tool or external work notification. | Stop at a safe point, preserve committed effects and unknown-outcome evidence, and do not imply cancellation of an external coding execution without acknowledgement. | `agent-runtime`, `session-state`, `coding-handoff` |

## Readiness for implementation planning

- All ten module specifications are linked and trace to the approved capability
  map. Shared shapes have one owning provider and no conflicting field semantics.
- Detailed lifecycle/approval policy and external push/pull claim behavior are
  reviewed as proposed contracts, distinct from approval of module responsibilities.
- Unknown source, metric, target, authentication, retention, and external-harness
  values are identified as integration inputs; no fixture default is presented as
  a production decision.
- The default repeatable suite needs no paid model call or production write.
  Disposable database/container requirements are documented where used.
- No case assumes code changes, deployment, or remediation execution inside this
  harness. Those remain the external coding harness's responsibility.

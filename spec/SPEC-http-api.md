# Spec: http-api — V1

Status: proposed. Module id: `http-api`. Depends on: `configuration`,
`capability-execution`, `session-state`, `agent-runtime`, `trigger-ingress`,
`log-analysis`, `customer-quality`, `incident-records`, `coding-handoff`.
Inherits [shared conventions and commands](README.md).

## Objective and composition

Expose a FastAPI service that wakes the agent loop from prompts/presets and
provides durable results, human interaction, and coding-harness interoperability.
Request handlers perform validation/admission or bounded queries, not diagnosis.

`create_app(settings, dependencies) -> FastAPI` constructs the HTTP application.
Shared composition registers configured domain definitions and binds trusted
execution contexts. Agent and delivery worker entry points use that same
composition without running the HTTP server. FastAPI lifespan owns API clients
and pools; workers explicitly own their model/MCP/container and pool lifecycles.

## Typed resource contracts

All HTTP objects use Pydantic models and generate OpenAPI documentation during
implementation. These are the proposed fields to implement, not existing types.

| Schema | Fields and constraints |
| --- | --- |
| `TriggerRequest` | Optional nonempty `prompt`, `trigger_id`, `session_id`; object `inputs` validated against preset/domain; bounded `artifact_refs`; optional `source_event_id`. Prompt or a preset default workflow is required. |
| `AdmissionResponse` | UUID `session_id`, `run_id`; `status`; domain/trigger versions; `status_url`, `events_url`. |
| `SessionCreate` | Optional enabled trigger/domain reference and permitted model selection. Scope is derived from caller grants, not arbitrary request identity. |
| `SessionView` | Session id/version, fixed domain/model refs, active run, public conversation/summary refs, pending request ids. |
| `RunView` | Run/session ids, status/version, trigger/domain refs, public result or partial result, usage, committed record/work/artifact refs, pending requests, cancellation intent, typed failure/limitations. |
| `ArtifactView` | Opaque id, hash, bounded media/size metadata, provenance summary, authorized retrieval URL. |
| `ResponseRequest` | Kind `clarification` or `steering`; request id and expected version for clarification; bounded answer/message. Steering references expected run version and cannot overwrite a pending approval. |
| `ApprovalDecision` | `decision` (`approve`/`reject`), expected request version and operation hash, optional reason. Principal and authority come from authentication. |
| `CancellationView` | Run id, cancellation request id/status, current run status; safe-stop semantics. |
| `RecordView` | Incident/defect id, current version/status, scope, typed findings/evidence/linked records, work refs, audit pagination links. |
| `WorkView`, `WorkClaim`, `WorkUpdate` | Versioned fields owned by [coding-handoff](SPEC-coding-handoff.md); no independent conflicting HTTP business model. |
| `Page[T]` | Bounded `items`, optional opaque `next_cursor`; cursor bound to resource scope/filter/order. |
| `ErrorResponse` | `error` object: stable `code`, human `message`, sanitized `details`, and `request_id`. |

Reject unrecognized security/permission fields instead of silently accepting a
client claim of authority. Validate third-party callback fields as untrusted data.

## Routes

| Method/path | Input → output | Semantics |
| --- | --- | --- |
| `POST /v1/triggers` | `TriggerRequest → AdmissionResponse` | Primary prompt wake-up endpoint; `202` after durable admission, session created when omitted. |
| `POST /v1/sessions` | `SessionCreate → SessionView` | Optional explicit session setup; `201`. |
| `GET /v1/sessions/{session_id}` | id → `SessionView` | Authorized bounded session view; `200`. |
| `POST /v1/sessions/{session_id}/runs` | Trigger fields without conflicting session id → `AdmissionResponse` | Same trigger admission path; `202`. |
| `POST /v1/sessions/{session_id}/artifacts` | Bounded multipart file/metadata → `ArtifactView` | Optional supplementary evidence; `201`. |
| `GET /v1/sessions/{session_id}/artifacts/{artifact_id}` | ids → artifact bytes/metadata | Authorized bounded retrieval; `200`; never accept a server path. |
| `GET /v1/runs/{run_id}` | id → `RunView` | Current durable snapshot; `200`. |
| `GET /v1/runs/{run_id}/events` | id, cursor or `Last-Event-ID` → SSE | Ordered public event stream; `200`; `410` for expired replay cursor before stream starts. |
| `POST /v1/runs/{run_id}/responses` | `ResponseRequest → RunView` | Persist input/resume intent; `202`. Acknowledgement does not mean execution completed. |
| `POST /v1/runs/{run_id}/approvals/{approval_id}/decisions` | `ApprovalDecision → RunView` | Specific authorized decision; `202`. |
| `POST /v1/runs/{run_id}/cancellation` | Empty body → `CancellationView` | Persist cancellation intent; `202`; repeat returns existing intent. |
| `GET /v1/incidents`, `GET /v1/defects` | Scoped filters/cursor → `Page[RecordView]` | Deterministic queries; no model call; `200`. |
| `GET /v1/incidents/{incident_id}`, `GET /v1/defects/{defect_id}` | id → `RecordView` | Current record and linked detail references; `200`. |
| `GET /v1/coding-work` | Scoped status/target filters/cursor → `Page[WorkView]` | Pull eligible work/status; `200`; listing is not claiming. |
| `GET /v1/coding-work/{work_id}` | id → `WorkView` | Current version/evidence context; `200`. |
| `POST /v1/coding-work/{work_id}/claims` | `execution_id`, expected version → `WorkClaim` | Atomic reservation; `201`; same intent replay returns existing claim; competitors receive `409`. |
| `POST /v1/coding-work/{work_id}/updates` | `WorkUpdate → WorkView` | Idempotently append progress/results for reconciliation; `202`. |

Claims/idempotency are authenticated per caller. Creation/response/decision/update
routes require `Idempotency-Key`; cancellation has intrinsic stable identity.
Reusing a key with different payload returns `409`. Retried asynchronous
admissions return the same run with `202` even if processing has advanced; current
state is available from the status resource. Other exact retries replay the
original operation result. Claim replay cannot leak credentials to another caller.

Example primary request, with illustrative configured ids:

```json
{
  "prompt": "Investigate the recent failures for the target agent",
  "trigger_id": "log-investigation",
  "inputs": {
    "target_id": "support-agent",
    "environment": "staging"
  }
}
```

Configured defaults or clarification supply any missing source/time scope. No
file upload or client-side log collection is implied by this request.

## Event, error, and access behavior

- SSE fields: `id` is the persisted per-run sequence; `event` is a versioned public
  kind; `data` contains run id, schema version, timestamp, and sanitized payload.
  Heartbeats need not persist. Delivery can repeat events on reconnect; clients
  deduplicate sequence ids. Closing the stream does not cancel a run.
- Persist public events and pending requests before exposing them. Polling the
  run resource is sufficient for full interaction if streaming is unavailable.
- Use `401` for missing/invalid authentication, `403` for denied actions,
  non-enumerating `404` for unavailable scoped resources, `409` for stale state,
  `413` for oversize payloads, `422` for invalid typed input, and `503` for
  unavailable required infrastructure. Error envelopes are consistent, including
  framework-generated validation errors. Do not leak exception traces/secrets.
- Establish a trusted principal and resource grants through an injected verified
  authentication dependency; the identity provider remains configuration.
  Protect reads, downloads, decisions, callbacks, and streams as well as writes.
- Clients cannot configure MCP destinations, SQL, script paths, arbitrary model
  providers, or coding destinations. Request budgets only narrow server limits.
- Bound body/upload sizes and list/stream resource usage. Files use generated
  paths on a shared managed artifact volume. Access to one incident does not
  grant unrestricted access to every raw source artifact.

## Testing and success criteria

FastAPI contract tests validate every request/response shape and error envelope.
Prompt-only HTTP acceptance uses a stub model/source and real admission to prove
`202 → autonomous collection → findings/incident/work`. Cover auth isolation,
retry conflicts, upload restrictions, concurrent turns, approval versions,
disconnect/replay, cancellation, and worker/API restarts. Coding pull/claim/update
contract tests share fixtures with push delivery and the record module.

Generate and validate OpenAPI during implementation; no endpoint is considered
complete with untyped ad hoc JSON. No API request holds a model/tool execution
open or depends on FastAPI BackgroundTasks for durability.

Sources: [FastAPI request files](https://fastapi.tiangolo.com/tutorial/request-files/),
[lifespan](https://fastapi.tiangolo.com/advanced/events/),
[background tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/).

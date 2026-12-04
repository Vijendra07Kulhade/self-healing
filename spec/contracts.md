# Shared contracts — V1

Status: proposed for review, 2026-12-03. This document defines the shared shapes
used by the [module specifications](README.md); it introduces no new module.
Each contract's implementation and validation belong to its provider module.

## Common field rules

Resource identifiers are UUID strings. External/configuration identifiers are
bounded strings in their documented namespace, not necessarily UUIDs. Timestamps
are timezone-aware UTC values serialized as RFC 3339 strings. Record versions
are positive integers. Contract/rule versions are explicit immutable strings.
Arrays and text fields have configurable server-side maximum lengths.

Missing optional fields are omitted; explicit null is allowed only where the
contract declares an unknown/not-applicable value. Examples are illustrative,
not production identifiers, configured metric formulas, or integration credentials.

## Trigger envelope and admission

Owned by [trigger-ingress](SPEC-trigger-ingress.md), projected by
[http-api](SPEC-http-api.md).

| Field | Type/default | Meaning |
| --- | --- | --- |
| `prompt` | Optional nonempty string | User objective; may be supplied by the selected preset. |
| `trigger_id` | Optional configured string | Enabled preset; otherwise resolve the caller's configured default. |
| `session_id` | Optional UUID | Existing conversation; omit to create a session atomically with admission. |
| `inputs` | Object, default `{}` | Preset/domain schema; not arbitrary tool or connection configuration. |
| `artifact_refs` | UUID array, default `[]` | Supplementary evidence only; never required for autonomous collection. |
| `source_event_id` | Optional namespaced string | Stable producer-event identity for repeated event delivery. |

Producer/principal identity and the HTTP idempotency key are trusted request
context, not fields the agent may invent. Prompt-only requests work when a default
domain is configured; missing task scope can become a clarification after admission.

The admission response contains `session_id`, `run_id`, `status`, resolved
`domain_id`, `domain_version`, `trigger_id`, `trigger_version`, `status_url`, and
`events_url`. Its status is `queued` for a new run. An exact HTTP retry replays
the original acknowledgement and identifiers; clients fetch current run status.

## Evidence reference

Owned by [capability-execution](SPEC-capability-execution.md). Findings reference
evidence ids rather than copying unrestricted source bodies into each response.

| Field | Type | Meaning |
| --- | --- | --- |
| `evidence_id`, `artifact_id` | UUID | Logical observation and stored bytes reference. Multiple observations may share bytes. |
| `source_id`, `source_schema_version` | String | Configured origin and parser/result contract. |
| `source_namespace` | String | Configured namespace for occurrence/evaluation identity. |
| `source_record_id` | String or null | Stable record identity from a validated adapter; null disables automatic occurrence matching. |
| `target_id` | String | Target agent/service identity resolved within authorized scope. |
| `event_time` | UTC timestamp or null | Source occurrence time; null means explicitly unavailable. |
| `retrieved_at` | UTC timestamp | Collection time, not an automatic occurrence timestamp. |
| `content_hash` | String | Algorithm-prefixed byte digest; not an occurrence deduplication key by itself. |
| `locator` | Typed object | Bounded line range, structured event locator, or curated row/evaluation reference. |
| `collection` | Typed object | Query/template id/version, sanitized parameters, window/cohort, snapshot/job reference where available, and completeness. |

If no supported source-record identity exists, evidence can still support
analysis, but automatic occurrence matching is unavailable until an identity
contract is configured. Do not synthesize one from the retrieval timestamp.

## Domain findings

Owned by [log-analysis](SPEC-log-analysis.md) and
[customer-quality](SPEC-customer-quality.md), respectively.

`DiagnosticFinding` requires `finding_id`, `schema_version`, `target_id`,
`symptom`, `diagnostic_status`, `evidence_refs`, and ordered `hypotheses`.
Each hypothesis has `rank`, `summary`, accepted `labels`, supporting evidence,
contradicting evidence, and optional next checks. References must resolve to
authorized collected evidence. Rank is ordinal, not a calibrated probability.

`diagnostic_status` is `hypothesis`, `confirmed`, or `insufficient_evidence`.
Only an explicit configured evidence rule may confirm a cause. Labels are drawn
from the ten categories in [log-analysis](SPEC-log-analysis.md). Empty hypotheses
and labels are valid for insufficient evidence. Observed error severity and
business impact are separate from cause and diagnostic certainty.

`QualityObservation` requires `finding_id`, `schema_version`, `target_id`,
target version, metric id/version, cohort/window, evidence refs, and sample/coverage
details. It contains a measured value and unit only when the metric contract
supports a valid calculation. Baseline/comparison includes its own provenance
and compatibility result; unavailable values have an explicit reason.

Quality candidates identify a failure pattern, proposed desired outcome, evidence,
and any supported causal finding. A low score alone does not establish a model
defect. Unsupported comparison or missing sample requirements cannot produce a
claim of improvement.

## Run outcome and pending user input

Owned by [agent-runtime](SPEC-agent-runtime.md); persistence and pending request
identity belong to [session-state](SPEC-session-state.md).

`RunOutcome` contains `schema_version`, `run_id`, `session_id`, `domain_id`,
`domain_version`, `status`, `summary`, typed `domain_result`, `evidence_refs`,
`record_refs`, `work_refs`, `committed_effects`, `usage`, `limitations`, and
`outstanding_questions`. Empty arrays are valid. `domain_result` may be absent
when execution fails before producing a validated domain result.

Run terminal states are `completed`, `failed`, `cancelled`, and
`budget_exhausted`. A completed investigation may truthfully conclude insufficient
evidence; that is not automatically execution failure. Failed/cancelled runs can
retain committed database effects and partial results. Callback success does not
modify the originating run's terminal status.

A pending request has `request_id`, `run_id`, `kind`, `version`, bounded public
question/operation summary, expected response schema, creation/expiry timestamps,
and status. An approval additionally binds the exact operation hash and affected
record versions. Rejecting it records a denial; it does not authorize a modified
operation. A changed operation requires a new request.

## Coding work and callbacks

Owned by [incident-records](SPEC-incident-records.md) and exposed through the
external adapter in [coding-handoff](SPEC-coding-handoff.md).

`CodingWork` contains `contract_version`, `work_id`, `intent_id`, `intent_revision`,
work version/status, canonical subject reference/version, linked incident/defect
references, target reference, originating run/trigger references, desired outcome,
blocking reasons, and authorized retrieval/claim/update URLs. Private credentials
and unrestricted raw logs are excluded. Push notification is a bounded projection
of this same object; pull retrieves its current state.

Claim requests require `execution_id` and `expected_version`; the claim response
contains `claim_id`, a private claim credential, work version, and authorized work
context. The credential is bound to the authenticated external caller and is not
logged or sent to the diagnostic LLM. Both push and pull must claim before coding.

Updates require contract version, stable `external_event_id`, external execution
id, claim identity/credential, expected work version, and proposed work status.
Optional summaries and result references remain bounded/validated. Recording a
result never implies applying code here or approving incident resolution.

## Review items

The detailed lifecycle gates, provider/connector versions, retention durations,
metric definitions, authentication integration, and external coding-harness
interoperability remain the explicit review/configuration inputs in the module
specifications. This contract does not silently settle those values.

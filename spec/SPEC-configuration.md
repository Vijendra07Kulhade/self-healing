# Spec: configuration — V1

Status: proposed. Module id: `configuration`. Depends on: none.
Inherits [shared conventions and verification](README.md).

## Objective

Resolve one validated, immutable settings snapshot for API and worker startup.
Do not discover credentials, tools, or source destinations from model output.

## Interface and configuration model

`load_settings(config_path, environment) -> SettingsSnapshot` performs local
validation without invoking models, MCP servers, BigQuery, or the coding harness.
Return all actionable validation errors together, with no secret values.

| Setting group | Required contract |
| --- | --- |
| Runtime | Model/provider reference, maximum run and child budgets, worker concurrency, lease/heartbeat intervals. |
| Storage | PostgreSQL connection secret reference, checkpoint schema, artifact root and size limits. |
| Access | Trusted authentication strategy, principal-to-scope mapping, server tool grants, approval roles. |
| Sources | Stable source ids, domain, connector/tool references, allowed scope and input schema, query templates where applicable. |
| Triggers | Stable id/version, domain/version, optional default prompt, typed inputs/defaults, source grants, limits. |
| Skills and commands | Administrator-owned directories/packages and allowlisted named workflows; explicit duplicate-name precedence or rejection. |
| Quality | Metric/version, curated query/version, target mapping, cohort, baseline, direction and readiness policy. |
| Handoff | Enabled push/pull modes, configured destination/auth reference, target mapping, contract version, timeouts and retry limits. |
| Retention | Replay/idempotency, source-event, progress-event, artifact and audit retention; pending/active work exemptions. |

Defaults apply in this order: server defaults, enabled trigger defaults, explicitly
permitted request overrides. The last two may narrow server grants and budgets,
never widen them. Session model/domain choices are fixed after creation.

Persist a secret-free settings/trigger/domain version reference with each run.
Resolved source/query versions are immutable for a run; rotated credentials may
be resolved at execution. Missing credentials on resume cause an explicit source
or authentication failure, not fallback to another account.

## Invariants and failure behavior

- Reject unknown domain/tool/source references, duplicate ids, invalid budget
  bounds, unsafe path configuration, and enabled integrations with incomplete
  contracts. Validate that heartbeat is shorter than lease duration.
- A disabled optional integration does not prevent the service starting. A
  selected trigger referencing that integration cannot be advertised as ready.
- Missing identity verification configuration prevents serving protected routes.
  Do not introduce an implicit anonymous mode.
- Secrets are resolved via deployment-provided environment references; snapshots,
  error messages, checkpoints, and examples contain names, not values.
- Configuration loading is read-only. It cannot install packages or start shell
  commands found in arbitrary request data.

## Testing and success criteria

Fixtures cover valid prompt/log/quality presets, missing references, overrides
that widen grants, invalid retention windows, duplicate ids, missing optional
integrations, and secret redaction. `load_settings` makes zero network calls.
API and worker reading the same version resolve the same effective settings.

## Open integration values

Concrete provider, source names, metric definitions, identity integration, and
retention durations remain deployment inputs listed in the [index](README.md).

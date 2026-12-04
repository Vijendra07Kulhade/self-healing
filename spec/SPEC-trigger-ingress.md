# Spec: trigger-ingress — V1

Status: proposed. Module id: `trigger-ingress`. Depends on: `configuration`,
`agent-runtime`, `session-state`. Inherits [shared conventions](README.md).

## Objective and interface

Normalize prompts and preset inputs into one durable execution request before
the agent loop starts. No external evidence retrieval or LLM call during admission.

`submit(envelope, principal, retry_identity) -> AdmissionResult` accepts:

| Field | Contract |
| --- | --- |
| `prompt` | Optional nonempty user text; required unless a selected trigger supplies a default prompt/workflow. |
| `trigger_id` | Optional enabled preset id; otherwise use the configured default for this principal/scope. |
| `session_id` | Optional existing session; otherwise atomically create one. |
| `inputs` | Domain/preset-validated target, environment, source/query reference, time/cohort scope, and permitted overrides. |
| `artifact_refs` | Optional supplementary evidence; caller must have access. No upload prerequisite. |
| `source_event_id` | Optional producer event identity; producer comes from trusted caller context. |

Result: `session_id`, `run_id`, resolved domain/trigger versions, admission status,
and resource URLs. Retried intent returns the original identifiers.

## Resolution and validation

1. Authenticate/authorize through supplied trusted context; resolve allowed preset
   and domain registration. Requests do not name arbitrary code modules.
2. Apply defaults and narrow granted tools/scope/budgets; validate syntactic input
   types. Missing essential investigation context may remain a runtime question.
3. If an existing session is supplied, retain its domain/model and access scope;
   reject incompatible trigger/domain/model changes with `VERSION_CONFLICT`.
4. Reject a known disabled integration or missing mandatory source configuration
   before creating a run. Missing task-specific service/time information can
   admit a run that asks for clarification.
5. Call `session-state.admit` once with the resolved secret-free snapshot, retry
   identity, and source-event identity. Return only after durable commit.

Source-event semantic hash covers producer, preset/version, resolved prompt or
command, effective task inputs, and source event id, excluding transient HTTP
headers or incidental caller retries.
If the same source event arrives with different task semantics, reject it rather
than silently reuse a run. Different HTTP keys for the same source event still
return the same run. A new intentional investigation with no repeated source
event may reuse previously analyzed evidence.

## Error and ordering contract

Malformed/unknown inputs yield validation errors. Unauthorized references yield
access failures; conflicting identities/session state yield conflicts. Do not
silently switch to another source or domain. Follow-up session run requests and
the primary trigger endpoint call the same admission interface. Commands resolve
to configured workflow names, not shell text.

## Testing and success criteria

A prompt-only fixture admits with defaults and no evidence artifact. Preset log
and quality inputs resolve their registered domains. Concurrent repeat source
events produce one session/run; payload conflicts are rejected. Model/MCP/source
clients are never invoked during admission. Scope widening and existing-session
domain changes are rejected; missing investigatory context reaches clarification.

## Deferred

Built-in cron scheduling, arbitrary webhook payload inference, and dedicated
event-bus consumers; external producers may call the same normalized interface.

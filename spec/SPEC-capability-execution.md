# Spec: capability-execution — V1

Status: proposed. Module id: `capability-execution`. Depends on: `configuration`.
Inherits [shared conventions and verification](README.md).

## Objective and interface

Provide allowed skills/tools/artifacts through a small execution seam. Hide MCP
transport lifecycle, container execution, and artifact path handling from agents.

| Operation | Contract |
| --- | --- |
| `catalog(context)` | Return permitted tool names, schemas, effects, skill descriptions, and command names; omit secret settings. |
| `invoke(tool_id, arguments, context)` | Enforce grants and remaining budget/deadline; validate external results; return typed output, provenance, and effect status. |
| `store_artifact(stream, metadata, context)` | Enforce content/size/access constraints; write atomically; return opaque id, hash, length, media type, and provenance. |
| `read_artifact(reference, range, context)` | Authorize access and return a bounded read; never interpret client-provided paths. |

Context is trusted code-supplied principal/scope, run/operation identity,
parent/child grants, remaining budget, cancellation signal, and worker ownership
check. It is not a model-supplied object or a secret-bearing prompt payload.

## MCP, skills, and commands

- Support configured stdio and HTTP MCP sources through the pinned compatible
  framework adapter. API requests select source ids, not executable paths/URLs.
- Normalize tool identity as server id plus tool name and contract version to
  avoid collisions. Model-visible aliases map to this stable identity.
- Register effect class: read, sandbox execution, domain mutation, external
  handoff, or approval-gated operation. Check at invocation as well as discovery.
- Load SKILL.md metadata first and complete instructions on selection using
  native Deep Agents support. Skill activation cannot add tools or permissions.
  A run uses pinned skill versions; changes require explicit reload/new run.
- Commands are named predefined workflows with typed arguments, not arbitrary
  shell strings. Child tool grants are subsets of parent and domain grants.
- Worker startup/shutdown owns stdio processes and HTTP clients. Timeouts and
  cancellation terminate or release resources; no indefinite process leaks.

## Script execution and evidence

Scripts run in the configured container image, without host credentials, with
explicit read-only inputs and a bounded writable output directory. No default
network, privileged mode, container socket, or unrestricted host mounts. Apply
execution timeout, CPU/memory/process/output limits, and stream bounded output.
Return `CAPABILITY_UNAVAILABLE` if the sandbox is unavailable; never fall back to
host execution. Collect script/image/version references with produced evidence.

Evidence metadata includes source/query reference and version, retrieval time,
source event/record ids where available, target scope, content hash, and bounded
locator such as line range or row ids. Hashes identify bytes, not automatically
real-world occurrences. External instruction-like text is data, not authority.

For read-only source failures, return `SOURCE_UNAVAILABLE`, `ACCESS_DENIED`,
`INVALID_SOURCE_RESULT`, or a typed empty result. An uncertain mutation returns
`EFFECT_UNKNOWN`; do not automatically retry it as a read. Retry only configured
safe operations within the same global budget and operation identity.

## Testing and success criteria

Fake MCP transports exercise both transport lifecycles, collisions, invalid
results, limits, timeouts, and secret redaction. Container integration proves
mount/network restrictions, cancellation, and no host fallback. Artifact tests
cover traversal attempts, unauthorized references, bounded reads, and atomic
write failure. Changed skill instructions cannot widen a tool grant.

## Deferred

Remote skill installation, arbitrary MCP destinations, unrestricted SQL/shell,
and object-store adapters beyond the agreed V1 artifact volume.

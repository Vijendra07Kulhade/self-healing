# Spec: agent-runtime — V1

Status: proposed. Module id: `agent-runtime`. Depends on: `configuration`,
`capability-execution`, `session-state`. Inherits [shared conventions](README.md).

## Objective and domain interface

Run the native Deep Agents model/tool loop with application policy, durable
identity, and typed domain results. Do not write a competing orchestration loop.

`DomainDefinition` is a versioned, runtime-owned registration contract:

| Field | Meaning |
| --- | --- |
| `id`, `version` | Stable domain identity persisted with each run. |
| `input_schema`, `result_schema` | Validated trigger inputs and final/partial outputs. |
| `instructions`, `skills` | Parent instructions and explicitly selected versioned skill directories. |
| `tools` | Narrow bindings with stable ids, input/output schemas, effect classes, and grants. |
| `subagents` | Named definitions with instructions, skills, tool subset, result schema, and child budget ceiling. |
| `commands` | Allowlisted predefined workflows with typed arguments. |
| `readiness` | Required sources/configuration and a precise unavailable reason. |

Definitions are supplied by application composition; runtime imports neither
domain implementation. Domain code registers logic, never starts agent workers.

`execute(claimed_run, definition, dependencies) -> RunOutcome` constructs or
resumes the graph, emits public events, handles safe interruptions, and commits
the run projection through `session-state`.
The [shared contracts](contracts.md) define `RunOutcome`, evidence references,
domain finding fields, and pending-request projections.

## Execution contract

1. Revalidate claim, scope, model/domain versions, and domain readiness.
2. Restore checkpoints and any accepted user response; reconcile incomplete
   pending effects and projection gaps before executing another mutation.
3. Enable native planning and permitted skill/tool selection. For missing
   essential context, ask a typed clarification; do not guess environment ids.
4. Gather evidence, inspect results, revise the plan, and delegate as needed.
5. Validate domain findings before exposing record tools to those findings.
6. Return final/partial output with evidence references, committed effects,
   unresolved questions, limits, and record/work ids.

The initial prompt can start investigation without an upload. A source failure
may prompt collection from another authorized source; it cannot widen scope.

## Delegation, approval, and stopping

- Parent uses the session's configured provider/model; children use the same
  choice in V1. Specialist definitions are explicit. Child agents cannot delegate.
- Children receive selected evidence and relevant conversation summaries, not
  the entire raw history or credentials. Results are typed and schema-validated.
- Every call/retry/delegation reserves from the shared persisted ledger. Child
  ceilings may narrow the total. Tool deadlines fit the remaining active budget.
- Domain tools perform their own authorization/approval checks. A parent or child
  may propose an operation, but only a trusted principal's specific decision
  supplies a consumable authorization. Free-form assent is not sufficient.
- On missing input/approval, persist an interrupt and stop consuming execution
  resources. On cancellation, stop at the next safe point and retain effects.
- On exhausted budget, persist `budget_exhausted` with partial findings and
  outstanding work. On invalid model output, allow only bounded repair attempts;
  report failure/partial results when validation cannot succeed.
- A lost worker lease prevents new actions. A coding handoff is durable work for
  an external application, not a child awaiting an unlimited model call.

Public events include plan summaries, source collection outcomes, tool status,
findings, pending requests, record/work references, and final outcome. Exclude
private reasoning, credentials, and unrestricted log bodies.

## Testing and success criteria

Scripted model fixtures prove selection, collection, plan revision, clarification,
typed delegation, approval refusal, budget exhaustion, invalid-result handling,
and restart on the same thread. Acceptance runs demonstrate both domains without
source/provider-specific branches in runtime. Framework compatibility tests pin
planning, tools, subagents, interrupt/resume, and fenced checkpoint integration.

Sources: [Deep Agents customization](https://docs.langchain.com/oss/python/deepagents/customization),
[LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts).

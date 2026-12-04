# Spec: session-state — V1

Status: proposed. Module id: `session-state`. Depends on: `configuration`.
Inherits [shared conventions and verification](README.md).

## Objective and interface

Keep conversation continuity, durable admission, checkpoints, user requests,
events, and worker ownership behind one persistence interface.

| Operation | Contract |
| --- | --- |
| `admit(request, principal, retry_identity)` | Atomically create/reuse session and run, claim HTTP/source-event identities, and enforce one active run per session. |
| `claim_next(worker_id)` | Claim queued/recoverable work and return an expiring lease with an increasing fencing generation. |
| `heartbeat(lease)` | Extend only the current live lease; expired/stale generations cannot renew themselves. |
| `record_event(lease, event)` | Append an ordered, sanitized event exactly once per producer event identity. |
| `pause(lease, pending_request)` | Persist the pending request and waiting state correlated to the framework interrupt/checkpoint. |
| `respond(request_id, answer, expected_version, principal, retry_identity)` | Persist one valid response or approval decision and make eligible waiting work resumable. |
| `request_cancellation(run_id, principal)` | Persist cancellation intent; repeat requests return the same intent. |
| `finish(lease, outcome)` | Atomically commit the terminal run status/result and final event. |
| `guard_transaction(connection, context)` | Lock and verify current ownership and, when applicable, consume an operation-specific approval in a caller-supplied transaction. |

These are application operations, not a replacement graph execution engine.
Reads provide scoped session/run views and cursor-based event pages.

## PostgreSQL ownership and constraints

Application schema `execution`; framework checkpoints use a separate configured
schema owned by the framework's PostgreSQL checkpointer adapter.

| Table | Essential fields and invariants |
| --- | --- |
| `sessions` | id, scope, owner, domain/version, model reference, thread id, version; unique framework thread id. |
| `runs` | id, session FK, resolved trigger/settings versions, sanitized inputs, status, version, lease owner/generation/expiry, cancellation intent, usage, result reference; partial unique session id over all nonterminal statuses. |
| `requests` | id, run FK, clarification/approval kind, exact payload/hash, expected record versions, status, decision principal, version, expiry; consumed only once. |
| `events` | run FK, monotonic sequence, producer event id, public payload; unique `(run_id, sequence)` and `(run_id, producer_event_id)`. |
| `admissions` | caller/operation/retry key, canonical payload hash, response resource reference, expiry; unique scoped key. |
| `source_events` | producer, trigger id, source event id, semantic input hash, admitted run; unique producer/trigger/event identity. |
| `usage_reservations` | run, stable call id, kind, amount, settled status; unique call id within run. |

Persist only authorized artifact references here; artifact bytes belong to
`capability-execution`. Migrations never assume ownership of framework tables.

## Run states and recovery

`queued → running → completed | failed | budget_exhausted | cancelled`.
`running → waiting_for_input | waiting_for_approval`; an accepted response makes
the same run `queued` with a durable resume intent. Running recovery retains the
same run id and increments fencing generation. Waiting runs hold the session's
active slot but not a live worker lease. Waiting cancellation terminates the run
and invalidates unconsumed requests; running cancellation stops at a safe point.

Claim using a short PostgreSQL transaction and row locking; no model call occurs
under its locks. Store resume intent before dispatch and reconcile graph state
before resuming. If the process crashes between interrupt/checkpoint and status
update, recovery identifies the pending interrupt and repairs its application
projection rather than starting a new conversation. Unknown checkpoint versions
fail explicitly instead of resetting memory.

Fence checkpoint writes as well as event/status writes: a stale worker must not
advance the framework thread. A lease-aware checkpointer adapter coordinates its
short writes through the same ownership guard. Before each new tool call,
revalidate ownership; for domain mutations call the transactional guard. A
previously started external call cannot be recalled by fencing, so unknown effects
must be reconciled. Never advertise exactly-once remote/model execution.

The guard operates through the session module's interface on the same PostgreSQL
transaction as a domain write; it locks ownership and any approval before the
mutation commits. Other modules do not issue direct SQL against execution tables.
Framework checkpoints remain separate transactions. Stable operation ids make
replay safe across that separation.

## Time, budgets, and retention

Persist used/reserved model calls, tool calls, delegation count, and active
execution duration. Reserve before dispatch, settle once, and retain conservative
usage on unknown outcomes. Waiting for a user consumes no active duration;
an optional configured absolute run expiry still bounds abandoned sessions.
All children charge the same run ledger. New turns receive a new run budget.

Retain pending approvals, active runs, and unresolved effects regardless of normal
event expiry. Configure retry/event retention explicitly; expired SSE cursors
return a typed expiry result and direct clients to the current run snapshot.
Idempotency retention must cover the advertised retry horizon; requests beyond
that horizon have no replay guarantee. Cleanup cannot delete domain audit history.

## Testing and success criteria

Real PostgreSQL tests race admissions, workers, replies, cancellation, and lease
expiry. Verify one active run, one accepted response, fencing of stale domain and
checkpoint writes, monotonic event replay, and no reset of budgets on resume.
Crash fixtures cover checkpoint/interrupt projection gaps and completed tool
effects before the next checkpoint. No user input is lost after a successful
response acknowledgement.

Sources: [PostgreSQL locking](https://www.postgresql.org/docs/current/explicit-locking.html),
[LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts).

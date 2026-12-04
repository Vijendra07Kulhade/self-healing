# Spec: coding-handoff — V1

Status: proposed. Module id: `coding-handoff`. Depends on: `configuration`,
`incident-records`. Inherits [shared conventions](README.md).

## Objective and interface

Hand committed actionable work to a separate coding harness through push or
pull using one stable contract. Keep delivery mechanics separate from record
decisions, external coding execution, and incident lifecycle.

| Operation | Contract |
| --- | --- |
| `deliver_due(destination, limit)` | Lease committed pending outbox entries, send bounded notifications, and record acknowledgement/retry state. |
| `list_work(filter, cursor, principal)` | Return authorized coding-work views using record queries. |
| `claim(work_id, expected_version, execution_id, principal, retry_identity)` | Use the record module's atomic claim operation; do not perform read-then-start. |
| `report(update, principal, retry_identity)` | Validate the external contract and identity, then persist/reconcile through record operations. |

## Versioned external contract

Notification version `1` contains `contract_version`, `work_id`, `intent_id`,
`intent_revision`, work/subject versions, incident/defect references, target agent
reference, originating run/trigger references, scoped desired outcome, and
configured retrieval/claim/callback URLs. Detailed evidence is retrieved through
authorized record/artifact endpoints. No credentials or unrestricted raw logs.

Claim request: `execution_id` and `expected_version`; caller identity comes from
service authentication. Response supplies claim id/token, work version, and
current evidence/context. Retries of the same intent return that same claim;
another execution receives a conflict. Tokens are not logged or placed in model
context and are bound to caller/work/execution.

Update request: `contract_version`, `external_event_id`, `execution_id`, claim
credential, `expected_version`, `status`, optional bounded summary, and authorized
patch/PR/test/evaluation references. Same event/body replays the persisted result;
same event with a different body fails. Validate transitions and evidence URLs
against configured policies before storing/exposing them.

## Delivery and failure semantics

- Incident creation, work intent, and outbox insertion commit atomically in
  `incident-records`. This adapter only sends after commit.
- Push destination is configured by administrators. Send stable work/revision
  identity as the external idempotency key. Use authenticated bounded requests;
  never let the model select a destination.
- HTTP acknowledgement means receipt only. Both push receivers and pull workers
  must claim the same work item before beginning coding. If the receiver cannot
  implement claims/idempotency, surface incompatibility and use the supported
  mode; do not promise duplicate protection it does not provide.
- At-least-once delivery: retry safe transport failures and configured transient
  responses with capped backoff/jitter, attempt count, and total delivery age.
  Permanent rejection exhausts delivery and requires operator attention; the
  incident and work remain persisted. Duplicate notifications must be harmless.
- On lost acknowledgement, query/reconcile where the external contract supports
  it or retry the same notification identity. Never create a second work item.
- Distinguish delivery lease expiry from coding claim ownership. Reclaiming a
  transport lease can resend notification; elapsed time alone cannot steal a
  coding claim whose external outcome is unknown.
- On callback, retain external execution/result evidence. Only the authenticated
  claim holder can advance active work. A stale version, out-of-order transition,
  or mismatched scope fails without changing incident status.
- Success can initiate a separately authorized/triggered verification run; it
  never resolves/merges records, deploys code, or asserts quality improvement.

## Testing and success criteria

A stub harness supports push/pull simultaneously. Race claims and assert one
coding execution identity. Crash after record commit, notification receipt, and
callback commit; retries preserve work ids and results. Test mismatched payloads,
stale versions, invalid tokens, permanent rejection, exhausted retry, blocked
readiness, and unknown execution outcomes. No test sends real coding work unless
explicitly enabled as a live integration.

## Open external agreement

Actual destination, authentication, acknowledgement schema, receiver claim
support, external reconciliation lookup, and accepted evidence-reference hosts
must be agreed with the coding harness. The proposed contract is not a claim
that the external implementation already supports it.

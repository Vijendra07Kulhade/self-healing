# Spec: incident-records — V1

Status: proposed. Module id: `incident-records`. Depends on: `configuration`.
Inherits [shared conventions and verification](README.md).

## Objective and interface

Own deterministic incident/defect decisions and committed work records. The
incident-manager sub-agent requests operations; it cannot replace these rules
with its own matching or lifecycle decisions.

| Operation | Contract |
| --- | --- |
| `register_occurrence(input, context)` | Deduplicate evidence identity; select/create an incident episode under the signature lock; attach findings/evidence and audit; create/reuse coding work under policy. |
| `upsert_defect(input, context)` | Create or version-update a supported defect; exact supplied identity/retry matches are idempotent. No semantic LLM-only merging. |
| `update_record(change, context)` | Validate expected version and scope; attach evidence, revise classification, or perform an allowed lifecycle/link/merge operation. |
| `request_coding_work(subject, intent, context)` | Create/reuse one intent/revision and outbox entry; block rather than guess missing actionable context. |
| `claim_work(work_id, execution_id, version, context)` | Atomically reserve eligible work for one authenticated external execution. |
| `apply_work_update(update, context)` | Append one external event and valid work transition; no automatic incident resolution. |
| `lease_delivery`, `complete_delivery`, `retry_delivery` | Bounded outbox operations for the delivery adapter; stale claims cannot acknowledge newer attempts. |
| `query(filter, cursor, context)` | Scoped, bounded record/work views including evidence and current versions. |

Mutation context includes trusted actor/scope, stable operation id and payload
hash, expected versions, and a transactional authority guard. The application
supplies it; it is never accepted as arbitrary model/tool arguments. For agent
writes, the injected session guard verifies worker ownership and consumes any
specific approval in the same transaction. External callbacks use authenticated
work claims instead. This module imports neither runtime nor session storage.

## PostgreSQL schema

Application-owned schema `incident`; all ids are UUIDs unless otherwise noted.
JSON stores versioned typed payloads, not substitutes for identity constraints.

| Table | Essential fields and constraints |
| --- | --- |
| `signatures` | scope, domain, target/environment/service identity, rule/version, digest, canonical signature; unique full identity. Preserve canonical data to detect hash/canonicalization conflicts. |
| `incidents` | signature FK, scope, status, episode number, event-time interval, first/last seen, severity, version; unique `(signature_id, episode)` and partial unique signature over `open`/`investigating`. |
| `defects` | scope, target, title, supported cause, status, version; identity explicit, not a unique title string. |
| `incident_defects` | incident FK, defect FK, evidence/link rationale; unique pair and same-scope enforcement. |
| `occurrences` | incident FK, evidence identity/source namespace, observed timestamp, ingestion timestamp, locator, evidence reference; unique `(scope_id, source_namespace, source_event_id)`. |
| `findings` | incident FK or defect FK (exactly one), typed finding/version, labels, diagnostic status, evidence references; retain revisions and audit rather than erase old diagnoses. |
| `operations` | scope, stable operation id, input hash, committed result; unique scope/operation identity. |
| `audit_events` | actor/run/work references, operation id, before/after versions, event type, sanitized details, timestamp; append-only via application grants. |
| `coding_work` | scope, canonical subject, intent id/revision, contract/payload version, status, blocking reasons, claim owner/token/version, external execution id; unique canonical intent/revision and partial unique canonical subject over unresolved work statuses. |
| `work_subjects` | work FK, incident/defect reference; preserve aliases when a later defect unifies existing subjects. |
| `outbox` | work FK, event type/revision, delivery mode, status, attempts, next attempt, lease generation; unique work/event/revision. |
| `external_events` | harness identity, external event id, work FK, payload hash, result; unique harness/event identity. |

Foreign keys enforce record/evidence relationships. Operations validate scope
consistency within transactions. Index scope/status/time and signature lookups;
retain source-event identities for the documented evidence replay horizon.
Retention never removes identities still protecting active incidents/work.

## Transaction and deduplication algorithm

1. Enter a short transaction; check trusted authority and claim operation identity
   atomically. Same identity/body returns its committed result; different body
   returns `VERSION_CONFLICT`. An unknown outcome is queried, not blindly repeated.
2. Create/select the deterministic signature row and lock it. All episode changes,
   including resolution/reopening, acquire the same signature lock.
3. Check source-event identity before incrementing counts. The same source event
   adds no new occurrence, incident, or work, even after its original incident
   resolves. Distinct events with identical bytes remain distinct occurrences.
4. Attach a current matching occurrence to the active episode; otherwise create
   the next episode. Use source event time, not merely ingestion time, for known
   historical events. Attach unambiguously late evidence to its prior episode;
   ambiguous timing returns a review requirement and cannot fabricate recurrence.
5. Insert the occurrence/findings, valid links, necessary work/outbox records,
   audit event, and operation result. Commit all or none.

Use one ordered lock discipline: authority/approval, signatures sorted by id,
then affected records/work sorted by id. Unique constraints defend the result
even if a conflicting request used a different operation id. Retry deadlock or
serialization failures only with the same semantic identity and bounded attempts.
Never hold a transaction over an LLM, source query, or coding-harness HTTP call.

Fingerprints are deterministic domain inputs plus trusted scope, not LLM match
scores. Unknown required environment/service is missing context, not a shared
`unknown` bucket. New normalization versions do not silently match old digests;
an explicit audited crosswalk/reprocessing decision is required.

## Lifecycle and approvals

The following transition policy is a proposed detail for review. Severity,
classification, confidence, and external work status are independent dimensions.

| Record | Allowed transition | Gate |
| --- | --- | --- |
| Incident | `open → investigating` | Automatic within granted scope. |
| Incident | `open/investigating → resolved` | User approval bound to record/version and resolution evidence. |
| Incident | `resolved → closed` | Explicit approved transition. |
| Incident | `resolved/closed → open` | Explicit approved reopening, only if no conflicting active episode. A new occurrence normally creates a new episode. |
| Defect | `open → confirmed → fixed → closed` | Each transition requires explicit approval and supporting evidence in V1. |
| Defect | `confirmed/fixed/closed → open` | Explicit approved reopening with reason. |
| Either | Merge distinct records | User approval bound to all involved versions; preserve aliases, evidence, and work lineage. |

No arbitrary status assignment or skipping transitions. Creating records, attaching
evidence, revising findings, and exact fingerprint relationships are allowed
within configured grants. A proposed semantic defect link requires supporting
evidence; uncertain matches remain suggestions. Merges that would collapse two
already running coding executions require manual reconciliation, not a new job.

## Coding-work identity and readiness

An incident-manager creation operation also requests work under configured
policy. Use a linked known defect as canonical subject when appropriate;
otherwise use the incident. One unresolved work intent covers the same underlying
problem; recurrence adds references/evidence instead of another coding execution.
After terminal work, a justified new attempt is an explicit new intent revision.

Readiness requires authorized target/repository mapping, supported actionable
finding/evidence, desired outcome, and an enabled external contract. Otherwise
persist `blocked` work with typed missing-context reasons. Becoming ready creates
one notification event. Pull-only mode exposes pending work without HTTP delivery.

Work states: `blocked → pending → claimed → in_progress → succeeded | failed`.
`claimed → succeeded/failed` is allowed when the external execution reports no
intermediate event. `blocked/pending` can be cancelled by authorized workflow;
running cancellation requires reconciled external acknowledgement. Only the claim
holder can advance active work. Do not steal a claim merely because time passed.

The shared incident-manager definition lives here as runtime-neutral instructions,
tool descriptions, and result fields. It can read history, create/update permitted
records, request coding work, and propose gated actions. Composition supplies its
model and tool bindings; the definition imports no framework/runtime package.

## Testing and success criteria

Real PostgreSQL fixtures race identical ingestion, distinct identical-text events,
signature creation, resolution versus intake, reopening, work creation and
push/pull claims. Assert one valid episode/work identity, correct recurrence,
approval consumption with the mutation, rollback without partial audit/outbox,
operation replay after lost acknowledgement, stale-worker refusal, and version
conflicts. Test late events, normalization version changes, and ambiguous scope.

Schema review must verify all uniqueness and partial-index predicates against
the stated lifecycle. No fake repository can prove concurrency guarantees.

Sources: [PostgreSQL constraints](https://www.postgresql.org/docs/current/ddl-constraints.html),
[locking](https://www.postgresql.org/docs/current/explicit-locking.html).

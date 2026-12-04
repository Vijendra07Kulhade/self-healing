# Codebase design: general-purpose agent harness — V1

Status: module responsibilities and dependency map approved by the user on
2026-12-02. Detailed module specifications are proposed for separate review;
implementation is in progress. The executable slice is documented in
[README.md](../README.md); remaining V1 work is tracked in [TODO.md](../TODO.md).

## Objective and agreed context

Build a Python FastAPI HTTP service for multi-turn problem execution, using Deep
Agents and LangChain as the preferred foundation. FastAPI accepts a prompt and
optional predefined inputs to wake the agent loop. The agent collects evidence
through configured tools and skills; the caller does not need to collect or
upload logs first. Clients observe durable runs and respond to clarification and
approval requests through versioned endpoints. Use the framework's native agent loop,
skills, delegation, and checkpointing where they satisfy the requirements. The
application owns configuration, permissions, execution budgets, durable identity,
domain packages, evidence contracts, and user interaction.

Multiple trigger definitions select domain packages and supply predefined input
contracts. Initial workflows are autonomous log investigation and customer-quality
analysis using curated BigQuery data for a target agent. Findings can become
incidents or defects in PostgreSQL. Incident management includes a dedicated
sub-agent; classification and record management are distinct responsibilities.
The core runtime must not depend on a particular evidence source or domain.

This harness investigates, evaluates, and manages records. A separate coding
harness owns code changes and remediation. Once an incident or defect is created,
the incident manager requests a durable handoff. The coding harness can receive
a push notification or pull work through this service's API. Both paths share
one work identity and report progress against the same incident/defect records.

Already agreed: FastAPI API entry point; one model/provider configured per session; one level
of delegation; local stdio and remote HTTP MCP; progressively loaded SKILL.md
skills with optional scripts; explicit commands; containerized script execution;
permission enforcement; user interruption and approval; configurable execution
limits; resumable sessions; PostgreSQL domain and checkpoint storage; server-managed
artifacts referenced by hash; deterministic duplicate handling; audit history.

Revision 2026-12-01: FastAPI replaces the initial CLI assumption at the user's
request. The revised design proposes an API process, an agent worker process,
PostgreSQL, and a shared server-side artifact volume. Authentication integration
and deployment topology remain review items; an HTTP entry point does not by
itself establish a public, multi-tenant SaaS requirement.

Revision 2026-12-01 (trigger and handoff refinement): prompt submission is the
primary wake-up interface, evidence collection belongs to the agent, and trigger
definitions can select log or curated BigQuery workflows. Remediation belongs to
an external coding harness, integrated through durable push/pull work items and
progress callbacks. Uploaded evidence remains optional supplementary input.

This document fixes module responsibilities, dependency direction, agent roles,
and proposed source placement. See the [specification index](README.md) for the
proposed detailed interfaces, persistence rules, and success criteria. Approval
of this module map does not imply approval of those new detailed contracts.

## Capability map

Dependencies are imports and construction dependencies, not runtime data flow.
Module ids below remain stable through subsequent specifications. This revision
replaces the unapproved `cli` module id with `http-api`.

| Module id | Responsibility and complexity it owns | Depends on |
| --- | --- | --- |
| `configuration` | Validate model/provider settings, enabled domains, MCP server declarations, permissions, budgets, storage locations, authentication settings, and secret references before execution. | — |
| `capability-execution` | Discover/load configured skills and commands; connect MCP transports; mediate tool permissions, deadlines, and containerized scripts; store and read server-managed evidence/artifacts with stable references. Reuse native skill loading and MCP integration. | `configuration` |
| `session-state` | Map sessions/runs to framework thread ids; configure PostgreSQL checkpoint adapters; persist pending requests, summaries, usage, artifact references, and ordered progress events. Atomically enqueue and claim durable runs; coordinate worker ownership and resume. | `configuration` |
| `agent-runtime` | Construct the Deep Agents parent and registered children; enable planning; execute claimed runs in a worker; emit events; handle prompts, clarification, approvals, cancellation, and restart; enforce the shared parent/child budget. Define the domain registration interface. | `configuration`, `capability-execution`, `session-state` |
| `trigger-ingress` | Validate enabled trigger definitions, prompt/input envelopes, caller scope, and source-event identities; resolve preset domain, evidence-source scope, and execution limits; submit durable runs through one admission path. Evidence collection happens after admission. | `configuration`, `agent-runtime`, `session-state` |
| `incident-records` | Own incident/defect persistence, exact-match deduplication, occurrences, fingerprint identity/versioning, lifecycle rules, approvals, retry safety, and audit events. Atomically persist remediation work/outbox records with incident operations and expose claim/status operations. No arbitrary SQL access. | `configuration` |
| `log-analysis` | Register autonomous log collection instructions, source-specific evidence contracts, taxonomy, parsing/normalization rules, diagnostic skills, classifier definitions, and incident-manager bindings. Translate collected evidence into findings and incident operations. | `agent-runtime`, `capability-execution`, `incident-records` |
| `customer-quality` | Register curated BigQuery evidence collection, configured score definitions, target-agent evaluation instructions, quality findings, and incident-manager bindings. Produce evidence-backed improvement candidates and record actionable defects; implementation belongs to the coding harness. | `agent-runtime`, `capability-execution`, `incident-records` |
| `coding-handoff` | Deliver committed work notifications to the configured coding harness; expose shared push/pull claim semantics and validate progress callbacks. Retry delivery without duplicating coding work; preserve external execution references and reconcile unknown outcomes. | `configuration`, `incident-records` |
| `http-api` | Compose modules and selected domains for API and worker entry points. Own FastAPI routes, typed HTTP schemas, authentication, prompt/trigger admission, optional uploads, run status/events, user responses, record queries, coding-work pull/claims, and callbacks. Map outcomes to consistent HTTP responses. | `configuration`, `capability-execution`, `session-state`, `agent-runtime`, `trigger-ingress`, `log-analysis`, `customer-quality`, `incident-records`, `coding-handoff` |

The runtime accepts a domain definition at construction; it never imports
`log-analysis` or `customer-quality`. Selecting a different domain changes service composition,
not the runtime. The domain registration interface is owned by `agent-runtime`.

Both domains reuse the incident-manager definition and tool bindings from
`incident-records` through domain composition. Its instructions do not import
the runtime or instantiate models; the runtime constructs the configured agent.
Source-specific evidence collection remains in each domain; MCP transport and
execution permissions remain in `capability-execution`.

`trigger-ingress` accepts resolved domain registrations from composition; it does
not import domain implementations. `coding-handoff` consumes committed work
through `incident-records`; record operations never call the external coding
harness inside a database transaction. A delivery worker handles the outbox.

`incident-records` contains its own PostgreSQL implementation. It does not import
agent prompts, the runtime, or session state. The HTTP application authenticates
the caller and binds trusted execution and approval context to tools. Workers
preserve that context for queued runs. The model cannot
manufacture that context in tool arguments.

FastAPI handlers validate and submit work; they do not contain the agent loop or
hold database transactions open across model/tool calls. The worker consumes
durable runs through `session-state` and invokes `agent-runtime`. API and worker
entry points share a composition factory and domain configuration. HTTP types
do not enter incident-record business logic.

`session-state` owns framework checkpoints; `incident-records` owns domain
records. They may share one PostgreSQL server while keeping separate schemas and
migration ownership. Neither module manipulates the other's tables.

Do not add a universal repository framework, event bus, standalone workflow
engine, or an abstraction for every external package. Introduce adapters where
production execution and deterministic testing actually need different behavior.

## Triggers and autonomous evidence collection

A trigger is an enabled, versioned configuration: its input schema, default
prompt/instructions, selected domain, allowed source references, required scope,
and bounded execution policy. A trigger is not a separate agent loop. All trigger
types normalize into the same execution request and durable admission path.

| Trigger/workflow | Initial input | Agent-owned collection | Expected output |
| --- | --- | --- | --- |
| Prompt | User prompt; optional session id, enabled trigger reference, and scoped inputs. | Resolve the selected/default domain, inspect available sources, and collect relevant evidence. Ask for genuinely missing scope or access rather than require pre-collected logs. | Evidence-backed findings and any incident/defect references. |
| Log investigation | Target service/agent, environment, time window or incident context, and configured source reference; values may come from a preset. | Query configured observability tools/MCP sources, page through bounded results, parse logs, collect follow-up context, and fingerprint observed errors. | Classified findings, deduplicated incident occurrences, defect links, and handoffs where actionable. |
| Curated BigQuery quality analysis | Target agent, configured curated dataset/query reference, cohort/time window, and configured quality-score definition. | Retrieve the permitted curated records through configured tools/MCP, validate their shape, evaluate the target agent's quality signals, and investigate supported failure patterns. | Score/baseline evidence, ranked improvement candidates, actionable incidents/defects, and coding handoffs. |

`POST /v1/triggers` can wake the loop with only a prompt when server defaults
resolve the domain and scope. Alternatively a caller selects an enabled
`trigger_id` and supplies its predefined inputs. If essential scope cannot be
inferred safely, the admitted run asks for clarification. A caller does not have
to create a session first; admission can create one and return both identifiers.

Use one normalized envelope: `prompt`, optional `trigger_id`, optional
`session_id`, validated `inputs`, optional `artifact_refs`, and optional stable
`source_event_id`. Persist the resolved trigger/domain versions and input scope
with the run so later configuration changes do not silently alter a resumed task.

External schedulers, webhooks, or other producers may call this same endpoint
using a preset trigger; built-in scheduling and a connector for every event bus
are not implied by V1. Repeated source-event delivery deduplicates run admission
by producer, trigger, and event identity, independently of HTTP retry keys and
incident fingerprinting. Distinct intentional analyses may reuse the same data.

Evidence collection is bounded by time ranges, page/row limits, tool deadlines,
and the run budget. Persist source references, query parameters or query identity,
retrieval times, and artifact hashes with findings so results are reviewable.
Distinguish an empty valid result from a source failure or insufficient access.
Use configured sources and query templates/approved views rather than accepting
arbitrary credentials, destinations, or unrestricted SQL from trigger inputs.

The customer-quality workflow does not invent a universal score. Its domain
configuration must name the existing metric, schema/version, baseline, cohort,
and direction of improvement. Missing metric definitions produce a clarification
or insufficient-evidence result. The harness proposes changes and creates work;
it does not claim the target agent's score improved until a later evaluation
supplies comparable evidence. Metric-specific details remain review items.

## Agent roles

| Agent | Responsibilities | Granted capabilities | Returns |
| --- | --- | --- | --- |
| Parent coordinator | Interpret the trigger/prompt; plan autonomous evidence collection; query sources and revise the plan; delegate domain analysis and incident management; request missing input; combine outcomes. | Enabled domain tools, configured read-only MCP tools, bounded scripts, child delegation. | Evidence-backed response, record/handoff references, and outstanding questions/limitations. |
| Diagnostic classifier | Interpret selected evidence, apply taxonomy, identify multiple contributing factors, distinguish symptoms from causal hypotheses, and rank supported findings. | Selected evidence, diagnostic skills, explicitly allowed read-only diagnostic tools/scripts. No incident mutations. | Typed findings with category labels, evidence references, affected scope, and diagnostic status. |
| Quality analyst (customer-quality domain) | Interpret curated quality data, apply configured metrics, identify target-agent failure patterns, and rank evidence-backed improvement candidates. | Selected curated data, domain skills, explicitly allowed read-only data tools/scripts. No target-agent code changes. | Typed quality findings, baseline/metric references, limitations, and actionable improvement candidates. |
| Incident manager (shared) | Inspect record history; request exact fingerprint matching; register occurrences; create/update permitted records; propose links and lifecycle changes; request coding work for created actionable records. | Scoped record and handoff tools, selected evidence/findings, incident-management skills. No arbitrary SQL, remediation tools, shell, or child delegation. | Incident/defect ids, deterministic match outcomes, committed changes, durable coding-work ids, and pending approvals/missing handoff context. |

Within each domain, the analyst/classifier and incident manager are siblings.
They do not invoke each other or create more agents. The parent can call either
independently: an existing-incident query
does not require classification first, and classification need not create records
unless requested by the selected command/workflow.

The coding harness is an external application with its own agent execution and
permissions, not another child in this harness's delegation tree. It owns edits,
tests, and remediation proposals/actions under its own policies. Invoking it
does not grant this harness permission to modify the target agent.

If a child proposes an approval-gated operation, the parent persists a pending
request exposed through the API. An authorized client responds through a
dedicated endpoint; the run resumes with tool-enforced authorization bound to
that exact operation. A child cannot approve its own requests. Child limits consume the
parent's total budget, including across resume.

## Execution and record flow

```mermaid
flowchart TD
    Client[Prompt or preset trigger producer] --> API[FastAPI trigger endpoint]
    API --> Ingress[Normalize trigger inputs and scope]
    Ingress --> Queue[Durable runs and pending requests]
    Queue --> Worker[Agent worker]
    Worker --> Parent[Parent coordinator]
    Parent --> Tools[Collect logs or curated BigQuery evidence]
    Parent --> Classifier[Domain classifier or quality analyst]
    Parent --> Manager[Incident manager]
    Tools --> Evidence[Evidence and artifacts]
    Evidence --> Classifier
    Classifier --> Findings[Validated findings]
    Findings --> Parent
    Parent --> Manager
    Manager --> Records[Incident-records module]
    Records --> PG[(PostgreSQL domain tables)]
    Records --> Work[Durable coding work and outbox]
    Work --> Push[Push delivery worker]
    Push --> Coding[External coding harness]
    Coding --> Pull[Pull and claim work through API]
    Pull --> Work
    Coding --> Callback[Report progress and remediation results]
    Callback --> Records
    Records --> Manager
    Manager --> Parent
    Parent --> Events[Persisted progress and results]
    Events --> API
    API --> Client
    Parent <--> Sessions[Session-state and checkpoints]
```

For a log investigation trigger, the agent first collects relevant evidence from
configured sources; optional uploaded logs can supplement it. Bounded parsing
precedes classification. Normalization and fingerprint calculation use versioned domain
rules. The incident manager submits evidence identities and signatures to the
record module; the LLM does not determine whether an exact match exists.

Record operations distinguish three identities:

1. Evidence/ingestion identity: the same source evidence submitted again has no
   additional incident or occurrence effect. A content hash alone is not a
   universal occurrence identity: identical messages can describe separate events.
2. Error signature: environment, service, normalization version, and preserved
   diagnostic structure determine which active incident an occurrence can join.
3. Incident episode: a recurrence after resolution starts a new incident while
   retaining the signature and any supported defect relationship.

For curated quality data, evidence identity uses the configured dataset/snapshot
and stable record/evaluation ids. A quality finding's problem signature uses
target agent, metric/rule version, cohort scope, and diagnosed failure pattern;
it does not apply log text normalization to BigQuery rows. Domain specifications
must define those rules with fixtures before automatic matching is enabled.

Scope must be established from supplied metadata or user clarification; never
merge records across an unknown environment/service by guessing. Similarity
matches can be proposed for review but cannot automatically merge records.

Every mutation needs a stable operation identity so a retried tool call or a
resumed graph returns the previous result instead of repeating its effect.
The record module must atomically check duplicates, select/create the applicable
incident, add evidence/occurrences, and append audit events. Database uniqueness
and transactional coordination enforce these rules under concurrency. An LLM's
read-before-write sequence cannot provide the guarantee.

Classification remains revisable: new evidence can update labels without
rewriting the historical audit trail. No shared transaction between framework
checkpoints and domain tables is assumed; replay safety belongs in record
operations. This is not a claim of exactly-once LLM or remote MCP execution.

## Proposed HTTP interaction model

This endpoint sketch supports review of the revised module map. Detailed typed
schemas and the OpenAPI contract follow module-map review. Use `/v1` as the route
prefix and consistent snake_case JSON fields.

| Endpoint | Purpose and proposed response |
| --- | --- |
| `POST /v1/triggers` | Primary wake-up endpoint: accept a prompt and/or enabled preset inputs; resolve/create a session and durably enqueue the loop; `202` with `session_id`, `run_id`, and status URL. No log upload prerequisite. |
| `POST /v1/sessions` | Create a conversation with an enabled domain and permitted model/settings selection; `201` with `session_id`. |
| `GET /v1/sessions/{session_id}` | Read conversation state, active run, and pending-request references. |
| `POST /v1/sessions/{session_id}/artifacts` | Upload bounded text/JSON evidence; `201` with an opaque artifact reference and content hash. |
| `POST /v1/sessions/{session_id}/runs` | Submit another prompt/command in an existing session using the same trigger admission path; `202` with `run_id` and status URL. Artifacts are optional. |
| `GET /v1/runs/{run_id}` | Read status, result/partial result, usage, artifacts, and pending clarification/approval requests. |
| `GET /v1/runs/{run_id}/events` | Stream persisted progress through SSE with ordered event ids and a reconnect cursor. Polling alone remains sufficient to use the API. |
| `POST /v1/runs/{run_id}/responses` | Answer a pending clarification or submit steering input for a safe interruption point; persist input and return `202`. |
| `POST /v1/runs/{run_id}/approvals/{approval_id}/decisions` | Approve or reject one pending operation as an authorized caller; persist the decision and return `202`. |
| `POST /v1/runs/{run_id}/cancellation` | Idempotently request cancellation; `202`. Workers stop at safe points and retain committed effects and partial results. |
| `GET /v1/incidents` and `GET /v1/incidents/{incident_id}` | Read scoped, paginated incidents and their findings/occurrences. |
| `GET /v1/defects` and `GET /v1/defects/{defect_id}` | Read scoped, paginated defects and linked incidents. |
| `GET /v1/coding-work` and `GET /v1/coding-work/{work_id}` | Pull scoped coding work with record details/version, status, and authorized evidence references; cursor pagination/filtering. |
| `POST /v1/coding-work/{work_id}/claims` | Atomically claim eligible work for an identified coding execution; `201` for the winner, `409` for competing/stale claims. |
| `POST /v1/coding-work/{work_id}/updates` | Coding harness reports progress, execution references, results, or failure against its claim/version; persist idempotently and return `202` for reconciliation/verification. |

Record mutations are initiated through runs and the incident manager's validated
tools in V1. Record queries do not require an LLM call. Future direct mutation
routes must use `incident-records` and preserve its lifecycle and approval checks.
Coding updates append external work results; they do not directly overwrite
classifications, resolve incidents, or bypass approval policy.

### Durable execution and request semantics

- A session spans conversational turns; a run is an execution started by a
  normalized trigger/prompt/command. Answering a pending request resumes that run. Permit one active
  run per session; conflicting submissions return `409`. New turns after a
  terminal run create new runs on the session's framework thread.
- Proposed run states: `queued`, `running`, `waiting_for_input`,
  `waiting_for_approval`, `completed`, `failed`, `cancelled`, `budget_exhausted`.
  Track cancellation intent separately until the worker stops. Terminal runs
  may include committed incident changes and partial findings; cancellation or
  failure does not imply rollback of completed work.
- Persist admission before returning `202`. Client disconnection, SSE closure,
  and API restart do not cancel execution. A worker polls PostgreSQL run records;
  no separate broker is proposed for V1. Claims require leases and fencing so
  stale workers cannot start new tools or commit domain writes after ownership
  changes. Reconcile uncertain external effects before retrying them.
- Do not use FastAPI `BackgroundTasks` or an untracked in-process task as the
  durable run mechanism. Checkpoints plus durable dispatch enable recovery;
  idempotent operations remain necessary when a worker restarts.
- State-changing requests honor an `Idempotency-Key` scoped to caller and
  operation. Claim it atomically with a request hash; identical retries return
  the existing resource/decision, including `202` for a pending run. Reuse with a
  different payload returns `409`. HTTP retry identity and log-evidence identity
  are separate. Define retention against supported retry/recovery windows in the
  detailed specification.
- Clarification responses and approvals identify the pending request and expected
  version. Stale/conflicting responses return `409` except exact idempotent
  replay. Bind approvals to the operation payload, record version, and principal;
  an arbitrary message saying "approved" cannot authorize a record mutation.
- Typed validation errors return `422`; use `401`/`403` for authentication/access
  failures, `404` for unavailable resources, and `409` for state conflicts. Use
  one error envelope with `code`, `message`, `details`, and `request_id`; exclude
  credentials and internal exception traces.
- Lists use bounded cursor pagination. SSE exposes summaries, tool outcomes, and
  pending requests, excluding private model reasoning, secret tool arguments,
  and unrestricted raw logs. Detailed contracts must define event retention,
  cursor expiry, and reconnection behavior.

### Service inputs and deployment assumptions

Clients provide prompts and scoped trigger inputs. The agent uses configured
log/BigQuery tools to collect evidence; pasted content and uploaded artifacts are
optional supplements. Clients cannot supply arbitrary server filesystem paths,
shell commands, MCP URLs, SQL, or skill installation locations. Administrators
configure trigger definitions, source/query references, metric definitions,
enabled domains, skills, MCP servers, credentials, coding-harness destinations,
commands, and maximum budgets. Per-request choices may only narrow those grants.

In the proposed V1 deployment, a server-managed artifact volume is shared by API
and worker processes. PostgreSQL stores identifiers, hashes, and access metadata.
Uploads enforce size/type limits and server-generated paths; every artifact read
checks scope. Multi-host deployment requires shared/object storage rather than
assuming process-local files are available everywhere.

FastAPI lifespan owns API-process pools and clients; workers have an explicit
resource lifecycle too. Shutdown stops admission/claiming and safely checkpoints
or releases active work. Authentication must establish a trusted principal and
resource scope for sessions, artifacts, records, and approvals. The identity
provider and deployment integration remain review items; do not inherit the
earlier assumption that every caller is the local operating-system user.

## External coding-harness handoff

### Ownership and delivery

This harness owns evidence, findings, incidents/defects, audit history, and
coding-work requests. The coding harness owns its execution, code changes,
tests, and remediation artifacts. The incident manager requests handoff through
a validated record operation, not an arbitrary HTTP tool chosen by the model.

When a record is created, configured policy creates or reuses a linked work item.
Record creation, work identity, and an outbox event commit in one PostgreSQL
transaction. No external network call occurs inside that transaction. If target
mapping or actionable context is missing, keep the incident and mark the work
`blocked` with the missing information; ask for it or collect it rather than
invent a coding destination. Insufficient-evidence records do not dispatch
unsupported fixes.

Two delivery modes are supported and can coexist:

- **Push:** a delivery worker calls the configured coding-harness endpoint after
  the record commits, sending `work_id`, contract version, record references,
  target reference, and retrieval links. Reuse one stable idempotency key for
  every attempt. Acceptance means notification receipt, not completion.
- **Pull:** the coding harness queries coding-work/incident endpoints, reads the
  current record and status, and atomically claims eligible work before starting
  a coding execution. Reading a record alone is not a work reservation.

Both paths claim the same durable work item before execution. The external
harness must honor stable work ids/idempotency and the claim protocol; otherwise
this service cannot guarantee that repeated delivery avoids duplicate coding
work. Push can supply a claim URL so the receiver claims before acting. An
outstanding claim is not automatically stolen on timeout when the external
execution's fate is unknown; reconcile its execution reference first.

### Work contract and identity

The proposed versioned contract carries `work_id`, intent/revision, originating
run/trigger references, canonical incident/defect id and record version, target
agent reference, environment/service scope, diagnosis/quality findings, evidence
references, desired outcome, and callback/retrieval references. Target repository
or deployment mapping comes from trusted configuration. Credentials and
unrestricted raw logs are not included in notifications.

Use one canonical work subject: a known linked defect when appropriate, otherwise
the incident. A repeated fingerprint, ingestion retry, or push/pull retry does
not create a new work intent. Linking a defect later must preserve existing
work/execution lineage rather than independently enqueue work for both records.
A deliberately requested reattempt or materially revised scope creates an
explicit work revision, not a new identity on each delivery attempt.

Track work progression separately from incident lifecycle: proposed statuses are
`blocked`, `pending`, `claimed`, `in_progress`, `succeeded`, `failed`, `cancelled`.
Outbox transport attempts have their own delivery state. A notification failure
does not undo the incident, and coding success does not automatically mean the
incident is resolved or the quality score improved.

Callbacks include stable external event/execution ids, work/claim identity,
expected version, progress/result status, and evidence such as a proposed patch,
PR, test report, or evaluation reference. Validate caller scope, deduplicate
replays, and reject stale/conflicting transitions. Preserve history and reconcile
results through `incident-records`; resolution/merging retain the existing user
approvals. Any follow-up evaluation is a new bounded run with its own trigger
and linked provenance, rather than an unbounded remediation loop.

The external harness's precise request schema, authentication, claim integration,
and callback support are integration contracts to review. Configure push, pull,
or both without assuming the external implementation already exists.

## Domain policies carried into detailed design

- Accepted labels: `code_defect`, `configuration_defect`, `dependency_failure`,
  `infrastructure_failure`, `capacity_or_load`,
  `authentication_or_authorization`, `deployment_failure`,
  `architecture_limitation`, `security_incident`, `model_defect`.
- These labels classify supported causal findings; a low quality score alone
  does not establish `model_defect`. Quality metric observations retain their own
  typed results and evidence. Missing attribution remains insufficient evidence.
- Multiple contributing labels are supported. Insufficient evidence is a
  diagnostic status, not an extra causal label. Evidence and attribution rules
  must distinguish model-quality failures from serving, input, or integration
  failures. See the [taxonomy research](../docs/research/incident-classification-taxonomy.md).
- Incidents describe operational occurrences/episodes. Defects describe
  underlying problems and may link multiple incidents.
- Incident lifecycle: `open`, `investigating`, `resolved`, `closed`, with reopening.
  Defect lifecycle: `open`, `confirmed`, `fixed`, `closed`, with reopening.
  Detailed specifications will enumerate valid transitions and their preconditions.
- Automatic authorized operations: record creation, evidence attachment,
  classification updates, and exact fingerprint links. Resolving incidents and
  merging distinct records require user approval. Initial intake performs no
  production remediation; unsupported lifecycle mutations fail closed until
  their policy is explicitly defined.
- Generated reports, logs, and checkpoints may contain sensitive information.
  Keep credentials outside prompts, store only required evidence, and do not
  send unrestricted raw artifacts to every child or tool.
- Handoff requests authorize work delivery under configured policy, not automatic
  incident resolution or deployment. Coding-harness completion is recorded as
  external evidence and evaluated under the existing lifecycle rules.

## Proposed source placement

```text
spec/
  capability-map.md             # This design map
  SPEC-<module-id>.md            # Subsequent reviewed module specifications
src/self_healing/
  configuration/
  capabilities/                 # capability-execution
    mcp/
    skills/
    commands/
    sandbox/
    artifacts/
  sessions/                     # session-state and framework checkpointer wiring
  runtime/                      # agent-runtime and domain registration interface
  triggers/                     # trigger-ingress and normalized execution inputs
  incidents/                    # incident-records and its PostgreSQL implementation
    agent_definition.py         # Shared runtime-neutral incident-manager definition
    handoffs/                   # Durable coding work, claims, and transactional outbox
  coding_handoff/               # Delivery worker, external contract, callback validation
  domains/
    log_analysis/
      agents/                   # Diagnostic classifier; shared manager is bound here
      skills/
      taxonomy/
      fingerprints/
      tools/                    # Narrow bindings to incident-records
    customer_quality/
      agents/                   # Quality analyst; shared manager is bound here
      skills/
      metrics/                  # Configured score contracts and evaluation rules
      evidence/                 # Curated BigQuery record and query-reference contracts
      tools/
  api/                          # http-api: API and worker composition
    app.py                      # FastAPI application factory and lifespan
    dependencies.py             # Trusted request context and module bindings
    schemas/                    # Typed HTTP request/response contracts
    routes/                     # Triggers, runs, responses, records, coding work/callbacks
    worker.py                   # Agent and delivery worker entry points/shared composition
migrations/
  application/                  # Application-owned tables; not framework tables
tests/
  unit/
  integration/
  acceptance/
  fixtures/
docs/
  research/
  decisions/
config/
  examples/
    triggers/                   # Prompt/log/BigQuery presets and input scopes
```

This is a placement proposal, not a requirement to create empty files now. A
module starts small and gains internal files when behavior justifies them.

## Build order and verification intent

Build order: `configuration` → `capability-execution` and `session-state` →
`agent-runtime` → `trigger-ingress`; independently, `configuration` →
`incident-records` → `coding-handoff`. Combine runtime, capabilities, and records
in `log-analysis` and `customer-quality`, then compose `http-api` and its API/worker
entry points. Ship a prompt-to-log-investigation vertical slice first; the curated
quality slice reuses the same admission, execution, record, and handoff modules.

Validate module behavior at its interface. Deterministic acceptance checks cover
the parent loop, clarification/resume, classifier evidence, bounded delegation,
permission enforcement, MCP collection, script isolation, incident operations,
duplicate ingestion, recurrence, budget exhaustion, and approval requirements.
Real PostgreSQL integration checks must exercise concurrent intake and retry
behavior; in-memory fakes cannot prove those guarantees. Keep live model/MCP
checks opt-in and separate from repeatable acceptance fixtures.

HTTP acceptance checks additionally cover typed validation, scoped access, `202`
admission, retry idempotency, simultaneous session submissions, reconnectable
ordered events, stale approval rejection, cancellation, bounded uploads, and
API/worker restart recovery. Exercise the FastAPI application and durable
dispatch, rather than only calling agent functions directly.

Trigger/evidence checks must prove a prompt/preset can start without uploads,
collect bounded logs or curated query results through configured tools, retain
provenance, and distinguish missing access from empty data. Cover repeated
source events, metric-definition gaps, input scope, and quality-finding identity.

Handoff checks cover atomic record/work/outbox persistence, notification failure
after commit, retry after lost acknowledgement, concurrent push/pull claims,
incident-to-defect linking without duplicate work, unknown external execution
outcomes, duplicate/stale callbacks, and coding success without automatic incident
resolution or unverified score-improvement claims. Use a stub coding harness for
deterministic contract checks and opt-in live interoperability tests.

## Module-map approval and remaining integration inputs

- Approved 2026-12-02: module responsibilities, including `trigger-ingress`,
  `customer-quality`, `coding-handoff`, and record/outbox ownership.
- Confirm source configuration for log collection and curated BigQuery retrieval;
  the map allows configured MCP/tools without selecting an unverified connector.
- Supply or select the customer quality metric contract, curated data schema,
  target-agent identifiers, cohort rules, and comparison baseline. These are
  domain configuration, not assumptions embedded in the generic loop.
- Agree the external coding harness's versioned request/claim/callback contract,
  configured destination and target mapping, and authentication integration.
- Enumerate readiness criteria, work identity/revision rules, and callback-to-
  lifecycle reconciliation in detailed specifications. No new automatic
  resolution or merge permission is implied by this update.

## Framework basis and remaining design work

Deep Agents already supplies an agent harness on LangChain and LangGraph;
its documented custom subagents fit the two specialist roles. LangGraph
checkpointers supply thread-scoped persistence. These facts motivate native
composition rather than a second custom model/tool loop.
[Deep Agents overview](https://docs.langchain.com/oss/python/deepagents/overview),
[subagents](https://docs.langchain.com/oss/python/deepagents/subagents),
[persistence](https://docs.langchain.com/oss/python/langgraph/persistence).

PostgreSQL supports uniqueness conflict handling during inserts. Its use here
is a proposed design choice; the complete transaction and locking strategy must
be specified and tested for both intake and concurrent lifecycle changes.
[PostgreSQL INSERT](https://www.postgresql.org/docs/current/sql-insert.html).

FastAPI documents file uploads and process lifespan management; its background
task guidance distinguishes in-process work from work running in other
processes. PostgreSQL-backed durable dispatch above is an application design
choice, not a durability guarantee supplied by FastAPI.
[Request files](https://fastapi.tiangolo.com/tutorial/request-files/),
[lifespan](https://fastapi.tiangolo.com/advanced/events/),
[background tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/).

After this module map is reviewed, specify exact interfaces and schemas, pin a
tested framework dependency set, define fingerprint fixtures and source-identity
rules, bind approvals to record versions/operations, and document error/recovery
contracts. Current framework documentation is not a dependency lockfile.

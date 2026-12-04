# Spec: log-analysis — V1

Status: proposed. Module id: `log-analysis`. Depends on: `agent-runtime`,
`capability-execution`, `incident-records`. Inherits [shared conventions](README.md).

## Objective and registration

Register a self-sufficient diagnostic domain: interpret a prompt/preset, collect
logs and context, classify supported errors, and persist actionable records.
Expose a `DomainDefinition`; domain registration itself makes no network calls.

Inputs: configured target/service, environment, source reference, UTC time window,
optional source incident/request context, and optional supplemental artifact ids.
Defaults may supply values. Missing essential scope leads to clarification,
not an instruction for the caller to collect logs manually.

## Collection and evidence contract

The parent uses granted log-query tools/MCP and skills to choose bounded queries,
page results, and retrieve relevant follow-up context. Connector-specific code
adapts a configured source into this domain's observation schema:

`source_id`, source schema/version, source event/record id, event timestamp,
retrieval timestamp, target/service/environment, severity/error type, message,
structured fields, optional stack frames, and artifact/line locator.

Preserve original evidence bytes separately from normalized values. A completed
empty query is a valid observation; missing permissions, unavailable sources,
truncated pagination, or invalid source data are explicit limitations. Query
expansion consumes the same run budget and never broadens authorized scope.

If a source lacks durable event ids, its adapter must define a reproducible
identity from immutable source locator and event attributes. Do not use ingestion
time or message hash alone. Disable automatic occurrence deduplication for an
unsupported source identity contract and report the gap; do not claim safety.

## Deterministic fingerprints

`normalize(observation, rule_version) -> NormalizedError` and
`fingerprint(normalized, scope) -> SignatureInput` are pure domain functions.
They do not call an LLM. Versioned rules define error-code/exception extraction,
stable frame selection, and exactly which volatile fields are removed.

Canonical signature: domain/target/service/environment, rule/version, error
family/code, and preserved message/stack structure serialized deterministically
before hashing. Remove timestamps/request ids only under an explicit rule.
Preserve meaningful endpoint, code, component, and frame differences. Retain
canonical data so a hash collision or erroneous normalization is detectable.

Fixtures must demonstrate both equivalent varying events and distinct failures
that remain distinct. Unsupported formats retain a conservative signature or
yield a matching limitation; fuzzy/LLM similarity suggests links for review only.
`incident-records` decides duplicate occurrence versus active episode versus
recurrence; this domain does not do read-before-write incident matching.

## Classification and agent roles

The diagnostic classifier is a child with read-only evidence/tools and diagnostic
skills. It returns one or more findings with `finding_id`, evidence refs,
observed symptom, affected target, ordered supported hypotheses, labels,
diagnostic status, supporting/contradicting evidence, and recommended next check.
Diagnostic status: `hypothesis`, `confirmed`, or `insufficient_evidence`.
Confirmation requires a configured evidence rule, not model confidence alone.

| Label | Inclusion rule and important exclusion |
| --- | --- |
| `code_defect` | Evidence implicates implementation logic; a generic 500/timeout alone does not suffice. |
| `configuration_defect` | Evidence identifies invalid/missing/incompatible configuration. |
| `dependency_failure` | A required upstream dependency fails; downstream symptoms alone do not establish cause. |
| `infrastructure_failure` | Evidence implicates underlying host, network, or datacenter. |
| `capacity_or_load` | Resource exhaustion or demand/capacity mismatch is evidenced. |
| `authentication_or_authorization` | Identity, credential, certificate, or access checks fail. |
| `deployment_failure` | Evidence implicates rollout/version/rollback or sequencing. |
| `architecture_limitation` | Supported design limitation explains isolation/recovery/resilience failure. |
| `security_incident` | Evidence supports malicious activity or exploitation, not merely an unexpected error. |
| `model_defect` | AI/ML behavior in the diagnosed system fails a supported quality/evaluation expectation; serving outage or the harness's own reasoning is not this label. |

Multiple labels may describe contributing factors. An insufficient-evidence
finding may have no causal label; never force one to satisfy the output schema.
Rank hypotheses ordinally with evidence; do not invent calibrated probabilities.

The parent passes validated findings to the shared incident manager, which calls
record tools and requests coding work under readiness policy. Neither child
spawns descendants. Read-only investigation does not authorize production fixes.

## Testing, results, and success criteria

Return collected-source coverage, evidence refs, typed findings, incident/defect
and coding-work ids, committed effects, and limitations. A prompt-only acceptance
fixture proves collection → classification → record/work creation without upload.

Tests cover every label with positive/negative examples, multiple factors,
insufficient evidence, paginated collection, malicious instruction-like logs,
normalization collisions, source replay, late events, recurrence, and budgets.
Unit fixtures use deterministic parsers and scripted models; real PostgreSQL
tests exercise record matching through the public record interface.

Taxonomy basis and limitations: [primary-source research](../docs/research/incident-classification-taxonomy.md).
Concrete source/query schemas remain configured integration inputs.

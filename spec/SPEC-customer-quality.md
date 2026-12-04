# Spec: customer-quality — V1

Status: proposed. Module id: `customer-quality`. Depends on: `agent-runtime`,
`capability-execution`, `incident-records`. Inherits [shared conventions](README.md).

## Objective and registration

Register a domain that collects curated BigQuery evidence, evaluates the target
agent's configured customer quality metric, and creates evidence-backed
improvement work. The external coding harness implements code changes.

The domain returns a `DomainDefinition` with input/output schemas, permitted data
tools, quality analyst, shared incident manager, and evaluation skills. No
BigQuery-specific branches belong in the generic runtime.

## Input and metric contract

Inputs identify target agent/version, configured curated query/dataset reference,
time window, cohort, and metric reference/version. Collection uses configured
read-only tools/MCP, parameterized approved queries/views, bounded rows/pages,
query deadlines, and source-enforced query resource/cost limits. No client SQL.

The curated source adapter must provide a versioned result schema with stable
row/evaluation ids, target version, event/evaluation time, cohort dimensions,
metric inputs or observed score, and source snapshot/job reference where present.
Reject incompatible schema, missing identity, or mixed target versions unless
the configured metric explicitly defines how to handle them.

| Metric setting | Required meaning |
| --- | --- |
| Identity/version | Existing metric definition and calculation version. |
| Inputs/aggregation | Required fields, units/range, missing-data behavior, aggregation/denominator. |
| Direction | Whether larger or smaller is better. |
| Baseline/cohort | Comparison dataset/window, cohort selection and compatibility rules. |
| Sample policy | Minimum sample/coverage and treatment of incomplete or delayed data. |
| Actionability | Configured threshold/rule and required evidence for a work candidate. |

Do not supply a made-up quality-score formula, threshold, or minimum sample size.
Absent definitions produce clarification/unavailable analysis, not a fabricated
score. Different metrics may need different evidence; this is configuration and
domain logic, not a universal prompt rubric.

## Evaluation, identity, and results

Deterministic metric code computes values when the configured contract permits;
the quality analyst interprets supported patterns and proposes hypotheses. Model
opinion does not replace observed score data. Preserve query/metric versions,
row/sample locators, filters, target version, snapshot, retrieval time, calculated
values, denominator/coverage, baseline, and limitations with every finding.

Evidence identity uses source namespace, stable row/evaluation id, and immutable
snapshot/version semantics. A repeated retrieval does not create another
occurrence. A new evaluation is a new observation even when its score is equal.
Problem signatures use target, metric/rule version, cohort scope, and a
deterministically identified failure pattern. An LLM-generated description alone
is not an automatic deduplication key; unsupported patterns require review.

The analyst returns typed quality observations, ordinally ranked improvement
candidates, supported causal hypotheses, and evidence refs. Low score alone does
not establish `model_defect`. Use accepted causal labels only where supported;
unknown attribution stays explicit. The incident manager creates an operational
incident when evidenced or a defect/improvement record for a supported underlying
problem, then requests coding work using shared readiness/deduplication rules.

Coding success is an external outcome, not a measured quality improvement.
Verification is a separately triggered bounded evaluation with comparable
target/baseline/cohort/metric definitions and lineage to the work item. Report
incompatible comparisons or insufficient samples instead of claiming causality.

## Testing and success criteria

A preset-only fixture proves curated collection → metric calculation/interpretation
→ actionable record → shared coding work, without uploaded logs. Fixtures cover
known direction/aggregation, missing data, minimum-sample failure, mixed versions,
incompatible baseline/cohort, schema change, duplicate evaluations, unsupported
causal attribution, and bounded query failure. Scripted analyst outputs remain
subject to typed validation. No default test connects to production BigQuery.

## Integration inputs

The concrete curated schema, approved query/tool, metric formula/thresholds,
baseline/cohort rules, and target mapping must be supplied or selected before
this domain is enabled. This specification does not invent those values.

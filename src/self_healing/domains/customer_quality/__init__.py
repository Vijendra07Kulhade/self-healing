"""Configured metric evaluation; no invented quality scores or causal labels."""

import math

from self_healing.models import HarnessError

INSTRUCTIONS = """Collect curated quality evidence for the configured target agent.
Use the evaluate_quality tool with the configured metric, version, and cohort.
Do not invent a scoring formula, baseline, threshold or sample requirement.
Low score alone does not establish model_defect. Identify supported improvement candidates
with evidence, and delegate actionable record creation to incident-manager.
Code changes and remediation belong to the separate coding harness.
Coding success is not proof that quality improved; comparable evaluation is required."""


def evaluate(rows: list[dict], metric, target_id: str) -> dict:
    if len(rows) < metric.minimum_samples:
        raise HarnessError("INSUFFICIENT_EVIDENCE", "Insufficient sample size", 422)
    if any(row.get("cohort") != metric.cohort for row in rows):
        raise HarnessError("INCOMPATIBLE_COHORT", "Curated cohort mismatch", 422)
    if any(not row.get("id") for row in rows):
        raise HarnessError("INVALID_SOURCE_RESULT", "Stable evaluation id required", 422)
    rows = list({str(row["id"]): row for row in rows}.values())
    if len(rows) < metric.minimum_samples:
        raise HarnessError("INSUFFICIENT_EVIDENCE", "Insufficient distinct sample size", 422)
    versions = {row.get("target_version") for row in rows}
    if len(versions) != 1 or None in versions:
        raise HarnessError("INCOMPATIBLE_VERSION", "One known target version required", 422)
    values = [row.get(metric.field) for row in rows]
    if any(
        isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
        for v in values
    ):
        raise HarnessError("INVALID_SOURCE_RESULT", "Metric values must be finite numbers", 422)
    if metric.aggregation == "rate" and any(v not in (0, 1) for v in values):
        raise HarnessError("INVALID_SOURCE_RESULT", "Rate inputs must be zero or one", 422)
    value = sum(values) if metric.aggregation == "sum" else sum(values) / len(values)
    return {
        "target_id": target_id,
        "target_version": next(iter(versions)),
        "metric_version": metric.version,
        "cohort": metric.cohort,
        "value": value,
        "unit": metric.unit,
        "sample_size": len(rows),
        "baseline": metric.baseline,
        "direction": metric.direction,
        "actionable": value < metric.threshold
        if metric.direction == "higher"
        else value > metric.threshold,
        "source_record_ids": [str(row["id"]) for row in rows],
        "labels": [],
    }

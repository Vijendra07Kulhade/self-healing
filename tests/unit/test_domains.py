import pytest

from self_healing.configuration import Metric
from self_healing.domains.customer_quality import evaluate
from self_healing.domains.log_analysis import fingerprint
from self_healing.models import HarnessError


def test_fingerprint_removes_only_declared_volatile_values():
    scope = {"target_id": "agent", "service": "api", "environment": "prod"}
    first = {"exception": "Timeout", "message": "upstream /checkout request_id=abc-123"}
    second = {**first, "message": "upstream /checkout request_id=def-456"}
    assert fingerprint(first, scope) == fingerprint(second, scope)
    assert fingerprint(first, scope) != fingerprint(
        {**first, "message": "upstream /payment request_id=abc-123"}, scope
    )
    assert fingerprint(first, scope) != fingerprint(first, {**scope, "environment": "staging"})


def test_fingerprint_requires_known_scope():
    with pytest.raises(HarnessError, match="scope"):
        fingerprint({"message": "failure"}, {"target_id": "agent"})


def metric(**values):
    return Metric(
        version="v1",
        field="score",
        aggregation="mean",
        direction="higher",
        unit="points",
        minimum_samples=2,
        baseline=90,
        threshold=80,
        cohort="support",
        **values,
    )


def test_quality_score_uses_configured_metric_and_does_not_claim_cause():
    rows = [
        {"id": "a", "score": 60, "cohort": "support", "target_version": "v1"},
        {"id": "b", "score": 80, "cohort": "support", "target_version": "v1"},
    ]
    result = evaluate(rows, metric(), "agent")
    assert result["value"] == 70
    assert result["actionable"] is True
    assert result["labels"] == []


def test_quality_rejects_incompatible_cohorts_or_samples():
    with pytest.raises(HarnessError, match="sample"):
        evaluate([{"id": "a", "score": 1}], metric(), "agent")
    with pytest.raises(HarnessError, match="cohort"):
        evaluate([{"id": "a", "score": 1, "cohort": "other"}] * 2, metric(), "agent")

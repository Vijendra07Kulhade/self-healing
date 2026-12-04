"""Conservative deterministic log signatures and diagnostic domain instructions."""

import re

from self_healing.models import HarnessError

INSTRUCTIONS = """Investigate the target's logs by collecting evidence through the configured tools.
Do not ask the caller to collect logs. Ask for missing service/environment/time context.
Separate observed symptoms from probable causes. Use evidence references in every hypothesis.
Allowed contributing labels: code_defect, configuration_defect, dependency_failure,
infrastructure_failure, capacity_or_load, authentication_or_authorization, deployment_failure,
architecture_limitation, security_incident, model_defect. Multiple labels are allowed.
model_defect concerns the diagnosed system's AI/ML model, not this harness's reasoning.
Return insufficient_evidence with empty hypotheses when causes are unsupported.
Never claim confirmation without a configured deterministic confirmation rule.
Use the incident-manager specialist for persistence and handoff; do not modify target code."""


def fingerprint(event: dict, scope: dict) -> dict:
    required = ("target_id", "service", "environment")
    if any(not scope.get(key) for key in required):
        raise HarnessError(
            "MISSING_CONTEXT", "Known target/service/environment scope required", 422
        )
    message = str(event.get("message", ""))
    message = re.sub(r"\b(?:request_id|trace_id|correlation_id)=[\w-]+", "request_id=<id>", message)
    message = re.sub(r"\b\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z\b", "<time>", message)
    return {
        "domain": "log-analysis",
        "rule_version": "1",
        "scope": {key: scope[key] for key in required},
        "exception": event.get("exception"),
        "code": event.get("code"),
        "message": message,
        "frames": event.get("frames", [])[:10],
    }

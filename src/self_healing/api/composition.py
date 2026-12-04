"""Bind the generic runtime to domain tools and PostgreSQL record operations."""

import json
import os
from dataclasses import dataclass

from langchain.tools import ToolRuntime
from langchain_core.tools import tool

from self_healing.capabilities import ArtifactStore
from self_healing.configuration import Settings
from self_healing.configuration.database import Database
from self_healing.domains.customer_quality import INSTRUCTIONS as QUALITY_INSTRUCTIONS
from self_healing.domains.customer_quality import evaluate
from self_healing.domains.log_analysis import INSTRUCTIONS as LOG_INSTRUCTIONS
from self_healing.domains.log_analysis import fingerprint
from self_healing.incidents import IncidentStore, MutationContext
from self_healing.models import Finding, HarnessError, Hypothesis, Label, digest
from self_healing.runtime import AgentRuntime, DomainDefinition
from self_healing.sessions import SessionStore
from self_healing.triggers import TriggerIngress

MANAGER_INSTRUCTIONS = """Manage incidents through the supplied record tools.
Resolve evidence references before registering occurrences; do not invent causes or timestamps.
Creation registers deterministic fingerprints and creates eligible coding work atomically.
Return actual record/work ids from tool results. No target-agent code edits or remediation.
If scope is missing, ask the user for it; do not ask for manual log collection.
Do not claim that coding work was delivered merely because a work record exists."""


def record_tools(sessions, records, lease, caps):
    @tool
    async def lookup_incidents() -> dict:
        """Read scoped incident history without an additional LLM or unscoped database query."""
        return await records.list_records(lease["scope"], "incident")

    @tool
    async def register_incident(
        evidence_ref: str,
        symptom: str,
        labels: list[Label],
        explanation: str,
        desired_outcome: str,
        runtime: ToolRuntime,
    ) -> dict:
        """Persist a probable incident from collected evidence and request eligible coding work."""
        observed = await caps.evidence(evidence_ref)
        inputs = lease["data"].get("inputs", {})
        scope = {
            key: observed.get(key) or inputs.get(key)
            for key in ("target_id", "service", "environment")
        }
        signature = fingerprint(observed, scope)
        event = {key: value for key, value in observed.items() if key != "evidence_ref"}
        event["target_id"] = scope["target_id"]
        if not event.get("event_time"):
            raise HarnessError("MISSING_CONTEXT", "Source event time is required", 422)
        finding = Finding(
            finding_id=digest([lease["id"], runtime.tool_call_id]),
            target_id=scope["target_id"],
            symptom=symptom,
            diagnostic_status="hypothesis",
            evidence_refs=[evidence_ref],
            hypotheses=[
                Hypothesis(
                    rank=1, summary=explanation, labels=labels, supporting_evidence=[evidence_ref]
                )
            ],
            desired_outcome=desired_outcome,
        )

        async def authorize(conn):
            await sessions.guard(conn, lease)

        context = MutationContext(
            lease["actor"], lease["scope"], f"{lease['id']}:{runtime.tool_call_id}", authorize
        )
        return await records.register(event, signature, finding.model_dump(), context)

    return [lookup_incidents, register_incident]


def quality_tools(settings, sessions, records, lease, caps):
    @tool
    async def evaluate_quality(artifact_id: str, metric_id: str) -> dict:
        """Calculate the configured quality metric over collected curated evidence."""
        selected = lease["data"].get("inputs", {}).get("metric_id")
        if selected and selected != metric_id:
            raise HarnessError("ACCESS_DENIED", "Metric does not match selected workflow", 403)
        metric = settings.metrics.get(metric_id)
        if metric is None:
            raise HarnessError("MISSING_CONTEXT", "Quality metric is not configured", 422)
        content, _ = await caps.artifacts.read(lease["session_id"], lease["scope"], artifact_id)
        stored = json.loads(content)
        if not stored.get("complete"):
            raise HarnessError("INSUFFICIENT_EVIDENCE", "Curated result was truncated", 422)
        target = lease["data"].get("inputs", {}).get("target_id")
        if not target:
            raise HarnessError("MISSING_CONTEXT", "Target agent is required", 422)
        result = evaluate(stored["rows"], metric, target)
        return {**result, "metric_id": metric_id, "artifact_id": artifact_id}

    return [evaluate_quality, *record_tools(sessions, records, lease, caps)]


@dataclass
class Services:
    settings: Settings
    db: Database
    sessions: SessionStore
    records: IncidentStore
    ingress: TriggerIngress
    runtime: AgentRuntime
    artifacts: ArtifactStore


def compose(settings, database, model=None):
    sessions = SessionStore(database, settings.lease_seconds)
    secret = os.environ.get("HARNESS_CLAIM_SECRET")
    records = IncidentStore(database, settings.handoff, secret.encode() if secret else None)

    async def read_effects(lease):
        return await records.effects(lease["id"], lease["scope"])

    definitions = {
        "log-analysis": DomainDefinition(
            "log-analysis",
            LOG_INSTRUCTIONS,
            tool_factory=lambda lease, caps: record_tools(sessions, records, lease, caps),
            manager_instructions=MANAGER_INSTRUCTIONS,
            effect_reader=read_effects,
        ),
        "customer-quality": DomainDefinition(
            "customer-quality",
            QUALITY_INSTRUCTIONS,
            tool_factory=lambda lease, caps: quality_tools(
                settings, sessions, records, lease, caps
            ),
            manager_instructions=MANAGER_INSTRUCTIONS,
            effect_reader=read_effects,
        ),
    }
    return Services(
        settings,
        database,
        sessions,
        records,
        TriggerIngress(settings, sessions),
        AgentRuntime(settings, sessions, definitions, model=model),
        ArtifactStore(database, settings.artifact_root, settings.max_artifact_bytes),
    )

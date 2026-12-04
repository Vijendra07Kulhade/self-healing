"""Shared typed values; trusted authority is supplied separately by application code."""

import hashlib
import json
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class HarnessError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TriggerRequest(Model):
    prompt: str | None = Field(default=None, min_length=1, max_length=32000)
    trigger_id: str | None = None
    session_id: UUID | None = None
    inputs: dict = Field(default_factory=dict)
    artifact_refs: list[UUID] = Field(default_factory=list, max_length=20)
    source_event_id: str | None = Field(default=None, max_length=256)

    @field_validator("prompt")
    @classmethod
    def nonempty(cls, value):
        if value is not None and not value.strip():
            raise ValueError("prompt cannot be blank")
        return value


Label = Literal[
    "code_defect",
    "configuration_defect",
    "dependency_failure",
    "infrastructure_failure",
    "capacity_or_load",
    "authentication_or_authorization",
    "deployment_failure",
    "architecture_limitation",
    "security_incident",
    "model_defect",
]


class Hypothesis(Model):
    rank: int = Field(ge=1)
    summary: str = Field(max_length=4000)
    labels: list[Label] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    contradicting_evidence: list[str] = Field(default_factory=list)


class Finding(Model):
    finding_id: str
    target_id: str
    symptom: str = Field(max_length=4000)
    diagnostic_status: Literal["hypothesis", "confirmed", "insufficient_evidence"]
    evidence_refs: list[str] = Field(default_factory=list)
    hypotheses: list[Hypothesis] = Field(default_factory=list)
    desired_outcome: str | None = Field(default=None, max_length=4000)


class InvestigationResult(Model):
    summary: str = Field(max_length=16000)
    findings: list[Finding] = Field(default_factory=list, max_length=100)
    quality_observations: list[dict] = Field(default_factory=list, max_length=100)
    limitations: list[str] = Field(default_factory=list, max_length=100)


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()

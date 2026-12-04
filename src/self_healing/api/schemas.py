"""Public HTTP projections; internal leases and source configuration stay private."""

from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from self_healing.models import Model


class AdmissionResponse(Model):
    run_id: UUID
    session_id: UUID
    status: str
    status_url: str
    events_url: str


class PendingRequest(Model):
    id: UUID
    kind: str
    data: dict[str, Any]
    version: int
    status: str


class RunView(Model):
    run_id: UUID
    session_id: UUID
    status: str
    version: int
    result: dict[str, Any] | None
    usage: dict[str, int]
    cancellation_requested: bool
    pending_requests: list[PendingRequest]


class SessionCreate(Model):
    trigger_id: str | None = None


class SessionView(Model):
    session_id: UUID
    domain: str
    model: str
    version: int
    runs: list[dict[str, Any]] = Field(default_factory=list)


class UserResponse(Model):
    request_id: UUID
    expected_version: int = Field(ge=1)
    answer: str = Field(min_length=1, max_length=16000)


class ApprovalDecision(Model):
    decision: Literal["approve", "reject"]
    expected_version: int = Field(ge=1)
    operation_hash: str = Field(min_length=1, max_length=128)


class CancellationView(Model):
    run_id: UUID
    status: str
    cancellation_requested: bool


class RecordView(Model):
    id: UUID
    kind: str
    scope: str
    status: str
    version: int
    data: dict[str, Any]
    signature_id: UUID | None
    episode: int | None
    opened_at: str
    resolved_at: str | None
    occurrences: list[dict[str, Any]] = Field(default_factory=list)
    work_refs: list[UUID] = Field(default_factory=list)


class RecordPage(Model):
    items: list[RecordView]
    next_cursor: str | None


class ArtifactView(Model):
    artifact_id: UUID
    session_id: UUID
    content_hash: str
    size: int


class WorkClaimRequest(Model):
    execution_id: str = Field(min_length=1, max_length=256)
    expected_version: int = Field(ge=1)


class WorkClaim(Model):
    work_id: UUID
    claim_id: UUID
    claim_token: str
    version: int


class WorkView(Model):
    id: UUID
    subject_id: UUID
    revision: int
    status: str
    version: int
    data: dict[str, Any]
    execution_id: str | None
    created_at: str


class WorkPage(Model):
    items: list[WorkView]
    next_cursor: str | None

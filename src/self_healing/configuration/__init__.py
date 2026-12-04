"""Validated administrator configuration; loading never contacts integrations."""

import json
import os
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Budget(ConfigModel):
    model_calls: int = Field(default=40, ge=1, le=1000)
    tool_calls: int = Field(default=100, ge=1, le=5000)
    delegations: int = Field(default=8, ge=0, le=100)
    seconds: int = Field(default=600, ge=1, le=86400)


class Principal(ConfigModel):
    token_env: str
    scopes: tuple[str, ...] = Field(min_length=1)
    roles: tuple[str, ...] = ("operator",)


class MCPServer(ConfigModel):
    transport: Literal["stdio", "http"]
    command: str | None = None
    args: tuple[str, ...] = ()
    url: str | None = None
    token_env: str | None = None
    allowed_tools: tuple[str, ...] = ()

    @model_validator(mode="after")
    def transport_settings(self) -> Self:
        if self.transport == "stdio" and not self.command:
            raise ValueError("stdio server requires command")
        if self.transport == "http" and not (self.url or "").startswith(("https://", "http://")):
            raise ValueError("HTTP server requires configured URL")
        return self


class Source(ConfigModel):
    kind: Literal["mcp", "file"]
    path: str | None = None
    server: str | None = None
    tool: str | None = None
    version: str = "1"
    arguments: dict = Field(default_factory=dict)
    parameters_schema: dict = Field(default_factory=lambda: {"type": "object"})
    result_key: str = "events"
    max_rows: int = Field(default=1000, ge=1, le=10000)
    scopes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def required_fields(self) -> Self:
        if self.kind == "file" and not self.path:
            raise ValueError("file source requires path")
        if self.kind == "mcp" and not (self.server and self.tool):
            raise ValueError("MCP source requires server and tool")
        return self


class Trigger(ConfigModel):
    domain: Literal["log-analysis", "customer-quality"]
    version: str = "1"
    prompt: str = "Investigate the supplied objective using the configured sources."
    defaults: dict = Field(default_factory=dict)
    inputs_schema: dict = Field(default_factory=lambda: {"type": "object"})
    sources: tuple[str, ...] = ()
    scopes: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    commands: dict[str, str] = Field(default_factory=dict)


class Metric(ConfigModel):
    version: str
    field: str
    aggregation: Literal["mean", "sum", "rate"]
    direction: Literal["higher", "lower"]
    unit: str
    minimum_samples: int = Field(ge=1)
    baseline: float
    threshold: float
    cohort: str


class Handoff(ConfigModel):
    push_url: str | None = None
    token_env: str | None = None
    pull_enabled: bool = True
    target_mappings: dict[str, str] = Field(default_factory=dict)
    max_attempts: int = Field(default=8, ge=1)
    timeout_seconds: int = Field(default=20, ge=1, le=120)


class Settings(ConfigModel):
    model: str
    database_url_env: str = "HARNESS_DATABASE_URL"
    artifact_root: Path = Path("data/artifacts")
    max_artifact_bytes: int = Field(default=5_000_000, ge=1)
    principals: dict[str, Principal]
    sources: dict[str, Source] = Field(default_factory=dict)
    mcp_servers: dict[str, MCPServer] = Field(default_factory=dict)
    triggers: dict[str, Trigger]
    default_trigger: str
    budget: Budget = Field(default_factory=Budget)
    metrics: dict[str, Metric] = Field(default_factory=dict)
    handoff: Handoff = Field(default_factory=Handoff)
    lease_seconds: int = Field(default=60, ge=2)
    heartbeat_seconds: int = Field(default=10, ge=1)
    poll_seconds: float = Field(default=1, gt=0)
    tool_timeout_seconds: int = Field(default=30, ge=1)
    sandbox_image: str | None = None
    scripts: dict[str, str] = Field(default_factory=dict)
    retention_days: int = Field(default=30, ge=1)

    @model_validator(mode="after")
    def references(self) -> Self:
        if not self.principals:
            raise ValueError("At least one authenticated principal is required")
        if self.heartbeat_seconds >= self.lease_seconds:
            raise ValueError("heartbeat must be shorter than lease")
        if self.default_trigger not in self.triggers:
            raise ValueError("Unknown default trigger")
        for trigger in self.triggers.values():
            if any(source not in self.sources for source in trigger.sources):
                raise ValueError("Unknown source in trigger")
        for source in self.sources.values():
            if source.kind == "mcp":
                server = self.mcp_servers.get(source.server)
                if not server or source.tool not in server.allowed_tools:
                    raise ValueError("Source references unknown or ungranted MCP tool")
        return self


def load_settings(path: Path | str | None = None) -> Settings:
    path = Path(path or os.environ.get("HARNESS_CONFIG", "config/local.json"))
    values = json.loads(path.read_text())
    if os.environ.get("HARNESS_MODEL"):
        values["model"] = os.environ["HARNESS_MODEL"]
    return Settings.model_validate(values)

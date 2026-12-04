"""Bounded configured source execution and server-owned evidence artifacts."""

import asyncio
import hashlib
import json
import os
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import jsonschema
from langchain_mcp_adapters.client import MultiServerMCPClient
from psycopg.types.json import Jsonb

from self_healing.configuration import Source
from self_healing.models import HarnessError, canonical


class ArtifactStore:
    def __init__(self, db, root, maximum):
        self.db, self.root, self.maximum = db, Path(root).resolve(), maximum

    async def put(self, session_id, scope, content, metadata=None, identity=None):
        if len(content) > self.maximum:
            raise HarnessError("PAYLOAD_TOO_LARGE", "Artifact exceeds configured limit", 413)
        sid = str(UUID(str(session_id)))
        aid = str(uuid5(NAMESPACE_URL, f"{sid}:{identity}")) if identity else str(uuid4())
        content_hash = "sha256:" + hashlib.sha256(content).hexdigest()
        path = (self.root / sid / aid).resolve()
        if not path.is_relative_to(self.root):
            raise HarnessError("ACCESS_DENIED", "Invalid artifact location", 403)
        async with self.db.connection() as conn, conn.transaction():
            session = await (
                await conn.execute(
                    "SELECT id FROM execution.sessions WHERE id=%s AND scope=%s",
                    (sid, scope),
                )
            ).fetchone()
            if not session:
                raise HarnessError("NOT_FOUND", "Session unavailable", 404)
            await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (aid,))
            existing = await (
                await conn.execute(
                    "SELECT metadata FROM execution.artifacts WHERE id=%s",
                    (aid,),
                )
            ).fetchone()
            if existing:
                if existing["metadata"]["content_hash"] != content_hash:
                    raise HarnessError("VERSION_CONFLICT", "Artifact key has different contents")
                return existing["metadata"]
            data = {
                **(metadata or {}),
                "artifact_id": aid,
                "content_hash": content_hash,
                "size": len(content),
                "session_id": sid,
            }
            await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
            temp = path.with_suffix(f".{uuid4()}.tmp")
            await asyncio.to_thread(temp.write_bytes, content)
            await asyncio.to_thread(os.replace, temp, path)
            await conn.execute(
                "INSERT INTO execution.artifacts(id,session_id,scope,metadata) VALUES(%s,%s,%s,%s)",
                (aid, sid, scope, Jsonb(data)),
            )
            return data

    async def read(self, session_id, scope, artifact_id):
        sid, aid = str(UUID(str(session_id))), str(UUID(str(artifact_id)))
        async with self.db.connection() as conn:
            row = await (
                await conn.execute(
                    "SELECT metadata FROM execution.artifacts "
                    "WHERE id=%s AND session_id=%s AND scope=%s",
                    (aid, sid, scope),
                )
            ).fetchone()
        if not row:
            raise HarnessError("NOT_FOUND", "Artifact unavailable", 404)
        path = (self.root / sid / aid).resolve()
        if not path.is_relative_to(self.root):
            raise HarnessError("ACCESS_DENIED", "Invalid artifact location", 403)
        content = await asyncio.to_thread(self._bounded_read, path)
        if "sha256:" + hashlib.sha256(content).hexdigest() != row["metadata"]["content_hash"]:
            raise HarnessError("INVALID_ARTIFACT", "Stored evidence hash does not match", 409)
        return content, row["metadata"]

    def _bounded_read(self, path):
        with path.open("rb") as stream:
            content = stream.read(self.maximum + 1)
        if len(content) > self.maximum:
            raise HarnessError("PAYLOAD_TOO_LARGE", "Source exceeds configured limit", 413)
        return content


class Capabilities:
    def __init__(self, settings, sessions, lease):
        self.settings, self.sessions, self.lease = settings, sessions, lease
        self.artifacts = ArtifactStore(
            sessions.db, settings.artifact_root, settings.max_artifact_bytes
        )

    async def collect(self, source_id, parameters):
        lease, settings = self.lease, self.settings
        if source_id not in lease["data"].get("sources", []):
            raise HarnessError("ACCESS_DENIED", "Source is not enabled for this run", 403)
        source = Source.model_validate(
            lease["data"]
            .get("source_configs", {})
            .get(source_id, settings.sources[source_id].model_dump())
        )
        if source.scopes and lease["scope"] not in source.scopes:
            raise HarnessError("ACCESS_DENIED", "Source is not granted to this scope", 403)
        allowed = set(source.parameters_schema.get("properties", {}))
        if set(parameters) - allowed or set(parameters).intersection(source.arguments):
            raise HarnessError("ACCESS_DENIED", "Unapproved source parameters", 403)
        try:
            jsonschema.validate(parameters, source.parameters_schema)
        except jsonschema.ValidationError as exc:
            raise HarnessError("VALIDATION_ERROR", "Invalid source parameters", 422) from exc
        async with self.sessions.db.connection() as conn, conn.transaction():
            await self.sessions.guard(conn, lease)
        try:
            async with asyncio.timeout(settings.tool_timeout_seconds):
                if source.kind == "file":
                    raw = await asyncio.to_thread(self.artifacts._bounded_read, Path(source.path))
                    result = json.loads(raw)
                else:
                    server = settings.mcp_servers[source.server]
                    if source.tool not in server.allowed_tools:
                        raise HarnessError("ACCESS_DENIED", "MCP tool grant changed", 403)
                    if server.transport == "stdio":
                        connection = {
                            "transport": "stdio",
                            "command": server.command,
                            "args": list(server.args),
                            "env": {},
                        }
                    else:
                        headers = {}
                        if server.token_env:
                            token = os.environ.get(server.token_env)
                            if not token:
                                raise HarnessError(
                                    "ACCESS_DENIED", "Source credential unavailable", 403
                                )
                            headers["Authorization"] = f"Bearer {token}"
                        connection = {
                            "transport": "streamable_http",
                            "url": server.url,
                            "headers": headers,
                        }
                    client = MultiServerMCPClient(
                        {source.server: connection}, handle_tool_errors=False
                    )
                    tools = await client.get_tools(server_name=source.server)
                    selected = next((tool for tool in tools if tool.name == source.tool), None)
                    if selected is None:
                        raise HarnessError(
                            "SOURCE_UNAVAILABLE", "Configured MCP tool not found", 503
                        )
                    result = await selected.ainvoke({**source.arguments, **parameters})
                    if isinstance(result, list):
                        texts = [
                            block["text"]
                            for block in result
                            if isinstance(block, dict) and block.get("type") == "text"
                        ]
                        result = json.loads("\n".join(texts))
                    elif isinstance(result, str):
                        result = json.loads(result)
        except HarnessError:
            raise
        except (TimeoutError, OSError) as exc:
            raise HarnessError(
                "SOURCE_UNAVAILABLE", "Source unavailable or timed out", 503
            ) from exc
        except (ValueError, TypeError) as exc:
            raise HarnessError(
                "INVALID_SOURCE_RESULT", "Source returned invalid JSON", 422
            ) from exc
        rows = result.get(source.result_key) if isinstance(result, dict) else None
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise HarnessError("INVALID_SOURCE_RESULT", "Source requires a list of objects", 422)
        truncated = len(rows) > source.max_rows
        rows = rows[: source.max_rows]
        stored = {
            "source_id": source_id,
            "source_version": source.version,
            "parameters": parameters,
            "result_key": source.result_key,
            "rows": rows,
            "complete": not truncated,
        }
        artifact = await self.artifacts.put(
            lease["session_id"],
            lease["scope"],
            canonical(stored).encode(),
            {"source_id": source_id},
        )
        annotated = [
            {**row, "evidence_ref": f"{artifact['artifact_id']}:{i}"} for i, row in enumerate(rows)
        ]
        return {
            "artifact_id": artifact["artifact_id"],
            "complete": not truncated,
            "source_id": source_id,
            source.result_key: annotated,
        }

    async def evidence(self, reference):
        try:
            aid, index = reference.split(":")
            index = int(index)
            if index < 0:
                raise ValueError
            content, _ = await self.artifacts.read(
                self.lease["session_id"], self.lease["scope"], aid
            )
            stored = json.loads(content)
            row = stored["rows"][index]
            return {**row, "source": stored["source_id"], "evidence_ref": reference}
        except (ValueError, IndexError, KeyError, TypeError) as exc:
            raise HarnessError(
                "INVALID_EVIDENCE", "Evidence reference does not resolve", 422
            ) from exc

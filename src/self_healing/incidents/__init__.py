"""Transactional record effects; agent prose never decides uniqueness or authority."""

import hashlib
import hmac
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from psycopg.types.json import Jsonb

from self_healing.models import HarnessError, canonical, digest


def j(value):
    return Jsonb(value, dumps=canonical)


def doc(value):
    return json.loads(canonical(value))


@dataclass(frozen=True)
class MutationContext:
    actor: str
    scope: str
    operation_id: str
    authorize: Callable[..., Awaitable]


class IncidentStore:
    def __init__(self, db, handoff, claim_secret=None):
        self.db, self.handoff = db, handoff
        self.claim_secret = claim_secret

    async def _begin(self, conn, context, payload):
        await context.authorize(conn)
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (f"record:{context.scope}:{context.operation_id}",),
        )
        old = await (
            await conn.execute(
                "SELECT * FROM incident.operations WHERE scope=%s AND operation_id=%s",
                (context.scope, context.operation_id),
            )
        ).fetchone()
        if old and old["payload_hash"] != digest(payload):
            raise HarnessError("VERSION_CONFLICT", "Operation reused with different payload")
        return old["result"] if old else None

    async def _commit(self, conn, context, payload, result, kind):
        await conn.execute(
            "INSERT INTO incident.operations VALUES(%s,%s,%s,%s)",
            (context.scope, context.operation_id, digest(payload), j(result)),
        )
        await conn.execute(
            "INSERT INTO incident.audit_events(scope,actor,record_id,operation_id,kind,data) "
            "VALUES(%s,%s,%s,%s,%s,%s)",
            (
                context.scope,
                context.actor,
                result.get("record_id"),
                context.operation_id,
                kind,
                j(result),
            ),
        )
        return result

    async def register(self, event, signature, finding, context):
        payload = {"event": event, "signature": signature, "finding": finding}
        if not event.get("id") or not event.get("source") or not event.get("event_time"):
            raise HarnessError("MISSING_CONTEXT", "Stable source event identity/time required", 422)
        observed = datetime.fromisoformat(event["event_time"].replace("Z", "+00:00"))
        if observed.tzinfo is None:
            raise HarnessError("VALIDATION_ERROR", "Event time must include timezone", 422)
        async with self.db.connection() as conn, conn.transaction():
            old = await self._begin(conn, context, payload)
            if old:
                return old
            signature_hash = digest(signature)
            await conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                (f"signature:{context.scope}:{signature_hash}",),
            )
            existing = await (
                await conn.execute(
                    "SELECT record_id,evidence FROM incident.occurrences WHERE scope=%s "
                    "AND source=%s AND source_event_id=%s",
                    (context.scope, event["source"], event["id"]),
                )
            ).fetchone()
            if existing:
                if digest(existing["evidence"]) != digest(event):
                    raise HarnessError("VERSION_CONFLICT", "Source event identity changed contents")
                work = await (
                    await conn.execute(
                        "SELECT work_id FROM incident.work_subjects WHERE record_id=%s LIMIT 1",
                        (existing["record_id"],),
                    )
                ).fetchone()
                result = {
                    "record_id": str(existing["record_id"]),
                    "duplicate": True,
                    "work_id": str(work["work_id"]) if work else None,
                }
                return await self._commit(conn, context, payload, result, "duplicate")
            await conn.execute(
                "INSERT INTO incident.signatures(id,scope,digest,canonical) VALUES(%s,%s,%s,%s) "
                "ON CONFLICT(scope,digest) DO NOTHING",
                (str(uuid4()), context.scope, signature_hash, j(signature)),
            )
            sig = await (
                await conn.execute(
                    "SELECT * FROM incident.signatures WHERE scope=%s AND digest=%s FOR UPDATE",
                    (context.scope, signature_hash),
                )
            ).fetchone()
            if sig["canonical"] != signature:
                raise HarnessError("VERSION_CONFLICT", "Signature canonicalization conflict")
            history = await (
                await conn.execute(
                    "SELECT * FROM incident.records WHERE signature_id=%s ORDER BY episode DESC",
                    (sig["id"],),
                )
            ).fetchall()
            record = None
            for candidate in history:
                if candidate["resolved_at"] and observed <= candidate["resolved_at"]:
                    if observed >= candidate["opened_at"]:
                        record = candidate
                        break
                elif candidate["status"] in ("open", "investigating"):
                    record = candidate
                    break
            if not record and history and observed < min(r["opened_at"] for r in history):
                raise HarnessError("REVIEW_REQUIRED", "Historical event episode is ambiguous", 422)
            if not record:
                rid = str(uuid4())
                record = await (
                    await conn.execute(
                        "INSERT INTO incident.records"
                        "(id,scope,kind,signature_id,episode,status,data,opened_at) "
                        "VALUES(%s,%s,'incident',%s,%s,'open',%s,%s) RETURNING *",
                        (
                            rid,
                            context.scope,
                            sig["id"],
                            len(history) + 1,
                            j({"target_id": event.get("target_id"), "findings": [finding]}),
                            observed,
                        ),
                    )
                ).fetchone()
            else:
                data = {
                    **record["data"],
                    "findings": record["data"].get("findings", []) + [finding],
                }
                await conn.execute(
                    "UPDATE incident.records SET data=%s,version=version+1 WHERE id=%s",
                    (j(data), record["id"]),
                )
            await conn.execute(
                "INSERT INTO incident.occurrences VALUES(%s,%s,%s,%s,%s,%s,%s)",
                (
                    str(uuid4()),
                    record["id"],
                    context.scope,
                    event["source"],
                    event["id"],
                    observed,
                    j(event),
                ),
            )
            work_id = await self._work(conn, record, finding)
            result = {"record_id": str(record["id"]), "work_id": work_id, "duplicate": False}
            return await self._commit(conn, context, payload, result, "occurrence")

    async def _work(self, conn, record, finding):
        existing = await (
            await conn.execute(
                "SELECT w.id FROM incident.coding_work w "
                "JOIN incident.work_subjects s ON s.work_id=w.id "
                "JOIN incident.records r ON r.id=s.record_id WHERE w.scope=%s "
                "AND (s.record_id=%s OR (r.signature_id IS NOT NULL AND r.signature_id=%s)) "
                "AND w.status IN ('blocked','pending','claimed','in_progress') "
                "ORDER BY w.created_at LIMIT 1",
                (record["scope"], record["id"], record["signature_id"]),
            )
        ).fetchone()
        if existing:
            work_id = existing["id"]
        else:
            target = record["data"].get("target_id")
            mapping = self.handoff.target_mappings.get(target)
            ready = bool(
                mapping
                and finding.get("desired_outcome")
                and finding.get("evidence_refs")
                and finding.get("diagnostic_status") != "insufficient_evidence"
            )
            work_id = str(uuid4())
            revision = (
                await (
                    await conn.execute(
                        "SELECT coalesce(max(revision),0)+1 AS revision FROM incident.coding_work "
                        "WHERE subject_id=%s",
                        (record["id"],),
                    )
                ).fetchone()
            )["revision"]
            data = {
                "contract_version": "1",
                "target_id": target,
                "target_mapping": mapping,
                "finding": finding,
                "blocking_reasons": [] if ready else ["missing_actionable_context"],
            }
            await conn.execute(
                "INSERT INTO incident.coding_work(id,scope,subject_id,revision,status,data) "
                "VALUES(%s,%s,%s,%s,%s,%s)",
                (
                    work_id,
                    record["scope"],
                    record["id"],
                    revision,
                    "pending" if ready else "blocked",
                    j(data),
                ),
            )
            if ready and self.handoff.push_url:
                await conn.execute(
                    "INSERT INTO incident.outbox(id,work_id) VALUES(%s,%s)", (str(uuid4()), work_id)
                )
        await conn.execute(
            "INSERT INTO incident.work_subjects VALUES(%s,%s) ON CONFLICT DO NOTHING",
            (record["id"], work_id),
        )
        return str(work_id)

    async def get(self, record_id, scope):
        async with self.db.connection() as conn:
            row = await (
                await conn.execute(
                    "SELECT * FROM incident.records WHERE id=%s AND scope=%s",
                    (record_id, scope),
                )
            ).fetchone()
            if not row:
                raise HarnessError("NOT_FOUND", "Record unavailable", 404)
            occurrences = await (
                await conn.execute(
                    "SELECT * FROM incident.occurrences "
                    "WHERE record_id=%s ORDER BY observed_at LIMIT 100",
                    (record_id,),
                )
            ).fetchall()
            work = await (
                await conn.execute(
                    "SELECT work_id FROM incident.work_subjects WHERE record_id=%s",
                    (record_id,),
                )
            ).fetchall()
            return doc(
                {**row, "occurrences": occurrences, "work_refs": [r["work_id"] for r in work]}
            )

    async def list_records(self, scope, kind, after=None, limit=50):
        async with self.db.connection() as conn:
            rows = await (
                await conn.execute(
                    "SELECT * FROM incident.records WHERE scope=%s AND kind=%s "
                    "AND (%s::uuid IS NULL OR id>%s::uuid) ORDER BY id LIMIT %s",
                    (scope, kind, after, after, limit + 1),
                )
            ).fetchall()
            return {
                "items": doc(rows[:limit]),
                "next_cursor": str(rows[limit - 1]["id"]) if len(rows) > limit else None,
            }

    async def effects(self, run_id, scope):
        async with self.db.connection() as conn:
            rows = await (
                await conn.execute(
                    "SELECT DISTINCT a.record_id,s.work_id FROM incident.audit_events a "
                    "LEFT JOIN incident.work_subjects s ON s.record_id=a.record_id "
                    "WHERE a.scope=%s AND a.operation_id LIKE %s",
                    (scope, f"{run_id}:%"),
                )
            ).fetchall()
        return {
            "record_refs": sorted({str(row["record_id"]) for row in rows if row["record_id"]}),
            "work_refs": sorted({str(row["work_id"]) for row in rows if row["work_id"]}),
        }

    def _token(self, claim_id, actor, execution_id):
        if not self.claim_secret:
            raise HarnessError("CAPABILITY_UNAVAILABLE", "Claim secret is not configured", 503)
        return hmac.new(
            self.claim_secret, canonical([claim_id, actor, execution_id]).encode(), hashlib.sha256
        ).hexdigest()

    async def claim_work(self, work_id, scope, actor, execution_id, expected_version):
        async with self.db.connection() as conn, conn.transaction():
            row = await (
                await conn.execute(
                    "SELECT * FROM incident.coding_work WHERE id=%s AND scope=%s FOR UPDATE",
                    (work_id, scope),
                )
            ).fetchone()
            if not row:
                raise HarnessError("NOT_FOUND", "Work unavailable", 404)
            if row["claim_actor"] == actor and row["execution_id"] == execution_id:
                return {
                    "work_id": str(row["id"]),
                    "claim_id": str(row["claim_id"]),
                    "claim_token": self._token(str(row["claim_id"]), actor, execution_id),
                    "version": row["version"],
                }
            if row["status"] != "pending" or row["version"] != expected_version:
                raise HarnessError("VERSION_CONFLICT", "Work is not available for this claim")
            claim_id = str(uuid4())
            token = self._token(claim_id, actor, execution_id)
            await conn.execute(
                "UPDATE incident.coding_work SET status='claimed',claim_id=%s,claim_actor=%s,"
                "execution_id=%s,token_hash=%s,version=version+1 WHERE id=%s",
                (claim_id, actor, execution_id, digest(token), work_id),
            )
            return {
                "work_id": str(work_id),
                "claim_id": claim_id,
                "claim_token": token,
                "version": row["version"] + 1,
            }

    async def work_view(self, scope, work_id=None, after=None, limit=50):
        async with self.db.connection() as conn:
            rows = await (
                await conn.execute(
                    "SELECT id,subject_id,revision,status,version,data,execution_id,created_at "
                    "FROM incident.coding_work WHERE scope=%s "
                    "AND (%s::uuid IS NULL OR id=%s::uuid) "
                    "AND (%s::uuid IS NULL OR id>%s::uuid) ORDER BY id LIMIT %s",
                    (scope, work_id, work_id, after, after, limit + 1),
                )
            ).fetchall()
            if work_id:
                if not rows:
                    raise HarnessError("NOT_FOUND", "Work unavailable", 404)
                return doc(rows[0])
            return {
                "items": doc(rows[:limit]),
                "next_cursor": str(rows[limit - 1]["id"]) if len(rows) > limit else None,
            }

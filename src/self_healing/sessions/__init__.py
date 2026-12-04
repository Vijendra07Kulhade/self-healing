"""PostgreSQL admission, durable run ownership, interaction, and progress."""

import json
from uuid import uuid4

from psycopg.types.json import Jsonb

from self_healing.models import HarnessError, canonical, digest

ACTIVE = ("queued", "running", "waiting_for_input", "waiting_for_approval")


def document(value):
    return json.loads(canonical(value))


def j(value):
    return Jsonb(value, dumps=canonical)


async def lock_identity(conn, identity):
    await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (identity,))


class SessionStore:
    def __init__(self, db, lease_seconds=60):
        self.db, self.lease_seconds = db, lease_seconds

    async def admit(self, request, actor, scope, key):
        identity = digest([actor, scope, "admission", key])
        payload_hash = digest(request)
        async with self.db.connection() as conn, conn.transaction():
            await lock_identity(conn, identity)
            old = await (
                await conn.execute(
                    "SELECT * FROM execution.admissions WHERE identity=%s", (identity,)
                )
            ).fetchone()
            if old:
                if old["payload_hash"] != payload_hash:
                    raise HarnessError("VERSION_CONFLICT", "Key reused with different payload")
                return old["response"]
            source_id = request.get("source_event_id")
            event_key = (
                digest([actor, scope, request["trigger_id"], source_id]) if source_id else None
            )
            if event_key:
                await lock_identity(conn, event_key)
                old = await (
                    await conn.execute(
                        "SELECT * FROM execution.source_events WHERE identity=%s", (event_key,)
                    )
                ).fetchone()
                if old:
                    if old["payload_hash"] != payload_hash:
                        raise HarnessError("VERSION_CONFLICT", "Source event has different payload")
                    return old["response"]
            sid = request.get("session_id") or str(uuid4())
            session = await (
                await conn.execute(
                    "SELECT * FROM execution.sessions WHERE id=%s FOR UPDATE", (sid,)
                )
            ).fetchone()
            if session:
                if session["scope"] != scope:
                    raise HarnessError("NOT_FOUND", "Session unavailable", 404)
                if session["domain"] != request["domain"]:
                    raise HarnessError("VERSION_CONFLICT", "Cannot change session domain")
            elif request.get("session_id"):
                raise HarnessError("NOT_FOUND", "Session unavailable", 404)
            else:
                await conn.execute(
                    "INSERT INTO execution.sessions(id,scope,actor,domain,model,thread_id) "
                    "VALUES(%s,%s,%s,%s,%s,%s)",
                    (sid, scope, actor, request["domain"], request.get("model", "test"), sid),
                )
            active = await (
                await conn.execute(
                    "SELECT id FROM execution.runs WHERE session_id=%s AND status=ANY(%s)",
                    (sid, list(ACTIVE)),
                )
            ).fetchone()
            if active:
                raise HarnessError("VERSION_CONFLICT", "Session already has an active run")
            rid = str(uuid4())
            await conn.execute(
                "INSERT INTO execution.runs(id,session_id,scope,actor,status,data) "
                "VALUES(%s,%s,%s,%s,'queued',%s)",
                (rid, sid, scope, actor, j(request)),
            )
            response = {
                "run_id": rid,
                "session_id": str(sid),
                "status": "queued",
                "status_url": f"/v1/runs/{rid}",
                "events_url": f"/v1/runs/{rid}/events",
            }
            await conn.execute(
                "INSERT INTO execution.admissions VALUES(%s,%s,%s,now())",
                (identity, payload_hash, j(response)),
            )
            if event_key:
                await conn.execute(
                    "INSERT INTO execution.source_events VALUES(%s,%s,%s)",
                    (event_key, payload_hash, j(response)),
                )
            await self._event(conn, rid, "queued", response, "admission")
            return response

    async def _event(self, conn, run_id, kind, data, producer_id):
        await conn.execute(
            "INSERT INTO execution.events(run_id,kind,data,producer_id) VALUES(%s,%s,%s,%s) "
            "ON CONFLICT(run_id,producer_id) DO NOTHING",
            (run_id, kind, j(data), producer_id),
        )

    async def claim(self, worker):
        async with self.db.connection() as conn, conn.transaction():
            row = await (
                await conn.execute(
                    "SELECT * FROM execution.runs WHERE status='queued' OR "
                    "(status='running' AND lease_expires<now()) ORDER BY created_at "
                    "FOR UPDATE SKIP LOCKED LIMIT 1"
                )
            ).fetchone()
            if not row:
                return None
            row = await (
                await conn.execute(
                    "UPDATE execution.runs SET status='running',worker=%s,generation=generation+1,"
                    "lease_expires=now()+%s*interval '1 second',tick_at=now(),version=version+1 "
                    "WHERE id=%s RETURNING *",
                    (worker, self.lease_seconds, row["id"]),
                )
            ).fetchone()
            return document(row)

    async def guard(self, conn, lease):
        row = await (
            await conn.execute(
                "SELECT * FROM execution.runs WHERE id=%s AND generation=%s AND worker=%s "
                "AND status='running' AND lease_expires>now() FOR UPDATE",
                (lease["id"], lease["generation"], lease["worker"]),
            )
        ).fetchone()
        if not row:
            raise HarnessError("LEASE_LOST", "Worker ownership is no longer valid")
        if row["cancellation"]:
            raise HarnessError("CANCELLED", "Run cancellation requested")
        return row

    async def heartbeat(self, lease):
        async with self.db.connection() as conn, conn.transaction():
            await self.guard(conn, lease)
            await conn.execute(
                "UPDATE execution.runs SET lease_expires=now()+%s*interval '1 second',"
                "active_seconds=active_seconds+extract(epoch FROM now()-tick_at),tick_at=now() "
                "WHERE id=%s",
                (self.lease_seconds, lease["id"]),
            )

    async def reserve(self, lease, kind, limit):
        async with self.db.connection() as conn, conn.transaction():
            row = await self.guard(conn, lease)
            used = row["usage"].get(kind, 0)
            if used >= limit:
                raise HarnessError("BUDGET_EXHAUSTED", "Execution budget exhausted")
            usage = {**row["usage"], kind: used + 1}
            await conn.execute(
                "UPDATE execution.runs SET usage=%s WHERE id=%s", (j(usage), lease["id"])
            )

    async def event(self, lease, kind, data, producer_id=None):
        async with self.db.connection() as conn, conn.transaction():
            await self.guard(conn, lease)
            await self._event(conn, lease["id"], kind, data, producer_id or str(uuid4()))

    async def finish(self, lease, status, result):
        async with self.db.connection() as conn, conn.transaction():
            if status == "cancelled":
                await conn.execute(
                    "UPDATE execution.runs SET cancellation=false WHERE id=%s AND generation=%s",
                    (lease["id"], lease["generation"]),
                )
            await self.guard(conn, lease)
            await conn.execute(
                "UPDATE execution.runs SET status=%s,result=%s,version=version+1,"
                "active_seconds=active_seconds+extract(epoch FROM now()-tick_at),"
                "lease_expires=NULL,tick_at=NULL,updated_at=now() WHERE id=%s",
                (status, j(result), lease["id"]),
            )
            await self._event(conn, lease["id"], status, result, f"terminal:{status}")

    async def get(self, run_id, scope):
        async with self.db.connection() as conn:
            row = await (
                await conn.execute(
                    "SELECT * FROM execution.runs WHERE id=%s AND scope=%s", (run_id, scope)
                )
            ).fetchone()
            if not row:
                raise HarnessError("NOT_FOUND", "Run unavailable", 404)
            pending = await (
                await conn.execute(
                    "SELECT id,kind,data,version,status FROM execution.requests WHERE run_id=%s "
                    "AND status='pending' ORDER BY created_at",
                    (run_id,),
                )
            ).fetchall()
            return document({**row, "pending_requests": pending})

    async def events(self, run_id, scope, after=0):
        await self.get(run_id, scope)
        async with self.db.connection() as conn:
            rows = await (
                await conn.execute(
                    "SELECT seq,kind,data,created_at FROM execution.events WHERE run_id=%s "
                    "AND seq>%s ORDER BY seq LIMIT 100",
                    (run_id, after),
                )
            ).fetchall()
            return document(rows)

    async def pause(self, lease, kind, payload, interrupt_id):
        from uuid import NAMESPACE_URL, uuid5

        request_id = str(uuid5(NAMESPACE_URL, f"{lease['id']}:{interrupt_id}"))
        data = {**payload, "interrupt_id": interrupt_id}
        async with self.db.connection() as conn, conn.transaction():
            await self.guard(conn, lease)
            await conn.execute(
                "INSERT INTO execution.requests(id,run_id,kind,data) VALUES(%s,%s,%s,%s) "
                "ON CONFLICT(id) DO NOTHING",
                (request_id, lease["id"], kind, j(data)),
            )
            status = "waiting_for_approval" if kind == "approval" else "waiting_for_input"
            await conn.execute(
                "UPDATE execution.runs SET status=%s,version=version+1,lease_expires=NULL,"
                "active_seconds=active_seconds+extract(epoch FROM now()-tick_at),tick_at=NULL "
                "WHERE id=%s",
                (status, lease["id"]),
            )
            result = {"id": request_id, "kind": kind, "version": 1, "data": data}
            await self._event(conn, lease["id"], status, result, f"pending:{request_id}")
            return result

    async def respond(self, run_id, request_id, version, answer, actor, scope, key):
        identity = digest([actor, scope, run_id, request_id, key])
        payload_hash = digest([version, answer])
        async with self.db.connection() as conn, conn.transaction():
            await lock_identity(conn, identity)
            old = await (
                await conn.execute(
                    "SELECT * FROM execution.admissions WHERE identity=%s",
                    (identity,),
                )
            ).fetchone()
            if old:
                if old["payload_hash"] != payload_hash:
                    raise HarnessError("VERSION_CONFLICT", "Response key has different contents")
                return old["response"]
            run = await (
                await conn.execute(
                    "SELECT * FROM execution.runs WHERE id=%s AND scope=%s FOR UPDATE",
                    (run_id, scope),
                )
            ).fetchone()
            if not run:
                raise HarnessError("NOT_FOUND", "Run unavailable", 404)
            pending = await (
                await conn.execute(
                    "SELECT * FROM execution.requests WHERE id=%s AND run_id=%s FOR UPDATE",
                    (request_id, run_id),
                )
            ).fetchone()
            if not pending or pending["version"] != version or pending["status"] != "pending":
                raise HarnessError("VERSION_CONFLICT", "Pending request version is stale")
            if run["status"] not in ("waiting_for_input", "waiting_for_approval"):
                raise HarnessError("VERSION_CONFLICT", "Run is not waiting for this response")
            if pending["kind"] == "approval" and (
                not isinstance(answer, dict)
                or answer.get("operation_hash") != pending["data"].get("operation_hash")
                or answer.get("decision") not in ("approve", "reject")
            ):
                raise HarnessError(
                    "VERSION_CONFLICT", "Approval does not match requested operation"
                )
            await conn.execute(
                "UPDATE execution.requests SET answer=%s,decided_by=%s,status='responded',"
                "version=version+1 WHERE id=%s",
                (j(answer), actor, request_id),
            )
            resume = {"interrupt_id": pending["data"]["interrupt_id"], "answer": answer}
            await conn.execute(
                "UPDATE execution.runs SET status='queued',resume_data=%s,"
                "version=version+1 WHERE id=%s",
                (j(resume), run_id),
            )
            result = {"run_id": str(run_id), "status": "queued"}
            await conn.execute(
                "INSERT INTO execution.admissions VALUES(%s,%s,%s,now())",
                (identity, payload_hash, j(result)),
            )
            return result

    async def consume_approval(self, conn, lease, operation_hash, operation_id):
        await self.guard(conn, lease)
        row = await (
            await conn.execute(
                "SELECT * FROM execution.requests WHERE run_id=%s AND kind='approval' "
                "AND data->>'operation_hash'=%s AND status IN ('responded','consumed') FOR UPDATE",
                (lease["id"], operation_hash),
            )
        ).fetchone()
        if (
            not row
            or row["answer"].get("decision") != "approve"
            or row["data"].get("consumed_by", operation_id) != operation_id
        ):
            raise HarnessError("APPROVAL_REQUIRED", "Specific user approval required", 403)
        await conn.execute(
            "UPDATE execution.requests SET status='consumed',data=%s WHERE id=%s",
            (j({**row["data"], "consumed_by": operation_id}), row["id"]),
        )

    async def cancel(self, run_id, scope):
        async with self.db.connection() as conn, conn.transaction():
            run = await (
                await conn.execute(
                    "SELECT * FROM execution.runs WHERE id=%s AND scope=%s FOR UPDATE",
                    (run_id, scope),
                )
            ).fetchone()
            if not run:
                raise HarnessError("NOT_FOUND", "Run unavailable", 404)
            status = run["status"]
            if status in ("queued", "waiting_for_input", "waiting_for_approval"):
                status = "cancelled"
                await conn.execute(
                    "UPDATE execution.requests SET status='cancelled' "
                    "WHERE run_id=%s AND status='pending'",
                    (run_id,),
                )
            await conn.execute(
                "UPDATE execution.runs SET cancellation=true,status=%s WHERE id=%s",
                (status, run_id),
            )
            return {"run_id": str(run_id), "status": status, "cancellation_requested": True}

    async def session(self, session_id, scope):
        async with self.db.connection() as conn:
            row = await (
                await conn.execute(
                    "SELECT * FROM execution.sessions WHERE id=%s AND scope=%s",
                    (session_id, scope),
                )
            ).fetchone()
            if not row:
                raise HarnessError("NOT_FOUND", "Session unavailable", 404)
            runs = await (
                await conn.execute(
                    "SELECT id,status FROM execution.runs WHERE session_id=%s "
                    "ORDER BY created_at DESC LIMIT 100",
                    (session_id,),
                )
            ).fetchall()
            return document({**row, "runs": runs})

    async def create_session(self, actor, scope, domain, model, key):
        identity = digest([actor, scope, "session", key])
        payload_hash = digest([domain, model])
        async with self.db.connection() as conn, conn.transaction():
            await lock_identity(conn, identity)
            old = await (
                await conn.execute(
                    "SELECT * FROM execution.admissions WHERE identity=%s",
                    (identity,),
                )
            ).fetchone()
            if old:
                if old["payload_hash"] != payload_hash:
                    raise HarnessError("VERSION_CONFLICT", "Session key has different contents")
                return old["response"]
            sid = str(uuid4())
            await conn.execute(
                "INSERT INTO execution.sessions(id,scope,actor,domain,model,thread_id) "
                "VALUES(%s,%s,%s,%s,%s,%s)",
                (sid, scope, actor, domain, model, sid),
            )
            result = {"session_id": sid, "domain": domain, "model": model, "version": 1}
            await conn.execute(
                "INSERT INTO execution.admissions VALUES(%s,%s,%s,now())",
                (identity, payload_hash, j(result)),
            )
            return result

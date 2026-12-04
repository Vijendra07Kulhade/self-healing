"""FastAPI entry point: prompt admission wakes durable agent work."""

import argparse
import asyncio
import hmac
import logging
import os
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, File, Header, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse

from self_healing.api.composition import compose
from self_healing.api.schemas import (
    AdmissionResponse,
    ApprovalDecision,
    ArtifactView,
    CancellationView,
    RecordPage,
    RecordView,
    RunView,
    SessionCreate,
    SessionView,
    UserResponse,
    WorkClaim,
    WorkClaimRequest,
    WorkPage,
    WorkView,
)
from self_healing.configuration import load_settings
from self_healing.configuration.database import Database
from self_healing.models import HarnessError, TriggerRequest, canonical

logger = logging.getLogger(__name__)
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]


@dataclass(frozen=True)
class Caller:
    name: str
    scope: str
    roles: tuple[str, ...]


def public_run(row):
    return RunView(
        run_id=row["id"],
        session_id=row["session_id"],
        status=row["status"],
        version=row["version"],
        result=row["result"],
        usage=row["usage"],
        cancellation_requested=row["cancellation"],
        pending_requests=row["pending_requests"],
    )


def create_app(settings=None, *, database=None, model=None):
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app):
        configured_tokens = [os.environ.get(p.token_env) for p in settings.principals.values()]
        active_tokens = [value for value in configured_tokens if value]
        if not active_tokens or len(set(active_tokens)) != len(active_tokens):
            raise RuntimeError("Configure at least one unique API principal token")
        async with AsyncExitStack() as stack:
            db = database
            if db is None:
                dsn = os.environ.get(settings.database_url_env)
                if not dsn:
                    raise RuntimeError(f"Set {settings.database_url_env} before starting the API")
                db = await stack.enter_async_context(Database(dsn))
            await db.migrate()
            app.state.services = compose(settings, db, model=model)
            yield

    app = FastAPI(title="Self-healing agent harness", version="0.1.0", lifespan=lifespan)

    async def authorize(
        authorization: Annotated[str | None, Header()] = None,
        requested_scope: Annotated[str | None, Header(alias="X-Harness-Scope")] = None,
    ):
        scheme, _, supplied = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not supplied:
            raise HarnessError("UNAUTHENTICATED", "Bearer authentication required", 401)
        selected = None
        for name, principal in settings.principals.items():
            configured = os.environ.get(principal.token_env)
            if configured and hmac.compare_digest(supplied, configured):
                selected = (name, principal)
        if selected is None:
            raise HarnessError("UNAUTHENTICATED", "Invalid bearer credential", 401)
        name, principal = selected
        scope = requested_scope or (principal.scopes[0] if len(principal.scopes) == 1 else None)
        if scope not in principal.scopes:
            raise HarnessError("ACCESS_DENIED", "Select an authorized X-Harness-Scope", 403)
        return Caller(name, scope, principal.roles)

    Authorized = Annotated[Caller, Depends(authorize)]

    @app.middleware("http")
    async def request_context(request, call_next):
        request.state.request_id = str(uuid4())
        length = request.headers.get("content-length")
        try:
            oversized = length is not None and int(length) > settings.max_artifact_bytes + 65536
        except ValueError:
            return JSONResponse(
                {
                    "error": {
                        "code": "VALIDATION_ERROR",
                        "message": "Invalid Content-Length",
                        "details": None,
                        "request_id": request.state.request_id,
                    }
                },
                status_code=422,
            )
        if oversized:
            return JSONResponse(
                {
                    "error": {
                        "code": "PAYLOAD_TOO_LARGE",
                        "message": "Request exceeds configured limit",
                        "details": None,
                        "request_id": request.state.request_id,
                    }
                },
                status_code=413,
            )
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(HarnessError)
    async def business_error(request: Request, exc: HarnessError):
        return JSONResponse(
            {
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": None,
                    "request_id": request.state.request_id,
                }
            },
            status_code=exc.status,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        details = [
            {"location": list(error["loc"]), "type": error["type"]} for error in exc.errors()
        ]
        return JSONResponse(
            {
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Invalid request",
                    "details": details,
                    "request_id": request.state.request_id,
                }
            },
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        request_id = getattr(request.state, "request_id", str(uuid4()))
        logger.error("Unhandled API failure", extra={"request_id": request_id})
        return JSONResponse(
            {
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "Request could not be completed",
                    "details": None,
                    "request_id": request_id,
                }
            },
            status_code=500,
        )

    @app.get("/healthz")
    async def health():
        return {"status": "ok"}

    @app.post("/v1/triggers", status_code=202, response_model=AdmissionResponse)
    async def trigger(body: TriggerRequest, caller: Authorized, key: Key):
        return await app.state.services.ingress.submit(body, caller.name, caller.scope, key)

    @app.post("/v1/sessions", status_code=201, response_model=SessionView)
    async def new_session(body: SessionCreate, caller: Authorized, key: Key):
        preset = settings.triggers.get(body.trigger_id or settings.default_trigger)
        if not preset or (preset.scopes and caller.scope not in preset.scopes):
            raise HarnessError("NOT_FOUND", "Trigger unavailable", 404)
        return await app.state.services.sessions.create_session(
            caller.name, caller.scope, preset.domain, settings.model, key
        )

    @app.get("/v1/sessions/{session_id}", response_model=SessionView)
    async def get_session(session_id: UUID, caller: Authorized):
        row = await app.state.services.sessions.session(str(session_id), caller.scope)
        return {
            "session_id": row["id"],
            "domain": row["domain"],
            "model": row["model"],
            "version": row["version"],
            "runs": row["runs"],
        }

    @app.post("/v1/sessions/{session_id}/runs", status_code=202, response_model=AdmissionResponse)
    async def turn(session_id: UUID, body: TriggerRequest, caller: Authorized, key: Key):
        if body.session_id and body.session_id != session_id:
            raise HarnessError("VERSION_CONFLICT", "Session ids do not match")
        return await app.state.services.ingress.submit(
            body.model_copy(update={"session_id": session_id}), caller.name, caller.scope, key
        )

    @app.get("/v1/runs/{run_id}", response_model=RunView)
    async def get_run(run_id: UUID, caller: Authorized):
        return public_run(await app.state.services.sessions.get(str(run_id), caller.scope))

    @app.post("/v1/runs/{run_id}/responses", status_code=202, response_model=RunView)
    async def respond(run_id: UUID, body: UserResponse, caller: Authorized, key: Key):
        view = await app.state.services.sessions.get(str(run_id), caller.scope)
        pending = next(
            (p for p in view["pending_requests"] if p["id"] == str(body.request_id)), None
        )
        if pending and pending["kind"] == "approval":
            raise HarnessError("ACCESS_DENIED", "Use the approval decision endpoint", 403)
        await app.state.services.sessions.respond(
            str(run_id),
            str(body.request_id),
            body.expected_version,
            body.answer,
            caller.name,
            caller.scope,
            key,
        )
        return await get_run(run_id, caller)

    @app.post(
        "/v1/runs/{run_id}/approvals/{approval_id}/decisions",
        status_code=202,
        response_model=RunView,
    )
    async def decide(
        run_id: UUID, approval_id: UUID, body: ApprovalDecision, caller: Authorized, key: Key
    ):
        if "approver" not in caller.roles:
            raise HarnessError("ACCESS_DENIED", "Approval role required", 403)
        await app.state.services.sessions.respond(
            str(run_id),
            str(approval_id),
            body.expected_version,
            {"decision": body.decision, "operation_hash": body.operation_hash},
            caller.name,
            caller.scope,
            key,
        )
        return await get_run(run_id, caller)

    @app.post("/v1/runs/{run_id}/cancellation", status_code=202, response_model=CancellationView)
    async def cancel(run_id: UUID, caller: Authorized):
        return await app.state.services.sessions.cancel(str(run_id), caller.scope)

    @app.get("/v1/runs/{run_id}/events")
    async def events(run_id: UUID, request: Request, caller: Authorized, after: int = 0):
        await app.state.services.sessions.get(str(run_id), caller.scope)
        cursor = request.headers.get("last-event-id", str(after))
        if not cursor.isdigit():
            raise HarnessError("VALIDATION_ERROR", "Invalid event cursor", 422)

        async def stream():
            sequence = int(cursor)
            while not await request.is_disconnected():
                rows = await app.state.services.sessions.events(str(run_id), caller.scope, sequence)
                for row in rows:
                    sequence = row["seq"]
                    yield f"id: {sequence}\nevent: {row['kind']}\ndata: {canonical(row)}\n\n"
                current = await app.state.services.sessions.get(str(run_id), caller.scope)
                if current["status"] in ("completed", "failed", "cancelled", "budget_exhausted"):
                    if not rows:
                        break
                if not rows:
                    yield ": heartbeat\n\n"
                    await asyncio.sleep(settings.poll_seconds)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/v1/sessions/{session_id}/artifacts", status_code=201, response_model=ArtifactView)
    async def upload(
        session_id: UUID, caller: Authorized, key: Key, file: Annotated[UploadFile, File()]
    ):
        content = await file.read(settings.max_artifact_bytes + 1)
        stored = await app.state.services.artifacts.put(
            str(session_id),
            caller.scope,
            content,
            {"media_type": file.content_type},
            identity=f"upload:{caller.name}:{key}",
        )
        return ArtifactView.model_validate({k: stored[k] for k in ArtifactView.model_fields})

    @app.get("/v1/sessions/{session_id}/artifacts/{artifact_id}")
    async def artifact(session_id: UUID, artifact_id: UUID, caller: Authorized):
        content, metadata = await app.state.services.artifacts.read(
            str(session_id), caller.scope, str(artifact_id)
        )
        return Response(
            content,
            media_type="application/octet-stream",
            headers={"Content-Disposition": f'attachment; filename="{artifact_id}"'},
        )

    @app.get("/v1/incidents", response_model=RecordPage)
    async def incidents(caller: Authorized, after: UUID | None = None, limit: int = 50):
        return await record_list(caller, "incident", after, limit)

    @app.get("/v1/defects", response_model=RecordPage)
    async def defects(caller: Authorized, after: UUID | None = None, limit: int = 50):
        return await record_list(caller, "defect", after, limit)

    async def record_list(caller, kind, after, limit):
        if not 1 <= limit <= 100:
            raise HarnessError("VALIDATION_ERROR", "limit must be between 1 and 100", 422)
        return await app.state.services.records.list_records(
            caller.scope, kind, str(after) if after else None, limit
        )

    @app.get("/v1/incidents/{record_id}", response_model=RecordView)
    async def incident(record_id: UUID, caller: Authorized):
        return await record_detail(record_id, caller, "incident")

    @app.get("/v1/defects/{record_id}", response_model=RecordView)
    async def defect(record_id: UUID, caller: Authorized):
        return await record_detail(record_id, caller, "defect")

    async def record_detail(record_id, caller, kind):
        row = await app.state.services.records.get(str(record_id), caller.scope)
        if row["kind"] != kind:
            raise HarnessError("NOT_FOUND", "Record unavailable", 404)
        return row

    @app.get("/v1/coding-work", response_model=WorkPage)
    async def work(caller: Authorized, after: UUID | None = None, limit: int = 50):
        if not 1 <= limit <= 100:
            raise HarnessError("VALIDATION_ERROR", "limit must be between 1 and 100", 422)
        return await app.state.services.records.work_view(
            caller.scope, after=str(after) if after else None, limit=limit
        )

    @app.get("/v1/coding-work/{work_id}", response_model=WorkView)
    async def work_detail(work_id: UUID, caller: Authorized):
        return await app.state.services.records.work_view(caller.scope, str(work_id))

    @app.post("/v1/coding-work/{work_id}/claims", status_code=201, response_model=WorkClaim)
    async def claim(work_id: UUID, body: WorkClaimRequest, caller: Authorized, key: Key):
        return await app.state.services.records.claim_work(
            str(work_id), caller.scope, caller.name, body.execution_id, body.expected_version
        )

    return app


def main():
    import uvicorn

    parser = argparse.ArgumentParser(description="Start the FastAPI agent trigger service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run("self_healing.api.app:create_app", factory=True, host=args.host, port=args.port)


if __name__ == "__main__":
    main()

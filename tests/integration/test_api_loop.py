import json

import httpx
import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from self_healing.api.app import create_app
from self_healing.api.worker import run_once


class InvestigationModel(BaseChatModel):
    """Scripted provider only; the API, worker, graph, tools and database are real."""

    tool_names: tuple[str, ...] = ()

    @property
    def _llm_type(self):
        return "scripted-investigation"

    def bind_tools(self, tools, **kwargs):
        names = tuple(t.name if hasattr(t, "name") else t["function"]["name"] for t in tools)
        return self.model_copy(update={"tool_names": names})

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        observations = [m for m in messages if isinstance(m, ToolMessage)]
        if "task" not in self.tool_names and "register_incident" in self.tool_names:
            if observations:
                response = AIMessage(content=str(observations[-1].content))
            else:
                selected = json.loads(messages[-1].content)
                response = AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "register_incident",
                            "id": "persist-one",
                            "args": {
                                "evidence_ref": selected["evidence_ref"],
                                "symptom": "Unhandled ValueError in checkout",
                                "labels": ["code_defect"],
                                "explanation": "Stack trace identifies failing application code",
                                "desired_outcome": "Handle invalid checkout input",
                            },
                        }
                    ],
                )
        elif not observations:
            response = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "collect_evidence",
                        "id": "collect-one",
                        "args": {"source_id": "logs", "parameters": {}},
                    }
                ],
            )
        elif not any(m.name == "task" for m in observations):
            evidence = json.loads(observations[-1].content)["events"][0]["evidence_ref"]
            response = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "task",
                        "id": "delegate-one",
                        "args": {
                            "subagent_type": "incident-manager",
                            "description": json.dumps({"evidence_ref": evidence}),
                        },
                    }
                ],
            )
        else:
            response = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "InvestigationResult",
                        "id": "final-one",
                        "args": {
                            "summary": "Investigated logs and recorded the probable code defect"
                        },
                    }
                ],
            )
        return ChatResult(generations=[ChatGeneration(message=response)])


class ClarifyingModel(InvestigationModel):
    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        answers = [m for m in messages if isinstance(m, ToolMessage) and m.name == "ask_user"]
        if answers:
            response = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "InvestigationResult",
                        "id": "answered-final",
                        "args": {"summary": f"Resumed with user context: {answers[-1].content}"},
                    }
                ],
            )
        else:
            response = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "ask_user",
                        "id": "scope-question",
                        "args": {"question": "Which customer cohort should I investigate?"},
                    }
                ],
            )
        return ChatResult(generations=[ChatGeneration(message=response)])


class RecoveringModel(InvestigationModel):
    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        collected = [
            m for m in messages if isinstance(m, ToolMessage) and m.name == "collect_evidence"
        ]
        if "task" in self.tool_names and not collected:
            response = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "collect_evidence",
                        "id": "unavailable-source",
                        "args": {"source_id": "unavailable", "parameters": {}},
                    }
                ],
            )
            return ChatResult(generations=[ChatGeneration(message=response)])
        if "task" in self.tool_names and collected and "error" in json.loads(collected[-1].content):
            response = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "collect_evidence",
                        "id": "fallback-source",
                        "args": {"source_id": "logs", "parameters": {}},
                    }
                ],
            )
            return ChatResult(generations=[ChatGeneration(message=response)])
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


@pytest.mark.postgres
async def test_prompt_endpoint_wakes_real_loop_and_persists_incident(store, settings):
    app = create_app(settings, database=store.db, model=InvestigationModel())
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            headers = {"Authorization": "Bearer test-token", "Idempotency-Key": "first-prompt"}
            assert (
                await client.post("/v1/triggers", json={"prompt": "Investigate checkout"})
            ).status_code == 401
            accepted = await client.post(
                "/v1/triggers", headers=headers, json={"prompt": "Investigate checkout"}
            )
            assert accepted.status_code == 202, accepted.text
            admitted = accepted.json()
            assert await run_once(app.state.services)
            result = await client.get(admitted["status_url"], headers=headers)
            assert result.json()["status"] == "completed", result.text
            assert result.json()["usage"]["delegations"] == 1
            events = await app.state.services.sessions.events(admitted["run_id"], "test")
            assert any(event["kind"] == "model_step" for event in events)
            records = await client.get("/v1/incidents", headers=headers)
            incident = next(r for r in records.json()["items"] if r["data"]["target_id"] == "agent")
            assert incident["data"]["findings"][0]["hypotheses"][0]["labels"] == ["code_defect"]
            assert incident["id"] in result.json()["result"]["record_refs"]
            detail = await client.get(f"/v1/incidents/{incident['id']}", headers=headers)
            assert detail.json()["work_refs"]
            assert detail.json()["work_refs"][0] in result.json()["result"]["work_refs"]
            replay = await client.post(
                "/v1/triggers", headers=headers, json={"prompt": "Investigate checkout"}
            )
            assert replay.json()["run_id"] == admitted["run_id"]


@pytest.mark.postgres
async def test_api_validation_and_scope_isolation(store, settings, monkeypatch):
    monkeypatch.setenv("OTHER_TOKEN", "other-token")
    app = create_app(settings, database=store.db, model=InvestigationModel())
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            headers = {"Authorization": "Bearer test-token", "Idempotency-Key": "new"}
            bad = await client.post("/v1/triggers", headers=headers, json={"prompt": " "})
            assert bad.status_code == 422
            assert bad.json()["error"]["code"] == "VALIDATION_ERROR"
            admitted = (
                await client.post("/v1/triggers", headers=headers, json={"prompt": "Investigate"})
            ).json()
            denied = await client.get(
                admitted["status_url"], headers={"Authorization": "Bearer other-token"}
            )
            assert denied.status_code == 404
            cancelled = await client.post(f"{admitted['status_url']}/cancellation", headers=headers)
            assert cancelled.json()["status"] == "cancelled"


@pytest.mark.postgres
async def test_http_clarification_resumes_the_same_native_loop(store, settings):
    app = create_app(settings, database=store.db, model=ClarifyingModel())
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            headers = {"Authorization": "Bearer test-token", "Idempotency-Key": "question"}
            admitted = (
                await client.post("/v1/triggers", headers=headers, json={"prompt": "Investigate"})
            ).json()
            await run_once(app.state.services)
            waiting = (await client.get(admitted["status_url"], headers=headers)).json()
            assert waiting["status"] == "waiting_for_input"
            pending = waiting["pending_requests"][0]
            answered = await client.post(
                f"{admitted['status_url']}/responses",
                headers={**headers, "Idempotency-Key": "answer"},
                json={
                    "request_id": pending["id"],
                    "expected_version": pending["version"],
                    "answer": "support customers",
                },
            )
            assert answered.status_code == 202, answered.text
            await run_once(app.state.services)
            result = (await client.get(admitted["status_url"], headers=headers)).json()
            assert result["status"] == "completed", result
            assert "support customers" in result["result"]["summary"]
            assert result["run_id"] == admitted["run_id"]


@pytest.mark.postgres
async def test_loop_observes_source_failure_and_chooses_another_permitted_source(store, settings):
    configured = settings.model_dump(mode="json")
    configured["sources"]["unavailable"] = {"kind": "file", "path": "missing-source.json"}
    configured["triggers"]["logs"]["sources"] = ["unavailable", "logs"]
    from self_healing.configuration import Settings

    app = create_app(
        Settings.model_validate(configured), database=store.db, model=RecoveringModel()
    )
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            headers = {"Authorization": "Bearer test-token", "Idempotency-Key": "fallback"}
            admitted = (
                await client.post(
                    "/v1/triggers",
                    headers=headers,
                    json={"prompt": "Investigate using available evidence"},
                )
            ).json()
            await run_once(app.state.services)
            result = (await client.get(admitted["status_url"], headers=headers)).json()
            assert result["status"] == "completed", result
            assert result["usage"]["model_calls"] >= 4

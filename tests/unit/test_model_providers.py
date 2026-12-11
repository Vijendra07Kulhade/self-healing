import json
from unittest.mock import AsyncMock

import httpx
import pytest
from langchain_replicate import ChatReplicate
from replicate import Client

from self_healing.models import HarnessError
from self_healing.runtime import AgentRuntime, DomainDefinition
from self_healing.runtime.models import resolve_model


def test_other_provider_names_pass_through_without_replicate_credentials(monkeypatch):
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    assert resolve_model("openai:gpt-4.1") == "openai:gpt-4.1"


def test_replicate_uses_environment_token_and_preserves_version(monkeypatch):
    monkeypatch.setenv("REPLICATE_API_TOKEN", "test-replicate-token")
    model = resolve_model("replicate:ibm-granite/granite-4.1-8b:version-id")
    assert isinstance(model, ChatReplicate)
    assert model.model == "ibm-granite/granite-4.1-8b:version-id"
    assert "test-replicate-token" not in repr(model)


def test_replicate_requires_token_without_echoing_credentials(monkeypatch):
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    with pytest.raises(ValueError, match="REPLICATE_API_TOKEN"):
        resolve_model("replicate:ibm-granite/granite-4.1-8b")


@pytest.mark.parametrize("name", ["replicate:", "replicate:model-without-owner"])
def test_replicate_requires_owner_and_model(name, monkeypatch):
    monkeypatch.setenv("REPLICATE_API_TOKEN", "test-replicate-token")
    with pytest.raises(ValueError, match="owner/name"):
        resolve_model(name)


@pytest.mark.parametrize("version", ["test-version", None])
@pytest.mark.parametrize("initial_status", ["succeeded", "starting"])
async def test_native_graph_uses_replicate_tools_and_structured_result(
    settings, monkeypatch, version, initial_status
):
    monkeypatch.setenv("REPLICATE_API_TOKEN", "test-replicate-token")
    requests = []
    predictions = {}
    polls = []

    def predict(request):
        assert request.headers["Authorization"] == "Bearer test-replicate-token"
        if request.method == "GET":
            polls.append(request.url.path)
            return httpx.Response(200, json=predictions[request.url.path.split("/")[-1]])
        assert request.url.path == ("/v1/models/ibm-granite/granite-4.1-8b/predictions")
        payload = json.loads(request.content)["input"]
        requests.append(payload)
        if len(requests) == 1:
            name, arguments = "collect_evidence", {"source_id": "logs", "parameters": {}}
        else:
            assert any(m["role"] == "tool" for m in payload["messages"])
            name, arguments = (
                "InvestigationResult",
                {
                    "summary": "Investigated with Replicate",
                    "findings": [],
                    "limitations": ["Scripted provider response"],
                },
            )
        response = {
            "id": f"chat-{len(requests)}",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "id": f"call-{len(requests)}",
                                "type": "function",
                                "function": {"name": name, "arguments": json.dumps(arguments)},
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
        }
        prediction = {
            "id": f"prediction-{len(requests)}",
            "model": "ibm-granite/granite-4.1-8b",
            "version": version,
            "status": "succeeded",
            "output": [json.dumps(response)],
        }
        predictions[prediction["id"]] = prediction
        return httpx.Response(201, json={**prediction, "status": initial_status})

    # Resolve the real adapter; only the external HTTP transport is replaced.
    model = resolve_model("replicate:ibm-granite/granite-4.1-8b")
    model.__dict__["_client"] = Client(
        api_token="test-replicate-token", transport=httpx.MockTransport(predict)
    )
    model._client.poll_interval = 0
    model.__dict__["_input_properties"] = {
        "stream": {"type": "boolean"},
        "messages": {},
        "tools": {},
    }
    monkeypatch.setattr("self_healing.runtime.resolve_model", lambda name: model)
    sessions = AsyncMock()
    caps = AsyncMock()
    caps.collect.return_value = {"events": []}
    definition = DomainDefinition("log-analysis", "Collect evidence and report limitations.")
    runtime = AgentRuntime(settings, sessions, {definition.id: definition})
    graph = runtime.graph(
        {"data": {"model": "replicate:ibm-granite/granite-4.1-8b"}},
        definition,
        caps,
        None,
    )
    result = await graph.ainvoke({"messages": [{"role": "user", "content": "Investigate"}]})
    assert result["structured_response"].summary == "Investigated with Replicate"
    assert len(requests) == 2
    assert len(polls) == (2 if initial_status == "starting" else 0)
    assert "collect_evidence" in {t["function"]["name"] for t in requests[0]["tools"]}
    caps.collect.assert_awaited_once_with("logs", {})


@pytest.mark.parametrize(
    "identifier, endpoint, request_version",
    [
        ("replicate:owner/model", "/v1/models/owner/model/predictions", None),
        ("replicate:owner/model:pinned", "/v1/predictions", "pinned"),
    ],
)
def test_nullable_prediction_sync_creation_polling_and_cancellation(
    monkeypatch, identifier, endpoint, request_version
):
    monkeypatch.setenv("REPLICATE_API_TOKEN", "test-token")
    requests = []

    def respond(request):
        requests.append((request.method, request.url.path))
        if len(requests) == 1:
            payload = json.loads(request.content)
            assert payload["input"] == {"messages": []}
            assert payload.get("version") == request_version
            status = "starting"
        else:
            status = "canceled" if request.url.path.endswith("/cancel") else "processing"
        return httpx.Response(
            200,
            json={
                "id": "prediction-one",
                "model": "owner/model",
                "version": None,
                "status": status,
            },
        )

    model = resolve_model(identifier)
    model.__dict__["_client"] = Client(
        api_token="test-token", transport=httpx.MockTransport(respond)
    )
    prediction = model._create_prediction({"messages": []})
    assert prediction.version is None
    prediction.reload()
    assert prediction.status == "processing"
    prediction.cancel()
    assert prediction.status == "canceled"
    assert requests == [
        ("POST", endpoint),
        ("GET", "/v1/predictions/prediction-one"),
        ("POST", "/v1/predictions/prediction-one/cancel"),
    ]


async def test_nullable_prediction_preserves_failure_and_other_response_validation(monkeypatch):
    from pydantic.v1 import ValidationError

    monkeypatch.setenv("REPLICATE_API_TOKEN", "test-token")
    status = "starting"

    def respond(request):
        return httpx.Response(
            200,
            json={
                "id": "prediction-one",
                "model": "owner/model",
                "version": None,
                "status": status,
                "error": "Provider failed" if status == "failed" else None,
            },
        )

    model = resolve_model("replicate:owner/model")
    model.__dict__["_client"] = Client(
        api_token="test-token", transport=httpx.MockTransport(respond)
    )
    prediction = await model._async_create_prediction({"messages": []})
    status = "failed"
    await prediction.async_reload()
    assert prediction.status == "failed"
    assert prediction.error == "Provider failed"
    status = "canceled"
    await prediction.async_cancel()
    assert prediction.status == "canceled"
    status = "invalid-provider-status"
    with pytest.raises(ValidationError):
        await prediction.async_reload()
    assert prediction.status == "canceled"


def test_replicate_without_native_tools_fails_before_prediction(monkeypatch):
    monkeypatch.setenv("REPLICATE_API_TOKEN", "test-token")
    model = resolve_model("replicate:openai/gpt-4.1")
    model.__dict__["_input_properties"] = {"messages": {}, "prompt": {}}
    with pytest.raises(HarnessError, match="native tool calling"):
        model._create_prediction_input(
            [],
            stream=False,
            stop=None,
            tools=[{"type": "function", "function": {"name": "collect_evidence"}}],
        )
    assert "_client" not in model.__dict__

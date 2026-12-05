import json
from unittest.mock import AsyncMock

import httpx
import pytest
from langchain_replicate import ChatReplicate
from replicate import Client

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


async def test_native_graph_uses_replicate_tools_and_structured_result(settings, monkeypatch):
    monkeypatch.setenv("REPLICATE_API_TOKEN", "test-replicate-token")
    requests = []

    def predict(request):
        assert request.headers["Authorization"] == "Bearer test-replicate-token"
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
        return httpx.Response(
            201,
            json={
                "id": f"prediction-{len(requests)}",
                "model": "ibm-granite/granite-4.1-8b",
                "version": "test-version",
                "status": "succeeded",
                "output": [json.dumps(response)],
            },
        )

    # Resolve the real adapter; only the external HTTP transport is replaced.
    model = resolve_model("replicate:ibm-granite/granite-4.1-8b")
    model.__dict__["_client"] = Client(
        api_token="test-replicate-token", transport=httpx.MockTransport(predict)
    )
    model.__dict__["_input_properties"] = {"stream": {"type": "boolean"}}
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
    assert "collect_evidence" in {t["function"]["name"] for t in requests[0]["tools"]}
    caps.collect.assert_awaited_once_with("logs", {})

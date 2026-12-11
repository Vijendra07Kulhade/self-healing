import json
from unittest.mock import AsyncMock

import httpx
import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langchain_ollama import ChatOllama
from ollama import AsyncClient

from self_healing.runtime import AgentRuntime, DomainDefinition
from self_healing.runtime.models import resolve_model


def test_local_ollama_uses_model_tag_and_custom_endpoint_without_provider_key(monkeypatch):
    monkeypatch.delenv("REPLICATE_API_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
    model = resolve_model("ollama:gemma4:12b")
    assert isinstance(model, ChatOllama)
    assert model.model == "gemma4:12b"
    assert model.base_url == "http://host.docker.internal:11434"


def test_ollama_defaults_to_host_loopback(monkeypatch):
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_THINK", raising=False)
    model = resolve_model("ollama:gemma4:12b")
    assert model.base_url == "http://127.0.0.1:11434"
    assert model.reasoning is False
    assert model.num_predict == 2048


def test_ollama_thinking_can_be_enabled_explicitly(monkeypatch):
    monkeypatch.setenv("OLLAMA_THINK", "true")
    assert resolve_model("ollama:gemma4:12b").reasoning is True


def test_ollama_rejects_empty_model():
    with pytest.raises(ValueError, match="model"):
        resolve_model("ollama:")


async def test_ollama_native_graph_collects_evidence_and_returns_structured_result(
    settings, monkeypatch
):
    requests = []

    def respond(request):
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)
        assert payload["think"] is False
        assert payload["options"]["num_predict"] == 2048
        requests.append(payload)
        if len(requests) == 1:
            name = "collect_evidence"
            args = {"source_id": "logs", "parameters": {}}
        else:
            results = [message for message in payload["messages"] if message["role"] == "tool"]
            assert results[0]["tool_name"] == "collect_evidence"
            name = "InvestigationResult"
            args = {"summary": "Collected local evidence", "findings": [], "limitations": []}
        return httpx.Response(
            200,
            content=json.dumps(
                {
                    "model": "gemma4:12b",
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [{"function": {"name": name, "arguments": args}}],
                    },
                    "done": True,
                    "done_reason": "stop",
                    "eval_count": 10,
                    "prompt_eval_count": 20,
                }
            )
            + "\n",
        )

    model = resolve_model("ollama:gemma4:12b")
    model._async_client = AsyncClient(
        host="http://ollama.test:11434", transport=httpx.MockTransport(respond)
    )
    monkeypatch.setattr("self_healing.runtime.resolve_model", lambda identifier: model)
    sessions, caps = AsyncMock(), AsyncMock()
    caps.collect.return_value = {"events": []}
    definition = DomainDefinition("log-analysis", "Collect evidence and report observations.")
    runtime = AgentRuntime(settings, sessions, {definition.id: definition})
    graph = runtime.graph({"data": {"model": "ollama:gemma4:12b"}}, definition, caps, None)
    result = await graph.ainvoke({"messages": [{"role": "user", "content": "Investigate"}]})
    assert result["structured_response"].summary == "Collected local evidence"
    assert len(requests) == 2
    assert all(request["model"] == "gemma4:12b" for request in requests)
    assert "collect_evidence" in {tool["function"]["name"] for tool in requests[0]["tools"]}
    caps.collect.assert_awaited_once_with("logs", {})


def test_ollama_preserves_tool_identity_when_result_has_only_call_id():
    model = resolve_model("ollama:gemma4:12b")
    messages = [
        AIMessage(
            content="", tool_calls=[{"name": "collect_evidence", "args": {}, "id": "call-one"}]
        ),
        ToolMessage(content="evidence", tool_call_id="call-one"),
    ]
    converted = model._convert_messages_to_ollama_messages(messages)
    assert converted[-1]["tool_name"] == "collect_evidence"
    assert messages[-1].name is None

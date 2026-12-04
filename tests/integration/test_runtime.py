import json

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from test_sessions import request

from self_healing.configuration import Settings
from self_healing.runtime import AgentRuntime, DomainDefinition


class CollectingModel(BaseChatModel):
    @property
    def _llm_type(self):
        return "scripted-test-model"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        collected = any(
            isinstance(m, ToolMessage) and m.name == "collect_evidence" for m in messages
        )
        if not collected:
            message = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "collect_evidence",
                        "args": {"source_id": "logs", "parameters": {}},
                        "id": "collect-one",
                    }
                ],
            )
        else:
            message = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "InvestigationResult",
                        "args": {
                            "summary": "Collected logs; cause remains unknown",
                            "findings": [],
                            "limitations": ["insufficient evidence"],
                        },
                        "id": "final-one",
                    }
                ],
            )
        return ChatResult(generations=[ChatGeneration(message=message)])


@pytest.mark.postgres
async def test_native_agent_collects_without_upload_and_persists_result(store, tmp_path):
    source = tmp_path / "logs.json"
    source.write_text(json.dumps({"events": [{"id": "e1", "message": "failure"}]}))
    settings = Settings.model_validate(
        {
            "model": "test:model",
            "artifact_root": tmp_path / "artifacts",
            "principals": {"dev": {"token_env": "TOKEN", "scopes": ["test"]}},
            "sources": {"logs": {"kind": "file", "path": str(source)}},
            "triggers": {"logs": {"domain": "log-analysis", "sources": ["logs"]}},
            "default_trigger": "logs",
        }
    )
    await store.admit(
        {**request(), "sources": ["logs"], "model": settings.model}, "dev", "test", "initial"
    )
    definition = DomainDefinition("log-analysis", "Collect logs and report evidence.")
    runtime = AgentRuntime(settings, store, {definition.id: definition}, model=CollectingModel())
    lease = await store.claim("worker")
    await runtime.execute(lease)
    result = await store.get(lease["id"], "test")
    assert result["status"] == "completed", result
    assert result["usage"]["model_calls"] == 2
    assert "Collected logs" in result["result"]["summary"]
    assert any(e["kind"] == "tool_completed" for e in await store.events(lease["id"], "test"))

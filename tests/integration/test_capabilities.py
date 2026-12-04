import json

import pytest
from test_sessions import request

from self_healing.capabilities import Capabilities
from self_healing.configuration import Settings
from self_healing.models import HarnessError


@pytest.mark.postgres
async def test_autonomous_file_collection_persists_scoped_evidence(store, tmp_path):
    source = tmp_path / "logs.json"
    source.write_text(json.dumps({"events": [{"id": "one", "message": "failure"}]}))
    settings = Settings.model_validate(
        {
            "model": "test:model",
            "artifact_root": tmp_path / "artifacts",
            "principals": {"dev": {"token_env": "TEST_TOKEN", "scopes": ["test"]}},
            "sources": {"logs": {"kind": "file", "path": str(source)}},
            "triggers": {"logs": {"domain": "log-analysis", "sources": ["logs"]}},
            "default_trigger": "logs",
        }
    )
    await store.admit({**request(), "sources": ["logs"]}, "dev", "test", "initial")
    lease = await store.claim("worker")
    caps = Capabilities(settings, store, lease)
    result = await caps.collect("logs", {})
    assert result["events"][0]["message"] == "failure"
    assert (await caps.evidence(result["events"][0]["evidence_ref"]))["id"] == "one"
    with pytest.raises(HarnessError):
        await caps.collect("unregistered", {})
    with pytest.raises(HarnessError):
        await caps.collect("logs", {"sql": "arbitrary input"})

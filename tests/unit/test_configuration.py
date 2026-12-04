import json

import pytest

from self_healing.configuration import Settings, load_settings


def config():
    return {
        "model": "openai:test-model",
        "principals": {"developer": {"token_env": "TEST_TOKEN", "scopes": ["test"]}},
        "sources": {"logs": {"kind": "file", "path": "fixtures/logs.json"}},
        "triggers": {"logs": {"domain": "log-analysis", "sources": ["logs"]}},
        "default_trigger": "logs",
    }


def test_load_validates_without_resolving_or_leaking_secret_values(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config()))
    settings = load_settings(path)
    assert settings.triggers["logs"].domain == "log-analysis"
    assert settings.principals["developer"].token_env == "TEST_TOKEN"


def test_rejects_unregistered_source():
    data = config()
    data["triggers"]["logs"]["sources"] = ["missing"]
    with pytest.raises(ValueError, match="Unknown source"):
        Settings.model_validate(data)


def test_rejects_lease_shorter_than_heartbeat():
    with pytest.raises(ValueError, match="heartbeat"):
        Settings.model_validate({**config(), "lease_seconds": 2, "heartbeat_seconds": 5})


def test_rejects_anonymous_configuration():
    with pytest.raises(ValueError, match="principal"):
        Settings.model_validate({**config(), "principals": {}})


def test_administrator_can_select_model_through_environment(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config()))
    monkeypatch.setenv("HARNESS_MODEL", "openai:configured-model")
    assert load_settings(path).model == "openai:configured-model"

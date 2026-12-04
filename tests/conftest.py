"""All database fixtures additionally require the disposable database's *_test name."""

import json
import os

import pytest

from self_healing.configuration import Settings
from self_healing.configuration.database import Database
from self_healing.sessions import SessionStore

os.environ.setdefault(
    "HARNESS_TEST_DATABASE_URL",
    "postgresql://harness:harness-test@127.0.0.1:55432/harness_test",
)


@pytest.fixture
async def store():
    async with Database(os.environ["HARNESS_TEST_DATABASE_URL"]) as db:
        await db.migrate()
        async with db.connection() as conn:
            name = (await (await conn.execute("SELECT current_database() AS name")).fetchone())[
                "name"
            ]
            assert name.endswith("_test"), "Tests require a disposable *_test database"
            await conn.execute("TRUNCATE execution.sessions CASCADE")
            await conn.execute("TRUNCATE execution.admissions, execution.source_events")
            await conn.execute("TRUNCATE incident.signatures, incident.records CASCADE")
            await conn.execute("TRUNCATE incident.operations, incident.external_events")
        yield SessionStore(db, lease_seconds=60)


@pytest.fixture
def settings(tmp_path, monkeypatch):
    source = tmp_path / "logs.json"
    source.write_text(
        json.dumps(
            {
                "events": [
                    {
                        "id": "checkout-1",
                        "event_time": "2026-12-04T05:00:00Z",
                        "exception": "ValueError",
                        "message": "invalid checkout input",
                        "frames": ["checkout.py:validate"],
                    }
                ]
            }
        )
    )
    monkeypatch.setenv("HARNESS_DATABASE_URL", os.environ["HARNESS_TEST_DATABASE_URL"])
    monkeypatch.setenv("HARNESS_API_TOKEN", "test-token")
    return Settings.model_validate(
        {
            "model": "openai:test-model",
            "artifact_root": tmp_path / "artifacts",
            "principals": {
                "operator": {"token_env": "HARNESS_API_TOKEN", "scopes": ["test"]},
                "outsider": {"token_env": "OTHER_TOKEN", "scopes": ["other"]},
            },
            "sources": {"logs": {"kind": "file", "path": str(source)}},
            "triggers": {
                "logs": {
                    "domain": "log-analysis",
                    "sources": ["logs"],
                    "defaults": {
                        "target_id": "agent",
                        "service": "checkout",
                        "environment": "test",
                    },
                }
            },
            "default_trigger": "logs",
            "handoff": {"target_mappings": {"agent": "checkout-repository"}},
        }
    )

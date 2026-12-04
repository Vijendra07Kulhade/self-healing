import asyncio
import os
from datetime import UTC, datetime, timedelta

import pytest

from self_healing.configuration import Handoff
from self_healing.configuration.database import Database
from self_healing.incidents import IncidentStore, MutationContext


async def authorize(conn):
    return None


@pytest.fixture
async def records():
    async with Database(os.environ["HARNESS_TEST_DATABASE_URL"]) as db:
        await db.migrate()
        async with db.connection() as conn:
            name = (await (await conn.execute("SELECT current_database() AS name")).fetchone())[
                "name"
            ]
            assert name.endswith("_test")
            await conn.execute("TRUNCATE incident.signatures,incident.records CASCADE")
            await conn.execute("TRUNCATE incident.operations,incident.external_events")
        yield IncidentStore(db, Handoff(target_mappings={"agent": "repository"}), b"test-only")


def event(event_id="e1", **values):
    return {
        "id": event_id,
        "source": "logs",
        "event_time": datetime.now(UTC).isoformat(),
        "target_id": "agent",
        "message": "bug",
        **values,
    }


def context(operation):
    return MutationContext("actor", "test", operation, authorize)


@pytest.mark.postgres
async def test_repeated_event_and_parallel_occurrences_do_not_duplicate_incidents(records):
    observed = event()
    signature = {"target": "agent", "message": "bug", "version": "1"}
    results = await asyncio.gather(
        *[
            records.register(observed, signature, {"summary": "bug"}, context(f"op{i}"))
            for i in range(8)
        ]
    )
    assert len({r["record_id"] for r in results}) == 1
    assert len({r["work_id"] for r in results}) == 1
    view = await records.get(results[0]["record_id"], "test")
    assert len(view["occurrences"]) == 1
    more = await records.register(event("e2"), signature, {}, context("more"))
    assert more["record_id"] == results[0]["record_id"]


@pytest.mark.postgres
async def test_recurrence_creates_new_episode_but_duplicate_evidence_does_not(records):
    observed = event()
    first = await records.register(observed, {"signature": "one"}, {}, context("first"))
    async with records.db.connection() as conn:
        await conn.execute(
            "UPDATE incident.records SET status='resolved',resolved_at=now() WHERE id=%s",
            (first["record_id"],),
        )
    repeated = await records.register(observed, {"signature": "one"}, {}, context("repeated"))
    assert repeated["record_id"] == first["record_id"]
    later = event("e2", event_time=(datetime.now(UTC) + timedelta(seconds=1)).isoformat())
    second = await records.register(later, {"signature": "one"}, {}, context("second"))
    assert second["record_id"] != first["record_id"]


@pytest.mark.postgres
async def test_push_pull_share_one_claim(records):
    finding = {
        "diagnostic_status": "hypothesis",
        "evidence_refs": ["e1"],
        "desired_outcome": "Correct the evidenced failure",
    }
    created = await records.register(event(), {"signature": "one"}, finding, context("first"))

    async def claim(execution):
        try:
            return await records.claim_work(created["work_id"], "test", execution, execution, 1)
        except Exception as exc:
            return exc

    claims = await asyncio.gather(claim("push"), claim("pull"))
    assert len([c for c in claims if isinstance(c, dict)]) == 1

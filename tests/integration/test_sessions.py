import asyncio

import pytest

from self_healing.models import HarnessError


def request():
    return {"domain": "log-analysis", "trigger_id": "logs", "prompt": "investigate", "inputs": {}}


@pytest.mark.postgres
async def test_concurrent_admission_reuses_one_run(store):
    results = await asyncio.gather(
        *[store.admit(request(), "operator", "test", "same-intent") for _ in range(8)]
    )
    assert len({r["run_id"] for r in results}) == 1
    with pytest.raises(HarnessError, match="different"):
        await store.admit(
            {**request(), "prompt": "another task"}, "operator", "test", "same-intent"
        )


@pytest.mark.postgres
async def test_only_one_active_run_per_session(store):
    first = await store.admit(request(), "operator", "test", "first")
    with pytest.raises(HarnessError, match="active"):
        await store.admit(
            {**request(), "session_id": first["session_id"]}, "operator", "test", "second"
        )


@pytest.mark.postgres
async def test_fenced_worker_cannot_finish_or_reset_budget(store):
    admitted = await store.admit(request(), "operator", "test", "first")
    lease = await store.claim("worker")
    assert lease["id"] == admitted["run_id"]
    await store.reserve(lease, "model_calls", 1)
    with pytest.raises(HarnessError, match="budget"):
        await store.reserve(lease, "model_calls", 1)
    async with store.db.connection() as conn:
        await conn.execute(
            "UPDATE execution.runs SET generation=generation+1 WHERE id=%s", (lease["id"],)
        )
    with pytest.raises(HarnessError, match="ownership"):
        await store.finish(lease, "completed", {})

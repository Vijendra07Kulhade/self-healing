import pytest
from test_sessions import request

from self_healing.models import HarnessError


@pytest.mark.postgres
async def test_reply_is_version_bound_and_resumes_same_run(store):
    admitted = await store.admit(request(), "actor", "test", "initial")
    lease = await store.claim("worker")
    pending = await store.pause(
        lease, "clarification", {"question": "Which service?"}, "interrupt-1"
    )
    with pytest.raises(HarnessError, match="version"):
        await store.respond(admitted["run_id"], pending["id"], 99, "api", "actor", "test", "bad")
    await store.respond(admitted["run_id"], pending["id"], 1, "api", "actor", "test", "reply")
    resumed = await store.claim("worker2")
    assert resumed["id"] == lease["id"]
    assert resumed["resume_data"]["interrupt_id"] == "interrupt-1"
    again = await store.respond(
        admitted["run_id"], pending["id"], 1, "api", "actor", "test", "reply"
    )
    assert again["run_id"] == admitted["run_id"]


@pytest.mark.postgres
async def test_cancelling_waiting_run_releases_session(store):
    admitted = await store.admit(request(), "actor", "test", "initial")
    lease = await store.claim("worker")
    await store.pause(lease, "clarification", {"question": "scope?"}, "interrupt-1")
    await store.cancel(admitted["run_id"], "test")
    assert (await store.get(lease["id"], "test"))["status"] == "cancelled"

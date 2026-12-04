"""All database fixtures additionally require the disposable database's *_test name."""

import os

import pytest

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
        yield SessionStore(db, lease_seconds=60)

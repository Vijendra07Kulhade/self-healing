"""Shared connection resource; each provider owns its own SQL and transactions."""

import asyncio
from importlib.resources import files
from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool


class Database:
    def __init__(self, dsn: str):
        self.pool = AsyncConnectionPool(
            dsn,
            open=False,
            min_size=1,
            max_size=12,
            kwargs={"autocommit": True, "row_factory": dict_row},
        )

    async def __aenter__(self):
        await self.pool.open(wait=True, timeout=15)
        return self

    async def __aexit__(self, *exc):
        await self.pool.close()

    def connection(self):
        return self.pool.connection()

    def _migration_sql(self):
        local = Path(__file__).resolve().parents[3] / "migrations/application/001_initial.sql"
        return (
            local.read_text()
            if local.exists()
            else (files("self_healing") / "sql/001_initial.sql").read_text()
        )

    async def migrate(self):
        sql = await asyncio.to_thread(self._migration_sql)
        async with self.connection() as conn, conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock(849102723)")
            await conn.execute(sql, prepare=False)

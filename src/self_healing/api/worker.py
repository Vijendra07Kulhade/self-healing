"""Durable agent worker. Start with `python -m self_healing.api.worker`."""

import argparse
import asyncio
import logging
import os
import signal
from uuid import uuid4

from self_healing.api.composition import compose
from self_healing.configuration import load_settings
from self_healing.configuration.database import Database

logger = logging.getLogger(__name__)


async def run_once(services, worker_id=None):
    lease = await services.sessions.claim(worker_id or f"worker:{uuid4()}")
    if not lease:
        return False
    await services.runtime.execute(lease)
    return True


async def serve(services, stop=None):
    stop = stop or asyncio.Event()
    worker_id = f"worker:{uuid4()}"
    logger.info("Agent worker ready", extra={"worker_id": worker_id})
    while not stop.is_set():
        try:
            executed = await run_once(services, worker_id)
        except Exception:
            logger.exception("Worker admission/claim failed")
            executed = False
        if not executed:
            try:
                await asyncio.wait_for(stop.wait(), timeout=services.settings.poll_seconds)
            except TimeoutError:
                pass


async def start(config_path=None, once=False):
    settings = load_settings(config_path)
    dsn = os.environ.get(settings.database_url_env)
    if not dsn:
        raise RuntimeError(f"Set {settings.database_url_env} before starting the worker")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signum, stop.set)
    async with Database(dsn) as database:
        await database.migrate()
        services = compose(settings, database)
        if once:
            await run_once(services)
        else:
            await serve(services, stop)


def main():
    parser = argparse.ArgumentParser(description="Execute durable Deep Agents investigations")
    parser.add_argument("--config", help="Administrator JSON configuration path")
    parser.add_argument(
        "--once", action="store_true", help="Process at most one queued run and exit"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    asyncio.run(start(args.config, args.once))


if __name__ == "__main__":
    main()

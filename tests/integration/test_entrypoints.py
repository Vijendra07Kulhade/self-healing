import asyncio
import os
import socket
import sys
from pathlib import Path

import httpx
import pytest


@pytest.mark.postgres
async def test_installed_api_and_worker_entrypoints_start(store, settings, tmp_path):
    config = tmp_path / "settings.json"
    await asyncio.to_thread(config.write_text, settings.model_dump_json())
    environment = {**os.environ, "HARNESS_CONFIG": str(config)}
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    executable = Path(sys.executable).parent / "self-healing-api"
    logs = tmp_path / "api.log"
    with await asyncio.to_thread(logs.open, "w") as output:
        process = await asyncio.create_subprocess_exec(
            str(executable),
            "--port",
            str(port),
            env=environment,
            stdout=output,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            async with httpx.AsyncClient(trust_env=False) as client:
                for _ in range(100):
                    if process.returncode is not None:
                        pytest.fail(await asyncio.to_thread(logs.read_text))
                    try:
                        response = await client.get(f"http://127.0.0.1:{port}/healthz")
                        if response.status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    await asyncio.sleep(0.05)
                else:
                    pytest.fail(
                        f"API failed to become ready: {await asyncio.to_thread(logs.read_text)}"
                    )
            worker = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "self_healing.api.worker",
                "--once",
                env=environment,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, error = await asyncio.wait_for(worker.communicate(), timeout=15)
            assert worker.returncode == 0, error.decode()
        finally:
            if process.returncode is None:
                process.terminate()
            await asyncio.wait_for(process.wait(), timeout=10)

"""Runloop Devbox cold-start + hello world.

Docs: https://docs.runloop.ai/docs/devboxes/overview
SDK: `pip install runloop-api-client`.
Auth: RUNLOOP_API_KEY from dashboard ($50 signup credits).
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import emit, load_env, now_ms, require_key, run_once_wrapper  # noqa: E402


async def run_async() -> None:
    from runloop_api_client import AsyncRunloop  # type: ignore[import-not-found]

    client = AsyncRunloop()
    t0 = now_ms()
    devbox = await client.devboxes.create_and_await_running()
    t_ready = now_ms()
    try:
        proc = await client.devboxes.execute_sync(devbox.id, command="echo hello")
        t_first_byte = now_ms()
        emit(
            {
                "provider": "runloop",
                "status": "ok",
                "cold_ms": t_ready - t0,
                "first_byte_ms": t_first_byte - t_ready,
                "total_ms": t_first_byte - t0,
                "stdout": (getattr(proc, "stdout", "") or "").strip(),
                "exit_status": getattr(proc, "exit_status", None),
            }
        )
    finally:
        await client.devboxes.shutdown(devbox.id)


def main() -> None:
    load_env()
    require_key("RUNLOOP_API_KEY")
    asyncio.run(run_async())


if __name__ == "__main__":
    run_once_wrapper("runloop", main)

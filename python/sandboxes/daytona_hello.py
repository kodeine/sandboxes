"""Daytona Cloud cold-start + hello world.

Docs: https://www.daytona.io/docs/ (validated externally, 2026-04-15).
SDK: `pip install daytona`.
Auth: DAYTONA_API_KEY from dashboard (no card at signup, $200 credits).
Note: Daytona Cloud and the OSS Daytona self-host project are separate products sharing a brand.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import emit, load_env, now_ms, require_key, run_once_wrapper  # noqa: E402


def main() -> None:
    load_env()
    api_key = require_key("DAYTONA_API_KEY")
    from daytona import Daytona, DaytonaConfig  # type: ignore[import-not-found]

    client = Daytona(DaytonaConfig(api_key=api_key))

    t0 = now_ms()
    sandbox = client.create()
    t_ready = now_ms()
    try:
        result = sandbox.process.code_run('print("hello")')
        t_first_byte = now_ms()
        emit(
            {
                "provider": "daytona",
                "status": "ok",
                "cold_ms": t_ready - t0,
                "first_byte_ms": t_first_byte - t_ready,
                "total_ms": t_first_byte - t0,
                "stdout": (getattr(result, "result", "") or "").strip(),
            }
        )
    finally:
        client.delete(sandbox)


if __name__ == "__main__":
    run_once_wrapper("daytona", main)

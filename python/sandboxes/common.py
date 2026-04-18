"""Shared helpers for per-provider hello-world + cold-start scripts."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv


def load_env() -> None:
    """Load .env from research/code-validation/ root.

    common.py is at research/code-validation/python/sandboxes/common.py
      parents[0] = sandboxes/
      parents[1] = python/
      parents[2] = code-validation/   <-- .env lives here
    """
    root = Path(__file__).resolve().parents[2]
    env_path = root / ".env"
    if env_path.exists():
        load_dotenv(env_path)


def require_key(name: str) -> str:
    v = os.environ.get(name)
    if not v:
        print(
            json.dumps(
                {
                    "status": "skipped",
                    "reason": f"missing env var {name}",
                }
            )
        )
        sys.exit(0)
    return v


def emit(record: dict[str, Any]) -> None:
    """Single-line JSON to stdout; benchmark.py aggregates."""
    print(json.dumps(record, default=str))


def now_ms() -> float:
    return time.perf_counter() * 1000.0


def run_once_wrapper(provider: str, fn):
    """Standard error-safe runner so one provider's failure doesn't crash benchmark.py."""
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        emit({"provider": provider, "status": "error", "error": repr(e)})
        sys.exit(2)

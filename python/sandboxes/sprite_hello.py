"""Fly Sprites — cold-start + echo hello via the `sprite` CLI.

CLI installed via the upstream installer:
    curl -fsSL https://sprites.dev/install.sh | SETUP_SPRITE_TOKEN=... bash

Auth is token-file based (~/.config/sprites/), not env-var, so we don't
require anything in `.env`. If the CLI isn't on PATH we emit skipped.

Measures:
- create_ms: wall-clock of `sprite create <name>`
- first_byte_ms: wall-clock of `sprite exec -s <name> -- bash -c 'echo hello'`
- total_ms: sum (since create precedes exec)

We intentionally do NOT measure checkpoint/restore here — that is a separate
lifecycle primitive and belongs in the fork_audit harness, not the cold-start
benchmark.

Benchmark.py spawns this once per iteration; the script is responsible for
cleanup (destroy the sprite after the measurement).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import emit, now_ms, run_once_wrapper  # noqa: E402


def _sprite_on_path() -> str | None:
    """Return path to the sprite binary, or None if not installed."""
    # sprite is typically installed at ~/.local/bin/sprite by the upstream installer
    candidate = shutil.which("sprite")
    if candidate:
        return candidate
    home_bin = Path.home() / ".local" / "bin" / "sprite"
    if home_bin.exists():
        return str(home_bin)
    return None


def main() -> None:
    sprite_bin = _sprite_on_path()
    if not sprite_bin:
        emit({"provider": "sprite", "status": "skipped", "reason": "sprite CLI not on PATH"})
        return

    # Put ~/.local/bin on PATH so `sprite` can find its own helpers if any.
    env = dict(os.environ)
    env["PATH"] = f"{Path.home()}/.local/bin:{env.get('PATH', '')}"

    name = f"sandbox-blog-{int(time.time() * 1000)}"
    t0 = now_ms()
    create = subprocess.run(
        [sprite_bin, "create", name],
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )
    t_created = now_ms()
    if create.returncode != 0:
        emit(
            {
                "provider": "sprite",
                "status": "create-failed",
                "stderr_tail": (create.stderr or "")[-300:],
                "stdout_tail": (create.stdout or "")[-300:],
            }
        )
        return

    try:
        echo = subprocess.run(
            [sprite_bin, "exec", "-s", name, "--http-post", "--", "bash", "-c", "echo hello"],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )
        t_first_byte = now_ms()
        stdout = (echo.stdout or "").strip()
        emit(
            {
                "provider": "sprite",
                "status": "ok" if "hello" in stdout else "no-hello-in-output",
                "cold_ms": t_created - t0,
                "first_byte_ms": t_first_byte - t_created,
                "total_ms": t_first_byte - t0,
                "stdout": stdout[:200],
                "name": name,
            }
        )
    finally:
        # Non-interactive destroy. Sprite CLI wants a TTY for confirmation, so
        # we pipe `yes` via subprocess. If that fails, the sprite leaks and
        # the user must destroy it via the dashboard — we log that case.
        cleanup = subprocess.run(
            [sprite_bin, "destroy", name],
            input="y\n",
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        if cleanup.returncode != 0:
            # Best effort. Don't mask the real measurement.
            print(
                f"[sprite] warning: destroy of {name} failed (rc={cleanup.returncode}). "
                f"Clean up via dashboard if needed.",
                file=sys.stderr,
            )


if __name__ == "__main__":
    run_once_wrapper("sprite", main)

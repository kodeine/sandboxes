"""Modal cold-start + echo hello.

Docs: https://modal.com/docs/guide/sandboxes (validated via context7 /modal-labs/modal-client, 2026-04-15).
SDK: `pip install modal` + `modal setup` for browser-auth token in ~/.modal.toml.
Auth: token-file based, no env var.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import emit, now_ms, run_once_wrapper  # noqa: E402


def main() -> None:
    import modal  # noqa: I001

    app = modal.App.lookup("sandbox-blog-hello", create_if_missing=True)
    image = modal.Image.debian_slim()

    t0 = now_ms()
    sb = modal.Sandbox.create(app=app, image=image, timeout=120)
    t_ready = now_ms()
    try:
        run = getattr(sb, "exec")  # SDK method name collides with Python keyword patterns
        # Modal SDK uses varargs strings, not a list.
        proc = run("echo", "hello")
        stdout = proc.stdout.read()
        exit_code = proc.wait()
        t_first_byte = now_ms()

        emit(
            {
                "provider": "modal",
                "status": "ok",
                "cold_ms": t_ready - t0,
                "first_byte_ms": t_first_byte - t_ready,
                "total_ms": t_first_byte - t0,
                "stdout": (stdout or "").strip(),
                "exit_code": exit_code,
            }
        )
    finally:
        sb.terminate()


if __name__ == "__main__":
    run_once_wrapper("modal", main)

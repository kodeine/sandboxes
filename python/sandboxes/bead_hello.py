"""bead cold-start + echo hello using the E2B-compatible SDK.

Docs: https://docs.bead.run/e2b-compatibility
"""

from __future__ import annotations

from sandboxes.common import emit, load_env, now_ms, require_key, run_once_wrapper


def main() -> None:
    load_env()
    api_key = require_key("BEAD_API_KEY")
    from e2b import Sandbox  # imported after env load so SDK sees the key

    t0 = now_ms()
    with Sandbox.create(timeout=60, api_key=api_key, domain="bead.run") as sandbox:
        t_ready = now_ms()
        out = sandbox.commands.run("echo hello")
        t_first_byte = now_ms()

    emit(
        {
            "provider": "bead",
            "status": "ok",
            "cold_ms": t_ready - t0,
            "first_byte_ms": t_first_byte - t_ready,
            "total_ms": t_first_byte - t0,
            "stdout": (out.stdout or "").strip(),
            "exit_code": getattr(out, "exit_code", None),
        }
    )


if __name__ == "__main__":
    run_once_wrapper("bead", main)

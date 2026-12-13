"""E2B cold-start + echo hello.

Docs: https://e2b.dev/docs (validated via context7 /e2b-dev/code-interpreter, 2026-04-15).
SDK: `pip install e2b` for the general-purpose shell sandbox.
Auth: E2B_API_KEY from https://e2b.dev/dashboard (no card at signup).
"""

from __future__ import annotations


from sandboxes.common import emit, load_env, now_ms, require_key, run_once_wrapper


def run_probe(provider: str, **options) -> None:
    from e2b import Sandbox  # imported after env load so SDK sees the key

    t0 = now_ms()
    with Sandbox.create(timeout=60, **options) as sandbox:
        t_ready = now_ms()
        out = sandbox.commands.run("echo hello")
        t_first_byte = now_ms()

    emit(
        {
            "provider": provider,
            "status": "ok",
            "cold_ms": t_ready - t0,
            "first_byte_ms": t_first_byte - t_ready,
            "total_ms": t_first_byte - t0,
            "stdout": (out.stdout or "").strip(),
            "exit_code": getattr(out, "exit_code", None),
        }
    )


def main() -> None:
    load_env()
    require_key("E2B_API_KEY")
    run_probe("e2b")


if __name__ == "__main__":
    run_once_wrapper("e2b", main)

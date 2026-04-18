"""Cloudflare Sandbox cold-start + echo hello via the bridge Worker HTTP API.

Docs: https://developers.cloudflare.com/sandbox/bridge/http-api/ (validated 2026-04-16).
Source: https://developers.cloudflare.com/sandbox/tutorials/openai-agents/
Auth: Bearer token minted during bridge Worker deploy; env vars:
  - CLOUDFLARE_SANDBOX_WORKER_URL  (e.g. https://sandbox-bridge.<sub>.workers.dev)
  - CLOUDFLARE_SANDBOX_API_KEY
The bridge exposes:
  POST   /v1/sandbox              -> {"id": "..."}
  POST   /v1/sandbox/:id/exec     -> text/event-stream (stdout|stderr|exit|error)
  DELETE /v1/sandbox/:id
"""

from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import emit, load_env, now_ms, require_key, run_once_wrapper  # noqa: E402


def _parse_sse(chunks: list[str]) -> tuple[bytes, int | None]:
    """Walk SSE text frames. Return (stdout_bytes, exit_code)."""
    stdout = bytearray()
    exit_code: int | None = None
    event: str | None = None
    for line in "".join(chunks).splitlines():
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            payload = line[5:].strip()
            if event == "stdout":
                try:
                    stdout += base64.b64decode(payload)
                except Exception:  # noqa: BLE001
                    pass
            elif event == "exit":
                try:
                    exit_code = json.loads(payload).get("exit_code")
                except json.JSONDecodeError:
                    pass
        elif line == "":
            event = None
    return bytes(stdout), exit_code


def main() -> None:
    load_env()
    worker_url = require_key("CLOUDFLARE_SANDBOX_WORKER_URL").rstrip("/")
    api_key = require_key("CLOUDFLARE_SANDBOX_API_KEY")
    import httpx  # imported after env load to keep skip path fast

    headers = {"Authorization": f"Bearer {api_key}"}

    t0 = now_ms()
    with httpx.Client(timeout=60.0, headers=headers) as client:
        create = client.post(f"{worker_url}/v1/sandbox")
        create.raise_for_status()
        sandbox_id = create.json()["id"]
        t_ready = now_ms()

        try:
            body = {"argv": ["sh", "-lc", "echo hello"], "timeout_ms": 10000}
            # SSE stream: collect frames until the terminal exit/error event.
            chunks: list[str] = []
            with client.stream(
                "POST",
                f"{worker_url}/v1/sandbox/{sandbox_id}/exec",
                json=body,
            ) as resp:
                resp.raise_for_status()
                for chunk in resp.iter_text():
                    chunks.append(chunk)
            stdout, exit_code = _parse_sse(chunks)
            t_first_byte = now_ms()
        finally:
            client.delete(f"{worker_url}/v1/sandbox/{sandbox_id}")

    emit(
        {
            "provider": "cloudflare",
            "status": "ok",
            "cold_ms": t_ready - t0,
            "first_byte_ms": t_first_byte - t_ready,
            "total_ms": t_first_byte - t0,
            "stdout": stdout.decode(errors="replace").strip(),
            "exit_code": exit_code,
        }
    )


if __name__ == "__main__":
    run_once_wrapper("cloudflare", main)

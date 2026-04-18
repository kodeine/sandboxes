"""AgentMail helper — create a per-session inbox and fetch email verification codes.

Uses raw HTTPS + Bearer auth because the `agentmail` Python SDK v0.4.15 doesn't
authenticate correctly with the API keys issued by https://console.agentmail.to
(returns 401 via SDK but HTTP 200 via Bearer — verified 2026-04-15).

Env required:
    AGENTMAIL_API_KEY  - get at https://console.agentmail.to → API Keys

Docs: https://docs.agentmail.to/ — API base https://api.agentmail.to
"""

from __future__ import annotations

import os
import re
import sys
import time
from typing import Any

import requests

API_BASE = "https://api.agentmail.to"


def _auth_headers() -> dict[str, str]:
    key = os.environ.get("AGENTMAIL_API_KEY")
    if not key:
        raise RuntimeError("AGENTMAIL_API_KEY not set")
    return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def create_inbox(label: str = "sandbox-blog-2026") -> dict[str, Any]:
    """Create a fresh inbox. Returns {inbox_id, address} (address == inbox_id)."""
    r = requests.post(
        f"{API_BASE}/v0/inboxes",
        headers=_auth_headers(),
        json={"display_name": label},
        timeout=30,
    )
    r.raise_for_status()
    data = r.json()
    inbox_id = data.get("inbox_id") or data.get("email") or data.get("id")
    print(f"[agentmail] created inbox {inbox_id}", file=sys.stderr)
    return {"inbox_id": inbox_id, "address": inbox_id, "raw": data}


def list_messages(inbox_id: str) -> list[dict]:
    r = requests.get(
        f"{API_BASE}/v0/inboxes/{inbox_id}/messages",
        headers=_auth_headers(),
        timeout=30,
    )
    r.raise_for_status()
    payload = r.json()
    return payload.get("messages") or payload.get("items") or []


def wait_for_code(
    inbox_id: str,
    timeout_seconds: int = 120,
    poll_interval: float = 3.0,
    sender_contains: str | None = None,
) -> str | None:
    """Poll the inbox for a 4-8 digit verification code. Returns the code or None."""
    deadline = time.time() + timeout_seconds
    seen_ids: set[str] = set()
    code_re = re.compile(r"\b(\d{4,8})\b")

    while time.time() < deadline:
        for m in list_messages(inbox_id):
            mid = m.get("message_id") or m.get("id")
            if mid in seen_ids:
                continue
            if mid:
                seen_ids.add(mid)
            sender = m.get("from_") or m.get("from_address") or m.get("sender") or ""
            if sender_contains and sender_contains not in sender:
                continue
            body = (m.get("extracted_text") or m.get("text") or "") + " " + (m.get("subject") or "")
            match = code_re.search(body)
            if match:
                print(f"[agentmail] got code {match.group(1)} from {sender}",
                      file=sys.stderr)
                return match.group(1)
        time.sleep(poll_interval)

    print(f"[agentmail] timed out after {timeout_seconds}s", file=sys.stderr)
    return None


if __name__ == "__main__":
    from common import load_env

    load_env()
    inbox = create_inbox("sandbox-blog-smoke")
    print(f"Inbox address: {inbox['address']}")
    print("Send an email to this address, then press Enter to wait for a code...")
    input()
    code = wait_for_code(inbox["inbox_id"], timeout_seconds=60)
    print(f"Code: {code}")

"""Anthropic Claude Agent SDK — invoke the local `claude` CLI subprocess.

This tests Anthropic's Scope-B sandbox (the one Claude Code uses for every
Bash tool call: bubblewrap on Linux, Seatbelt on macOS via sandbox-runtime).

KEY INSIGHT: query() spawns the local `claude` CLI which authenticates via
the user's Claude Code subscription, NOT via ANTHROPIC_API_KEY. So this
test runs FREE for any user with an active Claude Code login — no API
credits consumed.

Times wall-clock from the first SDK call to the first tool result block,
isolating "how long does Claude Code's local sandbox take to run a shell
command via the agent loop."

Run:
    uv run python -m sandboxes.anthropic_sdk_hello
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import emit, now_ms, run_once_wrapper  # noqa: E402


async def run_once_async() -> None:
    from claude_agent_sdk import (  # type: ignore[import-not-found]
        ClaudeAgentOptions,
        query,
    )

    options = ClaudeAgentOptions(
        allowed_tools=["Bash"],
        # Skip permission prompts — we're benchmarking, not using interactively.
        permission_mode="bypassPermissions",
    )

    prompt = (
        "Run the bash command: echo hello\n"
        "Then stop. Do not explain or comment. Just run it once."
    )

    t0 = now_ms()
    first_tool_use_at: float | None = None
    first_tool_result_at: float | None = None
    final_at: float | None = None
    saw_hello = False

    async for message in query(prompt=prompt, options=options):
        # The async iterator yields ContentBlock-style messages and tool events.
        msg_type = type(message).__name__
        if msg_type == "AssistantMessage":
            for block in getattr(message, "content", []) or []:
                btype = type(block).__name__
                if btype == "ToolUseBlock" and first_tool_use_at is None:
                    first_tool_use_at = now_ms()
        elif msg_type == "UserMessage":
            for block in getattr(message, "content", []) or []:
                btype = type(block).__name__
                if btype == "ToolResultBlock":
                    if first_tool_result_at is None:
                        first_tool_result_at = now_ms()
                    raw = getattr(block, "content", None) or ""
                    if isinstance(raw, list):
                        raw = "".join(
                            getattr(c, "text", "") or ""
                            for c in raw
                        )
                    if "hello" in str(raw).lower():
                        saw_hello = True
        elif msg_type == "ResultMessage":
            final_at = now_ms()
            break

    final_at = final_at or now_ms()
    emit(
        {
            "provider": "anthropic_claude_agent_sdk_local",
            "status": "ok" if saw_hello else "no-hello-in-output",
            "to_first_tool_use_ms": (first_tool_use_at - t0) if first_tool_use_at else None,
            "to_first_tool_result_ms": (first_tool_result_at - t0) if first_tool_result_at else None,
            "total_ms": final_at - t0,
            "saw_hello": saw_hello,
            "auth": "local-claude-cli (subscription, not API)",
        }
    )


def main() -> None:
    asyncio.run(run_once_async())


if __name__ == "__main__":
    run_once_wrapper("anthropic_claude_agent_sdk_local", main)

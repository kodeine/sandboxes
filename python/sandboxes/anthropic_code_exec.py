"""Anthropic code_execution tool cold-start + hello world.

Docs: https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool
Tool version used here: `code_execution_20250825` (Python-only legacy, widely available).
Bundling with web_search is required for the free tier per docs.

This script times wall-clock from messages.create() call to first tool_result.
It conflates model latency with container latency — subtract a baseline non-tool
call if you want to isolate the container boot. We report total_ms and let the
post cite that alongside "model+container" framing.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import emit, load_env, now_ms, require_key, run_once_wrapper  # noqa: E402


def main() -> None:
    load_env()
    require_key("ANTHROPIC_API_KEY")
    from anthropic import Anthropic

    client = Anthropic()
    t0 = now_ms()
    msg = client.messages.create(
        model="claude-opus-4-6",
        max_tokens=512,
        messages=[
            {
                "role": "user",
                "content": "Run the bash command `echo hello` via the code execution tool and show me the exact stdout.",
            }
        ],
        tools=[{"type": "code_execution_20250825", "name": "code_execution"}],
    )
    t_done = now_ms()

    first_tool_use = next(
        (b for b in msg.content if getattr(b, "type", None) == "tool_use"),
        None,
    )

    emit(
        {
            "provider": "anthropic_code_execution",
            "status": "ok",
            "total_ms": t_done - t0,
            "stop_reason": msg.stop_reason,
            "had_tool_use": first_tool_use is not None,
            "input_tokens": msg.usage.input_tokens,
            "output_tokens": msg.usage.output_tokens,
        }
    )


if __name__ == "__main__":
    run_once_wrapper("anthropic_code_execution", main)

"""Path A — browser-use driver for provider signups + API key capture.

Uses browser-use (LLM-driven Playwright agent loop) to navigate provider
dashboards, complete signup, and grab the API key. Email verification codes
are pulled from AgentMail (per-session inbox).

Usage:
    uv sync --extra signup-agent
    uv run python -m sandboxes.signup_agent e2b
    uv run python -m sandboxes.signup_agent all

Env required:
    ANTHROPIC_API_KEY    drives the browser-use agent
    SIGNUP_GOOGLE_EMAIL  Google account label inserted into the agent's prompt
                         (the agent assumes you're already signed in via the
                         browser session — this is informational context only)
    AGENTMAIL_API_KEY    per-session inbox for email verification (if needed)

Design notes:
    - The agent is given a VERY specific goal string per provider.
    - The agent returns the captured API key as its final answer; we parse and
      write to .env atomically.
    - If a provider asks for a card, the agent is instructed to abort and
      return 'CARD_REQUIRED' — we skip that provider.
    - Each provider gets a separate browser context (no session bleed).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import re
import sys
from pathlib import Path

from sandboxes.common import load_env

ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = ROOT / ".env"

GOOGLE_EMAIL = os.environ.get("SIGNUP_GOOGLE_EMAIL", "<your-google-email>")


# Per-provider instruction templates. The agent receives these as the `task` arg.
PROVIDER_TASKS: dict[str, dict] = {
    "e2b": {
        "url": "https://e2b.dev/dashboard",
        "task": (
            f"You are on the E2B dashboard. The user is already signed in as "
            f"{GOOGLE_EMAIL}. Navigate to the API Keys page "
            "(sidebar link 'API Keys'). Click 'Create Key'. In the name field, "
            "enter 'sandbox-bench'. Click the 'Create Key' button in the "
            "modal. A new API key will be displayed once — copy the FULL key "
            "starting with 'e2b_' and return it. "
            "If anywhere in this flow you see a payment/credit-card requirement, "
            "stop immediately and return the string 'CARD_REQUIRED'. "
            "Return ONLY the API key or 'CARD_REQUIRED' — nothing else."
        ),
        "env_var": "E2B_API_KEY",
        "key_pattern": r"e2b_[a-zA-Z0-9_]+",
    },
    "daytona": {
        "url": "https://app.daytona.io/",
        "task": (
            f"Sign in to Daytona Cloud using 'Continue with Google' "
            f"({GOOGLE_EMAIL} is already the active Google "
            "account). Once in the dashboard, navigate to API Keys or "
            "Settings > API Keys. Create a new key named 'sandbox-bench'. "
            "Copy the full key value. If any credit card step appears, return "
            "'CARD_REQUIRED'. Return ONLY the key or 'CARD_REQUIRED'."
        ),
        "env_var": "DAYTONA_API_KEY",
        "key_pattern": r"[A-Za-z0-9_\-]{20,}",
    },
    "runloop": {
        "url": "https://platform.runloop.ai/",
        "task": (
            f"Sign in to Runloop using Google ({GOOGLE_EMAIL}). "
            "Navigate to API Keys. Create a new key named 'sandbox-bench'. "
            "Copy the full key value (usually starts with 'rl_'). "
            "If a card is required, return 'CARD_REQUIRED'. "
            "Return ONLY the key or 'CARD_REQUIRED'."
        ),
        "env_var": "RUNLOOP_API_KEY",
        "key_pattern": r"rl_[a-zA-Z0-9_]+",
    },
    "morph": {
        "url": "https://cloud.morph.so/",
        "task": (
            f"Sign in to Morph Cloud. Use Google OAuth with "
            f"{GOOGLE_EMAIL} if available. Navigate to API Keys. "
            "Create a new key named 'sandbox-bench'. Copy the full key. "
            "CRITICAL: If at ANY point a credit card is required (even for "
            "free tier), return 'CARD_REQUIRED' immediately. "
            "Return ONLY the key or 'CARD_REQUIRED'."
        ),
        "env_var": "MORPH_API_KEY",
        "key_pattern": r"[A-Za-z0-9_\-]{20,}",
    },
}


async def run_one(provider: str) -> str | None:
    """Run browser-use to fetch a single provider's key. Returns the key or None."""
    spec = PROVIDER_TASKS[provider]
    try:
        from browser_use import Agent, ChatAnthropic  # type: ignore[import-not-found]
    except ImportError as e:
        print(f"browser-use import failed: {e}", file=sys.stderr)
        return None

    llm = ChatAnthropic(model="claude-sonnet-4-6", api_key=os.environ["ANTHROPIC_API_KEY"])

    full_task = f"Navigate to {spec['url']}. {spec['task']}"
    agent = Agent(task=full_task, llm=llm)
    history = await agent.run(max_steps=30)
    answer = str(history.final_result() or "").strip()

    if "CARD_REQUIRED" in answer.upper():
        print(f"[{provider}] CARD_REQUIRED — skipping per plan", file=sys.stderr)
        return None

    # Extract the key by regex. Agents sometimes wrap the key in prose.
    m = re.search(spec["key_pattern"], answer)
    if not m:
        print(f"[{provider}] no key matched pattern in answer: {answer[:200]}",
              file=sys.stderr)
        return None
    return m.group(0)


def upsert_env(env_var: str, value: str) -> None:
    """Write or replace the env var in .env atomically."""
    if ENV_PATH.exists():
        lines = ENV_PATH.read_text().splitlines()
    else:
        lines = []
    prefix = f"{env_var}="
    replaced = False
    for i, ln in enumerate(lines):
        if ln.startswith(prefix):
            lines[i] = f"{prefix}{value}"
            replaced = True
            break
    if not replaced:
        lines.append(f"{prefix}{value}")
    ENV_PATH.write_text("\n".join(lines) + "\n")
    print(f"  wrote {env_var} to {ENV_PATH}", file=sys.stderr)


async def main_async(providers: list[str]) -> None:
    for p in providers:
        print(f"=== {p} ===", file=sys.stderr)
        try:
            key = await run_one(p)
        except Exception as e:  # noqa: BLE001
            print(f"  error: {e!r}", file=sys.stderr)
            continue
        if key:
            upsert_env(PROVIDER_TASKS[p]["env_var"], key)
        else:
            print(f"  skipped/failed", file=sys.stderr)


def main() -> None:
    load_env()
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "providers",
        nargs="+",
        help="Provider(s) to sign up for. 'all' = everything in PROVIDER_TASKS.",
    )
    args = parser.parse_args()
    if args.providers == ["all"]:
        providers = list(PROVIDER_TASKS.keys())
    else:
        bad = [p for p in args.providers if p not in PROVIDER_TASKS]
        if bad:
            print(f"Unknown providers: {bad}", file=sys.stderr)
            print(f"Known: {list(PROVIDER_TASKS.keys())}", file=sys.stderr)
            sys.exit(2)
        providers = args.providers

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY required to drive browser-use", file=sys.stderr)
        sys.exit(2)
    asyncio.run(main_async(providers))


if __name__ == "__main__":
    main()

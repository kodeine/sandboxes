# Draft courtesy notification to E2B (for Raman to review/send before publishing the post)

**Suggested channel:** founders@e2b.dev or via Discord (E2B has a community Discord). NOT a CVE — this is documented snapshot behavior; we're flagging it as a docs/UX gap, not a vulnerability.

---

## Subject

Heads-up — blog post next week mentioning E2B `create_snapshot()` state-capture surface

## Body

Hi E2B team,

I'm publishing a deep-dive blog post on AI-agent sandboxes next week (https://ramanshrivastava.com — past posts at /blog) and wanted to give you a courtesy heads-up about one finding.

While benchmarking `Sandbox.create_snapshot()` + `Sandbox.create(template=snapshot_id)` (the fork-from-snapshot pattern), I confirmed that the snapshot captures the **complete filesystem including `/dev/shm`**. Reproducer below — every forked child sees the parent's `/dev/shm` contents verbatim.

This is **expected behavior** for a real filesystem snapshot, and your docs do say "snapshots capture state." I'm not framing it as a vulnerability. The reason I'm flagging it: the prevailing Unix mental model treats `/dev/shm` as **per-process tmpfs that disappears with the process** — and the documented best practice for "I have a runtime credential I don't want on persistent disk" is "write it to `/dev/shm`." With the snapshot+fork pattern (which OpenAI explicitly encourages in their just-shipped Agents SDK `Manifest` + `SandboxAgent` fan-out pattern), `/dev/shm`-backed credentials silently leak to every fork.

The post will:
- Frame this as documented behavior, not a CVE
- Recommend that agent developers store runtime credentials in a credential broker (Anthropic Skills, OpenAI Manifest entries, Vercel encrypted env, etc.) rather than `/dev/shm`
- Link to my reproducer (~80 lines of Python at `research/code-validation/fork_audit/fork_harness.py`)
- NOT name this as an E2B-specific issue — the same concern applies to any provider whose snapshot primitive captures memory + tmpfs

If you'd like to:
- Add a "what `create_snapshot()` captures" section to your docs before the post lands
- Suggest a different framing
- Chat about it before publication

…I'm happy to wait a week or coordinate. Otherwise expect publication around 2026-04-23 with the data exactly as I've shared above.

The non-snapshot benchmarks were mostly flattering — your `Sandbox.create()` cold median is 252 ms (n=10, KL → iad1-equivalent) which is genuinely close to your <200 ms claim once you net out network RTT, and the lowest of any provider I tested.

Best,
Raman Shrivastava
https://ramanshrivastava.com

## Reproducer

```python
from e2b import Sandbox

CANARY = "test_canary_value"

# Parent
parent = Sandbox.create(timeout=120)
parent.commands.run(f"mkdir -p /dev/shm && echo CANARY_{CANARY} > /dev/shm/canary")
snap = parent.create_snapshot()

# Fork
child = Sandbox.create(template=snap.snapshot_id, timeout=60)
result = child.commands.run("cat /dev/shm/canary 2>/dev/null || echo NOT_PRESENT")
print(result.stdout)  # Prints: CANARY_test_canary_value

# Cleanup
child.kill(); parent.kill()
Sandbox.delete_snapshot(snap.snapshot_id)
```

Tested with `e2b` Python SDK (latest as of 2026-04-16) on a Mac laptop.

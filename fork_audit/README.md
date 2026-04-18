# Snapshot-fork state-leak audit

Primary research for the blog post's "what the docs don't tell you" section.

## The claim being tested

Every provider offering fork-from-snapshot in 2026 (E2B, Morph, Runloop, Vercel Sandbox) sells "warm forks" as a feature. The question: **does state cross the fork boundary in ways the docs don't warn about?**

## Four tests

1. **`test_devshm.py`** — write a canary to `/dev/shm/canary` in parent, fork N children, check whether children see the parent's canary.
2. **`test_entropy.py`** — fork 1,000 children from the same snapshot, each calls `getrandom(32)` immediately. Check for collisions, low-entropy prefixes, or reseed lag (the 2008 Debian OpenSSL severity framing).
3. **`test_env.py`** — set `EXFIL_TOKEN=<uuid>` in parent, fork children, check `/proc/1/environ` and `/proc/self/environ` for token persistence.
4. **`test_fdtable.py`** — parent opens a file descriptor, snapshots, forks — child attempts `os.read(fd)` / `fstat(fd)` / `/proc/self/fd/<n>` readlink. Red = child inherits fd.

## Methodology

- All tests run INSIDE the provider's sandbox via the provider's own fork/snapshot primitive.
- No attack against the host, no attempt to escape. This is an audit of documented product behavior.
- Per the plan: run Docker-local pre-gate first (`docker_local_pregate.py`). If all 4 come back null there, we pivot to the p99 CDF angle and re-plan.

## Disclosure

Any red finding gets notified to the vendor before publication. Reproducer + courtesy timeline.

## Output

- `results_fork.json` — raw + derived per (provider, test)
- `results_fork.md` — human-readable matrix cited directly in the post

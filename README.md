# sandboxes

Cold-start benchmarks and snapshot-fork state-leak audits across the AI agent sandbox providers OpenAI integrated into the [Agents SDK](https://openai.com/index/the-next-evolution-of-the-agents-sdk/) on 2026-04-15: **Blaxel, Cloudflare, Daytona, E2B, Modal, Runloop, Vercel** — plus a few extras (Fly Sprites, Anthropic Claude Agent SDK via local subscription, just-bash, GKE Sandbox).

Companion to the blog post: [Sandboxes for AI agents: what I measured across seven providers](https://ramanshrivastava.com/blog/sandboxes-for-ai-agents).

## What's in here

- `python/sandboxes/` — one `*_hello.py` per provider; `benchmark.py` orchestrator with declarative provider registry.
- `typescript/sandboxes/` — same shape for providers whose SDK is TS-native (Vercel, Blaxel, just-bash).
- `fork_audit/` — `fork_harness.py` runs four state-leak probes (`/dev/shm`, `/tmp`, env-as-file, `getrandom` correlation) against each provider's snapshot-fork primitive.
- `k8s/` — pod manifests for runc / bubblewrap / gVisor measurements on a GKE cluster.
- `infra/gvisor-pool.ts` — Pulumi staging file for spinning a GKE Sandbox node pool just long enough to measure tier-4 cold-start.
- `local/` — local-tier benchmarks (`sandbox-exec` on macOS, Docker, Deno) with no cloud cost.
- `run_all.sh` — single command that runs every measurement and writes JSON artifacts.

## Coverage matrix (as of 2026-04-17)

| Provider | Cold-start (firsthand) | Fork audit (`/dev/shm`) | Notes |
|---|---|---|---|
| **E2B** | N=10, median 756 ms | **LEAKS** (6 children) | `Sandbox.create(template=snapshot_id)` |
| **Vercel Sandbox** | N=10, median 853 ms | not leaked (4 children) | `Sandbox.create({source:{type:"snapshot",snapshotId}})` |
| **Blaxel** | N=10, median 1,011 ms | — | OpenAI integration; no documented snapshot API |
| **Modal** | N=10, median 1,283 ms | not leaked (4 children) | `snapshot_filesystem()` → new Image |
| **Daytona** | N=10, median 1,426 ms | — | fork primitive not yet audited |
| **Runloop** | N=10, median 2,697 ms | not leaked (10 children) | devbox snapshot via `runloop-api-client` |
| **Fly Sprites** | create 398 ms / checkpoint 1,133 ms / restore 227 ms | — | in-place restore, not sibling fork |
| **Anthropic Claude Agent SDK** (local subscription) | N=9, model RTT 9.7 s, sandbox-only 900 ms | n/a | scope = local tool exec, not fork |
| **Anthropic `code_execution`** (managed) | cite-only (credit balance $0) | n/a | — |
| **Cloudflare Sandbox** | cite-only (no free tier; needs $5/mo Workers Paid) | cite-only | bridge Worker required |
| **Morph Cloud** | cite-only (signup TBD) | cite-only | distinct from Morph Fast Apply (`morphllm.com`) |
| **OpenAI Code Interpreter** | cite-only ($0.03/session) | n/a | — |

**Headline finding:** E2B's snapshot-fork captures `/dev/shm` byte-for-byte; Modal, Vercel, and Runloop don't. Same probe, four providers, two answers. Most agent secrets-management advice silently assumes the Modal/Vercel/Runloop model. See `LEARNINGS.md` for the dated research log.

## Quick start

Requirements: [uv](https://docs.astral.sh/uv/) for Python, [pnpm](https://pnpm.io/) for TypeScript.

```bash
# 1. Install
(cd python && uv sync)
(cd typescript && pnpm install)

# 2. Add credentials
cp .env.example .env
# Edit .env — fill any provider you can access without a credit card.
# The harness skips providers whose keys are missing.

# 3. Validate keys (optional, but cheap)
(cd python && uv run python -m sandboxes.check_keys)

# 4. Run everything
bash run_all.sh
```

`run_all.sh` runs (in order):

1. local-tier benchmarks (no cloud needed)
2. Docker fork-audit pre-gate (validates the probe methodology locally)
3. cloud cold-start benchmark across every provider with valid credentials (N=10, merged into `results.json`)
4. snapshot-fork state-leak audit (writes `fork_audit/results_fork.json`)
5. GKE pod-tier benchmarks if `kubectl` is configured (gate on a specific cluster with `EXPECTED_KUBE_CONTEXT=...`)

Pass `--skip-k8s` or `--skip-fork` to subset.

### Optional extras

```bash
# Path A — agentic browser signup (Playwright + browser-use)
(cd python && uv sync --extra signup-agent)
SIGNUP_GOOGLE_EMAIL=you@example.com uv run python -m sandboxes.signup_agent e2b
```

## Adding a provider

The benchmark uses a declarative registry in `python/sandboxes/benchmark.py`:

```python
PROVIDERS: list[Provider] = [
    _py("sandboxes.e2b_hello", "E2B Firecracker microVM"),
    _py("sandboxes.your_provider_hello", "Description"),
    # ...
]
```

To add a provider:

1. Write `python/sandboxes/<provider>_hello.py` (or TS equivalent under `typescript/sandboxes/`). Emit one JSON line on stdout with `{"provider": "...", "status": "ok"|"skipped"|..., "cold_ms": ..., "total_ms": ...}`. See `e2b_hello.py` for the canonical shape.
2. Register the provider in `benchmark.py`'s `PROVIDERS` list.
3. Add the env var(s) the provider needs to `.env.example` and `check_keys.py`.
4. Add a fork-audit adapter in `fork_audit/fork_harness.py` if the provider exposes a snapshot/fork primitive.

## Methodology caveats

These benchmarks come with sharp limits — read the `LEARNINGS.md` log and the blog post's "what these numbers are NOT" section before quoting any number.

- **Single-region, single-laptop.** Numbers are RTT-loaded against my client position. Net out ~150 ms before comparing to vendor claims.
- **N=10 is a typical-shape benchmark, not a tail-latency study.** For p99 / p99.9 work, run thousands of iterations across multiple time-of-day windows.
- **Vendor cold-start claims often time a narrower operation.** "API responds with sandbox ID" is honest control-plane latency; my probe times "sandbox executes my first command and returns bytes." Different things, both useful.
- **Entropy probe is small-sample.** n=4-10 children per provider can only detect catastrophic RNG failure (the Debian-2008 class), not statistical correlation under fanout. Audit separately at scale if you care.

## Provenance

Every entry in `results.json` and `fork_audit/results_fork.json` is stamped with the git SHA of the harness used and an ISO timestamp. The orchestrator merges per-provider, so re-running one provider doesn't clobber the others.

## License

MIT.

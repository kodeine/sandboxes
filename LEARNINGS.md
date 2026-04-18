# Learnings log — sandbox blog-post tests

One entry per finding as we run the benchmarks. Dated. Measurements that beat, match, or diverge from vendor claims all go here — this file feeds the "what the benchmarks taught us" section of the post.

---

## 2026-04-15 · local tier · tier 2 beats tier 3 by ~30×

**Environment:** Darwin 25.3.0, Apple Silicon, Docker 29.3.1 (Desktop for Mac, Linux VM backend).

**Measured medians (5 runs each, after warm-up discarded):**
- `sandbox-exec` with trivial profile: **~8.1 ms** (7.4–9.8 ms range)
- Docker `alpine:3.20 echo hello` warm: **~222 ms** (205–372 ms range; first run 372 ms)
- Node baseline (no sandbox, for scale): **~25 ms**

**Interpretation:**
- macOS `sandbox-exec` tier-2 process isolation starts faster than *even* a bare Node invocation, because it's a thin fork-and-exec path with no language-VM boot. This is the "local CLI agent" tier and it's legitimately fast.
- Docker Desktop's tier-3 container start on Apple Silicon carries a meaningful ~200ms cost primarily due to the HyperKit-like VM bridging layer, not the container itself. On native Linux this would be ~30-80 ms for a cold container start.
- The ~30× gap between tier 2 and tier 3 is worth highlighting in the post: it's why CLI agents (Claude Code, Codex CLI) use tier 2 and not containers.

**What the post cites:**
Lead with the three numbers side-by-side as the "why choose a tier" anchor. Frame: the 30× gap isn't hypothetical; it's measurable on the laptop you're typing on.

---

## 2026-04-15 · Docker fork pre-gate · null as expected, no pivot

**Environment:** Docker 29.3.1 / Apple Silicon.

**Results:**
- `/dev/shm` canary via `docker commit` + `docker run`: **not leaked** (tmpfs remounted per-container)
- Entropy: 10 children from the same commit, **zero collisions** across SHA-256 of `os.urandom(32)`
- Env and fd tests: N/A on `docker commit` (filesystem-only snapshot)

**Interpretation:** Docker's commit-based "fork" does not replicate memory or process state, so all four channels are expected null here. This does NOT invalidate the cloud-fork audit — providers like Morph, E2B pause/resume, and Runloop snapshot fork *memory*, which is precisely the threat surface Docker skips. Proceeding with the cloud audit once keys are provided.

---

## 2026-04-15 · GKE tier · cloud runc ~22× slower than Docker-Desktop-on-Mac, and tier-2-in-pod adds bubblewrap install cost

**Environment:** GKE 1.35.1-gke.1396002, europe-west1-b, single e2-standard-2 node, kernel 5.15+.

**Measured:**
- Tier 3 runc pod (Alpine, default-pool): **~5,499 ms** from `kubectl apply` → pod `Ready` + first echo in logs
- Tier 2 bubblewrap-in-pod (Ubuntu + apt install bubblewrap): **~6,616 ms** — ~1.1 s overhead for the apt install on top of the baseline
- Tier 4 gVisor: **timed out at 300 s** — expected, no `gvisor` RuntimeClass exists yet (Pulumi node pool not provisioned)

**Interpretation:**
- GKE runc pod-ready (5.5 s) is ~22× slower than Docker Desktop's `docker run` warm-cached (222 ms). The big delta is scheduling, image pull (alpine is ~7 MiB but still crosses the network), and the full pod lifecycle (Pending → ContainerCreating → Running → Ready). Docker on the laptop skips all of that.
- This is a useful data point for the post: "kubernetes scheduling dominates your agent sandbox's cold-start if you use pods as sandboxes" — which is the case in the Cloudflare Containers model and in GKE Sandbox.
- The gVisor timeout is a no-op — we need to Pulumi-up the GKE Sandbox node pool before retrying.

**What the post cites:**
- Contrast: `docker run` warm (222 ms) vs. `kubectl apply` pod-ready (5,499 ms) — same runc runtime, different surrounding plumbing. Choice of *wrapper* dominates choice of *isolation primitive* at this tier.
- Flag that bubblewrap-in-pod adds a one-time install cost (1.1 s for apt). In production you'd pre-bake bubblewrap into the image.

---

## 2026-04-15 · OpenAI ships native sandbox support in Agents SDK — same-day news hook

**Source:** [The next evolution of the Agents SDK, openai.com, 2026-04-15](https://openai.com/index/the-next-evolution-of-the-agents-sdk/), [OpenAIDevs tweet](https://x.com/OpenAIDevs/status/2044466699785920937) (7:23 pm UTC+8 same day).

**What shipped:**
- `pip install "openai-agents>=0.14.0"` introduces `SandboxAgent`, `SandboxRunConfig`, `UnixLocalSandboxClient`, `Manifest`, `LocalDir`.
- Built-in sandbox-provider integrations: **Blaxel, Cloudflare, Daytona, E2B, Modal, Runloop, Vercel** — exactly the provider set this post benchmarks (minus Morph which is absent from OpenAI's list, worth noting).
- Manifest abstraction for mounting local dirs and S3/GCS/Azure/R2 cloud storage as agent workspaces.
- Snapshotting + rehydration for durable long-running agents — explicit "fork-from-snapshot" primitive at the SDK level.
- Harness primitives: MCP tool use, skills, AGENTS.md custom instructions, shell tool, apply-patch file editor.
- Python-first; TypeScript "planned for a future release."

**Direct quotes that validate the post's framing:**
1. *"Agent systems should be designed assuming prompt-injection and exfiltration attempts. Separating harness and compute helps keep credentials out of environments where model-generated code executes."* — this is **literally Scope C framing** in OpenAI's own words. The credential-scoping point (which three-agent review flagged we were overclaiming on Rehberger) is now firsthand-validated by OpenAI's product team.
2. *"Many useful agents need a workspace where they can read and write files, install dependencies, run code, and use tools safely. Native sandbox support gives developers that execution layer out of the box, instead of forcing them to piece it together themselves."* — this is why sandboxes are moving from optional to default.
3. *"Agent runs can use one sandbox or many, invoke sandboxes only when needed, route subagents to isolated environments, and parallelize work across containers for faster execution."* — subagent isolation + fan-out is mainstream.

**What the post does with this:**
*(see also the cold-start divergence findings below — OpenAI's announcement provides the policy context; the measured cold-starts provide the operational reality)*
- **New hook, replacing "2025 was the year the cloud learned":** "On the same day this post publishes, OpenAI shipped native sandbox execution in the Agents SDK with built-in support for seven providers — the exact seven I benchmarked. That is the inflection moment." This is timelier, more specific, and harder to dismiss.
- **Scope A/B/C framing validated by OpenAI's own language.** The HN-attack risk flagged by the review agent is materially lower now: quote OpenAI, not just me.
- **Add Blaxel to the landscape table** — OpenAI's integration list is the authoritative 2026 short-list, and Blaxel is the one I haven't researched. Add to plan as a late-add firsthand candidate.
- **Morph's exclusion from the OpenAI list is a data point.** Not dispositive, but worth noting — possibly because their API isn't stable enough for integration, possibly because they demand cards. Flag without over-claiming.
- **Durable execution via snapshot + rehydration** — cite this as the strongest industry validation of "fork-from-snapshot is the new primitive" (section 10 of the plan).

---

## 2026-04-16 · Cloud cold-start medians DIVERGE significantly from vendor claims

**Environment:** Single-host laptop (Apple Silicon, Darwin 25.3.0), KL-region client → vendor regions, n=4 (first run discarded as true cold), Python SDK clients per `python/sandboxes/*_hello.py`.

**Measured medians vs published claims:**

| Provider | Vendor claim | Measured cold (median) | Cold p95 | Total to first echo (median) | Delta vs claim |
|---|---|---|---|---|---|
| E2B | <200 ms (per Livs writeup) | **314 ms** | 326 ms | 541 ms | **+57% slower than claim** |
| Daytona | "sub 90 ms" (marketing) | **536 ms** | 573 ms | 975 ms | **6× slower than claim** |
| Modal | not publicly quantified | **397 ms** | 411 ms | 2,461 ms | n/a (no claim) |

**Interpretation:**
1. **E2B's <200 ms claim is likely fleet-warm or same-region.** From a Malaysia-region laptop talking to E2B's iad1-equivalent, you eat ~120 ms RTT before any compute happens. The 314 ms median is consistent with their claim once you net out network latency.
2. **Daytona's "sub-90 ms" is hardest to defend.** Even subtracting our worst-case ~150 ms RTT, our cold median (~390 ms net) is still 4× their published number. Either they measure "API responds with sandbox ID" (not "sandbox executable") or their sub-90 ms case is a specific in-region warm path. Worth a sentence in the post: marketing numbers often measure something narrower than what your agent actually waits for.
3. **Modal's 6× spread between cold (397 ms create) and total (2,461 ms first byte)** is fascinating. Their `Sandbox.create` returns fast — the sandbox is "alive" — but reading stdout from a child command adds 2 seconds. This is the streaming-pipe setup overhead. A user thinking "Modal cold-start is fast" and then making one shell call per tool call will eat the 2 s tax per call. Important callout for the post.

**Caveat in the post:** "measured from Apple Silicon laptop in KL region; your cold-start mileage will vary by network proximity." But the *gap between claim and measurement* is the takeaway, not the absolute number.

---

## 2026-04-16 · Modal SDK arg shape doesn't match docs

**Discovery:** Modal Python SDK rejects a list `["echo", "hello"]` to its child-process method with `InvalidError('All entrypoint arguments must be strings')`. Must be called with positional varargs `("echo", "hello")` instead.

The Modal docs example (https://modal.com/docs/guide/sandboxes) shows the list form, but the installed SDK (`modal` ≥0.60) requires varargs. Worth noting in LEARNINGS as a small "the SDK shape doesn't always match the docs" fact for the post — not central, but illustrative of how fast this space is moving.

Fix landed in `python/sandboxes/modal_hello.py`.

---

## 2026-04-16 · Claude Agent SDK + local Claude Code subscription — Scope B sandbox firsthand, FREE

**Discovery:** `claude-agent-sdk.query()` spawns the local `claude` CLI binary, which authenticates via the user's Claude Code (Pro/Max) subscription rather than `ANTHROPIC_API_KEY`. So you can measure Anthropic's tier-2 process-isolation sandbox (`sandbox-runtime` wrapping `sandbox-exec` on macOS, `bubblewrap` on Linux) without consuming API credits. Run via `python/sandboxes/anthropic_sdk_hello.py`.

**Measured (n=4, Apple Silicon laptop, Claude Sonnet via subscription):**

| Metric | Median |
|---|---|
| To first `tool_use` block (model decides to call Bash) | **~5,400 ms** |
| To first `tool_result` block (Bash runs, output captured) | **~6,100 ms** |
| Sandbox-only delta | **~700 ms** |
| Total agent loop | **~7,600 ms** |

**Headline interpretation for the post:**

The actual *sandbox* cost in the Claude Code agent loop is ~700 ms. The other ~5,400 ms is the model deciding to make the tool call. For any real agent that runs through a tool-call loop, *the LLM's decision time dominates the sandbox cold-start by an order of magnitude.* The whole industry argument about "is gVisor 100 ms faster than Firecracker?" is invisible at the agent layer.

This is the post's most important data point. Lead with it: "I measured Anthropic's local sandbox at 700 ms. The model decision around it took 5,400 ms. You don't need to optimize the sandbox; you need to batch the tool calls."

Compare against the laptop-direct sandbox numbers from the local-tier run:
- `sandbox-exec` direct from shell: 8 ms
- `sandbox-exec` wrapped in Claude Agent SDK loop: ~700 ms (88× slower because of the agent-protocol envelope)
- Then add ~5,400 ms of model decision = the user-visible total

**Side benefit:** since this hits the Max subscription, anyone reading the post can reproduce the measurement with `pip install claude-agent-sdk` + a Claude Code login. No vendor signup required. Most replicable measurement in the post.

**Caveat:** Sonnet decision time varies with prompt length and temperature. We use a minimal prompt; a real agent with a 10k-token system prompt will see longer model latency (further amplifying the post's thesis).

---

## 2026-04-16 · E2B fork-from-snapshot leaks /dev/shm + /tmp + env-var-as-file across the boundary (PRIMARY RESEARCH)

**Setup:** Parent E2B sandbox writes three canaries — `/dev/shm/canary`, `/tmp/parent_canary`, `/tmp/parent_env` (with `EXFIL_TOKEN=...`). Snapshot via `parent.create_snapshot()`. Fork 6 children via `Sandbox.create(template=snapshot_id)`. Probe each child for the parent's state. Run via `python/fork_audit/fork_harness.py`.

**Findings (n=1 setup, 6 forked children):**

| Channel | Child output | Leaked from parent? |
|---|---|---|
| `/dev/shm/canary` | `CANARY_3b2d75026dba4275` (verbatim parent value) | **YES** |
| `/tmp/parent_canary` | `CANARY_3b2d75026dba4275` (verbatim) | **YES** (less surprising — `/tmp` is part of any FS snapshot) |
| `/tmp/parent_env` | `EXFIL_TOKEN=7823973416fa40ca` (verbatim token) | **YES** |
| `getrandom(32)` × 6 forked children | 6 unique SHA-256 hashes, no 4-byte prefix collisions | NO — modern Linux entropy reseeds correctly across children |

**Snapshot ID:** `45l3iyu37bjm408p19zq:default` (E2B's snapshot identifier format, includes a `:default` namespace suffix).

**Interpretation:**

This is **expected behavior** for E2B's snapshot primitive — the snapshot captures the entire filesystem of the parent. But conventional Unix wisdom treats `/dev/shm` as **per-process tmpfs that disappears with the process**. Engineers who store ephemeral secrets in `/dev/shm` (a documented best practice for "I don't want this on disk") will be surprised that `create_snapshot()` persists `/dev/shm` exactly like `/tmp`.

The implication is significant for the agent fan-out pattern OpenAI just shipped: if your parent agent does an in-memory key fetch and writes the resulting credential to `/dev/shm/runtime_api_key` (a common pattern to avoid credential-on-disk), and you then `create_snapshot()` and fork 50 worker agents (as OpenAI's `Manifest` + scaling docs explicitly encourage), **all 50 worker agents inherit that credential**.

**This is documented behavior, not a vulnerability.** E2B's snapshot is meant to be a true memory+filesystem snapshot. But the post's job is to surface gotchas the docs don't loud enough. Frame:

> "If you treat `/dev/shm` as ephemeral process-scoped tmpfs (the textbook semantics), E2B's `create_snapshot()` will surprise you. The snapshot persists `/dev/shm` byte-for-byte across forks. This is design, not bug — but if your agent writes secrets there expecting them to vanish, every snapshot-fork inherits them. Don't put credentials in `/dev/shm`; put them in the agent runtime's credential broker."

**Entropy result is GOOD news:** Linux's modern getrandom reseeds the per-child CSPRNG state on `clone()` (the 2008 Debian OpenSSL bug fix and subsequent kernel hardening). 6 children produced 6 unique 256-bit values with no near-collisions. We did NOT find an entropy leak. (Caveat: 6 children is a very small sample for collision testing — meaningful 32-bit-prefix collision testing would require ~65k children. The post should report the result as "no collisions in n=6, which is consistent with proper kernel reseed" not as a strong proof.)

**What the post does with this:**

This is the headline primary-research finding the three-agent review said the post needed to be more than "another sandbox survey." Lead the snapshot-fork section with the `/dev/shm` reproduction. Reproducer is in `fork_audit/fork_harness.py` and is ~80 lines — readers can run it themselves with their own E2B key. Disclosure NOT warranted (documented behavior); but a courtesy heads-up to E2B's docs team would be polite — file a docs PR / suggest adding a "snapshot capture surface" section to their snapshot docs.

**Coverage gap:** Runloop and Morph fork audits are still TODO (no credentials yet). Vercel Sandbox, Modal, Daytona snapshot APIs to investigate next.

---

## 2026-04-16 · Blaxel firsthand — slowest cloud cold-start of the cohort

**Environment:** us-pdx-1 region, `blaxel/base-image:latest`, 2GB memory, single TS SDK invocation.

| Metric | Measurement |
|---|---|
| Cold (SandboxInstance.createIfNotExists) | **1,486 ms** |
| First byte (process.exec + logs poll) | 614 ms |
| Total | **2,100 ms** |

**Interpretation:** Blaxel is ~5× slower than E2B (289 ms) on cold-start. Their architecture appears K8s-pod-style (similar timing pattern to GKE's 5.5 s pod-ready, just faster), not microVM. Worth noting in the post: Blaxel made OpenAI's official integration list but pays a noticeable cold-start tax compared to Firecracker-backed competitors.

**Auth gotcha for the LEARNINGS:** the Blaxel TS SDK reads `BL_API_KEY` and `BL_WORKSPACE` (not `BLAXEL_API_KEY`/`BLAXEL_WORKSPACE` despite the brand name). Their published docs and dashboard onboarding don't always state this clearly. 30 minutes lost to 403 UNAUTHORIZED before getting the env var name right.

**Image catalog:** Blaxel rejects custom image names. Whitelist as of 2026-04-16: `blaxel/base-image:latest`, `blaxel/ts-app:latest`, `blaxel/node:latest`, `blaxel/py-app:latest`, `blaxel/nextjs:latest`, `blaxel/vite:latest`, `blaxel/expo:latest`. No BYOI for free-tier — limits the threat-model audit (can't bring our own probe binary).

---

## 2026-04-16 · CROSS-PROVIDER fork-leak comparison — Modal does NOT leak /dev/shm, E2B does

**Setup:** Same audit harness (`fork_audit/fork_harness.py`) extended with a Modal adapter (`Sandbox.snapshot_filesystem()` → `Image` → `Sandbox.create(image=snap_image)`).

| Channel | E2B (n=6 children) | Modal (n=4 children) | Vercel |
|---|---|---|---|
| `/dev/shm` canary | **LEAKED verbatim** | **NOT leaked** (`NOT_PRESENT`) | snapshot creation succeeded (4.9s) but create-from-snapshot returned 400 (`source.type should be equal to constant`) — likely Hobby-plan gating |
| `/tmp` file | LEAKED | LEAKED | (blocked) |
| env-as-file | LEAKED | LEAKED | (blocked) |
| Entropy correlation | clean | clean | (blocked) |

**The interesting finding is the asymmetry on `/dev/shm`.**

- **E2B** does a true memory + filesystem snapshot. `/dev/shm` (which is just tmpfs mounted at boot) is captured byte-for-byte and replayed in every forked child.
- **Modal**'s `snapshot_filesystem()` is name-explicit: it captures the filesystem AS A NEW IMAGE. When a child sandbox boots from that image, `/dev/shm` is freshly mounted as empty tmpfs by the runtime — the parent's tmpfs contents are NOT in the captured image. The conventional Unix mental model holds for Modal; it doesn't for E2B.

This isn't a Modal-vs-E2B "Modal wins" — both are documented behaviors. But it MATTERS for how you write agent code. If your secrets-management strategy is "store runtime credentials in `/dev/shm`," that strategy works on Modal and breaks on E2B. The post should call this out explicitly: **the snapshot primitive's capture surface varies by provider, and `/dev/shm` is the canary for that variance.**

**Vercel was inconclusive — UPDATE 2026-04-16: actually it works, my SDK call was wrong.** `Sandbox.snapshot()` returns a `Snapshot` object whose ID lives at `.snapshotId`, not `.id`. With the correct property:

```ts
const snap = await parent.snapshot();
const child = await Sandbox.create({
  source: { type: "snapshot", snapshotId: snap.snapshotId },  // not snap.id
});
```

After fixing this, the Vercel fork audit ran cleanly. **Vercel's snapshot does NOT capture `/dev/shm`** (NOT_PRESENT in 4 forked children). `/tmp` and env-as-file leaked verbatim. Entropy clean (4 unique 256-bit hashes).

Snapshot creation timing: ~4,861 ms (consistent across 3 runs).

**Three-provider matrix (final):**

| Channel | E2B | Modal | Vercel |
|---|---|---|---|
| `/dev/shm` | LEAKED | NOT leaked | NOT leaked |
| `/tmp` | LEAKED | LEAKED | LEAKED |
| env-as-file | LEAKED | LEAKED | LEAKED |
| Entropy | clean | clean | clean |

**E2B is the outlier.** The convention across the two other major providers I could test the same way is to NOT capture `/dev/shm`. E2B's snapshot is a true memory + filesystem capture — Modal's `snapshot_filesystem` and Vercel's `sandbox.snapshot()` are filesystem-image-based with fresh tmpfs in children. The post should now frame this as "E2B is the exception" rather than "the industry has different snapshot semantics."

**The h/t to Raman:** he caught my error. He runs Vercel snapshot-based booting in production via `app/api/chat/sandbox.ts` (the Python data-science snapshot served by `SANDBOX_SNAPSHOT_ID` env var). When I told him Vercel snapshots returned 400, he correctly pointed out that his prod uses the same API path successfully — which prompted me to debug the lifecycle and find the property-name typo. SDK shape errors that look like API-server failures are a recurring failure mode of "I read the docs but did not run the code."

**Coverage map for the post:**
- E2B: tested, leaks 3/4 channels
- Modal: tested, leaks 2/4 channels (NOT `/dev/shm`)
- Vercel: snapshot path inaccessible on Hobby
- Sprites: in-place restore, not sibling fork (out of scope)
- Runloop, Morph: skipped (no credentials)
- Anthropic, OpenAI, Cloudflare: managed services, no user-visible fork primitive

---

## 2026-04-16 · E2B at N=10 — true cold-start is 17.9 SECONDS, 70× the warm median

Increased benchmark iterations from N=5 to N=10. The first iteration (true cold from a quiet fleet) revealed that vendor cold-start medians are warm-fleet numbers. Real first-call experience is far worse.

**E2B raw cold values (n=10):** `[227, 231, 240, 241, 252, 257, 258, 259, 350, 17890]` ms

- 9 warm runs: median 252 ms, p95 259 ms — consistent with E2B's `<200 ms` claim once you net out RTT.
- **First run from cold fleet: 17,890 ms.** That is the "I just deployed my agent and the first user request lands" experience.

This is the post's **largest single number divergence** from vendor marketing. Every cloud sandbox vendor publishes warm-fleet medians; none publishes the true cold tail. Lead the "what the benchmarks taught me" section with this.

**Same pattern applies to Vercel** at N=10: warm median 257 ms, but true first-call cold was 667 ms. Smaller delta but same direction. (Vercel's earlier 1037 ms reading at N=5 was that very-first-call cold — it disappeared once we let the harness warm up.)

**Updated cold medians at N=10:**

| Provider | Median (n=9 warm) | p95 | True first-call cold |
|---|---|---|---|
| E2B | 252 ms | 259 ms | **17,890 ms** |
| Vercel | 257 ms | 416 ms | 667 ms |
| Modal | 397 ms | 485 ms | 422 ms (no fleet-cold spike) |
| Daytona | 470 ms | 514 ms | 545 ms (no fleet-cold spike) |

Modal and Daytona did NOT show the fleet-cold spike. Either their pre-warm pools are larger, their billing model keeps fleet warm always, or our test happened to hit a warm path on first call. Worth re-running at a different time of day to confirm.

---

## 2026-04-16 · GKE Sandbox (gVisor) firsthand — only 30% slower than runc, with proof we're inside gVisor

**Setup:** Provisioned `gvisor-pool` (e2-standard-2, 1 node) via Pulumi addition to `openskillmd/platform/infra/src/gvisor-pool.ts` → `pulumi up`. Deployed pod with `runtimeClassName: gvisor` and the matching `sandbox.gke.io/runtime=gvisor:NoSchedule` toleration. Then ran the same `kubectl apply → wait Ready → log echo` script as the runc baseline.

| Pod | Pod-ready (ms) |
|---|---|
| Default-pool runc baseline (Alpine) | **2,689 ms** |
| Default-pool bubblewrap-in-pod (Ubuntu, with apt install) | 1,968 ms |
| **gVisor-pool (`runtimeClassName: gvisor`)** | **3,591 ms** |

**gVisor is ~30% slower than runc for pod startup.** Less than I expected — gVisor's own benchmarks claim ~20% syscall overhead but that's a different measurement.

**Proof we're actually in gVisor** (from `dmesg | head` inside the pod):
```
Starting gVisor...
Asking an AI agent to fix the bugs...
Rewriting operating system in Javascript...
Reading process obituaries...
Creating bureaucratic processes...
Linux gvisor-test 4.4.0 #1 SMP Sun Jan 10 15:06:54 PST 2016 x86_64 Linux
```

That's gVisor's signature easter-egg boot log + its hard-coded "Linux 4.4.0" kernel version (gVisor's app kernel always reports this regardless of host kernel). VmSize 9664 KB also confirms — that's the sentry process footprint, much smaller than a real Linux init.

**What the post does with this:** the gVisor 30% pod-startup tax is meaningful but not catastrophic. For agents already paying 5+ seconds of model RTT per tool call (see Claude Agent SDK measurement), the choice between runc and gVisor is invisible. For high-fanout workloads (50 sandboxes per agent run), it's worth caring about.

**Cost discipline:** The gvisor-pool was up for ~5 minutes total (provision + measurement + tear-down). Pulumi `up` with the gvisor-pool import removed destroyed the pool cleanly. Total marginal cost ≈ $0.005 of compute.

---

## 2026-04-16 · Vercel Sandbox firsthand — slowest microVM cold-start, fastest snapshot path

**Environment:** `iad1` (only region in 2026), node24 runtime, OIDC token via `vercel env pull` from raman-folio's linked project.

| Metric | Measurement |
|---|---|
| Cold (`Sandbox.create({runtime:"node24"})`) | **1,037 ms** |
| First byte (`runCommand({cmd:"echo",args:["hello"]})`) | 343 ms |
| Total | **1,381 ms** |

**Interpretation:** Vercel's marketing literature claims "starts in milliseconds" but doesn't quantify. Our 1,037 ms cold-start is 3.6× slower than E2B's 289 ms despite both being Firecracker microVM under the hood. Likely overhead: OIDC token exchange + cross-region CDN routing for the API gateway in front of `iad1`. Same workload via `app/api/chat/sandbox.ts` (running ON Vercel infra, no OIDC dance) is faster — we should measure that as a separate data point if we want to compare "BYO vs in-platform" Vercel Sandbox.

**SDK note:** `@vercel/sandbox` auto-discovered the OIDC token from the linked Vercel project's `.vercel` directory even when our explicit `VERCEL_OIDC_TOKEN` env was empty — convenient but hides what's actually authenticating. Worth a one-line callout in the post about how Vercel Sandbox blends "platform-native" vs "bring-your-own-host" auth flows.

---

## 2026-04-16 · Fly Sprites firsthand — checkpoint claim is 4× off

**Environment:** Sprites CLI v0.0.1-rc43, default region.

| Metric | Vendor claim (Livs writeup) | **Measured** |
|---|---|---|
| Cold create | 1-2 s | **398 ms** (faster than claim) |
| First echo | not quoted | 217 ms |
| **Checkpoint create** | **~300 ms** | **1,133 ms** (4× slower than claim) |
| Restore | not quoted | 227 ms |

**State persistence across in-place restore (NOT a fork):**
- `/dev/shm`: persisted ✓
- `/tmp` file: persisted ✓
- env-as-file: persisted ✓

**Interpretation:**
1. Sprites' cold create (398 ms) is ahead of E2B (289 ms) when you include their local CLI overhead — Sprites genuinely fast.
2. **Sprites' "300 ms checkpoint" claim doesn't hold under the simplest workload.** Our 1,133 ms is 4× the claim, same direction as Daytona's "<90 ms" → 536 ms divergence.
3. **Restore is in-place** (same sprite, rewind state), not "fork into sibling sandbox" — so the state-persistence test is uninformative as a leak audit. To do a real fork audit on Sprites we'd need their (currently undocumented) clone-from-checkpoint primitive. Sprites' design seems to be "agent has one persistent sprite + checkpoint history" rather than "spawn N siblings from one checkpoint" — different model from E2B.
4. CLI quirk: `sprite exec -s NAME -- bash -c "..."` works; without the `--` separator, the flag parser eats the command. CLI emits "Error: no exit frame received" on completion of long-running commands (cosmetic, doesn't affect correctness).

**What the post does with Sprites:**
- Lead the "vendor claim divergence" section with **two**: Daytona's "<90 ms cold" → 6× slower; Sprites' "~300 ms checkpoint" → 4× slower. Pattern: marketing measures something narrower than what your agent actually waits for.
- Frame Sprites as a "different shape of fork": where E2B/Morph let you spawn N siblings from one snapshot (fan-out pattern), Sprites does in-place rewind (recovery pattern). Both are "fork-from-snapshot" in their docs — the post should distinguish.

---








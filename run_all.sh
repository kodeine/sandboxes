#!/usr/bin/env bash
# Top-level orchestrator — runs every measurement the blog post cites.
#
# Preconditions:
#   - .env populated (run `cp .env.example .env` and fill what you have)
#   - python deps installed: `cd python && uv sync`
#   - typescript deps installed: `cd typescript && npm install`
#   - optional: `gcloud container clusters get-credentials openskillmd ...` for k8s tier
#
# Side effects: writes results.json (cold-start), fork_audit/results_fork.{json,md},
# k8s/results_k8s.json (if kubectl is pointed at the right cluster), local/results_local.json.
#
# Usage:
#   bash run_all.sh                   # run everything that's runnable
#   bash run_all.sh --skip-k8s        # skip GKE tier (useful if cluster isn't provisioned)
#   bash run_all.sh --skip-fork       # skip fork-audit (cheaper rerun of cold-starts only)

set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

SKIP_K8S=false
SKIP_FORK=false
for arg in "$@"; do
  case "$arg" in
    --skip-k8s) SKIP_K8S=true ;;
    --skip-fork) SKIP_FORK=true ;;
    *) echo "unknown flag: $arg"; exit 2 ;;
  esac
done

header() { printf '\n\033[1;34m==> %s\033[0m\n' "$1"; }
ok()     { printf '\033[1;32m[ok] %s\033[0m\n' "$1"; }
skip()   { printf '\033[1;33m[skip] %s\033[0m\n' "$1"; }
fail()   { printf '\033[1;31m[fail] %s\033[0m\n' "$1"; }

# ---------------------------------------------------------------------------
header "1. validate credentials"
# ---------------------------------------------------------------------------
(cd "$HERE/python" && uv run python -m sandboxes.check_keys) || fail "some keys failed — continuing; missing providers will skip"

# ---------------------------------------------------------------------------
header "2. local-tier measurements (no cloud required)"
# ---------------------------------------------------------------------------
bash "$HERE/local/run_all.sh" && ok "local/results_local.json"

# ---------------------------------------------------------------------------
header "3. Docker pre-gate for fork audit (confirms probe methodology)"
# ---------------------------------------------------------------------------
(cd "$HERE" && uv run --project python python fork_audit/docker_local_pregate.py >/dev/null) && \
  ok "fork_audit/results_pregate.json"

# ---------------------------------------------------------------------------
header "4. cloud cold-start benchmark (N=10 per provider, merge into results.json)"
# ---------------------------------------------------------------------------
(cd "$HERE/python" && uv run python -m sandboxes.benchmark --iterations 10)

# ---------------------------------------------------------------------------
header "5. snapshot-fork state-leak audit"
# ---------------------------------------------------------------------------
if $SKIP_FORK; then
  skip "fork-audit skipped (--skip-fork)"
else
  (cd "$HERE/python" && uv run python ../fork_audit/fork_harness.py)
  # Vercel fork audit is TS-side (separate from the Python harness) — run if
  # Vercel creds are present.
  if [ -n "${VERCEL_OIDC_TOKEN:-}" ]; then
    (cd "$HERE/typescript" && npx tsx sandboxes/vercel_fork.ts > "$HERE/fork_audit/results_fork_vercel.json") && \
      ok "fork_audit/results_fork_vercel.json"
  else
    skip "vercel fork audit (no VERCEL_OIDC_TOKEN — run 'vercel env pull' in a linked project)"
  fi
fi

# ---------------------------------------------------------------------------
header "6. GKE tier (runc + bubblewrap + gVisor if available)"
# ---------------------------------------------------------------------------
if $SKIP_K8S; then
  skip "k8s tier skipped (--skip-k8s)"
elif ! command -v kubectl >/dev/null 2>&1; then
  skip "k8s tier skipped (kubectl not found)"
else
  ctx=$(kubectl config current-context 2>/dev/null || true)
  if [[ "$ctx" == *openskillmd* ]]; then
    bash "$HERE/k8s/run_all.sh"
  else
    skip "kubectl context is not openskillmd (run: gcloud container clusters get-credentials openskillmd --location=europe-west1-b --project=openskillmd)"
  fi
fi

# ---------------------------------------------------------------------------
header "summary"
# ---------------------------------------------------------------------------
python3 - <<PY
import json, statistics, pathlib
here = pathlib.Path("$HERE")
res = json.loads((here/"results.json").read_text()) if (here/"results.json").exists() else {}
fork = json.loads((here/"fork_audit"/"results_fork.json").read_text()).get("results", []) if (here/"fork_audit"/"results_fork.json").exists() else []

print()
print(f'{"Provider":<20} {"cold_med":>10} {"p95":>8} {"total_med":>10} {"n_ok":>5} {"n_err":>6} {"n_skip":>7}')
print("-"*75)
for p in sorted(res):
    s = res[p].get("summary", {})
    cold = s.get("cold_median_ms", 0)
    p95  = s.get("cold_p95_ms", 0)
    tot  = s.get("total_median_ms", 0)
    print(f'{p:<20} {cold:>10.0f} {p95:>8.0f} {tot:>10.0f} {s.get("n_ok",0):>5} {s.get("n_error",0):>6} {s.get("n_skipped",0):>7}')

print()
print("Fork-audit (firsthand):")
for r in fork:
    if r.get("status") == "ok":
        print(f'  {r["provider"]:10}  devshm_leaked={r.get("devshm_leaked")!s:5}  tmpfs_leaked={r.get("tmpfs_leaked")!s:5}  env_leaked={r.get("env_leaked")!s}')
    else:
        print(f'  {r["provider"]:10}  {r.get("status")}')
PY

echo
ok "all measurements written. see SANDBOXES.md for reproducibility guide."

#!/usr/bin/env bash
# Local-tier sandbox tests — no cloud credentials required.
# Measures cold-start for each tier-1–3 primitive available on macOS.
# Outputs results_local.json in this directory.

set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${HERE}/results_local.json"

# Run a command N times with perf_counter-style timing (via Python) and emit JSON.
time_cmd() {
  local name="$1"
  shift
  python3 - "$name" "$@" <<'PY'
import json, subprocess, sys, time
name = sys.argv[1]
cmd = sys.argv[2:]
runs = []
for i in range(5):
    t0 = time.perf_counter_ns()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        t1 = time.perf_counter_ns()
        runs.append({"iter": i, "ms": (t1 - t0) / 1e6, "exit": r.returncode, "stdout": (r.stdout or "").strip()[:200]})
    except Exception as e:
        runs.append({"iter": i, "error": str(e)})
print(json.dumps({"name": name, "cmd": cmd, "runs": runs}))
PY
}

results="["
first=1

add() {
  if [ $first -eq 0 ]; then results="${results},"; fi
  results="${results}$1"
  first=0
}

# --- tier 1: language-VM ---

if command -v deno >/dev/null 2>&1; then
  add "$(time_cmd 'deno-perm' deno eval --allow-read=./ 'console.log("hello")')"
fi

if command -v node >/dev/null 2>&1; then
  # In-process baseline — no sandboxing.
  add "$(time_cmd 'node-baseline' node -e 'console.log("hello")')"
fi

# --- tier 2: process isolation ---

# macOS sandbox-exec (built-in).
if command -v sandbox-exec >/dev/null 2>&1; then
  add "$(time_cmd 'sandbox-exec' sandbox-exec -p '(version 1)(allow default)' /bin/echo hello)"
fi

# Anthropic sandbox-runtime if installed globally.
if command -v srt >/dev/null 2>&1; then
  add "$(time_cmd 'anthropic-srt' srt echo hello)"
fi

# --- tier 3: container (Docker/runc) ---

if command -v docker >/dev/null 2>&1; then
  # Warm run — image pre-pulled. Pre-pull alpine first to isolate boot time from image-pull.
  docker pull -q alpine:3.20 >/dev/null 2>&1 || true
  add "$(time_cmd 'docker-runc' docker run --rm alpine:3.20 echo hello)"
fi

results="${results}]"
echo "${results}" | python3 -m json.tool > "${OUT}"
echo "Wrote ${OUT}"

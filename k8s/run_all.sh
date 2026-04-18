#!/usr/bin/env bash
# Run GKE Linux-tier tests against the openskillmd cluster.
# Assumes:
#   - gcloud profile = raman.shrivastava.fr@gmail.com
#   - cluster `openskillmd` live in europe-west1-b (openskillmd project)
#   - `gcloud container clusters get-credentials openskillmd --location=europe-west1-b --project=openskillmd`
#     has already been run so kubectl points at it
# Outputs results_k8s.json in this dir.

set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${HERE}/results_k8s.json"
RESULTS='{"tests":[]}'

append() {
  local entry="$1"
  RESULTS="$(jq --argjson e "$entry" '.tests += [$e]' <<<"$RESULTS")"
}

# Sanity: confirm we're on the right cluster.
CTX="$(kubectl config current-context 2>/dev/null || echo UNKNOWN)"
echo "kube context: $CTX"
case "$CTX" in
  *openskillmd*) ;;
  *)
    echo "ERROR: kube context is not openskillmd ($CTX). Run:"
    echo "  gcloud container clusters get-credentials openskillmd --location=europe-west1-b --project=openskillmd"
    exit 1
    ;;
esac

time_apply_ready() {
  local manifest="$1"
  local name="$2"
  kubectl delete -f "$manifest" --ignore-not-found >/dev/null 2>&1
  local t0
  t0=$(python3 -c 'import time;print(int(time.perf_counter_ns()))')
  kubectl apply -f "$manifest" >/dev/null
  kubectl wait --for=condition=Ready pod/"$name" --timeout=300s >/dev/null
  local t1
  t1=$(python3 -c 'import time;print(int(time.perf_counter_ns()))')
  local ready_ms
  ready_ms=$(python3 -c "print(($t1 - $t0) / 1_000_000)")
  local stdout
  stdout=$(kubectl logs pod/"$name" 2>/dev/null | head -20 | tr '\n' ';' | cut -c 1-1000)
  jq -n --arg n "$name" --arg s "$stdout" --argjson r "$ready_ms" \
    '{name: $n, ready_ms: $r, stdout_head: $s}'
}

echo "=== tier 3 baseline (runc) ==="
entry=$(time_apply_ready "${HERE}/runc-baseline.yaml" "runc-baseline")
echo "$entry"
append "$entry"

echo "=== tier 2 (bubblewrap in pod) ==="
entry=$(time_apply_ready "${HERE}/bubblewrap-in-pod.yaml" "bubblewrap-test")
echo "$entry"
append "$entry"

if kubectl get runtimeclass gvisor >/dev/null 2>&1; then
  echo "=== tier 4 (gVisor runtimeClass) ==="
  entry=$(time_apply_ready "${HERE}/gvisor-runtimeclass.yaml" "gvisor-test")
  echo "$entry"
  append "$entry"
else
  echo "=== tier 4 (gVisor) skipped — no gvisor RuntimeClass / no GKE Sandbox pool ==="
fi

# Cleanup (pods are single-run; delete them so they don't idle).
kubectl delete -f "${HERE}/runc-baseline.yaml" --ignore-not-found >/dev/null 2>&1
kubectl delete -f "${HERE}/bubblewrap-in-pod.yaml" --ignore-not-found >/dev/null 2>&1
kubectl delete -f "${HERE}/gvisor-runtimeclass.yaml" --ignore-not-found >/dev/null 2>&1

echo "$RESULTS" | jq . > "$OUT"
echo "Wrote $OUT"

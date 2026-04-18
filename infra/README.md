# Pulumi gVisor node pool (staging)

`gvisor-pool.ts` is a staging copy of the Pulumi resource that will be added to the openskillmd platform stack at `/Users/ramanshrivastava/code/work/openskillmd/platform/infra/src/` for the tier-4 firsthand test.

## Why a separate pool (not a mixed node)?

- `runsc` (gVisor) is installed and registered on the node at boot. You can't install it per-pod.
- Co-locating a privileged native-runc pod with an untrusted gVisor-sandboxed pod on the same node defeats the whole point of gVisor — a host-kernel compromise from the native pod voids the sandbox.
- GKE enforces the split via a `sandbox.gke.io/runtime=gvisor:NoSchedule` taint on sandbox pools. Pods opt in by tolerating it + setting `runtimeClassName: gvisor`.

## Validation before shipping

```bash
# 1. In this staging workspace:
cd research/code-validation/infra
# Drop the file into a scratch Pulumi project or paste into the platform workspace
# and run:
cd /Users/ramanshrivastava/code/work/openskillmd/platform/infra
pnpm tsc --noEmit
```

## Deploy

```bash
cd /Users/ramanshrivastava/code/work/openskillmd/platform/infra
pulumi up --stack staging
# ~3 min to create. Provision in europe-west1-b to match the existing default-pool.
```

## Run tests

```bash
cd ../../.claude/worktrees/clever-pondering-falcon  # or any clone of raman-folio
bash research/code-validation/k8s/run_all.sh
# The script detects the gvisor RuntimeClass and runs the tier-4 test.
```

## CRITICAL — tear down

```bash
cd /Users/ramanshrivastava/code/work/openskillmd/platform/infra
# Remove the gvisor-pool import from index.ts, then:
pulumi up --stack staging
# Destroys the node pool in ~1 min.
```

The pool bills hourly as long as it exists (e2-standard-2 + disk). Roughly $0.07/hr; a 30-min test ≈ $0.04. Leaving it running a full day costs ~$1.60.

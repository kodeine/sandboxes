# Pulumi gVisor node pool

`gvisor-pool.ts` is a Pulumi resource that adds a GKE Sandbox node pool (gVisor
runtime) to an existing GKE cluster, so the tier-4 measurement in
`../k8s/run_all.sh` has a `runtimeClass: gvisor` to schedule against.

## Why a separate pool (not a mixed node)?

- `runsc` (gVisor) is installed and registered on the node at boot. You can't
  install it per-pod.
- Co-locating a privileged native-runc pod with an untrusted gVisor-sandboxed
  pod on the same node defeats the whole point of gVisor — a host-kernel
  compromise from the native pod voids the sandbox.
- GKE enforces the split via a `sandbox.gke.io/runtime=gvisor:NoSchedule` taint
  on sandbox pools. Pods opt in by tolerating it + setting
  `runtimeClassName: gvisor`.

## Adopting

`gvisor-pool.ts` is a snippet, not a complete Pulumi project. Either:

1. Paste the resource into your existing GKE Pulumi stack alongside the
   cluster definition, then `pulumi up`.
2. Or create a thin Pulumi TypeScript project that imports the cluster by name
   (`gcp.container.Cluster.get(...)`) and includes only this resource.

The snippet assumes the parent cluster is already managed by Pulumi (so the
`cluster.name` / `cluster.location` references resolve). Region, machine type,
and disk size are all parameterizable.

## Run tests against the new pool

```bash
cd ../k8s
EXPECTED_KUBE_CONTEXT=<your-cluster-substring> bash run_all.sh
# The script auto-detects the gvisor RuntimeClass and runs the tier-4 test.
```

## CRITICAL — tear down

The pool bills hourly while it exists (`e2-standard-2` + disk ≈ $0.07/hr).
Remove the resource from your Pulumi stack and `pulumi up` to destroy when the
benchmark is done. Leaving it running a full day costs ~$1.60.

/**
 * Pulumi NodePool snippet — adds a GKE Sandbox (gVisor) node pool to an
 * existing GKE cluster. Drop into your Pulumi TypeScript stack alongside the
 * cluster definition; the helper takes a cluster handle and returns the
 * NodePool resource.
 *
 * Validated against @pulumi/gcp docs for gcp.container.NodePool shape (2026-04-15).
 *
 * Lifecycle: `pulumi up` creates the pool in ~3 min. Remove the call from your
 * stack and `pulumi up` again to destroy after measurement — it bills hourly
 * (~$0.07/hr for e2-standard-2) while it exists.
 */

import * as gcp from "@pulumi/gcp";

// The sibling cluster export. At the real call site this comes from `./cluster`.
// In this staging copy we reference a stub to make the file self-contained for tsc.
interface ClusterHandle {
  name: gcp.container.Cluster["name"];
  location: gcp.container.Cluster["location"];
}

export function createGvisorPool(cluster: ClusterHandle) {
  return new gcp.container.NodePool("gvisor-pool", {
    name: "gvisor-pool",
    cluster: cluster.name,
    location: cluster.location,
    initialNodeCount: 1,
    nodeConfig: {
      machineType: "e2-standard-2",
      diskSizeGb: 30,
      diskType: "pd-balanced",
      sandboxConfig: { sandboxType: "gvisor" },
      oauthScopes: [
        "https://www.googleapis.com/auth/devstorage.read_only",
        "https://www.googleapis.com/auth/logging.write",
        "https://www.googleapis.com/auth/monitoring",
      ],
    },
    management: {
      autoRepair: true,
      autoUpgrade: true,
    },
  });
}

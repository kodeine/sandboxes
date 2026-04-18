/**
 * Pulumi NodePool resource adding GKE Sandbox (gVisor) to the openskillmd cluster.
 *
 * Validated against @pulumi/gcp docs for gcp.container.NodePool shape (2026-04-15).
 * This file is a staging copy; once pnpm tsc --noEmit passes in the platform/infra
 * workspace, move to /Users/ramanshrivastava/code/work/openskillmd/platform/infra/src/
 * and import from index.ts.
 *
 * Lifecycle: `pulumi up --stack staging` creates the pool in ~3 min. Delete the
 * import in index.ts and `pulumi up` again to destroy after measurement — it bills
 * hourly while it exists.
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

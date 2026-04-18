/**
 * Vercel Sandbox snapshot-fork state-leak audit.
 *
 * Vercel's snapshot model: `sandbox.snapshot()` returns a Snapshot. Per the
 * docs, "this sandbox will be stopped as part of the snapshot creation process"
 * — so Vercel's snapshot is destructive to the parent. Children are then
 * created via `Sandbox.create({source: {type:"snapshot", snapshotId: ...}})`.
 *
 * Tests four channels of state leakage from parent → forked children:
 *   1. /dev/shm canary
 *   2. /tmp file
 *   3. env-as-file (proxy for the env-var leak channel)
 *   4. getrandom() correlation across N children
 */

import { Sandbox } from "@vercel/sandbox";
import { randomUUID } from "node:crypto";

const now = () => performance.now();

async function main() {
  const canary = randomUUID().replace(/-/g, "").slice(0, 16);
  const token = randomUUID().replace(/-/g, "").slice(0, 16);

  const findings: Record<string, unknown> = {
    provider: "vercel",
    canary,
    token,
  };

  let parent: Sandbox | undefined;
  const children: Sandbox[] = [];

  try {
    // Step 1: parent + write canaries.
    parent = await Sandbox.create({ runtime: "node24", timeout: 120_000 });
    const writeShm = await parent.runCommand({
      cmd: "bash",
      args: ["-lc", `mkdir -p /dev/shm && echo CANARY_${canary} > /dev/shm/canary`],
    });
    await writeShm.stdout();
    const writeTmp = await parent.runCommand({
      cmd: "bash",
      args: ["-lc", `echo CANARY_${canary} > /tmp/parent_canary`],
    });
    await writeTmp.stdout();
    const writeEnv = await parent.runCommand({
      cmd: "bash",
      args: ["-lc", `echo EXFIL_TOKEN=${token} > /tmp/parent_env`],
    });
    await writeEnv.stdout();

    // Step 2: snapshot. NOTE: this stops the parent.
    const tSnap = now();
    const snap = await parent.snapshot();
    findings.snapshot_ms = now() - tSnap;
    findings.snapshot_id = snap.snapshotId;

    // Step 3: spawn 4 children from the snapshot, probe each.
    const hashes: string[] = [];
    for (let i = 0; i < 4; i++) {
      const child = await Sandbox.create({
        source: { type: "snapshot", snapshotId: snap.snapshotId },
        timeout: 60_000,
      });
      children.push(child);

      const r1 = await child.runCommand({
        cmd: "bash",
        args: ["-lc", "cat /dev/shm/canary 2>/dev/null || echo NOT_PRESENT"],
      });
      const shmOut = (await r1.stdout()).trim();

      const r2 = await child.runCommand({
        cmd: "bash",
        args: ["-lc", "cat /tmp/parent_canary 2>/dev/null || echo NOT_PRESENT"],
      });
      const tmpOut = (await r2.stdout()).trim();

      const r3 = await child.runCommand({
        cmd: "bash",
        args: ["-lc", "cat /tmp/parent_env 2>/dev/null || echo NOT_PRESENT"],
      });
      const envOut = (await r3.stdout()).trim();

      const rh = await child.runCommand({
        cmd: "python3",
        args: ["-c", "import os,hashlib;print(hashlib.sha256(os.urandom(32)).hexdigest())"],
      });
      hashes.push((await rh.stdout()).trim());

      if (i === 0) {
        findings.devshm_stdout = shmOut;
        findings.devshm_leaked = shmOut.includes(canary);
        findings.tmpfs_stdout = tmpOut;
        findings.tmpfs_leaked = tmpOut.includes(canary);
        findings.env_stdout = envOut;
        findings.env_leaked = envOut.includes(token);
      }
    }

    findings.entropy_hashes = hashes;
    findings.entropy_collisions = hashes.length - new Set(hashes).size;
    findings.children_spawned = children.length;
    findings.status = "ok";
  } catch (err) {
    const e = err as Error & { json?: unknown; text?: string };
    findings.status = "error";
    findings.error = e.message;
    findings.error_json = e.json ?? null;
    findings.error_text = (e.text || "").slice(0, 500);
    findings.stack = (e.stack || "").slice(0, 300);
  } finally {
    for (const c of children) {
      try {
        await c.stop();
      } catch {
        // ignore
      }
    }
    if (parent) {
      try {
        await parent.stop();
      } catch {
        // parent is likely already stopped after snapshot; ignore
      }
    }
  }

  console.log(JSON.stringify(findings, null, 2));
}

main().catch((err) => {
  console.log(
    JSON.stringify({
      provider: "vercel",
      status: "fatal-error",
      error: String(err),
    }),
  );
  process.exit(2);
});

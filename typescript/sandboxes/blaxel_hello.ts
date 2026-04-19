/**
 * Blaxel cold-start + echo hello.
 *
 * Docs: https://docs.blaxel.ai/ (validated against the user's onboarding flow, 2026-04-16).
 * SDK: `@blaxel/core` (TypeScript). Auth via `bl login <workspace>` CLI flow.
 * One of the seven providers OpenAI built into their Agents SDK on 2026-04-15.
 *
 * Run:
 *   npx tsx sandboxes/blaxel_hello.ts
 *
 * Pre-req: `bl login openskill-sandbox` (one-time browser flow).
 */

import { SandboxInstance } from "@blaxel/core";

const now = () => performance.now();

async function main() {
  const name = `sandbox-blog-${Date.now()}`;

  const t0 = now();
  const sandbox = await SandboxInstance.createIfNotExists({
    name,
    image: "blaxel/base-image:latest",
    memory: 2048,
    ports: [{ target: 8080, protocol: "HTTP" }],
    region: process.env.BL_REGION || "us-pdx-1",
  });
  const tReady = now();

  try {
    const runShell = sandbox.process["exec"].bind(sandbox.process);
    const proc = await runShell({
      name: "hello",
      command: "echo hello",
    });
    let logs = "";
    for (let i = 0; i < 30; i++) {
      const result = await sandbox.process.logs("hello");
      logs = typeof result === "string" ? result : (result as { stdout?: string }).stdout ?? "";
      if (logs.includes("hello")) break;
      await new Promise((r) => setTimeout(r, 100));
    }
    const tFirstByte = now();

    console.log(
      JSON.stringify({
        provider: "blaxel",
        status: "ok",
        cold_ms: tReady - t0,
        first_byte_ms: tFirstByte - tReady,
        total_ms: tFirstByte - t0,
        stdout: (logs || "").trim().slice(0, 80),
        proc_id: (proc as { pid?: number | string }).pid ?? null,
      }),
    );
  } finally {
    try {
      await SandboxInstance.delete(name);
    } catch (err) {
      // best-effort cleanup
    }
  }
}

main().catch((err) => {
  let detail: unknown = err;
  if (err && typeof err === "object") {
    detail = {
      message: (err as Error).message,
      name: (err as Error).name,
      stack: ((err as Error).stack || "").slice(0, 600),
      json: (() => {
        try {
          return JSON.parse(JSON.stringify(err));
        } catch {
          return undefined;
        }
      })(),
    };
  }
  console.log(
    JSON.stringify({
      provider: "blaxel",
      status: "error",
      error: detail,
    }),
  );
  process.exit(2);
});

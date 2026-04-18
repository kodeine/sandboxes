/**
 * Vercel Sandbox cold-start + echo hello.
 *
 * Docs: https://vercel.com/docs/vercel-sandbox/sdk-reference (validated via context7 /websites/vercel, 2026-04-15).
 * Package: `@vercel/sandbox`.
 * Auth: run `vercel link` + `vercel env pull` from a linked project to populate
 *       VERCEL_OIDC_TOKEN. Here we reuse the raman-folio project's token.
 *
 * Run: `npx tsx sandboxes/vercel_hello.ts` (or ts-node). Emits one JSON line on stdout.
 */

import { Sandbox } from "@vercel/sandbox";

const now = () => performance.now();

async function main() {
  const t0 = now();
  const sandbox = await Sandbox.create({ runtime: "node24", timeout: 60_000 });
  const tReady = now();
  try {
    const cmd = await sandbox.runCommand({ cmd: "echo", args: ["hello"] });
    const stdout = await cmd.stdout();
    const tFirstByte = now();

    console.log(
      JSON.stringify({
        provider: "vercel",
        status: "ok",
        cold_ms: tReady - t0,
        first_byte_ms: tFirstByte - tReady,
        total_ms: tFirstByte - t0,
        stdout: stdout.trim(),
        exit_code: cmd.exitCode,
      }),
    );
  } finally {
    await sandbox.stop();
  }
}

main().catch((err) => {
  console.log(
    JSON.stringify({
      provider: "vercel",
      status: "error",
      error: String(err),
    }),
  );
  process.exit(2);
});

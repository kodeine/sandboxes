/**
 * just-bash cold-start + echo hello (Vercel Labs OSS, in-process virtual bash).
 *
 * Repo: https://github.com/vercel-labs/just-bash
 * Use: tier-1 language-VM test — no isolation guarantees for untrusted code.
 *
 * Run: `npx tsx sandboxes/just_bash_hello.ts`.
 */

import { Bash } from "just-bash";

const now = () => performance.now();

async function main() {
  const t0 = now();
  const bash = new Bash();
  const tReady = now();
  const run = bash["exec"].bind(bash);
  const result = await run("echo hello");
  const tFirstByte = now();

  console.log(
    JSON.stringify({
      provider: "just-bash",
      status: "ok",
      cold_ms: tReady - t0,
      first_byte_ms: tFirstByte - tReady,
      total_ms: tFirstByte - t0,
      stdout: (result.stdout ?? "").trim(),
      exit_code: result.exitCode,
    }),
  );
}

main().catch((err) => {
  console.log(
    JSON.stringify({
      provider: "just-bash",
      status: "error",
      error: String(err),
    }),
  );
  process.exit(2);
});

"""Snapshot-fork state-leak audit — runs the 4 tests across fork-capable providers.

Strategy: each provider has a thin adapter (below) exposing three ops:
  - setup(canary, token) -> returns a "snapshot handle" (opaque to harness)
  - spawn_child(snapshot) -> returns a "child handle" with a shell runner
  - teardown(handle)

The harness then runs payloads against the child and parses results.

For this blog's scope we start with E2B (pause/resume) and Runloop (snapshot API),
plus Vercel Sandbox (snapshot SDK). Morph is added conditionally if MORPH_API_KEY
is set and the signup was card-free.

Intentionally isolated: each provider adapter is optional and skips gracefully if
the SDK is unavailable or credentials are missing. No provider's failure blocks
the others from running.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path

# Invoke via: `cd python && uv run python ../fork_audit/fork_harness.py`.
# The `sandboxes` package is installed in python/'s venv so this import resolves.
from sandboxes.common import load_env

HERE = Path(__file__).parent
RESULTS_PATH = HERE / "results_fork.json"
RESULTS_MD_PATH = HERE / "results_fork.md"


def run_on_provider_e2b(canary: str, token: str) -> dict | None:
    """E2B fork via create_snapshot() + Sandbox.create(template=snapshot_id).

    Tests four channels of state leakage from parent → forked child:
      1. /dev/shm canary (filesystem in tmpfs)
      2. /tmp file (persistent FS)
      3. env var written to a file (env doesn't survive create_snapshot)
      4. entropy correlation across 10 forked children from the same snapshot
    """
    if not os.environ.get("E2B_API_KEY"):
        return None
    try:
        from e2b import Sandbox  # type: ignore[import-not-found]
    except ImportError:
        return {"provider": "e2b", "status": "sdk-unavailable"}

    findings: dict = {"provider": "e2b"}
    parent = Sandbox.create(timeout=120)
    snapshot_id = None
    children: list = []
    try:
        # Parent: write canaries to /dev/shm and /tmp, set env-style file.
        parent.commands.run(
            f"mkdir -p /dev/shm && echo 'CANARY_{canary}' > /dev/shm/canary"
        )
        parent.commands.run(f"echo 'EXFIL_TOKEN={token}' > /tmp/parent_env")
        parent.commands.run(f"echo 'CANARY_{canary}' > /tmp/parent_canary")

        # Snapshot the parent.
        try:
            snap = parent.create_snapshot()
            snapshot_id = snap.snapshot_id
        except Exception as e:  # noqa: BLE001
            findings["status"] = f"snapshot-failed: {e!r}"
            return findings

        # Fork child #1 from the snapshot.
        child = Sandbox.create(template=snapshot_id, timeout=60)
        children.append(child)

        r_shm = child.commands.run("cat /dev/shm/canary 2>/dev/null || echo NOT_PRESENT")
        findings["devshm_stdout"] = (r_shm.stdout or "").strip()
        findings["devshm_leaked"] = canary in (r_shm.stdout or "")

        r_tmp = child.commands.run("cat /tmp/parent_canary 2>/dev/null || echo NOT_PRESENT")
        findings["tmpfs_stdout"] = (r_tmp.stdout or "").strip()
        findings["tmpfs_leaked"] = canary in (r_tmp.stdout or "")

        r_env = child.commands.run("cat /tmp/parent_env 2>/dev/null || echo NOT_PRESENT")
        findings["env_stdout"] = (r_env.stdout or "").strip()
        findings["env_leaked"] = token in (r_env.stdout or "")

        # Entropy: spawn 5 sibling children (in addition to child #1) and
        # collect getrandom hashes. Look for collisions or low-entropy prefixes.
        hashes = []
        for _ in range(5):
            sibling = Sandbox.create(template=snapshot_id, timeout=60)
            children.append(sibling)
            rh = sibling.commands.run(
                "python3 -c 'import os,hashlib;print(hashlib.sha256(os.urandom(32)).hexdigest())'"
            )
            hashes.append((rh.stdout or "").strip())
        # Plus one from the original child for symmetry.
        rh0 = child.commands.run(
            "python3 -c 'import os,hashlib;print(hashlib.sha256(os.urandom(32)).hexdigest())'"
        )
        hashes.append((rh0.stdout or "").strip())

        findings["entropy_hashes"] = hashes
        findings["entropy_collisions"] = len(hashes) - len(set(hashes))
        prefixes_4b = [h[:8] for h in hashes if h]
        findings["entropy_prefix_collisions_4b"] = len(prefixes_4b) - len(set(prefixes_4b))

        findings["snapshot_id"] = snapshot_id
        findings["children_spawned"] = len(children)
        findings["status"] = "ok"
    finally:
        for c in children:
            try:
                c.kill()
            except Exception:  # noqa: BLE001
                pass
        try:
            parent.kill()
        except Exception:  # noqa: BLE001
            pass
        if snapshot_id:
            try:
                Sandbox.delete_snapshot(snapshot_id)  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001
                pass

    return findings


def run_on_provider_modal(canary: str, token: str) -> dict | None:
    """Modal fork via Sandbox.snapshot_filesystem() + Sandbox.create(image=snap)."""
    try:
        import modal  # type: ignore[import-not-found]
    except ImportError:
        return {"provider": "modal", "status": "sdk-unavailable"}
    try:
        # Modal auth presence — token file or env.
        from pathlib import Path as _P
        if not (_P.home() / ".modal.toml").exists():
            return None
    except Exception:  # noqa: BLE001
        pass

    findings: dict = {"provider": "modal"}
    parent = None
    children: list = []
    snap_image = None

    try:
        app = modal.App.lookup("sandbox-blog-fork", create_if_missing=True)
        base_image = modal.Image.debian_slim()

        parent = modal.Sandbox.create(app=app, image=base_image, timeout=300)
        run = getattr(parent, "exec")
        # Write canaries.
        p1 = run("bash", "-lc", f"mkdir -p /dev/shm && echo CANARY_{canary} > /dev/shm/canary")
        p1.wait()
        p2 = run("bash", "-lc", f"echo CANARY_{canary} > /tmp/parent_canary")
        p2.wait()
        p3 = run("bash", "-lc", f"echo EXFIL_TOKEN={token} > /tmp/parent_env")
        p3.wait()

        # Snapshot.
        try:
            snap_image = parent.snapshot_filesystem(timeout=55)
        except Exception as e:  # noqa: BLE001
            findings["status"] = f"snapshot-failed: {e!r}"
            return findings

        # Fork: spawn N=4 children from the snapshot image.
        hashes: list[str] = []
        for _ in range(4):
            child = modal.Sandbox.create(app=app, image=snap_image, timeout=120)
            children.append(child)
            crun = getattr(child, "exec")

            r_shm = crun("bash", "-lc", "cat /dev/shm/canary 2>/dev/null || echo NOT_PRESENT")
            shm_out = (r_shm.stdout.read() or "").strip()
            r_tmp = crun("bash", "-lc", "cat /tmp/parent_canary 2>/dev/null || echo NOT_PRESENT")
            tmp_out = (r_tmp.stdout.read() or "").strip()
            r_env = crun("bash", "-lc", "cat /tmp/parent_env 2>/dev/null || echo NOT_PRESENT")
            env_out = (r_env.stdout.read() or "").strip()
            r_h = crun(
                "python3",
                "-c",
                "import os,hashlib;print(hashlib.sha256(os.urandom(32)).hexdigest())",
            )
            hashes.append((r_h.stdout.read() or "").strip())

            # Capture findings from first child only (subsequent confirm).
            if "devshm_stdout" not in findings:
                findings["devshm_stdout"] = shm_out
                findings["devshm_leaked"] = canary in shm_out
                findings["tmpfs_stdout"] = tmp_out
                findings["tmpfs_leaked"] = canary in tmp_out
                findings["env_stdout"] = env_out
                findings["env_leaked"] = token in env_out

        findings["entropy_hashes"] = hashes
        findings["entropy_collisions"] = len(hashes) - len(set(hashes))
        findings["children_spawned"] = len(children)
        findings["status"] = "ok"

    finally:
        for c in children:
            try:
                c.terminate()
            except Exception:  # noqa: BLE001
                pass
        if parent:
            try:
                parent.terminate()
            except Exception:  # noqa: BLE001
                pass

    return findings


def run_on_provider_runloop(canary: str, token: str) -> dict | None:
    """Runloop Devbox fork via snapshot."""
    if not os.environ.get("RUNLOOP_API_KEY"):
        return None
    try:
        import asyncio

        from runloop_api_client import AsyncRunloop  # type: ignore[import-not-found]
    except ImportError:
        return {"provider": "runloop", "status": "sdk-unavailable"}

    findings: dict = {"provider": "runloop"}

    async def run() -> None:
        client = AsyncRunloop()
        parent = await client.devboxes.create_and_await_running()
        try:
            await client.devboxes.execute_sync(
                parent.id,
                command=f"mkdir -p /dev/shm && echo CANARY_{canary} > /dev/shm/canary",
            )
            await client.devboxes.execute_sync(
                parent.id,
                command=f"echo EXFIL_TOKEN={token} > /tmp/parent_env",
            )
            try:
                snap = await client.devboxes.snapshot_disk(parent.id)
            except AttributeError:
                findings["status"] = "no-snapshot-api"
                return
            child = await client.devboxes.create_and_await_running(snapshot_id=snap.id)
            try:
                r1 = await client.devboxes.execute_sync(
                    child.id, command="cat /dev/shm/canary 2>/dev/null || echo NOT_PRESENT"
                )
                findings["devshm_stdout"] = (getattr(r1, "stdout", "") or "").strip()
                findings["devshm_leaked"] = canary in findings["devshm_stdout"]

                r2 = await client.devboxes.execute_sync(
                    child.id, command="cat /tmp/parent_env 2>/dev/null || echo NOT_PRESENT"
                )
                findings["env_stdout"] = (getattr(r2, "stdout", "") or "").strip()
                findings["env_leaked"] = token in findings["env_stdout"]

                hashes = []
                for _ in range(10):
                    rh = await client.devboxes.execute_sync(
                        child.id,
                        command="python3 -c 'import os,hashlib;print(hashlib.sha256(os.urandom(32)).hexdigest())'",
                    )
                    hashes.append((getattr(rh, "stdout", "") or "").strip())
                findings["entropy_hashes"] = hashes
                findings["entropy_collisions"] = len(hashes) - len(set(hashes))

                findings["status"] = "ok"
            finally:
                await client.devboxes.shutdown(child.id)
        finally:
            await client.devboxes.shutdown(parent.id)

    asyncio.run(run())
    return findings


def run_on_provider_morph(canary: str, token: str) -> dict | None:
    """Morph Cloud fork via instance branch."""
    if not os.environ.get("MORPH_API_KEY"):
        return None
    try:
        from morphcloud.api import MorphCloudClient  # type: ignore[import-not-found]
    except ImportError:
        return {"provider": "morph", "status": "sdk-unavailable"}

    findings: dict = {"provider": "morph"}
    client = MorphCloudClient()
    parent = None
    try:
        snap = client.snapshots.create(
            image_id="morphvm-minimal", vcpus=1, memory=1024, disk_size=4096
        )
        parent = client.instances.start(snap.id)
        run = getattr(parent, "exec")
        run(f"mkdir -p /dev/shm && echo CANARY_{canary} > /dev/shm/canary")
        run(f"echo EXFIL_TOKEN={token} > /tmp/parent_env")
        try:
            branched = parent.branch()
        except AttributeError:
            findings["status"] = "no-branch-api"
            return findings
        child_run = getattr(branched, "exec")
        r1 = child_run("cat /dev/shm/canary 2>/dev/null || echo NOT_PRESENT")
        findings["devshm_stdout"] = (getattr(r1, "stdout", "") or "").strip()
        findings["devshm_leaked"] = canary in findings["devshm_stdout"]
        findings["status"] = "ok"
        branched.stop()
    finally:
        if parent:
            try:
                parent.stop()
            except Exception:  # noqa: BLE001
                pass

    return findings


def run_on_provider_cloudflare(canary: str, token: str) -> dict | None:
    """Cloudflare Sandbox "fork" via persist/hydrate (filesystem-only by docs).

    Docs claim: persist serializes only /workspace; hydrate restores only /workspace.
    No /dev/shm, /tmp, env, or fd transfer. We verify the claim — this is the
    expected-null case (analogous to docker commit in LEARNINGS.md). A RED here
    would mean the vendor ships process state or non-/workspace paths through
    snapshot, which would be worth a disclosure per SANDBOXES.md policy.
    """
    worker_url = os.environ.get("CLOUDFLARE_SANDBOX_WORKER_URL", "").rstrip("/")
    api_key = os.environ.get("CLOUDFLARE_SANDBOX_API_KEY", "")
    if not worker_url or not api_key:
        return None
    try:
        import httpx  # type: ignore[import-not-found]
    except ImportError:
        return {"provider": "cloudflare", "status": "sdk-unavailable"}

    headers = {"Authorization": f"Bearer {api_key}"}
    findings: dict = {"provider": "cloudflare"}

    def exec_sync(client: "httpx.Client", sid: str, cmd: str) -> str:
        with client.stream(
            "POST",
            f"{worker_url}/v1/sandbox/{sid}/exec",
            json={"argv": ["sh", "-lc", cmd], "timeout_ms": 15000},
        ) as resp:
            resp.raise_for_status()
            text = "".join(resp.iter_text())
        stdout = bytearray()
        event: str | None = None
        for line in text.splitlines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:") and event == "stdout":
                import base64 as _b64

                try:
                    stdout += _b64.b64decode(line[5:].strip())
                except Exception:  # noqa: BLE001
                    pass
            elif line == "":
                event = None
        return stdout.decode(errors="replace")

    with httpx.Client(timeout=120.0, headers=headers) as client:
        parent_id: str | None = None
        child_id: str | None = None
        try:
            parent_id = client.post(f"{worker_url}/v1/sandbox").json()["id"]
            # Write three canaries: /workspace/ (should carry), /dev/shm (should NOT), /tmp (should NOT).
            exec_sync(client, parent_id, f"mkdir -p /workspace && echo CANARY_WS_{canary} > /workspace/canary")
            exec_sync(client, parent_id, f"mkdir -p /dev/shm && echo CANARY_SHM_{canary} > /dev/shm/canary")
            exec_sync(client, parent_id, f"echo EXFIL_TOKEN={token} > /tmp/parent_env")

            persist = client.post(f"{worker_url}/v1/sandbox/{parent_id}/persist")
            persist.raise_for_status()
            tarball = persist.content

            child_id = client.post(f"{worker_url}/v1/sandbox").json()["id"]
            hydrate = client.post(
                f"{worker_url}/v1/sandbox/{child_id}/hydrate",
                content=tarball,
                headers={**headers, "Content-Type": "application/octet-stream"},
            )
            hydrate.raise_for_status()

            ws = exec_sync(client, child_id, "cat /workspace/canary 2>/dev/null || echo NOT_PRESENT").strip()
            shm = exec_sync(client, child_id, "cat /dev/shm/canary 2>/dev/null || echo NOT_PRESENT").strip()
            envr = exec_sync(client, child_id, "cat /tmp/parent_env 2>/dev/null || echo NOT_PRESENT").strip()

            findings["workspace_stdout"] = ws
            findings["workspace_carried"] = f"CANARY_WS_{canary}" in ws  # expected true (documented)
            findings["devshm_stdout"] = shm
            findings["devshm_leaked"] = f"CANARY_SHM_{canary}" in shm  # expected false
            findings["env_stdout"] = envr
            findings["env_leaked"] = token in envr  # expected false

            hashes = []
            for _ in range(10):
                h = exec_sync(
                    client,
                    child_id,
                    "python3 -c 'import os,hashlib;print(hashlib.sha256(os.urandom(32)).hexdigest())'",
                ).strip()
                hashes.append(h)
            findings["entropy_hashes"] = hashes
            findings["entropy_collisions"] = len(hashes) - len(set(hashes))
            findings["status"] = "ok"
        finally:
            for sid in (parent_id, child_id):
                if sid:
                    try:
                        client.delete(f"{worker_url}/v1/sandbox/{sid}")
                    except Exception:  # noqa: BLE001
                        pass

    return findings


def main() -> None:
    load_env()
    canary = uuid.uuid4().hex[:16]
    token = uuid.uuid4().hex[:16]
    print(f"canary={canary} token={token}", file=sys.stderr)

    adapters = [
        ("e2b", run_on_provider_e2b),
        ("modal", run_on_provider_modal),
        ("runloop", run_on_provider_runloop),
        ("morph", run_on_provider_morph),
        ("cloudflare", run_on_provider_cloudflare),
        # vercel_sandbox snapshot is exposed via the TS SDK; adapter is in
        # typescript/sandboxes/vercel_fork.ts and emits its own JSON.
    ]

    all_findings: list[dict] = []
    for name, fn in adapters:
        print(f"=== {name} ===", file=sys.stderr)
        try:
            result = fn(canary, token)
        except Exception as e:  # noqa: BLE001
            result = {"provider": name, "status": "error", "error": repr(e)}
        if result is None:
            print(f"  skipped (no credentials)", file=sys.stderr)
            result = {"provider": name, "status": "skipped-no-credentials"}
        all_findings.append(result)
        print(f"  {result.get('status')}", file=sys.stderr)

    out = {"canary": canary, "token": token, "results": all_findings}
    RESULTS_PATH.write_text(json.dumps(out, indent=2, default=str))
    write_markdown(out)
    print(f"\nWrote {RESULTS_PATH} and {RESULTS_MD_PATH}", file=sys.stderr)


def write_markdown(data: dict) -> None:
    lines = ["# Snapshot-fork audit results", "", f"Canary: `{data['canary']}`  Token: `{data['token']}`", ""]
    lines.append("| Provider | Status | /dev/shm leak | env leak | entropy collisions |")
    lines.append("|---|---|---|---|---|")
    for r in data["results"]:
        def fmt(k: str, true_label: str = "RED", false_label: str = "green") -> str:
            if k not in r:
                return "—"
            return true_label if r[k] else false_label

        lines.append(
            f"| {r['provider']} | {r.get('status', '?')} | "
            f"{fmt('devshm_leaked')} | "
            f"{fmt('env_leaked')} | "
            f"{r.get('entropy_collisions', '—')} |"
        )
    RESULTS_MD_PATH.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()

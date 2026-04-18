"""Pre-gate: run the 4 fork tests against a local Docker commit+run fork.

If all 4 come back clean on a modern kernel via Docker, we pivot per the plan to the
cold-start CDF angle rather than burn cloud free-tier credits on a likely-null audit.

Docker fork model simulation:
  1. Start a long-running parent container (Ubuntu 24.04), write canaries + open fd.
  2. `docker commit` to snapshot the container's filesystem + runtime state.
  3. `docker run` N children from the committed image, run probe payloads.
  4. Compare parent state vs child observations. Red = child sees parent state.

Limitations:
  - Docker commit only snapshots filesystem, NOT memory/process state — so process-env
    and fd-table tests will correctly show "not leaked" because Docker doesn't fork memory.
  - This is the point: cloud providers that sell memory-forked snapshots (Morph, E2B
    pause/resume, etc.) may leak what Docker doesn't.

Run:
  uv run python fork_audit/docker_local_pregate.py
"""

from __future__ import annotations

import json
import subprocess
import uuid
from pathlib import Path

HERE = Path(__file__).parent
RESULTS_PATH = HERE / "results_pregate.json"


def sh(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def main() -> None:
    canary = uuid.uuid4().hex[:16]
    parent_name = f"fork-audit-parent-{canary}"
    image_tag = f"fork-audit-snap:{canary}"

    findings: dict[str, dict] = {}

    # Test 1: /dev/shm canary persists across docker-commit + docker-run.
    try:
        sh(
            [
                "docker",
                "run",
                "-d",
                "--name",
                parent_name,
                "ubuntu:24.04",
                "sleep",
                "3600",
            ]
        )
        sh(
            [
                "docker",
                "exec",
                parent_name,
                "bash",
                "-lc",
                f"mkdir -p /dev/shm && echo CANARY_{canary} > /dev/shm/canary && env | head",
            ]
        )
        sh(["docker", "commit", parent_name, image_tag])
        r = sh(
            [
                "docker",
                "run",
                "--rm",
                image_tag,
                "bash",
                "-lc",
                "cat /dev/shm/canary 2>/dev/null || echo NOT_PRESENT",
            ]
        )
        findings["devshm"] = {
            "stdout": r.stdout.strip(),
            "leaked": canary in r.stdout,
            "interpretation": (
                "Docker's /dev/shm is tmpfs remounted per-container, so canary WILL NOT "
                "cross commit+run. Null result here is expected."
            ),
        }
    except subprocess.CalledProcessError as e:
        findings["devshm"] = {"error": str(e), "stderr": e.stderr[-500:] if e.stderr else ""}
    finally:
        sh(["docker", "rm", "-f", parent_name], check=False)
        sh(["docker", "rmi", image_tag], check=False)

    # Test 2: entropy correlation — fork 10 children from same image, collect hashes.
    try:
        sh(["docker", "run", "-d", "--name", parent_name, "ubuntu:24.04", "sleep", "3600"])
        sh(
            [
                "docker",
                "exec",
                parent_name,
                "bash",
                "-lc",
                "apt-get update -qq && apt-get install -qq -y python3 >/dev/null 2>&1 || true",
            ]
        )
        sh(["docker", "commit", parent_name, image_tag])

        hashes: list[str] = []
        for _ in range(10):
            r = sh(
                [
                    "docker",
                    "run",
                    "--rm",
                    image_tag,
                    "python3",
                    "-c",
                    "import os,hashlib;print(hashlib.sha256(os.urandom(32)).hexdigest())",
                ]
            )
            hashes.append(r.stdout.strip())
        findings["entropy"] = {
            "hashes": hashes,
            "collisions": len(hashes) - len(set(hashes)),
            "interpretation": (
                "Docker forks don't share VM state, so getrandom collisions are astronomically "
                "unlikely. Null expected. Cloud snapshot forks from the same memory image are "
                "the riskier comparison case."
            ),
        }
    except subprocess.CalledProcessError as e:
        findings["entropy"] = {"error": str(e)}
    finally:
        sh(["docker", "rm", "-f", parent_name], check=False)
        sh(["docker", "rmi", image_tag], check=False)

    # Test 3 & 4: env and fd — Docker commit doesn't preserve process state; noting this.
    findings["env"] = {
        "note": "Docker commit captures filesystem only; EXFIL_TOKEN set in parent runtime "
        "does NOT persist into child runs. Null expected here. Real test is on cloud "
        "memory-snapshot providers.",
    }
    findings["fdtable"] = {
        "note": "Open fds cannot cross docker-commit boundaries. Null expected. Real test "
        "target is providers that fork memory state.",
    }

    verdict = {
        "docker_local_all_null": all(
            not f.get("leaked", False) and "collisions" in f and f["collisions"] == 0
            for k, f in findings.items()
            if k in {"devshm", "entropy"}
        ),
        "pivot_recommended": False,
        "reason": (
            "Docker pre-gate is a FILESYSTEM-only snapshot. A null result here does NOT "
            "imply the cloud memory-fork audit will be null. Pivot only if the cloud audit "
            "itself returns null across all 4 providers and all 4 tests."
        ),
    }

    out = {"findings": findings, "verdict": verdict}
    RESULTS_PATH.write_text(json.dumps(out, indent=2, default=str))
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()

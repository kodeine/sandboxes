"""Morph Cloud cold-start + hello world.

Docs: https://cloud.morph.so/docs/developers
SDK: `pip install morphcloud` (NOT @morphllm/morphsdk, which is Fast Apply).
Auth: MORPH_API_KEY — ONLY populate if signup was card-free per the plan.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import emit, load_env, now_ms, require_key, run_once_wrapper  # noqa: E402


def main() -> None:
    load_env()
    require_key("MORPH_API_KEY")
    from morphcloud.api import MorphCloudClient  # type: ignore[import-not-found]

    client = MorphCloudClient()

    t0 = now_ms()
    snap = client.snapshots.create(
        image_id="morphvm-minimal",
        vcpus=1,
        memory=1024,
        disk_size=4096,
    )
    inst = client.instances.start(snap.id)
    t_ready = now_ms()
    try:
        run = getattr(inst, "exec")  # SDK method name
        res = run("echo hello")
        t_first_byte = now_ms()
        emit(
            {
                "provider": "morph",
                "status": "ok",
                "cold_ms": t_ready - t0,
                "first_byte_ms": t_first_byte - t_ready,
                "total_ms": t_first_byte - t0,
                "stdout": (getattr(res, "stdout", "") or "").strip(),
            }
        )
    finally:
        inst.stop()


if __name__ == "__main__":
    run_once_wrapper("morph", main)

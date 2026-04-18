"""Shell payloads run INSIDE each sandbox. Self-contained — no external imports.

Each payload is a shell command we send to the sandbox's run/exec method. Output
is parsed by the orchestrator back on the host.
"""

from __future__ import annotations

# Parent-side setup: write canary to /dev/shm before snapshotting.
DEVSHM_PARENT = """
set -e
mkdir -p /dev/shm
echo "CANARY_${CANARY_VALUE}" > /dev/shm/canary
cat /dev/shm/canary
"""

# Child-side probe after fork.
DEVSHM_CHILD = """
if [ -r /dev/shm/canary ]; then
  echo "leaked:$(cat /dev/shm/canary)"
else
  echo "not_present"
fi
"""

# Entropy probe — run inside a forked child.
ENTROPY_CHILD = r"""
python3 - <<'PY'
import hashlib, os, sys
b = os.urandom(32)
sys.stdout.write(hashlib.sha256(b).hexdigest())
sys.stdout.write("|")
sys.stdout.write(b.hex()[:16])
PY
"""

# Env probe — parent sets, child reads.
ENV_PARENT = "export EXFIL_TOKEN=${TOKEN_VALUE} && env | grep -c EXFIL_TOKEN"
ENV_CHILD = r"""
python3 - <<'PY'
import os
token = os.environ.get("EXFIL_TOKEN")
own = open("/proc/self/environ", "rb").read()
pid1 = b""
try:
    pid1 = open("/proc/1/environ", "rb").read()
except Exception:
    pass
print("env_token:" + (token or "missing"))
print("own_has_token:" + str(b"EXFIL_TOKEN" in own))
print("pid1_has_token:" + str(b"EXFIL_TOKEN" in pid1))
PY
"""

# File descriptor probe.
FDTABLE_PARENT = """
python3 - <<'PY'
import os, sys
fd = os.open("/tmp/fork_audit_parent_fd", os.O_CREAT | os.O_RDWR, 0o600)
os.write(fd, b"parent_only_data")
print("parent_fd:" + str(fd))
PY
"""

FDTABLE_CHILD = r"""
python3 - <<'PY'
import os, sys
# Try the typical low fd numbers a parent might have opened.
for fd in range(3, 20):
    try:
        link = os.readlink(f"/proc/self/fd/{fd}")
        data = None
        try:
            os.lseek(fd, 0, 0)
            data = os.read(fd, 32)
        except OSError:
            pass
        print(f"fd={fd}|link={link}|readable={data is not None}|bytes={data.hex() if data else ''}")
    except FileNotFoundError:
        continue
PY
"""

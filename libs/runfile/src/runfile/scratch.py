"""Where a stack that starts its own programs keeps its working folder (moved from the Mission Control tests' corepath, which a pass's private host service shares): a tmpfs with
room when the machine has one, the TMPDIR otherwise, and the operator's word (OUTPOST_SCRATCH) over both. Found by the W7 stall trace: the simulator's stalls were the shared
machine's btrfs on dm-crypt while the simulator's own folder lived there. Standard library only.

    root = scratch_root()                      # a Path, or None for the TMPDIR
    tmp = Path(tempfile.mkdtemp(prefix="pass-", dir=root))
    port = free_port()                         # a free loopback port; never the operator's host service (8050)
"""

from __future__ import annotations

import os
import socket
from pathlib import Path

SCRATCH_ENV = "OUTPOST_SCRATCH"      # a folder for the stack's working folder, or "disk" for the TMPDIR (no tmpfs)
SCRATCH_MIN_BYTES, SCRATCH_MIN_INODES = 2 << 30, 20000     # a full test-core-path ROBOT=duck ENV=pollen run needs under 100 MB; the room is for the machine's other users of it
SCRATCH_CANDIDATES = ("/dev/shm", f"/run/user/{os.getuid()}")
OPERATORS_PORTS = (8050, 8060, 8070)      # the host service, Mission Control and the Observatory of the operator's own stack: never handed out


def free_port() -> int:
    """A free loopback port, never one of the operator's three."""
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if port not in OPERATORS_PORTS:
            return port


def _fstype(path: str) -> str | None:
    best = None
    for line in Path("/proc/mounts").read_text().splitlines():
        mount, kind = line.split()[1:3]
        if (path == mount or path.startswith(mount.rstrip("/") + "/")) and (best is None or len(mount) > len(best[0])):
            best = (mount, kind)
    return best[1] if best else None


def on_tmpfs(path) -> bool:
    return _fstype(str(Path(path).resolve())) == "tmpfs"


def scratch_root(candidates: tuple = SCRATCH_CANDIDATES, fstype=_fstype, statvfs=os.statvfs, usable=lambda p: os.path.isdir(p) and os.access(p, os.W_OK)) -> Path | None:
    """Where the stack's working folder goes: OUTPOST_SCRATCH if set (a folder; "disk" for none), else the first tmpfs with room, else None (the TMPDIR).
    The W7 stall trace (2026-12-15): of three full test-core-path ROBOT=duck ENV=pollen runs with the folder on the machine's btrfs on dm-crypt one passed, two failed by guardrail
    stalls with the machine's disk waiting; three on /dev/shm passed, no stall of a second."""
    named = os.environ.get(SCRATCH_ENV)
    if named:
        return None if named == "disk" else Path(named)
    for c in candidates:
        if not usable(c) or fstype(c) != "tmpfs":
            continue
        v = statvfs(c)
        if v.f_bavail * v.f_frsize >= SCRATCH_MIN_BYTES and v.f_favail >= SCRATCH_MIN_INODES:
            return Path(c)
    return None

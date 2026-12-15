"""Where a core-path stack keeps its working folder (corepath.scratch_root): a tmpfs with room when the machine has one, the TMPDIR otherwise,
and the operator's word (ROBOTICS_LAB_SCRATCH) over both. Found by the W7 stall trace: the sim's stalls were the shared machine's btrfs on dm-crypt (a
btrfs process in disk wait, kcryptd and btrfs flush workers busy) while the sim's own folder lived there.
Run: cd apps/mission-control && uv run python tests/test_scratch_root.py"""

import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from common import check, finish

import corepath

mounts = {"/dev/shm": "tmpfs", "/run/user/1000": "tmpfs", "/home": "btrfs"}
free = {"/dev/shm": (4 << 30, 1000000), "/run/user/1000": (4 << 30, 1000000)}
real = tempfile.mkdtemp()
fake = lambda path: SimpleNamespace(f_bavail=free[path][0] // 4096, f_frsize=4096, f_favail=free[path][1])      # noqa: E731


def pick(env=None, **kw):
    os.environ.pop(corepath.SCRATCH_ENV, None)
    if env is not None:
        os.environ[corepath.SCRATCH_ENV] = env
    return corepath.scratch_root(candidates=("/dev/shm", "/run/user/1000"), fstype=lambda p: mounts.get(p), statvfs=fake, usable=lambda p: True, **kw)


check("a tmpfs with room is the root: the first candidate", pick() == Path("/dev/shm"), pick())
free["/dev/shm"] = (1 << 30, 1000000)
check("under the room the run needs (2 GiB): the next candidate", pick() == Path("/run/user/1000"), pick())
free["/dev/shm"] = (4 << 30, 100)
check("... or the inodes (20000): the next candidate", pick() == Path("/run/user/1000"), pick())
free["/run/user/1000"] = (1 << 30, 1000000)
check("no candidate has room: None, the TMPDIR stays", pick() is None, pick())
free["/dev/shm"] = (4 << 30, 1000000)
mounts["/dev/shm"] = "btrfs"
check("a candidate that is not a tmpfs (a folder on the disk) is not used", pick() is None, pick())
mounts["/dev/shm"] = "tmpfs"
check("ROBOTICS_LAB_SCRATCH names the root: used as given", pick(env=real) == Path(real), pick(env=real))
check("ROBOTICS_LAB_SCRATCH=disk: no tmpfs, whatever the machine has", pick(env="disk") is None)
os.environ.pop(corepath.SCRATCH_ENV, None)
check("the real machine: a root with room or None, never a path that is not a directory",
      corepath.scratch_root() is None or corepath.scratch_root().is_dir(), corepath.scratch_root())
finish("scratch root")

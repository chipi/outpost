"""The text logs of the programs a host service starts, kept in memory. A program that drives or simulates a robot writes its log from the loop that does it, and a shared machine's disk
can hold one write up for seconds: Pollen's `robotd` stood in such writes for up to 8 s (2026-12-28) and the duck fell in two of them (2026-12-29). We cannot change how every program logs,
so the file is moved instead, for every robot and simulator here and nowhere else.

    with open(memlog.at(state / "robotd.log"), "w") as log: ...

`at` leaves a link at the path everybody knows and gives that path back: who reads the log finds it where it was. The file is on a tmpfs with room (runfile.scratch, OUTPOST_SCRATCH over it) and
is gone after a restart of the machine, as its program is. With no such tmpfs, or when the path is on one already, it is a plain file. A run's own record is never put here: it goes to the disk
behind its writer (runfile.behind)."""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
from pathlib import Path

from runfile import scratch

OWNER = ".of"        # in each folder of logs: the folder the logs belong to, so what a deleted one left is cleared


def at(path: Path) -> Path:
    path = Path(path)
    if path.is_symlink():
        path.unlink()
    root = scratch.scratch_root()
    if root is None or scratch.on_tmpfs(path.parent):
        return path
    try:
        base = _private(root / f"outpost-logs-{os.getuid()}")
        _clear(base)
        home = path.parent.resolve()
        folder = _private(base / hashlib.sha256(str(home).encode()).hexdigest()[:16])
        (folder / OWNER).write_text(str(home))
        target = folder / path.name
        target.write_text("")
        path.unlink(missing_ok=True)
        path.symlink_to(target)
    except OSError:
        if path.is_symlink():
            path.unlink()
    return path


def _private(folder: Path) -> Path:
    """The folder, this user's and nobody else's: the tmpfs is every user's, so one somebody else made there is refused."""
    folder.mkdir(mode=0o700, exist_ok=True)
    s = folder.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid():
        raise OSError(f"{folder} is not a folder of this user's")
    return folder


def _clear(base: Path) -> None:
    for folder in base.iterdir():
        try:
            gone = not Path((folder / OWNER).read_text()).is_dir()
        except OSError:
            continue
        if gone:
            shutil.rmtree(folder, ignore_errors=True)

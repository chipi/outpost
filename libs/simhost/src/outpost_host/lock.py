"""The per-machine simulator lock (ADR-0040 decision 11, "the lock stays in the library"): one simulator job at a time on this machine,
whether it is a person's command, an agent's test or the host service's `up`.

An exclusive flock(2) on one file, ${OUTPOST_SIM_LOCK}, else ${XDG_RUNTIME_DIR:-/tmp}/robotics-lab-sim.lock (the file kept its name when the variable
was renamed), with the holder's pid and command written into it. A person's or an agent's job takes it with `outpost-host lock -- COMMAND` (`run`, below),
which sets OUTPOST_SIM_LOCK_HELD to that file: the job does not wait for itself, and here the lock is then taken as already held (the outer job holds it;
this process only serialises its own threads). `held()` reads the variable and never sets it: a daemon started inside a hold would otherwise inherit a claim
on a lock it does not keep.

`held()` is reentrant in a process (reset takes it, and so does the service that called reset) and serialises the process's threads.
A wait that outlasts the timeout raises LockTimeout, which says who holds the lock. Standard library only."""

from __future__ import annotations

import contextlib
import fcntl
import os
import sys
import threading
import time

ENV = "OUTPOST_SIM_LOCK"
HELD = "OUTPOST_SIM_LOCK_HELD"
TIMEOUT_ENV = "OUTPOST_SIM_LOCK_TIMEOUT"
DEFAULT_TIMEOUT_S = 7200.0
POLL_S = 0.2
WAITING = 75                # EX_TEMPFAIL: the lock was not free in time; not a status a command of ours returns

_threads = threading.RLock()     # this process's one hold; its depth is counted below, always read under it
_depth = 0
_fd: int | None = None


class LockTimeout(RuntimeError):
    """The lock was not free in time; the message names the file and the holder."""


def path() -> str:
    explicit = os.environ.get(ENV)
    if explicit:
        return os.path.expanduser(explicit)
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "robotics-lab-sim.lock")


def timeout_s() -> float:
    return float(os.environ.get(TIMEOUT_ENV, DEFAULT_TIMEOUT_S))


def _read(fd: int) -> str:
    try:
        return os.pread(fd, 400, 0).decode(errors="replace").strip()
    except OSError:
        return ""


def holder() -> str:
    """What the current holder wrote into the lock file (empty for a plain flock(1) holder, or when nobody holds it)."""
    try:
        fd = os.open(path(), os.O_RDONLY)
    except OSError:
        return ""
    try:
        return _read(fd)
    finally:
        os.close(fd)


def status() -> dict:
    """{"held": bool, "holder": "pid N command" or ""}: asked of the file, so it also sees a job under `outpost-host lock` or another process."""
    p = path()
    if _depth or os.environ.get(HELD) == p:
        return {"held": True, "holder": holder()}
    try:
        fd = os.open(p, os.O_RDWR | os.O_CREAT, 0o666)
    except OSError:
        return {"held": False, "holder": ""}
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"held": True, "holder": _read(fd)}
        return {"held": False, "holder": ""}
    finally:
        os.close(fd)


def child_env() -> dict:
    """This process's environment for a daemon it starts: without the HELD claim, which a daemon outlives (the lock is not the daemon's)."""
    return {k: v for k, v in os.environ.items() if k != HELD}


def _say(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


@contextlib.contextmanager
def held(timeout: float | None = None, command: str | None = None, say=_say):
    """The machine's simulator lock, for the length of the block. `command` is what the holder file says this hold is for."""
    global _depth, _fd
    limit = timeout_s() if timeout is None else timeout
    end = time.monotonic() + limit
    p = path()
    if not _threads.acquire(timeout=max(limit, 0)):
        raise LockTimeout(f"{p}: another thread of this process held the simulator lock for {limit:g} s ({holder() or 'no holder written'})")
    try:
        if _depth == 0 and os.environ.get(HELD) != p:
            _fd = _flock(p, end, limit, say)
            os.ftruncate(_fd, 0)
            os.pwrite(_fd, f"pid {os.getpid()} {command or ' '.join(sys.argv)}"[:200].encode() + b"\n", 0)
        _depth += 1
    except BaseException:
        _threads.release()
        raise
    try:
        yield
    finally:
        _depth -= 1
        try:
            if _depth == 0 and _fd is not None:
                try:
                    os.ftruncate(_fd, 0)
                finally:
                    os.close(_fd)         # closing the open file description is what releases the flock
                    _fd = None
        finally:
            _threads.release()


def _flock(p: str, end: float, limit: float, say) -> int:
    fd = os.open(p, os.O_RDWR | os.O_CREAT, 0o666)
    told = False
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            pass
        who = _read(fd)
        if not told:
            say(f"outpost-host: waiting for the simulator lock {p}" + (f" (held by {who})" if who else "") + f", up to {limit:g} s")
            told = True
        if time.monotonic() >= end:
            os.close(fd)
            raise LockTimeout(f"{p}: the simulator lock was not free in {limit:g} s" + (f"; held by {who}" if who else ""))
        time.sleep(POLL_S)


def run(command: list, timeout: float | None = None, say=_say) -> int:
    """Run `command` under the lock, replacing this process by it (`outpost-host lock -- COMMAND`): its exit status, signals and output are its own, and the lock
    is released when it exits. It returns only 75 (the lock was not free in `timeout`), 127 (no such command) or 126 (not executable). The open file description
    carries the lock across the exec, so the holder is the command's own pid."""
    limit = timeout_s() if timeout is None else timeout
    p = path()
    if os.environ.get(HELD) != p:
        try:
            fd = _flock(p, time.monotonic() + limit, limit, say)
        except LockTimeout as exc:
            say(f"outpost-host lock: {exc}; not running {command[0]}")
            return WAITING
        os.ftruncate(fd, 0)
        os.pwrite(fd, f"pid {os.getpid()} {' '.join(command)[:200]}\n".encode(), 0)
        os.set_inheritable(fd, True)
        os.environ[HELD] = p
    try:
        os.execvp(command[0], command)
    except OSError as exc:
        say(f"outpost-host lock: cannot run {command[0]}: {exc}")
        return 127 if isinstance(exc, FileNotFoundError) else 126

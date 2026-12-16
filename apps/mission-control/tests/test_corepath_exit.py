"""Leaving a core-path `Stack` takes the robot down (corepath.py's docstring): no program the host service started is left running.

NOT in `make test-mission-control` (it brings the NXT up in MuJoCo, under the simulator lock):
    cd apps/mission-control && ../../libs/simhost/.venv/bin/outpost-host lock -- uv run --frozen python tests/test_corepath_exit.py

The stack's block ends by stopping its programs. The host service takes its robot down only when it is stopped and given time to finish: a slow one (a loaded machine) can take
longer than the stack waited, and its SIGKILL then leaves nxt-web, the connector, the referee and the navigator running (a test_nxt_page run, 2026-12-16, nine hours). Here the wait for a
program to end is capped at 1 s, a slow shutdown made certain: only a stack that has taken the robot down through the service before it stops it leaves nothing.
What the host service started is found by the scratch folder, which its command lines or environment hold."""

import os
import shutil
import signal
import subprocess
from pathlib import Path

from common import check, finish
from corepath import Stack, wait_for

CAP_S = 1.0
_wait = subprocess.Popen.wait
subprocess.Popen.wait = lambda self, timeout=None: _wait(self, None if timeout is None else min(timeout, CAP_S))


def holders(needle: str, ignore: set) -> dict:
    """pid -> command line of every live (not zombie) process whose command line or environment holds `needle`, outside `ignore`."""
    found = {}
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) in ignore:
            continue
        try:
            cmd = (p / "cmdline").read_bytes()
            blob = cmd + (p / "environ").read_bytes()
            stat = (p / "stat").read_text()
        except OSError:
            continue
        if stat.rsplit(")", 1)[1].split()[0] != "Z" and needle.encode() in blob:
            found[int(p.name)] = cmd.replace(b"\0", b" ").decode(errors="replace").strip()
    return found


stack = Stack("nxt-shooterbot", "mujoco", prefix="cx-")
tmp, started = "", {}
try:
    with stack:
        tmp = str(stack.tmp)
        stack.bring_up()
        own = {p.pid for p in stack.procs}
        # the programs the host service started: not the stack's three, nor what their `uv run` wrappers started in the same process groups
        found = holders(tmp, {os.getpid()})
        started = {pid: cmd for pid, cmd in found.items() if os.getpgid(pid) not in own}
        print("started by the host service:", *[f"{pid} {cmd[:90]}" for pid, cmd in sorted(started.items())], sep="\n  ")
        check("the host service started programs of its own", len(started) >= 3, len(started))
finally:
    left = {}
    if tmp:
        wait_for(lambda: not holders(tmp, {os.getpid()}), 10, 0.5)
        left = holders(tmp, {os.getpid()})
        for pid in left:        # only what this test found, by pid: the machine is clean whatever the verdict
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
if tmp:
    shutil.rmtree(tmp, True)
check("leaving the block leaves no program of the stack running", not left, {pid: c[-60:] for pid, c in left.items()})
finish("test_corepath_exit")

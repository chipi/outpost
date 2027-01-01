"""A test that is killed leaves none of its three servers running (runfile.parentwatch; 2027-01-01: servers of cut-off tests, 4 to 15 days old). The stack's own servers, started through
`uv run` as every test starts them; no robot is brought up and no simulator started.

Run: cd apps/mission-control && uv run --frozen python tests/test_stack_cut_off.py"""

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from common import check, finish
from corepath import Stack
from runfile.parentwatch import started_at

HERE = Path(__file__).resolve().parent
TEST = ("import time; from corepath import Stack\n"
        "with Stack('nxt-shooterbot', 'mujoco', prefix='co-') as s:\n"
        "    print('UP', s.tmp, *[p.pid for p in s.procs], flush=True); time.sleep(120)\n")


def group(pgid: int) -> dict:
    """pid -> command line of every live process of the group: `uv run` and the server it started."""
    found = {}
    for p in Path("/proc").iterdir():
        try:
            if p.name.isdigit() and os.getpgid(int(p.name)) == pgid and started_at(int(p.name)) is not None:
                found[int(p.name)] = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()[-80:]
        except OSError:
            continue
    return found


test = subprocess.Popen([sys.executable, "-c", TEST], cwd=HERE, stdout=subprocess.PIPE, text=True, start_new_session=True)
said, up = [], None
for line in test.stdout:
    said.append(line.strip())
    if line.startswith("UP "):
        up = line.split()
        break
check("the stack's three servers came up", up is not None and len(up) == 5, said[-6:])
tmp, groups = None, []
try:
    if up:
        tmp, groups = Path(up[1]), [int(x) for x in up[2:]]
        before = {g: group(g) for g in groups}
        time.sleep(3)
        check("while the test lives they run, each behind its `uv run`", all(len(group(g)) == len(before[g]) >= 2 for g in groups), before)
        os.kill(test.pid, signal.SIGKILL)
        test.wait()
        end = time.monotonic() + 30
        while any(group(g) for g in groups) and time.monotonic() < end:
            time.sleep(0.2)
        check("a test that was killed leaves none of them", not any(group(g) for g in groups), {g: group(g) for g in groups})
finally:
    test.kill()
    for g in groups:
        if group(g):
            os.killpg(g, signal.SIGKILL)
    if tmp is not None:
        shutil.rmtree(tmp, True)

# a failed night's recordings outlive its scratch folder when a folder for them is named, and only then
root = Path(tempfile.mkdtemp(prefix="kept-"))
s = object.__new__(Stack)
s.tmp = root / "np-abc"
for name in ("data/runs/duck/apartment/mc1/run.mcap", "state/host/duck-pollen/sim/duck-a.log", "state/index.sqlite"):
    (s.tmp / name).parent.mkdir(parents=True, exist_ok=True)
    (s.tmp / name).write_text(name)
os.environ.pop("CORE_PATH_KEPT", None)
s._keep_recordings()
check("with no folder named nothing is kept", sorted(p.name for p in root.iterdir()) == ["np-abc"])
os.environ["CORE_PATH_KEPT"] = str(root / "kept")
s._keep_recordings()
got = sorted(str(p.relative_to(root / "kept" / "np-abc")) for p in (root / "kept").rglob("*") if p.is_file())
check("the runs and the programs' logs are kept, each at its place, and no more", got == ["data/runs/duck/apartment/mc1/run.mcap", "state/host/duck-pollen/sim/duck-a.log"], got)
del os.environ["CORE_PATH_KEPT"]
shutil.rmtree(root, True)
finish("STACK CUT OFF")

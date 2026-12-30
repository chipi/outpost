"""The programs' text logs in memory (outpost_host.memlog): the link at the known path, what is read through it, and every case where the log stays a plain file.
No simulator. Run: cd libs/simhost && uv run python tests/test_memlog.py"""

import atexit
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from outpost_host import lock, memlog
from outpost_host.drivers import start_daemon, stop_daemon
from runfile import scratch

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="memlog-"))
atexit.register(shutil.rmtree, tmp, True)
os.environ[lock.ENV] = str(tmp / "sim.lock")
os.environ.pop(lock.HELD, None)
memory = tmp / "memory"
memory.mkdir()
os.environ[scratch.SCRATCH_ENV] = str(memory)
real_on_tmpfs = scratch.on_tmpfs
scratch.on_tmpfs = lambda path: False       # wherever this machine keeps its temporary files, they stand for a disk here
state = tmp / "state"
state.mkdir()

(state / "a.log").write_text("the last start's")
path = memlog.at(state / "a.log")
check("the path given back is the one asked for, a link into memory, empty", path == state / "a.log" and path.is_symlink() and memory in path.resolve().parents and path.read_text() == "",
      path.resolve())
with open(path, "w") as f:
    f.write("one line\n")
check("what is written is read at the old path", path.is_symlink() and (state / "a.log").read_text() == "one line\n")
check("the folders in memory are this user's alone", all((d.stat().st_mode & 0o777) == 0o700 for d in (path.resolve().parent, path.resolve().parent.parent)))

start_daemon([sys.executable, "-c", "print('hello', flush=True); import time; time.sleep(60)"], state, "b", program="time.sleep")
deadline = time.monotonic() + 10
while time.monotonic() < deadline and "hello" not in (state / "b.log").read_text():
    time.sleep(0.05)
check("a program the service starts logs there", (state / "b.log").is_symlink() and (state / "b.log").read_text() == "hello\n")
stop_daemon(state, "b", program="time.sleep")
check("... and its log is still read after it stopped", (state / "b.log").read_text() == "hello\n")

shutil.rmtree(memory / f"outpost-logs-{os.getuid()}")
with open(memlog.at(state / "a.log"), "w") as f:
    f.write("after a restart of the machine\n")
check("a link whose memory a restart of the machine emptied is made anew", (state / "a.log").is_symlink() and (state / "a.log").read_text() == "after a restart of the machine\n")

other = tmp / "other"
other.mkdir()
left = memlog.at(other / "a.log").resolve()
check("two folders' logs of one name are two files", left != (state / "a.log").resolve())
shutil.rmtree(other)
memlog.at(state / "c.log")
check("the logs of a folder that is gone are cleared, the others kept", not left.exists() and (state / "a.log").read_text().startswith("after"))

os.environ[scratch.SCRATCH_ENV] = "disk"
with open(memlog.at(state / "a.log"), "w") as f:
    f.write("on the disk\n")
check("OUTPOST_SCRATCH=disk: a plain file, the link gone", not (state / "a.log").is_symlink() and (state / "a.log").read_text() == "on the disk\n")
os.environ[scratch.SCRATCH_ENV] = str(memory)
scratch.on_tmpfs = lambda path: True
check("a folder that is in memory already: a plain file", not memlog.at(state / "d.log").is_symlink())
scratch.on_tmpfs = lambda path: False

taken = tmp / "taken"
(tmp / "elsewhere").mkdir()
taken.mkdir()
(taken / f"outpost-logs-{os.getuid()}").symlink_to(tmp / "elsewhere")
os.environ[scratch.SCRATCH_ENV] = str(taken)
check("a link in the place of our folder is not followed: a plain file", not memlog.at(state / "e.log").is_symlink() and not list((tmp / "elsewhere").iterdir()))
scratch.on_tmpfs = real_on_tmpfs

print("MEMLOG", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)

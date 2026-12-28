"""A log written behind the loop that makes it (runfile.behind): a disk that stands still costs the loop nothing, and nothing is lost or out of order. The disk here is a pipe nobody reads:
once its 64 KB are full a write to it blocks in the kernel, as one to a busy disk does (the duck's pauses of 1.2 to 4 s, 2026-12-28: the navigator and the referee both in
folio_wait_bit_common, the simulator going on). No robot, no simulator.
Run: `uv run python tests/test_behind.py` in libs/runfile."""

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

from runfile import keys
from runfile.mcapio import LIVE, Recorder, new_run, read
from runfile.truthcopy import TruthLog

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:240]}]" if detail != "" else ""), flush=True)
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="behind-"))


class StuckDisk:
    """A path whose writes block until `free()`; then everything written is in `got`."""

    def __init__(self, name: str):
        self.path, self.got = tmp / name, b""
        os.mkfifo(self.path)
        self._r = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK)

    def free(self) -> None:
        os.set_blocking(self._r, True)
        self._t = threading.Thread(target=self._read, daemon=True)
        self._t.start()

    def _read(self) -> None:
        while part := os.read(self._r, 1 << 16):
            self.got += part

    def all(self) -> bytes:
        self._t.join(10)
        return self.got


def within(seconds: float, fn) -> bool:
    t = threading.Thread(target=fn, daemon=True)
    t.start()
    t.join(seconds)
    return not t.is_alive()


# ---- the truth log: the sampler's thread writes it 20 times a second
disk = StuckDisk("truth.jsonl")
log = TruthLog(disk.path, behind=True)
N = 2000
ok = within(3.0, lambda: [log.add(i, (i / 1000, 0.0, 0.0), 0.1, (1, 0, 0, 0), i / 20) for i in range(1, N + 1)])
check("a disk that stands still does not hold up the truth's sampler", ok, len(log.ns))
disk.free()
check("... and once it goes on, closing leaves every sample in the file, in order", within(10.0, log.close) and [json.loads(x)["wall_ns"] for x in disk.all().splitlines()] == list(range(1, N + 1)), len(disk.got))

if failures:
    print("BEHIND FAIL " + ", ".join(failures), flush=True)
    os._exit(1)      # the writer that is held up is a thread in the kernel: it is not waited for

from runfile.behind import Behind  # noqa: E402

# ---- the writer itself
f = Behind(open(tmp / "a.txt", "a"))
for i in range(500):
    f.write(f"{i}\n")
f.flush()
check("after flush the file is whole for another reader, still open", (tmp / "a.txt").read_text().split() == [str(i) for i in range(500)])
time.sleep(0.6)
check("a writer with nothing to do keeps no thread", not [t for t in threading.enumerate() if t.name.startswith("behind")], [t.name for t in threading.enumerate()])
f.write("again\n")
f.close()
f.close()
check("... and starts one again; closing twice is harmless", (tmp / "a.txt").read_text().endswith("499\nagain\n"))


class Full:
    def write(self, _data):
        raise OSError(28, "No space left on device")

    def flush(self):
        pass

    def close(self):
        pass


def raises(fn) -> str:
    try:
        fn()
    except OSError as e:
        return str(e)
    return ""


f = Behind(Full())
f.write("x")
check("a write that failed is said at the flush", "No space left" in raises(f.flush), raises(f.flush))
check("... at the next write, and at the close", "No space left" in raises(lambda: f.write("y")) and "No space left" in raises(f.close))
disk = StuckDisk("limit")
f = Behind(open(disk.path, "ab", buffering=0), limit=200_000)
said = raises(lambda: [f.write(b"z" * 1000) for _ in range(400)])
check("a disk that never goes on does not fill the memory: past the limit the write fails, and says so", "behind" in said, said)

# ---- the run's recording, for a program that drives
key = keys.make_key("r", "s", "one")
rec = Recorder(keys.run_dir(tmp, key), new_run(key, {"name": "r"}, "s", "goal", time.time_ns(), "writer"), behind=True)
for i in range(200):
    rec.add(i / 20, "event", {"kind": "note", "text": str(i)})
rec.flush()
live = (rec.dir / LIVE).stat().st_size
rec.close()
rows = [int(r[2]["text"]) for r in read(rec.dir) if r[1] == "event" and r[2].get("kind") == "note"]
check("a recording written behind is whole at flush, and its compacted file has every record in order", live > 0 and rows == list(range(200)), (live, len(rows)))

print("BEHIND FAIL " + ", ".join(failures) if failures else "BEHIND PASS")
sys.stdout.flush()
os._exit(1 if failures else 0)

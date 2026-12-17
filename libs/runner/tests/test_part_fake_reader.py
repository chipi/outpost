"""The runner merges a real reader recording (VIEWER-PLATFORM-PLAN step 2): libs/sensor's reader, on its fake device, is run as a test program
(its own venv, started and stopped here, its control seam spoken to over a socket: nothing of `outpost_sensor` is imported), records a few
seconds of depth and colour frames, and the file it writes is merged by the runner's TruthCopy into the official run of a payload written
beside it. The merged run reads as the Observatory's Store reads a run, the reader's records sit between ticks at the payload's start plus
t, the ticks keep exactly the truth the copy gives them and no sensor record has any, the run record's `parts` names the recording, and the
payload's own run holds nothing of the reader. The host service does not start the reader here: that is step 3.
Run: cd libs/runner && uv run python tests/test_part_fake_reader.py"""

import atexit
import json
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from runfile import keys, mcapio, sensors
from runfile.store import build
from runfile.truthcopy import TruthCopy, TruthLog

failures = []
READER = Path(__file__).resolve().parents[2] / "sensor" / ".venv" / "bin" / "outpost-sensor"


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="part-fake-reader-"))
atexit.register(shutil.rmtree, tmp, True)


def record_with_the_reader(folder: Path, seconds: float) -> Path:
    """The fake reader, as a program: serve, take the control, start depth and colour, record at 5 Hz for `seconds`, stop, stop the reader."""
    if not READER.exists():
        raise SystemExit(f"FAIL {READER} is not built: make sync-sensor (cd libs/sensor && uv sync --frozen)")
    (folder / "rec").mkdir(parents=True)
    address = folder / "reader.json"
    proc = subprocess.Popen([str(READER), "serve", "--device", "fake", "--name", "cam", "--ws-port", "0", "--control-port", "0", "--recordings-port", "0",
                             "--state", str(folder / "state"), "--recordings", str(folder / "rec"), "--address-file", str(address)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 30
        while not address.exists():
            if proc.poll() is not None or time.monotonic() > deadline:
                raise SystemExit(f"FAIL the reader did not start: {proc.stderr.read() if proc.poll() is not None else 'no address file in 30 s'}")
            time.sleep(0.05)
        port = int(json.loads(address.read_text())["control"].rsplit(":", 1)[1])
        sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        fh, n = sock.makefile("rwb"), [0]

        def call(method, **params):
            n[0] += 1
            fh.write((json.dumps({"jsonrpc": "2.0", "id": n[0], "method": method, "params": params}) + "\n").encode())
            fh.flush()
            reply = json.loads(fh.readline())
            assert "error" not in reply, reply
            return reply["result"]

        call("controller.acquire")
        call("streams.start", names=["depth", "color"])
        call("record.start", streams=["depth", "color"], decimate_hz=5)
        time.sleep(seconds)
        call("record.stop")
        sock.close()
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stderr.close()
    files = sorted((folder / "rec").glob("*.mcap"))
    assert len(files) == 1, files
    return files[0]


recording = record_with_the_reader(tmp / "reader", 2.2)
pf = mcapio.PartFollower(recording)
frames = pf.poll()
ns = [f[1] for f in frames]
check("the reader's file holds depth, colour, calibration and stats, all on sensor channels, and the file's metadata names the recording",
      {sensors.channel(f[0]).stream for f in frames} >= {"depth", "color", "calibration", "stats"} and not pf.take_errors()
      and pf.meta["outpost.recording"]["kind"] == "record" and pf.meta["outpost.recording.end"]["reason"] == "stopped", sorted({f[0] for f in frames}))

# the payload: a run of ticks every 0.1 s, started 0.15 s before the reader's first message and ending 0.15 s after its last
start = min(ns) - 150_000_000
span = (max(ns) - min(ns)) / 1e9 + 0.3
count = int(span / 0.1)
key = keys.make_key("rover", "bench", "payload")
rec = mcapio.Recorder(keys.run_dir(tmp / "payload", key), mcapio.new_run(key, {"name": "rover", "radius": 0.1, "height": 0.1}, "bench", "goal-run", start, "writer"))
truth = TruthLog()
for i in range(1, count + 1):
    wall = start + i * 100_000_000
    rec.add(i / 10, "tick", {"belief": [0.01 * i, 0.0, 0.0], "t_src": i / 10, "raw": {"wall_ns": wall}})
    truth.add(wall, [0.5 + 0.01 * i, 0.2, 0.0])
rec.close()


def official(name: str, part: Path | None) -> tuple[TruthCopy, Path]:
    k = keys.make_key("rover", "bench", name)
    copy = TruthCopy(keys.run_dir(tmp / "payload", key), keys.run_dir(tmp / name, k), k, truth.nearest, part_lag_s=0.0)
    if part:
        copy.add_part(part)
    return copy, copy.finish("passed")


plain, plain_done = official("plain", None)
copy, done = official("merged", recording)
check("with no reader the official run has no `parts` and the copy's figures have none", "parts" not in plain.stats()
      and "parts" not in mcapio.read(plain_done.parent)[0][2])

recs = mcapio.read(done.parent, keep_raw=True)
sensor_recs = [(t, p) for t, k, p in recs if k == "sensor"]
inside = [f for f in frames if start <= f[1] <= start + round(max(t for t, _, _ in recs) * 1e9)]
check("every record of the reader's file inside the run is merged (the cut ones, if any, are counted)",
      copy.stats()["parts"]["merged"] + copy.stats()["parts"]["outside"] == len(frames) and len(sensor_recs) == copy.stats()["parts"]["merged"] >= len(inside) - 1,
      (len(frames), len(sensor_recs), copy.stats()))
off = [(round(abs(p["ns"] - (start + t * 1e9))), p["ns"] - start) for t, p in sensor_recs if abs(p["ns"] - (start + t * 1e9)) > 1000]   # t is read back to the microsecond
check("each is at the payload's started_at_ns + t (its log time), in order, with its bytes as the reader wrote them",
      not off and [p["ns"] for _, p in sensor_recs] == sorted(p["ns"] for _, p in sensor_recs)
      and {p["data"] for _, p in sensor_recs} <= {f[4] for f in frames}, off[:4])
fol = mcapio.Follower(done.parent, keep_raw=True)
again = fol.poll()
check("no tick was lost to a sensor record: the same ticks as the run with no reader, none partial",
      fol.asm.partials == 0 and [(t, p) for t, k, p in again if k == "tick"] == [(t, p) for t, k, p in mcapio.read(plain_done.parent, keep_raw=True) if k == "tick"]
      and not fol.take_errors(), fol.asm.partials)
ticks = [p for t, k, p in recs if k == "tick"]
check("the truth is in the payload's ticks only: every tick paired with its sample, no sensor record has a truth, a pose or a tick part",
      len(ticks) == count and all(p.get("truth") for p in ticks) and all(set(p) == {"topic", "schema", "metadata", "ns", "bytes", "data"} for _, p in sensor_recs),
      copy.stats())
run = [p for t, k, p in recs if k == "run"][0]
check("the run record's `parts` names the reader's recording, its device, rate and calibration",
      run["parts"][0]["recording"] == recording.name and run["parts"][0]["sensor"] == "cam" and run["parts"][0]["program"] == "outpost-sensor"
      and run["parts"][0]["rate_hz"] == 5.0 and run["parts"][0]["device"]["maker"] and len(run["parts"][0]["calibration_sha256"]) == 64, run["parts"])
d = build(mcapio.read(done.parent))
check("the Observatory's Store takes the merged run: nothing rejected, the parts on the run, the end with the copy's figures",
      d.run["rejects"] == 0 and d.run["parts"] == run["parts"] and [p for _, k, p in recs if k == "end"][-1]["truth_copy"]["parts"] == copy.stats()["parts"],
      d.run["rejects"])
check("the payload's own run holds nothing of the reader: no sensor channel, no part named",
      not any(k == "sensor" for _, k, _ in mcapio.read(keys.run_dir(tmp / "payload", key))) and "parts" not in mcapio.read(keys.run_dir(tmp / "payload", key))[0][2])

sys.exit(1 if failures else 0)

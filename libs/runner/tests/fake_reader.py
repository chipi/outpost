"""The fake reader and the official run it is merged into (VIEWER-PLATFORM-PLAN step 2), shared by test_part_fake_reader.py and the Observatory's
seek fixture (apps/observatory/tests/make_seek_fixture.py --from-fake-reader). libs/sensor's reader is a program with its own venv (`cd libs/sensor
&& uv sync --frozen`), started and stopped here, its control seam spoken to over a socket: nothing of `outpost_sensor` is imported."""

import json
import signal
import socket
import subprocess
import time
from pathlib import Path

from runfile import keys, mcapio
from runfile.truthcopy import TruthCopy, TruthLog

READER = Path(__file__).resolve().parents[2] / "sensor" / ".venv" / "bin" / "outpost-sensor"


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


def make_payload(tmp: Path, ns: list, robot: str = "rover", scene: str = "bench", name: str = "payload"):
    """A payload run of ticks every 0.1 s, started 0.15 s before the first of the reader's log times `ns` and ending 0.15 s after the last, with a truth
    sample for each tick: (key, start_ns, tick count, TruthLog)."""
    start = min(ns) - 150_000_000
    span = (max(ns) - min(ns)) / 1e9 + 0.3
    count = int(span / 0.1)
    key = keys.make_key(robot, scene, name)
    rec = mcapio.Recorder(keys.run_dir(tmp / "payload", key), mcapio.new_run(key, {"name": robot, "radius": 0.1, "height": 0.1}, scene, "goal-run", start, "writer"))
    truth = TruthLog()
    for i in range(1, count + 1):
        wall = start + i * 100_000_000
        rec.add(i / 10, "tick", {"belief": [0.01 * i, 0.0, 0.0], "t_src": i / 10, "raw": {"wall_ns": wall}})
        truth.add(wall, [0.5 + 0.01 * i, 0.2, 0.0])
    rec.close()
    return key, start, count, truth


def official(tmp: Path, key: str, truth, robot: str, scene: str, name: str, part: Path | None):
    """The payload's official run `name` under tmp/<name> (the runner's copy, with the reader's recording merged when given): (TruthCopy, file)."""
    k = keys.make_key(robot, scene, name)
    copy = TruthCopy(keys.run_dir(tmp / "payload", key), keys.run_dir(tmp / name, k), k, truth.nearest, part_lag_s=0.0)
    if part:
        copy.add_part(part)
    return copy, copy.finish("passed")

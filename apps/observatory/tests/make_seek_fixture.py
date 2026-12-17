"""Writes a finished, zstd-chunked run with a sensor's channels (color, depth, stats, and tied calibrations for each image stream, `parts` in the run
record) into DATA_DIR/runs/<robot>/<scene>/<run>/, for the Observatory's seek path (`.../streams`, `.../stream`). Prints the run key and the command.
Run: cd apps/observatory && uv run python tests/make_seek_fixture.py DATA_DIR

With `--from-fake-reader` the run is not hand-made: libs/sensor's fake device is run as a program (libs/runner/tests/fake_reader.py, which
test_part_fake_reader.py uses too; `cd libs/sensor && uv sync --frozen` first), records a few seconds of depth and colour, and the recording is merged into
a payload's official run by the runner's TruthCopy.add_part, as step 2 does. Nothing of the sensor's messages is made here."""

import argparse
import importlib.util
import random
import shutil
import sys
import tempfile
from pathlib import Path

from helpers import make_run, tick
from runfile import keys, mcapio
from seek_fixtures import at_ns, calibration, image, raw_image, sensor, stats

KEY = "duck/empty-floor/seek-fixture"
PART = {"program": "outpost-sensor", "version": "0.1.0", "host": "fixture", "sensor": "cam", "recording": "cam.mcap", "device": {"maker": "Luxonis", "model": "OAK-D"},
        "link": "USB 3.0", "rate_hz": 10.0}


def records(n_ticks: int = 60) -> list:
    rng = random.Random(7)
    out = [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})]
    for i in range(n_ticks):
        t = 1.0 + i * 0.1
        out.append(tick(t, i * 0.01))
        out.append((t + 0.04, "sensor", sensor("/cam/color", "foxglove.CompressedImage", image(i, rng), metadata={"sensor": "cam", "kind": "record"})))
        out.append((t + 0.05, "sensor", sensor("/cam/depth", "foxglove.RawImage", raw_image(i, rng), metadata={"sensor": "cam", "kind": "record"})))
        for _ in range(3 if i % 5 == 0 else 1):                       # several messages at one log time: the reader's calibration, once per image
            out.append((t + 0.05, "sensor", sensor("/cam/calibration", "foxglove.CameraCalibration", calibration(i))))
        if i % 10 == 0:
            out.append((t + 0.06, "sensor", sensor("/cam/stats", "outpost.SensorStats", stats(i))))
    out.append((1.0 + n_ticks * 0.1, "end", {"verdict": "ended"}))
    return out


REAL = "duck/empty-floor/seek-real"


def from_fake_reader(data: Path, seconds: float = 3.0) -> str:
    spec = importlib.util.spec_from_file_location("fake_reader", Path(__file__).resolve().parents[3] / "libs" / "runner" / "tests" / "fake_reader.py")
    fr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fr)
    robot, scene, name = keys.split_key(REAL)
    with tempfile.TemporaryDirectory(prefix="seek-real-") as work:
        work = Path(work)
        recording = fr.record_with_the_reader(work / "reader", seconds)
        ns = [f[1] for f in mcapio.PartFollower(recording).poll()]
        key, _start, _count, truth = fr.make_payload(work, ns, robot, scene)
        _copy, done = fr.official(work, key, truth, robot, scene, name, recording)
        dst = keys.run_dir(data, REAL)
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(done.parent, dst)
    return REAL


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("data", type=Path)
    ap.add_argument("--from-fake-reader", action="store_true", help="a run made by the fake device's reader and merged by the runner, not hand-made messages")
    args = ap.parse_args(argv[1:])
    data = args.data.resolve()
    (data / "scenes").mkdir(parents=True, exist_ok=True)
    if args.from_fake_reader:
        key = from_fake_reader(data)
    else:
        key = KEY
        make_run(data, KEY, records(), parts=[PART])
    print(f"wrote {keys.run_dir(data, key) / 'run.mcap'}\nrun: {key}")
    print(f"serve: uv run observatory --data {data} serve --bind 127.0.0.1:PORT    (a free port you choose; not the lab's 8050/8060/8070)")
    print(f"then:  curl http://127.0.0.1:PORT/api/v1/runs/{key}/streams")
    print(f"       curl -i 'http://127.0.0.1:PORT/api/v1/runs/{key}/stream?topic=/cam/color&t=START_NS'")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

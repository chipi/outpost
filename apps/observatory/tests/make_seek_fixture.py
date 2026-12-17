"""Writes a finished, zstd-chunked run with a sensor's channels (color, depth, stats, and tied calibrations for each image stream, `parts` in the run
record) into DATA_DIR/runs/<robot>/<scene>/<run>/, for the Observatory's seek path (`.../streams`, `.../stream`). Prints the run key and the command.
Run: cd apps/observatory && uv run python tests/make_seek_fixture.py DATA_DIR"""

import random
import sys
from pathlib import Path

from helpers import make_run, tick
from runfile import keys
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


def main(argv: list) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    data = Path(argv[1]).resolve()
    (data / "scenes").mkdir(parents=True, exist_ok=True)
    make_run(data, KEY, records(), parts=[PART])
    print(f"wrote {keys.run_dir(data, KEY) / 'run.mcap'}\nrun: {KEY}")
    print(f"serve: uv run observatory --data {data} serve --bind 127.0.0.1:PORT    (a free port you choose; not the lab's 8050/8060/8070)")
    print(f"then:  curl http://127.0.0.1:PORT/api/v1/runs/{KEY}/streams")
    print(f"       curl -i 'http://127.0.0.1:PORT/api/v1/runs/{KEY}/stream?topic=/cam/color&t=1700000002000000000'")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

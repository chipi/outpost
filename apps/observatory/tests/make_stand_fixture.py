"""Writes the two shapes of a Workshop recording, `stand/unmapped/<id>` (RFC-0042's amendment of 2026-12-22, A1 and A9 step 3), into DATA_DIR/runs/ through runfile's
`Recorder`: kind `bench`, role `explore`, a `session` object, `parts`, sensor records only (a few tiny depth and colour frames, the calibration, the stats, and the iPhone's
four channels), `end` on the finished one, and no ticks and no signals: a shape no run had before the Workshop recorded its own. `finished` is `run.mcap`; `live` is
`run.live.mcap` with a writer.lock held by the returned Recorder (this process), so the Observatory lists it as live until the caller closes it.
Run: cd apps/observatory && uv run python tests/make_stand_fixture.py DATA_DIR      (writes both, holds the live one until Ctrl-C)"""

import argparse
import base64
import random
import signal
import sys
from pathlib import Path

from helpers import T0_NS
from runfile import imumsg, keys, mcapio, phonestatus, schemas, sensors, sensorstats
from seek_fixtures import DEVICE_S, calibration, raw_image, sensor, stats

FINISHED = "stand/unmapped/fixture-oak-1"
LIVE = "stand/unmapped/fixture-oak-1-live"
SENSOR = "oak"
FRAMES = 3                                       # a few frames of depth and colour: tiny, the point is the shape of the run
# an 8 x 6 baseline JPEG (647 bytes, made once with Pillow, which this environment does not have): the viewer decodes colour frames in the browser, so a frame of random bytes
# never counts as an upload
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA0JCgsKCA0LCgsODg0PEyAVExISEyccHhcgLikxMC4pLSwzOko+MzZGNywtQFdBRkxOUlNSMj5aYVpQYEpRUk//2wBDAQ4ODhMREyYVFSZPNS01T09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT0//wAARCAAGAAgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwCLTfDsHH3aKKKwrV6nNuXluJrewXvH/9k=")


def image(i: int) -> bytes:
    msg = schemas.message_class("CompressedImage")()
    msg.timestamp.seconds, msg.timestamp.nanos = int(DEVICE_S) + i, 123
    msg.frame_id, msg.format, msg.data = "cam", "jpeg", JPEG
    return msg.SerializeToString()


PHONE = "iphone"                                 # the iPhone's four channels are written under their own sensor name

SESSION = {"role": "explore", "bench": None, "note": "a fixture", "units": [{"label": "OAK 1", "sensor": SENSOR}], "preset": None,
           "device": {"maker": "Luxonis", "model": "OAK-D", "serial": "14442C10D13EABCD00"}, "link": {"usb_speed": "SUPER", "kind": "usb"}, "settings": {}, "settings_dump": None,
           "modes": {"depth": {"name": "depth", "kind": "depth", "width": 64, "height": 48, "fps": 30, "encoding": "16UC1"}},
           "calibration_sha256": "ab" * 32, "model": None, "reader": {"version": "0.1.0", "contract": 1, "host_os": "linux"},
           "recording": {"decimate_hz": 5.0, "max_s": 300.0, "streams": ["depth", "color"]}}
PART = {"program": "outpost-sensor", "version": "0.1.0", "host": "fixture", "sensor": SENSOR, "device": {"maker": "Luxonis", "model": "OAK-D"},
        "link": "USB 3.0", "calibration_sha256": "ab" * 32, "settings_sha256": None, "rate_hz": 5.0, "streams": ["depth", "color"]}


def phone_messages(i: int) -> list:
    """(stream, schema, bytes, channel metadata) of the iPhone's four channels, built from runfile's own tables."""
    imu = sensorstats.message_class(imumsg.MESSAGES, imumsg.FILE, imumsg.NAME)()
    imu.header.frame_id, imu.linear_acceleration.z = f"{PHONE}_imu", 9.8 + i
    imu.orientation_covariance.extend([-1.0] + [0.0] * 8)
    pose = schemas.message_class("PoseInFrame")()
    pose.frame_id, pose.pose.orientation.w = f"{PHONE}_world", 1.0
    conf = schemas.message_class("RawImage")()
    conf.frame_id, conf.encoding, conf.width, conf.height, conf.step, conf.data = f"{PHONE}_depth", "mono8", 4, 3, 4, bytes(range(12))
    status = sensorstats.message_class(phonestatus.MESSAGES, phonestatus.FILE, phonestatus.NAME)()
    status.header.frame_id, status.thermal, status.cpu_pct, status.tracking = f"{PHONE}_phone", "nominal", 10.0 + i, "normal"
    return [("imu", "outpost.Imu", imu.SerializeToString(), None),
            ("pose", "foxglove.PoseInFrame", pose.SerializeToString(), {"tracking.published": "normal"}),
            ("depth_confidence", "foxglove.RawImage", conf.SerializeToString(), None),
            ("phone_status", "outpost.PhoneStatus", status.SerializeToString(), None)]


def records(phone: bool = True) -> list:
    """(t, "sensor", record) for each frame, then nothing else: the caller adds `end` when it closes."""
    rng = random.Random(5)
    out = []
    for i in range(FRAMES):
        t = 0.2 * (i + 1)
        out.append((t, "sensor", sensor(f"/{SENSOR}/depth", "foxglove.RawImage", raw_image(i, rng, 8, 6), metadata={"sensor": SENSOR, "kind": "record"})))
        out.append((t + 0.01, "sensor", sensor(f"/{SENSOR}/color", "foxglove.CompressedImage", image(i), metadata={"sensor": SENSOR, "kind": "record"})))
        out.append((t + 0.02, "sensor", sensor(f"/{SENSOR}/calibration", "foxglove.CameraCalibration", calibration(i))))
        out.append((t + 0.03, "sensor", sensor(f"/{SENSOR}/stats", "outpost.SensorStats", stats(i))))
        if phone:
            for stream, schema, data, meta in phone_messages(i):
                out.append((t + 0.04, "sensor", sensor(f"/{PHONE}/{stream}", schema, data, **({"metadata": meta} if meta else {}))))
    return out


def _run(key: str) -> dict:
    return mcapio.new_run(key, {"name": sensors.STAND}, "unmapped", "bench", T0_NS, "writer", None, None, writer={"program": "outpost-sensor", "version": "0.1.0"},
                          parts=[PART], session=SESSION)


def make_stand_fixture(data: Path, finished: bool = True, live: bool = True, phone: bool = True) -> dict:
    """Write the fixture's runs under `data`/runs. Returns {"finished": key or None, "live": key or None, "recorder": the live run's open Recorder or None,
    "data": data}: the caller closes the recorder (which finishes the live run) or leaves it open for a live page."""
    data = Path(data)
    (data / "scenes").mkdir(parents=True, exist_ok=True)
    out = {"finished": None, "live": None, "recorder": None, "data": data}
    if finished:
        rec = mcapio.Recorder(keys.run_dir(data, FINISHED), _run(FINISHED))
        for r in records(phone):
            rec.add(*r)
        rec.add(0.2 * (FRAMES + 1), "end", {"verdict": "ended", "reason": "stop", "frames": FRAMES * 2})
        rec.close()
        out["finished"] = FINISHED
    if live:
        rec = mcapio.Recorder(keys.run_dir(data, LIVE), _run(LIVE))
        for r in records(phone):
            rec.add(*r)
        out["live"], out["recorder"] = LIVE, rec
    return out


def main(argv: list) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("data", type=Path)
    args = ap.parse_args(argv[1:])
    got = make_stand_fixture(args.data.resolve())
    print(f"finished: {got['finished']}\nlive:     {got['live']}  (held open by this process: Ctrl-C finishes it)")
    print(f"serve: uv run observatory --data {got['data']} serve --bind 127.0.0.1:PORT")
    try:
        signal.pause()
    except KeyboardInterrupt:
        pass
    got["recorder"].close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

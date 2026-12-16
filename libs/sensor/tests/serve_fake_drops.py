"""A reader over the fake device with frames it never delivers, for the viewer's page test: `serve --device fake` has no way to
drop frames (the fake's `drop` is a constructor argument), so this starts the same Reader and ControlServer and prints the same
two lines `serve` does. Run with the sensor's venv; stops on SIGTERM or SIGINT. `serve_fake_drops.py DIR [flag ...]` makes DIR the
recordings folder (the page tests record into a temporary one, never the user's). Flags: `noinference` is a camera that runs no model
(no detections channel at all); `detections` starts the detections stream too."""

import signal
import sys
import threading
from pathlib import Path

from outpost_sensor.control import ControlServer
from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.reader import Reader

DROPS = {"depth": {5, 6, 12}}
flags = set(sys.argv[2:])

reader = Reader(FakeDevice(drop=DROPS, inference="noinference" not in flags), "cam", 0, recordings=Path(sys.argv[1]) if len(sys.argv) > 1 else None)
control = ControlServer(reader, 0)
stop = threading.Event()
for sig in (signal.SIGINT, signal.SIGTERM):
    signal.signal(sig, lambda *_: stop.set())
reader.start_streams(["depth", "color"] + (["detections"] if "detections" in flags else []))
print(f"browser face: ws://127.0.0.1:{reader.ws_port}")
print(f"control seam: 127.0.0.1:{control.port}", flush=True)
stop.wait()
control.close()
reader.close()

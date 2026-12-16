"""A reader over the fake device with frames it never delivers, for the viewer's page test: `serve --device fake` has no way to
drop frames (the fake's `drop` is a constructor argument), so this starts the same Reader and ControlServer and prints the same
two lines `serve` does. Run with the sensor's venv; stops on SIGTERM or SIGINT."""

import signal
import threading

from outpost_sensor.control import ControlServer
from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.reader import Reader

DROPS = {"depth": {5, 6, 12}}

reader = Reader(FakeDevice(drop=DROPS), "cam", 0)
control = ControlServer(reader, 0)
stop = threading.Event()
for sig in (signal.SIGINT, signal.SIGTERM):
    signal.signal(sig, lambda *_: stop.set())
reader.start_streams(["depth", "color"])
print(f"browser face: ws://127.0.0.1:{reader.ws_port}")
print(f"control seam: 127.0.0.1:{control.port}", flush=True)
stop.wait()
control.close()
reader.close()

"""A reader over the fake time-of-flight sensor, for the Workshop's page tests: `serve --device fake` makes the fake camera, and this starts the same Reader, ControlServer and
RecordingsServer over `FakeTofDevice` and prints the same three lines `serve` does. Run with the sensor's venv; stops on SIGTERM or SIGINT. `serve_fake_tof.py DIR [installation=FILE]` makes DIR
the recordings folder and FILE the installation file whose data folder the reader writes runs under."""

import signal
import sys
import threading
from pathlib import Path

from outpost_sensor.cli import runs_folder
from outpost_sensor.control import ControlServer
from outpost_sensor.drivers.fake import FakeTofDevice
from outpost_sensor.reader import Reader
from outpost_sensor.recordings import RecordingsServer

installation_file = next((Path(f.split("=", 1)[1]) for f in sys.argv[2:] if f.startswith("installation=")), None)
reader = Reader(FakeTofDevice(), "tof", 0, recordings=Path(sys.argv[1]) if len(sys.argv) > 1 else None, **({"runs": runs_folder(installation_file)[0]} if installation_file else {}))
control = ControlServer(reader, 0)
recordings = RecordingsServer(reader.recorder, 0)
stop = threading.Event()
for sig in (signal.SIGINT, signal.SIGTERM):
    signal.signal(sig, lambda *_: stop.set())
reader.start_streams(["depth"])
print(f"browser face: ws://127.0.0.1:{reader.ws_port}")
print(f"control seam: 127.0.0.1:{control.port}")
print(f"recordings: http://127.0.0.1:{recordings.port}/", flush=True)
stop.wait()
recordings.close()
control.close()
reader.close()

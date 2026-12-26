"""A reader over the fake device with frames it never delivers, for the viewer's page test: `serve --device fake` has no way to
drop frames (the fake's `drop` is a constructor argument), so this starts the same Reader, ControlServer and RecordingsServer and prints the same
three lines `serve` does. Run with the sensor's venv; stops on SIGTERM or SIGINT. `serve_fake_drops.py DIR [flag ...]` makes DIR the
recordings folder (the page tests record into a temporary one, never the user's). Flags: `noinference` is a camera that runs no model
(no detections channel at all); `installation=FILE` is the installation file whose data folder the reader writes runs under (a recording with a run header, RFC-0042's amendment of 2026-12-22); `modelinput` also starts the network's input picture (`model_input`); `serial=NAME` is a camera of another serial (two cameras in one test); `noexposure` is a camera whose driver gives no exposure time; `detections` starts the detections stream too; `spatial` gives each box that has a distance the position of its centre as well (x_m, y_m, z_m); `hosts=A,B` names the public hosts of the remote entrance (ADR-0042's amendment of 2026-12-23), which the reader has when $OUTPOST_SENSOR_TOKEN is set (the page test's); `makerfact` gives the camera one capability value quoted from a maker's document (TEST
data: an example.org address and a made-up sentence, to see an origin drawn; no driver declares such a thing)."""

import signal
import sys
import threading
from pathlib import Path

from outpost_sensor.cli import runs_folder
from outpost_sensor.control import ControlServer
from outpost_sensor.entrance import Entrance
from outpost_sensor.device import MakerFact
from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.reader import Reader
from outpost_sensor.recordings import RecordingsServer

DROPS = {"depth": {5, 6, 12}}
flags = set(sys.argv[2:])
installation_file = next((Path(f.split("=", 1)[1]) for f in flags if f.startswith("installation=")), None)

FACTS = (MakerFact("lens.hfov_deg", 58.0, "https://example.org/fakecam-datasheet", "Horizontal field of view 58 degrees", "test data"),) if "makerfact" in flags else ()
hosts = next((f.split("=", 1)[1].split(",") for f in flags if f.startswith("hosts=")), [])
entrance = Entrance.from_env(hosts)   # None unless OUTPOST_SENSOR_TOKEN is set (or hosts are named, which then needs it)
serial = next((f.split("=", 1)[1] for f in flags if f.startswith("serial=")), None)
extra = {**({"exposure_us": None} if "noexposure" in flags else {}), **({"serial": serial} if serial else {}), **({"spatial": True} if "spatial" in flags else {})}
reader = Reader(FakeDevice(drop=DROPS, inference="noinference" not in flags, maker_facts=FACTS, **extra), "cam", 0, recordings=Path(sys.argv[1]) if len(sys.argv) > 1 else None,
                entrance=entrance, **({"runs": runs_folder(installation_file)[0]} if installation_file else {}))
control = ControlServer(reader, 0)
recordings = RecordingsServer(reader.recorder, 0, entrance=entrance)
stop = threading.Event()
for sig in (signal.SIGINT, signal.SIGTERM):
    signal.signal(sig, lambda *_: stop.set())
reader.start_streams(["depth", "color"] + (["detections"] if "detections" in flags else []) + (["model_input"] if "modelinput" in flags else []))
print(f"browser face: ws://127.0.0.1:{reader.ws_port}")
print(f"control seam: 127.0.0.1:{control.port}")
print(f"recordings: http://127.0.0.1:{recordings.port}/", flush=True)
stop.wait()
recordings.close()
control.close()
reader.close()

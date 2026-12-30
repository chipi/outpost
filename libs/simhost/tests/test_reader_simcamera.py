"""The host service starts the sensor reader on a simulated robot's camera (device `simcamera`), for a page to watch: only for a profile whose depth camera the simulator renders, its row
for watching only (no control address: the referee records through every one it finds), taken over by a restarted service and stopped with the robot. The reader is libs/sensor's own
program (`cd libs/sensor && uv sync --frozen`), the image socket a stand-in; no simulator. Run: cd libs/simhost && uv run python tests/test_reader_simcamera.py"""

import atexit
import base64
import json
import os
import shutil
import signal
import socketserver
import struct
import tempfile
import threading
import zlib
from pathlib import Path

from outpost_host.reader import Reader
from outpost_host.service import Job, Running
from outpost_host.simulator import command_of
from runfile import installation
from runfile.navcontract import CAMERA_CONTRACT
from runfile.scratch import scratch_root

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
if not (REPO / "libs" / "sensor" / ".venv" / "bin" / "outpost-sensor").exists():
    raise SystemExit("FAIL libs/sensor is not built: cd libs/sensor && uv sync --frozen")
tmp = Path(tempfile.mkdtemp(prefix="rsc-", dir=scratch_root()))


def cleanup():
    for pid_file in tmp.glob("*/outpost-sensor-*.pid"):
        try:
            os.kill(int(pid_file.read_text()), signal.SIGKILL)
        except (OSError, ValueError):
            pass
    shutil.rmtree(tmp, True)


atexit.register(cleanup)

BASE = json.loads((REPO / "robots" / "nxt-shooterbot" / "profile.json").read_text())
KIT = {"kind": "depth_image", "sensor": "fakecam", "source": "image", "width_px": 64, "height_px": 48, "hfov_deg": 69.0}
page = tmp / "catalog" / "sensors" / "fakecam"
page.mkdir(parents=True)
(page / "sensor.json").write_text(json.dumps({"sensor_version": 1, "id": "fakecam", "driver": "fake"}))


def register(name: str, kit: bool) -> str:
    folder = tmp / "robots" / name
    folder.mkdir(parents=True)
    profile = json.loads(json.dumps(BASE))
    if kit:
        profile["sensors"]["depth_camera"] = dict(KIT)
    (folder / "profile.json").write_text(json.dumps(profile))
    (folder / "registration.json").write_text(json.dumps({"registration": 1, "name": name, "profile": "profile.json", "status": "active", "environments": {"mujoco": {"status": "draft"}}}))
    return str(folder / "registration.json")


# c1: a rendered camera; c2: none; c3: a rendered camera whose picture program is not there
NAMES = ("c1", "c2", "c3")
inst = installation.parse({"installation": 1, "state": str(tmp / "state"), "catalog": str(tmp / "catalog"), "robots": {n: {"registration": register(n, n != "c2")} for n in NAMES},
                           "environments": [{"robot": n, "environment": "mujoco", "host": "http://127.0.0.1:8050"} for n in NAMES]}, tmp / "installation.json")


def png(w: int, h: int) -> bytes:
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress((b"\0" + b"\x80\x20\x20" * w) * h)) + chunk(b"IEND", b"")


class Face(socketserver.StreamRequestHandler):
    def handle(self):
        for line in self.rfile:
            q = json.loads(line)
            result = {"name": "stand-in", "version": 1, "contract": CAMERA_CONTRACT, "methods": ["camera.image"]} if q["method"] == "hello" else {
                "status": "answer", "depth": None, "intrinsics": {"fx": 46.0, "fy": 46.0, "cx": 32.0, "cy": 24.0, "width": 64, "height": 48},
                "frame": {"id": "cam-000001", "width": 64, "height": 48, "encoding": "png", "data": base64.b64encode(png(64, 48)).decode(), "captured_at_ns": 1, "origin": "sim"}}
            self.wfile.write((json.dumps({"jsonrpc": "2.0", "id": q["id"], "result": result}) + "\n").encode())


def job(robot: str) -> Job:
    folder = tmp / f"entry-{robot}"
    folder.mkdir(exist_ok=True)
    return Job(robot, "mujoco", next(e for e in inst.environments if e.robot == robot), inst, folder)


def running(robot: str) -> Running:
    sim = tmp / robot
    sim.mkdir(exist_ok=True)
    return Running({"gate": "127.0.0.1:18001", "truth": "127.0.0.1:18000"},
                   {"host": 1, "kind": "mujoco", "robot": robot, "state": str(sim), "gate_program": "ev3-gate", "gate": "127.0.0.1:18001", "truth_port": 18000, "image": True,
                    "project": str(REPO / "robots" / "nxt-shooterbot"), "scene": str(REPO / "scenes" / "apartment" / "scene.json"), "start": [0, 2, 1.57]}, None, "handle")


run = running("c1")
face = socketserver.ThreadingUnixStreamServer(str(tmp / "c1" / "c1-image.sock"), Face)
face.daemon_threads = True
threading.Thread(target=face.serve_forever, daemon=True).start()

rd, j = Reader(), job("c1")
rows = rd.start(j, run)
row = rows["c1"]["c1"]
check("a simulated robot with a rendered camera gets a reader on it, up and with an address a page can open", row.get("state") != "failed" and str(row.get("ws", "")).startswith("ws://127.0.0.1:"), rows)
check("its row is for watching only: no control and no recordings address, so a goal records nothing through it", not {"control", "recordings", "recordings_dir"} & set(row), row)
pid = int((j.state / "outpost-sensor-c1.pid").read_text())
check("the program was started on the image socket, as the device simcamera", "--device simcamera" in command_of(pid) and str(tmp / "c1" / "c1-image.sock") in command_of(pid), command_of(pid))

kept = rd.record(j, rows)
check("a restarted service takes the same reader over, still for watching only", Reader().adopt(j, kept) == rows, (kept, Reader().adopt(j, kept)))
rd.stop(j)
check("it is stopped with the robot", "outpost-sensor" not in (command_of(pid) or "") or "<defunct>" in command_of(pid), command_of(pid))

check("a robot with no such camera gets none", rd.start(job("c2"), running("c2")) is None)
failed = rd.start(job("c3"), running("c3"))
check("a camera that cannot be read is a failed row with the reason, and the robot is up", Reader.failure(failed) and "did not answer hello" in Reader.failure(failed), failed)

print("FAIL" if failures else "ALL PASS", failures or "")
raise SystemExit(1 if failures else 0)

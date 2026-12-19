"""`outpost-runner face` (VIEWER-PLATFORM-PLAN step 4): the simulated camera as a program of the host service's, run for real against a stand-in host service (one
HTTP answer, /environments) and a fake body server: it answers seam 7 as the referee's own thread does (outpost_runner.camera.CameraServer, the same class, the same
profile numbers), reads the truth the same way, connects to it again after a reset, refuses a second server on the socket, ends on SIGTERM and removes its socket, and
refuses a host with no truth. No simulator, no duck.
Run: cd robots/duck && uv run python tests/test_face_program.py"""

import own_installation  # noqa: F401  (first: the registry reads the installation the first time it is asked)
import http.server
import json
import math
import os
import signal
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import outpost_host
from navcore.camera import CameraClient
from outpost_runner.camera import CameraServer
from runfile import installation
from runfile.cameracontract import check_face
from runfile.scratch import scratch_root

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
PROGRAM = REPO / "libs" / "runner" / ".venv" / "bin" / "outpost-runner"
if not PROGRAM.exists():
    raise SystemExit(f"FAIL {PROGRAM} is not built: make sync-libs")


class FakeBody(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True

    def __init__(self, pose, port=0):
        self.pose, self.open = pose, []
        super().__init__(("127.0.0.1", port), Handler)


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.server.open.append(self.connection)
        for line in self.rfile:
            req = json.loads(line)
            x, y, yaw = self.server.pose
            out = {"ok": True} if req["op"] == "hello" else \
                {"trunk": [x, y, 0.116], "sim_time": 1.0, "imu": {"quat": [math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)]}}
            self.wfile.write((json.dumps(out) + "\n").encode())


def serve(body):
    threading.Thread(target=body.serve_forever, daemon=True).start()
    return body


def kill(body):
    body.shutdown()
    body.server_close()
    for c in body.open:
        try:
            c.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        c.close()


tmp = Path(tempfile.mkdtemp(prefix="face-", dir=scratch_root()))
OFFICE_WEST = (2.5, -0.6, math.pi)          # the green capsule (lm_office) is in view from here (test_camera_server)
body = serve(FakeBody(OFFICE_WEST))
port = body.server_address[1]


def host_json(state: Path, truth_port) -> dict:
    return {"host": 1, "kind": "pollen-duck-sim", "robot": "duck-a", "pollen": {"microduck": "/m", "microduck_rl": "/r"}, "state": str(state), "truth_port": truth_port,
            "cargo_bin": "/c"}


class Service(http.server.BaseHTTPRequestHandler):
    """The host service's /environments, with the duck up in `state`'s host."""
    row = {}

    def do_GET(self):
        raw = json.dumps({"environments": [self.row]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


http_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Service)
threading.Thread(target=http_server.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{http_server.server_address[1]}"
(tmp / "face").mkdir()
(tmp / "thread").mkdir()
Service.row = {"robot": "duck", "environment": "pollen", "up": True, "host": url, "host_json": host_json(tmp / "face", port)}
face_sock = tmp / "face" / "duck-a-camera.sock"
env = {**os.environ, installation.ENV: os.environ[installation.ENV]}


def run(*extra):
    return subprocess.Popen([str(PROGRAM), "face", "--robot", "duck", "--host-service", url, *extra], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
                            start_new_session=True)


def wait(cond, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.1)
    return False


def hello(path):
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(3)
            s.connect(str(path))
            s.sendall(b'{"jsonrpc": "2.0", "id": 1, "method": "hello", "params": {}}\n')
            return json.loads(s.makefile().readline())["result"]
    except (OSError, ValueError, KeyError):
        return None


proc = run()
try:
    check("the program serves seam 7 on the host's camera socket", wait(lambda: hello(face_sock) is not None or proc.poll() is not None) and hello(face_sock) is not None,
          proc.poll() if proc.poll() is not None else "")
    if proc.poll() is not None:
        print(proc.stdout.read())
    # the referee's own thread, on the same truth, for the comparison
    thread_host = outpost_host.parse(host_json(tmp / "thread", port), tmp / "host-source")
    thread = CameraServer(thread_host, outpost_host.socket(thread_host, "camera")).start()
    a, b = CameraClient(face_sock), CameraClient(outpost_host.socket(thread_host, "camera"))
    check("hello: the same name, version and contract as the referee's thread", hello(face_sock) == hello(outpost_host.socket(thread_host, "camera")), (hello(face_sock),))
    check("camera.info: the same field of view, range and period (the profile's `sensors.camera`)", a.cfg == b.cfg and set(a.cfg) == {"hfov_deg", "range_m", "period_s"}, (a.cfg, b.cfg))
    seen = {"face": set(), "thread": set()}
    for _ in range(40):
        seen["face"] |= {d.kind for d in a.detect()}
        seen["thread"] |= {d.kind for d in b.detect()}
    check("camera.detect: the same kinds are recognised from the same truth (p_detect 0.8 over 40 looks), and the capsule is among them",
          seen["face"] == seen["thread"] and "green_capsule" in seen["face"], seen)
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(str(face_sock))
        s.sendall(b'{"jsonrpc": "2.0", "id": 1, "method": "camera.detect"}\n')
        raw = json.loads(s.makefile().readline())["result"]
    check("what goes over the face's socket is the detections and a wall clock: no pose, no truth", set(raw) == {"wall_ns", "detections"}, raw)

    def socket_call(path):
        def call(method, params):
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(3)
                s.connect(str(path))
                s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) + "\n").encode())
                return json.loads(s.makefile().readline())["result"]
        return call

    check("the program's face passes runfile.cameracontract.check_face", check_face(socket_call(face_sock)) == [], check_face(socket_call(face_sock)))
    check("the referee's thread passes it too: one contract for both faces", check_face(socket_call(outpost_host.socket(thread_host, "camera"))) == [])
    body.pose = (2.5, -0.6, 0.0)
    check("the duck turned east (the truth moved): the face follows it, the capsule is out of view", not [d for d in a.detect() if d.kind == "green_capsule"])
    body.pose = OFFICE_WEST
    kill(body)
    body = serve(FakeBody(OFFICE_WEST, port))
    check("after a reset restarted the body server on its port, the next looks connect again and see (a place does not strand the face)",
          any(d.kind == "green_capsule" for _ in range(20) for d in a.detect()))
    second = run()
    out, _ = second.communicate(timeout=60)
    check("a second face on the same socket is refused while the first serves it, and the first still answers", second.returncode not in (0, None) and "already served" in out
          and hello(face_sock) is not None, (second.returncode, out[-200:]))
    a.close()
    b.close()
    thread.stop()
    proc.send_signal(signal.SIGTERM)
    check("SIGTERM ends it cleanly and removes its socket", proc.wait(timeout=30) == 0 and not face_sock.exists(), (proc.returncode, face_sock.exists()))

    Service.row = {**Service.row, "host_json": host_json(tmp / "face", None)}
    blind = run()
    out, _ = blind.communicate(timeout=60)
    check("a host with no truth (the real duck's) has no simulated camera: the program refuses, saying why, and serves nothing",
          blind.returncode not in (0, None) and "no simulated camera" in out and not face_sock.exists(), (blind.returncode, out[-200:]))
finally:
    for p in (proc,):
        if p.poll() is None:
            p.kill()
    kill(body)
    http_server.shutdown()

print()
print("FACE PROGRAM", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)

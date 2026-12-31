"""`outpost-runner image-face` (RFC-0039's revision of 2026-12-25, R5; RFC-0053 4.3): `camera.image` on the image socket, from the gate's render. A stand-in render, a real Unix socket: no
simulator, no MuJoCo. hello answers the camera contract and `methods: ["camera.image"]`; `camera.image` answers a PNG frame (its size, encoding, a `<sensor>-NNNNNN` id and the gate's capture
time, origin `sim`), a uint16-millimetre depth of the same size with 0 for no return and for a surface nearer than the profile's `range_min_m`, the intrinsics of the one function
(runfile.depthcamera.intrinsics), and `impairment: {applied: false, preset: null}`; a robot with no kit answers `unavailable` `no_camera`, a render that fails `unavailable` `render_failed`;
nothing of the truth (no pose, no camera position) is in an answer; the host's `image` socket is no `camera` socket, so a referee has none to hand a navigator as `--camera`.
Run: cd libs/runner && uv run python tests/test_image_face.py"""

import atexit
import base64
import json
import os
import shutil
import socket
import struct
import tempfile
import threading
import zlib
from pathlib import Path

import outpost_host
from outpost_host.host import MujocoHost
from outpost_runner import image_face
from runfile import depthcamera
from runfile.navcontract import CAMERA_CONTRACT

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


tmp = Path(tempfile.mkdtemp(prefix="imgface-"))
atexit.register(shutil.rmtree, tmp, True)
W, H = 8, 6
BLOCK = {"kind": "depth_image", "sensor": "oak", "source": "image", "width_px": W, "height_px": H, "hfov_deg": 69.0, "range_min_m": 0.8, "range_m": 4.0}


def gate_answer(depth, w=W, h=H, **over):
    """What the gate's /api/sim/render answers: base64 of raw RGB bytes (a ramp, so every pixel is told apart) and of little-endian float32 metres, with the truth beside it."""
    rgb = bytes((x * 31 + y * 17 + c * 5) % 256 for y in range(h) for x in range(w) for c in range(3))
    return {"wall_ns": 123456789, "pose": [1.0, 2.0, 0.3], "z": 0.06, "width": w, "height": h, "rgb": base64.b64encode(rgb).decode(),
            "depth": base64.b64encode(struct.pack(f"<{len(depth)}f", *depth)).decode(), "camera": {"pos": [1.0, 2.0, 0.145], "rot": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]}, **over}, rgb


DEPTH = [0.0] * (W * H)
DEPTH[0], DEPTH[1], DEPTH[2], DEPTH[3], DEPTH[4], DEPTH[5] = 0.0, 0.5, 0.8, 1.2345, 70.0, float("nan")        # no return, nearer than 0.8, exactly the minimum, 1.2345 m, beyond uint16, not a number
DEPTH[6] = 3.9996
answer, RGB = gate_answer(DEPTH)
calls = []


def render():
    calls.append(1)
    return answer


def ask(path, method, params=None):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(10)
        s.connect(str(path))
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": 7, "method": method, "params": params or {}}) + "\n").encode())
        return json.loads(s.makefile().readline())


def decode_png(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, chunks = 8, []
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        crc = struct.unpack(">I", data[pos + 8 + n:pos + 12 + n])[0]
        assert crc == zlib.crc32(kind + body) & 0xFFFFFFFF, kind
        chunks.append((kind, body))
        pos += 12 + n
    ihdr = dict(zip(("w", "h", "depth", "colour", "comp", "filter", "interlace"), struct.unpack(">IIBBBBB", chunks[0][1])))
    raw = zlib.decompress(b"".join(b for k, b in chunks if k == b"IDAT"))
    stride = ihdr["w"] * 3
    rows = [raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)] for y in range(ihdr["h"])]
    assert all(raw[y * (stride + 1)] == 0 for y in range(ihdr["h"]))
    return ihdr, b"".join(rows), [k for k, _ in chunks]


server = image_face.ImageServer(tmp / "image.sock", render, "oak", BLOCK, min_interval_s=0.0).start()
atexit.register(server.stop)
r = ask(tmp / "image.sock", "hello")["result"]
check("hello answers the camera contract and the one method, camera.image", r["contract"] == CAMERA_CONTRACT and r["methods"] == ["camera.image"] and r["name"] == "sim-image-face", r)

a = ask(tmp / "image.sock", "camera.image")["result"]
check("camera.image answers `answer` with the frame, the depth and the intrinsics, and nothing else", a["status"] == "answer" and set(a) == {"status", "frame", "depth", "intrinsics"}, sorted(a))
f = a["frame"]
check("the frame: width, height, encoding png, origin sim, the gate's capture time, and the id `<sensor page>-NNNNNN` (oak-000001) from 1",
      (f["width"], f["height"], f["encoding"], f["origin"], f["captured_at_ns"], f["id"]) == (W, H, "png", "sim", 123456789, "oak-000001"), {k: v for k, v in f.items() if k != "data"})
ihdr, pixels, kinds = decode_png(base64.b64decode(f["data"]))
check("its data is the base64 of a PNG file: 8-bit RGB, the frame's size, IHDR IDAT IEND, and the pixels are the gate's, unchanged",
      (ihdr["w"], ihdr["h"], ihdr["depth"], ihdr["colour"]) == (W, H, 8, 2) and kinds == [b"IHDR", b"IDAT", b"IEND"] and pixels == RGB, ihdr)
d = a["depth"]
check("the depth: the same size as the frame, encoding uint16-mm, impairment applied false and preset null (clean: no impairment is modelled)",
      (d["width"], d["height"], d["encoding"], d["impairment"]) == (W, H, "uint16-mm", {"applied": False, "preset": None}), {k: v for k, v in d.items() if k != "data"})
mm = struct.unpack(f"<{W * H}H", base64.b64decode(d["data"]))
check("depth is millimetres, row-major little-endian uint16: 1.2345 m is 1235 (rounded), 3.9996 m is 4000, exactly the minimum 0.8 m is 800", mm[3] == 1235 and mm[6] == 4000 and mm[2] == 800, mm[:8])
check("0 for no return (0 m), for a surface nearer than range_min_m (0.5 m), and for a value that is not a number", mm[0] == 0 and mm[1] == 0 and mm[5] == 0, mm[:6])
check("0 beyond the profile's range_m too (70 m is past the 4 m the camera is stated to measure): the profile's number is read", mm[4] == 0, mm[4])
far, _ = gate_answer([5.0, 4.0, 4.0001] + [0.9] * (W * H - 3))
with image_face.ImageServer(tmp / "far.sock", lambda: far, "oak", BLOCK, min_interval_s=0.0) as s2:
    mm2 = struct.unpack(f"<{W * H}H", base64.b64decode(ask(tmp / "far.sock", "camera.image")["result"]["depth"]["data"]))
    check("range_m is inclusive: 4.0 m is 4000, 4.0001 m and 5 m are 0", (mm2[0], mm2[1], mm2[2]) == (0, 4000, 0), mm2[:3])
big, _ = gate_answer([70.0] + [1.0] * (W * H - 1))
with image_face.ImageServer(tmp / "big.sock", lambda: big, "oak", {**BLOCK, "range_m": 100.0}, min_interval_s=0.0) as s3:
    check("with a range past a uint16 millimetre cell (100 m) a value of 70 m is clipped to 65535", struct.unpack("<H", base64.b64decode(ask(tmp / "big.sock", "camera.image")["result"]["depth"]["data"])[:2])[0] == 65535)
k = depthcamera.intrinsics(BLOCK)
check("the intrinsics are runfile.depthcamera.intrinsics' fx, fy, cx, cy, width and height and nothing more, the pixel origin the corner (cx = width / 2)",
      a["intrinsics"] == {key: k[key] for key in ("fx", "fy", "cx", "cy", "width", "height")} and a["intrinsics"]["cx"] == W / 2 and set(a["intrinsics"]) == {"fx", "fy", "cx", "cy", "width", "height"}, a["intrinsics"])
def keys_of(o):
    return {k for k, v in o.items()} | {x for v in o.values() if isinstance(v, dict) for x in keys_of(v)}


check("nothing of the truth is in an answer: no pose, no camera position, no world", not ({"pose", "pos", "rot", "camera", "z", "wall_ns"} & keys_of(a)), sorted(keys_of(a)))
check("the next frame has the next id", ask(tmp / "image.sock", "camera.image")["result"]["frame"]["id"] == "oak-000002")
check("an unknown method is method-not-found", ask(tmp / "image.sock", "camera.detect").get("error", {}).get("code") == -32601)

# ---- a render that fails, a gate that has no camera, a frame of the wrong size ------------------------------------------------------------------------------------------------------
for why, boom, reason in (("the gate did not answer", OSError("refused"), "render_failed"), ("the gate could not render", RuntimeError("render_failed: no GL"), "render_failed"),
                          ("the gate says no_camera", LookupError("no_camera"), "no_camera"), ("a gate that answers what is not a frame", KeyError("rgb"), "render_failed")):
    def bad(boom=boom):
        raise boom
    with image_face.ImageServer(tmp / "bad.sock", bad, "oak", BLOCK, min_interval_s=0.0) as s:
        got = ask(tmp / "bad.sock", "camera.image")["result"]
        check(f"{why}: unavailable, reason {reason}, and no frame, never an empty one", got == {"status": "unavailable", "reason": reason}, got)
wrong, _ = gate_answer([1.0] * 4, w=2, h=2)
with image_face.ImageServer(tmp / "wrong.sock", lambda: wrong, "oak", BLOCK, min_interval_s=0.0) as s:
    got = ask(tmp / "wrong.sock", "camera.image")["result"]
    check("a render of another size than the profile's camera is render_failed, not a frame the intrinsics do not fit", got == {"status": "unavailable", "reason": "render_failed"}, got)

# ---- a robot with no kit: refused ----------------------------------------------------------------------------------------------------------------------------------------------------
vanilla_calls = []
with image_face.ImageServer(tmp / "none.sock", lambda: vanilla_calls.append(1), None, None) as s:
    got = ask(tmp / "none.sock", "camera.image")["result"]
    check("a face with no camera in the profile answers camera.image with unavailable / no_camera, and asks the gate for nothing", got == {"status": "unavailable", "reason": "no_camera"} and not vanilla_calls, got)
    check("... and its hello is the same", ask(tmp / "none.sock", "hello")["result"]["methods"] == ["camera.image"])
check("depth_block finds a depth_image sensor with source image, by its id, and none in a profile with only a camera or a range sensor",
      image_face.depth_block({"sensors": {"depth_camera": BLOCK, "range": {"kind": "range"}}}) == ("depth_camera", BLOCK)
      and image_face.depth_block({"sensors": {"range": {"kind": "range"}, "camera": {"hfov_deg": 60}}}) == (None, None)
      and image_face.depth_block({"sensors": {"d": {**BLOCK, "source": "usb1"}}}) == (None, None))
out = []
ts = [threading.Thread(target=lambda: out.append(ask(tmp / "image.sock", "camera.image")["result"]["status"])) for _ in range(2)]
for t in ts:
    t.start()
for t in ts:
    t.join()
check("two threads asking at once are both answered", out == ["answer"] * 2, out)

# ---- renders are spaced: a client in a loop waits its turn --------------------------------------------------------------------------------------------------------------------------
now, slept, shots = [100.0], [], []


def spaced():
    shots.append(now[0])
    return answer


def sleep(t):
    slept.append(round(t, 3))
    now[0] += t


with image_face.ImageServer(tmp / "gap.sock", spaced, "oak", BLOCK, min_interval_s=0.2, clock=lambda: now[0], sleep=sleep) as g:
    for _ in range(3):
        g.image()
        now[0] += 0.05                 # the client comes back 50 ms after each answer
    check("three asks in quick succession: the first at once, the next two wait out the 0.2 s between renders' starts", slept == [0.15, 0.15] and [round(b - a, 3) for a, b in zip(shots, shots[1:])] == [0.2, 0.2], (slept, shots))
now, slept, shots = [0.0], [], []
server = image_face.ImageServer(tmp / "unused2.sock", lambda: shots.append(now[0]) or render(), "oak", BLOCK, clock=lambda: now[0], sleep=lambda t: slept.append(t))
view = image_face.ViewServer(tmp / "unused3.sock", server)
view.view()
now[0] = 0.1
seen = [server.image({"max_age_ms": 500}), server.image({"max_age_ms": 500})]
check("a watcher (`max_age_ms`) is given the render the navigator's view just made: no render, no wait", len(shots) == 1 and slept == [] and all(a["status"] == "answer" for a in seen), (shots, slept))
check("... the same picture under the same id, encoded once", seen[0] is seen[1] and server.watched == {"shared": 2, "turns": 0}, server.watched)
now[0] = 0.3
view.view()
check("... the view after it is a render of its own at once: the watcher took no turn", len(shots) == 2 and slept == [], (shots, slept))
now[0] = 0.9
server.image({"max_age_ms": 500})
check("... and with nothing that young the watcher's is a render, at one turn", len(shots) == 3 and server.watched["turns"] == 1, (shots, server.watched))
now[0] = 1.2
server.image({})
check("a caller that names no age always gets a new render, under a new id", len(shots) == 4 and server.image({})["frame"]["id"] != server.image({})["frame"]["id"], shots)


def broken():
    raise RuntimeError("the gate is restarting")


server._render, now[0] = broken, now[0] + 0.3
check("a render that fails is a failure to its caller, not the kept picture", server.image({}) == {"status": "unavailable", "reason": "render_failed"})
check("... a watcher still has the last good one while it is young enough", server.image({"max_age_ms": 500})["status"] == "answer")
now[0] += 0.3
check("... and the failure once it is too old", server.image({"max_age_ms": 500}) == {"status": "unavailable", "reason": "render_failed"})
check("the default spacing is a chosen 0.2 s (5 frames a second at most)", image_face.MIN_INTERVAL_S == 0.2)

# ---- the host's image socket is no camera socket -------------------------------------------------------------------------------------------------------------------------------
host = MujocoHost(tmp / "host", "mujoco", "kit", tmp / "sim", "ev3-gate", "127.0.0.1:1", 2, tmp, tmp / "p", tmp / "s.json", (0.0, 0.0, 0.0), image=True)
plain = MujocoHost(tmp / "host", "mujoco", "plain", tmp / "sim", "ev3-gate", "127.0.0.1:1", 2, tmp, tmp / "p", tmp / "s.json", (0.0, 0.0, 0.0))
check("a host with a kit has an `image` socket and no `camera` one, so a referee hands its navigator no --camera (navapi reads `camera`)",
      outpost_host.socket(host, "image") == tmp / "sim" / "kit-image.sock" and outpost_host.socket(host, "camera") is None, outpost_host.socket(host, "image"))
check("a vanilla host has neither", outpost_host.socket(plain, "image") is None and outpost_host.socket(plain, "camera") is None)

# ---- the navigator's own socket: distances, never a picture (map_fix@1, RFC-0053 Q15)
VW, VH = 64, 48
FLAT, WALL_M = {**BLOCK, "width_px": VW, "height_px": VH, "range_min_m": 0.2, "mount": {"x_m": 0.05, "y_m": 0.0, "z_m": 0.15, "pitch_deg": 0.0}}, 1.5
wall, _ = gate_answer([WALL_M] * (VW * VH), VW, VH)
face = image_face.ImageServer(tmp / "v-image.sock", lambda: wall, "oak", FLAT, min_interval_s=0.0).start()
atexit.register(face.stop)
with image_face.ViewServer(tmp / "view.sock", face):
    h = ask(tmp / "view.sock", "hello")["result"]
    v = ask(tmp / "view.sock", "range.view")["result"]
    check("the view socket answers range.view and nothing else", h["methods"] == ["range.view"] and "error" in ask(tmp / "view.sock", "camera.image"), h)
    check("a flat wall 1.5 m before the camera is points 1.55 m before the robot", v["status"] == "answer" and len(v["points"]) > 20 and all(abs(x - 1.55) < 0.01 for x, _ in v["points"]), v)
    check("... to the left and to the right of it, at the picture's own time", min(y for _, y in v["points"]) < -0.5 < 0.5 < max(y for _, y in v["points"]) and v["captured_at_ns"] == 123456789, v)
    check("no picture, no pose and no camera position is in it: the answer is distances and what a mapper needs of the sensor (test_view_fields.py)",
          set(v) == {"status", "captured_at_ns", "points", "free", "low", "low_clear", "origin", "sensor", "field"}, set(v))
with image_face.ImageServer(tmp / "v-bad.sock", lambda: {}, "oak", FLAT, min_interval_s=0.0) as broken, image_face.ViewServer(tmp / "view-bad.sock", broken):
    v = ask(tmp / "view-bad.sock", "range.view")["result"]
    check("a render that fails is unavailable, and says so", v == {"status": "unavailable", "reason": "render_failed"}, v)
with image_face.ImageServer(tmp / "v-none.sock", lambda: wall, None, None, min_interval_s=0.0) as none, image_face.ViewServer(tmp / "view-none.sock", none):
    check("a robot with no camera has no view", ask(tmp / "view-none.sock", "range.view")["result"]["reason"] == "no_camera")
check("a host with a kit has a `view` socket of its own, and a plain one none", outpost_host.socket(host, "view") == tmp / "sim" / "kit-view.sock" and outpost_host.socket(plain, "view") is None)
REPO = Path(__file__).resolve().parents[3]
(tmp / "installation.json").write_text(json.dumps({"installation": 1, "data": str(tmp), "index": str(tmp / "i.sqlite"), "state": str(tmp), "robots": {
    n: {"registration": str(REPO / "robots" / n / "registration.json")} for n in ("ev3-base", "ev3-base-oak")}}))
os.environ["OUTPOST_INSTALLATION"] = str(tmp / "installation.json")
from outpost_runner import robots  # noqa: E402
takes = {(v, n): robots.takes_views(v, n) for v in ("sim", "real") for n in ("ev3-base", "ev3-base-oak")}
check("only a robot whose localisation takes views is given it: the camera robot in the simulator, not on the real one, and not the plain base", [k for k, v in takes.items() if v] == [("sim", "ev3-base-oak")], takes)

print("IMAGE FACE", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)

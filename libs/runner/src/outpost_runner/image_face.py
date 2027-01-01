"""outpost-runner image-face: the simulated depth camera's image method as a program of the host service's (RFC-0039's revision of 2026-12-25, R5; RFC-0053 4.3).

    outpost-runner image-face --robot ev3-base-oak --host-service http://127.0.0.1:8050

Serves `camera.image` on the host's `image` socket, from the gate's render (outpost_host.render: the truth port's `/api/sim/render`, with the truth token the service gives it by
environment). It is the runner's, not the navigator's: it reads the truth side, and no navigator may import it (check_boundaries). It is not `outpost-runner face`: that program serves
seam 7 (the navigator's camera, detections from the truth pose) on a `camera` socket, which a LEGO host does not have; this one serves the image socket, which the perception process
and the simulated camera's reader hold (RFC-0053 Q15), so a navigator is never handed it (`--camera` stays unset). Newline JSON-RPC 2.0 on a Unix socket:

  hello         -> {name, version, contract, methods: ["camera.image"]}      contract: runfile.navcontract.CAMERA_CONTRACT
  camera.image  -> {status: "answer", frame, depth, intrinsics}  or  {status: "unavailable", reason}

  frame      {id, width, height, encoding: "png", data, captured_at_ns, origin: "sim"}: `data` the base64 of the PNG file's bytes; `id` is `<sensor>-NNNNNN` (the profile's sensor page,
             `oak`, and a six-digit counter from 1, as RFC-0052 section 1's example `cam0-000123`); `captured_at_ns` is the gate's wall clock inside the lock that read the pose and rendered, so it is the instant
             of both
  depth      {width, height, encoding: "uint16-mm", data, impairment: {applied: false, preset: null}}: row-major little-endian uint16, base64; millimetres along the optical axis (the z of
             the camera frame, not the ray's length), clipped to 65535; 0 where nothing is within the far plane, where the surface is nearer than the profile's `range_min_m` (which the
             renderer does not apply) and where it is farther than the profile's `range_m`. The depth is clean: no impairment is modelled yet, and every answer says so
  intrinsics {fx, fy, cx, cy, width, height} from runfile.depthcamera.intrinsics, the one function; the pixel origin is the image's top-left corner and the camera frame x right, y down, z forward
  unavailable reasons: `no_camera` (the profile declares no depth camera: a robot with no kit) and `render_failed` (the gate could not render or did not answer)

`camera.image` takes an optional `max_age_ms`: the last good render is given again, the same picture under the same `id`, when it is no older, and no turn is used. The simulated camera's
reader sends it, so that somebody watching the camera takes no view from the navigator (measured 2026-12-30: 22 % fewer position fixes without it). Left out, every call is a render.

Renders are spaced at least MIN_INTERVAL_S apart, whoever asks (a client in a loop waits its turn, and cannot keep the gate's process busy against its deadman). It sends no pose, no camera position and no segmentation: RGB and depth, as a real camera's driver gives them. Standard library only. It stops on SIGTERM and removes its socket."""

from __future__ import annotations

import argparse
import array
import base64
import itertools
import json
import math
import signal
import socket
import socketserver
import struct
import sys
import threading
import time
import zlib
from pathlib import Path

import outpost_host
from outpost_runner import robots
from outpost_runner.navapi import referee_host
from runfile import depthcamera, depthslice, jsonrpc
from runfile.navcontract import CAMERA_CONTRACT

METHODS = ["camera.image"]
MM_MAX = 65535
VIEW_CONTRACT = 1
LOW_WITHIN_M = 1.8           # chosen: how far ahead the view looks for what lies lower than the band (depthslice.low); the navigator's short memory of near things is within this
LEVEL_KEPT_S = 5.0          # chosen: how long the tilt read from one picture stands in for a picture that shows too little floor: a body at rest or cruising leans the same, and braking is 0.5 degrees of it
NO_LEVEL_M = 1.0            # with no tilt to go by, missing floor is told of up to here only: a degree and a quarter moves it by 0.15 m there, by 0.5 m at 1.8 m
MIN_INTERVAL_S = 0.2        # chosen: at most 5 frames a second from this face; the profile has no rate for the camera (RFC-0039 R4: the render is at the call and nothing reads a rate)


def png(rgb: bytes, width: int, height: int) -> bytes:
    """The bytes of an 8-bit RGB PNG file of `rgb` (height rows of width x 3 bytes, row-major): every scanline unfiltered, the data deflated by zlib."""
    stride = width * 3
    if len(rgb) != stride * height:
        raise ValueError(f"{len(rgb)} bytes are not a {width} by {height} RGB image")
    raw = b"".join(b"\0" + rgb[y * stride:(y + 1) * stride] for y in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 3)) + chunk(b"IEND", b"")


def depth_mm(metres: bytes, range_min_m: float, range_m: float = float("inf")) -> bytes:
    """Little-endian float32 metres to little-endian uint16 millimetres: rounded, clipped to 65535, and 0 where there is no return (0 or not a number), where the surface is nearer than
    range_min_m and where it is farther than range_m (the profile's `range_m`: the camera's depth is not given beyond what it is stated to measure)."""
    d = array.array("f")
    d.frombytes(metres)
    if sys.byteorder == "big":
        d.byteswap()
    out = array.array("H", [0 if not range_min_m <= v <= range_m else min(MM_MAX, int(v * 1000.0 + 0.5)) for v in d])
    if sys.byteorder == "big":
        out.byteswap()
    return out.tobytes()


def depth_block(profile):
    """(the sensor's id, its block) of the profile's depth camera the host renders (kind `depth_image`, source `image`), or (None, None) for a robot with none."""
    for name, s in (profile.get("sensors") or {}).items():
        if isinstance(s, dict) and s.get("kind") == "depth_image" and s.get("source") == "image":
            return name, s
    return None, None


class ImageServer:
    """`camera.image` over the render the host gives. `render`: a callable returning the gate's answer (outpost_host.render of the host, by default a test names a stand-in); `block`: the
    profile's depth camera block, None for a robot with no kit (every `camera.image` is then `no_camera`)."""

    def __init__(self, path: Path, render, sensor: str | None, block: dict | None, min_interval_s: float = MIN_INTERVAL_S, clock=time.monotonic, sleep=time.sleep):
        self.path, self._render, self.sensor, self.block = Path(path), render, sensor, block
        self._count = itertools.count(1)
        self._lock = threading.Lock()
        self._turn = threading.Lock()           # one render at a time, spaced
        self._gap, self._clock, self._sleep, self._last = min_interval_s, clock, sleep, float("-inf")
        self._kept = self._pictured = None      # (when, the last good render), for a caller that takes one of an age; (a render, its answer)
        self.watched = {"shared": 0, "turns": 0}      # what callers with an age were given: a render another had made, or one of their own
        self._server = None
        self.k = depthcamera.intrinsics(block) if block is not None else None

    def call(self, method: str, p: dict):
        if method == "hello":
            return {"name": "sim-image-face", "version": 1, "contract": CAMERA_CONTRACT, "methods": list(METHODS)}
        if method == "camera.image":
            return self.image(p)
        raise jsonrpc.UnknownMethod(method)

    def rendered(self, max_age_s: float | None = None) -> dict:
        """The gate's answer, one at a time and spaced, of the profile's size. With `max_age_s` the last good one when it is no older: who only watches takes no turn from the navigator's view.
        A render that fails is raised, whatever is kept."""
        with self._turn:
            if max_age_s is not None:
                if self._kept is not None and self._clock() - self._kept[0] <= max_age_s:
                    self.watched["shared"] += 1
                    return self._kept[1]
                self.watched["turns"] += 1
            wait = self._last + self._gap - self._clock()
            if wait > 0:
                self._sleep(wait)
            self._last = at = self._clock()
            r = dict(self._render())            # each render an object of its own: `image` tells two apart by it
            if (r["width"], r["height"]) != (self.k["width"], self.k["height"]):
                raise ValueError(f"the gate rendered {r['width']} by {r['height']}, the profile's camera is {self.k['width']} by {self.k['height']}")
            self._kept = (at, r)
        return r

    def image(self, p: dict | None = None) -> dict:
        if self.block is None:
            return {"status": "unavailable", "reason": "no_camera"}
        age = (p or {}).get("max_age_ms")
        try:
            r = self.rendered(None if age is None else float(age) / 1000)
            with self._lock:                    # one render is one picture: encoded once, under one id
                if self._pictured is None or self._pictured[0] is not r:
                    self._pictured = (r, self._answer(r))
                return self._pictured[1]
        except LookupError as exc:
            if str(exc).strip("'\"") == "no_camera":
                return {"status": "unavailable", "reason": "no_camera"}
            return {"status": "unavailable", "reason": "render_failed"}
        except (OSError, RuntimeError, ValueError, TypeError, zlib.error):         # the gate did not answer, could not render, or answered what is not a frame
            return {"status": "unavailable", "reason": "render_failed"}

    def _answer(self, r: dict) -> dict:
        frame = png(base64.b64decode(r["rgb"]), r["width"], r["height"])
        depth = depth_mm(base64.b64decode(r["depth"]), float(self.block.get("range_min_m", 0.0)), float(self.block.get("range_m", float("inf"))))
        captured, n = int(r["wall_ns"]), next(self._count)
        return {"status": "answer",
                "frame": {"id": f"{self.sensor}-{n:06d}", "width": r["width"], "height": r["height"], "encoding": "png", "data": base64.b64encode(frame).decode("ascii"),
                          "captured_at_ns": captured, "origin": "sim"},
                "depth": {"width": r["width"], "height": r["height"], "encoding": "uint16-mm", "data": base64.b64encode(depth).decode("ascii"),
                          "impairment": {"applied": False, "preset": None}},
                "intrinsics": {key: self.k[key] for key in ("fx", "fy", "cx", "cy", "width", "height")}}

    def start(self) -> "ImageServer":
        if self.path.exists():
            probe = socket.socket(socket.AF_UNIX)
            try:
                probe.connect(str(self.path))
                in_use = True
            except OSError:
                in_use = False         # a file left by a face that ended: no one answers on it
            finally:
                probe.close()
            if in_use:
                raise RuntimeError(f"{self.path}: an image face already serves there (another runner on this host): one per simulator")
        self.path.unlink(missing_ok=True)
        server = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                for line in self.rfile:
                    out = jsonrpc.answer(line, server.call)
                    try:
                        self.wfile.write((json.dumps(out) + "\n").encode())
                        self.wfile.flush()
                    except OSError:
                        return

        class Server(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True

        self._server = Server(str(self.path), Handler)
        threading.Thread(target=self._server.serve_forever, name="image-face", daemon=True).start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        self.path.unlink(missing_ok=True)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()


class _Unclipped:
    """The depth in millimetres with only the far limit applied, read where asked and not converted whole: a surface nearer than `range_min_m` is a return here, so a thing too near to be measured is never
    read as a free ray (depthslice.free reads about a twentieth of the picture)."""

    def __init__(self, metres: bytes, far_m: float):
        self._d, self._far = array.array("f"), far_m
        self._d.frombytes(metres)
        if sys.byteorder == "big":
            self._d.byteswap()

    def __getitem__(self, i: int) -> int:
        v = self._d[i]
        return min(MM_MAX, int(v * 1000.0 + 0.5)) if 0.0 < v <= self._far else 0


class ViewServer(ImageServer):
    """`range.view` on a socket of its own, the navigator's (map_fix@1): the same render as a planar view of distances (runfile.depthslice) and never a picture, so the navigator never
    needs the image socket, which the perception process and the simulated camera's reader hold (RFC-0053 Q15). `{status: "answer", captured_at_ns, points: [[x, y], ...]}` in the robot's frame, metres, or `{status: "unavailable", reason}`.
    Asked with `{map: true}` it says beside `points` what a robot that draws its own map needs (RFC-0069), which costs time no other robot pays: `free` (end points of the columns whose ray met nothing up to the profile's `range_m`), `low` and `low_clear` (depthslice.low: what lies lower than the band within LOW_WITHIN_M,
    and how far the floor was seen clear in the other columns), `floor`, `floor_missing` and `floor_doubt` (where it saw the floor, where it saw something lower through it, and the strip behind that of which it cannot tell),
    both read with the camera's tilt as the picture's own floor shows it: `level` {from: "picture", "kept" (a picture of the last seconds) or "mount", pitch_deg, roll_deg},
    `origin` [x, y, z] (the mount), `sensor` (its id), `sigma_m` (the profile's `noise.range_sd_m`, when it names one) and `field` {fov_rad, near_m, far_m}; `free` and `field` only when the profile names `range_m`. It takes its turn at the
    gate with the image face it stands beside: the spacing is the gate's, whoever asks."""

    def __init__(self, path: Path, beside: ImageServer):
        super().__init__(path, beside._render, beside.sensor, beside.block, beside._gap, beside._clock, beside._sleep)
        self._beside = beside
        self._level = None                      # (when, the mount levelled by the last picture that showed enough floor)

    def call(self, method: str, p: dict):
        if method == "hello":
            return {"name": "sim-range-view", "version": 1, "contract": VIEW_CONTRACT, "methods": ["range.view"]}
        if method == "range.view":
            return self.view(for_map=p.get("map") is True)
        raise jsonrpc.UnknownMethod(method)

    def view(self, for_map: bool = False) -> dict:
        if self.block is None:
            return {"status": "unavailable", "reason": "no_camera"}
        try:
            r = self._beside.rendered()
            raw = depth_mm(base64.b64decode(r["depth"]), float(self.block.get("range_min_m", 0.0)), float(self.block.get("range_m", float("inf"))))
            values = struct.unpack(f"<{r['width'] * r['height']}H", raw)
            out = {"status": "answer", "captured_at_ns": int(r["wall_ns"]), "points": depthslice.points(values, r["width"], r["height"], self.k, self.block["mount"])}
            return {**out, **self._for_a_map(r, values)} if for_map else out
        except (LookupError, OSError, RuntimeError, ValueError, TypeError, struct.error):
            return {"status": "unavailable", "reason": "render_failed"}

    def _for_a_map(self, r: dict, values) -> dict:
        w, h, mount, far, sd = r["width"], r["height"], self.block["mount"], self.block.get("range_m"), (self.block.get("noise") or {}).get("range_sd_m")
        now, (level, why), said = self._clock(), depthslice.level(values, w, h, self.k, mount, LOW_WITHIN_M), "picture"
        if level is not None:
            self._level = (now, level)
        elif self._level is not None and now - self._level[0] <= LEVEL_KEPT_S:
            level, said = self._level[1], "kept"
        else:
            level, said = mount, "mount"
        low, clear = depthslice.low(values, w, h, self.k, level, LOW_WITHIN_M)
        floor, missing, doubt = depthslice.ground(values, w, h, self.k, level, LOW_WITHIN_M)
        if said == "mount":
            missing, doubt = ([p for p in at if math.hypot(p[0] - mount["x_m"], p[1] - mount["y_m"]) <= NO_LEVEL_M] for at in (missing, doubt))
        out = {"low": low, "low_clear": clear, "floor": floor, "floor_missing": missing, "floor_doubt": doubt, "origin": [mount["x_m"], mount["y_m"], mount["z_m"]], "sensor": self.sensor,
               "level": {"from": said, "pitch_deg": round(level.get("pitch_deg", 0.0), 2), "roll_deg": round(level.get("roll_deg", 0.0), 2), **({"why": why} if why else {})}}
        if far is not None:             # `free` is still read with the mount, as `points` are: the mapper's picture is changed in a step of its own, with its own before and after
            out["free"] = depthslice.free(_Unclipped(base64.b64decode(r["depth"]), float(far)), w, h, self.k, mount, float(far))
            out["field"] = {"fov_rad": math.radians(self.k["hfov_deg"]), "near_m": float(self.block.get("range_min_m", 0.0)), "far_m": float(far)}
        if isinstance(sd, (int, float)) and not isinstance(sd, bool) and sd > 0:
            out["sigma_m"] = float(sd)
        return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--host-service", help="the host service's URL, which describes the robot's simulator host (default: the installation's entry for the robot)")
    robots.add_robot_arg(ap)
    robots.add_profile_version_arg(ap)
    args = ap.parse_args()
    robots.select(args.robot)
    robots.pin_profile_version(args.profile_version)
    host = referee_host(args.host_service)
    path = outpost_host.socket(host, "image")
    if path is None or not outpost_host.has_truth(host):
        sys.exit(f"outpost-runner image-face: {host.source} has no image socket to serve: {'no truth' if path is not None else 'its host declares no depth camera to render'}")
    sensor, block = depth_block(robots.profile("sim"))
    try:
        server = ImageServer(path, lambda: outpost_host.render(host), (block or {}).get("sensor") or sensor, block).start()
        view = ViewServer(outpost_host.socket(host, "view"), server).start()
    except (RuntimeError, ValueError, OSError) as exc:
        sys.exit(f"outpost-runner image-face: cannot serve the image: {exc}")
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    print(f"outpost-runner image-face: the depth camera of {robots.get().NAME} served on {path}", flush=True)
    try:
        stop.wait()
    finally:
        view.stop()
        server.stop()
        print(f"outpost-runner image-face: who only watched was given {server.watched['shared']} renders others had made and took {server.watched['turns']} turns", flush=True)


if __name__ == "__main__":
    main()

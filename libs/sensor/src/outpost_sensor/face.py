"""The navigator's face of the reader (seam 7, runfile.cameracontract): `hello`, `camera.info` and `camera.detect` on a Unix socket, answered from the
latest DetectionSet the reader received, so the navigator reads a real camera's detector as it reads the simulated one (outpost_runner.camera).

Every number the mapping needs is a ROBOT VALUE and comes from the robot's profile (AGENTS.md rule 1) through whoever launches the reader: the field of
view, the range, the period, where the camera sits on the robot, and which model class is which navigator kind. This module holds none of them, and
`FaceConfig` has no default for any. The config file is generated from the profile by the launcher, never written by hand; a hand-written one that
sets a robot value is a bug. No profile has them yet (CONTRACT.md, "The navigator's face").

The model is named by its checksum in each detection's `source` (rule 7). Newline JSON-RPC 2.0, the framing of the runner's CameraServer, written here
because this package imports nothing of the repository's."""

import json
import math
import os
import socket
import socketserver
import threading
import time
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from outpost_sensor.cameracontract import CAMERA_CONTRACT, INFO_KEYS

STREAM = "detections"  # the reader's stream of kind detections: the one a sensor has
MOUNT_KEYS = ("x_m", "y_m", "z_m", "yaw_deg")
CONFIG_KEYS = ("hfov_deg", "vfov_deg", "range_m", "period_s", "mount", "kinds")
STALE_PERIODS = 2  # a set older than this many periods, by the host's clock at receipt, answers no detections

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INTERNAL_ERROR = -32700, -32600, -32601, -32603


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


@dataclass(frozen=True)
class FaceConfig:
    hfov_deg: float
    vfov_deg: float
    range_m: float
    period_s: float
    mount_x_m: float  # the camera on the robot: x forward, y left, z up from the floor; yaw positive to the left
    mount_y_m: float
    mount_z_m: float
    mount_yaw_deg: float
    kinds: dict  # the model's class -> the navigator's kind; a class not here is not reported

    @classmethod
    def from_dict(cls, raw) -> "FaceConfig":
        """Every key is required and nothing else is allowed; ValueError names what is wrong."""
        if not isinstance(raw, dict):
            raise ValueError("the camera config must be a JSON object")
        missing = [k for k in CONFIG_KEYS if k not in raw]
        if missing:
            raise ValueError(f"the camera config lacks {', '.join(missing)}")
        extra = sorted(set(raw) - set(CONFIG_KEYS))
        if extra:
            raise ValueError(f"the camera config has keys it does not read: {', '.join(extra)}")
        for k in ("hfov_deg", "vfov_deg"):
            if not (_number(raw[k]) and 0 < raw[k] < 180):
                raise ValueError(f"the camera config's {k} must be a number above 0 and below 180, not {raw[k]!r}")
        for k in ("range_m", "period_s"):
            if not (_number(raw[k]) and raw[k] > 0):
                raise ValueError(f"the camera config's {k} must be a number above 0, not {raw[k]!r}")
        mount = raw["mount"]
        if not isinstance(mount, dict) or set(mount) != set(MOUNT_KEYS):
            raise ValueError(f"the camera config's mount must have exactly {', '.join(MOUNT_KEYS)}, not {mount!r}")
        for k in MOUNT_KEYS:
            if not _number(mount[k]):
                raise ValueError(f"the camera config's mount.{k} must be a number, not {mount[k]!r}")
        kinds = raw["kinds"]
        if not (isinstance(kinds, dict) and all(isinstance(c, str) and c and isinstance(k, str) and k for c, k in kinds.items())):
            raise ValueError(f"the camera config's kinds must map a class name to a kind name, both non-empty strings, not {kinds!r}")
        return cls(raw["hfov_deg"], raw["vfov_deg"], raw["range_m"], raw["period_s"],
                   mount["x_m"], mount["y_m"], mount["z_m"], mount["yaw_deg"], dict(kinds))

    @classmethod
    def load(cls, path: Path) -> "FaceConfig":
        try:
            raw = json.loads(Path(path).read_text())
        except (OSError, ValueError) as e:
            raise ValueError(f"the camera config {path} cannot be read: {e}") from None
        return cls.from_dict(raw)


def _bearing(u: float, hfov_deg: float) -> float:
    """The bearing of an image column (a fraction of the width, from the left) to the left of the axis, in a pinhole camera."""
    return math.atan((0.5 - u) * 2 * math.tan(math.radians(hfov_deg) / 2))


def _elevation(v: float, vfov_deg: float) -> float:
    """The elevation of an image row (a fraction of the height, from the top) above the axis."""
    return math.atan((0.5 - v) * 2 * math.tan(math.radians(vfov_deg) / 2))


def detections_for(dset, cfg: FaceConfig) -> list[dict]:
    """camera.detect's detections for one DetectionSet, relative to the robot. A box is dropped when its class has no kind, its distance is None or
    beyond the range; a set that does not name its model by a checksum gives none (rule 7). `distance_m` is the box's depth along the camera's
    axis (`Box`), so the camera-frame position is (d, d tan b) and the box's width at that depth is d times the difference of its edges' tangents."""
    if not (isinstance(dset.model_sha256, str) and dset.model_sha256):
        return []
    c, s = math.cos(math.radians(cfg.mount_yaw_deg)), math.sin(math.radians(cfg.mount_yaw_deg))
    out = []
    for b in dset.boxes:
        d = b.distance_m
        if b.label not in cfg.kinds or d is None or d > cfg.range_m:
            continue
        bearing = _bearing(b.x + b.w / 2, cfg.hfov_deg)
        cx, cy = d, d * math.tan(bearing)
        x, y = c * cx - s * cy + cfg.mount_x_m, s * cx + c * cy + cfg.mount_y_m
        width = d * abs(math.tan(_bearing(b.x, cfg.hfov_deg)) - math.tan(_bearing(b.x + b.w, cfg.hfov_deg)))
        out.append({
            "kind": cfg.kinds[b.label], "x": x, "y": y,
            "radius": width / 2,
            "z0": cfg.mount_z_m + d * math.tan(_elevation(b.y + b.h, cfg.vfov_deg)),
            "z1": cfg.mount_z_m + d * math.tan(_elevation(b.y, cfg.vfov_deg)),
            "range_m": math.hypot(x, y), "confidence": b.confidence,
            "source": f"camera model sha256:{dset.model_sha256}",
        })
    return out


def _version() -> str:
    return metadata.version("outpost-sensor")


class Face:
    """The socket. `reader` is anything with `latest_with_time(stream)`; `clock` is the host's time_ns."""

    def __init__(self, reader, cfg: FaceConfig, path: Path, clock=time.time_ns):
        self.reader, self.cfg, self.path, self.clock = reader, cfg, Path(path), clock
        self._server = None

    def call(self, method: str, params: dict):
        if method == "hello":
            return {"name": "outpost-sensor", "version": _version(), "contract": CAMERA_CONTRACT}
        if method == "camera.info":
            return {k: getattr(self.cfg, k) for k in INFO_KEYS}
        if method == "camera.detect":
            now = self.clock()
            got = self.reader.latest_with_time(STREAM)
            if got is None:
                return {"wall_ns": now, "detections": []}
            dset, received = got
            if now - received > STALE_PERIODS * self.cfg.period_s * 1e9:
                return {"wall_ns": received, "detections": []}
            return {"wall_ns": received, "detections": detections_for(dset, self.cfg)}
        raise KeyError(method)

    def _answer(self, line: bytes) -> dict:
        try:
            req = json.loads(line)
        except ValueError as e:
            return _error(None, PARSE_ERROR, f"not JSON: {e}")
        if not isinstance(req, dict) or not isinstance(req.get("method"), str):
            return _error(req.get("id") if isinstance(req, dict) else None, INVALID_REQUEST, "a request is an object that names its method")
        rid, params = req.get("id"), req.get("params") or {}
        try:
            return {"jsonrpc": "2.0", "id": rid, "result": self.call(req["method"], params)}
        except KeyError:
            return _error(rid, METHOD_NOT_FOUND, f"no method {req['method']!r}")
        except Exception as e:
            return _error(rid, INTERNAL_ERROR, f"{type(e).__name__}: {e}")

    def start(self) -> "Face":
        face = self
        self.path.unlink(missing_ok=True)

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                for line in self.rfile:
                    try:
                        self.wfile.write((json.dumps(face._answer(line)) + "\n").encode())
                        self.wfile.flush()
                    except OSError:
                        return

        class Server(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True

        self._server = Server(str(self.path), Handler)
        threading.Thread(target=self._server.serve_forever, name="camera-face", daemon=True).start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        self.path.unlink(missing_ok=True)


def _error(rid, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}

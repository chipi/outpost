"""The pixel oracle: a stand-in for the vision model that answers as a perfect one would (RFC-0058 section 10.4; RFC-0053's slow loop, step c).

TEST SIDE ONLY. It knows the scene and the pose the robot had when a frame was rendered, and it is never given to the navigator, the perception process or the host: nothing shipped imports it.
It answers in the exact wire form the gateway's model gives: the text of an OpenAI chat reply that holds a JSON list, `{"label", "point": [y, x]}` for `vision.point` or `{"label", "box":
[ymin, xmin, ymax, xmax]}` for `vision.detect`, integers 0 to 1000 with y first (`coords="yx1000"`, robot-er2's convention). A real model rounds to whole units; so does this.

Independent maths. Nothing here imports `convert`, `runfile.depthcamera` or `scripts/slow_loop_c9_frames.py`. The camera is derived from the profile's stated mount, one rotation at a time about the
robot's own axes (yaw about up, then pitch about the camera's left, then roll about its forward: REP-103, a positive pitch looks DOWN), and a point is projected by the pinhole model, so a sign
error shared with the code under test cannot cancel. `test_oracle_pins.py` pins this file against a MuJoCo render: the pixel it names must show the cube's colour and its geom id.

Which pose. A frame is matched to the pose it was rendered at by its bytes: the test side that makes the frame (the stand-in face of the unit test, or the offscreen render of the pin test)
registers `sha256(png) -> (pose, captured_ns)` in `Frames`, and the oracle looks the pose up from the PNG the gateway sends it. The robot moves between a frame's capture and its answer, so the
answer is made for the capture's pose and never the pose when the request arrives. Error left: none by construction for a frame the test side made; a frame it did not make is refused (KeyError),
never guessed. In a run with a simulator (`serve.py`) the oracle reads the image itself instead.

Visible. In the image and not hidden: the ray from the camera to the cube's centre meets no furniture, wall or other cube first, and so does the ray through the pixel named (a thin table leg can cover the centre's pixel only). Where that is too strict or too lax, the pin test shows.
"""

import base64
import hashlib
import json
import math
import re
from dataclasses import dataclass, field

LABEL_RE = re.compile(r"Find only these objects: (\[.*?\])\.")


# ---- vectors, one rotation at a time ------------------------------------------------------------------------------------------------------------------------------------

def _add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def _sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def _mul(a, k): return (a[0] * k, a[1] * k, a[2] * k)
def _dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def _cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _turn(v, axis, angle):
    """v turned by `angle` (right-handed) about the unit `axis` (Rodrigues)."""
    c, s = math.cos(angle), math.sin(angle)
    return _add(_add(_mul(v, c), _mul(_cross(axis, v), s)), _mul(axis, _dot(axis, v) * (1 - c)))


@dataclass(frozen=True)
class Camera:
    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float
    mount: dict
    range_min_m: float
    range_m: float
    tilt_deg: float = 0.0       # the chassis' own pitch at rest (negative: nose up), about the robot's left axis, applied to the mounted camera as a rigid body
    dx: float = 0.0             # where the settled camera sits against the mount: forward and up, metres
    dz: float = 0.0

    @classmethod
    def from_profile(cls, data: dict, settled: dict | None = None, built_with: dict | None = None) -> "Camera":
        """From a merged profile's `depth_image` sensor with source `image`: the stated mount and field, the focal length from the horizontal field and the width, square pixels."""
        block = next(e for e in data["sensors"].values() if isinstance(e, dict) and e.get("kind") == "depth_image" and e.get("source") == "image")
        w, h = int(block["width_px"]), int(block["height_px"])
        f = (w / 2.0) / math.tan(math.radians(block["hfov_deg"]) / 2.0)
        m = {k: float(block.get("mount", {}).get(k, 0.0)) for k in ("x_m", "y_m", "z_m", "roll_deg", "pitch_deg", "yaw_deg")}
        extra = {}
        if settled:     # the world's camera is the mount's, tipped by the chassis' rest: the measured offsets from the mount they were measured with, not the profile's own standing values
            extra = {"tilt_deg": settled["pitch_deg"] - built_with["pitch_deg"], "dx": settled["x_m"] - built_with["x_m"], "dz": settled["z_m"] - built_with["z_m"]}
        return cls(w, h, f, f, w / 2.0, h / 2.0, m, float(block["range_min_m"]), float(block["range_m"]), **extra)

    def frame(self, pose) -> tuple:
        """(position, forward, right, down) of the camera in the world, for the robot at pose (x, y, yaw)."""
        x, y, heading = pose
        up, fwd, left = (0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
        m = self.mount
        fwd, left = _turn(fwd, up, math.radians(m["yaw_deg"])), _turn(left, up, math.radians(m["yaw_deg"]))
        fwd, up = _turn(fwd, left, math.radians(m["pitch_deg"])), _turn(up, left, math.radians(m["pitch_deg"]))       # about the left axis a positive angle takes forward down
        left, up = _turn(left, fwd, math.radians(m["roll_deg"])), _turn(up, fwd, math.radians(m["roll_deg"]))
        if self.tilt_deg:
            fwd, up = _turn(fwd, (0.0, 1.0, 0.0), math.radians(self.tilt_deg)), _turn(up, (0.0, 1.0, 0.0), math.radians(self.tilt_deg))      # the chassis' tilt: a positive angle about +y takes forward down
        body = (0.0, 0.0, 1.0)
        fwd, left, up = (_turn(v, body, heading) for v in (fwd, left, up))
        c, s = math.cos(heading), math.sin(heading)
        mx = m["x_m"] + self.dx
        pos = (x + mx * c - m["y_m"] * s, y + mx * s + m["y_m"] * c, m["z_m"] + self.dz)
        return pos, fwd, _mul(left, -1.0), _mul(up, -1.0)

    def project(self, pose, point) -> tuple:
        """(u, v, z): the pixel of a world point and its depth along the optical axis; the pixel is meaningless for z <= 0."""
        pos, fwd, right, down = self.frame(pose)
        d = _sub(point, pos)
        z = _dot(d, fwd)
        if z <= 1e-9:
            return (math.nan, math.nan, z)
        return (self.cx + self.fx * _dot(d, right) / z, self.cy + self.fy * _dot(d, down) / z, z)

    def ray(self, pose, u: float, v: float) -> tuple:
        """(origin, direction) of the pixel's ray, the direction scaled so that its component along the optical axis is 1: the ray parameter is the depth."""
        pos, fwd, right, down = self.frame(pose)
        return pos, _add(_add(fwd, _mul(right, (u - self.cx) / self.fx)), _mul(down, (v - self.cy) / self.fy))


# ---- solids and rays ----------------------------------------------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Solid:
    name: str
    centre: tuple
    half: tuple
    yaw: float = 0.0

    def hit(self, o, d) -> float | None:
        """The parameter of the first point where o + t d enters the box, t > 0, or None."""
        c, s = math.cos(-self.yaw), math.sin(-self.yaw)
        rel = _sub(o, self.centre)
        lo, ld = (rel[0] * c - rel[1] * s, rel[0] * s + rel[1] * c, rel[2]), (d[0] * c - d[1] * s, d[0] * s + d[1] * c, d[2])
        near, far = 1e-9, math.inf
        for i in range(3):
            if abs(ld[i]) < 1e-12:
                if abs(lo[i]) > self.half[i]:
                    return None
                continue
            a, b = (-self.half[i] - lo[i]) / ld[i], (self.half[i] - lo[i]) / ld[i]
            near, far = max(near, min(a, b)), min(far, max(a, b))
        return near if near <= far and near > 1e-9 else None

    def corners(self) -> list:
        c, s = math.cos(self.yaw), math.sin(self.yaw)
        out = []
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    lx, ly = sx * self.half[0], sy * self.half[1]
                    out.append((self.centre[0] + lx * c - ly * s, self.centre[1] + lx * s + ly * c, self.centre[2] + sz * self.half[2]))
        return out


def solids_of(boxes: list, objects: list) -> tuple:
    """(the furniture and walls as solids, the cubes as solids) of a scene's `boxes` ({cx, cy, z0, z1, hx, hy, yaw}) and `objects` ({id, label, pose, size_m})."""
    furniture = [Solid(b["name"], (b["cx"], b["cy"], (b["z0"] + b["z1"]) / 2), (b["hx"], b["hy"], (b["z1"] - b["z0"]) / 2), b.get("yaw", 0.0)) for b in boxes]
    cubes = [Solid(o["id"], (o["pose"]["x"], o["pose"]["y"], o["size_m"][2] / 2), tuple(v / 2 for v in o["size_m"]), o["pose"].get("yaw", 0.0)) for o in objects]
    return furniture, cubes


def first_hit(o, d, solids) -> tuple:
    """(t, name) of the nearest solid or the floor along o + t d; (None, None) for none."""
    best, name = None, None
    for s in solids:
        t = s.hit(o, d)
        if t is not None and (best is None or t < best):
            best, name = t, s.name
    if d[2] < -1e-12:
        t = -o[2] / d[2]
        if t > 1e-9 and (best is None or t < best):
            best, name = t, "floor"
    return best, name


# ---- the frames the test side made --------------------------------------------------------------------------------------------------------------------------------------

class Frames:
    """`sha256(png bytes) -> (pose, captured_ns)` for every frame the test side rendered; the oracle's only source of a pose."""

    def __init__(self):
        self.by_sha = {}

    def add(self, png: bytes, pose, captured_ns: int) -> str:
        sha = hashlib.sha256(png).hexdigest()
        self.by_sha[sha] = (tuple(pose), captured_ns)
        return sha

    def pose_of(self, png: bytes) -> tuple:
        return self.by_sha[hashlib.sha256(png).hexdigest()][0]


# ---- the oracle ---------------------------------------------------------------------------------------------------------------------------------------------------------

@dataclass
class Variant:
    """How the model is imperfect. The default is the perfect one."""
    name: str = "perfect"
    empty_one_in: int = 0               # the n-th, 2n-th... request is answered with an empty list (c9's 20 % is 5)
    offset_px: tuple = (0.0, 0.0)       # a constant error of the named pixel, in pixels (u, v)
    relabel: dict = field(default_factory=dict)        # cube id -> the label it is called instead (a wrong colour)
    extra_box: str | None = None        # a furniture box's name: the model also names it, as a cube of `extra_label`
    extra_label: str = "red cube"
    delay_s: float = 0.0                # a late answer: real seconds the provider waits (the test's clock adds the lateness it models)


class Oracle:
    """`respond(path, headers, body)` is what the gateway library's FakeProvider takes: it reads the chat request the gateway built, finds the frame's pose, and answers."""

    def __init__(self, camera: Camera, boxes: list, objects: list, pose_of, variant: Variant = None):
        self.camera, self.objects, self.pose_of = camera, objects, pose_of
        self.furniture, self.cubes = solids_of(boxes, objects)
        self.variant = variant or Variant()
        self.requests = 0
        self.log = []           # (pose, [{id, label, px}]) per request: what it named and the pixels its rounded numbers mean, for the tests to read

    # what is truly visible
    def visible(self, pose) -> list:
        """[(object, u, v, z)] of the cubes whose centre is in the image and is the first thing along its ray."""
        out = []
        for o, cube in zip(self.objects, self.cubes):
            u, v, z = self.camera.project(pose, cube.centre)
            if not (z > 0 and 0 <= u < self.camera.width and 0 <= v < self.camera.height):
                continue
            origin, d = self.camera.ray(pose, u, v)
            t, name = first_hit(origin, d, self.furniture + self.cubes)
            origin, d = self.camera.ray(pose, int(u) + 0.5, int(v) + 0.5)       # and the pixel the model will name must itself show the cube (a table leg across the centre ray's pixel hides it)
            if name == cube.name and first_hit(origin, d, self.furniture + self.cubes)[1] == cube.name:
                out.append((o, u, v, z))
        return out

    def box_of(self, pose, solid: Solid) -> tuple | None:
        """The pixel box (x0, y0, x1, y1) round a solid's eight corners, clipped to the image; None when it is not in front of the camera or out of the image."""
        pts = [self.camera.project(pose, c) for c in solid.corners()]
        if any(z <= 0 for _, _, z in pts):
            return None
        x0, x1 = max(min(p[0] for p in pts), 0.0), min(max(p[0] for p in pts), self.camera.width - 1e-9)
        y0, y1 = max(min(p[1] for p in pts), 0.0), min(max(p[1] for p in pts), self.camera.height - 1e-9)
        return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None

    def items(self, pose, segment: str, asked: list, log: bool = True) -> list:
        w, h, (du, dv) = self.camera.width, self.camera.height, self.variant.offset_px
        yx = lambda v: min(max(int(round(v * 1000.0 / h)), 0), 1000)      # noqa: E731
        xx = lambda u: min(max(int(round(u * 1000.0 / w)), 0), 1000)      # noqa: E731
        named, items = [], []
        for o, u, v, _ in self.visible(pose):
            label = self.variant.relabel.get(o["id"], o["label"])
            if label not in asked:
                continue
            if segment == "vision.point":
                items.append({"label": label, "point": [yx(v + dv), xx(u + du)], "confidence": 0.9})
            else:
                box = self.box_of(pose, self.cubes[self.objects.index(o)])
                if box is None:
                    continue
                items.append({"label": label, "box": [yx(box[1] + dv), xx(box[0] + du), yx(box[3] + dv), xx(box[2] + du)], "confidence": 0.9})
            named.append({"id": o["id"], "label": label, "px": self.pixels(items[-1])})
        extra = self.variant.extra_box
        if extra:
            solid = next(s for s in self.furniture if s.name == extra)
            u, v, z = self.camera.project(pose, solid.centre)
            box = self.box_of(pose, solid)
            if z > 0 and 0 <= u < w and 0 <= v < h and box is not None:
                items.append({"label": self.variant.extra_label, "confidence": 0.6, **({"point": [yx(v), xx(u)]} if segment == "vision.point" else {"box": [yx(box[1]), xx(box[0]), yx(box[3]), xx(box[2])]})})
                named.append({"id": extra, "label": self.variant.extra_label, "px": self.pixels(items[-1])})
        if log:
            self.log.append((pose, named))
        return items

    def depth_centres(self, pose, segment: str) -> list:
        """The pixels a stand-in face must give a depth at for this pose: where the oracle's answer points (the point, or a box's bottom centre), offsets and rounding included."""
        everything = [o["label"] for o in self.objects] + ["red cube"]
        return [(p[0], p[1]) if segment == "vision.point" else ((p[0] + p[2]) / 2.0, p[3]) for p in (self.pixels(i) for i in self.items(pose, segment, everything, log=False))]

    def pixels(self, item: dict) -> list:
        """The pixels the model's rounded numbers name: [u, v] for a point, [x0, y0, x1, y1] for a box (what the gateway's parser turns them into)."""
        w, h = self.camera.width, self.camera.height
        if "point" in item:
            return [item["point"][1] * w / 1000.0, item["point"][0] * h / 1000.0]
        y0, x0, y1, x1 = item["box"]
        return [x0 * w / 1000.0, y0 * h / 1000.0, x1 * w / 1000.0, y1 * h / 1000.0]

    def respond(self, path, headers, body):
        """The provider's side of one chat request: (status, payload, headers, delay s), the payload a chat completion whose text is the JSON list."""
        import time
        content = body["messages"][0]["content"]
        text = next(c["text"] for c in content if c["type"] == "text")
        url = next(c["image_url"]["url"] for c in content if c["type"] == "image_url")
        png = base64.b64decode(url.split("base64,", 1)[1])
        segment = "vision.detect" if "ymin" in text else "vision.point"
        asked = json.loads(LABEL_RE.search(text).group(1))
        self.requests += 1
        pose = self.pose_of(png)
        if self.variant.empty_one_in and self.requests % self.variant.empty_one_in == 0:
            items = []
            self.log.append((pose, []))
        else:
            items = self.items(pose, segment, asked)
        if self.variant.delay_s:
            time.sleep(self.variant.delay_s)
        return 200, {"choices": [{"message": {"role": "assistant", "content": json.dumps(items)}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1200, "completion_tokens": 60}}, {}, 0


# ---- the depth a face would render, for the stand-in face ---------------------------------------------------------------------------------------------------------------

def depth_patches(camera: Camera, pose, solids: list, centres: list, half: int = 4) -> bytes:
    """The face's depth image as little-endian uint16 millimetres, row-major, for a stand-in face with no renderer: the true depth along the optical axis (a ray cast per pixel, first
    solid or floor) in a (2 half + 1) square round each pixel of `centres`, and 0 everywhere else; 0 too where the depth is outside the camera's band (nearer than `range_min_m` or beyond `range_m`),
    as the real face gives no return there. A conversion only reads the pixel it was given and the window round it, so the rest of the image is not needed."""
    w, h = camera.width, camera.height
    out = bytearray(2 * w * h)
    for (cu, cv) in centres:
        for j in range(max(int(cv) - half, 0), min(int(cv) + half, h - 1) + 1):
            for i in range(max(int(cu) - half, 0), min(int(cu) + half, w - 1) + 1):
                o, d = camera.ray(pose, i + 0.5, j + 0.5)
                t, _ = first_hit(o, d, solids)
                if t is not None and camera.range_min_m <= t <= camera.range_m:
                    mm = int(t * 1000.0 + 0.5)
                    out[2 * (j * w + i):2 * (j * w + i) + 2] = mm.to_bytes(2, "little")
    return bytes(out)

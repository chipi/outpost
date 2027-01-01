"""What the simulated NXT's world shares with its scene: WorldParams (the sensor's and the integration's numbers), the scene.json boxes, and
the check that a start pose is free. The physics is MuJoCo's (outpost_mujoco.mj_world); the 2D kinematic world that stood here was removed with
ADR-0039, and with it the turn rate, the turn slip and the track geometry it took from WorldParams.

A gate builds its WorldParams with `WorldParams.from_profile` (RFC-0044 step 4d): the ultrasonic's cone, range and mount, the body and the NXT's
speed are the robot's profile's, merged for the simulator; nothing else names them. The defaults below are for a world built with no robot at all
(a test's wall); `us_rays`, `step_s`, `tacho_deg_s_per_power` and `us_resolution_cm` are the world's own and are in no profile.

Every number in WorldParams is an assumption until D1 measures it on the brick (NXT-MVP1.md); none is a measurement."""

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

from runfile import scenefile
from runfile.profile import NO_DRIVE


GYRO_NOISE = ("drift_deg_s", "cw_under")     # the rate a gyro reads at rest, clockwise positive; the share by which a clockwise turn reads too small


@dataclass
class WorldParams:
    # K16's assumed full speed (KNOWN-ISSUES.md), the same number robots/nxt-shooterbot/profile.json carries.
    speed_m_s: float | None = 0.3     # both tracks at +100; None for a robot with no drive
    # The footprint the run format draws (runfile adapters/nxt.py FOOTPRINT). A circle: it only tests the start pose here.
    body_radius_m: float = 0.10
    body_height_m: float = 0.12
    # The ultrasonic. UNVERIFIED: cone, range and resolution are from memory of the sensor's data sheet, not checked
    # against the brick; its height and angle are for D1 to measure.
    us_forward_m: float = 0.10        # from the body's centre along its heading
    us_height_m: float = 0.08
    us_cone_deg: float = 30.0         # full angle
    us_max_cm: int = 255              # what the sensor reads with nothing in range
    us_resolution_cm: int = 1
    us_rays: int = 9                  # rays across the cone; thin things can fall between them
    # About what an NXT motor does unloaded; the same number FakeRobot uses.
    tacho_deg_s_per_power: float = 9.0
    step_s: float = 0.02              # integration step: the obstacle stop is tested at this grain
    # False for a robot whose profile declares `body.drive` "none" (the bench rig, RFC-0042's amendment of 2026-12-22): from_profile sets it, nothing else does.
    # Then speed_m_s is None: a robot that cannot be driven has no speed, and nothing reads it
    drive: bool = True
    # What a kit adds to the body (RFC-0039's revision of 2026-12-25, R2 to R4), all from the profile and all empty for a vanilla body: `payload` is a tuple of
    # (id, size_m, pos_m, mass_kg) boxes (pos_m's z from the floor); `depth_camera`, `lidar` and `imu` are the profile's sensor blocks (mount, size, field of view).
    payload: tuple = ()
    depth_camera: dict | None = None
    lidar: dict | None = None
    imu: dict | None = None
    gyro_noise: dict | None = None      # what the simulated gyro errs by (GYRO_NOISE), from the profile's gyro; None: exact

    def validate(self) -> None:
        unknown = sorted(set(self.gyro_noise or {}) - set(GYRO_NOISE))
        if unknown:
            raise ValueError(f"the gyro's noise has {unknown}: the simulated gyro knows {list(GYRO_NOISE)}")
        for name in (*(("speed_m_s",) if self.drive else ()), "body_radius_m", "body_height_m", "us_max_cm", "us_resolution_cm",
                     "tacho_deg_s_per_power", "step_s", "us_cone_deg"):
            if not getattr(self, name) > 0:
                raise ValueError(f"{name} must be above 0")
        if not 0 < self.us_cone_deg < 180:
            raise ValueError("us_cone_deg must be between 0 and 180")
        if self.us_rays < 1:
            raise ValueError("us_rays must be at least 1")

    @classmethod
    def from_profile(cls, profile) -> "WorldParams":
        """The world's numbers from a robot's profile (a `runfile.profile.Profile`, merged for the simulator): the range sensor's `fov_deg`, `range_m`
        and `mount` (`x_m`, and `z_m` when it has one: a model with a site of its own, the EV3's, places the sensor itself), the footprint's `radius_m` and
        `height_m`, and `locomotion.cruise_mps` (the NXT's track speed; a wheeled base's is its model's, which a test holds equal to the profile's).
        ValueError, saying which, for a profile that has none of them (a profile that declares `body.drive` "none" has no drive and needs no speed)."""
        ranges = {name: s for name, s in (profile.get("sensors") or {}).items() if isinstance(s, dict) and s.get("kind") == "range"}
        if len(ranges) != 1:
            raise ValueError(f"the profile has {len(ranges)} range sensors ({sorted(ranges)}): the world's ultrasonic is the one, in `sensors`")
        (name, sensor), = ranges.items()
        wanted = {"us_cone_deg": sensor.get("fov_deg"), "us_max_cm": None if sensor.get("range_m") is None else round(sensor["range_m"] * 100),
                  "us_forward_m": (sensor.get("mount") or {}).get("x_m"), "body_radius_m": profile.get("footprint.radius_m"),
                  "body_height_m": profile.get("footprint.height_m")}
        drive = profile.get("body.drive") != NO_DRIVE
        if drive:
            wanted["speed_m_s"] = profile.get("locomotion.cruise_mps")       # the NXT's track speed; a robot with no drive has no speed to ask
        missing = [key for key, value in wanted.items() if value is None]
        if missing:
            raise ValueError(f"the profile's sensors.{name}, footprint and locomotion do not give the world {missing}")
        height = (sensor.get("mount") or {}).get("z_m")
        kit = {}
        for key, kind in (("depth_camera", "depth_image"), ("lidar", "scan2d"), ("imu", "imu")):
            found = [s for s in (profile.get("sensors") or {}).values() if isinstance(s, dict) and s.get("kind") == kind]
            if len(found) > 1:
                raise ValueError(f"the profile has {len(found)} sensors of kind {kind}: the world models one {key}")
            if found:
                kit[key] = found[0]
        gyros = [s for s in (profile.get("sensors") or {}).values() if isinstance(s, dict) and s.get("kind") == "gyro"]
        if gyros and gyros[0].get("noise"):
            kit["gyro_noise"] = dict(gyros[0]["noise"])
        parts = tuple((name, tuple(item["size_m"]), tuple(item["pos_m"]), float(item["mass_kg"])) for name, item in (profile.get("payload") or {}).items())
        params = cls(**wanted, **({} if drive else {"speed_m_s": None}), drive=drive, **({} if height is None else {"us_height_m": height}), payload=parts, **kit)
        params.validate()
        return params

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Box:
    """A scene.json box: a rotated rectangle `hx` by `hy` around (cx, cy), between heights z0 and z1."""

    name: str
    cx: float
    cy: float
    z0: float
    z1: float
    hx: float
    hy: float
    yaw: float = 0.0
    colour: list | None = None      # None: the converter's grey
    shape: str = "box"              # or "cylinder", of radius hx

    def local(self, x: float, y: float) -> tuple:
        c, s = math.cos(-self.yaw), math.sin(-self.yaw)
        px, py = x - self.cx, y - self.cy
        return c * px - s * py, s * px + c * py

    def gap(self, x: float, y: float) -> float:
        """Distance from a point to the box's footprint, 0 inside it."""
        lx, ly = self.local(x, y)
        return math.hypot(max(abs(lx) - self.hx, 0.0), max(abs(ly) - self.hy, 0.0))


def load_scene(path) -> tuple:
    """(boxes, bounds, the scene identity the world's constructor takes, and its `objects` when it has any) of a scene.json."""
    raw = Path(path).read_bytes()
    scene = json.loads(raw)
    scenefile.carried(scene, str(path))
    boxes = [Box(**{k: b[k] for k in ("name", "cx", "cy", "z0", "z1", "hx", "hy")}, yaw=b.get("yaw", 0.0), colour=b.get("colour"), shape=b.get("shape", "box")) for b in scene["boxes"]]
    meta = {"scene_id": scene.get("id", ""), "scene_sha256": hashlib.sha256(raw).hexdigest(), "scene_path": str(Path(path).resolve()), "scene_checksum": scenefile.checksum(scene)}
    objects = scenefile.objects_of(scene, str(path))
    if objects:
        meta["objects"] = objects          # only a scene that has some gives the key: a scene without is built as it was
    for look in ("markings", "ground"):
        if scene.get(look):
            meta[look] = scene[look]
    # a challenge room keeps its flat floor: its pits are judged by the evaluator, and the runs recorded there were driven on it
    drops = [] if scene.get("kind") == "challenge" else [(h["x0"], h["x1"], h["y0"], h["y1"]) for h in scene.get("hazards") or [] if h.get("kind") == "drop"]
    if drops:
        meta["drops"] = drops
    return boxes, scene.get("bounds"), meta


def check_start(boxes: list, bounds: list | None, params: WorldParams, pose: tuple) -> None:
    """Raise ValueError when the start pose's body circle is inside a box or outside the bounds. Boxes wholly below the floor (the stairwell's
    steps) cannot be hit, and a table top above the body's height cannot either."""
    x, y = pose[0], pose[1]
    r = params.body_radius_m - 1e-9
    free = True
    if bounds is not None:
        x0, x1, y0, y1 = bounds
        free = not (x - r < x0 or x + r > x1 or y - r < y0 or y + r > y1)
    if free:
        free = all(b.gap(x, y) >= r for b in boxes if b.z1 > 0.0 and b.z0 < params.body_height_m)
    if not free:
        raise ValueError(f"the start pose ({x}, {y}) is inside a box or outside the bounds")

"""A robot that is a body with a kit (RFC-0039's revision of 2026-12-25, R1 to R5 and R9): robots/ev3-base-oak. Its profile is the body's, with its id and label, the kit's sensor blocks
(`depth_camera`, `lidar`, `imu`), the `payload` block and the two footprint heights (and their provenance entries) changed, and nothing else: a later change to the body fails here
instead of leaving the variant behind. Its robot.xml is a symlink to the body's, its registration lists `mujoco` only, and the vanilla robots have none of the kit's blocks. The `payload` block's
schema and `runfile.depthcamera.intrinsics`, the one place the camera's focal length is derived, are held too.
Run: cd libs/runfile && uv run python tests/test_kit_variants.py"""

import copy
import json
import math
from pathlib import Path

from helpers import Checks
from runfile import depthcamera, profile

check = Checks("KIT VARIANTS")
ROBOTS = Path(__file__).resolve().parents[3] / "robots"
KIT_SENSORS = ("depth_camera", "lidar", "imu")
# body -> its kit variants that are built (the others of RFC-0039's table are specified, not built)
VARIANTS = {"ev3-base": ["ev3-base-oak"]}


def read(robot):
    return json.loads((ROBOTS / robot / "profile.json").read_text())


def without_kit(raw):
    """The profile as the body would have it: the kit's blocks, the payload and the two heights (with their provenance) taken out, and the identity."""
    p = copy.deepcopy(raw)
    for k in ("id", "label"):
        del p[k]
    for k in KIT_SENSORS:
        p["sensors"].pop(k, None)
    p.pop("payload", None)
    for k in ("height_m", "overhead_clear_m"):
        p["footprint"].pop(k)
        p["footprint"]["provenance"].pop(k)
    return p


for body, variants in VARIANTS.items():
    for name in variants:
        raw, base = read(name), read(body)
        check(f"{name}: its profile is {body}'s but for the id, the label, the kit's sensors, the payload and the footprint's two heights", without_kit(raw) == without_kit(base),
              [k for k in raw if without_kit(raw).get(k) != without_kit(base).get(k)])
        check(f"{name}: it names itself (id and label), not the body", raw["id"] == name and raw["label"] != base["label"], (raw["id"], raw["label"]))
        check(f"{name}: robot.xml is a symlink to the body's model (so a model change is the body's alone)",
              (ROBOTS / name / "robot.xml").is_symlink() and (ROBOTS / name / "robot.xml").resolve() == (ROBOTS / body / "robot.xml").resolve())
        reg = json.loads((ROBOTS / name / "registration.json").read_text())
        check(f"{name}: registered on its own profile, `mujoco` only and no `real` entry (the kit is not mounted)", reg["name"] == name and reg["profile"] == "profile.json"
              and set(reg["environments"]) == {"mujoco"}, reg["environments"])
        check(f"{name}: its robot.json names the ev3-gate program, as the body's does",
              json.loads((ROBOTS / name / "robot.json").read_text())["backend"] == "ev3-gate" == json.loads((ROBOTS / body / "robot.json").read_text())["backend"])
        for env in ("sim", "real"):
            p = profile.load_profile(ROBOTS / name / "profile.json", env)
            check(f"{name}: loads in {env}, and every number of the kit says where it came from", p.get("id") == name and set(KIT_SENSORS) <= set(p.get("sensors")) and bool(p.get("payload")))
        p = profile.load_profile(ROBOTS / name / "profile.json", "sim")
        parts = p.get("payload")
        top = max(i["pos_m"][2] + i["size_m"][2] / 2 for i in parts.values())
        lidar_z = p.get("sensors.lidar.mount.z_m")
        check(f"{name}: footprint.height_m and overhead_clear_m are the highest point's (the lidar's plane plus 0.02, within the head's half height of the highest part's top)",
              p.get("footprint.height_m") == p.get("footprint.overhead_clear_m") and abs(p.get("footprint.height_m") - (lidar_z + 0.02)) < 1e-9
              and abs(p.get("footprint.height_m") - top) < 0.005 and p.get("footprint.height_m") > base["footprint"]["height_m"], (p.get("footprint.height_m"), top))
        check(f"{name}: the kit weighs 0.76 kg (RFC-0039 R2, kit A)", abs(sum(i["mass_kg"] for i in parts.values()) - 0.76) < 1e-9, sum(i["mass_kg"] for i in parts.values()))
        check(f"{name}: the camera, the lidar and the IMU are of the kinds the profile schema declares, and the camera's frames come from the host's `image` socket, by the page `oak`",
              (p.get("sensors.depth_camera.kind"), p.get("sensors.depth_camera.source"), p.get("sensors.depth_camera.sensor")) == ("depth_image", "image", "oak")
              and p.get("sensors.lidar.kind") == "scan2d" and p.get("sensors.imu.kind") == "imu")
        check(f"{name}: no rate_hz on any of the three (the render is at the call, nothing reads a rate)", all("rate_hz" not in p.get(f"sensors.{k}") for k in KIT_SENSORS))
        check(f"{name}: no sensor of the kit is a `camera` block: the navigator's seam-7 camera stays the duck's", p.get("sensors.camera") is None)

# ---- a vanilla robot has none of it (R9) ---------------------------------------------------------------------------------------------------------------------
for robot in sorted(d.name for d in ROBOTS.iterdir() if (d / "profile.json").is_file()):
    if any(robot in v for v in VARIANTS.values()):
        continue
    raw = read(robot)
    kinds = {s.get("kind") for s in (raw.get("sensors") or {}).values() if isinstance(s, dict)}
    check(f"{robot}: a vanilla robot declares no depth image, no scan and no IMU and has no payload", not ({"depth_image", "scan2d", "imu"} & kinds) and "payload" not in raw, kinds)

# ---- the payload block's schema --------------------------------------------------------------------------------------------------------------------------------
base = read("ev3-base-oak")


def refused(change):
    raw = copy.deepcopy(base)
    change(raw)
    try:
        profile.validate_profile(raw)
    except profile.FormatError as e:
        return str(e)
    return None


check("a payload part with a size that is not three numbers above 0 is refused", "size_m" in (refused(lambda r: r["payload"]["pi5"].update(size_m=[0.09, 0.065])) or "")
      and "size_m" in (refused(lambda r: r["payload"]["pi5"].update(size_m=[0.09, 0.0, 0.03])) or ""))
check("a payload part with a pose that is not three numbers is refused", "pos_m" in (refused(lambda r: r["payload"]["pi5"].update(pos_m=[0.0, 0.0])) or ""))
check("a payload part with a mass of 0 or less is refused", "mass_kg" in (refused(lambda r: r["payload"]["pi5"].update(mass_kg=0.0)) or ""))
check("a payload part with a field the schema does not have is refused", "unknown fields" in (refused(lambda r: r["payload"]["pi5"].update(colour="red")) or ""))
check("a payload part's number with no provenance is refused (every number says where it came from)", "provenance" in (refused(lambda r: r["payload"]["pi5"]["provenance"].pop("mass_kg")) or ""))
check("a payload that fits is accepted", refused(lambda r: None) is None, refused(lambda r: None))

# ---- the one function that derives the intrinsics ----------------------------------------------------------------------------------------------------------------
block = {"width_px": 640, "height_px": 480, "hfov_deg": 69.0}
k = depthcamera.intrinsics(block)
fovy = 2 * math.atan(math.tan(math.radians(69.0) / 2) * 480 / 640)
check("69 degrees across 640 by 480: fovy 54.5387 degrees, fx = fy = 465.603, the principal point at the image's centre (a corner origin)",
      abs(k["vfov_deg"] - math.degrees(fovy)) < 1e-9 and abs(k["fx"] - 465.60289) < 1e-4 and k["fx"] == k["fy"] and (k["cx"], k["cy"]) == (320.0, 240.0), k)
check("fx is also (width / 2) / tan(hfov / 2): one pinhole for the colour and the depth", abs(k["fx"] - 320.0 / math.tan(math.radians(34.5))) < 1e-9)
check("a block is read from a Profile's own block too", depthcamera.intrinsics(profile.Profile(block))["fx"] == k["fx"])
check("640 by 360 (kit B's 16:9): the same hfov, a smaller vertical one, the same fx",
      abs(depthcamera.intrinsics({**block, "height_px": 360})["fx"] - k["fx"]) < 1e-9 and depthcamera.intrinsics({**block, "height_px": 360})["vfov_deg"] < k["vfov_deg"])
for bad in ({**block, "hfov_deg": 0}, {**block, "width_px": -1}, {**block, "hfov_deg": 180}, {k_: v for k_, v in block.items() if k_ != "height_px"}, "not a block", {**block, "width_px": True}):
    try:
        depthcamera.intrinsics(bad)
        ok = False
    except ValueError:
        ok = True
    check(f"intrinsics refuses {bad!r}", ok)

check.done()

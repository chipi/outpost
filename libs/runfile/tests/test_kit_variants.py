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

# what the sim variant of a kit with a perception block has besides, exactly (RFC-0058 D9's assumed values and its recogniser)
SEES = {"footprint.standoff_m": 0.25, "locomotion.step_over_m": 0.01, "looking.forget.vantage_m": 0.25, "looking.forget.vantage_deg": 15.0,
        "error_budget.assoc_m": 0.15, "error_budget.unique_m": 0.15,
        # the operator's go of 2026-12-28, in the simulator only: its turn slip, and gentler steering
        "localisation.odometry.turn_slip_m_per_rad": 0.0138, "locomotion.yaw_gain": 1.5, "locomotion.lookahead_near_m": 0.20,
        # the operator's go of 2026-12-29, in the simulator only: a gentle start, a brake before the goal, and nearer to it before it counts as reached
        "locomotion.accel_mps2": 1.0, "locomotion.brake_mps2": 1.0, "locomotion.goal_tol_m": 0.08,
        # the operator's go of 2026-12-30, in the simulator only: with its wheels still it does not turn, and with no room to turn it backs over the ground just driven
        "localisation.odometry.gyro_rest_deg_s": 1.5, "locomotion.back.retrace_m": 0.4, "locomotion.back.retrace_mps": 0.1,
        # the operator's go of 2026-12-31, in the simulator only: what its gyro leaves out of a right turn is put back, as it measured it by a wall
        "localisation.odometry.gyro_cw_short": 0.025,
        # the operator's go of 2027-01-01, in the simulator only: it drives and turns calmly, not as fast as it can
        "locomotion.drive_mps": 0.25, "locomotion.turning_rad_s": 0.8}
SEES_PLUGIN = {"localisation": "map_fix@1", "localisation_live": "own_map@1"}        # its position is put right on the known map by its depth camera, in the simulator only (the operator's go of 2026-12-29); every other plugin is the body's
SEES_DRIFT = {"drift_deg_s": 0.5, "cw_under": 0.025}      # its simulated gyro errs as a real one was measured to (the operator's go of 2026-12-30); the kit's alone, for its camera puts it right
OWN_MAP = {"localisation.rest": {"stand_every_s": 45.0, "stand_for_s": 3.0}, "sensors.odometry": {"kind": "odometry", "noise": {"along_per_m": 0.02, "turn_per_rad": 0.01}},
           "sensors.depth_camera": {"noise": {"range_sd_m": 0.05}}}      # what drawing its own map needs, in the simulator only (RFC-0069; the operator's go of 2026-12-31), as is `localisation_live`
SEES_GOALS = ("go_to_object", "go_to_area")     # the second by the same go
SEEN_BY = {"name": "remote-model", "interface": "perception", "kinds": ["red_cube", "green_cube", "blue_cube", "yellow_cube"], "frame": "robot"}


def body_inertia(xml) -> tuple:
    """(mass, (centre of mass x, its height over the floor), the drive wheels' x) of a body's MJCF, in the chassis frame: each body's `inertial` mass at its position (the bodies nest in the
    chassis, so a child's position is relative to it), the floor `stand_z_m` below the chassis origin, the wheels' x the `left` body's. No number of the body is written here."""
    import xml.etree.ElementTree as ET
    root = ET.parse(xml).getroot()
    stand_z = float(root.find(".//numeric[@name='stand_z_m']").get("data"))
    chassis = root.find(".//worldbody/body")
    total, mx, mz = 0.0, 0.0, 0.0
    for b in [chassis, *chassis.findall("body")]:
        inertial = b.find("inertial")
        offset = [0.0, 0.0, 0.0] if b is chassis else [float(v) for v in b.get("pos").split()]
        at = [float(v) for v in inertial.get("pos").split()]
        m = float(inertial.get("mass"))
        total, mx, mz = total + m, mx + m * (offset[0] + at[0]), mz + m * (offset[2] + at[2] + stand_z)
    axle = float(next(b for b in chassis.findall("body") if b.get("name") == "left").get("pos").split()[0])
    return total, (mx / total, mz / total), axle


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
    p["variants"]["sim"].get("sensors", {}).pop("perception", None)      # the one allowed difference in `variants`: the perception block of the c9 run (RFC-0053 c4; the operator's go of 2026-12-26)
    if "payload" in raw and p["variants"]["sim"].get("sensors", {}).get("gyro", {}).get("noise") == SEES_DRIFT:
        gyro = p["variants"]["sim"]["sensors"]["gyro"]
        if set(gyro) <= {"noise", "provenance", "measured", "why"}:
            del p["variants"]["sim"]["sensors"]["gyro"]
    if "payload" in raw:
        for path, value in OWN_MAP.items():
            block, key = path.split(".")
            at = p["variants"]["sim"].get(block, {})
            if {k: v for k, v in at.get(key, {}).items() if k not in ("provenance", "measured", "why")} == value:
                del at[key]
    if not p["variants"]["sim"].get("sensors", True):
        del p["variants"]["sim"]["sensors"]
    if "payload" in raw:           # and what a goal that finds its object by that block needs (RFC-0058 a4+; the operator's go of 2026-12-27): these values, no other
        sim = p["variants"]["sim"]
        if sim.get("plugins") == {**p["plugins"], **SEES_PLUGIN}:
            del sim["plugins"]
        for path, value in SEES.items():
            *blocks, key = path.split(".")
            at = sim
            for b in blocks:
                at = at[b]
            if at.get(key) == value:
                del at[key]
                at.get("provenance", {}).pop(key, None)
        for path in ("footprint", "localisation.odometry", "localisation", "locomotion.back", "locomotion", "looking.forget", "looking", "error_budget"):
            *blocks, key = path.split(".")
            at = sim[blocks[0]] if blocks else sim
            if set(at.get(key, {})) <= {"provenance", "measured", "why"} and not at.get(key, {}).get("provenance"):
                at.pop(key, None)
        caps = sim["capabilities"]
        caps["recognisers"] = [r for r in caps["recognisers"] if r != SEEN_BY]
        caps["navigator"]["goal_kinds"] = [k for k in caps["navigator"]["goal_kinds"] if k not in SEES_GOALS]
    for k in ("height_m", "overhead_clear_m"):
        p["footprint"].pop(k)
        p["footprint"]["provenance"].pop(k)
    return p


for body, variants in VARIANTS.items():
    for name in variants:
        raw, base = read(name), read(body)
        check(f"{name}: its profile is {body}'s but for the id, the label, the kit's sensors, the payload, the footprint's two heights, the sim variant's perception block and what a goal by perception needs", without_kit(raw) == without_kit(base),
              [k for k in raw if without_kit(raw).get(k) != without_kit(base).get(k)])
        sim = profile.load_profile(ROBOTS / name / "profile.json", "sim")
        check(f"{name}: the kinds its perception recogniser names are its vocabulary's, in the simulator only", [set(r["kinds"]) for r in sim.get("capabilities")["recognisers"] if r.get("interface") == "perception"]
              == [set(sim.get("sensors.perception.vocabulary"))] and profile.load_profile(ROBOTS / name / "profile.json", "real").get("capabilities")["recognisers"] == [])
        for what, change in (("another stand distance", lambda q: q["footprint"].update(standoff_m=0.2)), ("one more goal kind", lambda q: q["capabilities"]["navigator"]["goal_kinds"].append("explore")),
                             ("one more recognised kind", lambda q: q["capabilities"]["recognisers"][0]["kinds"].append("sofa")), ("a speed of its own", lambda q: q["locomotion"].update(cruise_mps=0.1)),
                             ("another depth noise", lambda q: q["sensors"]["depth_camera"]["noise"].update(range_sd_m=0.02)), ("another rest", lambda q: q["localisation"]["rest"].update(stand_for_s=1.0)),
                             ("another turn slip", lambda q: q["localisation"]["odometry"].update(turn_slip_m_per_rad=0.02)), ("another steering gain", lambda q: q["locomotion"].update(yaw_gain=2.0))):
            other = copy.deepcopy(raw)
            change(other["variants"]["sim"])
            check(f"{name}: {what} in the sim variant is still a difference this test refuses", without_kit(other) != without_kit(base))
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
        others = max(i["pos_m"][2] + i["size_m"][2] / 2 for k, i in parts.items() if k not in ("lidar_head", "lidar_post", "imu_bno085"))
        check(f"{name}: the lidar's scan plane is the highest other part's top plus 0.02 (RFC-0039 R3: nothing at or above the plane): {others:.3f} + 0.02 = {lidar_z}", abs(lidar_z - (others + 0.02)) < 1e-9, (lidar_z, others))
        check(f"{name}: footprint.height_m and overhead_clear_m are the highest point's: the lidar head's top, which is the plane plus 0.02",
              p.get("footprint.height_m") == p.get("footprint.overhead_clear_m") and abs(p.get("footprint.height_m") - (lidar_z + 0.02)) < 1e-9
              and abs(p.get("footprint.height_m") - top) < 1e-9 and p.get("footprint.height_m") > base["footprint"]["height_m"], (p.get("footprint.height_m"), top))
        check(f"{name}: the head is centred on the plane (its mid-height is the mount's z) and over the lidar's x and y", abs(parts["lidar_head"]["pos_m"][2] - lidar_z) < 1e-9
              and parts["lidar_head"]["pos_m"][:2] == [p.get("sensors.lidar.mount.x_m"), p.get("sensors.lidar.mount.y_m")] and parts["lidar_post"]["pos_m"][:2] == parts["lidar_head"]["pos_m"][:2])
        camera = p.get("sensors.depth_camera.mount")
        oak = parts["oak_d_lite"]
        check(f"{name}: the OAK's front face is at the camera's x and its top at the camera's height (the camera sees past it)",
              abs(oak["pos_m"][0] + oak["size_m"][0] / 2 - camera["x_m"]) < 1e-9 and abs(oak["pos_m"][2] + oak["size_m"][2] / 2 - camera["z_m"]) < 1e-9, (oak, camera))
        boxes = {k: ([i["pos_m"][a] - i["size_m"][a] / 2 for a in range(3)], [i["pos_m"][a] + i["size_m"][a] / 2 for a in range(3)]) for k, i in parts.items()}
        clashes = [(a, b) for a in boxes for b in boxes if a < b and all(min(boxes[a][1][x], boxes[b][1][x]) - max(boxes[a][0][x], boxes[b][0][x]) > 1e-9 for x in range(3))]
        check(f"{name}: no two parts of the kit overlap (boxes may touch)", clashes == [], clashes)
        mass = sum(i["mass_kg"] for i in parts.values())
        com = [sum(i["mass_kg"] * i["pos_m"][a] for i in parts.values()) / mass for a in range(3)]
        check(f"{name}: the kit's centre of mass is on the robot's axis (y 0: an off-axis kit made the simulated robot drift off its heading), at x {com[0]:+.4f} m, z {com[2]:.3f} m",
              abs(com[1]) < 1e-9 and all(abs(i["pos_m"][1]) < 1e-9 for i in parts.values()), com)
        mass_b, com_b, axle = body_inertia(ROBOTS / body / "robot.xml")                    # the body's own mass, its centre of mass (x, z over the floor) and its drive wheels' x, from its model
        tot = mass_b + mass
        front = math.degrees(math.atan2(axle - (mass_b * com_b[0] + mass * com[0]) / tot, (mass_b * com_b[1] + mass * com[2]) / tot))
        base_front = math.degrees(math.atan2(axle - com_b[0], com_b[1]))
        check(f"{name}: every part's `measured` says the layout was set after the first one rocked onto its nose, and gives its result (MARGINAL, 21.6 degrees, the record not kept)",
              all("Laid out so the brake case passes (2026-12-26), after the first layout rocked 21.6° onto its nose; the front-margin check in test_kit_variants was set after that result" in i["measured"]
                  and "MARGINAL, not FAIL" in i["measured"] and "Its record was not kept" in i["measured"] for i in parts.values()))
        check(f"{name}: the whole robot's front tipping margin (about {front:.1f} degrees) is not under the base's ({base_front:.1f}): the kit's weight is behind the wheels as far as the deck allows (a margin of 7 "
              f"made the simulated robot rock 21.6 degrees onto its nose on braking: the brake's own deceleration is about 0.13 g, tan 7.2 degrees)", front >= base_front - 0.5, (front, base_front))
        check(f"{name}: the scan has no sample count of its own: the angles say how many rays (-180 to 179.28 at 0.72 is 500)", "samples" not in p.get("sensors.lidar")
              and round((p.get("sensors.lidar.angle_max_deg") - p.get("sensors.lidar.angle_min_deg")) / p.get("sensors.lidar.angle_increment_deg") + 1e-6) + 1 == 500)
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

"""The EV3 base with its kit A (robots/ev3-base-oak: OAK-D Lite, RPLIDAR C1, BNO085, a deck and a power bank; RFC-0039's revision of 2026-12-25, R2 to R5) in MuJoCo, through
outpost_mujoco.mj_world.MjWorld: the payload's mass on the chassis, the camera, lidar and IMU sites at the profile's mounts (a `z_m` from the floor, the chassis-frame z `z_m` less
stand_z), the lidar's scan, and that the body without a kit is the same model as before.
Run: make test-mujoco, or cd libs/mujoco && uv run --extra mujoco python tests/test_mj_ev3_oak.py

Needs the meshes `make build-robot ROBOT=lego` builds: without them it prints SKIP and says why. Every number of the kit is an assumption (the profile says so)."""

import math
import sys
from pathlib import Path

import numpy as np

failures = []
REPO = Path(__file__).resolve().parents[3]
BASE, OAK = REPO / "robots" / "ev3-base", REPO / "robots" / "ev3-base-oak"


def check(name, cond, detail=None):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail is not None else ""))
    if not cond:
        failures.append(name)


if not (BASE / "meshes" / "chassis_collision.stl").is_file():
    print(f"SKIP the EV3 base with a kit in MuJoCo: no meshes in {BASE}/meshes (make ldraw-fetch build-robot ROBOT=lego builds them)")
    sys.exit(0)

import mujoco

from outpost_mujoco.mj_world import MjWorld
from outpost_mujoco.render import Camera
from outpost_mujoco.world import Box, WorldParams
from runfile import depthcamera
from runfile.profile import load_profile

XML = (OAK / "robot.xml").resolve()         # the host resolves the symlink before MuJoCo loads it, so the meshes beside the body's file are found
PROFILE = load_profile(OAK / "profile.json", "sim")
VANILLA = load_profile(BASE / "profile.json", "sim")
STAND_Z = 0.0618

check("the variant's robot.xml is a symlink to the body's, and resolves to it", (OAK / "robot.xml").is_symlink() and XML == (BASE / "robot.xml").resolve(), XML)

p = WorldParams.from_profile(PROFILE)
check("from_profile reads the kit: seven payload parts, a depth camera, a lidar and an IMU",
      len(p.payload) == 7 and p.depth_camera["kind"] == "depth_image" and p.lidar["kind"] == "scan2d" and p.imu["kind"] == "imu", [x[0] for x in p.payload])
check("a vanilla profile has none of them", (lambda v: v.payload == () and v.depth_camera is None and v.lidar is None and v.imu is None)(WorldParams.from_profile(VANILLA)))

world = MjWorld([], None, p, (0.0, 0.0, 0.0), robot=XML)
vanilla = MjWorld([], None, WorldParams.from_profile(VANILLA), (0.0, 0.0, 0.0), robot=BASE / "robot.xml")
m, d = world.model, world.data
chassis = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "chassis")

kit_mass = sum(mass for *_, mass in p.payload)
check("the kit weighs 0.76 kg (RFC-0039 R2, kit A)", abs(kit_mass - 0.76) < 1e-9, kit_mass)
check("the chassis subtree weighs the body's mass and the kit's (the welded boxes count in the dynamics)",
      abs(m.body_subtreemass[chassis] - (vanilla.model.body_subtreemass[mujoco.mj_name2id(vanilla.model, mujoco.mjtObj.mjOBJ_BODY, "chassis")] + kit_mass)) < 1e-6,
      (m.body_subtreemass[chassis], vanilla.model.body_subtreemass[1]))
check("the vanilla body's model is as it was: no payload body, no camera, lidar or IMU site, only the ultrasonic's rays as sensors",
      not any(mujoco.mj_id2name(vanilla.model, mujoco.mjtObj.mjOBJ_BODY, i).startswith("payload_") for i in range(vanilla.model.nbody))
      and all(not vanilla.has_site(n) for n in ("camera", "lidar", "imu")) and vanilla.model.nsensor == vanilla.params.us_rays and vanilla.model.nbody == 5, vanilla.model.nbody)
check("the kit adds its seven boxes as bodies, and nothing collides: no contact bit on a payload geom",
      m.nbody == vanilla.model.nbody + 7 and all(m.geom_contype[g] == 0 and m.geom_conaffinity[g] == 0 for g in range(m.ngeom)
                                                 if (mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) or "").startswith("payload_")), m.nbody)
check("the model's own sensors are the ultrasonic's rays alone (the lidar is a scan on demand, not 500 sensors the step would cast)", m.nsensor == p.us_rays, m.nsensor)
check("the offscreen buffer holds the camera's frame (640 by 480)", m.vis.global_.offwidth >= 640 and m.vis.global_.offheight >= 480, (m.vis.global_.offwidth, m.vis.global_.offheight))

# ---- the sites: z_m from the floor, the chassis-frame z is z_m less stand_z -----------------------------------------------
sites = {n: mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SITE, n) for n in ("camera", "lidar", "imu")}
cam_mount = PROFILE.get("sensors.depth_camera.mount")
check("the camera site is at the mount's x, y and (z_m - stand_z) in the chassis frame",
      np.allclose(m.site_pos[sites["camera"]], [cam_mount["x_m"], cam_mount["y_m"], cam_mount["z_m"] - STAND_Z], atol=1e-9), m.site_pos[sites["camera"]])
check("the lidar and the IMU sites likewise",
      np.allclose(m.site_pos[sites["lidar"]], [0.0, 0.0, PROFILE.get("sensors.lidar.mount.z_m") - STAND_Z], atol=1e-9)
      and np.allclose(m.site_pos[sites["imu"]], [0.0, 0.0, PROFILE.get("sensors.imu.mount.z_m") - STAND_Z], atol=1e-9))
check("the stand height the model declares is the one the mounts subtract (robot.json's)", abs(float(m.numeric("stand_z_m").data[0]) - STAND_Z) < 1e-9)


def camera_axes(w):
    """(right, down, forward) of the camera in the world, from the world's own state."""
    pos, rot = w.site_pose("camera")
    return pos, rot[:, 0], rot[:, 1], rot[:, 2]


pos, right, down, fwd = camera_axes(world)
chassis_rot = d.xmat[chassis].reshape(3, 3)
local_fwd = chassis_rot.T @ fwd
check("the camera looks 15 degrees nose down in the chassis frame: forward (cos 15, 0, -sin 15)", np.allclose(local_fwd, [math.cos(math.radians(15)), 0.0, -math.sin(math.radians(15))], atol=1e-6), local_fwd)
check("its right is the chassis's right (-y) and its down is the forward's perpendicular, a right-handed frame x right, y down, z forward",
      np.allclose(chassis_rot.T @ right, [0.0, -1.0, 0.0], atol=1e-6) and np.allclose(np.cross(right, down), fwd, atol=1e-6) and abs(right @ down) < 1e-9)
check("at rest the camera is about 0.145 m above the floor (the chassis rocks a degree on its caster)", abs(pos[2] - 0.145) < 0.01, pos)

# a turned chassis and a yawed mount: the signs. A world with the chassis yawed 40 degrees and a mount yawed 30 left and pitched 10 down.
q = WorldParams.from_profile(PROFILE)
q.depth_camera = {**q.depth_camera, "mount": {**q.depth_camera["mount"], "yaw_deg": 30.0, "pitch_deg": 10.0}}
turned = MjWorld([], None, q, (0.0, 0.0, math.radians(40.0)), robot=XML)
_, r2, d2, f2 = camera_axes(turned)
c2 = turned.data.xmat[chassis].reshape(3, 3)
want = np.array([math.cos(math.radians(10)) * math.cos(math.radians(30)), math.cos(math.radians(10)) * math.sin(math.radians(30)), -math.sin(math.radians(10))])
check("a mount yawed 30 degrees left and pitched 10 down looks that way in the chassis frame (yaw counter-clockwise, pitch positive nose down)", np.allclose(c2.T @ f2, want, atol=1e-6), c2.T @ f2)
check("and the world heading adds the chassis's 40 degrees of yaw", abs(math.atan2(f2[1], f2[0]) - math.radians(70.0)) < math.radians(2.0), math.degrees(math.atan2(f2[1], f2[0])))

# ---- the render's camera is the profile's: one function derives the intrinsics ------------------------------------------------
k = depthcamera.intrinsics(PROFILE.get("sensors.depth_camera"))
cam = Camera(k["width"], k["height"], k["vfov_deg"], tuple(pos), tuple(map(tuple, np.stack([right, down, fwd], axis=1))))
check("runfile.depthcamera.intrinsics equals the renderer's Camera for the profile's size and field of view",
      all(abs(getattr(cam, key) - k[key]) < 1e-9 for key in ("fx", "fy", "cx", "cy")) and (cam.width, cam.height) == (640, 480), (k, cam.fx))
check("69 degrees across 640 by 480 is 54.54 degrees vertical, fx = fy = 465.6", abs(k["vfov_deg"] - 54.5387) < 1e-3 and abs(k["fx"] - 465.603) < 1e-3 and k["fx"] == k["fy"], k)

# ---- the lidar: a fan of rays in the horizontal plane of its mount ----------------------------------------------------------
scan = world.lidar_scan()
check("500 rays (the angles' count), and with nothing around every one is no return (the body and its kit are not seen by their own lidar)", scan.shape == (500,) and bool(np.isinf(scan).all()), scan.shape)
cfg = PROFILE.get("sensors.lidar")
ahead = int(round(-cfg["angle_min_deg"] / cfg["angle_increment_deg"]))
LX = cfg["mount"]["x_m"]            # the scan's origin is ahead of the robot's centre: the walls are measured from it
walls = [Box("front", 1.0 + 0.05, 0.0, 0.0, 1.0, 0.05, 5.0), Box("left", 0.0, 0.6 + 0.05, 0.0, 1.0, 5.0, 0.05), Box("back", -0.8 - 0.05, 0.0, 0.0, 1.0, 0.05, 5.0)]
w2 = MjWorld(walls, None, p, (0.0, 0.0, 0.0), robot=XML)
s2 = w2.lidar_scan()
left = ahead + 125            # 90 degrees at 0.72 degrees a sample
check("sample 250 is straight ahead: the wall whose face is 1.0 m in front of the robot's centre reads 1.0 less the lidar's x, within 1 cm (the chassis rocks a degree)", abs(s2[ahead] - (1.0 - LX)) < 0.01, (s2[ahead], LX))
check("90 degrees to the left reads the wall 0.6 m away", abs(s2[left] - 0.6) < 0.01, s2[left])
check("the first sample, -180 degrees, reads the wall behind: 0.8 m from the robot's centre, that and the lidar's x from the lidar", abs(s2[0] - (0.8 + LX)) < 0.01, s2[0])
check("a wall beyond the C1's 12 m is no return", bool(np.isinf(MjWorld([Box("far", 15.0, 0.0, 0.0, 1.0, 0.05, 5.0)], [-1.0, 16.0, -1.0, 1.0], p, (0.0, 0.0, 0.0), robot=XML).lidar_scan()[ahead])))
check("a wall below the scan plane's height (0.205 m) is not seen",
      bool(np.isinf(MjWorld([Box("low", 1.05, 0.0, 0.0, 0.10, 0.05, 5.0)], None, p, (0.0, 0.0, 0.0), robot=XML).lidar_scan()[ahead])))

q = WorldParams.from_profile(PROFILE)
q.lidar = {**q.lidar, "angle_min_deg": -90.0, "angle_max_deg": 90.0}
half = MjWorld([], None, q, (0.0, 0.0, 0.0), robot=XML).lidar_scan()
check("the scan honours angle_max_deg: -90 to 90 at 0.72 is 251 rays, not the 500 of a full turn", half.shape == (251,), half.shape)

# ---- the ultrasonic still reads as it did, with the kit on --------------------------------------------------------------------
wall = Box("wall", 1.05, 0.0, 0.0, 1.0, 0.05, 5.0)
check("the ultrasonic reads the same wall as the vanilla body's, within 1 cm",
      abs(MjWorld([wall], None, p, (0.0, 0.0, 0.0), robot=XML).range_cm() - MjWorld([wall], None, WorldParams.from_profile(VANILLA), (0.0, 0.0, 0.0), robot=BASE / "robot.xml").range_cm()) <= 1)

# ---- the kit is heavier and the body still stands and drives ----------------------------------------------------------
check("at rest the chassis stands within 3 mm of the vanilla body's height (the kit does not sink it into its contacts)", abs(world.height() - vanilla.height()) < 0.003, (world.height(), vanilla.height()))
# the camera at rest is the profile's mount plus its perception block's standing values: measured here, so a kit or a body that changes makes this fail
rested = MjWorld([], None, p, (0.0, 0.0, 0.7), robot=XML)
for _ in range(60):
    rested.step(0, 0, 0.05)
cam_pos, cam_rot = rested.site_pose("camera")
ahead = cam_rot[:, 2]
pitch_deg = math.degrees(math.atan2(-ahead[2], math.hypot(ahead[0], ahead[1])))
MOUNT, SEES = PROFILE.data["sensors"]["depth_camera"]["mount"], PROFILE.data["sensors"]["perception"]
check("at rest the camera's pitch is the mount's plus standing_pitch_deg within 0.05 degrees, and its height the mount's plus standing_z_m within 0.5 mm",
      abs(pitch_deg - MOUNT["pitch_deg"] - SEES["standing_pitch_deg"]) < 0.05 and abs(cam_pos[2] - MOUNT["z_m"] - SEES["standing_z_m"]) < 0.0005, (pitch_deg, cam_pos[2]))
x0 = w2.pose()[0]
for _ in range(100):
    w2.step(50, 50, 0.02)
check("it drives forward on power 50 for two seconds", w2.pose()[0] > x0 + 0.2, (x0, w2.pose()))

print("MJ EV3 OAK", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)

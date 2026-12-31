"""The NXT's MuJoCo world (RFC-0037, ADR-0039), the only world the simulated NXT has: pose, step, range_cm, reset, tacho_deg, scene_id and
params, over the Shooterbot's physics model, robots/nxt-shooterbot/robot.xml, which SimRobot drives. Needs MuJoCo (this library's `mujoco` extra) and
the meshes `make build-robot ROBOT=lego` builds.

What is physics here and what is not. The pose is the chassis body's, whatever the wheels and the floor make of the commands. Each track is
a row of velocity-driven wheels (the model's own, from from_ldraw.py): a power sets the row's wheel speed to power/100 * speed_m_s / the
wheel's radius, and the floor, the friction and the mass decide the rest. So the geometry and the contact turn the robot, and
body_height_m of WorldParams only decides which boxes the start pose is tested against; body_radius_m tests the start pose too. The
ultrasonic is us_rays rangefinder rays on sites at us_forward_m and us_height_m. Every number in
the model is an assumption until D1 measures it on the brick (the MJCF's header says which)."""

import math
from pathlib import Path

import mujoco
import numpy as np

from outpost_mujoco import mj_scene, posture
from outpost_mujoco.world import WorldParams, check_start, load_scene

DEFAULT_ROBOT = Path(__file__).resolve().parents[4] / "robots" / "nxt-shooterbot" / "robot.xml"
SIDES = ("left", "right")
_CAMERA_FRAME = np.array([[0.0, 0.0, 1.0], [-1.0, 0.0, 0.0], [0.0, -1.0, 0.0]])        # the OpenCV camera's axes (x right, y down, z forward) in a body frame (x forward, y left, z up), as columns


def _rx(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def _ry(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def _rz(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def _stand_z(spec: "mujoco.MjSpec") -> float:
    """The model's `stand_z_m` numeric (the chassis frame's height over the floor at rest), which every mount's `z_m` from the floor is taken from; ValueError saying so when the model has none."""
    for n in spec.numerics:
        if n.name == "stand_z_m":
            return float(n.data[0])
    raise ValueError("the robot's model has no `stand_z_m` numeric: the sensors' and the kit's mounts are heights over the floor, and the chassis frame's is that much above it (make build-robot writes it)")


class MjWorld:
    engine = "mujoco"

    def __init__(self, boxes: list, bounds: list | None, params: WorldParams | None = None, start: tuple = (0.0, 0.0, 0.0),
                 scene_id: str = "", scene_sha256: str = "", scene_path: str = "", scene_checksum: str = "",
                 robot: Path | str | None = None, objects: list | tuple = (), markings: list | tuple = (), ground: dict | None = None,
                 drops: list | tuple = ()):
        self.params = params or WorldParams()
        self.params.validate()
        self.scene_id, self.scene_sha256 = scene_id, scene_sha256
        self.scene_path, self.scene_checksum = scene_path, scene_checksum
        self.bounds = bounds
        robot = Path(robot or DEFAULT_ROBOT)
        if not (robot.is_file() and (not self.params.drive or (robot.parent / "meshes" / "chassis_collision.stl").is_file())):
            raise FileNotFoundError(f"{robot} or its meshes are missing: the MuJoCo world needs `make ldraw-fetch build-robot ROBOT=lego`")
        # a start pose inside a box or outside the bounds is refused here, in the same words as ever
        self._boxes = boxes
        check_start(boxes, bounds, self.params, start)
        spec = mujoco.MjSpec.from_file(str(robot))
        mj_scene.add_scene(spec, boxes, bounds, objects, markings, ground, drops)
        self._add_ultrasonic(spec)
        self._kit_sites = self._add_kit(spec)
        self.model = spec.compile()
        self.data = mujoco.MjData(self.model)
        self.drops = [tuple(d) for d in drops]
        self._floor = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
        self._floor_bits = int(self.model.geom_contype[self._floor]), int(self.model.geom_conaffinity[self._floor])
        self._box_geoms = np.array([mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_GEOM, b.name) for b in boxes], dtype=int)
        self.contact = False
        self._carry = 0.0                 # physics time owed to MuJoCo's step, so odd-length steps lose nothing over a run
        self._jid = lambda name: mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_JOINT, name)
        self._free_qpos = self.model.jnt_qposadr[self._jid(f"{self._root_name()}_free")]
        self._stand_z = float(self.model.numeric("stand_z_m").data[0])
        self._rad_s_at_100, self._tacho_ratio, radius = 0.0, 1.0, 0.0
        if not self.params.drive:
            # body.drive none in the profile: no wheels, no motors, no tachos; the body stays where it is put
            self._rows, self._drive, self._sprocket = {s: [] for s in SIDES}, {}, {}
        else:
            radius = float(self.model.numeric("wheel_radius_m").data[0])
            # a row's actuators: the joint that is the side's name and the ones named for it (left, left_idler, left_w1 ...)
            self._rows = {s: [a for a in range(self.model.nu)
                              if (n := mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_ACTUATOR, a)) == s or n.startswith(s + "_")] for s in SIDES}
            # a side's drive joint: the one called the side (the Shooterbot, the EV3 base), or `<side>_wheel` (the Track3r's, from its URDF)
            self._drive = {s: next(j for j in (self._jid(s), self._jid(s + "_wheel")) if j >= 0) for s in SIDES}
            self._sprocket = {s: self.model.jnt_qposadr[self._drive[s]] for s in SIDES}
            no_load = [n for n in spec.numerics if n.name == "no_load_rad_s"]
            if no_load:
                # a wheeled base (robots/ev3-base): the wheel sits on the motor's shaft, so power 100 is the motor's no-load speed (the model's
                # own number, not WorldParams.speed_m_s) and the tacho counts the wheel's degrees, the motor's own
                self._rad_s_at_100 = float(no_load[0].data[0])
                self._tacho_ratio = 1.0
            else:
                self._rad_s_at_100 = self.params.speed_m_s / radius
                # The tachos count the sprocket's degrees. The motor-to-track ratio is not known: it is taken so that full power reads
                # WorldParams.tacho_deg_s_per_power, the rate FakeRobot's tachos run at too.
                self._tacho_ratio = self.params.tacho_deg_s_per_power * 100.0 / math.degrees(self._rad_s_at_100)
        self._radius, self._robot, self._geometry = radius, robot, None
        self._track = None                # the posture watch (track_posture): off until asked for, so a world nobody watches steps as it always did
        self._rest_z = None
        self.start = start
        self._place(start, self._stand_z + 0.004)
        for _ in range(round(1.0 / self.model.opt.timestep)):      # it falls its few millimetres onto the floor and rests
            mujoco.mj_step(self.model, self.data)
        self._rest_z = float(self.data.qpos[self._free_qpos + 2])
        self.reset(start)

    @classmethod
    def from_scene(cls, path, params: WorldParams | None = None, start: tuple = (0.0, 0.0, 0.0), robot=None) -> "MjWorld":
        boxes, bounds, meta = load_scene(path)
        return cls(boxes, bounds, params, start, robot=robot, **meta)

    def drive_joint(self, side: str) -> int:
        """The id of the side's drive joint (the sprocket of a track, the wheel of a base)."""
        if not self.params.drive:
            raise ValueError("this robot has no drive (its profile declares body.drive none): no joint of a side")
        return self._drive[side]

    def _root_name(self) -> str:
        return mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_BODY, 1)

    def _add_ultrasonic(self, spec: "mujoco.MjSpec") -> None:
        """us_rays rangefinder rays across us_cone_deg, from a site us_forward_m ahead of the body's centre and us_height_m above the floor
        (or, when the model has a site called "ultrasonic", from that: the sensor's own place on the built robot)."""
        p = self.params
        body = spec.worldbody.first_body()
        stand_z = _stand_z(spec)
        there = next((s for s in spec.sites if s.name == "ultrasonic"), None)
        origin = list(there.pos) if there is not None else [p.us_forward_m, 0.0, p.us_height_m - stand_z]
        half = math.radians(p.us_cone_deg) / 2.0
        to_x = [math.sqrt(0.5), 0.0, math.sqrt(0.5), 0.0]          # a site's ray runs along its z: turn z to x, then by the ray's angle about z
        for k in range(p.us_rays):
            offset = 0.0 if p.us_rays == 1 else -half + k * 2.0 * half / (p.us_rays - 1)
            quat = np.zeros(4)
            mujoco.mju_mulQuat(quat, np.array([math.cos(offset / 2), 0.0, 0.0, math.sin(offset / 2)]), np.array(to_x))
            body.add_site(name=f"us{k}", pos=origin, quat=quat, size=[0.002, 0.002, 0.002], group=4)
            sensor = spec.add_sensor(name=f"us{k}", type=mujoco.mjtSensor.mjSENS_RANGEFINDER, objtype=mujoco.mjtObj.mjOBJ_SITE,
                                     objname=f"us{k}")
            sensor.intprm[0] = 1                                   # what <rangefinder> writes: one value, the distance

    def _add_kit(self, spec: "mujoco.MjSpec") -> dict:
        """What a kit adds to the body, for a profile that has the blocks (RFC-0039's revision of 2026-12-25, R2 to R4) and nothing for one that has not: each `payload`
        part as a box with its mass in a body welded to the chassis (the chassis keeps its own explicit inertia; a welded child's mass counts in the dynamics all the same), with no
        contact and in the visual group, and a site on the chassis for the depth camera, the lidar and the IMU. A mount's `z_m` is from the floor, so the chassis-frame z is `z_m`
        less stand_z (as the EV3's own ultrasonic's `us_height_m` is). The camera's site frame is the camera's: x right, y down, z forward (the OpenCV camera that outpost_mujoco.render
        takes), turned by the mount's yaw, pitch (positive nose down) and roll about fixed axes (REP-103), so a site's own matrix is the render's `rot`. The offscreen buffer is raised to
        the camera's size (MuJoCo's own is 640 by 480). Returns {name: site name} of the sites it added."""
        p = self.params
        added = {}
        if not (p.payload or p.depth_camera or p.lidar or p.imu):
            return added
        body = spec.worldbody.first_body()
        stand_z = _stand_z(spec)
        for name, size, pos, mass in p.payload:
            part = body.add_body(name=f"payload_{name}", pos=[pos[0], pos[1], pos[2] - stand_z])
            part.add_geom(name=f"payload_{name}", type=mujoco.mjtGeom.mjGEOM_BOX, size=[v / 2.0 for v in size], mass=mass, rgba=[0.25, 0.27, 0.32, 1.0],
                          contype=0, conaffinity=0, group=2)
        for name, block, base in (("camera", p.depth_camera, _CAMERA_FRAME), ("lidar", p.lidar, np.eye(3)), ("imu", p.imu, np.eye(3))):
            if block is None:
                continue
            m = block.get("mount") or {}
            roll, pitch, yaw = (math.radians(m.get(k, 0.0)) for k in ("roll_deg", "pitch_deg", "yaw_deg"))
            rot = _rz(yaw) @ _ry(pitch) @ _rx(roll) @ base
            quat = np.zeros(4)
            mujoco.mju_mat2Quat(quat, rot.flatten())
            body.add_site(name=name, pos=[m.get("x_m", 0.0), m.get("y_m", 0.0), m.get("z_m", stand_z) - stand_z], quat=quat, size=[0.002, 0.002, 0.002], group=4)
            added[name] = name
        if p.depth_camera is not None:
            glob = spec.visual.global_
            glob.offwidth, glob.offheight = max(glob.offwidth, int(p.depth_camera["width_px"])), max(glob.offheight, int(p.depth_camera["height_px"]))
        return added

    def has_site(self, name: str) -> bool:
        """Whether the kit gave the body a site called `name` (camera, lidar, imu)."""
        return name in self._kit_sites

    def site_pose(self, name: str) -> tuple:
        """(position (3,), rotation (3, 3)) of a kit site in the world, from the current state (columns are the site's axes in the world frame). The camera's is the render's `pos` and `rot`."""
        if name not in self._kit_sites:
            raise ValueError(f"this robot has no {name} (its profile declares no such sensor)")
        mujoco.mj_forward(self.model, self.data)
        sid = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SITE, name)
        return self.data.site_xpos[sid].copy(), self.data.site_xmat[sid].reshape(3, 3).copy()

    def lidar_scan(self) -> np.ndarray:
        """The planar scan from the lidar's site: one range in metres per ray from the profile's `angle_min_deg` to `angle_max_deg` at `angle_increment_deg` (counter-clockwise, 0 along the mount's x; 500 for the C1's -180 to 179.28 at 0.72),
        `inf` where nothing is within `range_m` or nearer than `range_min_m`. The rays are in the horizontal plane of the site, so they follow the chassis's tilt; they see the scene
        (the world's own geoms, group 0) and not the body or its kit. No noise: the C1's stated 30 mm accuracy is not modelled."""
        if "lidar" not in self._kit_sites:
            raise ValueError("this robot has no lidar (its profile declares no scan2d sensor)")
        cfg = self.params.lidar
        pos, rot = self.site_pose("lidar")
        inc = float(cfg["angle_increment_deg"])
        count = int(math.floor((float(cfg["angle_max_deg"]) - float(cfg["angle_min_deg"])) / inc + 1e-6)) + 1      # the rays from angle_min_deg to angle_max_deg, `angle_increment_deg` apart
        angles = np.radians(cfg["angle_min_deg"] + inc * np.arange(count))
        vec = (np.stack([np.cos(angles), np.sin(angles), np.zeros_like(angles)], axis=1) @ rot.T).flatten()
        n = len(angles)
        geomid, dist = np.zeros(n, dtype=np.int32), np.zeros(n)
        mujoco.mj_multiRay(self.model, self.data, pos, vec, np.array([1, 0, 0, 0, 0, 0], dtype=np.uint8), True, -1, geomid, dist, None, n, float(cfg["range_m"]))
        out = np.where((dist >= float(cfg.get("range_min_m", 0.0))) & (dist <= float(cfg["range_m"])) & (geomid >= 0), dist, np.inf)   # the cutoff mj_multiRay takes does not bound a hit (a wall at 15 m came back 15)
        return out

    # ---- the posture (RFC-0039's payload check, R7) -------------------------------------------------------------------------------------------------------------------------
    def drive_elements(self) -> dict:
        """{name: the ids of its collision geoms} of the drive elements, named by the rule of a side's row (`_rows`): an actuator called `left` or `right`, or beginning `left_` or
        `right_`, the joint it drives and that joint's body (the EV3's two wheels; the Track3r's sprockets, idlers and road wheels). `rotor` is not one. Empty for a robot with no drive."""
        out = {}
        for ids in self._rows.values():
            for a in ids:
                body = int(self.model.jnt_bodyid[int(self.model.actuator_trnid[a, 0])])
                geoms = [g for g in range(self.model.ngeom) if self.model.geom_bodyid[g] == body and (self.model.geom_contype[g] or self.model.geom_conaffinity[g])]
                out[mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_ACTUATOR, a)] = geoms
        return out

    def _tilt(self) -> tuple:
        """(pitch, roll) of the chassis in degrees from its own axes: pitch positive nose down (the forward axis's height, negated), roll positive left side up (REP-103: rotation about x)."""
        r = self.data.xmat[1].reshape(3, 3)
        return math.degrees(math.asin(max(-1.0, min(1.0, -r[2, 0])))), math.degrees(math.asin(max(-1.0, min(1.0, r[2, 1]))))

    def track_posture(self) -> None:
        """Start (or restart, from now) watching the posture at every physics step: the peak pitch and roll with the time of each, and for each drive element how long it was off the floor
        at the longest. A world nobody watches pays nothing. `reset` restarts the watch when there is one."""
        elements = self.drive_elements()
        owner = np.full(self.model.ngeom, -1, dtype=int)
        for i, geoms in enumerate(elements.values()):
            owner[geoms] = i
        self._track = {"t0": float(self.data.time), "t": float(self.data.time), "names": list(elements), "owner": owner,
                       "floor": mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_GEOM, "floor"),
                       "peak": {"pitch": (0.0, float(self.data.time)), "roll": (0.0, float(self.data.time))},
                       "off_since": [None] * len(elements), "longest": [0.0] * len(elements)}

    def _sample_posture(self, contacts) -> None:
        tr, t = self._track, float(self.data.time)
        pitch, roll = self._tilt()
        for key, v in (("pitch", pitch), ("roll", roll)):
            if abs(v) > abs(tr["peak"][key][0]):
                tr["peak"][key] = (v, t)
        floor = tr["floor"]
        on_floor = (contacts.geom1 == floor) | (contacts.geom2 == floor)
        other = np.where(contacts.geom1 == floor, contacts.geom2, contacts.geom1)[on_floor]
        touching = set(int(i) for i in tr["owner"][other] if i >= 0)
        for i in range(len(tr["names"])):
            if i in touching:
                tr["off_since"][i] = None
            else:
                if tr["off_since"][i] is None:
                    tr["off_since"][i] = tr["t"]
                tr["longest"][i] = max(tr["longest"][i], t - tr["off_since"][i])
        tr["t"] = t

    def posture(self) -> dict:
        """The posture now and since the watch began (it begins at the first call): `{sim_time, since, pitch_deg, roll_deg, peak {pitch_deg, roll_deg, pitch_t, roll_t}, touching
        {element: bool}, off_floor_longest_s {element: s}}`. Angles in degrees (pitch positive nose down, roll positive left side up), times in simulated seconds, the longest lift-off counting
        one still going."""
        if self._track is None:
            self.track_posture()
        tr, t = self._track, float(self.data.time)
        pitch, roll = self._tilt()
        c = self.data.contact[:self.data.ncon]
        on_floor = (c.geom1 == tr["floor"]) | (c.geom2 == tr["floor"])
        other = np.where(c.geom1 == tr["floor"], c.geom2, c.geom1)[on_floor]
        touching = set(int(i) for i in tr["owner"][other] if i >= 0)
        longest = {n: round(max(tr["longest"][i], (t - tr["off_since"][i]) if tr["off_since"][i] is not None else 0.0), 4) for i, n in enumerate(tr["names"])}
        return {"sim_time": round(t, 4), "since": round(tr["t0"], 4), "pitch_deg": round(pitch, 3), "roll_deg": round(roll, 3),
                "peak": {"pitch_deg": round(tr["peak"]["pitch"][0], 3), "roll_deg": round(tr["peak"]["roll"][0], 3), "pitch_t": round(tr["peak"]["pitch"][1], 4),
                         "roll_t": round(tr["peak"]["roll"][1], 4)},
                "touching": {n: i in touching for i, n in enumerate(tr["names"])}, "off_floor_longest_s": longest}

    def static_posture(self) -> dict:
        """The combined centre of mass and the tipping lines, from the floor contacts as they are now (read it at rest, level): `{mass_kg, com_m [x, y, z] in the chassis's horizontal
        frame (x forward, y left, z over the floor), support_points, margins}`, the margins as outpost_mujoco.posture.tipping_margins gives them (front and side lines: the distance to
        the line and the tilt, atan(distance / height), at which the centre of mass passes over it). `margins` is None when the contacts enclose no area."""
        mujoco.mj_forward(self.model, self.data)
        com = self.data.subtree_com[1]
        x, y, yaw = self.pose()
        c, s = math.cos(yaw), math.sin(yaw)
        local = lambda px, py: ((px - x) * c + (py - y) * s, -(px - x) * s + (py - y) * c)      # noqa: E731
        floor = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
        pts = [local(*self.data.contact[i].pos[:2]) for i in range(self.data.ncon) if floor in (self.data.contact[i].geom1, self.data.contact[i].geom2)]
        cx, cy = local(float(com[0]), float(com[1]))
        return {"mass_kg": round(float(self.model.body_subtreemass[1]), 4), "com_m": [round(cx, 5), round(cy, 5), round(float(com[2]), 5)], "support_points": len(pts),
                "margins": posture.tipping_margins(pts, (cx, cy), float(com[2]))}

    def _place(self, start: tuple, z: float) -> None:
        x, y, yaw = start
        mujoco.mj_resetData(self.model, self.data)
        q = self._free_qpos
        self.data.qpos[q:q + 3] = (x, y, z)
        self.data.qpos[q + 3:q + 7] = (math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2))
        mujoco.mj_forward(self.model, self.data)

    def reset(self, start: tuple | None = None) -> None:
        """Back to the start pose, at rest on the floor, wheels at zero, motors told zero. Settled the moment it returns."""
        if start is not None:
            check_start(self._boxes, self.bounds, self.params, start)         # raises ValueError for a pose inside a box or outside the bounds
            self.start = start
        self._carried(True)
        self._place(self.start, self._rest_z)
        self._carry = 0.0
        self.contact = False
        if self._track is not None:
            self.track_posture()

    def _carried(self, on: bool) -> None:
        self.model.geom_contype[self._floor], self.model.geom_conaffinity[self._floor] = self._floor_bits if on else (0, 0)

    def _over_drop(self) -> bool:
        x, y = self.data.qpos[self._free_qpos:self._free_qpos + 2]
        return any(x0 < x < x1 and y0 < y < y1 for x0, x1, y0, y1 in self.drops)

    def pose(self) -> tuple:
        q = self._free_qpos
        w, x, y, z = self.data.qpos[q + 3:q + 7]
        return (float(self.data.qpos[q]), float(self.data.qpos[q + 1]), math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))

    def height(self) -> float:
        """The chassis's height above the floor it stands on, m (the free joint's z): below the profile's `evaluator.fall_z_m` it has fallen."""
        return float(self.data.qpos[self._free_qpos + 2])

    def tacho_deg(self, side: str) -> float:
        """The side's sprocket angle in the tacho's degrees (positive going forward): counts what the wheels turn, which slips on the floor."""
        if not self.params.drive:
            raise ValueError("this robot has no drive (its profile declares body.drive none): no tacho")
        return math.degrees(float(self.data.qpos[self._sprocket[side]])) * self._tacho_ratio

    def track_geometry(self) -> tuple:
        """(sprocket diameter, effective track width) in metres that read this model's own tachos back as its commanded motion, as
        the recorder takes for the belief of a sim run. The diameter is the wheel's, over the tacho ratio. The width is measured, not the
        wheel spacing: a skid-steer scrubs, so the width that turns the robot by what the tachos say is wider than its rows are apart
        (0.157 m against 0.14 m on the Shooterbot). It is measured once, on first use, by a turn on the spot on a bare floor in a copy of
        this world, so a change to the model's friction, mass or motor changes it with them. It is the protocol behind the profile's
        `localisation.odometry` of the simulated robots (`sim-measured`, RFC-0044 step 4a): nothing reads this at run time, the profile is the one
        home of the numbers and test_mj_odometry.py holds the two together."""
        if not self.params.drive:
            raise ValueError("this robot has no drive (its profile declares body.drive none): no track geometry")
        if self._geometry is None:
            diameter = 2.0 * self._radius / self._tacho_ratio
            self._geometry = (diameter, self._measure_track_width(math.pi * diameter / 360.0))
        return self._geometry

    def _measure_track_width(self, m_per_deg: float, power: int = 50, seconds: float = 3.0, dt: float = 0.02) -> float:
        """(right travel - left travel) / the yaw turned, from a turn on the spot each way (power each side, opposite ways), averaged.
        The yaw is summed step by step: a turn is more than half a circle."""
        bare = MjWorld([], None, self.params, (0.0, 0.0, 0.0), robot=self._robot)
        widths = []
        for sign in (1, -1):
            bare.reset()
            l0, r0, prev, yaw = bare.tacho_deg("left"), bare.tacho_deg("right"), 0.0, 0.0
            for _ in range(round(seconds / dt)):
                bare.step(-sign * power, sign * power, dt)
                now = bare.pose()[2]
                yaw += math.remainder(now - prev, math.tau)
                prev = now
            widths.append((bare.tacho_deg("right") - r0 - (bare.tacho_deg("left") - l0)) * m_per_deg / yaw)
        return sum(widths) / len(widths)

    def step(self, left: int, right: int, dt: float) -> None:
        """Advance dt seconds on track powers (-100..100, forward as the robot sees it), in MuJoCo's own steps."""
        for side, power in zip(SIDES, (left, right)) if self.params.drive else ():
            self.data.ctrl[self._rows[side]] = max(-100.0, min(100.0, power)) / 100.0 * self._rad_s_at_100
        self._carry += dt
        n = int(self._carry / self.model.opt.timestep + 1e-6)      # 2 ns of slack: the same time in other pieces is the same steps, whatever the pieces' rounding (at 1e-9 it was not)
        self._carry -= n * self.model.opt.timestep
        # touching at any physics step of this one: a robot pushed against a wall hops by a millimetre and would flicker if only the last were read
        self.contact = False
        for _ in range(n):
            if self.drops and self._over_drop():
                self._carried(False)      # its middle is over the hole: it falls, and stays fallen until a reset
            mujoco.mj_step(self.model, self.data)
            c = self.data.contact[:self.data.ncon]
            self.contact = self.contact or bool(np.isin(c.geom1, self._box_geoms).any() or np.isin(c.geom2, self._box_geoms).any())
            if self._track is not None:
                self._sample_posture(c)

    def range_cm(self) -> int:
        """What the ultrasonic reads from the current pose: the nearest echo across the cone, in whole resolution steps."""
        p = self.params
        mujoco.mj_forward(self.model, self.data)
        best = p.us_max_cm / 100.0
        for d in self.data.sensordata[:self.model.nsensor]:
            if 0.0 <= d < best:                  # a ray that hits nothing reads -1
                best = float(d)
        steps = round(best * 100.0 / p.us_resolution_cm)
        return min(p.us_max_cm, int(steps * p.us_resolution_cm))

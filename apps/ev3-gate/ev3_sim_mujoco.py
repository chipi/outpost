"""The EV3 gate's hardware on MuJoCo (LEGO-V1 step 2, RFC-0037): FakeHardware's interface (set_duty, brake, read) over outpost_mujoco's MjWorld on
robots/ev3-base/robot.xml, so ev3_sim.py runs the gate's own rules (the 0.6 s deadman, the 15 cm forward stop) on a robot
with physics. Workstation only: it imports outpost_mujoco and mujoco, which are in nxt-web's venv (`uv sync --extra mujoco`), and ev3_gate.py
never imports this module (ev3_sim.py does), so the brick's file stays Python 3.5 standard library.

The clock: the world advances in real time, lazily. Each call (the gate's watchdog reads every 50 ms) first steps the world up to now on the
powers the motors had until now, then applies the call. A stalled process lags in sim time (at most MAX_STEP_S is made up in one go).
On a stepped clock (ev3_sim.py --clock, RFC-0062) "now" is that clock's, which waits for everyone, so nothing is ever lost.

What is read, and what it is not:
- positions: the wheel joints' degrees, positive going forward (the tacho's degrees: the wheel sits on the motor's shaft).
  The gate's `joints` are the same angles in radians (ev3_gate.py).
- speeds: the wheel joints' angular speed in degrees per second, positive going forward, as the tacho's `speed` is (counts per second on a
  360-count motor).
- gyro: the chassis yaw, accumulated (no wrap) from zero at start and at reset, in degrees and degrees per second, CLOCKWISE POSITIVE as
  ev3dev's gyro is believed to be (not verified on a brick), so a counter-clockwise turn (the world's positive yaw) reads negative. No drift
  and no noise: a real gyro has both.
- range_cm: the range site's ray fan (MjWorld.range_cm), whole centimetres; the profile's full scale (the world's us_max_cm: 255 for the ultrasonic, 70 for the
  infrared, whose IR-PROX reads 100 percent there) is nothing in range, None, as Ev3devHardware reads it (ev3_gate.py: 255 cm, 100 percent).
- battery: BATTERY_MV, a fixed value. SIMULATED: nothing drains it.
- sim_render (a robot whose profile declares a depth camera, RFC-0039's revision of 2026-12-25): the camera's RGB and depth at this instant, on the truth protocol like sim_truth
  and never on the gate's port. The body takes the lock and advances the world first, so the pose and the image are one instant; one thread owns the GL context (a
  context belongs to the thread that made it, and the truth server runs a thread per request). RGB and depth only: no overlay, and no segmentation (that is for tests).
Every number of the physics is the model's assumption (robots/ev3-base/robot.xml's header), not the brick's."""

import atexit
import base64
import math
import queue
import threading
from pathlib import Path

from outpost_mujoco.mj_world import MjWorld
from outpost_mujoco.world import WorldParams
from runfile import clock as run_clock
from runfile import depthcamera
from runfile.clock import time
from runfile.profile import load_profile

BATTERY_MV = 7400               # SIMULATED, a fixed value: six AA cells, fresh
MAX_STEP_S = 0.25
CHUNK_S = 0.02
# A power that falls (a brake, a lower command, a reversal) falls at most this fast, in power units per second: the motors' stop is not
# instant. ASSUMED, not measured on the brick: the model's own stop, the wheels held at zero speed at the 0.4 N.m stall torque, stops from
# 0.25 m/s in 2.4 cm and pitches the robot 20 degrees onto its nose (the ultrasonic then reads the floor, 7 cm ahead, and the gate's forward stop
# holds it there); at 250 per second a stop from full power takes 0.4 s and 9.5 cm, level (measured on the model, pitch under 2 degrees).
BRAKE_SLEW_PER_S = 250.0


def _slewed(applied, target, dt):
    if target * applied >= 0 and abs(target) >= abs(applied):          # speeding up, or the same: at once
        return float(target)
    step = BRAKE_SLEW_PER_S * dt
    return max(applied - step, float(target)) if target < applied else min(applied + step, float(target))


def range_port(profile):
    """The port the profile's one range sensor is on (a string), or None when the profile is not given or names none."""
    ranges = [] if profile is None else [s for s in (profile.get("sensors") or {}).values() if isinstance(s, dict) and s.get("kind") == "range"]
    port = ranges[0].get("port") if len(ranges) == 1 else None
    return str(port) if port is not None else None


class NoCamera(Exception):
    """The robot's profile declares no depth camera: sim_render has nothing to render."""


class RenderFailed(Exception):
    """A render that did not give a frame: it timed out, the thread hung too often or is closed, or the renderer raised. The truth port says `render_failed`."""


RENDER_TIMEOUT_S = 10.0       # chosen: a 640 by 480 render takes about 15 ms; a render that has not answered in this long is stalled (a GL driver that hangs), and its caller is told so
RENDER_GAP_S = 0.1            # chosen: at most 10 renders a second, whoever asks, so a client that asks in a loop cannot keep the process busy against the 0.6 s deadman's watchdog
# No near plane is tuned: MuJoCo renders into a reverse-Z float buffer and converts to metres with the model's own near and far in 64 bits, so the depth is exact to float precision at any range the
# camera has; a camera `near` that differs from the model's makes that conversion wrong (the depth comes out 5 times too small at 5 cm against 1 cm), as the first review's fix found.



MAX_REBUILDS = 3              # chosen: a GL driver that hangs this many times is not going to recover; the gate says so and waits to be restarted


class RenderThread(object):
    """The one thread that owns the offscreen GL context: `make()` builds the renderer in it, on the thread's first job, and every render runs in it. A caller waits for its result, at most
    `timeout` seconds from the moment it put the job: the thread is not the caller's to wait on for ever (the gate's lock is not held while it renders, and a GL driver that stalls must not
    stall a request thread either). **A job that times out abandons its thread**: it is a daemon, stuck in the driver, with its context leaked, and is told to end when it ever returns; the
    next call starts a fresh thread, which makes its own renderer. After MAX_REBUILDS such abandonments every call is RenderFailed with "restart the gate". A thread that died is rebuilt
    too; `close` fails the jobs still queued."""

    def __init__(self, make):
        self._make = make
        self._jobs = queue.Queue()
        self._thread = None
        self._guard = threading.Lock()
        self._abandoned = 0
        self._closed = False

    def _run(self, jobs):
        renderer = None
        while True:
            job = jobs.get()
            if job is None:
                break
            fn, done, box, timeout = job
            try:
                if renderer is None:
                    renderer = self._make()
                box["result"] = fn(renderer)
            except BaseException as exc:         # handed to the caller, which raises it in its own thread
                box["error"] = exc
            done.set()
        if renderer is not None:
            try:
                renderer.close()
            except Exception:
                pass

    def call(self, fn, timeout=RENDER_TIMEOUT_S):
        """fn(renderer)'s result, run in the render thread; RenderFailed when it did not answer in `timeout` s (its thread is then abandoned and the next call has a new one), when the
        thread has been abandoned more than MAX_REBUILDS times ("restart the gate"), when the thread is closed or when the job raised."""
        with self._guard:
            if self._closed:
                raise RenderFailed("the render thread is closed")
            if self._abandoned > MAX_REBUILDS:
                raise RenderFailed("the render thread hung {} times: restart the gate".format(self._abandoned))
            if self._thread is None or not self._thread.is_alive():
                self._jobs = queue.Queue()
                self._thread = threading.Thread(target=self._run, args=(self._jobs,), name="render", daemon=True)
                self._thread.start()
            jobs = self._jobs
        done, box = threading.Event(), {}
        jobs.put((fn, done, box, timeout))
        if not done.wait(timeout):
            with self._guard:
                if self._jobs is jobs and self._thread is not None:          # the first caller to time out on this thread abandons it; the others' jobs are on a thread already left
                    self._abandoned += 1
                    self._thread = None
                    jobs.put(None)                                           # it ends when it ever comes back from the driver
            raise RenderFailed("the render did not answer in {:g} s".format(timeout))
        if "error" in box:
            exc = box["error"]
            if isinstance(exc, RenderFailed):
                raise exc
            raise RenderFailed("{}: {}".format(type(exc).__name__, exc))
        return box["result"]

    def close(self):
        """Stop the thread, and fail every job still waiting for it (its caller gets RenderFailed, not a wait that never ends)."""
        with self._guard:
            self._closed = True
            jobs, thread = self._jobs, self._thread
            self._thread = None
        self._fail_queued(jobs)
        if thread is not None:
            jobs.put(None)
            thread.join(0.5)
        self._fail_queued(jobs)

    @staticmethod
    def _fail_queued(jobs):
        while True:
            try:
                job = jobs.get_nowait()
            except queue.Empty:
                return
            if job is not None:
                job[2]["error"] = RenderFailed("the render thread is closed")
                job[1].set()


class MujocoHardware(object):
    """The brick's motors and sensors as the gate reads them, from a MjWorld."""

    fake = False
    simulated = True
    engine = "mujoco"
    NoCamera = NoCamera
    RenderFailed = RenderFailed

    def __init__(self, robot_xml, scene=None, start=(0.0, 0.0, 0.0), clock=None, params=None, us_port=None):
        robot_xml = Path(robot_xml)
        self.clock = clock or (lambda: time.monotonic())        # asked each time: a stepped run's clock (RFC-0062) is in use by then
        self.lock = threading.RLock()
        # the world's cone, range and body are the robot's profile's, in the simulator's variant (RFC-0044 step 4d); the profile beside the model when none is given
        profile = load_profile(robot_xml.parent / "profile.json", "sim") if params is None else None
        params = params or WorldParams.from_profile(profile)
        self.us_port = us_port if us_port is not None else range_port(profile)       # the port the profile names for the range sensor: where `sensors` puts the simulated ultrasonic
        if scene:
            self.world = MjWorld.from_scene(scene, params, tuple(start), robot=robot_xml)
        else:
            self.world = MjWorld([], None, params, tuple(start), robot=robot_xml)
        self.has_gyro, self.has_range = True, True
        noise = params.gyro_noise or {}
        self._drift, self._cw_under = math.radians(noise.get("drift_deg_s", 0.0)), noise.get("cw_under", 0.0)
        self.ports = ["B", "C"]
        self.drive = params.drive          # False when the profile declares body.drive none (the bench rig): no wheels, no tachos, and the gate refuses `robot.move` (`no_drive`)
        self._wheel_dof = [int(self.world.model.jnt_dofadr[self.world.drive_joint(side)]) for side in ("left", "right")] if self.drive else []
        self.duty = [0, 0]
        self.braked = 0
        self.start = tuple(start)
        self._dof = self.world.model.jnt_dofadr[self.world._jid("chassis_free")]
        self._render = None
        cam = params.depth_camera
        if cam is not None:
            # the renderer reads a copy of the world's state, taken under the lock and drawn outside it: a GL driver that stalls then holds nothing the drive, the brake and the deadman need
            import mujoco
            from outpost_mujoco.render import OffscreenRenderer
            model, size = self.world.model, (int(cam["width_px"]), int(cam["height_px"]))
            self._render = RenderThread(lambda: OffscreenRenderer(model, size[0], size[1], mujoco.MjData(model)))
            atexit.register(self._render.close)
        self._render_gate = threading.Lock()            # one render at a time: the gap below is between their starts
        self._last_render = float("-inf")
        self.reset(self.start)

    def reset(self, start=None):
        """Back to a start pose at rest: wheels at zero, the gyro at zero, the motors told zero."""
        with self.lock:
            self.world.reset(None if start is None else tuple(start))
            self.duty = [0, 0]
            self.applied = [0.0, 0.0]
            self._yaw = self.world.pose()[2]
            self._turned = 0.0              # the yaw turned since, radians, counter-clockwise positive, not wrapped
            self._at = self.clock()

    def _advance(self):
        now = self.clock()
        dt = min(now - self._at, MAX_STEP_S)
        self._at = now
        while dt > 1e-9:
            h = min(dt, CHUNK_S)
            dt -= h
            self.applied = [_slewed(a, t, h) for a, t in zip(self.applied, self.duty)]
            self.world.step(self.applied[0], self.applied[1], h)
            yaw = self.world.pose()[2]
            self._turned += self._as_read(math.atan2(math.sin(yaw - self._yaw), math.cos(yaw - self._yaw)), h)
            self._yaw = yaw

    def _as_read(self, turn, s):
        """A turn (radians, counter-clockwise positive) of `s` seconds as the gyro has it: exact, or off by the profile's `noise`."""
        return turn * (1.0 - self._cw_under if turn < 0 else 1.0) - self._drift * s

    def set_duty(self, left, right):
        if not self.drive:
            raise RuntimeError("this robot has no drive: its profile declares body.drive none")
        with self.lock:
            self._advance()
            self.duty = [left, right]

    def brake(self):
        with self.lock:
            self._advance()
            self.duty = [0, 0]
            self.braked += 1

    def read(self):
        with self.lock:
            self._advance()
            cm = self.world.range_cm()
            nothing = cm >= self.world.params.us_max_cm
            sensors = {self.us_port: {"kind": "ultrasonic", "unit": "cm", "value": None if nothing else float(cm)}} if self.us_port else {}
            rate = self._as_read(float(self.world.data.qvel[self._dof + 5]), 1.0)           # the body's z rate: the yaw rate, the model being level to a degree
            gyro = {"angle": -math.degrees(self._turned), "rate": -math.degrees(rate)}    # once: the mutation tests change this text and need it to be one place
            if not self.drive:
                return {"positions": None, "speeds": None, "gyro": gyro,
                        "range_cm": None if nothing else float(cm), "has_range": True, "sensors": sensors, "battery_mv": BATTERY_MV}
            speeds = [round(math.degrees(float(self.world.data.qvel[d])) * self.world._tacho_ratio, 1) for d in self._wheel_dof]
            return {"positions": [int(round(self.world.tacho_deg("left"))), int(round(self.world.tacho_deg("right")))], "speeds": speeds,
                    "gyro": gyro,
                    "range_cm": None if nothing else float(cm), "has_range": True, "sensors": sensors, "battery_mv": BATTERY_MV}

    def sim_truth(self):
        """The chassis pose now, its height `z` and the world's own time (`sim_time`, seconds: what a stall lost is missing from it), from the world itself: read-only, no command, no lease."""
        with self.lock:
            self._advance()
            return {"wall_ns": time.time_ns(), "pose": [round(v, 5) for v in self.world.pose()], "z": round(self.world.height(), 5), "sim_time": round(float(self.world.data.time), 4)}

    def sim_render(self):
        """The depth camera's RGB and depth now, with the chassis pose of the same instant: `{wall_ns, pose, z, width, height, rgb, depth, camera}`. `rgb` is the base64 of the
        uint8 pixels (height rows of width x 3, row-major) and `depth` the base64 of the little-endian float32 metres along the optical axis (0 where nothing is in range or in front
        of the far plane); `camera` is the camera's `pos` and `rot` in the world (columns x right, y down, z forward), a test's check against the analytic floor. NoCamera for a robot whose
        profile declares no depth camera; RenderFailed when the render did not come. The world is advanced and copied under the same lock as sim_truth (`_advance()` first, `wall_ns` stamped
        inside it), so the pose and the image are one instant; the lock is let go before the drawing, which runs in one thread of its own under a timeout: a stalled GL driver fails this
        request (and its thread is abandoned for a new one), and the drive, the brake and the deadman never wait for it. Renders start at least RENDER_GAP_S apart."""
        if self._render is None:
            raise NoCamera("no_camera")
        import mujoco
        from outpost_mujoco.render import Camera
        k = depthcamera.intrinsics(self.world.params.depth_camera)
        with self._render_gate:
            wait = self._last_render + RENDER_GAP_S - self.clock()
            if wait > 0 and not run_clock.stepped():      # the gap keeps the process free for the deadman, which on a stepped clock waits for it
                time.sleep(wait)
            with self.lock:
                self._advance()
                pos, rot = self.world.site_pose("camera")
                snap = mujoco.MjData(self.world.model)            # this job's own copy of the world's state: a thread hung on an earlier job never shares one with it
                mujoco.mj_copyData(snap, self.world.model, self.world.data)
                wall_ns, pose, z = time.time_ns(), [round(v, 5) for v in self.world.pose()], round(self.world.height(), 5)
            camera = Camera(k["width"], k["height"], k["vfov_deg"], tuple(float(v) for v in pos), tuple(tuple(float(v) for v in row) for row in rot))
            self._last_render = self.clock()
            def draw(renderer):
                renderer.data = snap
                return renderer.render(camera)

            rgb, depth = self._render.call(draw, RENDER_TIMEOUT_S)
        return {"wall_ns": wall_ns, "pose": pose, "z": z, "width": k["width"], "height": k["height"],
                "rgb": base64.b64encode(rgb.tobytes()).decode("ascii"), "depth": base64.b64encode(depth.astype("<f4").tobytes()).decode("ascii"),
                "camera": {"pos": list(camera.pos), "rot": [list(row) for row in camera.rot]}}

    def sim_posture(self):
        """The chassis's posture, for RFC-0039's payload check (R7): `{wall_ns, pose, sim_time, z, pitch_deg, roll_deg, peak {...}, touching {drive element: bool}, off_floor_longest_s {...},
        static {mass_kg, com_m, support_points, margins}}`, from the world itself, read-only, no command, no lease, under the same lock after `_advance()` as sim_truth. The watch of the
        peaks and of the lift-offs begins at the first read and again at every reset; the static margins are the centre of mass and the tipping lines at the contacts of this instant
        (read them at rest). On the truth port, never the gate's: a posture is the simulator's truth."""
        with self.lock:
            self._advance()
            import mujoco
            return {"wall_ns": time.time_ns(), "pose": [round(v, 5) for v in self.world.pose()], "z": round(self.world.height(), 5), "mujoco_version": mujoco.__version__, **self.world.posture(),
                    "static": self.world.static_posture()}

    def sim_geometry(self):
        """(sprocket diameter, effective track width) in metres that read this model's tachos back as its motion: what a recording's
        odometry needs. Measured by MjWorld on first use (a few seconds), so it is asked of a gate that is not driving."""
        with self.lock:
            d, w = self.world.track_geometry()
            self._at = self.clock()             # the measurement took wall time that is not this world's
            return {"sprocket_diameter_m": d, "track_width_m": w}

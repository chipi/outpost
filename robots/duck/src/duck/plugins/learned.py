"""The duck's learned local controller `learned@<sha8>` (RFC-0025 section 3.7, R3): an ONNX policy that adds a residual to the follower's
command, in the simulator only for now (R8 decides the real duck).

The model is NVIDIA's navigation actor as the research read it (docs/wip/RESEARCH-R1-R2.md, section 1): one float input (1, 1343), one
output (1, 3), three residuals in [-1, 1] for forward, lateral and yaw. The 1343 are built from what the navigator holds (`observation`),
and the residual is applied the way `microduck-nav`'s `residual_action.py` does (itself NVIDIA's `MicroDuckWalkingAction.process_actions`
and `command_from_action`): limits (0.35, 0.12, 0.75), translation never faster than requested, slew, a zero request or a stale frame
gives zero. That logic is ported here, not imported. A non-finite input or output gives the brake: NVIDIA's guard warns on a far-off
input only and misses an infinite one (R1/C4).

The observation is checked slot by slot against what `microduck-nav` trains on (docs/wip/RESEARCH-R4-OBS-PARITY.md) and, for five
constructed states, against the vectors its own observation functions build (tests/fixtures/obs_parity.json, in test_local_controller.py).
What cannot match is listed there: the model is queried every navigator tick (0.1 s), not every 0.02 s control step, and the duck's
command has no lateral part unless the `lateral` option is on (then the residual's sideways reaches the walker and the observation's applied lateral is the one sent); with `floor` on, a model forward command between 0 and the walker's slowest speed is sent as that speed, and the model goes on from its own.

Two deployment differences from training, both on purpose (docs/wip/HANDOVER-TRAINING-2026-11-26.md, "What R5 found"): the policy's depth
drops the floor returns training's sensor impairment drops (`far_floor`; the navigator's own planner, guards and map keep the full frame),
and a pure pivot request (vx 0, yaw at or over the profile's stand_turn.min_rad_s) passes to the walker as rules@1 would send it, the
model not asked, since the residual's yaw limit is under the walker's turn floor; with `pivot` on, the turn's hold (vx 0 or less, a turn
asked: the simulator's -0.06 m/s at 0.8 rad/s after the kick) passes as well, as rules@1 sends it. A tick says which it did (`decision`).

The model's numbers (the residual's limits, slew, age and lateral ratio, the floor depth, the default pose, the rate) come from its record
`<sha256>.onnx.json` (RFC-0044 section 4.3, `runfile.modelrecord`, which `outpost-runner model import` writes beside it in the installation's models
folder); a model with no record, or a record missing a field, is refused. The model runs only when the profile names it by its sha256, and its
options (`lateral`, `floor`, `pivot`) are the profile's `models.local_controller.options` (RFC-0044 step 6b: no command line sets them).
"""

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import onnxruntime as ort

from navcore.follow import Twist
from runfile import modelrecord
from duck.joints import JOINTS
from duck.plugins.tof8x8 import Tof8x8, rotate

OBS_DIM, ACTION_DIM = 1343, 3
HISTORY, ZONES = 10, 64
MIN_RANGE_M, MAX_RANGE_M = 0.12, 4.0       # a return outside it is invalid, evaluated on the optical-axis depth (microduck-nav observations.py)
EMPTY_AGE_S = 1.0                          # a tick with no frame: empty, aged 1 s, as at a training reset
OBS_LAYOUT = "nav-1343-v1"                 # microduck-nav's nav_export.OBS_LAYOUT: the slot order observation() builds
BRAKE = (-1.0, 0.0, 0.0)
NAV_JOINTS = tuple(n for n in JOINTS if n != "mouth")



def _number(raw: dict, key: str, where: str, minimum: float, strict: bool) -> float:
    try:
        value = float(raw[key])
    except KeyError:
        raise ValueError(f"{where}: {key} is missing (it needs policy_step_s and lateral_limit)") from None
    except (TypeError, ValueError):
        raise ValueError(f"{where}: {key} {raw[key]!r} is not a number") from None
    if not math.isfinite(value) or value < minimum or (strict and value == minimum):
        raise ValueError(f"{where}: {key} {raw[key]!r} is out of range (must be {'above' if strict else 'at least'} {minimum})")
    return value


def model_spec(path: Path, metadata: dict, record: dict | None) -> dict:
    """What the model was trained at: its task, policy step (s, the history's spacing) and lateral limit (m/s), from its record. The ONNX
    metadata, when it has the same keys, must agree with it. A model with no record is refused, never guessed: run at a rate it did not
    train at, it reads a history of the wrong length."""
    if record is None:
        raise ValueError(f"{path}: the model has no record {path.name}.json (RFC-0044 section 4.3): `outpost-runner model import` writes it "
                         f"into the installation's models folder, with the rate the model was trained at")
    for key in ("policy_step_s", "lateral_limit"):
        if key in metadata and _number(metadata, key, f"{path} ONNX metadata", 0.0, key == "policy_step_s") != record[key]:
            raise ValueError(f"{path}: the ONNX metadata says {key} {metadata[key]!r}, its record says {record[key]!r}: one of them is another model's")
    if record["obs_layout"] != OBS_LAYOUT:
        raise ValueError(f"{path} record: obs_layout {record['obs_layout']!r}, this controller builds {OBS_LAYOUT!r}")
    return {"task": record["task"], "policy_step_s": record["policy_step_s"], "lateral_limit": record["lateral_limit"], "obs_layout": record["obs_layout"],
            "source": "record"}


def find(folder, sha256: str) -> Path:
    """The model file the profile names, in the installation's models folder: `<sha256>.onnx` (RFC-0044 section 4.3). Named by checksum, never by a path."""
    path = modelrecord.model_path(folder, sha256)
    if not path.is_file():
        raise ValueError(f"{path}: the profile names model {sha256[:8]}... and the models folder {folder} has no {sha256}.onnx "
                         f"(`outpost-runner model import` puts a model there)")
    return path


LAYER = "local_controller"


def declaration(path: Path, metadata: dict, sha256: str) -> dict:
    """The robot and layer the model was trained for (ADR-0028 decision 3), from its ONNX metadata or else its sidecar `<model>.onnx.json`;
    neither is refused, never guessed. A sidecar that names a sha256 must name this file's: one that differs vouches for another model."""
    sidecar = Path(str(path) + ".json")
    side = {}
    if sidecar.is_file():
        try:
            side = json.loads(sidecar.read_text())
        except ValueError as exc:
            raise ValueError(f"sidecar {sidecar}: not JSON ({exc})") from None
        if not isinstance(side, dict):
            raise ValueError(f"sidecar {sidecar}: a JSON object expected")
        if "sha256" in side and side["sha256"] != sha256:
            raise ValueError(f"sidecar {sidecar} names sha256 {str(side['sha256'])[:8]}..., the file is {sha256[:8]}...: the model was "
                             f"replaced under its sidecar")
    robot, layer = metadata.get("robot") or side.get("robot"), metadata.get("layer") or side.get("layer")
    if not (robot and layer):
        raise ValueError(f"{path}: the model does not declare its robot and layer (ADR-0028 decision 3): neither its ONNX metadata nor "
                         f"a sidecar {sidecar} names them; write the sidecar with `outpost-runner model declare --robot duck {path}`")
    return {"robot": robot, "layer": layer, "source": "metadata" if metadata.get("robot") and metadata.get("layer") else "sidecar"}


def check_model(profile, sha256: str, declared: dict, path: Path) -> None:
    """The model is this robot's and this layer's, and the one the profile names (ADR-0028 decisions 2 and 3): a profile that names none
    runs no model (a candidate is a stored profile version that names it, `outpost-runner profile candidate`)."""
    robot = profile.data.get("id")
    if declared["robot"] != robot or declared["layer"] != LAYER:
        raise ValueError(f"{path}: the model declares robot {declared['robot']!r} and layer {declared['layer']!r} ({declared['source']}); "
                         f"this is the {robot!r} robot's {LAYER} layer")
    expected = profile.get("models.local_controller.sha256")
    if not expected:
        raise ValueError(f"{path}: the profile names {profile.plugins.data.get('local_controller', 'rules@1')}, no model: a learned controller runs "
                         f"only the model its profile names by sha256")
    if sha256 != expected:
        raise ValueError(f"{path}: sha256 {sha256[:8]}..., the profile names {profile.plugins.data.get('local_controller')} "
                         f"({expected[:8]}...): loading refuses another model")


def brake_action() -> np.ndarray:
    return np.array(BRAKE)


class ResidualCommand:
    """Velocity command = request + residual, bounded, never faster than the request, slew-limited; a zero request, no frame or a frame
    older than `max_age` gives zero at once, past the slew. `previous` is the command sent last tick."""

    def __init__(self, dt: float, limits, slew, max_age: float, max_lateral_ratio: float):
        self.dt, self.max_age, self.max_lateral_ratio = dt, max_age, max_lateral_ratio
        self.limits, self.slew = np.array(limits, dtype=float), np.array(slew, dtype=float)
        self.previous = np.zeros(3)

    def reset(self) -> None:
        self.previous[:] = 0.0

    def process(self, requested, action, have_frame: bool, frame_age: float) -> np.ndarray:
        requested = np.asarray(requested, dtype=float)
        cmd = requested + np.clip(np.asarray(action, dtype=float), -1.0, 1.0) * self.limits
        cmd[0] = np.clip(cmd[0], 0.0, self.limits[0])
        cmd[1] = np.clip(cmd[1], -self.limits[1], self.limits[1])
        cmd[2] = np.clip(cmd[2], -self.limits[2], self.limits[2])
        cmd[:2] *= min(np.linalg.norm(requested[:2]) / max(np.linalg.norm(cmd[:2]), 1e-6), 1.0)
        step = self.slew * self.dt
        cmd = self.previous + np.clip(cmd - self.previous, -step, step)
        lateral = cmd[0] * self.max_lateral_ratio
        cmd[1] = max(min(cmd[1], lateral), -lateral)
        if not requested.any() or not have_frame or frame_age > self.max_age:
            cmd = np.zeros(3)
        self.previous = cmd.copy()
        return cmd


def _numbers(values, n: int, what: str) -> np.ndarray:
    a = np.asarray(values, dtype=float).reshape(-1)
    if a.shape != (n,):
        raise ValueError(f"{what}: {n} numbers expected, got {a.shape[0]}")
    if not np.isfinite(a).all():
        raise ValueError(f"{what}: not finite")
    return a


def axial_factors(tof) -> np.ndarray:
    """What a reading (m) is multiplied by to be the depth along the optical axis, which is what the model trained on: each zone's
    beam x component for a sensor that reads along the beam (the simulator's), 1 for one that already reads along the axis."""
    if tof.range_kind == "axial":
        return np.ones(ZONES)
    return np.array([b[0] for b in tof.beams])


def far_floor(depth: np.ndarray, floor: np.ndarray, validity_m: float) -> np.ndarray:
    """Which zones training's floor-validity impairment drops: a floor return (`floor`) at or past `validity_m` (the record's `floor_validity_m`) of optical-axis depth.
    A return that is not the floor, however far, is never dropped by it (impairments.py:113, `torch.where(floor_hit, floor_dropout, p)`)."""
    return np.asarray(floor, dtype=bool) & (np.asarray(depth, dtype=float) >= validity_m)


def floor_zones(tof, frame: dict, body: dict) -> np.ndarray:
    """Which zones of `frame` read the floor, by the navigator's own test (Tof8x8.depth_points: the return's height above the floor under the
    sensor's pose in `body` is under floor_margin_m + floor_margin_per_m x range, and not below the floor by extra_m). Training knows it
    exactly (the ray's hit at world z 0, impairments.py:99-101); the navigator can only estimate it, and a thing under that margin high reads as floor."""
    try:
        height, q = tof.sensor_pose(body)
    except (KeyError, TypeError, IndexError):
        raise ValueError("body: the sensor's pose is missing (odom position and the tof frame), so the floor returns cannot be told from the rest") from None
    mm = _numbers(frame["distance_mm"], ZONES, "frame distance_mm")
    out = np.zeros(ZONES, dtype=bool)
    for i, beam in enumerate(tof.beams):
        if mm[i] <= 0:
            continue
        r = tof.along_beam(mm[i], beam)
        d = rotate(q, beam)
        h = math.hypot(r * d[0], r * d[1])
        out[i] = -tof.extra_m <= height + r * d[2] < tof.floor_margin_m + tof.floor_margin_per_m * h
    return out


def _tick(frame: dict, valid: set, axial: np.ndarray, floor, validity_m: float) -> np.ndarray:
    """One frame as the model reads it: 64 depths along the optical axis in metres, then 64 valid flags; an invalid return is 0 (a
    missing return is not free space, so its flag says so). `floor` (frame -> 64 bools, see floor_zones) turns on training's floor-validity
    impairment: the floor returns it drops are invalid, as in training."""
    mm = _numbers(frame["distance_mm"], ZONES, "frame distance_mm")
    status = np.asarray(frame["status"]).reshape(-1)
    if status.shape != (ZONES,):
        raise ValueError(f"frame status: {ZONES} numbers expected, got {status.shape[0]}")
    metres = (mm / 1000.0 * axial).astype(np.float32).astype(float)       # training evaluates its bounds in float32: 4.0 m must stay 4.0 m
    ok = np.isin(status, list(valid)) & (metres >= MIN_RANGE_M) & (metres <= MAX_RANGE_M)
    if floor is not None:
        ok &= ~far_floor(metres, floor(frame), validity_m)
    return np.concatenate((np.where(ok, metres, 0.0), ok.astype(float)))


def observation(requested, ranges: list, body: dict, applied, valid: set, step_s: float, previous_action, joint_velocity,
                axial, floor, default, floor_validity_m: float) -> np.ndarray:
    """microduck-nav's 1343 inputs: gyro 3, projected gravity 3, joint positions less the default 14, joint velocities 14 (the caller's,
    one tick late), previous action 3, requested velocity 3, zeros 10 (head and body pose commands), applied command 3, ten steps of
    64 depths and 64 flags oldest first, ten frame ages. `step_s` spaces the ten steps: the model's control step, not the navigator's
    tick. `default` (the 14 joints' pose) and `floor_validity_m` are the model's record's. `axial` (64 factors, see axial_factors) turns a sensor's readings into optical-axis depths; None for one that reads so. `floor` (frame -> 64 bools) drops the floor returns past training's validity range (_tick); None keeps every return. Raises
    ValueError for an input that is not finite or not as long as it must be."""
    axial = np.ones(ZONES) if axial is None else axial
    imu = body["imu"]
    gyro, quat = _numbers(imu["gyro"], 3, "gyro"), _numbers(imu["quat"], 4, "quat")
    joints = _numbers(body["joints"], len(JOINTS), "joints")
    keep = [i for i, n in enumerate(JOINTS) if n != "mouth"]
    gravity = rotate((quat[0], -quat[1], -quat[2], -quat[3]), (0.0, 0.0, -1.0))
    req = _numbers([requested.vx, 0.0, requested.vyaw], 3, "requested")
    app = _numbers([applied.vx, getattr(applied, "vy", 0.0), applied.vyaw], 3, "applied")
    ages = np.array([float(a) for _, a in ranges])
    if not np.isfinite(ages).all():
        raise ValueError("frame age: not finite")
    obs = np.zeros(OBS_DIM, dtype=np.float32)
    obs[0:3], obs[3:6] = gyro, gravity
    obs[6:20] = joints[keep] - default
    obs[20:34] = joint_velocity
    obs[34:37], obs[37:40], obs[50:53] = previous_action, req, app
    for k in range(HISTORY):
        slot = HISTORY - 1 - k
        offset = k * step_s
        fresh = [(a, f) for f, a in ranges if a >= offset - 1e-9]
        if fresh:
            age, frame = min(fresh, key=lambda c: c[0])
            obs[53 + slot * 128:53 + (slot + 1) * 128] = _tick(frame, valid, axial, floor, floor_validity_m)
            obs[1333 + slot] = age - offset
        else:
            obs[1333 + slot] = EMPTY_AGE_S
    return obs


class Learned:
    name = "learned"
    version = 1

    def __init__(self, profile, model, tick_s: float = 0.1):
        """`model`: the file the profile names by sha256 (`find` in the installation's models folder), its record beside it. The profile's
        `models.local_controller.options` turn `lateral`, `floor` and `pivot` on."""
        if profile.variant != "sim":
            raise ValueError(f"the learned local controller is the simulator's for now: the {profile.variant!r} robot refuses it (RFC-0025 R8)")
        self.path = Path(model).expanduser()
        data = self.path.read_bytes()
        self.sha256 = hashlib.sha256(data).hexdigest()
        options = profile.get("models.local_controller.options") or {}
        self.lateral, self.floor, self.pivot = (bool(options.get(name)) for name in ("lateral", "floor", "pivot"))
        self.ident = f"learned@{self.sha256[:8]}" + ("-lateral" if self.lateral else "") + ("-floor" if self.floor else "") + ("-pivot" if self.pivot else "")
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        opts.intra_op_num_threads = 1
        self.session = ort.InferenceSession(data, sess_options=opts, providers=["CPUExecutionProvider"])
        ins, outs = self.session.get_inputs(), self.session.get_outputs()
        if len(ins) != 1 or ins[0].shape[-1] != OBS_DIM:
            raise ValueError(f"{self.path}: the model must take one input {OBS_DIM} wide, it has {[(i.name, i.shape) for i in ins]}")
        if len(outs) != 1 or outs[0].shape[-1] != ACTION_DIM:
            raise ValueError(f"{self.path}: the model must give one output {ACTION_DIM} wide, it has {[(o.name, o.shape) for o in outs]}")
        self.input, self.output = ins[0], outs[0]
        metadata = self.session.get_modelmeta().custom_metadata_map
        sidecar = Path(str(self.path) + ".json")
        self.record = modelrecord.read(sidecar)
        self.spec = model_spec(self.path, metadata, self.record)
        self.declared = declaration(self.path, metadata, self.sha256)
        check_model(profile, self.sha256, self.declared, self.path)
        self.bind(profile)
        self.tick_s = tick_s
        res = self.record["residual"]
        self.residual = ResidualCommand(tick_s, limits=res["limits"], slew=res["slew"], max_age=res["max_age_s"], max_lateral_ratio=res["lateral_ratio"])
        self.floor_validity_m, self.max_age = self.record["floor_validity_m"], res["max_age_s"]
        self.default = np.array([self.record["default_pose"][n] for n in NAV_JOINTS])
        self.trained_on_other = modelrecord.trained_on_report(self.record, profile)
        self.last_error = None
        self.reset()

    def bind(self, profile) -> None:
        self.valid = set(profile.sensors.tof8x8.valid_status)
        self.tof = Tof8x8(profile)
        self.axial = axial_factors(self.tof)
        turn = profile.locomotion.get("stand_turn.min_rad_s")       # a turn on the spot under it never starts the walker (profile.json)
        self.pivot_min = float(turn) if turn else None
        self.slowest = float(profile.locomotion.slowest_mps)      # the walker stands still under it: what `floor` raises a forward command under it to

    def reset(self) -> None:
        self.residual.reset()
        self.lifted_from = None     # the model's own forward speed when its last command was lifted to the walker's slowest (`floor`)
        self.previous_action = np.zeros(ACTION_DIM)
        self.joint_velocity = np.zeros(len(NAV_JOINTS))
        self.decision = "idle"      # what the last tick did: "pivot" (the request passed through), "model", "idle" (nothing to ask the model) or "brake"

    def describe(self) -> dict:
        return {"name": self.name, "version": self.version, "ident": self.ident,
                "model": {"path": str(self.path), "sha256": self.sha256, "robot": self.declared["robot"], "layer": self.declared["layer"],
                          "declared_by": self.declared["source"], "task": self.spec["task"], "policy_step_s": self.spec["policy_step_s"],
                          "lateral_limit": self.spec["lateral_limit"], "obs_layout": self.spec["obs_layout"], "spec_source": self.spec["source"],
                          "input": {"name": self.input.name, "shape": list(self.input.shape)},
                          "output": {"name": self.output.name, "shape": list(self.output.shape)},
                          **({"trained_on_other_values": self.trained_on_other} if self.trained_on_other else {})},
                **({"lateral": True} if self.lateral else {}), **({"floor": True} if self.floor else {}), **({"pivot": True} if self.pivot else {})}

    def _twist(self, cmd, floored: bool = False) -> Twist:
        """The residual's command as the walker's: its sideways part reaches it only with `lateral` on (the default drops it, as before);
        `floored` (the model's own command, not the brake or an idle tick) with `floor` on lifts a forward command between 0 and the walker's
        slowest speed to it, since under it the walker stands still. The lift is for the legs only: the model goes on from its own command
        (`_own`), or it could never slow to a stop."""
        vx, self.lifted_from = float(cmd[0]), None
        if floored and self.floor and 0.0 < vx < self.slowest:
            vx, self.lifted_from = self.slowest, vx
        return Twist(vx, float(cmd[2]), float(cmd[1]) if self.lateral else 0.0)

    def _own(self, applied):
        """The applied command as the model gave it: when the last one was lifted and went to the walker as sent, its forward speed before the lift."""
        if self.lifted_from is None or applied.vx != self.slowest:
            return applied
        return Twist(self.lifted_from, applied.vyaw, getattr(applied, "vy", 0.0))

    def command(self, requested, ranges, body, applied):
        applied = self._own(applied)
        try:
            return self._command(requested, ranges, body, applied)
        except Exception as exc:        # noqa: BLE001 - whatever the model or an input does, the answer is the brake
            self.last_error = f"{type(exc).__name__}: {exc}"
            return self._brake(requested, applied)

    def _remember_velocity(self, body, strict: bool = True) -> None:
        """The joint velocities of this tick, for the next one's observation (the model reads them one step late), kept on every tick
        and not only those the model runs on, so a tick after a pause does not read the pause's."""
        if body is None:
            return
        try:
            velocities = _numbers(body["velocities"], len(JOINTS), "joint velocities")
        except (KeyError, ValueError):
            if strict:
                raise
            return
        self.joint_velocity = velocities[[i for i, n in enumerate(JOINTS) if n != "mouth"]]

    def _vectors(self, requested, applied):
        return (np.array([requested.vx, 0.0, requested.vyaw], dtype=float), np.array([applied.vx, getattr(applied, "vy", 0.0), applied.vyaw], dtype=float))

    def _brake(self, requested, applied) -> Twist:
        """The residual (-1, 0, 0) through the same limits and slew; a plain stop when the request or the applied command is itself
        not a number."""
        req, app = self._vectors(requested, applied)
        self.previous_action = brake_action()
        self.decision = "brake"
        if not (np.isfinite(req).all() and np.isfinite(app).all()):
            self.residual.reset()
            return Twist(0.0, 0.0)
        self.residual.previous = app
        cmd = self.residual.process(req, brake_action(), True, 0.0)
        return self._twist(cmd)

    def _command(self, requested, ranges, body, applied) -> Twist:
        req, app = self._vectors(requested, applied)
        if not (np.isfinite(req).all() and np.isfinite(app).all()):
            return self._brake(requested, applied)
        kick = self.pivot_min and abs(req[0]) < 1e-9 and abs(req[2]) >= self.pivot_min
        # `pivot`: the hold after the kick too (vx -0.06, 0.8 rad/s in the simulator): the follower turns on the spot with vx <= 0 and only
        # then. Without it the hold went to the model, whose forward command made the navigator refuse a turn it had granted: 9 of M2a's
        # 13 "no room to turn" on avoidance_v2 (docs/wip/LEARNING-ARC-FINDINGS.md, "No room to turn, read").
        hold = self.pivot and req[0] <= 0.0 and abs(req[2]) > 1e-9
        if kick or hold:
            # The residual's yaw limit (0.75) is under the walker's turn floor, so a model pivot never starts the duck; training's clip is on
            # the residual and its sum (microduck-nav residual_action.py), the rules controller passes the follower's pivot through, so this does.
            self.decision = "pivot"
            self.previous_action = np.zeros(ACTION_DIM)
            self._remember_velocity(body, strict=False)
            self.residual.previous = np.array([0.0, 0.0, req[2]])
            return Twist(float(req[0]) if hold else 0.0, float(req[2]))
        self.residual.previous = app
        ages = [float(a) for _, a in ranges]
        if not np.isfinite(ages).all():
            raise ValueError("frame age: not finite")
        have = bool(ranges) and body is not None
        age = min(ages, default=0.0)
        if not have or age > self.max_age or not req.any():
            self.decision = "idle"
            self.previous_action = np.zeros(ACTION_DIM)
            self._remember_velocity(body, strict=False)
            cmd = self.residual.process(req, np.zeros(ACTION_DIM), have, age)
            return self._twist(cmd)
        obs = observation(requested, ranges, body, applied, self.valid, self.spec["policy_step_s"], self.previous_action, self.joint_velocity, self.axial,
                          floor=lambda frame: floor_zones(self.tof, frame, body), default=self.default, floor_validity_m=self.floor_validity_m)
        self._remember_velocity(body)
        out = self.session.run(None, {self.input.name: obs[None, :]})[0].reshape(-1)
        if out.shape != (ACTION_DIM,) or not np.isfinite(out).all():
            return self._brake(requested, applied)
        self.previous_action = np.clip(out.astype(float), -1.0, 1.0)
        self.decision = "model"
        cmd = self.residual.process(req, out, True, age)
        return self._twist(cmd, floored=True)

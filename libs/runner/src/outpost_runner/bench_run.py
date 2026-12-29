"""outpost-runner bench run FILE: a bench session in a simulator, written as a run (RFC-0042 section 3.5, W1b, and its amendment of 2026-12-22).

    outpost-runner bench run sensors/benches/range/ev3-us-distance.json [--host-service URL] [--data DIR] [--run NAME]

The core path, not a stack of its own: the robot the bench file names is brought up in its simulator through the host service (hostsession.Session: `up` with the bench's scene by content, `place`
for each step), the course claims the truth port's token (it is its own referee), and the sensor is read through the robot's gate with no lease (`robot.state` takes none). For each step the robot
is placed so the sensor is `distance_m` from the wall (the pose is computed from the scene's wall and the mount of the sensor in the robot's profile, never a constant), the gate is given one of
its own ticks (SENSOR_EVERY_S) to read the new place, `n_readings` of `robot.state.range_m` are taken (None is no echo), and the truth is the simulator's pose at that moment, the wall and the
mount. The session is scored (outpost_runner.bench), written as a run under the data folder, and the robot taken down if this command brought it up.

A bench that `measures` "width" moves the robot sideways between steps instead, with a wall behind the target, and reports where the target is lost (bench.summarise_width): no rule and no score. In the
simulator the ultrasonic is SIM_RAYS rays across the profile's cone, so the result is the simulator's cone, and a target thinner than the gap between two rays can vanish inside it; the report says so.

The sim truth has error 0, so a session on it tests the simulated sensor's conformance to the page and the rule, not a real sensor. The simulated ultrasonic rounds to whole centimetres
(libs/mujoco `WorldParams.us_resolution_cm`, the world's own: no profile has it), so half a step, 5 mm, is in every error; the report says how much of the rule that is."""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import socket
import sys
import time
from pathlib import Path

from outpost_runner import bench, hostsession
from outpost_runner.placement import Refused
from runfile import installation, provenance, registry
from runfile.catalog import default_data
from runfile.profile import checksum, load_profile

SENSOR_EVERY_S = 0.05             # the gate reads its sensors at most this often (ev3_gate.SENSOR_EVERY_S): a placement is read after one tick, and readings are spaced by it
SIM_STEP_MM = 10.0                # the simulated ultrasonic's resolution, one centimetre (libs/mujoco WorldParams.us_resolution_cm); a readings test of the command holds the readings to it
SIM_RAYS = 9                      # the simulated ultrasonic's rays across its cone (libs/mujoco WorldParams.us_rays)
NOTE_SHARE = 0.2                  # rounding that is this share of the rule or more is said in the report
SENSORS = Path(__file__).resolve().parents[4] / "sensors"
CLIENT = "outpost-runner-bench"
PLACE_TOL_M = 0.005               # the truth before and after the readings must agree: a robot that moved under a bench is no bench
SETTLE_S = 0.4                    # after a placement the world settles: the rig rests on its floor within a few hundredths of a second


def default_run(raw: dict, now: datetime.datetime | None = None) -> str:
    """`<bench id>-<UTC start>`, lower case, a key part."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return f"{raw['id']}-{now:%Y%m%dt%H%M%Sz}"


def quantisation_note(rule_mm: float, step_mm: float = SIM_STEP_MM) -> dict | None:
    """What the simulated sensor's rounding is against the rule, as a note for the report; None when it is a small part of the rule."""
    half = step_mm / 2.0
    share = round(half / rule_mm, 3)
    if share < NOTE_SHARE:
        return None
    return {"kind": "quantisation", "half_step_mm": half, "rule_mm": rule_mm, "share_of_rule": share,
            "text": f"the simulated sensor reads whole centimetres, so up to {half:g} mm of any step's error is rounding ({share:.0%} of the {rule_mm:g} mm rule): "
                    f"a step outside the rule can be the rounding and not the adapter"}


def ray_note(raw: dict, fov_deg: float, rays: int = SIM_RAYS) -> dict:
    """How far apart the simulated sensor's rays are at the farthest step, against the target's width."""
    apart = fov_deg / (rays - 1)
    far = max(s["distance_m"] for s in raw["steps"])
    gap, width = far * math.tan(math.radians(apart)), raw["target_is"]["width_m"]
    return {"kind": "rays", "rays": rays, "apart_deg": round(apart, 3), "gap_m": round(gap, 4), "at_m": far, "target_thinner": width < gap,
            "text": f"the simulated sensor is {rays} rays over {fov_deg:g} degrees, {gap * 100:.1f} cm apart at {far:g} m: "
                    + (f"the {width * 100:.1f} cm target is thinner, so its gaps are the simulator's and not the sensor's" if width < gap else f"the {width * 100:.1f} cm target cannot fall between two of them")}


def read_ranges(address: str, n: int, interval_s: float = SENSOR_EVERY_S) -> list:
    """`n` readings of `robot.state.range_m` (metres, None: no echo) from the gate at host:port: `hello`, then `robot.state` only, which takes no lease."""
    host, _, port = address.rpartition(":")
    try:
        sock = socket.create_connection((host or "127.0.0.1", int(port)), timeout=5.0)
    except (OSError, ValueError) as exc:
        raise bench.BenchError(f"the gate at {address} does not answer: {exc}") from None
    out = []
    with sock:
        f = sock.makefile("rw")
        ident = 0

        def call(method, params=None):
            nonlocal ident
            ident += 1
            f.write(json.dumps({"jsonrpc": "2.0", "id": ident, "method": method, **({"params": params} if params else {})}) + "\n")
            f.flush()
            line = f.readline()
            if not line:
                raise bench.BenchError(f"the gate at {address} closed the connection before it answered {method}")
            reply = json.loads(line)
            if "error" in reply:
                raise bench.BenchError(f"the gate at {address} refused {method}: {reply['error'].get('message')}")
            return reply["result"]

        token = os.environ.get("OUTPOST_HOST_TOKEN")        # a gate beyond loopback asks for it in `hello` (ADR-0040 decision 11)
        call("hello", {"client": CLIENT, **({"token": token} if token else {})})
        for i in range(n):
            if i:
                time.sleep(interval_s)
            state = call("robot.state")
            if state.get("connected") is False:
                raise bench.BenchError(f"the gate at {address} has no robot behind it: {state.get('error')}")
            out.append(state.get("range_m"))
    return out


def truth_pose(host) -> tuple:
    """The simulator's pose of the robot now (x, y, yaw), read through the truth port with the course's token."""
    from outpost_host.truth import Sampler
    sampler = Sampler(host).start()        # one sample at once: `latest` is set when start returns
    try:
        return tuple(sampler.latest.pose[:3])
    finally:
        sampler.stop()


def measure(raw: dict, session, host_of, mount: tuple, clock=time.monotonic) -> list:
    """Every step: place, wait one tick, read, take the truth; the results (bench.measure_step)."""
    results, t0 = [], clock()
    result_of = bench.measure_width_step if bench.measures(raw) == "width" else bench.measure_step
    host = None
    for i, step in enumerate(raw["steps"]):
        want = bench.place_pose(raw, step["distance_m"], mount, step.get("offset_m", 0.0))
        host = session.restart(start=want) if i else host
        host = host or host_of()
        time.sleep(SETTLE_S + SENSOR_EVERY_S)
        before = truth_pose(host)
        readings = read_ranges(host.gate, step["n_readings"])
        pose = truth_pose(host)
        if max(abs(a - b) for a, b in zip(before, pose)) > PLACE_TOL_M:
            raise bench.BenchError(f"step {i}: the robot moved while it was read ({before} then {pose}): a bench holds the sensor still")
        if max(abs(a - b) for a, b in zip(want[:2], pose[:2])) > 0.02:
            raise bench.BenchError(f"step {i}: the simulator placed the robot at {pose}, not at {want}")
        results.append(result_of(raw, i, step, pose, mount, readings, round(clock() - t0, 3)))
    return results


def run(path: Path, url: str | None, environment: str | None, data: Path, run_name: str | None) -> dict:
    raw = bench.load(path)
    robot = raw["robot"]
    try:
        profile_file = registry.profile_file(robot)
        merged = load_profile(profile_file, registry.variant(robot, "sim"))
    except (LookupError, OSError) as exc:
        raise bench.BenchError(f"the bench file's robot {robot!r} is not registered here: {exc}") from None
    mount = bench.mount_of(merged.data, raw["kind"])
    top = merged.get("sensors.range.range_m") if raw["kind"] == "range" else None
    far = max(s["distance_m"] for s in raw["steps"])
    if top is not None and far > top:
        raise bench.BenchError(f"the farthest step, {far:g} m, is beyond the sensor's range in {robot}'s profile, {top:g} m")
    width = bench.measures(raw) == "width"
    if width:
        fov = merged.get("sensors.range.fov_deg")
        if fov is None:
            raise bench.BenchError(f"{robot}'s profile gives its range sensor no fov_deg: a width bench needs the cone its background must fill")
        bench.check_cone(raw, fov / 2.0)
        wall = next(x for x in raw["scene"]["boxes"] if x["name"] == raw["background"])
        behind = far + (wall["cx"] - wall["hx"]) - bench.wall_x(raw)
        if top is not None and behind > top:
            raise bench.BenchError(f"the background is {behind:g} m away at the farthest step, beyond the sensor's range in {robot}'s profile, {top:g} m: a lost target would read as nothing")
    first = raw["steps"][0]
    start = bench.place_pose(raw, first["distance_m"], mount, first.get("offset_m", 0.0))
    entry = bench.robot_entry(raw, merged.data)
    content = bench.scene_content(raw, start)
    try:
        inst = installation.load(required=False)
    except installation.InstallationError:
        inst = None
    block = bench.provenance_of(raw, merged.data, provenance.catalog_roots(inst, SENSORS), _units(inst))
    inputs = {"profile_checksum": checksum(json.loads(Path(profile_file).read_text())), "scene_sha256": bench.scene_checksum(content), "bench_sha256": bench.sha256_of(path),
              "versions": bench.versions()}
    session = hostsession.Session(robot, environment=environment, url=url)
    was_up = bool(session.row().get("up"))
    started = time.time_ns()
    try:
        host = session.restart(scene=content, start=start) if was_up else session.up(content)
        results = measure(raw, session, lambda: host, mount)
    finally:
        if not was_up:
            session.down()
    note = ray_note(raw, fov) if width else quantisation_note(raw["rules"]["range_error_mm"])
    notes = [note] if note else []
    name = run_name or default_run(raw)
    written = bench.write_run(data, raw, run=name, results=results, inputs=inputs, robot=entry, started_at_ns=started, provenance=block, notes=notes)
    return {"run": written.parent, "key": f"{robot}/{raw['scene']['id']}/{name}", **({"width": bench.summarise_width(raw, results)} if width else {"score": bench.summarise(raw, results)}), "results": results, "notes": notes, "taken_down": not was_up}


def _units(inst):
    from runfile import sensorreaders
    try:
        return sensorreaders.units_path(inst)
    except installation.NotNamed:
        return None


def main() -> int:
    ap = argparse.ArgumentParser(prog="outpost-runner bench run", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path, help="the bench file, e.g. sensors/benches/range/ev3-us-distance.json")
    ap.add_argument("--data", type=Path, default=None, help="the lab's data folder: the run is written there; default $OBSERVATORY_DATA, else the installation's `data`")
    ap.add_argument("--run", help="the run's name (default: the bench's id and the UTC start)")
    hostsession.add_args(ap)
    args = ap.parse_args()
    data = args.data or default_data()
    if data is None:
        print("outpost-runner bench run: no data folder (--data, OBSERVATORY_DATA or `data` in the installation file): the run is written there", file=sys.stderr)
        return 2
    try:
        out = run(args.file, args.host_service, args.environment, Path(data), args.run)
    except (bench.BenchError, Refused) as exc:
        print(f"outpost-runner bench run: {exc}", file=sys.stderr)
        return 2
    if "width" in out:
        for w in out["width"]:
            seen = "never read" if w["last_seen_deg"] is None else f"last read at {w['last_seen_deg']:.1f} degrees"
            lost = "still read at the end of the sweep" if w["first_lost_deg"] is None else f"first lost at {w['first_lost_deg']:.1f}"
            print(f"  {w['distance_m']:>5g} m, {w['side']:<5}: {seen}, {lost}, {len(w['gaps'])} gaps inside")
        for n in out["notes"]:
            print("  note: " + n["text"])
        print(f"run {out['key']} written to {out['run']}")
        return 0
    s = out["score"]
    for r in out["results"]:
        print(f"  {r['distance_m']:>5g} m: truth {r['truth_m']:.4f} m, mean error {'-' if r['error_mm'] is None else format(r['error_mm'], '.1f')} mm, "
              f"{r['lost']} lost, {'within' if r['within_rule'] else 'OUTSIDE'} the rule")
    for n in out["notes"]:
        print("  note: " + n["text"])
    print(f"score {s['value']:.3f} mm (lower is better): mean error {s['mean_error_mm']} mm, {s['steps_out']} of {s['steps']} steps outside the rule; the sim truth has error 0, so this is the adapter against the page")
    print(f"run {out['key']} written to {out['run']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

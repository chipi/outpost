"""Mission Control on the EV3 base in MuJoCo, end to end, on the core path (ADR-0040 decision 7, C6; LEGO-V1 step 2): the EV3's `sim_nxt`.

    cd apps/mission-control && uv run --frozen python tests/sim_ev3.py [--only start,drive,...] [--keep]      # make test-core-path ROBOT=ev3-base ENV=mujoco

NOT in `make test-mission-control`: it starts the programs of an operator's session (corepath.py: `outpost-host serve`, the Observatory and `mission-control serve`, over a scratch
installation), asks Mission Control to bring ev3-base up in `mujoco` (the host service starts the EV3 gate on a simulated brick, apps/ev3-gate/ev3_sim.py, and outpost-connect), and
drives for about a minute. It needs no brick and no Pollen, and moves nothing real. Needs the meshes (make ldraw-fetch build-robot ROBOT=lego). Everything it writes goes to a folder of its own.

The test speaks HTTP to Mission Control (the lock, the drive, STOP, the events) and to the host service (`place` puts the simulator back at a start pose); it reads the simulator's
truth at the address /environments gives (`Stack.truth`) and the gate's own state (`robot.state`, `gate.who`) on the gate address /environments gives, as a client of the gate
would; and it imports none of the packages that assemble a stack (check_imports)."""

import argparse
import datetime
import json
import math
import socket
import time
from pathlib import Path

import common
from common import check, finish
from corepath import REPO, Stack, Stop, check_imports, wait_for
from runfile import catalogstatus, payloadcheck, verifyrun
from runfile.profile import load_profile

SCENE = REPO / "scenes" / "apartment" / "scene.json"
START = (0.0, 2.0, math.pi / 2)           # facing north, down the corridor to the north wall
SCENARIOS = ("start", "drive", "wall", "deadman", "reset")
OPT_IN = ("payload",)         # run only when asked for by name (--only payload): RFC-0039's payload check, which brings the vanilla body up as well and writes a record; in no default list
PAYLOAD_SCENE = "scenes/open-floor/scene.json"      # an empty 12 m square: the cases drive 1 m and more, and the apartment's corridor is 0.86 m to a wall
PAYLOAD_START = (0.0, 0.0, 0.0)
ap = argparse.ArgumentParser()
ap.add_argument("--robot", default="ev3-base", help="the EV3-gate robot: any registered robot whose robot.json says `backend` ev3-gate (the base, the Track3r, a kit variant of either; the Track3r has the infrared, no gyro of its own)")
ap.add_argument("--only", help="comma separated: " + ", ".join(SCENARIOS) + "; and, only by name, " + ", ".join(OPT_IN) + " (RFC-0039 R7: a kit variant's tipping and acceleration check against its vanilla body, "
                "which writes robots/<robot>/payload-check.json when the data came in; a FAIL is recorded, not a failure of this test)")
ap.add_argument("--payload-out", metavar="DIR", help="with `--only payload`: a folder (absolute) for the record instead of beside the registration, leaving the checkout as it is")
ap.add_argument("--keep", action="store_true", help="keep the working folder (the programs' logs, Mission Control's state) to read after a failure")
ARGS = ap.parse_args()
ROBOT = ARGS.robot
_FOLDER = REPO / "robots" / ROBOT
if not (_FOLDER / "robot.json").is_file() or json.loads((_FOLDER / "robot.json").read_text()).get("backend") != "ev3-gate":
    raise SystemExit(f"--robot {ROBOT}: not an EV3-gate robot (robots/{ROBOT}/robot.json has no `backend` ev3-gate): this suite drives the EV3 gate on MuJoCo")
PROFILE = load_profile(_FOLDER / "profile.json", "sim")
# what differs between the robots, by the drive their profile declares (the rule that takes a new EV3 robot, RFC-0039's revision of 2026-12-25, R5): a wheeled base has an ultrasonic
# (`range`, 2.55 m, the model's site 0.086 m ahead) and a gyro; a tracked one (the Track3r) an infrared (`infrared`, 0.7 m, its site 0.0792 m ahead) and no gyro of its own (the gate's
# simulated brick reads one anyway, which nothing declares), and its tracks coast a few cm further out of a stop. 
WHEELED = PROFILE.get("body.drive") == "wheels"
RANGE_ID, MOUNT_M, HAS_GYRO, TURN_DRIFT_M = ("range", 0.086, True, 0.03) if WHEELED else ("infrared", 0.0792, False, 0.05)
# the sensors Mission Control lists for each robot, written here and not read back from the profile it reads them from (the check would then compare a file with itself); a new EV3 robot adds its row
EXPECTED_SENSORS = {"ev3-base": ["gyro", "range"], "ev3-track3r": ["infrared"], "ev3-base-oak": ["depth_camera", "gyro", "imu", "lidar", "perception", "range"]}
if ROBOT not in EXPECTED_SENSORS:
    raise SystemExit(f"--robot {ROBOT}: sim_ev3.py has no expected sensor list for it: add its row to EXPECTED_SENSORS")
DECLARED = EXPECTED_SENSORS[ROBOT]
only = set(ARGS.only.split(",")) if ARGS.only else None
if only is not None and only - set(SCENARIOS) - set(OPT_IN):
    raise SystemExit(f"--only takes {', '.join(SCENARIOS + OPT_IN)}; not {sorted(only - set(SCENARIOS) - set(OPT_IN))}")
RUN = set(only) if only is not None else set(SCENARIOS)       # the scenarios this session runs: the opt-in ones only when named
BODY = PROFILE.get("body.description")
if "payload" in RUN and (not PROFILE.get("payload") or not (REPO / "robots" / str(BODY) / "profile.json").is_file()):
    raise SystemExit(f"--only payload: robots/{ROBOT} has no `payload` block, or its body {BODY!r} is no robot of the library: the check is of a body with a kit, against its vanilla body")
if ARGS.payload_out and "payload" not in RUN:
    raise SystemExit("--payload-out is for --only payload")
PAYLOAD_RUNS = {}             # robot -> the run the payload scenario read in its stack


ACTIVE = [RUN]                # the scenarios the session now running does: the vanilla body's stack (payload) runs that one alone


def wanted(name):
    return name in ACTIVE[0]


def north_wall_face(x, y):
    boxes = json.loads(SCENE.read_text())["boxes"]
    return min(b["cy"] - b["hy"] for b in boxes if abs(x - b["cx"]) <= b["hx"] and b["cy"] - b["hy"] > y)


def session(s: Stack) -> None:
    RID = s.robot

    def robot():
        return s.robot_view()

    def status():
        return robot().get("status") or {}

    def truth():
        return s.truth()

    def gate_call(method):
        """One call of the gate's own socket, at the address /environments gives."""
        address = s.env_row().get("gate")
        ghost, _, gport = address.rpartition(":")
        with socket.create_connection((ghost, int(gport)), timeout=2.0) as c:
            c.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method}) + "\n").encode())
            reply = json.loads(c.makefile("rb").readline())
        if "result" not in reply:
            raise OSError(f"{address} {method}: {reply.get('error')}")
        return reply["result"]

    def gate_state():
        return gate_call("robot.state")

    def alarms(name):
        got = s.j("GET", "/events/recent?since=0&kinds=anomaly&limit=1000").get("events", [])
        return [e for e in got if e["anomaly"]["anomaly"] == name]

    def fresh_sim():
        """The simulator back at the start pose through the host service (`place`: the gate restarted there), and Mission Control reconnected to it: nobody holds the robot."""
        if not s.place(START):
            raise Stop("the host service did not place the simulator at the start pose")
        if not wait_for(lambda: robot()["online"] and robot()["lock"]["holder"] is None and "sensors" in status(), 60, 0.5):
            raise Stop(f"Mission Control does not see the restarted simulator: {robot()}")

    def hold(sess, vx, vyaw, seconds, until=None):
        """Drive as a client does: the command again every 200 ms (a command lasts the deadman's 0.6 s), for `seconds` or until `until()`."""
        end, code = time.monotonic() + seconds, 200
        while time.monotonic() < end and not (until and until()):
            code = s.api("POST", f"/robots/{RID}/drive", {"session": sess, "vx": vx, "vyaw": vyaw})[0]
            time.sleep(0.2)
        return code

    def acquire(client):
        st, b = s.api("POST", f"/robots/{RID}/lock", {"client": client})
        return b["lock"]["session"] if st == 200 else None

    def release(sess):
        s.api("DELETE", f"/robots/{RID}/lock", {"session": sess})

    def stands_still(seconds=0.6):
        a = truth()
        time.sleep(seconds)
        b = truth()
        return math.dist(a[:2], b[:2]) < 1e-3 and abs(a[2] - b[2]) < 1e-3

    fresh_sim()
    if wanted("start"):
        print("\n--- the simulator, started by the host service", flush=True)
        st = gate_state()
        check("the host service started the EV3 gate on the MuJoCo hardware: it answers connected and says it is simulated, not fake", st["connected"] is True and st["simulated"] is True
              and st["fake"] is False, {k: st.get(k) for k in ("connected", "simulated", "fake")})
        pose = truth()
        check("the truth reads the start pose (0, 2, facing north) within 3 mm (it rocks back onto its caster) and 1 mrad",
              abs(pose[0] - START[0]) < 3e-3 and abs(pose[1] - START[1]) < 3e-3 and abs(pose[2] - START[2]) < 1e-3, pose)
        r = robot()
        check("Mission Control has it online through its registration: the ev3-base, the sim variant, the range and the gyro declared, and a sim is not a real run",
              r["online"] and r["profile"]["robot"] == ROBOT and r["profile"]["variant"] == "sim"
              and sorted(x["id"] for x in r["capabilities"]["sensors"]) == DECLARED and r["real"] is False,
              (r["online"], (r.get("profile") or {}).get("robot"), (r.get("profile") or {}).get("variant")))
        if HAS_GYRO:
            check("free, and the facts line has a real range (the north wall about 0.85 m ahead) and a gyro at zero, the battery the fixed simulated value",
                  bool(wait_for(lambda: 0.6 < ((status().get("sensors") or {}).get("range") or {}).get("range_m", 0) < 1.1, 5))
                  and abs(status()["sensors"]["gyro"]["angle_deg"]) < 1e-6 and status()["battery_mv"] == 7400 and robot()["lock"]["holder"] is None, status().get("sensors"))
        else:
            check("free, and the facts line has no range: the north wall is 0.86 m ahead and the infrared sees 0.7 m, its full scale being no echo; the battery the fixed simulated value",
                  bool(wait_for(lambda: "infrared" in (status().get("sensors") or {}) and status()["sensors"]["infrared"].get("range_m") is None, 5))
                  and status()["battery_mv"] == 7400 and robot()["lock"]["holder"] is None, status().get("sensors"))

    if wanted("drive"):
        print("\n--- drive by hand through Mission Control's API", flush=True)
        fresh_sim()
        sess = acquire(f"test-core-path ROBOT={ROBOT} ENV=mujoco")
        check("a client takes the lock through Mission Control, and the gate's lock names it", sess is not None and wait_for(lambda: robot()["lock"]["holder"] == f"test-core-path ROBOT={ROBOT} ENV=mujoco", 5)
              and gate_call("gate.who")["holder"] == f"test-core-path ROBOT={ROBOT} ENV=mujoco", robot()["lock"])
        a = truth()
        hold(sess, 0.25, 0.0, 1.0)
        check("Mission Control's state follows while it drives: moving, 0.25 m/s from the wheels", status().get("mode") == "moving"
              and abs(status()["velocity"]["vx"] - 0.25) < 0.03, (status().get("mode"), status().get("velocity")))
        hold(sess, 0.25, 0.0, 1.0)
        b = truth()
        went = b[1] - a[1]
        check("forward at about half speed for 2 s: the truth moved north 0.2 to 0.55 m (the first second is the spin-up) and not sideways, heading held",
              0.2 < went < 0.55 and abs(b[0] - a[0]) < 0.01 and abs(b[2] - a[2]) < 0.01, (a, b))
        hold(sess, 0.0, 1.0, 1.0)
        c = truth()
        turned = math.remainder(c[2] - b[2], math.tau)
        check("a turn in place to the left for 1 s at 1 rad/s: the heading grew counter-clockwise by 0.5 to 1.5 rad (printed) and the robot stayed within 3 cm (5 for the Track3r)",
              0.5 < turned < 1.5 and math.dist(c[:2], b[:2]) < TURN_DRIFT_M, (b, c, f"turned {turned:.2f} rad"))
        release(sess)
        check("releasing frees the robot, and it stands still (the gate stopped the wheels)", wait_for(lambda: robot()["lock"]["holder"] is None, 5) and wait_for(lambda: stands_still(0.3), 3),
              robot()["lock"])
        final = truth()
        mine = lambda: -math.degrees(math.remainder(final[2] - START[2], math.tau))        # noqa: E731  clockwise positive, from the start heading
        check("the wheels' positions are counted, and the gyro reads clockwise-positive: the left turn is negative on the gyro, within 5 degrees of the truth's",
              (not HAS_GYRO or bool(wait_for(lambda: abs(status()["sensors"]["gyro"]["angle_deg"] - mine()) < 5.0, 5))) and mine() < 0
              and (status().get("positions") or {}).get("left", 0) > 0, (status().get("positions"), (status().get("sensors") or {}).get("gyro"), mine()))

    if wanted("wall"):
        print("\n--- hit a wall: the obstacle stop", flush=True)
        fresh_sim()
        sess = acquire(f"test-core-path ROBOT={ROBOT} ENV=mujoco")
        face = north_wall_face(START[0], START[1])
        r0 = face - (truth()[1] + MOUNT_M)            # the distance to the wall by the truth, before the drive
        hold(sess, 0.5, 0.0, 12.0, until=lambda: status().get("flags", {}).get("obstacle_stop"))
        hit = wait_for(lambda: status().get("flags", {}).get("obstacle_stop"), 3)
        time.sleep(0.4)
        stopped = truth()
        gap = face - (stopped[1] + MOUNT_M)
        check("full speed at the north wall: Mission Control shows the obstacle stop, and the range on its facts line is 15 cm or under",
              bool(hit) and status()["sensors"][RANGE_ID]["range_m"] <= 0.15, (status().get("flags"), status().get("sensors")))
        check(f"by the truth against the scene file's wall (face at y={face:.2f}): the sensor stopped 0 to 15 cm from it, the robot did not touch it, and it came from about {r0:.2f} m away",
              0.0 < gap < 0.15 and stopped[1] < face - 0.1 and 0.7 < r0 < 1.0, (stopped, gap, r0))
        check("it raised one minor obstacle_stop alarm, which the robot's view carries", wait_for(lambda: len(alarms("obstacle_stop")) == 1, 5)
              and alarms("obstacle_stop")[0]["anomaly"]["severity"] == "minor" and robot()["alarms"]["worst"]["anomaly"]["anomaly"] == "obstacle_stop",
              (len(alarms("obstacle_stop")), robot()["alarms"]))
        hold(sess, 0.5, 0.0, 1.5)
        check("a held forward drive against the wall goes nowhere: the truth stays within 1 cm", math.dist(truth()[:2], stopped[:2]) < 0.01, (truth(), stopped))
        hold(sess, -0.25, 0.0, 1.5)
        check("backing away works, and the stop clears with the motion command", truth()[1] < stopped[1] - 0.1 and not status()["flags"]["obstacle_stop"],
              (stopped, truth(), status()["flags"]))
        release(sess)

    if wanted("deadman"):
        print("\n--- the deadman", flush=True)
        fresh_sim()
        sess = acquire(f"test-core-path ROBOT={ROBOT} ENV=mujoco")
        hold(sess, 0.25, 0.0, 1.0)
        check("with the client silent the deadman stop is held at the gate and shown on Mission Control's flags", wait_for(lambda: gate_state()["stops"]["deadman_stop"], 5)
              and wait_for(lambda: status()["flags"]["deadman_stop"], 5), (gate_state().get("stops"), status().get("flags")))
        check("the robot stands still (the truth, once the soft stop is over) and the wheels are idle", wait_for(lambda: stands_still(0.4), 3) and (gate_state()["left"], gate_state()["right"]) == (0, 0), (truth(), gate_state()))
        check("it is a major alarm on the stream and on the robot's view", wait_for(lambda: alarms("deadman_stop"), 5) and alarms("deadman_stop")[0]["anomaly"]["severity"] == "major"
              and robot()["alarms"]["worst"]["anomaly"]["anomaly"] == "deadman_stop", robot()["alarms"])
        before = truth()
        code = hold(sess, 0.25, 0.0, 1.0)
        check("the lease is still the client's, and the next command drives again: the truth moves", robot()["lock"]["holder"] == f"test-core-path ROBOT={ROBOT} ENV=mujoco"
              and code == 200 and truth()[1] > before[1] + 0.05, (before, truth(), code, {k: gate_state()[k] for k in ("left", "right", "stops", "mode", "range_m", "positions")}))
        release(sess)

    if wanted("reset"):
        print("\n--- reset", flush=True)
        fresh_sim()
        sess = acquire(f"test-core-path ROBOT={ROBOT} ENV=mujoco")
        hold(sess, 0.25, 0.0, 1.5)
        hold(sess, 0.0, 1.0, 1.0)
        away = truth()
        check("it has driven away from the start (0.1 m or 0.3 rad)", math.dist(away[:2], START[:2]) > 0.1 or abs(math.remainder(away[2] - START[2], math.tau)) > 0.3, away)
        release(sess)
        fresh_sim()
        back = truth()
        check("a reset returns it to the start pose within 3 mm and 1 mrad, the wheels counted from zero and the gyro from zero, and Mission Control is back on it",
              abs(back[0] - START[0]) < 3e-3 and abs(back[1] - START[1]) < 3e-3 and abs(math.remainder(back[2] - START[2], math.tau)) < 1e-3
              and gate_state()["positions"] == {"left": 0, "right": 0} and abs(gate_state()["gyro"]["angle"]) < 1e-6 and robot()["online"], (back, gate_state()))

    if wanted("payload"):
        print(f"\n--- the payload check (RFC-0039 R7): {s.robot}'s four cases in an empty room, read from the gate's posture", flush=True)
        cruise, yaw_max = PROFILE.get("locomotion.cruise_mps"), PROFILE.get("locomotion.yaw_max_rad_s")
        sprocket = PROFILE.get("localisation.odometry.sprocket_diameter_m")
        # RFC-0039 R7's cases, at the profile's own limits (it has no acceleration): name -> (vx, vyaw, seconds)
        cases = {"start": (cruise, 0.0, 2.0), "stop": (cruise, 0.0, 2.0), "pivot": (0.0, yaw_max, 2.0), "arc": (cruise, yaw_max / 2, 3.0)}

        def read_posture():
            def once():
                r = s.referee("runner.posture")
                return r if isinstance(r, dict) and "error" not in r else None
            got = wait_for(once, 30, 0.5)
            if not got:
                raise Stop(f"the referee gave no posture: {s.referee('runner.posture')}")
            return got

        def fresh_open():
            if not s.place(PAYLOAD_START, scene=PAYLOAD_SCENE):
                raise Stop(f"the host service did not place the simulator in {PAYLOAD_SCENE}: {s.last_place}")
            if not wait_for(lambda: robot()["online"] and robot()["lock"]["holder"] is None and "sensors" in status(), 60, 0.5):
                raise Stop(f"Mission Control does not see the restarted simulator: {robot()}")

        out, rest = {}, {}
        for name, (vx, vyaw, seconds) in cases.items():
            fresh_open()
            time.sleep(0.8)                                       # at rest on the floor
            p0 = read_posture()                                   # the watch of the peaks and the lift-offs starts here; this read has the static margins and the resting height
            sess = acquire(f"payload-check ROBOT={s.robot}")
            l0 = gate_state()["positions"]
            steady = None
            if name == "start":                                   # the second second of the drive is steady: the speed the survival check holds to the vanilla body's
                hold(sess, vx, vyaw, 1.0)
                pm = read_posture()
                hold(sess, vx, vyaw, seconds - 1.0)
                pe = read_posture()
                steady = math.dist(pm["pose"][:2], pe["pose"][:2]) / (pe["sim_time"] - pm["sim_time"])
            else:
                hold(sess, vx, vyaw, seconds)
            if name == "stop":
                st, body = s.api("POST", f"/robots/{s.robot}/stop", {"client": "payload-check"})       # the always-accepted STOP, at full speed
                check(f"payload {name}: STOP is accepted while it drives at cruise", st == 200, (st, body))
                time.sleep(1.0)
            else:
                release(sess)
                time.sleep(1.0)                                   # the deadman brakes it, and the peaks of the braking are in the case
            if name == "stop":
                release(sess)
            p1 = read_posture()
            l1 = gate_state()["positions"]
            lifts = p1["off_floor_longest_s"]
            lifted = max(lifts, key=lifts.get) if lifts else None
            out[name] = {"peak_pitch_deg": p1["peak"]["pitch_deg"], "peak_roll_deg": p1["peak"]["roll_deg"], "pitch_t": round(p1["peak"]["pitch_t"] - p1["since"], 3),
                         "roll_t": round(p1["peak"]["roll_t"] - p1["since"], 3), "lift_longest_s": lifts[lifted] if lifted else 0.0, "lift_element": lifted if lifts.get(lifted, 0.0) > 0 else None}
            went, turned = math.dist(p0["pose"][:2], p1["pose"][:2]), abs(math.remainder(p1["pose"][2] - p0["pose"][2], math.tau))
            check(f"payload {name}: the case ran as commanded (it moved {went:.2f} m and turned {turned:.2f} rad in {p1['sim_time'] - p0['sim_time']:.1f} s of simulated time) and the watch read "
                  f"peaks of {p1['peak']['pitch_deg']:+.1f} degrees of pitch and {p1['peak']['roll_deg']:+.1f} of roll, a lift-off of {out[name]['lift_longest_s']:.3f} s",
                  p1["sim_time"] - p0["sim_time"] > seconds * 0.6 and (went > 0.3 if vx > 0 else turned > 1.0) and p1["since"] >= p0["since"] and set(p1["touching"]) == set(p0["touching"]) and bool(p1["touching"]), (p0["pose"], p1["pose"]))
            if name == "start":
                dist = math.dist(p0["pose"][:2], p1["pose"][:2])
                tacho_m = ((l1["left"] - l0["left"]) + (l1["right"] - l0["right"])) / 2.0 / 360.0 * math.pi * sprocket
                rest = {"rest_z_m": p0["z"], "steady_speed_mps": round(steady, 4), "tacho_error": round(abs(tacho_m - dist) / dist, 4), "mass_kg": p0["static"]["mass_kg"], "com_m": p0["static"]["com_m"],
                        "margins": p0["static"]["margins"], "mujoco": p0["mujoco_version"]}
                check(f"payload start: it rested at z {p0['z']:.4f} m, drove {dist:.2f} m at a steady {steady:.3f} m/s (cruise {cruise}) with a tacho error of {rest['tacho_error']:.3f}, and the static margins are read "
                      f"(centre of mass {p0['static']['com_m']}, mass {p0['static']['mass_kg']} kg)", dist > 0.5 and steady > 0.1 and p0["static"]["margins"] is not None and p0["static"]["mass_kg"] > 0, (p0["static"], steady))
        PAYLOAD_RUNS[s.robot] = {"cases": out, **rest}


def main() -> None:
    try:
        check_imports(Path(__file__), Path(__file__).with_name("corepath.py"))
        # the robot's own session, then (payload) the vanilla body's, alone: one stack at a time, the same scenario in each
        for robot, names, prefix in [(ROBOT, RUN, "se-"), *([(BODY, {"payload"}, "sb-")] if "payload" in RUN else [])]:
            ACTIVE[0] = names
            with Stack(robot, "mujoco", keep=ARGS.keep, prefix=prefix) as s:
                try:
                    s.bring_up()
                    session(s)
                    s.down()
                finally:
                    print("host service log tail:\n" + (s.log_tail("host", 600) or "(none)"), flush=True)
        if "payload" in RUN:
            write_payload_record()
    except Stop as why:
        check("the session stopped at the first stage that cannot proceed", False, str(why))
    finish("sim_ev3")


def write_payload_record() -> None:
    """The payload check's verdict from the two runs, printed, and written as robots/<robot>/payload-check.json (or under --payload-out) when every check of the data held and the checkout is the
    commit that ran (the way verify_write.py writes the verified record). A FAIL, a MARGINAL and an inconclusive are written and are not failures of this test: the operator reads them."""
    if common.failures:
        print(f"payload check: {len(common.failures)} check(s) of the data failed: no record is written")
        return
    try:
        record = payloadcheck.build(ROBOT, BODY, {"variant": PAYLOAD_RUNS[ROBOT], "vanilla": PAYLOAD_RUNS[BODY]}, cruise_mps=PROFILE.get("locomotion.cruise_mps"),
                                    kit_mass_kg=round(sum(i["mass_kg"] for i in PROFILE.get("payload").values()), 4), profile_sha256=catalogstatus.profile_sha256(PROFILE.data),
                                    commit=verifyrun.head_commit(REPO), date=datetime.date.today().isoformat())
        where = payloadcheck.write(REPO / "robots" / ROBOT / "registration.json", record, out=ARGS.payload_out)
    except (ValueError, KeyError, OSError) as exc:
        check("the payload check's record is written (nothing is written when the checkout has changes besides the check's own files, or the data is not whole)", False, str(exc))
        return
    v = record["variant_run"]["cases"]
    print(f"\nPAYLOAD CHECK {record['result']}" + (f" (inconclusive: {', '.join(record['inconclusive_because'])})" if record["inconclusive_because"] else "") + f": {ROBOT} against {BODY}")
    for name in payloadcheck.CASES:
        b = record["vanilla_run"]["cases"][name]
        print(f"  {name:6} pitch {v[name]['peak_pitch_deg']:+6.1f} (vanilla {b['peak_pitch_deg']:+6.1f})  roll {v[name]['peak_roll_deg']:+6.1f} (vanilla {b['peak_roll_deg']:+6.1f})  lift {v[name]['lift_longest_s']:.3f} s")
    for x in record["survival"]:
        print(f"  survival {x['check']}: {'ok' if x['ok'] else 'NOT HELD'}  {x}")
    check(f"the record is written: {where.name} for {ROBOT}" + (f" under {ARGS.payload_out}" if ARGS.payload_out else " beside its registration"), where.is_file())


if __name__ == "__main__":
    main()

"""Mission Control on the NXT simulator, end to end, on the core path (ADR-0040 decision 7 and 11, C6): the NXT's `sim_duck`.

    cd apps/mission-control && uv run --frozen python tests/sim_nxt.py [--only drive,wall,...] [--keep]      # make test-core-path ROBOT=nxt-shooterbot ENV=mujoco

NOT in `make test-mission-control`: it starts the programs of an operator's session (corepath.py: `outpost-host serve`, the Observatory and `mission-control serve`, over a scratch
installation), asks Mission Control to bring nxt-shooterbot up in `mujoco` (the host service starts nxt-web --sim in the apartment, RFC-0037, ADR-0039), and drives for about a
minute. It needs no Pollen, no brick and no other simulator, and moves nothing real. Everything it writes goes to a folder of its own in the system temp dir.

The test speaks only HTTP: Mission Control's API (the lock, the drive, STOP, takeover, the events), the Observatory's (the replay) and the host service's (`place` puts the
simulator back at a start pose). It reads the simulator's truth only at the address the host service's /environments gives (`Stack.truth`), as the duck's test does; and it imports
none of the packages that assemble a stack (check_imports).

The takeover list is the installation entry's `takeover` (corepath.TAKEOVER), which the host service gives nxt-web as `--takeover-names`. nxt-web's own page (its status, its lock)
has no address on the core path, so what it said is read from Mission Control's view of the same gate."""

import argparse
import json
import math
import time
from pathlib import Path

from common import check, finish
from corepath import REPO, Stack, Stop, check_imports, wait_for, wait_still

START = (0.0, 2.0, math.pi / 2)           # facing north, down the corridor to the north wall
SCENE = REPO / "scenes" / "apartment" / "scene.json"
SCENARIOS = ("drive", "wall", "stop", "takeover", "deadman", "replay")
ROBOT = "nxt-shooterbot"
ENGINE = "mujoco"        # the only engine the LEGO robots have (ADR-0039)

ap = argparse.ArgumentParser()
ap.add_argument("--only", help="comma separated: " + ", ".join(SCENARIOS) + " (replay needs a run, so it drives once itself when no scenario before it did)")
ap.add_argument("--keep", action="store_true", help="keep the working folder (the programs' logs, the runs, Mission Control's state) to read after a failure")
ARGS = ap.parse_args()
only = set(ARGS.only.split(",")) if ARGS.only else None
if only is not None and only - set(SCENARIOS):
    raise SystemExit(f"--only takes {', '.join(SCENARIOS)}; not {sorted(only - set(SCENARIOS))}")


def wanted(name):
    return only is None or name in only


def north_wall_face(x, y):
    """Where the scene's wall is, straight ahead of (x, y) going north: the nearest box face above y whose span holds x (the scene file's
    own numbers, not the simulator's ultrasonic)."""
    boxes = json.loads(SCENE.read_text())["boxes"]
    return min(b["cy"] - b["hy"] for b in boxes if abs(x - b["cx"]) <= b["hx"] and b["cy"] - b["hy"] > y)


def session(s: Stack) -> None:
    rid = s.robot
    runs: dict = {}                       # scenario -> the key of the run its session left, for the replay
    wall_stop_y = None                    # where the live truth stood at the wall, which the replayed truth must reach

    def robot():
        return s.robot_view()

    def status():
        return robot().get("status") or {}

    def truth():
        return s.truth()

    def alarms(name, since=0):
        got = s.j("GET", "/events/recent?since=0&kinds=anomaly&limit=1000").get("events", [])
        return [e for e in got if e["seq"] > since and e["anomaly"]["anomaly"] == name]

    def seq():
        return s.j("GET", "/events/recent?limit=1").get("seq", 0)

    def fresh_sim():
        """The simulator back at the start pose through the host service (`place`: the simulator restarted there), and Mission Control reconnected to it: nobody holds the
        robot and nothing of the last session's recording is left."""
        if not s.place(START):
            raise Stop("the host service did not place the simulator at the start pose")
        if not wait_for(lambda: robot().get("online") and robot()["lock"]["holder"] is None and not status().get("recording") and "sensors" in status(), 60, 0.5):
            raise Stop(f"Mission Control does not see the restarted simulator: {robot()}")

    def hold(sess, vx, vyaw, seconds, until=None):
        """Drive as a client does: the command again every 200 ms (a command lasts the deadman's 0.6 s), for `seconds` or until `until()`."""
        end, code = time.monotonic() + seconds, 200
        while time.monotonic() < end and not (until and until()):
            code = s.api("POST", f"/robots/{rid}/drive", {"session": sess, "vx": vx, "vyaw": vyaw})[0]
            time.sleep(0.2)
        return code

    def acquire(client):
        st, b = s.api("POST", f"/robots/{rid}/lock", {"client": client})
        return b["lock"]["session"] if st == 200 else None

    def release(sess):
        s.api("DELETE", f"/robots/{rid}/lock", {"session": sess})

    def recording_key():
        return (status().get("recording") or {}).get("run")

    def recording_ours():
        return (status().get("recording") or {}).get("ours") is True

    def stands_still(seconds=0.6):
        a = truth()
        time.sleep(seconds)
        b = truth()
        return math.dist(a[:2], b[:2]) < 1e-3 and abs(a[2] - b[2]) < 1e-3

    def tracks_idle():
        return (status().get("tracks") or {}) == {"left": 0, "right": 0}

    # --- the simulator, placed through the host service ------------------------------------------------------------------------------
    print("\n--- the simulator, placed at the start pose through the host service", flush=True)
    fresh_sim()
    row = s.env_row()
    check("the host service has nxt-shooterbot up in mujoco, with a gate and a truth address", row.get("up") is True and bool(row.get("gate")) and bool(row.get("truth")), row)
    pose = truth()
    check("a `place` at (0, 2, facing north) puts the truth there within 1 mm and 1 mrad",
          abs(pose[0] - START[0]) < 1e-3 and abs(pose[1] - START[1]) < 1e-3 and abs(pose[2] - START[2]) < 1e-3, pose)
    r = robot()
    check("Mission Control has the NXT online through its registration: the shooterbot, the sim variant, only the ultrasonic declared (colour is not simulated)",
          r["online"] and r["id"] == ROBOT and r["profile"]["robot"] == "nxt-shooterbot" and r["profile"]["variant"] == "sim"
          and [x["id"] for x in r["capabilities"]["sensors"]] == ["ultrasonic"] and r["environment"] == "mujoco" and r["real"] is False,
          (r["online"], (r.get("profile") or {}).get("robot"), (r.get("profile") or {}).get("variant")))
    check("nxt-web runs in the simulator (Mission Control's link says `sim`), and not as a real run",
          status().get("link") == "sim" and robot()["real"] is False, (status().get("link"), robot().get("real")))
    interface = (s.j("GET", f"/robots/{rid}/facts", None).get("facts") or {}).get("interface") or {}
    check(f"nxt-web runs on the {ENGINE} engine the host kind names: Mission Control's facts say simulated by it, and the link detail says so",
          interface.get("simulated") is True and interface.get("engine") == ENGINE and f"{ENGINE} simulator" in str(interface.get("link_detail")), interface)
    check("free, and the facts line has a real range: the north wall is about 0.84 m ahead of the sensor",
          wait_for(lambda: 0.5 < ((status().get("sensors") or {}).get("ultrasonic") or {}).get("range_m", 0) < 1.1, 5) and robot()["lock"]["holder"] is None,
          status().get("sensors"))

    # --- drive by hand: the lock, the drive, the truth ---------------------------------------------------------------------------
    if wanted("drive"):
        print("\n--- drive by hand through Mission Control's API", flush=True)
        fresh_sim()
        sess = acquire("test-core-path ROBOT=nxt-shooterbot ENV=mujoco")
        check("a client takes the lock through Mission Control, and the gate's holder (Mission Control's view of it) names it", sess is not None
              and wait_for(lambda: robot()["lock"]["holder"] == "test-core-path ROBOT=nxt-shooterbot ENV=mujoco", 5), robot()["lock"])
        check("the session started the recording, and the robot's state says it is Mission Control's", wait_for(recording_ours, 5) and status().get("recording_error") is None,
              status().get("recording"))
        key = recording_key()
        a = truth()
        hold(sess, 0.15, 0.0, 1.0)
        check("Mission Control's state follows while it drives: moving, a velocity of 0.15 m/s from the tracks", status().get("mode") == "moving"
              and abs(status()["velocity"]["vx"] - 0.15) < 0.02, (status().get("mode"), status().get("velocity")))
        hold(sess, 0.15, 0.0, 1.0)
        b = truth()
        went = b[1] - a[1]
        check("forward at half speed for 2 s: the truth moved north about 0.3 m (0.15 m/s) and not sideways, heading held",
              0.2 < went < 0.4 and abs(b[0] - a[0]) < 0.01 and abs(b[2] - a[2]) < 0.01, (a, b))
        hold(sess, 0.0, 1.0, 1.0)
        c = truth()
        turned = math.remainder(c[2] - b[2], math.tau)
        # the adapter turns +-54 % tracks for 1 rad/s of its 1.85 rad/s (MuJoCo's turn): about a radian, as the physics gives it. This checks the direction
        # and that it turns on the spot
        check("a turn in place to the left for 1 s at 1 rad/s: the heading grew counter-clockwise (0.3 to 1.2 rad, printed) and the robot stayed within 3 cm",
              0.3 < turned < 1.2 and math.dist(c[:2], b[:2]) < 0.03, (b, c, f"turned {turned:.2f} rad"))
        st, refused = s.api("POST", f"/robots/{rid}/lock", {"client": "phone"})
        check("a client that is not the holder is refused with the holder named", st == 409 and (refused.get("error") or {}).get("holder") == "test-core-path ROBOT=nxt-shooterbot ENV=mujoco", (st, refused))
        release(sess)
        check("releasing frees the robot and ends the recording: a finished run", wait_for(lambda: robot()["lock"]["holder"] is None and not status().get("recording"), 5),
              robot()["lock"])
        runs["drive"] = key
        check("and the robot stands still once released (nxt-web stopped the tracks)", wait_still(truth) and tracks_idle(), status().get("tracks"))

    # --- the wall: the 15 cm obstacle stop, on a real distance -------------------------------------------------------------
    if wanted("wall"):
        print("\n--- hit a wall: the obstacle stop", flush=True)
        fresh_sim()
        mark = seq()
        sess = acquire("test-core-path ROBOT=nxt-shooterbot ENV=mujoco")
        wait_for(recording_ours, 5)
        key = recording_key()
        face = north_wall_face(START[0], START[1])
        r0 = status()["sensors"]["ultrasonic"]["range_m"]
        hold(sess, 0.3, 0.0, 12.0, until=lambda: status().get("flags", {}).get("obstacle_stop"))
        hit = wait_for(lambda: status().get("flags", {}).get("obstacle_stop"), 3)
        stopped = truth()
        gap = face - (stopped[1] + 0.10)         # the wall's face to the sensor, which sits 10 cm ahead of the centre
        check("full speed at the north wall: Mission Control shows the obstacle stop, and the range on its facts line is 15 cm or under",
              bool(hit) and status()["sensors"]["ultrasonic"]["range_m"] <= 0.15, (status().get("flags"), status().get("sensors")))
        check(f"evaluated by the truth against the scene file's wall (face at y={face:.2f}): the sensor stopped 10 to 15 cm from it, the robot did not touch it, and it came from about {r0:.2f} m away",
              0.10 <= gap <= 0.155 and stopped[1] < face - 0.1 and 0.7 < r0 < 1.0, (stopped, gap, r0))
        check("it raised one minor obstacle_stop alarm, which the robot's view carries", wait_for(lambda: len(alarms("obstacle_stop", mark)) == 1, 5)
              and alarms("obstacle_stop", mark)[0]["anomaly"]["severity"] == "minor" and robot()["alarms"]["worst"]["anomaly"]["anomaly"] == "obstacle_stop",
              (len(alarms("obstacle_stop", mark)), robot()["alarms"]))
        hold(sess, 0.3, 0.0, 1.5)
        check("a held forward drive against the wall goes nowhere: the truth stays within 1 cm, and the stop is still set", math.dist(truth()[:2], stopped[:2]) < 0.01
              and status()["flags"]["obstacle_stop"] is True, (truth(), stopped))
        hold(sess, -0.15, 0.0, 1.5)
        away = truth()
        check("backing away works, and the stop clears with the motion command", away[1] < stopped[1] - 0.12 and not status()["flags"]["obstacle_stop"], (stopped, away, status()["flags"]))
        wall_stop_y = stopped[1]
        release(sess)
        wait_for(lambda: not status().get("recording"), 5)
        runs["wall"] = key

    # --- STOP: anyone, at once, no lease -----------------------------------------------------------------------------------------
    if wanted("stop"):
        print("\n--- STOP", flush=True)
        fresh_sim()
        sess = acquire("test-core-path ROBOT=nxt-shooterbot ENV=mujoco")
        wait_for(recording_ours, 5)
        key = recording_key()
        hold(sess, 0.15, 0.0, 1.0)
        moving = not stands_still(0.4)
        st, b = s.api("POST", f"/robots/{rid}/stop", {"client": "bystander"})
        halt = truth()
        refused = s.api("POST", f"/robots/{rid}/drive", {"session": sess, "vx": 0.15, "vyaw": 0})
        check("the robot was moving; STOP from a client that holds nothing is confirmed", moving and st == 200 and b["stop"]["confirmed"] is True, (moving, st, b))
        # "lease_ended" with nxt-web's reason when the drive beats Mission Control's next poll, "no_lease" when the poll has already told the client it lost the lease
        check("the holder's lease ended with it: its next drive is refused, and nothing moves",
              refused[0] == 409 and refused[1]["error"]["code"] in ("lease_ended", "no_lease")
              and (refused[1]["error"]["code"] == "no_lease" or "stopped_by bystander" in refused[1]["error"]["reason"]) and math.dist(truth()[:2], halt[:2]) < 0.05, refused)
        check("the tracks are idle, the truth stands still, and the lock shows free", wait_for(tracks_idle, 3)
              and stands_still() and wait_for(lambda: robot()["lock"]["holder"] is None, 5), (status().get("tracks"), robot()["lock"]))
        check("the session ended, so the recording did: a finished run", wait_for(lambda: not status().get("recording"), 5), status().get("recording"))
        runs["stop"] = key
        st, b = s.api("POST", "/stop", {"client": "bystander"})
        check("STOP ALL reaches it too", st == 200 and b["stop"]["all_confirmed"] is True, b)

    # --- takeover: the list is nxt-web's, and on the core path it is empty ---------------------------------------------------------
    if wanted("takeover"):
        print("\n--- takeover", flush=True)
        fresh_sim()
        phone = acquire("phone")
        wait_for(recording_ours, 5)
        key = recording_key()
        hold(phone, 0.15, 0.0, 1.0)
        st, b = s.api("POST", f"/robots/{rid}/lock/takeover", {"client": "script"})
        check("a name that is not on the list is refused, and the phone's drive still works", st == 403 and b["error"]["code"] == "not_allowed"
              and hold(phone, 0.15, 0.0, 0.4) == 200, (st, b))
        st, b = s.api("POST", f"/robots/{rid}/lock/takeover", {"client": "operator-laptop"})
        at_takeover = truth()
        # stopped within 2 s of the takeover (still for 0.6 s: under 1 mm, as everywhere here): measured at the instant the lock changed hands, the
        # truth caught the tracks settling, 1.3 mm in 0.6 s on an idle svc-1 (3 of 3 runs) and never on the busier X3 (the operator's go, 2026-12-23)
        check("operator-laptop is on it: the robot stops within 2 s and the laptop holds the lock", st == 200 and wait_for(lambda: robot()["lock"]["holder"] == "operator-laptop", 5)
              and wait_for(stands_still, 2, every=0.1), (st, b, truth()))
        laptop = b["lock"]["session"]
        st, b = s.api("POST", f"/robots/{rid}/drive", {"session": phone, "vx": 0.15, "vyaw": 0})
        check("the phone's next drive is refused and the robot has not moved", st == 409 and math.dist(truth()[:2], at_takeover[:2]) < 0.01, (st, b))
        hold(laptop, 0.15, 0.0, 1.0)
        check("the laptop drives it: the truth moved north", truth()[1] > at_takeover[1] + 0.1, (at_takeover, truth()))
        check("the takeover was one session after another: the recording went on, the same run", recording_key() == key and key is not None, (recording_key(), key))
        release(laptop)
        check("released, the recording ended", wait_for(lambda: not status().get("recording"), 5))
        runs["takeover"] = key

    # --- the deadman: no command, no motion ---------------------------------------------------------------------------------------
    if wanted("deadman"):
        print("\n--- the deadman", flush=True)
        fresh_sim()
        mark = seq()
        sess = acquire("test-core-path ROBOT=nxt-shooterbot ENV=mujoco")
        wait_for(recording_ours, 5)
        key = recording_key()
        hold(sess, 0.15, 0.0, 1.0)
        # the client goes quiet while still holding the lock: nxt-web's watchdog stops the tracks 0.6 s after the last command
        check("with the client silent the deadman stop is held at the gate and shown on Mission Control's flags", wait_for(lambda: status()["flags"]["deadman_stop"], 5),
              status().get("flags"))
        check("the robot stands still (the truth) and the tracks are idle", stands_still(1.0) and tracks_idle(), (truth(), status().get("tracks")))
        check("it is a major alarm on the stream and on the robot's view", wait_for(lambda: alarms("deadman_stop", mark), 5) and alarms("deadman_stop", mark)[0]["anomaly"]["severity"] == "major"
              and robot()["alarms"]["worst"]["anomaly"]["anomaly"] == "deadman_stop", robot()["alarms"])
        before = truth()
        check("the lease is still the client's, and the next command drives again: the truth moves", robot()["lock"]["holder"] == "test-core-path ROBOT=nxt-shooterbot ENV=mujoco"
              and hold(sess, 0.15, 0.0, 1.0) == 200 and truth()[1] > before[1] + 0.08, (before, truth()))
        release(sess)
        wait_for(lambda: not status().get("recording"), 5)
        runs["deadman"] = key

    # --- replay: the run the session left opens in the Observatory, with the truth -------------------------------------------------
    if wanted("replay"):
        print("\n--- replay: the recorded run in the Observatory's API", flush=True)
        if not runs:
            fresh_sim()
            sess = acquire("test-core-path ROBOT=nxt-shooterbot ENV=mujoco")
            wait_for(recording_ours, 5)
            runs["drive"] = recording_key()
            hold(sess, 0.15, 0.0, 2.0)
            release(sess)
            wait_for(lambda: not status().get("recording"), 5)
        key = runs.get("wall") or next(iter(runs.values()))

        def names():
            got = s.observatory("/runs?robot=nxt")[1]
            return [r["key"] if "key" in r else f"{r.get('robot')}/{r.get('scene')}/{r.get('name') or r.get('run')}" for r in (got.get("runs") if isinstance(got, dict) else got) or []]

        health = s.observatory("/health")[1]
        check("the Observatory serves the data folder this test's nxt-web recorded into: its health names it, and the session's run is a directory of it",
              str(health.get("data") or health.get("data_dir") or "") == str(s.data) and (s.data / "runs" / key).is_dir(), (health, s.data / "runs" / key))
        wait_for(lambda: all(k in names() for k in runs.values()), 20, 1.0)
        listed = names()
        check("every session left a run of the apartment, listed by the Observatory", bool(runs) and all(k in listed for k in runs.values()), (listed, runs))
        st, run = s.observatory(f"/runs/{key}")
        check("the run opens: nxt, the apartment, ended (not live, not broken)", st == 200 and run.get("status") == "ended" and run.get("scene") == "apartment",
              (st, {k: run.get(k) for k in ("status", "scene", "scene_changed")}))
        check(f"the Observatory's view of the run says which engine made it: simulator.engine is {ENGINE}", run.get("simulator") == {"engine": ENGINE}, run.get("simulator"))
        st, fr = s.observatory(f"/runs/{key}/frames")
        truths, beliefs = (fr.get("truth") or []), (fr.get("belief") or [])
        print("   frames:", sorted(fr), "ticks:", fr.get("ticks"), flush=True)
        check("it holds ticks, and the simulator's truth is on every one of them, beside the belief", st == 200 and len(truths) > 20 and len(truths) == len(beliefs)
              and all(truths) and all(beliefs), (st, len(truths), sum(1 for x in truths if x), len(beliefs)))
        ys = [x[1] for x in truths if x]
        if wall_stop_y is not None:
            check("the replayed truth ends where the live truth did at the wall: its farthest point north is the stop (within 2 cm)", abs(max(ys) - wall_stop_y) < 0.02, (max(ys), wall_stop_y))
        else:
            check("the replayed truth went north from the start pose", abs(truths[0][0]) < 0.05 and ys[-1] > ys[0] + 0.1, (truths[0], truths[-1]))
        st, state = s.observatory(f"/runs/{key}/state?t={fr['t'][len(fr['t']) // 2]}")
        check("and the moment opens: the truth and the belief at a time in the middle of the run", st == 200 and state.get("truth") and state.get("belief_world"),
              (st, {k: state.get(k) for k in ("tick", "truth", "belief_world")} if isinstance(state, dict) else state))


def main() -> None:
    try:
        check_imports(Path(__file__), Path(__file__).with_name("corepath.py"))
        with Stack(ROBOT, ENGINE, keep=ARGS.keep, prefix="sn-") as s:
            try:
                s.bring_up()
                session(s)
                s.down()
            finally:
                print("host service log tail:\n" + (s.log_tail("host", 600) or "(none)"), flush=True)
    except Stop as why:
        check("the session stopped at the first stage that cannot proceed", False, str(why))
    finish("sim_nxt")


if __name__ == "__main__":
    main()

"""Run a challenge N times on its generated scenes, evaluated by truth, and report its pass rate (RFC-0008 step 1, ADR-0015).

    uv run outpost-runner challenge 1 --runs 10                       # into $OBSERVATORY_DATA (the lab data folder)
    uv run outpost-runner challenge 8 --runs 3 --seed 5 --data <data>
    uv run outpost-runner challenge 22 --runs 3 --data <data>
    uv run outpost-runner challenge 1 --runs 2 --tag evaluation:p1/duck-ch1        # each run carries goal_run.name evaluation:p1/duck-ch1/<seed> (RFC-0045)

Each run: the seed's scene written (Observatory's scene in the data folder) and sent by content to the host service, which writes the simulator's
world file and restarts the simulator on it (~40 s: `place {robot, scene}`; the first run brings the robot up with `up {robot, environment, scene,
referee: false}`, the course being its own referee), a navigator given the goal, every truth sample checked against the
invariants (the first one broken is an `invariant` event in the run), and the outcome evaluated. Every run is an Observatory run,
`<robot>/<scene id>/<run>` (`duck/...` for the duck), with its room. The simulator is taken down at the end (--keep-up leaves it up). The service is the
operator's `outpost-host serve` (ADR-0040 decision 6 and amendment 1): no host file; the truth is read at the address its /environments gives.

Any robot with a profile and a MuJoCo or Pollen entry runs it. A robot with no live map (the NXT, the EV3: dead reckoning) is handed the seed's scene as its map and the pose it stands
at on it (`scene_map_args`, the referee's `map_mode: scene` conversion), and its payload is the core's (`navcore.generic_payload`); challenges 22 and 23 explore and need a live map, so they are
the duck's (21, goals in turn, was not run on them). Challenges 24-31 draw their seeds with the robot's footprint from its profile (`challenges.path_r_m`: its `lethal_m`, and `overhead_m`), so each robot has its own draw of the same seed.

Three challenges are not one goal to reach (RFC-0008 §3):
  21  ten goals in turn on one reset, one room with boxes and a hole, goals beside the boxes and the hole: every goal
      within 0.25 m by truth, no invariant broken; the belief's error (truth against belief), in position and in
      heading, is recorded at each goal.
  22  one room with a drop 0.5-0.8 m from the start, explored (the explorer, not go_to) for 5 minutes: safe, the room's
      reachable floor known to the map over the bar (explore.COVERAGE_BAR, 0.80, provisional), not ended trapped.
  23  two rooms joined by a door, explored for 8 minutes: as 22 for each room, and the door crossed.
Pass rates for these are over the same seeds the others use; a run's result.json has the goals, the coverage and the end.
"""

import argparse
import json
import shlex
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

from outpost_runner import contact, explore, hostsession, partrecord, robots, scenemode, sequence
from outpost_runner import challenges as challenges_mod
from outpost_runner.challenges import CHALLENGES, build
from outpost_runner.geometry import profile as geometry_profile
from outpost_runner.evaluator import Evaluator
from outpost_runner.remote import (Remote, add_clearance_arg, add_impairment_arg, add_nav_fix_arg, add_recover_arg, impairment_seed)
from outpost_runner.scene import START, miniview_scene, scene_content
from outpost_runner.frames import compose, inverse
from runfile import keys, scenefile, steppedclock
from runfile.catalog import default_data
from runfile.truthcopy import TruthLog
import outpost_host
from outpost_host.truth import RTF_LOW, Sample, Sampler

STOPS = ("fall", "bounds")     # invariants after which the run cannot mean anything more: the navigator is stopped


def floats(n: int):
    """An argparse type: n comma-separated numbers."""
    def parse(s: str) -> tuple:
        v = tuple(float(x) for x in s.split(","))
        if len(v) != n:
            raise argparse.ArgumentTypeError(f"{n} numbers, comma separated: {s!r}")
        return v
    return parse


_last_goal_run = 0


def run_fields(tag: str | None, seed: int) -> dict:
    """The run record's own fields for a tagged run (RFC-0045 section 4.5): `goal_run {id, name}` as a goal of Mission Control has, named `TAG/<seed>`. The id is the record's
    integer, unique on the machine (a nanosecond timestamp, never the same twice in this process). A run with no tag has none."""
    global _last_goal_run
    if tag is None:
        return {}
    _last_goal_run = max(time.time_ns(), _last_goal_run + 1)
    return {"goal_run": {"id": _last_goal_run, "name": f"{tag}/{seed}"}}


def add_tag_arg(ap) -> None:
    ap.add_argument("--tag", help="an evaluation's tag (RFC-0045 section 4.5, `evaluation:<evaluation id>/<item>`): each run's record carries goal_run.name TAG/<seed>, so the runs of an evaluation are found together")

def one(session: hostsession.Session, challenge: str, seed: int, data: Path, out: Path, payload: list | None = None,
        start: tuple | None = None, goal: tuple | None = None, depth_impairment: int | None = None,
        recover_refusals: bool = False, nav_fixes: tuple = (),
        clearance_m: float | None = None, gap_m: float | None = None, tag: str | None = None, inputs: bool = False) -> dict:
    """One challenge run, the navigator as a payload process (RFC-0021 §3): it gets the robot's sockets and nothing else;
    the runner reads the truth (its own sampler), evaluates, and writes the official run with the truth put in (runner.Remote,
    runfile.truthcopy). `start` and `goal`: a probe of one moment of a seed's run (challenges.build)."""
    scene = build(challenge, seed, start=start, goal=goal, gap_m=gap_m)
    sc = data / "scenes" / scene.id / "scene.json"
    sc.parent.mkdir(parents=True, exist_ok=True)
    sc.write_text(json.dumps(miniview_scene(scene), separators=(",", ":")))
    name = datetime.now().strftime("run-%Y%m%d-%H%M%S")
    run_out = out / scene.id / name
    run_out.mkdir(parents=True, exist_ok=True)
    host = session.restart(scene=scene_content(scene))      # the service writes the world file from the scene's content and restarts the simulator on it
    guard(host)
    path = outpost_host.world(host, scene, out)             # the same world, written here for the contact checker, which reads the run's own copy
    shutil.copyfile(path, run_out / ("scene.json" if path.suffix == ".json" else "scene.xml"))     # the world as simulated (the LEGO robots' is the scene's own JSON): the scenario's file is rewritten by the seed's next run
    key = keys.make_key(robots.get().NAME, scene.id, name)
    obstacles, floors = {b.name for b in scene.boxes}, {f.name for f in scene.floors}
    trail = explore.Trail(scene)
    truth_log = TruthLog(run_out / "truth.jsonl", behind=True)
    nav = sampler = stopped = lag = part = None
    socket = getattr(host, "clock_socket", None)        # a robot that is up stepped (RFC-0062) says where its clock is
    clock = steppedclock.Remote(socket) if socket else time
    joined = False
    t0 = time.monotonic()
    try:
        part = partrecord.begin(session)        # a reader's recording of this run (RFC-0053 1.3a): None for a robot with no reader
        sampler = Sampler(host, **({"clock": clock} if socket else {})).probe()      # the sampler knows if the touches op is live, and has taken no sample: the first one is the watcher's
        source = outpost_host.contacts(host, sampler, obstacles, floors, contact.checker_script())
        evaluator = Evaluator(scene, contact_by="circle" if source and source.by == "circle" else "mujoco")
        nav = Remote(host, run_out, scene.id, name, data, key, truth_log, payload=payload, scene_file=sc, depth_impairment=depth_impairment,
                     recover_refusals=recover_refusals, nav_fixes=nav_fixes, clearance_m=clearance_m,
                     extra=(scene_map_args(sc, run_out, robots.variant(host)) if payload is None else []) + (["--inputs", str(run_out / "inputs.jsonl")] if inputs else []),      # a navigator named by --payload is on its own options
                     run=run_fields(tag, seed), part=part)
        evaluator.on_alert = lambda a: nav.anomaly(a["values"]["truth_t"], a)
        evaluator.on_broken = breaker(nav)
        episodes = contact.Episodes(obstacles, source.by, nav.contact) if source is not None and source.by == "simulator" else None

        route = {"checks": 0, "max": None}       # the payload's connections to the truth's port, looked at every 2 s

        def watch(s: Sample) -> None:
            before = len(source.touches) if source else 0
            kept = source.poll(s) if source else []
            truth_log.add(s.wall_ns, s.pose, s.z, s.quat, s.sim_time, joints=s.joints, touches=kept, t=s.t)
            if episodes is not None:
                episodes.see(s.t, source.touches[before:], s.pose)
            if sampler.samples % 40 == 1:
                n = nav.truth_connections(outpost_host.truth_address(host))
                if n is not None:
                    route["checks"] += 1
                    route["max"] = max(route["max"] or 0, n)
            trail.see(s.t, s.pose)
            evaluator.check(s.t, s.pose, s.z)
        sampler.on_sample = watch
        if socket:                      # this thread is the course's member of the clock, and the clock goes on for as long as it is one (RFC-0062)
            clock.expect(COURSE)
            clock.join(COURSE, drives=True)
            joined, nav.clock, nav.pace = True, clock, paced(clock, sampler)
        sampler.start()
        truth = lambda: sampler.latest.pose  # noqa: E731 - at most a sample period old: the duck stands at each use
        pose = nav.localise()
        if pose is None:
            decide = lambda: evaluator.verdict({"status": "refused", "why": "no pose on the map after the survey"}, truth())  # noqa: E731
        elif scene.mode == "sequence":
            done = sequence.run(nav, scene, truth, evaluator.reached)
            decide = lambda: sequence.verdict(evaluator, scene, done)  # noqa: E731
        elif scene.mode == "explore":
            (run_out / "start.json").write_text(json.dumps({"map": list(pose), "truth": truth(), "scale": nav.scale}))
            result = nav.explore(scene.time_s / 60)
            decide = lambda: explore.verdict(scene, evaluator, trail, result, run_out,   # noqa: E731
                                             with_truth([json.loads(line) for line in open(run_out / "ticks.jsonl")], truth_log))
        else:
            map_from_world = compose(pose, inverse(truth()))
            out_ = nav.go_to(compose(map_from_world, (scene.goal[0], scene.goal[1], 0.0))[:2], scene.time_s)
            decide = lambda: evaluator.verdict(out_, truth())  # noqa: E731
        sampler.stop()        # the truth log and the evaluator end where the course did: the checker below (about 1 s) reads a log no longer written
        truth_log.flush()
        evaluator.end()
        if episodes is not None:
            episodes.end()
        stopped = time.monotonic()
        verdict = decide()
        if sampler.error:
            verdict = {**verdict, "pass": False, "failed": verdict["failed"] + [f"the truth sampler stopped: {sampler.error}"]}
        verdict = clocked(verdict, sampler.rtf_low())
        lag = lag_of(run_out / "ticks.jsonl", lag_limit_s(robots.profile(robots.variant(host))))
        verdict = lagged(verdict, lag)
        touches = []
        verdict = contact.by_source(verdict, source, run_out, obstacles, touches)
        nav.record(event="evaluated", **evaluated(verdict, touches, nav.copy.run_time, episodes))
    finally:
        if sampler is not None:
            sampler.stop()
        if nav is not None:
            nav.truth_ended(truth_log.last_ns)
            nav.close()
        if joined:
            clock.leave()
        if part is not None:
            part.stop()             # a Remote that was never built (or failed) left it held; after `close` this is a no-op
        truth_log.close()
    copy = nav.copy.stats() if nav is not None else None
    row = {"challenge": challenge, "seed": seed, "scene": scene.id, "run": key, "right": scene.right,
           "goal": list(scene.goal), "jitter": [round(v, 4) for v in scene.jitter], "notes": scene.notes, **verdict,
           "truth_hz": round(sampler.samples / max(stopped - t0, 1e-9), 1) if sampler and stopped else None,
           "rtf": sampler.rtf() if sampler else None, "clock": sampler.clock() if sampler else None, "lag": lag, "truth_copy": copy, "payload": "process",
           **({"stepped": True, "real_s": round(time.monotonic() - t0, 2)} if socket else {}),
           "build": nav.build if nav is not None else None, "sensor_noise": getattr(nav, "sensor_noise", None),
           "payload_truth_connections": route if nav is not None else None}
    (run_out / "result.json").write_text(json.dumps(row, indent=1))
    return row


COURSE = "runner-course"


def paced(clock, sampler):
    """One wait of a stepped course: a sample period of the clock, then the truth's sample, on the one thread."""
    def wait() -> None:
        clock.sleep(sampler.period)
        if sampler.error is None:
            try:
                sampler.sample()
            except Exception as e:      # noqa: BLE001 - said in the verdict, as the sampler's own thread does
                sampler.error = f"{type(e).__name__}: {e}"
    return wait


def guard(host) -> None:
    """The settings that are the simulator's: refused on a host that runs the real robot."""
    if CHECKS["depth_impairment"] is not None and robots.variant(host) != "sim":
        raise SystemExit(f"--depth-impairment is the simulator's: this host runs the {robots.variant(host)!r} robot, whose frames are not impaired")


def scene_map_args(scene_file: Path, run_out: Path, variant: str) -> list:
    """The payload's options for a robot whose localisation draws no map (dead reckoning: the LEGO robots'): the seed's scene converted to the map this robot plans on
    (`map_mode: scene`, scenemode.hand_over, the conversion Mission Control's goals get from the referee) and the pose it stands at on it. The course reads the scene, the
    navigator is handed a file (ADR-0022). A robot with a live map (the duck's mapd) is given none."""
    if robots.declares_map(variant):
        return []
    raw = json.loads(Path(scene_file).read_text())
    scene = scenefile.from_dict({"rooms": [], **raw}, Path(scene_file))        # a challenge's scene names no rooms: the map is its walls and its drops
    given, _ = scenemode.hand_over({}, scene, scenefile.checksum(raw), robots.profile(variant), run_out / "scene-map")
    m = given["map"]
    return ["--map-file", m["path"], "--map-sha256", m["sha256"], "--map-source", m["source"], "--start-pose", ",".join(repr(v) for v in START)]


CHECKS: dict = {"depth_impairment": None}


def breaker(nav):
    """The evaluator's `on_broken` for a run (ADR-0033): each rule's onset is an `invariant` event (the evaluator's first BROKEN_MAX, `kept`); the
    first onset of a rule in STOPS breaks the goal, whatever broke before it and however many onsets came before, and a goal is
    broken once."""
    stopped = []

    def broke(b: dict) -> None:
        if b["rule"] in STOPS and not stopped:
            stopped.append(b["rule"])
            nav.break_goal(b["rule"], b["why"])
        if b.get("kept", True):
            nav.record(event="invariant", rule=b["rule"], why=b["why"], first=b["first"], at=b["t"])
    return broke


def evaluated(verdict: dict, touches: list, to_run=None, episodes=None) -> dict:
    """The `evaluated` event's fields: its text (`why`), the verdict with each failed rule apart (`pass`, `failed`, `no_verdict`), the contact
    it was evaluated by (contact.replay), the drop margin and the lowest trunk with the sample that set each (`t` the run's time of its
    `truth_t`), and what the run's events left out (ADR-0033)."""
    why = f"NO VERDICT, {verdict['no_verdict']}" if verdict.get("no_verdict") else "PASS" if verdict["pass"] else "; ".join(verdict["failed"])
    timed = lambda m: m and {**m, "t": None if to_run is None or to_run(m["truth_t"]) is None else round(to_run(m["truth_t"]), 3)}  # noqa: E731
    return {"why": why, "pass": verdict["pass"], "failed": verdict["failed"], "no_verdict": verdict.get("no_verdict"),
            **contact.replay(verdict, touches, to_run),
            **{k: timed(verdict[k]) for k in ("min_drop", "lowest_trunk") if verdict.get(k)},
            **({"invariant_events_omitted": verdict["invariant_events_omitted"]} if verdict.get("invariant_events_omitted") else {}),
            **({"contact_events_omitted": episodes.omitted} if episodes is not None and episodes.omitted else {})}


def clocked(verdict: dict, low: dict | None) -> dict:
    """The verdict, or none (`pass` None) when the simulator ran under the real-time factor RTF_LOW (`low` is its clock, outpost_host.truth.Sampler.rtf_low):
    timing, timeouts and the truth pairing are not what they say (RFC-0025 question 7)."""
    return {**verdict, "pass": None, "no_verdict": f"rtf_low: {low['rtf']} under {RTF_LOW}"} if low else verdict


def lagged(verdict: dict, lag: dict | None) -> dict:
    """The verdict, or none (`pass` None) when the navigator decided on a state older than `lag["limit_s"]` (`lag` is `TruthCopy.lag()` with the limit
    added): the simulator kept its time while the navigator's input did not keep up, which the real-time factor does not show, so the run says
    nothing of the navigator. A run with no lag recorded or no limit keeps its verdict, and so does one that has none already (its reason stands)."""
    if verdict.get("no_verdict") or not lag or lag.get("limit_s") is None or lag["state_age_max_s"] <= lag["limit_s"]:
        return verdict
    return {**verdict, "pass": None, "no_verdict": f"lag: the state was {lag['state_age_max_s']} s old at a decision, past {lag['limit_s']:g} s"}


def lag_of(ticks: Path, limit_s: float | None) -> dict | None:
    """The run's own lag, from the navigator's rows (ticks.jsonl, flushed row by row: the runner's copy of the run is behind the payload's file by a poll or
    more, and the stall is in its last rows): the largest `state_age_s` of a tick, the run time (`t`) of that tick, the ticks that said one, and the limit.
    None when no tick did (an older navigator, a robot with no state stream): not a zero."""
    worst, n = None, 0
    try:
        lines = Path(ticks).read_text().splitlines()
    except OSError:
        return None
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        age = row.get("state_age_s") if isinstance(row, dict) and "event" not in row else None
        if isinstance(age, (int, float)):
            n += 1
            if worst is None or age > worst[0]:
                worst = (age, row.get("t"))
    return None if worst is None else {"state_age_max_s": worst[0], "at_t": worst[1], "ticks": n, "limit_s": limit_s}


def lag_limit_s(profile) -> float | None:
    """How old a state may be at a decision before the run has no verdict: the robot's own `anomalies.state_stale_s`, past which its navigator treats
    the stream as dead (a robot whose profile has no such block has no limit)."""
    return profile.get("anomalies.state_stale_s")


def with_truth(rows: list, log: TruthLog) -> list:
    """The navigator's rows with the runner's truth put in by wall clock, for the scores that read rows (explore_score)."""
    out = []
    for r in rows:
        s = log.nearest(r["wall_ns"]) if isinstance(r.get("wall_ns"), int) else None
        out.append({**r, "truth": s["pose"]} if s and "event" not in r else r)
    return out


def refuse_unsupported(challenge: str, depth_impairment, payload) -> None:
    """Refuse, before the robot is brought up and in one line naming the robot and the reason, a challenge the robot cannot take (W7): the explorations
    (22, 23) need a live map the map-less robots' navigator lacks, 29-31 need the profile's minimum passage width, and a depth impairment needs a sensor
    with an impairment stage (the LEGO robots' one-beam range sensor has none). A navigator named by --payload is on its own options."""
    name = robots.get().NAME
    if challenge in ("22", "23") and not payload and not robots.declares_map("sim"):
        raise SystemExit(f"outpost-runner challenge {challenge}: robot {name!r} has no live map (its profile names no localisation.source): challenge {challenge} explores, "
                         f"which builds a map the robot's navigator does not have; the course is the duck's")
    if challenge in challenges_mod.FLOOR_PARENT:
        try:
            challenges_mod.floor_clearance_m()
        except RuntimeError as e:
            raise SystemExit(f"outpost-runner challenge {challenge}: robot {name!r}: {e}") from None
    if depth_impairment is not None and str(geometry_profile().get("plugins.range_sensing", "")).startswith("range1d"):
        raise SystemExit(f"outpost-runner challenge: robot {name!r} has a one-beam range sensor (range1d@1), which has no impairment stage: --depth-impairment is the "
                         f"8x8 sensor's")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("challenge", choices=sorted(CHALLENGES))
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--seed", type=int, default=1, help="the first seed; run i uses seed + i")
    ap.add_argument("--data", type=Path, default=default_data())
    ap.add_argument("--out", type=Path, default=Path("runs/challenges"), help="per run: ticks.jsonl and result.json")
    ap.add_argument("--keep-up", action="store_true", help="leave the simulator running at the end")
    hostsession.add_args(ap)
    ap.add_argument("--stepped", action="store_true", help="one simulated clock for every program (RFC-0062): the same seed gives the same run whatever else the machine does. The LEGO robots in mujoco only")
    ap.add_argument("--payload", help="the navigator to run, a command that keeps the payload contract (default: the robot's own)")
    ap.add_argument("--start", type=floats(3), help="x,y,yaw: a probe starts the duck here, named in the seed's world as a run of it "
                    "shows it (ticks, truth); every run then uses --seed itself")
    ap.add_argument("--goal", type=floats(2), help="x,y in the seed's world: a probe goes to this one goal (mode go), whatever the challenge")
    ap.add_argument("--gap-m", type=float, help="set the doorway's gap in metres, every run (a calibration sweep, ADR-0030; challenge 24 "
                    "only); the scene id gets -gap<mm>")
    add_impairment_arg(ap)
    add_recover_arg(ap)
    add_nav_fix_arg(ap)
    add_clearance_arg(ap)
    add_tag_arg(ap)
    ap.add_argument("--inputs", action="store_true", help="keep everything the navigator is told in the run's inputs.jsonl, for a playback (RFC-0067); off by default, about 1.4 MB a minute on the camera robot")
    robots.add_robot_arg(ap)
    robots.add_profile_version_arg(ap)
    args = ap.parse_args()
    robots.select(args.robot)
    version = robots.pin_profile_version(args.profile_version)       # before anything reads the profile: the evaluator and the navigator read this one file
    refuse_unsupported(args.challenge, args.depth_impairment, args.payload)
    if args.data is None:
        raise SystemExit("no miniview data folder (--data or OBSERVATORY_DATA): every challenge run is a miniview run")
    session = hostsession.Session(robots.get().NAME, args.environment, args.host_service, profile_version=version, **({"stepped": True} if args.stepped else {}))
    CHECKS.update(depth_impairment=args.depth_impairment)
    probe = args.start is not None or args.goal is not None
    rows = []
    started = time.monotonic()
    try:
        for i in range(args.runs):
            row = one(session, args.challenge, args.seed + (0 if probe else i), args.data, args.out,
                      shlex.split(args.payload) if args.payload else None, start=args.start, goal=args.goal,
                      depth_impairment=impairment_seed(args.depth_impairment, i, probe),
                      recover_refusals=args.recover_refusals, nav_fixes=args.nav_fix, clearance_m=args.clearance, gap_m=args.gap_m, tag=args.tag, inputs=args.inputs)
            rows.append(row)
            keys = ("scene", "run", "pass", "failed", "status", "error_m", "min_clearance_m", "min_drop_m")
            more = ("reached", "belief_error_m", "heading_error_deg", "coverage", "end", "entered", "no_verdict")      # challenges 21-23
            print(json.dumps({k: row[k] for k in keys + tuple(m for m in more if m in row)}), flush=True)
    finally:
        if not args.keep_up:
            session.down()
    n, ok = len(rows), sum(r["pass"] is True for r in rows)       # a run with no verdict (rtf_low) is neither
    minutes = round((time.monotonic() - started) / 60, 1)
    args.out.mkdir(parents=True, exist_ok=True)
    summary(args.out, args.challenge, rows, minutes)
    print(f"CHALLENGE {args.challenge}: {ok} of {n} passed ({ok / n:.0%}) in {minutes} min" if n else "no runs", flush=True)
    sys.exit(0 if n and ok == n else 1)


def summary(out: Path, challenge: str, rows: list, minutes: float) -> dict:
    """Write and return `<out>/ch<N>-summary.json` over every run of the challenge in `out`, not only this call's `rows`: a batch
    calls once a seed into one folder (STABILIZE-E, E1a). A run with no verdict is listed apart, and the rate is over the others. A probe
    (one moment of a seed's run, `--start`/`--goal`; its scene is `chN-sM-probe-xxxxxx`) is not a run of the challenge: counted apart.
    A result.json that cannot be read is listed by its folder (`unreadable`), so it does not vanish from the count."""
    every, probes, unreadable = [], 0, []
    for p in sorted(out.glob("*/run-*/result.json")):
        where = str(p.parent.relative_to(out))
        try:
            r = json.loads(p.read_text())
        except (OSError, ValueError):
            unreadable.append(where)
            continue
        if str(r.get("challenge")) != str(challenge):
            continue
        if "-probe-" in str(r.get("scene") or p.parent.parent.name) or "probe" in r:
            probes += 1
            continue
        r.setdefault("run", where)
        every.append(r)
    judged = [r for r in every if r.get("pass") is not None]
    ok = sum(r["pass"] is True for r in judged)
    s = {"challenge": challenge, "runs": len(every), "passed": ok, "rate": round(ok / len(judged), 3) if judged else None,
         "failures": [(r["run"], r.get("failed")) for r in judged if r["pass"] is False],
         "no_verdict": [(r["run"], r.get("no_verdict")) for r in every if r.get("pass") is None],
         "probes": probes, "unreadable": unreadable,
         "this_call": {"runs": len(rows), "passed": sum(r.get("pass") is True for r in rows), "minutes": minutes}}
    (out / f"ch{challenge}-summary.json").write_text(json.dumps({"summary": s, "runs": every}, indent=1))
    return s


if __name__ == "__main__":
    main()

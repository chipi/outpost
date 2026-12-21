"""An evaluation's goal items (RFC-0045 Amendment 2): the LEGO robots given one goal through the door gap, from a placed start, on the arm's private host service.

For each item the robot is brought up in its environment (with its referee, as Mission Control brings it up); for each repeat the evaluation does what Mission Control does and nothing it
does not: `runner.place` the start pose and read `runner.status` until the robot is placed, `goal.start` with the body `runfile.goalspec.start_spec` builds (the one Mission Control's
goal runs send) tagged `evaluation:<evaluation id>/<item>/<n>` in its `goal_run`, `goal.status` to its end, then the simulator's truth (`runner.truth`) for the final error. The referee writes the
run (the Observatory's, with the tag in its record); this module judges nothing more than the verdict a row of evaluation.json carries:

  pass        the goal ended `reached` (or `done`) and the truth is within the profile's `evaluator.reached_m` of the goal: reached by the simulator's truth, not the navigator's belief
  fail        any other end, a belief of reached with the robot farther than that, or a goal that outran its time limit and the harness's margin (cancelled; state `unfinished`)
  refused     the placement failed, or the referee or the navigator refused the goal: the reason is kept, an outcome of its own
  no_verdict  the referee found the run's clock too slow to judge (rtf_low)
  missing     the robot did not come up, or the item did not run

The navigator is given nothing but the goal's body (ADR-0022); the truth is read from the referee, which holds the truth port's token."""

from __future__ import annotations

import json
import math
import os
import socket
import time
from datetime import datetime
from pathlib import Path

from outpost_runner import hostsession, evaluation_load, privatehost, scenemode
from outpost_runner import challenge as course
from outpost_runner.placement import TOKEN_ENV, HostService, Refused
from runfile import goalspec, scenefile
from runfile.navcontract import ENDS, SUCCESS, ContractError, check_hello, speaks

UP_S = 420.0                # a bring-up: the simulator, the gate, the connector, the referee
DOWN_S = 120.0
PLACE_S = 300.0             # a placement: a simulator restart (15 to 60 s)
DEADLINE_MARGIN_S = 120.0   # the goal's own time limit is the navigator's; the harness cancels a goal that outruns it by this much
POLL_S = 0.5
CALL_S = 30.0
ANCHOR = {"x": 0.0, "y": 0.0, "yaw": 0.0}      # the scene's frame is the site's here (scenemode.IDENTITY)


def rpc_call(address: str, method: str, params: dict | None = None, timeout: float = CALL_S):
    """One JSON-RPC call to the referee at host:port, newline framed (as Mission Control's wire does); the token a service started with goes in the request, a referee beyond loopback asks for it."""
    host, _, port = address.rpartition(":")
    token = os.environ.get(TOKEN_ENV)
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": {**(params or {}), **({"token": token} if token else {})}}
    with socket.create_connection((host or "127.0.0.1", int(port)), timeout=timeout) as sock:
        sock.sendall((json.dumps(body) + "\n").encode())
        line = sock.makefile("r").readline()
    if not line:
        raise ConnectionError(f"the referee at {address} closed the connection with no answer to {method}")
    reply = json.loads(line)
    if "error" in reply:
        raise RuntimeError(f"{method}: {reply['error'].get('message', reply['error'])}")
    return reply["result"]


def goal_spec(item, tag: str, n: int, prior: dict | None) -> tuple:
    """`(goal.start's body, the start pose {x, y, yaw})` for repeat `n` of a goal item: the same builder Mission Control's goal runs use, with no site (a seed of no objects or areas) and
    no guardrails of a robot file or a site (an evaluation has none)."""
    start = dict(zip(("x", "y", "yaw"), item.start))
    goal = {"name": f"{tag}/{n}", "kind": "point", "params": {"x": item.goal["x"], "y": item.goal["y"]}, "budget": None,
            "done_when": {**goalspec.POINT_DONE_WHEN, "within_s": item.goal["within_s"]}}
    ref = goalspec.goal_run_ref(course.run_fields(tag, n)["goal_run"]["id"], goal, item.robot, None)
    spec = goalspec.start_spec(goal, goal["params"], [], {"objects": [], "areas": []}, ref, start_pose=start, map_mode="scene" if item.map == "scene" else None,
                               map=prior if item.map == "prior" else None)
    return spec, start


def make_prior_map(scene_file: Path, profile, folder: Path) -> dict:
    """The prior map of a goal item: the scene as the floor plan an operator would bring, converted for this robot's cell and height (the converter of `map_mode: scene`, the profile's
    two numbers), written in `folder`, and handed as `{path, sha256, source: floor_plan, anchor}`, the shape of a stored map of a site (Mission Control's `chosen["map"]`)."""
    scene = scenefile.read(scene_file)
    handed, _ = scenemode.hand_over({"kind": "point"}, scene, scenefile.describe(scene_file)["checksum"], profile, Path(folder))
    return {**handed["map"], "source": "floor_plan", "anchor": dict(ANCHOR)}


def verdict_of(state: str | None, error_m: float | None, reached_m: float, no_verdict: str | None) -> str:
    if no_verdict:
        return "no_verdict"
    if state == "refused":
        return "refused"
    return "pass" if state in SUCCESS and error_m is not None and error_m <= reached_m else "fail"


def _end(fields: dict, **more) -> dict:
    return {**fields, **more}


def play_repeat(item, tag: str, n: int, referee: str, call, prior: dict | None, reached_m: float, clock, sleep) -> dict:
    """One repeat: place, give the goal, follow it to its end, read the truth. A row of evaluation.json."""
    row = {"seed": n, "tag": f"{tag}/{n}", "run": None, "state": None, "reason": None, "verdict": "missing", "final_error_m": None, "reached_m": reached_m, "no_verdict": None}
    try:
        try:
            hello = check_hello(call(referee, "hello"))
            spec, start = goal_spec(item, tag, n, prior)
            if not speaks(hello, "1.5") or not speaks(hello, "1.10"):
                return _end(row, verdict="refused", reason=f"the navigator speaks contract {hello.get('contract')}: it takes no start pose or map (1.5, 1.10)")
        except ContractError as exc:
            return _end(row, verdict="refused", reason=f"contract: {exc}")
        asked = call(referee, "runner.place", {"start_pose": start})
        if isinstance(asked, dict) and "error" in asked:
            return _end(row, verdict="refused", reason=f"{asked['error'].get('code')}: {asked['error'].get('message')}")
        end = clock() + PLACE_S
        placement = {}
        while clock() < end:
            placement = (call(referee, "runner.status") or {}).get("placement") or {}
            if placement.get("state") != "placing":
                break
            sleep(POLL_S)
        if placement.get("state") not in ("placed", "by_hand"):
            return _end(row, verdict="refused" if placement.get("state") == "failed" else "fail",
                        reason=str(placement.get("reason") or placement.get("code") or f"the robot was not placed (placement {placement.get('state')!r})"))
        started = call(referee, "goal.start", spec)
        if isinstance(started, dict) and "error" in started:
            return _end(row, verdict="refused", reason=f"{started['error'].get('code')}: {started['error'].get('message')}")
        if spec.get("start_pose") and not started.get("placed"):
            call(referee, "goal.cancel", {"reason": "the navigator did not place the robot"})
            return _end(row, verdict="refused", reason="the navigator answered no `placed` to the start pose: the goal is cancelled")
        row["run"] = started["run_key"]
        end = clock() + spec["conditions"]["done_when"]["within_s"] + DEADLINE_MARGIN_S
        status = {}
        while clock() < end:
            status = call(referee, "goal.status") or {}
            if status.get("state") in ENDS:
                break
            sleep(POLL_S)
        else:
            call(referee, "goal.cancel", {"reason": "the evaluation's goal outran its time limit and the harness's margin"})
            status = {"state": "unfinished", "reason": f"still running {DEADLINE_MARGIN_S:g} s after its {spec['conditions']['done_when']['within_s']:g} s limit: cancelled"}
        row.update(state=status.get("state"), reason=status.get("reason"))
        last = (call(referee, "runner.status") or {}).get("last_goal") or {}
        row["no_verdict"] = last.get("no_verdict")
        truth = call(referee, "runner.truth")
        pose = truth.get("pose") if isinstance(truth, dict) else None
        if pose:
            row["final_error_m"] = round(math.dist(pose[:2], (item.goal["x"], item.goal["y"])), 4)
        row["verdict"] = verdict_of(status.get("state"), row["final_error_m"], reached_m, row["no_verdict"])
        if row["verdict"] == "fail" and status.get("state") in SUCCESS and not pose:
            row.update(verdict="no_verdict", no_verdict=f"the simulator's truth could not be read: {(truth or {}).get('error')}")
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        row.update(verdict="missing" if row["run"] is None else "fail", reason=f"{type(exc).__name__}: {exc}")
    return row


def play_goal_item(item, pid: str, host, data: Path, folder: Path, seeds, svc=None, call=rpc_call, reached_m: float | None = None, prior_map=None, load=None, clock=time.time,
                   sleep=time.sleep, guard=None, profile_version: int | None = None) -> dict:
    """The item's record for evaluation.json: the item's fields, its `runs` (a row per repeat), `counts`, the load and the time at the start and end. The robot is brought up first and taken down
    at the end, whatever happens."""
    guard = guard or evaluation_load.LoadGuard(load)
    tag = f"evaluation:{pid}/{item.id}"
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rec = {"id": item.id, "kind": "goal", "robot": item.robot, "env": item.env, "challenge": None, "start": list(item.start), "goal": dict(item.goal), "map": item.map, "seeds": list(seeds),
           "band": item.band, "thin": list(item.thin), "tag": tag, "started": datetime.fromtimestamp(clock()).isoformat(timespec="seconds"), "load_start": load(), "exits": []}
    svc = svc or HostService(host.url, (host.env() or {}).get(TOKEN_ENV))
    rows: list = []
    try:
        why = None
        try:
            svc.up(item.robot, item.env, scene=privatehost.up_scene(host.arm, item.env), **({"profile_version": profile_version} if profile_version is not None else {}))
            state = svc.wait(item.robot, UP_S)
            if state.get("state") != "up":
                why = f"the host service did not bring {item.robot} up in {item.env}: {state.get('state')} {state.get('reason') or ''}".strip()
        except Refused as exc:
            why = f"the host service refused: {exc}"
        referee = None
        if why is None:
            referee = hostsession.pick(item.robot, item.env, svc.environments()).get("referee")
            if not referee:
                why = f"the host service gives no referee for {item.robot} in {item.env}"
        if why is None:
            if reached_m is None or (prior_map is None and item.map == "prior"):
                reached_m, prior_map = _from_installation(item, host, reached_m, prior_map, folder, profile_version)
            prior = prior_map() if item.map == "prior" else None
            for n in seeds:
                with guard.watch() as peak:
                    row = play_repeat(item, tag, n, referee, call, prior, reached_m, clock, sleep)
                rows.append(evaluation_load.with_peak(row, peak.value))
        else:
            rows = [{"seed": n, "tag": f"{tag}/{n}", "run": None, "verdict": "missing", "reason": why, "final_error_m": None} for n in seeds]
    finally:
        try:
            svc.down(item.robot)
            svc.wait(item.robot, DOWN_S)
        except Refused as exc:
            print(f"pass: taking {item.robot} down: {exc}", flush=True)
    rec["runs"] = rows
    rec["load_end"] = load()
    rec["load_peak"] = evaluation_load.item_peak(rec)
    rec["ended"] = datetime.fromtimestamp(clock()).isoformat(timespec="seconds")
    rec["counts"] = {v: sum(r["verdict"] == v for r in rows) for v in ("pass", "fail", "no_verdict", "missing", "refused")}
    return rec


def _from_installation(item, host, reached_m, prior_map, folder: Path, profile_version: int | None = None) -> tuple:
    """The profile's `evaluator.reached_m` and the prior map's maker, from the evaluation's installation: the profile file and the variant come from the registry, never a number here."""
    from outpost_runner import robots
    from runfile import installation, registry
    inst = installation.load(host.installation)
    path = registry.profile_version_file(item.robot, profile_version, inst) if profile_version is not None else registry.profile_file(item.robot, inst)
    profile = robots.read_profile(path, registry.variant(item.robot, "sim", inst))
    scene_file = Path(host.arm) / privatehost.SCENE         # the scene the arm's own host service puts the robot in
    return (float(profile.evaluator.reached_m) if reached_m is None else reached_m,
            prior_map or (lambda: make_prior_map(scene_file, profile, folder / "maps")))

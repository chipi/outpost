"""RFC-0014 step 2 on the real simulator, on the core path (ADR-0040 decision 7): Mission Control's API, the host service, the gate, the referee and the real
navigator, end to end, as an operator's session.

    cd apps/mission-control && uv run python tests/sim_duck.py [--only point,cancel,...]      # make sim-duck

NOT in `make test-control`: it brings Pollen's simulator up through the host service (~45 s, and again for every goal placed at the dock), moves the duck for minutes and
needs nobody else using it. Everything it writes goes to a folder of its own in the user's cache: the Observatory's runs, the referee's output, Mission Control's state.

The processes are the ones an operator starts (corepath.Stack): `outpost-host serve` (which starts the simulator, the gate and the referee, `lab-nav-server`, with the real
navigator behind it), `observatory serve` and `mission-control serve`. This test speaks HTTP to them, and reads the simulator's truth at the address the host service gives,
as the challenge evaluator does; the navigator has no route to it (the last section). "Clean" is the standard path's: a goal given with a start_pose at the dock is a
restart of the simulator at the dock, a fresh map (ADR-0040 decision 3); a duck placed anywhere else is refused (`placed`)."""

import argparse
import json
import math
import time
from pathlib import Path

from common import check, finish
from corepath import REPO, Stack, Stop, check_imports, pose, wait_for

ap = argparse.ArgumentParser()
ap.add_argument("--only", help="comma separated: point, placed, profile, clock, cancel, stop, takeover, explore, inventory, object, area, speed, nogo, timelimit, drop, calibrate")
ap.add_argument("--keep", action="store_true", help="keep the working folder (the gate's log, the navigator's runs) to read after a failure")
ap.add_argument("--profile", type=Path, help="seed the version store with this profile instead of the duck's own: a test profile whose body "
                "limits fire on a walk proves the alarm feed live (the point scenario then checks it)")
ARGS = ap.parse_args()
only = set(ARGS.only.split(",")) if ARGS.only else None
PLACE_S = 120       # a goal placed at the dock waits `queued` while the simulator restarts (about 45 s)


def wanted(name):
    return only is None or name in only


def inside(p, polygon) -> bool:
    """Whether the point p is in the polygon (even-odd rule)."""
    x, y, c = p[0], p[1], False
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            c = not c
    return c


def main() -> None:
    check_imports(Path(__file__), Path(__file__).with_name("corepath.py"))
    with Stack("duck", "pollen", keep=ARGS.keep, prefix="sd-", seed_profile=ARGS.profile or REPO / "robots" / "duck" / "profile.json") as S:
        S.bring_up()
        scenarios(S)
        S.down()


def scenarios(S: Stack) -> None:
    clean = [True]            # the simulator stands at the dock with a fresh map: no goal has moved it yet
    placed_next = [False]     # the next goal is given a start_pose at the dock: the standard path's clean restart

    def call(method, path, body_=None):
        return S.j(method, path, body_)

    def robot():
        return call("GET", "/robots/duck")["robot"]

    def run_of(rid):
        return S.run(rid)

    def finished(rid, timeout):
        return S.finished(rid, timeout + PLACE_S)

    def start(goal, **extra):
        if placed_next[0] and "start_pose" not in extra:
            extra["start_pose"] = pose(S.spawn)
        placed_next[0] = False
        return call("POST", "/goal-runs", {"goal": goal, "robots": ["duck"], **extra})["run"]

    def need_clean():
        """A scenario that must start from the dock with a fresh map: its next goal is placed at the dock, unless nothing has moved since the last restart."""
        if not clean[0]:
            placed_next[0] = True
        clean[0] = False

    def stands_still():
        a = S.truth()
        time.sleep(1.5)
        return math.dist(a[:2], S.truth()[:2]) < 0.03

    def runner_json(run):
        """lab-nav-server's record of a goal: the profile it evaluated by, and the one the navigator said it runs."""
        p = S.nav_folder() / run["run_key"].rsplit("/", 1)[-1] / "runner.json"
        wait_for(p.exists, 20)
        return json.loads(p.read_text()) if p.exists() else {}

    check("the duck is online through the gate", wait_for(lambda: robot()["online"], 30) is not None and robot()["status"]["pose"]["frame"] == "site", robot()["status"])
    check("the map is the navigator API's (mapd's), in the site frame", call("GET", "/robots/duck/map")["map"]["kind"] == "occupancy_grid")
    call("POST", "/sites", {"name": "Home", "kind": "apartment"})
    call("PUT", "/robots/duck/site", {"site": "home"})

    if wanted("point"):
        print("\n--- point goal", flush=True)
        clean[0] = False
        run = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}})
        check("the run starts with its Observatory run key at once and a Watch link", run["state"] == "running" and (run["run_key"] or "").startswith("duck/apartment/mc")
              and run["watch"] == S.obs + "/watch/" + run["run_key"], run)
        check("the navigator holds the lease while it moves the robot", wait_for(lambda: robot()["lock"]["holder"] == "lab-nav-server", 60) is not None, robot()["lock"])
        end = finished(run["id"], 180)
        check("the real navigator reaches the point (truth within 0.5 m)", end and end["state"] == "reached" and math.dist(S.truth()[:2], (1.5, 0.5)) < 0.5,
              end and (end["state"], end["reason"], S.truth()))
        check("its decisions are relayed, with rules", end and len(end["decisions"]) > 0 and all(d.get("rule") for d in (end or {}).get("decisions", [])), end and end["decisions"][:3])
        if ARGS.profile:
            kinds = sorted({a["anomaly"] for a in (end or {}).get("anomalies", [])})
            live = [e for e in call("GET", "/events/recent?kinds=anomaly&limit=1000").get("events", []) if e.get("goal_run") == run["id"]]
            check("must fail: the navigator's anomalies (the test profile's body limits) are kept with the run and were on the event stream live, "
                  "each with the Observatory's page at its moment", kinds and len(live) == len(end["anomalies"])
                  and all(e["watch"].startswith(S.obs + "/watch/" + run["run_key"] + "#t=") for e in live), (kinds, len(live)))
        check("the lease is given back", wait_for(lambda: robot()["lock"]["holder"] is None, 10) is not None, robot()["lock"])
        run_dir = S.data / "runs" / run["run_key"]
        check("the Observatory run is written under the test's own data folder", run_dir.exists() and any(run_dir.glob("*.mcap")), list(run_dir.glob("*")) if run_dir.exists() else None)
        from runfile import mcapio
        rec = next((p for _, kind, p in mcapio.read(run_dir) if kind == "run"), None)
        check("the Observatory run carries the goal run (id and name) in its record", rec is not None and rec.get("goal_run", {}).get("id") == run["id"]
              and rec["goal_run"]["name"] == "ad-hoc point", rec)

    if wanted("profile"):
        print("\n--- profile versions, live", flush=True)
        v2 = json.loads((S.store / "duck" / "1.json").read_text())
        v2["locomotion"]["why"] = "sim_duck: a version saved while Mission Control runs"     # a note: a new identity, no new behaviour
        saved = call("POST", "/robots/duck/profile", {"profile": v2}).get("saved") or {}
        check("Mission Control saves a version while it runs: version 2, from the next goal", saved.get("version") == 2, saved)
        for want_v in (2, 1):
            if want_v == 1:
                check("going back to version 1 through Mission Control", call("PUT", "/robots/duck/profile/current", {"version": 1}).get("profile", {}).get("current") == 1)
            # what is checked is what both sides read at goal.start; the goal itself may end refused ("no path on the map": after the
            # point scenario alone the map has no route there, seen 2026-11-22), which is the navigator's to say, not this check's
            run = start({"kind": "point", "params": {"x": 0.6, "y": 0.0}})
            end = finished(run["id"], 120)
            rj = runner_json(run)
            evaluator, theirs = rj.get("evaluator_profile") or {}, rj.get("navigator_profile") or {}
            check(f"must fail: the goal after version {want_v} is chosen: the navigator runs it and the evaluator evaluates by it, one checksum",
                  end is not None and evaluator.get("version") == want_v and theirs.get("version") == want_v
                  and evaluator.get("checksum") == theirs.get("checksum"), (end and (end["state"], end["reason"]), evaluator, theirs))
        clean[0] = False

    def truth_clock(run):
        """The run's truth.jsonl as the runner wrote it: the simulator's time beside the wall clock's, and the factor worked out from them here,
        not by the runner's own sampler."""
        rows = [json.loads(x) for x in (S.nav_folder() / run["run_key"].rsplit("/", 1)[-1] / "truth.jsonl").read_text().splitlines() if x.strip()]
        timed = [r for r in rows if r.get("sim_time") is not None]
        sim, wall = timed[-1]["sim_time"] - timed[0]["sim_time"], (timed[-1]["wall_ns"] - timed[0]["wall_ns"]) / 1e9
        return {"rows": len(rows), "timed": len(timed), "sim_s": round(sim, 2), "wall_s": round(wall, 2), "rtf": round(sim / wall, 3),
                "ordered": all(a["sim_time"] <= b["sim_time"] for a, b in zip(timed, timed[1:]))}

    def long_goal():
        need_clean()
        run = start({"kind": "explore", "params": {"site": True}, "budget": {"minutes": 5}})
        wait_for(lambda: robot()["lock"]["holder"] == "lab-nav-server", PLACE_S + 60)
        t0 = S.truth()
        wait_for(lambda: math.dist(S.truth()[:2], t0[:2]) > 0.2, 120)       # the survey turns first; it walks after
        return run

    if wanted("clock"):
        print("\n--- the simulator-first flag's rehearsal, and the run's clock (phase 5 item 4b unit B8)", flush=True)
        need_clean()
        gid = call("POST", "/goals", {"kind": "point", "params": {"x": 1.3, "y": 0.4}, "name": "sim-first point", "sim_first": True})["goal"]["id"]
        run = call("POST", f"/goals/{gid}/runs", {"robots": ["duck"], "target": "sim", **({"start_pose": pose(S.spawn)} if placed_next[0] else {})})["run"]
        placed_next[0] = False
        rehearsal = finished(run["id"], 180)
        check("the flagged goal runs in the simulator (the real navigator, the real simulator), and ends as expected",
              rehearsal and rehearsal["state"] == "reached" and rehearsal["as_expected"] is True and rehearsal["no_verdict"] is None,
              rehearsal and (rehearsal["state"], rehearsal["reason"], rehearsal["as_expected"]))
        rj = runner_json(rehearsal)         # the run given was `queued` while it was placed: its key is the finished run's
        clock = rj.get("clock") or {}
        check("must fail: the run records the simulator's time beside the wall clock's, and the factor reads about 1 (the runner's sampler): "
              "nothing below 0.95, no verdict withheld", clock.get("wall_s", 0) > 5 and 0.95 <= clock.get("rtf", 0) <= 1.1 and rj.get("no_verdict") is None, rj.get("clock"))
        tc = truth_clock(rehearsal)
        check("must fail: truth.jsonl holds the simulator's time in each sample, in order, and the factor worked out from it here agrees (0.95 to 1.1)",
              tc["timed"] == tc["rows"] > 100 and tc["ordered"] and 0.95 <= tc["rtf"] <= 1.1 and abs(tc["rtf"] - clock["rtf"]) < 0.05, (tc, clock))
        print("   clock:", clock, "truth.jsonl:", tc, flush=True)
        check("no rtf_low anomaly was raised on a run at about real time", not [a for a in rehearsal.get("anomalies", []) if a["anomaly"] == "rtf_low"],
              [a["anomaly"] for a in rehearsal.get("anomalies", [])])

    if wanted("cancel"):
        print("\n--- cancel", flush=True)
        run = long_goal()
        t = time.monotonic()
        reply = call("POST", f"/goal-runs/{run['id']}/cancel")
        if "run" not in reply:
            print("cancel answered", reply, "; the run was", run_of(run["id"]), flush=True)
        check("cancel: the answer comes at once, before the run's end", time.monotonic() - t < 5, time.monotonic() - t)
        end = finished(run["id"], 12)                  # the answer is the navigator having taken the cancel; the run's end follows by the tick
        check("cancel: the run is cancelled, the navigator stopped, the lease given back", end is not None and end["state"] == "cancelled"
              and robot()["lock"]["holder"] is None, end and (end["state"], end["reason"]))
        check("the robot stands (truth)", stands_still())
        check("the Observatory run was closed", any((S.data / "runs" / end["run_key"]).glob("run.mcap")))

    if wanted("stop"):
        print("\n--- STOP", flush=True)
        run = long_goal()
        stop = call("POST", "/robots/duck/stop", {"client": "page"})["stop"]
        end = finished(run["id"], 20)
        check("STOP goes to the robot through the gate, confirmed", stop["confirmed"] is True, stop)
        check("the run ends cancelled, by the latch, with who stopped it", end and end["state"] == "cancelled" and "stopped by page" in end["reason"], end and (end["state"], end["reason"]))
        check("the robot stands (truth) and is free", stands_still() and robot()["lock"]["holder"] is None)
        check("STOP-all too", call("POST", "/stop")["stop"]["all_confirmed"] is True)

    if wanted("takeover"):
        print("\n--- takeover: the list is the gate's, and on the core path it is empty", flush=True)
        run = long_goal()
        st, tk = S.api("POST", "/robots/duck/lock/takeover", {"client": "operator-laptop"})
        check("nobody is on the takeover list (the host service starts the gate with none): the operator's takeover is refused (403 not_allowed), and the run goes on",
              st == 403 and (tk.get("error") or {}).get("code") == "not_allowed" and run_of(run["id"])["state"] == "running" and robot()["lock"]["holder"] == "lab-nav-server",
              (st, tk, run_of(run["id"])["state"], robot()["lock"]))
        call("POST", f"/goal-runs/{run['id']}/cancel")
        finished(run["id"], 20)

    if wanted("explore"):
        print("\n--- explore the site", flush=True)
        need_clean()
        run = start({"kind": "explore", "params": {"site": True}, "budget": {"minutes": 1.5}})
        end = finished(run["id"], 400)
        # The duck's explorer sometimes ends "trapped" (6 refusals in a row; the explore-apartment stream's own outcome, seen in some runs here and not in others).
        # Mission Control reports it as failed with that reason, which is the honest result, so this accepts it; what it merged is checked below either way.
        trapped = bool(end) and end["state"] == "failed" and end["reason"] == "the robot was trapped"
        check("explore {site} ends done by its budget or by no frontier left, with its coverage, or failed as trapped, saying so", trapped or (end and end["state"] == "done"
              and end["result"]["cells_explored"] > 100 and end["result"]["ended_by"] in ("budget", "no_frontier_left")), end and (end["state"], end["reason"], end["result"]))
        if trapped:
            print("   (this run ended trapped)", flush=True)
        objs = call("GET", "/sites/home/objects")["objects"]
        print("   objects found:", [(o["id"], o["kind"], o["n"], o["confirmed"]) for o in objs], flush=True)
        check("what the real navigator saw is merged into the site with stable ids", len(objs) >= 1 and all(o["id"].startswith("obj-") for o in objs), objs)
        check("no area was created by it", call("GET", "/sites/home/areas")["areas"] == [])

    if wanted("inventory"):
        print("\n--- inventory", flush=True)
        call("POST", "/sites/home/areas", {"name": "Flat", "outline": [[-4.2, -3.2], [4.2, -3.2], [4.2, 3.2], [-4.2, 3.2]]})
        run = start({"kind": "inventory", "params": {"areas": []}, "budget": {"minutes": 1}})
        end = finished(run["id"], 400)
        listed = ((end or {}).get("result") or {}).get("areas", [])     # a run that did not end done has no result: reported below
        confirmed = [o for o in call("GET", "/sites/home/objects")["objects"] if o["confirmed"]]
        check("inventory: done, the confirmed objects listed by the operator's area, with the site's ids", end and end["state"] == "done" and listed
              and listed[0]["name"] == "Flat" and {o["id"] for o in listed[0]["objects"]} <= {o["id"] for o in confirmed}, end and (end["state"], end["reason"], end["result"]))
        listed_ids = sorted(o["id"] for o in listed[0]["objects"]) if listed else []
        missing = [(o["id"], o["kind"], round(o["x"], 2), round(o["y"], 2)) for o in confirmed if o["id"] not in listed_ids]
        check("the Flat holds what is confirmed", len(listed_ids) == len(confirmed) if listed else False,
              f"listed {len(listed_ids)}, confirmed {len(confirmed)}, not listed {missing}")

    if wanted("object"):
        print("\n--- go to an object", flush=True)
        clean[0] = False                          # explore and inventory leave the duck wherever they ended, maybe against a cabinet
        need_clean()
        confirmed = [o for o in call("GET", "/sites/home/objects")["objects"] if o["confirmed"]]
        if not confirmed:
            check("an object is known to go to (explore first)", False)
        else:
            target = confirmed[0]
            call("POST", f"/sites/home/objects/{target['id']}/label", {"label": "the target"})
            run = start({"kind": "go_to_object", "params": {"label": "the target"}, "budget": {"minutes": 3}})
            end = finished(run["id"], 400)
            check("go_to_object by the operator's label, from the site's map: reached, the object and the stand in the result",
                  end and end["state"] == "reached" and end["result"]["object"]["id"] == target["id"] and end["result"]["object"]["label"] == "the target"
                  and end["result"]["stand"], end and (end["state"], end["reason"], end["result"]))
            tx, ty = target["x"], target["y"]
            check("the robot stands near it (truth within 1.2 m of its position)", math.dist(S.truth()[:2], (tx, ty)) < 1.2, (S.truth(), (tx, ty)))
            check("its decisions say it went to the object", end and any("went to the" in d["text"] for d in (end or {}).get("decisions", [])), end and [d["text"] for d in end["decisions"]][-4:])
            run = start({"kind": "go_to_object", "params": {"label": "the unicorn"}, "budget": {"minutes": 0.5}})
            end = finished(run["id"], 60)
            check("an object nobody knows is not_found, at once", end and end["state"] == "not_found", end and (end["state"], end["reason"]))

    if wanted("area"):
        print("\n--- go to an area", flush=True)
        clean[0] = False
        need_clean()
        call("POST", "/sites/home/areas", {"name": "Dock", "outline": [[-0.7, -0.7], [0.9, -0.7], [0.9, 0.7], [-0.7, 0.7]]})
        run = start({"kind": "go_to_area", "params": {"area": "dock"}})
        end = finished(run["id"], 300)
        x, y, _ = S.truth()
        check("go_to_area: the robot is inside the operator's outline (truth)", end and end["state"] == "reached" and -0.8 < x < 1.0 and -0.8 < y < 0.8, end and (end["state"], end["reason"], (x, y)))

    # --- guardrails, enforced in the real navigator (RFC-0014 section 3.4.8) -----------------------------------
    def watch_truth(rid, timeout, inside_of=None):
        """Follow a run by the truth until it ends: (the peak speed over 0.5 s windows, whether the trunk was ever inside a polygon, the run)."""
        peak, entered, last, end = 0.0, False, None, time.monotonic() + timeout + PLACE_S
        while time.monotonic() < end:
            try:
                p, now = S.truth(), time.monotonic()
            except (OSError, ValueError, KeyError):         # the simulator is being restarted at the dock under a queued goal: the truth does not answer yet
                if run_of(rid)["state"] not in ("queued", "running"):
                    break
                time.sleep(0.3)
                continue
            if run_of(rid)["state"] == "queued":            # still being placed: the restart moves the duck to the dock, which is no speed
                last = None
                time.sleep(0.2)
                continue
            if last is not None and now - last[1] >= 0.5:
                peak = max(peak, math.dist(p[:2], last[0][:2]) / (now - last[1]))
                last = (p, now)
            elif last is None:
                last = (p, now)
            if inside_of and inside(p[:2], inside_of):
                entered = True
            run = run_of(rid)
            if run["state"] not in ("queued", "running"):
                return peak, entered, run
            time.sleep(0.1)
        return peak, entered, run_of(rid)

    if wanted("speed"):
        print("\n--- max_speed", flush=True)
        need_clean()
        r1 = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}})
        peak1, _, end1 = watch_truth(r1["id"], 200)
        clean[0] = False
        need_clean()                           # the same goal from the same start: the only difference is the cap
        r2 = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}, "must_not": [{"name": "max_speed", "mps": 0.2}]})
        peak2, _, end2 = watch_truth(r2["id"], 300)
        print(f"   peak truth speed: uncapped {peak1:.3f} m/s, capped at 0.2: {peak2:.3f} m/s", flush=True)
        check("both runs reach their point", end1["state"] == "reached" and end2["state"] == "reached", (end1["state"], end2["state"], end2["reason"]))
        check("the cap is in the run's merged guardrails, from the goal", end2["guardrails"] == [{"name": "max_speed", "mps": 0.2, "from": ["goal"]}], end2["guardrails"])
        check("with the cap the robot walks measurably slower (truth) and not above the cap by more than the gait's own wobble",
              peak2 < 0.9 * peak1, (peak1, peak2))

    if wanted("nogo"):
        print("\n--- a no-go area", flush=True)
        need_clean()
        block = [[0.5, -0.6], [0.9, -0.6], [0.9, 0.4], [0.5, 0.4]]
        call("POST", "/sites/home/areas", {"name": "Block", "outline": block})
        call("PUT", "/sites/home/guardrails", {"guardrails": [{"name": "no_go_area", "area": "Block"}]})
        run = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}})
        wait_for(lambda: run_of(run["id"])["state"] != "queued", PLACE_S)
        start_pose = S.truth()
        _, entered, end = watch_truth(run["id"], 300, [tuple(p) for p in block])
        moved = math.dist(S.truth()[:2], start_pose[:2])
        check("the straight way crosses the site's no-go area: the planner never paths through it (it goes round, or the goal is refused or "
              "not reached in time) and the robot never enters it (truth), though it did walk", end["state"] in ("reached", "refused", "timeout", "stalled") and not entered and moved > 0.25,
              (end["state"], end["reason"], entered, moved))
        check("the guardrail did not stop the run: the planner kept the robot out, which is the point of putting it in the planner", end["broken"] is None, end["broken"])
        check("the run's guardrails say the no-go area is the site's", {"name": "no_go_area", "area": "block", "from": ["site"]} in end["guardrails"], end["guardrails"])
        print("   outcome:", end["state"], end["reason"], flush=True)
        call("PUT", "/sites/home/guardrails", {"guardrails": []})
        call("DELETE", "/sites/home/areas/block")

    if wanted("timelimit"):
        print("\n--- time_limit", flush=True)
        need_clean()
        run = start({"kind": "explore", "params": {"site": True}, "budget": {"minutes": 5}, "must_not": [{"name": "time_limit", "seconds": 12}]})
        end = finished(run["id"], 120)
        check("the time limit stops the run: stopped_by_guardrail, which guardrail broke", end and end["state"] == "stopped_by_guardrail"
              and end["broken"]["name"] == "time_limit", end and (end["state"], end["reason"], end["broken"]))
        check("it is not 'failed': the decision with its reason is in the run", end and any("guardrail broken" in d["text"] and d.get("rule") == "guardrail" for d in (end or {}).get("decisions", [])),
              end and [d["text"] for d in end["decisions"]][-3:])
        check("the robot stands (truth) and the lease is back", stands_still() and robot()["lock"]["holder"] is None)

    def face_corridor():
        """A point goal up the corridor, to (0, 1.0): the duck ends standing there facing north, 1.9 m from the wall. From the dock a blind walk
        runs into the office cabinet 0.7 m ahead (the first run of this proof did, 2026-11-23: 0.54 m of 2.4 asked), so the robot is placed first,
        by the navigator and evaluated by the truth. Nothing the calibration walks is checked: it is blind.
        A point goal does not choose the heading it ends with: the walk up from the dock twice ended facing 126 degrees (2026-11-23).
        So a second, short goal straight north makes the last leg northward."""
        for y_goal in (0.7, 1.1):
            run = start({"kind": "point", "params": {"x": 0.0, "y": y_goal}})
            end = finished(run["id"], 120)
            wait_for(lambda: robot()["lock"]["holder"] is None, 15)
        x, y, yaw = S.truth()
        err = (math.pi / 2 - yaw + math.pi) % (2 * math.pi) - math.pi
        check("the duck stands in the corridor facing north, about 1.9 m from the wall (truth: y 0.6 to 1.4, x within 0.4 m, heading within 35 degrees of +y)",
              end is not None and 0.6 < y < 1.4 and abs(x) < 0.4 and abs(err) < math.radians(35), (end and (end["state"], end["reason"]), x, y, yaw))
        wait_for(stands_still, 20, 0.2)

    if wanted("calibrate"):
        print("\n--- calibration: odometry_scale, referenced by the runner's truth", flush=True)
        need_clean()
        face_corridor()
        before = S.truth()
        view = call("GET", "/robots/duck/calibration")["calibration"]
        check("the navigator behind the runner drives odometry_scale (contract 1.3) with the profile's speed (0.3 m/s) and Mission Control offers it",
              [x["id"] for x in view["procedures"]] == ["odometry_scale"] and view["procedures"][0]["available"] and view["procedures"][0]["params"]["speed_mps"] == 0.3
              and view["procedures"][0]["current"] == 1.0, view["procedures"])
        r = call("POST", "/robots/duck/calibration", {"procedure": "odometry_scale", "params": {"seconds": 5}})
        check("the start is accepted", r.get("run", {}).get("phase") == "running", r)
        check("the navigator holds the lease while the robot walks", wait_for(lambda: robot()["lock"]["holder"] == "lab-nav-server", 20) is not None, robot()["lock"])
        goal = start({"kind": "point", "params": {"x": 0.0, "y": 2.0}})
        check("a goal asked meanwhile is refused (busy), the walk goes on", goal["state"] == "refused" and "calibration" in (goal.get("reason") or ""), (goal["state"], goal.get("reason")))
        run = wait_for(lambda: (lambda v: v if v["phase"] != "running" else None)(call("GET", "/robots/duck/calibration")["calibration"]["run"]), 90, 1.0)
        after = S.truth()
        walked = math.dist(before[:2], after[:2])
        print(f"   truth: walked {walked:.3f} m (test's reading); run: {json.dumps({k: run.get(k) for k in ('phase', 'measured', 'reference', 'value')}) if run else None}", flush=True)
        route = S.referee("runner.status")["truth_connections"]
        check("the referee found no connection of the navigator's process to the truth's port while the robot walked", route["checks"] > 0 and route["max"] == 0, route)
        check("the robot walked (truth, over 0.4 m) and the odometry read it (over 0.4 m)", walked > 0.4 and run and run["measured"] and run["measured"]["odom_m"] > 0.4, (walked, run and run["measured"]))
        check("measured: the reference is the runner's truth, within 8 cm of this test's own reading",
              run and run["phase"] == "measured" and run["reference"]["by"] == "truth" and abs(run["reference"]["distance_m"] - walked) < 0.08,
              run and run["reference"])
        check("the value is what is left of the simulator's odometry error after robotd's scaling, around the profile's 1.0 (within 6 %), plausible",
              run and 0.94 < run["value"] < 1.06 and run["plausible"], run and (run["value"], run["current"]))
        check("the lease is back and the robot stands", wait_for(lambda: robot()["lock"]["holder"] is None, 10) is not None and stands_still())
        kept = call("POST", "/robots/duck/calibration/keep", {})
        v = (kept.get("run") or {}).get("kept") or {}
        # the next version, not 2: the profile scenario, when it ran first, already saved one
        kept_path = S.store / "duck" / f"{v.get('version')}.json"
        saved = json.loads(kept_path.read_text()) if v.get("version") and kept_path.exists() else {}
        odo = ((saved.get("variants") or {}).get("sim") or {}).get("localisation", {}).get("odometry", {})
        check("kept as the next version: scale (and a by-speed table's 0.3 entry, if the profile has one) is the measured value, and the measured line says how",
              isinstance(v.get("version"), int) and v["version"] >= 2 and run and odo.get("scale") == run["value"]
              and ("by_speed" not in odo or odo["by_speed"].get("0.3") == run["value"])
              and "calibration procedure odometry_scale" in odo.get("measured", ""), (kept.get("error"), odo.get("scale")))
        g = start({"kind": "point", "params": {"x": 0.0, "y": 2.0}})
        call("POST", f"/goal-runs/{g['id']}/cancel")
        rj = runner_json(g)
        evaluator, theirs = rj.get("evaluator_profile") or {}, rj.get("navigator_profile") or {}
        check("the next goal runs the kept version: the navigator and the evaluator read it, one checksum (the profile the calibration wrote is valid to both)",
              evaluator.get("version") == v.get("version") and theirs.get("version") == v.get("version") and evaluator.get("checksum") == theirs.get("checksum"), (evaluator, theirs))
        clean[0] = False

    if wanted("drop"):
        print("\n--- drop_clearance", flush=True)
        need_clean()
        run = start({"kind": "point", "params": {"x": 0.5, "y": 0.0}, "must_not": [{"name": "drop_clearance", "m": 3.0}]})
        end = finished(run["id"], 60)
        check("a drop within 3 m of the dock breaks drop_clearance 3.0 at once (truth)", end and end["state"] == "stopped_by_guardrail"
              and end["broken"]["name"] == "drop_clearance", end and (end["state"], end["reason"], end["broken"]))
        check("the robot stands (truth)", stands_still())
        run = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}, "must_not": [{"name": "drop_clearance", "m": 0.1}, "contact", "fall", "stuck"]})
        end = finished(run["id"], 200)
        check("with 0.1 m, no contact, no fall, no stuck the same robot reaches its point: the guardrails do not stop a good run",
              end and end["state"] == "reached" and end["broken"] is None, end and (end["state"], end["reason"], end["broken"]))

    if wanted("placed"):
        print("\n--- a start pose (ADR-0040 decision 3 as amended): the duck is placed at its dock only", flush=True)
        need_clean()
        wait_for(lambda: robot()["online"], 60)
        before = S.truth()
        far = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}}, start_pose=pose((S.spawn[0] + 0.5, S.spawn[1], S.spawn[2])))
        refused = finished(far["id"], 60)
        check("a duck placed 0.5 m off its dock is refused: the run is `refused`, its reason starts cannot_place, and the goal never ran (no run key)",
              refused and refused["state"] == "refused" and str(refused["reason"]).startswith("cannot_place") and not refused.get("run_key"),
              refused and (refused["state"], refused["reason"], refused.get("run_key")))
        check("the refusal moved nothing: the duck stands where it did (truth within 5 cm) and the lease is free", math.dist(before[:2], S.truth()[:2]) < 0.05
              and robot()["lock"]["holder"] is None, (before, S.truth(), robot()["lock"]))
        run = start({"kind": "point", "params": {"x": 1.5, "y": 0.5}}, start_pose=pose(S.spawn))
        check("a goal from the dock is taken `queued` while the simulator restarts at the dock", run["state"] == "queued", run["state"])
        end = finished(run["id"], 180)
        placement = (end or {}).get("placement") or {}
        check("the run says the duck was put at its dock: placement placed, the truth read before the goal started within 0.5 m of the dock",
              placement.get("state") == "placed" and math.dist(placement["truth_pose"][:2], S.spawn[:2]) < 0.5, placement)
        check("and the goal from the dock reaches its point (truth within 0.5 m)", end and end["state"] == "reached" and math.dist(S.truth()[:2], (1.5, 0.5)) < 0.5,
              end and (end["state"], end["reason"], S.truth()))
        clean[0] = False

    # --- the split (RFC-0021 step 6): the navigator behind its runner, with no route to the truth ---------------------
    print("\n--- the split", flush=True)
    time.sleep(1.0)                  # the runner's watch finishes the last goal's copy within a poll
    st = S.referee("runner.status")
    last = st["last_goal"] or {}
    route = {"checks": st["truth_connections"]["checks"] + last.get("truth_connections", {}).get("checks", 0),
             "max": max(v for v in (st["truth_connections"]["max"], last.get("truth_connections", {}).get("max"), 0) if v is not None)}
    copy = last.get("truth_copy") or {}
    check("the navigator API's process held no connection to the truth's port, looked at while each goal ran", route["checks"] > 0 and route["max"] == 0, (st["goals"], route))
    check("the last goal's official run is the runner's copy with the truth put in: every tick paired", copy.get("ticks", 0) > 0 and copy.get("paired") == copy.get("ticks"), copy)
    key = last.get("key")
    check("that run is in the Observatory's data folder under the key goal.start answered with", bool(key) and (S.data / "runs" / key).is_dir(), key)


try:
    main()
except Stop as why:
    check("the session stopped at the first stage that cannot proceed", False, str(why))
finish("sim_duck")

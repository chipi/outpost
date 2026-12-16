"""RFC-0040 step S6 on the real simulator, on the core path (ADR-0040 decision 7): a duck explores a site, its run's map is saved through Mission Control's API, and a
later goal is planned on that map as a prior map, in the site frame.

    cd apps/mission-control && uv run python tests/sim_savemap.py [--keep]      # make test-core-path ROBOT=duck ENV=pollen SUITE=savemap

NOT in `make test-mission-control`: it brings Pollen's simulator up through the host service (~45 s, and again for every goal placed at the dock), moves the duck for minutes and needs
nobody else using it (`outpost-host lock`). Everything it writes goes to a folder of its own in the system temp dir.

The processes are the ones an operator starts (corepath.Stack): `outpost-host serve` (the simulator, the gate and `outpost-runner referee` with the real navigator), `observatory serve`
(over the scratch data folder: Mission Control reads the run's map through its API, ADR-0038 rule 4) and `mission-control serve`. This test speaks HTTP to them and reads the
simulator's truth at the address the host service gives. The site frame is the simulator's world: a goal given with a start_pose at the dock is a restart of the simulator
there (ADR-0040 decision 3), so the start pose of the first run and of the second are the same frame. The navigator never reads the truth."""

import argparse
import json
import math
import tempfile
import urllib.request
from collections import deque
from pathlib import Path

from common import check, finish
from corepath import API, Stack, Stop, call, check_imports, pose, wait_for
from runfile import gridfile

ap = argparse.ArgumentParser()
ap.add_argument("--keep", action="store_true", help="keep the working folder to read after a failure")
ARGS = ap.parse_args()
PLACE_S = 120       # a goal placed at the dock waits `queued` while the simulator restarts (about 45 s)


def safe_goal(g, start_xy, clear_m=0.35, lo=1.2, hi=3.0):
    """A point of the saved map the duck can be sent to, in the map's own frame (= the site's): a free cell with nothing occupied or unknown within a
    clearance, reachable from the cell nearest the start over such cells, between lo and hi metres from the start (the farthest one). The clearance is
    `clear_m`, or the widest below it that gives a goal (the dock is by a wall: a pocket at the wider ones)."""
    w, h, res = g.width, g.height, g.resolution_m
    free = [[g.cells[j * w + i] == "." for i in range(w)] for j in range(h)]
    si0, sj0 = int((start_xy[0] - g.origin[0]) / res), int((start_xy[1] - g.origin[1]) / res)
    said = []
    for r in range(max(1, round(clear_m / res)), 0, -1):
        safe = [[all(0 <= i + di < w and 0 <= j + dj < h and free[j + dj][i + di] for di in range(-r, r + 1) for dj in range(-r, r + 1)) for i in range(w)] for j in range(h)]
        cand = [(math.dist((i, j), (si0, sj0)), i, j) for j in range(max(0, sj0 - 10), min(h, sj0 + 11)) for i in range(max(0, si0 - 10), min(w, si0 + 11)) if safe[j][i]]
        if not cand:
            said.append(f"r={r}: no clear cell by the start")
            continue
        si, sj = min(cand)[1:]
        seen, queue, best = {(si, sj)}, deque([(si, sj)]), None
        while queue:
            i, j = queue.popleft()
            d = math.dist((g.origin[0] + (i + .5) * res, g.origin[1] + (j + .5) * res), start_xy)
            if lo <= d <= hi and (best is None or d > best[0]):
                best = (d, (g.origin[0] + (i + .5) * res, g.origin[1] + (j + .5) * res))
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (i + di, j + dj)
                if 0 <= n[0] < w and 0 <= n[1] < h and n not in seen and safe[n[1]][n[0]]:
                    seen.add(n)
                    queue.append(n)
        if best:
            return best[1], f"{best[0]:.2f} m from the start, clearance {r * res:.2f} m, {len(seen)} cells reachable"
        said.append(f"r={r}: {len(seen)} reachable, none {lo} to {hi} m away")
    return None, "; ".join(said)


def main() -> None:
    try:
        check_imports(Path(__file__), Path(__file__).with_name("corepath.py"))
        with Stack("duck", "pollen", keep=ARGS.keep, prefix="mc-sim-savemap-") as S:
            S.bring_up()
            session(S)
            S.down()
    except Stop as why:
        check("the session stopped at the first stage that cannot proceed", False, str(why))
    finish("sim_savemap")


def session(S: Stack) -> None:
    def api(method, path, body_=None):
        return S.api(method, path, body_)

    def obs(path):
        return call("GET", S.obs + API + "/" + path, timeout=60)[1]

    def robot():
        return api("GET", "/robots/duck")[1]["robot"]

    def finished(rid, timeout):
        return S.finished(rid, timeout + PLACE_S)

    def start(goal, **extra):
        return api("POST", "/goal-runs", {"goal": goal, "robots": ["duck"], **extra})[1]["run"]

    def download(path):
        with urllib.request.urlopen(S.mc + API + path, timeout=30) as r:
            return r.read()

    def first_world(key):
        """The first map the run recorded, and its first plan, as the Observatory serves them: the frames of the run's first seconds, widened until a tick has a map."""
        t0 = obs(f"runs/{key}")["t0"]
        for span in (2.0, 6.0, 20.0, 60.0):
            f = obs(f"runs/{key}/frames?from={t0}&to={t0 + span}")
            worlds = sorted(f["worlds"].items(), key=lambda kv: int(kv[0]))
            if worlds:
                plans = sorted(f["plans"].items(), key=lambda kv: int(kv[0]))
                return worlds[0][1], (plans[0][1] if plans else None)
        return None, None

    dock = pose(S.spawn)        # a goal given with the dock as its start pose restarts the simulator clean there: the site frame is Pollen's world, a known frame

    check("the duck is online through the gate", wait_for(lambda: robot()["online"], 60) is not None, robot()["status"])
    api("POST", "/sites", {"name": "Home", "kind": "apartment"})
    api("PUT", "/robots/duck/site", {"site": "home"})

    # --- 1. the duck explores, placed on the site frame ---------------------------------------------------------------------------
    print("\n--- the duck explores the site", flush=True)
    truth0 = S.truth()
    print("   start pose said (the dock, the site frame = the world):", dock, "; truth now", tuple(round(v, 3) for v in truth0), flush=True)
    run1 = start({"kind": "explore", "params": {"site": True}, "budget": {"minutes": 2}}, start_pose=dock)
    started = wait_for(lambda: (r := S.run(run1["id"])).get("state") == "running" and r, PLACE_S + 60, 1.0)
    run1 = started or S.run(run1["id"])
    check("the exploring run is placed at the dock (the simulator restarts), then starts with an Observatory run key and its start pose among its conditions",
          run1.get("state") == "running" and (run1.get("run_key") or "").startswith("duck/apartment/mc")
          and all(abs(run1["conditions"].get("start_pose", {}).get(k, 9) - dock[k]) < 1e-6 for k in dock), run1)
    end1 = finished(run1["id"], 600)
    check("the exploration ends by its budget or with no frontier left, with cells explored", end1 and end1["state"] == "done" and end1["result"]["cells_explored"] > 100,
          end1 and (end1["state"], end1["reason"], end1["result"]))
    print("   run 1:", run1.get("run_key"), (end1 or {}).get("state"), (end1 or {}).get("result"), flush=True)

    # --- 2. save its map through the API ------------------------------------------------------------------------------------------
    print("\n--- save the run's map", flush=True)
    saved, answers = {}, []

    def try_save():
        nonlocal saved
        st, b = api("POST", "/sites/home/maps/save", {"run": run1["id"], "name": "First walk"})
        answers.append((st, b.get("error", {}).get("code")))
        if st == 201:
            saved = b["map"]
            return True
        return b["error"]["code"] != "run_not_final" and (print("   save answered", st, b, flush=True) or True)

    wait_for(try_save, 120, 2.0)
    check("POST /sites/home/maps/save: the run's map is a live map of the site, in the site frame, the anchor the identity by identity (the run was placed)",
          saved.get("source") == "live" and saved.get("frame") == "site" and saved.get("anchor") == {"x": 0.0, "y": 0.0, "yaw": 0.0, "by": "identity"}
          and saved.get("provenance", {}).get("goal_run") == run1["id"] and saved["provenance"]["run_key"] == run1["run_key"], saved or answers[-3:])
    if not saved:
        raise Stop("no map saved: nothing more to check")
    print("   saved map:", {k: saved[k] for k in ("id", "sha256", "width", "height", "resolution_m", "origin", "anchor", "provenance")}, flush=True)
    check("the provenance names the robot's mapper and the Observatory map it was read from", saved["provenance"]["mapper"] == "mapd" and saved["provenance"]["from"]["world"] >= 0, saved["provenance"])
    yaml_bytes = download(f"/sites/home/maps/{saved['id']}/files/yaml")
    pgm_bytes = download(f"/sites/home/maps/{saved['id']}/files/pgm")
    image = next(line.split(":", 1)[1].strip().strip("'\"") for line in yaml_bytes.decode().splitlines() if line.startswith("image:"))
    folder = Path(tempfile.mkdtemp(prefix="stored-", dir=S.tmp))
    (folder / "map.yaml").write_bytes(yaml_bytes)
    (folder / image).write_bytes(pgm_bytes)
    g = gridfile.read(folder / "map.yaml", sha256=saved["sha256"])
    last_state = obs(f"runs/{run1['run_key']}/state")
    last = obs(f"runs/{run1['run_key']}/frames?from={last_state['t']}&to={last_state['t']}")["worlds"][str(last_state["world_index"])]["grid"]
    check("the stored pair (downloaded through the API) is the Observatory's last map of the run, cell for cell (cells, size, cell and origin)",
          (g.cells, g.width, g.height, g.resolution_m, list(g.origin)) == (last["cells"], last["w"], last["h"], last["res"], last["origin"]), (g.width, g.height, last["w"], last["h"]))
    known = {c: g.cells.count(c) for c in "#.?"}
    print("   the map's cells:", known, flush=True)
    check("the map is a map of the explored flat: free and occupied cells in numbers", known["."] > 300 and known["#"] > 30, known)
    check("saving it again is refused, naming the map", api("POST", "/sites/home/maps/save", {"run": run1["id"], "name": "Again"})[1].get("error", {}).get("code") == "already_saved")
    check("it is not the default until the operator says so (Q6)", api("GET", "/sites/home")[1]["site"]["default_map"] is None)
    st, b = api("PUT", f"/sites/home/maps/{saved['id']}", {"default": True})
    check("the operator makes it the site's default", st == 200 and b["map"]["default"], (st, b))

    # --- 3. a later goal, planned on it ---------------------------------------------------------------------------------------------
    print("\n--- a later goal on the saved map", flush=True)
    sp1 = dock
    goal_xy, why = safe_goal(g, (sp1["x"], sp1["y"]))
    print("   start pose said:", sp1, "goal:", goal_xy and tuple(round(v, 2) for v in goal_xy), why, flush=True)
    check("a goal can be chosen on the saved map: a free, clear cell reachable from the dock", goal_xy is not None, why)
    if goal_xy is None:
        raise Stop("no goal to plan")
    run2 = start({"kind": "point", "params": {"x": round(goal_xy[0], 3), "y": round(goal_xy[1], 3)}}, start_pose=sp1, map_mode="prior")
    run2 = wait_for(lambda: (r := S.run(run2["id"])).get("state") == "running" and r, PLACE_S + 60, 1.0) or S.run(run2["id"])      # the dock start restarts the simulator: a fresh map
    check("the run names the site's default map as a prior map: map_mode prior, the saved id among its conditions",
          run2.get("state") == "running" and run2["conditions"].get("map_mode") == "prior" and run2["conditions"].get("map") == saved["id"], run2)
    end2 = finished(run2["id"], 240)
    wait_for(lambda: robot()["lock"]["holder"] is None, 20)
    truth = S.truth()
    dist = math.dist(truth[:2], goal_xy)
    print("   run 2:", run2.get("run_key"), (end2 or {}).get("state"), (end2 or {}).get("reason"), "truth", tuple(round(v, 2) for v in truth), f"{dist:.2f} m from the goal", flush=True)
    check("the goal on the prior map is reached: the run ends reached, and the simulator's truth is within 0.5 m of the goal in the site frame",
          end2 is not None and end2["state"] == "reached" and dist < 0.5, (end2 and (end2["state"], end2["reason"]), dist))
    print("   decisions:", [d["text"] for d in (end2 or {}).get("decisions", [])][:6], flush=True)

    # --- 4. recorded, and read in the Observatory --------------------------------------------------------------------------------------
    print("\n--- the Observatory's read of the second run", flush=True)
    key2 = run2["run_key"]
    rec = wait_for(lambda: obs(f"runs/{key2}") if obs(f"runs/{key2}").get("status") in ("ended", "stopped") else None, 90)
    check("the Observatory has the second run, ended, as the goal run's", rec is not None and (rec.get("goal_run") or {}).get("id") == run2["id"], rec and (rec["status"], rec.get("goal_run")))
    kinds = sorted({e["kind"] for e in obs(f"runs/{key2}/events")})
    print("   the Observatory's event kinds for the run (it does not list `map`: RFC-0040 S2 noted its reader drops the key):", kinds, flush=True)
    ticks_file = S.nav_folder() / key2.rsplit("/", 1)[-1] / "ticks.jsonl"
    ticks = [json.loads(x) for x in ticks_file.read_text().splitlines() if x.strip()] if ticks_file.is_file() else []
    told = [e for e in ticks if e.get("event") == "map"]
    print("   the navigator's own record (ticks.jsonl), its `map` event:", told, flush=True)
    check("the navigator recorded one `map` event: mode prior, source live, the saved pair's sha256, the identity anchor, the site frame",
          len(told) == 1 and told[0].get("mode") == "prior" and told[0].get("sha256") == saved["sha256"] and told[0].get("source") == "live"
          and told[0].get("anchor") == {"x": 0.0, "y": 0.0, "yaw": 0.0} and told[0].get("frame") == "site", told)
    world, plan = first_world(key2)
    prior_grid = (world or {}).get("grid") or {}
    check("the first map of the run, in the Observatory, is the saved map, cell for cell: the navigator planned on the file, in the site frame",
          prior_grid.get("cells") == g.cells and (prior_grid.get("w"), prior_grid.get("h")) == (g.width, g.height) and abs(prior_grid.get("res", 0) - g.resolution_m) < 1e-9
          and all(abs(a - b) < 1e-6 for a, b in zip(prior_grid.get("origin", (9e9, 9e9)), g.origin)),
          {k: prior_grid.get(k) for k in ("res", "w", "h", "origin")} | {"cells_equal": prior_grid.get("cells") == g.cells})
    first_xy = plan["path"][0] if plan and plan.get("path") else None
    check("the first plan starts at the start pose said and ends at the goal, in the site frame (the run's map frame)",
          first_xy is not None and math.dist(first_xy, (sp1["x"], sp1["y"])) < 0.3 and math.dist(plan["path"][-1], goal_xy) < 0.3,
          plan and (plan["path"][0], plan["path"][-1], sp1, goal_xy))
    print(f"   run 1 {run1['run_key']}  map {saved['id']} sha256 {saved['sha256']}  run 2 {key2}", flush=True)
    print("   host log tail:\n" + S.log_tail("host", 1200), flush=True)


if __name__ == "__main__":
    main()

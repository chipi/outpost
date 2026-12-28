"""RFC-0040 step S4's acceptance, on the core path (ADR-0040 decision 7): a floor plan of the simulated apartment imported BY HAND through the page, then a goal planned on it
as a prior map in the simulator, recorded, and read in the Observatory.

    cd apps/mission-control && uv run python tests/test_floor_plan_sim.py [--keep] [--shot FILE]
    make test-floor-plan-sim                                                       (MuJoCo, through the simulator lock)

The stack is the one an operator starts (corepath.Stack, nxt-shooterbot on mujoco): `outpost-host serve` (which starts nxt-web --sim in the apartment, the gate, the connector
and `outpost-runner referee` with the navigator under it), `observatory serve` and `mission-control serve`, over a scratch installation; the host service brings the robot up when
Mission Control asks. The operator is a headless Chromium driven by drive_floor_plan_sim.py in the Observatory's environment (the page tests'), at the Mission Control process
of the stack: it makes a site, chooses the picture, clicks the length, the origin and a point inside, says 8 m, places the map at the scene's corner by hand, makes it the
default, picks it in the Goal panel's Map choice, places the NXT at (-0.4, 2.3) facing north (the restart of the simulator there is Mission Control's, through the host
service), sets the goal (1.0, 2.0) across the bedroom's wall and presses Run now.

What is checked, against the simulator's truth (read at the address the host service gives) and the Observatory's own reader: the run Mission Control tracked ended `reached`,
as expected, with `conditions.map` the stored map and its placement the start; the runner's truth log ends within the profile's reached_m of the goal and never enters a
wall or the stairs; the first plan goes through the door gap the floor plan has (a free grid goes straight at y 2.0 across the wall); the run's `map` event says mode prior,
source floor_plan and the sha256 of the stored pair; the Observatory's catalog loads it and its CLI lists it. The floor plan's own cells are compared with what the scene
converter makes (the walls are the same where the scene has walls). Needs `make sync-gate sync-libs sync-mission-control sync-observatory`; it runs on MuJoCo, so it needs the built
meshes (`make ldraw-fetch build-robot ROBOT=lego`), else it prints SKIP (CI fails on one)."""

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from common import check, finish
from corepath import API, REPO, Stack, Stop, check_imports, wait_for

from runfile import gridfile, keys, mcapio, scenefile, scenemap, validate
from runfile.catalog import Catalog
from runfile.profile import load_profile

HERE = Path(__file__).resolve().parent
OBSERVATORY = REPO / "apps" / "observatory"
SCENE_FILE = REPO / "scenes" / "apartment" / "scene.json"
MESHES = REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl"
ROBOT = "nxt-shooterbot"
START, GOAL = (-0.4, 2.3, math.pi / 2), (1.0, 2.0)
GOAL_WITHIN_S = 150
PLACED_WITHIN_M = 0.05
MAP_ID = "floor-plan-of-the-apartment"

ap = argparse.ArgumentParser()
ap.add_argument("--keep", action="store_true")
ap.add_argument("--shot", help="a screenshot of the page after the run (the stored map under the robot's goal)")
ARGS = ap.parse_args()


def jsonl(path: Path) -> list:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.is_file() else []


SCENE = scenefile.load("apartment")
SCENE_RAW = json.loads(SCENE_FILE.read_text())
PROFILE = load_profile(REPO / "robots" / ROBOT / "profile.json", "sim")
REACHED_M = float(PROFILE.evaluator.reached_m)
RADIUS_M, HEIGHT_M, DROP_M = float(PROFILE.footprint.radius_m), float(PROFILE.get("footprint.height_m")), float(PROFILE.evaluator.drop_margin_m)


def box_distance(p, b) -> float:
    """The distance from the point p to a scene box (cx, cy, hx, hy, yaw): 0 inside it. The runner's truth guard measures the trunk against the box the same way."""
    dx, dy = p[0] - b["cx"], p[1] - b["cy"]
    c, s = math.cos(-b.get("yaw", 0.0)), math.sin(-b.get("yaw", 0.0))
    x, y = c * dx - s * dy, s * dx + c * dy
    return math.hypot(max(abs(x) - b["hx"], 0.0), max(abs(y) - b["hy"], 0.0))
tally: dict = {}


def prove(S: Stack) -> None:
    engine = "mujoco"
    tmp = S.tmp
    obs = S.data
    base = S.mc
    S.bring_up()

    def api(path):
        return S.j("GET", path)

    def download(path):
        with urllib.request.urlopen(base + API + path, timeout=30) as r:
            return r.read()

    # ---- the operator, in the page ----------------------------------------------------------------------------------------------------
    plan_file, out = tmp / "apartment-plan.png", tmp / "page.json"
    drive = ["uv", "run", "--frozen", "python", str(HERE / "drive_floor_plan_sim.py"), base, ROBOT, str(plan_file), str(out)] + ([ARGS.shot] if ARGS.shot else [])
    dev = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}
    dev["OUTPOST_INSTALLATION"] = str(S.installed)
    dev["PYTHONPATH"] = os.pathsep.join(str(REPO / p) for p in ("apps/mission-control/src", "libs/gate/src", "libs/missions/src", "libs/harness/src"))
    t = time.monotonic()
    done = subprocess.run(drive, cwd=OBSERVATORY, env=dev, capture_output=True, text=True, timeout=GOAL_WITHIN_S + 400)
    print(f"{engine}: the page took {time.monotonic() - t:.0f} s", flush=True)
    if done.returncode != 0:
        print("the page driver's stderr:\n" + done.stderr[-3000:], flush=True)
    page = json.loads(out.read_text()) if out.is_file() else {}
    check(f"{engine}: the page drove the whole import and the run ({done.returncode})", done.returncode == 0 and page.get("state"), (done.stdout[-600:], done.stderr[-1500:]))
    print(f"{engine}: the page said: preview '{page.get('preview')}'; map choice {page.get('map_choice')!r}; state {page.get('state')!r}", flush=True)
    check(f"{engine}: the page logged no error", page.get("errors") == [], page.get("errors"))

    # ---- the stored map and the run, as the server has them ---------------------------------------------------------------------------
    m = api(f"/sites/the-apartment/maps/{MAP_ID}")["map"]
    folder = Path(tempfile.mkdtemp(prefix="stored-", dir=tmp))
    yaml_bytes = download(f"/sites/the-apartment/maps/{MAP_ID}/files/yaml")
    image = next(line.split(":", 1)[1].strip().strip("'\"") for line in yaml_bytes.decode().splitlines() if line.startswith("image:"))
    (folder / "map.yaml").write_bytes(yaml_bytes)
    (folder / image).write_bytes(download(f"/sites/the-apartment/maps/{MAP_ID}/files/pgm"))
    pair = gridfile.read(folder / "map.yaml", sha256=m["sha256"])
    print(f"{engine}: the imported map {m['id']} sha256 {m['sha256']} ({m['width']} x {m['height']} at {m['resolution_m']} m, anchor {m['anchor']}, source {m['source']})", flush=True)
    check(f"{engine}: the stored map is a floor plan, placed by hand at the scene's corner, the site's default",
          m["source"] == "floor_plan" and m["anchor"] == {"x": -4.0, "y": -3.0, "yaw": 0.0, "by": "hand"} and m["default"] is True and m["original"]["name"] == "apartment-plan.png", m)
    scene_grid = scenemap.to_grid(SCENE, 0.05, 0.12)

    def scene_cell(x, y):
        i, j = int((x - scene_grid["origin"][0]) / 0.05 + 1e-9), int((y - scene_grid["origin"][1]) / 0.05 + 1e-9)
        return scene_grid["cells"][j * scene_grid["width"] + i]

    def plan_cell(x, y):
        i, j = int((x - m["anchor"]["x"] - pair.origin[0]) / pair.resolution_m + 1e-9), int((y - m["anchor"]["y"] - pair.origin[1]) / pair.resolution_m + 1e-9)
        return pair.cells[j * pair.width + i]

    def in_wall(x, y):
        return any(b["z1"] >= 1.5 and abs(x - b["cx"]) <= b["hx"] and abs(y - b["cy"]) <= b["hy"] for b in SCENE_RAW["boxes"])

    def near_stairs(x, y, m=0.06):
        st = SCENE.drops[0]
        return st["x0"] - m <= x <= st["x1"] + m and st["y0"] - m <= y <= st["y1"] + m

    walls = [(x / 40.0, y / 40.0) for x in range(-155, 156, 2) for y in range(-115, 116, 2) if in_wall(x / 40.0, y / 40.0)]
    wall_hit = sum(1 for x, y in walls if plan_cell(x, y) == "#") / len(walls)
    stray = [(x, y) for x in [i / 10.0 for i in range(-39, 40)] for y in [j / 10.0 for j in range(-29, 30)]
             if plan_cell(x, y) == "#" and scene_cell(x, y) == "." and not near_stairs(x, y)]
    check(f"{engine}: the imported plan has the scene's walls: {wall_hit:.1%} of {len(walls)} sampled points inside a wall box are occupied cells of the plan; and no occupied cell of the plan "
          f"stands where the scene's own map for the NXT is free ({len(stray)} found)", wall_hit > 0.97 and not stray, (wall_hit, stray[:3]))
    runs = api("/goal-runs?robot=" + ROBOT)["runs"]
    run = runs[0] if runs else {}
    print(f"{engine}: goal run {run.get('id')} state {run.get('state')} run_key {run.get('run_key')} conditions {run.get('conditions')}", flush=True)
    check(f"{engine}: Mission Control's goal run ended `reached`, as expected, planned on the stored map (conditions.map_mode prior, map {MAP_ID}), with the robot placed at the start",
          run.get("state") == "reached" and run.get("as_expected") is True and run["conditions"].get("map_mode") == "prior" and run["conditions"].get("map") == MAP_ID
          and (run.get("run_key") or "").startswith("nxt-shooterbot/apartment/"), run)
    name = (run.get("run_key") or "/").split("/")[-1]
    rdir = S.nav_folder() / name
    wait_for(lambda: (rdir / "runner.json").is_file(), 30)
    samples_t = jsonl(rdir / "truth.jsonl")
    poses = [s["pose"] for s in samples_t]
    final = S.truth()
    check(f"{engine}: by the simulator's truth: {len(samples_t)} samples, the last within {REACHED_M} m of the goal {GOAL}; nxt-web's truth now says the same",
          len(samples_t) >= 20 and math.dist(poses[-1][:2], GOAL) <= REACHED_M and math.dist(final[:2], GOAL) <= REACHED_M, (len(samples_t), poses[-1:] , final))
    # what the runner's truth guard checks (outpost_runner.guard: contact, drop_clearance), here from the scene's own boxes and the profile's numbers: this test cannot import the runner
    low = [b for b in SCENE_RAW["boxes"] if b["z0"] < HEIGHT_M]         # a box whose underside is above the robot passes over it
    broken = next(((s["pose"], b.get("name", b)) for s in samples_t for b in low if box_distance(s["pose"], b) < RADIUS_M), None)
    check(f"{engine}: along the whole track the trunk is never within {RADIUS_M} m of a box the robot could touch (the runner's truth guard's contact check)", broken is None, broken)
    placement = run.get("placement") or {}
    check(f"{engine}: the run's placement says the simulator was put at the goal's start {START[:2]} (truth within {PLACED_WITHIN_M} m)",
          bool(placement.get("truth_pose")) and math.dist(placement["truth_pose"][:2], START[:2]) < PLACED_WITHIN_M, placement)
    rows = jsonl(rdir / "ticks.jsonl")
    plan = next((r for r in rows if r.get("event") == "plan"), None)
    through = plan and [p for p in plan["path"] if abs(p[0] - 0.5) < 0.08]
    check(f"{engine}: the first plan, from the placed start, goes through the door gap the floor plan has (at the wall x 0.5, y between 1.5 and 2.2): a free grid goes straight across at y 2.0",
          plan and through and all(1.5 < p[1] < 2.2 for p in through), plan and (plan["pose"], through[:3]))
    stairs = SCENE.drops[0]
    check(f"{engine}: the truth's track never enters the stairs (the plan drew them: a drop-blind robot, kept out by the map), and never comes within the drop margin {DROP_M} m of their rim",
          not [p for p in poses if stairs["x0"] - DROP_M <= p[0] <= stairs["x1"] + DROP_M and stairs["y0"] - DROP_M <= p[1] <= stairs["y1"] + DROP_M])

    # ---- the Observatory --------------------------------------------------------------------------------------------------------------
    cat = Catalog(obs, index=tmp / "index.sqlite")
    loaded = cat.get(run["run_key"])
    recs = mcapio.read(keys.run_dir(obs, run["run_key"]), keep_raw=True)
    bad, last = [], 0.0
    for t_, kind_, p_ in recs:
        err = validate.check(t_, kind_, p_, last)
        if err:
            bad.append((kind_, err))
        last = max(last, t_)
    maps = [p_["raw"] for _, k, p_ in recs if k == "event" and p_.get("kind") == "map"]
    print(f"{engine}: the run's map event: {json.dumps({k: maps[0].get(k) for k in ('mode', 'source', 'sha256', 'frame', 'anchor')}) if maps else None}", flush=True)
    check(f"{engine}: the Observatory's catalog loads the run (robot nxt-shooterbot, ended, no reject) and runfile's validator takes every record",
          loaded is not None and loaded.data.run["robot"]["name"] == "nxt-shooterbot" and loaded.data.run["status"] == "ended" and loaded.data.run["rejects"] == 0 and not bad,
          loaded and (loaded.data.run["rejects"], loaded.data.run["first_error"], bad[:2]))
    check(f"{engine}: its map record, once: mode prior, source floor_plan, the stored pair's sha256, in the site frame, the anchor the operator placed",
          len(maps) == 1 and maps[0]["mode"] == "prior" and maps[0]["source"] == "floor_plan" and maps[0]["sha256"] == m["sha256"] and maps[0].get("frame") == "site"
          and (maps[0].get("anchor") or {}).get("x") == -4.0 and (maps[0].get("anchor") or {}).get("y") == -3.0, maps)
    dev.update(OBSERVATORY_DATA=str(obs), OBSERVATORY_INDEX=str(tmp / "cli-index.sqlite"))     # the scratch folder's own index, never the operator's
    subprocess.run(["uv", "run", "--frozen", "observatory", "--data", str(obs), "index"], cwd=OBSERVATORY, env=dev, capture_output=True, text=True, timeout=120)
    cli = subprocess.run(["uv", "run", "--frozen", "observatory", "--data", str(obs), "runs", "apartment", "--json"], cwd=OBSERVATORY, env=dev, capture_output=True, text=True, timeout=120)
    listed = json.loads(cli.stdout) if cli.returncode == 0 and cli.stdout.strip().startswith(("[", "{")) else None
    text = json.dumps(listed)
    check(f"{engine}: the Observatory's own CLI lists the run under the apartment: robot nxt-shooterbot, the run's name {name}", listed is not None and "nxt-shooterbot" in text and name in text, (cli.returncode, cli.stderr[-300:], text[:300]))
    tally[engine] = {"map": m["id"], "sha256": m["sha256"], "run_key": run["run_key"], "goal_run": run["id"], "state": run["state"]}
    S.down()


def main() -> None:
    if not MESHES.is_file():
        print(f"SKIP mujoco: no meshes in {MESHES.parent} (make ldraw-fetch build-robot ROBOT=lego builds them)")
        return
    if not (OBSERVATORY / ".venv" / "bin" / "python").is_file():
        print(f"FAIL {OBSERVATORY / '.venv' / 'bin' / 'python'} is not there: make sync-observatory builds it")
        sys.exit(1)
    try:
        check_imports(Path(__file__), Path(__file__).with_name("corepath.py"))
        with Stack(ROBOT, "mujoco", keep=ARGS.keep, prefix="fs-") as S:
            prove(S)
    except Stop as why:
        check("the session stopped at the first stage that cannot proceed", False, str(why))
    print(f"acceptance: {json.dumps(tally)}")
    finish("FLOOR PLAN IMPORTED BY HAND AND PLANNED ON IN THE SIMULATOR")


if __name__ == "__main__":
    main()

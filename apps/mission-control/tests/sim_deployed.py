"""Phase 5 item 4c unit C2, on the real simulator: the DEPLOYED platform's Mission Control (the container `scripts/deploy.py` starts) drives the simulated duck.

    cd apps/mission-control && uv run python tests/sim_deployed.py --commit <sha> --root <a folder of this test's own> \\
        --project robotics-lab-test --viewer-port 18070 --control-port 18060                         # make sim-deployed

NOT in `make test-mission-control`: it resets the simulator (~45 s), builds and starts a stack, moves the duck for about a minute, and needs nobody else using the
simulator (run it under the simulator's lock). It touches only what is under --root, the simulator, and the compose project named: never `robotics-lab`.

What it does: one installation file, the one an operator's machine has: the duck registered, its profile store, an `environments` entry for the duck in `pollen`
whose host service is `outpost-host serve` over that file (a port of its own). The host service brings the duck up (Pollen's simulator, the gate, the referee) as it does
for an operator; nothing here starts a gate, a referee or a simulator. Then `scripts/deploy.py up` (the build, the host-network containers, the mounts at the same
paths: the installation, the duck's folder, the store, and the gate socket the host service says is up) twice, the second after a token exists (tokens for actions
only); the deployed Mission Control reaches the duck through the host service's /environments, as a Mission Control outside Docker does. Then the page: `scripts/smoke_pages.py --goal-point` opens the Observatory's address /control/, starts a point goal as the page's buttons do, and waits for
`reached`. After it: the run is in the Observatory, from the data folder Mission Control cannot see; the container runs as this user, mounts no data folder, and
mounts the gate's socket and not the robot's own."""

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from common import check, copy_checks, finish, installation_file
from corepath import body_pose, call, free_port, pollen_settings, start_host_service, stop_service
from runfile.profilestore import Store

REPO = Path(__file__).resolve().parents[3]

ap = argparse.ArgumentParser()
ap.add_argument("--commit", required=True, help="the commit deploy.py builds (a sha or a ref of this repository)")
ap.add_argument("--root", type=Path, required=True, help="this test's own folder: data, states, the installation file, the gate's folder")
ap.add_argument("--project", required=True)
ap.add_argument("--viewer-port", type=int, required=True)
ap.add_argument("--control-port", type=int, required=True)
ap.add_argument("--meshes", type=Path, default=Path("/work/robotics-lab/main/robots/duck/meshes"),
                help="the duck's meshes (`make robots` makes them; the repository does not hold them): copied into the duck's folder this test gives the container")
ap.add_argument("--robots-dir", type=Path, help="the descriptions and meshes the Observatory mounts (default: the meshes' robots/ folder)")
args = ap.parse_args()
if args.project == "robotics-lab":
    raise SystemExit("this test deploys a project of its own, never robotics-lab")
ROOT = args.root.resolve()
VIEWER, CONTROL = f"http://127.0.0.1:{args.viewer_port}", f"http://127.0.0.1:{args.control_port}"
DEPLOY = [sys.executable, str(REPO / "scripts" / "deploy.py")]
DEPLOY_ARGS = ["--project", args.project, "--viewer-port", str(args.viewer_port), "--control-port", str(args.control_port),
               "--deploy-state", str(ROOT / "deploy-state"), "--data", str(ROOT / "data"), "--viewer-state", str(ROOT / "viewer-state"),
               "--control-state", str(ROOT / "control-state"), "--installation", str(ROOT / "installation.json"),
               "--control-robots", str(ROOT / "robot-files"), "--robots-dir", str(args.robots_dir or args.meshes.parent.parent)]


def wait_for(cond, timeout, every=0.5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(every)
    return None


def get(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.loads(r.read())


# --- this test's folders and its installation ------------------------------------------------------------------------------------
ROOT.mkdir(parents=True, exist_ok=True)
for sub in ("robot-files", "state"):
    (ROOT / sub).mkdir(exist_ok=True)
(ROOT / "data" / "runs").mkdir(parents=True, exist_ok=True)
shutil.copy(REPO / "apps" / "mission-control" / "robots.example" / "fake-1.json", ROOT / "robot-files" / "fake-1.json")      # the duck has no robot file: its entry says where it runs
# the duck's folder as this checkout holds it, with the meshes it does not: the registration's commands made absolute, so the runner starts this checkout's
# navigator (a profile of this checkout needs its code), and the container, which mounts this folder, finds the description and the meshes beside it
DUCK = ROOT / "duck-folder"
DUCK.mkdir(exist_ok=True)
for name in ("profile.json", "robot.json", "robot.urdf"):
    shutil.copy(REPO / "robots" / "duck" / name, DUCK / name)
if not (DUCK / "meshes").exists():
    shutil.copytree(args.meshes, DUCK / "meshes")
reg = json.loads((REPO / "robots" / "duck" / "registration.json").read_text())
for key in ("payload", "navigator_api"):
    reg[key] = [str(REPO / "robots" / "duck" / ".venv" / "bin" / "python"), *reg[key][1:]]
reg["sim"] = str(REPO / "robots" / "duck" / "sim")
(DUCK / "registration.json").write_text(json.dumps(reg, indent=2))
copy_checks(REPO / "robots" / "duck" / "registration.json", DUCK)
STORE = ROOT / "state" / "profiles"
Store(STORE).seed("duck", DUCK / "profile.json")
SERVICE = f"http://127.0.0.1:{free_port()}"
installation_file(ROOT / "installation.json", {"duck": {"registration": str(DUCK / "registration.json"), "profile": str(STORE / "duck")}}, state=str(ROOT / "state"),
                  data=str(ROOT / "data"), observatory=VIEWER, simulators={"pollen": pollen_settings()},
                  environments=[{"robot": "duck", "environment": "pollen", "host": SERVICE, "spawn": [0.0, 0.0, 0.0], "takeover": ["operator-laptop"]}])

# --- the duck, brought up by the host service ----------------------------------------------------------------------------------------------------------------
# `outpost-host serve` over the installation above, as an operator runs it: the deployed Mission Control reads the same installation (the container is handed the file) and asks this
# service where the duck's gate and referee are. The deploy mounts the gate socket the service says is up, so the duck is brought up before the first deploy.
service = start_host_service(ROOT / "installation.json", SERVICE.rpartition("//")[2], ROOT / "host-service.log")
try:
    check("the host service is up", wait_for(lambda: call("GET", SERVICE + "/status")[0] == 200, 60, 0.3) is not None, (ROOT / "host-service.log").read_text()[-400:])
    print("bringing the duck up through the host service (the simulator restart takes about a minute) ...", flush=True)
    call("POST", SERVICE + "/up", {"robot": "duck", "environment": "pollen"})
    wait_for(lambda: call("GET", SERVICE + "/status")[1].get("robots", {}).get("duck", {}).get("state") in ("up", "failed"), 420, 1.0)
    row = next((e for e in call("GET", SERVICE + "/environments")[1].get("environments", []) if e["robot"] == "duck"), {})
    check("the duck is up in pollen", row.get("up") is True, call("GET", SERVICE + "/status")[1])
    if not row.get("up"):
        raise SystemExit("FAIL the duck did not come up; the deployed stack was not started")
    TRUTH = (row["truth"].rpartition(":")[0], int(row["truth"].rpartition(":")[2]))
    GATE = Path(row["gate"])
    check("the host service gives the duck's gate as a socket and a referee to reach it by", GATE.is_absolute() and bool(row.get("referee")), row)

    # --- the deploy, twice: the second with a token, so tokens are for actions only -------------------------------------------------------
    print("\n--- deploy 1: no token exists yet", flush=True)
    r = subprocess.run([*DEPLOY, "up", "--commit", args.commit, "--no-browser", *DEPLOY_ARGS], text=True)
    check("deploy 1 ends PASS (both healthy, the smoke's HTTP part)", r.returncode == 0, r.returncode)
    container = f"{args.project}-mission-control-1"
    made = subprocess.run(["docker", "exec", container, "mission-control", "token", "create", "--client", "page", "--state", "/state"], text=True, capture_output=True)
    token = made.stdout.split(": ")[-1].strip()
    check("a token is made with the command the deploy prints, inside the container", made.returncode == 0 and token.startswith("mc_"), made.stderr)
    print("\n--- deploy 2: the same commit again, now with a token", flush=True)
    r = subprocess.run([*DEPLOY, "up", "--commit", args.commit, "--no-browser", *DEPLOY_ARGS], text=True, capture_output=True)
    print(r.stdout[-1500:])
    check("deploy 2 ends PASS, and says tokens for actions only", r.returncode == 0 and "tokens for actions only" in r.stdout, r.returncode)
    state = json.loads((ROOT / "deploy-state" / f"{args.project}.json").read_text())
    check("the record says the commit is current, and a redeploy of it keeps no false previous", state["current"]["sha"].startswith(args.commit[:12]) and state["previous"] is None, state)

    # --- what the container was given ------------------------------------------------------------------------------------------------
    info = json.loads(subprocess.run(["docker", "inspect", container], text=True, capture_output=True, check=True).stdout)[0]
    mounts = {m["Destination"]: m["RW"] for m in info["Mounts"]}
    check("Mission Control's container runs as this user, on the host's network, with the installation, the gate's socket, the robot's folder and the store mounted",
          info["Config"]["User"] == f"{os.getuid()}:{os.getgid()}" and info["HostConfig"]["NetworkMode"] == "host"
          and mounts.get(str(ROOT / "installation.json")) is False and mounts.get(str(GATE)) is True and mounts.get(str(DUCK)) is False
          and mounts.get(str(STORE)) is True, (info["Config"]["User"], mounts))
    check("it is given no data folder and no index: it reads runs only through the Observatory", not any(str(ROOT / "data") in d or "index" in d for d in mounts), sorted(mounts))
    check("it reaches the robot only through the gate: neither the robot's own socket nor the host service's folder is mounted",
          str(row["host_json"]["sockets"]["robot"]) not in mounts and str(GATE.parent) not in mounts, sorted(mounts))
    check("Mission Control reads and lists the duck through the Observatory's address (online, the gate's own lease free)",
          wait_for(lambda: next((x for x in get(VIEWER + "/control/api/v1/robots")["robots"] if x["id"] == "duck" and x["online"]), None), 60) is not None,
          get(VIEWER + "/control/api/v1/robots")["robots"])
    refused = urllib.request.Request(VIEWER + "/control/api/v1/goal-runs", data=json.dumps({"goal": {"kind": "point", "params": {"x": 0.1, "y": 0.0}}, "robots": ["duck"]}).encode(),
                                     method="POST", headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(refused, timeout=10)
        check("a goal with no token is refused (401)", False)
    except urllib.error.HTTPError as exc:
        check("a goal with no token is refused (401)", exc.code == 401, exc.code)

    # --- the page drives the duck ---------------------------------------------------------------------------------------------------------
    print("\n--- a goal from the deployed page (the Observatory's address, /control/)", flush=True)
    shots = ROOT / "shots"
    page = subprocess.run(["uv", "run", "--project", str(REPO / "apps" / "observatory"), "--frozen", "python", str(REPO / "scripts" / "smoke_pages.py"),
                           "--viewer", VIEWER, "--control", CONTROL, "--token", token, "--goal-point", "1.5,0.5", "--goal-robot", "duck", "--shots", str(shots)],
                          text=True, capture_output=True)
    print(page.stdout[-3000:], page.stderr[-800:])
    goal = next((json.loads(line[5:]) for line in page.stdout.splitlines() if line.startswith("GOAL ")), {})
    check("the page's goal ends reached, and the page logged no error", page.returncode == 0 and goal.get("state") == "reached", goal)
    pose = body_pose(TRUTH)
    check("the simulator's truth agrees: the duck stands within 0.5 m of (1.5, 0.5)", math.dist(pose[:2], (1.5, 0.5)) < 0.5, pose)
    key = goal.get("key")
    run_dir = ROOT / "data" / "runs" / (key or "none")
    check("the run is in the data folder the Observatory reads", bool(key) and any(run_dir.glob("*.mcap")), key)
    seen = wait_for(lambda: get(f"{VIEWER}/api/v1/runs/{key}") if key else None, 60)
    check("the Observatory serves the run Mission Control's goal made, and it carries the goal run", seen is not None and seen.get("key") == key, seen and seen.get("status"))
    check("its Watch link points at the Observatory's own address", (goal.get("watch") or "").startswith(VIEWER + "/watch/"), goal.get("watch"))
    print("\n--- smoke of the whole stack after the run", flush=True)
    r = subprocess.run([*DEPLOY, "smoke", *DEPLOY_ARGS], text=True)
    check("deploy.py smoke passes with the run in place (the watch page of the newest run included)", r.returncode == 0, r.returncode)
finally:
    call("POST", SERVICE + "/down", {"robot": "duck"})
    wait_for(lambda: call("GET", SERVICE + "/status")[1].get("robots", {}).get("duck", {}).get("state") == "down", 60, 1.0)
    stop_service(service)
finish("sim_deployed")

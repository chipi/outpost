"""C1 of docs/wip/CORE-PATH-PLAN.md (ADR-0040 decision 11 and amendments 1 and 2): the core path, shaped like an operator's session, over HTTP only.

    make test-core-path ROBOT=nxt-shooterbot ENV=mujoco        (under the simulator lock; NOT in ci-fast or ci)
    cd apps/mission-control && uv run python tests/test_core_path.py --robot nxt-shooterbot --env mujoco [--keep]

It is committed failing: nothing yet serves the host service (`outpost-host serve`), so stage 1 cannot proceed. The stages run in order and the first
that cannot proceed stops the session with its reason:
  1. Inputs: a scratch installation (this machine's is never read) naming the robot, the data, the index, the state, the Observatory and, in the new key
     `environments`, the entry per robot and environment (amendment 2, change 1: `robot`, `environment`, `host`, `scene`, `spawn`); started as processes: `outpost-host serve`, `mission-control serve`, `observatory serve`. Nothing else is started: no gate,
     connector, referee or simulator, and no host file is written. This module imports none of outpost_host, outpost_runner, outpost_connect, duck, nxt_lab.
  2. Bring-up: Mission Control lists the robot's environments (from the host service); asking for one brings it up and Mission Control reports `up`.
  3. Placement: a goal with a start_pose that is not the spawn (the installation entry's). NXT/EV3 on MuJoCo: the goal run's `placement.truth_pose`
     (the simulator's truth read by the referee once the restart settled, amendment 2, change 3) is the start within 0.05 m. The duck on Pollen's: the
     run turns `refused`, reason `cannot_place` (change 2).
  4. The run: ends, and the Observatory's API lists it with a verdict.
  5. Down: the host service's `/down`; its `/status` says the robot is `down`.

Interfaces this test fixes that the plan left open (the implementation must meet them or the plan and this test change together):
  - The installation's `environments`: a list of {"robot", "environment", "host": the host service's URL, "scene", "spawn": [x, y, yaw]}, as ADR-0040
    amendment 2 gives it; the host service reads its machine's entries, Mission Control reads `host` to know whom to ask. The key is a list of entries
    beside `robots`, as the installation's other collections are plural top-level keys; the spawn the test uses is read from it.
  - Mission Control: GET {API}/robots/{robot}/environments -> {"ok": true, "environments": [{"environment": "mujoco", "up": bool, ...}]};
    POST {API}/robots/{robot}/environment {"environment": E} -> 2xx at once; {API} is /api/v1 as Mission Control's other routes.
  - Host service GET /environments -> {"environments": [{"robot": R, "environment": E, "up": bool, ...}]}; GET /status -> {"robots": {R: {"state": ...}}}.
  - POST {API}/goal-runs with a start_pose -> 201 and the run, `queued`, always. A refused placement is the run turning `refused` with reason
    `cannot_place` (GET {API}/goal-runs/{id}: {"run": {"state", "reason", "placement", ...}}), not an HTTP error: one shape for every placement failure.
  - The goal run's `placement` carries `truth_pose` [x, y, yaw]: the simulator's truth once the restart settled, before the goal started.
  - Mission Control and the Observatory are started with --robots <empty scratch folder> and --data/--state flags as their commands take them today;
    the robot's entry comes from the installation (OUTPOST_INSTALLATION)."""

import argparse
import ast
import atexit
import json
import math
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from common import check, finish

REPO = Path(__file__).resolve().parents[3]
FORBIDDEN_IMPORTS = ("outpost_host", "outpost_runner", "outpost_connect", "duck", "nxt_lab")
API = "/api/v1"
HOST_ADDRESS = "127.0.0.1:8050"
HOST = "http://" + HOST_ADDRESS
SCENE = "scenes/apartment/scene.json"
SPAWN: tuple = ()           # read from the installation's entry for ROBOT and ENV once it is written (stage_inputs)
START = (-0.4, 2.3, math.pi / 2)
GOAL = (1.0, 2.0)
PLACED_WITHIN_M = 0.05
UP_WITHIN_S = 180
RUN_WITHIN_S = 180

ap = argparse.ArgumentParser()
ap.add_argument("--robot", default="nxt-shooterbot")
ap.add_argument("--env", default="mujoco")
ap.add_argument("--keep", action="store_true", help="keep the working folder to read after a failure")
ARGS = ap.parse_args()
ROBOT, ENV = ARGS.robot, ARGS.env

procs: list = []


class Stop(Exception):
    """A stage cannot proceed: the session ends here, with the reason."""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def call(method: str, url: str, body=None, timeout=15.0):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, {"raw": raw.decode(errors="replace")[:200]}
    except (OSError, ValueError) as exc:
        return None, {"error": f"{type(exc).__name__}: {exc}"}


def wait_for(cond, seconds, every=0.5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        v = cond()
        if v:
            return v
        time.sleep(every)
    return None


def start(name: str, argv: list, tmp: Path, env: dict) -> subprocess.Popen:
    log = tmp / f"{name}.log"
    p = subprocess.Popen(argv, stdout=open(log, "w"), stderr=subprocess.STDOUT, start_new_session=True, env=env)
    procs.append(p)
    return p


def log_tail(tmp: Path, name: str) -> str:
    f = tmp / f"{name}.log"
    return f.read_text()[-180:].strip().replace("\n", " | ") if f.is_file() else ""


def stop_all() -> None:
    for p in procs:
        if p.poll() is None:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except OSError:
                pass
    for p in procs:
        try:
            p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass


def imports_of(path: Path) -> set:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def stage_inputs(tmp: Path, mc_url: str, obs_url: str) -> None:
    mine = imports_of(Path(__file__))
    check("1. this test imports none of outpost_host, outpost_runner, outpost_connect, duck, nxt_lab", not (mine & set(FORBIDDEN_IMPORTS)), sorted(mine & set(FORBIDDEN_IMPORTS)))
    if mine & set(FORBIDDEN_IMPORTS):
        raise Stop("the test module assembles its own stack")
    data, state = tmp / "data", tmp / "state"
    for d in (data, state, tmp / "robots"):
        d.mkdir()
    installed = tmp / "installation.json"
    installed.write_text(json.dumps({
        "installation": 1, "data": str(data), "index": str(state / "index.sqlite"), "state": str(state), "observatory": obs_url,
        "environments": [{"robot": ROBOT, "environment": ENV, "host": HOST, "scene": SCENE, "spawn": [0.0, 2.3, 1.5708]}],
        "robots": {ROBOT: {"registration": str(REPO / "robots" / ROBOT / "registration.json")}}}))
    global SPAWN
    entry = next(e for e in json.loads(installed.read_text())["environments"] if (e["robot"], e["environment"]) == (ROBOT, ENV))
    SPAWN = tuple(entry["spawn"])
    env = dict(os.environ, OUTPOST_INSTALLATION=str(installed))
    uv = ["uv", "run", "--frozen", "--project"]
    mc_port, obs_port = mc_url.rpartition(":")[2], obs_url.rpartition(":")[2]
    start("host", uv + [str(REPO / "libs" / "simhost"), "outpost-host", "serve", "--bind", HOST_ADDRESS], tmp, env)
    start("observatory", uv + [str(REPO / "apps" / "observatory"), "observatory", "--data", str(data), "serve", "--host", "127.0.0.1", "--port", obs_port], tmp, env)
    start("mission-control", uv + [str(REPO / "apps" / "mission-control"), "mission-control", "serve", "--robots", str(tmp / "robots"),
                                   "--state", str(state / "mc"), "--host", "127.0.0.1", "--port", mc_port], tmp, env)
    for name, url in (("host", HOST + "/status"), ("observatory", obs_url + API + "/health"), ("mission-control", mc_url + API + "/health")):
        proc = procs[("host", "observatory", "mission-control").index(name)]
        up = wait_for(lambda: call("GET", url)[0] == 200 or proc.poll() is not None, 60)
        ok = bool(up) and proc.poll() is None
        check(f"1. {name} serves {url}", ok, log_tail(tmp, name) if not ok else None)
        if not ok:
            raise Stop(f"{name} did not come up: " + log_tail(tmp, name))


def stage_bring_up(mc_url: str) -> None:
    base = f"{mc_url}{API}/robots/{ROBOT}"
    st, body = call("GET", base + "/environments")
    listed = [e.get("environment") for e in body.get("environments", [])] if st == 200 else []
    check(f"2. Mission Control lists {ROBOT}'s environments from the host service, with {ENV}", ENV in listed, (st, body))
    if ENV not in listed:
        raise Stop(f"{ENV} is not among {ROBOT}'s environments")
    st, body = call("POST", base + "/environment", {"environment": ENV})
    check(f"2. asking for {ENV} is accepted at once", st is not None and 200 <= st < 300, (st, body))
    if st is None or not 200 <= st < 300:
        raise Stop(f"the environment was refused: {body}")

    def up():
        s, b = call("GET", base + "/environments")
        return s == 200 and any(e.get("environment") == ENV and e.get("up") is True for e in b.get("environments", []))

    ok = bool(wait_for(up, UP_WITHIN_S, 2.0))
    check(f"2. Mission Control reports {ROBOT} on {ENV} up within {UP_WITHIN_S} s", ok, call("GET", HOST + "/status")[1] if not ok else None)
    if not ok:
        raise Stop("the environment did not come up")


def run_of(mc_url: str, run_id) -> dict:
    return call("GET", f"{mc_url}{API}/goal-runs/{run_id}")[1].get("run") or {}


def pose(p) -> dict:
    """Mission Control's goal API takes a start pose as {x, y, yaw} (RFC-0036, goals.start_pose; a list is a 422 there), the host service's as [x, y, yaw]."""
    return dict(zip(("x", "y", "yaw"), p))


def stage_place(mc_url: str) -> str:
    goal = {"kind": "point", "params": {"x": GOAL[0], "y": GOAL[1]}, "done_when": {"within_s": RUN_WITHIN_S}}
    request = {"goal": goal, "robots": [ROBOT], "start_pose": pose(START), "map_mode": "scene"}
    if ENV == "pollen":
        far = [SPAWN[0] + 0.5, SPAWN[1], SPAWN[2]]
        st, body = call("POST", f"{mc_url}{API}/goal-runs", dict(request, start_pose=pose(far)))
        run = (body or {}).get("run") or {}
        check("3. a goal whose start pose is 0.5 m from the spawn is accepted: the refusal is the run's state", st == 201 and "id" in run, (st, body))
        if st != 201 or "id" not in run:
            raise Stop(f"the duck's goal was not accepted as a run: {body}")
        refused = wait_for(lambda: run_of(mc_url, run["id"]).get("state") == "refused" and run_of(mc_url, run["id"]), 120, 0.5)
        check("3. the run turns refused with reason cannot_place", bool(refused) and "cannot_place" in str(refused.get("reason")),
              refused or run_of(mc_url, run["id"]))
        if not refused or "cannot_place" not in str(refused.get("reason")):
            raise Stop("the duck's goal run was not refused as cannot_place")
        return str(run["id"])
    st, body = call("POST", f"{mc_url}{API}/goal-runs", request)
    run = (body or {}).get("run") or {}
    check("3. the goal with a start_pose is accepted", st == 201 and "id" in run, (st, body))
    if st != 201 or "id" not in run:
        raise Stop(f"the goal was refused: {body}")
    placed = wait_for(lambda: (run_of(mc_url, run["id"]).get("placement") or {}).get("truth_pose"), 120, 0.5)
    off = math.dist(placed[:2], START[:2]) if placed else None
    check(f"3. the goal run's placement.truth_pose is the start {START[:2]} within {PLACED_WITHIN_M} m", bool(placed) and off < PLACED_WITHIN_M,
          (placed, f"{off:.2f} m off" if placed else run_of(mc_url, run["id"])))
    if not placed or off >= PLACED_WITHIN_M:
        raise Stop("the simulator was not placed at the goal's start")
    return str(run["id"])


def stage_run(mc_url: str, obs_url: str, run_id: str) -> None:
    def ended():
        run = (call("GET", f"{mc_url}{API}/goal-runs/{run_id}")[1].get("run") or {})
        return run if run.get("state") in ("reached", "failed", "cancelled", "stopped", "timeout", "refused", "aborted") else None

    run = wait_for(ended, RUN_WITHIN_S, 1.0)
    check(f"4. the goal run ends within {RUN_WITHIN_S} s", bool(run), call("GET", f"{mc_url}{API}/goal-runs/{run_id}")[1])
    if not run:
        raise Stop("the goal run did not end")
    st, body = call("GET", f"{obs_url}{API}/runs?robot={ROBOT}")
    runs = body.get("runs", body) if isinstance(body, dict) else body
    verdicts = [r.get("verdict") for r in runs if isinstance(r, dict)] if st == 200 else []
    check("4. the Observatory's API lists the run with a verdict", any(v not in (None, "") for v in verdicts), (st, verdicts))
    if not any(v not in (None, "") for v in verdicts):
        raise Stop("the Observatory lists no run with a verdict")


def stage_down() -> None:
    st, body = call("POST", HOST + "/down", {"robot": ROBOT})
    check("5. the host service takes /down", st is not None and 200 <= st < 300, (st, body))
    state = wait_for(lambda: (call("GET", HOST + "/status")[1].get("robots", {}).get(ROBOT) or {}).get("state") == "down", 60, 1.0)
    check(f"5. its /status says {ROBOT} is down", bool(state), call("GET", HOST + "/status")[1])


def main() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="cp-"))
    if not ARGS.keep:
        atexit.register(shutil.rmtree, tmp, True)
    atexit.register(stop_all)
    print(f"core path: {ROBOT} on {ENV}, working in {tmp}", flush=True)
    mc_url, obs_url = f"http://127.0.0.1:{free_port()}", f"http://127.0.0.1:{free_port()}"
    try:
        stage_inputs(tmp, mc_url, obs_url)
        stage_bring_up(mc_url)
        run_id = stage_place(mc_url)
        if ENV != "pollen":
            stage_run(mc_url, obs_url, run_id)
        stage_down()
    except Stop as why:
        check("the session stopped at the first stage that cannot proceed", False, str(why))
    finish(f"core path {ROBOT} on {ENV}")


if __name__ == "__main__":
    main()

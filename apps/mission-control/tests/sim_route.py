"""NOT in CI (a simulator): one given route through every room of the apartment, driven over the core path, for the recordings (RFC-0069 step 2) and for a before and after.
The robot knows the map. Between two goals it stands THINKS_S, as it does while a planner thinks: that is when it learns its gyro's drift. The route is one mission: each goal is a run of its own, the robot is placed once, at the start, and drives on from where it stopped.

    outpost-host lock -- uv run --frozen python tests/sim_route.py --out FOLDER [--without localisation.odometry.gyro_cw_short]

`--without` drives a copy of the robot's profile, in this run's own folder, that has not the simulator's value named: the "before" of a comparison.
The run folders and recordings are kept in FOLDER; what the robot reached is in FOLDER/route.json."""

import argparse
import json
import math
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import check, finish
from corepath import ENDED, REPO, Stack, Stop, check_imports, pose, wait_for

ROBOT, ENV, START, WITHIN_S = "ev3-base-oak", "mujoco", (0.0, 2.3, math.pi / 2), 1800
THINKS_S = 8.0
# the middle of the widest open floor of each room, and back to the first: a round
ROUTE = {"kitchen": (-3.25, 1.75), "living": (-1.85, -1.95), "corridor": (-0.15, -2.35), "bath": (2.65, -1.85), "office": (1.95, 0.05), "bedroom": (2.45, 2.45),
         "corridor again": (-0.25, 1.95), "kitchen again": (-3.25, 1.75)}

ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True, type=Path)
ap.add_argument("--without", action="append", default=[], metavar="KEY")
ARGS = ap.parse_args()


def profile_without(keys: list) -> Path:
    raw = json.loads((REPO / "robots" / ROBOT / "profile.json").read_text())
    for key in keys:
        *path, name = key.split(".")
        block = raw["variants"]["sim"]
        for k in path:
            block = block[k]
        del block[name]
        block.get("provenance", {}).pop(name, None)
    out = ARGS.out / "profile.json"
    out.write_text(json.dumps(raw))
    return out


class Planner(BaseHTTPRequestHandler):
    """A stand-in on this machine for the planner's model: the route's next goal, after THINKS_S. No model is asked."""

    def log_message(self, *_):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        done = json.loads(next(m["content"] for m in reversed(body["messages"]) if m["role"] == "user"))["steps"]
        time.sleep(THINKS_S)
        failed = next((d for d in done if d["result"]["state"] != "reached"), None)
        if failed or len(done) == len(ROUTE):
            said = {"why": "the route is over", "next": {"report": "failed" if failed else "done", "answer": "The route is over."}}
        else:
            name, (x, y) = list(ROUTE.items())[len(done)]
            said = {"why": "the next room of the route", "next": {"tool": "go_to", "inputs": {"x": x, "y": y}, "say": f"go to the {name}"}}
        raw = json.dumps({"id": "route", "model": "route", "object": "chat.completion",
                          "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(said)}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class Routed(Stack):
    def _inputs(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Planner)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        (self.tmp / "token").write_text("a stand-in needs none\n")
        (self.tmp / "planner.json").write_text(json.dumps({"base_url": f"http://127.0.0.1:{server.server_port}/v1", "model": "route", "token_file": str(self.tmp / "token"), "timeout_s": 60}))
        self.mc_args = ["--planner", str(self.tmp / "planner.json")]
        super()._inputs()


def drive(s: Stack) -> list:
    """One mission: its later goals go on from where the robot stands. A goal that fails ends it."""
    st, reply = s.api("POST", "/tasks", {"text": "do the round of the rooms", "robot": ROBOT, "map_mode": "scene", "start_pose": pose(START)})
    if st != 201:
        raise Stop(f"the route was not taken: {reply}")
    task = f"/tasks/{reply['task']['id']}"
    if reply["task"]["state"] != "proposed" or (st := s.api("POST", task + "/start", {})[0]) != 200:
        raise Stop(f"the route was not started ({st}): {reply['task']}")
    ended = wait_for(lambda: (t := s.api("GET", task)[1]["task"])["state"] in ("done", "failed", "not_found", "stopped", "impossible") and t, WITHIN_S, 2.0) or s.api("GET", task)[1]["task"]
    print(json.dumps(ended)[:3000], flush=True)
    rows = []
    for name, step in zip(ROUTE, ended["steps"]):
        run = s.run(step["run"]) if step.get("run") else {}
        folder = s.nav_folder() / (run.get("run_key") or "none").split("/")[-1]
        wait_for(lambda: (folder / "runner.json").is_file(), 30)
        said = json.loads((folder / "runner.json").read_text()) if (folder / "runner.json").is_file() else {}
        rows.append({"goal": name, "state": run.get("state"), "reason": run.get("reason"), "run": folder.name, "rtf": (said.get("clock") or {}).get("rtf"), "no_verdict": said.get("no_verdict")})
        print(json.dumps(rows[-1]), flush=True)
    return rows


def main() -> None:
    check_imports(Path(__file__), Path(__file__).with_name("corepath.py"))
    ARGS.out.mkdir(parents=True)
    rows = []
    try:
        with Routed(ROBOT, ENV, keep=False, prefix="rt-", seed_profile=profile_without(ARGS.without)) as s:
            s.bring_up()
            rows = drive(s)
            shutil.copytree(s.nav_folder(), ARGS.out / "nav", ignore=shutil.ignore_patterns("*.sock", "payload-data"))
            shutil.copytree(s.tmp / "data" / "runs", ARGS.out / "runs")
            s.down()
    except Stop as exc:
        check("the route was driven", False, str(exc))
    (ARGS.out / "route.json").write_text(json.dumps(rows, indent=1))
    check(f"every goal of the route was reached ({sum(r['state'] == 'reached' for r in rows)} of {len(ROUTE)})", len(rows) == len(ROUTE) and all(r["state"] == "reached" for r in rows))
    finish("the route")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""RFC-0053 step c9's helper: the scratch installation, the stand-in gateway and the one referee goal, for the zero-cost run and for the capped live one (docs/wip/SLOW-LOOP-C9.md).

    slow_loop_c9.py prepare DIR --port P --key-file F [--gateway-base URL] [--cap-demo N] [--fake-key]
    slow_loop_c9.py fake-gateway DIR [--fixed] [--variant V]   # the gateway library's fake provider on loopback, answering as the image-reading oracle does (--fixed: four fixed pixels); writes DIR/fake-gateway.url and serves until SIGTERM
    slow_loop_c9.py goal DIR [--start X,Y,YAW] [--goal X,Y]                    # one goal on the robot `up` brought up: place, goal.start, wait, then the evidence (no paid call is made by this command itself)

Run it with apps/perception's interpreter (it has runfile and outpost_modelgate). Nothing here reads or writes ~/.config/outpost/installation.json. The key file is only ever read by
`outpost_modelgate.keyfile` (mode checked), and its value is never printed. The robot runs on its registered profile (`robots/ev3-base-oak/profile.json`, `variants.sim.sensors.perception`): its
`max_calls_per_goal` is the cap, because the referee does not send `max_s` (libs/runner/src/outpost_runner/navapi.py: `PartRecording(self.perception["control"])`). `--cap-demo` is for the zero-cost run.
"""

import argparse
import json
import signal
import sys
import threading
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ROBOT, ENV, SCENE = "ev3-base-oak", "mujoco", "apartment-objects"
START = [0.0, 2.3, 1.5708]
GOAL = (1.0, 2.3)
FAKE_KEY = "fake-c9-not-a-key"


def lowered_profile(cap: int) -> dict:
    """The registered profile with one number changed, `max_calls_per_goal`: for the zero-cost run to reach its cap in a short goal. The live run never uses it."""
    raw = json.loads((REPO / "robots" / ROBOT / "profile.json").read_text())
    raw["variants"]["sim"]["sensors"]["perception"]["max_calls_per_goal"] = cap
    return raw


def prepare(a) -> int:
    from outpost_modelgate.keyfile import read_key_file
    d = Path(a.dir)
    for sub in ("data", "state"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    key_file = Path(a.key_file).expanduser()
    if a.fake_key:
        key_file.write_text(f"LITELLM_API_KEY={FAKE_KEY}\n")
        key_file.chmod(0o600)
    base = a.gateway_base or read_key_file(key_file, var="LITELLM_API_BASE")
    robot = {"registration": str(REPO / "robots" / ROBOT / "registration.json")}
    if a.cap_demo is not None:
        from runfile.profilestore import Store
        src = d / "profile-source.json"
        src.write_text(json.dumps(lowered_profile(a.cap_demo)))
        store = d / "state" / "profiles"
        Store(store).seed(ROBOT, src)
        robot["profile"] = str(store / ROBOT)
    inst = {"installation": 1, "data": str(d / "data"), "index": str(d / "state" / "index.sqlite"), "state": str(d / "state"),
            "environments": [{"robot": ROBOT, "environment": ENV, "host": f"http://127.0.0.1:{a.port}"}],
            "robots": {ROBOT: robot},
            "gateway": {"base_url": base, "key_file": str(key_file.resolve()), "aliases": {"robot-er2": "yx1000"}, **({"stand_in": True} if a.fake_key else {})}}
    (d / "installation.json").write_text(json.dumps(inst, indent=1))
    print(f"prepared {d / 'installation.json'}: {ROBOT} in {ENV} on 127.0.0.1:{a.port}, profile {'the registered one with max_calls_per_goal ' + str(a.cap_demo) if a.cap_demo is not None else 'the registered one'}, "
          f"gateway key file {key_file} (mode {oct(key_file.stat().st_mode & 0o777)})")
    return 0


def fake_gateway(a) -> int:
    if not a.fixed:      # the default: the image-reading oracle (apps/perception/tests/rehearsal), which names the cubes the frame shows
        sys.path.insert(0, str(REPO / "apps" / "perception" / "tests" / "rehearsal"))
        import serve
        return serve.serve(a.dir, a.variant)
    sys.path.insert(0, str(REPO / "libs" / "modelgate" / "tests"))
    import fakes
    items = [("red cube", 350, 300), ("green cube", 500, 500), ("blue cube", 650, 700), ("yellow cube", 400, 900)]      # yx1000: [y, x]; the same each time, whatever the frame shows
    text = json.dumps([{"label": label, "point": [y, x], "confidence": 0.9} for label, y, x in items])
    provider = fakes.FakeProvider(lambda *args: fakes.reply(payload=fakes.chat(text)))
    d = Path(a.dir)
    (d / "fake-gateway.url").write_text(provider.url)
    stopped = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    print(f"fake gateway at {provider.url}", flush=True)
    stopped.wait()
    (d / "fake-gateway.requests").write_text(str(len(provider.requests)))
    provider.close()
    return 0


class Referee:
    """The referee's API: newline JSON-RPC on TCP, one request per connection here."""

    def __init__(self, address: str):
        self.host, _, port = address.rpartition(":")
        self.port = int(port)

    def __call__(self, method, **params):
        import socket
        with socket.create_connection((self.host, self.port), timeout=30) as s:
            s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) + "\n").encode())
            reply = json.loads(s.makefile().readline())
        if "error" in reply:
            raise SystemExit(f"{method}: {reply['error']}")
        return reply["result"]


def find_referee(inst_path: Path) -> tuple:
    import urllib.request
    inst = json.loads(inst_path.read_text())
    url = inst["environments"][0]["host"] + "/environments"
    rows = json.loads(urllib.request.urlopen(url, timeout=15).read())["environments"]
    row = next(r for r in rows if r["robot"] == ROBOT)
    return row["referee"], row


def goal(a) -> int:
    d = Path(a.dir)
    address, row = find_referee(d / "installation.json")
    ref = Referee(address)
    print(f"referee {address}; perception row: { {k: v for k, v in (row.get('perception') or {}).items() if k != 'pid'} }; image: {row.get('image')}")
    per = row.get("perception") or {}
    if per.get("state") in ("off", "failed") or not per.get("control"):      # an off row must never pass for a perception run: the goal would run with no model and the report would say nothing of it
        print(f"STOP: the perception row is not running ({per.get('state') or 'no row'}: {per.get('reason') or 'no perception process in the host service row'}); no goal was started", flush=True)
        return 3
    start, goal_xy = a.start, a.goal
    print("start", start, "goal", goal_xy, flush=True)
    print("runner.place:", json.dumps(ref("runner.place", start_pose=dict(zip(("x", "y", "yaw"), start)))), flush=True)
    end = time.monotonic() + 300
    while time.monotonic() < end:
        placement = (ref("runner.status") or {}).get("placement") or {}
        if placement.get("state") in ("placed", "failed"):
            break
        time.sleep(1)
    print("placement:", json.dumps(placement))
    if placement.get("state") != "placed":
        return 1
    if a.object:        # RFC-0058: the goal finds its object through the model; Mission Control's defaults for the kind
        kind, params, budget = "go_to_object", {"kind": a.object, "via": "perception", **({"search": True} if a.search else {})}, {"minutes": a.within_s / 60}
        done = {"within_m": 0.35, "facing_deg": 45.0, "within_s": a.within_s}
    else:
        kind, params, budget, done = "point", {"x": goal_xy[0], "y": goal_xy[1]}, None, {"within_m": 0.25, "within_s": a.within_s}
    spec = {"kind": kind, "params": params, "budget": budget, "conditions": {"done_when": done, "guardrails": []}, "seed": {"objects": [], "areas": []},
            "goal_run": {"id": 1, "name": "c9", "kind": kind, "robot": ROBOT, "site": None}, "start_pose": dict(zip(("x", "y", "yaw"), start)), "map_mode": "scene"}
    started = ref("goal.start", **spec)
    print("goal.start:", json.dumps({k: started.get(k) for k in ("run_key", "state", "error")}))
    end = time.monotonic() + a.within_s + 120
    status = {}
    while time.monotonic() < end:
        status = ref("goal.status")
        if status.get("state") not in ("running", "starting", None):
            break
        time.sleep(2)
    print("goal.status:", status.get("state"), status.get("reason"))
    if a.object:
        print("result:", json.dumps(status.get("result")))
        for row in (ref("goal.status").get("decisions") or []):
            print(f"  {row.get('t')} s {row.get('rule')}: {row.get('text')}")
    time.sleep(3)
    key = started.get("run_key") or ""
    ref_status = ref("runner.status")
    print("runner.status truth_connections:", json.dumps(ref_status.get("truth_connections")))
    runner_json = next(iter(sorted((d / "state").rglob(f"{key.split('/')[-1]}/runner.json"))), None) if key else None
    if runner_json is None:
        runner_json = next(iter(sorted(d.rglob("runner.json"), key=lambda p: p.stat().st_mtime, reverse=True)), None)
    print("runner.json:", runner_json)
    if runner_json:
        doc = json.loads(runner_json.read_text())
        check = dict(doc.get("perception_check") or {})
        check.pop("per_answer", None)
        print("truth_connections:", json.dumps(doc.get("truth_connections")))
        print("perception_connections:", json.dumps(doc.get("perception_connections")))
        print("perception_part:", json.dumps(doc.get("perception_part")))
        print("build:", json.dumps(doc.get("build")))
        print("perception_check:", json.dumps(check))
        if doc.get("goal_check"):
            print("goal_check:", json.dumps(doc["goal_check"]))
        print("clock:", json.dumps(doc.get("clock")), "truth_copy unpaired:", (doc.get("truth_copy") or {}).get("unpaired"))
        official = next(iter((d / "data" / "runs").rglob("run.mcap")), None)
        if official:
            from runfile import mcapio
            records = mcapio.read(official.parent)
            seen = {}
            for _, kind, body in records:
                if kind == "sensor":
                    seen[body["topic"]] = seen.get(body["topic"], 0) + 1
            print("official run:", official, "parts", json.dumps(records[0][2].get("parts")), "sensor records", json.dumps(seen))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("dir")
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--key-file", required=True)
    p.add_argument("--gateway-base", help="default: LITELLM_API_BASE of the key file")
    p.add_argument("--cap-demo", type=int, help="the zero-cost run only: the registered profile with this max_calls_per_goal, to see `goal_cap` in a short goal")
    p.add_argument("--fake-key", action="store_true", help="write the key file with a fake key (the zero-cost run)")
    f = sub.add_parser("fake-gateway")
    f.add_argument("dir")
    f.add_argument("--fixed", action="store_true", help="the old stand-in: the same four pixels whatever the frame shows (plumbing only, no geometry)")
    f.add_argument("--variant", default="perfect", choices=["perfect", "empty", "offset", "wrong-colour", "green-called-red", "late"], help="how the oracle errs (default: it does not)")
    g = sub.add_parser("goal")
    g.add_argument("dir")
    g.add_argument("--within-s", type=float, default=150.0)
    g.add_argument("--start", type=lambda t: [float(v) for v in t.split(",")], default=START, help="x,y,yaw of the placement (default 0,2.3,1.5708: facing +y, the cubes behind it)")
    g.add_argument("--goal", type=lambda t: [float(v) for v in t.split(",")], default=list(GOAL), help="x,y of the goal (default 1.0,2.3)")
    g.add_argument("--search", action="store_true", help="with --object: go on through the rooms until it is seen (RFC-0061)")
    g.add_argument("--object", metavar="NAME", help="go to this object through perception instead (RFC-0058): `red cube`")
    a = ap.parse_args()
    return {"prepare": prepare, "fake-gateway": fake_gateway, "goal": goal}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())

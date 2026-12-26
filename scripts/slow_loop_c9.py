#!/usr/bin/env python3
"""RFC-0053 step c9's helper: the scratch installation, the stand-in gateway and the one referee goal, for the zero-cost run and for the capped live one (docs/wip/SLOW-LOOP-C9.md).

    slow_loop_c9.py prepare DIR --port P --key-file F [--gateway-base URL] [--cap N] [--fake-key]
    slow_loop_c9.py fake-gateway DIR            # the gateway library's fake provider on loopback; writes DIR/fake-gateway.url and serves until SIGTERM
    slow_loop_c9.py goal DIR                    # one goal on the robot `up` brought up: place, goal.start, wait, then the evidence (no paid call is made by this command itself)

Run it with apps/perception's interpreter (it has runfile and outpost_modelgate). Nothing here reads or writes ~/.config/outpost/installation.json. The key file is only ever read by
`outpost_modelgate.keyfile` (mode checked), and its value is never printed. `prepare` copies the library's ev3-base-oak profile into a scratch profile store with a `perception` block of the
simulator's variant: the library profile has none (RFC-0053 c4 is not on main), so the robot's own `outpost-host up` would start no perception process. The block is the fixture's
(apps/perception/tests/fixtures/ev3-base-oak.profile.json) with the scene's four cubes as its vocabulary and `max_calls_per_goal` set to the cap named: the goal's cap, because the referee does not send
`max_s` (libs/runner/src/outpost_runner/navapi.py: `PartRecording(self.perception["control"])`), so the profile's number is the only cap there is.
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
CUBES = ("red cube", "green cube", "blue cube", "yellow cube")


def scratch_profile(cap: int) -> dict:
    raw = json.loads((REPO / "robots" / ROBOT / "profile.json").read_text())
    # the scene's objects are all `kind: cube` and differ by label and colour (scenes/apartment-objects), and the check pairs a detection with an object of its own kind: one kind, `cube`
    vocab = {"cube": {"radius_m": 0.05, "z0": 0.0, "z1": 0.1, "aliases": list(CUBES)}}
    prov = {f"vocabulary.cube.{k}": "assumed" for k in ("radius_m", "z0", "z1")}
    prov.update({k: "chosen" for k in ("period_s", "max_answer_age_s", "lost_after_s", "unscored_confidence", "max_calls_per_goal", "assoc_m")})
    block = {"kind": "perception", "segment": "vision.point", "period_s": 3.0, "max_answer_age_s": 8.0, "lost_after_s": 30.0, "unscored_confidence": 0.5, "max_calls_per_goal": cap,
             "assoc_m": 0.15, "vocabulary": vocab, "provenance": prov,
             "measured": "not measured: B2 T1's latencies are one session's, on frames of the computer vision session's renders; the cubes' size is scenes/apartment-objects' 0.1 m, half of it as the radius",
             "why": "how often and how long the perception process asks a model, how many asks one goal may make (the cap), and what a kind's nominal size is; a scratch block of the c9 run, not the library profile's"}
    raw.setdefault("variants", {}).setdefault("sim", {}).setdefault("sensors", {})["perception"] = block
    return raw


def prepare(a) -> int:
    from outpost_modelgate.keyfile import read_key_file
    from runfile.profilestore import Store
    d = Path(a.dir)
    for sub in ("data", "state"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    key_file = Path(a.key_file).expanduser()
    if a.fake_key:
        key_file.write_text(f"LITELLM_API_KEY={FAKE_KEY}\n")
        key_file.chmod(0o600)
    base = a.gateway_base or read_key_file(key_file, var="LITELLM_API_BASE")
    src = d / "profile-source.json"
    src.write_text(json.dumps(scratch_profile(a.cap)))
    store = d / "state" / "profiles"
    Store(store).seed(ROBOT, src)
    inst = {"installation": 1, "data": str(d / "data"), "index": str(d / "state" / "index.sqlite"), "state": str(d / "state"),
            "environments": [{"robot": ROBOT, "environment": ENV, "host": f"http://127.0.0.1:{a.port}"}],
            "robots": {ROBOT: {"registration": str(REPO / "robots" / ROBOT / "registration.json"), "profile": str(store / ROBOT)}},
            "gateway": {"base_url": base, "key_file": str(key_file.resolve()), "aliases": {"robot-er2": "yx1000"}}}
    (d / "installation.json").write_text(json.dumps(inst, indent=1))
    print(f"prepared {d / 'installation.json'}: {ROBOT} in {ENV} on 127.0.0.1:{a.port}, cap {a.cap} calls, gateway key file {key_file} (mode {oct(key_file.stat().st_mode & 0o777)})")
    return 0


def fake_gateway(a) -> int:
    sys.path.insert(0, str(REPO / "libs" / "modelgate" / "tests"))
    import fakes
    items = [("cube", 350, 300), ("cube", 500, 500), ("cube", 650, 700), ("cube", 400, 900)]      # yx1000: [y, x]; the same each time, whatever the frame shows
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
    print("runner.place:", json.dumps(ref("runner.place", start_pose=dict(zip(("x", "y", "yaw"), START)))), flush=True)
    end = time.monotonic() + 300
    while time.monotonic() < end:
        placement = (ref("runner.status") or {}).get("placement") or {}
        if placement.get("state") in ("placed", "failed"):
            break
        time.sleep(1)
    print("placement:", json.dumps(placement))
    if placement.get("state") != "placed":
        return 1
    spec = {"kind": "point", "params": {"x": GOAL[0], "y": GOAL[1]}, "budget": None,
            "conditions": {"done_when": {"within_m": 0.25, "within_s": a.within_s}, "guardrails": []}, "seed": {"objects": [], "areas": []},
            "goal_run": {"id": 1, "name": "c9", "kind": "point", "robot": ROBOT, "site": None}, "start_pose": {"x": START[0], "y": START[1], "yaw": START[2]}, "map_mode": "scene"}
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
    p.add_argument("--cap", type=int, default=50, help="max_calls_per_goal of the scratch profile")
    p.add_argument("--fake-key", action="store_true", help="write the key file with a fake key (the zero-cost run)")
    f = sub.add_parser("fake-gateway")
    f.add_argument("dir")
    g = sub.add_parser("goal")
    g.add_argument("dir")
    g.add_argument("--within-s", type=float, default=150.0)
    a = ap.parse_args()
    return {"prepare": prepare, "fake-gateway": fake_gateway, "goal": goal}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())

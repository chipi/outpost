#!/usr/bin/env python3
"""The slow loop from Mission Control, in one command (docs/wip/SLOW-LOOP-C9.md section 9).

    python3 scripts/slow_loop_mc.py stand-in [--prove]                       # no paid call: the image-reading stand-in answers
    python3 scripts/slow_loop_mc.py live KEY_FILE --gateway-base URL [--prove]   # PAID calls: the gateway's model; asks for a typed yes first

It makes a scratch folder under ~/.cache/robotics-lab-rounds (short paths: a unix socket's path has a length limit), writes an installation file there, and starts, on free loopback ports,
the stand-in gateway (stand-in only), the host service, the Observatory and Mission Control, each waited for until it answers. Then it prints the one address to open and what to click, and waits.
Ctrl-C (or SIGTERM) takes the robot down and stops exactly the processes this command started, by their own ids. It starts nothing else, reads nothing of ~/.config/outpost and never touches the
operator's own services; it does not hold the simulator lock (the host service takes it for each bring-up, placement and take-down).

--prove: no browser. The same stack, then through Mission Control's API only: bring the robot up in the simulator, check its camera AI is on, send the point goal (a start pose, the scene as the
map), wait for it to end, read the score through the Observatory's API and through Mission Control's runs list, print them, stop everything. Exit 0 only for a scored run; 3 the camera AI is not
on; 1 the robot or the goal did not come to an end; 4 no score; 5 a stand-in run not labelled stand-in.

`live` passes the key file's path to the host service and never opens the file. The gateway's address is not in the key file for this command: give it with --gateway-base (https)."""

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ROBOT, ENV, WORLD = "ev3-base-oak", "mujoco", "apartment-objects"
START = {"x": 0.0, "y": 2.3, "yaw": -1.5708}       # the c9 case (docs/wip/SLOW-LOOP-C9.md 7a): facing the red cube, the green far ahead
POINT = (0.2, -0.4)
ROUNDS = Path.home() / ".cache" / "robotics-lab-rounds"
SOCKET_PATH_MAX = 107
PROGRAMS = {"python": REPO / "apps/perception/.venv/bin/python", "host": REPO / "libs/simhost/.venv/bin/outpost-host",
            "observatory": REPO / "apps/observatory/.venv/bin/observatory", "control": REPO / "apps/mission-control/.venv/bin/mission-control"}
SYNC = {"python": "make sync-perception", "host": "make sync-libs sync-gate", "observatory": "make sync-observatory", "control": "make sync-mission-control"}
FOREIGN_ENV = ("OBSERVATORY_DATA", "OBSERVATORY_INDEX", "OBSERVATORY_URL", "MISSION_CONTROL_STATE", "MISSION_CONTROL_ROBOTS", "MISSION_CONTROL_BIND", "MISSION_CONTROL_URL", "MISSION_CONTROL_TOKEN",
               "OUTPOST_HOST_TOKEN", "OUTPOST_MODELGATE_KEY_FILE_VISION")
GONE = {"started": []}


def say(text: str = "") -> None:
    print(text, flush=True)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(method: str, url: str, body=None, timeout: float = 30.0):
    """(status, parsed JSON or None); an HTTP error comes back as a value, a refused connection as (None, text)."""
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw, code = r.read(), r.status
    except urllib.error.HTTPError as exc:
        raw, code = exc.read(), exc.code
    except (OSError, ValueError) as exc:
        return None, str(exc)
    try:
        return code, json.loads(raw or b"{}")
    except ValueError:
        return code, None


def wait_until(what: str, ready, timeout: float, every: float = 0.5, procs=()):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for name, p in procs:
            if p.poll() is not None:
                raise SystemExit(f"{name} exited {p.returncode} while waiting for {what}: see its log in the scratch folder")
        got = ready()
        if got:
            return got
        time.sleep(every)
    raise SystemExit(f"timed out after {timeout:g} s waiting for {what}")


def start(name: str, argv: list, d: Path, env: dict) -> subprocess.Popen:
    log = open(d / f"{name}.log", "ab")
    p = subprocess.Popen([str(a) for a in argv], stdout=log, stderr=subprocess.STDOUT, env=env, cwd=str(REPO))
    GONE["started"].append((name, p))
    say(f"started {name}, pid {p.pid}, log {d / (name + '.log')}")
    return p


def stop_started(host_url: str | None, env: dict) -> None:
    """The robot down (best effort, through our own host service), then SIGTERM to each process this command started, in reverse, SIGKILL to one that is still there after 15 s: by pid, no other."""
    if host_url and any(n == "host" for n, _ in GONE["started"]):
        try:
            subprocess.run([str(PROGRAMS["host"]), "down", ROBOT, "--service", host_url, "--force"], env=env, timeout=120, capture_output=True)
        except (OSError, subprocess.SubprocessError):
            pass
    for name, p in reversed(GONE["started"]):
        if p.poll() is None:
            p.terminate()
    for name, p in reversed(GONE["started"]):
        try:
            p.wait(timeout=15)
        except subprocess.TimeoutExpired:
            say(f"{name} (pid {p.pid}) did not stop in 15 s: killed")
            p.kill()
            p.wait()
    say("stopped: " + ", ".join(f"{n} {p.pid}" for n, p in GONE["started"]))
    GONE["started"].clear()


def cap_of_profile() -> int | None:
    try:
        raw = json.loads((REPO / "robots" / ROBOT / "profile.json").read_text())
        return raw["variants"]["sim"]["sensors"]["perception"]["max_calls_per_goal"]
    except (OSError, ValueError, KeyError):
        return None


def installation(d: Path, ports: dict, key_file: Path, base: str, stand_in: bool) -> dict:
    return {"installation": 1, "data": str(d / "d"), "index": str(d / "s" / "index.sqlite"), "state": str(d / "s"), "observatory": f"http://127.0.0.1:{ports['observatory']}",
            "environments": [{"robot": ROBOT, "environment": ENV, "host": f"http://127.0.0.1:{ports['host']}"}],
            "robots": {ROBOT: {"registration": str(REPO / "robots" / ROBOT / "registration.json")}},
            "gateway": {"base_url": base, "key_file": str(key_file), "aliases": {"robot-er2": "yx1000"}, **({"stand_in": True} if stand_in else {})}}


def confirm_live(key_file: Path, base: str) -> None:
    cap = cap_of_profile()
    say("\n*** THIS MAKES PAID CALLS ***")
    say(f"Every ask the camera AI makes goes to {base} with the key in {key_file} and costs money.")
    say(f"The cap is the robot's profile's max_calls_per_goal: {cap if cap is not None else 'not readable: do not go on'} calls per goal, one every 3 s while the goal runs;")
    say("a goal sent more than once, or a long one, spends that much each time. The key's own budget is the second limit. Nothing here changes either number.")
    if cap is None:
        raise SystemExit("refused: the cap could not be read from the profile")
    if input("Type yes to go on: ").strip() != "yes":
        raise SystemExit("not confirmed: nothing was started")


def build(a) -> tuple:
    """The scratch folder, the installation file and the ports. Nothing is started here."""
    for key, program in PROGRAMS.items():
        if not program.exists() and not a.dry_run:
            raise SystemExit(f"{program} is not there: run `{SYNC[key]}` first")
    d = ROUNDS / ("s" + datetime.now().strftime("%d%H%M%S"))
    longest = len(str(d / "s" / "host" / f"{ROBOT}-{ENV}" / f"{ROBOT}-perception.sock").encode())
    if longest > SOCKET_PATH_MAX:
        raise SystemExit(f"the robot's sockets would have paths of {longest} bytes, over the {SOCKET_PATH_MAX} a Unix socket allows, and its camera would not be read: use a shorter folder")
    for sub in ("d", "s", "robots"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    ports = {k: free_port() for k in ("host", "observatory", "control")}
    if a.mode == "live":
        key_file = Path(a.key_file).expanduser().resolve()
        if not key_file.is_file():
            raise SystemExit(f"{key_file} is not a file")
        if key_file.stat().st_mode & 0o077:
            raise SystemExit(f"{key_file} is readable by others (mode {oct(key_file.stat().st_mode & 0o777)}): chmod 600 it; the file is not opened here")
        if not a.gateway_base or not a.gateway_base.startswith("https://"):
            raise SystemExit("live needs --gateway-base https://... (the key file is not read here, so its address is not taken from it)")
        base, stand_in = a.gateway_base, False
    else:
        key_file, base, stand_in = d / "fake-key.env", "pending", True
        key_file.write_text("LITELLM_API_KEY=fake-stand-in-not-a-key\n")
        key_file.chmod(0o600)
    return d, ports, key_file, base, stand_in


def prove(mc: str, obs: str, stand_in: bool) -> int:
    say("\n== prove: through Mission Control's API")
    st, b = http("POST", f"{mc}/api/v1/robots/{ROBOT}/environment", {"environment": ENV, "world": WORLD})
    if st != 202:
        say(f"bring-up refused: {st} {b}")
        return 1

    def up():
        s, rows = http("GET", f"{mc}/api/v1/robots/{ROBOT}/environments")
        row = next((r for r in (rows or {}).get("environments", []) if r.get("environment") == ENV), {})
        if row.get("state") == "failed":
            raise SystemExit(f"the robot failed to come up: {row.get('reason')}")
        return row if row.get("state") == "up" else None
    wait_until("the robot to be up", up, 600, 2)
    st, b = http("GET", f"{mc}/api/v1/robots")
    brief = next((r for r in (b or {}).get("robots", []) if r.get("id") == ROBOT), {})
    ai = brief.get("camera_ai")
    say(f"camera AI: {json.dumps(ai)}")
    if not ai or ai.get("state") != "on":
        say("STOP: the camera AI is not on; no goal was sent")
        return 3
    goal = {"goal": {"kind": "point", "params": {"x": POINT[0], "y": POINT[1]}, "done_when": {"within_m": 0.25, "within_s": 150.0}}, "robots": [ROBOT], "target": "sim",
            "start_pose": START, "map_mode": "scene"}
    st, b = http("POST", f"{mc}/api/v1/goal-runs", goal)
    run = (b or {}).get("run", b) if st == 201 else None
    if not run:
        say(f"the goal was refused: {st} {b}")
        return 1
    say(f"goal run {run['id']} started: point {POINT}, from {START}")

    def ended():
        s, doc = http("GET", f"{mc}/api/v1/goal-runs/{run['id']}")
        r = (doc or {}).get("run", doc) or {}
        return r if r.get("state") not in (None, "queued", "running") else None
    final = wait_until("the goal to end", ended, 600, 2)
    say(f"goal run ended: {final.get('state')} {final.get('reason') or ''}")
    key = final.get("run_key")
    if not key:
        say("the goal run has no run key: it never started on the navigator")
        return 1

    def scored():
        s, doc = http("GET", f"{obs}/api/v1/runs/{key}/perception")
        return doc if isinstance(doc, dict) and doc.get("state") != "pending" else None
    reading = wait_until("the score to be written", scored, 120, 3)
    say(f"score through the Observatory ({key}): {reading.get('state')}")
    say(f"  {reading.get('line') or reading.get('reason')}")
    st, runs = http("GET", f"{mc}/api/v1/robots/{ROBOT}/runs?limit=20")
    mine = next((r for r in (runs or {}).get("runs", []) if r.get("key") == key), {})
    say(f"score through Mission Control's runs list: {json.dumps(mine.get('camera_ai'))}")
    if reading.get("state") != "scored":
        return 4
    if (mine.get("camera_ai") or {}).get("state") != "scored":
        say("Mission Control's runs list does not show the score the Observatory gives")
        return 4
    label = (reading.get("answered_by") or {}).get("label")
    if stand_in and label != "stand-in":
        say(f"a stand-in run is labelled {label!r}, not 'stand-in'")
        return 5
    say("PROVE: PASS (a scored run, read through Mission Control and the Observatory)")
    return 0


def environment(d: Path) -> dict:
    """The programs' environment: this scratch installation, and nothing of the operator's."""
    return {**{k: v for k, v in os.environ.items() if k not in FOREIGN_ENV}, "OUTPOST_INSTALLATION": str(d / "installation.json")}


def start_all(d: Path, ports: dict, key_file: Path, base: str, stand_in: bool, env: dict) -> tuple:
    """The stand-in gateway (stand-in only), the host service, the Observatory and Mission Control, each waited for until it answers. (Mission Control's address, the Observatory's)."""
    host_url, obs_url, mc_url = (f"http://127.0.0.1:{ports[k]}" for k in ("host", "observatory", "control"))
    if stand_in:
        gw = start("gateway", [PROGRAMS["python"], REPO / "scripts/slow_loop_c9.py", "fake-gateway", d], d, env)
        base = wait_until("the stand-in gateway's address", lambda: (d / "fake-gateway.url").read_text().strip() if (d / "fake-gateway.url").exists() else None, 60, 0.3, [("gateway", gw)])
    (d / "installation.json").write_text(json.dumps(installation(d, ports, key_file, base, stand_in), indent=1))
    svc = start("host", [PROGRAMS["host"], "serve", "--bind", f"127.0.0.1:{ports['host']}", "--installation", d / "installation.json", "--keep-frames"], d, env)      # the pictures the model was sent, in d/s/host/<robot>/perception/frames
    wait_until("the host service", lambda: http("GET", f"{host_url}/status", timeout=3)[0] == 200, 60, 0.5, [("host", svc)])
    ob = start("observatory", [PROGRAMS["observatory"], "serve", "--bind", f"127.0.0.1:{ports['observatory']}"], d, env)
    wait_until("the Observatory", lambda: http("GET", f"{obs_url}/api/v1/health", timeout=3)[0] == 200, 60, 0.5, [("observatory", ob)])
    mc = start("control", [PROGRAMS["control"], "serve", "--robots", d / "robots", "--state", d / "s" / "control", "--bind", f"127.0.0.1:{ports['control']}"], d, env)
    wait_until("Mission Control", lambda: http("GET", f"{mc_url}/api/v1/health", timeout=3)[0] == 200, 60, 0.5, [("control", mc)])
    return mc_url, obs_url


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    sub.add_parser("stand-in")
    lv = sub.add_parser("live")
    lv.add_argument("key_file", help="the vision key file (mode 0600): its path is passed on, the file is never opened here")
    lv.add_argument("--gateway-base", help="the gateway's https address")
    for p in sub.choices.values():
        p.add_argument("--prove", action="store_true", help="no browser: send the goal through Mission Control's API and read the score; exit non-zero without one")
        p.add_argument("--dry-run", action="store_true", help="write the scratch folder and the installation file, print what would start, start nothing")
    a = ap.parse_args()
    d, ports, key_file, base, stand_in = build(a)
    if a.mode == "live" and not a.dry_run:
        confirm_live(key_file, base)
    env = environment(d)
    host_url, obs_url, mc_url = (f"http://127.0.0.1:{ports[k]}" for k in ("host", "observatory", "control"))
    if a.dry_run:
        (d / "installation.json").write_text(json.dumps(installation(d, ports, key_file, base if base != "pending" else "http://127.0.0.1:0", stand_in), indent=1))
        say(f"dry run: {d / 'installation.json'} written, nothing started")
        say(f"would start, in order: {'the stand-in gateway, ' if stand_in else ''}outpost-host serve {host_url}, observatory serve {obs_url}, mission-control serve {mc_url}")
        return 0
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    code = 0
    try:
        start_all(d, ports, key_file, base, stand_in, env)
        say("\nAll four answer." if stand_in else "\nThe host service, the Observatory and Mission Control answer.")
        say(f"Scratch folder: {d}")
        if a.prove:
            code = prove(mc_url, obs_url, stand_in)
        else:
            say(f"\nOPEN: {mc_url}/\n")
            say(f"1. Click {ROBOT} in the robot list.")
            say(f"2. Run it in: the simulator ({ENV}); World: {WORLD}; click Bring up and wait for the card to say 'Camera AI on (robot-er2)'.")
            say("   If it says 'off' or 'failed', the reason is beside it: say it to whoever set the installation up.")
            say(f"3. Goal: a point, x {POINT[0]} y {POINT[1]}; start pose x {START['x']} y {START['y']} yaw {START['yaw']}; map: the simulator's scene; Run now.")
            say("4. When it ends, 'Runs in the Observatory' shows the run with a 'Camera AI' line: asks, found, matched, wrong, missed, the errors in metres, and who answered.")
            say("   'Score in the Observatory' opens the full numbers.")
            if not stand_in:
                say("\nPAID: each goal makes calls to the real gateway, up to the cap above.")
            say("\nCtrl-C stops the robot and the four programs started here (and only those).")
            while True:
                for name, p in GONE["started"]:
                    if p.poll() is not None:
                        raise SystemExit(f"{name} exited {p.returncode}: see {d / (name + '.log')}")
                time.sleep(2)
    except KeyboardInterrupt:
        say("\nstopping")
    except SystemExit as exc:
        if exc.code not in (None, 0):
            say(str(exc.code))
        code = code or (exc.code if isinstance(exc.code, int) else 1)
    finally:
        stop_started(host_url, env)
    return code


if __name__ == "__main__":
    sys.exit(main())

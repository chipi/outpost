"""One trace on the core path (RFC-0062 steps 3 and 5): a LEGO robot brought up stepped in MuJoCo through a private host service, as Mission Control asks for it, and its goal given to its own
`outpost-runner referee`. NOT in CI: it needs the robot's meshes and the gate's and the connector's venvs.

    cd libs/runner && uv run --frozen python tests/sim_stepped.py [--robot ev3-base] [--times N]

The same goal from the same placement gives the same run: every navigator tick and every true pose the referee logged, to the last digit; once more with each program stopped by
the machine (SIGSTOP) for STOPPED_S in the middle. A goal that follows with no placement runs too, and a run says that it was stepped. Nothing here waits on real time for its result,
so it takes no simulator lock of its own (the host service takes it for each bring-up and placement, as always)."""

import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path

from outpost_runner.placement import HostService, Refused
from outpost_runner.privatehost import PrivateHost, processes_with, up_scene
from runfile import keys, mcapio
from runfile.navcontract import ENDS
from runfile.profile import load_profile
from runfile.scratch import scratch_root

REPO = Path(__file__).resolve().parents[3]
START, GOAL, STOPPED_S = {"x": 0.0, "y": 2.3, "yaw": 1.5708}, {"x": 1.0, "y": 2.3}, 3.0
PROGRAMS = {"gate": "outpost-gate", "connector": "outpost-connect", "navigator": None, "referee": " referee "}      # what each command line holds; the navigator's pid is the referee's to say
CAMERA = {"kind": "go_to_object", "params": {"kind": "green_cube", "via": "perception", "search": True}, "budget": {"minutes": 4.0},
          "conditions": {"done_when": {"within_m": 0.35, "facing_deg": 45.0, "within_s": 240.0}, "guardrails": []}, "seed": {"objects": [], "areas": []}}      # a robot that perceives finds the cube itself
failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:700]}]" if detail and not cond else ""), flush=True)
    if not cond:
        failures.append(name)


class Referee:
    """The referee's own socket, a connection for each call, as Mission Control's."""

    def __init__(self, address: str):
        host, _, port = address.rpartition(":")
        self.address = (host, int(port))

    def __call__(self, method: str, params: dict | None = None) -> dict:
        with socket.create_connection(self.address, timeout=120.0) as s:
            s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}) + "\n").encode())
            reply = json.loads(s.makefile().readline())
        result = reply.get("result")
        if "error" in reply or isinstance(result, dict) and result.get("error"):
            raise RuntimeError(f"{method}: {reply}")
        return result


def until(cond, what: str, seconds: float = 90.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if v := cond():
            return v
        time.sleep(0.05)
    raise RuntimeError(f"{what}: not in {seconds:g} s")


@contextmanager
def model(tmp: Path):
    """The installation's `gateway` block of a free stand-in for the vision model, which reads the cubes from the picture it is sent (scripts/slow_loop_c9.py fake-gateway)."""
    key = tmp / "fake-key.env"
    key.write_text("LITELLM_API_KEY=fake-c9-not-a-key\n")
    key.chmod(0o600)
    with open(tmp / "model.log", "w") as log:
        proc = subprocess.Popen([str(REPO / "apps" / "perception" / ".venv" / "bin" / "python"), str(REPO / "scripts" / "slow_loop_c9.py"), "fake-gateway", str(tmp)], stdout=log, stderr=subprocess.STDOUT)
    try:
        url = until(lambda: (tmp / "fake-gateway.url").is_file() and (tmp / "fake-gateway.url").read_text(), "the stand-in model")
        yield {"base_url": url, "key_file": str(key), "aliases": {"robot-er2": "yx1000"}, "stand_in": True}
    finally:
        proc.terminate()
        proc.wait(10)


def goal(ask: Referee, host: PrivateHost, data: Path, place: bool = True, stopped: str | None = None, to: dict = GOAL, what: dict | None = None) -> dict:
    """The goal run once, as it is recorded: its end, the messages of its run and the truth the referee logged."""
    if place:
        ask("runner.place", {"start_pose": START})
        until(lambda: (ask("runner.status").get("placement") or {}).get("state") in ("placed", "failed"), "the placement")
        placed = ask("runner.status")["placement"]
        if placed["state"] != "placed":
            raise RuntimeError(f"not placed: {placed}")
    began = time.monotonic()
    started = ask("goal.start", {**(what or {"kind": "point", "params": to}), "goal_run": {"id": 1, "name": "one trace"}, "map_mode": "scene", "start_pose": START if place else dict(zip(("x", "y", "yaw"), ask("runner.truth")["pose"]))})
    if stopped:
        pids = [ask("runner.status")["navigator_pid"]] if stopped == "navigator" else [p for p, c in processes_with(str(host.tmp)) if {**PROGRAMS, "vision": "outpost-perception"}[stopped] in c]
        time.sleep(0.4)
        for pid in pids:
            os.kill(pid, signal.SIGSTOP)
            threading.Timer(STOPPED_S, os.kill, (pid, signal.SIGCONT)).start()
    end = until(lambda: (st := ask("goal.status")) and st["state"] in ENDS and st, "the goal's end", 180.0)
    real = time.monotonic() - began
    key = started["run_key"]
    folder = keys.run_dir(data, key)
    summary = until(lambda: (folder / "runner.json").is_file() and json.loads((folder / "runner.json").read_text()), "the run's summary")
    truth = next(host.tmp.rglob(f"{keys.split_key(key)[2]}/truth.jsonl"))
    kept = list(mcapio.read(folder, keep_raw=True))
    timed = [m[2]["raw"].pop("real_ms", None) for m in kept if m[1] == "tick"]       # the real time a tick took is the machine's: said, and not compared
    real_time = next((m[2] for m in kept if m[1] == "event" and m[2].get("kind") == "real_time"), None)
    return {"ticks": sum(m[1] == "tick" for m in kept), "timed": sum(v is not None for v in timed), "real_time": real_time, "state": end["state"], "reason": end.get("reason"), "key": key, "summary": summary, "truth": truth.read_text().splitlines(), "messages": [re.sub(r"oak-\d{6}", "oak-n", str(m)) for m in kept if m[1] != "run" and m[2] is not real_time], "real_s": real}      # a frame's number is counted over the image face's life, not the run's; `run`: the record of which run this is (its uuid, its files); the real time the ticks took is the machine's


def differs(a: dict, b: dict) -> str:
    for what in ("state", "truth", "messages"):
        x, y = a[what], b[what]
        if x != y:
            if isinstance(x, str):
                return f"{x} / {y}"
            n = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
            p, q = (x + [""])[n], (y + [""])[n]
            c = next((i for i, (u, v) in enumerate(zip(p, q)) if u != v), 0)
            return f"{what} {n} of {len(x)}, {len(y)}, at {c}: ...{p[max(0, c - 120):c + 80]} / ...{q[max(0, c - 40):c + 80]}"
    return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--times", type=int, default=1, help="how often the goal is repeated undisturbed")
    ap.add_argument("--robot", default="nxt-shooterbot", help="the robot, by its folder in robots/")
    a = ap.parse_args()
    robot = a.robot
    body = (REPO / "robots" / robot / "robot.xml").resolve().parent      # a kit variant's model is its body's
    if not (body / "meshes" / "chassis_collision.stl").is_file():
        print(f"SKIP: no meshes in {body}/meshes (make ldraw-fetch build-robot ROBOT=lego builds them)")
        return 0
    tmp = Path(tempfile.mkdtemp(prefix="ss-", dir=scratch_root()))
    data = tmp / "data"
    data.mkdir()
    try:
        sees = any(s.get("kind") == "perception" for s in load_profile(REPO / "robots" / robot / "profile.json", "sim").data["sensors"].values())
        scene = json.loads((REPO / "scenes" / "apartment-objects" / "scene.json").read_text()) if sees else up_scene(REPO, "mujoco")
        what, programs = (CAMERA, {**PROGRAMS, "vision": "outpost-perception"}) if sees else (None, PROGRAMS)
        with model(tmp) if sees else nullcontext() as gateway, PrivateHost(REPO, [(robot, "mujoco")], data, gateway=gateway) as host:
            svc = HostService(host.url, "")
            svc.up(robot, "mujoco", scene=scene, stepped=True)
            up = svc.wait(robot, 120.0)
            if up.get("state") != "up":
                raise RuntimeError(f"not up: {up}; {host.log_tail(1500)}")
            try:
                svc.up(robot, "mujoco", scene=scene)
                other = ""
            except Refused as exc:
                other = exc.code
            check("a robot that is up stepped is not given to a caller that asks for real time", other == "other_clock", other)
            ask = Referee(next(e for e in svc.environments() if e["robot"] == robot)["referee"])
            try:
                first = goal(ask, host, data, what=what)
                check("the goal is reached", first["state"] == "reached", (first["state"], first["reason"]))
                record = next(m[2] for m in mcapio.read(keys.run_dir(data, first["key"])) if m[1] == "run")
                check("the stored run says when it was really made", abs(record.get("real_started_at_ns", 0) - time.time_ns()) < 120e9, record.get("real_started_at_ns"))
                check("the run says how much real time its navigator's ticks took", first["ticks"] > 20 and first["timed"] >= first["ticks"] - 2 and "median_ms" in str(first["real_time"]), (first["ticks"], first["timed"], first["real_time"]))
                clock = first["summary"]["clock"] or {}
                print(f"     {clock.get('sim_s')} s simulated in {first['summary'].get('real_s')} s, {len(first['truth'])} true poses, {len(first['messages'])} messages", flush=True)
                check("the run says it is stepped, and its simulator kept its clock's time", first["summary"]["build"].get("clock") == "stepped" and clock.get("rtf") == 1.0, (first["summary"]["build"], clock))
                check("every tick has its true pose", (first["summary"]["truth_copy"] or {}).get("unpaired") == 0, first["summary"]["truth_copy"])
                for n in range(a.times):
                    d = differs(first, goal(ask, host, data, what=what))
                    check(f"the same goal again is the same run, to the last digit ({n + 1})", not d, d)
                for who in programs:
                    got = goal(ask, host, data, stopped=who, what=what)
                    d = differs(first, got)
                    check(f"... and with the {who} stopped by the machine for {STOPPED_S:g} s ({got['real_s']:.1f} s)", not d and got["real_s"] > STOPPED_S, d or got["real_s"])
                back = goal(ask, host, data, place=False, to={"x": 0.0, "y": 2.3})
                check("a goal that follows with no placement runs from where the robot stands", back["state"] == "reached", (back["state"], back["reason"]))
            except BaseException:
                for f in sorted(host.tmp.rglob("*.log")):
                    print(f"--- {f.relative_to(host.tmp)}\n{f.read_text()[-1800:]}", flush=True)
                raise
    finally:
        shutil.rmtree(tmp, True)
    print("STEPPED CORE PATH " + ("FAIL " + "; ".join(failures) if failures else "PASS"), flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

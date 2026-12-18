"""The mujoco host kind (gate program nxt-web) starts the LEGO connector in front of nxt-web (RFC-0038 step 9b): `reset` leaves a live `robot` socket that answers
`hello` and `robot.state`, and a `depth` socket that streams `range.frame`, both through `outpost_host.socket`; a second reset restarts both;
`down` stops the connector with nxt-web and leaves no socket. The truth stays on nxt-web's truth port, read-only and of its own (ADR-0022): nothing here reads it
through the connector. Real nxt-web (--sim) and real outpost-connect, on free loopback ports, nothing of the duck's, no brick.
The kind runs nxt-web on MuJoCo, where the meshes are built
(make ldraw-fetch build-robot ROBOT=lego), else it prints SKIP and says why (CI turns a SKIP into a failure). Needs nxt-web's venv (make sync-gate) and the connector's
(make sync-libs). Run: make test-host, or `uv run python tests/test_nxt_connector.py` in libs/simhost."""

import atexit
import json
import math
import os
import shutil
import socket
import sys
import tempfile
import time
from pathlib import Path

import outpost_host
from outpost_host import mujoco

REPO = Path(__file__).resolve().parents[3]
PROJECT = REPO / "robots" / "nxt-shooterbot"
CONNECT = REPO / "libs" / "legoconnect" / ".venv" / "bin" / "outpost-connect"
MESHES = REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl"
PROFILE = REPO / "robots" / "nxt-shooterbot" / "profile.json"

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


for exe in (PROJECT / ".venv" / "bin" / "outpost-gate", CONNECT):
    if not exe.is_file():
        print(f"FAIL {exe} is not there: make sync-gate sync-libs builds it")
        sys.exit(1)

tmp = Path(tempfile.mkdtemp(prefix="nc-"))         # short: a unix socket path is limited to ~100 bytes
atexit.register(shutil.rmtree, tmp, True)
(tmp / "data").mkdir()
os.environ.update(OUTPOST_GATE_DATA=str(tmp / "data"), OBSERVATORY_DATA=str(tmp / "obs"))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def rpc_lines(path, requests, want, seconds=10.0):
    """Send each request on a Unix socket, read lines until `want(messages)` or the time is up: the messages read."""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(1.0)
    s.connect(str(path))
    for i, (method, params) in enumerate(requests, 1):
        s.sendall((json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}) + "\n").encode())
    messages, buf, end = [], b"", time.monotonic() + seconds
    try:
        while time.monotonic() < end and not want(messages):
            try:
                data = s.recv(65536)
            except socket.timeout:
                continue
            if not data:
                break
            buf += data
            *lines, buf = buf.split(b"\n")
            messages += [json.loads(line) for line in lines if line.strip()]
    finally:
        s.close()
    return messages


def host_of(kind: str, state: Path, profile: Path = PROFILE):
    """The host a reset starts: no wheel geometry anywhere in it, the connector reads the profile's (RFC-0044 step 4a)."""
    return outpost_host.parse({"host": 1, "kind": kind, "robot": "nxt-shooterbot", "state": str(state), "gate_program": "nxt-web",
                               "gate": f"127.0.0.1:{free_port()}", "truth_port": free_port(), "project": str(PROJECT),
                               "scene": str(REPO / "scenes" / "apartment" / "scene.json"), "start": [0, 2.3, math.pi / 2],
                               "connector": {"profile": str(profile)}}, tmp / f"{kind}.json")


def turn_ratio(h, seconds: float = 2.5) -> tuple:
    """(the connector's odometry yaw over the truth's yaw, the truth's yaw) after a turn on the spot driven through the connector's robot socket."""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(10.0)
    s.connect(str(outpost_host.socket(h, "robot")))
    f = s.makefile("rw")

    def call(method, params=None):
        f.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params is not None else {})}) + "\n")
        f.flush()
        while True:
            m = json.loads(f.readline())
            if m.get("id") == 1:
                return m["result"]

    try:
        call("hello", {"client": "navigator"})
        call("gate.acquire")
        before = mujoco.read_truth(h)[1][2]
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            call("robot.move", {"vx": 0.0, "vy": 0.0, "vyaw": 0.8})
            time.sleep(0.1)
        call("robot.move", {"vx": 0.0, "vy": 0.0, "vyaw": 0.0})
        time.sleep(0.8)
        yaw = call("robot.state")["odom"]["yaw"]
        turned = math.remainder(mujoco.read_truth(h)[1][2] - before, math.tau)
    finally:
        s.close()
    return yaw / turned, turned


def follows_the_profile() -> None:
    """Perturbation (RFC-0044 plan, 4a): a copy of the NXT's profile with twice the track width, a host that names it, a turn on the spot: the connector's
    odometry turns by half of what the robot did. A connector that took the width from anywhere else would read the same as the unperturbed one."""
    raw = json.loads(PROFILE.read_text())
    odo = raw["localisation"].setdefault("odometry", {})
    odo["track_width_m"] = 0.32                    # twice the simulator's 0.16
    copy = tmp / "profile-wide.json"
    copy.write_text(json.dumps(raw))
    for name, profile, low, high in (("the profile as it is", PROFILE, 0.85, 1.15), ("a profile with twice the track width", copy, 0.40, 0.60)):
        h = host_of("mujoco", tmp / "follow", profile)
        try:
            outpost_host.reset(h)
            ratio, turned = turn_ratio(h)
        finally:
            outpost_host.down(h)
        check(f"the connector's odometry follows the profile's track width: {name}: a turn of {turned:.2f} rad is read as {ratio:.2f} of it, within {low} to {high}",
              turned > 0.5 and low <= ratio <= high, (ratio, turned))


def run(kind: str) -> None:
    state = tmp / kind[:6]
    h = host_of(kind, state)
    web = h.truth_port
    robot, depth = outpost_host.socket(h, "robot"), outpost_host.socket(h, "depth")
    check(f"{kind}: the host names a robot and a depth socket, no map and no gate socket (the NXT has no map; nxt-web's gate is TCP)",
          robot is not None and depth is not None and outpost_host.socket(h, "map") is None and outpost_host.socket(h, "gate") is None, (robot, depth))
    check(f"{kind}: outpost_host.gate, the socket a navigator takes the lease at, is the robot socket (the connector relays gate.* on it), and the plain `socket` still has no gate",
          outpost_host.gate(h) == robot and outpost_host.socket(h, "gate") is None, (outpost_host.gate(h), robot))
    second = (0, 0)
    try:
        outpost_host.reset(h)
        hello = rpc_lines(robot, [("hello", {"client": "navigator"})], lambda m: len(m) >= 1)
        check(f"{kind}: reset gives a live robot socket that answers hello as the connector",
              hello and hello[0]["result"]["name"] == "outpost-connector" and hello[0]["result"]["protocol"] >= 1, hello)
        st = rpc_lines(robot, [("robot.state", {})], lambda m: len(m) >= 1)
        check(f"{kind}: robot.state is the connector's: t_ns and odom, the gate behind it",
              st and "result" in st[0] and st[0]["result"]["t_ns"] > 0 and len(st[0]["result"]["odom"]["position"]) == 3, st)
        frames = rpc_lines(depth, [("hello", {"client": "navigator"}), ("range.stream", None)],
                           lambda m: sum(1 for x in m if x.get("method") == "range.frame") >= 5)
        got = [x["params"] for x in frames if x.get("method") == "range.frame"]
        check(f"{kind}: the depth socket answers range.stream and streams range.frame {{t_ns, range_m, seq}}",
              len(got) >= 5 and all(set(f) == {"t_ns", "range_m", "seq"} for f in got) and all(b["seq"] > a["seq"] for a, b in zip(got, got[1:])), frames[:3])
        check(f"{kind}: the truth is on the truth port of its own, not the connector's, and not the gate's",
              outpost_host.truth_address(h) == ("127.0.0.1", web) and mujoco._at_start(h), outpost_host.truth_address(h))
        first = (int((state / "nxt-web.pid").read_text()), int((state / "outpost-connect.pid").read_text()))
        outpost_host.reset(h)
        second = (int((state / "nxt-web.pid").read_text()), int((state / "outpost-connect.pid").read_text()))
        again = rpc_lines(robot, [("hello", {"client": "navigator"})], lambda m: len(m) >= 1)
        check(f"{kind}: a second reset starts both again (new pids, the old ones gone) and the socket answers",
              first[0] != second[0] and first[1] != second[1] and not mujoco.command_of(first[0]) and not mujoco.command_of(first[1]) and again, (first, second))
    finally:
        outpost_host.down(h)
    pids = [state / "nxt-web.pid", state / "outpost-connect.pid"]
    check(f"{kind}: down stops the connector with nxt-web: no process, no pid file, no socket",
          not any(p.exists() for p in pids) and not robot.exists() and not depth.exists()
          and not mujoco.command_of(second[0]) and not mujoco.command_of(second[1]), [str(p) for p in pids if p.exists()])


if not MESHES.is_file():
    print(f"SKIP mujoco (nxt-web): no meshes in {MESHES.parent} (make ldraw-fetch build-robot ROBOT=lego builds them)")
elif not mujoco.has_mujoco(PROJECT):
    print("SKIP mujoco (nxt-web): nxt-web's venv has no mujoco (make sync-gate)")
else:
    run("mujoco")
    follows_the_profile()

print("test_nxt_connector", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)

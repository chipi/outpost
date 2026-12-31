"""The referee records the perception process as a second controller and hands its recording to the official run (RFC-0053 3.3, 3.5 steps c6, c7 and c8). The process is the REAL
`outpost-perception serve` (apps/perception), started as the host service starts it with its replaced environment, asking the gateway's fake provider on 127.0.0.1 about a stand-in image
socket: no render, no real model, no simulator. The navigator, its process and its truth are stand-ins, as in test_part_hand_off.py.
What it proves: the process's two streams are in the official run's parts (`/perception/calls`, `/perception/answers`); a call in flight at the goal's end lands as `goal_ended` with the copy's
`late` and `outside` both 0 (Q29); the navigator's count of connections to the process's control seam is 0 and counts one it makes; the second count counts a connection the process itself makes
to the truth's address; a failed row, or a seam another client holds, refuses the goal and leaves nothing held; a robot with no process has the summary it always had; the check (c7) is in
`runner.json` and changes nothing of the run.
Run: cd libs/runner && uv run python tests/test_perception_hand_off.py   (apps/perception synced: make sync-perception)"""

import base64
import hashlib
import atexit
import dataclasses
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

from outpost_runner import image_face, hostsession, navapi, robots
from outpost_runner.partrecord import PartRecording, PartRefused
from runfile import childenv, installation, keys, mcapio, navcontract, registry, sensors
from runfile.navcontract import CONTRACT
from runfile.scratch import scratch_root
from runfile.truthcopy import TruthLog

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail else ""))
    if not cond:
        failures.append(name)


REPO = Path(__file__).resolve().parents[3]
PROGRAM = REPO / "apps" / "perception" / ".venv" / "bin" / "outpost-perception"
if not PROGRAM.exists():
    raise SystemExit("FAIL apps/perception is not built: make sync-perception")
sys.path.insert(0, str(REPO / "libs" / "modelgate" / "src"))       # the gateway library, standard library only: the fake provider imports it, and this venv does not carry it
sys.path.insert(0, str(REPO / "apps" / "perception" / "tests"))
from rig import Face, HEIGHT, PROFILE as FIXTURE, WIDTH, fakes, points  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="pc-hand-off-", dir=scratch_root()))
spawned = []
POPEN = subprocess.Popen        # kept before the referee's stand-ins replace it: `navapi.subprocess` is this module


def cleanup():
    for p in spawned:
        try:
            p.kill()
        except OSError:
            pass
    shutil.rmtree(tmp, True)


atexit.register(cleanup)

# ---- the process: the real program, a stand-in image socket, the gateway's fake provider (a 0.5 s answer, so a call is in flight at the goal's end) --------------------------------------------
raw = json.loads(FIXTURE.read_text())
raw["variants"]["sim"]["sensors"]["perception"]["period_s"] = 0.3
profile_file = tmp / "profile.json"
profile_file.write_text(json.dumps(raw))
provider = fakes.FakeProvider(lambda *a: fakes.reply(payload=fakes.chat(points(("red cube", 320, 240))), delay=0.5))
key_file = tmp / "vision.env"
key_file.write_text(f"LITELLM_API_KEY={fakes.KEY}\n")
key_file.chmod(0o600)
face = Face(tmp / "i.sock", clock=lambda n: time.time_ns(), data=image_face.png(bytes((120, 90, 60)) * (WIDTH * HEIGHT), WIDTH, HEIGHT))


def start_process(name):
    state = tmp / name
    state.mkdir()
    env = childenv.perception_env({**os.environ, childenv.VISION_KEY_FILE: str(key_file)})
    p = POPEN([str(PROGRAM), "serve", "--profile", str(profile_file), "--image-socket", str(tmp / "i.sock"), "--state", str(state / "state"),
                          "--address-file", str(state / "address.json"), "--name", name, "--gateway-base", provider.url, "--model", "robot-er2", "--coords", "yx1000"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    spawned.append(p)
    end = time.monotonic() + 15
    while time.monotonic() < end and p.poll() is None:
        try:
            doc = json.loads((state / "address.json").read_text())
            return p, {"name": name, "socket": doc["image"], "control": doc["control"], "recordings_dir": doc["recordings_dir"], "pid": doc["pid"], "contract": doc["contract"]}
        except (OSError, ValueError):
            time.sleep(0.05)
    raise SystemExit(f"FAIL the perception process did not start: {p.stdout.read() if p.poll() is not None else 'no address file'}")


class Seam:
    def __init__(self, address: str):
        host, _, port = address.rpartition(":")
        self.sock = socket.create_connection((host, int(port)), timeout=10)
        self.fh, self.n = self.sock.makefile("rwb"), 0

    def __call__(self, method, **params):
        self.n += 1
        self.fh.write((json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n").encode())
        self.fh.flush()
        return json.loads(self.fh.readline())

    def close(self):
        self.fh.close()
        self.sock.close()


proc, row = start_process("p1")

# ---- the referee with stand-ins for the navigator's process, the truth and the simulator (as test_part_hand_off.py) ---------------------------------------------------------------------------
own = tmp / "own.json"
own_data = json.loads(FIXTURE.read_text())
own.write_text(json.dumps(own_data))
fake = types.SimpleNamespace(NAME="ev3-base-oak", PAYLOAD=["/bin/false"], NAVIGATOR_API=["r2-nav"], SIM=tmp, PROFILE=own)
api_calls = []


class Proc:
    pid, returncode = 4242, None

    def __init__(self, cmd, **kw):
        self.cmd = cmd

    def poll(self):
        return None

    def terminate(self):
        pass

    def wait(self, t=None):
        pass


asked = {}
live_state = {"state": "running"}


def api(self, method, params=None):
    api_calls.append(method)
    asked[method] = params
    if method == "goal.status":
        return dict(live_state)
    if method == "hello":
        return {"name": "r2", "version": "1", "contract": CONTRACT, "kinds": [], "camera": False}
    if method == "goal.start":
        return {"run_key": f"ev3-base-oak/apartment/g{self.goals + 1}", "profile": None}
    return {}


real_get, real_popen, real_api, real_connect, real_start, real_module = (robots.get, navapi.subprocess.Popen, navapi.NavRunner.api, navapi.NavRunner._connect,
                                                                         navapi.GoalWatch.start, registry.module)
robots.get = lambda name=None: fake
registry.module = lambda name, inst=False: fake
real_variant, registry.variant = registry.variant, lambda name, default=None: "sim"        # this host reads no truth, which makes the variant `real`; the profile is the simulator's (the perception sensor is refused in the real one)
navapi.subprocess.Popen = lambda cmd, *a, **kw: real_popen(cmd, *a, **kw) if cmd[0] == "git" else Proc(cmd, **kw)
navapi.NavRunner.api, navapi.NavRunner._connect = api, lambda self: None
navapi.GoalWatch.start = lambda self: self
os.environ[installation.ENV] = str(tmp / "installation-missing.json")
robots._resolved.clear()
host = types.SimpleNamespace(source=tmp / "host-source", kind="pollen-duck-sim", truth_port=None, microduck_rl=None, sockets={"depth": tmp / "d.sock", "gate": tmp / "g.sock"})


def referee(name, **kw):
    api_calls.clear()
    try:
        return navapi.NavRunner(host, tmp / f"data-{name}", tmp / name, **kw), None
    except Exception as e:      # noqa: BLE001 - said by the check, not a crash of the script
        return None, f"{type(e).__name__}: {e}"


midway = []         # what `goal.status` said of the cost while the goal ran


def run_goal(r, seconds, budget={"usd": 1.0}):
    reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "budget": budget, "conditions": {"guardrails": []}})
    if "error" in reply:
        return reply, None
    key, g = reply["run_key"], r.goal
    start = time.time_ns()
    rec = mcapio.Recorder(keys.run_dir(r.payload_data, key), mcapio.new_run(key, {"name": "r2", "radius": 0.1, "height": 0.1}, "apartment", "goal-run", start, "writer"))
    for i in range(1, int(seconds * 10) + 1):
        time.sleep(0.1)
        rec.add(i / 10, "tick", {"belief": [0.01 * i, 0.0, 0.0], "t_src": i / 10, "raw": {"wall_ns": start + i * 100_000_000}})
        if i % 3 == 0:
            g.pump()
        if i == int(seconds * 10) and g.pcp is not None:
            midway.append((r.call("goal.status", {}).get("progress") or {}).get("spend"))
    rec.close()
    g.state = "passed"
    g.finish()
    return reply, g


try:
    # ---- a goal with the process recording ---------------------------------------------------------------------------------------------------------------------------------------------
    r, err = referee("recorded", perception=row)
    check("a referee given the perception row is made", r is not None, err)
    reply, g = run_goal(r, 2.4)
    check("the goal starts and the process is recording for it, as the second controller", "run_key" in reply and g.pcp is not None and g.pcp.path is not None and g.part is None, reply)
    key = reply["run_key"]
    recs = mcapio.read(keys.run_dir(r.data, key), keep_raw=True)
    topics = sorted({p["topic"] for _, k, p in recs if k == "sensor"})
    run = next((p for _, k, p in recs if k == "run"), {})
    check("the official run's MCAP holds the process's two streams, each a sensor channel", topics == ["/perception/answers", "/perception/calls"] and all(sensors.channel(t) for t in topics), topics)
    check("the run record's `parts` names the recording, the sensor `perception` and the program `outpost-perception`", len(run.get("parts") or []) == 1 and run["parts"][0]["sensor"] == "perception"
          and run["parts"][0]["program"] == "outpost-perception" and run["parts"][0]["recording"] == g.pcp.path.name, run.get("parts"))
    summary = json.loads((g.dir / "runner.json").read_text())
    beside = keys.run_dir(r.data, key) / "runner.json"
    check("the summary is also beside the run it is of, in the data folder, whole and the same: what the Observatory reads and what an archive carries", beside.is_file()
          and json.loads(beside.read_text()) == summary and (beside.parent / "run.mcap").is_file() and not list(beside.parent.glob("*.tmp")), beside)
    check("`runner.json` names the recording, and the copy's counts: some merged, and `late` and `outside` both 0 (Q29: the call in flight at the stop is inside the last window)",
          summary["perception_part"]["recording"] == g.pcp.path.name and summary["truth_copy"]["parts"]["merged"] > 0 and summary["truth_copy"]["parts"]["late"] == 0
          and summary["truth_copy"]["parts"]["outside"] == 0, (summary.get("perception_part"), summary["truth_copy"].get("parts")))
    check("the process made model calls (the fake provider's), so the official run's build says `remote: live` (ADR-0028's amendment, rule 2), in the run record and in `runner.json`, and its id is unchanged",
          run["build"].get("remote") == "live" and summary["build"].get("remote") == "live" and run["build"]["id"] == summary["build"]["id"] and "remote" not in run["build"]["id"], run.get("build"))
    sensor_recs = [p for _, k, p in recs if k == "sensor"]
    from outpost_runner import perceptioncheck
    answers_file, calls_file = perceptioncheck.read_part(g.pcp.path)
    check("the process's own file has answers of the red cube, and its last call is the one in flight at the goal's end: no-answer, reason `goal_ended` (Q27)",
          len(answers_file) >= 2 and answers_file[0]["detections"][0]["kind"] == "red_cube" and calls_file[-1]["reason"] == "goal_ended" and calls_file[-1]["status"] == "no_answer",
          ([a["status"] for a in answers_file], [(c["status"], c["reason"]) for c in calls_file]))
    shown = answers_file[0]["detections"][0]["evidence"].get("picture") or {"sha256": "none"}
    got, none = r.call("runner.picture", {"sha256": shown["sha256"]}), r.call("runner.picture", {"sha256": "0" * 64})
    check("the referee gives the small picture a sighting names, from the process itself; one it does not hold is null; the navigator was asked for neither (ADR-0022)",
          hashlib.sha256(base64.b64decode(got.get("png") or "")).hexdigest() == shown["sha256"] and none == {"sha256": "0" * 64, "png": None} and "runner.picture" not in asked, (shown, str(got)[:200], none))
    check("nothing for the live picture: the referee says off, and asks nobody", r.call("runner.look", {}) == {"status": "off", "boxes": []})
    r.perception = {**r.perception, "look": True}
    said = r.call("runner.look", {"names": ["mug"]})
    check("the process says what it sees with the robot's own model, and marks what stands there from the distance picture", said.get("status") in ("starting", "answer", "unavailable") and said.get("model") and "standing" in said, said)
    said = r.call("runner.look", {"names": "mug"})
    check("a process that refuses: the reason, not a crash", said.get("error", {}).get("code") == "look_unreadable", said)
    heard = []
    r._ask_perception = lambda method, params: heard.append((method, params)) or {"result": {"status": "answer", "boxes": [], "model": "m"}}
    said = r.call("runner.look", {"names": ["mug"]})
    del r._ask_perception
    r.perception = {k: v for k, v in r.perception.items() if k != "look"}
    check("`runner.look` gives the process's answer as it is, and the navigator is asked for nothing (ADR-0022)", said == {"status": "answer", "boxes": [], "model": "m"}
          and heard == [("look", {"names": ["mug"]})] and "runner.look" not in asked, (said, heard))
    check("every record of it that was written is in the official run: the run's calls and answers are the file's", sum(1 for p in sensor_recs if p["topic"] == "/perception/calls") == len(calls_file)
          and sum(1 for p in sensor_recs if p["topic"] == "/perception/answers") == len(answers_file), (len(sensor_recs), len(calls_file), len(answers_file)))
    spend = summary["perception_part"].get("spend") or {}
    check("`runner.json` says what the goal's calls cost; the stand-in names no price, so each is counted at the assumed one and said to be", spend.get("calls") == spend.get("unpriced") and spend["calls"] >= 2
          and abs(spend["usd"] - 0.01 * spend["calls"]) < 1e-9, summary["perception_part"])
    check("the sum is the perception process's alone: the navigator is not told of money (contract 1.16)", "usd" not in (asked["goal.start"].get("budget") or {}), asked["goal.start"])
    live_state["state"] = "reached"
    told = r.call("goal.status", {})
    live_state["state"] = "running"
    check("... and whoever reads the goal's end is told what it cost", told["progress"]["spend"] == spend, told)
    check("... and what it has cost so far while it runs, never more than it cost in the end", midway[0] is not None and 1 <= midway[0]["calls"] <= spend["calls"] and 0 < midway[0]["usd"] <= spend["usd"], (midway, spend))
    pc = summary["perception_check"]
    check("`runner.json` has the perception check: this run has no truth, so every answer is unplaced; it carries the counters and no verdict, and says it set no threshold",
          pc["answers"] == len(answers_file) and pc["answers_unplaced"] == len(answers_file) and pc["remote"] == "live" and "no threshold" in pc["note"] and summary["state"] == "passed", {k: pc[k] for k in pc if k != "per_answer"})
    after = Seam(row["control"])
    check("the goal's end stopped the recording and released the controller: the process is free again",
          after("record.status")["result"].get("recording") is False and "result" in after("controller.acquire"), after("record.status"))
    after.close()
    r.close()
    time.sleep(0.3)

    # ---- what a goal may spend, and how long it may take ----
    r, err = referee("money", perception=row)
    before = len(provider.requests)
    reply, g = run_goal(r, 1.0, budget={"usd": 0.015})
    spend = json.loads((g.dir / "runner.json").read_text())["perception_part"]["spend"]
    check("a goal is asked for only while the next call is within its sum: 1.5 cents at the assumed cent a call is one", spend["calls"] == 1 and len(provider.requests) - before == 1, (spend, len(provider.requests) - before))
    before = len(provider.requests)
    reply, g = run_goal(r, 1.0, budget=None)
    check("a goal that needs no pictures and names no sum pays for none", "run_key" in reply and len(provider.requests) == before, (reply, len(provider.requests) - before))
    real_needs, hostsession.needs_perception = hostsession.needs_perception, lambda p: True
    api_calls.clear()
    reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": []}})
    hostsession.needs_perception = real_needs
    check("one that needs them and names no sum is refused, saying what is missing, and the navigator is never asked", "budget.usd" in reply.get("error", {}).get("message", "") and "goal.start" not in api_calls, reply)
    endless = r.call("goal.start", {"kind": "point", "goal": [0, 0], "budget": {"usd": float("inf")}, "conditions": {"guardrails": []}})
    check("must fail: a sum without end is no limit: refused", endless.get("error", {}).get("code") == "bad_goal", endless)
    reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "budget": {"usd": -1}, "conditions": {"guardrails": []}})
    check("a sum below nothing is refused", reply.get("error", {}).get("code") == "bad_goal", reply)
    # ---- the names a goal looks for ----
    looks_for = lambda **p: {"kind": "go_to_object", "params": {"via": "perception", **p}}
    check("a goal's names are its kinds or its one kind, and only a goal through perception has any", navcontract.names_of(looks_for(kind="red ball")) == ["red ball"]
          and navcontract.names_of(looks_for(kinds=["red_cube", "shoe"])) == ["red_cube", "shoe"] and navcontract.names_of({"kind": "go_to_object", "params": {"kind": "fridge"}}) == []
          and navcontract.names_of({"kind": "point", "goal": [0, 0]}) == [])
    part = PartRecording(row["control"], what="perception process", max_usd=1.0, names=["red_cube"]).start()
    check("a goal for a listed kind sends its name and is recorded as before", part.path is not None and part.stop() is None)
    try:
        PartRecording(row["control"], what="perception process", max_usd=1.0, names=["shoe"]).start()
        said = None
    except PartRefused as exc:
        said = str(exc)
    check("a thing this profile gives no size for is refused in words", said is not None and "shoe" in said, said)
    held = Seam(row["control"])
    check("... and nothing is left held", "result" in held("controller.acquire"))
    held.close()
    r.close()
    time.sleep(0.3)
    for p, want in (({"budget": {"minutes": 8}}, 480.0), ({"budget": {"minutes": 8}, "conditions": {"done_when": {"within_s": 60}}}, 60.0),
                    ({"budget": {"minutes": 8}, "conditions": {"guardrails": [{"name": "time_limit", "seconds": 30}, {"name": "stuck"}]}}, 30.0), ({"budget": None}, None), ({}, None)):
        check(f"a goal's own time is the shortest it names: {want}", navapi.time_of(p) == want, (p, navapi.time_of(p)))
    for cap, want in ((300.0, True), (None, False)):
        part = PartRecording(row["control"], cap_s=cap)
        part.began, part.stopped_at = 0.0, 400.0
        check(f"a recording of 400 s with a program's cap of {cap} lost its end: {want}", part.capped is want)

    # ---- the counts ---------------------------------------------------------------------------------------------------------------------------------------------------------------
    r, err = referee("counted", perception=row)
    reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": []}})
    g = r.goal
    holder = real_popen([sys.executable, "-c",
                         "import socket, sys\n"
                         "held = []\n"
                         "for address in sys.argv[1:]:\n"
                         "    sys.stdin.readline()\n"
                         "    host, _, port = address.rpartition(':')\n"
                         "    held.append(socket.create_connection((host, int(port))))\n"
                         "    print('connected', flush=True)\n"
                         "sys.stdin.read()\n", row["control"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    spawned.append(holder)
    r.proc.pid = holder.pid
    g._count_route()
    check("the referee's own connection to the process's control seam is not the navigator's: the navigator's pid holds none, `max` 0", g.route["checks"] == 1 and g.route["max"] == 0, g.route)
    holder.stdin.write("go\n")
    holder.stdin.flush()
    said = holder.stdout.readline().strip()
    g._count_route()
    check("a connection of the navigator's pid to the process's control seam is counted: `max` 1 (the routes carry the perception row's address)", said == "connected" and g.route["max"] == 1, (said, g.route))
    check("the process's own pid holds no connection to the truth's address (the real program): the second count is 0", (g._count_perception(("127.0.0.1", 1)) or True)
          and g.perception_route == {"checks": 1, "max": 0}, g.perception_route)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    truth_at = listener.getsockname()
    maker = real_popen([sys.executable, "-c", "import socket, sys\ns = socket.create_connection(('127.0.0.1', int(sys.argv[1])))\nprint('connected', flush=True)\nsys.stdin.read()\n", str(truth_at[1])],
                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    spawned.append(maker)
    maker.stdout.readline()
    g.perception = {**row, "pid": maker.pid}        # a process that held a connection to the truth would defeat the sibling design: the row's pid is a stand-in that does
    g._count_perception(truth_at)
    check("the second count counts a connection the process itself makes to the truth's address: `max` 1, in `runner.json`'s `perception_connections`",
          g.perception_route["max"] == 1 and g.summary()["perception_connections"]["max"] == 1, g.perception_route)
    holder.stdin.close()
    maker.stdin.close()
    g.perception = row
    g.state = "passed"
    g.finish()
    r.close()
    listener.close()
    time.sleep(0.3)

    # ---- a robot with no perception process has the summary it always had (RFC-0053 rule 5) ---------------------------------------------------------------------------------------
    r, err = referee("none")
    reply, g = run_goal(r, 1.0)
    recs = mcapio.read(keys.run_dir(r.data, reply["run_key"]), keep_raw=True)
    run = next((p for _, k, p in recs if k == "run"), {})
    summary = g.summary()
    check("... and a goal with no perception process has no `remote` key in its build", "remote" not in run.get("build", {}) and "remote" not in summary["build"], run.get("build"))
    check("a referee with no perception row connects to nothing and adds nothing: no perception key in runner.json, no `parts` in the run, no sensor record",
          g.pcp is None and not any(k.startswith("perception") for k in summary) and "part" not in summary and "parts" not in run and not any(k == "sensor" for _, k, _ in recs)
          and "perception_check" not in json.loads((g.dir / "runner.json").read_text()), sorted(summary))
    r.close()

    # ---- a perception process that failed to start: the goal is refused, never run without it ----------------------------------------------------------------------------------
    r, err = referee("failed", perception={"name": "ev3-base-oak", "state": "failed", "reason": "outpost-perception: the image socket did not answer"})
    reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": []}})
    check("a goal on a robot whose perception row says failed is refused `reader_refused` with the process's own line, and the navigator is never asked",
          reply.get("error", {}).get("code") == "reader_refused" and "the image socket did not answer" in reply["error"]["message"] and "goal.start" not in api_calls and r.goal is None, (reply, api_calls))
    r.close()
    check("hostsession reads the row's own key: the failure, the routes and the control, and a row with no key names none",
          hostsession.perception_failure({"state": "failed", "reason": "x"}) and hostsession.perception_routes(row) == (("127.0.0.1", int(row["control"].rpartition(":")[2])),)
          and hostsession.perception_of({"robot": "r"}) is None and hostsession.perception_routes(None) == () and hostsession.perception_failure(None) is None
          and hostsession.perception_of({"perception": row}) == row and hostsession.reader_control({"perception": row}) is None)

    # ---- a perception process that is OFF (no `gateway` block, a model the block lacks): goals that do not need perception run with no recording, and say so; one that needs it is refused ------------
    off_row = {"name": "ev3-base-oak", "state": "off", "reason": "the installation has no `gateway` block (base_url, key_file, aliases): the perception process has no model to ask"}
    r, err = referee("off", perception=off_row)
    reply, g = run_goal(r, 1.0)
    recs = mcapio.read(keys.run_dir(r.data, reply["run_key"]), keep_raw=True)
    run = next((p for _, k, p in recs if k == "run"), {})
    summary = json.loads((g.dir / "runner.json").read_text())
    check("a goal on a robot whose perception row is off runs: no perception recording, no controller taken, no part in the run and no check", "run_key" in reply and g.pcp is None
          and "perception_part" not in summary and "perception_check" not in summary and "parts" not in run and not any(k == "sensor" for _, k, _ in recs), (reply, sorted(summary)))
    check("... the run's record and `runner.json` say perception was off, and why", run.get("perception") == {"state": "off", "reason": off_row["reason"]}
          and summary.get("perception") == {"state": "off", "reason": off_row["reason"]}, (run.get("perception"), summary.get("perception")))
    check("... an off row is not a failure and names no seam to count: `perception_failure` is None, no route", hostsession.perception_failure(off_row) is None and hostsession.perception_routes(off_row) == ()
          and hostsession.perception_off(off_row) == off_row["reason"] and hostsession.perception_off(row) is None and hostsession.perception_off(None) is None)
    r.close()
    check("a point goal needs no perception: the one function that says so (test_goal_check has the goal that does)", hostsession.needs_perception({"kind": "point", "goal": [0, 0]}) is False)
    real_needs, hostsession.needs_perception = hostsession.needs_perception, lambda p: True
    r, err = referee("offneeds", perception=off_row)
    reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": []}})
    hostsession.needs_perception = real_needs
    check("a goal that needs perception is refused `perception_off` on an off row, with the reason, and the navigator is never asked", reply.get("error", {}).get("code") == "perception_off"
          and off_row["reason"] in reply["error"]["message"] and "goal.start" not in api_calls and r.goal is None, (reply, api_calls))
    r.close()

    # ---- a process whose controller another client holds: the goal is refused, nothing starts or stays held -------------------------------------------------------------------
    other = Seam(row["control"])
    other("controller.acquire")
    r, err = referee("held", perception=row)
    reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": []}})
    check("a process whose controller another client holds refuses the goal, in a sentence naming the perception process, and the navigator is never asked",
          reply.get("error", {}).get("code") == "reader_refused" and "perception process" in reply["error"]["message"] and "goal.start" not in api_calls and r.goal is None, (reply, api_calls))
    r.close()
    other.close()
    time.sleep(0.3)
    free = Seam(row["control"])
    check("... and the process is free after the other client leaves: nothing of the refused goal is held", "result" in free("controller.acquire"))
    free.close()

    # ---- the navigator refuses the goal: the controller is given back ---------------------------------------------------------------------------------------------------------
    real_api_now = navapi.NavRunner.api
    navapi.NavRunner.api = lambda self, method, params=None: ({"error": {"code": "bad_goal", "message": "no"}} if method == "goal.start" else api(self, method, params))
    r, err = referee("navrefused", perception=row)
    reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": []}})
    navapi.NavRunner.api = real_api_now
    after = Seam(row["control"])
    check("a goal the navigator refuses gives the process's controller back, and its recording is stopped", "error" in reply and r.goal is None
          and after("record.status")["result"].get("recording") is False and "result" in after("controller.acquire"), (reply, after("record.status")))
    after.close()
    r.close()

    # ---- the process, killed: a goal on a row whose process is gone is refused in a sentence (not a hang) ------------------------------------------------------------------------
    dead_proc, dead_row = start_process("p2")
    dead_proc.kill()
    dead_proc.wait(10)
    r, err = referee("dead", perception=dead_row)
    reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "conditions": {"guardrails": []}})
    check("a perception process that is gone refuses the goal `reader_refused` ('cannot be reached'), and the navigator is never asked", reply.get("error", {}).get("code") == "reader_refused"
          and "cannot be reached" in reply["error"]["message"] and "goal.start" not in api_calls, reply)
    r.close()

    # ---- the check, given truth: the known errors come back through the goal's own watch (the camera and the objects are the profile's and the scene's) -------------------------------
    r, err = referee("judged", perception=row)
    r.scene = types.SimpleNamespace(**{**vars(r.scene), "raw": {**r.scene.raw, "objects": [{"id": "cube-a", "kind": "red_cube", "label": "red cube", "colour": [0.8, 0.1, 0.1, 1.0], "pose": {"x": 1.0, "y": 0.0, "yaw": 0.0}, "size_m": [0.06, 0.06, 0.06]}]}}) if hasattr(r.scene, "__dict__") else r.scene
    reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "budget": {"usd": 1.0}, "conditions": {"guardrails": []}})
    g = r.goal
    time.sleep(1.5)
    g.state = "passed"
    g.finish()
    g.truth_log = TruthLog()
    for i in range(0, 200):
        g.truth_log.add(time.time_ns() - 30_000_000_000 + i * 200_000_000, [0.0, 0.0, 0.0])
    judged = g.perception_check()
    check("given a truth log and a scene object, the goal's own check reads the recording it holds and places the process's detection: the answers are placed", judged.get("answers_placed", 0) >= 1
          and judged["by"] == "truth", {k: judged[k] for k in judged if k != "per_answer"})
    r.close()

    # ---- the first capture comes before the goal's first truth sample (the live run of 2026-12-26, docs/wip/SLOW-LOOP-C9.md section 7): the robot stood placed, so the referee reads the truth
    # itself before the recording starts and once after it, and the answer is placed and judged against the scene's objects. The sampler is stubbed (as the navigator is): none of its samples exists
    r, err = referee("stood", perception=row)
    r.has_truth = True
    r.scene = dataclasses.replace(r.scene, raw={**r.scene.raw, "objects": [{"id": "cube-a", "kind": "red_cube", "label": "red cube", "colour": [0.8, 0.1, 0.1, 1.0], "pose": {"x": 0.63, "y": 0.19, "yaw": 0.0}, "size_m": [0.06, 0.06, 0.06]}]})
    r._stood = lambda: (time.time_ns(), [0.0, 0.0, 0.0], 0.0, [1.0, 0.0, 0.0, 0.0], None)
    r._free_box_refusal = lambda p: None        # this test is about the truth log, not the free box (RFC-0038 D19)
    real_sampler, navapi.Sampler = navapi.Sampler, lambda *a, **kw: None
    reply = r.call("goal.start", {"kind": "point", "goal": [0, 0], "budget": {"usd": 1.0}, "conditions": {"guardrails": []}})
    g = r.goal
    time.sleep(1.0)
    g.state = "passed"
    g.finish()
    navapi.Sampler = real_sampler
    judged = g.perception_check()
    first = judged["per_answer"][0] if judged.get("per_answer") else {}
    check("the first answer, captured before the sampler's first sample (there is none here), is placed by the pose the robot stood at and judged against the scene's object",
          first.get("placed") is True and first.get("matches") and first["matches"][0].get("object") == "cube-a" and judged["scene_objects"] == 1, {k: judged[k] for k in judged if k != "per_answer"})
    check("... the truth log holds the two reads of the standing robot, both before the goal's first sample", len(g.truth_log.samples) == 2 and g.truth_log.samples[0]["pose"] == [0.0, 0.0, 0.0], g.truth_log.samples)
    r.close()
finally:
    robots.get, navapi.subprocess.Popen, navapi.NavRunner.api, navapi.NavRunner._connect = real_get, real_popen, real_api, real_connect
    navapi.GoalWatch.start, registry.module, registry.variant = real_start, real_module, real_variant
    robots._resolved.clear()
    os.environ.pop(installation.ENV, None)
    face.close()
    provider.close()

print()
print("PERCEPTION HAND-OFF", "FAIL " + ", ".join(failures) if failures else "PASS")
raise SystemExit(1 if failures else 0)

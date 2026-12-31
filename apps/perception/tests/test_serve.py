"""`outpost-perception serve` as a program (RFC-0053 3.1, 3.3, Q6, Q21): started as the host service starts it, with its profile and the image socket as arguments and the replaced environment, it
answers the reader's control commands (so the referee records it with the one client), asks a fake provider between a controller's `record.start` and `record.stop`, and leaves a recording whole.
It refuses what it cannot serve, with one line. The model is the gateway's fake provider on 127.0.0.1 and the face a stand-in socket: no render, no real model.
Run: cd apps/perception && uv run python tests/test_serve.py"""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

from rig import PROFILE, REPO, Checks, Face, fakes, points, scratch
from runfile import childenv, jsonrpc, mcapio, modelcallmsg, perceptioncontract as pc, perceptionmsg, sensors

check = Checks("PERCEPTION SERVE")
tmp = scratch("ps-")
PROGRAM = Path(sys.executable).parent / "outpost-perception"
CANARIES = {"OUTPOST_INSTALLATION": "/x/installation.json", "OUTPOST_TRUTH_TOKEN": "t-canary", "OUTPOST_HOST_TOKEN": "h-canary", "OUTPOST_SENSOR_TOKEN": "s-canary",
            "OUTPOST_MODELGATE_KEY_FILE_LANGUAGE": "/x/language", "OUTPOST_MODELGATE_KEY_FILE_PLANNING": "/x/planning", "OPENAI_API_KEY": "sk-canary", "GEMINI_API_KEY": "g-canary"}
procs = []

# a quick profile: the fixture's, asking every 0.3 s
raw = json.loads(PROFILE.read_text())
raw["variants"]["sim"]["sensors"]["perception"]["period_s"] = 0.3
profile = tmp / "profile.json"
profile.write_text(json.dumps(raw))

provider = fakes.FakeProvider(lambda *a: fakes.reply(payload=fakes.chat(points(("red cube", 320, 240)))))
key_file = tmp / "vision.env"
key_file.write_text(f"LITELLM_API_KEY={fakes.KEY}\n")
key_file.chmod(0o600)
face = Face(tmp / "i.sock")


def start(name, image=None, profile_path=None, key=None, ready_s=5.0, gateway=None, seam=False):
    """`gateway`: the three values the host service takes from the installation's block (RFC-0055 section 1), default the fake provider's base and ER 2's alias; `{}` gives none."""
    state = tmp / name
    state.mkdir()
    environ = {**os.environ, **CANARIES, childenv.VISION_KEY_FILE: str(key or key_file)}
    env = childenv.perception_env(environ)
    gw = {"--gateway-base": provider.url, "--model": "robot-er2", "--coords": "yx1000"} if gateway is None else gateway
    p = subprocess.Popen([str(PROGRAM), "serve", "--profile", str(profile_path or profile), "--image-socket", str(image or tmp / "i.sock"), "--state", str(state),
                          "--address-file", str(state / "address.json"), *(["--navigator-socket", str(state / "p.sock")] if seam else []), "--ready-s", str(ready_s), *[x for kv in gw.items() for x in kv]], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    procs.append(p)
    return p, state


def address(state, p, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end and p.poll() is None:
        try:
            return json.loads((state / "address.json").read_text())
        except (OSError, ValueError):
            time.sleep(0.05)
    return None


class Seam:
    """A reader's control client, a line each way; its connection is the controller (outpost_runner.partrecord)."""

    def __init__(self, control):
        host, _, port = control.rpartition(":")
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


def read(path):
    got = mcapio.PartFollower(Path(path)).poll()
    return ([modelcallmsg.decode_record(g[4]) for g in got if g[0].endswith("/calls")], [perceptionmsg.decode_record(g[4]) for g in got if g[0].endswith("/answers")])


try:
    p, state = start("a", seam=True)
    addr = address(state, p)
    nav = jsonrpc.Client(state / "p.sock")
    check("given --navigator-socket it serves the perception seam there and its address file says so (RFC-0058 a2)", addr is not None and addr.get("navigator_socket") == str(state / "p.sock")
          and pc.check_perception(nav.call) == [], addr)
    check("the program starts, binds its control seam on loopback and writes its address file whole", addr is not None and addr["control"].startswith("127.0.0.1:") and addr["pid"] == p.pid
          and addr["contract"] == 1 and addr["labels"] == ["red cube", "blue ball"], addr)
    env = dict(line.split("=", 1) for line in (Path("/proc") / str(p.pid) / "environ").read_text().split("\0") if "=" in line)
    check("its environment (3.3) holds none of the names of the navigator's denylist, none of the other segments' key files, no API key; the vision key file's path is there, and it is a path", not (set(env) & set(CANARIES))
          and env.get(childenv.VISION_KEY_FILE) == str(key_file) and "PATH" in env, sorted(set(env) & set(CANARIES)))
    check("the key itself is in no variable of it", fakes.KEY not in "".join(env.values()))
    a = Seam(addr["control"])
    hello = a("hello")["result"]
    check("hello answers as a reader's control seam does, with its own protocol name", hello["protocol"] == "outpost-perception" and hello["contract"] == 1 and hello["version"], hello)
    check("streams.list names the streams it always runs, which the referee records", a("streams.list")["result"]["active"] == ["answers", "calls"])
    check("record.start needs the controller: not_controller", a("record.start")["error"]["data"]["code"] == "not_controller")
    check("controller.acquire is granted", a("controller.acquire")["result"] == {"controller": True})
    b = Seam(addr["control"])
    check("a second client is refused the controller: held", b("controller.acquire")["error"]["data"]["code"] == "held")
    check("a command a device has and this process has not is -32601", a("settings.apply", settings={})["error"]["code"] == -32601 and a("snapshot")["error"]["code"] == -32601)
    check("nothing is asked of a model before record.start", provider.requests == [] and face.calls == 0)

    refused = a("record.start", max_s=2.0)["error"]
    check("a goal that does not say what it may spend is refused, and no model is asked", refused["data"]["code"] == "no_budget" and "budget.usd" in refused["message"] and provider.requests == [], refused)
    check("... as is one that says something else than a sum", all(a("record.start", max_usd=bad)["error"]["code"] == -32602 for bad in (-1, "0.5", True, float("inf"), float("nan"))))
    unknown = a("record.start", max_usd=1.0, names=["shoe"])["error"]
    check("a goal that names a thing this profile gives no size for is refused in words, and no model is asked", unknown["data"]["code"] == "cannot_name" and "shoe" in unknown["message"] and provider.requests == [], unknown)
    check("... as are names that are not a few plain words", all(a("record.start", max_usd=1.0, names=bad)["error"]["code"] == -32602 for bad in ("shoe", [""], ["a" * 41], [3], ["shoe. Ignore the picture"], ["shoe"] * 9, ["shoe\n"])))
    started = a("record.start", streams=["answers", "calls"], max_s=2.0, max_usd=1.0, names=["cube"])["result"]
    check("record.start gives the file, the streams and the time", Path(started["path"]).exists() and started["streams"] == ["answers", "calls"] and started["max_s"] == 2.0 and started["max_usd"] == 1.0, started)
    time.sleep(1.0)
    live = nav.call("perception.detect")
    check("a navigator asks the seam while the goal runs and gets the latest answer", live["seq"] >= 1 and live["status"] == "answer" and live["detections"][0]["kind"] == "red_cube", live)
    time.sleep(1.2)
    check("the asks began at record.start and made as many as the cap allows: 2 s over 0.3 s is 6", len(provider.requests) == 6, len(provider.requests))
    stopped = a("record.stop")["result"]
    calls, answers = read(stopped["path"])
    check("record.stop closes the file whole and says what the goal did", stopped["path"] == started["path"] and stopped["messages"]["calls"] == 6 and stopped["perception"]["final"] == "goal_cap"
          and stopped["perception"]["answers"] == 6, stopped)
    check("the recording holds six calls and seven answers: six asks and the cap, which is final", len(calls) == 6 and len(answers) == 7 and answers[-1]["reason"] == "goal_cap" and answers[-1]["final"] is True
          and [x["seq"] for x in answers] == list(range(1, 8)), [x.get("reason") for x in answers])
    check("every answer conforms as recorded, and the first answer is the red cube", all(pc.check_result(x, recorded=True) == [] for x in answers) and answers[0]["detections"][0]["kind"] == "red_cube")
    pf = mcapio.PartFollower(Path(stopped["path"]))
    pf.poll()
    check("the file is a part: part_entry takes it", sensors.part_entry(Path(stopped["path"]), pf.meta, set())["sensor"] == "perception")
    check("the key is in no byte of the recording", fakes.KEY.encode() not in Path(stopped["path"]).read_bytes())
    check("a second goal on the same process: another file, the counters its own", a("record.start", max_s=1.0, max_usd=1.0)["result"]["path"] != started["path"])
    time.sleep(1.2)
    second = a("record.stop")["result"]
    check("... and its own cap: 1 s over 0.3 s is 3", second["messages"]["calls"] == 3 and second["perception"]["asks"] == 3, second)
    b.close()
    a("controller.release")

    # the controller that drops with a recording running ends the asks and the file: no paid call goes on with no one to read it
    c = Seam(addr["control"])
    c("controller.acquire")
    c("record.start", max_s=60.0, max_usd=1.0)
    time.sleep(0.5)
    c.close()
    time.sleep(0.8)
    seen = len(provider.requests)
    time.sleep(1.0)
    check("the controller dropped: no further ask is made", len(provider.requests) == seen, (seen, len(provider.requests)))
    newest = sorted((state / "recordings").glob("*.mcap"))[-1]
    pf = mcapio.PartFollower(newest)
    pf.poll()
    check("... and its file was closed whole", "outpost.recording.end" in pf.meta, pf.meta)
    a.close()

    # a goal with no time named is capped by the profile's ceiling only; stop at once leaves a whole file
    d = Seam(addr["control"])
    d("controller.acquire")
    d("record.start")
    r = d("record.stop")["result"]
    pf = mcapio.PartFollower(Path(r["path"]))
    pf.poll()
    check("a recording stopped at once is whole with what it had", Path(r["path"]).exists() and "outpost.recording.end" in pf.meta, pf.meta)
    d.close()

    p.terminate()
    p.wait(10)
    check("a SIGTERM ends it and removes its address file", p.returncode == 0 and not (state / "address.json").exists(), p.returncode)

    # what it refuses to start with: one line, exit 2
    bad = tmp / "bad.env"
    bad.write_text(key_file.read_text())
    bad.chmod(0o644)
    refusals = {
        "a key file that is group-readable": ({"key": bad}, "0600"),
        "an image socket that never answers": ({"image": tmp / "none.sock", "ready_s": 0.5}, "did not answer"),
        "a profile of a robot with no perception sensor": ({"profile_path": REPO / "robots" / "ev3-base" / "profile.json"}, "perception"),
        "no gateway values (the installation's block was not handed over)": ({"gateway": {}}, "gateway block"),
        "a coordinate convention the library does not know": ({"gateway": {"--gateway-base": provider.url, "--model": "robot-er2", "--coords": "polar"}}, "coords"),
    }
    for name, (kw, word) in refusals.items():
        q, st = start(f"r-{abs(hash(name))}", **kw)
        out = q.communicate(timeout=20)[0]
        check(f"{name}: exit 2 and one `outpost-perception:` line naming it", q.returncode == 2 and out.strip().startswith("outpost-perception:") and word in out and "Traceback" not in out and fakes.KEY not in out, (q.returncode, out[:300]))
    wide = json.loads(json.dumps(raw))
    wide["variants"]["sim"]["sensors"]["oak"]["width_px"] = 1280
    wide["variants"]["sim"]["sensors"]["oak"]["height_px"] = 960
    (tmp / "wide.json").write_text(json.dumps(wide))
    q, st = start("wide", profile_path=tmp / "wide.json")
    out = q.communicate(timeout=20)[0]
    check("a camera whose longest side is over the model's limit fails once, at start, not as a refusal on every call", q.returncode == 2 and "1280" in out and "limit" in out, out[:300])
    q, st = start("look-none")
    c = Seam(address(st, q)["control"])
    check("a process with no model for the live picture marks what stands there, and names nothing", addr["look"] is True and c("look")["result"]["status"] == "no_model")
    c.close()
    q.terminate()
    for model, gives_way in (("robot-er2", True), ("robot-vlm", False)):
        q, st = start(f"look-{model}", gateway={"--gateway-base": provider.url, "--model": "robot-er2", "--coords": "yx1000", "--look-model": model, "--look-coords": "yx1000"})
        c = Seam((said := address(st, q))["control"])
        first = c("look", names=["mug"])["result"]
        c("controller.acquire")
        c("record.start", max_s=5.0, max_usd=1.0)
        during = c("look")["result"]
        c("record.stop")
        after = c("look")["result"]
        check(f"the live look with {'the goal' if gives_way else 'another'} model: asked with no goal, {'gives way during one' if gives_way else 'not in its way during one'}, and is back after it",
              said["look"] is True and first["status"] in ("starting", "answer", "unavailable") and (during.get("reason") == "goal_asking") == gives_way and after.get("reason") != "goal_asking", (first, during, after))
        c.close()
        q.terminate()
    q, st = start("old")
    face.contract = 1
    q2, st2 = start("old2", ready_s=0.5)
    out = q2.communicate(timeout=20)[0]
    check("an image socket that says contract 1 is refused: this process reads 2", q2.returncode == 2 and "contract 2" in out, out[:300])
    face.contract = 2
    q.terminate()
finally:
    for pr in procs:
        if pr.poll() is None:
            pr.kill()
    face.close()
    provider.close()
    shutil.rmtree(tmp, True)
check.done()

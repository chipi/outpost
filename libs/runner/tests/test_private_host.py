"""An evaluation's private host service (outpost_runner.privatehost, RFC-0045 Amendment 1 decision 2): `outpost-host serve` is started from the arm's checkout on a free port with an
installation of its own; every URL the evaluation uses is that one, never the operator's 127.0.0.1:8050; leaving it takes every robot down through the service before the service is
stopped (the test stack of 2026-12-16 left its robot's programs running), and a robot that does not go down, or a process left, is said and the folder kept. The service is
stood in for by tests/fake_host_service.py: no simulator. Run: cd libs/runner && uv run python tests/test_private_host.py"""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from outpost_runner import privatehost
from runfile import installation, scratch

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:500]}]" if detail else ""))
    if not cond:
        failures.append(name)


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
OPERATORS = "127.0.0.1:8050"
tmp = Path(tempfile.mkdtemp(prefix="private-host-", dir=scratch.scratch_root()))
PAIRS = [("nxt-shooterbot", "mujoco"), ("ev3-base", "mujoco")]

# ---- the installation names the private service and nothing of the operator's --------------------------------------------------------------
url = "http://127.0.0.1:41999"
inst = privatehost.installation_for(REPO, PAIRS, url, tmp / "w", tmp / "data")
text = json.dumps(inst)
check("the installation has one entry for each robot and environment, every host the private URL", sorted((e["robot"], e["environment"]) for e in inst["environments"]) == sorted(PAIRS)
      and {e["host"] for e in inst["environments"]} == {url}, inst["environments"])
check("it names no 8050: not the operator's host service", OPERATORS not in text and "8060" not in text and "8070" not in text, text)
check("the registrations are the arm's own folders", {r: v["registration"] for r, v in inst["robots"].items()} == {r: str(REPO / "robots" / r / "registration.json") for r, _ in PAIRS})
check("its state, index and data are under the evaluation's folders", inst["state"] == str(tmp / "w" / "state") and inst["data"] == str(tmp / "data") and inst["index"].startswith(inst["state"]))
(tmp / "i.json").write_text(text)
parsed = installation.load(tmp / "i.json")
check("the installation file is one the library accepts, its entries the private service's", [(e.robot, e.environment, e.host) for e in parsed.environments] == [(r, e, url) for r, e in PAIRS], parsed.environments)
check("a pollen entry carries Pollen's settings; no entry names a world or a start (RFC-0048)",
      "simulators" in privatehost.installation_for(REPO, [("duck", "pollen")], url, tmp, tmp, {"microduck": "a", "microduck_rl": "b"})
      and all(not {"scene", "spawn"} & set(e) for e in inst["environments"]), inst["environments"])
world = privatehost.up_scene(REPO, "mujoco")
duck_world = privatehost.up_scene(REPO, "pollen")
check("the world an arm's robot is brought up in is its own apartment by content, with one `start` per environment, read alike by an arm from before RFC-0048",
      world["id"] == "apartment" and world["start"] == [0.0, 2.3, 1.5708] and "starts" not in world and duck_world["start"] == [0.0, 0.0, 0.0], (world.get("start"), duck_world.get("start")))
check("a free port is never one of the operator's three", all(scratch.free_port() not in (8050, 8060, 8070) for _ in range(40)))
check("the service is started from the arm's own libs/simhost project", privatehost.service_argv(Path("/arm"), "127.0.0.1:9")[:6] == ["uv", "run", "--frozen", "--project", "/arm/libs/simhost", "outpost-host"])
os.environ["OUTPOST_HOST_TOKEN"] = "operators-token"
env = privatehost.program_env()
del os.environ["OUTPOST_HOST_TOKEN"]
check("the operator's host token is not handed to a program of the evaluation", "OUTPOST_HOST_TOKEN" not in env)
saved_env = dict(os.environ)
os.environ.update({"GEMINI_API_KEY": "canary", "UV_PROJECT_ENVIRONMENT": "/runner/venv", "OUTPOST_SIM_LOCK_HELD": "/lock", "PYTHONPATH": "/x", "VIRTUAL_ENV": "/v"})
env = privatehost.program_env()
os.environ.clear()
os.environ.update(saved_env)
check("a program of the evaluation has the allowlist, with the lock's names and without a key, the runner's venv or the python path",
      env.get("OUTPOST_SIM_LOCK_HELD") == "/lock" and not {"GEMINI_API_KEY", "UV_PROJECT_ENVIRONMENT", "PYTHONPATH", "VIRTUAL_ENV"} & set(env), sorted(env))


def fake(record: Path, stuck: str = ""):
    return lambda arm, bind: [sys.executable, str(HERE / "fake_host_service.py"), bind, json.dumps(PAIRS), str(record)] + ([stuck] if stuck else [])


# ---- the lifecycle: robots down first, then the service stopped ---------------------------------------------------------------------------------
record = tmp / "record.txt"
os.environ["OUTPOST_HOST_TOKEN"] = "operators-token"
with privatehost.PrivateHost(REPO, PAIRS, tmp / "data", prefix="ph-", argv=fake(record)) as host:
    folder, pid, installed, served = host.tmp, host.proc.pid, host.installation, host.url
    handed = host.env()
    check("the service answers on a free loopback port that is not 8050, and its URL is the only one the evaluation uses", host.url.startswith("http://127.0.0.1:") and OPERATORS not in host.url
          and host.urls() == {host.url}, host.url)
    check("the installation is written in the evaluation's own folder, on the tmpfs when the machine has one", installed.parent == folder and installed.is_file()
          and (scratch.scratch_root() is None or folder.parent == scratch.scratch_root()), (installed, scratch.scratch_root()))
    check("what the evaluation starts is given OUTPOST_INSTALLATION: that file", handed["OUTPOST_INSTALLATION"] == str(installed) and "OUTPOST_HOST_TOKEN" not in handed)
    started = record.read_text()
    check("the service was started with that installation and without the operator's token", f"installation={installed}" in started and "token=None" in started, started)
del os.environ["OUTPOST_HOST_TOKEN"]
lines = record.read_text().splitlines()
downs = [i for i, line in enumerate(lines) if line.startswith("POST /down")]
stop = lines.index("SIGTERM") if "SIGTERM" in lines else None
check("leaving takes each robot down through the service", sorted(json.loads(lines[i].split(" ", 2)[2])["robot"] for i in downs) == sorted(r for r, _ in PAIRS), lines)
check("... and only then stops the service (every /down is before the SIGTERM)", stop is not None and downs and max(downs) < stop, lines)
check("every request the service saw was addressed to the private port", all(f"host=127.0.0.1:{served.rpartition(':')[2]}" in line for line in lines if line.startswith("GET")), lines)
time.sleep(0.2)
try:
    os.kill(pid, 0)
    alive = True
except OSError:
    alive = False
check("the service is gone, and the evaluation's folder removed", not alive and not folder.exists() and host.leaked == [], (alive, folder.exists(), host.leaked))

# ---- a robot that does not go down: said, the folder kept ---------------------------------------------------------------------------------------
privatehost.DOWN_S = 1.0
record2 = tmp / "record2.txt"
with privatehost.PrivateHost(REPO, PAIRS, tmp / "data", prefix="ph-", argv=fake(record2, "ev3-base")) as stuck:
    left = stuck.take_down()
    kept = stuck.tmp
check("a robot the service does not take down is reported by take_down", left == ["ev3-base"], left)
check("... and its folder is kept for diagnosis (not removed under a robot that is up)", kept.is_dir(), kept)
shutil.rmtree(kept, True)

# ---- a stopped stack's leftovers are found by the folder they were given ------------------------------------------------------------------------
needle = str(tmp / "robot-state-folder")
sleeper = subprocess.Popen(["sh", "-c", "sleep 30; :", needle], start_new_session=True)
try:
    found = privatehost.processes_with(needle)
    check("a process holding the evaluation's folder in its command line is found (the leak check)", [p for p, _ in found] == [sleeper.pid], found)
    check("... and one outside it is not", privatehost.processes_with(needle + "-other") == [])
finally:
    os.killpg(sleeper.pid, signal.SIGTERM)
    sleeper.wait()

# ---- a service that is not the one started is refused ---------------------------------------------------------------------------------------------
wrong = lambda arm, bind: [sys.executable, str(HERE / "fake_host_service.py"), bind, json.dumps([("duck", "pollen")]), str(tmp / "r3.txt")]      # noqa: E731
try:
    with privatehost.PrivateHost(REPO, PAIRS, tmp / "data", prefix="ph-", argv=wrong):
        refused = None
except privatehost.HostError as e:
    refused = str(e)
check("a service whose entries are not this evaluation's is refused, not used", refused is not None and "not the service this evaluation started" in refused, refused)

shutil.rmtree(tmp, True)
print("test_private_host FAIL" if failures else "test_private_host PASS")
raise SystemExit(1 if failures else 0)

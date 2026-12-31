"""The installation file (phase 5 step 1, runfile/installation.py): a good file read with its paths expanded and its robots keyed by
name; where it is looked for (given, $OUTPOST_INSTALLATION, the default); every wrong shape an error naming the file and what is
wrong; a missing file an error, or None when not required. No robot's package.
Run: cd libs/runfile && uv run python tests/test_installation.py"""

import atexit
import json
import os
import shutil
import tempfile
from pathlib import Path

from helpers import Checks
from runfile import installation as I

check = Checks("INSTALLATION")
tmp = Path(tempfile.mkdtemp(prefix="installation-"))
atexit.register(shutil.rmtree, tmp, True)


def write(d, name="installation.json"):
    p = tmp / name
    p.write_text(json.dumps(d))
    return p


GOOD = {"installation": 1, "data": "~/lab/data", "index": "/srv/index.sqlite", "observatory": "http://127.0.0.1:8070",
        "state": "~/.local/state/outpost",
        "robots": {"duck": {"navigator": "127.0.0.1:8061", "gate": "~/.cache/duck-sim/duck-a-gate.sock",
                            "profile": "~/.local/state/outpost/profiles/duck/current.json"},
                   "ev3": {}}}
inst = I.load(write(GOOD))
home = Path(os.path.expanduser("~"))
check("a good file: its folders, with ~ expanded", inst.data == home / "lab/data" and inst.index == Path("/srv/index.sqlite")
      and inst.state == home / ".local/state/outpost", (inst.data, inst.index, inst.state))
check("the Observatory's URL as written", inst.observatory == "http://127.0.0.1:8070")
duck = inst.robot("duck")
check("a robot by its registered name: its navigator's address and its profile's path",
      duck.navigator == "127.0.0.1:8061" and duck.profile == home / ".local/state/outpost/profiles/duck/current.json", duck)
check("its gate's socket, with ~ expanded (Mission Control's way to the robot)",
      duck.gate == home / ".cache/duck-sim/duck-a-gate.sock", duck)
check("a robot with nothing set: no navigator, no gate, its own profile",
      inst.robot("ev3") == I.Robot("ev3") and inst.robot("ev3").gate is None)
check("a robot this machine does not run: None", inst.robot("turtlebot3") is None)
reg = I.load(write({"installation": 1, "robots": {"rover": {"registration": "~/robots/rover/registration.json"}}}, "reg.json"))
check("a robot's registration file, with ~ expanded (the operator's decision a)",
      reg.robot("rover").registration == home / "robots/rover/registration.json" and duck.registration is None, reg.robot("rover"))
try:
    var = I.load(write({"installation": 1, "robots": {"rover": {"variant": "real"}, "duck": {}}}, "variant.json"))
    got = (var.robot("rover").variant, var.robot("duck").variant)
except I.InstallationError as e:
    got = str(e)
check("must fail: a robot's profile variant, as written; none when not named (the runner's default depends on its host)",
      got == ("real", None), got)
pl = I.load(write({"installation": 1, "robots": {"nxt-shooterbot": {"placement": "workstation", "connections": {"nxt-web": "http://127.0.0.1:8000"}},
                                                  "duck": {}}}, "placement.json"))
check("a robot's placement and its connections' addresses, as written; none when not named",
      pl.robot("nxt-shooterbot").placement == "workstation" and pl.robot("nxt-shooterbot").connections == {"nxt-web": "http://127.0.0.1:8000"}
      and pl.robot("duck").placement is None and pl.robot("duck").connections == {}, pl.robot("nxt-shooterbot"))
gc = I.load(write({"installation": 1, "robots": {"nxt-shooterbot": {"connections": {"nxt-web": "http://127.0.0.1:8000", "nxt-gate": "127.0.0.1:8001"}}}},
                  "gate-connection.json"))
check("the NXT's gate socket is a connection beside its page: host:port, not a URL",
      gc.robot("nxt-shooterbot").connections == {"nxt-web": "http://127.0.0.1:8000", "nxt-gate": "127.0.0.1:8001"}, gc.robot("nxt-shooterbot"))
eg = I.load(write({"installation": 1, "robots": {"ev3-base": {"connections": {"ev3-gate": "127.0.0.1:8101"}}}}, "ev3-connection.json"))
check("the EV3's gate socket is the same kind of connection: host:port", eg.robot("ev3-base").connections == {"ev3-gate": "127.0.0.1:8101"}, eg.robot("ev3-base"))
dg = I.load(write({"installation": 1, "robots": {"duck": {"connections": {"duck-gate": "~/.cache/duck-real/duck-gate.sock", "duck-robot": "/run/d/duck.sock",
                                                                             "duck-depth": "/run/d/duck-tof.sock", "duck-map": "/run/d/duck-map.sock"}}}}, "duck-connection.json"))
check("the duck's gate is a connection too, a Unix socket's path (and so the sockets of its navigator: robot, depth, map), kept as written",
      dg.robot("duck").connections == {"duck-gate": "~/.cache/duck-real/duck-gate.sock", "duck-robot": "/run/d/duck.sock", "duck-depth": "/run/d/duck-tof.sock",
                                       "duck-map": "/run/d/duck-map.sock"}, dg.robot("duck"))
lg = I.load(write({"installation": 1, "robots": {"nxt-shooterbot": {"connections": {"nxt-gate": "192.0.2.5:8001", "nxt-robot": "/run/n/nxt.sock", "nxt-depth": "/run/n/nxt-tof.sock"}}}},
                  "nxt-sockets.json"))
check("the LEGO robots' connector sockets (an operator-run outpost-connect) are paths beside the brick's host:port gate", lg.robot("nxt-shooterbot").connections["nxt-robot"] == "/run/n/nxt.sock")
check("the source is the file read", inst.source == tmp / "installation.json")
minimal = I.load(write({"installation": 1}, "minimal.json"))
check("only the version is required: a machine running nothing", minimal.robots == {} and minimal.data is None and minimal.state is None)

# where it is looked for
os.environ.pop(I.ENV, None)
check("default: ~/.config/outpost/installation.json", I.where() == home / ".config/outpost/installation.json")
os.environ[I.ENV] = str(tmp / "from-env.json")
check("$OUTPOST_INSTALLATION when set", I.where() == tmp / "from-env.json")
check("a path given beats the variable", I.where(tmp / "given.json") == tmp / "given.json")
os.environ.pop(I.ENV)

# missing
try:
    I.load(tmp / "nope.json")
    missing = None
except I.InstallationError as e:
    missing = str(e)
check("a missing file is an error naming it and how to write one", missing and "nope.json" in missing and "no installation file" in missing,
      missing)
check("not required: a missing file is None", I.load(tmp / "nope.json", required=False) is None)

# the telemetry and runs blocks (docs/wip/TELEMETRY-RETENTION-DESIGN.md)
TRACES = "https://vtraces.example.ts.net/insert/opentelemetry/v1/traces"
METRICS = "https://vm.example.ts.net/opentelemetry/v1/metrics"
LOGS = "http://127.0.0.1:9428/insert/opentelemetry/v1/logs"
check("no telemetry block: off, and runs archive after 30 days", inst.telemetry is None and inst.archive_after_days == 30, inst)
tel = I.load(write({**GOOD, "telemetry": {"environment": "dev", "traces": TRACES, "metrics": METRICS, "logs": LOGS,
                                          "metrics_interval_s": 60}, "runs": {"archive_after_days": 7}}, "tel.json"))
check("a full telemetry block: the environment, the three URLs as given, the interval",
      tel.telemetry == I.Telemetry("dev", TRACES, METRICS, LOGS, 60) and tel.archive_after_days == 7, tel.telemetry)
one = I.load(write({"installation": 1, "telemetry": {"environment": "check_1-x", "metrics": METRICS}}, "one.json"))
check("one signal URL is enough; the others None, the interval 15", one.telemetry == I.Telemetry("check_1-x", None, METRICS, None, 15), one.telemetry)
edge = [I.load(write({"installation": 1, "telemetry": {"environment": "dev", "logs": LOGS, "metrics_interval_s": n}}, f"e{n}.json")).telemetry
        .metrics_interval_s for n in (5, 300)]
check("the interval's bounds 5 and 300 are accepted", edge == [5, 300], edge)
check("an empty runs block keeps the default of 30", I.load(write({"installation": 1, "runs": {}}, "runs0.json")).archive_after_days == 30)
try:
    tel.telemetry.environment = "x"
    frozen = False
except Exception:
    frozen = True
check("the telemetry block is frozen", frozen)

# wrong shapes
CASES = [
    ("not an object", [1, 2], "not a JSON object"),
    ("an unknown key", {**GOOD, "metrics": {}}, "unknown keys ['metrics']"),
    ("another version", {**GOOD, "installation": 2}, "this reader knows version 1"),
    ("no version", {k: v for k, v in GOOD.items() if k != "installation"}, "'installation' is None"),
    ("an empty data folder", {**GOOD, "data": ""}, "'data' must be a non-empty string"),
    ("the Observatory not a URL", {**GOOD, "observatory": "127.0.0.1:8070"}, "http(s) URL"),
    ("robots not an object", {**GOOD, "robots": ["duck"]}, "'robots' must be an object"),
    ("a robot name with a slash", {**GOOD, "robots": {"duck/a": {}}}, "registered robot's name"),
    ("an unknown key in a robot", {**GOOD, "robots": {"duck": {"socket": "/x"}}}, "robots.duck: unknown keys ['socket']"),
    ("a navigator with no port", {**GOOD, "robots": {"duck": {"navigator": "localhost"}}}, "host:port"),
    ("an empty profile path", {**GOOD, "robots": {"duck": {"profile": ""}}}, "robots.duck.profile must be a path"),
    ("an empty gate socket", {**GOOD, "robots": {"duck": {"gate": ""}}}, "robots.duck.gate must be the path of the gate's socket"),
    ("a map socket (Mission Control reads the map through the navigator API)", {**GOOD, "robots": {"duck": {"map": "/m.sock"}}},
     "robots.duck: unknown keys ['map']"),
    ("a placement that is not a name", {**GOOD, "robots": {"duck": {"placement": 3}}}, "robots.duck.placement must be a name"),
    ("connections that are not an object", {**GOOD, "robots": {"duck": {"connections": "http://x"}}}, "robots.duck.connections must be an object"),
    ("a connection that is not an http(s) URL", {**GOOD, "robots": {"duck": {"connections": {"nxt-web": "127.0.0.1:8000"}}}},
     "robots.duck.connections.nxt-web must be an http(s) URL"),
    ("the EV3's gate socket as a URL", {**GOOD, "robots": {"duck": {"connections": {"ev3-gate": "http://127.0.0.1:8001"}}}},
     "robots.duck.connections.ev3-gate must be host:port"),
    ("the gate socket as a URL", {**GOOD, "robots": {"duck": {"connections": {"nxt-gate": "http://127.0.0.1:8001"}}}},
     "robots.duck.connections.nxt-gate must be host:port"),
    ("the gate socket with no port", {**GOOD, "robots": {"duck": {"connections": {"nxt-gate": "127.0.0.1"}}}},
     "robots.duck.connections.nxt-gate must be host:port"),
    ("the duck's gate as host:port", {**GOOD, "robots": {"duck": {"connections": {"duck-gate": "127.0.0.1:8001"}}}},
     "robots.duck.connections.duck-gate must be the absolute path of a Unix socket"),
    ("the duck's gate as a relative path", {**GOOD, "robots": {"duck": {"connections": {"duck-gate": "duck-gate.sock"}}}},
     "robots.duck.connections.duck-gate must be the absolute path of a Unix socket"),
    ("the duck's depth socket as a URL", {**GOOD, "robots": {"duck": {"connections": {"duck-depth": "http://127.0.0.1:8001"}}}},
     "robots.duck.connections.duck-depth must be the absolute path of a Unix socket"),
    ("an empty variant", {**GOOD, "robots": {"duck": {"variant": ""}}}, "robots.duck.variant must be the name of a profile variant"),
    ("a registration that is not a path", {**GOOD, "robots": {"duck": {"registration": 7}}},
     "robots.duck.registration must be the path of the robot's registration file"),
    ("an empty telemetry block", {**GOOD, "telemetry": {}}, "telemetry: needs 'environment'"),
    ("telemetry not an object", {**GOOD, "telemetry": "on"}, "'telemetry' must be an object"),
    ("telemetry without an environment", {**GOOD, "telemetry": {"traces": TRACES}}, "telemetry: needs 'environment'"),
    ("telemetry with an environment and no signal URL", {**GOOD, "telemetry": {"environment": "dev"}}, "at least one of 'traces', 'metrics', 'logs'"),
    ("an environment with a capital", {**GOOD, "telemetry": {"environment": "Dev", "traces": TRACES}}, "telemetry.environment must match"),
    ("an environment with a space", {**GOOD, "telemetry": {"environment": "my env", "traces": TRACES}}, "telemetry.environment must match"),
    ("an empty environment", {**GOOD, "telemetry": {"environment": "", "traces": TRACES}}, "telemetry.environment must match"),
    ("an environment that is not a string", {**GOOD, "telemetry": {"environment": 3, "traces": TRACES}}, "telemetry.environment must match"),
    ("a signal URL that is not http(s)", {**GOOD, "telemetry": {"environment": "dev", "logs": "ftp://x/y"}}, "telemetry.logs must be an http(s) URL"),
    ("a signal URL with no host", {**GOOD, "telemetry": {"environment": "dev", "metrics": "vm.example/v1/metrics"}}, "telemetry.metrics must be an http(s) URL"),
    ("a signal URL that is not a string", {**GOOD, "telemetry": {"environment": "dev", "traces": 7}}, "telemetry.traces must be an http(s) URL"),
    ("an interval below 5", {**GOOD, "telemetry": {"environment": "dev", "metrics": METRICS, "metrics_interval_s": 4}}, "metrics_interval_s must be an integer from 5 to 300"),
    ("an interval above 300", {**GOOD, "telemetry": {"environment": "dev", "metrics": METRICS, "metrics_interval_s": 301}}, "metrics_interval_s must be an integer from 5 to 300"),
    ("an interval that is a bool", {**GOOD, "telemetry": {"environment": "dev", "metrics": METRICS, "metrics_interval_s": True}}, "metrics_interval_s must be an integer from 5 to 300"),
    ("an interval that is a float", {**GOOD, "telemetry": {"environment": "dev", "metrics": METRICS, "metrics_interval_s": 15.5}}, "metrics_interval_s must be an integer from 5 to 300"),
    ("an unknown key in telemetry", {**GOOD, "telemetry": {"environment": "dev", "traces": TRACES, "token": "x"}}, "telemetry: unknown keys ['token']"),
    ("runs not an object", {**GOOD, "runs": 30}, "'runs' must be an object"),
    ("an unknown key in runs", {**GOOD, "runs": {"keep_days": 3}}, "runs: unknown keys ['keep_days']"),
    ("archive_after_days of 0", {**GOOD, "runs": {"archive_after_days": 0}}, "runs.archive_after_days must be an integer of 1 or more"),
    ("archive_after_days negative", {**GOOD, "runs": {"archive_after_days": -5}}, "runs.archive_after_days must be an integer of 1 or more"),
    ("archive_after_days a bool", {**GOOD, "runs": {"archive_after_days": True}}, "runs.archive_after_days must be an integer of 1 or more"),
    ("archive_after_days a string", {**GOOD, "runs": {"archive_after_days": "30"}}, "runs.archive_after_days must be an integer of 1 or more"),
    ("archive_after_days a float", {**GOOD, "runs": {"archive_after_days": 30.0}}, "runs.archive_after_days must be an integer of 1 or more"),
]
for i, (name, d, why) in enumerate(CASES):
    p = write(d, f"bad{i}.json")
    try:
        I.load(p)
        said = "accepted"
    except I.InstallationError as e:
        said = str(e)
    check(f"refused, saying why: {name}", why in said and str(p) in said, said)
ENTRY = {"robot": "nxt-shooterbot", "environment": "mujoco", "host": "http://127.0.0.1:8050/"}
env_inst = I.load(write({"installation": 1, "robots": {"nxt-shooterbot": {}, "duck": {}},
                         "environments": [ENTRY, {"robot": "duck", "environment": "pollen", "host": "http://10.0.0.5:8050"}]}, "env.json"))
check("environments: an entry per robot and environment, host without its trailing slash",
      env_inst.environments[0] == I.Environment("nxt-shooterbot", "mujoco", "http://127.0.0.1:8050")
      and env_inst.environment("duck", "pollen") == I.Environment("duck", "pollen", "http://10.0.0.5:8050"), env_inst.environments)
tk_inst = I.load(write({"installation": 1, "robots": {"nxt-shooterbot": {}}, "environments": [{**ENTRY, "takeover": ["operator-laptop", " phone "]}]}, "tk.json"))
check("environments: `takeover` is the client names that may take the lock, trimmed; absent means none",
      tk_inst.environments[0].takeover == ("operator-laptop", "phone") and env_inst.environments[0].takeover == (), tk_inst.environments)
ref_inst = I.load(write({"installation": 1, "robots": {"nxt-shooterbot": {}}, "environments": [{**ENTRY, "referee": {"rtf_low": 1.5, "truth": False}}]}, "ref.json"))
check("environments: `referee` is the referee's settings (rtf_low, truth); absent means none",
      ref_inst.environments[0].referee == {"rtf_low": 1.5, "truth": False} and env_inst.environments[0].referee == {}, ref_inst.environments)
ar_inst = I.load(write({"installation": 1, "robots": {"nxt-shooterbot": {}}, "environments": [{**ENTRY, "environment": "real", "allow_real_runs": True}, {**ENTRY, "allow_real_runs": False}]}, "ar.json"))
check("environments: `allow_real_runs` is true or false; absent means false",
      ar_inst.environments[0].allow_real_runs is True and ar_inst.environments[1].allow_real_runs is False and env_inst.environments[0].allow_real_runs is False, ar_inst.environments)
check("environments: looked up by robot and environment; none for another", env_inst.environment("nxt-shooterbot", "pollen") is None
      and env_inst.environment("duck", "mujoco") is None)
check("no environments key: none", I.load(write(GOOD, "noenv.json")).environments == ())
for name, d, why in [
        ("an unknown key", {"environments": [{**ENTRY, "gate": "x"}]}, "unknown keys ['gate']"),
        ("a robot nothing registers", {"environments": [{**ENTRY, "robot": "ghost"}]}, "neither in 'robots' nor registered"),
        ("two entries for one robot and environment", {"environments": [ENTRY, {**ENTRY, "host": "http://127.0.0.1:8051"}]}, "one entry per robot and environment"),
        ("a host that is no URL", {"environments": [{**ENTRY, "host": "127.0.0.1:8050"}]}, "http(s) URL"),
        ("no host", {"environments": [{k: v for k, v in ENTRY.items() if k != "host"}]}, "environments[0].host is required"),
        ("a scene in an entry (RFC-0048: the world is chosen at bring-up)", {"environments": [{**ENTRY, "scene": "scenes/apartment/scene.json"}]},
         "'scene' no longer belong to an entry (RFC-0048)"),
        ("a spawn in an entry (RFC-0048: the start is the scene's)", {"environments": [{**ENTRY, "spawn": [0, 2.3, 1.5708]}]}, "'spawn' no longer belong to an entry"),
        ("both", {"environments": [{**ENTRY, "scene": "x", "spawn": [0, 0, 0]}]}, "'scene' and 'spawn' no longer belong to an entry"),
        ("a takeover that is no list of names", {"environments": [{**ENTRY, "takeover": "operator-laptop"}]}, "takeover must be a list of client names"),
        ("a blank takeover name", {"environments": [{**ENTRY, "takeover": [" "]}]}, "takeover must be a list of client names"),
        ("a referee with a key it has not", {"environments": [{**ENTRY, "referee": {"camera": 1}}]}, "referee must be an object"),
        ("a referee rtf_low of zero", {"environments": [{**ENTRY, "referee": {"rtf_low": 0}}]}, "referee.rtf_low must be a positive number"),
        ("a referee inputs that is a string", {"environments": [{**ENTRY, "referee": {"inputs": "yes"}}]}, "referee.inputs must be true or false"),
        ("a referee truth that is a string", {"environments": [{**ENTRY, "referee": {"truth": "no"}}]}, "referee.truth must be true or false"),
        ("allow_real_runs that is a string", {"environments": [{**ENTRY, "allow_real_runs": "yes"}]}, "allow_real_runs must be true or false"),
        ("a non-list", {"environments": {"a": 1}}, "must be a list"),
        ("an environment name with a space", {"environments": [{**ENTRY, "environment": "my sim"}]}, "environment must be")]:
    p = write({"installation": 1, "robots": {"nxt-shooterbot": {}}, **d}, "badenv.json")
    try:
        I.load(p)
        said = "accepted"
    except I.InstallationError as e:
        said = str(e)
    check(f"refused, saying why: environments, {name}", why in said and str(p) in said, said)
sim_inst = I.load(write({"installation": 1, "simulators": {"pollen": {"microduck": "~/pollen/microduck", "microduck_rl": "/p/rl"}}}, "sims.json"))
check("simulators: a machine's settings per simulator, paths with ~ expanded; none when absent",
      sim_inst.simulators == {"pollen": {"microduck": home / "pollen/microduck", "microduck_rl": Path("/p/rl")}} and I.load(write(GOOD, "nosim.json")).simulators == {})
for name, d in [("a non-object", {"simulators": []}), ("a setting that is no path", {"simulators": {"pollen": {"microduck": 3}}})]:
    p = write({"installation": 1, **d}, "badsim.json")
    try:
        I.load(p)
        said = "accepted"
    except I.InstallationError as e:
        said = str(e)
    check(f"refused, saying why: simulators, {name}", "simulators" in said and str(p) in said, said)
bad_json = tmp / "broken.json"
bad_json.write_text("{")
try:
    I.load(bad_json)
    said = "accepted"
except I.InstallationError as e:
    said = str(e)
check("not JSON: an error naming the file", "not JSON" in said and "broken.json" in said, said)

# ---- `models` (RFC-0044 section 4.3): the folder of `<sha256>.onnx` and `<sha256>.onnx.json` -------------------------------------------
folder = tmp / "models-folder"
folder.mkdir()
a_file = tmp / "not-a-folder.onnx"
a_file.write_text("x")
mod = I.load(write({"installation": 1, "models": str(folder)}, "models.json"))
check("models is a key: the folder this machine keeps its learned models in", "models" in I.KEYS and mod.models == folder, mod.models)
check("models: ~ expanded; none when absent", I.load(write({"installation": 1, "models": "~/lab/models"}, "models-home.json")).models == home / "lab/models"
      and I.load(write(GOOD, "nomodels.json")).models is None)
for name, value in [("an empty string", ""), ("not a string", 3), ("a file, not a folder", str(a_file))]:
    p = write({"installation": 1, "models": value}, "badmodels.json")
    try:
        I.load(p)
        said = "accepted"
    except I.InstallationError as e:
        said = str(e)
    check(f"refused, saying why: models, {name}", "models" in said and str(p) in said, said)

# the Workshop's keys (ADR-0042 decision 3, RFC-0046 A3): its readers, units file and catalogs
ws = I.load(write({"installation": 1, "units": "~/w/units.json", "catalog": "cat", "catalogs": ["~/theirs", "/abs/other"],
                   "readers": {"oak": {"control": 7101, "ws": 7102, "recordings": 7103}, "lidar-2": {"host": "localhost", "control": 7201}}}, "ws.json"))
check("the Workshop's units file, with ~ expanded", ws.units == home / "w/units.json", ws.units)
check("a reader's `recordings` is a port and is accepted; the installation has no recordings folder", ws.readers["oak"].recordings == 7103 and not hasattr(ws, "recordings"), ws.readers["oak"])
check("its readers by name, with their ports; host defaults to 127.0.0.1", ws.readers["oak"] == I.Reader("oak", 7101, "127.0.0.1", 7102, 7103)
      and ws.readers["lidar-2"] == I.Reader("lidar-2", 7201, "localhost"), ws.readers)
check("a relative catalog is relative to the file's folder; ~ and absolute ones as they are", ws.catalog == tmp / "cat"
      and ws.catalogs == (home / "theirs", Path("/abs/other")), (ws.catalog, ws.catalogs))
# ADR-0042's amendment of 2026-12-23: a reader's public bases, additive (a browser elsewhere reaches the reader through a TLS terminator)
pub = I.load(write({"installation": 1, "readers": {"oak": {"control": 7101, "ws": 7102, "recordings": 7103, "ws_public": "wss://reader.example.net/",
                                                          "recordings_public": "https://rec.example.net/"}, "lidar": {"control": 7201}}}, "public.json"))
check("a reader's public bases: its `wss://` base for the browser face and an `https://` base for the recordings server, as written",
      pub.readers["oak"].ws_public == "wss://reader.example.net/" and pub.readers["oak"].recordings_public == "https://rec.example.net/", pub.readers["oak"])
check("a reader with none has none (the loopback address is all there is), and the old positional shape is unchanged",
      pub.readers["lidar"].ws_public is None and pub.readers["lidar"].recordings_public is None and ws.readers["oak"].ws_public is None, pub.readers["lidar"])
for name, d, said in [
        ("ws_public with ws://", {"ws_public": "ws://reader.example.net/"}, "readers.oak.ws_public must be a wss:// URL"),
        ("ws_public with https", {"ws_public": "https://reader.example.net/"}, "readers.oak.ws_public must be a wss:// URL"),
        ("ws_public not a string", {"ws_public": 7}, "readers.oak.ws_public must be a wss:// URL"),
        ("ws_public with no host", {"ws_public": "wss:///x"}, "readers.oak.ws_public must be a wss:// URL"),
        ("ws_public with a query (the token never goes in the file)", {"ws_public": "wss://r.example.net/?token=abc"}, "readers.oak.ws_public must be a wss:// URL"),
        ("ws_public with user information", {"ws_public": "wss://u:p@r.example.net/"}, "readers.oak.ws_public must be a wss:// URL"),
        ("recordings_public with http", {"recordings_public": "http://rec.example.net/"}, "readers.oak.recordings_public must be an https:// URL"),
        ("recordings_public with a fragment", {"recordings_public": "https://rec.example.net/#x"}, "readers.oak.recordings_public must be an https:// URL")]:
    try:
        I.load(write({"installation": 1, "readers": {"oak": {"control": 1, **d}}}, "bad-public.json"))
        got = "accepted"
    except I.InstallationError as e:
        got = str(e)
    check(f"refused, saying why: {name}", said in got and "bad-public.json" in got, got)
plain = I.load(write({"installation": 1}, "plain.json"))
check("absent: no readers, no catalogs, the layout's defaults", (plain.units, plain.readers, plain.catalog, plain.catalogs) == (None, {}, None, ()))
# RFC-0042's amendment of 2026-12-22, A6: the top-level `recordings` key is gone, and a file that has it is refused, whatever its value, before the unknown-keys error,
# with the line to delete; the same word inside a reader's entry is a port and stays
for name, value in (("a folder", "/mnt/disk/rec"), ("not a string", 3), ("empty", "")):
    try:
        I.load(write({"installation": 1, "data": "/x", "recordings": value}, "old-recordings.json"))
        got = "accepted"
    except I.InstallationError as e:
        got = str(e)
    check(f"the top-level `recordings` is refused with what to delete: {name}", "old-recordings.json" in got and "Delete the line" in got and "`recordings`" in got and "unknown keys" not in got, got)
check("   and the message says all three apps refuse to start, that a reader's `recordings` stays, and that old recordings are left", all(w in got for w in (
    "Mission Control, the Observatory and the Workshop", "readers", "port", "left where they are", "RFC-0042")), got)
for name, d, said in [
        ("readers not an object", {"readers": []}, "'readers' must be an object"),
        ("a reader's name with a capital", {"readers": {"Oak": {"control": 1}}}, "readers.Oak: a reader's name"),
        ("a reader with no control", {"readers": {"oak": {"ws": 7102}}}, "readers.oak must be an object with `control`"),
        ("a reader's unknown key", {"readers": {"oak": {"control": 1, "port": 2}}}, "readers.oak: unknown keys ['port']"),
        ("a port out of range", {"readers": {"oak": {"control": 70000}}}, "readers.oak.control is a port from 1 to 65535"),
        ("a port that is true", {"readers": {"oak": {"control": 1, "ws": True}}}, "readers.oak.ws is a port"),
        ("an empty host", {"readers": {"oak": {"control": 1, "host": ""}}}, "readers.oak.host must be a non-empty string"),
        ("an empty units", {"units": ""}, "'units' must be a non-empty string"),
        ("catalogs not a list", {"catalogs": "x"}, "'catalogs' must be a list"),
        ("an empty catalogs entry", {"catalogs": ["a", ""]}, "'catalogs[1]' must be a folder's path"),
        ("the Workshop's old file, with no version", {"readers": {"oak": {"control": 1}}, "installation": None}, "'installation' is None")]:
    try:
        I.load(write({"installation": 1, **d}, "bad-ws.json"))
        got = "accepted"
    except I.InstallationError as e:
        got = str(e)
    check(f"refused, saying why: {name}", said in got and "bad-ws.json" in got, got)

# the Workshop's model gateway settings (RFC-0055): a shape, never the key
gw = {"base_url": "https://litellm.example.test/v1", "key_file": "~/robotics-lab/vision-litellm.env", "aliases": {"robot-er2": "yx1000", "robot-vlm": "xy1000"}}
got = I.load(write({"installation": 1, "gateway": gw}, "gw.json")).gateway
check("gateway: its base, its key file (~ expanded) and each model's convention", got == I.ModelGateway(gw["base_url"], home / "robotics-lab/vision-litellm.env", gw["aliases"], False), got)
check("gateway stand_in is false unless the file says true, and a value that is not a boolean is refused",
      I.load(write({"installation": 1, "gateway": gw}, "gw-s0.json")).gateway.stand_in is False
      and I.load(write({"installation": 1, "gateway": {**gw, "stand_in": True}}, "gw-s1.json")).gateway.stand_in is True)
check("gateway free: the aliases said to cost nothing, none unless the file names them", I.load(write({"installation": 1, "gateway": {**gw, "free": ["robot-vlm"]}}, "gw-f1.json")).gateway.free == ("robot-vlm",)
      and I.load(write({"installation": 1, "gateway": gw}, "gw-f0.json")).gateway.free == ())
check("gateway look_usd_per_day: what the live picture may spend in a day, half a dollar unless the file says",
      I.load(write({"installation": 1, "gateway": {**gw, "look_usd_per_day": 0}}, "gw-l0.json")).gateway.look_usd_per_day == 0
      and I.load(write({"installation": 1, "gateway": gw}, "gw-l1.json")).gateway.look_usd_per_day == 0.5)
check("gateway allow_test_frames true is read", I.load(write({"installation": 1, "gateway": {**gw, "allow_test_frames": True}}, "gw2.json")).gateway.allow_test_frames is True)
check("gateway absent: None, so the Workshop offers no model", I.load(write({"installation": 1}, "nogw.json")).gateway is None)
for name, why, said in [("unknown key", {**gw, "key": "sk-x"}, "unknown keys"), ("no key file", {k: v for k, v in gw.items() if k != "key_file"}, "lacks key_file"),
                        ("relative key file", {**gw, "key_file": "key.env"}, "absolute path"), ("not a URL", {**gw, "base_url": "litellm"}, "http(s) URL"),
                        ("no aliases", {**gw, "aliases": {}}, "gateway.aliases"), ("a convention that is not one", {**gw, "aliases": {"m": "xyz"}}, "gateway.aliases"),
                        ("the old name models", {k: v for k, v in gw.items() if k != "aliases"} | {"models": gw["aliases"]}, "unknown keys"), ("stand_in not a bool", {**gw, "stand_in": "yes"}, "stand_in must be true or false"), ("allow_test_frames not a bool", {**gw, "allow_test_frames": "yes"}, "true or false"),
                        ("free names a model that is not one of its aliases", {**gw, "free": ["robot-x"]}, "gateway.free"), ("free is not a list", {**gw, "free": "robot-vlm"}, "gateway.free"),
                        ("look_usd_per_day below nothing", {**gw, "look_usd_per_day": -1}, "look_usd_per_day"), ("look_usd_per_day not a number", {**gw, "look_usd_per_day": "1"}, "look_usd_per_day"),
                        ("not an object", "x", "must be an object")]:
    try:
        I.load(write({"installation": 1, "gateway": why}, "bad-gw.json"))
        got = ""
    except I.InstallationError as e:
        got = str(e)
    check(f"gateway refused, saying why: {name}", said in got and "bad-gw.json" in got, got)

# RFC-0057: where results are kept and the key that gates importing one
ik = I.load(write({"installation": 1, "import_key_file": "~/.config/outpost/import.key"}, "imp.json"))
check("import_key_file: a path, ~ expanded", ik.import_key_file == home / ".config/outpost/import.key", ik.import_key_file)
none = I.load(write({"installation": 1}, "noimp.json"))
check("absent: None (the import is refused with no key)", none.import_key_file is None and not hasattr(none, "training"))
for name, d, said in [("a `training` key (the folder is always <data>/training, so the importer and the Observatory read one place)", {"training": "/x/t"}, "training"), ("a relative import_key_file", {"import_key_file": "import.key"}, "import_key_file must be an absolute path"),
                      ("an empty import_key_file", {"import_key_file": ""}, "import_key_file")]:
    try:
        I.load(write({"installation": 1, **d}, "bad-imp.json"))
        got = "accepted"
    except I.InstallationError as e:
        got = str(e)
    check(f"refused, saying why: {name}", said in got and "bad-imp.json" in got, got)

check.done()

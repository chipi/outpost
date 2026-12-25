"""The planner on the model gateway's proxy (RFC-0053 part 5, steps 1 to 3): `planner.json` is {base_url, model, timeout_s, token_file} and holds no key;
the planner's call goes through the proxy (libs/modelgate-serve) and `plan()` carries the two headers the proxy answers with; a goal run made from a planned goal
stores request_sha256 and prompt_sha256 (schema 10); and the equality: the stored prompt_sha256 is `sha256:` and the SHA-256 of LlmPlanner.SYSTEM, and equals
the prompt_template_version of the proxy's ledger line that request_sha256 names. A no-answer is planner_failed with the proxy's error.type.

Two proxies are started as programs of their own, each under `uv run --project libs/modelgate-serve` (Mission Control imports none of it): the stand-in
(`make modelgate-standin`; its user messages `standin:over_budget`, `standin:unavailable` and `standin:timeout` fail on purpose, and it answers `{"goals": []}`
otherwise) for the failures and the headers, and `modelgate serve` itself against a fake LiteLLM of this test's own, which answers one goal, for the run row.
Everything is on 127.0.0.1; no real key exists. Neither is a gate, a referee, a connector or a simulator (scripts/check_test_stacks.py).
Run: cd apps/mission-control && uv run python tests/test_planner_proxy.py"""

import atexit
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import Clock, check, finish, make_mc, robot_file, run_for
from runfile import mcapio, modelcallmsg

from mission_control.planning import Context, LlmPlanner, load_planner
from mission_control.store import SCHEMA_VERSION, Store

ROOT = Path(__file__).resolve().parents[3]
SERVE = ROOT / "libs" / "modelgate-serve"
tmp = Path(tempfile.mkdtemp(prefix="mc-planner-proxy-"))
atexit.register(shutil.rmtree, tmp, True)
procs: list = []
PROMPT = "sha256:" + hashlib.sha256(LlmPlanner.SYSTEM.encode()).hexdigest()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(argv: list, log: Path, port: int) -> None:
    out = open(log, "w")
    p = subprocess.Popen(["uv", "run", "--frozen", "--project", str(SERVE), *argv], stdout=out, stderr=subprocess.STDOUT, cwd=ROOT)
    procs.append(p)
    for _ in range(300):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1).read()
            return
        except OSError:
            if p.poll() is not None:
                raise SystemExit(f"the proxy exited at its start ({p.returncode}): {log.read_text()}")
            time.sleep(0.1)
    raise SystemExit(f"the proxy did not answer /healthz: {log.read_text()}")


def stop_all() -> None:
    for p in procs:
        if p.poll() is None:
            p.terminate()      # SIGTERM: the proxy finishes its ledger file
    for p in procs:
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()


atexit.register(stop_all)


def ledger_lines(folder: Path) -> list:
    """The decoded records of every ledger file of a proxy, as the Observatory's part reader reads them (the file has no footer while the proxy runs)."""
    out = []
    for f in sorted(folder.glob("*.mcap")):
        pf = mcapio.PartFollower(f)
        out += [modelcallmsg.decode_record(g[4]) for g in pf.poll()]
        assert pf.take_errors() == []
    return out


def planner_json(folder: Path, port: int, name: str) -> Path:
    path = tmp / name
    path.write_text(json.dumps({"base_url": f"http://127.0.0.1:{port}/v1", "model": "goals", "timeout_s": 8, "token_file": str(folder / "token")}))
    return path


# --- the stand-in: the headers, and the failures ---------------------------------------------------------------------------------
standin_dir, standin_port = tmp / "standin", free_port()
start(["python", "-m", "outpost_modelgate_serve.standin", "--dir", str(standin_dir), "--port", str(standin_port)], tmp / "standin.log", standin_port)
llm = load_planner(planner_json(standin_dir, standin_port, "planner-standin.json"))
check("load_planner reads the token from token_file", llm.token == (standin_dir / "token").read_text().strip() and llm.base_url.endswith("/v1") and llm.timeout_s == 8.0)

clock = Clock()
mc = make_mc(clock)
mc.planner = llm
run_for(mc, clock, 0.3)
out = mc.plan("tidy the whole place up")      # the matcher knows nothing of it: the model is asked, through the proxy
prov = out["provenance"]
check("a plan the model made carries provenance: the source, the model alias and the proxy's two hashes",
      out["source"] == "llm" and prov["model"] == "goals" and prov["prompt_sha256"] == PROMPT and len(prov["request_sha256"]) == 64
      and all(c in "0123456789abcdef" for c in prov["request_sha256"]), prov)
lines = ledger_lines(standin_dir / "ledger")
line = next((r for r in lines if r["request_sha256"] == prov["request_sha256"]), None)
check("the proxy's ledger has a line named by that request_sha256, a passthrough of the planner's segment", line is not None and line["segment"] == "language.goals"
      and line["parser_version"] == "passthrough" and line["status"] == "answer", line and {k: line[k] for k in ("segment", "parser_version", "status")})
check("the ledger line's prompt_template_version is the hash Mission Control computes of LlmPlanner.SYSTEM", line is not None and line["prompt_template_version"] == PROMPT == prov["prompt_sha256"])
check("the ledger holds the planner's own messages: the system message is SYSTEM", line is not None and line["request"]["messages"][0] == {"role": "system", "content": LlmPlanner.SYSTEM})
check("a matcher plan has no provenance and calls no proxy", (lambda n, p: "provenance" not in p and len(ledger_lines(standin_dir / "ledger")) == n)(
    len(ledger_lines(standin_dir / "ledger")), mc.plan("explore the site")))

for trigger, kind in (("standin:over_budget", "over_budget"), ("standin:unavailable", "unavailable"), ("standin:timeout", "timeout")):
    try:
        planned = mc.plan(trigger)
        check(f"{trigger} is a no-answer", False, planned)
    except Exception as exc:
        check(f"{trigger} is planner_failed (502) with error.type {kind} in the detail", getattr(exc, "status", None) == 502 and getattr(exc, "code", None) == "planner_failed"
              and f"(error.type {kind})" in str(exc), repr(exc))
check("a no-answer is still a ledger line, with its reason", [r["reason"] for r in ledger_lines(standin_dir / "ledger")][-3:] == ["over_budget", "unavailable", "timeout"],
      [r["reason"] for r in ledger_lines(standin_dir / "ledger")])

bad = LlmPlanner(llm.base_url, "goals", "not-the-token" * 4, 8.0)
try:
    bad.plan("tidy the whole place up", Context())
    check("a wrong token is refused", False)
except Exception as exc:
    check("a wrong token is planner_failed with error.type unauthorized", getattr(exc, "code", None) == "planner_failed" and "(error.type unauthorized)" in str(exc), repr(exc))

# --- modelgate serve against a fake LiteLLM that answers one goal: the run row and the equality -----------------------------------
GOAL = {"goals": [{"name": "go to the kitchen", "kind": "go_to_area", "params": {"area": "kitchen"}}]}


class FakeLiteLLM(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        data = json.dumps({"id": "x", "model": "fake-goals", "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps(GOAL)}}],
                           "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110}}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeLiteLLM)
threading.Thread(target=fake.serve_forever, daemon=True).start()
atexit.register(fake.shutdown)
live = tmp / "live"
live.mkdir()
for name, value in (("key", "sk-test-" + "k" * 24), ("token", "test-token-" + "t" * 32)):
    fd = os.open(live / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(value + "\n")
live_port = free_port()
(live / "config.json").write_text(json.dumps({
    "listen_host": "127.0.0.1", "listen_port": live_port, "base_url": f"http://127.0.0.1:{fake.server_address[1]}/v1", "alias": "goals",
    "provider_model_id": "fake-goals", "key_file": str(live / "key"), "token_file": str(live / "token"), "ledger_dir": str(live / "ledger"),
    "provider_timeout_s": 5.0, "client_timeout_s": 8.0}))
start(["modelgate", "serve", "--config", str(live / "config.json")], tmp / "live.log", live_port)

state = tmp / "state"
mc2 = make_mc(clock, robot_file(), state_dir=state)
mc2.planner = load_planner(planner_json(live, live_port, "planner-live.json"))
run_for(mc2, clock, 0.3)
mc2.sites.create("Home", "apartment")
mc2.assign_site("fake-1", "home")
mc2.sites.create_area("home", "Kitchen", "kitchen", [[2.0, 0.5], [3.9, 0.5], [3.9, 2.9], [2.0, 2.9]])
plan = mc2.plan("please sort out the kitchen", robot="fake-1")
prov = plan["provenance"]
check("the model's goal is proposed, read back, with the proxy's hashes", plan["source"] == "llm" and [g["goal"]["params"] for g in plan["goals"]] == [{"area": "kitchen"}]
      and prov["prompt_sha256"] == PROMPT and prov["request_sha256"], plan["goals"])
run = mc2.run_adhoc({"goal": plan["goals"][0]["goal"], "robots": ["fake-1"]})
row = mc2.store.one("SELECT request_sha256, prompt_sha256 FROM goal_runs WHERE id = ?", (run["id"],))
check("the goal's run row stores request_sha256 and prompt_sha256, and the run says so", row == {"request_sha256": prov["request_sha256"], "prompt_sha256": PROMPT}
      and run["planned_by"] == row, row)
run_for(mc2, clock, 120, until=lambda: not mc2.robots["fake-1"].active)
edited = dict(plan["goals"][0]["goal"], name="my own name")
other = mc2.run_adhoc({"goal": edited, "robots": ["fake-1"]})
check("a goal the operator edited before Run is the operator's: no hashes", "planned_by" not in other, other.get("planned_by"))
run_for(mc2, clock, 120, until=lambda: not mc2.robots["fake-1"].active)
by_hand = mc2.run_adhoc({"goal": {"name": "by hand", "kind": "go_to_area", "params": {"area": "kitchen"}}, "robots": ["fake-1"]})
check("a goal made by hand has none either", "planned_by" not in by_hand)
run_for(mc2, clock, 120, until=lambda: not mc2.robots["fake-1"].active)

lines = ledger_lines(live / "ledger")
ledger = next((r for r in lines if r["request_sha256"] == row["request_sha256"]), None)
check("the equality: the stored prompt_sha256 is sha256: and the SHA-256 of LlmPlanner.SYSTEM", row["prompt_sha256"] == PROMPT)
check("... and equals the prompt_template_version of the proxy's ledger line that the stored request_sha256 names",
      ledger is not None and ledger["prompt_template_version"] == row["prompt_sha256"] and len(lines) == 1, [r["request_sha256"] for r in lines])
mc2.close()

# --- schema 10: a store made by version 9's code ---------------------------------------------------------------------------------
path = tmp / "v9.sqlite"
db = sqlite3.connect(path)
db.executescript((Path(__file__).resolve().parent / "fixtures" / "store-v9.sql").read_text())
db.commit()
check("the fixture is a version 9 store, made by the code before this change: goal_runs has neither hash column, and it holds a run and two tokens",
      db.execute("PRAGMA user_version").fetchone()[0] == 9 and not {"request_sha256", "prompt_sha256"} & {r[1] for r in db.execute("PRAGMA table_info(goal_runs)")}
      and db.execute("SELECT COUNT(*) FROM goal_runs").fetchone()[0] == 1 and db.execute("SELECT COUNT(*) FROM tokens").fetchone()[0] == 2)
runs_before = db.execute("SELECT * FROM goal_runs").fetchall()
tokens_before = db.execute("SELECT * FROM tokens ORDER BY id").fetchall()
db.close()
s = Store(path)
cols = [r["name"] for r in s.all("PRAGMA table_info(goal_runs)")]
check("opened by this build it is at version 10 with both columns, after the older ones", s.one("PRAGMA user_version")["user_version"] == SCHEMA_VERSION == 10
      and cols[-2:] == ["request_sha256", "prompt_sha256"], cols[-3:])
check("the run is kept and has no hashes; the tokens are as they were",
      [tuple(r) for r in sqlite3.connect(path).execute("SELECT * FROM goal_runs")] == [r + (None, None) for r in runs_before]
      and [tuple(r) for r in sqlite3.connect(path).execute("SELECT * FROM tokens ORDER BY id")] == tokens_before)
s.close()
check("a second open converts nothing", Store(path).one("PRAGMA user_version")["user_version"] == 10)

stop_all()
finish("test_planner_proxy")

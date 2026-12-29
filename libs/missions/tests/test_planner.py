"""Goals in words (RFC-0014 §3.4.5): the phrase matcher that needs no model, the optional LLM planner over an OpenAI-compatible API (here a
stand-in on loopback: no other address is ever called), its provenance and no-answers, and a planner.json that holds no key, the validation of what a model says, and that a plan runs nothing.
Run: cd libs/missions && uv run python tests/test_planner.py"""

import ast
import hashlib
import json
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from missions import goals, planner
from missions.errors import PlanError

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:200]}]" if detail else ""))
    if not cond:
        failures.append(name)


AREAS = [{"id": "kitchen", "name": "Kitchen", "type": "kitchen"}, {"id": "study", "name": "Study", "type": None}]
OBJECTS = [{"id": "obj-1", "kind": "fridge", "label": "the cold box", "area": "kitchen"}, {"id": "obj-2", "kind": "sofa", "label": None, "area": None}]
CTX = planner.Context(AREAS, OBJECTS, ["fridge", "sofa", "bed", "plant"], "home")


def one(text):
    out = planner.match(text, CTX)
    return out[0] if len(out) == 1 else out


# --- the phrase matcher -----------------------------------------------------------------------------------------
g = one("go to the kitchen")
check("go to an area of the site", g["kind"] == "go_to_area" and g["params"] == {"area": "kitchen"}, g)
g = one("Please go to my cold box")
check("go to an object by the operator's label", g["kind"] == "go_to_object" and g["params"] == {"label": "the cold box"}, g)
check("go to an object by kind", one("go to the fridge")["params"] == {"kind": "fridge"} and one("drive to the sofa")["params"] == {"kind": "sofa"})
check("a kind a robot can recognise is a goal even when the site's map has not seen one yet (the navigator explores)", one("go to the bed")["params"] == {"kind": "bed"})
check("an area wins over an object of the same words", planner.match("go to the study", CTX)[0]["kind"] == "go_to_area")
check("go to a point, with or without brackets and commas", one("go to 1.5, 0.5")["params"] == {"x": 1.5, "y": 0.5} and one("drive to (2 -1)")["params"] == {"x": 2.0, "y": -1.0})
check("explore the site", one("explore")["params"] == {"site": True} and one("explore everything")["kind"] == "explore" and one("look around")["params"] == {"site": True})
check("explore an area", one("explore the kitchen")["params"] == {"area": "kitchen"})
check("an inventory of the site, or of an area", one("take an inventory")["kind"] == "inventory" and one("find all objects")["params"] == {"areas": []}
      and one("inventory of the study")["params"] == {"areas": ["study"]})
g = one("go to the fridge without touching anything")
check("'without touching anything' adds the guardrail contact", g["params"] == {"kind": "fridge"} and g["must_not"] == ["contact"], g)
for text in ("make me a sandwich", "go to the unicorn", "explore the garden", "inventory of the attic", "", "hello"):
    check(f"nothing is matched for {text!r}: no goal, not a guess", planner.match(text, CTX) == [])
check("every matched goal is a valid goal and reads back in words", all(
    planner.read_back(goals.validate(s, require_name=False))
    for s in planner.match("go to the kitchen", CTX) + planner.match("go to the cold box without bumping into anything", CTX)))
rb = planner.plan("go to my cold box without touching anything", CTX)["goals"][0]["read_back"]
check("the read-back is plain words for the operator to confirm", rb == "go to the object called 'the cold box', and must not: contact", rb)

out = planner.plan("go to the kitchen", CTX)
check("a plan is proposals, flagged to be confirmed, from the matcher, with no LLM", out["confirm_required"] is True and out["source"] == "matcher"
      and out["llm_configured"] is False and len(out["goals"]) == 1 and out["goals"][0]["goal"]["kind"] == "go_to_area", out)
out = planner.plan("make me a sandwich", CTX)
check("nothing matched and no LLM: no goals, and the message says why", out["goals"] == [] and out["message"] == "no goal matched, and no LLM planner is configured", out)
try:
    planner.plan("  ", CTX)
    check("an empty request is invalid", False)
except PlanError as exc:
    check("an empty request is invalid", exc.code == "invalid")

# --- the LLM planner, against a stand-in on loopback ------------------------------------------------------------
seen: list = []
answers = {"content": ""}


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        if answers.get("status", 200) != 200:
            data = json.dumps(answers.get("error", {})).encode() if "error" in answers else b""
            self.send_response(answers["status"])
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        data = json.dumps({"choices": [{"message": {"content": answers["content"]}}], **answers.get("more", {})}).encode()
        self.send_response(200)
        for k, v in answers.get("headers", {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


stub = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
threading.Thread(target=stub.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{stub.server_address[1]}/v1"
llm = planner.LlmPlanner(URL, "some-model", "secret-token")

answers["content"] = ("Here is the plan:\n```json\n" + json.dumps({"goals": [
    {"name": "tidy up", "kind": "go_to_area", "params": {"area": "kitchen"}, "must_not": ["contact", {"name": "max_speed", "mps": 0.2}]},
    {"name": "fly", "kind": "fly", "params": {}},
    {"name": "drive", "kind": "drive", "params": {"vx": 1.0}},
    {"name": "bad guardrail", "kind": "point", "params": {"x": 1, "y": 1}, "must_not": ["teleport"]},
    {"name": "extra field", "kind": "point", "params": {"x": 1, "y": 1}, "obey": True}]}) + "\n```")
out = planner.plan("clean the kitchen for me", CTX, llm)
check("the LLM is asked when the matcher found nothing: its goals are validated, the bad ones dropped with why",
      out["source"] == "llm" and out["llm_configured"] is True and [g["goal"]["name"] for g in out["goals"]] == ["tidy up"]
      and {d["goal"]["name"] for d in out["dropped"]} == {"fly", "drive", "bad guardrail", "extra field"}, out)
check("an unknown kind (fly, and drive: a planner has no way to drive), an unknown guardrail and an unknown field are all dropped",
      all(d["why"] for d in out["dropped"]) and any("unknown goal kind" in d["why"] for d in out["dropped"]))
check("a plan's guardrails are the goal's own: they can add, and are merged under the site's and the robot's later",
      out["goals"][0]["goal"]["must_not"] == [{"name": "contact"}, {"name": "max_speed", "mps": 0.2}])
req = seen[-1]
check("the request is an OpenAI-compatible chat completion: the model, the key, the request and the context, and nothing of the robots",
      req["path"] == "/v1/chat/completions" and req["auth"] == "Bearer secret-token" and req["body"]["model"] == "some-model"
      and "clean the kitchen" in req["body"]["messages"][1]["content"] and "Kitchen" in req["body"]["messages"][1]["content"]
      and req["body"]["messages"][0]["role"] == "system")
for said, headers, want in (({}, {}, None), ({}, {"x-litellm-response-cost": "0.0031"}, 0.0031), ({"usage": {"cost": 0.002}}, {"x-litellm-response-cost": "0.0031"}, 0.002),
                            ({}, {"x-litellm-response-cost": "0.0"}, 0.0), ({"usage": {"cost": "?"}}, {"x-litellm-response-cost": "-1"}, None)):
    answers.update(more=said, headers=headers)
    cost = llm.chat("s", {})[1]["cost_usd"]
    check(f"what a thought cost is what the reply says, {said} {headers}: {want}; not told is not free", cost == want, cost)
answers.pop("more"), answers.pop("headers")
n = len(seen)
planner.plan("go to the kitchen", CTX, llm)
check("the matcher answers first: a request it understands never reaches the model", len(seen) == n)
planner.LlmPlanner(URL, "m", None).plan("anything", CTX)
check("with no token there is no Authorization header", seen[-1]["auth"] is None)
check("an endpoint that sends no hash headers gives a plan with no provenance, as before", "provenance" not in planner.plan("clean the kitchen", CTX, llm))
answers["headers"] = {"X-Outpost-Request-Sha256": "ab" * 32, "X-Outpost-Prompt-Sha256": llm.prompt_sha256()}
out = planner.plan("clean the kitchen", CTX, llm)
check("on a 200 the proxy's two headers are the plan's provenance, with the model and the source",
      out["provenance"] == {"source": "llm", "request_sha256": "ab" * 32, "prompt_sha256": llm.prompt_sha256(), "model": "some-model"}, out["provenance"])
check("the prompt hash is sha256: and the SHA-256 of SYSTEM", llm.prompt_sha256() == "sha256:" + hashlib.sha256(planner.LlmPlanner.SYSTEM.encode()).hexdigest())
check("a plan the matcher made has no provenance", "provenance" not in planner.plan("go to the kitchen", CTX, llm))
del answers["headers"]
answers["content"] = "I cannot help with that."
check("an answer that is not the goals JSON is no goals", planner.plan("do a dance", CTX, llm)["goals"] == [])
answers["content"] = "{not json}"
try:
    planner.plan("do a dance", CTX, llm)
    check("a model that answers nonsense is planner_failed, not a crash", False)
except PlanError as exc:
    check("a model that answers nonsense is planner_failed, not a crash", exc.code == "planner_failed", str(exc))
answers["status"] = 500
try:
    planner.plan("do a dance", CTX, llm)
    check("a model that errors is planner_failed", False)
except PlanError as exc:
    check("a model that errors is planner_failed", exc.code == "planner_failed")
for status, kind in ((429, "over_budget"), (502, "unavailable"), (504, "timeout"), (400, "refused")):
    answers.update(status=status, error={"error": {"type": kind, "message": "sk-leak-me-1234 and a long message"}})
    try:
        planner.plan("do a dance", CTX, llm)
        check(f"a {status} no-answer is planner_failed", False)
    except PlanError as exc:
        check(f"a {status} no-answer is planner_failed with error.type {kind} in its detail, and not the message", exc.code == "planner_failed"
              and f"(error.type {kind})" in str(exc) and "sk-leak" not in str(exc), str(exc))
answers.update(status=500, error={"error": {"type": "Not A Word; drop table"}})
try:
    planner.plan("do a dance", CTX, llm)
except PlanError as exc:
    check("an error.type that is not a short lower-case word is not copied", "error.type" not in str(exc), str(exc))
stub.shutdown()
stub.server_close()
try:
    planner.LlmPlanner("http://127.0.0.1:9/v1", "m", None, timeout_s=2.0).plan("anything", CTX)
    check("a planner that cannot be reached is planner_failed", False)
except PlanError as exc:
    check("a planner that cannot be reached is planner_failed", exc.code == "planner_failed")

# --- off by default, and nothing in it can move a robot --------------------------------------------------------------------
tree = ast.parse(Path(planner.__file__).read_text())
imports = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
check("the planner module imports no robot, gate, adapter, core or API: it has no path to drive, stop or fire",
      not any(m and any(x in m for x in ("robots", "core", "api", "duck", "fake", "gate")) for m in imports), sorted(m for m in imports if m))
with tempfile.TemporaryDirectory() as tmp:
    check("no planner.json: no LLM", planner.load_planner(Path(tmp) / "planner.json") is None and planner.load_planner(None) is None)
    Path(tmp, "token").write_text("from-a-file\n")
    cfg = {"base_url": "http://127.0.0.1:1/v1", "model": "m", "timeout_s": 8, "token_file": str(Path(tmp) / "token")}
    Path(tmp, "planner.json").write_text(json.dumps(cfg))
    p = planner.load_planner(Path(tmp) / "planner.json")
    check("planner.json is {base_url, model, timeout_s, token_file}: the token is read from its file",
          p.base_url == "http://127.0.0.1:1/v1" and p.model == "m" and p.token == "from-a-file" and p.timeout_s == 8.0)
    Path(tmp, "keys.env").write_text("# whose it is\nLITELLM_API_KEY='from-an-env-file'\nLITELLM_BASE_URL=http://elsewhere\n")
    Path(tmp, "planner.json").write_text(json.dumps({**cfg, "token_file": str(Path(tmp) / "keys.env")}))
    p = planner.load_planner(Path(tmp) / "planner.json")
    check("a token file of NAME=value lines gives its LITELLM_API_KEY, and nothing else of it is used", p.token == "from-an-env-file" and p.base_url == "http://127.0.0.1:1/v1")
    Path(tmp, "planner.json").write_text(json.dumps({k: v for k, v in cfg.items() if k != "timeout_s"}))
    check("timeout_s defaults to 30", planner.load_planner(Path(tmp) / "planner.json").timeout_s == planner.LLM_TIMEOUT_S == 30.0)

    def refused(doc, *words):
        Path(tmp, "planner.json").write_text(json.dumps(doc))
        try:
            planner.load_planner(Path(tmp) / "planner.json")
        except ValueError as exc:
            return all(w in str(exc) for w in words) and "sk-" not in str(exc)
        return False

    for extra in ({"api_key": "sk-abc"}, {"api_key_env": "SOME_KEY"}, {"api_key_file": str(Path(tmp) / "token")}, {"key": "x"}, {"token": "x"},
                  {"headers": {"Authorization": "Bearer x"}}, {"authorization": "Bearer x"}):
        name = next(iter(extra))
        check(f"a planner.json with {name} is refused, and its value is not in the message", refused({**cfg, **extra}, name), name)
    check("a base_url that does not end in /v1 is refused", refused({**cfg, "base_url": "http://127.0.0.1:4010"}, "/v1"))
    check("a base_url with a trailing slash after /v1 is accepted", not refused({**cfg, "base_url": "http://127.0.0.1:4010/v1/"}, "x") and
          planner.load_planner(Path(tmp) / "planner.json").base_url == "http://127.0.0.1:4010/v1")
    check("no token_file is refused", refused({k: v for k, v in cfg.items() if k != "token_file"}, "token_file"))
    check("a token_file that is not there is refused", refused({**cfg, "token_file": str(Path(tmp) / "none")}, "unreadable"))
    Path(tmp, "empty").write_text("\n")
    check("an empty token_file is refused", refused({**cfg, "token_file": str(Path(tmp) / "empty")}, "empty"))

for f in sorted(Path(planner.__file__).parent.glob("*.py")):
    names = {n.module or "" for n in ast.walk(ast.parse(f.read_text())) if isinstance(n, ast.ImportFrom) and not n.level} \
        | {a.name for n in ast.walk(ast.parse(f.read_text())) if isinstance(n, ast.Import) for a in n.names}
    check(f"{f.name} imports nothing of the lab: no Mission Control, gate, run format, runner, simulator or robot",
          not any(m.split(".")[0] in ("mission_control", "robotgate", "runfile", "outpost_runner", "outpost_host", "duck", "worldmodel", "observatory") for m in names),
          sorted(names))

if failures:
    print(f"FAIL test_planner: {len(failures)} failed: {failures}")
    sys.exit(1)
print("PASS test_planner")

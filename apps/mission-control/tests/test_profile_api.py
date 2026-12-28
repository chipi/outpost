"""A robot's profile versions through Mission Control's API (phase 5 step 1, RFC-0023 D10): the view (which version runs, the
store's versions), a save as the next version (the store seeded from the robot's own file first), going back, the diff, export and
import into another machine's store, and the refusals: a robot file that holds the robot itself has no versions; a save the
installation would not run is refused saying what to change, nothing written; an invalid profile and a tampered export are refused.
A pointer to the duck's profile behind the fake adapter: no gate, no simulator.
Run: cd apps/mission-control && uv run python tests/test_profile_api.py"""

import atexit
import copy
import hashlib
import json
import os
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

from common import FAKE_FILE, check, finish, installation_file

from mission_control.api import serve
from mission_control.core import MissionControl
from mission_control.robots import RobotConfig
from runfile import installation, modelrecord
from runfile.profile import checksum, merge_variant
from runfile.profilestore import Store as ProfileStore

tmp = Path(tempfile.mkdtemp(prefix="mc-profile-"))
atexit.register(shutil.rmtree, tmp, True)
REPO_PROFILE = Path(__file__).resolve().parents[3] / "robots" / "duck" / "profile.json"
REPO = json.loads(REPO_PROFILE.read_text())
STATE = tmp / "inst-state"
FOLDER = STATE / "profiles" / "duck"
MODELS = tmp / "models"
MODELS.mkdir()
inst = tmp / "installation.json"


def write_installation(profile):
    installation_file(inst, {"duck": {"variant": "sim", **({"profile": str(profile)} if profile else {})}}, state=str(STATE), models=str(MODELS))


write_installation(None)
os.environ[installation.ENV] = str(inst)
mc = MissionControl([RobotConfig({"id": "duck-1", "robot": "duck", "variant": "sim", "adapter": {"type": "fake"}}),
                     RobotConfig(FAKE_FILE)], state_dir=tmp / "state")
srv = serve(mc, "127.0.0.1", 0)
BASE = f"http://127.0.0.1:{srv.server_address[1]}/api/v1"
threading.Thread(target=srv.serve_forever, daemon=True).start()


def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return json.loads(exc.read())


v = call("GET", "/robots/duck-1/profile")["profile"]
rv = call("GET", "/robots/duck-1")["robot"]
check("must fail: the robot view names the profile it runs and its parts (the robot page's Parts)", (rv.get("profile") or {}).get("robot") == "duck"
      and rv["profile"]["variant"] == "sim" and rv["profile"]["checksum"] == v["running"]["checksum"] and rv["profile"]["version"] is None
      and [s["name"] for s in rv["profile"]["subsystems"]] == [s["name"] for s in REPO["subsystems"]], rv.get("profile"))
check("must fail: a robot file that holds the robot itself has no profile in its view", call("GET", "/robots/fake-1")["robot"].get("profile", 0) is None)
check("the view: the robot's own file runs (no profile named), no versions yet, and why it cannot be written",
      v["running"]["path"] == str(REPO_PROFILE) and v["versions"] == [] and v["writable"] is False
      and "robots.duck.profile" in v["why_not"] and v["profile"] == REPO, {k: v[k] for k in ("running", "writable", "why_not")})
check("N13: the profile key unset says what to add to the installation file: the key and an example, nothing more",
      v["why_not"] == f'robots.duck.profile is not set in {inst}: add it, for example "robots": {{"duck": {{"profile": "{FOLDER}"}}}}', v["why_not"])
installation_file(inst, {"duck": {"variant": "sim"}})
v0 = call("GET", "/robots/duck-1/profile")["profile"]
check("N13: no state folder says what to add: the key and an example, nothing more",
      v0["writable"] is False and v0["why_not"] == f'no state folder: add "state" to {inst}, for example "state": "~/.local/state/outpost" (the versions are kept in its profiles/ folder)', v0["why_not"])
write_installation(None)
v2 = copy.deepcopy(REPO)
v2["locomotion"]["cruise_mps"] = 0.25
r = call("POST", "/robots/duck-1/profile", {"profile": v2})
check("must fail: a save the installation would not run is refused, saying what to set, and nothing is written",
      r["error"]["code"] == "profile_not_writable" and str(FOLDER) in r["error"]["message"] and not FOLDER.exists(), r)
r = call("GET", "/robots/fake-1/profile")
check("a robot file that holds the robot itself has no profile versions", r["error"]["code"] == "no_profile", r)

write_installation(FOLDER)
r = call("POST", "/robots/duck-1/profile", {"profile": v2})
check("a save: the store seeded with the robot's own file (1), the change saved as 2 and made current, from the next goal",
      r.get("saved", {}).get("version") == 2 and r["saved"]["applies"] == "from the next goal"
      and json.loads((FOLDER / "1.json").read_text()) == REPO and (FOLDER / "current").read_text().strip() == "2", r)
v = call("GET", "/robots/duck-1/profile")["profile"]
check("the view now: version 2 runs (the store's), two versions listed, writable",
      v["current"] == 2 and v["running"]["path"] == str(FOLDER / "2.json") and [x["version"] for x in v["versions"]] == [1, 2]
      and v["writable"] is True and v["profile"]["locomotion"]["cruise_mps"] == 0.25, {k: v[k] for k in ("current", "running")})
r = call("POST", "/robots/duck-1/profile", {"profile": v2})
check("saving the same again is refused: no version that changes nothing", r["error"]["code"] == "profile" and "nothing to save" in r["error"]["message"], r)
bad = copy.deepcopy(REPO)
bad["locomotion"]["cruise_mps"] = 0.9
r = call("POST", "/robots/duck-1/profile", {"profile": bad})
check("an invalid profile is refused with the validator's reason, nothing written",
      r["error"]["code"] == "profile" and "not a valid profile" in r["error"]["message"] and sorted(p.name for p in FOLDER.glob("*.json")) == ["1.json", "2.json"], r)
d = call("GET", "/robots/duck-1/profile/diff?a=1&b=2")["diff"]
check("the diff of 1 and 2: the one number changed", d["changes"] == [{"path": "locomotion.cruise_mps", "a": REPO["locomotion"]["cruise_mps"], "b": 0.25}], d)
r = call("PUT", "/robots/duck-1/profile/current", {"version": 1})
check("going back: version 1 current again", r["profile"]["current"] == 1 and call("GET", "/robots/duck-1/profile")["profile"]["current"] == 1, r)
r = call("PUT", "/robots/duck-1/profile/current", {"version": 7})
check("going to a version that does not exist is refused", r["error"]["code"] == "profile" and "no such version" in r["error"]["message"], r)

v3 = copy.deepcopy(REPO)
v3["capabilities"]["description"] = "the duck, version 3"
call("POST", "/robots/duck-1/profile", {"profile": v3})
check("Mission Control's view of the robot follows a version it saves, with no restart",
      call("GET", "/robots/duck-1")["robot"]["capabilities"]["description"] == "the duck, version 3")
call("PUT", "/robots/duck-1/profile/current", {"version": 1})
check("... and one it goes back to", call("GET", "/robots/duck-1")["robot"]["capabilities"]["description"] == REPO["capabilities"]["description"])
fast = copy.deepcopy(REPO)
fast["rates"]["state_hz"] = 20.0
r = call("POST", "/robots/duck-1/profile", {"profile": fast})
check("must fail: a profile whose state rate is above the robot's limit is refused, nothing written, the view unchanged",
      r["error"]["code"] == "profile" and "above the robot's limit" in r["error"]["message"]
      and sorted(p.name for p in FOLDER.glob("*.json")) == ["1.json", "2.json", "3.json"]
      and call("GET", "/robots/duck-1")["robot"]["capabilities"]["description"] == REPO["capabilities"]["description"], r)

exp = call("GET", "/robots/duck-1/profile/export?version=2")["export"]
check("an export: version 2, its checksum, the profile", exp["version"] == 2 and exp["profile"] == v2 and exp["checksum"].startswith("sha256:"), exp["checksum"])
shutil.rmtree(STATE / "profiles")                 # another machine: an empty store
r = call("POST", "/robots/duck-1/profile/import", {"export": exp})
check("import into an empty store: seeded (1), the export saved as 2 and current", r["imported"] == {"robot": "duck", "version": 2, "current": 2}, r)
tampered = copy.deepcopy(exp)
tampered["profile"]["locomotion"]["cruise_mps"] = 0.2
r = call("POST", "/robots/duck-1/profile/import", {"export": tampered})
check("must fail: an export changed on the way is refused, nothing written",
      r["error"]["code"] == "profile" and "does not match" in r["error"]["message"] and sorted(p.name for p in FOLDER.glob("*.json")) == ["1.json", "2.json"], r)

noted = copy.deepcopy(v2)
noted["locomotion"]["why"] = "walked slower on the rug"
r = call("POST", "/robots/duck-1/profile", {"profile": noted})
check("a change of a note alone is a new version (the checksum covers the notes, the operator's decision b)",
      r.get("saved", {}).get("version") == 3, r)
d = call("GET", "/robots/duck-1/profile/diff?a=2&b=3")["diff"]
check("must fail: the diff of two versions that differ only in a note says so, not an empty list that reads as the same",
      d["changes"] == [] and d["only_notes"] is True and d["notes_changed"] == 1, d)
d = call("GET", "/robots/duck-1/profile/diff?a=2&b=3&notes=1")["diff"]
check("... and with notes it shows the note", d["changes"] == [{"path": "locomotion.why", "a": None, "b": "walked slower on the rug"}], d)
d = call("GET", "/robots/duck-1/profile/diff?a=1&b=2")["diff"]
check("a diff of values is not only notes", d["only_notes"] is False and d["notes_changed"] == 0, d)

# --- a trained model on a simulated robot, and going back (RFC-0059 step P4; PRD-005 FR6) ---------------------------------------------------------------
shutil.rmtree(STATE / "profiles")
call("POST", "/robots/duck-1/profile", {"profile": v2})             # version 1 the robot's own file, 2 this one: the rules, current
PS = ProfileStore(STATE / "profiles")
_, T_OP = mc.tokens.create_approver("operator")
_, T_PLAIN = mc.tokens.create("plain")
_, T_NOREAL = mc.tokens.create("planner", "no-real")


def tcall(method, path, body=None, token=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {}), **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def model(claimed: bytes, content: bytes | None = None, **over) -> str:
    """A model in the installation's models folder under the sha256 of `claimed` (its bytes `content` when they are to differ), with its record; `record=False` writes none."""
    sha = hashlib.sha256(claimed).hexdigest()
    (MODELS / f"{sha}.onnx").write_bytes(content if content is not None else claimed)
    if over.pop("record", True):
        modelrecord.record_path(MODELS, sha).write_text(json.dumps({**modelrecord.for_model(sha, "duck", "local_controller", "Mjlab-Nav-MicroDuck", 0.02, 0.12), **over}))
    return sha


def naming(sha: str, where: str = "sim") -> dict:
    """The rules' profile with the learned controller `sha` named in variant `where`, as `outpost-runner profile candidate` names it."""
    plugins = {**merge_variant(v2, "sim")["plugins"], "local_controller": f"learned@{sha[:8]}"}
    models = {"local_controller": {"sha256": sha, "options": {"lateral": False, "floor": False, "pivot": False}}}
    return {**v2, "variants": {**v2["variants"], where: {**v2["variants"][where], "plugins": plugins, "models": models}}}


def stored(raw) -> int:
    """`raw` as the next version with `current` left alone (a candidate: the one way a version naming a model gets into the store), written as it is so that a profile the save refuses can be put there."""
    n = max(PS.versions("duck")) + 1
    PS.path("duck", n).write_text(json.dumps(raw))
    return n


def state():
    """(the current version, the rows of promotions, the versions in the store)."""
    return PS.current("duck"), rows(), PS.versions("duck")       # not the view: it checksums every version, and the real-variant refusals put one in the store that is not valid


def rows():
    return mc.store.one("SELECT COUNT(*) AS n FROM promotions")["n"]


COMPARISON = {"set": "avoidance_v2", "passes": 24, "scenes": 30, "runs_per_scene": 1, "contacts": 0, "baseline_passes": 18, "baseline_contacts": 2, "p_value": 0.012, "interval": [0.05, 0.31],
              "source": "http://observatory.example/compare?a=1&b=2"}
SHA = model(b"the trained model")
good = {"version": stored(naming(SHA)), "reason": "beats the rules on avoidance_v2 with no contact", "project": "duck-avoidance", "attempt": "a3", "comparison": COMPARISON}
untouched = state()
check("the setup: version 3 names the model, version 2 (the rules) is current, nothing is promoted", untouched == (2, 0, [1, 2, 3]) and good["version"] == 3, untouched)
st, b = tcall("GET", "/robots/duck-1/promotions")
check("the list of a robot with none: empty, and no model on it", st == 200 and b["promotions"] == [] and b["on"] is None and b["robot"] == "duck", b)
check("a robot file that holds the robot itself has no promotions: no_profile", tcall("GET", "/robots/fake-1/promotions")[1]["error"]["code"] == "no_profile")

for token, hdr, want, why in ((None, None, (401, "unauthorized"), "no token"), (T_PLAIN, None, (403, "approver_required"), "a plain token"), (T_NOREAL, None, (403, "scope_forbids_approval"), "a no-real token"),
                              (T_OP, {"Content-Type": "text/plain"}, (415, "unsupported_media_type"), "a body that is not declared JSON"),
                              (T_OP, {"Origin": "http://evil.example"}, (403, "cross_site"), "another site's page"), (T_OP, {"Sec-Fetch-Site": "cross-site"}, (403, "cross_site"), "a cross-site fetch")):
    st, b = tcall("POST", "/robots/duck-1/promotions", good, token, hdr)
    check(f"must fail: a promotion by {why} is {want[0]} {want[1]}, current and the table unchanged", (st, b["error"]["code"]) == want and state() == untouched, (st, b))
check("... and the refusals name the promotion, not the go for a training job", "a promotion" in tcall("POST", "/robots/duck-1/promotions", good, T_PLAIN)[1]["error"]["message"]
      and "training" not in tcall("POST", "/robots/duck-1/promotions", good, T_NOREAL)[1]["error"]["message"])

rt = mc.robot("duck-1")
rt.cfg.variant = "real"           # the installation file fixes a robot's variant, so the test says the robot is real the way Mission Control reads it
st, b = tcall("POST", "/robots/duck-1/promotions", good, T_OP)
rt.cfg.variant = "sim"
check("must fail: a robot that is not in the simulator is refused 409 not_simulated, nothing written", st == 409 and b["error"]["code"] == "not_simulated" and state() == untouched, (st, b))

bad_bodies = [({**good, "version": "3"}, "a version that is text"), ({**good, "version": True}, "a version that is true"), ({k: v for k, v in good.items() if k != "reason"}, "no reason"),
              ({**good, "reason": "  "}, "a blank reason"), ({**good, "reason": "x" * 2001}, "a reason over the limit"), ({**good, "project": ""}, "no project"), ({**good, "attempt": "a0"}, "attempt a0"),
              ({**good, "attempt": 3}, "an attempt that is not a project's name for one (a1, a2)"), ({**good, "comparison": "better"}, "a comparison that is a sentence"), ({**good, "comparison": {**COMPARISON, "passes": 31}}, "more passes than runs"),
              ({**good, "comparison": {**COMPARISON, "interval": [0.3, 0.1]}}, "an interval the wrong way round"),
              ({**good, "comparison": {**COMPARISON, "extra": 1}}, "a comparison with a key of its own"), ({**good, "comparison": {k: v for k, v in COMPARISON.items() if k != "source"}}, "a comparison with no source"),
              ({**good, "comparison": {**COMPARISON, "passes": -1}}, "negative passes"), ({**good, "comparison": {**COMPARISON, "contacts": 1.5}}, "contacts that are not whole"),
              ({**good, "comparison": {**COMPARISON, "scenes": True}}, "scenes that are a boolean"), ({**good, "comparison": {**COMPARISON, "p_value": 1.5}}, "a p-value over 1"),
              ({**good, "comparison": {**COMPARISON, "p_value": "0.01"}}, "a p-value that is text"), ({**good, "comparison": {**COMPARISON, "interval": [0.1]}}, "an interval of one number"),
              ({**good, "comparison": {**COMPARISON, "interval": [0.1, "x"]}}, "an interval with text in it"), ({**good, "comparison": {**COMPARISON, "set": ""}}, "no set")]
for body, why in bad_bodies:
    st, b = tcall("POST", "/robots/duck-1/promotions", body, T_OP)
    check(f"must fail: a promotion with {why} is 422, current and the table unchanged", st == 422 and state() == untouched, (st, b))
st, b = tcall("POST", "/robots/duck-1/promotions", {**good, "version": 9}, T_OP)
check("must fail: a version that is not there is refused, nothing written", st == 422 and b["error"]["code"] == "profile" and state() == untouched, (st, b))
st, b = tcall("POST", "/robots/duck-1/promotions", {**good, "version": 1}, T_OP)
check("must fail: a version that names the rules has no model to put on: 409 no_model", st == 409 and b["error"]["code"] == "no_model" and state() == untouched, (st, b))

for what, sha, code in (("that is not in the models folder", hashlib.sha256(b"never imported").hexdigest(), "model_missing"),
                        ("whose file is not what its name says", model(b"claimed", content=b"swapped"), "model_checksum"),
                        ("with no record", model(b"no record", record=False), "model_record"),
                        ("recorded for another robot", model(b"other robot", robot="nxt-shooterbot"), "model_mismatch"),
                        ("recorded for another layer", model(b"other layer", layer="locomotion"), "model_mismatch"),
                        ("recorded with another observation layout", model(b"other layout", obs_layout="nav-9-v1"), "model_mismatch"),
                        ("trained on a cruise speed the profile does not have", model(b"other speed", trained_on={"profile_checksum": None, "values": {"locomotion.cruise_mps": 0.5}}), "model_mismatch")):
    v = stored(naming(sha))
    st, b = tcall("POST", "/robots/duck-1/promotions", {**good, "version": v}, T_OP)
    check(f"must fail: a version naming a model {what} is 409 {code}, current and the table unchanged", st == 409 and b["error"]["code"] == code and state()[:2] == untouched[:2], (st, b))

# FR6.4: a `real` variant that names a learned controller is refused at save, import, use and promotion
SHA_REAL = model(b"real model")
base_names = {**v2, "plugins": {**v2["plugins"], "local_controller": f"learned@{SHA_REAL[:8]}"}, "models": {"local_controller": {"sha256": SHA_REAL}}}
for label, prof in (("its real variant names it", naming(SHA_REAL, "real")), ("its base names it and its real variant does not say otherwise", base_names)):
    before = state()
    r1 = tcall("POST", "/robots/duck-1/profile", {"profile": prof})
    r2 = tcall("POST", "/robots/duck-1/profile/import", {"export": {"export": 1, "robot": "duck", "version": 1, "checksum": "sha256:" + "0" * 64, "profile": prof}})
    v = stored(prof)
    r3 = tcall("PUT", "/robots/duck-1/profile/current", {"version": v})
    r4 = tcall("POST", "/robots/duck-1/promotions", {**good, "version": v}, T_OP)
    check(f"must fail (FR6.4): a profile whose {label} is refused at save, import, use and promotion, with the simulator-only reason, current and the table unchanged",
          [r[0] for r in (r1, r2, r3, r4)] == [422] * 4 and all("until the real-robot safety review" in r[1]["error"]["message"] for r in (r1, r2, r3, r4))
          and state() == (before[0], before[1], [*before[2], v]), [r[1] for r in (r1, r2, r3, r4)])

# a version naming a model reaches the robot by a promotion only
SHA_OTHER = model(b"another trained model")
other = stored(naming(SHA_OTHER))
shaped = state()
st, b = tcall("POST", "/robots/duck-1/profile", {"profile": naming(SHA)})
check("must fail: saving a profile that names a learned controller is 409 promotion_required, nothing written", st == 409 and b["error"]["code"] == "promotion_required" and state() == shaped, (st, b))
st, b = tcall("PUT", "/robots/duck-1/profile/current", {"version": 3})
check("must fail: choosing a version that names a model is 409 promotion_required, current unchanged", st == 409 and b["error"]["code"] == "promotion_required" and state() == shaped, (st, b))
st, b = tcall("POST", "/robots/duck-1/profile/import", {"export": {"export": 1, "robot": "duck", "version": 3, "checksum": checksum(naming(SHA)), "profile": naming(SHA)}})
check("must fail: importing one is 409 promotion_required, nothing written", st == 409 and b["error"]["code"] == "promotion_required" and state() == shaped, (st, b))

# the promotion, and going back to the exact version before it
st, b = tcall("POST", "/robots/duck-1/promotions", good, T_OP)
p1 = b.get("promotion", {})
check("a promotion: 201, the record names the model, the robot, the version, the version before, the token's client, the reason, the project, the attempt and the comparison whole",
      st == 201 and {k: p1.get(k) for k in ("kind", "robot", "version", "from_version", "model_sha256", "client", "reason", "project", "attempt", "comparison")}
      == {"kind": "promote", "robot": "duck", "version": 3, "from_version": 2, "model_sha256": SHA, "client": "operator", "reason": good["reason"], "project": "duck-avoidance", "attempt": "a3", "comparison": COMPARISON}, (st, b))
check("... version 3 is current, on disk too", state()[0] == 3 and (FOLDER / "current").read_text().strip() == "3")
st, b = tcall("GET", "/robots/duck-1/promotions")
check("the list: the promotion, and `on` is it", st == 200 and [x["id"] for x in b["promotions"]] == [p1["id"]] and b["on"] == p1, b)
st, b = tcall("POST", "/robots/duck-1/promotions", good, T_OP)
check("must fail: promoting the version that is current is 409 already_current, nothing written", st == 409 and b["error"]["code"] == "already_current" and rows() == 1, (st, b))
st, b = tcall("PUT", "/robots/duck-1/profile/current", {"version": other})
check("must fail: another model than the one on the robot is refused while it is on: promotion_required", st == 409 and b["error"]["code"] == "promotion_required" and state()[0] == 3, (st, b))
st, b = tcall("POST", "/robots/duck-1/promotions", {**good, "version": other, "attempt": "a4"}, T_OP)
p2 = b.get("promotion", {})
listed = tcall("GET", "/robots/duck-1/promotions")[1]
check("a second model over the first: promoted from version 3 (the one before it); newest first, and `on` is the second",
      st == 201 and p2["from_version"] == 3 and p2["model_sha256"] == SHA_OTHER and listed["on"]["id"] == p2["id"] and [x["id"] for x in listed["promotions"]] == [p2["id"], p1["id"]], (st, b))
st, b = tcall("POST", "/robots/duck-1/promotions/back", {"reason": "the second made it hesitate"}, headers={"X-Client": "someone"})
back1 = b.get("promotion", {})
check("going back needs no approver token and names the caller: version 3, the one before the second model, is current, and the record says back, the model of version 3, who and why",
      st == 201 and back1["kind"] == "back" and back1["version"] == 3 and back1["from_version"] == other and back1["model_sha256"] == SHA and back1["client"] == "someone" and back1["reason"] == "the second made it hesitate"
      and back1["project"] is None and back1["comparison"] is None and state()[0] == 3, (st, b))
check("... and the first model is the one on the robot now", tcall("GET", "/robots/duck-1/promotions")[1]["on"]["id"] == p1["id"])
st, b = tcall("POST", "/robots/duck-1/promotions/back", {"reason": "the first too"}, T_PLAIN)
back2 = b.get("promotion", {})
check("going back again: the exact version the robot had before any model (2), by a plain token named in the record, and no model is on it",
      st == 201 and back2["version"] == 2 and back2["from_version"] == 3 and back2["model_sha256"] is None and back2["client"] == "plain" and state()[0] == 2
      and tcall("GET", "/robots/duck-1/promotions")[1]["on"] is None, (st, b))
st, b = tcall("POST", "/robots/duck-1/promotions/back", {"reason": "once more"})
check("must fail: going back with no model on the robot is 409 nothing_promoted, current and the table unchanged", st == 409 and b["error"]["code"] == "nothing_promoted" and state()[0] == 2 and rows() == 4, (st, b))
st, b = tcall("POST", "/robots/duck-1/promotions/back", {})
check("must fail: going back with no reason is 422", st == 422 and rows() == 4, (st, b))

# the same model put on twice, the second time with another option: each going back is one step, and none leads back to itself
twice = naming(SHA)
twice["variants"]["sim"]["models"]["local_controller"]["options"]["lateral"] = True
again = stored(twice)
tcall("POST", "/robots/duck-1/promotions", good, T_OP)
tcall("POST", "/robots/duck-1/promotions", {**good, "version": again}, T_OP)
steps = [(tcall("POST", "/robots/duck-1/promotions/back", {"reason": "a step back"})[0], state()[0]) for _ in range(2)]
check("the same model promoted twice with other options: back to the first of the two, then to the version before both", steps == [(201, good["version"]), (201, 2)], (again, steps))

listed = tcall("GET", "/robots/duck-1/promotions")[1]
check("the list names the stored versions a promotion can choose from, newest first, and the current one", {"version": good["version"], "model_sha256": SHA} in listed["models"]
      and [m["version"] for m in listed["models"]] == sorted((m["version"] for m in listed["models"]), reverse=True) and not {1, 2} & {m["version"] for m in listed["models"]} and listed["current"] == 2, listed["models"])

# a version that names the rules, made current while a model is on the robot, is a going back too
tcall("POST", "/robots/duck-1/promotions", good, T_OP)
st, b = tcall("PUT", "/robots/duck-1/profile/current", {"version": 2}, headers={"X-Client": "page"})
last = tcall("GET", "/robots/duck-1/promotions")[1]
check("choosing the rules' version while a model is on is allowed, and recorded as a going back by the caller", st == 200 and state()[0] == 2 and last["promotions"][0]["kind"] == "back"
      and last["promotions"][0]["client"] == "page" and last["promotions"][0]["version"] == 2 and last["promotions"][0]["from_version"] == 3 and last["on"] is None, (st, b))
n_before = rows()
st, b = tcall("PUT", "/robots/duck-1/profile/current", {"version": 1})
check("choosing a version of the rules with no model on the robot records nothing", st == 200 and rows() == n_before and state()[0] == 1, (st, b, state()))
tcall("PUT", "/robots/duck-1/profile/current", {"version": 2})
tcall("POST", "/robots/duck-1/promotions", good, T_OP)
v_rules = copy.deepcopy(v2)
v_rules["locomotion"]["cruise_mps"] = 0.2
st, b = tcall("POST", "/robots/duck-1/profile", {"profile": v_rules})
last = tcall("GET", "/robots/duck-1/promotions")[1]
check("saving a profile of the rules while a model is on takes it off, recorded as a going back", st == 201 and last["on"] is None and last["promotions"][0]["kind"] == "back"
      and last["promotions"][0]["version"] == b["saved"]["version"], (st, b))

# a row that cannot be written leaves the earlier version current
tcall("PUT", "/robots/duck-1/profile/current", {"version": 2})
n_rows = rows()
_record = mc.promotions.record


def _fails(*a, **k):
    raise OSError("disk full")


mc.promotions.record = _fails
st, b = tcall("POST", "/robots/duck-1/promotions", good, T_OP)
check("must fail: a promotion whose row cannot be written leaves version 2 current, on disk too, and no row", st == 500 and state()[0] == 2 and (FOLDER / "current").read_text().strip() == "2" and rows() == n_rows, (st, b))
mc.promotions.record = _record
tcall("POST", "/robots/duck-1/promotions", good, T_OP)
n_rows = rows()
mc.promotions.record = _fails
st, b = tcall("POST", "/robots/duck-1/promotions/back", {"reason": "x"})
check("must fail: a going back whose row cannot be written leaves the model's version current", st == 500 and state()[0] == 3 and rows() == n_rows, (st, b))
st, b = tcall("PUT", "/robots/duck-1/profile/current", {"version": 2})
check("must fail: ... and so does a choice of the rules' version that would take the model off", st == 500 and state()[0] == 3 and rows() == n_rows, (st, b))
mc.promotions.record = _record
tcall("POST", "/robots/duck-1/promotions/back", {"reason": "tidy"})

# the table is append-only
for sql in ("UPDATE promotions SET reason = 'changed'", "DELETE FROM promotions"):
    try:
        mc.store.execute(sql)
        refused = False
    except Exception as exc:
        refused = "append-only" in str(exc)
    check(f"must fail: {sql.split()[0]} on promotions is refused by the table", refused)

srv.shutdown()
srv.server_close()
mc.close()
finish("test_profile_api")

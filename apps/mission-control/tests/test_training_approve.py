"""The operator's go for a training job (RFC-0057 section 4, step 5): `POST /training-requests/{id}/approve {action}` makes the approval token (learning.approval) from the
request's trainer, commit, caps and window, with the installation's `approval_key_file`, returns it once, and appends a ledger event that names the nonce and never the token.
A manual trainer has no adapter and no approval; a `no-real` scoped token cannot approve; no MCP tool reaches the route. Nothing here starts a trainer service.
Run: cd apps/mission-control && uv run python tests/test_training_approve.py"""

import atexit
import copy
import json
import os
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

from common import Clock, check, finish, installation_file, make_mc, run_for

from learning import approval, job as J
from mission_control import api as _api
from mission_control.api import serve
from mission_control.mcp_server import ALLOWED
from runfile import installation

tmp = Path(tempfile.mkdtemp(prefix="mc-approve-", dir=os.environ.get("TMPDIR")))
atexit.register(shutil.rmtree, tmp, True)
KEY = "approval-test-key-not-a-secret"
kf = tmp / "approval.key"
kf.write_text(KEY + "\n")
os.chmod(kf, 0o600)
TRAINERS = [{"name": "laptop", "kind": "local", "accelerator": "cuda", "memory_gb": 16, "run_as": "outpost-train", "python": "/usr/bin/python3"},
            {"name": "colab", "kind": "manual", "accelerator": "cuda", "memory_gb": 16},
            {"name": "dgx", "kind": "ssh", "accelerator": "cuda", "memory_gb": 64, "host": "dgx.example.test", "user": "robotics", "key_file": "/k/dgx.key", "known_hosts": "/k/dgx.hosts"}]
JOB = {"job": 1, "kind": "policy", "trainer": "laptop",
       "recipe": {"repo": "https://example.test/microduck-nav", "commit": "a" * 40, "entry": "train", "environment": {"lock_sha256": "b" * 64}},
       "checkpoint_interval": 50, "seed": 7, "max_runtime": "210m", "out_dir": "logs/out", "attempt": 1,
       "requirements": {"accelerator": "cuda", "memory_gb": 8, "ends_before": "2026-12-27T23:20:00Z", "gpu_hours_cap": 3, "usd_cap": 5}}


def job_doc(trainer="laptop", attempt=1):
    d = copy.deepcopy(JOB)
    d.update(trainer=trainer, attempt=attempt)
    if trainer == "colab":
        d["requirements"].pop("usd_cap")       # nothing observes what a hand-carried run costs
    return d


ipath = installation_file(tmp / "installation.json", {}, trainers=TRAINERS, approval_key_file=str(kf))
os.environ[installation.ENV] = str(ipath)
clock = Clock()
mc = make_mc(clock)
_, T_PLANNER = mc.tokens.create("planner", "no-real")
_, T_FULL = mc.tokens.create_approver("operator")      # the go needs the approver scope, which only the host can grant
_, T_PLAIN = mc.tokens.create("plain")
srv = serve(mc, "127.0.0.1", 0, require_tokens=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}/api/v1"
run_for(mc, clock, 0.2)


def call(method, path, body=None, token=T_FULL):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def code(b):
    return b.get("error", {}).get("code")


def make(trainer="laptop", attempt=1):
    return call("POST", "/training-requests", {"job": job_doc(trainer, attempt)})[1]["request"]


req = make()
rid, jid = req["id"], req["job_id"]
check("a local request offers `submit` as the go it can be given, and a manual one offers none", req["approve"] == ["submit"] and make("colab")["approve"] == [], (req.get("approve")))

st, b = call("POST", f"/training-requests/{rid}/approve", {"action": "submit"})
tok = b.get("token", "")
claims = approval.parse(tok)[0] if tok else {}
check("approve submit: 200, a token, its nonce and expiry; the claims are the request's job, trainer, commit, caps and window, and the action",
      st == 200 and claims == {"job_id": jid, "trainer": "laptop", "commit": "a" * 40, "usd_cap": 5, "gpu_hours_cap": 3, "ends_before": "2026-12-27T23:20:00Z", "action": "submit",
                               "nonce": b["nonce"], "expires_at": b["expires_at"]}, (st, b))
check("... the token verifies with the installation's key against the job it was asked for, and not for another action",
      approval.verify(KEY, tok, job_id=jid, trainer="laptop", commit="a" * 40, action="submit", usd_cap=5, gpu_hours_cap=3, ends_before="2026-12-27T23:20:00Z", now=clock())["nonce"] == b["nonce"]
      and J.Job.from_doc(job_doc()).id == jid)
r = b["request"]
check("... the go is a ledger event: requested -> window_given, by the operator, naming the nonce, and the token is nowhere in the ledger",
      r["state"] == "window_given" and r["events"][-1]["from_state"] == "requested" and r["events"][-1]["to_state"] == "window_given" and b["nonce"] in r["events"][-1]["note"]
      and tok not in json.dumps(call("GET", "/training-requests")[1]) and tok not in json.dumps(mc.store.all("SELECT * FROM training_events")), r["events"][-1])
st, b2 = call("POST", f"/training-requests/{rid}/approve", {"action": "submit"})
check("a lost or expired token must not strand the request: another submit go in window_given is 200, a new token (a new nonce), the state kept",
      st == 200 and b2["nonce"] != b["nonce"] and b2["request"]["state"] == "window_given" and b2["request"]["events"][-1]["from_state"] == "window_given"
      and b2["request"]["approve"] == ["submit", "cancel"], (st, b2))
st, b = call("POST", f"/training-requests/{rid}/approve", {"action": "cancel"})
ctok = b.get("token", "")
check("a cancel go for a live request: 200, a token for `cancel`, an event that keeps the state and names the action and nonce",
      st == 200 and approval.parse(ctok)[0]["action"] == "cancel" and b["request"]["state"] == "window_given" and "cancel" in b["request"]["events"][-1]["note"]
      and b["nonce"] in b["request"]["events"][-1]["note"] and ctok not in json.dumps(b["request"]["events"]), (st, b))
st, b = call("POST", f"/training-requests/{rid}/approve", {"action": "fetch"})
check("a fetch go before the run ended: 409 illegal_action", st == 409 and code(b) == "illegal_action", (st, b))
for to in ("up", "running", "stopped_with_checkpoint"):
    call("POST", f"/training-requests/{rid}/state", {"state": to})
st, b = call("POST", f"/training-requests/{rid}/approve", {"action": "fetch"})
check("a fetch go for a request that ended with a result: 200, a token for `fetch`", st == 200 and approval.parse(b["token"])[0]["action"] == "fetch", (st, b))
st, b = call("POST", f"/training-requests/{rid}/approve", {"action": "cancel"})
check("a cancel go for one that ended: 409", st == 409 and code(b) == "illegal_action", (st, b))

for body, want, why in (({}, 422, "no action"), ({"action": "delete"}, 422, "an unknown action"), ({"action": "submit", "ttl_s": 0}, 422, "a ttl of 0"), ({"action": "submit", "ttl_s": 99999}, 422, "a ttl over an hour")):
    st, b = call("POST", f"/training-requests/{make(attempt=50 + len(why))['id']}/approve", body)
    check(f"approve with {why}: {want}", st == want, (st, b))
st, b = call("POST", f"/training-requests/{make(attempt=70)['id']}/approve", {"action": "submit", "ttl_s": 60})
check("a ttl of 60 seconds is honoured", st == 200 and b["expires_at"] == int(clock()) + 60, (st, b))

man = make("colab")
st, b = call("POST", f"/training-requests/{man['id']}/approve", {"action": "submit"})
check("a manual trainer: 409 no_adapter, no token, no event", st == 409 and code(b) == "no_adapter" and "token" not in b
      and len(next(q for q in call("GET", "/training-requests")[1]["requests"] if q["id"] == man["id"])["events"]) == 1, (st, b))
st, b = call("POST", "/training-requests/9999/approve", {"action": "submit"})
check("a request that is not there: 404", st == 404, (st, b))

fresh = make(attempt=80)
st, b = call("POST", f"/training-requests/{fresh['id']}/approve", {"action": "submit"}, token=T_PLANNER)
check("a token with the scope no-real cannot approve: 403 scope_forbids_approval, nothing minted, the request unchanged", st == 403 and code(b) == "scope_forbids_approval" and "token" not in b
      and next(q for q in call("GET", "/training-requests")[1]["requests"] if q["id"] == fresh["id"])["state"] == "requested", (st, b))
st, b = call("POST", f"/training-requests/{fresh['id']}/approve", {"action": "submit"}, token=None)
check("with tokens required, a call with none is 401", st == 401, (st, b))

os.environ[installation.ENV] = str(installation_file(tmp / "nokey.json", {}, trainers=TRAINERS))
st, b = call("POST", f"/training-requests/{fresh['id']}/approve", {"action": "submit"})
check("an installation with no approval_key_file: 409 no_approval_key, the request still `requested`", st == 409 and code(b) == "no_approval_key"
      and next(q for q in call("GET", "/training-requests")[1]["requests"] if q["id"] == fresh["id"])["state"] == "requested", (st, b))
os.chmod(kf, 0o644)
os.environ[installation.ENV] = str(ipath)
st, b = call("POST", f"/training-requests/{fresh['id']}/approve", {"action": "submit"})
check("a key file others can read: 409 approval_key_unreadable, and the message holds no key", st == 409 and code(b) == "approval_key_unreadable" and KEY not in json.dumps(b), (st, b))
os.chmod(kf, 0o600)

# M4: what is approved is stored, shown, and checked again at the press
stored = next(q for q in call("GET", "/training-requests")[1]["requests"] if q["id"] == rid)
check("the validated job is stored with the request and served as `job` (the raw column is not): repo, entry, args, inputs, out_dir", stored["job"] == J.Job.from_doc(job_doc()).to_doc()
      and "job_json" not in stored and stored["job"]["recipe"]["repo"] == "https://example.test/microduck-nav" and stored["job"]["out_dir"] == "logs/out", stored.get("job"))
old = make(attempt=60)
mc.store.execute("UPDATE training_requests SET job_json = NULL WHERE id = ?", (old["id"],))
view_old = next(q for q in call("GET", "/training-requests")[1]["requests"] if q["id"] == old["id"])
check("a request with no stored job (made before this build) offers no go and says why", view_old["job"] is None and view_old["approve"] == [] and view_old["needs_job"] is True, view_old)
st, b = call("POST", f"/training-requests/{old['id']}/approve", {"action": "submit"})
check("... and cannot be approved: 409 no_stored_job, saying to record the job again", st == 409 and code(b) == "no_stored_job" and "again" in b["error"]["message"] and "token" not in b, (st, b))
st, b = call("POST", "/training-requests", {"job": job_doc(attempt=60)})
check("recording the same job again fills the stored job in (the same request, not a second one), and it can be approved", st == 200 and b["created"] is False and b["request"]["id"] == old["id"]
      and b["request"]["job"] is not None and b["request"]["approve"] == ["submit"] and call("POST", f"/training-requests/{old['id']}/approve", {"action": "submit"})[0] == 200, (st, b))
bad = make(attempt=61)
other = json.dumps(J.Job.from_doc(job_doc(attempt=99)).to_doc(), sort_keys=True, separators=(",", ":"))
mc.store.execute("UPDATE training_requests SET job_json = ? WHERE id = ?", (other, bad["id"]))
st, b = call("POST", f"/training-requests/{bad['id']}/approve", {"action": "submit"})
check("a stored job whose id is not the request's job id: 409 stored_job_differs, nothing minted, the state unchanged", st == 409 and code(b) == "stored_job_differs" and "token" not in b
      and next(q for q in call("GET", "/training-requests")[1]["requests"] if q["id"] == bad["id"])["state"] == "requested", (st, b))

# H1: with tokens not required, the go still needs a Mission Control token (not no-real), JSON, and the page's own origin
srv2 = serve(mc, "127.0.0.1", 0)
threading.Thread(target=srv2.serve_forever, daemon=True).start()
BASE_TOKENS_OFF = f"http://127.0.0.1:{srv2.server_address[1]}/api/v1"
BASE2 = f"http://127.0.0.1:{srv2.server_address[1]}/api/v1"


def call2(path, body, token=None, ctype="application/json", origin=None):
    h = {"Content-Type": ctype, **({"Authorization": f"Bearer {token}"} if token else {}), **({"Origin": origin} if origin else {})}
    req = urllib.request.Request(BASE2 + path, data=json.dumps(body).encode(), method="POST", headers=h)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


loose = make(attempt=90)
path = f"/training-requests/{loose['id']}/approve"
state_of = lambda: next(q for q in call("GET", "/training-requests")[1]["requests"] if q["id"] == loose["id"])      # noqa: E731
st, b = call2(path, {"action": "submit"})
check("tokens not required: a call with no token still gets no go: 401, nothing minted, the request unchanged", st == 401 and "token" not in b and state_of()["state"] == "requested", (st, b))
st, b = call2(path, {"action": "submit"}, token="mc_notatoken")
check("... nor a token that is not Mission Control's", st == 401 and "token" not in b, (st, b))
st, b = call2(path, {"action": "submit"}, token=T_PLANNER)
check("... nor a no-real token", st == 403 and code(b) == "scope_forbids_approval", (st, b))
st, b = call2(path, {"action": "submit"}, token=T_FULL, ctype="text/plain")
check("a body that says text/plain (what a cross-site form sends) is 415, nothing minted", st == 415 and code(b) == "unsupported_media_type" and state_of()["state"] == "requested", (st, b))
st, b = call2(path, {"action": "submit"}, token=T_FULL, origin="http://evil.example")
check("a request from another site's page (Origin that is not this server's Host) is 403 cross_site, nothing minted", st == 403 and code(b) == "cross_site" and state_of()["state"] == "requested", (st, b))
st, b = call2(path, {"action": "submit"}, token=T_FULL, origin=f"http://127.0.0.1:{srv2.server_address[1]}")
check("the page's own origin with a token and JSON: 200, the go", st == 200 and b["token"].startswith("ap1.") and state_of()["state"] == "window_given", (st, b))

# H2 (RFC-0059 section 6.5): behind the Observatory's /control/ the Host is the forwarder's, so the browser's own is X-Forwarded-Host, set by the mount
import http.client      # noqa: E402


def call3(headers, token=None, host=None):
    """A POST of the go with exactly these headers (a header may be given twice as a list of values)."""
    c = http.client.HTTPConnection("127.0.0.1", srv2.server_address[1], timeout=15)
    c.putrequest("POST", f"/api/v1{path}", skip_host=host is not None)
    if host is not None:
        c.putheader("Host", host)
    for k, v in {"Content-Type": "application/json", **({"Authorization": f"Bearer {token or T_FULL}"}), **headers}.items():
        for one in v if isinstance(v, list) else [v]:
            c.putheader(k, one)
    body = json.dumps({"action": "submit"}).encode()
    c.putheader("Content-Length", str(len(body)))
    c.endheaders(body)
    r = c.getresponse()
    out = r.status, json.loads(r.read())
    c.close()
    return out


own = f"127.0.0.1:{srv2.server_address[1]}"
st, b = call3({"Origin": "http://lab.example:8070", "X-Forwarded-Host": "lab.example:8070"})
check("through the mount: an Origin that is the forwarded Host is 200, though Mission Control's own Host is another", st == 200 and b["token"].startswith("ap1."), (st, b))
st, b = call3({"Origin": "http://evil.example", "X-Forwarded-Host": "lab.example:8070"})
check("... a foreign Origin against the forwarded Host is 403 cross_site", st == 403 and code(b) == "cross_site", (st, b))
st, b = call3({"Origin": f"http://{own}", "X-Forwarded-Host": "lab.example:8070"})
check("... the forwarded Host decides when there is one: an Origin equal to Mission Control's own Host is then 403", st == 403 and code(b) == "cross_site", (st, b))
st, b = call3({"Origin": "http://lab.example:8070", "X-Forwarded-Host": ["lab.example:8070", "lab.example:8070"]})
check("... a doubled X-Forwarded-Host is 400, nothing minted", st == 400 and code(b) == "bad_forwarded_host" and state_of()["state"] == "window_given", (st, b))
st, b = call3({"Origin": "http://lab.example:8070", "X-Forwarded-Host": "lab.example:8070", "Sec-Fetch-Site": "cross-site"})
check("... Sec-Fetch-Site cross-site is still 403, a matching Origin or not", st == 403 and code(b) == "cross_site", (st, b))
st, b = call3({"Origin": "http://lab.example:8070", "Sec-Fetch-Site": "same-origin"})
check("with no X-Forwarded-Host the Host is compared, as before (here an Origin that is not it: 403)", st == 403 and code(b) == "cross_site", (st, b))
st, b = call3({"Origin": "http://lab.example:8070"}, host="lab.example:8070")
check("... and one that is: 200", st == 200, (st, b))
st, b = call3({})
check("no Origin at all (a script) is still 200", st == 200, (st, b))

# B1 (the demo h1_bypass.py): with tokens off, an anonymous POST /tokens makes a token; that token must not approve
def anon_token(base, scope=None):
    req = urllib.request.Request(base + "/tokens", data=json.dumps({"client": "mallory", **({"scope": scope} if scope else {})}).encode(), method="POST", headers={"Content-Type": "application/json", "X-Client": "mallory"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


st, b = anon_token(BASE_TOKENS_OFF)
mallory = b["token"]["token"] if st == 201 else None
check("tokens off: an anonymous POST /tokens still makes a plain token (the demo's first step)", st == 201 and mallory.startswith("mc_"), (st, b))
n_events = len(state_of()["events"])
st, b = call2(path, {"action": "submit"}, token=mallory)
check("... and that token cannot give the go: 403 approver_required, nothing minted, the request unchanged", st == 403 and code(b) == "approver_required" and "token" not in b and len(state_of()["events"]) == n_events, (st, b))
check("... nor can the operator's plain token", call2(path, {"action": "submit"}, token=T_PLAIN)[0] == 403)
for scope in ("approver", "approver-x"):
    st, b = anon_token(BASE_TOKENS_OFF, scope)
    check(f"POST /tokens asking for scope {scope!r}, tokens off, anonymous: refused (never granted over HTTP)", st in (403, 422) and "token" not in b.get("token", {}) , (st, b))
st, b = call("POST", "/tokens", {"client": "operator", "scope": "approver"}, token=T_FULL)
check("tokens on, by an approver token itself: POST /tokens with scope approver is 403 scope_not_grantable", st == 403 and code(b) == "scope_not_grantable", (st, b))
st, b = call("POST", "/tokens", {"client": "operator"}, token=T_FULL)
check("... and an approver token cannot widen into a plain one over HTTP either (scope_widening)", st == 403, (st, b))
st, b = call("POST", f"/training-requests/{fresh['id']}/approve", {"action": "submit"}, token=T_PLAIN)
check("tokens on: a plain token is 403 approver_required", st == 403 and code(b) == "approver_required", (st, b))

# the host CLI grants it: a token written to a file of mode 0600, never overwriting, or printed once
import contextlib
import io
from mission_control import cli as _cli
from mission_control.store import Store as _Store
state_dir = tmp / "cli-state"
state_dir.mkdir()
out_file = tmp / "approver.token"


def run_cli(*argv):
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        rc = _cli.main(list(argv))
    return rc, o.getvalue(), e.getvalue()


rc, o, e = run_cli("token", "create", "--client", "operator", "--approver", "--out", str(out_file), "--state", str(state_dir))
written = out_file.read_text().strip() if out_file.exists() else ""
check("mission-control token create --approver --out FILE: the token is in a file of mode 0600 and is not printed", rc == 0 and written.startswith("mc_") and oct(out_file.stat().st_mode & 0o777) == "0o600"
      and written not in o and written not in e, (rc, o, e))
s2 = _Store(state_dir / "mission-control.sqlite")
check("... and the store knows it as scope approver", s2.one("SELECT scope FROM tokens WHERE client = 'operator'")["scope"] == "approver")
s2.close()
rc, o, e = run_cli("token", "create", "--client", "operator", "--approver", "--out", str(out_file), "--state", str(state_dir))
check("... a second create to the same file does not overwrite it", rc != 0 and out_file.read_text().strip() == written, (rc, o, e))
from mission_control import auth as _auth
from mission_control.errors import ApiError as _ApiError


def _store_fails(self, client):
    raise _ApiError(500, "disk", "the store could not be written")


_real = _auth.Tokens.create_approver
_auth.Tokens.create_approver = _store_fails
broken_file = tmp / "broken.token"
try:
    rc, o, e = run_cli("token", "create", "--client", "x", "--approver", "--out", str(broken_file), "--state", str(state_dir))
except Exception as exc:       # noqa: BLE001  (the file is what is asked)
    rc = f"raised {type(exc).__name__}"
_auth.Tokens.create_approver = _real
check("--out: a store write that fails leaves no empty file behind (and the next try can use the name)", rc != 0 and not broken_file.exists(), (rc, broken_file.exists()))
rc, o, e = run_cli("token", "create", "--client", "x", "--approver", "--out", str(broken_file), "--state", str(state_dir))
check("... the same name works once the store does", rc == 0 and broken_file.read_text().startswith("mc_"), (rc, e))
rc, o, e = run_cli("token", "create", "--client", "again", "--approver", "--state", str(state_dir))
check("with no --out the token is printed once", rc == 0 and "mc_" in o, (rc, o))
rc, o, e = run_cli("token", "create", "--client", "x", "--approver", "--scope", "no-real", "--state", str(state_dir))
check("an approver token with another scope is refused (one scope per token)", rc != 0, (rc, o, e))

srv2.shutdown()
srv2.server_close()

check("the route is the only new one, and no MCP tool may call it", sorted((rt.method, rt.pattern) for rt in _api.ROUTES if "approve" in rt.pattern) == [("POST", "/training-requests/{id}/approve")]
      and not any("approve" in rx.pattern or "training" in rx.pattern for m, rx in ALLOWED))
srv.shutdown()
srv.server_close()
mc.close()
finish("TRAINING APPROVE")

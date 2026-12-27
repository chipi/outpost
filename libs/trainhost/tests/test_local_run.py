"""The `local` adapter (RFC-0057 step 5): a fake recipe, a git repository of two small Python files, run as a subprocess with a clean environment; done, then fetch, then
a result bundle that libs/learning accepts; the smoke gate passing and failing (no training starts on a fail); the window; max_runtime; cancel; one job at a time;
the trainers and their check. No GPU, no network, no real trainer.
Run: cd libs/trainhost && uv run python tests/test_local_run.py"""

import hashlib
import json
import os
import sys
import time

from helpers import CLOCK, KEY, SECRET_NAME, SECRET_VALUE, Checks, Lab, code
from learning import approval, bundle, result as R

check = Checks("LOCAL RUN")
os.environ[SECRET_NAME] = SECRET_VALUE       # the parent holds a secret; the recipe must not see it
lab = Lab("trainhost-local-")
OUT = lambda jid: lab.work / jid / "src" / "out"      # noqa: E731


def run(spec=None, **over):
    job, folder = lab.bundle(spec, **over)
    st, b = lab.submit(job, folder)
    assert st == 202, (st, b)
    return job, lab.wait(job.id)


# trainers and check --------------------------------------------------------------------------------------------------------------------------
st, b = lab.call("GET", "/trainers")
rows = {t["name"]: t for t in b["trainers"]}
check("GET /trainers: each entry with its capabilities, its owner text and its last check (none yet)", st == 200 and set(rows) == {"this-laptop", "friend-colab", "rented-a100"}
      and rows["this-laptop"]["kind"] == "local" and rows["this-laptop"]["accelerator"] == "none" and rows["this-laptop"]["memory_gb"] == 16
      and rows["this-laptop"]["owner"] == "the operator" and rows["this-laptop"]["last_check"] is None and rows["friend-colab"]["owner"] == "a-friend", b)
st, b = lab.call("POST", "/check", {"trainer": "this-laptop"})
check("check of a local entry: reachable (its work folder and python exist)", st == 200 and b["status"] == "reachable", b)
st, b = lab.call("POST", "/check", {"trainer": "friend-colab"})
check("check of a manual entry: not checked, hand-carried", b["status"] == "not checked" and "hand-carried" in b["detail"], b)
st, b = lab.call("POST", "/check", {"trainer": "rented-a100"})
check("check of an ssh entry: not checked (the adapter is not built)", b["status"] == "not checked" and "not built" in b["detail"], b)
check("check of an entry that is not there: 404 no_such_trainer", lab.call("POST", "/check", {"trainer": "nope"})[0] == 404)
rows = {t["name"]: t for t in lab.call("GET", "/trainers")[1]["trainers"]}
check("the last check is kept and shown by /trainers", rows["this-laptop"]["last_check"]["status"] == "reachable" and rows["this-laptop"]["last_check"]["at"] > 0, rows["this-laptop"])
broken = Lab("trainhost-broken-", python="/nonexistent/python3")
st, b = broken.call("POST", "/check", {"trainer": "this-laptop"})
check("check of a local entry whose python is gone: unreachable, saying which", b["status"] == "unreachable" and "python" in b["detail"], b)
broken.stop()

# a run, done, fetched --------------------------------------------------------------------------------------------------------------------------
job, end = run()
check("a fake recipe that writes model_N.onnx and curves.json: done", end["state"] == "done" and end["late"] is False, end)
check("... it walked the states in order", [h["state"] for h in end["history"]] == ["requested", "window_given", "up", "running", "done"], end["history"])
env = json.loads((OUT(job.id) / "env.json").read_text())
check("the recipe's environment is clean: PATH, HOME, USER and LOGNAME and nothing else (the parent's secret is not there)", SECRET_NAME not in env and set(env) <= {"PATH", "HOME", "LC_CTYPE", "USER", "LOGNAME"}
      and {"PATH", "HOME"} <= set(env), env)
home = (OUT(job.id) / "home.txt").read_text()
check("the recipe's HOME is a fresh folder inside the job's, never the operator's real home (which holds the import, approval and ssh keys)",
      home == str(lab.work / job.id / "home") and home != os.path.expanduser("~") and os.path.isdir(home) and not os.listdir(home), home)
check("the recipe ran in a working folder under the entry's work folder (not under the state), on a checkout of the commit", (OUT(job.id) / "cwd.txt").read_text().startswith(str(lab.work / job.id)), (OUT(job.id) / "cwd.txt").read_text())
st, b = lab.call("GET", f"/jobs/{job.id}/logs")
check("logs: what the recipe printed, from the start, and where to ask next", st == 200 and "done" in b["text"] and b["next"] == b["size"] and b["since"] == 0, b)
st, c = lab.call("GET", f"/jobs/{job.id}/logs?since={b['next']}")
check("logs since the end: nothing more", c["text"] == "" and c["next"] == b["next"], c)
check("logs since 3: the same text from byte 3", lab.call("GET", f"/jobs/{job.id}/logs?since=3")[1]["text"] == b["text"][3:])
check("logs with a bad since: 400", lab.call("GET", f"/jobs/{job.id}/logs?since=-1")[0] == 400 and lab.call("GET", f"/jobs/{job.id}/logs?since=x")[0] == 400)
check("an unknown job: 404 no_such_job", lab.call("GET", "/jobs/" + "0" * 64)[0] == 404 and lab.call("GET", "/jobs/../etc")[0] in (400, 404))

st, f = lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": lab.approve(job, "fetch")})
check("fetch: a result bundle in <state>/train/<id>/result, with its sha256 and the model's", st == 200 and f["state"] == "done" and len(f["bundle_sha256"]) == 64
      and f["bundle"] == str(lab.svc.root / job.id / "result"), (st, f))
folder = lab.svc.root / job.id / "result"
verified = bundle.verify(folder, "result")
info = R.check_result(folder, verified.manifest["files"], job_id=job.id)
check("... libs/learning's check_result accepts it, for this job, with the highest model_N renamed to its own sha256",
      verified.sha256 == f["bundle_sha256"] and info["job_id"] == job.id and info["state"] == "done" and info["model_sha256"] == f["model_sha256"]
      and info["model_sha256"] == hashlib.sha256(b"model one, seed 7").hexdigest() and sorted(verified.manifest["files"]) ==
      sorted([f"{info['model_sha256']}.onnx", f"{info['model_sha256']}.onnx.json", "curves.json", "job.json", "result.json"]), (info, sorted(verified.manifest["files"])))
res = json.loads((folder / "result.json").read_text())
check("result.json: the state, late, the trainer, the recipe as submitted, the lock, the host's reported hardware",
      res["state"] == "done" and res["late"] is False and res["trainer"] == {"name": "this-laptop", "kind": "local", "owner": "the operator"}
      and res["recipe"]["commit"] == lab.commit and res["lock_sha256"] == lab.lock and isinstance(res["reported_hardware"], str) and res["reported_hardware"], res)
check("the reported hardware names no python: the service's own is not the one that trained", "python" not in res["reported_hardware"], res["reported_hardware"])
check("the service wrote nothing under models/ and nothing under training/ (the import is the operator's, with the key)",
      not (lab.tmp / "data" / "models").exists() and not (lab.tmp / "data" / "training").exists())
st, f2 = lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": lab.approve(job, "fetch")})
check("fetch again with a new approval: the same bundle", st == 200 and f2["bundle_sha256"] == f["bundle_sha256"], f2)

# the smoke gate --------------------------------------------------------------------------------------------------------------------------------

def with_smoke(mode, **kw):
    spec = lab.spec(gates=["smoke"], smoke_runtime="10s", extra=["--mode", "ok", "--smoke", mode], **kw)
    spec["recipe"]["smoke_entry"] = "smoke.py"
    return run(spec)


job, end = with_smoke("pass")
check("a job with the smoke gate: the smoke ran first, passed, then the training ran: done", end["state"] == "done" and end["smoke"]["passed"] is True
      and (OUT(job.id) / "trained.marker").exists() and (OUT(job.id) / "smoke.json").exists(), end)
job, end = with_smoke("fail")
check("a smoke that fails (exit 1): the job is failed, saying the smoke did, and NO training started", end["state"] == "failed" and end["smoke"]["passed"] is False
      and "smoke" in end["reason"] and not (OUT(job.id) / "trained.marker").exists(), end)
job, end = with_smoke("nojson")
check("a smoke that exits 0 and writes no smoke.json: not a pass; no training", end["state"] == "failed" and not (OUT(job.id) / "trained.marker").exists() and "smoke.json" in end["reason"], end)
job, end = with_smoke("badjson")
check("a smoke.json that is not JSON: not a pass; no training", end["state"] == "failed" and not (OUT(job.id) / "trained.marker").exists(), end)
job, end = with_smoke("hang")
check("a smoke that runs past smoke_runtime is killed: failed, no training", end["state"] == "failed" and "smoke_runtime" in end["reason"] and not (OUT(job.id) / "trained.marker").exists(), end)
check("the service read the smoke's exit code and smoke.json, never the log: the log's own `SMOKE FAIL` line is not what failed it",
      "SMOKE FAIL" in lab.call("GET", f"/jobs/{with_smoke('fail')[0].id}/logs")[1]["text"])

# late: a result that ends after the job's own ends_before is labelled late, on the clock the window is judged by
early = Lab("trainhost-late-", clock=1_577_836_800)          # 2020-01-01T00:00:00Z: the window is judged there, and the run ends years after it
j, fo = early.bundle(early.spec(requirements={"ends_before": "2020-01-01T00:30:00Z"}, max_runtime="20m"))
st, b = early.submit(j, fo)
end = early.wait(j.id)
check("a job whose own ends_before passed by the time it ended: done and late", st == 202 and end["state"] == "done" and end["late"] is True, (st, end))
early.call("POST", f"/jobs/{j.id}/fetch", {"approval": early.approve(j, "fetch", now=1_577_836_800)})
check("... and the result says late: true", json.loads((early.svc.root / j.id / "result" / "result.json").read_text())["late"] is True)
early.stop()

# the window, max_runtime, cancel ---------------------------------------------------------------------------------------------------------------
over = Lab("trainhost-window-", trainers=[{"name": "this-laptop", "kind": "local", "accelerator": "none", "memory_gb": 16, "run_as": "outpost-train", "python": sys.executable, "keep_clear": ["00:00-23:59"]}])
j, fo = over.bundle()
st, b = over.submit(j, fo)
check("a start inside the entry's keep_clear span: the job is expired and nothing ran", st == 202 and b["state"] == "expired" and "keep_clear" in b["reason"]
      and not (over.work / j.id).exists(), (st, b))
st, b = over.call("POST", f"/jobs/{j.id}/fetch", {"approval": over.approve(j, "fetch")})
check("fetch of an expired job: 409 no_result", st == 409 and code(b) == "no_result", (st, b))
over.stop()

job, end = run(extra=["--mode", "slow"], max_runtime="2s")
check("max_runtime: a run still going at the deadline is killed; it kept no checkpoint, so it failed, saying so", end["state"] == "failed" and "max_runtime" in end["reason"], end)
job, end = run(extra=["--mode", "ckpt-slow"], max_runtime="2s")
check("max_runtime with a checkpoint on disk: stopped_with_checkpoint (a timed run is not a failure)", end["state"] == "stopped_with_checkpoint" and "max_runtime" in end["reason"], end)
st, f = lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": lab.approve(job, "fetch")})
folder = lab.svc.root / job.id / "result"
v = bundle.verify(folder, "result")
info = R.check_result(folder, v.manifest["files"], job_id=job.id)
res = json.loads((folder / "result.json").read_text())
check("fetch of a timed run: model_0 (the one it had) renamed by its hash, the checkpoint named by its hash, result.json says stopped_with_checkpoint",
      st == 200 and info["state"] == "stopped_with_checkpoint" and res["checkpoint_sha256"] == hashlib.sha256(b"a checkpoint, never opened").hexdigest()
      and f"{res['checkpoint_sha256']}.pt" in v.manifest["files"] and info["model_sha256"] == hashlib.sha256(b"model zero, seed 7").hexdigest(), (st, f, res))
job, end = run(extra=["--mode", "fail"])
check("a recipe that exits non-zero: failed, with its exit code", end["state"] == "failed" and "exit 3" in end["reason"], end)
st, b = lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": lab.approve(job, "fetch")})
check("fetch of a failed run with no model: 409 no_model", st == 409 and code(b) == "no_model", (st, b))

spec = lab.spec(extra=["--mode", "slow"], max_runtime="60s")
cj, cf = lab.bundle(spec)
st, b = lab.submit(cj, cf)
for _ in range(100):
    if lab.call("GET", f"/jobs/{cj.id}")[1]["state"] == "running" and (OUT(cj.id) / "trained.marker").exists():
        break
    time.sleep(0.05)
t0 = time.time()
st, b = lab.call("POST", f"/jobs/{cj.id}/cancel", {"approval": lab.approve(cj, "cancel")})
end = lab.wait(cj.id)
check("cancel of a running job: SIGTERM, and it ends cancelled (no checkpoint) within the grace period", st in (200, 202) and end["state"] == "cancelled" and time.time() - t0 < 10, (st, end))

b1, f1 = lab.bundle(lab.spec(extra=["--mode", "slow"], max_runtime="60s"))
lab.submit(b1, f1)
b2, f2 = lab.bundle(lab.spec())
st, b = lab.submit(b2, f2)
check("one job at a time on a local trainer: a second is refused 409 trainer_busy, and nothing of it is kept", st == 409 and code(b) == "trainer_busy" and lab.call("GET", f"/jobs/{b2.id}")[0] == 404, (st, b))
lab.call("POST", f"/jobs/{b1.id}/cancel", {"approval": lab.approve(b1, "cancel")})
lab.wait(b1.id)

# inputs and arguments --------------------------------------------------------------------------------------------------------------------------
(lab.tmp / "walker.onnx").write_bytes(b"the walker")
spec = lab.spec(inputs={"walker.onnx": hashlib.sha256(b"the walker").hexdigest()})
job, folder = lab.bundle(spec, inputs={"walker.onnx": lab.tmp / "walker.onnx"})
st, b = lab.submit(job, folder)
end = lab.wait(job.id)
check("an input travels with the bundle and lands in <work>/inputs, as the recipe finds it", end["state"] == "done" and (lab.work / job.id / "inputs" / "walker.onnx").read_bytes() == b"the walker", end)
job, folder = lab.bundle(lab.spec(inputs={"walker.onnx": hashlib.sha256(b"the walker").hexdigest()}))
st, b = lab.submit(job, folder)
check("an input the bundle does not carry: 422 input_missing (nothing runs a recipe without its input)", st == 422 and code(b) == "input_missing", (st, b))
bad = lab.spec()
bad["recipe"]["args"]["template"] = {"learning_rate": "--lr"}
j, fo = lab.bundle(bad)
st, b = lab.submit(j, fo)
check("an argument template naming a field the job does not have: 422 bad_template", st == 422 and code(b) == "bad_template", (st, b))
bad = lab.spec()
bad["recipe"]["entry"] = "../outside.py"
j, fo = lab.bundle(bad)
st, b = lab.submit(j, fo)
check("an entry that leaves the checkout: 422 bad_entry", st == 422 and code(b) == "bad_entry", (st, b))
bad = lab.spec()
bad["recipe"]["environment"] = {"image_digest": "sha256:" + "a" * 64}
j, fo = lab.bundle(bad)
st, b = lab.submit(j, fo)
check("an image digest: 422 image_not_supported (local runs a lock, never an image)", st == 422 and code(b) == "image_not_supported", (st, b))
bad = lab.spec()
bad["recipe"]["environment"] = {"lock_sha256": "e" * 64}
j, fo = lab.bundle(bad)
st, b = lab.submit(j, fo)
end = lab.wait(j.id)
check("a lock that is not the checkout's uv.lock: failed, saying so, and nothing ran", st == 202 and end["state"] == "failed" and "lock" in end["reason"] and not (OUT(j.id) / "trained.marker").exists(), end)
bad = lab.spec()
bad["recipe"]["commit"] = "1" * 40
j, fo = lab.bundle(bad)
st, b = lab.submit(j, fo)
end = lab.wait(j.id)
check("a commit the repository does not have: failed at the checkout", end["state"] == "failed" and "commit" in end["reason"], end)

lab.stop()
check.done()

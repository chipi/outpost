"""BY HAND, on a machine that has the run-as user (`make test-trainhost-user RUN_AS=outpost-train WORK=/var/lib/outpost-train PYTHON=/usr/bin/python3`): a real `sudo -n -u`, a real
second user, real signals. It is in no CI list, and nothing in this repository runs it for you or runs sudo for you; docs/guides/train-as-another-user.md has the setup and the undo.
It uses the real launcher (no fake sudo, no test launcher) on a scratch installation whose one local entry names RUN_AS, PYTHON and WORK, and a fake recipe in a git repository made
inside WORK (the user must be able to read it). What it shows:
  1. the entry's probes pass for the real user;  2. the recipe cannot open the approval key file, nor write the operator's status.json, job.json or nonces;
  3b. a recipe that saves a file on SIGTERM has written it before it ends;  3. a recipe that called setsid leaves a child, and the user-wide kill at the deadline takes it;  4. a recipe that ignores SIGTERM is killed;
  5. a live job survives a restart of the service and is then cancelled;  7. the user-wide TERM and KILL reach only that user;  6. what the recipe wrote as the other user is fetched by the operator.
Run: cd libs/trainhost && RUN_AS=... WORK=... PYTHON=... uv run python tests/manual_run_as.py"""

import json
import os
import shutil
import sys
import time

from helpers import Checks, Lab
from outpost_train import local

for var in ("RUN_AS", "WORK", "PYTHON"):
    if not os.environ.get(var):
        sys.exit(f"manual_run_as: set {var} (see the docstring and docs/guides/train-as-another-user.md); nothing was run")
RUN_AS, WORK, PYTHON = os.environ["RUN_AS"], os.environ["WORK"], os.environ["PYTHON"]

check = Checks("RUN AS (by hand)")
lab = Lab("trainhost-user-", work=WORK, run_as=RUN_AS, python=PYTHON, shared=WORK, launcher=lambda e: __import__("outpost_train.launcher", fromlist=["x"]).SudoLauncher(e), grace_s=2.0)
OUT = lambda jid: lab.work / jid / "src" / "out"      # noqa: E731
alive = lambda pid: (lambda i: i is not None and i[0] != "Z")(local.proc_identity(pid))      # noqa: E731

st, b = lab.call("POST", "/check", {"trainer": "this-laptop"})
check("1. the probes pass for the real user (uid not 0 and not ours, the python runs, the work folder is writable by both, /bin/kill is allowed)", b["status"] == "reachable", b)
if b["status"] != "reachable":
    print("stopping: the entry is not reachable, so nothing below can run:", b["detail"])
    check.done()

import subprocess
bystander = subprocess.Popen(["sleep", "600"])      # the operator's own process: `kill -TERM -- -1` and `kill -KILL -- -1` as the other user must never reach it
job, folder = lab.bundle()
assert lab.submit(job, folder)[0] == 202
end = lab.wait(job.id)
check("a plain job runs as the user and is done: the checkout of a repository the operator owns works as the other user (git's ownership check, untested before)", end["state"] == "done", end)
owner = os.stat(OUT(job.id) / "model_1.onnx").st_uid
check("the files of the run belong to the run-as user, not to the operator", owner != os.getuid(), owner)
st, f = lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": lab.approve(job, "fetch")})
check("6. the operator fetches what the other user wrote", st == 200 and (lab.svc.root / job.id / "result" / "result.json").exists(), (st, f))

secret = [str(lab.key_file), str(lab.svc.root / job.id / "status.json"), str(lab.svc.root / job.id / "job.json"), str(lab.svc.root / "checks.json")]
spec = lab.spec(extra=["--mode", "probe", *sum((["--probe", p] for p in secret), [])])
pj, pf = lab.bundle(spec)
lab.submit(pj, pf)
lab.wait(pj.id)
got = json.loads((OUT(pj.id) / "probe.json").read_text())
check("2. the recipe cannot open the approval key file, nor write the operator's status.json, job.json or checks.json", all(v == "PermissionError" for v in got.values()), got)

sj, sf = lab.bundle(lab.spec(extra=["--mode", "setsid"], max_runtime="3s"))
lab.submit(sj, sf)
for _ in range(100):
    if (OUT(sj.id) / "child.pid").exists() and (OUT(sj.id) / "child.pid").read_text():
        break
    time.sleep(0.1)
child = int((OUT(sj.id) / "child.pid").read_text())
check("3. the setsid child is alive while the job runs", alive(child))
end = lab.wait(sj.id)
time.sleep(1)
check("... and the user-wide kill at the deadline takes it: the job is over and the child is gone", end["state"] in ("failed", "stopped_with_checkpoint") and not alive(child), (end["state"], child))

ij, jf = lab.bundle(lab.spec(extra=["--mode", "ignoreterm"], max_runtime="4s"))
lab.submit(ij, jf)
t0 = time.time()
end = lab.wait(ij.id)
check("4. a recipe that ignores SIGTERM is killed at the deadline plus the grace period", end["state"] in ("failed", "stopped_with_checkpoint") and time.time() - t0 < 30, (end["state"], time.time() - t0))

tj, tf = lab.bundle(lab.spec(extra=["--mode", "onterm"], max_runtime="4s"))
lab.submit(tj, tf)
end = lab.wait(tj.id)
check("4b. a recipe that saves on SIGTERM has written its file before it ends (the TERM reaches it, whatever group sudo put it in)",
      (OUT(tj.id) / "term.txt").exists() and end["state"] == "stopped_with_checkpoint", (end["state"], end.get("reason")))

lj, lf = lab.bundle(lab.spec(extra=["--mode", "slow"], max_runtime="120s"))
lab.submit(lj, lf)
for _ in range(100):
    if lab.call("GET", f"/jobs/{lj.id}")[1]["state"] == "running" and (OUT(lj.id) / "trained.marker").exists():
        break
    time.sleep(0.1)
lab.svc.shutdown()
lab.start()
b = lab.call("GET", f"/jobs/{lj.id}")[1]
check("5. a live job survives a restart of the service: still running", b["state"] == "running", b)
lab.call("POST", f"/jobs/{lj.id}/cancel", {"approval": lab.approve(lj, "cancel")})
end = lab.wait(lj.id)
check("... and the restarted service cancels it", end["state"] in ("cancelled", "stopped_with_checkpoint"), end)

check("7. `kill -TERM -- -1` and `kill -KILL -- -1` as the user stopped only that user: the operator's own process (a sleep started here) is still running", bystander.poll() is None)
bystander.kill()
bystander.wait()
lab.stop()
shutil.rmtree(lab.repo, ignore_errors=True)
for jid in (job.id, pj.id, sj.id, ij.id, tj.id, lj.id):
    print(f"(left for you to remove: {lab.work / jid})")
check.done()

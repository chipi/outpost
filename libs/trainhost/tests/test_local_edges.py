"""The local adapter's edges (RFC-0057 step 5 review): a smoke that was cancelled or lost is never `passed`; a cancel during the checkout is honoured; logs.txt is capped and says
when it was cut; the group kill reaches a child of the recipe; a pid that is no longer the process that was started is never signalled.
Run: cd libs/trainhost && uv run python tests/test_local_edges.py"""

import json
import os
import signal
import subprocess
import threading
import time

from helpers import Checks, Lab
from outpost_train import local

check = Checks("LOCAL EDGES")
lab = Lab("trainhost-edges-", log_cap=20000)
OUT = lambda jid: lab.work / jid / "src" / "out"      # noqa: E731


def alive(pid):
    ident = local.proc_identity(pid)
    return ident is not None and ident[0] != "Z"


def smoke_job(mode, **kw):
    spec = lab.spec(gates=["smoke"], smoke_runtime="60s", extra=["--mode", "ok", "--smoke", mode], **kw)
    spec["recipe"]["smoke_entry"] = "smoke.py"
    job, folder = lab.bundle(spec)
    assert lab.submit(job, folder)[0] == 202
    for _ in range(200):
        st = json.loads((lab.svc.root / job.id / "status.json").read_text())
        if st.get("phase") == "smoke" and "pid" in st["phases"].get("smoke", {}):
            break
        time.sleep(0.05)
    return job, st["phases"]["smoke"]["pid"]


job, pid = smoke_job("hang")
lab.call("POST", f"/jobs/{job.id}/cancel", {"approval": lab.approve(job, "cancel")})
end = lab.wait(job.id)
check("a smoke that was cancelled is never `passed`: the job is cancelled, the smoke says passed false, no training started",
      end["state"] == "cancelled" and end["smoke"]["passed"] is False and not (OUT(job.id) / "trained.marker").exists(), end)
job, pid = smoke_job("hang")
os.killpg(pid, signal.SIGKILL)
end = lab.wait(job.id)
check("a smoke whose process was lost: interrupted, passed false", end["state"] == "interrupted" and end["smoke"]["passed"] is False, end)

# a cancel while the checkout is being made
entered, release = threading.Event(), threading.Event()
lab.svc.runner.on_prepare_step = lambda step: (entered.set(), release.wait(15))
job, folder = lab.bundle()
lab.submit(job, folder)
entered.wait(10)
st, b = lab.call("POST", f"/jobs/{job.id}/cancel", {"approval": lab.approve(job, "cancel")})
release.set()
end = lab.wait(job.id)
lab.svc.runner.on_prepare_step = None
check("a cancel during the checkout: the job is cancelled and nothing of the recipe ran", st == 202 and end["state"] == "cancelled" and not (OUT(job.id) / "trained.marker").exists()
      and not lab.svc.store.status(job.id)["phases"], (st, end))

# the log cap
job, folder = lab.bundle(extra=["--mode", "noisy"])
lab.submit(job, folder)
end = lab.wait(job.id)
log = lab.svc.store.log_path(job.id)
text = log.read_text(errors="replace")
check("logs.txt is capped (300 KB printed, cap 20 000 bytes) and says it was cut", end["state"] == "done" and log.stat().st_size <= 20000 + 400 and "log cut" in text, (log.stat().st_size, end["state"]))
check("... and the logs call carries the same words", "log cut" in lab.call("GET", f"/jobs/{job.id}/logs?since=0")[1]["text"])

# the group kill reaches the recipe's own child
job, folder = lab.bundle(extra=["--mode", "spawn"], max_runtime="60s")
lab.submit(job, folder)
for _ in range(200):
    if (OUT(job.id) / "child.pid").exists() and (OUT(job.id) / "child.pid").read_text():
        break
    time.sleep(0.05)
child = int((OUT(job.id) / "child.pid").read_text())
check("the recipe's child is alive while it runs", alive(child))
lab.call("POST", f"/jobs/{job.id}/cancel", {"approval": lab.approve(job, "cancel")})
lab.wait(job.id)
for _ in range(100):
    if not alive(child):
        break
    time.sleep(0.05)
check("a cancel kills the group: the recipe's child is gone too", not alive(child), child)

# a pid that is no longer the process that was started
other = subprocess.Popen(["sleep", "30"])
ph = {"pid": other.pid, "start": "not-its-start-time"}
check("a phase whose pid is another process now is not alive", local.is_alive(ph) is False)
lab.svc.runner._kill(ph, None, lab.inst.trainer("this-laptop"))
time.sleep(0.2)
check("... and the kill never signals it: the other process still runs", other.poll() is None)
other.kill()
other.wait()
lab.stop()
check.done()

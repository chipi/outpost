"""A restart of the trainer service (RFC-0057 section 2): it re-reads <state>/train/<job id>/ and finds each live local job's process again; a process it cannot find is
`interrupted` (the machine lost it), one it finds is watched again to its end, and a job that ended while the service was down is read from what the process left. The
service never stops a training when it stops. "Restart" here is a second Service on the same state folder, the first stopped without touching its children.
Run: cd libs/trainhost && uv run python tests/test_recovery.py"""

import json
import os
import signal
import time

from helpers import Checks, Lab
from learning import bundle, result as R

check = Checks("RECOVERY")
lab = Lab("trainhost-recovery-")


def start(**over):
    job, folder = lab.bundle(**over)
    st, b = lab.submit(job, folder)
    assert st == 202, (st, b)
    for _ in range(200):
        if lab.call("GET", f"/jobs/{job.id}")[1]["state"] == "running" and (lab.svc.root / job.id / "work" / "src" / "out" / "trained.marker").exists():
            break
        time.sleep(0.05)
    return job


def pid_of(job):
    return json.loads((lab.svc.root / job.id / "status.json").read_text())["phases"]["train"]["pid"]


def alive(pid):
    try:
        os.kill(pid, 0)
        return "Z" not in open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[0]
    except (OSError, FileNotFoundError):
        return False


# a process the new service finds again: it is still running, and it can be cancelled by the new service
job = start(extra=["--mode", "slow"], max_runtime="60s")
pid = pid_of(job)
lab.svc.shutdown()
check("shutdown: the service stops watching and serving, and the training process is still alive", alive(pid))
lab.start()
st, b = lab.call("GET", f"/jobs/{job.id}")
check("a restarted service finds the live process: the job is still running, not interrupted", st == 200 and b["state"] == "running", b)
st, b = lab.call("POST", f"/jobs/{job.id}/cancel", {"approval": lab.approve(job, "cancel")})
end = lab.wait(job.id)
check("... and cancels it: the process is gone and the job is cancelled", end["state"] == "cancelled" and not alive(pid), (st, end))

# a process that went while the service was down: interrupted, and fetch works in that state
job = start(extra=["--mode", "slow"], max_runtime="60s")
pid = pid_of(job)
lab.svc.shutdown()
os.killpg(pid, signal.SIGKILL)
for _ in range(100):
    if not alive(pid):
        break
    time.sleep(0.05)
lab.start()
b = lab.call("GET", f"/jobs/{job.id}")[1]
check("a process that cannot be found again: the job is interrupted, saying why", b["state"] == "interrupted" and "process" in b["reason"], b)
st, f = lab.call("POST", f"/jobs/{job.id}/fetch", {"approval": lab.approve(job, "fetch")})
v = bundle.verify(lab.svc.root / job.id / "result", "result") if st == 200 else None
check("fetch works in `interrupted`: what it had written (its first model) is a result libs/learning accepts, its state interrupted",
      st == 200 and v is not None and R.check_result(lab.svc.root / job.id / "result", v.manifest["files"], job_id=job.id)["state"] == "interrupted", (st, f))
lab.start()
check("a second restart changes nothing: still interrupted", lab.call("GET", f"/jobs/{job.id}")[1]["state"] == "interrupted")

# a process that ends by itself while the service is down: its exit code is read from what it left
job = start(extra=["--mode", "short"], max_runtime="60s")
lab.svc.shutdown()
for _ in range(100):
    if not alive(pid_of(job)):
        break
    time.sleep(0.1)
lab.start()
b = lab.wait(job.id)
check("a training that finished while the service was down: done (read from its exit code, not guessed)", b["state"] == "done", b)

# a restart while the process runs, then it ends by itself
job = start(extra=["--mode", "short"], max_runtime="60s")
lab.svc.shutdown()
lab.start()
b = lab.wait(job.id)
check("a restart in the middle of a run: the new service watches it to its end, done", b["state"] == "done", b)
check("no restart left a process behind", not any(alive(json.loads(p.read_text())["phases"]["train"]["pid"]) for p in lab.svc.root.glob("*/status.json")
                                                if "train" in json.loads(p.read_text()).get("phases", {})))
lab.stop()
check.done()

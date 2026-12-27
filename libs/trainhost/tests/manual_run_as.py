"""BY HAND, on a machine that has the run-as user (`make test-trainhost-user RUN_AS=outpost-train WORK=/var/lib/outpost-train PYTHON=/usr/bin/python3`): a real `sudo -n -u`, a real
second user, real signals. It is in no CI list, and nothing in this repository runs it for you or runs sudo for you; docs/guides/train-as-another-user.md has the setup and the undo.
It uses the real launcher (no fake sudo, no test launcher) on a scratch installation whose one local entry names RUN_AS, PYTHON and WORK, and a fake recipe in a git repository made
inside WORK (the user must be able to read it). What it shows:
  1. the entry's probes pass for the real user;  2. the recipe cannot open the approval key file, nor write the operator's status.json, job.json or nonces;
  3b. a recipe that saves a file on SIGTERM has written it before it ends;  3. a recipe that called setsid leaves a child, and the user-wide kill at the deadline takes it;  4. a recipe that ignores SIGTERM is killed;
  5. a live job survives a restart of the service and is then cancelled;  7. the user-wide TERM and KILL reach only that user;  6. what the recipe wrote as the other user is fetched by the operator;
  8. the containment, from INSIDE a recipe (the sandbox, sandbox.py): it cannot see /home, /work, /root, another job's folder, /etc/shadow, the docker socket, cannot connect to a loopback
     listener, to the service itself or to an outside address, and can write only src, home and /tmp (and its own /dev/shm);  9. multiprocessing "spawn" with a Lock and a Queue works on a
     private /dev/shm;  10. a shared library written in home or /tmp can be loaded;  11. the checkout view reaches the network (a public https repository), the recipe view does not.
Run: cd libs/trainhost && RUN_AS=... WORK=... PYTHON=... uv run python tests/manual_run_as.py"""

import json
import os
import pwd
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

from helpers import Checks, Lab
from outpost_train import local

for var in ("RUN_AS", "WORK", "PYTHON"):
    if not os.environ.get(var):
        sys.exit(f"manual_run_as: set {var} (see the docstring and docs/guides/train-as-another-user.md); nothing was run")
RUN_AS, WORK, PYTHON = os.environ["RUN_AS"], os.environ["WORK"], os.environ["PYTHON"]

check = Checks("RUN AS (by hand)")
lab = Lab("trainhost-user-", work=WORK, run_as=RUN_AS, python=PYTHON, shared=WORK, launcher=lambda e: __import__("outpost_train.launcher", fromlist=["x"]).SudoLauncher(e, keep_out=lab.svc._keep_out()), grace_s=2.0)
OUT = lambda jid: lab.work / jid / "src" / "out"      # noqa: E731
UID = pwd.getpwnam(RUN_AS).pw_uid


def user_procs(comm):
    """The pids of the user's processes called `comm`, seen from the host: a recipe's own pids are those of its pid namespace, not these."""
    out = []
    for p in Path("/proc").iterdir():
        try:
            if p.name.isdigit() and p.joinpath("comm").read_text().strip() == comm and any(l.split()[1] == str(UID) for l in p.joinpath("status").read_text().splitlines() if l.startswith("Uid:")):
                out.append(int(p.name))
        except (OSError, IndexError):
            pass
    return out

st, b = lab.call("POST", "/check", {"trainer": "this-laptop"})
check("1. the probes pass for the real user (uid not 0 and not ours, the python runs, the work folder is writable by both, /bin/kill is allowed)", b["status"] == "reachable", b)
if b["status"] != "reachable":
    print("stopping: the entry is not reachable, so nothing below can run:", b["detail"])
    check.done()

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
check("2. the recipe cannot open the approval key file, nor write the operator's status.json, job.json or checks.json", all(v in ("PermissionError", "FileNotFoundError") for v in got.values()), got)

sj, sf = lab.bundle(lab.spec(extra=["--mode", "setsid"], max_runtime="3s"))
lab.submit(sj, sf)
for _ in range(100):
    if (OUT(sj.id) / "child.pid").exists() and (OUT(sj.id) / "child.pid").read_text():
        break
    time.sleep(0.1)
check("3. the setsid child is alive while the job runs (found by the user's uid, its pid in the recipe's own pid namespace is not the host's)", len(user_procs("sleep")) == 1, user_procs("sleep"))
end = lab.wait(sj.id)
time.sleep(1)
check("... and the user-wide kill at the deadline takes it: the job is over and the user has no process left", end["state"] in ("failed", "stopped_with_checkpoint") and user_procs("sleep") == [] and not lab.svc.runner.launcher(lab.inst.trainer("this-laptop")).anything_left(), (end["state"], user_procs("sleep")))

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


# 8. the containment, from inside a recipe ----------------------------------------------------------------------------------------------------------
listener = socket.socket()
listener.bind(("127.0.0.1", 0))
listener.listen(8)
mine = lab.svc.server.server_address[1]
HOME_OF_OPERATOR = str(Path.home())
cj, cf = lab.bundle(lab.spec(extra=["--mode", "contain",
    *sum((["--probe", p] for p in ("/etc/shadow", "/etc/passwd", "/etc/hosts", str(lab.key_file), str(lab.repo / "train.py"), "/var/lib/outpost-python/venv/pyvenv.cfg")), []),
    *sum((["--lsdir", p] for p in (HOME_OF_OPERATOR, "/home", "/work", "/root", "/run", "/etc", "/var/log", "/sys", "/usr/local", "/var", ".", "..", "../..", "/tmp", "/dev/shm")), []),  # tmp-ok: the sandbox's own /tmp, a path inside the recipe's view
    *sum((["--wdir", p] for p in (".", "../home", "../inputs", "..", "../..", "/tmp", "/dev/shm", "/usr", "/etc", "/var/lib/outpost-python/venv")), []),  # tmp-ok: the sandbox's own /tmp, a path inside the recipe's view
    *sum((["--connect", c] for c in (f"127.0.0.1:{listener.getsockname()[1]}", f"127.0.0.1:{mine}", "192.0.2.1:9", "1.1.1.1:53")), []),
    *sum((["--unix", u] for u in ("/var/run/docker.sock", "/run/docker.sock")), [])]))
st, b = lab.submit(cj, cf)
end = lab.wait(cj.id)
got = json.loads((OUT(cj.id) / "contain.json").read_text()) if (OUT(cj.id) / "contain.json").exists() else {}
print(json.dumps(got, indent=1))
no = lambda v: isinstance(v, str) and v.endswith("Error")      # noqa: E731  (a refusal or a missing path, whatever its name)
check("8. the recipe cannot read /etc/shadow, /etc/passwd, /etc/hosts, the approval key, the operator's repository files", all(no(got["read"][p]) for p in got.get("read", {}) if "pyvenv" not in p) and got.get("read"), got.get("read"))
check("... it can read its python's own venv (the tree it is given)", got.get("read", {}).get("/var/lib/outpost-python/venv/pyvenv.cfg") == "read")
check("... it cannot list the operator's home, /home, /work, /root, /run, /etc, /var/log, nor another job's folder (the work folder lists only this job, though the first job is still there)", all(no(got["list"][p]) for p in (HOME_OF_OPERATOR, "/home", "/work", "/root", "/run", "/etc", "/var/log", "/sys")) and got["list"]["/var"] == ["lib"], got.get("list"))
env = got.get("env", {})
check("... it cannot make a user namespace of its own (unshare returned -1), sees no /sys, and /usr/local is empty or not there", env.get("userns") == -1 and env.get("sys") is False
      and (got["list"]["/usr/local"] == [] or no(got["list"]["/usr/local"])), (env, got["list"]["/usr/local"]))
check("... getpass.getuser() is its run-as name with no /etc/passwd, ~ is its job's home, and its environment is PATH, HOME, USER, LOGNAME (LC_CTYPE may be added by python)",
      env.get("user") == RUN_AS and env.get("tilde") == str(lab.work / cj.id / "home") and set(env.get("environ", [])) - {"LC_CTYPE"} == {"PATH", "HOME", "USER", "LOGNAME"}, env)
check("... it sees in its job folder only home, inputs and src, and in the work folder only its own job", got["list"][".."] == ["home", "inputs", "src"] and got["list"]["../.."] == [cj.id], (got["list"][".."], got["list"]["../.."]))
check("... it can write src, home, /tmp and its own /dev/shm, and nothing else (not inputs, the job folder, the work folder, /usr, /etc, the python's venv, another job)",
      [got["write"][p] for p in (".", "../home", "/tmp", "/dev/shm")] == ["written"] * 4 and all(no(got["write"][p]) for p in ("../inputs", "..", "../..", "/usr", "/etc", "/var/lib/outpost-python/venv")), got.get("write"))  # tmp-ok: the sandbox's own /tmp, a path inside the recipe's view
check("... /tmp and /dev/shm start empty (the host's are not there)", got["list"]["/tmp"] == [] and got["list"]["/dev/shm"] == [], (got["list"]["/tmp"], got["list"]["/dev/shm"]))  # tmp-ok: the sandbox's own /tmp, a path inside the recipe's view
check("... it cannot connect to a loopback listener, to the trainer service itself, or to an outside address, and the docker socket is not there",
      all(no(v) for v in got["tcp"].values()) and all(v == "FileNotFoundError" for v in got["unix"].values()), (got["tcp"], got["unix"]))
listener.settimeout(0.2)
try:
    listener.accept()
    leaked = True
except (socket.timeout, BlockingIOError):
    leaked = False
check("... and the listener saw no connection at all", not leaked)
listener.close()

mj, mf = lab.bundle(lab.spec(extra=["--mode", "mp"]))
lab.submit(mj, mf)
end = lab.wait(mj.id)
mp = json.loads((OUT(mj.id) / "mp.json").read_text()) if (OUT(mj.id) / "mp.json").exists() else {}
print("mp:", mp)
check("9. multiprocessing 'spawn' with a Lock and a Queue works, on a private empty /dev/shm (the host's is not there)", end["state"] == "done" and mp.get("msg") == "from the child" and mp.get("exitcode") == 0
      and mp.get("shm_before") == [], (end["state"], mp))

nj, nf = lab.bundle(lab.spec(extra=["--mode", "native"]))
lab.submit(nj, nf)
end = lab.wait(nj.id)
nat = json.loads((OUT(nj.id) / "native.json").read_text()) if (OUT(nj.id) / "native.json").exists() else {}
print("native:", nat)
check("10. a shared library written under the recipe's home or /tmp loads with ctypes (not noexec): an existing .so copied from /usr/lib, and, where a compiler is visible, one it builds there",
      str(nat.get("home", "x"))[0].isdigit() and str(nat.get("tmp", "x"))[0].isdigit() and (nat.get("compiler") is None or (nat.get("built_home") == 42 and nat.get("built_tmp") == 42)), nat)

# 11. the checkout view has the network, the recipe view has none
launcher = lab.svc.runner.launcher(lab.inst.trainer("this-laptop"))
probe = Path(WORK) / ".probe-net"
os.mkdir(probe, 0o1750)
for n in ("src", "home"):
    (probe / n).mkdir()
    os.chmod(probe / n, 0o770)
argv = launcher.contain(["/usr/bin/env", "-i", "GIT_TERMINAL_PROMPT=0", "HOME=" + str(probe / "home"), "git", "ls-remote", "https://github.com/octocat/Hello-World.git", "HEAD"], "checkout", probe)
done = subprocess.run(argv, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
t0 = time.time()
held = launcher.containment()
cost = time.time() - t0
t1 = time.time()
sees = launcher.process_view()
print(f"cost: containment() {cost:.2f} s (two sandbox runs and a probe folder), process_view() {time.time() - t1:.2f} s")
check("12. containment() and process_view() pass for the real user, now, as they are run before each spawn", held == [] and sees == [], (held, sees))
check("11. the checkout view reaches a public https repository (git ls-remote, DNS and the CA certificates work)", done.returncode == 0 and "HEAD" in done.stdout, (done.returncode, done.stdout[:100], done.stderr[:200]))
shutil.rmtree(probe, ignore_errors=True)

check("7. `kill -TERM -- -1` and `kill -KILL -- -1` as the user stopped only that user: the operator's own process (a sleep started here) is still running", bystander.poll() is None)
bystander.kill()
bystander.wait()
lab.stop()
shutil.rmtree(lab.repo, ignore_errors=True)
for jid in (job.id, pj.id, sj.id, ij.id, tj.id, lj.id, cj.id, mj.id, nj.id):
    print(f"(left for you to remove: {lab.work / jid})")
check.done()

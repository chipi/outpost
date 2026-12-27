"""The run-as design (RFC-0057 step 5, the operator's order of 2026-12-26): a recipe runs as the entry's `run_as` user through `/usr/bin/sudo -n -u <user> --`. There is no second user
in CI, so what is proved here is WIRING and PARSING, with a fake sudo (a script that logs what it was given and runs the rest as the caller, with `id -u` answering a uid the test
chooses and `kill` logged and never run): the argv built, the probes' parsing, the user-wide kill's guard, the order of the kills, and that the test launcher is unreachable from
anywhere but the constructor. That a real sudo, a real second user and real signals work is `make test-trainhost-user`, by hand, on a machine that has the user.
Run: cd libs/trainhost && uv run python tests/test_run_as.py"""

import inspect
import os
import time
import re
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import outpost_train
from helpers import Checks, Lab, LAPTOP, code
from outpost_train import cli, launcher as L, sandbox as S, service as svc_module

check = Checks("RUN AS")


class NoBox(L.SudoLauncher):
    """These tests are of the sudo wiring and the probes' parsing: the sandbox's own probe is tests/test_sandbox.py's."""

    def __init__(self, *a, **kw):
        kw.setdefault("procs", lambda uid: [1] if (tmp / "alive").exists() or (tmp / "probing").exists() else [])      # the fake sudo's idea of "the user has a process"
        super().__init__(*a, **kw)

    def process_view(self):
        return []

    def containment(self):
        return []
lab = Lab("trainhost-runas-")
tmp = lab.tmp
FAKE = tmp / "fake-sudo"
LOGF = tmp / "fake-sudo.log"
UIDF = tmp / "fake-uid"
FAKE.write_text(f"""#!/bin/sh
# a fake sudo: wiring only. It logs its arguments, answers `id -u` with the uid in {UIDF}, never runs kill, and runs the rest as the caller.
echo "$*" >> {LOGF}
[ -f {tmp}/no-sudo ] && {{ echo "sudo: a password is required" >&2; exit 1; }}
[ "$1" = "-n" ] || {{ echo "fake sudo: no -n" >&2; exit 2; }}
user=$3
[ "$4" = "--" ] || exit 2
shift 4
busy() {{ mkdir {tmp}/running 2>/dev/null || echo overlap >> {tmp}/overlap.log; sleep 0.15; }}
idle() {{ rmdir {tmp}/running 2>/dev/null; }}
case "$1" in
  /usr/bin/id) busy; touch {tmp}/probing; cat {UIDF}; rm -f {tmp}/probing; idle; exit 0;;
  /bin/kill)
    busy
    trap idle EXIT
    case "$*" in
      "/bin/kill -0 -- -1") [ -f {tmp}/alive ] && exit 0; [ -f {tmp}/probing ] && exit 0; exit 1;;
      "/bin/kill -0 -- 0") [ -f {tmp}/no-kill ] && exit 1; exit 0;;
    esac
    exit 0;;
esac
exec "$@"
""")
os.chmod(FAKE, 0o755)
entry = SimpleNamespace(name="this-laptop", run_as="outpost-train", python=sys.executable, work=str(lab.work))
logged = lambda: LOGF.read_text() if LOGF.exists() else ""      # noqa: E731


def set_uid(v):
    UIDF.write_text(f"{v}\n")


check("user_pids counts live processes by uid from /proc: this very process is the service's own uid's, nobody has uid 2**31 - 2", os.getpid() in L.user_pids(os.getuid()) and L.user_pids(2**31 - 2) == [])
check("anything_left is True for a uid that was not probed, and the kernel's `kill -0 -- -1` is not asked", L.SudoLauncher(entry).anything_left() is True)

# the kill guard -------------------------------------------------------------------------------------------------------------------------------------
own = os.getuid()
ok_uid = own + 1 if own + 1 != os.geteuid() else own + 2


def guarded(uid, who="outpost-train", sig="KILL"):
    try:
        L.kill_all_argv("/usr/bin/sudo", who, uid, sig)
        return False
    except L.KillGuard:
        return True


check("kill_all_argv builds TERM as well, from the same guard: `... /bin/kill -TERM -- -1`", L.kill_all_argv("/usr/bin/sudo", "outpost-train", ok_uid, "TERM")[-3:] == ["-TERM", "--", "-1"]
      and all(guarded(u, sig="TERM") for u in (None, "5", True, 0, -1, own, os.geteuid())) and guarded(ok_uid, sig="HUP") and guarded(ok_uid, sig="-1") and guarded(ok_uid, sig="KILL --"))
check("kill_all_argv: a probed uid that is neither 0 nor ours builds `sudo -n -u <user> -- /bin/kill -KILL -- -1`",
      L.kill_all_argv("/usr/bin/sudo", "outpost-train", ok_uid) == ["/usr/bin/sudo", "-n", "-u", "outpost-train", "--", "/bin/kill", "-KILL", "--", "-1"])
for label, uid in (("not probed (None)", None), ("a string", "1001"), ("a float", 1001.0), ("True", True), ("False", False), ("root", 0), ("negative", -1), ("-1 as the kill itself says it", -1),
                   ("the service's own uid", own), ("the service's effective uid", os.geteuid())):
    check(f"kill_all_argv refuses a uid that is {label}", guarded(uid), uid)
for who in ("", "-n", None):
    check(f"kill_all_argv refuses the user name {who!r}", guarded(ok_uid, who))
check("parse_uid: digits only", [L.parse_uid(x) for x in ("1001\n", "0", " 42 ", "")] == [1001, 0, 42, None]
      and all(L.parse_uid(x) is None for x in ("root", "-1", "+5", "1 2", "1e3", "sudo: a password is required", "99999999999", None, 1001, "١٢٣")))

# the argv built ------------------------------------------------------------------------------------------------------------------------------------
os.chmod(lab.work, 0o3770)
passwd = lambda name: SimpleNamespace(pw_dir=str(lab.work))      # noqa: E731  (the user's home is the work folder; there is no real user here)
sl = NoBox(entry, sudo=str(FAKE), passwd=passwd)
cmd = sl.user_command("/w/j/src", "/w/j/home", "/py/bin/python", "train.py", ["--seed", "7"])
check("the user's command: cd into src, then env -i PATH HOME USER LOGNAME, then python, the entry and the arguments", cmd[:3] == ["/bin/sh", "-c", L.RUN] and cmd[3] == "/w/j/src" and cmd[5] == "/w/j/home"
      and cmd[6] == "outpost-train" and cmd[7:] == ["/py/bin/python", "train.py", "--seed", "7"] and "env -i" in L.RUN and "USER=" in L.RUN and "LOGNAME=" in L.RUN, cmd)
check("wrap: sudo -n -u <run_as> -- first, always -n, then the command", sl.wrap(cmd)[:5] == [str(FAKE), "-n", "-u", "outpost-train", "--"] and sl.wrap(cmd)[5:] == cmd)
check("the real launcher's sudo is /usr/bin/sudo", L.SudoLauncher(entry).prefix()[0] == "/usr/bin/sudo" and L.SUDO == "/usr/bin/sudo" and "-n" in L.SudoLauncher(entry).prefix())

# the probes -----------------------------------------------------------------------------------------------------------------------------------------
set_uid(ok_uid)
check("probe: a user with another uid, a python that runs, a work folder both can write and a kill that is allowed: no problem", sl.probe() == [] and sl.uid == ok_uid, sl.probe())
set_uid(own)
check("probe: the service's own uid is refused, saying so", any("own user" in p for p in sl.probe()), sl.probe())
set_uid(0)
check("probe: uid 0 is refused", any("uid 0" in p for p in sl.probe()))
set_uid("root")
check("probe: an id that is not a number is refused", sl.probe() and "sudo" in sl.probe()[0], sl.probe())
(tmp / "no-sudo").write_text("")
check("probe: a sudo that wants a password is refused, naming the sudoers rule", any("sudoers" in p for p in sl.probe()), sl.probe())
(tmp / "no-sudo").unlink()
set_uid(ok_uid)
bad = SimpleNamespace(**{**entry.__dict__, "python": "/nonexistent/python"})
check("probe: a python that does not run", any("does not run" in p for p in NoBox(bad, sudo=str(FAKE), passwd=passwd).probe()))
bad = SimpleNamespace(**{**entry.__dict__, "work": str(tmp / "no-such-work")})
check("probe: a work folder that is not there", any("work folder" in p for p in NoBox(bad, sudo=str(FAKE), passwd=passwd).probe()))
(tmp / "no-kill").write_text("")
check("probe: /bin/kill not allowed", any("kill" in p for p in sl.probe()), sl.probe())
(tmp / "no-kill").unlink()
check("probe: a real sudo that is missing is a problem, not a crash", L.SudoLauncher(entry, sudo="/nonexistent/sudo").probe() != [])

# the work root: sticky 3770; the user's home is the work folder (M-B, M-C)
for mode, ok in ((0o3770, True), (0o2770, False), (0o770, False), (0o3777, False), (0o3775, False), (0o1770, False)):
    os.chmod(lab.work, mode)
    problems = sl.probe()
    check(f"probe: a work folder of mode {mode:04o} is {'accepted' if ok else 'refused, saying it must be 3770'}", (problems == []) if ok else any("3770" in p for p in problems), problems)
os.chmod(lab.work, 0o3770)
other_home = NoBox(entry, sudo=str(FAKE), passwd=lambda n: SimpleNamespace(pw_dir="/home/somebody"))
check("probe: a user whose home is not the work folder (nobody, a person's login) is refused, saying so", any("home" in p and "/home/somebody" in p for p in other_home.probe()), other_home.probe())
def _nobody(n):
    raise KeyError(n)
check("probe: a user that does not exist is refused", any("no user" in p for p in NoBox(entry, sudo=str(FAKE), passwd=_nobody).probe()))
via_link = tmp / "work-link"
os.symlink(lab.work, via_link)
check("probe: a home that is the work folder by another path (a link) is the same folder", NoBox(entry, sudo=str(FAKE), passwd=lambda n: SimpleNamespace(pw_dir=str(via_link))).probe() == [])

# the uid is asked again where it matters (M-A)
set_uid(ok_uid)
check("check_uid: a good uid is no reason", sl.check_uid() is None)
for label, v in (("the service's own", own), ("root", 0), ("junk", "junk")):
    set_uid(v)
    check(f"check_uid: {label} is a reason", isinstance(sl.check_uid(), str), sl.check_uid())
set_uid(ok_uid)

# a kill that did not take is retried and then said (M-D)
(tmp / "alive").write_text("")
LOGF.write_text("")
fast = NoBox(entry, sudo=str(FAKE), passwd=passwd)
fast.settle_s = 0.01
check("kill_all: processes still there after the KILL: it is sent again, then False (never a clean answer)", fast.kill_all() is False and logged().count("-KILL -- -1") >= 3, logged().count("-KILL -- -1"))
(tmp / "alive").unlink()
check("kill_all: nothing left afterwards: True", fast.kill_all() is True)

# a probe the service itself is running as that user is not "something left" (the kill check and the probes take turns)
import threading
set_uid(ok_uid)
racer = NoBox(entry, sudo=str(FAKE), passwd=passwd)
racer.settle_s = 0.0
answer = []
(tmp / "overlap.log").unlink(missing_ok=True)
LOGF.write_text("")
prober = threading.Thread(target=lambda: [racer.probe() for _ in range(4)])
prober.start()
time.sleep(0.1)
answer.append(racer.kill_all())
prober.join()
overlap = (tmp / "overlap.log").exists()
check("kill_all and the service's own probes as that user take turns (the kill check never sees a probe of ours, and the kill never lands on one): no overlap, True, one KILL",
      not overlap and answer == [True] and logged().count("-KILL -- -1") == 1, (overlap, answer, logged().count("-KILL -- -1")))

# the kills ------------------------------------------------------------------------------------------------------------------------------------------
LOGF.write_text("")
set_uid(ok_uid)
check("kill_all: with a good uid it asks `kill -KILL -- -1` as the user", sl.kill_all() is True and "-n -u outpost-train -- /bin/kill -KILL -- -1" in logged(), logged())
LOGF.write_text("")
set_uid(own)
check("kill_all: with the service's own uid it builds nothing and never calls kill", sl.kill_all() is False and "/bin/kill" not in logged(), logged())
set_uid("junk")
LOGF.write_text("")
check("kill_all: with an unparseable uid it builds nothing", sl.kill_all() is False and "/bin/kill" not in logged())
set_uid(ok_uid)
LOGF.write_text("")
sl.term(4321)
check("term: SIGTERM to every process of the user (`kill -TERM -- -1`), not to a group sudo may have moved the recipe out of", "-n -u outpost-train -- /bin/kill -TERM -- -1" in logged()
      and "-4321" not in logged(), logged())
LOGF.write_text("")
set_uid(own)
sl.term(4321)
check("term: with the service's own uid it builds nothing and never calls kill", "/bin/kill" not in logged(), logged())
set_uid(ok_uid)

# the wiring through the service, with the fake sudo ---------------------------------------------------------------------------------------
FAKE_BWRAP = tmp / "fake-bwrap"      # wiring only: it logs and runs what comes after `--` as the caller; the real sandbox is tests/test_sandbox.py and `make test-trainhost-user`
FAKE_BWRAP.write_text(f"""#!/bin/sh
echo "$*" >> {tmp}/fake-bwrap.log
while [ "$1" != "--" ]; do shift; done
shift
[ "$1" = /usr/bin/env ] && [ "$2" = --default-signal=TERM ] && shift 2
exec "$@"
""")
os.chmod(FAKE_BWRAP, 0o755)


def wired_launcher(e):
    one = L.SudoLauncher(e, sudo=str(FAKE), passwd=lambda n: SimpleNamespace(pw_dir=str(wired.work)), bwrap=str(FAKE_BWRAP), host=S.Host(), procs=lambda uid: [])
    one._trees = ()
    one.process_view = lambda: []
    one.containment = lambda: []      # the containment probe has its own test (tests/test_sandbox.py); the fake bwrap here contains nothing
    return one


wired = Lab("trainhost-wired-", launcher=wired_launcher)
os.chmod(wired.work, 0o3770)
LOGF.write_text("")
set_uid(ok_uid)
st, b = wired.call("POST", "/check", {"trainer": "this-laptop"})
check("POST /check probes through sudo: reachable", b["status"] == "reachable" and "outpost-train" in b["detail"], b)
job, folder = wired.bundle()
n_nonces = len(list((wired.svc.root / "nonces").iterdir()))
set_uid(own)
st, b = wired.submit(job, folder)
check("submit with the user's uid the service's own: 409 trainer_unreachable, saying why, no job, and the nonce is not spent",
      st == 409 and code(b) == "trainer_unreachable" and "own user" in b["error"]["message"] and wired.call("GET", f"/jobs/{job.id}")[0] == 404
      and len(list((wired.svc.root / "nonces").iterdir())) == n_nonces, (st, b))
set_uid(ok_uid)
LOGF.write_text("")
st, b = wired.submit(job, folder)
end = wired.wait(job.id)
log = logged().splitlines()
kills = [i for i, line in enumerate(log) if "/bin/kill -KILL -- -1" in line]
runs = [i for i, line in enumerate(log) if "/bin/sh -c" in line and "train.py" in line]
check("a run through the fake sudo: done", st == 202 and end["state"] == "done", (st, end))
check("... every command of it went through `sudo -n -u outpost-train --` (the clone, the checkout, the head, the recipe)", log and all(line.startswith("-n -u outpost-train -- ") for line in log), log[:3])
check("... the checkout was made with git's prompts and ssh off: GIT_TERMINAL_PROMPT=0 and GIT_ALLOW_PROTOCOL=file:https", any("git clone" in line and "GIT_TERMINAL_PROMPT=0" in line
      and "GIT_ALLOW_PROTOCOL=file:https" in line and "ssh" not in line.split("GIT_ALLOW_PROTOCOL=")[1].split()[0] for line in log))
check("... the user-wide kill ran before the spawn and again at the end of the phase", len(kills) >= 2 and kills[0] < runs[0] < kills[-1], (kills, runs))
bw = (tmp / "fake-bwrap.log").read_text().splitlines()
check("... the clone, the checkout, the head and the recipe each ran in the sandbox (the checkout view has a network, the recipe view none)", len(bw) >= 4 and sum("--unshare-net" in x for x in bw) == 1
      and all("--unshare-user" in x and "--new-session" in x and "--die-with-parent" not in x for x in bw), bw[:2])
check("... the repository the checkout needs is bound read-only, and git is told to trust exactly it and the checkout (safe.directory), no wildcard", str(wired.repo) in bw[0] and "safe.directory" in logged()
      and "safe.directory=*" not in logged())
check("... the exit code is the operator's own file, written outside the sudo (the recipe cannot forge it): <state>/train/<job>/train.exit holds 0",
      (wired.svc.root / job.id / "train.exit").read_text().strip() == "0")
check("... and the recipe saw only PATH, HOME, USER and LOGNAME", sorted(__import__("json").loads((wired.work / job.id / "src" / "out" / "env.json").read_text())) in (["HOME", "LOGNAME", "PATH", "USER"], ["HOME", "LC_CTYPE", "LOGNAME", "PATH", "USER"]))
LOGF.write_text("")
set_uid(ok_uid)
st, f = wired.call("POST", f"/jobs/{job.id}/fetch", {"approval": wired.approve(job, "fetch")})
check("fetch makes the user-wide kill before it reads anything", st == 200 and "/bin/kill -KILL -- -1" in logged(), (st, f))

# the sandbox is tried again right before each spawn: one that held at submit and does not now ends the job as not started
BROKEN = tmp / "box-broken"
broke = Lab("trainhost-broke-", launcher=lambda e: _broke_launcher(e))


def _broke_launcher(e):
    one = L.SudoLauncher(e, sudo=str(FAKE), passwd=lambda n: SimpleNamespace(pw_dir=str(broke.work)), bwrap=str(FAKE_BWRAP), host=S.Host(), procs=lambda uid: [])
    one._trees = ()
    one.process_view = lambda: []
    one.containment = lambda: ["bwrap went away"] if BROKEN.exists() else []
    return one


os.chmod(broke.work, 0o3770)
set_uid(ok_uid)
bj, bf = broke.bundle()
broke.svc.runner.on_prepare_step = lambda name: BROKEN.write_text("") if name == "inputs" else None      # after the submit's probe, before the first spawn
st, b = broke.submit(bj, bf)
end = broke.wait(bj.id)
check("a sandbox that held at submit and does not hold before the spawn: the job ends failed, naming the sandbox, and the recipe never ran", st == 202 and end["state"] == "failed"
      and "does not hold now" in (end["reason"] or "") and "bwrap went away" in end["reason"] and not (broke.svc.root / bj.id / "train.exit").exists()
      and not (broke.work / bj.id / "src" / "out").exists(), (st, end["state"], end["reason"]))
BROKEN.unlink()
broke.stop()
wired.stop()

# the test launcher is reachable from the constructor only ---------------------------------------------------------------------------------
check("DirectLauncher is only a Service constructor argument: cli has no option for it", not [a for a in cli.parser()._subparsers._group_actions[0].choices["serve"]._actions
      if re.search(r"launcher|sudo|direct|run.as", " ".join(a.option_strings) + a.dest, re.I)])
src = {m: inspect.getsource(m) for m in (svc_module, cli, outpost_train.local, outpost_train.fetch)}
import ast
env_lines = []
for m, s in src.items():
    lines = s.splitlines()
    env_lines += [lines[n.lineno - 1].strip() for n in ast.walk(ast.parse(s)) if isinstance(n, ast.Attribute) and n.attr == "environ"]
check("the environment is read only for PATH (a child's, the service's own) and the service token", env_lines and all("TOKEN_ENV" in line or "PATH" in line for line in env_lines), env_lines)
check("no request body key reaches the launcher or sudo", not re.search(r"body(\.get\(|\[)[\"'](launcher|sudo|run_as|python|work)", inspect.getsource(svc_module)))
os.environ["OUTPOST_TRAIN_LAUNCHER"] = "direct"
os.environ["OUTPOST_TRAIN_DIRECT"] = "1"
plain = svc_module.Service(lab.inst, say=lambda m: None)
check("a Service made without the argument runs recipes through sudo whatever the environment says", isinstance(plain.runner.launcher(lab.inst.trainer("this-laptop")), L.SudoLauncher)
      and not isinstance(plain.runner.launcher(lab.inst.trainer("this-laptop")), L.DirectLauncher) and plain.runner.launcher(lab.inst.trainer("this-laptop")).sudo == "/usr/bin/sudo")
lab.stop()
check.done()

"""The sandbox a recipe runs in (RFC-0057 step 5, the operator's order of 2026-12-27: closed by default, open only a named list).

Two parts. The first needs nothing from the machine: the argv builder (sandbox.argv), the python tree it is shown and the refusals, and the fail-closed paths of the launcher (no bwrap, a
tree that would expose a home, a sandbox that does not hold), with fake sudo and fake bwrap scripts. The second needs a working /usr/bin/bwrap with user namespaces and is SKIPPED, with a
line saying so, where there is none (CI has none): the real containment probe, a canary file, a loopback listener, and the way a stop behaves with bwrap in the chain (TERM reaches the
recipe and not bwrap, the KILL ends all of it). The real second user, and the real sudo, are `make test-trainhost-user`.
Run: cd libs/trainhost && uv run python tests/test_sandbox.py"""

import json
import os
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from helpers import Checks, scratch
from outpost_train import launcher as L, sandbox as S

check = Checks("SANDBOX")
tmp = scratch("trainhost-sandbox-")

# the builder -------------------------------------------------------------------------------------------------------------------------------------
HOST = S.Host(links=(("/bin", "usr/bin"), ("/lib", "usr/lib"), ("/lib64", "usr/lib"), ("/sbin", "usr/bin")), binds=(),
              etc=(("/etc/ssl", "/etc/ssl"), ("/run/systemd/resolve/stub-resolv.conf", "/etc/resolv.conf")))
J = "/var/lib/outpost-train/abc"
RECIPE = S.View(S.RECIPE, f"{J}/src", f"{J}/home", ("/var/lib/outpost-python/python", "/var/lib/outpost-python/venv"), inputs=f"{J}/inputs")
CHECKOUT = S.View(S.CHECKOUT, f"{J}/src", f"{J}/home", RECIPE.tree, repo="/var/lib/outpost-train/repos/r.git")
cmd = ["/bin/sh", "-c", "echo hi"]


def triples(a):
    """(option, source, destination) of every bind, symlink and tmpfs in an argv."""
    out = []
    for i, x in enumerate(a):
        if x in ("--bind", "--ro-bind", "--dev-bind", "--symlink"):
            out.append((x, a[i + 1], a[i + 2]))
        elif x in ("--tmpfs", "--proc", "--dev"):
            out.append((x, a[i + 1], a[i + 1]))
    return out


r = S.argv(RECIPE, HOST, cmd)
c = S.argv(CHECKOUT, HOST, cmd, bwrap="/opt/bwrap")
check("the outer sh ignores TERM, then execs bwrap (an ignored signal survives exec): bwrap does not die of `kill -TERM -- -1`", r[:5] == [S.SH, "-c", 'trap "" TERM; exec "$@"', "sandbox", S.BWRAP] and c[4] == "/opt/bwrap", r[:5])
check("the command runs after `--` through `env --default-signal=TERM`: the recipe gets the default TERM back and can save", r[-5:] == ["--", S.ENV, "--default-signal=TERM", *cmd][-5:] and r[r.index("--") + 1:] == [S.ENV, "--default-signal=TERM", *cmd])
check("no --die-with-parent (a live job survives a restart of the service); a new session, all capabilities dropped, a clean environment",
      "--die-with-parent" not in r and {"--new-session", "--clearenv", "--unshare-user", "--unshare-pid", "--unshare-ipc"} <= set(r) and r[r.index("--cap-drop") + 1] == "ALL")
check("the root tmpfs is remounted read-only after the binds, so nothing but src, home, /tmp and /dev/shm is writable", r.index("--remount-ro") > max(i for i, x in enumerate(r) if x == "--bind") and r[r.index("--remount-ro") + 1] == "/")
check("the recipe view has no network (--unshare-net, loopback included), the checkout view has", "--unshare-net" in r and "--unshare-net" not in c)
rw = [(s, d) for o, s, d in triples(r) if o == "--bind"]
check("recipe view: writable are this job's src and home only", rw == [(RECIPE.src, RECIPE.src), (RECIPE.home, RECIPE.home)], rw)
check("recipe view: read-only are /usr, the python tree and inputs; the root links are the host's own; /tmp is a private tmpfs; /proc and /dev are new",
      ("--ro-bind", "/usr", "/usr") in triples(r) and all(("--ro-bind", d, d) in triples(r) for d in RECIPE.tree) and ("--ro-bind", RECIPE.inputs, RECIPE.inputs) in triples(r)
      and ("--symlink", "usr/bin", "/bin") in triples(r) and ("--tmpfs", "/tmp", "/tmp") in triples(r) and ("--proc", "/proc", "/proc") in triples(r) and ("--dev", "/dev", "/dev") in triples(r))  # tmp-ok: the sandbox's own /tmp, a path inside the recipe's view
mounted = {d for o, s, d in triples(r) if o != "--symlink"}
check("recipe view: nothing of /etc, /home, /work, /root, /run, /var itself, no docker socket, never `/`, no other job's folder",
      not any(d == "/" or d.startswith(("/etc", "/home", "/work", "/root", "/run", "/var/run")) or d in ("/var", "/var/lib", "/var/lib/outpost-train") for d in mounted)
      and all(d.startswith(("/usr", "/tmp", "/proc", "/dev", J, "/var/lib/outpost-python")) for d in mounted), sorted(mounted))  # tmp-ok: the sandbox's own /tmp, a path inside the recipe's view
check("checkout view: src is writable, home is read-only, there is no inputs folder, the CA certificates and the resolver file are bound, and the repository read-only at its own path",
      [(s, d) for o, s, d in triples(c) if o == "--bind"] == [(CHECKOUT.src, CHECKOUT.src)] and ("--ro-bind", CHECKOUT.home, CHECKOUT.home) in triples(c)
      and not any("inputs" in d for _, _, d in triples(c)) and ("--ro-bind", "/etc/ssl", "/etc/ssl") in triples(c) and ("--ro-bind", "/run/systemd/resolve/stub-resolv.conf", "/etc/resolv.conf") in triples(c)
      and ("--ro-bind", CHECKOUT.repo, CHECKOUT.repo) in triples(c))
check("the recipe view binds no /etc file and no repository, whatever the host has", not any(d.startswith("/etc") for d in mounted) and CHECKOUT.repo not in r)
check("the builder is pure: the same view, the same argv; GPU devices are none unless the view names them (not built)", S.argv(RECIPE, HOST, cmd) == r and RECIPE.devices == () and "--dev-bind" not in r)
for label, bad in (("a relative src", S.View(S.RECIPE, "src", RECIPE.home, RECIPE.tree)), ("a `..` in a path", S.View(S.RECIPE, f"{J}/../x", RECIPE.home, RECIPE.tree)),
                   ("`/` as the tree", S.View(S.RECIPE, RECIPE.src, RECIPE.home, ("/",))), ("a top-level folder as the tree", S.View(S.RECIPE, RECIPE.src, RECIPE.home, ("/var",))),
                   ("an unknown phase", S.View("both", RECIPE.src, RECIPE.home, RECIPE.tree))):
    try:
        S.argv(bad, HOST, cmd)
        check(f"the builder refuses {label}", False)
    except S.Refused:
        check(f"the builder refuses {label}", True)
check("a repo is a path or file:// URL or https; repo_path says which", S.repo_path("file:///srv/r.git") == "/srv/r.git" and S.repo_path("/srv/r") == "/srv/r" and S.repo_path("https://h/x.git") is None)

# the python tree ---------------------------------------------------------------------------------------------------------------------------------
base = tmp / "py"
(base / "python" / "cpython-3.12.1" / "bin").mkdir(parents=True)
(base / "python" / "cpython-3.12.1" / "bin" / "python3.12").write_text("")
os.symlink(str(base / "python" / "cpython-3.12.1"), base / "python" / "cpython-3.12")
(base / "venv" / "bin").mkdir(parents=True)
(base / "venv" / "pyvenv.cfg").write_text("home = x\n")
os.symlink(str(base / "python" / "cpython-3.12" / "bin" / "python3.12"), base / "venv" / "bin" / "python")
got = S.python_tree(str(base / "venv" / "bin" / "python"), never=())
check("python_tree: the venv and the python folder the link goes through (so the link can be followed), nothing above them", got == (str(base / "python"), str(base / "venv")), got)
check("python_tree: a system python under /usr needs no folder of its own", S.python_tree("/usr/bin/python3", never=()) == ())
for label, py, kw in (("a python in a home", "/home/someone/.local/share/uv/python/cpython/bin/python3", {}), ("a python in /root", "/root/venv/bin/python", {}), ("a python in /tmp", "/tmp/venv/bin/python", {}),  # tmp-ok: the sandbox's own /tmp, a path inside the recipe's view
                      ("a python in /work", "/work/x/venv/bin/python", {}), ("a python at `/`", "/python", {}), ("a python in a top-level folder", "/opt/python", {}),
                      ("a relative path", "venv/bin/python", {}),
                      ("a folder that holds a home", "/srv2/data/venv/bin/python", {"homes": ["/srv2/data/venv/bin/home-of-a-user"]}),
                      ("a folder that holds the work folder", "/var/lib/venv/bin/python", {"keep_out": ["/var/lib/venv/work"]}),
                      ("a folder inside the work folder", "/var/lib/outpost-train/venv/bin/python", {"keep_out": ["/var/lib/outpost-train"]})):
    try:
        S.python_tree(py, **kw)
        check(f"python_tree refuses {label}", False, py)
    except S.Refused as e:
        check(f"python_tree refuses {label}", True, str(e)[:100])
check("python_tree: /var/lib/outpost-python (the guide's place) is accepted beside the work folder", S.python_tree("/var/lib/outpost-nowhere/venv/bin/python", keep_out=["/var/lib/outpost-train"], homes=["/home/x"]) == ("/var/lib/outpost-nowhere/venv",))

# fail closed: fake sudo and fake bwrap -------------------------------------------------------------------------------------------------------
FAKE_SUDO = tmp / "fake-sudo"
FAKE_SUDO.write_text('#!/bin/sh\nshift 4\nexec "$@"\n')
os.chmod(FAKE_SUDO, 0o755)
LEAKY = tmp / "leaky-bwrap"       # a bwrap that contains nothing: it runs the command as it is
LEAKY.write_text('#!/bin/sh\nwhile [ "$1" != "--" ]; do shift; done\nshift\n[ "$1" = /usr/bin/env ] && [ "$2" = --default-signal=TERM ] && shift 2\nexec "$@"\n')
os.chmod(LEAKY, 0o755)
work = tmp / "work"
work.mkdir()
os.chmod(work, 0o3770)
entry = SimpleNamespace(name="t", run_as="outpost-train", python=sys.executable, work=str(work))
mk = lambda **kw: L.SudoLauncher(entry, sudo=str(FAKE_SUDO), homes=[], host=S.Host(), **kw)      # noqa: E731
check("no bwrap: the entry cannot run a job, the reason names bubblewrap", any("bubblewrap" in p for p in mk(bwrap=str(tmp / "no-bwrap")).containment()), mk(bwrap=str(tmp / "no-bwrap")).containment())
check("a missing bwrap is in probe's list too (never a crash)", any("bubblewrap" in p for p in mk(bwrap="/nonexistent/bwrap").containment()))
home_entry = SimpleNamespace(**{**entry.__dict__, "python": "/home/someone/venv/bin/python"})
check("a python tree that would expose a home: the entry cannot run a job", any("/home" in p for p in L.SudoLauncher(home_entry, sudo=str(FAKE_SUDO), homes=[], host=S.Host(), bwrap=str(LEAKY)).containment()))
leaky = mk(bwrap=str(LEAKY))
leaky._trees = ()
problems = leaky.containment()
check("a sandbox that does not hold (a bwrap that hides nothing): the canary is opened, the loopback listener reached, /home seen: refused, saying so", sum("does not hold" in p for p in problems) >= 3
      and any("outside its folders" in p for p in problems) and any("network" in p for p in problems), problems)
check("... and the probe leaves no folder behind", list(work.iterdir()) == [], list(work.iterdir()))
failing = tmp / "failing-bwrap"
failing.write_text('#!/bin/sh\necho "bwrap: No permissions to create new namespace" >&2\nexit 1\n')
os.chmod(failing, 0o755)
nons = mk(bwrap=str(failing))
nons._trees = ()
check("a bwrap that cannot start (no user namespaces): refused with bwrap's own words", any("does not start" in p and "namespace" in p for p in nons.containment()), nons.containment())
check("the launcher has no way to turn the sandbox off: no constructor argument or attribute that names it, and probe() always asks containment()",
      not [a for a in L.SudoLauncher.__init__.__code__.co_varnames[:L.SudoLauncher.__init__.__code__.co_argcount] if a in ("sandbox", "contained", "unsafe", "off", "disable")]
      and "self.containment()" in __import__("inspect").getsource(L.SudoLauncher.probe))
cmd_u = leaky.user_command("/w/j/src", "/w/j/home", "/py/bin/python", "train.py", [])
wrapped = leaky.contain(cmd_u, S.RECIPE, "/w/j")
check("contain: sudo -n -u <user> -- first, then the sandbox, then the user's command", wrapped[:5] == [str(FAKE_SUDO), "-n", "-u", "outpost-train", "--"] and wrapped[5:8] == [S.SH, "-c", S.OUTER]
      and wrapped[-len(cmd_u):] == cmd_u, wrapped[:9])
check("the recipe's PATH is fixed (nothing of the service's own), not the service's", cmd_u[4] == "/usr/bin:/bin" and L.DirectLauncher(entry).path == os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"))

# round 2: keep-out folders, the process view, nested namespaces, /usr/local, writes, the repository ------------------------------------------------------
state, key_dir = tmp / "st" / "state", tmp / "keys"
for d in (state, key_dir, tmp / "venvs" / "x" / "bin"):
    d.mkdir(parents=True, exist_ok=True)
os.symlink(str(state.parent), tmp / "via-link")
(tmp / "venvs" / "x" / "pyvenv.cfg").write_text("home = x\n")
keep = [str(state), str(tmp / "st"), str(key_dir)]
for label, py in (("holds the state folder", str(tmp / "st" / "venv" / "bin" / "python")), ("sits inside the state folder", str(state / "venv" / "bin" / "python")),
                  ("sits inside a key folder", str(key_dir / "venv" / "bin" / "python")), ("reaches the state folder through a link", str(tmp / "via-link" / "state" / "venv" / "bin" / "python"))):
    try:
        S.python_tree(py, keep_out=keep, never=())
        check(f"python_tree refuses a python tree that {label}", False, py)
    except S.Refused as e:
        check(f"python_tree refuses a python tree that {label}", True, str(e)[:80])
(state / "venv" / "bin").mkdir(parents=True)
(state / "venv" / "pyvenv.cfg").write_text("home = /usr/bin\n")
os.symlink("/usr/bin/python3", state / "venv" / "bin" / "python")      # the file itself is in /usr: only the venv folder, reached through a link, is in the state
(tmp / "links").mkdir()
os.symlink(str(tmp / "st"), tmp / "links" / "via2")
try:
    S.python_tree(str(tmp / "links" / "via2" / "state" / "venv" / "bin" / "python"), keep_out=[str(state)], never=())
    check("python_tree refuses a venv folder that reaches the state only through a link (both sides resolved)", False)
except S.Refused:
    check("python_tree refuses a venv folder that reaches the state only through a link (both sides resolved)", True)
link_keep = [str(tmp / "via-link" / "state")]
try:
    S.python_tree(str(state / "venv" / "bin" / "python"), keep_out=link_keep, never=())
    check("python_tree resolves the keep-out folder's links too (the other side)", False)
except S.Refused:
    check("python_tree resolves the keep-out folder's links too (the other side)", True)
check("python_tree accepts a folder beside them", S.python_tree(str(tmp / "venvs" / "x" / "bin" / "python"), keep_out=keep, never=()) == (str(tmp / "venvs" / "x"),))
from outpost_train.service import Service
from helpers import Lab
keeper = Lab("trainhost-keep-")
check("the service names its keep-out folders: the state, the data, the installation's folder and the keys' folders", set(Service._keep_out(keeper.svc)) == {str(keeper.svc.root.parent), str(keeper.inst.data), str(keeper.tmp)},
      (Service._keep_out(keeper.svc), keeper.svc.root.parent, keeper.inst.data))
plain = Service(keeper.inst, say=lambda m: None)
check("... and the launcher a plain service makes for an entry carries them", set(plain.runner.launcher(keeper.inst.trainer("this-laptop")).keep_out) == set(Service._keep_out(plain)) and plain.runner.launcher(keeper.inst.trainer("this-laptop")).keep_out)
keeper.stop()

# the processes the service can see (hidepid, ProtectProc)
seeing = L.SudoLauncher(entry, sudo=str(FAKE_SUDO), homes=[], host=S.Host(), procs=lambda uid: [1])
blind = L.SudoLauncher(entry, sudo=str(FAKE_SUDO), homes=[], host=S.Host(), procs=lambda uid: [])
seeing.uid = blind.uid = 4242
check("process_view: a /proc that shows the user's short process is fine", seeing.process_view() == [], seeing.process_view())
check("process_view: a /proc that hides it makes the entry unusable, saying hidepid", any("hidepid" in p for p in blind.process_view()), blind.process_view())
check("probe() asks process_view: a blind launcher is not reachable", "self.process_view()" in __import__("inspect").getsource(L.SudoLauncher.probe))

# nested user namespaces, /usr/local, writes, the state folder
check("both views drop the right to make a user namespace: --disable-userns follows --unshare-user", all(a.index("--disable-userns") == a.index("--unshare-user") + 1 for a in (r, c)))
check("without /usr/local on the host nothing is mounted there; with it, an empty tmpfs before the binds and read-only after them",
      "/usr/local" not in r and (lambda a: a.index("--tmpfs") < a.index("--remount-ro") and ("--tmpfs", "/usr/local", "/usr/local") in triples(a) and a[a.index("--remount-ro", a.index("--tmpfs", a.index("/usr/local"))) + 1] == "/usr/local"
      and a.index("/var/lib/outpost-python/venv") > a.index("/usr/local"))(S.argv(RECIPE, S.Host(usr_local=True), cmd)), S.argv(RECIPE, S.Host(usr_local=True), cmd)[:30])
check("... in the checkout view too", ("--tmpfs", "/usr/local", "/usr/local") in triples(S.argv(CHECKOUT, S.Host(usr_local=True), cmd)))
under = S.View(S.RECIPE, RECIPE.src, RECIPE.home, ("/usr/local/py/3.12",), inputs=RECIPE.inputs)
ua = S.argv(under, S.Host(usr_local=True), cmd)
check("a python that really lives in /usr/local: only its own folder is bound back, after the empty mount", ua.index("/usr/local/py/3.12") > ua.index("--tmpfs") and ("--ro-bind", "/usr/local/py/3.12", "/usr/local/py/3.12") in triples(ua))
check("python_tree keeps a folder under /usr/local and refuses all of it", S.python_tree("/usr/local/py/3.12/bin/python", never=()) == ("/usr/local/py/3.12",))
for whole in ("/usr/local/bin/python3", "/usr/local/python3"):
    try:
        S.python_tree(whole, never=())
        check(f"python_tree refuses a python that would show all of /usr/local ({whole})", False)
    except S.Refused:
        check(f"python_tree refuses a python that would show all of /usr/local ({whole})", True)
fake_root = tmp / "rootfs"
(fake_root / "usr" / "local").mkdir(parents=True)
check("host_layout: a real /usr/local is seen, none and a link are not", S.host_layout(str(fake_root)).usr_local is True and S.host_layout(str(tmp / "empty-root")).usr_local is False)

# the probe asks for more than reading: writes, the state folder, a nested namespace (a bwrap that hides nothing is refused for each)
rep = leaky.containment()
check("a bwrap that hides nothing: the recipe wrote the python tree and inputs, which must be read-only", any("wrote" in p and "inputs" in p for p in rep), rep)
check("... and made a user namespace of its own, which the probe names", any("user namespace" in p for p in rep), rep)
sees_state = L.SudoLauncher(entry, sudo=str(FAKE_SUDO), homes=[], host=S.Host(), bwrap=str(LEAKY), keep_out=[str(key_dir)])
sees_state._trees = ()
check("... and sees the keys' folder, named in the problem (the service's state is looked for the same way)", any(str(key_dir) in p for p in sees_state.containment()), sees_state.containment())
import subprocess as sp
ro = sp.run([sys.executable, "-c", L.PROBE_SCRIPT, json.dumps({"canary": "/nonexistent", "port": 1, "phase": "checkout", "look": [], "readonly": [str(tmp)], "writable": ["/proc/nowhere", str(tmp)]})], capture_output=True, text=True)
got = json.loads(ro.stdout)
check("the probe script reports a folder that should be writable and is not, and one that should not be and is", got["not_written"] == ["/proc/nowhere"] and got["wrote"] == [str(tmp)], got)
nouserns = tmp / "old-bwrap"
nouserns.write_text('#!/bin/sh\necho "bwrap: Unknown option --disable-userns" >&2\nexit 1\n')
os.chmod(nouserns, 0o755)
old = L.SudoLauncher(entry, sudo=str(FAKE_SUDO), homes=[], host=S.Host(), bwrap=str(nouserns))
old._trees = ()
check("a bwrap that does not know --disable-userns: fail closed, with its own words", any("disable-userns" in p and "does not start" in p for p in old.containment()), old.containment())

# a `file` repository: any absolute path, but not the whole machine or the service's own folders
work_root = tmp / "work-repos"
jobdir = work_root / ("ab" * 32)
(jobdir / "src").mkdir(parents=True)
(work_root / "repos" / "r.git" / "objects").mkdir(parents=True)
(work_root / "repos" / "r.git" / "HEAD").write_text("ref: refs/heads/main\n")
ok_repo = tmp / "plain-repo"
(ok_repo / ".git").mkdir(parents=True)
(key_dir / "oops" / ".git").mkdir(parents=True)
(state / "train-repo" / ".git").mkdir(parents=True)
(tmp / "not-git").mkdir()
rr = lambda path, **kw: S.repo_refusal(str(path), keep_out=[str(state), str(key_dir)], work=str(work_root), **kw)      # noqa: E731
for label, path, bad in (("`/`", "/", True), ("a top-level folder", "/var", True), ("a folder inside the state", state / "train-repo", True), ("a folder that holds the state", tmp / "st", True),
                         ("a folder inside a key folder", key_dir / "oops", True), ("the work folder", work_root, True), ("a folder that holds the work folder", tmp, True), ("a job folder", jobdir, True),
                         ("a folder inside a job folder", jobdir / "src", True), ("a folder that is not a git repository", tmp / "not-git", True), ("a path that is not there", tmp / "nowhere", True),
                         ("a bare repository under the work folder but not in a job folder (the guide's repos/)", work_root / "repos" / "r.git", False), ("an ordinary repository elsewhere", ok_repo, False)):
    why = rr(path)
    check(f"repo_refusal {'refuses' if bad else 'allows'} {label}", bool(why) == bad, why)
repo_lab = Lab("trainhost-repo-", launcher=lambda e: L.DirectLauncher(e, keep_out=[str(state)]))
job_r, folder_r = repo_lab.bundle(repo_lab.spec())
spec_bad = repo_lab.spec()
spec_bad["recipe"]["repo"] = str(tmp / "not-git")
job_b, folder_b = repo_lab.bundle(spec_bad)
st_b, body_b = repo_lab.submit(job_b, folder_b)
check("submit of a `file` repository that is not a git repository: 422 bad_repo, nothing spent", st_b == 422 and (body_b.get("error") or {}).get("code") == "bad_repo", (st_b, body_b))
spec_state = repo_lab.spec()
spec_state["recipe"]["repo"] = str(state / "train-repo")
job_s, folder_s = repo_lab.bundle(spec_state)
st_s, body_s = repo_lab.submit(job_s, folder_s)
check("submit of a repository inside the state folder: 422 bad_repo", st_s == 422 and (body_s.get("error") or {}).get("code") == "bad_repo" and "state" in body_s["error"]["message"], (st_s, body_s))
st_g, body_g = repo_lab.submit(job_r, folder_r)
check("... and an ordinary repository is still accepted", st_g == 202, (st_g, body_g))
repo_lab.wait(job_r.id)
repo_lab.stop()

# the real sandbox, where there is one ---------------------------------------------------------------------------------------------------
def bwrap_works():
    if not os.access(S.BWRAP, os.X_OK):
        return False
    try:
        return subprocess.run(S.argv(S.View(S.RECIPE, str(work), str(work), ()), S.host_layout(), ["/usr/bin/true"]), capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


if not bwrap_works():
    print("SKIP the real-sandbox part: no working /usr/bin/bwrap with user namespaces here (the containment probe, the canary, the loopback listener and the stop behaviour are run on a machine that has it)")
    check.done()

real = L.SudoLauncher(entry, sudo=str(FAKE_SUDO), homes=[], host=S.host_layout())
real._trees = S.python_tree(sys.executable, never=())
problems = real.containment()
check("REAL bwrap: the containment probe passes for a recipe view and a checkout view (python runs, the canary cannot be opened, no loopback, no outside address, /home not there, git runs)", problems == [], problems)
check("... and it left no folder in the work folder", list(work.iterdir()) == [], list(work.iterdir()))

job = work / "job"
for n in ("src", "home", "inputs"):
    (job / n).mkdir(parents=True)
(job / "inputs" / "in.txt").write_text("input")
(job / "outside.txt").write_text("secret")
RECIPE_PY = '''
import json, os, signal, socket, subprocess, sys, time
mode, job = sys.argv[1], sys.argv[2]
if mode == "see":
    out = {}
    def t(name, f):
        try:
            f()
            out[name] = "yes"
        except Exception as e:
            out[name] = type(e).__name__
    t("read inputs", lambda: open(job + "/inputs/in.txt").read())
    t("write inputs", lambda: open(job + "/inputs/new", "w").close())
    t("read outside", lambda: open(job + "/outside.txt").read())
    t("write src", lambda: open(job + "/src/w", "w").close())
    t("write home", lambda: open(job + "/home/w", "w").close())
    t("write tmp", lambda: open("/tmp/w", "w").close())  # tmp-ok: the sandbox's own /tmp, a path inside the recipe's view
    t("write usr", lambda: open("/usr/w", "w").close())
    t("write root", lambda: open(os.path.dirname(job) + "/w", "w").close())
    t("list etc", lambda: os.listdir("/etc") or (_ for _ in ()).throw(FileNotFoundError()))
    out["siblings"] = sorted(os.listdir(os.path.dirname(job)))
    out["job"] = sorted(os.listdir(job))
    out["root"] = sorted(os.listdir("/"))
    out["pid"] = os.getpid()
    out["shm"] = sorted(os.listdir("/dev/shm"))
    import ctypes, getpass
    out["userns"] = ctypes.CDLL(None, use_errno=True).unshare(0x10000000)
    out["user"] = getpass.getuser()
    out["tilde"] = os.path.expanduser("~")
    out["usr_local"] = sorted(os.listdir("/usr/local")) if os.path.isdir("/usr/local") else "none"
    out["sys"] = os.path.exists("/sys/class")
    print(json.dumps(out))
elif mode == "onterm":
    def saved(*_):
        time.sleep(1.5)
        open(job + "/src/term.txt", "w").write("saved")
        sys.exit(0)
    signal.signal(signal.SIGTERM, saved)
    open(job + "/src/ready", "w").write("1")
    time.sleep(120)
elif mode == "plain":
    open(job + "/src/ready", "w").write("1")
    time.sleep(120)
elif mode == "ignore":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    subprocess.Popen(["/usr/bin/sleep", "120"], start_new_session=True)
    open(job + "/src/ready", "w").write("1")
    time.sleep(120)
'''
(job / "src" / "r.py").write_text(RECIPE_PY)


def spawn(mode):
    for f in ("ready", "term.txt"):
        (job / "src" / f).unlink(missing_ok=True)
    argv = real.contain(real.user_command(job / "src", job / "home", sys.executable, "r.py", [mode, str(job)]), S.RECIPE, job)
    return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)


def ready():
    for _ in range(100):
        if (job / "src" / "ready").exists():
            return True
        time.sleep(0.1)
    return False


def below(pid):
    """`pid` itself (the outer bwrap) and every descendant, bwrap's own pid 1 and the recipe included: what `kill -- -1` as the user reaches."""
    kids = {}
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                kids.setdefault(int(p.joinpath("stat").read_text().rsplit(")", 1)[1].split()[1]), []).append(int(p.name))
            except (OSError, IndexError):
                pass
    out, todo = [pid], [pid]
    while todo:
        for k in kids.get(todo.pop(), []):
            out.append(k)
            todo.append(k)
    return out


def alive(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


p = spawn("see")
text, _ = p.communicate(timeout=30)
saw = json.loads(text.strip().splitlines()[-1])
check("REAL: the recipe reads its inputs and cannot write them", saw["read inputs"] == "yes" and saw["write inputs"] != "yes", saw)
check("REAL: it cannot read a file in its own job folder outside src, home and inputs", saw["read outside"] == "FileNotFoundError", saw)
check("REAL: it writes src, home and /tmp, and not /usr", [saw[k] for k in ("write src", "write home", "write tmp")] == ["yes"] * 3 and saw["write usr"] != "yes" and saw["write root"] != "yes", saw)
check("REAL: it sees no /etc, no /home, no /work, no other job (only this job's three folders), and is pid 2 or so in a pid namespace of its own",
      saw["list etc"] != "yes" and set(saw["root"]) <= {"usr", "bin", "lib", "lib64", "sbin", "tmp", "proc", "dev", str(job).split("/")[1], *(d.split("/")[1] for d in real._trees)} and saw["siblings"] == ["job"] and saw["job"] == ["home", "inputs", "src"] and saw["pid"] < 20, saw)
check("REAL: a nested user namespace is refused (--disable-userns), and /sys is not there", saw["userns"] == -1 and saw["sys"] is False, (saw["userns"], saw["sys"]))
check("REAL: /usr/local shows nothing (or is not there)", saw["usr_local"] in ([], "none"), saw["usr_local"])
check("REAL: getpass.getuser() is the run-as name (USER and LOGNAME, no /etc/passwd) and ~ is the job's home", saw["user"] == "outpost-train" and saw["tilde"] == str(job / "home"), (saw["user"], saw["tilde"]))
check("REAL: /dev/shm is its own and empty", saw["shm"] == [], saw["shm"])

p = spawn("onterm")
check("REAL: the saving recipe is up", ready())
pids = below(p.pid)
for k in pids:
    os.kill(k, 15)
time.sleep(0.6)
check("REAL: after `kill -TERM` to every process (as `kill -TERM -- -1` does) bwrap is still there, and the recipe has not yet saved: it has its grace period", p.poll() is None and not (job / "src" / "term.txt").exists(), (p.poll(), pids))
rc = p.wait(timeout=20)
check("REAL: the recipe saved on SIGTERM, then the chain ended with its exit code 0", rc == 0 and (job / "src" / "term.txt").read_text() == "saved", rc)

p = spawn("plain")
check("REAL: the plain recipe is up", ready())
for k in below(p.pid):
    os.kill(k, 15)
rc = p.wait(timeout=20)
check("REAL: a recipe with no handler dies of the TERM at once (the default is back inside), not left for the KILL", rc != 0 and rc is not None, rc)

p = spawn("ignore")
check("REAL: the TERM-ignoring recipe, with a setsid child, is up", ready())
pids = below(p.pid)
for k in pids:
    os.kill(k, 15)
time.sleep(1.0)
check("REAL: a recipe that ignores TERM and its setsid child are still alive after the TERM", p.poll() is None and sum(alive(k) for k in pids) >= 3, [(k, alive(k)) for k in pids])
for k in below(p.pid):
    os.kill(k, 9)
rc = p.wait(timeout=20)
time.sleep(0.5)
check("REAL: the KILL to every process ends the chain: the recipe, its setsid child, bwrap and its pid 1", p.returncode is not None and not any(alive(k) for k in pids), [(k, alive(k)) for k in pids])
check.done()

"""Who a recipe runs as (RFC-0057 step 5, the run-as design, the operator's order of 2026-12-26: "training code runs as another user used only for this").

The service stays the operator's and keeps the keys. A local entry names `run_as`, a user that exists only for this; the recipe and its git checkout run as that user through
`/usr/bin/sudo -n -u <run_as> --` (always -n: a password prompt must fail, never wait). There is no launcher that runs a recipe as the operator in production: `SudoLauncher` is
the only one the service builds, and an entry with no `run_as` is refused when the installation is read. `DirectLauncher` runs the recipe as the calling user and exists for the
tests alone: only a Service's constructor takes one (`launcher=`), and no installation key, command-line option, environment variable or HTTP call reaches it (tests/test_run_as.py).

    probe()      the reasons the entry cannot run a job now, each from a call made as that user (sudo -n, 5 s): its uid is not 0 and not the service's own, its python runs, the work
                 folder is writable by both, /bin/kill is allowed, the sandbox holds (a canary, a loopback listener)
    wrap(cmd)    the argv that runs `cmd` as that user (probes and kills: nothing of a recipe)
    contain(cmd, phase, jobdir)   the argv that runs `cmd` as that user inside the sandbox of sandbox.py: all that a job runs goes through it. containment() is the probe of it
    term(pgid)   SIGTERM to every process of that user (`kill -TERM -- -1`); DirectLauncher, the tests', signals the process group
    kill_all()   `kill -KILL -- -1` as that user: every process of the user, a setsid child too. Both are built by one builder, only from a probed uid that is neither the service's own nor 0 (`kill_all_argv`)

`kill -1` as the operator's own user would end the operator's session, so the guard is the one thing here that must never be wrong. Standard library only."""

import json
import os
import pwd
import shutil
import socket
import stat
import subprocess
import threading
import time

from . import sandbox

SUDO = "/usr/bin/sudo"
ENV = "/usr/bin/env"
SH = "/bin/sh"
ID = "/usr/bin/id"
KILL = "/bin/kill"
TEST = "/usr/bin/test"
PROBE_TIMEOUT_S = 5.0
# cd into the checkout, then drop everything but PATH, HOME and the run-as name (USER, LOGNAME: getpass.getuser() works with no /etc/passwd) (`env -i` after the shell, which adds PWD and SHLVL of its own)
RUN = 'cd "$0" && p=$1 && h=$2 && u=$3 && shift 3 && exec /usr/bin/env -i PATH="$p" HOME="$h" USER="$u" LOGNAME="$u" "$@"'


# what the sandbox is asked, from inside it, as the run-as user: the canary is a file the service made outside every folder the view binds, the listener is the service's own loopback port
PROBE_SCRIPT = """
import ctypes, json, os, socket, subprocess, sys
cfg = json.loads(sys.argv[1])
def can(f):
    try:
        f()
        return True
    except Exception:
        return False
def tcp(host, port):
    return can(lambda: socket.create_connection((host, port), timeout=2).close())
def writes(d):
    path = os.path.join(d, ".probe-write")
    open(path, "w").close()
    os.unlink(path)
r = {"python": 6 * 7, "canary": can(lambda: open(cfg["canary"], "rb").close()), "git": can(lambda: subprocess.run(["/usr/bin/git", "--version"], check=True, capture_output=True)),
     "folders": [p for p in cfg["look"] if os.path.exists(p)], "wrote": [p for p in cfg["readonly"] if can(lambda p=p: writes(p))], "not_written": [p for p in cfg["writable"] if not can(lambda p=p: writes(p))],
     "userns": ctypes.CDLL(None, use_errno=True).unshare(0x10000000) == 0}
if cfg["phase"] == "recipe":
    r["loopback"], r["outside"] = tcp("127.0.0.1", cfg["port"]), tcp("192.0.2.1", 9)
print(json.dumps(r))
"""

PROBE_LOOK = ("/home", "/work", "/root", "/run", "/etc/passwd", "/etc/shadow", "/var/run/docker.sock", "/var/log")


class KillGuard(Exception):
    """A user-wide kill that must not be built."""


def parse_uid(text) -> int | None:
    """The uid `id -u` printed, or None for anything else (a sudo message, an empty answer, a number with a sign or a space inside)."""
    if not isinstance(text, str):
        return None
    word = text.strip()
    return int(word) if word.isascii() and word.isdigit() and len(word) <= 10 else None


def kill_all_argv(sudo: str, run_as: str, uid, sig: str = "KILL") -> list:
    """`sudo -n -u <run_as> -- /bin/kill -<sig> -- -1` (TERM or KILL), only for a probed uid that is an integer, not 0 and not the service's own (real or effective)."""
    if sig not in ("TERM", "KILL"):
        raise KillGuard(f"{sig!r} is not a signal this builder makes")
    if isinstance(uid, bool) or not isinstance(uid, int):
        raise KillGuard(f"the uid of {run_as!r} was not probed (got {uid!r}): no user-wide kill")
    if uid <= 0:
        raise KillGuard(f"{run_as!r} has uid {uid}: a user-wide kill as root or a bad uid is never built")
    if uid in (os.getuid(), os.geteuid()):
        raise KillGuard(f"{run_as!r} has the service's own uid {uid}: `kill -1` would end the operator's own processes")
    if not isinstance(run_as, str) or not run_as or run_as.startswith("-"):
        raise KillGuard(f"{run_as!r} is not a user name")
    return [sudo, "-n", "-u", run_as, "--", KILL, f"-{sig}", "--", "-1"]


def user_pids(uid: int) -> list:
    """The live processes (not zombies) whose real, effective or saved uid is `uid`, read from /proc (`ps` where there is none): the service can see every process of that user, a sandbox's
    pid namespace and the setsid children included, since they have their host pids and uid."""
    out = []
    try:
        names = os.listdir("/proc")
    except OSError:
        names = None
    if names is not None:
        for name in names:
            if not name.isdigit():
                continue
            try:
                lines = open(f"/proc/{name}/status").read().splitlines()
            except OSError:
                continue
            state = next((l.split()[1] for l in lines if l.startswith("State:")), "?")
            ids = next((l.split()[1:4] for l in lines if l.startswith("Uid:")), [])
            if state != "Z" and str(uid) in ids:
                out.append(int(name))
        return out
    done = subprocess.run(["ps", "-U", str(uid), "-o", "pid=,stat="], capture_output=True, text=True, timeout=5)
    return [int(l.split()[0]) for l in done.stdout.splitlines() if l.split() and not l.split()[1].startswith("Z")]


def _run(argv, timeout=PROBE_TIMEOUT_S) -> tuple:
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, env={"PATH": "/usr/bin:/bin"})
    except subprocess.TimeoutExpired:
        return 124, "", f"no answer in {timeout:g} s"
    except OSError as e:
        return 127, "", f"{type(e).__name__}: {e}"
    return done.returncode, done.stdout, done.stderr


class SudoLauncher:
    settle_s = 0.3          # how long a user-wide kill is given before the user is asked whether anything is left

    path = "/usr/bin:/bin"      # the recipe's PATH: nothing of the service's own (a home's shims, a venv) is passed on

    def __init__(self, entry, sudo: str = SUDO, passwd=pwd.getpwnam, bwrap: str = sandbox.BWRAP, host=None, homes=None, procs=user_pids, keep_out=()):
        """`sudo`, `passwd` (the user lookup), `bwrap`, `host` (the machine's layout) and `homes` (the machine's home folders) are for the tests: arguments of this constructor, which the
        service's own constructor takes only as a launcher factory. Nothing turns the sandbox off."""
        self.entry, self.sudo, self.passwd, self.bwrap = entry, sudo, passwd, bwrap
        self._host, self._homes, self._trees, self._procs = host, homes, None, procs
        self.keep_out = tuple(str(k) for k in keep_out)      # folders a recipe is never shown and a python tree never holds: the state, the data, the installation's and the keys' folders
        self.uid: int | None = None
        self._turn = threading.RLock()      # a call as the user at a time: the kill check must not see (nor the kill land on) a probe the service itself is running

    def prefix(self) -> list:
        return [self.sudo, "-n", "-u", self.entry.run_as, "--"]

    def wrap(self, cmd: list) -> list:
        return self.prefix() + cmd

    def tree(self) -> tuple:
        """The folders the entry's python needs (sandbox.python_tree), or sandbox.Refused."""
        if self._trees is None:
            homes = self._homes if self._homes is not None else [p.pw_dir for p in pwd.getpwall()]
            self._trees = sandbox.python_tree(self.entry.python, homes, (self.entry.work, *self.keep_out))
        return self._trees

    @staticmethod
    def folder_problem(path) -> str | None:
        """Why a folder just made inside the work folder cannot hold a job (its group and mode come only from the work folder's setgid and the service's umask), or None."""
        mode = os.stat(path).st_mode
        if not mode & stat.S_ISGID:
            return f"{path} did not take the work folder's group (no setgid bit): the work folder must be mode 3770"
        if mode & 0o050 != 0o050:
            return f"{path} came out as mode {mode & 0o7777:04o}: the service's umask must leave its group read and search (use 022 or 027)"
        return None

    def contain(self, cmd: list, phase: str, jobdir, repo: str | None = None) -> list:
        """`cmd` as the user inside the phase's view of this job's folder (sandbox.argv); sandbox.Refused when the entry's python tree must not be shown."""
        jobdir = str(jobdir)
        view = sandbox.View(phase, src=f"{jobdir}/src", home=f"{jobdir}/home", tree=self.tree(), inputs=f"{jobdir}/inputs" if phase == sandbox.RECIPE else None, repo=repo)
        return self.wrap(sandbox.argv(view, self._host or sandbox.host_layout(), cmd, self.bwrap))

    def process_view(self) -> list:
        """The reasons `anything_left` cannot be trusted: a short process is started as the user and the count from /proc (user_pids) must see it. A /proc that hides other users'
        processes (hidepid, ProtectProc) would otherwise say "none left" for a user that has some."""
        if not isinstance(self.uid, int):
            return ["the user's uid was not probed"]
        try:
            with self._turn:
                p = subprocess.Popen(self.prefix() + ["/usr/bin/sleep", "0.6"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={"PATH": "/usr/bin:/bin"})
                seen = False
                end = time.time() + 0.55
                while time.time() < end and not seen:
                    seen = bool(self._procs(self.uid))
                    time.sleep(0.02)
                p.wait(timeout=10)
        except (OSError, subprocess.SubprocessError) as e:
            return [f"could not start a process as {self.entry.run_as} to check what the service can see: {e}"]
        if not seen:
            return [f"the service cannot see the processes of {self.entry.run_as} in /proc (hidepid or ProtectProc?): it could not tell that a job's processes are gone"]
        return []

    def repo_problem(self, path: str) -> str | None:
        return sandbox.repo_refusal(path, self.keep_out_repos(), str(self.entry.work))

    def keep_out_repos(self) -> tuple:
        return self.keep_out

    def containment(self) -> list:
        """The reasons the sandbox cannot be trusted now, from a run of the same builder a job uses, as the run-as user: bwrap is there, the python tree is allowed, and inside each view
        python runs, a canary file outside the bound folders cannot be opened, nor /home and the rest seen, and in the recipe view neither a loopback listener of the service nor an outside address can be reached."""
        if not (os.path.isfile(self.bwrap) and os.access(self.bwrap, os.X_OK)):
            return [f"bubblewrap is not at {self.bwrap}: no recipe runs without its sandbox"]
        try:
            tree = self.tree()
        except sandbox.Refused as e:
            return [str(e)]
        work = str(self.entry.work)
        try:
            folder = f"{work}/.probe-{os.urandom(6).hex()}"
            os.mkdir(folder, 0o1750)      # as a job folder is made (local._prepare): never chmod'ed, so it keeps the work folder's group
            why = self.folder_problem(folder)
            if why:
                shutil.rmtree(folder, ignore_errors=True)
                return [why]
        except OSError as e:
            return [f"the sandbox could not be tried: no folder in {work} ({e.strerror})"]
        problems = []
        listener = socket.socket()
        try:
            for name, mode in (("src", 0o770), ("home", 0o770), ("inputs", 0o755)):
                os.mkdir(f"{folder}/{name}")
                os.chmod(f"{folder}/{name}", mode)
            canary = f"{folder}/canary"
            with open(canary, "w") as f:
                f.write("outside every folder a recipe is shown\n")
            os.chmod(canary, 0o640)
            listener.bind(("127.0.0.1", 0))
            listener.listen(8)
            for phase in (sandbox.RECIPE, sandbox.CHECKOUT):
                bound = [folder, *tree]
                look = [p for p in (*PROBE_LOOK, *self.keep_out) if os.path.exists(p) and not any(b == p or b.startswith(p + "/") for b in bound)]      # a folder the host has, that no bound path runs through
                recipe = phase == sandbox.RECIPE
                cfg = {"canary": canary, "port": listener.getsockname()[1], "phase": phase, "look": look,
                       "readonly": ["/", "/usr", *tree, *([f"{folder}/inputs"] if recipe else [f"{folder}/home"])], "writable": [f"{folder}/src", "/tmp", *([f"{folder}/home"] if recipe else [])]}
                cmd = self.user_command(f"{folder}/src", f"{folder}/home", self.entry.python, "-c", [PROBE_SCRIPT, json.dumps(cfg)])
                with self._turn:
                    rc, out, err = _run(self.contain(cmd, phase, folder), 20.0)
                try:
                    got = json.loads(out)
                except ValueError:
                    problems.append(f"the sandbox ({phase} view) does not start as {self.entry.run_as} ({(err or out).strip()[:200] or 'rc ' + str(rc)})")
                    continue
                if got.get("python") != 42:
                    problems.append(f"python does not run in the sandbox ({phase} view)")
                if got.get("canary"):
                    problems.append(f"the sandbox ({phase} view) does not hold: the recipe opened a file outside its folders")
                if got.get("folders"):
                    problems.append(f"the sandbox ({phase} view) does not hold: it sees {', '.join(got['folders'])}")
                if phase == sandbox.CHECKOUT and not got.get("git"):
                    problems.append("git does not run in the checkout view")
                if got.get("wrote"):
                    problems.append(f"the sandbox ({phase} view) does not hold: it wrote {', '.join(got['wrote'])}, which must be read-only")
                if got.get("not_written"):
                    problems.append(f"the sandbox ({phase} view) is not usable: it cannot write {', '.join(got['not_written'])}")
                if got.get("userns"):
                    problems.append(f"the sandbox ({phase} view) does not hold: the recipe made a user namespace of its own (does this bwrap have --disable-userns?)")
                if got.get("loopback") or got.get("outside"):
                    problems.append(f"the sandbox ({phase} view) does not hold: the recipe reached the network ({'loopback' if got.get('loopback') else 'an outside address'})")
        except sandbox.Refused as e:
            problems.append(str(e))
        except OSError as e:
            problems.append(f"the sandbox could not be tried: {type(e).__name__}: {e}")
        finally:
            listener.close()
            shutil.rmtree(folder, ignore_errors=True)
        return problems

    def _as_user(self, *cmd, timeout=PROBE_TIMEOUT_S) -> tuple:
        with self._turn:
            return _run(self.prefix() + list(cmd), timeout)

    def probe_uid(self):
        rc, out, err = self._as_user(ID, "-u")
        self.uid = parse_uid(out) if rc == 0 else None
        return rc, err

    def check_uid(self) -> str | None:
        """Why the run-as user must not be used right now (a fresh read of its uid through sudo), or None. Asked before the checkout and before each spawn."""
        e = self.entry
        rc, err = self.probe_uid()
        if rc != 0 or self.uid is None:
            return f"`sudo -n -u {e.run_as}` does not work for the service's user ({(err or 'no uid printed').strip()[:200]}): the sudoers rule is missing or asks for a password"
        if self.uid == 0:
            return f"{e.run_as} has uid 0: a recipe never runs as root"
        if self.uid in (os.getuid(), os.geteuid()):
            return f"{e.run_as} is the service's own user (uid {self.uid}): a recipe runs as a user of its own, never as the operator"
        return None

    def cleaning_uid(self):
        """The uid whose files `clean` deletes as that user (find -uid): an int, or the reason it must not be done (the same guard as the kill)."""
        why = self.check_uid()
        return why if why else self.uid

    def anything_left(self) -> bool:
        """Whether the user has any live process, counted from /proc by its uid. (`kill -0 -- -1` as the user cannot say: the kernel answers 0 for kill(-1) whenever there is any process at
        all, signalable or not.) A uid that was not probed is "yes": nothing is claimed clean that was not looked at."""
        return True if not isinstance(self.uid, int) else bool(self._procs(self.uid))

    def probe(self) -> list:
        """The reasons this entry cannot run a job now; [] when it can."""
        e = self.entry
        why = self.check_uid()
        if why:
            return [why]
        problems = []
        try:
            home = self.passwd(e.run_as).pw_dir
        except KeyError:
            return [f"there is no user {e.run_as!r} on this machine"]
        if os.path.realpath(home) != os.path.realpath(str(e.work)):
            problems.append(f"{e.run_as}'s home is {home}, not the work folder {e.work}: a user that has a home of its own (nobody, a person's login) is not one made for this")
        rc, out, err = self._as_user(e.python, "-c", "print(6 * 7)")
        if rc != 0 or out.strip() != "42":
            problems.append(f"the python {e.python} does not run as {e.run_as} ({(err or out).strip()[:200] or 'rc ' + str(rc)})")
        work = str(e.work)
        if not (os.path.isdir(work) and os.access(work, os.W_OK)):
            problems.append(f"the work folder {work} is not a folder the service can write")
        else:
            mode = os.stat(work).st_mode & 0o7777
            if mode != 0o3770:
                problems.append(f"the work folder {work} has mode {mode:04o}: it must be 3770 (sticky, so {e.run_as} cannot remove or swap what the service makes there; setgid; group-writable; nothing for others)")
        rc, out, err = self._as_user(TEST, "-d", work, "-a", "-w", work)
        if rc != 0:
            problems.append(f"the work folder {work} is not writable by {e.run_as}")
        rc, out, err = self._as_user(KILL, "-0", "--", "0")
        if rc != 0:
            problems.append(f"{KILL} is not allowed for {e.run_as} ({(err or 'rc ' + str(rc)).strip()[:120]}): a job could not be stopped")
        return problems + self.process_view() + self.containment()

    def term(self, pgid: int) -> bool:
        """SIGTERM to every process of the user, from the same guarded builder as the KILL: the user hosts one job at a time, so the recipe's process group does not matter, and a
        recipe that saves a checkpoint on SIGTERM gets its chance in whatever group sudo put it. (`pgid` is the group of the operator's shell: DirectLauncher uses it, this does not.)"""
        return self._signal_all("TERM")

    def kill_all(self) -> bool:
        """The user-wide KILL, after a fresh probe of the uid, sent again until the user has no process (four tries). True only when it has none; False when the guard refused it or
        something is still there: a caller never records a clean end on False."""
        with self._turn:
            for _ in range(4):
                if not self._signal_all("KILL"):
                    return False
                time.sleep(self.settle_s)
                if not self.anything_left():
                    return True
            return False

    def _signal_all(self, sig: str) -> bool:
        self.probe_uid()
        try:
            argv = kill_all_argv(self.sudo, self.entry.run_as, self.uid, sig)
        except KillGuard:
            return False
        with self._turn:
            return _run(argv)[0] in (0, 1)       # 1: there was no process left to kill

    def user_command(self, src, home, python, entry, args) -> list:
        return [SH, "-c", RUN, str(src), self.path, str(home), self.entry.run_as, python, entry, *args]


class DirectLauncher(SudoLauncher):
    """The tests' launcher: the recipe runs as the calling user, there is no sudo, and no user-wide kill is ever made (it would end the test's own user)."""

    def prefix(self) -> list:
        return []

    path = os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")

    def wrap(self, cmd: list) -> list:
        return list(cmd)

    def contain(self, cmd: list, phase: str, jobdir, repo=None) -> list:
        return list(cmd)

    def containment(self) -> list:
        return []

    def process_view(self) -> list:
        return []

    @staticmethod
    def folder_problem(path):
        return None

    def probe(self) -> list:
        e, problems = self.entry, []
        if not (os.path.isfile(e.python) and os.access(e.python, os.X_OK)):
            problems.append(f"the python {e.python} does not exist or cannot run")
        if not (os.path.isdir(e.work) and os.access(e.work, os.W_OK)):
            problems.append(f"the work folder {e.work} is not a folder the service can write")
        return problems

    def term(self, pgid: int) -> None:
        import signal
        try:
            os.killpg(pgid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass

    def kill_all(self) -> bool:
        return True

    def check_uid(self):
        return None

    def cleaning_uid(self):
        return os.getuid()

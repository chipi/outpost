"""Who a recipe runs as (RFC-0057 step 5, the run-as design, the operator's order of 2026-12-26: "training code runs as another user used only for this").

The service stays the operator's and keeps the keys. A local entry names `run_as`, a user that exists only for this; the recipe and its git checkout run as that user through
`/usr/bin/sudo -n -u <run_as> --` (always -n: a password prompt must fail, never wait). There is no launcher that runs a recipe as the operator in production: `SudoLauncher` is
the only one the service builds, and an entry with no `run_as` is refused when the installation is read. `DirectLauncher` runs the recipe as the calling user and exists for the
tests alone: only a Service's constructor takes one (`launcher=`), and no installation key, command-line option, environment variable or HTTP call reaches it (tests/test_run_as.py).

    probe()      the reasons the entry cannot run a job now, each from a call made as that user (sudo -n, 5 s): its uid is not 0 and not the service's own, its python runs, the work
                 folder is writable by both, /bin/kill is allowed
    wrap(cmd)    the argv that runs `cmd` as that user
    term(pgid)   SIGTERM to every process of that user (`kill -TERM -- -1`); DirectLauncher, the tests', signals the process group
    kill_all()   `kill -KILL -- -1` as that user: every process of the user, a setsid child too. Both are built by one builder, only from a probed uid that is neither the service's own nor 0 (`kill_all_argv`)

`kill -1` as the operator's own user would end the operator's session, so the guard is the one thing here that must never be wrong. Standard library only."""

import os
import pwd
import subprocess
import threading
import time

SUDO = "/usr/bin/sudo"
ENV = "/usr/bin/env"
SH = "/bin/sh"
ID = "/usr/bin/id"
KILL = "/bin/kill"
TEST = "/usr/bin/test"
PROBE_TIMEOUT_S = 5.0
# cd into the checkout, then drop everything but PATH and HOME (`env -i` after the shell, which adds PWD and SHLVL of its own)
RUN = 'cd "$0" && p=$1 && h=$2 && shift 2 && exec /usr/bin/env -i PATH="$p" HOME="$h" "$@"'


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

    def __init__(self, entry, sudo: str = SUDO, passwd=pwd.getpwnam):
        """`sudo` and `passwd` (the user lookup) are for the tests: arguments of this constructor, which the service's own constructor takes only as a launcher factory."""
        self.entry, self.sudo, self.passwd = entry, sudo, passwd
        self.uid: int | None = None
        self._turn = threading.RLock()      # a call as the user at a time: the kill check must not see (nor the kill land on) a probe the service itself is running

    def prefix(self) -> list:
        return [self.sudo, "-n", "-u", self.entry.run_as, "--"]

    def wrap(self, cmd: list) -> list:
        return self.prefix() + cmd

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
        """Whether the user has any process: `kill -0 -- -1` as that user answers 0 when there is one it could signal (its own caller and root's sudo are not counted)."""
        return self._as_user(KILL, "-0", "--", "-1")[0] == 0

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
        return problems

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
        return [SH, "-c", RUN, str(src), os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), str(home), python, entry, *args]


class DirectLauncher(SudoLauncher):
    """The tests' launcher: the recipe runs as the calling user, there is no sudo, and no user-wide kill is ever made (it would end the test's own user)."""

    def prefix(self) -> list:
        return []

    def wrap(self, cmd: list) -> list:
        return list(cmd)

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

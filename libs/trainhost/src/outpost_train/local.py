"""The `local` adapter (RFC-0057 section 3 and step 5): a job run on this machine as another user, one made for nothing else.

    <state>/train/<job>/     the operator's: job.json, status.json, logs.txt, <phase>.exit, nonces, the bundle, the result (the recipe never touches it)
    <work>/<job>/src         a checkout of the recipe's repository at its full commit, made by the run-as user (`git clone`, `git checkout --detach`, HEAD read back)
    <work>/<job>/inputs      the job bundle's input files, owned by the operator, mode 0644, in a folder the run-as user cannot change: a recipe finds them at ../inputs/<name>
    <work>/<job>/home        the recipe's HOME, group-writable

`<work>` is the entry's `work` (default /var/lib/outpost-train). The recipe's `entry` (and `smoke_entry`) is a Python script in the checkout, run as `python <entry> <arguments>` in
`src` as the entry's `run_as` user, through `/usr/bin/sudo -n -u <run_as> --` inside bubblewrap (launcher.py, sandbox.py: no network, a named list of folders), with `env -i PATH HOME`: nothing the service holds reaches it. The arguments are the job's
template (each field the job has, as the flag the template names, then its value) and `extra`.

The process is started by the operator's own `sh`, outside the sudo, which writes its exit code to <state>/train/<job>/<phase>.exit: the recipe cannot forge it. The session of that `sh`
is its own; a service that restarts finds the process by its pid and start time, and reads the code when it ended while the service was down. A process it cannot find is `interrupted`.
Stopping is a SIGTERM to the process group as the run-as user, then, after the grace period, `kill -KILL -- -1` as that user (every process it has, a setsid child too), and that
user-wide kill is made at the end of every phase and before every spawn.

The environment is a lock: the nearest `uv.lock` at or above the entry's folder in the checkout must hash to the job's `lock_sha256`, else the job fails before anything runs. This adapter installs nothing and makes no venv: the
python is the entry's `python`, and an image digest is refused. What the recipe leaves is read with descriptors (safe.py), never through a link. Standard library only."""

import hashlib
import json
import os
import shutil
import signal
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from learning import states
from learning.job import duration_s, parse_time

from . import launcher, safe, sandbox

FIELDS = ("checkpoint_interval", "seed", "max_runtime", "out_dir", "attempt", "resume_from")
CLONE_TIMEOUT_S = 600
LOG_CAP = 64 << 20          # logs.txt is cut back to half of this when it passes it, and says so


class _Cancelled(Exception):
    pass


class _NotStarted(Exception):
    """A phase that was not started, and why: the job is failed with this reason."""


def proc_identity(pid: int):
    """(state letter, start time) of a process, or None when there is none: /proc where it exists, `ps` where it does not."""
    try:
        raw = Path(f"/proc/{pid}/stat").read_text()
        rest = raw.rsplit(")", 1)[1].split()
        return rest[0], rest[19]
    except (OSError, IndexError):
        pass
    if Path("/proc/self/stat").exists():
        return None
    try:
        out = subprocess.run(["ps", "-o", "stat=,lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout.split(None, 1)
    except (OSError, subprocess.SubprocessError):
        return None
    return (out[0][0], out[1].strip()) if len(out) == 2 else None


def is_alive(ph: dict, popen=None) -> bool:
    """The phase's process is the one that was started and has not ended (a zombie has ended)."""
    if popen is not None:
        return popen.poll() is None
    ident = proc_identity(ph["pid"])
    return ident is not None and ident[0] != "Z" and ident[1] == ph["start"]


def refuse_at_submit(job):
    """(code, message) of what this adapter cannot run, or None: found before the job is made."""
    r = job.recipe
    if "image_digest" in r["environment"]:
        return "image_not_supported", "the local adapter runs a recipe from a lock file, never an image: use environment.lock_sha256 (an image is for a remote trainer)"
    if r["repo"].startswith("-"):
        return "bad_repo", "the recipe's repo must be a URL or a path, not an option"
    path = sandbox.repo_path(r["repo"])
    if not (path or r["repo"].startswith("https://")) or (path and (path != os.path.normpath(path) or not os.path.isabs(path))):
        return "bad_repo", "the recipe's repo must be an https:// URL or the absolute path of a repository on this machine (the checkout sees nothing else)"
    for key in ("entry", "smoke_entry"):
        e = r.get(key)
        if e is not None and (e.startswith("-") or os.path.isabs(e) or ".." in Path(e).parts or "\\" in e):
            return "bad_entry", f"the recipe's {key} {e!r} must be a script inside the checkout: relative, with no `..`"
    bad = sorted(set(r["args"]["template"]) - set(FIELDS))
    if bad:
        return "bad_template", f"args.template names {', '.join(bad)}, which the job has no field of (it has {', '.join(FIELDS)})"
    return None


def arguments(job) -> list:
    out = []
    for field, flag in job.recipe["args"]["template"].items():
        value = getattr(job, field)
        if value is not None:
            out += [flag, str(value)]
    return out + list(job.recipe["args"]["extra"])


def deadline_of(job, entry, start: datetime) -> datetime | None:
    """The earliest end the window allows (the job's own and the entry's, less the entry's teardown), or None when it has none."""
    ends = []
    if "ends_before" in job.requirements:
        ends.append(parse_time(job.requirements["ends_before"]))
    if entry.ends_before:
        ends.append(start.astimezone(timezone.utc).replace(hour=int(entry.ends_before[:2]), minute=int(entry.ends_before[3:]), second=0, microsecond=0))
    return min(ends) if ends else None


class LocalRunner:
    def __init__(self, store, launcher_for, say, poll_s: float = 0.25, grace_s: float = 10.0, wall=time.time, log_cap: int = LOG_CAP):
        self.store, self.launcher_for, self.say, self.poll_s, self.grace_s, self._wall, self.log_cap = store, launcher_for, say, poll_s, grace_s, wall, log_cap
        self._launchers: dict = {}
        self.on_prepare_step = None         # a test's hook, called before each step of the checkout
        self.cancels: dict = {}
        self.stopping = threading.Event()
        self._lock = threading.Lock()
        self.threads: list = []

    def launcher(self, entry):
        if entry.name not in self._launchers:
            self._launchers[entry.name] = self.launcher_for(entry)
        return self._launchers[entry.name]

    def check(self, entry) -> tuple:
        problems = self.launcher(entry).probe()
        if problems:
            return "unreachable", "; ".join(problems)
        return "reachable", f"{entry.run_as} runs {entry.python} in {entry.work}"

    def stop(self) -> None:
        """Stop watching; a process that is running keeps running (a restarted service finds it again)."""
        self.stopping.set()
        for t in list(self.threads):
            t.join(timeout=30)

    def launch(self, jid: str, job, entry) -> None:
        with self._lock:
            self.cancels[jid] = threading.Event()
        t = threading.Thread(target=self._drive, args=(jid, job, entry), name=f"train-{jid[:8]}", daemon=True)
        self.threads.append(t)
        t.start()

    def cancel(self, jid: str) -> bool:
        with self._lock:
            ev = self.cancels.get(jid)
        if ev is None:
            return False
        ev.set()
        return True

    def recover(self, jid: str, job, entry) -> None:
        """A job that was live when the service stopped: watched again when its process is found (or left an exit code), else interrupted."""
        st = self.store.status(jid)
        ph = next((p for p in reversed(list(st["phases"].values())) if "outcome" not in p), None)
        if st["prepared"] and ph is not None and (is_alive(ph) or (self.store.dir(jid) / ph["exit_file"]).exists()):
            self.say(f"outpost-train: {jid[:12]}: watching its process again")
            self.launch(jid, job, entry)
            return
        why = "the service restarted and found no process for it: the machine lost it, or it never started"
        self.store.note(jid, why)
        self.store.update(jid, state=states.INTERRUPTED, reason=why, ended_at=self._wall(), late=self._late(job, entry))

    # -- the run ----------------------------------------------------------------------------------------------------------------------------

    def _late(self, job, entry) -> bool:
        deadline = deadline_of(job, entry, datetime.fromtimestamp(self._wall(), timezone.utc))
        return bool(deadline and self._wall() + entry.teardown_min * 60 > deadline.timestamp())

    def _finish(self, jid, job, entry, state: str, reason: str | None = None) -> None:
        self.store.note(jid, f"{state}" + (f": {reason}" if reason else ""))
        self.store.update(jid, state=state, reason=reason, ended_at=self._wall(), late=self._late(job, entry), phase=None)
        with self._lock:
            self.cancels.pop(jid, None)

    def _drive(self, jid: str, job, entry) -> None:
        try:
            self._run(jid, job, entry)
        except Exception as e:      # a fault of the service's own: the job is failed and said, never left running
            self.say(f"outpost-train: {jid[:12]}: {type(e).__name__}: {e}")
            if not self.stopping.is_set():
                self._finish(jid, job, entry, states.FAILED, f"the trainer service failed on it: {type(e).__name__}: {e}")

    def _run(self, jid: str, job, entry) -> None:
        cancel = self.cancels[jid]
        st = self.store.status(jid)
        if not st["prepared"]:
            self.store.update(jid, state=states.WINDOW_GIVEN)
            try:
                problem = self._prepare(jid, job, entry, cancel)
            except _Cancelled:
                return self._finish(jid, job, entry, states.CANCELLED, "cancelled while its checkout was made")
            if problem:
                return self._finish(jid, job, entry, states.FAILED, problem)
            self.store.update(jid, state=states.UP, prepared=True)
        for phase in (["smoke"] if "smoke" in job.gates else []) + ["train"]:
            ph = self.store.status(jid)["phases"].get(phase)
            popen = None
            if ph is not None and "outcome" in ph:
                continue
            if ph is None:
                if cancel.is_set():
                    return self._finish(jid, job, entry, states.CANCELLED, "cancelled before it ran")
                try:
                    ph, popen = self._spawn(jid, job, entry, phase)
                except _NotStarted as e:
                    return self._finish(jid, job, entry, states.FAILED, str(e))
                if self.store.status(jid)["state"] != states.RUNNING:
                    self.store.update(jid, state=states.RUNNING, started_at=self._wall())
            kind, code = self._wait(jid, ph, popen, cancel, entry)
            if kind == "stopped":
                return
            if not self._reap(entry):
                self.store.set_phase(jid, phase, outcome=kind, exit=code)
                return self._finish(jid, job, entry, states.FAILED, f"the {phase} ended, but the processes of {entry.run_as} could not be stopped and may still be running: this is not recorded as a clean end")
            self._cap_log(jid)
            self.store.set_phase(jid, phase, outcome=kind, exit=code)
            if phase == "smoke":
                problem = self._smoke_problem(jid, job, entry, kind, code)
                self.store.update(jid, smoke={"passed": kind == "exit" and code == 0 and problem is None, "exit": code})
                if kind == "cancel":
                    return self._finish(jid, job, entry, states.CANCELLED, "cancelled during the smoke")
                if kind == "lost":
                    return self._finish(jid, job, entry, states.INTERRUPTED, "the smoke's process ended without an exit code")
                if problem:
                    return self._finish(jid, job, entry, states.FAILED, problem)
                continue
            return self._end_training(jid, job, entry, kind, code)

    def _end_training(self, jid, job, entry, kind: str, code) -> None:
        kept = self._checkpoint_exists(jid, job, entry)
        if kind == "exit":
            return self._finish(jid, job, entry, states.DONE if code == 0 else states.FAILED, None if code == 0 else f"the recipe ended with exit {code}")
        if kind == "deadline":
            return (self._finish(jid, job, entry, states.STOPPED_WITH_CHECKPOINT, f"max_runtime {job.max_runtime} reached; it kept a checkpoint") if kept else
                    self._finish(jid, job, entry, states.FAILED, f"max_runtime {job.max_runtime} reached and it had saved no checkpoint"))
        if kind == "cancel":
            return (self._finish(jid, job, entry, states.STOPPED_WITH_CHECKPOINT, "cancelled; it kept a checkpoint") if kept else
                    self._finish(jid, job, entry, states.CANCELLED, "cancelled before its first save"))
        self._finish(jid, job, entry, states.INTERRUPTED, "its process ended without an exit code: the machine or something else stopped it")

    def _work(self, jid: str, entry) -> Path:
        """<work>/<job id>: where the recipe runs, owned by the operator and writable by the run-as user (never inside <state>/train)."""
        return Path(entry.work) / jid

    def _out_fd(self, jid, job, entry) -> int:
        return safe.open_dir(entry.work, jid, "src", job.out_dir)

    def _checkpoint_exists(self, jid, job, entry) -> bool:
        try:
            fd = self._out_fd(jid, job, entry)
        except safe.Unsafe:
            return False
        try:
            return any(name.endswith(".pt") for name in safe.regular(fd))
        finally:
            os.close(fd)

    def _smoke_problem(self, jid, job, entry, kind, code) -> str | None:
        """None when the smoke passed. Only its exit code and smoke.json are read, never its log; both are the recipe's own word (it wrote them as the run-as user)."""
        if kind == "deadline":
            return f"the smoke ran past smoke_runtime {job.smoke_runtime} and was stopped: no training was started"
        if kind != "exit":
            return None
        if code != 0:
            return f"the smoke gate failed (exit {code}): no training was started"
        try:
            fd = self._out_fd(jid, job, entry)
            try:
                doc = json.loads(safe.read(fd, "smoke.json", 1 << 20))
            finally:
                os.close(fd)
        except (safe.Unsafe, ValueError):
            doc = None
        if not isinstance(doc, dict):
            return "the smoke exited 0 but wrote no smoke.json (or not JSON): that is not a pass, and no training was started"
        if "commit" in doc and doc["commit"] != job.recipe["commit"]:
            return "the smoke's smoke.json names another commit than the job's: no training was started"
        return None

    def _step(self, name: str, cancel) -> None:
        if self.on_prepare_step is not None:
            self.on_prepare_step(name)
        if cancel.is_set():
            raise _Cancelled()

    def _as_user(self, entry, jobdir, *cmd, repo=None):
        """`cmd` as the entry's user, in the checkout view of the job's folder (sandbox.py), with a clean environment (PATH, HOME, and what git needs to never ask a question)."""
        env = [launcher.ENV, "-i", f"PATH={self.launcher(entry).path}", f"HOME={jobdir}/home", "GIT_TERMINAL_PROMPT=0", "GIT_ALLOW_PROTOCOL=file:https"]
        return self.launcher(entry).contain([*env, *cmd], sandbox.CHECKOUT, jobdir, repo)

    def _prepare(self, jid, job, entry, cancel) -> str | None:
        """The work folder, the checkout (made by the run-as user), the lock, the entry and the inputs; None when ready, else why not. A cancel is seen between the steps."""
        jobdir = self._work(jid, entry)
        src, home, inputs = jobdir / "src", jobdir / "home", jobdir / "inputs"
        self._step("start", cancel)
        why = self.launcher(entry).check_uid()
        if why:
            return f"the run-as user cannot be used now: {why}"
        try:
            jobdir.mkdir(mode=0o1750)      # the group is the run-as user's and the setgid bit comes from the work folder: a chmod to anything with it would clear it (the service's user is not in that group), and src and home would then get the operator's group
            why = self.launcher(entry).folder_problem(jobdir)
            if why:
                return why
            home.mkdir()
            os.chmod(home, 0o770)
        except OSError as e:
            return f"could not make the work folder {jobdir}: {e.strerror}"
        r = job.recipe
        repo = sandbox.repo_path(r["repo"])
        why = repo and self.launcher(entry).repo_problem(repo)
        if why:
            return why
        trust = lambda *paths: [x for p in paths for x in ("-c", f"safe.directory={p}")]      # noqa: E731  (git's ownership check: the operator owns these, the run-as user does not; only these paths)
        try:
            src.mkdir()
            os.chmod(src, 0o770)
            steps = (([ "git", *(trust(repo, f"{repo}/.git") if repo else []), "clone", "--no-checkout", "--", r["repo"], str(src)], "clone the repository"),
                     (["git", *trust(src, f"{src}/.git"), "-C", str(src), "-c", "advice.detachedHead=false", "checkout", "--detach", r["commit"]], f"check out commit {r['commit'][:12]}"))
            for cmd, what in steps:
                with open(self.store.log_path(jid), "ab") as log:
                    try:
                        done = subprocess.run(self._as_user(entry, jobdir, *cmd, repo=repo), cwd=jobdir, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, timeout=CLONE_TIMEOUT_S,
                                              env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")})
                    except (OSError, subprocess.SubprocessError) as e:
                        return f"could not {what}: {type(e).__name__}: {e}"
                self._step(what, cancel)
                if done.returncode != 0:
                    return f"could not {what} (git exit {done.returncode}; see the logs): the commit must exist in the repository"
            head = subprocess.run(self._as_user(entry, jobdir, "git", *trust(src, f"{src}/.git"), "-C", str(src), "rev-parse", "HEAD"), cwd=jobdir, capture_output=True, text=True,
                                  stdin=subprocess.DEVNULL, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")}).stdout.strip()
        except sandbox.Refused as e:
            return f"the sandbox refuses this entry: {e}"
        except OSError as e:
            return f"could not make the checkout folder {src}: {e.strerror}"
        if head != r["commit"]:
            return f"the checkout is at {head[:12]}, not the job's commit {r['commit'][:12]}"
        try:
            want = r["environment"].get("lock_sha256")
            where, have = self._lock_of(entry, jid, r["entry"])
            if want and have != want:
                return (f"the lock of the recipe ({where or 'no uv.lock at or above ' + str(Path(r['entry']).parent)}: {(have or 'none')[:12]}) is not the lock the job names ({want[:12]}): nothing was run")
            for key in ("entry",) + (("smoke_entry",) if "smoke" in job.gates else ()):
                parent = Path(r[key]).parent.parts
                fd = safe.open_dir(entry.work, jid, "src", *parent)
                try:
                    if Path(r[key]).name not in safe.regular(fd):
                        return f"the recipe's {key} {r[key]!r} is not a file of the checkout"
                finally:
                    os.close(fd)
        except safe.Unsafe as e:
            return f"the checkout is not safe to read: {e.message}"
        self._step("inputs", cancel)
        inputs.mkdir(mode=0o755)
        os.chmod(inputs, 0o755)
        for name in job.inputs:
            dst = inputs / name
            shutil.copyfile(self.store.dir(jid) / "bundle" / "inputs" / name, dst)
            os.chmod(dst, 0o644)
        return None

    @staticmethod
    def _lock_of(entry, jid: str, script: str) -> tuple:
        """(path inside the checkout, sha256) of the nearest uv.lock at or above the entry's folder, read through descriptors; (None, None) when there is none."""
        parts = Path(script).parent.parts
        for n in range(len(parts), -1, -1):
            fd = safe.open_dir(entry.work, jid, "src", *parts[:n])
            try:
                if "uv.lock" in safe.regular(fd):
                    return "/".join((*parts[:n], "uv.lock")), hashlib.sha256(safe.read(fd, "uv.lock", 256 << 20)).hexdigest()
            finally:
                os.close(fd)
        return None, None

    def _reap(self, entry) -> bool:
        """Every process the run-as user has, killed: a recipe's setsid child is not in its process group, and the user exists for nothing else. False when the user may still have
        a process (the kill was refused, failed or did not take): never record a clean end then."""
        if self.launcher(entry).kill_all():
            return True
        self.say(f"outpost-train: the user-wide kill of {entry.run_as} was refused, failed or did not take: it may still have processes")
        return False

    def _spawn(self, jid, job, entry, phase: str) -> tuple:
        d = self.store.dir(jid)
        jobdir = self._work(jid, entry)
        script = job.recipe["smoke_entry" if phase == "smoke" else "entry"]
        exit_file = f"{phase}.exit"
        (d / exit_file).unlink(missing_ok=True)
        why = self.launcher(entry).check_uid()
        if why:
            raise _NotStarted(f"the run-as user cannot be used now: {why}")
        if not self._reap(entry):
            raise _NotStarted(f"the processes of {entry.run_as} from before could not be stopped, so {phase} was not started")
        held = self.launcher(entry).containment()      # again, right before the spawn: the sandbox that held at submit may not hold now (a bwrap upgrade, a changed python tree)
        if held:
            raise _NotStarted(f"the sandbox does not hold now, so {phase} was not started: {'; '.join(held)}")
        user_cmd = self.launcher(entry).user_command(jobdir / "src", jobdir / "home", entry.python, script, arguments(job))
        try:
            confined = self.launcher(entry).contain(user_cmd, sandbox.RECIPE, jobdir)
        except sandbox.Refused as e:
            raise _NotStarted(f"the sandbox refuses this entry, so {phase} was not started: {e}")
        # the exit code is written by the operator's own sh, outside sudo: the recipe cannot forge it
        cmd = ["/bin/sh", "-c", '"$@"; rc=$?; echo "$rc" > "$0"; exit "$rc"', str(d / exit_file), *confined]
        self.store.note(jid, f"{phase} started: {script}")
        with open(self.store.log_path(jid), "ab") as log:
            popen = subprocess.Popen(cmd, cwd=jobdir, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")}, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                     start_new_session=True)
        ident = proc_identity(popen.pid)
        runtime = job.smoke_runtime if phase == "smoke" else job.max_runtime
        now = self._wall()
        ph = {"pid": popen.pid, "start": ident[1] if ident else None, "started_at": now, "deadline_at": now + duration_s(runtime), "exit_file": exit_file}
        self.store.set_phase(jid, phase, **ph)
        self.store.update(jid, phase=phase)
        return ph, popen

    def _wait(self, jid, ph: dict, popen, cancel: threading.Event, entry) -> tuple:
        """(kind, exit code): `exit`, `deadline` (killed at its end), `cancel` (killed on request), `lost` (gone with no exit code), or `stopped` (this service stopped watching)."""
        while True:
            if self.stopping.is_set():
                return "stopped", None
            self._cap_log(jid)
            if not is_alive(ph, popen):
                path = self.store.dir(jid) / ph["exit_file"]
                try:
                    return "exit", int(path.read_text().strip())
                except (OSError, ValueError):
                    return "lost", None
            if cancel.is_set():
                self._kill(ph, popen, entry)
                return "cancel", None
            if self._wall() >= ph["deadline_at"]:
                self._kill(ph, popen, entry)
                return "deadline", None
            time.sleep(self.poll_s)

    def _cap_log(self, jid: str) -> None:
        """logs.txt past its cap is cut back to half of it and a line says so; the process keeps appending (its file is opened for append)."""
        path = self.store.log_path(jid)
        try:
            size = path.stat().st_size
        except OSError:
            return
        if size > self.log_cap:
            os.truncate(path, self.log_cap // 2)
            self.store.note(jid, f"log cut: it passed {self.log_cap} bytes, so what came after the first {self.log_cap // 2} was dropped (the recipe's later output may have been cut again)")

    def _kill(self, ph: dict, popen, entry) -> None:
        """SIGTERM to the process group as the run-as user; after the grace period the user-wide KILL (which also takes a setsid child); the operator's own shell and sudo last. Never
        to a pid that is no longer the process that was started."""
        if not is_alive(ph, popen):
            return
        self.launcher(entry).term(ph["pid"])
        end = time.time() + self.grace_s
        while time.time() < end and is_alive(ph, popen):
            time.sleep(0.05)
        if not is_alive(ph, popen):
            return
        self.launcher(entry).kill_all()
        end = time.time() + 5.0
        while time.time() < end and is_alive(ph, popen):
            time.sleep(0.05)
        if is_alive(ph, popen):
            try:
                os.killpg(ph["pid"], signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

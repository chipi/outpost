"""The `local` adapter (RFC-0057 section 3 and step 5): a job run on this machine as a subprocess, in its own working folder under the service's state.

    <job>/work/src       a checkout of the recipe's repository at its full commit (`git clone`, `git checkout --detach`, HEAD read back)
    <job>/work/inputs    the job bundle's input files, by name: a recipe finds them at ../inputs/<name> from its working folder (src)
    <job>/logs.txt       what the checkout and the recipe printed

The recipe's `entry` (and `smoke_entry`) is a Python script in the checkout, run as `python <entry> <arguments>` with the working folder `src`; the arguments are the job's
template (each field the job has, as the flag the template names, then its value) and `extra`. The environment is clean: PATH and a HOME inside the job's own folder (work/home) and nothing else, so no secret the
service holds reaches it, and the operator's real home (the import, approval and ssh keys) is not the recipe's HOME. The process is a member of a session of its own, started through `sh` so that its exit code is written to <job>/<phase>.exit: a service that
restarts finds the process again by its pid and start time, and reads the code when it ended while the service was down. A process it cannot find is `interrupted`.

The environment is a lock: the checkout's `uv.lock` must hash to the job's `lock_sha256`, else the job fails before anything runs. This adapter installs nothing and makes no
venv: the python is the one the service runs with (or `$OUTPOST_TRAIN_PYTHON`), and an image digest is refused. It is the operator's user's process: it can read any absolute path that user can, whatever its HOME, so a fresh HOME is not a sandbox. Standard library only."""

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

FIELDS = ("checkpoint_interval", "seed", "max_runtime", "out_dir", "attempt", "resume_from")
CLONE_TIMEOUT_S = 600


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


def clean_env(home, **extra) -> dict:
    """PATH, and a HOME that is the job's own folder: the operator's real home holds the import key, the approval key and the ssh keys, and none of that is the recipe's."""
    return {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": str(home), **extra}


def refuse_at_submit(job):
    """(code, message) of what this adapter cannot run, or None: found before the job is made."""
    r = job.recipe
    if "image_digest" in r["environment"]:
        return "image_not_supported", "the local adapter runs a recipe from a lock file, never an image: use environment.lock_sha256 (an image is for a remote trainer)"
    if r["repo"].startswith("-"):
        return "bad_repo", "the recipe's repo must be a URL or a path, not an option"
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
    def __init__(self, store, python: str, say, poll_s: float = 0.25, grace_s: float = 10.0, wall=time.time):
        self.store, self.python, self.say, self.poll_s, self.grace_s, self._wall = store, python, say, poll_s, grace_s, wall
        self.cancels: dict = {}
        self.stopping = threading.Event()
        self._lock = threading.Lock()
        self.threads: list = []

    def check(self) -> tuple:
        if not (self.store.root.is_dir() and os.access(self.store.root, os.W_OK)):
            return "unreachable", f"the work folder {self.store.root} is missing or not writable"
        if not (os.path.isfile(self.python) and os.access(self.python, os.X_OK)):
            return "unreachable", f"the python {self.python} does not exist or cannot run"
        return "reachable", f"work folder {self.store.root} and python {self.python} exist"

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
            problem = self._prepare(jid, job)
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
                ph, popen = self._spawn(jid, job, phase)
                if self.store.status(jid)["state"] != states.RUNNING:
                    self.store.update(jid, state=states.RUNNING, started_at=self._wall())
            kind, code = self._wait(jid, ph, popen, cancel)
            if kind == "stopped":
                return
            self.store.set_phase(jid, phase, outcome=kind, exit=code)
            if phase == "smoke":
                problem = self._smoke_problem(jid, job, kind, code)
                self.store.update(jid, smoke={"passed": problem is None, "exit": code})
                if kind == "cancel":
                    return self._finish(jid, job, entry, states.CANCELLED, "cancelled during the smoke")
                if kind == "lost":
                    return self._finish(jid, job, entry, states.INTERRUPTED, "the smoke's process ended without an exit code")
                if problem:
                    return self._finish(jid, job, entry, states.FAILED, problem)
                continue
            return self._end_training(jid, job, entry, kind, code)

    def _end_training(self, jid, job, entry, kind: str, code) -> None:
        kept = self._checkpoint_exists(jid, job)
        if kind == "exit":
            return self._finish(jid, job, entry, states.DONE if code == 0 else states.FAILED, None if code == 0 else f"the recipe ended with exit {code}")
        if kind == "deadline":
            return (self._finish(jid, job, entry, states.STOPPED_WITH_CHECKPOINT, f"max_runtime {job.max_runtime} reached; it kept a checkpoint") if kept else
                    self._finish(jid, job, entry, states.FAILED, f"max_runtime {job.max_runtime} reached and it had saved no checkpoint"))
        if kind == "cancel":
            return (self._finish(jid, job, entry, states.STOPPED_WITH_CHECKPOINT, "cancelled; it kept a checkpoint") if kept else
                    self._finish(jid, job, entry, states.CANCELLED, "cancelled before its first save"))
        self._finish(jid, job, entry, states.INTERRUPTED, "its process ended without an exit code: the machine or something else stopped it")

    def _out(self, jid, job) -> Path:
        return self.store.dir(jid) / "work" / "src" / job.out_dir

    def _checkpoint_exists(self, jid, job) -> bool:
        out = self._out(jid, job)
        return out.is_dir() and any(p.suffix == ".pt" and p.is_file() and not p.is_symlink() for p in out.iterdir())

    def _smoke_problem(self, jid, job, kind, code) -> str | None:
        """None when the smoke passed. Only its exit code and smoke.json are read: its log is never parsed."""
        if kind == "deadline":
            return f"the smoke ran past smoke_runtime {job.smoke_runtime} and was stopped: no training was started"
        if kind != "exit":
            return None
        if code != 0:
            return f"the smoke gate failed (exit {code}): no training was started"
        path = self._out(jid, job) / "smoke.json"
        try:
            doc = json.loads(path.read_text()) if path.is_file() and not path.is_symlink() else None
        except (OSError, ValueError):
            doc = None
        if not isinstance(doc, dict):
            return "the smoke exited 0 but wrote no smoke.json (or not JSON): that is not a pass, and no training was started"
        if "commit" in doc and doc["commit"] != job.recipe["commit"]:
            return "the smoke's smoke.json names another commit than the job's: no training was started"
        return None

    def _prepare(self, jid, job) -> str | None:
        """The checkout, the lock, the entry and the inputs; None when ready, else why not."""
        d = self.store.dir(jid)
        work, src = d / "work", d / "work" / "src"
        if work.exists():
            shutil.rmtree(work)
        work.mkdir()
        (work / "home").mkdir()
        env = clean_env(work / "home", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="file:https:ssh")
        r = job.recipe
        for cmd, what in ((["git", "clone", "--no-checkout", "--", r["repo"], str(src)], "clone the repository"),
                          (["git", "-C", str(src), "-c", "advice.detachedHead=false", "checkout", "--detach", r["commit"]], f"check out commit {r['commit'][:12]}")):
            with open(self.store.log_path(jid), "ab") as log:
                try:
                    done = subprocess.run(cmd, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, timeout=CLONE_TIMEOUT_S)
                except (OSError, subprocess.SubprocessError) as e:
                    return f"could not {what}: {type(e).__name__}: {e}"
            if done.returncode != 0:
                return f"could not {what} (git exit {done.returncode}; see the logs): the commit must exist in the repository"
        head = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"], env=env, capture_output=True, text=True).stdout.strip()
        if head != r["commit"]:
            return f"the checkout is at {head[:12]}, not the job's commit {r['commit'][:12]}"
        want = r["environment"].get("lock_sha256")
        lock = src / "uv.lock"
        have = hashlib.sha256(lock.read_bytes()).hexdigest() if lock.is_file() and not lock.is_symlink() else None
        if want and have != want:
            return f"the checkout's uv.lock ({(have or 'none')[:12]}) is not the lock the job names ({want[:12]}): nothing was run"
        for key in ("entry",) + (("smoke_entry",) if "smoke" in job.gates else ()):
            p = (src / r[key]).resolve()
            if not (p.is_file() and src.resolve() in p.parents):
                return f"the recipe's {key} {r[key]!r} is not a file of the checkout"
        inputs = work / "inputs"
        inputs.mkdir()
        for name in job.inputs:
            shutil.copyfile(d / "bundle" / "inputs" / name, inputs / name)
        return None

    def _spawn(self, jid, job, phase: str) -> tuple:
        d = self.store.dir(jid)
        src = d / "work" / "src"
        entry = job.recipe["smoke_entry" if phase == "smoke" else "entry"]
        exit_file = f"{phase}.exit"
        (d / exit_file).unlink(missing_ok=True)
        # `env -i` drops what the shell itself adds (PWD, SHLVL, _): the recipe sees PATH and HOME and nothing else
        cmd = ["/bin/sh", "-c", '/usr/bin/env -i PATH="$PATH" HOME="$HOME" "$@"; rc=$?; echo "$rc" > "$0"; exit "$rc"', str(d / exit_file), self.python, entry, *arguments(job)]
        self.store.note(jid, f"{phase} started: {entry}")
        with open(self.store.log_path(jid), "ab") as log:
            popen = subprocess.Popen(cmd, cwd=src, env=clean_env(d / "work" / "home"), stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        ident = proc_identity(popen.pid)
        runtime = job.smoke_runtime if phase == "smoke" else job.max_runtime
        now = self._wall()
        ph = {"pid": popen.pid, "start": ident[1] if ident else None, "started_at": now, "deadline_at": now + duration_s(runtime), "exit_file": exit_file}
        self.store.set_phase(jid, phase, **ph)
        self.store.update(jid, phase=phase)
        return ph, popen

    def _wait(self, jid, ph: dict, popen, cancel: threading.Event) -> tuple:
        """(kind, exit code): `exit`, `deadline` (killed at its end), `cancel` (killed on request), `lost` (gone with no exit code), or `stopped` (this service stopped watching)."""
        while True:
            if self.stopping.is_set():
                return "stopped", None
            if not is_alive(ph, popen):
                path = self.store.dir(jid) / ph["exit_file"]
                try:
                    return "exit", int(path.read_text().strip())
                except (OSError, ValueError):
                    return "lost", None
            if cancel.is_set():
                self._kill(ph, popen)
                return "cancel", None
            if self._wall() >= ph["deadline_at"]:
                self._kill(ph, popen)
                return "deadline", None
            time.sleep(self.poll_s)

    def _kill(self, ph: dict, popen) -> None:
        """SIGTERM to the process's group, then SIGKILL after the grace period; never to a pid that is no longer the process that was started."""
        for sig, wait in ((signal.SIGTERM, self.grace_s), (signal.SIGKILL, 5.0)):
            if not is_alive(ph, popen):
                return
            try:
                os.killpg(ph["pid"], sig)
            except (ProcessLookupError, PermissionError):
                return
            end = time.time() + wait
            while time.time() < end and is_alive(ph, popen):
                time.sleep(0.05)

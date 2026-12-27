"""What the trainer service's tests share: a check that prints PASS or FAIL, a scratch folder under TMPDIR, and a `Lab`: an installation file with an approval key and
trainers, a git repository holding a fake recipe (a few lines of Python that write what a trainer writes), a trainer service on a free loopback port, and the calls
a client makes. Nothing here reaches a real trainer, a network or a model."""

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from learning import approval, job as J
from outpost_train.launcher import DirectLauncher
from outpost_train.service import Service
from runfile import installation

KEY = "approval-test-key-not-a-secret"
SECRET_NAME, SECRET_VALUE = "TRAIN_TEST_API_TOKEN", "s3cr3t-value-that-must-not-reach-a-recipe"
CLOCK = 1_800_000_000          # the service's clock for tokens and windows (2027-01-15): a fixed instant, so a test says where the window is


class Checks:
    def __init__(self, label):
        self.label, self.failures = label, []

    def __call__(self, name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
        if not cond:
            self.failures.append(name)

    def done(self):
        print(self.label, "FAIL " + ", ".join(self.failures) if self.failures else "PASS")
        sys.exit(1 if self.failures else 0)


def scratch(prefix):
    tmp = Path(tempfile.mkdtemp(prefix=prefix))
    atexit.register(shutil.rmtree, tmp, True)
    return tmp


TRAIN = '''
import argparse, json, os, pathlib, sys, time
ap = argparse.ArgumentParser()
ap.add_argument("--seed"); ap.add_argument("--ckpt-every"); ap.add_argument("--out"); ap.add_argument("--mode", default="ok"); ap.add_argument("--probe", action="append", default=[])
for flag in ("--lsdir", "--wdir", "--connect", "--unix"):
    ap.add_argument(flag, action="append", default=[])
a, _ = ap.parse_known_args()
out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
(out / "trained.marker").write_text(a.mode)
(out / "env.json").write_text(json.dumps(sorted(os.environ)))
(out / "cwd.txt").write_text(os.getcwd())
(out / "home.txt").write_text(os.environ["HOME"])
(out / "curves.json").write_text(json.dumps({"reward": [1.0, 2.0, 3.0]}))
side = {"task": "Fake-Nav", "obs_layout": "nav-1343-v1", "policy_step_s": 0.02, "lateral_limit": 0.12, "robot": "duck", "layer": "local_controller"}
if a.mode == "fail":
    print("boom", flush=True)
    sys.exit(3)
(out / "model_0.onnx").write_bytes(b"model zero, seed " + a.seed.encode())
(out / "model_0.onnx.json").write_text(json.dumps(side))
if a.mode == "probe":
    got = {}
    for path in a.probe:
        try:
            open(path, "ab").close()
            got[path] = "opened"
        except OSError as e:
            got[path] = e.__class__.__name__
    (out / "probe.json").write_text(json.dumps(got))
    sys.exit(0)
def attempt(f):
    try:
        return f()
    except Exception as e:
        return e.__class__.__name__


def tcp(spec):
    import socket
    host, port = spec.rsplit(":", 1)
    socket.create_connection((host, int(port)), timeout=3).close()
    return "connected"


def unix(path):
    import socket
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(3)
    s.connect(path)
    return "connected"


def writes(d):
    open(os.path.join(d, "w.txt"), "w").close()
    return "written"


if a.mode == "contain":
    got = {"read": {p: attempt(lambda p=p: open(p, "rb").read(1) and "read") for p in a.probe}, "list": {p: attempt(lambda p=p: sorted(os.listdir(p))) for p in a.lsdir},
           "write": {p: attempt(lambda p=p: writes(p)) for p in a.wdir}, "tcp": {c: attempt(lambda c=c: tcp(c)) for c in a.connect}, "unix": {u: attempt(lambda u=u: unix(u)) for u in a.unix}}
    import ctypes, getpass
    got["env"] = {"user": attempt(getpass.getuser), "tilde": os.path.expanduser("~"), "userns": ctypes.CDLL(None, use_errno=True).unshare(0x10000000), "sys": os.path.exists("/sys/class"), "environ": sorted(os.environ)}
    (out / "contain.json").write_text(json.dumps(got))
    sys.exit(0)
if a.mode == "mp" and __name__ == "__main__":
    import multiprocessing as mp
    sys.path.insert(0, str(out))
    (out / "mpmod.py").write_text("def work(q, lock):\\n    with lock:\\n        q.put('from the child')\\n")
    import mpmod
    before = sorted(os.listdir("/dev/shm"))
    ctx = mp.get_context("spawn")
    q, lock = ctx.Queue(), ctx.Lock()
    p = ctx.Process(target=mpmod.work, args=(q, lock))
    p.start()
    msg = attempt(lambda: q.get(timeout=30))
    p.join(30)
    (out / "mp.json").write_text(json.dumps({"msg": msg, "exitcode": p.exitcode, "shm_before": before, "shm_during": sorted(os.listdir("/dev/shm"))}))
    sys.exit(0)
if a.mode == "native":
    import ctypes, shutil
    libs = [p for p in ("/usr/lib/libz.so.1", "/usr/lib/x86_64-linux-gnu/libz.so.1", "/usr/lib64/libz.so.1") if os.path.exists(p)]

    def load(where):
        dst = os.path.join(where, "copied-lib.so")
        shutil.copyfile(libs[0], dst)
        lib = ctypes.CDLL(dst)
        lib.zlibVersion.restype = ctypes.c_char_p
        return lib.zlibVersion().decode()
    import subprocess

    def built(where):
        c = os.path.join(where, "answer.c")
        open(c, "w").write("int answer(void) { return 42; }\\n")
        r = subprocess.run(["cc", "-shared", "-fPIC", "-o", os.path.join(where, "answer.so"), c], capture_output=True, text=True)
        if r.returncode:
            return "cc: " + r.stderr[:200]
        return ctypes.CDLL(os.path.join(where, "answer.so")).answer()
    (out / "native.json").write_text(json.dumps({"compiler": shutil.which("cc") or shutil.which("gcc"), "lib": libs[:1], "home": attempt(lambda: load(os.environ["HOME"])), "tmp": attempt(lambda: load("/tmp")),  # tmp-ok: the sandbox's own /tmp, a path inside the recipe's view
                                                 "built_home": attempt(lambda: built(os.environ["HOME"])), "built_tmp": attempt(lambda: built("/tmp"))}))  # tmp-ok: the sandbox's own /tmp, a path inside the recipe's view
    sys.exit(0)
if a.mode == "setsid":
    import subprocess
    child = subprocess.Popen(["sleep", "120"], start_new_session=True)
    (out / "child.pid").write_text(str(child.pid))
    print("spawned a child in a session of its own", flush=True)
    time.sleep(120)
if a.mode == "onterm":
    import signal

    def saved(*_):
        (out / "term.txt").write_text("saved on SIGTERM")
        (out / "ckpt_0.pt").write_bytes(b"a checkpoint, saved when told to stop")
        sys.exit(0)
    signal.signal(signal.SIGTERM, saved)
    (out / "ready").write_text("1")
    time.sleep(120)
if a.mode == "ignoreterm":
    import signal
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    (out / "ready").write_text("1")
    time.sleep(120)
if a.mode == "spawn":
    import subprocess
    child = subprocess.Popen(["sleep", "60"])
    (out / "child.pid").write_text(str(child.pid))
    print("spawned", flush=True)
    time.sleep(60)
if a.mode == "noisy":
    for i in range(300):
        print("line %d " % i + "x" * 990, flush=True)
if a.mode == "short":
    time.sleep(2)
if a.mode in ("slow", "ckpt-slow"):
    if a.mode == "ckpt-slow":
        (out / "ckpt_0.pt").write_bytes(b"a checkpoint, never opened")
    print("training", flush=True)
    time.sleep(60)
(out / "model_1.onnx").write_bytes(b"model one, seed " + a.seed.encode())
(out / "model_1.onnx.json").write_text(json.dumps(side))
print("done", flush=True)
'''

SMOKE = '''
import argparse, json, pathlib, sys
ap = argparse.ArgumentParser()
ap.add_argument("--out"); ap.add_argument("--smoke", default="pass")
a, _ = ap.parse_known_args()
out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
if a.smoke == "nojson":
    print("SMOKE PASS")
    sys.exit(0)
(out / "smoke.json").write_text(json.dumps({"checks": {"obs": a.smoke == "pass"}, "pins": {}, "durations": {"total_s": 0.1}}))
if a.smoke == "fail":
    print("SMOKE FAIL the observation layout is wrong")
    sys.exit(1)
if a.smoke == "badjson":
    (out / "smoke.json").write_text("not json")
if a.smoke == "hang":
    import time
    time.sleep(60)
print("SMOKE PASS")
'''


def git(repo, *args):
    env = {"PATH": os.environ["PATH"], "HOME": str(repo), "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", "-c", "user.name=trainer-test", "-c", "user.email=trainer-test@example.test", "-c", "commit.gpgsign=false", *args], cwd=repo, env=env,
                          check=True, capture_output=True, text=True).stdout.strip()


def make_repo(tmp: Path, tree: dict | None = None, sub: str = "") -> tuple:
    """A git repository holding the fake recipe (at its root, or under `sub` with a root lock of its own that is NOT the recipe's), or the files of `tree` ({relative path: Path of a
    folder to copy there})."""
    repo = Path(tempfile.mkdtemp(prefix="recipe-repo-", dir=tmp))
    os.chmod(repo, 0o755)
    here = repo / sub if sub else repo
    here.mkdir(parents=True, exist_ok=True)
    if tree:
        for rel, folder in tree.items():
            shutil.copytree(folder, repo / rel, ignore=shutil.ignore_patterns("__pycache__", "out", "*.pyc"))
    else:
        (here / "train.py").write_text(TRAIN)
        (here / "smoke.py").write_text(SMOKE)
        (here / "uv.lock").write_text("# the recipe's lock, for a test\n")
        if sub:
            (repo / "uv.lock").write_text("# a lock of the whole repository, which is not the recipe's\n")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "the fake recipe")
    import hashlib
    lock = next(repo.glob("**/uv.lock")) if tree else (here / "uv.lock")
    return repo, git(repo, "rev-parse", "HEAD"), hashlib.sha256(lock.read_bytes()).hexdigest()


LAPTOP = {"name": "this-laptop", "kind": "local", "accelerator": "none", "memory_gb": 16, "owner": "the operator", "run_as": "outpost-train", "python": sys.executable}
FRIEND = {"name": "friend-colab", "kind": "manual", "owner": "a-friend", "accelerator": "cuda", "memory_gb": 16}
RENTED = {"name": "rented-a100", "kind": "ssh", "accelerator": "cuda", "memory_gb": 80, "host": "gpu.example.net", "user": "ubuntu",
          "key_file": "/nonexistent/rented.key", "known_hosts": "/nonexistent/rented.hosts"}


class Lab:
    def __init__(self, prefix="trainhost-", trainers=None, python=None, clock=CLOCK, with_key=True, bind="127.0.0.1:0", token=None, work=None, run_as=None, shared=None, tree=None, sub="", **svc):
        """`work` and `run_as` name a real work folder and user (the manual target); `shared` is a folder the run-as user can read, where the recipe's repository is made."""
        self.tmp = scratch(prefix)
        self.repo, self.commit, self.lock = make_repo(Path(shared) if shared else self.tmp, tree, sub)
        self.sub = sub
        self.work = Path(work) if work else self.tmp / "work"
        self.work.mkdir(exist_ok=True)
        mine = lambda e: {**e, **({"work": str(self.work), **({"python": python} if python else {}), **({"run_as": run_as} if run_as else {})} if e["kind"] == "local" else {})}      # noqa: E731
        doc = {"installation": 1, "data": str(self.tmp / "data"), "trainers": [mine(e) for e in (trainers or [LAPTOP, FRIEND, RENTED])]}
        self.key_file = self.tmp / "approval.key"
        if with_key:
            self.key_file.write_text(KEY + "\n")
            os.chmod(self.key_file, 0o600)
            doc["approval_key_file"] = str(self.key_file)
        self.import_key = self.tmp / "import.key"
        self.import_key.write_text("import-test-key-not-a-secret\n")
        os.chmod(self.import_key, 0o600)
        doc["import_key_file"] = str(self.import_key)
        self.ipath = self.tmp / "installation.json"
        self.ipath.write_text(json.dumps(doc))
        self.inst = installation.load(self.ipath)
        self.svc_args = {"bind": bind, "token": token, "clock": lambda: clock, "poll_s": 0.05, "grace_s": 1.0, "say": lambda m: None, **svc}
        self.services = []
        self.jobs = 0
        self.start()

    def start(self, **over):
        if getattr(self, "svc", None) is not None:      # a restart is a new service: the old one lets go of the work folder's lock first
            self.svc.shutdown()
        kw = dict(self.svc_args, **over)
        self.svc = Service(self.inst, launcher=kw.pop("launcher", DirectLauncher), **kw)
        self.svc.recover()
        threading.Thread(target=self.svc.serve, daemon=True).start()
        for _ in range(100):
            if self.svc.server is not None:
                break
            time.sleep(0.02)
        self.base = f"http://127.0.0.1:{self.svc.server.server_address[1]}"
        self.services.append(self.svc)
        return self.svc

    def stop(self):
        for s in self.services:
            s.shutdown()

    # a job ------------------------------------------------------------------------------------------------------------------------------------

    def spec(self, trainer="this-laptop", **over):
        self.jobs += 1
        doc = {"job": 1, "trainer": trainer,
               "recipe": {"repo": str(self.repo), "commit": self.commit, "entry": f"{self.sub}/train.py" if self.sub else "train.py", "environment": {"lock_sha256": self.lock},
                          "args": {"template": {"seed": "--seed", "checkpoint_interval": "--ckpt-every", "out_dir": "--out"}, "extra": ["--mode", "ok"]}},
               "checkpoint_interval": 5, "seed": 7, "max_runtime": "30s", "out_dir": "out", "attempt": self.jobs,
               "requirements": {"accelerator": "none", "memory_gb": 4}}
        for k, v in over.items():
            if k == "extra":
                doc["recipe"]["args"]["extra"] = v
            elif k == "requirements":
                doc["requirements"].update(v)
            else:
                doc[k] = v
        return doc

    def bundle(self, spec=None, inputs=None, **over) -> tuple:
        """(Job, folder): the job bundle `outpost-learn job make` would write."""
        job = J.Job.from_doc(spec or self.spec(**over))
        dest = self.tmp / f"job-{job.id[:12]}"
        J.write_bundle(job, inputs or {}, dest)
        return job, dest

    def approve(self, job, action="submit", now=CLOCK, **over):
        kw = dict(action=action, job_id=job.id, trainer=job.trainer, commit=job.recipe["commit"], usd_cap=job.requirements.get("usd_cap"),
                  gpu_hours_cap=job.requirements.get("gpu_hours_cap"), ends_before=job.requirements.get("ends_before"))
        kw.update(over)
        return approval.mint(KEY, now=now, **kw)[0]

    # calls ------------------------------------------------------------------------------------------------------------------------------------

    def call(self, method, path, body=None, token=None, base=None):
        req = urllib.request.Request((base or self.base) + path, data=None if body is None else json.dumps(body).encode(), method=method,
                                     headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def submit(self, job, folder, token="mint", **kw):
        return self.call("POST", "/submit", {"job_dir": str(folder), **({"approval": self.approve(job) if token == "mint" else token} if token is not None else {})}, **kw)

    def raw(self, data: bytes, host=None) -> bytes:
        """What the service answers to bytes written to its socket as they are: a client that is not urllib."""
        import socket
        s = socket.create_connection(("127.0.0.1", self.svc.server.server_address[1]))
        s.settimeout(3)
        try:
            s.sendall(data)
            out = b""
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    return out
                out += chunk
        except socket.timeout:
            return out or b"NO REPLY"
        finally:
            s.close()

    def wait(self, jid, states=None, timeout=40.0):
        end = time.time() + timeout
        while time.time() < end:
            st, b = self.call("GET", f"/jobs/{jid}")
            if st == 200 and (b["state"] in states if states else b["state"] in ("done", "stopped_with_checkpoint", "interrupted", "failed", "cancelled", "expired")):
                return b
            time.sleep(0.05)
        return self.call("GET", f"/jobs/{jid}")[1]


def code(b):
    return (b.get("error") or {}).get("code")

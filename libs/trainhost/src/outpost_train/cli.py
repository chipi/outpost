"""outpost-train: the trainer service (RFC-0057 step 5) and the commands a person uses it with.

    outpost-train serve [--bind 127.0.0.1:8090] [--installation FILE]    the service: trainers, check, submit, jobs, logs, cancel, fetch over HTTP
    outpost-train make-key FILE                  a new random key file (mode 0600, never printed, never over an existing file): for the installation's approval_key_file
    outpost-train check ENTRY                    is the trainer entry reachable now, and if not why
    outpost-train submit JOB_DIR                 send a job bundle (the approval is asked for)
    outpost-train watch JOB                      follow a job to its end, printing its log
    outpost-train cancel JOB                     stop a job (the approval is asked for)
    outpost-train fetch JOB                      assemble the result bundle (the approval is asked for), then print the exact import command
    outpost-train clean JOB [--force]            remove a finished, fetched job's work folder; a live or unfetched one only with --force

Loopback by default; bound beyond it the service refuses to start without $OUTPOST_TRAIN_TOKEN, which the other commands send too. The commands reach the service the installation's
`train_service` names (or `--service URL`). The approval is a token Mission Control makes (the page's Approve button): it is read from a hidden prompt, or from standard input when
that is not a terminal, and is never an argument. The installation names the trainers (`trainers`), the approval key (`approval_key_file`) and where the jobs are kept
(`<state>/train`). The API: libs/trainhost/CONTRACT.md."""

import argparse
import getpass
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from learning import states
from runfile import installation, layout

from . import launcher as launching, service
from .store import JOB_ID
from .client import Client, ServiceError

TERMINAL_OK = (states.DONE, states.STOPPED_WITH_CHECKPOINT)


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="outpost-train", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--installation", help="the installation file (default: $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json)")
        p.add_argument("--service", help="the trainer service's URL (default: the installation's `train_service`); http or https, and on this machine unless --allow-remote-service")
        p.add_argument("--allow-remote-service", action="store_true", help="let --service name another machine: the approval is sent there, so only for a service you trust over a network you trust")

    sv = sub.add_parser("serve", help="the trainer service: submit, status, logs, cancel and fetch for the installation's trainers")
    sv.add_argument("--bind", default=service.DEFAULT_BIND, help="HOST:PORT to listen on (default %(default)s; beyond loopback needs $" + service.TOKEN_ENV + ")")
    sv.add_argument("--installation", help="the installation file (default: $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json)")
    mk = sub.add_parser("make-key", help="make a new random key file (mode 0600, never printed, never over an existing file), for the installation's approval_key_file")
    mk.add_argument("file", help="the new file's absolute path")
    ck = sub.add_parser("check", help="is a trainer entry reachable now, and if not why")
    ck.add_argument("entry")
    common(ck)
    sb = sub.add_parser("submit", help="send a job bundle (the approval is read from a hidden prompt or from stdin)")
    sb.add_argument("job_dir")
    common(sb)
    wt = sub.add_parser("watch", help="follow a job to its end, printing its log")
    wt.add_argument("job")
    wt.add_argument("--interval", type=float, default=2.0, help="seconds between asks (default %(default)s)")
    common(wt)
    cn = sub.add_parser("cancel", help="stop a job (the approval is read from a hidden prompt or from stdin)")
    cn.add_argument("job")
    common(cn)
    fe = sub.add_parser("fetch", help="assemble the job's result bundle (the approval is read as for submit), then print the exact import command")
    fe.add_argument("job")
    common(fe)
    cl = sub.add_parser("clean", help="remove a finished, fetched job's work folder (as the run-as user, then the operator's own parts)")
    cl.add_argument("job")
    cl.add_argument("--force", action="store_true", help="also a job that is live or whose result was never fetched")
    cl.add_argument("--installation", help="the installation file (default: $OUTPOST_INSTALLATION, else ~/.config/outpost/installation.json)")
    return ap


def _say(msg: str, file=None) -> None:
    print(msg, file=file or sys.stdout, flush=True)


def read_approval(stdin) -> str:
    """The approval token: a hidden prompt on a terminal, else one line of standard input. Never an argument (it would sit in argv and in the process list)."""
    if stdin is sys.stdin and sys.stdin.isatty():
        text = getpass.getpass("approval (hidden): ")
    else:
        text = stdin.readline()
    return text.strip()


def make_key(path: str) -> int:
    p = Path(path)
    if not p.is_absolute():
        _say(f"outpost-train: {path}: give the key file's absolute path (the key reader refuses a relative one)", sys.stderr)
        return 2
    try:
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)      # a key is never written over a file that is there
    except OSError as e:
        _say(f"outpost-train: {p}: {e.strerror}", sys.stderr)
        return 2
    with os.fdopen(fd, "w") as f:
        f.write(secrets.token_urlsafe(32) + "\n")
    _say(f"wrote {p} (mode 0600, random); the key is not shown. Name it as `approval_key_file` in the installation; Mission Control and this service read the same file.")
    return 0


def check_service_url(url: str, allow_remote: bool = False) -> str:
    """The URL when the commands may send the approval to it: http or https, no user information, and (unless allowed) a loopback host. ValueError otherwise."""
    from urllib.parse import urlsplit
    try:
        u = urlsplit(url) if isinstance(url, str) else None
        host = u.hostname if u else None
        u and u.port
    except ValueError:
        u = host = None
    if not (u and u.scheme in ("http", "https") and host and u.username is None and u.password is None):
        raise ValueError(f"the trainer service's URL must be http:// or https:// with a host and no user information, not {url!r}")
    if not allow_remote and not service.is_loopback(host):
        raise ValueError(f"{host} is not on this machine, and the approval would be sent there: use a loopback address, or --allow-remote-service if you trust that service and the network")
    return url.rstrip("/")


def _client(inst, a) -> Client:
    url = a.service or (inst.train_service if inst else None)
    if not url:
        raise ValueError("no trainer service: the installation names no `train_service`, and --service was not given")
    return Client(check_service_url(url, a.allow_remote_service))


def import_command(inst, bundle: str, job_id: str) -> str:
    cmd = f"outpost-runner model import --bundle {bundle} --job {job_id} --confirm --installation {inst.source}"
    cmd += f" --key-file {inst.import_key_file}" if inst.import_key_file else ""
    runner = Path(__file__).resolve().parents[4] / "libs" / "runner"        # the repository's runner project: outpost-runner is not on PATH, so it is run through uv from there
    return f"cd {runner} && uv run {cmd}" if runner.is_dir() else cmd


def watch(client: Client, jid: str, interval: float, out=None) -> int:
    since, last = 0, None
    while True:
        job = client.call("GET", f"/jobs/{jid}")
        logs = client.call("GET", f"/jobs/{jid}/logs?since={since}")
        if logs["text"]:
            print(logs["text"], end="" if logs["text"].endswith("\n") else "\n", flush=True)
        since = logs["next"]
        if job["state"] != last:
            _say(f"-- {job['state']}" + (f": {job['reason']}" if job.get("reason") else ""))
            last = job["state"]
        if job["state"] in states.TERMINAL and not logs["text"]:
            return 0 if job["state"] in TERMINAL_OK else 1
        time.sleep(interval if not logs["text"] else 0)


def clean_job(inst, jid: str, force: bool, launcher_for) -> tuple:
    """(exit code, message). The work folder of a finished, fetched job is removed: what the run-as user made is deleted as that user, the rest (and the folder) by you."""
    if not (isinstance(jid, str) and JOB_ID.fullmatch(jid)):      # before any path is built: the id is joined to a folder this command then deletes
        return 2, f"{jid!r} is not a job id (64 lower-case hex digits)"
    root = layout.state(inst) / "train" / jid
    try:
        status = json_load(root / "status.json")
        handle = json_load(root / "handle.json")
    except (OSError, ValueError):
        return 2, f"{jid}: no such job in {layout.state(inst) / 'train'}"
    entry = inst.trainer(handle["trainer"])
    if entry is None or entry.kind != "local":
        return 2, f"{jid}: its trainer {handle['trainer']!r} is not a local entry of this installation"
    state = status["state"]
    if state in states.LIVE and not force:
        return 2, f"{jid} is {state}, a live job: cancel it first, or use --force to remove its folder under it"
    if state in states.RESULT_STATES and not (root / "result").is_dir() and not force:
        return 2, f"{jid} ended {state} and its result was not fetched: fetch it first (`outpost-train fetch {jid}`), or use --force to throw it away"
    work = Path(entry.work) / jid
    if not work.exists():
        return 0, f"{jid}: nothing to clean ({work} is not there)"
    launcher = launcher_for(entry)
    uid = launcher.cleaning_uid()
    if isinstance(uid, str):
        return 2, f"{jid}: {uid}"
    done = subprocess.run(launcher.wrap(["/usr/bin/find", str(work), "-mindepth", "1", "-uid", str(uid), "-delete"]), stdin=subprocess.DEVNULL, capture_output=True, text=True)
    left = []
    shutil.rmtree(work, onerror=lambda f, p, e: left.append(p))
    if work.exists():
        return 2, f"{jid}: could not remove everything under {work} ({left[:3]}): {done.stderr.strip()[:200]}"
    return 0, f"{jid}: removed {work}"


def json_load(path: Path):
    import json
    return json.loads(path.read_text())


def run_service(a) -> int:
    try:
        inst = installation.load(a.installation)
        svc = service.Service(inst, a.bind, os.environ.get(service.TOKEN_ENV))
        svc.recover()
    except (installation.InstallationError, ValueError) as e:
        print(f"outpost-train: {e}", file=sys.stderr)
        return 2
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    threading.Thread(target=svc.serve, daemon=True).start()
    while svc.server is None and not stop.is_set():
        stop.wait(0.05)
    print(f"outpost-train: serving http://{svc.host}:{svc.port} for {len(inst.trainers)} trainers of {inst.source}, jobs in {svc.root}"
          f"{'' if svc.token else ' (no service token)'}{'' if inst.approval_key_file else ' (NO approval_key_file: every submit is refused)'}", flush=True)
    stop.wait()
    svc.shutdown()
    return 0


def main(argv=None, stdin=None) -> int:
    a = parser().parse_args(argv)
    stdin = stdin if stdin is not None else sys.stdin
    if a.cmd == "serve":
        return run_service(a)
    if a.cmd == "make-key":
        return make_key(a.file)
    try:
        inst = installation.load(a.installation)
        if a.cmd == "clean":
            rc, msg = clean_job(inst, a.job, a.force, lambda e: launching.SudoLauncher(e))
            _say(msg, sys.stderr if rc else sys.stdout)
            return rc
        client = _client(inst, a)
        if a.cmd == "check":
            r = client.call("POST", "/check", {"trainer": a.entry})
            _say(f"{r['trainer']}: {r['status']}: {r['detail']}")
            return 0 if r["status"] == "reachable" else 1
        if a.cmd == "watch":
            return watch(client, a.job, a.interval)
        approval = read_approval(stdin)
        if not approval:
            _say("outpost-train: no approval given: it is a token Mission Control makes (the Approve button on the Training panel); nothing was sent", sys.stderr)
            return 2
        if a.cmd == "submit":
            job_dir = str(Path(a.job_dir).resolve())
            r = client.call("POST", "/submit", {"job_dir": job_dir, "approval": approval})
            _say(f"job {r['job_id']} {r['state']}" + (" (it was submitted before: this is its first handle)" if r.get("existing") else ""))
            _say(f"follow it: outpost-train watch {r['job_id']}")
            return 0
        if a.cmd == "cancel":
            r = client.call("POST", f"/jobs/{a.job}/cancel", {"approval": approval})
            _say(f"job {r['job_id']} {r['state']}: " + ("cancel asked, it ends in a moment" if r["cancelled"] else "nothing to stop, it had ended"))
            return 0
        if a.cmd == "fetch":
            r = client.call("POST", f"/jobs/{a.job}/fetch", {"approval": approval})
            _say(f"result bundle: {r['bundle']}\n  sha256 {r['bundle_sha256']}, model {r['model_sha256']}, ended {r['state']}{', late' if r['late'] else ''}")
            _say("Nothing is imported yet. To import it, with your import key (check first by leaving out --confirm):")
            _say("  " + import_command(inst, r["bundle"], r["job_id"]))
            if not inst.import_key_file:
                _say("  (the installation names no import_key_file: make one and name it before --confirm can work)")
            return 0
    except ServiceError as e:
        _say(f"outpost-train: {e}", sys.stderr)
        return 2
    except (installation.InstallationError, ValueError) as e:
        _say(f"outpost-train: {e}", sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())

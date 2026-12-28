"""The trainer service (RFC-0057 section 4, step 5): one per machine, the control surface in front of the trainers' adapters. `outpost-train serve [--bind HOST:PORT]`
(default 127.0.0.1:8090). Standard library only, JSON over HTTP, a sibling of the host service (libs/simhost) and built the same way.

    GET  /trainers                 {"trainers": [{name, kind, accelerator, memory_gb, owner, ..., last_check}]}: each entry of the installation, its capabilities (the owner's word),
                                   and the last `check` (null before the first)
    POST /check                    {trainer}   {"status": "reachable" | "unreachable" | "not checked", detail, at}: `local` is reachable when the sudo probes pass (the run-as user is another user, its python runs, the work folder is writable by both, /bin/kill is allowed);
                                   `manual` is never checked (hand-carried); `ssh` is not built (step 6)
    POST /submit                   {job_dir, approval}   202 {job_id, state, existing: false}; 200 and the first handle when the id was submitted before (idempotent)
    GET  /jobs/<id>                {job_id, trainer, kind, state, reason, history, phase, submitted_at, started_at, ended_at, late, smoke}
    GET  /jobs/<id>/logs?since=N   {text, since, next, size, state}: the combined output from byte N, at most 256 KiB, UNREDACTED (a recipe must not print its environment)
    POST /jobs/<id>/cancel         {approval}   202 {cancelled: true}: SIGTERM, then SIGKILL, best effort; 200 {cancelled: false} for a job that ended
    POST /jobs/<id>/fetch          {approval}   200 {bundle, bundle_sha256, model_sha256, state, late}: the result bundle, for the operator's import; never imported here

`manual` refuses submit, cancel and fetch (409 no_adapter: its states are entered in Mission Control), `ssh` 501 adapter_not_built. A job is `<state>/train/<job id>/` (store.py).

The approval (learning.approval): `submit`, `cancel` and `fetch` need `approval`, a token Mission Control made with the installation's `approval_key_file` for this job id,
trainer, commit, caps, window and action (`submit`, `cancel` or `fetch`: a token for one is refused for another, reason wrong_action). It is checked against the job this service holds, never the job the caller describes; any mismatch, an expiry or a nonce used before is 403
approval_refused with a `reason`. A nonce is spent by a submit that makes a job, by a cancel and by a fetch; a submit of a job that exists spends none (so a retry whose
answer was lost gets its first handle). The key file is read on each call. A process that can read it can make a token: the token stops a process that cannot.

Reach: loopback by default. Bound beyond it, the service refuses to start without $OUTPOST_TRAIN_TOKEN, and every call but `GET /trainers` needs `Authorization: Bearer
<token>`; a token that is set is also required on loopback. This is the service's own token and is not the approval. On SIGTERM the service stops and leaves the trainings running."""

from __future__ import annotations

import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from learning import approval, bundle, job as J, states
from learning.errors import ApprovalRefused, Refused as LearningRefused
from learning.window import window_ok
from runfile import layout

from . import fetch, launcher as launching, local, sandbox
from .store import JOB_ID, Store

DEFAULT_BIND = "127.0.0.1:8090"
TOKEN_ENV = "OUTPOST_TRAIN_TOKEN"
MAX_BODY = 1 << 20
LOG_CHUNK = 256 << 10


class Refused(Exception):
    """An answer that is no: the HTTP status, a code a caller can match, the reason."""

    def __init__(self, status: int, code: str, message: str, **extra):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


def is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        pass
    try:
        found = {ipaddress.ip_address(i[4][0]).is_loopback for i in socket.getaddrinfo(host, None)}
    except (OSError, ValueError):
        return False
    return found == {True}


def split_bind(bind: str) -> tuple:
    host, _, port = bind.rpartition(":")
    if not host or not port.isdigit() or not 0 <= int(port) < 65536:
        raise ValueError(f"--bind must be HOST:PORT, like {DEFAULT_BIND}, not {bind!r}")
    return host.strip("[]"), int(port)


def _need(body: dict, key: str) -> str:
    v = body.get(key)
    if not isinstance(v, str) or not v:
        raise Refused(400, "bad_request", f"'{key}' is required: a non-empty string")
    return v


class Service:
    def __init__(self, installation, bind: str = DEFAULT_BIND, token: str | None = None, clock=time.time, poll_s: float = 0.25, grace_s: float = 10.0,
                 say=lambda m: print(m, flush=True), log_cap: int = local.LOG_CAP, launcher=None, sudo: str = launching.SUDO, request_timeout: float = 15.0):
        """`clock` is the instant a token and a window are judged at (a test fixes it); a run's own deadlines use the wall clock. `launcher` (an entry -> launcher callable) and `sudo`
        (the path of sudo) are for the tests only: they are arguments of this constructor and of nothing else (no installation key, option, variable or call reaches them), so a recipe
        runs as the entry's `run_as` user through /usr/bin/sudo -n whatever a caller asks over HTTP."""
        self.inst, self.say, self.clock = installation, say, clock
        self.host, self.port = split_bind(bind)
        self.token = token or None
        self.host_names = {"127.0.0.1", "localhost", "::1", self.host.lower()} | ({urlsplit(installation.train_service).hostname.lower()} if installation.train_service else set())
        if not is_loopback(self.host) and not self.token:
            raise ValueError(f"bound to {self.host}, beyond loopback: set ${TOKEN_ENV} (every call but GET /trainers needs it) or bind 127.0.0.1")
        try:
            root = layout.state(installation) / "train"
        except layout.NotNamed:
            raise ValueError(f"{installation.source}: the installation names no `state` folder (nor a `data` whose state/ folder is the default), where the trainer service keeps its jobs") from None
        self.store = Store(root)
        self.root = root
        self._make_launcher = launcher or (lambda entry: launching.SudoLauncher(entry, sudo, keep_out=self._keep_out()))
        self.runner = local.LocalRunner(self.store, self._make_launcher, say, poll_s, grace_s, log_cap=log_cap)
        self.server: ThreadingHTTPServer | None = None
        self.request_timeout = request_timeout
        self._locks: dict = {}
        self._submit_lock = threading.Lock()

    # -- helpers ------------------------------------------------------------------------------------------------------------------------------

    def _keep_out(self) -> list:
        """The folders no recipe is shown and no python tree may hold: the state, the data, the installation file's folder, the folders of the approval and import keys."""
        inst = self.inst
        folders = [self.root.parent, inst.data, Path(str(inst.source)).parent if inst.source else None, *(k.parent for k in (inst.approval_key_file, inst.import_key_file) if k)]
        return [str(f) for f in folders if f]

    def _entry(self, name: str):
        entry = self.inst.trainer(name)
        if entry is None:
            raise Refused(404, "no_such_trainer", f"the installation has no trainer named {name!r} (known: {', '.join(t.name for t in self.inst.trainers) or 'none'})")
        return entry

    @staticmethod
    def _adapter(entry) -> None:
        if entry.kind == "manual":
            raise Refused(409, "no_adapter", f"{entry.name} is a manual trainer: it has no adapter, and its states are entered in Mission Control")
        if entry.kind != "local":
            raise Refused(501, "adapter_not_built", f"{entry.name} is an {entry.kind} trainer: that adapter is not built yet (RFC-0057 step 6); only `local` runs jobs")

    def _verify(self, job, token, action: str) -> dict:
        """The approval's claims when it is a good one for this job; Refused 403 approval_refused otherwise. Spends nothing."""
        if not isinstance(token, str) or not token:
            raise Refused(403, "approval_refused", "this call needs the operator's approval: a token Mission Control makes (POST /training-requests/<id>/approve)", reason="missing")
        q = job.requirements
        try:
            return approval.verify(approval.load_key(self.inst.approval_key_file), token, job_id=job.id, trainer=job.trainer, commit=job.recipe["commit"], action=action,
                                   usd_cap=q.get("usd_cap"), gpu_hours_cap=q.get("gpu_hours_cap"), ends_before=q.get("ends_before"), now=self.clock())
        except ApprovalRefused as e:
            raise Refused(403, "approval_refused", e.message, reason=e.code) from None

    def _spend(self, claims: dict) -> None:
        if not self.store.use_nonce(claims["nonce"]):
            raise Refused(403, "approval_refused", "this approval was used already: each go is one use; ask for a new one", reason="reused")

    def _stored_job(self, jid: str):
        if not JOB_ID.fullmatch(jid) or not self.store.exists(jid):
            raise Refused(404, "no_such_job", f"no job {jid!r} here")
        return J.Job.from_doc(json.loads((self.store.dir(jid) / "job.json").read_text()))

    def _view(self, jid: str) -> dict:
        st = self.store.status(jid)
        handle = json.loads((self.store.dir(jid) / "handle.json").read_text())
        return {"job_id": jid, "trainer": handle["trainer"], "kind": handle["kind"], "state": st["state"], "reason": st.get("reason"), "history": st["history"],
                "phase": st.get("phase"), "submitted_at": st["submitted_at"], "started_at": st.get("started_at"), "ended_at": st.get("ended_at"), "late": st.get("late"),
                "smoke": st.get("smoke")}

    # -- the API ------------------------------------------------------------------------------------------------------------------------------

    def trainers(self) -> tuple:
        checks = self.store.checks()
        rows = [{"name": t.name, "kind": t.kind, "accelerator": t.accelerator, "memory_gb": t.memory_gb, "owner": t.owner, "rate_usd_per_h": t.rate_usd_per_h,
                 "max_runtime": t.max_runtime, "keep_clear": list(t.keep_clear), "ends_before": t.ends_before, "last_check": checks.get(t.name)} for t in self.inst.trainers]
        return 200, {"trainers": rows}

    def check(self, body: dict) -> tuple:
        entry = self._entry(_need(body, "trainer"))
        if entry.kind == "local":
            status, detail = self.runner.check(entry)
        elif entry.kind == "manual":
            status, detail = "not checked", "hand-carried: nothing here can reach it"
        else:
            status, detail = "not checked", "the ssh adapter is not built (RFC-0057 step 6)"
        row = {"trainer": entry.name, "status": status, "detail": detail, "at": time.time()}
        self.store.record_check(entry.name, {k: row[k] for k in ("status", "detail", "at")})
        return 200, row

    def submit(self, body: dict) -> tuple:
        folder = Path(_need(body, "job_dir"))
        if not folder.is_absolute():
            raise Refused(400, "bad_request", "'job_dir' must be an absolute path of a job bundle")
        try:
            bundle.verify(folder, "job")
            job = J.Job.from_doc(json.loads((folder / "job.json").read_text()))
        except LearningRefused as e:
            raise Refused(422, "job_refused" if isinstance(e, J.JobRefused) else "bad_bundle", e.message, reason=e.code) from None
        except (OSError, ValueError) as e:
            raise Refused(422, "bad_bundle", f"{folder} is not a job bundle: {e}") from None
        entry = self.inst.trainer(job.trainer)
        if entry is None:
            raise Refused(422, "job_refused", f"the installation has no trainer named {job.trainer!r}", reason="unknown_trainer")
        self._adapter(entry)
        report = J.validate(job, self.inst.trainers)
        if not report.ok:
            raise Refused(422, "job_refused", "; ".join(str(r) for r in report.refusals), reason=report.refusals[0].code)
        problem = local.refuse_at_submit(job)
        if problem:
            raise Refused(422, problem[0], problem[1])
        repo = sandbox.repo_path(job.recipe["repo"]) if entry.kind == "local" else None
        why = repo and self.runner.launcher(entry).repo_problem(repo)
        if why:
            raise Refused(422, "bad_repo", why)
        files = bundle.verify(folder, "job").manifest["files"]
        for name, digest in job.inputs.items():
            if files.get(f"inputs/{name}") != digest:
                raise Refused(422, "input_missing", f"the job names input {name} and the bundle does not carry that file: a local run needs it with the bundle")
        claims = self._verify(job, body.get("approval"), "submit")
        jid = job.id
        with self._submit_lock:
            if self.store.exists(jid):
                return 200, {**self._view(jid), "existing": True}
            busy = [j for j in self.store.live() if json.loads((self.store.dir(j) / "handle.json").read_text())["trainer"] == entry.name]
            if busy:
                raise Refused(409, "trainer_busy", f"{entry.name} is running job {busy[0][:12]}...: one job at a time on a local trainer", job_id=busy[0])
            problems = self.runner.launcher(entry).probe()
            if problems:
                raise Refused(409, "trainer_unreachable", f"{entry.name} cannot run a job now: {'; '.join(problems)}", reason="; ".join(problems))
            self._spend(claims)
            scratch = self.root / f".incoming-{secrets.token_hex(6)}"
            try:
                shutil.copytree(folder, scratch, symlinks=True)
                again = bundle.verify(scratch, "job")
                if J.Job.from_doc(json.loads((scratch / "job.json").read_text())).id != jid:
                    raise Refused(422, "bad_bundle", "the bundle changed while it was copied")
            except LearningRefused as e:
                shutil.rmtree(scratch, ignore_errors=True)
                raise Refused(422, "bad_bundle", e.message, reason=e.code) from None
            except Exception:
                shutil.rmtree(scratch, ignore_errors=True)
                raise
            ok, why = window_ok(job, entry, datetime.fromtimestamp(self.clock(), timezone.utc))
            handle = {"job_id": jid, "trainer": entry.name, "kind": entry.kind, "bundle_sha256": again.sha256}
            self.store.create(jid, (scratch / "job.json").read_bytes(), handle, states.REQUESTED if ok else states.EXPIRED, None if ok else why)
            os.replace(scratch, self.store.dir(jid) / "bundle")
            if ok:
                self.runner.launch(jid, job, entry)
            else:
                self.store.update(jid, ended_at=time.time())
        return 202, {**self._view(jid), "existing": False}

    def job(self, jid: str) -> tuple:
        self._stored_job(jid)
        return 200, self._view(jid)

    def logs(self, jid: str, since: str | None) -> tuple:
        self._stored_job(jid)
        try:
            start = int(since or 0)
            if start < 0:
                raise ValueError
        except ValueError:
            raise Refused(400, "bad_request", "'since' is a byte offset: 0 or more") from None
        path = self.store.log_path(jid)
        size = path.stat().st_size if path.exists() else 0
        data = b""
        if start < size:
            with open(path, "rb") as f:
                f.seek(start)
                data = f.read(LOG_CHUNK)
        return 200, {"job_id": jid, "since": start, "next": start + len(data) if data else min(start, size), "size": size, "text": data.decode("utf-8", errors="replace"), "state": self.store.status(jid)["state"]}

    def _acted(self, jid: str, body: dict, action: str):
        job = self._stored_job(jid)
        entry = self._entry(job.trainer)
        self._adapter(entry)
        return job, entry, self._verify(job, body.get("approval"), action)

    def cancel(self, jid: str, body: dict) -> tuple:
        _, _, claims = self._acted(jid, body, "cancel")
        with self._submit_lock:         # a job is recorded and started under this lock: a stop that comes between the two waits for the start, or it would be spent and stop nothing
            st = self.store.status(jid)
            if st["state"] not in states.LIVE:      # nothing to stop: the go is not spent
                return 200, {"job_id": jid, "state": st["state"], "cancelled": False}
            self._spend(claims)
            if not self.runner.cancel(jid):
                return 200, {"job_id": jid, "state": st["state"], "cancelled": False}
        return 202, {"job_id": jid, "state": st["state"], "cancelled": True}

    def fetch(self, jid: str, body: dict) -> tuple:
        job, entry, claims = self._acted(jid, body, "fetch")
        st = self.store.status(jid)
        if st["state"] not in states.TERMINAL:
            raise Refused(409, "not_terminal", f"the job is {st['state']}: a result is fetched once it has ended", state=st["state"])
        if st["state"] in (states.CANCELLED, states.EXPIRED):
            raise Refused(409, "no_result", f"the job is {st['state']}: it ended before it saved anything, so there is nothing to fetch", state=st["state"])
        with self._submit_lock:         # the check for other live jobs, the kill and the spend are one step: a submit cannot start a job between them, and a kill that fails spends nothing
            others = [j for j in self.store.live() if j != jid and json.loads((self.store.dir(j) / "handle.json").read_text())["trainer"] == entry.name]
            if not others and not self.runner.launcher(entry).kill_all():       # nothing of the run-as user is left running while its files are read (never while another job runs there)
                raise Refused(409, "stop_failed", f"the processes of {entry.run_as} could not be stopped, so nothing is read: a recipe may still be writing", state=st["state"])
            self._spend(claims)
        try:
            return 200, fetch.assemble(self.store.dir(jid), jid, job, entry, st)
        except fetch.NoResult as e:
            raise Refused(409, e.code, e.message, state=st["state"]) from None

    # -- recovery and the HTTP server ---------------------------------------------------------------------------------------------------------

    def recover(self) -> None:
        """Call once before serving: each live job is watched again or interrupted (local.LocalRunner.recover); half-copied bundles go."""
        self._lock_work_folders()
        for p in self.root.glob(".incoming-*"):
            shutil.rmtree(p, ignore_errors=True)
        for jid in self.store.live():
            job = J.Job.from_doc(json.loads((self.store.dir(jid) / "job.json").read_text()))
            entry = self.inst.trainer(job.trainer)
            if entry is None:       # the entry was taken out of the installation while the job lived: nothing is known of its process any more
                self.store.update(jid, state=states.INTERRUPTED, reason=f"the installation has no trainer {job.trainer!r} now", ended_at=time.time())
                continue
            self.runner.recover(jid, job, entry)

    def _lock_work_folders(self) -> None:
        """An exclusive lock on each local entry's work folder, held while this service runs: two services must not share a run-as user (each would kill the other's jobs)."""
        import fcntl
        for e in self.inst.trainers:
            if e.kind != "local":
                continue
            key = os.path.realpath(str(e.work))
            if key in self._locks or not os.path.isdir(key):
                continue
            lock = os.path.join(key, ".outpost-train.lock")
            try:
                fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)      # never through a link: the folder is group-writable by the run-as user
            except OSError as exc:
                raise ValueError(f"cannot take the lock {lock} on the work folder {key}: {exc.strerror} (a lock file that is a link, or a folder the service cannot write)") from None
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(fd)
                raise ValueError(f"another trainer service holds the work folder {key}: two services must not share a run-as user ({e.run_as}), because each would kill the other's jobs") from None
            self._locks[key] = fd

    def _authorise(self, header: str | None) -> None:
        if not self.token:
            return
        given = header[7:] if header and header[:7].lower() == "bearer " else ""
        if not hmac.compare_digest(given.encode(), self.token.encode()):
            raise Refused(401, "unauthorized", f"this call needs `Authorization: Bearer <${TOKEN_ENV}>`")

    def serve(self) -> None:
        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server_version = "outpost-train"
            timeout = service.request_timeout       # a body that stalls is cut off, not waited for

            def log_message(self, *args) -> None:
                pass

            def _send(self, status: int, body: dict) -> None:
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _fail(self, e: Refused) -> None:
                self._send(e.status, {"ok": False, "error": {"code": e.code, "message": e.message, **e.extra}})

            def _route(self, method: str) -> tuple:
                parts = urlsplit(self.path)
                path = parts.path.rstrip("/")
                query = parse_qs(parts.query)
                if method == "GET" and path == "/trainers":
                    return service.trainers, ()
                service._authorise(self.headers.get("Authorization"))
                if method == "GET" and (m := re.fullmatch(r"/jobs/([^/]+)", path)):
                    return service.job, (m[1],)
                if method == "GET" and (m := re.fullmatch(r"/jobs/([^/]+)/logs", path)):
                    return service.logs, (m[1], (query.get("since") or [None])[0])
                if method == "POST" and path in ("/check", "/submit"):
                    return {"/check": service.check, "/submit": service.submit}[path], (self._body(),)
                if method == "POST" and (m := re.fullmatch(r"/jobs/([^/]+)/(cancel|fetch)", path)):
                    return {"cancel": service.cancel, "fetch": service.fetch}[m[2]], (m[1], self._body())
                raise Refused(404, "not_found", f"no route {method} {path}")

            def _body(self) -> dict:
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = -1
                if n < 0:
                    raise Refused(400, "bad_request", "Content-Length is a count of bytes: 0 or more")
                if n > MAX_BODY:
                    raise Refused(413, "too_large", f"the body is over {MAX_BODY} bytes")
                try:
                    body = json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    raise Refused(400, "bad_request", "the body is not JSON") from None
                if not isinstance(body, dict):
                    raise Refused(400, "bad_request", "the body must be a JSON object")
                return body

            def _guard(self, method: str) -> None:
                """Who may ask: a Host that is loopback or the name this service is bound to (a page that rebinds a name to 127.0.0.1 is no client), and a POST that says it is JSON
                (a form on another site cannot say so)."""
                host = (self.headers.get("Host") or "").strip()
                name = host[1:host.index("]")] if host.startswith("[") and "]" in host else host.rsplit(":", 1)[0] if host.count(":") == 1 else host
                if host and name.lower() not in service.host_names:
                    raise Refused(403, "bad_host", f"this service answers to {', '.join(sorted(service.host_names))}, not {name!r}")
                if method == "POST" and self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                    raise Refused(415, "unsupported_media_type", "a POST says Content-Type: application/json")

            def _handle(self, method: str) -> None:
                try:
                    self._guard(method)
                    fn, args = self._route(method)
                    status, answer = fn(*args)
                    self._send(status, {"ok": True, **answer})
                except Refused as e:
                    self._fail(e)
                except (BrokenPipeError, ConnectionResetError):
                    return
                except TimeoutError:        # a body that stalled: said once, and the connection is dropped
                    self.close_connection = True
                    try:
                        self._fail(Refused(408, "request_timeout", f"the request did not arrive within {service.request_timeout:g} s"))
                    except OSError:
                        pass
                    return
                except LearningRefused as e:
                    self._fail(Refused(422, "job_refused", e.message, reason=e.code))
                except Exception as e:      # a handler's own fault: said, not a dropped connection
                    self._fail(Refused(500, "internal", f"{type(e).__name__}: {e}"))

            def do_GET(self) -> None:
                self._handle("GET")

            def do_POST(self) -> None:
                self._handle("POST")

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

            def handle_error(self, request, client_address):      # a client that went away mid-answer is not the service's news
                if not isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
                    super().handle_error(request, client_address)
            address_family = socket.AF_INET6 if ":" in self.host else socket.AF_INET

        self.server = Server((self.host, self.port), Handler)
        self.port = self.server.server_address[1]
        self.server.serve_forever()

    def shutdown(self) -> None:
        """Stop serving and stop watching. A training that is running keeps running: a restarted service finds its process again."""
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        self.runner.stop()
        for fd in self._locks.values():
            os.close(fd)        # the work folders' locks go with the descriptors
        self._locks.clear()

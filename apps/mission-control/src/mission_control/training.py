"""The training-request ledger (RFC-0057 section 4, step 4; ADR-0028 decision 7; PRD-005 FR1.3, FR1.5, FR1.6, FR2.2).

A request is one job (libs/learning's `job.json`, its sha256 the job's id) and the states the operator gives it. Nothing here runs, observes or reaches a trainer: for a
`manual` entry, and for every entry until the trainer service exists (step 5), the operator enters each state, and that act is the go (the window is given by it; FR1.6).
There is no STOP: a request is not a goal run, STOP and STOP ALL do not reach it (FR1.5), and the one way out of a live state before it runs is `cancelled`, which a
`manual` entry has none of (nothing can be told to stop).

`approve` is the go for a trainer that has an adapter (RFC-0057 step 5): it makes the approval token (learning.approval) with the installation's `approval_key_file`, returns it to the
operator once, and appends a ledger event that names the action and the token's nonce and never the token. The trainer service is never called from here.

The import is not done here. The operator ran `outpost-runner model import --bundle DIR --confirm` (the CLI first, RFC-0057 section 5); `confirm_import` records that they
did, after asking the Observatory's API (never its files, AGENTS.md rule 3) what it holds for the job.

`learning` is imported where it is used: the page's tests run in the Observatory's environment, which has no copy of it, and everything but a new request needs none."""

import json
import urllib.error
import urllib.parse
import urllib.request

from runfile import installation

from .errors import ApiError, conflict, invalid, not_found
from .mapsave import OBSERVATORY_TIMEOUT_S, installation_observatory

REQUESTED, WINDOW_GIVEN, UP, RUNNING = "requested", "window_given", "up", "running"
DONE, STOPPED_WITH_CHECKPOINT, INTERRUPTED, FAILED, CANCELLED, EXPIRED = "done", "stopped_with_checkpoint", "interrupted", "failed", "cancelled", "expired"
# RFC-0057 section 4: requested -> window_given (the go) -> up -> running -> one of four endings; `expired` is the window passing before `running`; `cancelled` is
# from any live state (a running one best effort), and only for a kind that has a cancel.
NEXT = {
    REQUESTED: (WINDOW_GIVEN, EXPIRED),
    WINDOW_GIVEN: (UP, EXPIRED),
    UP: (RUNNING, EXPIRED),
    RUNNING: (DONE, STOPPED_WITH_CHECKPOINT, INTERRUPTED, FAILED),
}
STATES = (REQUESTED, WINDOW_GIVEN, UP, RUNNING, DONE, STOPPED_WITH_CHECKPOINT, INTERRUPTED, FAILED, CANCELLED, EXPIRED)
RESULT_STATES = (DONE, STOPPED_WITH_CHECKPOINT, INTERRUPTED, FAILED)       # the states a result can carry (learning.states.RESULT_STATES)
CANCEL_KINDS = ("local", "ssh")        # a `manual` entry has no cancel (RFC-0057 section 4): the run is the carrier's, a recipe's own timeout bounds it
NOTE_MAX = 2000
ADAPTER_KINDS = ("local", "ssh")       # a `manual` entry has no adapter: no approval, no token
COLUMNS = ("id", "job_id", "trainer", "kind", "state", '"commit"', "cap_usd", "cap_gpu_h", "window_end", "created_at", "updated_at", "client", "note", "job_json")


def job_text(job) -> str:
    """The job as stored: canonical JSON of what `Job.to_doc` writes, so its sha256 is the job id and the press can show exactly what the id names."""
    from learning.ids import canonical_json
    return canonical_json(job.to_doc()).decode()


def _note(body) -> str | None:
    note = body.get("note")
    if note is None:
        return None
    if not isinstance(note, str) or len(note) > NOTE_MAX:
        raise invalid(f"note is text of at most {NOTE_MAX} characters")
    return note.strip() or None


def _sha(body, key: str) -> str:
    from learning.ids import is_sha256
    v = body.get(key)
    if not is_sha256(v):
        raise invalid(f"{key} is a sha256: 64 lower-case hex digits", "bad_sha256", field=key)
    return v


class Training:
    def __init__(self, store, wall):
        self.store, self._wall = store, wall

    @staticmethod
    def _trainers() -> tuple:
        """The installation's trainer entries, read as each call finds the file; none when this machine has no installation file."""
        try:
            inst = installation.load(required=False)
        except installation.InstallationError as exc:
            raise conflict("installation_unreadable", f"the installation file is not readable, so the trainers are not known: {exc}") from None
        return inst.trainers if inst is not None else ()

    def _get(self, rid) -> dict:
        row = self.store.one(f"SELECT {', '.join(COLUMNS)} FROM training_requests WHERE id = ?", (rid,)) if isinstance(rid, int) else None
        if row is None:
            raise not_found("training request", rid)
        return row

    def _events(self, rid: int) -> list:
        return self.store.all("SELECT n, at, from_state, to_state, client, note FROM training_events WHERE request_id = ? ORDER BY n", (rid,))

    def _import(self, rid: int):
        return self.store.one("SELECT bundle_sha256, model_sha256, at, client FROM training_imports WHERE request_id = ?", (rid,))

    def view(self, rid: int) -> dict:
        row = self._get(rid)
        row["events"] = self._events(rid)
        row["import"] = self._import(rid)
        row["can_cancel"] = row["kind"] in CANCEL_KINDS and row["state"] in NEXT
        row["next"] = [*NEXT.get(row["state"], ()), *([CANCELLED] if row["can_cancel"] else [])]
        raw = row.pop("job_json")
        row["job"] = json.loads(raw) if raw else None
        row["needs_job"] = bool(row["kind"] in ADAPTER_KINDS and self._approvable(row) and raw is None)
        row["approve"] = self._approvable(row) if row["kind"] in ADAPTER_KINDS and raw is not None else []
        return row

    @staticmethod
    def _approvable(row: dict) -> list:
        """The go the operator can give now: the submit of a request nobody has approved, the cancel of a live one that was submitted, the fetch of one that ended with a result."""
        if row["state"] == REQUESTED:
            return ["submit"]
        if row["state"] == WINDOW_GIVEN:       # a token that was lost or expired is made again: nothing has reached the service that it could not have been
            return ["submit", "cancel"]
        if row["state"] in NEXT:
            return ["cancel"]
        return ["fetch"] if row["state"] in RESULT_STATES else []

    def list(self) -> list:
        return [self.view(r["id"]) for r in self.store.all("SELECT id FROM training_requests ORDER BY id DESC")]

    def create(self, body, client: str) -> tuple:
        """(request, created, unchecked): a job.json validated by learning.job against the installation's trainer entry and kept under its job id. The same job again is the
        request it already is, not a second one."""
        from learning import job as J
        from learning.errors import Refused
        doc = body.get("job") if isinstance(body, dict) else None
        if not isinstance(doc, dict):
            raise invalid("job is the job.json document: an object (outpost-learn job make writes one)", "bad_job")
        try:
            job = J.Job.from_doc(doc)
            have = self.store.one("SELECT id, job_json FROM training_requests WHERE job_id = ?", (job.id,))
            if have:      # asked for already: the request it is, whatever the installation says of the trainer now (one from before the stored job gets it now: the id says it is this job)
                if have["job_json"] is None:
                    self.store.execute("UPDATE training_requests SET job_json = ? WHERE id = ? AND job_json IS NULL", (job_text(job), have["id"]))
                return self.view(have["id"]), False, []
            report = J.validate(job, self._trainers())
        except Refused as exc:
            raise ApiError(422, "job_refused", str(exc), reason=exc.code) from None
        if not report.ok:
            first = report.refusals[0]
            raise ApiError(422, "job_refused", "; ".join(str(r) for r in report.refusals), reason=first.code,
                           refusals=[{"code": r.code, "message": r.message} for r in report.refusals])
        entry = next(t for t in self._trainers() if t.name == job.trainer)
        note = _note(body)
        with self.store.transaction():
            have = self.store.one("SELECT id, job_json FROM training_requests WHERE job_id = ?", (job.id,))
            if have:
                if have["job_json"] is None:
                    self.store.execute("UPDATE training_requests SET job_json = ? WHERE id = ? AND job_json IS NULL", (job_text(job), have["id"]))
                return self.view(have["id"]), False, report.unchecked
            now, q = self._wall(), job.requirements
            rid = self.store.execute(
                'INSERT INTO training_requests (job_id, trainer, kind, state, "commit", cap_usd, cap_gpu_h, window_end, created_at, updated_at, client, note, job_json) '
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (job.id, job.trainer, entry.kind, REQUESTED, job.recipe["commit"], q.get("usd_cap"), q.get("gpu_hours_cap"), q.get("ends_before"), now, now, client, note, job_text(job)))
            self.store.execute("INSERT INTO training_events (request_id, n, at, from_state, to_state, client, note) VALUES (?,?,?,?,?,?,?)",
                               (rid, 1, now, None, REQUESTED, client, note))
        return self.view(rid), True, report.unchecked

    def move(self, rid, body, client: str) -> dict:
        """The request in the state the operator gives it, if the machine allows it from where it is. `from`, when sent, is the state the caller saw: a page that
        went stale is refused, not obeyed."""
        to = body.get("state")
        if to not in STATES:
            raise invalid(f"state is one of {', '.join(STATES)}", "bad_state")
        note = _note(body)
        with self.store.transaction():
            row = self._get(rid)
            seen = body.get("from")
            if seen is not None and seen != row["state"]:
                raise conflict("stale_state", f"the request is {row['state']} now, not {seen}: read it again", state=row["state"])
            if to == CANCELLED:
                if row["kind"] not in CANCEL_KINDS:
                    raise conflict("cancel_not_supported", f"a {row['kind']} entry has no cancel: nothing here can tell its run to stop, and the recipe's own timeout bounds it", kind=row["kind"])
                if row["state"] not in NEXT:
                    raise conflict("illegal_transition", f"the request is {row['state']}: it ended, and nothing leaves an end", state=row["state"])
            elif to not in NEXT.get(row["state"], ()):
                raise conflict("illegal_transition", f"a request goes from {row['state']} to {', '.join(NEXT[row['state']]) if row['state'] in NEXT else 'nothing: it ended'}, not to {to}",
                               state=row["state"], to=to)
            now = self._wall()
            n = self.store.one("SELECT COALESCE(MAX(n), 0) + 1 AS n FROM training_events WHERE request_id = ?", (rid,))["n"]
            self.store.execute("INSERT INTO training_events (request_id, n, at, from_state, to_state, client, note) VALUES (?,?,?,?,?,?,?)",
                               (rid, n, now, row["state"], to, client, note))
            self.store.execute("UPDATE training_requests SET state = ?, updated_at = ? WHERE id = ?", (to, now, rid))
        return self.view(rid)

    def _observatory_import(self, job_id: str) -> dict:
        """The import the Observatory reports for the job: `GET /api/v1/training/<job id>`'s receipt, and the state its result carries."""
        base = installation_observatory()
        if not base:
            raise conflict("no_observatory", "the import is checked against the Observatory, and none is named on this machine: say where it is in the installation file's `observatory`")
        url = f"{base}/api/v1/training/{urllib.parse.quote(job_id, safe='')}"
        try:
            with urllib.request.urlopen(url, timeout=OBSERVATORY_TIMEOUT_S) as resp:
                doc = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise conflict("not_imported", f"the Observatory at {base} holds no imported run for this job: run `outpost-runner model import --bundle DIR --confirm` first") from None
            raise ApiError(502, "observatory_unreachable", f"the Observatory at {base} answered {exc.code} to /api/v1/training/{job_id}") from None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise ApiError(502, "observatory_unreachable", f"the Observatory at {base} did not answer /api/v1/training/{job_id}: {exc}") from None
        receipt = doc.get("receipt") if isinstance(doc, dict) else None
        result = doc.get("result") if isinstance(doc, dict) else None
        if not isinstance(receipt, dict) or not isinstance(result, dict):
            raise ApiError(502, "observatory_unreachable", f"the Observatory at {base} answered /api/v1/training/{job_id} with no receipt or result")
        return {**receipt, "state": result.get("state")}

    def confirm_import(self, rid, body, client: str) -> dict:
        """The confirm row of an import the operator ran by hand, when the Observatory reports the same bundle and model for the job. Twice with the same hashes is the
        row that is there; other hashes for a request that has one are refused."""
        bundle, model = _sha(body, "bundle_sha256"), _sha(body, "model_sha256")
        row = self._get(rid)
        have = self._import(rid)
        if have:
            if (have["bundle_sha256"], have["model_sha256"]) == (bundle, model):
                return self.view(rid)
            raise conflict("import_already_confirmed", "this request's import was confirmed with other hashes; it is not changed", bundle_sha256=have["bundle_sha256"], model_sha256=have["model_sha256"])
        if row["state"] not in RESULT_STATES:
            raise conflict("no_result_yet", f"the request is {row['state']}: only one that {', '.join(RESULT_STATES)} brought a result to import", state=row["state"])
        seen = self._observatory_import(row["job_id"])
        if seen.get("job_id") != row["job_id"] or seen.get("bundle_sha256") != bundle or seen.get("model_sha256") != model:
            raise conflict("import_mismatch", "the Observatory reports another bundle or model for this job than the one given: nothing recorded",
                           observatory={k: seen.get(k) for k in ("job_id", "bundle_sha256", "model_sha256")})
        if seen.get("models_written") is False:      # absent (a receipt from before the field) is not "not stored": it says nothing, and was accepted before
            raise conflict("model_not_stored", "the Observatory's receipt for this job says the model is not stored in models/ yet: the import is still running, or it stopped before the model reached it; "
                           "running `outpost-runner model import --bundle DIR --confirm` again finishes it. Nothing is recorded")
        if seen.get("state") != row["state"]:
            raise conflict("import_state_mismatch", f"the request is {row['state']} and the Observatory's result for this job says {seen.get('state')}: the ledger and the result "
                           "disagree, so nothing is recorded; correct the request's state or the import", state=row["state"], observatory_state=seen.get("state"))
        with self.store.transaction():
            if self._import(rid) is None:
                self.store.execute("INSERT INTO training_imports (request_id, bundle_sha256, model_sha256, at, client) VALUES (?,?,?,?,?)", (rid, bundle, model, self._wall(), client))
        return self.view(rid)

    def approve(self, rid, body, client: str) -> dict:
        """{token, nonce, expires_at, request}: the go for `action` (submit, cancel or fetch) on a request whose trainer has an adapter. A submit moves `requested` to
        `window_given` (and, in `window_given`, makes another token and keeps the state) (the go gives the window, FR1.6); a cancel or a fetch is an event that keeps the state. The token is in this answer only."""
        from learning import approval
        from learning.errors import ApprovalRefused
        action = body.get("action") if isinstance(body, dict) else None
        if action not in approval.ACTIONS:
            raise invalid(f"action is one of {', '.join(approval.ACTIONS)}", "bad_action")
        ttl = body.get("ttl_s", approval.DEFAULT_TTL_S)
        if not (isinstance(ttl, int) and not isinstance(ttl, bool) and 1 <= ttl <= approval.MAX_TTL_S):
            raise invalid(f"ttl_s is 1 to {approval.MAX_TTL_S} seconds", "bad_ttl")
        row = self._get(rid)
        if row["kind"] not in ADAPTER_KINDS:
            raise conflict("no_adapter", f"{row['trainer']} is a {row['kind']} trainer: it has no adapter, so there is no approval to give; you enter its states", kind=row["kind"])
        try:
            inst = installation.load(required=False)
        except installation.InstallationError as exc:
            raise conflict("installation_unreadable", f"the installation file is not readable, so there is no approval key: {exc}") from None
        if inst is None or inst.approval_key_file is None:
            raise conflict("no_approval_key", "the installation names no approval_key_file: say where the key is, and the trainer service reads the same file")
        try:
            key = approval.load_key(inst.approval_key_file)
        except ApprovalRefused as exc:
            raise conflict("approval_key_unreadable", exc.message) from None
        with self.store.transaction():
            row = self._get(rid)
            raw = row.get("job_json") if isinstance(row, dict) else None
            if raw is None:
                raise conflict("no_stored_job", "this request has no stored job (it was made before the job was kept), so what it would approve cannot be shown or checked: record the job again "
                               "(POST /training-requests with the same job.json) and it is filled in")
            from learning import job as J
            try:
                again = J.Job.from_doc(json.loads(raw)).id
            except (ValueError, J.JobRefused):
                again = None
            if again != row["job_id"]:
                raise conflict("stored_job_differs", "the job stored with this request is not the job its id names: nothing is approved", job_id=row["job_id"], stored_id=again)
            if action not in self._approvable({**row, "job_json": raw}):
                raise conflict("illegal_action", f"the request is {row['state']}: that is not the moment for the go to {action} (it can be given: {', '.join(self._approvable(row)) or 'nothing'})",
                               state=row["state"], can_approve=self._approvable(row))
            token, claims = approval.mint(key, job_id=row["job_id"], trainer=row["trainer"], commit=row["commit"], action=action, usd_cap=row["cap_usd"], gpu_hours_cap=row["cap_gpu_h"],
                                          ends_before=row["window_end"], ttl_s=ttl, now=self._wall())
            to = WINDOW_GIVEN if action == "submit" else row["state"]
            note = (f"approved {action}: {row['trainer']}, commit {row['commit'][:12]}, {self._caps_text(row)}, window {row['window_end'] or 'none'}; "
                    f"nonce {claims['nonce']}, expires {int(claims['expires_at'])}")
            now = self._wall()
            n = self.store.one("SELECT COALESCE(MAX(n), 0) + 1 AS n FROM training_events WHERE request_id = ?", (rid,))["n"]
            self.store.execute("INSERT INTO training_events (request_id, n, at, from_state, to_state, client, note) VALUES (?,?,?,?,?,?,?)", (rid, n, now, row["state"], to, client, note))
            self.store.execute("UPDATE training_requests SET state = ?, updated_at = ? WHERE id = ?", (to, now, rid))
        return {"token": token, "nonce": claims["nonce"], "expires_at": claims["expires_at"], "action": action, "request": self.view(rid)}

    @staticmethod
    def _caps_text(row: dict) -> str:
        caps = [f"USD cap {row['cap_usd']}" if row["cap_usd"] is not None else None, f"GPU-hours cap {row['cap_gpu_h']}" if row["cap_gpu_h"] is not None else None]
        return " and ".join(c for c in caps if c) or "no cap"

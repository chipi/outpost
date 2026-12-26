"""The trainer service's files (RFC-0057 section 2): `<state>/train/<job id>/` holds a job's handle, its job.json, its status, its logs and its work; a restart re-reads it.

    <root>/<job id>/job.json       the job, canonical JSON (its sha256 is the folder's name)
    <root>/<job id>/handle.json    {job_id, trainer, kind, submitted_at}: what a second submit is given back
    <root>/<job id>/status.json    the state, its history, the phases' processes (pid, start, deadline, outcome): rewritten whole, atomically
    <root>/<job id>/logs.txt       what the recipe and the checkout printed, appended
    <root>/<job id>/bundle/        the job bundle as it was copied in (the inputs)
    <root>/<job id>/work/          the checkout (src), the inputs, a result's staging
    <root>/<job id>/result/        the bundle `fetch` assembled
    <root>/nonces/<nonce>          one empty file per approval nonce accepted: created with O_EXCL, so a nonce is used once even by two requests at once
    <root>/checks.json             the last check of each trainer

Standard library only."""

import json
import os
import re
import threading
import time
from pathlib import Path

from learning import states

JOB_ID = re.compile(r"[0-9a-f]{64}")
NONCE = re.compile(r"[0-9a-f]{32}")


def write_json(path: Path, doc) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(doc, indent=2) + "\n")
    os.replace(tmp, path)


class Store:
    def __init__(self, root: Path, wall=time.time):
        self.root, self._wall = Path(root), wall
        self.lock = threading.RLock()
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "nonces").mkdir(exist_ok=True)

    def dir(self, jid: str) -> Path:
        if not JOB_ID.fullmatch(jid):
            raise KeyError(jid)
        return self.root / jid

    def exists(self, jid: str) -> bool:
        return bool(JOB_ID.fullmatch(jid)) and (self.root / jid / "status.json").is_file()

    def ids(self) -> list:
        return sorted(p.name for p in self.root.iterdir() if JOB_ID.fullmatch(p.name) and (p / "status.json").is_file())

    def status(self, jid: str) -> dict:
        return json.loads((self.dir(jid) / "status.json").read_text())

    def create(self, jid: str, job_doc: bytes, handle: dict, state: str = states.REQUESTED, reason: str | None = None) -> None:
        d = self.dir(jid)
        d.mkdir(parents=True, exist_ok=True)
        (d / "job.json").write_bytes(job_doc)
        write_json(d / "handle.json", handle)
        now = self._wall()
        write_json(d / "status.json", {"state": state, "reason": reason, "history": [{"state": state, "at": now, **({"reason": reason} if reason else {})}],
                                        "submitted_at": now, "prepared": False, "phases": {}})

    def update(self, jid: str, **fields) -> dict:
        """The status with `fields` merged in; a changed `state` is appended to the history."""
        with self.lock:
            st = self.status(jid)
            new = fields.get("state")
            if new is not None and new != st["state"]:
                st["history"].append({"state": new, "at": self._wall(), **({"reason": fields["reason"]} if fields.get("reason") else {})})
            st.update(fields)
            write_json(self.dir(jid) / "status.json", st)
            return st

    def set_phase(self, jid: str, phase: str, **fields) -> dict:
        with self.lock:
            st = self.status(jid)
            st["phases"].setdefault(phase, {}).update(fields)
            write_json(self.dir(jid) / "status.json", st)
            return st

    def live(self) -> list:
        return [j for j in self.ids() if self.status(j)["state"] in states.LIVE]

    def log_path(self, jid: str) -> Path:
        return self.dir(jid) / "logs.txt"

    def note(self, jid: str, line: str) -> None:
        with open(self.log_path(jid), "a") as f:
            f.write(f"[outpost-train] {line}\n")

    def use_nonce(self, nonce: str) -> bool:
        """True the first time a nonce is given, False after: the file is made with O_EXCL."""
        if not NONCE.fullmatch(nonce):
            return False
        try:
            os.close(os.open(self.root / "nonces" / nonce, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        except FileExistsError:
            return False
        return True

    def checks(self) -> dict:
        try:
            return json.loads((self.root / "checks.json").read_text())
        except (OSError, ValueError):
            return {}

    def record_check(self, trainer: str, row: dict) -> None:
        with self.lock:
            doc = self.checks()
            doc[trainer] = row
            write_json(self.root / "checks.json", doc)

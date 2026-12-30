"""A reader's recording for one goal run (libs/runner/CONTRACT.md, "The hand-off"; ADR-0022's amendment of 2026-12-17). The referee takes the reader's controller over its control seam
(a line of JSON-RPC each way, loopback TCP), records the streams the reader is running, and gives the file to `TruthCopy.add_part`. The connection is the controller, so it is held
until `stop`. Standard library only: nothing of `outpost_sensor` is imported (`scripts/check_boundaries.py`)."""

import json
import socket
import time
from pathlib import Path

CAP_S = 300.0       # the reader's own cap on one recording (libs/sensor `recorder.MAX_S`, the computer vision session's): records after it are not in the run (RFC-0053 Q3, accepted)


class PartRefused(Exception):
    """The reader will not record for this goal: another client is its controller, it cannot record, or it does not answer as the reader."""


LIVE_S, LIVE_WAIT_S = 2.0, 0.5      # how often a running goal's cost is asked for, and how long its answer is waited for


class PartRecording:
    def __init__(self, control: str, timeout: float = 10.0, hz: float | None = None, max_s: float | None = None, what: str = "sensor reader", max_usd: float | None = None, cap_s: float | None = CAP_S, names=()):
        """`hz`: the recording's rate, the profile's `record_hz` (RFC-0053 Q4), sent as `decimate_hz`; None sends none and the reader's own default applies. `max_s`: the time the goal may
        run, sent as `max_s` (the perception process's cap on its asks, RFC-0053 3.9; the sensor reader takes none); None sends none. `what`: what the seam is, for the refusals' words. `max_usd`: what the goal may spend on a model (the perception process's alone); None sends none. `cap_s`: the program's
        own limit on one recording; None is none, as the perception process has none. `names`: what the goal looks for, for the perception process; none are sent when there are none."""
        self.control, self.timeout, self.hz, self.max_s, self.what = control, timeout, hz, max_s, what
        self.max_usd, self.cap_s, self.names = max_usd, cap_s, list(names)
        self.live, self.live_at = None, 0.0     # what `record.status` said last while it recorded, and when it was asked
        self.stopped: dict | None = None    # what `record.stop` answered: for the perception process, what the goal's asks did and cost
        self.path: Path | None = None       # the file the reader is writing; None until `start`, and when no stream was running
        self.none: str | None = None        # why there is no recording, when there is none
        self._sock = self._fh = None
        self._answers = True        # False once a call on this connection got no answer: nothing more is asked on it
        self._n = 0
        self.began = self.stopped_at = None     # time.monotonic() at the recording's start and stop

    def _call(self, method: str, **params):
        self._n += 1
        try:
            self._fh.write((json.dumps({"jsonrpc": "2.0", "id": self._n, "method": method, "params": params}) + "\n").encode())
            self._fh.flush()
            reply = json.loads(self._fh.readline())
        except (OSError, ValueError) as exc:
            self._answers = False
            raise PartRefused(f"the {self.what} at {self.control} did not answer {method}: {exc}") from None
        if not isinstance(reply, dict) or reply.get("id") != self._n:
            raise PartRefused(f"the {self.what} at {self.control} answered {method} with something that is not a reply: {str(reply)[:200]}")
        if "error" in reply:
            error = reply["error"] if isinstance(reply["error"], dict) else {}
            raise PartRefused(f"the {self.what} refused {method}: {error.get('message') or reply['error']}")
        return reply.get("result")

    def start(self) -> "PartRecording":
        """Take the controller and record what runs. A refusal leaves nothing held."""
        host, _, port = self.control.rpartition(":")
        try:
            self._sock = socket.create_connection((host, int(port)), timeout=self.timeout)
        except (OSError, ValueError) as exc:
            raise PartRefused(f"the {self.what} at {self.control} cannot be reached: {exc}") from None
        self._fh = self._sock.makefile("rwb")
        try:
            self._call("controller.acquire")
            active = (self._call("streams.list") or {}).get("active")
            if not isinstance(active, list):
                raise PartRefused(f"the {self.what} at {self.control} did not say which streams run")
            if not active:
                self.none = "no stream was running"
                self.close()
                return self
            started = self._call("record.start", streams=active, **({"decimate_hz": self.hz} if self.hz is not None else {}), **({"max_s": self.max_s} if self.max_s is not None else {}), **({"names": self.names} if self.names else {}), **({"max_usd": self.max_usd} if self.max_usd is not None else {}))
            path = started.get("path") if isinstance(started, dict) else None
            if not path:
                raise PartRefused(f"the {self.what} at {self.control} started a recording and named no file")
            self.path = Path(path)
            self.began = time.monotonic()
        except PartRefused:
            self.close()
            raise
        return self

    def stop(self) -> str | None:
        """End the recording and give the controller back; the reason it did not end cleanly, else None. The file is whole on return."""
        if self._sock is None:
            return None
        why = None
        if self.path is not None:
            self.stopped_at = time.monotonic()
            try:
                self.stopped = self._call("record.stop")
            except PartRefused as exc:
                why = str(exc)
        self.close()
        return why

    def ask_live(self) -> None:
        """What the goal's asks did so far, asked at most every LIVE_S on a connection of its own: a late answer must not be taken for the recording's. No answer changes nothing."""
        if self.path is None or self.stopped_at is not None or time.monotonic() - self.live_at < LIVE_S:
            return
        self.live_at = time.monotonic()
        host, _, port = self.control.rpartition(":")
        try:
            with socket.create_connection((host, int(port)), timeout=LIVE_WAIT_S) as sock, sock.makefile("rwb") as fh:
                fh.write(b'{"jsonrpc": "2.0", "id": 1, "method": "record.status"}\n')
                fh.flush()
                self.live = (json.loads(fh.readline()).get("result") or {}).get("perception") or self.live
        except (OSError, ValueError, AttributeError):
            pass

    @property
    def spend(self) -> dict | None:
        """{usd, calls, unpriced} of a goal the perception process asked a model for: so far while it records (`ask_live`), all of it once stopped; None when it was not told (`unpriced`:
        calls whose price was assumed)."""
        did = (self.stopped or {}).get("perception") or self.live or {}
        return {"usd": round(did["cost_usd"], 6), "calls": did.get("live_calls", 0), "unpriced": did.get("unpriced", 0)} if "cost_usd" in did else None

    @property
    def capped(self) -> bool:
        """True when the recording ran longer than its program's own cap, so its records after that are missing from the official run."""
        return self.cap_s is not None and self.began is not None and (self.stopped_at or time.monotonic()) - self.began > self.cap_s

    def close(self) -> None:
        if self._fh is not None and self._answers:
            try:
                self._call("controller.release")        # answered, so the next goal finds it free; a closed connection is only noticed some time later
            except PartRefused:
                pass
        sock, fh, self._sock, self._fh = self._sock, self._fh, None, None
        for c in (fh, sock):            # the file object first: a socket closed with its makefile open stays connected, and the reader keeps its controller
            if c is not None:
                try:
                    c.close()
                except OSError:
                    pass


def begin(session) -> "PartRecording | None":
    """A batch course's recording (RFC-0053 1.3a): the reader's control address from the session's row, the controller taken and the running streams recorded, before the course builds
    its first `Remote`, which gives the file to the official run's copy. None for a robot with no reader (nothing is connected, the course is as it was). Refused, never skipped:
    `placement.Refused("reader_refused")`, as the session's own refusals are. Whoever began it stops it (`stop` is safe to call twice)."""
    from outpost_runner import hostsession
    from outpost_runner.placement import Refused
    row = getattr(session, "row", None)         # a session without a row (a test's stand-in for the service) has no reader to ask
    control = hostsession.reader_control(row()) if callable(row) else None
    if control is None:
        return None
    try:
        return PartRecording(control, hz=rate_of("real" if session.row().get("environment") == "real" else "sim")).start()
    except (PartRefused, ValueError) as exc:
        raise Refused("reader_refused", str(exc)) from None


def rate_of(variant: str, profile=None) -> float | None:
    """The recording's rate from the robot's profile in `variant` (`record_hz` of its sensors, RFC-0053 Q4), None when it names none; ValueError when its sensors name two."""
    from outpost_runner import robots
    from runfile import sensorreaders
    merged = (profile or robots.profile(variant)).data
    return sensorreaders.record_plan(merged.get("sensors"))["hz"]

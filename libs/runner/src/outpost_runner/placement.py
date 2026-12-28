"""The referee's client of the host service (ADR-0040 decision 11: "Placement (3) is split"): it asks for a restart of the simulator at a start pose
and waits for it. HTTP and JSON over the standard library; nothing of `outpost_host` is imported, the referee reaches the service as Mission Control
does, by its URL (`outpost-runner referee --host-service`, given by the service when it starts the referee).

    HostService("http://127.0.0.1:8050").place("nxt-shooterbot", [0.0, 2.3, 1.57])      # 202: placing (raises Refused on a no)
    HostService(...).wait("nxt-shooterbot")                                             # the robot's status once it is no longer `placing`"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

TOKEN_ENV = "OUTPOST_HOST_TOKEN"        # the service's own name for it: set where the referee runs, it is sent with `place`
POLL_S = 0.3
CALL_S = 10.0


class Refused(Exception):
    """The service said no, or could not be asked: a code a caller can match (`cannot_place`, `goal_running`, `unreachable`...) and why."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


class HostService:
    def __init__(self, url: str, token: str | None = None):
        self.url = url.rstrip("/")
        self.token = token if token is not None else os.environ.get(TOKEN_ENV)

    def _call(self, path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(self.url + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {self.token}"} if self.token else {})})
        try:
            with urllib.request.urlopen(req, timeout=CALL_S) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read())["error"]
                raise Refused(err.get("code", f"http_{e.code}"), err.get("message", "")) from None
            except (ValueError, KeyError, TypeError, AttributeError):
                raise Refused(f"http_{e.code}", e.reason) from None
        except (OSError, ValueError) as e:      # refused, reset, timed out, not JSON
            raise Refused("unreachable", f"the host service at {self.url} did not answer: {e}") from None

    def place(self, robot: str, start: list | None, scene=None) -> dict:
        """`POST /place {robot, start?, scene?}`: answered at once (`placing`), or refused (`cannot_place`, `goal_running`, `busy`, `not_up`...)."""
        body = {"robot": robot, **({"start": start} if start is not None else {}), **({"scene": scene} if scene is not None else {})}
        return self._call("/place", body)

    def truth_token(self, robot: str) -> str:
        """`POST /truth-token {robot}`: the truth port's token, given once per `up` to the caller of an `up` with `referee: False` (ADR-0040 amendment 5); refused `claimed`, `has_referee`, `not_up`, `no_token`."""
        return self._call("/truth-token", {"robot": robot})["truth_token"]

    def environments(self) -> list:
        """`GET /environments`: each robot and environment of this machine, whether up, and an up one's addresses and `host_json`."""
        return self._call("/environments").get("environments") or []

    def up(self, robot: str, environment: str, scene=None, referee: bool = True, profile_version: int | None = None, stepped: bool = False) -> dict:
        """`POST /up {robot, environment, scene?, referee?, profile_version?}`: answered at once (`starting`; 200 `up` when it already is). `scene` is the scene's JSON by content
        (the service writes the world file), or the path of a scene file. `referee: False`: the simulator, the gate and the connector with no navigator, for a course that is its own."""
        body = {"robot": robot, "environment": environment, **({"scene": scene} if scene is not None else {}), **({} if referee else {"referee": False}),
                **({"profile_version": profile_version} if profile_version is not None else {}), **({"stepped": True} if stepped else {})}
        return self._call("/up", body)

    def down(self, robot: str, force: bool = False) -> dict:
        return self._call("/down", {"robot": robot, **({"force": True} if force else {})})

    def status(self, robot: str) -> dict:
        return (self._call("/status").get("robots") or {}).get(robot) or {"state": "down"}

    def follow(self, robot: str, stall_s: float, done, poll=POLL_S, sleep=time.sleep, clock=time.monotonic, on_status=None) -> dict:
        """The robot's status once `done(status)`. The bound is per step, not for the whole: the service says what it is doing (`progress`, with a `step` that moves
        with each report), and the wait is given up only when `stall_s` passes with no new step (`place_timeout`, naming the step it stood at). A service that reports
        no progress is waited for `stall_s` from the start. `on_status(st)`, when given, sees every status read (the referee shows the progress in its placement)."""
        seen, since = None, clock()
        while True:
            st = self.status(robot)
            if on_status is not None:
                on_status(st)
            if done(st):
                return st
            progress = st.get("progress") or {}
            if progress.get("step") != seen:
                seen, since = progress.get("step"), clock()
            if clock() - since > stall_s:
                at = f" at its step {progress['step']}: {progress.get('phase')}" + (f", try {progress['try']} of {progress['of']}" if "try" in progress else "") if progress else ""
                raise Refused("place_timeout", f"the host service reported no progress on {robot} for {stall_s:g} s{at}")
            sleep(poll)

    def wait(self, robot: str, timeout: float, poll=POLL_S, sleep=time.sleep, clock=time.monotonic, on_status=None) -> dict:
        """The robot's status once the service is done placing it: `up`, or `failed` with its reason. `timeout` is the stall bound of `follow`. Raises Refused
        `place_timeout` when the service stops reporting progress for that long."""
        return self.follow(robot, timeout, lambda st: st.get("state") != "placing" and not st.get("op"), poll, sleep, clock, on_status)

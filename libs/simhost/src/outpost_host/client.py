"""The host service's client (ADR-0040 decision 11): what `outpost-host up|down|status|environments|place` call, and what a tool that needs this machine's running
simulator host asks (`running`). JSON over HTTP, standard library only; the service's own API is described in outpost_host.service.

    Client("http://127.0.0.1:8050").up("duck", "pollen")      # 202 starting; Client.wait(robot) polls /status
    running("duck")                                            # the simulator host the service says is up for the robot: no host file

The token (`$OUTPOST_HOST_TOKEN`) is sent with `up`, `down` and `place`; `environments` and `status` are open."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from outpost_host import host as H
from outpost_host.service import DEFAULT_BIND, TOKEN_ENV

DEFAULT_URL = f"http://{DEFAULT_BIND}"
CALL_S = 10.0
POLL_S = 0.5


class ServiceError(RuntimeError):
    """The service said no, or could not be asked: `code` is the service's own (`goal_running`, `cannot_place`, ...) or `unreachable`."""

    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


def service_url(robot: str | None = None, environment: str | None = None, given: str | None = None, installation=None) -> str:
    """The service to ask: the one given, else the `host` of the installation's entry for the robot (and environment), else the default."""
    if given:
        return given.rstrip("/")
    from runfile import installation as I
    inst = installation or I.load(required=False)
    entries = [e for e in (inst.environments if inst else ()) if (robot is None or e.robot == robot) and (environment is None or e.environment == environment)]
    return (entries[0].host if entries else DEFAULT_URL).rstrip("/")


class Client:
    def __init__(self, url: str = DEFAULT_URL, token: str | None = None):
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
                raise ServiceError(err.get("code", f"http_{e.code}"), err.get("message", "")) from None
            except (ValueError, KeyError, TypeError, AttributeError):
                raise ServiceError(f"http_{e.code}", str(e.reason)) from None
        except (OSError, ValueError) as e:
            raise ServiceError("unreachable", f"the host service at {self.url} did not answer: {e}") from None

    def environments(self) -> list:
        return self._call("/environments").get("environments") or []

    def status(self) -> dict:
        return self._call("/status")

    def up(self, robot: str, environment: str, scene=None, referee: bool = True, profile_version: int | None = None, stepped: bool = False) -> dict:
        body = {"robot": robot, "environment": environment, **({"scene": scene} if scene is not None else {}), **({} if referee else {"referee": False}),
                **({"profile_version": profile_version} if profile_version is not None else {}), **({"stepped": True} if stepped else {})}
        return self._call("/up", body)

    def down(self, robot: str, force: bool = False) -> dict:
        return self._call("/down", {"robot": robot, **({"force": True} if force else {})})

    def place(self, robot: str, start=None, scene=None, force: bool = False) -> dict:
        return self._call("/place", {"robot": robot, **({"start": list(start)} if start is not None else {}), **({"scene": scene} if scene is not None else {}),
                                     **({"force": True} if force else {})})

    def wait(self, robot: str, timeout: float, poll: float = POLL_S, sleep=time.sleep, clock=time.monotonic) -> dict:
        """The robot's status once no operation is under way: `up`, `down` or `failed` with its reason. Raises ServiceError `timeout` when it is still working."""
        end = clock() + timeout
        while True:
            st = (self.status().get("robots") or {}).get(robot) or {"state": "down"}
            if st.get("state") not in ("starting", "placing") and not st.get("op"):
                return st
            if clock() > end:
                raise ServiceError("timeout", f"the host service was still working on {robot} after {timeout:g} s ({st})")
            sleep(poll)


def pick(robot: str | None, environment: str | None, rows: list) -> dict:
    """The row for the robot (and environment) among `rows`: the only one that matches, else a ServiceError that says which are there."""
    mine = [r for r in rows if (robot is None or r.get("robot") == robot) and (environment is None or r.get("environment") == environment)]
    live = [r for r in mine if r.get("host_json")]
    if len(live) == 1:
        return live[0]
    if not mine:
        raise ServiceError("no_such_environment", f"the host service has no entry for {robot or 'any robot'}{f' in {environment}' if environment else ''}")
    if live:
        raise ServiceError("which_robot", f"more than one is up: {[(r['robot'], r['environment']) for r in live]}: name one")
    raise ServiceError("not_up", f"{[(r['robot'], r['environment']) for r in mine]} is not up: `outpost-host up ROBOT ENVIRONMENT`")


def running(robot: str | None = None, environment: str | None = None, url: str | None = None):
    """The simulator host (a Host or MujocoHost) the service says is up for `robot` (default: the only robot up), as its `host_json` describes it. Raises HostError
    when the service cannot be asked or nothing matching is up: this machine has no host file to fall back on."""
    try:
        row = pick(robot, environment, Client(service_url(robot, environment, url)).environments())
    except ServiceError as exc:
        raise H.HostError(str(exc)) from None
    return H.parse(row["host_json"], Path(service_url(robot, environment, url)))

"""outpost-do "find the yellow cube": a task from the command line (RFC-0061 S2), a client of a running Mission Control. It holds no planning: it sends the
sentence, shows the plan, starts it, shows the steps as they happen, and ends with the answer.

Exit codes: 0 done, 1 not found or impossible, 2 stopped, 3 failed, 4 Mission Control or the robot could not be used. Ctrl-C stops the robot and waits for
its confirmation; it does not only close this program."""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

EXIT = {"done": 0, "not_found": 1, "impossible": 1, "stopped": 2, "failed": 3}
UNUSABLE = 4
MARK = {"done": "[x]", "now": "[>]", "next": "[ ]", "dropped": "[-]", "failed": "[!]"}
POLL_S = 1.0
LOST_S = 20.0           # Mission Control silent this long while a task runs: the robot is told to stop and this says so
STOP_TRIES = 5
THINK_S = 180.0         # a plan by a language model, made before anything is shown, may take a few of its answers


class Refused(Exception):
    pass


class Api:
    def __init__(self, url: str, token: str | None, client: str):
        self.base, self.headers = url.rstrip("/") + "/api/v1", {"Content-Type": "application/json", "X-Client": client, **({"Authorization": f"Bearer {token}"} if token else {})}

    def __call__(self, method: str, path: str, body=None, timeout: float = 30.0) -> dict:
        """The answer; Refused with Mission Control's own words; OSError when there is none."""
        req = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(), method=method, headers=self.headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as exc:
            try:
                raise Refused(json.loads(exc.read())["error"]["message"]) from None
            except (ValueError, KeyError, TypeError):
                raise Refused(f"Mission Control answered {exc.code}") from None


def pick_robot(api: Api, wanted: str | None) -> dict:
    """The robot named, else the only one that is online and can drive. Never a guess between two."""
    robots = api("GET", "/robots")["robots"]
    if wanted:
        found = next((r for r in robots if r["id"] == wanted), None)
        if found is None:
            raise Refused(f"no robot {wanted!r}; there are {', '.join(r['id'] for r in robots) or 'none'}")
        return found
    up = [r for r in robots if r["online"] and r.get("driveable") is not False]
    if len(up) != 1:
        raise Refused(("no robot is online" if not up else "several robots are online: " + ", ".join(r["id"] for r in up)) + "; name one with --robot")
    return up[0]


def lines(task: dict) -> list:
    """The plan as text: one line per step, what it found or is doing on the right."""
    out = []
    for s in task["steps"]:
        r, note = s.get("result"), ""
        if r and r.get("object"):
            note = "found" + (f" in the {r['area']}" if r.get("area") else "")
        elif r and r["state"] not in ("reached", "done"):
            note = r.get("reason") or r["state"]
        elif s["state"] == "now" and s.get("said"):
            note = s["said"][-1]["text"]
        elif s["state"] in ("failed", "dropped") and s.get("why"):
            note = s["why"]
        out.append(f"  {MARK[s['state']]} {s['say']}" + (f"   {note}" if note else ""))
    return out


class Screen:
    """The plan drawn in place on a terminal; elsewhere (a file, a pipe) only the lines that are new."""

    def __init__(self, out=None):
        self.out = out or sys.stdout
        self.live, self.height, self.said = self.out.isatty(), 0, set()

    def show(self, rows: list) -> None:
        if self.live:
            width = os.get_terminal_size(self.out.fileno()).columns
            if self.height:
                self.out.write(f"\x1b[{self.height}A\x1b[J")
            self.out.write("".join(r[:width - 1] + "\n" for r in rows))
            self.height = len(rows)
        else:
            for r in rows:
                if r not in self.said:
                    self.said.add(r)
                    self.out.write(r + "\n")
        self.out.flush()


def stop(api: Api, robot: str) -> bool:
    """STOP, until the robot confirms it or the tries are spent. The robot's own STOP: it needs no token and no task."""
    for _ in range(STOP_TRIES):
        try:
            if api("POST", f"/robots/{urllib.parse.quote(robot)}/stop", {}, timeout=10.0)["stop"]["confirmed"]:
                return True
        except (Refused, OSError, ValueError, KeyError, TypeError):
            pass
        time.sleep(0.5)
    return False


def yes(question: str) -> bool:
    try:
        return input(question + " [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def reply(api: Api, task: dict) -> dict | None:
    """Put the task's question to the person and send the answer: the task after it, or None when there was none."""
    asked = task["asked"]
    for n, option in enumerate(asked["options"], 1):
        print(f"  {n}. {option}")
    try:
        said = input(f"{asked['question']} ").strip()
    except EOFError:
        said = ""
    if not said:
        return None
    if said.isdigit() and 1 <= int(said) <= len(asked["options"]):
        said = asked["options"][int(said) - 1]
    return api("POST", f"/tasks/{task['id']}/answer", {"answer": said}, timeout=THINK_S)["task"]


def follow(api: Api, task: dict, robot: str) -> dict:
    screen, heard = Screen(), time.monotonic()
    while True:
        try:
            task = api("GET", f"/tasks/{task['id']}")["task"]
            heard = time.monotonic()
        except (OSError, ValueError) as exc:
            if time.monotonic() - heard > LOST_S:
                raise ConnectionError(f"Mission Control has not answered for {LOST_S:g} s ({exc})") from None
            time.sleep(POLL_S)
            continue
        screen.show(["", *lines(task), ""] if screen.live else lines(task))
        if task["ended_at"] is not None:
            return task
        if task["state"] == "asking":
            if reply(api, task) is None:
                stop(api, robot)
                continue
            screen.height = 0
        if task["state"] == "waiting":
            step = next(s for s in task["steps"] if s["state"] == "now")
            if not yes(f"The robot is real. Do this next: {step['say']}?"):
                stop(api, robot)
                continue
            screen.height = 0
            api("POST", f"/tasks/{task['id']}/start", {"step": step["id"]})
        time.sleep(POLL_S)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="outpost-do", description=__doc__.split("\n")[0], epilog="Exit codes: 0 done, 1 not found or impossible, 2 stopped, 3 failed, 4 could not be used.")
    p.add_argument("text", nargs="+", help="what the robot should do, in words")
    p.add_argument("--robot", help="the robot's id (default: the only one that is online)")
    p.add_argument("--start", metavar="X,Y,YAW", help="where the robot stands or is to be placed: metres and radians in the site's frame (default in a simulator: its world's start)")
    p.add_argument("--plan", action="store_true", help="show the plan and stop there: nothing moves")
    p.add_argument("--yes", action="store_true", help="start without asking (a simulated robot only; a real one asks before every step whatever is given)")
    p.add_argument("--json", action="store_true", help="print the finished task as JSON on the last line")
    p.add_argument("--url", default=os.environ.get("MISSION_CONTROL_URL", "http://127.0.0.1:8060"), help="Mission Control's address (env MISSION_CONTROL_URL)")
    p.add_argument("--client", default="outpost-do", help="the name these calls carry")
    a = p.parse_args(argv)
    api = Api(a.url, os.environ.get("MISSION_CONTROL_TOKEN"), a.client)
    robot = None
    try:
        body = {"text": " ".join(a.text)}
        if a.start:
            try:
                x, y, yaw = (float(v) for v in a.start.split(","))
            except ValueError:
                p.error("--start is X,Y,YAW: three numbers")
            body["start_pose"] = {"x": x, "y": y, "yaw": yaw}
        robot = pick_robot(api, a.robot)["id"]
        task = api("POST", "/tasks", {**body, "robot": robot}, timeout=THINK_S)["task"]
        while task["state"] == "asking":
            answered = reply(api, task)
            if answered is None:
                api("POST", f"/tasks/{task['id']}/stop", {})
                print("Nothing was started.")
                return EXIT["stopped"]
            task = answered
        print(f"Robot: {robot}{' (real)' if task['confirm_each'] else ' (simulated)'}\n")
        if task["ended_at"] is None:
            print("\n".join(["The plan:", *(f"  {n}. {s['say']}" for n, s in enumerate(task["steps"], 1)), ""]), flush=True)
            if a.plan or not ((a.yes and not task["confirm_each"]) or yes("Start?")):
                api("POST", f"/tasks/{task['id']}/stop", {})
                print("Nothing was started.")
                return 0 if a.plan else EXIT["stopped"]
            api("POST", f"/tasks/{task['id']}/start", {"step": next(s["id"] for s in task["steps"] if s["state"] in ("now", "next"))})
            print("Ctrl-C stops the robot.", flush=True)
            task = follow(api, task, robot)
        print(task["answer"])
        if a.json:
            print(json.dumps(task))
        return EXIT[task["state"]]
    except KeyboardInterrupt:
        if robot is None:
            return EXIT["stopped"]
        print("\nStopping the robot...", flush=True)
        ok = stop(api, robot)
        print("The robot confirmed the stop." if ok else "THE ROBOT DID NOT CONFIRM THE STOP: stop it by hand.", flush=True)
        return EXIT["stopped"] if ok else UNUSABLE
    except Refused as exc:
        print(f"outpost-do: {exc}", file=sys.stderr)
    except ConnectionError as exc:
        print(f"outpost-do: {exc}", file=sys.stderr)
        if robot is not None and not stop(api, robot):
            print("THE ROBOT DID NOT CONFIRM A STOP: stop it by hand.", file=sys.stderr)
    except (OSError, ValueError) as exc:
        print(f"outpost-do: Mission Control at {a.url} does not answer: {exc}", file=sys.stderr)
    return UNUSABLE


if __name__ == "__main__":
    sys.exit(main())

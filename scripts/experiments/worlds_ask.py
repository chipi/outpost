"""The seventeen briefs of RFC-0063 through a real model, once each with one change after it, with a stop on what it may cost.

    python3 scripts/experiments/worlds_ask.py ask --env-file /abs/key.env --model robot-planner --cap-usd 1.00 --out DIR     PAID
    python3 scripts/experiments/worlds_ask.py report --out DIR                                                               free
    python3 scripts/experiments/worlds_ask.py selftest                                                                       free: a stand-in on loopback

Before every call: what was spent plus the dearest call so far must be under the cap; a call whose cost cannot be read ends the run. Every call's question, answer, tokens and cost is a line of
DIR/calls.jsonl, every world a folder, every verdict a line of DIR/results.jsonl. Asked again, it goes on with the briefs that have no verdict yet, and what was spent before counts."""

import argparse
import json
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
for lib in ("worlds", "runfile", "navcore", "harness", "worldmodel", "gate", "modelgate"):
    sys.path.insert(0, str(REPO / "libs" / lib / "src"))

from harness.errors import PlanError  # noqa: E402
from outpost_modelgate.keyfile import read_key_file  # noqa: E402
from runfile.profile import load_profile  # noqa: E402
from worlds import build, check, cli, designer  # noqa: E402

BRIEFS = Path(__file__).with_name("worlds_briefs.json")
MAX_TOKENS, TIMEOUT_S, THOUGHTS = 8000, 600, 6
LOCAL = "-local"             # the proxy's names for models on the lab's own machine, which cost nothing
FIRST_CALL_USD = 0.10       # what a call is taken to cost before one has been seen


class Stopped(BaseException):
    """The run is over: nothing more is asked. Not an Exception: the harness turns any Exception of a planner into a failed task and goes on, which a stop on money must not be."""


class Priced:
    """The model proxy's client that keeps count. One call at a time."""

    def __init__(self, base: str, key: str, model: str, cap: float, log: Path):
        self.url = base.rstrip("/") + ("" if base.rstrip("/").endswith("/v1") else "/v1") + "/chat/completions"
        self.key, self.model, self.cap, self.log, self.where = key, model, cap, log, None
        old = [json.loads(q) for q in log.read_text().splitlines()] if log.is_file() else []
        self.spent, self.dearest = sum(q["cost_usd"] or 0 for q in old), max((q["cost_usd"] or 0 for q in old), default=0) or FIRST_CALL_USD
        if any(q["cost_usd"] is None for q in old):
            raise Stopped("an earlier call has no known cost: look at calls.jsonl before asking again")

    def chat(self, system: str, user: dict) -> tuple:
        if self.spent + self.dearest > self.cap:
            raise Stopped(f"${self.spent:.4f} spent and the dearest call cost ${self.dearest:.4f}: one more could pass the ${self.cap:.2f} cap")
        body = {"model": self.model, "temperature": 0, "max_tokens": MAX_TOKENS, "response_format": {"type": "json_object"}, "messages": [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(user, ensure_ascii=False)}]}
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.key}"})
        t0, text, usage, cost, served, error, finish = time.monotonic(), "", {}, None, None, None, None
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
                got, head = json.loads(r.read()), r.headers.get("x-litellm-response-cost")
            text, finish = str(got["choices"][0]["message"].get("content") or ""), got["choices"][0].get("finish_reason")
            usage, served = got.get("usage") or {}, got.get("model")
            cost = float(head) if head not in (None, "", "None") else usage.get("cost")
            if cost is None and self.model.endswith(LOCAL):
                cost = 0.0              # the proxy names no cost for a model of price 0 (the homelab, 2026-12-29)
        except urllib.error.HTTPError as exc:
            error, cost = f"HTTP {exc.code}", 0.0 if exc.code < 500 else None          # 4xx: refused before a model was asked. After a 5xx the cost is not known
        except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
            error = type(exc).__name__
        with self.log.open("a") as f:
            f.write(json.dumps({**(self.where or {}), "model": self.model, "served": served, "seconds": round(time.monotonic() - t0, 2), "tokens_in": usage.get("prompt_tokens"),
                                "tokens_out": usage.get("completion_tokens"), "finish": finish, "cost_usd": cost, "error": error, "asked": user, "answered": text}, ensure_ascii=False) + "\n")
        if cost is None:
            raise Stopped(f"the cost of a call could not be read ({error or 'no cost on the answer'})")
        self.spent, self.dearest = self.spent + cost, max(cost, self.dearest if self.dearest != FIRST_CALL_USD else 0) or FIRST_CALL_USD
        if error:
            raise PlanError("planner_failed", f"the model did not answer: {error}")
        return text, {"model": served}


def judge(want: dict, d, asked: bool, before: dict | None, robot: dict) -> list:
    """What is wrong, in words; [] when the brief is met. By the program's measure alone."""
    bad = []
    if want.get("asks") and not asked:
        bad.append("it did not ask")
    if d.state != want["end"]:
        return [*bad, f"it ended {d.state}, not {want['end']}"]
    if want["end"] != "done":
        return bad
    m, steps = designer.measure(d.description, robot), build.named(d.description["steps"])
    n = lambda *names: sum(m["things"].get(k, 0) for k in names)
    low = lambda what, got, least: bad.append(f"{what}: {got}, not at least {least}") if got < least else None
    top = lambda what, got, most: bad.append(f"{what}: {got}, not at most {most}") if got > most else None
    shut = sum(o["kind"] == "shut_door" for o in build.build(d.description).get("objects", []))
    scattered = sum(s["count"] for s in steps if s["do"] == "scatter" and set(s["things"]) <= {"tree"})
    low("rooms", len(m["rooms"]), want.get("rooms", 0))
    for k, v in want.get("things", {}).items():
        low(k, n(k), v)
    for k, v in want.get("things_max", {}).items():
        top(k, n(k), v)
    low("tables", n("table", "round table", "low table"), want.get("tables", 0))
    low("trees", n("tree") + scattered, want.get("trees", 0))
    low("shut doors", shut, want.get("shut", 0))
    low("doorways", len(m["doors"]), want.get("doors_min", 0))
    low("things not on the robot's map", m["loose"], want.get("loose", 0))
    top("things not on the robot's map", m["loose"], want.get("loose_max", 10**6))
    top("things", sum(m["things"].values()), want.get("things_total_max", 10**6))
    bad += [f"no {s}" for s in want.get("steps", []) if s not in {q["do"] for q in steps}]
    for k, f in (("reach_min", low), ("reach_max", top), ("surprises_min", low)):
        if k in want:
            got = m.get("reach_with_surprises" if k == "surprises_min" else "reach")
            f("the reach", got, want[k]) if got is not None else bad.append("the reach could not be measured")
    side = max(m["size_m"])
    if "side" in want and not want["side"][0] <= side <= want["side"][1]:
        bad.append(f"the longest side is {side:g} m, not {want['side'][0]:g} to {want['side'][1]:g}")
    span = want.get("doors") or ([round(2 * robot["lethal_m"] + v, 3) for v in want["doors_over_robot"]] if "doors_over_robot" in want else None)
    if span and (not m["doors"] or min(m["doors"]) < span[0] - 1e-6 or max(m["doors"]) > span[1] + 1e-6):
        bad.append(f"the doorways are {sorted(set(m['doors']))} m, not {span[0]:g} to {span[1]:g}")
    if before is not None and "same" in want:
        now = {s.get("name", "site"): s for s in steps}
        moved = [s.get("name", "site") for s in build.named(before["steps"]) if now.get(s.get("name", "site")) != s]
        if len(moved) > want["same"]:
            bad.append(f"{len(moved)} of the earlier steps changed ({', '.join(moved[:6])}), not at most {want['same']}")
    return bad


DESIGN: dict = {}          # detail and style, for every world of a round


def one(model, text: str, on: dict | None, answer: str | None, robot: dict):
    asked = False
    d = designer.Designer(text, designer.planner(model), description=on, robot=robot, now=time.time(), by=model.model, budget={"thoughts": THOUGHTS + 2 * bool(DESIGN)}, **DESIGN)
    d.propose(time.time())
    while True:
        while d.state == "asking":
            asked = True
            d.reply(answer or "You choose.", time.time())
        if d.state == "proposed":
            d.start(time.time())
        if not d.ready():
            return d, asked
        d.work(time.time())


def run(model, out: Path, briefs: list, robot: dict) -> str | None:
    """Why it stopped before the end, or None."""
    log = out / "results.jsonl"
    have = {(q["n"], q["part"]) for q in map(json.loads, log.read_text().splitlines())} if log.is_file() else set()
    for b in briefs:
        world = None
        for part, text, want in (("made", b["ask"], b["want"]), ("changed", b.get("change"), b.get("then"))):
            folder = out / f"{b['n']:02d}-{part}"
            if (b["n"], part) in have:
                world = json.loads((folder / "world.json").read_text()) if (folder / "world.json").is_file() else None
                continue
            if text is None or (part == "changed" and world is None):
                continue
            model.where, calls, spent = {"n": b["n"], "part": part}, len(model.log.read_text().splitlines()) if model.log.is_file() else 0, model.spent
            try:
                d, asked = one(model, text, world, b.get("answer"), robot)
            except Stopped as exc:
                return str(exc)
            bad = judge(want, d, asked, world if part == "changed" else None, robot)
            if b.get("or_asks") and asked and d.state in ("done", "impossible"):
                bad = []        # "a city": a question about what part of it is as good as a no
            if d.description is not None and d.built:
                cli.write(d.description, folder)
                world = d.description
            row = {"n": b["n"], "part": part, "ask": text, "state": d.state, "unfinished": d.unfinished, "asked": asked, "answer": d.answer, "wrong": bad, "calls": len(model.log.read_text().splitlines()) - calls,
                   "refused": [s["result"]["reason"] for s in d.steps if (s.get("result") or {}).get("state") == "refused"], "cost_usd": round(model.spent - spent, 6)}
            with log.open("a") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"{b['n']:2} {part:8} {'MET ' if not bad else 'NOT '} ${model.spent:.4f}  {'; '.join(bad) or d.answer}"[:260], flush=True)
    return None


def report(out: Path) -> None:
    rows = [json.loads(q) for q in (out / "results.jsonl").read_text().splitlines()]
    calls = [json.loads(q) for q in (out / "calls.jsonl").read_text().splitlines()]
    for part in ("made", "changed"):
        some = [r for r in rows if r["part"] == part]
        print(f"{part}: {sum(not r['wrong'] for r in some)} of {len(some)} met; {sum(len(r['refused']) for r in some)} builds refused on the way; {sum(r['calls'] for r in some)} calls")
    known = [q for q in calls if q["cost_usd"] is not None]
    print(f"{len(calls)} calls, ${sum(q['cost_usd'] for q in known):.4f}, {len(calls) - len(known)} with no known cost; served by {sorted({str(q['served']) for q in calls})}; "
          f"{sum(q['seconds'] for q in calls) / max(len(calls), 1):.1f} s a call; ended by the length limit: {sum(q['finish'] == 'length' for q in calls)}")


def selftest(robot: dict) -> int:
    from http.server import BaseHTTPRequestHandler, HTTPServer
    failures, seen = [], []
    cafe = json.dumps({"next": {"tool": "build", "say": "a hall", "inputs": {"name": "Hall", "steps": [{"do": "site", "size": [30, 3]}, {"do": "room", "name": "Hall", "rect": [0, 30, 0, 3]}]}}})
    done = json.dumps({"next": {"report": "done", "answer": "A bare hall."}})
    how = {"cost": "0.30", "status": 200}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            raw = json.dumps({"model": "m", "usage": {"prompt_tokens": 1, "completion_tokens": 1}, "choices": [{"finish_reason": "stop", "message": {"content": [cafe, done][(len(seen) - 1) % 2]}}]}).encode()
            self.send_response(how["status"])
            if how["cost"]:
                self.send_header("x-litellm-response-cost", how["cost"])
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    def ok(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))
        failures.extend([] if cond else [name])

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base, hall = f"http://127.0.0.1:{srv.server_port}", [b for b in json.loads(BRIEFS.read_text())["briefs"] if b["n"] == 17]
    with tempfile.TemporaryDirectory() as t:
        a = Path(t, "a")
        a.mkdir()
        why = run(Priced(base, "k" * 20, "m", 1.0, a / "calls.jsonl"), a, hall, robot)
        ok("at 0.30 a call and a cap of 1.00 three calls are made, and the fourth is not", len(seen) == 3 and why and "cap" in why, (len(seen), why))
        rows = [json.loads(q) for q in (a / "results.jsonl").read_text().splitlines()]
        ok("what was finished has its verdict, and its world is kept", len(rows) == 1 and rows[0]["wrong"] == [] and (a / "17-made" / "plan.svg").is_file(), rows)
        why = run(Priced(base, "k" * 20, "m", 1.0, a / "calls.jsonl"), a, hall, robot)
        ok("started again it counts what was spent before, and asks nothing", len(seen) == 3 and "cap" in (why or ""), (len(seen), why))
        b = Path(t, "b")
        b.mkdir()
        how["cost"], n = None, len(seen)
        why = run(Priced(base, "k" * 20, "m", 1.0, b / "calls.jsonl"), b, hall, robot)
        ok("an answer with no cost on it ends the run after that one call", len(seen) == n + 1 and "could not be read" in (why or ""), (len(seen) - n, why))
        try:
            Priced(base, "k" * 20, "m", 1.0, b / "calls.jsonl")
            ok("... and it is not started again over it", False)
        except Stopped:
            ok("... and it is not started again over it", True)
        c = Path(t, "c")
        c.mkdir()
        how["cost"], how["status"], n = "0.30", 502, len(seen)
        why = run(Priced(base, "k" * 20, "m", 1.0, c / "calls.jsonl"), c, hall, robot)
        ok("a server error, whose cost nobody knows, ends the run too", len(seen) == n + 1 and "could not be read" in (why or ""), (len(seen) - n, why))
        ok("the key is in no file", all("k" * 20 not in p.read_text() for p in Path(t).rglob("*") if p.is_file()))
    srv.shutdown()
    print("selftest " + ("FAIL" if failures else "PASS"))
    return 1 if failures else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="verb", required=True)
    q = sub.add_parser("ask")
    q.add_argument("--env-file", required=True, help="absolute path of the key's own env file (LITELLM_API_KEY, LITELLM_API_BASE), mode 0600")
    q.add_argument("--model", required=True)
    q.add_argument("--cap-usd", type=float, required=True)
    q.add_argument("--detail", choices=list(designer.DETAIL), help="design each new world first, with this much in it")
    q.add_argument("--briefs", type=Path, default=BRIEFS, help="another file of briefs, in the same form")
    q.add_argument("--only", help="brief numbers, 1,2,3")
    q.add_argument("--out", type=Path, required=True)
    sub.add_parser("report").add_argument("--out", type=Path, required=True)
    sub.add_parser("selftest")
    a = ap.parse_args()
    robot = check.robot_of(load_profile(cli.PROFILE, "sim"))
    if a.verb == "selftest":
        return selftest(robot)
    if a.verb == "report":
        report(a.out)
        return 0
    a.out.mkdir(parents=True, exist_ok=True)
    if a.detail:
        DESIGN["detail"] = a.detail
    briefs = json.loads(a.briefs.read_text())["briefs"]
    briefs = [b for b in briefs if not a.only or b["n"] in {int(n) for n in a.only.split(",")}]
    try:
        model = Priced(read_key_file(a.env_file, var="LITELLM_API_BASE"), read_key_file(a.env_file, var="LITELLM_API_KEY"), a.model, a.cap_usd, a.out / "calls.jsonl")
        why = run(model, a.out, briefs, robot)
    except Stopped as exc:
        why = str(exc)
    print(f"STOPPED: {why}" if why else "every brief was asked")
    report(a.out) if (a.out / "results.jsonl").is_file() else None
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main())

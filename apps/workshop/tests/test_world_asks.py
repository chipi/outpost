"""A world asked for in words, over the Workshop's API, with a stand-in for the model: no call, no cost.
Run: cd apps/workshop && uv run python tests/test_world_asks.py"""

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from outpost_workshop import madeworlds, worldasks
from worlds.designer import Script

failures = []


def run():
    def ok(name, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:400]}]" if detail != "" and not cond else ""))
        if not cond:
            failures.append(name)


    def refused(fn):
        try:
            fn()
        except madeworlds.Refusal as exc:
            return exc.status, exc.code
        return None


    def until(fn, s=20.0):
        end = time.monotonic() + s
        while time.monotonic() < end:
            v = fn()
            if v:
                return v
            time.sleep(0.02)
        return fn()


    SITE, ROOM = {"do": "site", "size": [8, 6], "start": [4, 1, 90]}, {"do": "room", "name": "Cafe", "rect": [0, 8, 0, 6], "doors": {"south": [[4, 1.0]]}}
    TABLE = {"do": "put", "name": "big table", "thing": "table", "at": [2, 4]}
    built = lambda name, *steps: {"next": {"tool": "build", "say": "build it", "inputs": {**({"name": name} if name else {}), "steps": list(steps)}}}
    done = {"next": {"report": "done", "answer": "Made."}}
    R = "0.3,0.12,0.25,0.05"

    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        worlds = madeworlds.Worlds(root / "worlds")
        none = worldasks.Asks(worlds, root / "asks", None, "no model is set up")
        ok("with no model it says so, and what to do is the page's", refused(lambda: none.start({"text": "a cafe"}, "")) == (503, "no_model") and none.list()["why_none"] == "no model is set up")

        def ended(a, q):
            return until(lambda: (v := a.read(q["id"]))["ended_at"] and (v["state"] != "done" or v["version"] or v["problem"]) and v)

        script = Script([built("Cafe", SITE, ROOM), built(None, TABLE), done])
        asks = worldasks.Asks(worlds, root / "asks", script)
        q = asks.start({"text": "a cafe", "robot": R}, "operator")
        v = ended(asks, q)
        ok("a new world is made and saved, as one version with every step", v["state"] == "done" and v["version"] == 1 and len(worlds.read(v["world"])["description"]["steps"]) == 3, v)
        wid = v["world"]
        ok("... with the words it was asked for in, and by whom", worlds.read(wid)["versions"][0]["said"] == "a cafe" and worlds.read(wid)["versions"][0]["client"] == "operator")
        ok("... its cost is not known, and never 0", v["cost_usd"] is None)

        script.answers = [built(None, {"do": "change", "name": "big table", "set": {"at": [5, 4]}}), built(None, {"do": "put", "thing": "chair", "at": [2, 2]}), done]
        v = ended(asks, asks.start({"text": "move the table, add a chair", "world": wid}, ""))
        w = worlds.read(wid)
        ok("a change of two builds is one next version", v["version"] == 2 == w["version"] and [s for s in w["description"]["steps"] if s.get("name") == "big table"][0]["at"] == [5, 4] and len(w["description"]["steps"]) == 4, v)

        script.answers = [built(None, {"do": "put", "thing": "piano", "at": [2, 2]})] * 4
        v = ended(asks, asks.start({"text": "a piano", "world": wid}, ""))
        ok("what fails saves nothing, and keeps each reason", v["state"] == "failed" and worlds.read(wid)["version"] == 2 and "piano" in v["steps"][0]["result"]["reason"], v)

        script.answers = [{"next": {"ask": "Which wall?", "options": ["north", "south"]}}, built(None, {"do": "put", "thing": "shelf", "at": [6, 5.7]}), done]
        q = asks.start({"text": "a shelf", "world": wid}, "")
        ok("a question waits", bool(until(lambda: asks.read(q["id"])["state"] == "asking")) and asks.read(q["id"])["asked"]["options"] == ["north", "south"])
        ok("... meanwhile the same world is not asked about twice", refused(lambda: asks.start({"text": "x", "world": wid}, "")) == (409, "busy"))
        ok("... an empty answer is refused", refused(lambda: asks.reply(q["id"], {"answer": " "})) is not None)
        asks.reply(q["id"], {"answer": "north"})
        v = ended(asks, q)
        ok("... and the answer lets it go on", v["state"] == "done" and v["version"] == 3 and v["questions"][0]["answer"] == "north", v)

        gate = threading.Event()

        class Slow(Script):
            def chat(self, system, user):
                gate.wait(20)
                return super().chat(system, user)

        slow = worldasks.Asks(worlds, root / "asks2", Slow([built(None, {"do": "put", "thing": "sofa", "at": [6.3, 2]}), done]))
        q = slow.start({"text": "a sofa", "world": wid}, "")
        t0 = time.monotonic()
        v = slow.stop(q["id"])
        ok("a STOP does not wait for the model", v["state"] == "stopped" and time.monotonic() - t0 < 1.0, v)
        gate.set()
        time.sleep(0.3)
        ok("... and the answer that comes after it changes nothing", slow.read(q["id"])["state"] == "stopped" and worlds.read(wid)["version"] == 3)
        ok("... a stopped ask cannot be answered", refused(lambda: slow.reply(q["id"], {"answer": "x"})) in ((409, "not_waiting"), (409, "ended")))

        gate.clear()
        slow.model.answers = [built(None, {"do": "put", "thing": "sofa", "at": [6.3, 2]}), done]
        q = slow.start({"text": "a sofa", "world": wid}, "")
        worlds.write([wid, "steps"], {"base": 3, "steps": [{"do": "paint", "colour": "red", "rect": [1, 2, 1, 2]}]}, None)
        gate.set()
        v = until(lambda: (x := slow.read(q["id"]))["problem"] and x)
        ok("a world that moved on meanwhile is not written over: it says so, and shows what was made", v and "could not be saved" in v["problem"] and v["draft"] and worlds.read(wid)["version"] == 4, v)

        again = worldasks.Asks(worlds, root / "asks", script)
        ok("the earlier asks are there after a restart", [x["text"] for x in again.list(wid)["asks"]] == ["a shelf", "a piano", "move the table, add a chair", "a cafe"], again.list(wid))
        f = root / "asks" / (q["id"] + ".json")
        f.write_text(json.dumps({**v, "state": "running"}))
        ok("... and one the stop of the Workshop cut off is not shown as still at work", again.read(q["id"])["state"] == "failed")
        ok("an id is an id", all(refused(lambda i=i: again.read(i)) == (404, "not_found") for i in ("../worlds", "", None, "x" * 22)))
        script.answers = [{"style": "warm", "places": [{"name": "Cafe", "things": {"table": 1}}]}, built("Cafe two", SITE, ROOM, TABLE), done]
        v = ended(again, again.start({"text": "a cafe", "detail": "rich", "style": "warm"}, ""))
        ok("a new world can be designed first, and the design is kept with it", v["state"] == "done" and v["plan"]["places"][0]["things"] == {"table": 1} and v["missing"] == {} and v["detail"] == "rich", v)
        for more in ({"detail": "huge"}, {"detail": []}, {"style": 5}, {"style": "x" * 501}):
            ok(f"refused: {str(more)[:40]}", (refused(lambda m=more: again.start({"text": "x", **m}, "")) or (0,))[0] == 400)
        for bad in ({}, {"text": ""}, {"text": 5}, {"text": "x", "file": "/etc/passwd"}, {"text": "x" * 5000}, {"text": "x", "robot": "nan"}, []):
            ok(f"refused: {str(bad)[:40]}", (refused(lambda b=bad: again.start(b, "")) or (0,))[0] == 400)
        ok("a world that is not there", (refused(lambda: again.start({"text": "x", "world": "nowhere"}, "")) or (0,))[0] == 404)
        ok("a plan of a world, a version of it and an example", all(p.startswith("<svg") for p in (worlds.plan(wid), worlds.plan(wid, "1"), worlds.plan("example:family-flat"))) and worlds.plan(wid) != worlds.plan(wid, "1"))
        ok("... and of nothing else", (refused(lambda: worlds.plan("example:../x")) or (0,))[0] == 404 and (refused(lambda: worlds.plan(wid, "99")) or (0,))[0] in (400, 404))


class WorldAsks(unittest.TestCase):
    def test_a_world_is_asked_for_in_words(self):
        run()
        self.assertEqual(failures, [])


if __name__ == "__main__":
    run()
    print(f"{'FAIL' if failures else 'PASS'} test_world_asks: {len(failures)} failed" + (f": {failures}" if failures else ""))
    sys.exit(1 if failures else 0)

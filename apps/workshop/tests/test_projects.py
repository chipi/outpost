"""Training projects (RFC-0059, P1): the store (the chained event file, its checks, its limits) and the API over it. Synthetic projects only."""
import base64
import hashlib
import http.client
import json
import multiprocessing
import os
import re
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from learning import job as learning_job
from outpost_workshop import api, projects as pr
from outpost_workshop.server import WorkshopServer
from runfile import installation

SHA = "ab" * 32
BASE = "1" * 40
OTHER = "2" * 40


def goal(**over):
    return {"measure": "goals reached on the hard scenes", "direction": "higher", "limits": ["no more contacts than the baseline"], "decision_rule": {"runs_per_scene": 3}, **over}


def make(title="Get the duck past obstacles", **over):
    return {"title": title, "problem": "It fails in doorways.\nSecond line.", "kind": "policy", "robot": "duck", "environment": "pollen",
            "baseline": {"used": "the rules", "commit": BASE}, "goal": goal(),
            "sets": [{"name": "val", "role": "select_on"}, {"name": "v2", "role": "choose_on", "scenes": 40}, {"name": "v1", "role": "must_hold"}], **over}


def fixed_clock():
    t = [datetime(2026, 12, 27, 10, 0, 0, tzinfo=timezone.utc)]

    def now():
        t[0] = t[0].replace(second=(t[0].second + 1) % 60)
        return t[0]
    return now


def attempt(**over):
    return {"label": "M2a", "change": "a speed floor", "expected": "fewer stalls", **over}


def score(target="a1", set="v2", commit=BASE, **over):
    return {"target": target, "set": set, "passes": 21, "scenes": 40, "runs_per_scene": 1, "contacts": 2, "commit": commit, "source": {"type": "evaluation", "id": "ev-1"}, **over}


def job():
    return {"job": 1, "kind": "policy", "trainer": "laptop",
            "recipe": {"repo": "https://example.test/recipe", "commit": "a" * 40, "entry": "train.py", "environment": {"lock_sha256": "b" * 64}, "args": {"template": {"seed": "--seed"}, "extra": ["--steps", "300"]}},
            "checkpoint_interval": 100, "seed": 1, "max_runtime": "5m", "out_dir": "out", "attempt": 1, "requirements": {"accelerator": "none", "memory_gb": 1}, "inputs": {}, "gates": []}


class StoreCase(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name) / "projects"
        self.store = pr.ProjectStore(self.root, fixed_clock())

    def new(self, **over):
        return self.store.create(make(**over), "operator")["id"]

    def w(self, pid, kind, body, client="operator"):
        return self.store.write(pid, kind, body, client)

    def refused(self, code, fn, *a):
        with self.assertRaises(pr.ProjectError) as cm:
            fn(*a)
        self.assertEqual(cm.exception.code, code, cm.exception.message)
        return cm.exception

    def lines(self, pid):
        return (self.root / pid / "events.jsonl").read_bytes().split(b"\n")


class Store(StoreCase):
    def test_a_project_is_its_events_and_the_first_names_the_format(self):
        pid = self.new()
        self.assertEqual(pid, "get-the-duck-past-obstacles-2026-12-27")
        first = json.loads(self.lines(pid)[0])
        self.assertEqual((first["n"], first["prev"], first["kind"], first["format"], first["client"]), (1, None, "create", pr.FORMAT, "operator"))
        p = self.w(pid, "add_attempt", attempt())
        a, raw = p["attempts"][0], self.lines(pid)
        self.assertEqual((a["id"], a["parent"], a["outcome"]["state"], p["chain"]["ok"], p["events"]), ("a1", None, "planned", True, 2))
        self.assertEqual(json.loads(raw[1])["prev"], pr.sha256_hex(raw[0]))

    def test_the_id_is_a_slug_and_the_date_and_a_taken_one_gets_a_number(self):
        self.assertEqual(self.new(title="Ünï <b>x</b>!"), "uni-b-x-b-2026-12-27")
        self.assertEqual(self.new(title="Same"), "same-2026-12-27")
        self.assertEqual(self.new(title="Same"), "same-2026-12-27-2")
        self.assertEqual(self.new(title="!!!"), "project-2026-12-27")

    def test_an_id_that_is_not_one_reaches_no_path(self):
        pid = self.new()
        (self.root / "secret").mkdir()
        (self.root / "secret" / "events.jsonl").write_text("x")
        for bad in ("../" + pid, "..", ".", "", "a/b", pid + "/../x", "/etc/passwd", pid + "\x00", "secret", "x" * 200, pid.upper(), "..%2f" + pid, pid + "\n"):
            self.refused("not_found", self.store.read, bad)
            self.refused("not_found", self.w, bad, "lock_goal", {"confirm": True})
        outside = Path(self.root.parent) / "elsewhere"
        outside.mkdir()
        (outside / "events.jsonl").write_bytes(b"")
        os.symlink(outside, self.root / "linked-2026-12-27")
        self.refused("not_found", self.store.read, "linked-2026-12-27")
        self.assertNotIn("linked-2026-12-27", [s["id"] for s in self.store.list()["projects"]])

    def test_a_write_without_a_client_is_refused(self):
        self.refused("client_required", self.store.create, make(), None)
        pid = self.new()
        for c in (None, "", "a b", "x" * 41, "<img>", "../x"):
            self.refused("client_required", self.w, pid, "add_attempt", attempt(), c)
        self.assertEqual(len(self.lines(pid)), 2)

    def test_every_refusal_of_a_create(self):
        bads = [({"title": ""}, "bad_request"), ({"title": "x" * 121}, "too_long"), ({"kind": "other"}, "bad_request"), ({"robot": None}, "bad_request"), ({"environment": ""}, "bad_request"),
                ({"baseline": {"used": "the rules"}}, "bad_request"), ({"baseline": {"used": "r", "commit": "main"}}, "bad_request"), ({"baseline": {"used": "r", "commit": BASE, "model_sha256": "xyz"}}, "bad_request"),
                ({"goal": goal(direction="up")}, "bad_request"), ({"goal": goal(limits="none")}, "bad_request"), ({"goal": goal(decision_rule={"runs_per_scene": 0})}, "bad_request"),
                ({"goal": goal(decision_rule={"alpha": 0.9})}, "bad_request"), ({"goal": goal(extra=1)}, "bad_request"),
                ({"sets": [{"name": "a", "role": "bogus"}]}, "bad_request"), ({"sets": [{"name": "a", "role": "select_on"}] * 2}, "bad_request"),
                ({"sets": [{"name": f"s{i}", "role": "select_on"} for i in range(13)]}, "too_many"), ({"problem": "x" * 4001}, "too_long"), ({"problem": "a\x00b"}, "bad_request"),
                ({"title": "two\nlines"}, "bad_request"), ({"title": "bad \udc80"}, "bad_request"), ({"surprise": 1}, "bad_request")]
        for over, code in bads:
            self.refused(code, self.store.create, make(**over), "operator")
        self.refused("bad_request", self.store.create, [], "operator")
        self.refused("bad_request", self.store.create, {"title": "x"}, "operator")
        self.assertEqual(self.store.list()["projects"], [])
        self.assertEqual([p.name for p in self.root.iterdir()] if self.root.exists() else [], [])   # a refused create leaves no folder

    def test_a_vision_project_needs_no_robot(self):
        p = self.store.create(make(kind="vision", robot=None, environment=None), "operator")
        self.assertEqual((p["kind"], p["robot"]), ("vision", None))

    def test_what_a_vision_project_practises_is_a_persons_pick_and_the_last_one_counts(self):
        pid = self.store.create(make(kind="vision", robot=None, environment=None), "operator")["id"]
        self.assertIsNone(self.store.read(pid)["practice"])
        mug = {"name": "Mug", "from": "test"}
        mine = {"name": "Mug", "from": "corrected", "object": "home/o1", "taken_for": "bowl"}
        self.assertEqual([t["from"] for t in self.w(pid, "practice", {"things": [mug, mine]})["practice"]["things"]], ["test", "corrected"])
        p = self.w(pid, "practice", {"things": [mine]})
        self.assertEqual((p["practice"]["things"], p["practice"]["by"]), ([mine], "operator"))
        self.assertEqual(self.w(pid, "practice", {"things": []})["practice"]["things"], [])
        for wrong in ({}, {"things": "mug"}, {"things": [{"name": "Mug"}]}, {"things": [{"name": "Mug", "from": "a guess"}]}, {"things": [mug, mug]}, {"things": [{"name": "Mug", "from": "corrected"}]},
                      {"things": [{**mug, "picture": "mug-missed-1.png"}]}, {"things": [{**mug, "taken_for": "bowl"}]}, {"things": [{"name": f"t{i}", "from": "test"} for i in range(101)]}):
            self.refused("bad_request", self.w, pid, "practice", wrong)
        self.refused("not_vision", self.w, self.new(), "practice", {"things": [mug]})

    def test_a_chain_break_is_reported_and_refuses_writes(self):
        pid = self.new()
        self.w(pid, "add_attempt", attempt())
        self.w(pid, "add_attempt", attempt(label="M2b", parent="a1"))
        path = self.root / pid / "events.jsonl"
        raw = path.read_bytes().split(b"\n")
        ev = json.loads(raw[1])
        ev["change"] = "something else"
        raw[1] = json.dumps(ev, sort_keys=True, separators=(",", ":")).encode()
        path.write_bytes(b"\n".join(raw))
        p = self.store.read(pid)
        self.assertEqual((p["chain"]["ok"], p["chain"]["error"]["event"], p["events"], len(p["attempts"])), (False, 3, 2, 1))
        self.assertIn("prev", p["chain"]["error"]["message"])
        before = path.read_bytes()
        self.refused("chain_broken", self.w, pid, "add_attempt", attempt())
        self.assertEqual(path.read_bytes(), before)   # not repaired, not added to
        self.assertEqual(self.store.list()["projects"][0]["chain"]["ok"], False)

    def test_a_deleted_event_a_garbage_line_and_a_bad_first_line_are_breaks(self):
        pid = self.new()
        for _ in range(3):
            self.w(pid, "add_attempt", attempt())
        path = self.root / pid / "events.jsonl"
        good = path.read_bytes().split(b"\n")
        for mutate, event in ((lambda r: r[:1] + r[2:], 2), (lambda r: r[:2] + [b"not json"] + r[2:], 3), (lambda r: [r[1]] + r[1:], 1), (lambda r: r[:1] + [r[1]] + r[1:], 3)):
            path.write_bytes(b"\n".join(mutate(list(good))))
            c = self.store.read(pid)["chain"]
            self.assertFalse(c["ok"])
            self.assertEqual(c["error"]["event"], event, c)
            self.refused("chain_broken", self.w, pid, "lock_goal", {"confirm": True})
        path.write_bytes(b"")
        self.assertEqual(self.store.read(pid)["status"], "empty")
        self.assertEqual([p["id"] for p in self.store.list()["problems"]], [pid])

    def test_a_torn_last_line_is_ignored_on_read_and_cut_off_by_the_next_write(self):
        pid = self.new()
        self.w(pid, "add_attempt", attempt())
        path = self.root / pid / "events.jsonl"
        whole = path.read_bytes()
        path.write_bytes(whole + b'{"n":3,"prev":"abc","time":"2026-12-27T1')
        p = self.store.read(pid)
        self.assertEqual((p["chain"]["ok"], p["events"], p["chain"]["torn_tail"] > 0), (True, 2, True))
        self.assertEqual(self.store.list()["projects"][0]["chain"]["ok"], True)
        p = self.w(pid, "add_attempt", attempt(label="M2b"))
        self.assertEqual((p["chain"]["ok"], p["chain"]["torn_tail"], p["events"], [a["id"] for a in p["attempts"]]), (True, 0, 3, ["a1", "a2"]))
        self.assertTrue(path.read_bytes().startswith(whole))

    def test_two_threads_and_two_processes_writing_at_once_make_one_chain(self):
        pid = self.new()
        errors = []

        def add(n):
            try:
                self.w(pid, "add_attempt", attempt(label=f"t{n}"))
            except Exception as e:   # noqa: BLE001 - the test reports it
                errors.append(e)
        threads = [threading.Thread(target=add, args=(i,)) for i in range(12)]
        procs = [multiprocessing.get_context("spawn").Process(target=_add_in_process, args=(str(self.root), pid, i)) for i in range(4)]
        for t in threads + procs:
            t.start()
        for t in threads + procs:
            t.join(60)
        self.assertEqual(errors, [])
        self.assertEqual([p.exitcode for p in procs], [0] * 4)
        p = self.store.read(pid)
        self.assertEqual((p["chain"]["ok"], p["events"], len(p["attempts"])), (True, 17, 16))
        self.assertEqual(sorted(a["id"] for a in p["attempts"]), sorted(f"a{i}" for i in range(1, 17)))

    def test_two_creates_with_one_title_at_once_get_two_ids(self):
        ids, errors = [], []

        def go():
            try:
                ids.append(self.store.create(make(title="Race"), "operator")["id"])
            except Exception as e:   # noqa: BLE001
                errors.append(e)
        threads = [threading.Thread(target=go) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual((errors, len(set(ids))), ([], 6))

    def test_goal_edit_then_lock_then_only_an_amendment(self):
        pid = self.new()
        p = self.w(pid, "edit_goal", {"goal": goal(measure="more goals"), "problem": "new problem"})
        self.assertEqual((p["goal"]["measure"], p["problem"], p["goal_state"], p["goal_sha256"]), ("more goals", "new problem", "open", pr.goal_sha256(p["goal"])))
        self.refused("goal_not_locked", self.w, pid, "amend_goal", {"goal": goal(), "reason": "r", "confirm": True})
        self.refused("confirmation_required", self.w, pid, "lock_goal", {})
        self.refused("confirmation_required", self.w, pid, "lock_goal", {"confirm": "yes"})
        p = self.w(pid, "lock_goal", {"confirm": True})
        lock = p["lock"]
        self.assertEqual((lock["goal_sha256"], lock["by"], p["goal_state"]), (pr.goal_sha256(p["goal"]), "operator", "locked"))
        self.assertEqual(json.loads(self.lines(pid)[-2])["goal_sha256"], lock["goal_sha256"])   # kept in the event
        self.refused("goal_locked", self.w, pid, "lock_goal", {"confirm": True})
        self.refused("goal_locked", self.w, pid, "edit_goal", {"goal": goal()})
        self.refused("confirmation_required", self.w, pid, "amend_goal", {"goal": goal(measure="x"), "reason": "r"})
        self.refused("bad_request", self.w, pid, "amend_goal", {"goal": goal(measure="x"), "confirm": True})
        self.refused("bad_request", self.w, pid, "amend_goal", {"reason": "r", "confirm": True})
        old = p["goal"]
        p = self.w(pid, "amend_goal", {"goal": goal(measure="x"), "reason": "the rules changed", "confirm": True}, client="advisor")
        am = p["amendments"][0]
        self.assertEqual((am["goal"]["old"], am["goal"]["new"]["measure"], am["reason"], am["by"], p["goal_state"]), (old, "x", "the rules changed", "advisor", "amended"))
        self.assertEqual(p["lock"]["goal_sha256"], lock["goal_sha256"])   # the lock's hash stays
        self.assertNotEqual(p["goal_sha256"], lock["goal_sha256"])

    def test_a_set_that_has_scores_stays(self):
        pid = self.new()
        self.w(pid, "add_attempt", attempt())
        self.w(pid, "record_scores", score())
        self.refused("set_in_use", self.w, pid, "edit_goal", {"sets": [{"name": "val", "role": "select_on"}]})
        p = self.w(pid, "edit_goal", {"sets": [{"name": "v2", "role": "decide_on"}]})
        self.assertEqual([s["role_text"] for s in p["sets"]], [pr.ROLES["decide_on"]])

    def test_attempts_have_parents_and_outcomes_with_reasons(self):
        pid = self.new()
        self.refused("bad_request", self.w, pid, "add_attempt", attempt(parent="zzz"))
        self.refused("no_such_attempt", self.w, pid, "add_attempt", attempt(parent="a1"))
        self.refused("bad_request", self.w, pid, "add_attempt", attempt(change=""))
        self.refused("bad_request", self.w, pid, "add_attempt", attempt(expected=None))
        self.w(pid, "add_attempt", attempt())
        p = self.w(pid, "add_attempt", attempt(label="", parent="a1"))
        self.assertEqual([(a["id"], a["label"], a["parent"]) for a in p["attempts"]], [("a1", "M2a", None), ("a2", "a2", "a1")])
        self.refused("bad_request", self.w, pid, "record_outcome", {"attempt": "a1", "state": "failed"})
        self.refused("bad_request", self.w, pid, "record_outcome", {"attempt": "a1", "state": "planned"})
        self.refused("no_such_attempt", self.w, pid, "record_outcome", {"attempt": "a9", "state": "done"})
        p = self.w(pid, "record_outcome", {"attempt": "a1", "state": "failed", "reason": "the trainer ran out of memory"})
        self.assertEqual((p["attempts"][0]["outcome"]["state"], p["attempts"][0]["outcome"]["reason"]), ("failed", "the trainer ran out of memory"))
        p = self.w(pid, "record_outcome", {"attempt": "a2", "state": "done"})
        self.assertEqual(p["attempts"][1]["outcome"]["state"], "done")

    def test_references_are_typed_and_never_copy_content(self):
        pid = self.new()
        self.w(pid, "add_attempt", attempt())
        good = [{"type": "request", "id": "req-1"}, {"type": "job", "id": "job_7"}, {"type": "training_run", "id": "run-2026-12-01"}, {"type": "model", "id": SHA},
                {"type": "evaluation", "id": "ev:1"}, {"type": "lab_run", "id": "r1"},
                {"type": "external", "label": "R5 round", "repository": "example/evals", "commit": "abcdef1", "record_id": "R5-3"}]
        for ref in good:
            p = self.w(pid, "attach_ref", {"target": "a1", "ref": ref})
        self.assertEqual([r["type"] for r in p["attempts"][0]["refs"]], [r["type"] for r in good])
        p = self.w(pid, "attach_ref", {"target": "project", "ref": good[0]})
        self.assertEqual(len(p["refs"]), 1)
        for ref in ({"type": "model", "id": "latest"}, {"type": "model", "id": SHA[:-1]}, {"type": "nope", "id": "x"}, {"type": "job", "id": "a b"}, {"type": "job", "id": "../x"},
                    {"type": "job", "id": "x", "content": "copied"}, {"type": "external", "label": "x"}, {"type": "external", "label": "x", "repository": "r", "commit": "main", "record_id": "1"}, "job", None):
            self.refused("bad_request", self.w, pid, "attach_ref", {"target": "a1", "ref": ref})
        self.refused("no_such_attempt", self.w, pid, "attach_ref", {"target": "a5", "ref": good[0]})
        self.refused("bad_request", self.w, pid, "attach_ref", {"target": "../x", "ref": good[0]})

    def test_a_ref_count_is_limited(self):
        pid = self.new()
        for i in range(pr.LIMITS["refs"]):
            self.w(pid, "attach_ref", {"target": "project", "ref": {"type": "job", "id": f"j{i}"}})
        self.refused("limit", self.w, pid, "attach_ref", {"target": "project", "ref": {"type": "job", "id": "one-more"}})

    def test_scores_are_counts_at_a_commit_and_another_commit_is_not_comparable(self):
        pid = self.new()
        self.w(pid, "add_attempt", attempt())
        self.w(pid, "record_scores", score(target="baseline", passes=23, contacts=1))
        self.w(pid, "record_scores", score())
        self.w(pid, "record_scores", score(commit=OTHER, passes=30))
        p = self.w(pid, "record_scores", score(commit=BASE[:12]))
        got = [(s["passes"], s["comparable"]) for s in p["attempts"][0]["scores"]]
        self.assertEqual(got, [(21, True), (30, False), (21, True)])
        self.assertEqual((p["baseline_scores"][0]["passes"], p["baseline_scores"][0]["comparable"], p["baseline_scores"][0]["source"]), (23, True, {"type": "evaluation", "id": "ev-1"}))
        self.assertFalse(any("verdict" in k or "p_value" in k for k in p["attempts"][0]["scores"][0]))   # counts only
        for over, code in ((dict(set="nope"), "no_such_set"), (dict(target="a9"), "no_such_attempt"), (dict(passes=41), "bad_request"), (dict(passes=-1), "bad_request"), (dict(passes=True), "bad_request"),
                           (dict(passes=1.5), "bad_request"), (dict(scenes=0), "bad_request"), (dict(runs_per_scene=0), "bad_request"), (dict(contacts=-1), "bad_request"), (dict(commit="main"), "bad_request"),
                           (dict(source={"type": "job"}), "bad_request"), (dict(target="project"), "bad_request"), (dict(extra=1), "bad_request")):
            self.refused(code, self.w, pid, "record_scores", score(**over))

    def test_a_score_may_carry_each_scenes_result_and_it_must_add_up(self):
        pid = self.new()
        self.store.write(pid, "add_attempt", attempt(), "operator")
        each = [{"scene": "door-s1", "passes": 1, "contacts": 0}, {"scene": "door-s2", "passes": 0, "contacts": 2}]
        three = {"scenes": 2, "passes": 1, "contacts": 2}
        p = self.store.write(pid, "record_scores", score(**three, by_scene=each), "operator")
        self.assertEqual(p["attempts"][0]["scores"][0]["by_scene"], each)
        p = self.store.write(pid, "record_scores", score(), "operator")
        self.assertIsNone(p["attempts"][0]["scores"][1]["by_scene"])
        for wrong in ({**three, "passes": 2}, {**three, "contacts": 0}, {**three, "scenes": 3}):
            with self.assertRaises(pr.ProjectError) as e:
                self.store.write(pid, "record_scores", score(**wrong, by_scene=each), "operator")
            self.assertEqual(e.exception.status, 400)
        for rows in ("x", [each[0], each[0]], [{"scene": "door-s1", "passes": 2, "contacts": 0}, each[1]], [{"scene": "../x y", "passes": 1, "contacts": 2}]):
            with self.assertRaises(pr.ProjectError):
                self.store.write(pid, "record_scores", score(**three, by_scene=rows), "operator")

    def told(self, *marks, paths=True):
        """Rows of two drives each: r reached, n no closer, t touched."""
        rows = []
        for i, m in enumerate(marks):
            ds = [{"run": f"duck/ch26-s{i}/run-20261231-03000{k}", "passed": c == "r", "ended": {"r": "reached", "n": "no_closer", "t": "touch"}[c], "contacts": int(c == "t"), **({"path": [[0, 0], [1.25, -0.5]]} if paths else {})} for k, c in enumerate(m)]
            rows.append({"scene": f"ch26-s{i}", "passes": m.count("r"), "contacts": m.count("t"), "drives": ds})
        return {"set": "v2", "scenes": len(rows), "runs_per_scene": 2, "passes": sum(r["passes"] for r in rows), "contacts": sum(r["contacts"] for r in rows), "by_scene": rows}

    def test_a_score_may_carry_its_drives_and_they_must_add_up(self):
        pid = self.new()
        self.store.write(pid, "add_attempt", attempt(), "operator")
        good = self.told("rn", "tr")
        p = self.store.write(pid, "record_scores", score(**good), "agent")
        self.assertEqual(p["attempts"][0]["scores"][0]["by_scene"], good["by_scene"])
        def but(**over):
            s = self.told("rn", "tr")
            s["by_scene"][0]["drives"][0].update(over)
            return s
        one = self.told("rn", "tr"); one["by_scene"][0]["drives"].pop()
        half = self.told("rn", "tr"); del half["by_scene"][1]["drives"]
        twice = self.told("rn", "tr"); twice["by_scene"][1]["drives"][0]["run"] = twice["by_scene"][0]["drives"][0]["run"]
        for wrong in (one, half, twice, but(passed=False), but(contacts=1), but(run="no key"), but(run=7), but(ended="It stopped"), but(passed="yes"), but(path=[[0, 0]]), but(path=[[0, 0]] * 41), but(path=[[0, "x"], [1, 1]]), but(more=1)):
            with self.assertRaises(pr.ProjectError) as e:
                self.store.write(pid, "record_scores", score(**wrong), "agent")
            self.assertEqual(e.exception.status, 400)
        self.store.write(pid, "record_scores", score(**{**but(ended="a_new_one"), "source": {"type": "lab_run", "id": "later"}}), "agent")      # a code this version has no words for is kept

    def test_a_score_told_again_with_its_drives_stays_one_score(self):
        pid = self.new()
        self.store.write(pid, "add_attempt", attempt(), "operator")
        full, bare = self.told("rn", "tr"), self.told("rn", "tr")
        for r in bare["by_scene"]:
            del r["drives"]
        first = self.store.write(pid, "record_scores", score(**bare), "agent")["attempts"][0]["scores"][0]
        p = self.store.write(pid, "record_scores", score(**full, commit=BASE[:12]), "agent")
        got = p["attempts"][0]["scores"]
        self.assertEqual((len(got), got[0]["at"], got[0]["commit"], got[0]["by_scene"], p["events"] if isinstance(p["events"], int) else len(p["events"])), (1, first["at"], BASE, full["by_scene"], 4))
        n = 1
        for other in (full, {**full, "source": {"type": "lab_run", "id": "another"}}, {**full, "commit": OTHER}, self.told("nr", "rt"), self.told("rr", "tn")):      # told in full already, or not the same score
            n += 1
            self.assertEqual(len(self.store.write(pid, "record_scores", score(**other), "agent")["attempts"][0]["scores"]), n)

    def decided(self, was=0, got=3, scenes=12, lock=True, candidates=1, runs=3, **over):
        """A project whose set decides: what is used today passes `was` of each scene's runs, the attempt `got`."""
        def each(k):
            rows = [{"scene": f"s{i}", "passes": k, "contacts": 0} for i in range(scenes)]
            return {"set": "new", "scenes": scenes, "runs_per_scene": runs, "passes": k * scenes, "contacts": 0, "by_scene": rows}
        pid = self.new(sets=[{"name": "new", "role": "decide_on"}, {"name": "v2", "role": "choose_on"}], goal=goal(decision_rule={"runs_per_scene": 3, "candidates_per_set": candidates}))
        self.w(pid, "add_attempt", attempt())
        self.w(pid, "record_scores", score(**{**each(was), "target": "baseline"}))
        if lock:
            self.w(pid, "lock_goal", {"confirm": True})
        return pid, self.w(pid, "record_scores", score(**{**each(got), **over})), each

    def test_a_set_kept_for_deciding_is_read_by_the_rule(self):
        d = self.decided()[1]["decisions"]
        self.assertEqual([(x["set"], x["attempt"], x["verdict"], x["up"], x["down"]) for x in d], [("new", "a1", "better", 12, 0)])
        self.assertIn("36 of 36 against 0", d[0]["words"])
        self.assertIn("full speed", d[0]["words"])
        self.assertEqual(self.decided(was=3, got=0)[1]["decisions"][0]["verdict"], "worse")
        same = self.decided(was=2, got=2)[1]["decisions"][0]
        self.assertEqual((same["verdict"], same["p"]), ("not_shown", 1.0))
        self.assertIn("not the same as equal", same["words"])
        self.assertEqual(self.decided(scenes=6)[1]["decisions"][0]["verdict"], "better")                       # p 0.03125, one candidate at 0.05
        self.assertEqual(self.decided(scenes=6, candidates=2)[1]["decisions"][0]["verdict"], "not_shown")      # two candidates, each at 0.025

    def test_the_rule_gives_no_verdict_when_its_conditions_are_not_met(self):
        for why, kw in (("not locked", {"lock": False}), ("different commits", {"commit": OTHER}), ("3 times", {"runs": 2, "got": 2}), ("for each scene", {"by_scene": None})):
            d = self.decided(**kw)[1]["decisions"][0]
            self.assertIsNone(d["verdict"], why)
            self.assertIsNone(d["p"], why)
            self.assertIn(why, d["words"])

    def test_a_set_is_spent_once_read(self):
        pid, _, each = self.decided(was=1, got=1)
        p = self.w(pid, "record_scores", score(**each(3)))                                                      # the same attempt read again: its first reading stands
        self.assertEqual([x["verdict"] for x in p["decisions"]], ["not_shown"])
        self.w(pid, "add_attempt", attempt(label="next"))
        p = self.w(pid, "record_scores", score(**{**each(3), "target": "a2"}))
        self.assertEqual([(x["attempt"], x["verdict"]) for x in p["decisions"]], [("a1", "not_shown"), ("a2", None)])
        self.assertIn("needs a new set", p["decisions"][1]["words"])

    def enough(self, was=45, got=40, touched=(1, 1), hold=((9, 0), (9, 0)), fewer=6, drives=51, falls=None, **over):
        """A goal that asks for "good enough": 17 scenes three times a side, and one set of 3 scenes that must hold ((passes, contacts) of today's and the attempt's, None for not scored)."""
        def told(name, scenes, passes, contacts, who, fell):
            rows = [{"scene": f"{name}{i}", "passes": min(3, max(0, passes - 3 * i)), "contacts": contacts if i == 0 else 0} for i in range(scenes)]
            if fell is not None:
                left = fell
                for i, r in enumerate(rows):
                    r["drives"] = []
                    for k in range(3):
                        ended = "reached" if k < r["passes"] else "fall" if left else "no_closer"
                        left -= ended == "fall"
                        r["drives"].append({"run": f"duck/{name}{i}/r{who}{k}", "passed": k < r["passes"], "ended": ended, "contacts": r["contacts"] if k == 0 else 0})
            return score(set=name, scenes=scenes, runs_per_scene=3, passes=passes, contacts=contacts, by_scene=rows)
        pid = self.new(sets=[{"name": "new", "role": "decide_on"}, {"name": "v1", "role": "must_hold"}],
                       goal=goal(decision_rule={"runs_per_scene": 3, "good_enough": {"at_most_fewer": fewer, "drives": drives}}))
        self.w(pid, "add_attempt", attempt())
        for who, h in (("baseline", hold[0]), ("a1", hold[1])):
            if who == "a1":
                self.w(pid, "lock_goal", {"confirm": True})
            if h:
                self.w(pid, "record_scores", {**told("v1", 3, *h, who, None if falls is None else 0), "target": who})
            p = self.w(pid, "record_scores", {**told("new", 17, was if who == "baseline" else got, touched[who == "a1"], who, falls and falls[who == "a1"]), "target": who, **(over if who == "a1" else {})})
        return p["decisions"][0]

    def test_a_goal_that_asks_for_good_enough_is_answered_so(self):
        for got, verdict, fewer in ((39, "good_enough", 6), (38, "not_good_enough", 7), (47, "good_enough", -2)):      # the margin itself passes, one more does not
            d = self.enough(got=got)
            self.assertEqual((d["verdict"], d["fewer"], d["at_most_fewer"], d["broken"], d["p"]), (verdict, fewer, 6, [], None))
        self.assertIn("Good enough: 47 of 51 against 45, 2 more; at most 6 fewer was agreed.", d["words"])
        self.assertNotIn("etter", d["words"])
        self.assertNotIn("equal", d["words"])

    def test_good_enough_needs_the_limits_kept(self):
        for kw, why in (({"touched": (1, 2)}, "2 times, today's 1"), ({"hold": ((9, 0), (8, 0))}, "8 against 9"), ({"hold": ((9, 0), (9, 1))}, "must keep working, it touched")):
            d = self.enough(got=45, **kw)
            self.assertEqual((d["verdict"], len(d["broken"])), ("not_good_enough", 1), why)
            self.assertIn(why, d["words"])
            self.assertIn("no proof", d["words"])

    def test_good_enough_counts_falls_when_the_drives_are_listed(self):
        d = self.enough(got=45, falls=(1, 2))
        self.assertEqual((d["verdict"], d["broken"]), ("not_good_enough", ["it fell 2 times, today's 1"]))
        d = self.enough(got=45, falls=(1, 1))
        self.assertEqual((d["verdict"], d["broken"]), ("good_enough", []))
        self.assertNotIn("Falls are not counted", d["words"])
        self.assertIn("Falls are not counted here", self.enough(got=45)["words"])

    def test_good_enough_has_no_verdict_before_all_of_it_was_played(self):
        for kw, why in (({"drives": 102}, "102 drives a side were agreed and 51"), ({"hold": ((9, 0), None)}, "for this attempt"), ({"hold": (None, (9, 0))}, "for what is used today"),
                        ({"commit": OTHER}, "different commits")):
            d = self.enough(**kw)
            self.assertIsNone(d["verdict"], why)
            self.assertIn(why, d["words"])

    def test_what_must_hold_is_read_at_the_version_the_deciding_drives_were_made_on(self):
        """Milestone B's order: today's easy rooms are scored on one version before the lock; the final test and its easy rooms are driven by both on a later one."""
        def told(name, scenes, passes, target, commit):
            return score(set=name, scenes=scenes, runs_per_scene=3, passes=passes, contacts=0, commit=commit, target=target,
                         by_scene=[{"scene": f"{name}{i}", "passes": min(3, max(0, passes - 3 * i)), "contacts": 0} for i in range(scenes)])
        for again, verdict in ((9, "good_enough"), (8, "not_good_enough")):
            pid = self.new(sets=[{"name": "new", "role": "decide_on"}, {"name": "v1", "role": "must_hold"}],
                           goal=goal(decision_rule={"runs_per_scene": 3, "good_enough": {"at_most_fewer": 6, "drives": 51}}))
            self.w(pid, "add_attempt", attempt())
            self.w(pid, "record_scores", told("v1", 3, 9, "baseline", BASE))
            self.w(pid, "lock_goal", {"confirm": True})
            self.w(pid, "record_scores", told("v1", 3, 9, "baseline", OTHER))
            self.w(pid, "record_scores", told("v1", 3, again, "a1", OTHER))
            self.w(pid, "record_scores", told("v1", 3, 9, "a1", OTHER))                                         # driven a second time there: the first stands
            self.w(pid, "record_scores", told("new", 17, 45, "baseline", OTHER))
            d = self.w(pid, "record_scores", told("new", 17, 44, "a1", OTHER))["decisions"][0]
            self.assertEqual(d["verdict"], verdict, d["words"])

    def test_the_margin_is_part_of_the_goal_and_an_old_goal_keeps_its_hash(self):
        self.assertNotIn("good_enough", pr.parse_goal(goal())["decision_rule"])
        for raw in ({"at_most_fewer": 6}, {"at_most_fewer": -1, "drives": 102}, {"at_most_fewer": 103, "drives": 102}, {"at_most_fewer": 6, "drives": 102, "sure": True}):
            with self.assertRaises(pr.ProjectError):
                pr.parse_goal(goal(decision_rule={"good_enough": raw}))
        with self.assertRaises(pr.ProjectError):
            pr.parse_goal(goal(direction="lower", decision_rule={"good_enough": {"at_most_fewer": 6, "drives": 102}}))

    def test_a_project_with_no_set_for_deciding_has_no_verdict(self):
        pid = self.new()
        self.w(pid, "add_attempt", attempt())
        self.assertEqual(self.w(pid, "record_scores", score())["decisions"], [])

    def test_a_sets_rooms_are_kept_to_draw_and_the_newest_is_shown(self):
        pid = self.new()
        room = {"id": "door-s1", "family": "Narrow doorways", "start": [0, 0], "goal": [2.3, 0.5], "boxes": [["wall", 1.1, -1.5, 1.7, 0.02, 0.1]]}
        self.assertEqual(self.store.read(pid)["rooms"], {})
        self.store.write(pid, "record_rooms", {"set": "v2", "rooms": [room]}, "agent")
        p = self.store.write(pid, "record_rooms", {"set": "v2", "rooms": [{**room, "family": "Doors"}]}, "agent")
        self.assertEqual(p["rooms"], {"v2": [{**room, "family": "Doors"}]})
        self.assertEqual(p["titles"], {})
        for title, want in (("Harder rooms", "Harder rooms"), (None, "Harder rooms"), ("Hard", "Hard")):      # left out, the one there stays
            p = self.store.write(pid, "record_rooms", {"set": "v2", "rooms": [room], **({"title": title} if title else {})}, "agent")
            self.assertEqual(p["titles"], {"v2": want})
        with self.assertRaises(pr.ProjectError) as e:
            self.store.write(pid, "record_rooms", {"set": "nope", "rooms": [room]}, "agent")
        self.assertEqual(e.exception.code, "no_such_set")
        for wrong in ({"goal": [1]}, {"goal": [float("nan"), 1]}, {"boxes": [["wall", 1, 2, -1, 1, 0]]}, {"boxes": [["wall", 1, 2]]}, {"id": "a b"}, {"extra": 1}):
            with self.assertRaises(pr.ProjectError):
                self.store.write(pid, "record_rooms", {"set": "v2", "rooms": [{**room, **wrong}]}, "agent")
        with self.assertRaises(pr.ProjectError):
            self.store.write(pid, "record_rooms", {"set": "v2", "rooms": [room, room]}, "agent")

    def test_conclude_names_an_existing_attempt_and_closes_the_project(self):
        pid = self.new()
        self.w(pid, "add_attempt", attempt())
        self.w(pid, "add_attempt", attempt(label="M2b"))
        self.w(pid, "record_outcome", {"attempt": "a2", "state": "stopped", "reason": "no longer wanted"})
        c = {"outcome": "winner", "winner": "a1", "reason": "better and safe", "learned": "one change at a time", "confirm": True}
        self.refused("confirmation_required", self.w, pid, "conclude", {k: v for k, v in c.items() if k != "confirm"})
        self.refused("bad_request", self.w, pid, "conclude", {**c, "winner": None})
        self.refused("no_such_attempt", self.w, pid, "conclude", {**c, "winner": "a7"})
        self.refused("winner_did_not_finish", self.w, pid, "conclude", {**c, "winner": "a2"})
        self.refused("winner_did_not_finish", self.w, pid, "conclude", c)   # still planned: nothing was trained
        self.w(pid, "record_outcome", {"attempt": "a1", "state": "done"})
        self.refused("bad_request", self.w, pid, "conclude", {**c, "outcome": "none_good_enough"})   # a winner only with the outcome winner
        self.refused("bad_request", self.w, pid, "conclude", {**c, "outcome": "maybe"})
        self.refused("bad_request", self.w, pid, "conclude", {**c, "reason": ""})
        d = self.w(pid, "draft_conclusion", {"outcome": "none_good_enough", "reason": "r", "learned": "l"}, client="claude")
        self.assertEqual((d["draft"]["by"], d["status"], d["conclusion"]), ("claude", "open", None))
        self.refused("no_such_attempt", self.w, pid, "draft_conclusion", {"outcome": "winner", "winner": "a9", "reason": "r", "learned": "l"})
        p = self.w(pid, "conclude", c)
        self.assertEqual((p["status"], p["conclusion"]["outcome"], p["conclusion"]["winner"], p["conclusion"]["by"]), ("concluded", "winner", "a1", "operator"))
        for kind, body in (("add_attempt", attempt()), ("lock_goal", {"confirm": True}), ("record_scores", score()), ("attach_ref", {"target": "project", "ref": {"type": "job", "id": "j"}}),
                           ("conclude", c), ("draft_conclusion", {"outcome": "stopped", "reason": "r", "learned": "l"}), ("edit_goal", {"problem": "x"})):
            self.refused("concluded", self.w, pid, kind, body)
        self.assertEqual(self.store.list()["projects"][0]["outcome"], "winner")

    def test_a_type_or_a_role_that_is_no_text_is_refused_and_not_a_crash(self):
        pid = self.new()
        for v in ([], {}, ["job"], None, 3):
            self.refused("bad_request", self.w, pid, "attach_ref", {"target": "project", "ref": {"type": v, "id": "x"}})
            self.refused("bad_request", self.w, pid, "edit_goal", {"sets": [{"name": "s", "role": v}]})
            self.refused("bad_request", self.store.create, make(sets=[{"name": "s", "role": v}]), "operator")
            self.refused("bad_request", self.store.create, make(kind=v), "operator")

    def test_a_create_cut_short_leaves_no_project_and_an_id_is_taken_once(self):
        def cut(*_):
            raise OSError("power")
        real, self.store._append = self.store._append, cut
        with self.assertRaises(OSError):
            self.store.create(make(), "operator")
        self.store._append = real
        self.assertEqual((list(self.root.iterdir()), self.store.list()["projects"], self.store.list()["problems"]), ([], [], []))
        (self.root / ".new-left").mkdir()   # what a killed process leaves: not a project, and not a problem to read about
        a, b = self.new(), self.new()
        self.assertEqual((b, self.store.list()["problems"]), (a + "-2", []))

    def test_none_good_enough_and_stopped_need_no_winner(self):
        for outcome in ("none_good_enough", "stopped"):
            pid = self.new(title=outcome)
            p = self.w(pid, "conclude", {"outcome": outcome, "reason": "no attempt met the goal", "learned": "what failed", "confirm": True})
            self.assertEqual((p["conclusion"]["outcome"], p["conclusion"]["winner"]), (outcome, None))

    def test_the_limits_refuse_clearly(self):
        pid = self.new()
        self.refused("too_long", self.w, pid, "add_attempt", attempt(change="x" * 2001))
        for i in range(pr.LIMITS["attempts"]):
            self.w(pid, "add_attempt", attempt(label=f"m{i}", change="c", expected="e"))
        self.refused("limit", self.w, pid, "add_attempt", attempt())

    def test_unknown_history_is_refused_not_guessed(self):
        pid = self.new()
        path = self.root / pid / "events.jsonl"
        first = json.loads(path.read_bytes().split(b"\n")[0])
        first["format"] = 2
        path.write_bytes(json.dumps(first, sort_keys=True, separators=(",", ":")).encode() + b"\n")
        c = self.store.read(pid)
        self.assertEqual(c["status"], "broken")
        self.assertIn("format", c["chain"]["error"]["message"])

    def test_text_a_user_typed_is_kept_as_typed_and_never_altered(self):
        t = '<img src=x onerror="alert(1)"> & "q" \'s\' \u2028 ü'
        p = self.store.create(make(title=t, problem=t), "operator")
        self.assertEqual((p["title"], p["problem"]), (t, t))
        self.assertTrue(p["id"].isascii() and "<" not in p["id"] and " " not in p["id"])


def _add_in_process(root: str, pid: str, n: int) -> None:
    pr.ProjectStore(Path(root)).write(pid, "add_attempt", attempt(label=f"p{n}"), "operator")


class Http(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        (self.root / "sensors").mkdir()
        (self.root / "units.json").write_text("{}")
        self.start(self.root / "state")

    def start(self, state):
        w = api.Workshop(self.root / "sensors", self.root / "units.json", state=state)
        w.project_clock = fixed_clock()
        self.server = WorkshopServer(0, w, token="example-token-bbbbbbbbbbbbbbbb")
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"

    def send(self, method, path, body=None, headers=None, client="operator"):
        h = {"Content-Type": "application/json", **({"X-Client": client} if client else {}), **(headers or {})}
        req = urllib.request.Request(self.base + "/api/v1" + path, data=None if body is None and method == "GET" else json.dumps(body).encode(), method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read()), r.headers
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read()), e.headers

    def post(self, path, body, **kw):
        return self.send("POST", path, body, **kw)[:2]

    def test_create_read_and_list(self):
        status, p = self.post("/projects", make())
        self.assertEqual(status, 201)
        pid = p["id"]
        s, got, h = self.send("GET", "/projects/" + pid)
        self.assertEqual((s, got["title"], got["goal_state"]), (200, "Get the duck past obstacles", "open"))
        self.assertEqual(h["Content-Type"], "application/json; charset=utf-8")
        s, lst, _ = self.send("GET", "/projects")
        self.assertEqual([x["id"] for x in lst["projects"]], [pid])
        self.assertIn("limits", lst)

    def test_a_row_has_its_goals_measure_and_its_robots_picture_when_this_machine_has_one(self):
        first = self.post("/projects", make())[1]
        row = self.send("GET", "/projects")[1]["projects"][0]
        self.assertEqual((row["goal_measure"], row["picture"]), (first["goal"]["measure"], None))
        self.server.workshop.robot_pictures = {row["robot"]: self.root / "robot.png"}
        self.assertEqual(self.send("GET", "/projects")[1]["projects"][0]["picture"], f"api/v1/robots/{row['robot']}/picture")

    def test_the_drives_of_a_room_say_which_the_observatory_has(self):
        pid = self.post("/projects", make())[1]["id"]
        run = "duck/ch26-s1/run-20261231-03000"
        by = [{"scene": "chairs-1", "passes": 1, "contacts": 0, "drives": [{"run": run + "0", "passed": True, "ended": "reached", "contacts": 0}, {"run": run + "1", "passed": False, "ended": "no_closer", "contacts": 0}]}]
        self.assertEqual(self.post(f"/projects/{pid}/scores", score("baseline", passes=1, scenes=1, runs_per_scene=2, contacts=0, by_scene=by))[0], 200)
        self.assertIs(self.send("GET", "/projects")[1]["score_drives"], True)
        s, got, _ = self.send("GET", f"/projects/{pid}/drives?set=v2&scene=chairs-1")
        self.assertEqual((s, got["runs"]), (200, {}))
        self.assertIn("no Observatory", got["why"])
        w, asked = self.server.workshop, []
        w.observatory = "http://observatory.test"
        w._observed = lambda path, shape: asked.append(path) or [{"key": run + "0"}, {"key": "duck/ch26-s1/run-20260101-000000"}]
        got = self.send("GET", f"/projects/{pid}/drives?set=v2&scene=chairs-1")[1]
        self.assertEqual((asked, sorted(got["runs"])), (["runs?robot=duck&scene=ch26-s1"], [run + "0", run + "1"]))
        self.assertTrue(got["runs"][run + "0"]["href"].startswith("http://observatory.test/web/three/#scene=ch26-s1&run=duck%2Fch26-s1"))
        self.assertIsNone(got["runs"][run + "1"])
        self.assertEqual(self.send("GET", f"/projects/{pid}/drives?set=v2&scene=none")[1]["runs"], {})
        self.assertEqual(self.send("GET", "/projects/no-such-2026-01-01/drives?set=v2&scene=x")[0], 404)

    def test_every_write_route(self):
        pid = self.post("/projects", make())[1]["id"]
        P = f"/projects/{pid}"
        self.assertEqual(self.post(P + "/attempts", attempt())[0], 201)
        self.assertEqual(self.post(P + "/refs", {"target": "a1", "ref": {"type": "job", "id": "j1"}})[0], 200)
        self.assertEqual(self.post(P + "/scores", score())[0], 200)
        self.assertEqual(self.post(P + "/outcome", {"attempt": "a1", "state": "done"})[0], 200)
        self.assertEqual(self.post(P + "/goal", {"problem": "p"})[0], 200)
        self.assertEqual(self.post(P + "/goal/lock", {"confirm": True})[0], 200)
        self.assertEqual(self.post(P + "/goal/amend", {"goal": goal(measure="m"), "reason": "r", "confirm": True})[0], 200)
        self.assertEqual(self.post(P + "/draft", {"outcome": "none_good_enough", "reason": "r", "learned": "l"})[0], 200)
        s, p = self.post(P + "/conclude", {"outcome": "winner", "winner": "a1", "reason": "r", "learned": "l", "confirm": True})
        self.assertEqual((s, p["status"]), (200, "concluded"))
        s, e = self.post(P + "/attempts", attempt())
        self.assertEqual((s, e["error"]["code"]), (409, "concluded"))
        self.assertEqual(self.post(P + "/nonsense", {})[0], 404)
        self.assertEqual(self.post(P, {})[0], 405)
        self.assertEqual(self.send("GET", P + "/attempts")[0], 404)

    def test_a_write_without_x_client_is_refused_and_a_read_needs_none(self):
        s, e = self.post("/projects", make(), client=None)
        self.assertEqual((s, e["error"]["code"]), (400, "client_required"))
        self.assertEqual(self.send("GET", "/projects", client=None)[0], 200)

    def test_a_missing_confirmation_is_428(self):
        pid = self.post("/projects", make())[1]["id"]
        for path, body in (("/goal/lock", {}), ("/goal/amend", {"goal": goal(), "reason": "r"}), ("/conclude", {"outcome": "stopped", "reason": "r", "learned": "l"})):
            s, e = self.post(f"/projects/{pid}{path}", body)
            self.assertEqual((s, e["error"]["code"]), (428, "confirmation_required"), path)

    def test_the_gates_are_the_workshops_own(self):
        pid = self.post("/projects", make())[1]["id"]
        body = json.dumps(attempt()).encode()
        for headers, code in (({"Origin": "http://evil.example"}, 403), ({"Host": "evil.example"}, 403), ({"X-Forwarded-Host": "lab.example.net"}, 401), ({"X-Forwarded-Host": "lab.example.net", "X-Workshop-Token": "wrong-token-wrong-token"}, 401),
                              ({"Content-Type": "text/plain"}, 415)):
            req = urllib.request.Request(f"{self.base}/api/v1/projects/{pid}/attempts", data=body, method="POST", headers={"Content-Type": "application/json", "X-Client": "operator", **headers})
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(req, timeout=10)
            self.assertEqual(cm.exception.code, code, headers)
        s, p, _ = self.send("POST", f"/projects/{pid}/attempts", attempt(), headers={"X-Forwarded-Host": "lab.example.net", "X-Workshop-Token": "example-token-bbbbbbbbbbbbbbbb"})
        self.assertEqual(s, 201)
        self.assertEqual(len(self.send("GET", "/projects/" + pid)[1]["attempts"]), 1)

    def test_two_x_client_headers_are_refused(self):
        c = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=10)
        c.putrequest("POST", "/api/v1/projects")
        for k, v in (("Content-Type", "application/json"), ("X-Client", "operator"), ("X-Client", "agent")):
            c.putheader(k, v)
        body = json.dumps(make()).encode()
        c.putheader("Content-Length", str(len(body)))
        c.endheaders(body)
        r = c.getresponse()
        self.assertEqual((r.status, json.loads(r.read())["error"]["code"]), (400, "bad_request"))
        c.close()

    def test_a_body_that_is_too_large_or_not_json_is_refused(self):
        req = urllib.request.Request(self.base + "/api/v1/projects", data=b"x" * ((1 << 20) + 1), method="POST", headers={"Content-Type": "application/json", "X-Client": "operator"})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(cm.exception.code, 413)
        req = urllib.request.Request(self.base + "/api/v1/projects", data=b"{nope", method="POST", headers={"Content-Type": "application/json", "X-Client": "operator"})
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(cm.exception.code, 400)

    def test_a_refusal_reaches_a_client_that_is_still_sending(self):
        """The refusal is sent before the body is read (CI run 533c74bb: the client met a broken pipe, not the 413). Here the client is always still sending when it is refused."""
        for headers, status, code in (({"X-Client": "operator"}, 413, "too_large"), ({"Origin": "http://elsewhere.example"}, 403, "bad_origin")):
            n = 4 << 20
            with socket.create_connection(("127.0.0.1", self.server.port), timeout=10) as c:
                head = {"Host": f"127.0.0.1:{self.server.port}", "Content-Type": "application/json", "Content-Length": str(n), **headers}
                c.sendall(("POST /api/v1/projects HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in head.items()) + "\r\n").encode())
                for _ in range(16):
                    time.sleep(0.02)
                    c.sendall(b"x" * (n // 16))
                r = http.client.HTTPResponse(c)
                r.begin()
                self.assertEqual((r.status, json.loads(r.read())["error"]["code"], r.getheader("Connection")), (status, code, "close"))

    def test_no_markup_is_injected_by_the_answers(self):
        t = '<img src=x onerror=alert(1)>'
        s, p = self.post("/projects", make(title=t, problem=f"<script>{t}</script>"))
        pid = p["id"]
        self.post(f"/projects/{pid}/attempts", attempt(label=t, change=t, expected=t))
        for path in ("/projects", "/projects/" + pid):
            s, body, h = self.send("GET", path)
            self.assertTrue(h["Content-Type"].startswith("application/json"), h["Content-Type"])
            raw = json.dumps(body, ensure_ascii=False)
            self.assertIn(t, raw)   # as typed, in a JSON string: the page writes it with textContent
        self.assertEqual(self.send("GET", "/projects/" + pid)[1]["attempts"][0]["label"], t)
        self.assertNotIn("<", pid)
        for bad in ("%3Cimg%3E", "..%2F..", "x" * 90):
            s, e, h = self.send("GET", "/projects/" + bad)
            self.assertEqual((s, e["error"]["code"]), (404, "not_found"))
            self.assertNotIn(b"<", json.dumps(e).encode() if "<" not in bad else b"")

    def test_a_broken_history_is_read_with_its_break_and_cannot_be_written(self):
        pid = self.post("/projects", make())[1]["id"]
        self.post(f"/projects/{pid}/attempts", attempt())
        self.post(f"/projects/{pid}/attempts", attempt(label="M2b"))
        f = self.root / "state" / "projects" / pid / "events.jsonl"
        f.write_bytes(f.read_bytes().replace(b"a speed floor", b"a speed ceiling"))
        s, p, _ = self.send("GET", "/projects/" + pid)
        self.assertEqual((s, p["chain"]["ok"], p["chain"]["error"]["event"]), (200, False, 3))
        s, e = self.post(f"/projects/{pid}/attempts", attempt())
        self.assertEqual((s, e["error"]["code"]), (409, "chain_broken"))

    def test_no_state_folder_is_503_everywhere(self):
        self.start(None)
        for method, path, body in (("GET", "/projects", None), ("GET", "/projects/x-2026-12-27", None), ("POST", "/projects", make()), ("POST", "/projects/x-2026-12-27/attempts", attempt())):
            s, e, _ = self.send(method, path, body)
            self.assertEqual((s, e["error"]["code"]), (503, "no_state_folder"), path)

    # ---- launching (RFC-0059 section 6, P3a) ----
    def with_trainers(self, **over):
        def trainer(name, kind, memory_gb):
            return installation.Trainer(name, kind, "none", memory_gb, owner="A Person", max_runtime="2h", host="secret-host.example.test", user="someone", key_file=Path("/k/private.key"))
        self.server.workshop._trainers = lambda: (trainer("laptop", "local", 16), trainer("friend", "manual", 64))
        pid = self.post("/projects", make())[1]["id"]
        self.post(f"/projects/{pid}/attempts", attempt())
        return f"/projects/{pid}"

    def launch(self, P, job, request_id=7, a="a1", **over):
        s, got = self.post(P + "/launch/check", {"attempt": a, "job": job})
        self.assertEqual(s, 200, got)
        return self.post(P + "/launch", {"attempt": a, "job": job, "request_id": request_id, "goal_sha256": got["goal_sha256"], "confirm": True, **over})

    def test_a_checked_job_is_the_labs_own_and_nothing_is_written(self):
        P = self.with_trainers()
        before = self.send("GET", P)[1]
        s, got = self.post(P + "/launch/check", {"attempt": "a1", "job": job()})
        self.assertEqual((s, got["job_id"]), (200, learning_job.job_id(job())))
        self.assertEqual((got["job"], got["trainer"]["kind"], got["locks_goal"], got["differences"]), (job(), "local", True, None))
        self.assertEqual(got["note"], f"project {before['id']}, attempt a1, goal sha256 {before['goal_sha256']}")
        self.assertTrue(got["unchecked"])
        self.assertEqual(self.send("GET", P)[1], before)

    def test_a_job_that_breaks_a_rule_is_refused_with_the_reason(self):
        P = self.with_trainers()
        big = {**job(), "requirements": {"accelerator": "cuda", "memory_gb": 500}}
        for j, word in ((big, "memory_over"), (big, "accelerator_missing"), ({**job(), "trainer": "nowhere"}, "unknown_trainer"), ({"job": 1}, "job.json"), ({**job(), "out_dir": "../x"}, "out_dir"),
                        ({**job(), "seed": "one"}, "seed")):
            for step, more in (("check", {}), ("", {"request_id": 1, "goal_sha256": SHA, "confirm": True})):
                s, e = self.post(P + "/launch" + ("/check" if step else ""), {"attempt": "a1", "job": j, **more})
                self.assertEqual((s, e["error"]["code"]), (422, "job_refused"), e)
                self.assertIn(word, e["error"]["message"])
        self.assertEqual(self.post(P + "/launch/check", {"attempt": "a1", "job": "x"})[0], 400)
        self.assertEqual(self.post(P + "/launch/check", {"attempt": "a9", "job": job()})[1]["error"]["code"], "no_such_attempt")
        self.assertEqual(self.post(P + "/launch/check", {"attempt": "project", "job": job()})[0], 404)

    def test_the_first_launch_keeps_the_request_and_locks_the_goal(self):
        P = self.with_trainers()
        s, p = self.launch(P, job())
        self.assertEqual(s, 200, p)
        [x] = p["attempts"][0]["launches"]
        self.assertEqual((x["request_id"], x["job_id"], x["trainer"], x["trainer_kind"], x["goal_sha256"]), (7, learning_job.job_id(job()), "laptop", "local", p["goal_sha256"]))
        self.assertEqual((p["goal_state"], p["lock"]["launch"], p["lock"]["goal_sha256"]), ("locked", "a1", p["goal_sha256"]))
        self.assertEqual(self.post(P + "/goal", {"problem": "p"})[1]["error"]["code"], "goal_locked")
        lock = p["lock"]
        s, p = self.launch(P, {**job(), "attempt": 2}, 8)
        self.assertEqual((s, len(p["attempts"][0]["launches"]), p["lock"]), (200, 2, lock))

    def test_a_launch_names_the_goal_in_force_is_confirmed_and_is_kept_once(self):
        P = self.with_trainers()
        self.assertEqual(self.launch(P, job(), confirm=False)[1]["error"]["code"], "confirmation_required")
        self.assertEqual(self.launch(P, job(), goal_sha256=SHA)[1]["error"]["code"], "goal_changed")
        self.assertIsNone(self.send("GET", P)[1]["lock"])
        self.assertEqual(self.launch(P, job(), request_id=0)[0], 400)
        self.assertEqual(self.launch(P, job(), job_id=SHA)[0], 400)      # the job's id is never the page's to say
        self.assertEqual(self.launch(P, job())[0], 200)
        goal = self.send("GET", P)[1]["goal_sha256"]
        self.assertEqual(self.post(P + "/launch", {"attempt": "a1", "job": job(), "request_id": 9, "goal_sha256": goal, "confirm": True})[1]["error"]["code"], "already_launched")
        self.assertEqual(self.post(P + "/launch/check", {"attempt": "a1", "job": job()})[1]["error"]["code"], "already_launched")      # said before anything is recorded
        self.assertEqual(self.post(P + "/launch", {"attempt": "a1", "job": job()}, client=None)[0], 400)

    def test_an_attempt_that_ended_or_a_project_that_did_takes_no_launch(self):
        P = self.with_trainers()
        self.post(P + "/outcome", {"attempt": "a1", "state": "failed", "reason": "r"})
        self.assertEqual(self.post(P + "/launch/check", {"attempt": "a1", "job": job()})[1]["error"]["code"], "attempt_ended")
        self.post(P + "/attempts", attempt())
        self.assertEqual(self.post(P + "/launch/check", {"attempt": "a2", "job": job()})[0], 200)
        self.post(P + "/conclude", {"outcome": "stopped", "reason": "r", "learned": "l", "confirm": True})
        self.assertEqual(self.post(P + "/launch/check", {"attempt": "a2", "job": job()})[1]["error"]["code"], "concluded")

    def test_every_difference_from_the_parents_job_is_listed_and_counted(self):
        P = self.with_trainers()
        now = {**job(), "seed": 2, "trainer": "friend", "recipe": {**job()["recipe"], "args": {"template": {"seed": "--seed"}, "extra": ["--steps", "500"]}}}
        s, got = self.post(P + "/launch/check", {"attempt": "a1", "job": now, "parent_job": job()})
        self.assertEqual(s, 200, got)
        self.assertEqual({d["part"]: (d["was"], d["now"], d["learns"]) for d in got["differences"]},
                         {"args": ("--seed <seed> --steps 300", "--seed <seed> --steps 500", True), "seed": ("1", "2", True), "trainer": ("laptop", "friend", False)})
        self.assertEqual((got["changes"], got["trainer"]["kind"]), (2, "manual"))
        same = self.post(P + "/launch/check", {"attempt": "a1", "job": job(), "parent_job": job()})[1]
        self.assertEqual((same["differences"], same["changes"]), ([], 0))
        self.assertEqual(self.post(P + "/launch/check", {"attempt": "a1", "job": job(), "parent_job": {"job": 1}})[0], 422)
        self.assertEqual(self.launch(P, now, parent_job=job())[1]["attempts"][0]["launches"][0]["changed"], ["args", "seed", "trainer"])

    def test_the_machines_are_named_without_how_to_reach_them(self):
        self.assertEqual(self.send("GET", "/trainers")[1], {"trainers": []})
        self.with_trainers()
        s, got, _ = self.send("GET", "/trainers")
        self.assertEqual(got["trainers"][0], {"name": "laptop", "kind": "local", "accelerator": "none", "memory_gb": 16, "max_runtime": "2h"})
        for word in ("secret-host", "someone", "private.key", "A Person"):
            self.assertNotIn(word, json.dumps(got))
        self.assertEqual(self.post("/trainers", {})[0], 405)

        def broken():
            raise installation.InstallationError("/home/x/inst.json: trainers[0].host must be a host name, not 'secret-host'")
        self.server.workshop._trainers = broken
        with self.assertLogs("outpost_workshop", "WARNING") as logged:
            refused = self.send("GET", "/trainers")[1]["error"]
        self.assertEqual(refused["code"], "installation_unreadable")
        self.assertNotIn("secret-host", refused["message"])      # the file's own words are the log's, not a page's
        self.assertNotIn("inst.json", refused["message"])
        self.assertIn("secret-host", logged.output[0])

    def test_every_page_runs_only_the_scripts_it_was_written_with(self):
        for path in ("/", "/sensors", "/sensors/x", "/drivers", "/discover", "/learn", "/projects", "/projects/some-project-2026-12-27", "/units/x"):
            with urllib.request.urlopen(self.base + path, timeout=10) as r:
                policy, html = r.headers["Content-Security-Policy"], r.read().decode()
            rules = {x.split()[0]: x.split()[1:] for x in policy.split(";")}
            self.assertNotIn("'unsafe-inline'", rules["script-src"], path)
            self.assertEqual("'unsafe-eval'" in rules["script-src"], path.startswith("/units/"), path)
            inline = re.findall(r"<script(?: type=\"importmap\")?>(.*?)</script>", html, re.S)
            self.assertEqual(sorted(x for x in rules["script-src"] if x.startswith("'sha256-")), sorted(f"'sha256-{base64.b64encode(hashlib.sha256(x.encode()).digest()).decode()}'" for x in inline), path)
            self.assertIsNone(re.search(r"\son[a-z]+=", html), path)
            self.assertEqual((rules["object-src"], rules["base-uri"], rules["frame-ancestors"]), (["'none'"], ["'self'"], ["'self'"]))

    def test_the_pages_are_served(self):
        for path in ("/projects", "/projects/some-project-2026-12-27"):
            with urllib.request.urlopen(self.base + path, timeout=10) as r:
                self.assertEqual(r.status, 200)
                self.assertIn(b"<main", r.read())


if __name__ == "__main__":
    unittest.main()

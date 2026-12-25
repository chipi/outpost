import copy
import unittest

from outpost_modelgate import REASONS, check_answer, validate_request
from outpost_modelgate.contract import PROVISIONAL_SEGMENTS

import fakes


class RequestTests(unittest.TestCase):
    def test_vision_and_planning_requests_pass_and_get_defaults(self):
        r, why = validate_request({**fakes.vision(), "query": {"labels": ["cube"]}})
        self.assertIsNone(why)
        self.assertEqual(r["query"]["max_items"], 10)
        self.assertEqual(r["mode"], "live")
        r, why = validate_request(fakes.planning())
        self.assertIsNone(why)
        self.assertEqual(r["constraints"]["max_steps"], 8)

    def test_the_seven_reasons_are_the_closed_list(self):
        self.assertEqual(REASONS, ("timeout", "over_budget", "parse_failure", "cache_miss", "refused", "unavailable",
                                   "goal_ended"))

    def test_every_malformed_request_is_named(self):
        def edit(f, base=None):
            r = copy.deepcopy(base or fakes.vision())
            f(r)
            return r
        cases = {
            "contract_version": edit(lambda r: r.update(contract_version=2)),
            "segment": edit(lambda r: r.update(segment="vision.nope")),
            "unknown field": edit(lambda r: r.update(extra=1)),
            "no frame": edit(lambda r: r.pop("frame")),
            "frame id": edit(lambda r: r["frame"].update(id="")),
            "width": edit(lambda r: r["frame"].update(width=0)),
            "encoding": edit(lambda r: r["frame"].update(encoding="gif")),
            "origin": edit(lambda r: r["frame"].update(origin="lab")),
            "captured_at_ns": edit(lambda r: r["frame"].update(captured_at_ns=1.5)),
            "people_checked type": edit(lambda r: r["frame"].update(people_checked="yes")),
            "no labels": edit(lambda r: r["query"].update(labels=[])),
            "star with another": edit(lambda r: r["query"].update(labels=["*", "cube"])),
            "max_items": edit(lambda r: r["query"].update(max_items=51)),
            "mode": edit(lambda r: r.update(mode="dry")),
            "verb": edit(lambda r: r["task"].update(verb="push"), fakes.planning()),
            "no camera": edit(lambda r: r["constraints"].pop("camera"), fakes.planning()),
            "mount": edit(lambda r: r["constraints"]["camera"]["mount"].pop("qz"), fakes.planning()),
            "max_steps": edit(lambda r: r["constraints"].update(max_steps=0), fakes.planning()),
        }
        for name, req in cases.items():
            with self.subTest(name):
                self.assertIsNotNone(validate_request(req)[1])

    def test_provisional_segments_are_not_yet_defined(self):
        for seg in PROVISIONAL_SEGMENTS:
            with self.subTest(seg):
                req = fakes.vision()
                req["segment"] = seg
                self.assertIn("provisional and not yet defined", validate_request(req)[1])


class ReaderTests(unittest.TestCase):
    CALL = {"contract_version": 1, "mode": "live", "status": "answer", "reason": None, "request_sha256": "a" * 64,
            "image_sha256": "b" * 64, "latency_ms": 5, "tokens_in": None, "tokens_out": None, "started_at_ns": 1}

    def answer(self):
        return {"contract_version": 1, "status": "answer", "segment": "vision.point", "frame_id": "f",
                "captured_at_ns": 1, "model": "lite", "call": dict(self.CALL),
                "items": [{"label": "cube", "x": 1.5, "y": 2, "confidence": None}]}

    def test_a_good_answer_passes_and_another_version_or_reason_is_refused(self):
        self.assertIsNone(check_answer(self.answer()))
        a = self.answer()
        a["contract_version"] = 2
        self.assertIsNotNone(check_answer(a))
        no = {"contract_version": 1, "status": "no_answer", "segment": "vision.point", "reason": "slow", "detail": "x",
              "frame_id": None, "captured_at_ns": None,
              "call": {**self.CALL, "status": "no_answer", "reason": "slow"}}
        self.assertIsNotNone(check_answer(no))
        no["reason"] = no["call"]["reason"] = "timeout"
        self.assertIsNone(check_answer(no))


if __name__ == "__main__":
    unittest.main()

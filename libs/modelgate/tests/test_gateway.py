import hashlib
import json
import unittest

from outpost_modelgate import Gateway, check_answer, record_request_sha256
from outpost_modelgate.contract import RECORD_KEYS, SUMMARY_KEYS

import fakes
from fakes import KEY, FakeProvider, chat, reply

POINTS = '[{"label": "cube", "point": [412.5, 233], "confidence": 0.9}]'


class Base(unittest.TestCase):
    def serve(self, fn, **reg):
        p = FakeProvider(fn)
        self.addCleanup(p.close)
        return p, Gateway(fakes.registry(p.url, **reg))

    def check(self, doc, rec):
        self.assertIsNone(check_answer(doc))
        self.assertEqual(set(rec), set(RECORD_KEYS))
        self.assertEqual(set(doc["call"]), set(SUMMARY_KEYS))
        self.assertEqual(rec["request_sha256"], doc["call"]["request_sha256"])
        self.assertNotIn("call", rec["answer"])
        if rec["provider_model_id"] and rec["image_sha256"]:
            self.assertEqual(record_request_sha256(rec), rec["request_sha256"])
        self.assertNotIn(KEY, json.dumps(rec))


class AnswerTests(Base):
    def test_vision_point_answer(self):
        p, gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        doc, rec = gw.call(fakes.vision(), key=KEY)
        self.check(doc, rec)
        self.assertEqual(doc["status"], "answer")
        self.assertEqual(doc["items"], [{"label": "cube", "x": 412.5, "y": 233, "confidence": 0.9}])
        self.assertEqual((doc["frame_id"], doc["captured_at_ns"]), ("cam0-000123", 1798199998000000000))
        c = doc["call"]
        self.assertEqual((c["mode"], c["reason"], c["tokens_in"], c["tokens_out"]), ("live", None, 1500, 300))
        self.assertEqual(c["image_sha256"], hashlib.sha256(fakes.JPEG).hexdigest())
        self.assertEqual(rec["answer"], {k: v for k, v in doc.items() if k != "call"})
        self.assertEqual(rec["response_raw"], json.dumps(chat(POINTS)))
        path, headers, body = p.requests[0]
        self.assertEqual(path, "/chat/completions")
        self.assertEqual(headers["Authorization"], f"Bearer {KEY}")
        self.assertEqual(body["model"], "robot-vlm")
        self.assertEqual(body["messages"][0]["content"][1]["image_url"]["url"][:22], "data:image/jpeg;base64")

    def test_vision_detect_and_max_items_and_star(self):
        text = json.dumps([{"label": f"o{i}", "box": [1, 2, 30, 40]} for i in range(5)])
        p, gw = self.serve(lambda *a: reply(payload=chat(text)))
        req = fakes.vision("vision.detect", labels=["*"])
        req["query"]["max_items"] = 3
        doc, rec = gw.call(req, key=KEY)
        self.check(doc, rec)
        self.assertEqual(len(doc["items"]), 3)
        self.assertEqual(doc["items"][0]["box"], {"x0": 1, "y0": 2, "x1": 30, "y1": 40})
        prompt = p.requests[0][2]["messages"][0]["content"][0]["text"]
        self.assertIn("Find every distinct object", prompt)

    def test_an_empty_list_is_an_answer_not_a_no_answer(self):
        _, gw = self.serve(lambda *a: reply(payload=chat("[]")))
        doc, rec = gw.call(fakes.vision(), key=KEY)
        self.check(doc, rec)
        self.assertEqual((doc["status"], doc["items"]), ("answer", []))

    def test_planning_answer(self):
        steps = {"steps": [{"verb": "move_to", "pose": {"x": 0.21, "y": 0.05, "z": 0.12, "qw": 1, "qx": 0, "qy": 0, "qz": 0}},
                           {"verb": "grip_close"}]}
        _, gw = self.serve(lambda *a: reply(payload=chat("```json\n" + json.dumps(steps) + "\n```")))
        doc, rec = gw.call(fakes.planning(), key=KEY)
        self.check(doc, rec)
        self.assertEqual(doc["proposal"]["checked"], False)
        self.assertEqual(doc["proposal"]["pose_frame"], "base")
        self.assertEqual(doc["proposal"]["steps"][1], {"verb": "grip_close"})
        self.assertEqual(rec["request"].keys(), {"task", "constraints", "frame"})

    def test_the_record_holds_no_frame_data(self):
        _, gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        req = fakes.vision()
        _, rec = gw.call(req, key=KEY)
        self.assertNotIn(req["frame"]["data"], json.dumps(rec))
        self.assertEqual(rec["request"], {"query": {"labels": ["cube"], "max_items": 10}, "frame": {"width": 640, "height": 480}})


class FailureTests(Base):
    def reason(self, gw, req=None, key=KEY):
        doc, rec = gw.call(req or fakes.vision(), key=key)
        self.check(doc, rec)
        self.assertEqual((doc["status"], doc["call"]["status"], doc["call"]["reason"]), ("no_answer", "no_answer", doc["reason"]))
        self.assertEqual(rec["answer"]["reason"], doc["reason"])
        return doc, rec

    def test_timeout(self):
        _, gw = self.serve(lambda *a: reply(payload=chat(POINTS), delay=1.5), timeout_s={"vision": 0.3})
        doc, rec = self.reason(gw)
        self.assertEqual(doc["reason"], "timeout")
        self.assertIn("0.3 s", doc["detail"])

    def test_over_budget(self):
        body = {"error": {"message": "ExceededBudget: Key=sk-x over budget. Current spend: 5.1; Max budget: 5.0",
                          "type": "budget_exceeded", "param": None, "code": "400"}}
        _, gw = self.serve(lambda *a: reply(400, body))
        doc, _ = self.reason(gw)
        self.assertEqual(doc["reason"], "over_budget")

    def test_other_400_is_unavailable_not_over_budget(self):
        _, gw = self.serve(lambda *a: reply(400, {"error": {"message": "bad request", "type": "invalid_request"}}))
        self.assertEqual(self.reason(gw)[0]["reason"], "unavailable")

    def test_parse_failure_keeps_what_the_model_said(self):
        _, gw = self.serve(lambda *a: reply(payload=chat("I see a cube on the left.")))
        doc, rec = self.reason(gw)
        self.assertEqual(doc["reason"], "parse_failure")
        self.assertIn("I see a cube", rec["response_raw"])

    def test_every_unparseable_shape_is_a_parse_failure(self):
        for name, payload in {"not a completion": {"foo": 1}, "no coords": chat('[{"label": "cube"}]'),
                              "outside the frame": chat('[{"label": "cube", "point": [9999, 1]}]'),
                              "not a list": chat('{"cube": 1}'), "bad box": chat(
                                  '[{"label": "c", "box": [9, 1, 2, 5]}]')}.items():
            with self.subTest(name):
                _, gw = self.serve(lambda *a, pl=payload: reply(payload=pl))
                req = fakes.vision("vision.detect" if name == "bad box" else "vision.point")
                self.assertEqual(self.reason(gw, req)[0]["reason"], "parse_failure")

    def test_planning_parse_failures(self):
        q2 = {"x": 0, "y": 0, "z": 0, "qw": 2, "qx": 0, "qy": 0, "qz": 0}
        for name, text in {"not unit": json.dumps({"steps": [{"verb": "move_to", "pose": q2}]}),
                           "verb": json.dumps({"steps": [{"verb": "throw"}]}),
                           "too many": json.dumps({"steps": [{"verb": "grip_open"}] * 9}),
                           "none": json.dumps({"steps": []}),
                           "no pose": json.dumps({"steps": [{"verb": "move_to"}]})}.items():
            with self.subTest(name):
                _, gw = self.serve(lambda *a, t=text: reply(payload=chat(t)))
                self.assertEqual(self.reason(gw, fakes.planning())[0]["reason"], "parse_failure")

    def test_cache_miss_in_replay_with_no_cache(self):
        p, gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        doc, rec = self.reason(gw, fakes.vision(mode="replay"), key=None)
        self.assertEqual((doc["reason"], doc["call"]["mode"]), ("cache_miss", "replay"))
        self.assertEqual(p.requests, [])

    def test_unavailable_for_each_status_and_a_dead_port_and_a_provider_refusal(self):
        for status in (401, 403, 404, 429, 500, 502, 503):
            with self.subTest(status):
                _, gw = self.serve(lambda *a, s=status: reply(s, {"error": {"message": "nope"}}))
                doc, _ = self.reason(gw)
                self.assertEqual(doc["reason"], "unavailable")
                self.assertIn(f"HTTP {status}", doc["detail"])
        p, gw = self.serve(lambda *a: reply())
        p.close()
        self.assertEqual(self.reason(gw)[0]["reason"], "unavailable")
        _, gw = self.serve(lambda *a: reply(payload=chat("", finish="content_filter")))
        self.assertEqual(self.reason(gw)[0]["reason"], "unavailable")

    def test_a_redirect_is_not_followed_and_the_key_goes_nowhere_else(self):
        other, _ = self.serve(lambda *a: reply(payload=chat(POINTS)))
        _, gw = self.serve(lambda *a: reply(302, b"", {"Location": other.url + "/chat/completions"}))
        self.assertEqual(self.reason(gw)[0]["reason"], "unavailable")
        self.assertEqual(other.requests, [])

    def test_goal_ended(self):
        p, gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        doc, rec = gw.goal_ended(fakes.vision(), started_at_ns=1_800_000_000_000_000_000)
        self.check(doc, rec)
        self.assertEqual((doc["reason"], doc["call"]["started_at_ns"]), ("goal_ended", 1_800_000_000_000_000_000))
        self.assertEqual(p.requests, [])


class RefusalTests(Base):
    def refused(self, gw, req, key=KEY, expect=None):
        doc, rec = gw.call(req, key=key)
        self.check(doc, rec)
        self.assertEqual(doc["reason"], "refused", doc)
        if expect:
            self.assertIn(expect, doc["detail"])
        return doc

    def test_every_refusal_sends_nothing(self):
        p, gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        cases = [
            ("too wide", fakes.vision(width=2048, height=480), "2048 px on its longest side; the limit for lite is 1024"),
            ("too tall", fakes.vision(width=100, height=1025), "1025 px"),
            ("recorded unchecked", fakes.vision(origin="recorded"), "people_checked: true"),
            ("real unchecked", fakes.vision(origin="real"), "people_checked: true"),
            ("real false", fakes.vision(origin="real", people_checked=False), "people_checked: true"),
            ("world frame", fakes.planning(pose_frame="world"), "pose_frame"),
            ("provisional", {**fakes.vision(), "segment": "vision.describe"}, "provisional"),
            ("language.goals", {**fakes.vision(), "segment": "language.goals"}, "not yet defined"),
            ("unknown model", fakes.vision(model="nope"), "not in the registry"),
            ("bad base64", fakes.vision(data=b"x") | {}, None),
            ("not an object", "hello", "must be an object"),
        ]
        cases[9][1]["frame"]["data"] = "***"
        for name, req, expect in cases:
            with self.subTest(name):
                self.refused(gw, req, expect=expect)
        self.assertEqual(p.requests, [])

    def test_checked_recorded_and_real_frames_and_a_sim_frame_pass(self):
        _, gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        for origin, extra in (("sim", {}), ("recorded", {"people_checked": True}), ("real", {"people_checked": True})):
            with self.subTest(origin):
                self.assertEqual(gw.call(fakes.vision(origin=origin, **extra), key=KEY)[0]["status"], "answer")

    def test_bytes_over_the_limit_are_refused_and_never_resized(self):
        _, gw = self.serve(lambda *a: reply(payload=chat(POINTS)), max_bytes=10)
        self.refused(gw, fakes.vision(), expect="bytes")

    def test_a_live_call_needs_a_key_a_header_can_carry(self):
        p, gw = self.serve(lambda *a: reply(payload=chat(POINTS)))
        for key in (None, "", "a\r\nX-Evil: 1", "café"):
            with self.subTest(repr(key)):
                self.refused(gw, fakes.vision(), key=key)
        self.assertEqual(p.requests, [])

    def test_a_refusal_has_a_hash_even_for_a_malformed_request(self):
        _, gw = self.serve(lambda *a: reply())
        doc = self.refused(gw, {"contract_version": 1, "segment": "vision.point"})
        self.assertEqual(len(doc["call"]["request_sha256"]), 64)
        self.assertEqual((doc["frame_id"], doc["captured_at_ns"]), (None, None))
        doc = self.refused(gw, fakes.vision(width=5000))
        self.assertEqual((doc["frame_id"], doc["captured_at_ns"]), ("cam0-000123", 1798199998000000000))


if __name__ == "__main__":
    unittest.main()

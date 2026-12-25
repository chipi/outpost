"""The vision parser's tolerance (parser openai-compat-3): the shapes the two models really answered in on 2026-12-25 (T1 of
ARM-GEMINI-EXPERIMENT.md), which openai-compat-2 refused as parse_failure, read as the list they mean; anything else is still refused.

tests/real_failures.json holds the ten model texts of that run's ten parse failures, as recorded in its calls.jsonl: 7 bare
objects and 1 comma-separated list from Qwen3-VL's detect calls, 1 bare object from its point call, 1 {"objects": [...]} from
ER 2's point call. All ten are read now."""

import json
import pathlib
import unittest

from outpost_modelgate import Gateway

import fakes
from fakes import KEY, FakeProvider, chat, reply

REAL = json.loads((pathlib.Path(__file__).parent / "real_failures.json").read_text())
COORDS = {"robot-er2": "yx1000", "robot-vlm": "xy1000"}


class ToleranceTests(unittest.TestCase):
    def read(self, text, segment="vision.detect", coords="xy1000"):
        p = FakeProvider(lambda *a: reply(payload=chat(text)))
        self.addCleanup(p.close)
        return Gateway(fakes.registry(p.url, coords=coords)).call(fakes.vision(segment), key=KEY)

    def test_the_ten_real_failures_are_now_answers(self):
        self.assertEqual(len(REAL), 10)
        kinds = {"bare": 0, "comma": 0, "wrapped": 0}
        for i, f in enumerate(REAL):
            with self.subTest(i):
                doc, rec = self.read(f["text"], f["segment"], COORDS[f["model"]])
                self.assertEqual(doc["status"], "answer", f["detail_then"])
                self.assertEqual(rec["parser_version"], "openai-compat-3")
                self.assertGreaterEqual(len(doc["items"]), 1)
                s = f["text"].strip()
                kinds["wrapped" if "objects" in s else "comma" if "}, {" in s else "bare"] += 1
        self.assertEqual(kinds, {"bare": 8, "comma": 1, "wrapped": 1})

    def test_the_comma_separated_real_answer_gives_both_objects_in_pixels(self):
        f = next(r for r in REAL if "}, {" in r["text"])
        doc, _ = self.read(f["text"], f["segment"], COORDS[f["model"]])
        self.assertEqual(len(doc["items"]), 2)
        self.assertAlmostEqual(doc["items"][0]["box"]["x0"], 474 * 640 / 1000)

    def test_shapes(self):
        one = '{"label": "cube", "point": [500, 500]}'
        cases = {"list": (f"[{one}]", 1), "items": (f'{{"items": [{one}]}}', 1), "single-list dict": (f'{{"detections": [{one}, {one}]}}', 2),
                 "bare": (one, 1), "fenced bare": (f"```json\n{one}\n```", 1), "commas": (f"{one}, {one}", 2), "empty list": ("[]", 0),
                 "empty wrapped": ('{"objects": []}', 0)}
        for name, (text, n) in cases.items():
            with self.subTest(name):
                doc, _ = self.read(text, "vision.point")
                self.assertEqual((doc["status"], len(doc["items"])), ("answer", n))

    def test_anything_else_is_still_a_parse_failure(self):
        one = '{"label": "cube", "point": [500, 500]}'
        for name, text in {"prose": "I see a cube.", "dict of two lists": f'{{"a": [{one}], "b": [{one}]}}',
                           "dict with a list and a field": f'{{"objects": [{one}], "note": "x"}}', "dict without a label": '{"cube": 1}',
                           "commas of non-objects": "1, 2", "an object then prose": f"{one}, and another", "empty": ""}.items():
            with self.subTest(name):
                doc, _ = self.read(text, "vision.point")
                self.assertEqual((doc["status"], doc["reason"]), ("no_answer", "parse_failure"))

    def test_a_tolerated_shape_still_needs_valid_items(self):
        doc, _ = self.read('{"label": "cube", "point": [9999, 1]}', "vision.point")
        self.assertEqual(doc["reason"], "parse_failure")


if __name__ == "__main__":
    unittest.main()

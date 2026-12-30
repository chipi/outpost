"""The `recognition` lesson: how a model names a thing, how many pixels a thing gets, and how to know whether it is right. Standard library only."""
import json
import math
import unittest
from pathlib import Path

from outpost_workshop import lesson as L
from test_lesson_api import Served

REPO = Path(__file__).resolve().parents[3]
SENSORS, LESSONS = REPO / "sensors", REPO / "lessons"
F = 640 / (2 * math.tan(math.radians(69) / 2))


class RecognitionLesson(Served):
    def value(self, body, name):
        return body["values"][name]["value"]

    def test_it_is_clean_and_stands_after_detections(self):
        self.assertEqual([str(p) for p in L.lint(LESSONS, SENSORS, REPO / "robots") if p.lesson == "recognition"], [])
        order = json.loads((LESSONS / "order.json").read_text())["order"]
        self.assertEqual(order.index("recognition"), order.index("detections") + 1)

    def test_its_numbers_follow_from_the_cameras_own_width_of_view(self):
        for sensor in ("oak", "d435"):
            status, body = self.j(f"/api/v1/lessons/recognition?sensor={sensor}")
            self.assertEqual(status, 200)
            for name, want in (("m1", F * .1), ("m4", F * .1 / 4), ("Z_small", F * .1 / 32), ("left", 6.25), ("lucky", 72.9), ("up30", 10), ("up300", 1), ("both", 1)):
                self.assertAlmostEqual(self.value(body, name), want, places=6, msg=f"{sensor} {name}")

    def test_it_gives_no_models_score(self):
        text = "".join(p.read_text() for p in (LESSONS / "recognition").glob("*.md")).lower()
        for word in ("gemma", "gemini", "robot-er", "best model", "free model"):
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()

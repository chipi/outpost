"""The camera socket's check (runfile.cameracontract, seam 7): a conforming face passes, and each violation is named.
Run: cd libs/runfile && uv run --frozen python tests/test_cameracontract.py"""

import copy
import unittest

from runfile import cameracontract as cc
from runfile import navcontract

DET = {"kind": "chair", "x": 1.0, "y": 0.2, "radius": 0.3, "z0": 0.0, "z1": 0.9, "range_m": 1.02, "confidence": 0.8, "source": "camera model sha256:" + "a" * 64}
GOOD = {
    "hello": {"name": "x", "version": 1, "contract": cc.CAMERA_CONTRACT},
    "camera.info": {"hfov_deg": 60.0, "range_m": 3, "period_s": 0.5},
    "camera.detect": {"wall_ns": 1, "detections": [DET]},
}


def face(**changes):
    answers = copy.deepcopy(GOOD)
    answers.update(copy.deepcopy(changes))
    return lambda method, params: answers[method]


def detect_with(**changes):
    return face(**{"camera.detect": {"wall_ns": 1, "detections": [{**DET, **changes}]}})


class TestCheckFace(unittest.TestCase):
    def test_one_definition(self):
        self.assertIs(navcontract.CAMERA_CONTRACT, cc.CAMERA_CONTRACT)
        self.assertEqual(cc.CAMERA_CONTRACT, 1)

    def test_conforming(self):
        self.assertEqual(cc.check_face(face()), [])
        self.assertEqual(cc.check_face(face(**{"camera.detect": {"wall_ns": 5, "detections": []}})), [])

    def test_each_violation_is_named(self):
        cases = {
            "hello: contract": face(hello={"name": "x", "contract": cc.CAMERA_CONTRACT + 1}),
            "hello: name": face(hello={"name": 3, "contract": cc.CAMERA_CONTRACT}),
            "camera.info: keys": face(**{"camera.info": {"hfov_deg": 60, "range_m": 3}}),
            "camera.info: keys are ['hfov_deg', 'period_s', 'range_m', 'x']": face(**{"camera.info": {"hfov_deg": 60, "range_m": 3, "period_s": 1, "x": 1}}),
            "camera.info: hfov_deg is 0": face(**{"camera.info": {"hfov_deg": 0, "range_m": 3, "period_s": 1}}),
            "camera.info: range_m is True": face(**{"camera.info": {"hfov_deg": 60, "range_m": True, "period_s": 1}}),
            "camera.info: period_s is '1'": face(**{"camera.info": {"hfov_deg": 60, "range_m": 3, "period_s": "1"}}),
            "camera.detect: keys": face(**{"camera.detect": {"detections": []}}),
            "wall_ns is 1.5": face(**{"camera.detect": {"wall_ns": 1.5, "detections": []}}),
            "wall_ns is True": face(**{"camera.detect": {"wall_ns": True, "detections": []}}),
            "detections is None": face(**{"camera.detect": {"wall_ns": 1, "detections": None}}),
            "detections[0] is 4": face(**{"camera.detect": {"wall_ns": 1, "detections": [4]}}),
            "detections[0]: keys": face(**{"camera.detect": {"wall_ns": 1, "detections": [{k: v for k, v in DET.items() if k != "z1"}]}}),
            "kind is ''": detect_with(kind=""),
            "source is None": detect_with(source=None),
            "x is True": detect_with(x=True),
            "radius is 'big'": detect_with(radius="big"),
            "confidence 1.5": detect_with(confidence=1.5),
            "confidence -0.1": detect_with(confidence=-0.1),
            "radius -1 is below 0": detect_with(radius=-1),
            "range_m -1 is below 0": detect_with(range_m=-1),
            "z0 2 is above z1": detect_with(z0=2),
        }
        for needle, f in cases.items():
            with self.subTest(needle):
                problems = cc.check_face(f)
                self.assertTrue(any(needle in p for p in problems), f"{needle!r} not in {problems}")

    def test_a_raising_call_is_a_problem(self):
        def call(method, params):
            raise OSError("socket closed")
        problems = cc.check_face(call)
        self.assertEqual(len(problems), 3)
        self.assertIn("raised OSError: socket closed", problems[0])

    def test_a_conforming_answer_names_no_problem_for_zero_edges(self):
        self.assertEqual(cc.check_face(detect_with(radius=0, confidence=0, z0=0.5, z1=0.5, range_m=0)), [])


if __name__ == "__main__":
    unittest.main()

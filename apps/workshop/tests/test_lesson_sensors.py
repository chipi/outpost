"""RFC-0049 step L-6: one lesson over several sensors. A fact input may name another fact for a sensor (`keys`), an input may apply to some sensors only
(`sensors`), and a level may hold a block for some sensors only (`<!-- only: oak -->` ... `<!-- end -->`)."""
import copy
import unittest

from pathlib import Path

from outpost_workshop import lesson as L
from test_lessons import Tree

REPO = Path(__file__).resolve().parents[3]
LESSONS, SENSORS = REPO / "lessons", REPO / "sensors"
FACT = {"from": "fact", "key": "range_max_cm", "unit": "cm"}


class Shape(Tree, unittest.TestCase):
    def load(self, fn):
        self.write(self.mutated(fn))
        return L.load_lesson(self.root / "lessons" / "echo")

    def test_a_fact_input_may_give_another_fact_for_a_sensor(self):
        doc = self.load(lambda d: d["inputs"].update(range_max={**FACT, "keys": {"oak": "min_z_m"}}))
        self.assertEqual(doc["inputs"]["range_max"]["keys"], {"oak": "min_z_m"})

    def test_keys_must_map_sensor_ids_to_fact_names_and_belong_to_a_fact(self):
        for bad in ({**FACT, "keys": ["oak"]}, {**FACT, "keys": {"oak": 3}}, {**FACT, "keys": {"Not An Id": "x"}},
                    {"from": "assumed", "value": 1, "unit": "1", "why": "w", "keys": {"oak": "x"}}):
            with self.subTest(bad), self.assertRaises(L.LessonError):
                self.load(lambda d: d["inputs"].update(k=bad))

    def test_an_input_may_apply_to_some_sensors_only(self):
        doc = self.load(lambda d: d["inputs"].update(beam={**d["inputs"]["beam"], "sensors": ["ev3-us"]}))
        self.assertEqual(doc["inputs"]["beam"]["sensors"], ["ev3-us"])
        for bad in ("ev3-us", [], [3], ["Not An Id"]):
            with self.subTest(bad), self.assertRaises(L.LessonError):
                self.load(lambda d: d["inputs"].update(beam={**d["inputs"]["beam"], "sensors": bad}))


class Resolving(Tree, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.pages = L.sensor_pages(self.root / "sensors")

    def test_a_key_for_the_sensor_is_the_fact_found(self):
        spec = {"from": "fact", "key": "mono_hfov_deg", "keys": {"oak": "colour_hfov_deg"}, "unit": "deg"}
        self.assertEqual(L.find_fact(self.pages["oak"], spec)[0], "colour_hfov_deg")
        plain = {k: v for k, v in spec.items() if k != "keys"}
        self.assertEqual(L.find_fact(self.pages["oak"], plain)[0], "mono_hfov_deg")

    def test_a_key_for_another_sensor_does_not_apply(self):
        spec = {"from": "fact", "key": "mono_hfov_deg", "keys": {"d435": "depth_hfov_vga_deg"}, "unit": "deg"}
        self.assertEqual(L.find_fact(self.pages["oak"], spec)[0], "mono_hfov_deg")


class ForSensor(unittest.TestCase):
    LESSON = {
        "inputs": {"a": {"from": "assumed", "value": 1, "unit": "m", "why": "w"},
                   "b": {"from": "assumed", "value": 2, "unit": "m", "why": "w", "sensors": ["oak"]}},
        "formulas": {"x": {"expr": "a * 2", "unit": "m"}, "y": {"expr": "b + a", "unit": "m"}, "z": {"expr": "y * 2", "unit": "m"}},
        "sources": [{"input": "a"}, {"input": "b"}, {"text": "t"}],
    }

    def test_an_input_of_other_sensors_and_what_builds_on_it_are_dropped(self):
        got = L.for_sensor(self.LESSON, "d435")
        self.assertEqual((list(got["inputs"]), list(got["formulas"])), (["a"], ["x"]))
        self.assertEqual(got["sources"], [{"input": "a"}, {"text": "t"}])

    def test_a_sensor_it_applies_to_keeps_everything(self):
        got = L.for_sensor(self.LESSON, "oak")
        self.assertEqual((list(got["inputs"]), list(got["formulas"])), (["a", "b"], ["x", "y", "z"]))

    def test_the_lesson_itself_is_not_changed(self):
        before = copy.deepcopy(self.LESSON)
        L.for_sensor(self.LESSON, "d435")
        self.assertEqual(self.LESSON, before)


class Blocks(unittest.TestCase):
    MD = "one\n\n<!-- only: oak -->\nOAK text {{maker_pct}}\n<!-- end -->\n\ntwo\n\n<!-- only: d435, oak -->\nboth\n<!-- end -->\n"

    def test_a_block_stays_for_the_sensors_it_names_and_goes_for_the_others(self):
        self.assertEqual(L.select_blocks(self.MD, "oak"), "one\n\nOAK text {{maker_pct}}\n\ntwo\n\nboth\n")
        self.assertEqual(L.select_blocks(self.MD, "d435"), "one\n\ntwo\n\nboth\n")
        self.assertEqual(L.select_blocks(self.MD, "other"), "one\n\ntwo\n\n")

    def test_text_with_no_block_is_unchanged(self):
        self.assertEqual(L.select_blocks("plain\n", "oak"), "plain\n")

    def test_an_unclosed_or_stray_marker_is_refused(self):
        for bad in ("<!-- only: oak -->\nx\n", "x\n<!-- end -->\n", "<!-- only: oak -->\n<!-- only: d435 -->\nx\n<!-- end -->\n<!-- end -->\n"):
            with self.subTest(bad), self.assertRaises(L.LessonError):
                L.select_blocks(bad, "oak")


class Lint(Tree, unittest.TestCase):
    def two_sensor_lesson(self, **change):
        def fn(d):
            d["sensors"] = ["ev3-us", "oak"]
            d["inputs"]["range_max"] = {**FACT, "keys": {"oak": "min_z_m"}}
            d["inputs"]["beam"] = {**d["inputs"]["beam"], "sensors": ["ev3-us"]}
            d.update(change)
        return self.mutated(fn)

    def test_a_keyed_fact_is_looked_up_on_the_sensor_it_names(self):
        self.write(self.two_sensor_lesson())
        got = [str(p) for p in self.lint() if p.check == 1]  # the oak's min_z_m is no number: the key for the oak is read, not the default
        self.assertEqual(len(got), 1, got)
        self.assertIn("min_z_m", got[0])

    def test_an_input_for_one_sensor_is_not_looked_up_on_the_others(self):
        def fn(d):
            d["sensors"] = ["ev3-us", "oak"]
            d["inputs"]["beam"] = {**d["inputs"]["beam"], "sensors": ["ev3-us"]}
            d["inputs"]["range_max"] = {**FACT, "sensors": ["ev3-us"]}
        self.write(self.mutated(fn))
        self.assertEqual([p for p in self.lint() if p.check == 1], [])

    def test_the_real_stereo_lesson_is_clean_for_both_sensors(self):
        problems = L.lint(LESSONS, SENSORS, REPO / "robots")
        self.assertEqual([p for p in problems if p.lesson == "stereo-depth"], [])

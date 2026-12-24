"""RFC-0049 step L-0: the lesson loader, its evaluator and the lint of section 3.3 (the eight checks, each with a bad lesson refused)."""
import copy
import json
import math
import shutil
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from outpost_workshop import cli, lesson as L

REPO = Path(__file__).resolve().parents[3]
LESSONS, SENSORS, ROBOTS = REPO / "lessons", REPO / "sensors", REPO / "robots"

BASICS = """# Echo ranging

The sensor reaches {{range_max}} and the carrier is {{c}} fast, so one echo takes {{t}}.
The beam, {{beam}} wide, is {{w}} across at that range. Equation: `t = 2 * range_max / c`.
The worked case, 14.577 ms, is the declared example.
"""

GOOD = {
    "lesson_version": 1, "id": "echo", "title": "Echo ranging",
    "sensors": ["ev3-us"],
    "levels": [{"id": "basics", "title": "Beginner", "file": "basics.md"}],
    "inputs": {
        "range_max": {"from": "fact", "key": "range_max_cm", "unit": "cm"},
        "beam": {"from": "fact", "key": "receive_beam_angle_deg", "unit": "deg"},
        "c": {"from": "constant", "key": "speed_of_sound_air_20c"},
        "k": {"from": "assumed", "value": 2, "unit": "1", "why": "out and back"},
    },
    "formulas": {
        "t": {"expr": "k * range_max / c", "unit": "ms"},
        "w": {"expr": "2 * range_max * tan(radians(beam) / 2)", "unit": "cm"},
    },
    "examples": [{"given": {"range_max": 250, "beam": 90, "c": 343}, "expect": {"t": 14.577, "w": 500}, "tolerance": 0.001}],
    "further_reading": [
        {"authors": "A. Author", "title": "On echoes", "year": 2001, "venue": "A Journal", "url": "https://example.org/echoes", "covers": "the round trip of a pulse"},
        {"authors": "B. Writer", "title": "On beams", "year": 2010, "venue": "A Press", "url": "https://example.org/beams", "covers": "the cone of a beam"}],
    "sources": [{"input": "range_max"}, {"input": "beam"}, {"input": "c"}, {"input": "k"}, {"text": "Written for the test, from the sensor page and the constants."}],
    "checks": [{"sensor": "ev3-us", "fact": "update_interval_ms_at_max_range",
                "inputs": {"range_max": {"from": "fact", "key": "range_max_cm", "unit": "cm"},
                           "c": {"from": "constant", "key": "speed_of_sound_air_20c"}},
                "expr": "2 * range_max / c", "unit": "ms", "agree": "fact_precision"}],
}


class Tree:
    """A temporary repository: the real constants, the real pages of `ev3-us` and `oak`, one robot, and lessons the test writes."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "lessons").mkdir()
        shutil.copy(LESSONS / "constants.json", self.root / "lessons" / "constants.json")
        for sid in ("ev3-us", "oak"):
            shutil.copytree(SENSORS / sid, self.root / "sensors" / sid)
        (self.root / "robots" / "duck").mkdir(parents=True)
        (self.root / "robots" / "duck" / "profile.json").write_text("{}")

    def write(self, doc=None, basics=BASICS, name="echo", extra=None):
        d = self.root / "lessons" / name
        d.mkdir(exist_ok=True)
        (d / "lesson.json").write_text(json.dumps(GOOD if doc is None else doc))
        order = self.root / "lessons" / "order.json"
        names = json.loads(order.read_text())["order"] if order.is_file() else []
        order.write_text(json.dumps({"order": names + [name] if name not in names else names}))
        (d / "basics.md").write_text(basics)
        for fname, text in (extra or {}).items():
            (d / fname).write_text(text)
        return d

    def lint(self):
        return L.lint(self.root / "lessons", self.root / "sensors", self.root / "robots")

    def checks(self):
        return sorted({p.check for p in self.lint()})

    def mutated(self, fn):
        doc = copy.deepcopy(GOOD)
        fn(doc)
        return doc


class Units(unittest.TestCase):
    def test_nanoseconds_and_picoseconds_convert_from_seconds(self):
        self.assertAlmostEqual(L.convert(1e-9, "s", "ns"), 1.0)
        self.assertAlmostEqual(L.convert(100, "ps", "ns"), 0.1)
        self.assertAlmostEqual(L.convert(1, "ns", "us"), 0.001)

    def test_degrees_per_minute_g_and_metres_per_second_squared_convert_for_the_inertial_lesson(self):
        self.assertAlmostEqual(L.convert(0.5, "deg/min", "deg/s"), 0.5 / 60)
        self.assertAlmostEqual(L.convert(6, "deg/min", "deg/s"), 0.1)
        self.assertAlmostEqual(L.convert(8, "g", "m/s2"), 8 * 9.80665)
        self.assertAlmostEqual(L.convert(1, "m/s2", "g"), 1 / 9.80665)
        with self.assertRaises(L.LessonError):
            L.convert(1, "g", "m/s")

    def test_the_levels_are_the_three_of_the_rfc_and_geometry(self):
        self.assertEqual(L.LEVELS, ("basics", "geometry", "uncertainty", "3d"))


class Constants(unittest.TestCase):
    def test_the_real_constants_have_a_source_and_a_quote_each(self):
        consts = L.load_constants(LESSONS / "constants.json")
        self.assertIn("speed_of_sound_air_20c", consts)
        for key, c in consts.items():
            self.assertTrue(c["source"].startswith("https://") and c["quote"].strip(), key)
        c = consts["speed_of_sound_air_20c"]
        self.assertEqual((c["value"], c["unit"]), (343, "m/s"))
        self.assertIn("343", c["quote"])

    def test_a_constant_without_its_quote_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "constants.json"
            p.write_text(json.dumps({"constants_version": 1, "constants": {"x": {"value": 1, "unit": "m", "source": "https://x", "read_at": "2026-12-22"}}}))
            with self.assertRaisesRegex(L.LessonError, "quote"):
                L.load_constants(p)


class Units(unittest.TestCase):
    def test_conversions(self):
        self.assertEqual(L.unit("cm"), ((1, 0, 0, 0), 0.01))
        self.assertAlmostEqual(L.unit("deg")[1], math.pi / 180)
        self.assertEqual(L.unit("m/s")[0], (1, -1, 0, 0))
        self.assertEqual(L.unit("kHz")[0], (0, -1, 0, 0))

    def test_a_unit_the_table_lacks_is_refused(self):
        with self.assertRaisesRegex(L.LessonError, "furlong"):
            L.unit("furlong")


class Evaluator(unittest.TestCase):
    def run_expr(self, expr, **env):
        return L.evaluate(expr, {k: L.Q(v[0], *L.unit(v[1])) for k, v in env.items()})

    def test_the_handbooks_focal_length_from_the_field_of_view(self):
        q = self.run_expr("W / (2 * tan(radians(hfov) / 2))", W=(640, "px"), hfov=(73, "deg"))
        self.assertAlmostEqual(q.value, 432.455, places=2)
        self.assertEqual(q.dim, L.unit("px")[0])

    def test_every_allowed_operation(self):
        env = dict(a=(4, "m"), b=(2, "m"))
        for expr, want in [("a + b", 6), ("a - b", 2), ("a * b", 8), ("a / b", 2), ("a ** 2", 16), ("sqrt(a)", 2), ("-a", -4), ("abs(0 * a - a)", 4),
                           ("min(a, b)", 2), ("max(a, b)", 4), ("degrees(atan(1))", 45), ("a / b * 2", 4)]:
            self.assertAlmostEqual(self.run_expr(expr, **env).value, want, msg=expr)

    def test_a_scale_is_carried_through_a_sum(self):
        self.assertAlmostEqual(self.run_expr("a + b", a=(1, "m"), b=(50, "cm")).value, 1.5)

    def test_refused_syntax(self):
        for expr in ["__import__('os')", "a.real", "a[0]", "[a]", "a if a else a", "lambda: a", "a < a", "a and a", "a // a", "a % a", "'x'", "True", "f(a)",
                     "sqrt(a, a)", "sqrt(x=a)", "(a for a in a)", "a @ a", "not a", "a ** b", "eval('1')", "1 +", "tan", "{}"]:
            with self.assertRaises(L.LessonError, msg=expr):
                self.run_expr(expr, a=(1, "m"), b=(2, "m"))

    def test_an_unknown_name_is_refused(self):
        with self.assertRaisesRegex(L.LessonError, "nope"):
            self.run_expr("a + nope", a=(1, "m"))

    def test_mismatched_dimensions_are_refused(self):
        with self.assertRaisesRegex(L.LessonError, "add"):
            self.run_expr("a + b", a=(1, "m"), b=(1, "s"))
        with self.assertRaisesRegex(L.LessonError, "angle"):
            self.run_expr("tan(a)", a=(1, "m"))


class Resolving(Tree, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.page = L.sensor_pages(self.root / "sensors")["ev3-us"]
        self.oak = L.sensor_pages(self.root / "sensors")["oak"]
        self.consts = L.load_constants(self.root / "lessons" / "constants.json")

    def test_a_fact_by_key_converted_to_the_inputs_unit(self):
        r = L.resolve_input("r", {"from": "fact", "key": "range_max_cm", "unit": "m"}, page=self.page)
        self.assertAlmostEqual(r["value"], 2.5)
        self.assertEqual((r["label"], r["unit"]), ("nominal", "m"))
        e = r["evidence"]
        self.assertEqual((e["sensor"], e["key"], e["value"], e["unit"]), ("ev3-us", "range_max_cm", 250, "cm"))
        self.assertTrue(e["quote"] and e["source"].startswith("https://") and e["read_at"])

    def test_a_fact_by_term(self):
        r = L.resolve_input("B", {"from": "fact", "term": "depth.baseline_m", "unit": "m"}, page=self.oak)
        self.assertEqual(r["evidence"]["key"], "stereo_baseline_m")
        self.assertAlmostEqual(r["value"], 0.075)

    def test_a_fact_the_page_lacks_is_refused(self):
        with self.assertRaisesRegex(L.LessonError, "no_such"):
            L.resolve_input("x", {"from": "fact", "key": "no_such", "unit": "m"}, page=self.page)

    def test_a_constant(self):
        r = L.resolve_input("c", {"from": "constant", "key": "speed_of_sound_air_20c"}, constants=self.consts)
        self.assertEqual((r["value"], r["unit"], r["label"]), (343, "m/s", "constant"))
        self.assertTrue(r["evidence"]["quote"])

    def test_a_calibration_value_by_socket_with_scale_and_abs(self):
        cal = {"cameraData": [[1, {"extrinsics": {"translation": {"x": -7.6}}}], [2, {"extrinsics": {"translation": {"x": 0}}}]]}
        spec = {"from": "calibration", "path": "cameraData.1.extrinsics.translation.x", "scale": 0.01, "abs": True, "unit": "m"}
        r = L.resolve_input("B", spec, calibration=cal, unit_label="OAK-1", sha256="ab" * 32)
        self.assertAlmostEqual(r["value"], 0.076)
        self.assertEqual((r["label"], r["evidence"]["unit"], r["evidence"]["sha256"]), ("this unit", "OAK-1", "ab" * 32))

    def test_a_fact_with_a_unit_source_is_replaced_by_the_unit_and_keeps_the_nominal(self):
        spec = {"from": "fact", "term": "depth.baseline_m", "unit": "m",
                "unit_source": {"from": "calibration", "path": "a.b", "scale": 0.01}}
        cal = {"a": {"b": 7.6}}
        r = L.resolve_input("B", spec, page=self.oak, calibration=cal)
        self.assertEqual(r["label"], "this unit")
        self.assertAlmostEqual(r["value"], 0.076)
        self.assertAlmostEqual(r["nominal"]["value"], 0.075)

    def test_a_stale_calibration_is_never_used(self):
        spec = {"from": "fact", "term": "depth.baseline_m", "unit": "m", "unit_source": {"from": "calibration", "path": "a.b", "scale": 0.01}}
        r = L.resolve_input("B", spec, page=self.oak, calibration={"a": {"b": 9}}, stale=True)
        self.assertEqual((r["label"], r["value"]), ("nominal", 0.075))

    def test_a_calibration_path_that_is_not_there_is_refused(self):
        with self.assertRaisesRegex(L.LessonError, "path"):
            L.resolve_input("B", {"from": "calibration", "path": "a.zz", "unit": "m"}, calibration={"a": {}})

    def test_stream_live_and_assumed(self):
        s = L.resolve_input("W", {"from": "stream", "name": "depth.width", "unit": "px"}, stream={"depth.width": 640})
        self.assertEqual((s["value"], s["label"]), (640, "this unit"))
        v = L.resolve_input("Z", {"from": "live", "name": "depth.z_mm", "unit": "mm"}, live={"depth.z_mm": 4000})
        self.assertEqual((v["value"], v["label"]), (4000, "measured"))
        a = L.resolve_input("dd", {"from": "assumed", "value": 0.125, "unit": "px", "why": "subpixel"})
        self.assertEqual((a["value"], a["label"], a["evidence"]["why"]), (0.125, "assumed", "subpixel"))
        with self.assertRaisesRegex(L.LessonError, "depth.z_mm"):
            L.resolve_input("Z", {"from": "live", "name": "depth.z_mm", "unit": "mm"}, live={})

    def test_compute_gives_each_formula_in_its_declared_unit(self):
        out = L.compute(GOOD, {"range_max": 250, "beam": 90, "c": 343}, self.consts)
        self.assertAlmostEqual(out["t"], 14.577, places=2)
        self.assertAlmostEqual(out["w"], 500)


class Loading(Tree, unittest.TestCase):
    def test_a_good_lesson_loads_and_lints_clean(self):
        d = self.write()
        self.assertEqual(L.load_lesson(d)["id"], "echo")
        self.assertEqual(self.lint(), [])

    def test_the_real_lessons_folder_lints_clean(self):
        self.assertEqual(L.lint(LESSONS, SENSORS, ROBOTS), [])

    def test_a_malformed_lesson_is_a_shape_problem_not_a_crash(self):
        for edit in (lambda d: d.update(lesson_version=2), lambda d: d.update(id="other"), lambda d: d["levels"].append({"id": "expert", "title": "x", "file": "basics.md"}),
                     lambda d: d["inputs"]["c"].update({"from": "guess"}), lambda d: d["formulas"]["t"].pop("unit"), lambda d: d.pop("checks"),
                     lambda d: d["inputs"].update({"sqrt": {"from": "assumed", "value": 1, "unit": "1", "why": "x"}})):
            self.write(self.mutated(edit))
            self.assertIn(0, self.checks(), edit)

    def test_a_level_file_that_is_missing_is_refused(self):
        d = self.write()
        (d / "basics.md").unlink()
        self.assertIn(0, self.checks())


class TheEightChecks(Tree, unittest.TestCase):
    def only(self, n, doc=None, basics=BASICS, extra=None):
        self.write(doc, basics, extra=extra)
        got = [p for p in self.lint()]
        self.assertTrue(got, f"check {n}: a bad lesson was accepted")
        self.assertEqual({p.check for p in got}, {n}, [str(p) for p in got])
        return got

    # 1
    def test_1_a_fact_key_the_sensor_lacks(self):
        got = self.only(1, self.mutated(lambda d: d["inputs"]["range_max"].update(key="nope_cm")))
        self.assertIn("nope_cm", got[0].message)

    def test_1_a_term_the_sensor_lacks(self):
        self.only(1, self.mutated(lambda d: d["inputs"].update(range_max={"from": "fact", "term": "depth.baseline_m", "unit": "cm"})))

    def test_1_a_sensor_without_a_page(self):
        self.only(1, self.mutated(lambda d: d.update(sensors=["ev3-us", "ghost"])))

    def test_1_a_constant_the_file_lacks(self):
        self.only(1, self.mutated(lambda d: d["inputs"]["c"].update(key="speed_of_dark")))

    def test_1_every_listed_sensor_must_have_the_fact(self):
        self.only(1, self.mutated(lambda d: d.update(sensors=["ev3-us", "oak"])))

    # 2
    def test_2_a_unit_not_in_the_table(self):
        self.only(2, self.mutated(lambda d: d["formulas"]["t"].update(unit="furlong")))

    def test_2_a_derived_unit_that_differs_from_the_declared(self):
        got = self.only(2, self.mutated(lambda d: d["formulas"]["t"].update(unit="cm")))
        self.assertIn("t", got[0].message)

    def test_2_a_fact_whose_unit_cannot_become_the_inputs(self):
        self.only(2, self.mutated(lambda d: d["inputs"]["range_max"].update(unit="s")))

    def test_2_a_refused_expression(self):
        self.only(2, self.mutated(lambda d: d["formulas"]["t"].update(expr="k * range_max / c + __import__('os')")))

    def test_2_an_unknown_name_in_an_expression(self):
        self.only(2, self.mutated(lambda d: d["formulas"]["t"].update(expr="k * range / c")))

    def test_2_formulas_that_use_each_other_in_a_circle(self):
        self.only(2, self.mutated(lambda d: d["formulas"].update(t={"expr": "k * w / c", "unit": "s"}, w={"expr": "t * c", "unit": "m"})),
                  basics=BASICS)

    def test_2_a_checks_entry_with_the_wrong_unit(self):
        def edit(d):
            d["checks"][0]["unit"] = "m"
        self.only(2, self.mutated(edit))

    # 3
    def test_3_a_slot_that_names_nothing(self):
        self.only(3, basics=BASICS + "\nand {{ghost}}\n")

    def test_3_a_formula_no_level_uses(self):
        self.only(3, basics=BASICS.replace(" is {{w}} across", " is wide"))

    def test_3_an_input_no_level_uses(self):
        self.only(3, self.mutated(lambda d: (d["inputs"].update(spare={"from": "assumed", "value": 1, "unit": "m", "why": "unused"}), d["sources"].append({"input": "spare"}))))

    def test_3_an_input_used_only_inside_a_used_formula_is_used(self):
        self.write(basics=BASICS.replace("{{range_max}}", "the range").replace("{{beam}}", "the cone"))
        self.assertEqual(self.lint(), [])

    # 4
    def test_4_a_number_with_a_unit_typed_into_prose(self):
        self.only(4, basics=BASICS + "\nThe range is 251 cm.\n")

    def test_4_other_units_and_forms(self):
        for typed in ("about 344 m/s", "at 41 kHz", "of 2.6m", "a 91 deg beam", "within 6%", "it takes 16 ms"):
            self.write(basics=BASICS + f"\n{typed}\n")
            self.assertEqual(self.checks(), [4], typed)

    def test_4_a_number_without_a_unit_and_a_declared_example_value_are_fine(self):
        self.write(basics=BASICS + "\nThere are 3 steps, level 1, and `2 * x`. The case of 250 cm and 14.577 ms is the example.\n")
        self.assertEqual(self.lint(), [])

    def test_4_a_word_that_begins_like_a_unit_is_not_a_unit(self):
        self.write(basics=BASICS + "\nWe use 3 sensors, 2 steps and 4 mirrors.\n")
        self.assertEqual(self.lint(), [])

    # 5
    def test_5_an_example_that_does_not_recompute(self):
        got = self.only(5, self.mutated(lambda d: d["examples"][0]["expect"].update(w=600.0)))
        self.assertIn("w", got[0].message)

    def test_5_an_example_within_tolerance_passes_and_outside_fails(self):
        self.write(self.mutated(lambda d: d["examples"][0].update(tolerance=1e-9)))
        self.assertEqual(self.checks(), [5])  # 14.577 against 14.5773...: the stated figure is rounded

    def test_5_an_example_that_gives_an_input_the_lesson_lacks_or_omits_one(self):
        self.only(5, self.mutated(lambda d: d["examples"][0]["given"].update(nope=1)))
        self.only(5, self.mutated(lambda d: d["examples"][0]["given"].pop("range_max")))

    def test_5_an_example_that_expects_a_name_the_lesson_lacks(self):
        self.only(5, self.mutated(lambda d: d["examples"][0]["expect"].update(ghost=1)))

    # 6
    def test_6_a_checks_entry_whose_fact_the_page_lacks(self):
        got = self.only(6, self.mutated(lambda d: d["checks"][0].update(fact="no_such_fact")))
        self.assertIn("no_such_fact", got[0].message)

    def test_6_a_checks_entry_whose_sensor_has_no_page(self):
        self.only(6, self.mutated(lambda d: d["checks"][0].update(sensor="ghost")))

    def test_6_a_checks_entry_whose_fact_has_no_number(self):
        got = self.only(6, self.mutated(lambda d: d["checks"][0].update(fact="block_output_cm")))
        self.assertIn("block_output_cm", got[0].message)

    def test_an_implication_check_is_a_rule_the_loader_accepts(self):
        self.write(self.mutated(lambda d: d["checks"][0].update(agree="implication")))
        self.assertEqual(self.lint(), [])

    def test_a_checks_rule_the_loader_does_not_know_is_refused(self):
        self.write(self.mutated(lambda d: d["checks"][0].update(agree="close_enough")))
        self.assertEqual(self.checks(), [0])

    def test_the_order_naming_a_lesson_that_does_not_exist_is_refused(self):
        self.write()
        (self.root / "lessons" / "order.json").write_text(json.dumps({"order": ["echo", "ghost"]}))
        got = self.lint()
        self.assertEqual([(p.check, "ghost" in p.message) for p in got], [(0, True)])

    def test_a_lesson_folder_missing_from_the_order_is_refused(self):
        self.write()
        self.write(name="other", doc={**GOOD, "id": "other"})
        (self.root / "lessons" / "order.json").write_text(json.dumps({"order": ["echo"]}))
        got = self.lint()
        self.assertEqual([(p.check, "other" in p.message) for p in got], [(0, True)])

    def test_a_missing_or_malformed_or_repeating_order_is_refused(self):
        self.write()
        o = self.root / "lessons" / "order.json"
        for body in (None, "{not json", json.dumps({"order": "echo"}), json.dumps({"order": ["echo", "echo"]}), json.dumps({})):
            o.unlink(missing_ok=True)
            if body is not None:
                o.write_text(body)
            self.assertEqual(self.checks(), [0], body)

    # 7
    def test_7_a_robot_named_in_a_level(self):
        self.only(7, basics=BASICS + "\nThe duck uses it.\n")

    def test_7_profile_json_and_a_robots_path_in_any_lesson_file(self):
        self.only(7, extra={"notes.txt": "see profile.json"})
        shutil.rmtree(self.root / "lessons" / "echo")
        self.only(7, extra={"notes.txt": "see robots/ev3-base/x"})

    def test_7_a_robot_named_in_lesson_json(self):
        self.only(7, self.mutated(lambda d: d.update(title="Echo ranging on the duck")))

    # 8
    def test_8_a_lesson_without_a_sources_list(self):
        self.only(8, self.mutated(lambda d: d.pop("sources")))

    def test_8_an_empty_sources_list(self):
        self.only(8, self.mutated(lambda d: d.update(sources=[])))

    def test_8_an_input_with_no_entry(self):
        got = self.only(8, self.mutated(lambda d: d["sources"].remove({"input": "beam"})))
        self.assertIn("'beam'", got[0].message)

    def test_8_an_entry_for_an_input_the_lesson_lacks(self):
        self.only(8, self.mutated(lambda d: d["sources"].append({"input": "ghost"})))

    def test_8_an_input_credited_twice(self):
        self.only(8, self.mutated(lambda d: d["sources"].append({"input": "c"})))

    def test_8_no_credit_for_the_text(self):
        self.only(8, self.mutated(lambda d: d["sources"].remove({"text": "Written for the test, from the sensor page and the constants."})))

    def test_8_a_malformed_entry_is_a_shape_problem(self):
        for entry in ({"input": "c", "text": "x"}, {"note": "x"}, "c", {"text": ""}):
            self.write(self.mutated(lambda d: d["sources"].append(entry)))
            self.assertIn(0, self.checks(), entry)

    def test_8_the_sources_slot_is_reserved_and_fills_nothing_else(self):
        self.write(basics=BASICS + "\n{{sources}}\n")
        self.assertEqual(self.lint(), [])
        self.write(self.mutated(lambda d: d["inputs"].update(sources={"from": "assumed", "value": 1, "unit": "1", "why": "x"})))
        self.assertIn(0, self.checks())


class ChartAttributes(Tree, unittest.TestCase):
    """Check 11 and the SVG: a chart's `anchor`, a dot's `r` and the chart's id go into SVG attributes, so the lint says what each may be and the builder quotes them anyway."""

    CHART = {"alt": "a chart", "x": {"label": "d", "unit": "cm", "from": 0, "to": 100},
             "panels": [{"y": {"label": "t", "unit": "ms", "from": 0, "to": 10}, "series": [{"label": "s", "points": [[0, 0], [100, 10]]}],
                         "marks": [{"x": 50, "y": 5, "text": "mid", "anchor": "end"}]}]}
    MD = BASICS + "\n:::chart c1\nA caption.\n:::\n"

    def problems(self, mutate=lambda c: None, chart_name="c1", md=None):
        chart = copy.deepcopy(self.CHART)
        mutate(chart)
        doc = self.mutated(lambda d: d.update(charts={chart_name: chart}))
        self.write(doc, md or self.MD.replace("c1", chart_name))
        return [p for p in self.lint() if p.check == 11]

    def test_a_good_chart_passes(self):
        self.assertEqual(self.problems(), [])

    def test_an_anchor_that_is_not_start_middle_or_end_is_refused(self):
        got = self.problems(lambda c: c["panels"][0]["marks"][0].update(anchor='end" onload="x'))
        self.assertEqual(len(got), 1, [str(p) for p in got])
        self.assertIn("anchor", got[0].message)

    def test_each_of_the_three_anchors_is_accepted(self):
        for a in ("start", "middle", "end"):
            self.assertEqual(self.problems(lambda c: c["panels"][0]["marks"][0].update(anchor=a)), [], a)

    def test_a_dots_r_that_is_not_a_number_is_refused(self):
        def three_d(c):
            c.clear()
            c.update({"kind": "3d", "alt": "a", "x": {"label": "x", "unit": "cm", "from": 0, "to": 1}, "y": {"label": "y", "unit": "cm", "from": 0, "to": 1}, "z": {"label": "z", "unit": "cm", "from": 0, "to": 1},
                      "dots": [{"points": [[0, 0, 0]], "r": "3\" onload=\"x"}]})
        got = self.problems(three_d)
        self.assertTrue(any(".r " in p.message for p in got), [str(p) for p in got])

    def test_a_chart_name_that_is_not_lower_case_letters_digits_and_hyphens_is_refused(self):
        doc = self.mutated(lambda d: d.update(charts={"Bad_Name": copy.deepcopy(self.CHART)}))
        self.write(doc, BASICS)
        got = [p for p in self.lint() if p.check == 11 and "Bad_Name" in p.message and "[a-z0-9-]" in p.message]
        self.assertTrue(got, [str(p) for p in self.lint()])


class Serve(Tree, unittest.TestCase):
    def setUp(self):
        super().setUp()
        (self.root / "u.json").write_text("{}\n")

    def serve(self, *argv):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["serve", "--port", "0", "--sensors", str(self.root / "sensors"), "--units", str(self.root / "u.json"), "--state", str(self.root / "st"), *argv])
        return code, err.getvalue()

    def test_lessons_that_is_not_a_folder_is_refused(self):
        code, err = self.serve("--lessons", str(self.root / "nope"))
        self.assertEqual(code, 2)
        self.assertIn("--lessons", err)

    def test_a_lessons_folder_reaches_the_workshop(self):
        (self.root / "ls").mkdir()
        with mock.patch.object(cli, "WorkshopServer") as server:
            code, err = self.serve("--lessons", str(self.root / "ls"), "--catalog", str(self.root / "cat"))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(server.call_args.args[1].lessons, self.root / "ls")

    def test_the_default_is_the_repositorys_lessons_folder(self):
        self.assertEqual(cli.DEFAULT_LESSONS, LESSONS)


if __name__ == "__main__":
    unittest.main()

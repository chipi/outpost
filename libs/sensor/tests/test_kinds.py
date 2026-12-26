"""RFC-0046 sections 3.2 and 3.7: the one kind table (`outpost_sensor/kinds.json`) is well formed, its Workshop copy is byte-equal, and every claim it makes is checked
against what exists, so a kind cannot claim a viewer panel, an adapter, a bench or a conformance test that is not there."""
import ast
import copy
import re
import unittest
from pathlib import Path

from outpost_sensor import kinds, vocabulary

REPO = Path(__file__).resolve().parents[3]
COPY = REPO / "apps" / "workshop" / "src" / "outpost_workshop" / "kinds.json"
VOCABULARY_COPY = COPY.with_name("vocabulary.json")


# runfile kinds with no device, page or driver: `perception` is a model's answers on simulator frames (RFC-0053 c4; the operator's go, 2026-12-26)
NOT_A_DEVICE = {"perception"}


class TestTheTable(unittest.TestCase):
    def setUp(self):
        self.table = kinds.load()

    def test_it_is_well_formed_and_has_the_twelve_kinds(self):
        self.assertEqual(set(self.table), {"tof8x8", "camera", "range", "colour", "gyro", "imu", "odometry", "scan2d", "image", "depth_image", "touch", "detections"})

    def test_each_kind_has_a_short_word_and_an_icon_the_workshop_draws(self):
        # `short` is the word a list shows in place of the id (depth for depth_image), `icon` the path data of a monochrome glyph in a 16 px box
        self.assertEqual({k: v["short"] for k, v in self.table.items()}, {
            "tof8x8": "tof", "camera": "camera", "range": "range", "colour": "colour", "gyro": "gyro", "imu": "imu", "odometry": "odometry", "scan2d": "lidar",
            "image": "image", "depth_image": "depth", "touch": "touch", "detections": "detections"})
        self.assertEqual(len({v["short"] for v in self.table.values()}), len(self.table), "two kinds share a short word")
        for kind, v in self.table.items():
            self.assertRegex(v["icon"], r"^M[MmLlHhVvAaCcZz0-9. -]+$", kind)
            numbers = [float(x) for x in re.findall(r"-?\d*\.?\d+", v["icon"].replace("e", ""))]
            self.assertTrue(numbers and max(numbers) <= 16, f"{kind}: the icon is drawn in a 16 px box")

    def test_the_workshops_copy_is_byte_equal(self):
        self.assertEqual(COPY.read_bytes(), kinds.KINDS_FILE.read_bytes(), "run the generator again: the two files must be the same bytes")

    def test_the_workshops_copy_of_the_vocabulary_is_byte_equal(self):
        # a sensor page's `term` is checked against it (RFC-0046 A5 step 3: Promote compares a fact with the term the device reports)
        self.assertEqual(VOCABULARY_COPY.read_bytes(), vocabulary.VOCABULARY_FILE.read_bytes(), "copy libs/sensor's vocabulary.json over the Workshop's: the two must be the same bytes")

    def test_the_kinds_runfile_has_are_those_marked_and_the_two_it_does_not_are_touch_and_detections(self):
        tree = ast.parse((REPO / "libs/runfile/src/runfile/profile.py").read_text())  # as text: outpost_sensor may not import runfile's profile for this
        found = next(n.value for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "SENSOR_KINDS" for t in n.targets))
        in_runfile = {k.value for k in found.keys} - NOT_A_DEVICE
        self.assertEqual({k for k, v in self.table.items() if v["in_runfile"]}, in_runfile)
        self.assertEqual(set(self.table) - in_runfile, {"touch", "detections"})

    def test_every_kind_the_vocabulary_knows_is_a_kind_of_the_table(self):
        self.assertLessEqual(set(vocabulary.KIND_TERMS), set(self.table))

    def test_every_kind_the_reader_can_publish_has_its_message_built(self):
        from outpost_sensor.device import KINDS, base_kind

        for kind in KINDS:
            self.assertEqual(self.table[base_kind(kind)]["message"]["state"], "built", kind)

    def test_a_malformed_table_is_refused_saying_where(self):
        for label, change, text in (
            ("a part with no state", lambda t: t["image"]["message"].pop("state"), "state"),
            ("a built part with no needs", lambda t: t["image"]["viewer_panel"].pop("needs"), "built part"),
            ("a not built part with no why", lambda t: t["gyro"]["benches"].pop("why"), "not built"),
            ("a missing part", lambda t: t["gyro"].pop("conformance_test"), "wants"),
            ("a maturity value that is not a bool", lambda t: t["gyro"]["maturity"]["live"].update(value=None), "maturity.live"),
            ("a kind with no short word", lambda t: t["gyro"].pop("short"), "wants"),
            ("a short word that is not a lower-case word", lambda t: t["gyro"].update(short="Gyro 2"), "short"),
            ("an icon that is not path data", lambda t: t["gyro"].update(icon="<svg/>"), "icon"),
            ("a meaning of two lines", lambda t: t["gyro"].update(meaning="a\nb"), "one line"),
        ):
            doc = {"kinds_version": 1, "kinds": copy.deepcopy(self.table)}
            change(doc["kinds"])
            with self.subTest(label), self.assertRaisesRegex(ValueError, text):
                kinds.validate_table(doc)


class TestEveryClaimIsThere(unittest.TestCase):
    """A built part names a file and the text it must contain; a part that is not built has nothing of its kind in the repository; the maturity follows the parts."""

    def setUp(self):
        self.table = kinds.load()

    def test_a_built_part_is_a_file_that_holds_what_it_says_it_needs(self):
        for kind, k in self.table.items():
            for part in kinds.PARTS:
                p = k[part]
                if p["state"] != "built":
                    continue
                path = REPO / p["where"]
                self.assertTrue(path.is_file(), f"{kind}.{part}: {p['where']} is not a file")
                text = path.read_text()
                for need in p["needs"]:
                    self.assertTrue(need in text, f"{kind}.{part}: {p['where']} does not contain {need!r}")

    def test_what_is_not_built_is_not_there(self):
        for kind, k in self.table.items():
            if k["simulator_adapter"]["state"] == kinds.NOT_BUILT:
                self.assertFalse((REPO / "libs" / "sensorsim").exists(), f"{kind}: libs/sensorsim exists, so the adapter is built")
            if k["benches"]["state"] == kinds.NOT_BUILT:
                folder = REPO / "sensors" / "benches" / kind
                self.assertFalse(folder.is_dir() and any(folder.glob("*.json")), f"{kind}: sensors/benches/{kind}/ holds bench files, so benches are built")

    def test_the_maturity_follows_the_parts(self):
        for kind, k in self.table.items():
            m = {c: e["value"] for c, e in k["maturity"].items()}
            self.assertEqual(m["live"], k["message"]["state"] == "built" and k["viewer_panel"]["state"] == "built", f"{kind}.live")
            self.assertEqual(m["simulated"], k["simulator_adapter"]["state"] == "built", f"{kind}.simulated")
            self.assertEqual(m["benched"], k["benches"]["state"] == "built", f"{kind}.benched")
            self.assertFalse(m["recorded"], f"{kind}.recorded: a recording is not yet a session (V5b)")

    def test_a_kind_the_reader_publishes_is_checked_by_the_kit_and_viewable_where_its_panel_is_built(self):
        from outpost_sensor.device import KINDS, base_kind

        for kind in KINDS:
            row = self.table[base_kind(kind)]
            self.assertEqual(row["conformance_test"]["state"], "built", kind)
            # imu and odometry are published (RFC-0046 IP-2a) before the viewer draws them (IP-2b): live follows the panel, never the channel alone
            self.assertEqual(row["maturity"]["live"]["value"], row["viewer_panel"]["state"] == "built", kind)


if __name__ == "__main__":
    unittest.main()

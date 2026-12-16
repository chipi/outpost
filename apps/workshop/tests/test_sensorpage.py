import ast
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

from outpost_workshop import sensorpage as sp

SENSORS = Path(__file__).resolve().parents[3] / "sensors"


def page(**over):
    p = {"sensor_version": 1, "revision": 1, "id": "tst", "name": "Test", "maker": "Maker",
         "provides": [{"kind": "range", "id": "range"}],
         "documents": [{"title": "T", "kind": "datasheet", "url": "https://x", "read_at": "2026-12-16", "archive": False}],
         "facts": {"f": {"value": 1, "unit": "m", "source": "https://x", "quote": "one", "read_at": "2026-12-16", "official": True}},
         "pictures": [], "sim": {},
         "settings": {"navigator": {}, "driver": {}, "sim.mujoco": {"n": {"value": None, "evidence": [], "why": "not fitted"}}}}
    p.update(over)
    return p


def write(root: Path, folder: str, raw) -> None:
    (root / folder).mkdir()
    (root / folder / "sensor.json").write_text(json.dumps(raw))


class RealPages(unittest.TestCase):
    def test_both_pages_validate(self):
        for sid in ("oak", "d435"):
            self.assertEqual(sp.load_sensor(SENSORS / sid / "sensor.json")["id"], sid)

    def test_catalog_of_the_folder(self):
        self.assertEqual(set(sp.catalog(SENSORS)), {"oak", "d435"})

    def test_every_fact_has_its_source(self):
        for raw in sp.catalog(SENSORS).values():
            for name, f in raw["facts"].items():
                self.assertTrue(f["source"].startswith("https://") and f["quote"] and f["official"] is True, name)


class Fields(unittest.TestCase):
    def test_minimal_page_validates(self):
        sp.validate_sensor(page())

    def test_each_required_field_is_named_when_missing(self):
        for k in sp.REQUIRED:
            raw = page()
            del raw[k]
            with self.assertRaisesRegex(ValueError, rf"sensor: {k} is required"):
                sp.validate_sensor(raw)

    def test_unknown_field_refused(self):
        with self.assertRaisesRegex(ValueError, "unknown fields"):
            sp.validate_sensor(page(colour="red"))

    def test_unknown_kind_refused(self):
        with self.assertRaisesRegex(ValueError, r"provides\[0\]\.kind: 'sonar' is not a sensor kind"):
            sp.validate_sensor(page(provides=[{"kind": "sonar", "id": "s"}]))

    def test_fact_without_source_or_quote_refused(self):
        for k in ("source", "quote", "read_at", "official"):
            raw = page()
            del raw["facts"]["f"][k]
            with self.assertRaisesRegex(ValueError, rf"facts\.f: {k} is required"):
                sp.validate_sensor(raw)

    def test_fact_with_empty_quote_or_non_url_source_refused(self):
        raw = page()
        raw["facts"]["f"]["quote"] = " "
        with self.assertRaisesRegex(ValueError, r"facts\.f\.quote"):
            sp.validate_sensor(raw)
        raw = page()
        raw["facts"]["f"]["source"] = "the datasheet"
        with self.assertRaisesRegex(ValueError, r"facts\.f\.source must be a URL"):
            sp.validate_sensor(raw)

    def test_bad_date_and_bare_year_refused(self):
        for bad in ("2026-13-01", "16/12/2026", "2026-02-30", "2026", 2026, None):
            raw = page()
            raw["facts"]["f"]["read_at"] = bad
            with self.assertRaisesRegex(ValueError, r"facts\.f\.read_at"):
                sp.validate_sensor(raw)

    def test_year_month_date_allowed(self):
        raw = page()
        raw["facts"]["f"]["read_at"] = "2026-12"
        sp.validate_sensor(raw)

    def test_settings_need_navigator_and_driver(self):
        raw = page()
        del raw["settings"]["driver"]
        with self.assertRaisesRegex(ValueError, r"settings: driver is required"):
            sp.validate_sensor(raw)
        raw = page()
        raw["settings"]["other"] = {}
        with self.assertRaisesRegex(ValueError, r"settings\.other"):
            sp.validate_sensor(raw)

    def test_version_and_revision(self):
        with self.assertRaisesRegex(ValueError, "sensor_version is 2"):
            sp.validate_sensor(page(sensor_version=2))
        with self.assertRaisesRegex(ValueError, "revision"):
            sp.validate_sensor(page(revision=0))

    def test_load_names_the_file(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            raw = page()
            del raw["maker"]
            write(Path(d), "tst", raw)
            with self.assertRaisesRegex(ValueError, r"tst/sensor\.json: maker is required"):
                sp.load_sensor(Path(d) / "tst" / "sensor.json")

    def test_kinds_match_runfile(self):
        # read as text, not imported: the Workshop imports nothing of the repository's until integration (check_boundaries.py)
        source = (Path(__file__).resolve().parents[3] / "libs/runfile/src/runfile/profile.py").read_text()
        tree = ast.parse(source)
        found = next(n.value for n in tree.body if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == "SENSOR_KINDS" for t in n.targets))
        self.assertEqual(sp.SENSOR_KINDS, frozenset(k.value for k in found.keys))


class Catalog(unittest.TestCase):
    def setUp(self):
        self._d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.root = Path(self._d.name)
        self.addCleanup(self._d.cleanup)

    def test_adding_a_page_makes_it_known_with_no_code_change(self):
        write(self.root, "tst", page())
        self.assertEqual(set(sp.catalog(self.root)), {"tst"})
        write(self.root, "tst2", page(id="tst2"))
        self.assertEqual(set(sp.catalog(self.root)), {"tst", "tst2"})

    def test_third_page_beside_the_real_ones(self):
        for sid in ("oak", "d435"):
            (self.root / sid).mkdir()
            (self.root / sid / "sensor.json").write_text((SENSORS / sid / "sensor.json").read_text())
        write(self.root, "tof", page(id="tof"))
        self.assertEqual(set(sp.catalog(self.root)), {"oak", "d435", "tof"})

    def test_folder_name_must_be_the_id(self):
        write(self.root, "other", page())
        with self.assertRaisesRegex(ValueError, r"id 'tst' differs from the folder name 'other'"):
            sp.catalog(self.root)

    def test_folder_without_a_page_refused(self):
        (self.root / "empty").mkdir()
        with self.assertRaisesRegex(ValueError, "no sensor.json"):
            sp.catalog(self.root)

    def test_a_file_beside_the_folders_is_ignored(self):
        (self.root / "README.md").write_text("x")
        write(self.root, "tst", page())
        self.assertEqual(set(sp.catalog(self.root)), {"tst"})

    def test_an_invalid_page_refuses_the_catalog(self):
        raw = copy.deepcopy(page())
        raw["provides"][0]["kind"] = "sonar"
        write(self.root, "tst", raw)
        with self.assertRaisesRegex(ValueError, "not a sensor kind"):
            sp.catalog(self.root)


if __name__ == "__main__":
    unittest.main()

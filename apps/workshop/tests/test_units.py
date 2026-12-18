import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

from outpost_workshop import sensorpage, units

HERE = Path(__file__).resolve().parent
SENSORS = HERE.parents[2] / "sensors"
FIXTURE = HERE / "fixtures" / "units.json"


def unit(**over):
    u = {"sensor": "d435", "serial": "1", "hardware_revision": None, "firmware": None, "where": "on_order", "since": "2026-12-15",
         "acquired": None, "status": "ok", "history": [], "calibration": {}, "notes": ""}
    u.update(over)
    return {"U-1": u}


class Fixture(unittest.TestCase):
    def test_fixture_validates(self):
        raw = units.load_units(FIXTURE)
        self.assertEqual(set(raw), {"D435F-1", "OAK-1"})
        self.assertEqual(raw["D435F-1"]["serial"], "000000000042")

    def test_fixture_units_name_pages_that_exist(self):
        units.load_units(FIXTURE, set(sensorpage.catalog(SENSORS)))


class Fields(unittest.TestCase):
    def test_minimal_unit_validates(self):
        units.validate_units(unit())

    def test_each_required_field_is_named_when_missing(self):
        for k in units.REQUIRED:
            raw = unit()
            del raw["U-1"][k]
            with self.assertRaisesRegex(ValueError, rf"units\.U-1: {k} is required"):
                units.validate_units(raw)

    def test_unknown_field_refused(self):
        with self.assertRaisesRegex(ValueError, "unknown fields"):
            units.validate_units(unit(colour="red"))

    def test_bad_date_and_bare_year_refused(self):
        for field in ("since", "acquired"):
            for bad in ("2026", 2026, "2026-14", "yesterday", "2026-12-32"):
                with self.assertRaisesRegex(ValueError, rf"units\.U-1\.{field}"):
                    units.validate_units(unit(**{field: bad}))

    def test_null_acquired_and_year_month_allowed(self):
        units.validate_units(unit(acquired=None, since="2026-12"))
        units.validate_units(unit(acquired="2026-11"))

    def test_since_cannot_be_null(self):
        with self.assertRaisesRegex(ValueError, r"units\.U-1\.since"):
            units.validate_units(unit(since=None))

    def test_history_dates_checked(self):
        h = [{"at": "2026", "where": "on_order", "by": "operator"}]
        with self.assertRaisesRegex(ValueError, r"history\[0\]\.at"):
            units.validate_units(unit(history=h))

    def test_status(self):
        with self.assertRaisesRegex(ValueError, "status must be one of"):
            units.validate_units(unit(status="fine"))
        for s in units.STATUSES:
            units.validate_units(unit(status=s))

    def test_where_forms(self):
        for ok in ("on_order", {"robot": "ev3-base", "port": "4"}, {"shelf": "A2"}, {"desk": "the operator's"}):
            units.validate_units(unit(where=ok))
        for bad in ("shelf", None, {"robot": "ev3-base"}, {"desk": ""}, {"moon": "x"}):
            with self.assertRaisesRegex(ValueError, r"units\.U-1\.where"):
                units.validate_units(unit(where=bad))

    def test_factory_calibration(self):
        good = {"file": "c.json", "sha256": "a" * 64, "read_at": "2026-12-15"}
        units.validate_units(unit(factory_calibration=good))
        units.validate_units(unit(factory_calibration=None))
        for k, bad in (("sha256", "abc"), ("sha256", "A" * 64), ("read_at", "2026"), ("file", "")):
            with self.assertRaisesRegex(ValueError, rf"factory_calibration\.{k}"):
                units.validate_units(unit(factory_calibration={**good, k: bad}))
        with self.assertRaisesRegex(ValueError, "factory_calibration: file is required"):
            units.validate_units(unit(factory_calibration={"sha256": "a" * 64, "read_at": "2026-12-15"}))

    def test_a_null_hash_needs_its_reason_and_a_reason_needs_a_null_hash(self):
        good = {"file": "f", "sha256": None, "sha256_reason": "not yet read by the reader", "read_at": "2026-12-15"}
        units.validate_units(unit(factory_calibration=good))
        with self.assertRaisesRegex(ValueError, "sha256_reason"):
            units.validate_units(unit(factory_calibration={k: v for k, v in good.items() if k != "sha256_reason"}))
        with self.assertRaisesRegex(ValueError, "only for a null sha256"):
            units.validate_units(unit(factory_calibration={**good, "sha256": "a" * 64}))

    def test_the_fixtures_d435f_hash_is_not_recorded_so_its_check_is_not_stale(self):
        from outpost_workshop import desk
        rec = units.load_units(FIXTURE)["D435F-1"]
        self.assertIsNone(rec["factory_calibration"]["sha256"])
        s = desk.stale_check(rec, {"firmware": rec["firmware"]}, "f" * 64)
        self.assertEqual((s["stale"], [c["state"] for c in s["checks"]]), (False, ["same", "not_recorded"]))

    def test_calibration_entry_shape(self):
        with self.assertRaisesRegex(ValueError, r"calibration\.x: evidence is required"):
            units.validate_units(unit(calibration={"x": {"value": 1}}))

    def test_load_names_the_file(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            raw = copy.deepcopy(unit())
            raw["U-1"]["status"] = "fine"
            p = Path(d) / "units.json"
            p.write_text(json.dumps(raw))
            with self.assertRaisesRegex(ValueError, r"units\.json\.U-1\.status"):
                units.load_units(p)


class AgainstTheCatalog(unittest.TestCase):
    def test_unknown_sensor_refused_naming_the_unit_and_the_sensor(self):
        with self.assertRaisesRegex(ValueError, r"U-1.*'nxt-us'.*no page"):
            units.validate_units(unit(sensor="nxt-us"), sensor_ids={"oak", "d435"})

    def test_without_ids_the_sensor_is_not_checked(self):
        units.validate_units(unit(sensor="nxt-us"))

    def test_removing_a_page_fails_the_unit_that_names_it(self):
        raw = units.load_units(FIXTURE)
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            root = Path(d)
            for sid in ("oak", "d435"):
                (root / sid).mkdir()
                (root / sid / "sensor.json").write_text((SENSORS / sid / "sensor.json").read_text())
            units.validate_units(raw, sensor_ids=set(sensorpage.catalog(root)))
            (root / "oak" / "sensor.json").unlink()
            (root / "oak").rmdir()
            with self.assertRaisesRegex(ValueError, r"OAK-1.*'oak'.*no page"):
                units.validate_units(raw, sensor_ids=set(sensorpage.catalog(root)))

    def test_adding_a_page_makes_a_unit_valid_with_no_code_change(self):
        raw = unit(sensor="tof")
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            root = Path(d)
            with self.assertRaisesRegex(ValueError, r"'tof'.*no page"):
                units.validate_units(raw, sensor_ids=set(sensorpage.catalog(root)))
            (root / "tof").mkdir()
            (root / "tof" / "sensor.json").write_text(json.dumps(
                {"sensor_version": 1, "revision": 1, "id": "tof", "name": "ToF", "maker": "M", "status": "draft", "provides": [{"kind": "tof8x8", "id": "grid"}],
                 "documents": [], "facts": {}, "pictures": [], "sim": {}, "settings": {"navigator": {}, "driver": {}}}))
            units.validate_units(raw, sensor_ids=set(sensorpage.catalog(root)))


if __name__ == "__main__":
    unittest.main()

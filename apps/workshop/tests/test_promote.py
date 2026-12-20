"""Promote (RFC-0046 amendment A4 and A5 step 3, CAT-4): a draft page's facts compared with a unit's report, and the one edit that makes the page verified.
Every catalog here is a temporary folder: the repository's `sensors/` is never written."""
import copy
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from outpost_workshop import api, catalogs, promote, sensorpage
from outpost_workshop.server import WorkshopServer
from test_app import page

REPORT_DATE = "2026-12-18"


def fact(value, unit=None, **over):
    return {"value": value, "unit": unit, "source": "https://x", "quote": "q", "read_at": "2026-12-16", "official": True, **over}


def ranger(pid="rng", **over):
    """A draft page of a depth camera whose facts name terms (and two that name none)."""
    p = page(pid, kind="depth_image", driver="fake", match={"model": "FakeCam"}, facts={
        "baseline_m": fact(0.05, "m", term="depth.baseline_m"),
        "has_projector": fact(False, term="emitter.present"),
        "imu_part": fact("BMI270", term="imu.part"),
        "wavelength_m": fact(8.5e-7, "m", term="emitter.wavelength_m", tolerance=2e-8),
        "frame_rates_hz": fact([30, 60], "Hz", term="rate.modes_hz"),
        "colour_fov_deg": fact(69, "deg"),
        "dust_rating": fact("IP5", term="firmware.version"),
    })
    p.update(over)
    return p


def report(**over):
    r = {"report_version": 1, "date": REPORT_DATE, "serial": "serial removed", "note": "n", "pass": True,
         "driver": {"name": "fake", "api": 1, "kinds": ["depth_image"]}, "device": {"maker": "Fake", "model": "FakeCam", "firmware": "1.0.0", "usb_vid": None, "usb_pid": None},
         "capabilities": {"depth.baseline_m": {"value": 0.0505, "origin": "device"}, "emitter.present": {"value": False, "origin": "device"},
                          "imu.part": {"value": "BMI270", "origin": "device"}, "wavelength_m": {"value": 1, "origin": "device"},
                          "emitter.wavelength_m": {"value": 8.6e-7, "origin": "device"}, "rate.modes_hz": {"value": [30, 60], "origin": "device"}},
         "checks": [{"name": "serial before open", "ok": True, "seen": "'x'", "why": ""}]}
    r.update(over)
    return r


class Compare(unittest.TestCase):
    def rows(self, p, r=None):
        return {x["fact"]: x for x in promote.compare(p, r or report())}

    def test_each_fact_is_agree_differ_not_reported_or_not_checkable(self):
        rows = self.rows(ranger())
        self.assertEqual({k: v["status"] for k, v in rows.items()}, {
            "baseline_m": "agree", "has_projector": "agree", "imu_part": "agree", "wavelength_m": "agree", "frame_rates_hz": "agree",
            "colour_fov_deg": "not_checkable", "dust_rating": "not_reported"})
        self.assertEqual((rows["baseline_m"]["page"], rows["baseline_m"]["device"]), (0.05, 0.0505))

    def test_a_number_within_two_percent_agrees_and_beyond_it_differs_with_both_values(self):
        within = self.rows(ranger(facts={"b": fact(1.0, "m", term="depth.baseline_m")}), report(capabilities={"depth.baseline_m": {"value": 1.02}}))["b"]
        beyond = self.rows(ranger(facts={"b": fact(1.0, "m", term="depth.baseline_m")}), report(capabilities={"depth.baseline_m": {"value": 1.0201}}))["b"]
        self.assertEqual(within["status"], "agree")
        self.assertEqual((beyond["status"], beyond["page"], beyond["device"]), ("differ", 1.0, 1.0201))

    def test_a_facts_own_tolerance_replaces_the_two_percent_and_is_in_the_facts_unit(self):
        p = ranger(facts={"w": fact(8.5e-7, "m", term="emitter.wavelength_m", tolerance=2e-8)})
        self.assertEqual(self.rows(p, report(capabilities={"emitter.wavelength_m": {"value": 8.69e-7}}))["w"]["status"], "agree")  # 1.9e-8 off: more than 2 % of 8.5e-7 is 1.7e-8
        self.assertEqual(self.rows(p, report(capabilities={"emitter.wavelength_m": {"value": 8.71e-7}}))["w"]["status"], "differ")

    def test_booleans_strings_and_lists_compare_exactly(self):
        caps = {"emitter.present": {"value": True}, "imu.part": {"value": "bmi270"}, "rate.modes_hz": {"value": [30]}}
        rows = self.rows(ranger(facts={"a": fact(False, term="emitter.present"), "b": fact("BMI270", term="imu.part"), "c": fact([30, 60], "Hz", term="rate.modes_hz")}), report(capabilities=caps))
        self.assertEqual({k: v["status"] for k, v in rows.items()}, {"a": "differ", "b": "differ", "c": "differ"})

    def test_a_number_against_a_per_mode_list_agrees_only_when_every_mode_agrees(self):
        p = page("scn", kind="scan2d", facts={"range_max_m": fact(12, "m", term="scan.range_max_m")})
        status = lambda device: promote.compare(p, report(capabilities={"scan.range_max_m": {"value": device, "origin": "device"}}))[0]["status"]  # noqa: E731
        self.assertEqual((status([12]), status([12.1]), status([12, 12]), status([12, 8]), status([])), ("agree", "agree", "agree", "differ", "differ"))
        self.assertEqual(status("12"), "differ")

    def test_a_boolean_is_never_a_number(self):
        rows = self.rows(ranger(facts={"a": fact(1, "m", term="depth.baseline_m")}), report(capabilities={"depth.baseline_m": {"value": True}}))
        self.assertEqual(rows["a"]["status"], "differ")

    def test_a_term_the_device_did_not_report_is_not_reported_and_a_fact_with_no_term_is_not_checkable(self):
        rows = self.rows(ranger(), report(capabilities={}))
        self.assertEqual({v["status"] for k, v in rows.items() if k != "colour_fov_deg"}, {"not_reported"})
        self.assertEqual(rows["colour_fov_deg"]["status"], "not_checkable")


class Terms(unittest.TestCase):
    def check(self, p):
        sensorpage.validate_sensor(p)

    def test_a_term_of_the_common_block_or_of_a_kind_the_page_provides_is_accepted(self):
        self.check(ranger())

    def test_a_term_that_is_not_in_the_vocabulary_is_refused(self):
        with self.assertRaisesRegex(ValueError, r"sensor\.facts\.f\.term: 'depth.nope' is not a term"):
            self.check(page(kind="depth_image", facts={"f": fact(1, "m", term="depth.nope")}))

    def test_a_term_of_a_kind_the_page_does_not_provide_is_refused(self):
        with self.assertRaisesRegex(ValueError, r"'emitter.present' is not a term"):
            self.check(page(kind="range", facts={"f": fact(False, term="emitter.present")}))

    def test_the_value_must_be_of_the_terms_type_and_a_number_in_its_unit(self):
        with self.assertRaisesRegex(ValueError, r"is not a bool, the type of the term emitter.present"):
            self.check(page(kind="depth_image", facts={"f": fact(1, term="emitter.present")}))
        with self.assertRaisesRegex(ValueError, r"unit is 'cm', the term depth.baseline_m is in 'm'"):
            self.check(page(kind="depth_image", facts={"f": fact(5, "cm", term="depth.baseline_m")}))

    def test_a_number_may_name_a_per_mode_list_term_and_no_other_type(self):
        self.check(page(kind="scan2d", facts={"f": fact(12, "m", term="scan.range_max_m")}))
        with self.assertRaisesRegex(ValueError, r"is not a list, the type of the term scan.modes"):
            self.check(page(kind="scan2d", facts={"f": fact("Standard", term="scan.modes")}))

    def test_a_tolerance_needs_a_term_a_number_value_and_is_above_zero(self):
        for bad, why in (({"value": 1, "unit": "m", "tolerance": 0.1}, r"names its term"),
                         ({"value": 1, "unit": "m", "term": "depth.baseline_m", "tolerance": 0}, r"tolerance must be a number above 0"),
                         ({"value": 1, "unit": "m", "term": "depth.baseline_m", "tolerance": "x"}, r"tolerance must be a number above 0")):
            with self.subTest(bad), self.assertRaisesRegex(ValueError, why):
                self.check(page(kind="depth_image", facts={"f": fact(**bad)}))

    def test_verified_may_carry_differences_and_each_names_its_fact_and_term(self):
        ok = {"at": "2026-12-18", "by": "A", "check": "check-2026-12-18.json"}
        self.check(page(status="verified", verified={**ok, "differences": [{"fact": "f", "term": "t", "page": 1, "device": 2}]}))
        with self.assertRaisesRegex(ValueError, r"differences\[0\]: device is required"):
            self.check(page(status="verified", verified={**ok, "differences": [{"fact": "f", "term": "t", "page": 1}]}))


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.shared, self.private, self.other = self.root / "shared" / "sensors", self.root / "private", self.root / "other"
        for folder in (self.shared, self.private / "sensors", self.other / "sensors"):
            folder.mkdir(parents=True)
        (self.root / "units.json").write_text("{}")
        self.reports = self.root / "reports"
        self.reports.mkdir()
        self.w = api.Workshop(self.shared, self.root / "units.json", catalogs=catalogs.Catalogs(self.shared, self.private, [self.other]))
        self.addCleanup(self.w.close)

    def put(self, raw, where="private"):
        folder = {"private": self.private / "sensors", "other": self.other / "sensors", "shared": self.shared}[where] / raw["id"]
        folder.mkdir()
        (folder / "sensor.json").write_text(json.dumps(raw, indent=2) + "\n")
        return folder

    def report_file(self, r=None, name="report.json"):
        f = self.reports / name
        f.write_text(json.dumps(r or report(), indent=2))
        return str(f)


class ReadReport(Base):
    def test_a_file_that_is_not_there_says_so_and_nothing_else(self):
        with self.assertRaises(promote.PromoteError) as e:
            promote.read_report(self.reports / "none.json")
        self.assertRegex(str(e.exception), r"none\.json is not a file$")

    def test_a_file_that_is_not_json_says_so(self):
        f = self.reports / "x.json"
        f.write_text("{")
        with self.assertRaisesRegex(promote.PromoteError, r"x\.json is not JSON"):
            promote.read_report(f)


class PromoteWrites(Base):
    def test_a_draft_in_the_private_catalog_becomes_verified_with_two_keys_and_the_check_file(self):
        folder = self.put(page("rng", kind="depth_image", driver="fake", match={"model": "FakeCam"}, facts={"b": fact(0.05, "m", term="depth.baseline_m")}))
        before_text, before = (folder / "sensor.json").read_text(), json.loads((folder / "sensor.json").read_text())
        path = self.report_file()
        out = self.w.promote("rng", {"report": path, "by": "Ada"})
        verified = {"at": REPORT_DATE, "by": "Ada", "check": f"check-{REPORT_DATE}.json"}
        after_text, after = (folder / "sensor.json").read_text(), json.loads((folder / "sensor.json").read_text())
        self.assertEqual(after, {**before, "status": "verified", "verified": verified})
        old, new = before_text.splitlines(), after_text.splitlines()
        self.assertEqual([x for x in new if x not in old], ['  "status": "verified",', f'  "verified": {json.dumps(verified)},'])
        self.assertEqual([x for x in old if x not in new], ['  "status": "draft",'])
        self.assertEqual((folder / f"check-{REPORT_DATE}.json").read_bytes(), Path(path).read_bytes())
        self.assertEqual(sorted(p.name for p in folder.iterdir()), [f"check-{REPORT_DATE}.json", "sensor.json"])
        self.assertEqual(sensorpage.load_sensor(folder / "sensor.json")["status"], "verified")  # the page's own rules, the check file included
        self.assertEqual(out["next"], f"commit this change in {self.private}")
        self.assertEqual((out["sensor"], out["page"]["status"], out["page"]["badge"], out["page"]["catalog"]), ("rng", "verified", "ok", "private"))
        self.assertEqual(self.w.sensors_list()["problems"], [])

    def test_the_comparison_writes_nothing_and_lists_every_fact(self):
        folder = self.put(ranger())
        before = (folder / "sensor.json").read_bytes()
        out = self.w.promote_compare("rng", {"report": self.report_file()})
        self.assertEqual(out["counts"], {"agree": 5, "differ": 0, "not_reported": 1, "not_checkable": 1})
        self.assertEqual(out["would_write"]["check"], f"check-{REPORT_DATE}.json")
        self.assertEqual((folder / "sensor.json").read_bytes(), before)
        self.assertEqual([p.name for p in folder.iterdir()], ["sensor.json"])

    def test_differences_are_refused_until_the_person_accepts_them_and_then_listed_in_the_verified_block(self):
        folder = self.put(ranger(facts={"b": fact(0.07, "m", term="depth.baseline_m")}))
        path = self.report_file()
        with self.assertRaises(api.ApiError) as e:
            self.w.promote("rng", {"report": path, "by": "Ada"})
        self.assertEqual((e.exception.status, e.exception.code), (409, "differences"))
        self.assertEqual([p.name for p in folder.iterdir()], ["sensor.json"])
        self.w.promote("rng", {"report": path, "by": "Ada", "accept_differences": True})
        page_now = json.loads((folder / "sensor.json").read_text())
        self.assertEqual(page_now["verified"]["differences"], [{"fact": "b", "term": "depth.baseline_m", "page": 0.07, "device": 0.0505}])
        self.assertEqual(page_now["facts"]["b"]["value"], 0.07)  # a fact is never changed by promoting

    def test_a_report_that_did_not_pass_cannot_promote(self):
        folder = self.put(ranger())
        bad = report(**{"pass": False, "checks": [{"name": "stream depth: frame dtype", "ok": False, "seen": "'int32'", "why": "w"}]})
        with self.assertRaises(api.ApiError) as e:
            self.w.promote("rng", {"report": self.report_file(bad), "by": "Ada"})
        self.assertEqual(e.exception.code, "report_failed")
        self.assertIn("stream depth: frame dtype", e.exception.message)
        self.assertEqual([p.name for p in folder.iterdir()], ["sensor.json"])
        self.assertEqual(json.loads((folder / "sensor.json").read_text())["status"], "draft")

    def test_a_page_in_another_persons_catalog_cannot_be_promoted(self):
        folder = self.put(ranger(), "other")
        before = (folder / "sensor.json").read_bytes()
        for call, body in ((self.w.promote, {"report": self.report_file(), "by": "Ada"}), (self.w.promote_compare, {"report": self.report_file()})):
            with self.assertRaises(api.ApiError) as e:
                call("rng", body)
            self.assertEqual((e.exception.status, e.exception.code), (403, "read_only_catalog"))
        self.assertEqual((folder / "sensor.json").read_bytes(), before)
        self.assertEqual([p.name for p in folder.iterdir()], ["sensor.json"])

    def test_the_shared_catalog_is_written_where_the_page_lives(self):
        folder = self.put(ranger(), "shared")
        out = self.w.promote("rng", {"report": self.report_file(), "by": "Ada", "accept_differences": True})
        self.assertEqual((folder / f"check-{REPORT_DATE}.json").is_file(), True)
        self.assertEqual(out["catalog"], "shared")
        self.assertEqual(out["next"], f"commit this change in {self.shared.parent}")

    def test_a_page_that_is_not_a_draft_a_report_of_another_device_and_a_missing_name_are_refused(self):
        self.put(ranger("done", status="verified", verified={"at": "2026-12-01", "by": "B", "check": "c.json"}))
        (self.private / "sensors" / "done" / "c.json").write_text("{}")
        self.put(ranger("rng"))
        path = self.report_file()
        for sid, body, code in (("done", {"report": path, "by": "A"}, "not_a_draft"),
                                ("rng", {"report": self.report_file(report(device={"maker": "X", "model": "Other"}), "o.json"), "by": "A"}, "wrong_device"),
                                ("rng", {"report": self.report_file(report(driver={"name": "oak"}), "d.json"), "by": "A"}, "wrong_device"),
                                ("rng", {"report": path, "by": " "}, "bad_request"),
                                ("rng", {"report": "relative.json", "by": "A"}, "bad_report"),
                                ("rng", {"report": str(self.reports / "none.json"), "by": "A"}, "bad_report"),
                                ("rng", {"report": self.report_file(report(serial="AB12"), "s.json"), "by": "A"}, "bad_report"),
                                ("nope", {"report": path, "by": "A"}, "not_found")):
            with self.subTest(sid, code=code), self.assertRaises(api.ApiError) as e:
                self.w.promote(sid, body)
            self.assertEqual(e.exception.code, code)
        self.assertEqual(json.loads((self.private / "sensors" / "rng" / "sensor.json").read_text())["status"], "draft")

    def test_another_report_already_in_the_folder_is_not_overwritten(self):
        folder = self.put(ranger())
        (folder / f"check-{REPORT_DATE}.json").write_text("older")
        with self.assertRaises(api.ApiError) as e:
            self.w.promote("rng", {"report": self.report_file(), "by": "Ada", "accept_differences": True})
        self.assertEqual(e.exception.code, "check_exists")
        self.assertEqual((folder / f"check-{REPORT_DATE}.json").read_text(), "older")
        self.assertEqual(json.loads((folder / "sensor.json").read_text())["status"], "draft")

    def test_a_page_laid_out_on_one_line_is_not_rewritten(self):
        folder = self.put(ranger())
        (folder / "sensor.json").write_text(json.dumps(ranger()))
        with self.assertRaises(api.ApiError) as e:
            self.w.promote("rng", {"report": self.report_file(), "by": "Ada", "accept_differences": True})
        self.assertEqual((e.exception.status, e.exception.code), (422, "layout"))


class OverHttp(Base):
    def test_compare_then_promote_by_post(self):
        self.put(page("rng", kind="depth_image", facts={"b": fact(0.05, "m", term="depth.baseline_m")}))
        server = WorkshopServer(0, self.w)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close()))

        def post(path, body):
            req = urllib.request.Request(f"http://127.0.0.1:{server.port}/api/v1/sensors/rng/{path}", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, json.load(r)
            except urllib.error.HTTPError as e:
                return e.code, json.load(e)

        path = self.report_file()
        status, body = post("compare", {"report": path})
        self.assertEqual((status, body["counts"]["agree"]), (200, 1))
        status, body = post("promote", {"report": path})
        self.assertEqual((status, body["error"]["code"]), (400, "bad_request"))
        status, body = post("promote", {"report": path, "by": "Ada"})
        self.assertEqual((status, body["promoted"]), (200, True))


if __name__ == "__main__":
    unittest.main()

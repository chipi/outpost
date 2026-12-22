"""The RPLIDAR C1 at the Workshop's desk, against a stand-in for a reader over a C1: a scan stream, no settings, no calibration, a device that says how it was found. The
same flow against a reader over the fake C1 on a pseudo-terminal is `test_workshop_pages.py`. Standard library only."""
import json
import shutil
import unittest
from pathlib import Path

from outpost_workshop import desk
from test_app import REPO_SENSORS, page, unit
import test_desk

C1_MODEL = "RPLIDAR model 0x41"
FOUND = "found as a candidate because its USB-serial bridge has the ids 10C4:EA60: a filter, not an identity"


class C1Fake(test_desk.ControlFake):
    """A reader over one C1: a `scan2d` stream, no settings, an empty calibration (the protocol read has none)."""

    def __init__(self, found_by=FOUND, **kw):
        super().__init__(model=C1_MODEL, **kw)
        self.calibration, self.found_by = {}, found_by

    def answer(self, me, req):
        method = req["method"]
        if method == "device.settings":
            return {"jsonrpc": "2.0", "id": req.get("id"), "result": []}
        if method == "streams.list":
            scan = {"name": "scan", "kind": "scan2d", "width": 360, "height": 2, "fps": 10, "encoding": "32FC1"}
            return {"jsonrpc": "2.0", "id": req.get("id"), "result": {"offered": [scan], "available": {"scan": [scan]}, "active": []}}
        reply = super().answer(me, req)
        if method == "devices.list" and self.found_by:
            reply["result"][0]["found_by"] = self.found_by
        return reply


class Lidar(test_desk.Desk):
    def setUp(self):
        super().setUp()
        raw = json.loads((REPO_SENSORS / "lidar" / "sensor.json").read_text())
        self.put_page(raw)
        shutil.copytree(REPO_SENSORS / "lidar", self.sensors / "lidar", dirs_exist_ok=True)  # the page's pictures are files of its folder
        self.units_file.write_text(json.dumps({"T-1": unit("tst")}))

    def offers(self):
        status, body = self.j("/api/v1/discover")
        self.assertEqual(status, 200)
        return body["offers"]

    def test_the_c1_page_matches_the_c_series_model_string_and_no_other_rplidar(self):
        page_ = json.loads((REPO_SENSORS / "lidar" / "sensor.json").read_text())
        self.assertTrue(desk.model_matches(page_, {"model": C1_MODEL}))
        self.assertFalse(desk.model_matches(page_, {"model": "RPLIDAR model 0x18"}))
        self.assertFalse(desk.model_matches(page_, {"model": "OAK-D-LITE-AF"}))

    def test_a_c1_is_offered_as_a_new_unit_that_says_how_it_was_found_and_has_no_calibration_to_record(self):
        before = self.units_file.read_text()
        self.start_with(C1Fake(serial="A0A1A2A3", firmware="1.02"))
        (o,) = self.offers()
        self.assertEqual((o["offer"], o["sensor"]["id"], o["needs"]), ("new_unit", "lidar", ["label", "where"]))
        self.assertEqual(o["found_by"], FOUND)  # the USB ids are a candidate filter, and the offer says so
        self.assertEqual(o["found_by_kind"], "usb")  # the one word the page puts beside the device, so it parses no sentence
        self.assertIn(f"how it was found: {FOUND}", o["draft"]["notes"])
        self.assertNotIn("factory_calibration", o["draft"])
        self.assertEqual((o["draft"]["serial"], o["draft"]["firmware"]), ("A0A1A2A3", "1.02"))
        self.assertEqual(self.units_file.read_text(), before)

    def test_accepting_it_with_its_reader_saves_no_calibration_file_and_the_unit_is_listed(self):
        self.start_with(C1Fake(serial="A0A1A2A3"))
        (o,) = self.offers()
        status, body = self.post("/api/v1/units", {"label": "LIDAR-1", "unit": {**o["draft"], "where": {"desk": "the Mac"}}, "reader": o["reader"]})
        self.assertEqual(status, 201, body)
        saved = json.loads(self.units_file.read_text())["LIDAR-1"]
        self.assertNotIn("factory_calibration", saved)
        self.assertEqual([p.name for p in self.units_file.parent.glob("*.json")], ["units.json"])  # no calibration file beside it

    def test_the_stale_check_compares_the_firmware_and_says_the_device_has_no_calibration(self):
        self.start_with(C1Fake(serial="A0A1A2A3", firmware="1.02"))
        (o,) = self.offers()
        self.units_file.write_text(json.dumps({"LIDAR-1": {**unit("lidar", serial="A0A1A2A3", firmware="1.02"), "history": []}}))
        live = self.j("/api/v1/units/LIDAR-1/live")[1]
        checks = {c["name"]: c["state"] for c in live["stale"]["checks"]}
        self.assertEqual((live["stale"]["stale"], checks), (False, {"firmware": "same", "calibration": "none"}))
        self.units_file.write_text(json.dumps({"LIDAR-1": {**unit("lidar", serial="A0A1A2A3", firmware="1.01"), "history": []}}))
        live = self.j("/api/v1/units/LIDAR-1/live")[1]
        self.assertEqual((live["stale"]["stale"], len(live["stale"]["reasons"])), (True, 1))  # a firmware that changed is still caught

    def test_a_device_with_no_calibration_whose_record_holds_a_hash_is_not_called_none(self):
        s = desk.stale_check({"firmware": "1", "factory_calibration": {"file": "f", "sha256": "a" * 64, "read_at": "2026-12-15"}}, {"firmware": "1"}, None, no_calibration=True)
        self.assertEqual([c["state"] for c in s["checks"]], ["same", "not_read"])

    def test_a_preset_of_no_settings_is_refused(self):
        self.start_with(C1Fake())
        status, body = self.post("/api/v1/presets", {"sensor": "lidar", "settings": {}, "reader": "r1"})
        self.assertEqual((status, body["error"]["code"]), (422, "invalid_preset"))
        self.assertIn("non-empty", body["error"]["message"])

    def test_a_reader_that_does_not_say_how_it_found_the_device_gives_an_offer_without_it(self):
        self.start_with(C1Fake(found_by=None))
        (o,) = self.offers()
        self.assertNotIn("found_by", o)
        self.assertNotIn("found_by_kind", o)  # a device nothing said how it was found is not given a word for it


if __name__ == "__main__":
    unittest.main()

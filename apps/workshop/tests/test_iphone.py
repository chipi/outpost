"""The iPhone at the Workshop's desk, against a stand-in for a reader over a phone: five streams (colour, depth, depth confidence, IMU, pose), no settings, an empty calibration,
a device named by its address. The same flow against a real reader over the phone simulator is `test_workshop_pages.py`. Standard library only."""
import json
import shutil
import unittest

from outpost_workshop import desk
from test_app import REPO_SENSORS, unit
import test_desk

MODEL = "iPhone16,1"
ADDRESS = "192.168.1.20:8765"
FOUND = "named by the address it was started with (--serial); the driver does not look for phones, so this is the operator's word, not a discovery"
STREAMS = [{"name": n, "kind": k, "width": w, "height": h, "fps": 30, "encoding": e} for n, k, w, h, e in (
    ("color", "image", 64, 48, "jpeg"), ("depth", "depth_image", 32, 24, "16UC1"), ("depth_confidence", "depth_confidence", 32, 24, "mono8"),
    ("imu", "imu", 0, 0, "outpost.Imu"), ("pose", "odometry", 0, 0, "foxglove.PoseInFrame"))]


class PhoneFake(test_desk.ControlFake):
    """A reader over one phone: the model the app sends, the address as its serial, the OS as its firmware, no settings, an empty calibration."""

    def __init__(self, os_version="18.2", **kw):
        super().__init__(model=MODEL, serial=ADDRESS, firmware=os_version, **kw)
        self.calibration = {}

    def answer(self, me, req):
        method = req["method"]
        if method == "device.settings":
            return {"jsonrpc": "2.0", "id": req.get("id"), "result": []}
        if method == "streams.list":
            return {"jsonrpc": "2.0", "id": req.get("id"), "result": {"offered": STREAMS, "available": {s["name"]: [s] for s in STREAMS}, "active": []}}
        reply = super().answer(me, req)
        if method == "devices.list":
            reply["result"][0]["found_by"] = FOUND
        return reply


class IPhone(test_desk.Desk):
    def setUp(self):
        super().setUp()
        self.put_page(json.loads((REPO_SENSORS / "iphone15pro" / "sensor.json").read_text()))
        shutil.copytree(REPO_SENSORS / "iphone15pro", self.sensors / "iphone15pro", dirs_exist_ok=True)  # the page's pictures are files of its folder
        self.units_file.write_text(json.dumps({"T-1": unit("tst")}))

    def offers(self):
        status, body = self.j("/api/v1/discover")
        self.assertEqual(status, 200)
        return body["offers"]

    def test_the_page_matches_the_15_pro_identifier_and_the_simulators_and_no_other_model(self):
        page = json.loads((REPO_SENSORS / "iphone15pro" / "sensor.json").read_text())
        self.assertTrue(desk.model_matches(page, {"model": MODEL}))
        self.assertTrue(desk.model_matches(page, {"model": "iPhone16,1 (sim)"}))
        self.assertFalse(desk.model_matches(page, {"model": "iPhone16,2"}))
        self.assertFalse(desk.model_matches(page, {"model": "RPLIDAR model 0x41"}))

    def test_a_phone_is_offered_as_a_new_unit_with_its_address_as_serial_no_calibration_and_how_it_was_found(self):
        before = self.units_file.read_text()
        self.start_with(PhoneFake())
        (o,) = self.offers()
        self.assertEqual((o["offer"], o["sensor"]["id"], o["needs"]), ("new_unit", "iphone15pro", ["label", "where"]))
        self.assertEqual(o["found_by"], FOUND)
        self.assertEqual(o["found_by_kind"], "named")
        self.assertEqual((o["draft"]["serial"], o["draft"]["firmware"]), (ADDRESS, "18.2"))
        self.assertNotIn("factory_calibration", o["draft"])
        self.assertIn("modes offered: color 64 x 48", o["draft"]["notes"])
        self.assertEqual(self.units_file.read_text(), before)

    def test_the_stale_check_compares_the_os_version_and_says_the_device_has_no_calibration(self):
        self.start_with(PhoneFake(os_version="18.2"))
        self.units_file.write_text(json.dumps({"PHONE-1": {**unit("iphone15pro", serial=ADDRESS, firmware="18.2"), "history": []}}))
        live = self.j("/api/v1/units/PHONE-1/live")[1]
        self.assertEqual((live["stale"]["stale"], {c["name"]: c["state"] for c in live["stale"]["checks"]}), (False, {"firmware": "same", "calibration": "none"}))
        self.units_file.write_text(json.dumps({"PHONE-1": {**unit("iphone15pro", serial=ADDRESS, firmware="17.6"), "history": []}}))
        live = self.j("/api/v1/units/PHONE-1/live")[1]
        self.assertEqual((live["stale"]["stale"], len(live["stale"]["reasons"])), (True, 1))

    def test_a_preset_of_no_settings_is_refused(self):
        self.start_with(PhoneFake())
        status, body = self.post("/api/v1/presets", {"sensor": "iphone15pro", "settings": {}, "reader": "r1"})
        self.assertEqual((status, body["error"]["code"]), (422, "invalid_preset"))


if __name__ == "__main__":
    unittest.main()

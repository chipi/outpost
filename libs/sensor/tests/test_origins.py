"""RFC-0046 sections 3.4a and 3.6: every capability value carries its origin, the device or a maker's document quoted verbatim; a driver that declares a value
with no origin, or a document with no quote, is refused."""

import json
import unittest
from pathlib import Path

from outpost_sensor.conformance import check_device
from outpost_sensor.device import DEVICE, MakerFact, validate_origins, with_maker_facts
from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.reader import Reader

from test_control import ControlCase
from test_recorder import RecorderCase, read

FACT = MakerFact("lens.hfov_deg", 58.0, "https://example.org/fakecam-datasheet", "Horizontal field of view 58 degrees", "test data")


class TestValidate(unittest.TestCase):
    def test_device_and_a_quoted_document_are_origins(self):
        validate_origins({"a": 1, "b": 2}, {"a": DEVICE, "b": FACT.origin()})

    def test_each_rule_is_checked(self):
        caps = {"a": 1}
        cases = {
            "none for a term": ({}, "missing"),
            "one too many": ({"a": DEVICE, "b": DEVICE}, "not declared"),
            "not a string or dict": ({"a": 3}, "must be 'device'"),
            "no quote": ({"a": {"url": "https://x.org/"}}, "must be 'device'"),
            "empty quote": ({"a": {"url": "https://x.org/", "quote": " "}}, "verbatim quote"),
            "not https": ({"a": {"url": "http://x.org/", "quote": "q"}}, "https"),
            "empty locator": ({"a": {"url": "https://x.org/", "quote": "q", "locator": ""}}, "locator"),
            "not a dict": ("device", "missing"),
        }
        for label, (origins, text) in cases.items():
            with self.subTest(label), self.assertRaisesRegex(ValueError, text):
                validate_origins(caps, origins)

    def test_with_maker_facts_adds_a_value_the_device_did_not_say_and_never_overrides_one_it_did(self):
        caps, origins = with_maker_facts({"lens.hfov_deg": 70.0, "x": 1}, [FACT, MakerFact("y", 2, "https://x.org/", "q")])
        self.assertEqual((caps["lens.hfov_deg"], origins["lens.hfov_deg"]), (70.0, DEVICE))
        self.assertEqual((caps["y"], origins["y"]), (2, {"url": "https://x.org/", "quote": "q"}))


class TestTheFakeAndTheReader(ControlCase):
    def test_a_device_with_no_documents_says_device_for_every_capability(self):
        c = self.client()
        caps, origins = c.call("device.capabilities")["result"], c.call("device.origins")["result"]
        self.assertEqual(set(origins), set(caps))
        self.assertEqual(set(origins.values()), {"device"})

    def test_the_conformance_kit_checks_the_origins(self):
        check_device(FakeDevice(maker_facts=(FACT,)), timeout=5.0)

        class Bad(FakeDevice):
            def capability_origins(self):
                return {}

        with self.assertRaisesRegex(AssertionError, "missing"):
            check_device(Bad(), timeout=5.0)

    def test_a_reader_refuses_a_driver_that_declares_a_value_with_no_origin(self):
        class Bad(FakeDevice):
            def capability_origins(self):
                o = super().capability_origins()
                o.pop("identity.maker")
                return o

        with self.assertRaisesRegex(ValueError, "missing"):
            Reader(Bad(), "cam", 0)


class TestDeclaredFromADocument(ControlCase):
    def setUp(self):
        from helpers import free_reader

        self.reader, self.server = free_reader(maker_facts=(FACT,))
        self.clients = []
        self.addCleanup(self.cleanup)

    def test_the_value_is_a_capability_and_its_origin_is_the_document_with_its_quote(self):
        c = self.client()
        self.assertEqual(c.call("device.capabilities")["result"]["lens.hfov_deg"], 58.0)
        o = c.call("device.origins")["result"]
        self.assertEqual(o["lens.hfov_deg"], {"url": FACT.url, "quote": FACT.quote, "locator": "test data"})
        self.assertEqual(o["identity.maker"], "device")


class TestRecordingKeepsTheOrigins(RecorderCase):
    reader_args = {}

    def build(self, **args):
        from helpers import free_reader

        args.setdefault("recordings", self.folder)
        self.reader, self.server = free_reader(args, maker_facts=(FACT,))
        self.addCleanup(self.cleanup)

    def test_the_header_has_each_capabilitys_origin(self):
        c = self.client()
        c.call("controller.acquire")
        c.call("streams.start", names=["depth"])
        c.call("record.start", streams=["depth"])
        import time

        time.sleep(0.5)
        c.call("record.stop")
        (path,) = self.files()
        _, meta, _ = read(path)
        origins = json.loads(meta["outpost.recording"]["capability_origins"])
        self.assertEqual(origins["lens.hfov_deg"]["quote"], FACT.quote)
        self.assertEqual(set(origins), set(json.loads(meta["outpost.recording"]["capabilities"])))


class TestRealDrivers(unittest.TestCase):
    """The values the oak and realsense drivers declare from a document have a URL and a quote, for the one model the document is about, and no other model gets them."""

    def test_the_realsense_driver_declares_the_projectors_wavelength_for_the_d435f_only(self):
        import test_realsense_driver as t

        d = t.device(t.Sensor(150.0), product_id="0B07")
        caps, origins = d.capabilities(), d.capability_origins()
        self.assertEqual(caps["emitter.wavelength_m"], 8.5e-07)
        self.assertEqual(origins["emitter.wavelength_m"]["quote"], "Laser Wavelength 850nm ± 10 nm nominal @ 20°C")
        self.assertTrue(origins["emitter.wavelength_m"]["url"].startswith("https://www.realsenseai.com/"))
        self.assertEqual(origins["identity.model"], "device")
        validate_origins(caps, origins)
        other = t.device(t.Sensor(150.0), product_id="0B5C")  # another D400 model: its projector is not the document's table
        self.assertNotIn("emitter.wavelength_m", other.capabilities())

    def test_the_oak_driver_declares_the_colour_shutter_for_the_oak_d_lite_af_only(self):
        import test_oak_driver as t

        d = t.make_device(t.make_dai())
        caps, origins = d.capabilities(), d.capability_origins()
        self.assertEqual((caps["color.shutter"], origins["color.shutter"]["url"]), ("rolling", "https://docs.luxonis.com/hardware/products/OAK-D%20Lite"))
        self.assertIn("Shutter Type Rolling", origins["color.shutter"]["quote"])
        validate_origins(caps, origins)
        d._calibration.getEepromData.return_value.productName = "OAK-D-PRO"
        self.assertNotIn("color.shutter", d.capabilities())

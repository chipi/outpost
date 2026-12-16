"""The vocabulary, the Setting type, and the declarations of the three drivers (RFC-0046 section 3.4a)."""

import sys
import unittest
from unittest import mock

from outpost_sensor import vocabulary as v
from outpost_sensor.device import Setting, usb_link_kind, validate_settings
from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.vocabulary import VocabularyError, validate_capabilities

URL = "https://example.org/doc"


class TestVocabulary(unittest.TestCase):
    def test_every_term_is_well_formed(self):
        for block in (v.COMMON, *v.KIND_TERMS.values()):
            for name, t in block.items():
                self.assertEqual(name, t.name)
                self.assertIn(t.type, v.TYPES)
                self.assertTrue(t.meaning.endswith("."), name)
                self.assertEqual(bool(t.values), t.type == "enum", name)
                self.assertEqual(t.unit is not None, t.type == "number", name)

    def test_the_kinds_are_the_rfcs(self):
        self.assertEqual(
            set(v.KIND_TERMS),
            {"depth_image", "image", "scan2d", "tof8x8", "range", "imu", "gyro", "colour", "touch", "detections", "odometry"},
        )

    def test_detections_is_a_readers_kind_and_touch_is_not(self):
        from outpost_sensor.device import KINDS

        self.assertIn("touch", v.KIND_TERMS)
        self.assertIn("detections", v.KIND_TERMS)
        self.assertNotIn("touch", KINDS)
        self.assertIn("detections", KINDS)  # V7: the reader publishes and records it

    def test_the_rfc_terms_are_present(self):
        self.assertTrue({"identity.usb_vid", "link.kind", "time.latency_ms", "calibration.restore_factory", "record.native"} <= set(v.COMMON))
        self.assertTrue({"emitter.power", "depth.method", "align.depth_to_color", "compute.inference"} <= set(v.DEPTH_IMAGE))
        self.assertTrue({"scan.zero_angle", "targets_per_zone", "range.no_target_value", "gyro.reset", "light.on"} <= {
            n for k in ("scan2d", "tof8x8", "range", "gyro", "colour") for n in v.KIND_TERMS[k]})
        self.assertTrue({"model.sha256", "touch.debounce_ms", "odometry.covariance"} <= {
            n for k in ("detections", "touch", "odometry") for n in v.KIND_TERMS[k]})

    def test_a_valid_declaration_passes(self):
        validate_capabilities({"identity.maker": "X", "emitter.present": False, "depth.baseline_m": 0.05}, ["depth_image"])

    def test_an_unknown_term_is_refused(self):
        with self.assertRaisesRegex(VocabularyError, "'emitter.colour' is not in the vocabulary"):
            validate_capabilities({"emitter.colour": "red"}, ["depth_image"])

    def test_a_term_of_a_kind_the_driver_does_not_declare_is_refused(self):
        with self.assertRaisesRegex(VocabularyError, r"'scan.method' belongs to the kind\(s\) \['scan2d'\], which the driver does not declare"):
            validate_capabilities({"scan.method": "triangulation"}, ["depth_image"])
        validate_capabilities({"scan.method": "triangulation"}, ["depth_image", "scan2d"])

    def test_a_wrong_type_is_refused(self):
        for caps, message in (
            ({"emitter.present": "yes"}, "not a bool"),
            ({"depth.method": "magic"}, "not one of"),
            ({"depth.method": 3}, "not one of"),
            ({"depth.baseline_m": "50 mm"}, "not a number"),
            ({"depth.baseline_m": True}, "not a number"),
            ({"depth.baseline_m": float("nan")}, "not a number"),
            ({"identity.maker": ""}, "not a text"),
            ({"rate.modes_hz": 30}, "not a list"),
        ):
            with self.subTest(caps), self.assertRaisesRegex(VocabularyError, message):
                validate_capabilities(caps, ["depth_image"])

    def test_an_unknown_kind_is_refused(self):
        with self.assertRaisesRegex(VocabularyError, "no vocabulary for kind 'sonar'"):
            validate_capabilities({}, ["sonar"])

    def test_capabilities_must_be_a_dict(self):
        with self.assertRaisesRegex(VocabularyError, "must be a dict"):
            validate_capabilities([("a", 1)], ["image"])

    def test_a_name_two_kinds_define_takes_either_definition(self):
        validate_capabilities({"range.max_m": 2.5}, ["range"])
        validate_capabilities({"range.max_m": [2.5, 4.0]}, ["tof8x8"])
        with self.assertRaises(VocabularyError):
            validate_capabilities({"range.max_m": "far"}, ["range"])

    def test_the_error_is_a_value_error(self):
        self.assertTrue(issubclass(VocabularyError, ValueError))


def enum(**kw):
    return Setting(**{"name": "s", "type": "enum", "value": "a", "what": "w", "source": URL, "values": ("a", "b"), **kw})


def rng(**kw):
    return Setting(**{"name": "s", "type": "range", "value": 1.0, "what": "w", "source": URL, "unit": "mm", "minimum": 0.0, "maximum": 10.0, "step": 0.5, **kw})


class TestSetting(unittest.TestCase):
    def test_valid_settings(self):
        Setting("s", "bool", True, "w", URL)
        enum()
        rng()
        rng(step=None, value=3.14159)

    def test_an_enum_value_outside_its_values_is_refused(self):
        with self.assertRaisesRegex(ValueError, r"setting 's': 'c' is not one of \['a', 'b'\]"):
            enum(value="c")
        with self.assertRaisesRegex(ValueError, "needs its values"):
            enum(values=())
        with self.assertRaisesRegex(ValueError, "needs its values"):
            enum(values=["a"])

    def test_a_range_off_step_or_out_of_bounds_is_refused(self):
        with self.assertRaisesRegex(ValueError, "not on the step 0.5"):
            rng(value=1.2)
        with self.assertRaisesRegex(ValueError, "outside 0.0 to 10.0 mm"):
            rng(value=10.5)
        with self.assertRaisesRegex(ValueError, "outside"):
            rng(value=-0.5)
        with self.assertRaisesRegex(ValueError, "not a number"):
            rng(value="1")
        with self.assertRaisesRegex(ValueError, "not a number"):
            rng(value=True)

    def test_the_step_counts_from_the_minimum(self):
        rng(minimum=1.0, maximum=3.0, step=1.0, value=2.0)
        with self.assertRaisesRegex(ValueError, "not on the step"):
            rng(minimum=0.25, maximum=3.0, step=1.0, value=2.0)

    def test_a_range_needs_its_unit_and_sane_bounds(self):
        with self.assertRaisesRegex(ValueError, "needs its unit"):
            rng(unit=None)
        with self.assertRaisesRegex(ValueError, "numeric minimum"):
            rng(minimum=None)
        with self.assertRaisesRegex(ValueError, "above maximum"):
            rng(minimum=5.0, maximum=1.0, value=2.0)
        with self.assertRaisesRegex(ValueError, "positive number"):
            rng(step=0)

    def test_what_and_source_are_required(self):
        for field in ("what", "source"):
            with self.assertRaisesRegex(ValueError, f"{field} must be a non-empty string"):
                enum(**{field: " "})
        with self.assertRaisesRegex(ValueError, "must be a URL"):
            enum(source="the datasheet")

    def test_a_field_of_another_type_is_refused(self):
        with self.assertRaisesRegex(ValueError, "a bool setting has no values"):
            Setting("s", "bool", True, "w", URL, values=("a",))
        with self.assertRaisesRegex(ValueError, "enum setting has no minimum"):
            enum(minimum=0)

    def test_unknown_type_refused(self):
        with self.assertRaisesRegex(ValueError, "not one of"):
            Setting("s", "text", "a", "w", URL)

    def test_check_gives_the_reason_for_a_candidate(self):
        s = enum()
        s.check("b")
        with self.assertRaisesRegex(ValueError, "'z'"):
            s.check("z")

    def test_to_dict_is_json_shaped(self):
        self.assertEqual(enum().to_dict()["values"], ["a", "b"])
        self.assertIsNone(rng().to_dict()["term"])


class TestValidateSettings(unittest.TestCase):
    def test_terms_must_exist_and_fit(self):
        validate_settings([rng(name="emitter.power", term="emitter.power", unit="fraction", minimum=0, maximum=1, step=0.1, value=0.5)], ["depth_image"])
        validate_settings([enum(term="depth.preset")], ["depth_image"])
        validate_settings([Setting("emitter.on", "bool", True, "w", URL, term="emitter.on")], ["depth_image"])
        with self.assertRaisesRegex(ValueError, "not in the vocabulary"):
            validate_settings([enum(term="emitter.hue")], ["depth_image"])
        with self.assertRaisesRegex(ValueError, "not in the vocabulary"):
            validate_settings([rng(term="scan.rotation_hz")], ["depth_image"])
        with self.assertRaisesRegex(ValueError, "cannot control the term"):
            validate_settings([enum(term="emitter.on")], ["depth_image"])

    def test_a_makers_own_setting_names_no_term(self):
        validate_settings([enum(name="depthai.stereo_preset")], ["depth_image"])

    def test_a_name_twice_or_a_non_setting_is_refused(self):
        with self.assertRaisesRegex(ValueError, "declared twice"):
            validate_settings([enum(), enum()], ["image"])
        with self.assertRaisesRegex(ValueError, "Setting objects"):
            validate_settings([{"name": "s"}], ["image"])


class TestFakeDeclares(unittest.TestCase):
    def test_the_fake_declares_a_realistic_set(self):
        dev = FakeDevice()
        caps = dev.capabilities()
        validate_capabilities(caps, ["depth_image", "image", "detections"])
        self.assertEqual((caps["depth.method"], caps["emitter.present"]), ("passive_stereo", False))
        self.assertNotIn("emitter.on", caps)  # an emitter-less camera declares no emitter state
        self.assertEqual(caps["identity.serial"], dev.serial)
        self.assertEqual(len(dev.settings()), 3)
        validate_settings(dev.settings(), ["depth_image", "image", "detections"])

    def test_identity_carries_optional_usb_ids(self):
        ident = FakeDevice().identity()
        self.assertEqual((ident.usb_vid, ident.usb_pid), (None, None))
        self.assertEqual(set(ident.to_dict()), {"maker", "model", "serial", "firmware", "hardware_revision", "sdk", "usb_vid", "usb_pid"})

    def test_usb_link_kind(self):
        for word, kind in (("3.2", "usb3"), ("SUPER", "usb3"), ("SUPER_PLUS", "usb3"), ("2.1", "usb2"), ("HIGH", "usb2"), ("", None), (None, None), ("UNKNOWN", None)):
            self.assertEqual(usb_link_kind(word), kind, word)

    def test_the_reader_refuses_a_declaration_that_breaks_the_vocabulary_and_releases_the_device(self):
        from outpost_sensor.reader import Reader

        class Invents(FakeDevice):
            def capabilities(self):
                return {"emitter.colour": "red"}

        dev = Invents()
        with self.assertRaisesRegex(ValueError, "not in the vocabulary"):
            Reader(dev, "cam", 0)
        self.assertFalse(dev._opened)


def _realsense_device():
    """A D435f as pyrealsense2 would answer, from a stub module: the declaration is checked against the vocabulary without a camera."""
    rs = mock.MagicMock()
    rs.__version__ = "2.59.2.11152"
    fields = {
        rs.camera_info.serial_number: "243222072953",
        rs.camera_info.name: "Intel RealSense D435F",
        rs.camera_info.firmware_version: "5.17.3.10",
        rs.camera_info.product_id: "0B07",
        rs.camera_info.physical_port: "/sys/devices/pci0000:00/usb2/2-1/2-1.4/2-1.4:1.0",
        rs.camera_info.usb_type_descriptor: "3.2",
    }
    dev = mock.MagicMock()
    dev.get_info.side_effect = lambda f: fields[f]
    dev.supports.return_value = True
    return rs, dev


class TestRealDriversDeclare(unittest.TestCase):
    """The oak and realsense devices have not run on a camera; their declarations are at least checked against the vocabulary, with the SDK stubbed."""

    def test_realsense(self):
        rs, dev = _realsense_device()
        with mock.patch.dict(sys.modules, {"pyrealsense2": rs}):
            from outpost_sensor.drivers import realsense_device

            d = realsense_device.RealSenseDevice(dev)
            caps = d.capabilities()
            validate_capabilities(caps, ["depth_image", "image"])
            validate_settings(d.settings(), ["depth_image", "image"])
            self.assertEqual((caps["depth.method"], caps["emitter.kind"], caps["link.kind"]), ("active_stereo", "dot_projector", "usb3"))
            self.assertEqual(caps["identity.usb_pid"], "0B07")
            self.assertNotIn("time.domain", caps)  # not checked, so not declared
            self.assertNotIn("sync.hardware", caps)
            ident = d.identity()
            self.assertEqual((ident.usb_vid, ident.usb_pid), (None, "0B07"))

    def test_oak(self):
        dai = mock.MagicMock()
        dai.__version__ = "3.13.0"
        with mock.patch.dict(sys.modules, {"depthai": dai}):
            from outpost_sensor.drivers import oak_device, oak_models

            info = mock.MagicMock()
            info.getDeviceId.return_value = "1944301011F7077E00"
            info.name = "0.1.4"
            d = oak_device.OakDevice(info)
            d._device = mock.MagicMock()
            d._device.getDeviceId.return_value = "1944301011F7077E00"
            d._device.getOSVersion.return_value = ""
            d._device.getUsbSpeed.return_value.name = "SUPER"
            d._device.getConnectedIMU.return_value = "NONE"
            d._calibration = mock.MagicMock()
            d._calibration.getEepromData.return_value.productName = "OAK-D-LITE-AF"
            d._calibration.getEepromData.return_value.boardName = "DM9095"
            d._calibration.getEepromData.return_value.boardRev = "R3M2E5"
            d._calibration.getBaselineDistance.return_value = 7.473
            caps = d.capabilities()
            validate_capabilities(caps, ["depth_image", "image", "detections"])
            validate_settings(d.settings(), ["depth_image", "image", "detections"])
            self.assertEqual((caps["depth.method"], caps["emitter.present"], caps["link.kind"]), ("passive_stereo", False, "usb3"))
            self.assertEqual((caps["depth.baseline_m"], caps["imu.present"]), (0.07473, False))
            self.assertNotIn("imu.part", caps)
            self.assertNotIn("time.domain", caps)  # not checked, so not declared
            self.assertEqual(caps["identity.model"], "OAK-D-LITE-AF")
            self.assertEqual((caps["model.sha256"], caps["model.name"], caps["compute.where"]), (oak_models.DEFAULT.sha256, oak_models.DEFAULT.zoo_identifier, "device"))
            self.assertNotIn("model.classes", caps)  # read from the archive only once it is loaded and hashed
            self.assertEqual([m.name for m in d.streams()], ["depth", "color", "detections"])


if __name__ == "__main__":
    unittest.main()

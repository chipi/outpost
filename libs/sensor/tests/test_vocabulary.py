"""The vocabulary, the Setting type, and the declarations of the three drivers (RFC-0046 section 3.4a)."""

import copy
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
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

    def test_detections_and_touch_are_readers_kinds_since_the_lego_driver(self):
        from outpost_sensor.device import KINDS

        self.assertIn("touch", v.KIND_TERMS)
        self.assertIn("detections", v.KIND_TERMS)
        self.assertIn("touch", KINDS)  # ADR-0042's amendment of 2026-12-23: the `lego` driver publishes it, read through the robot's gate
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
        rs.camera_info.serial_number: "000000000042",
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
            self.assertEqual((caps["emitter.present"], caps["link.kind"]), (True, "usb3"))
            for assumed in ("depth.method", "emitter.kind", "depth.where", "firmware.updatable", "record.native", "compute.inference", "compute.encode",
                            "depth.extended_range", "align.depth_to_color", "exposure.auto", "gain", "hdr"):
                self.assertNotIn(assumed, caps, assumed)  # a fixed fact of the model is on its sensor page, not declared by the driver
            self.assertEqual(caps["identity.usb_pid"], "0B07")
            self.assertEqual(caps["emitter.wavelength_m"], 8.5e-07)  # quoted from the datasheet, with its origin (test_origins.py)
            self.assertEqual((caps["filters.spatial"], caps["filters.decimation"]), ("host", "host"))  # the host filters its settings run
            self.assertNotIn("time.domain", caps)  # not checked, so not declared
            self.assertNotIn("sync.hardware", caps)
            ident = d.identity()
            self.assertEqual((ident.usb_vid, ident.usb_pid), (None, "0B07"))


if __name__ == "__main__":
    unittest.main()


FILE = Path(v.__file__).with_name("vocabulary.json")
SCHEMA = Path(v.__file__).with_name("vocabulary.schema.json")
TYPE_CHECK = {"object": dict, "array": list, "string": str}


def schema_errors(value, schema, root, path="$") -> list[str]:
    """What is wrong with `value` against `schema`, for the subset of JSON Schema 2020-12 that vocabulary.schema.json uses (type, const, enum, required, properties,
    additionalProperties, items, minItems, minProperties, uniqueItems, minLength, pattern, allOf, if/then/else, not, $ref into $defs). There is no jsonschema package in
    this project and none is added: this walks the file's own schema, so a keyword it does not know is itself an error and the schema cannot grow past the check."""
    known = {"$schema", "$id", "title", "description", "type", "const", "enum", "required", "properties", "additionalProperties", "items", "minItems", "minProperties",
             "uniqueItems", "minLength", "pattern", "allOf", "if", "then", "else", "not", "$ref", "$defs"}
    if set(schema) - known:
        return [f"{path}: the check does not know the keyword(s) {sorted(set(schema) - known)}"]
    if "$ref" in schema:
        target = root
        for part in schema["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        return schema_errors(value, target, root, path)
    out = []
    if "type" in schema and not isinstance(value, TYPE_CHECK[schema["type"]]):
        return [f"{path}: not a {schema['type']}"]
    if "const" in schema and value != schema["const"]:
        out.append(f"{path}: not {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        out.append(f"{path}: {value!r} is not one of {schema['enum']}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            out.append(f"{path}: too short")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            out.append(f"{path}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, dict):
        out += [f"{path}: missing {k!r}" for k in schema.get("required", ()) if k not in value]
        if len(value) < schema.get("minProperties", 0):
            out.append(f"{path}: too few properties")
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for k, item in value.items():
            if k in props:
                out += schema_errors(item, props[k], root, f"{path}.{k}")
            elif extra is False:
                out.append(f"{path}: unexpected {k!r}")
            elif isinstance(extra, dict):
                out += schema_errors(item, extra, root, f"{path}.{k}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            out.append(f"{path}: too few items")
        if schema.get("uniqueItems") and len({json.dumps(i, sort_keys=True) for i in value}) != len(value):
            out.append(f"{path}: items repeat")
        for i, item in enumerate(value):
            if "items" in schema:
                out += schema_errors(item, schema["items"], root, f"{path}[{i}]")
    for sub in schema.get("allOf", ()):
        out += schema_errors(value, sub, root, path)
    if "if" in schema:
        branch = "then" if not schema_errors(value, schema["if"], root, path) else "else"
        if branch in schema:
            out += schema_errors(value, schema[branch], root, path)
    if "not" in schema and not schema_errors(value, schema["not"], root, path):
        out.append(f"{path}: matches what the schema forbids")
    return out


class TestTheFile(unittest.TestCase):
    """RFC-0046 BYO: the vocabulary is the data file `vocabulary.json`, so a program in any language reads it; this module only loads it."""

    def setUp(self):
        self.doc = json.loads(FILE.read_text(encoding="utf-8"))
        self.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))

    def test_the_file_validates_against_its_schema(self):
        self.assertEqual(schema_errors(self.doc, self.schema, self.schema), [])

    def test_the_schema_is_draft_2020_12_and_the_check_refuses_what_the_schema_forbids(self):
        self.assertEqual(self.schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        for name, mutate, text in (
            ("an enum without its values", lambda d: d["common"][6].pop("values"), "missing 'values'"),
            ("a number without its unit", lambda d: d["common"][13].pop("unit"), "missing 'unit'"),
            ("a bool with a unit", lambda d: d["common"][0].update(type="bool", unit="m"), "forbids"),
            ("an unknown type", lambda d: d["common"][0].update(type="blob"), "is not one of"),
            ("a meaning with no full stop", lambda d: d["common"][0].update(meaning="no stop"), "does not match"),
            ("another version", lambda d: d.update(vocabulary_version=2), "not 1"),
            ("a key the schema does not have", lambda d: d["common"][0].update(note="x"), "unexpected 'note'"),
        ):
            doc = copy.deepcopy(self.doc)
            mutate(doc)
            with self.subTest(name):
                self.assertTrue(any(text in e for e in schema_errors(doc, self.schema, self.schema)), name)

    def test_the_module_serves_what_the_file_holds(self):
        self.assertEqual(self.doc["vocabulary_version"], v.VOCABULARY_VERSION)
        self.assertEqual(self.doc["types"], list(v.TYPES))
        self.assertEqual([t["name"] for t in self.doc["common"]], list(v.COMMON))
        self.assertEqual({k: [t["name"] for t in terms] for k, terms in self.doc["kinds"].items()}, {k: list(b) for k, b in v.KIND_TERMS.items()})

    def test_a_file_of_another_version_is_refused(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
            path = Path(tmp) / "vocabulary.json"
            path.write_text(json.dumps({**self.doc, "vocabulary_version": 2}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "vocabulary_version is 2"):
                v.load(path)

    def declared(self):
        """(driver, kinds, capabilities, settings) of each driver the repository registers, built on the stubs of the drivers' own tests (no camera)."""
        import test_oak_driver as oak
        import test_realsense_driver as rs

        fake = FakeDevice()
        found = [("fake", ["depth_image", "image", "detections"], fake.capabilities(), fake.settings())]
        o = oak.make_device(oak.make_dai())
        found.append(("oak", oak.KINDS, o.capabilities(), o.settings()))
        r = rs.device(rs.Sensor(150.0))
        r._dev.query_sensors = lambda: [SimpleNamespace(get_stream_profiles=lambda: [rs.Profile("stream.depth", "z16", 848, 480, 30), rs.Profile("stream.color", "rgb8", 640, 480, 30)])]
        found.append(("realsense", ["depth_image", "image"], r.capabilities(), r.settings()))
        return found

    def test_every_term_the_drivers_declare_is_in_the_file(self):
        in_file = {t["name"] for t in self.doc["common"]}
        by_kind = {k: {t["name"] for t in terms} for k, terms in self.doc["kinds"].items()}
        for driver, kinds, caps, settings in self.declared():
            allowed = in_file.union(*(by_kind[k] for k in kinds))
            with self.subTest(driver):
                self.assertTrue(caps, driver)
                self.assertEqual(sorted(set(caps) - allowed), [])
                self.assertEqual(sorted({s.term for s in settings if s.term} - allowed), [])

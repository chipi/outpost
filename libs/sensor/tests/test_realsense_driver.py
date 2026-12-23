"""The RealSense driver's declarations, with pyrealsense2 replaced by a stub (the SDK is not installed here): what it makes of an option the
device reports. Not a test of the camera; the first run on the desk's D435f is that."""

import importlib
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest import mock

import numpy  # noqa: F401  loaded before the stub is patched in: numpy cannot be imported twice in a process

from outpost_sensor.device import DeviceError


RANGES = {"filter_magnitude": (2.0, 8.0, 1.0, 2.0), "min_distance": (0.0, 16.0, 0.01, 0.15), "max_distance": (0.0, 16.0, 0.01, 4.0), "holes_fill": (0.0, 2.0, 1.0, 1.0)}


class Filter:
    """A librealsense filter as the driver uses it: options with ranges, and `process`, which here marks the frame with the filters it has been through."""

    instances = []

    def __init__(self):
        self.options, self.name = {}, None
        Filter.instances.append(self)

    def get_option_range(self, option):
        lo, hi, step, default = RANGES[option]
        return SimpleNamespace(min=lo, max=hi, step=step, default=default)

    def set_option(self, option, value):
        self.options[option] = value

    def process(self, frame):
        return SimpleNamespace(get_data=lambda: frame.get_data(), through=[*getattr(frame, "through", []), self.name or id(self)])


def stub_sdk() -> ModuleType:
    rs = ModuleType("pyrealsense2")
    rs.option = SimpleNamespace(emitter_enabled="emitter_enabled", laser_power="laser_power", filter_magnitude="filter_magnitude", holes_fill="holes_fill",
                                min_distance="min_distance", max_distance="max_distance")
    rs.threshold_filter, rs.decimation_filter, rs.spatial_filter, rs.temporal_filter, rs.hole_filling_filter = (Filter,) * 5
    rs.stream = SimpleNamespace(depth="stream.depth", color="stream.color", infrared="stream.infrared", gyro="stream.gyro", accel="stream.accel")
    rs.format = SimpleNamespace(z16="z16", rgb8="rgb8")
    rs.frame_metadata_value = SimpleNamespace(actual_exposure="actual_exposure")
    rs.camera_info = SimpleNamespace(serial_number="serial", name="name", firmware_version="fw", product_id="pid", physical_port="port", usb_type_descriptor="usb")
    rs.__version__ = "0.0-stub"
    return rs


class Sensor:
    def __init__(self, laser_now, minimum=0.0, maximum=360.0, step=30.0):
        self.now, self.range = laser_now, SimpleNamespace(min=minimum, max=maximum, step=step, default=150.0)

    def supports(self, option):
        return True

    def get_option(self, option):
        return 1.0 if option == "emitter_enabled" else self.now

    def get_option_range(self, option):
        return self.range


def device(sensor, product_id="SER1"):
    import outpost_sensor.drivers as package

    with mock.patch.dict(sys.modules, {"pyrealsense2": stub_sdk()}):
        sys.modules.pop("outpost_sensor.drivers.realsense_device", None)
        module = importlib.import_module("outpost_sensor.drivers.realsense_device")
    if hasattr(package, "realsense_device"):  # else a later test's `from outpost_sensor.drivers import realsense_device` gets this stub's module
        delattr(package, "realsense_device")
    Filter.instances.clear()
    dev = SimpleNamespace(get_info=lambda field: product_id if field == "pid" else "SER1", supports=lambda field: True, first_depth_sensor=lambda: sensor, query_sensors=lambda: [])
    out = module.RealSenseDevice(dev)
    out._mod = module
    return out


class Profile:
    def __init__(self, kind, fmt, w, h, fps):
        self.k, self.f, self.w, self.h, self.r = kind, fmt, w, h, fps

    stream_type = lambda self: self.k
    format = lambda self: self.f
    fps = lambda self: self.r
    is_video_stream_profile = lambda self: True
    as_video_stream_profile = lambda self: SimpleNamespace(
        width=lambda: self.w, height=lambda: self.h,
        get_intrinsics=lambda: SimpleNamespace(width=self.w, height=self.h, fx=600.0, fy=610.0, ppx=self.w / 2, ppy=self.h / 2, model=SimpleNamespace(name="brown_conrady"), coeffs=[0.1, 0, 0, 0, 0]))


class TestModes(unittest.TestCase):
    """The modes the SDK lists for a stream's type and the format the driver publishes, with the default first (the stub's stream types and formats are strings)."""

    def device_with(self, profiles):
        dev = device(Sensor(150.0))
        dev._dev.query_sensors = lambda: [SimpleNamespace(get_stream_profiles=lambda: profiles)]
        return dev

    def test_the_listed_profiles_of_the_right_type_and_format_are_the_modes_the_default_first(self):
        d = self.device_with([Profile("stream.depth", "z16", 848, 480, 30), Profile("stream.depth", "z16", 640, 480, 15), Profile("stream.depth", "z16", 1280, 720, 30),
                              Profile("stream.depth", "y8", 640, 480, 30), Profile("stream.color", "rgb8", 640, 480, 30), Profile("stream.color", "rgb8", 1920, 1080, 30),
                              Profile("stream.color", "yuyv", 320, 240, 30)])
        modes = d.available_modes()
        self.assertEqual([(m.width, m.height, m.fps) for m in modes["depth"]], [(848, 480, 30), (1280, 720, 30), (640, 480, 15)])
        self.assertEqual([(m.width, m.height, m.fps) for m in modes["color"]], [(640, 480, 30), (1920, 1080, 30)])
        from outpost_sensor.device import validate_available_modes
        validate_available_modes(d.streams(), modes)

    def test_a_chosen_mode_is_reported_by_streams_and_a_device_that_lists_nothing_keeps_its_default(self):
        d = self.device_with([])
        self.assertEqual({n: len(v) for n, v in d.available_modes().items()}, {"depth": 1, "color": 1})
        mode = d.streams()[0].__class__("depth", "depth_image", 640, 480, 15, "16UC1")
        d._cur["depth"] = mode  # what `start` does with `modes`, without a pipeline to start
        self.assertEqual(d.mode("depth"), mode)


class TestPostProcessing(unittest.TestCase):
    """R11: the host filters as typed settings, off in a baseline session, run on each depth frame in the driver's read path."""

    def setUp(self):
        from outpost_sensor.device import validate_settings
        from outpost_sensor.vocabulary import validate_capabilities

        self.validate_settings, self.validate_capabilities = validate_settings, validate_capabilities
        self.d = device(Sensor(150.0))
        self.d._dev.query_sensors = lambda: [SimpleNamespace(get_stream_profiles=lambda: [Profile("stream.depth", "z16", 848, 480, 30), Profile("stream.color", "rgb8", 640, 480, 30)])]

    def by_name(self):
        return {s.name: s for s in self.d.settings()}

    def test_the_filters_are_declared_typed_and_every_one_is_off(self):
        s = self.by_name()
        self.assertEqual(sorted(n for n in s if n not in ("realsense.emitter_enabled", "realsense.laser_power")),
                         ["realsense.decimation_magnitude", "realsense.hole_filling", "realsense.spatial_filter", "realsense.temporal_filter", "realsense.threshold_filter",
                          "realsense.threshold_max_m", "realsense.threshold_min_m"])
        off = {n: s[n].value for n in ("realsense.decimation_magnitude", "realsense.spatial_filter", "realsense.temporal_filter", "realsense.hole_filling", "realsense.threshold_filter")}
        self.assertEqual(off, {"realsense.decimation_magnitude": 1, "realsense.spatial_filter": False, "realsense.temporal_filter": False, "realsense.hole_filling": "off",
                               "realsense.threshold_filter": False})
        dec = s["realsense.decimation_magnitude"]
        self.assertEqual((dec.type, dec.minimum, dec.maximum, dec.step), ("range", 1, 8.0, 1))  # the maximum is the filter's own; 1 (off) is the driver's
        self.assertEqual((s["realsense.threshold_min_m"].value, s["realsense.threshold_max_m"].value), (0.15, 4.0))  # the filter's own defaults
        self.assertEqual(s["realsense.hole_filling"].values, ("off", "from_left", "farthest_around", "nearest_around"))
        self.validate_settings(self.d.settings(), ["depth_image", "image"])

    def test_the_capabilities_say_the_filters_run_on_the_host(self):
        caps = self.d.capabilities()
        self.assertEqual({k: caps[k] for k in ("filters.spatial", "filters.temporal", "filters.hole_filling", "filters.decimation")}, {k: "host" for k in ("filters.spatial", "filters.temporal", "filters.hole_filling", "filters.decimation")})
        self.validate_capabilities(caps, ["depth_image", "image"])

    def test_a_filter_that_is_off_is_not_run_and_those_that_are_on_run_in_the_order_threshold_decimation_spatial_temporal_hole_filling(self):
        d = self.d
        frame = SimpleNamespace(get_data=lambda: b"")
        names = {"threshold": d._post_filters()["threshold"], "decimation": d._post_filters()["decimation"], "spatial": d._post_filters()["spatial"],
                 "temporal": d._post_filters()["temporal"], "hole_filling": d._post_filters()["hole_filling"]}
        for k, f in names.items():
            f.name = k
        ran = []
        for f in names.values():
            f.process = (lambda fr, f=f: (ran.append(f.name), fr)[1])
        d.apply({"realsense.hole_filling": "nearest_around", "realsense.spatial_filter": True})
        d._filtered(frame)
        self.assertEqual(ran, ["spatial", "hole_filling"])
        ran.clear()
        d.apply({"realsense.threshold_filter": True, "realsense.temporal_filter": True, "realsense.decimation_magnitude": 2})
        d._filtered(frame)
        self.assertEqual(ran, ["threshold", "decimation", "spatial", "temporal", "hole_filling"])

    def test_a_filters_options_are_set_on_the_filter(self):
        d = self.d
        d.apply({"realsense.hole_filling": "farthest_around", "realsense.threshold_min_m": 0.3, "realsense.threshold_max_m": 2.0, "realsense.decimation_magnitude": 4})
        f = d._post_filters()
        self.assertEqual(f["hole_filling"].options, {"holes_fill": 1.0})
        self.assertEqual((f["threshold"].options["min_distance"], f["threshold"].options["max_distance"]), (0.3, 2.0))
        self.assertEqual(f["decimation"].options, {"filter_magnitude": 4.0})

    def test_decimation_changes_the_declared_size_and_the_intrinsics_and_says_it_moved_the_size(self):
        d = self.d
        self.assertEqual((d.mode("depth").width, d.mode("depth").height), (848, 480))
        self.assertTrue(d.apply({"realsense.decimation_magnitude": 2}))
        self.assertEqual((d.mode("depth").width, d.mode("depth").height), (424, 240))
        k = d.intrinsics("depth")
        self.assertEqual((k.width, k.height, k.fx, k.fy, k.cx, k.cy), (424, 240, 300.0, 305.0, 212.0, 120.0))
        self.assertEqual(d.intrinsics("color").width, 640)
        self.assertFalse(d.apply({"realsense.spatial_filter": True}))
        self.assertTrue(d.apply({"realsense.decimation_magnitude": 1}))
        self.assertEqual(d.mode("depth").width, 848)

    def test_a_magnitude_that_does_not_divide_the_depth_mode_and_a_name_that_is_not_declared_are_refused_with_nothing_changed(self):
        d = self.d
        with self.assertRaisesRegex(DeviceError, "does not divide"):
            d.apply({"realsense.decimation_magnitude": 3, "realsense.spatial_filter": True})
        self.assertEqual(d._post["realsense.spatial_filter"], False)
        with self.assertRaisesRegex(DeviceError, "no setting"):
            d.apply({"realsense.nope": 1})


class TestLens(unittest.TestCase):
    """The intrinsics' distortion in ROS's names (the stub's `i.model` is named like librealsense's rs2_distortion members, rs_types.h)."""

    def mapped(self, name, coeffs):
        import outpost_sensor.drivers as package

        with mock.patch.dict(sys.modules, {"pyrealsense2": stub_sdk()}):
            sys.modules.pop("outpost_sensor.drivers.realsense_device", None)
            mod = importlib.import_module("outpost_sensor.drivers.realsense_device")
        if hasattr(package, "realsense_device"):
            delattr(package, "realsense_device")
        return mod._distortion(SimpleNamespace(model=SimpleNamespace(name=name), coeffs=coeffs))

    def test_brown_conrady_is_plumb_bob_with_the_five_in_the_makers_order(self):
        for name in ("brown_conrady", "modified_brown_conrady"):
            self.assertEqual(self.mapped(name, [0.1, -0.2, 0.001, 0.002, 0.03]), ("plumb_bob", (0.1, -0.2, 0.001, 0.002, 0.03)), name)

    def test_kannala_brandt_is_equidistant_with_its_four(self):
        self.assertEqual(self.mapped("kannala_brandt4", [0.1, 0.2, 0.3, 0.4, 0.0]), ("equidistant", (0.1, 0.2, 0.3, 0.4)))

    def test_models_with_no_ROS_name_to_claim_publish_nothing(self):
        for name in ("none", "inverse_brown_conrady", "ftheta", "something_new"):
            self.assertEqual(self.mapped(name, [0.1, 0.2, 0.3, 0.4, 0.5]), (None, ()), name)


class TestLaserPower(unittest.TestCase):
    def laser(self, now, **kw):
        found = [s for s in device(Sensor(now, **kw)).settings() if s.name == "realsense.laser_power"]
        self.assertEqual(len(found), 1)
        return found[0]

    def test_a_value_on_the_step_is_declared_as_it_is(self):
        self.assertEqual(self.laser(150.0).value, 150.0)

    def test_a_value_the_device_reports_off_its_own_step_is_declared_at_the_nearest_step_and_the_reader_can_open(self):
        for now, snapped in ((155.0, 150.0), (166.0, 180.0), (0.4, 0.0), (359.0, 360.0)):
            self.assertEqual(self.laser(now).value, snapped, now)

    def test_a_new_value_off_the_step_is_still_refused(self):
        s = self.laser(155.0)
        with self.assertRaises(ValueError):
            s.check(155.0)
        s.check(180.0)

    def test_a_step_of_zero_is_any_value_between_the_bounds(self):
        s = self.laser(155.5, step=0.0)
        self.assertEqual((s.value, s.step), (155.5, None))


class TestExposure(unittest.TestCase):
    """A colour frame's exposure time from the frame's metadata (`actual_exposure`, microseconds), where the SDK says the frame has it; a stub, not a device."""

    def read(self, name, metadata):
        d = device(Sensor(150.0))
        mode = d.mode(name)
        shape = (mode.height, mode.width, 3) if name == "color" else (mode.height, mode.width)
        stream = d._mod.rs.stream.depth if name == "depth" else d._mod.rs.stream.color
        frame = SimpleNamespace(get_profile=lambda: SimpleNamespace(stream_type=lambda: stream), get_frame_number=lambda: 5, get_timestamp=lambda: 1.0,
                                get_data=lambda: __import__("numpy").zeros(shape, "<u2" if name == "depth" else "uint8"),
                                supports_frame_metadata=lambda k: k in metadata, get_frame_metadata=lambda k: metadata[k])
        d._pipeline = SimpleNamespace(try_wait_for_frames=lambda ms: (True, [frame]))
        d._filtered = lambda f: f.get_data()
        return d.read(0.1)

    def test_a_colour_frame_carries_the_exposure_time_the_sdk_gives(self):
        self.assertEqual(self.read("color", {"actual_exposure": 6600}).exposure_us, 6600.0)

    def test_a_frame_without_the_metadata_has_none_not_a_zero(self):
        self.assertIsNone(self.read("color", {}).exposure_us)

    def test_a_depth_frame_has_none(self):
        self.assertIsNone(self.read("depth", {"actual_exposure": 6600}).exposure_us)


if __name__ == "__main__":
    unittest.main()

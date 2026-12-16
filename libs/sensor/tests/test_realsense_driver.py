"""The RealSense driver's declarations, with pyrealsense2 replaced by a stub (the SDK is not installed here): what it makes of an option the
device reports. Not a test of the camera; the first run on the desk's D435f is that."""

import importlib
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest import mock

import numpy  # noqa: F401  loaded before the stub is patched in: numpy cannot be imported twice in a process


def stub_sdk() -> ModuleType:
    rs = ModuleType("pyrealsense2")
    rs.option = SimpleNamespace(emitter_enabled="emitter_enabled", laser_power="laser_power")
    rs.stream = SimpleNamespace(depth="stream.depth", color="stream.color")
    rs.format = SimpleNamespace(z16="z16", rgb8="rgb8")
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


def device(sensor):
    import outpost_sensor.drivers as package

    with mock.patch.dict(sys.modules, {"pyrealsense2": stub_sdk()}):
        sys.modules.pop("outpost_sensor.drivers.realsense_device", None)
        module = importlib.import_module("outpost_sensor.drivers.realsense_device")
    if hasattr(package, "realsense_device"):  # else a later test's `from outpost_sensor.drivers import realsense_device` gets this stub's module
        delattr(package, "realsense_device")
    dev = SimpleNamespace(get_info=lambda field: "SER1", supports=lambda field: True, first_depth_sensor=lambda: sensor)
    return module.RealSenseDevice(dev)


class Profile:
    def __init__(self, kind, fmt, w, h, fps):
        self.k, self.f, self.w, self.h, self.r = kind, fmt, w, h, fps

    stream_type = lambda self: self.k
    format = lambda self: self.f
    fps = lambda self: self.r
    is_video_stream_profile = lambda self: True
    as_video_stream_profile = lambda self: SimpleNamespace(width=lambda: self.w, height=lambda: self.h)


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


if __name__ == "__main__":
    unittest.main()

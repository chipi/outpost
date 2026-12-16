"""The fake driver passes the conformance kit; the kit fails a driver that breaks the rules."""

import unittest

import numpy as np

from outpost_sensor import conformance
from outpost_sensor.conformance import check_device, check_driver
from outpost_sensor.device import Driver, Frame
from outpost_sensor.drivers.fake import FakeDevice, FakeDriver


class TestFakeConforms(conformance.DriverConformance):
    driver = FakeDriver()

    def make_device(self):
        return FakeDevice()


class RepeatingSequence(FakeDevice):
    def read(self, timeout):
        f = super().read(timeout)
        return f and Frame(f.stream, 1, f.device_ns, f.data, f.encoding)


class WrongDtype(FakeDevice):
    def depth(self, sequence):
        return super().depth(sequence).astype(np.int32)


class NoCalibrationHash(FakeDevice):
    def calibration(self):
        return {"a": 1}, "not a hash"


class NeverStops(FakeDevice):
    def stop(self):
        pass


class WrongApi(Driver):
    api = 2
    kinds = ("depth_image",)


class TestKitFailsBrokenDrivers(unittest.TestCase):
    def test_each_rule_is_checked(self):
        for cls, message in (
            (RepeatingSequence, "sequence numbers must increase"),
            (WrongDtype, "dtype"),
            (NoCalibrationHash, "sha256"),
            (NeverStops, "after stop"),
        ):
            with self.subTest(cls.__name__), self.assertRaisesRegex(AssertionError, message):
                check_device(cls(), timeout=2.0)

    def test_the_driver_declaration_is_checked(self):
        with self.assertRaisesRegex(AssertionError, "driver api 2"):
            check_driver(WrongApi())


if __name__ == "__main__":
    unittest.main()

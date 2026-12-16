"""The fake driver passes the conformance kit; the kit fails a driver that breaks the rules."""

import unittest
from dataclasses import replace

import numpy as np

from outpost_sensor import conformance
from outpost_sensor.conformance import check_device, check_driver
from outpost_sensor.device import Driver, Frame, Setting
from outpost_sensor.drivers.fake import FakeDevice, FakeDriver


class TestFakeConforms(conformance.DriverConformance):
    driver = FakeDriver()

    def make_device(self):
        return FakeDevice()


class RepeatingSequence(FakeDevice):
    def read(self, timeout):
        f = super().read(timeout)
        return Frame(f.stream, 1, f.device_ns, f.data, f.encoding) if isinstance(f, Frame) else f


class WrongDtype(FakeDevice):
    def depth(self, sequence):
        return super().depth(sequence).astype(np.int32)


class NoCalibrationHash(FakeDevice):
    def calibration(self):
        return {"a": 1}, "not a hash"


class NeverStops(FakeDevice):
    def stop(self):
        pass




class InventedTerm(FakeDevice):
    def capabilities(self):
        return {**super().capabilities(), "emitter.colour": "red"}


class UndeclaredKind(FakeDevice):
    def capabilities(self):
        return {**super().capabilities(), "scan.method": "triangulation"}


class WrongType(FakeDevice):
    def capabilities(self):
        return {**super().capabilities(), "emitter.present": "no"}


class BadSettingTerm(FakeDevice):
    def settings(self):
        return [Setting("x", "bool", True, "w", "https://example.org", term="depth.preset")]


class BadUsbId(FakeDevice):
    def identity(self):
        return replace(super().identity(), usb_pid="0b7")


class WrongSerial(FakeDevice):
    def capabilities(self):
        return {**super().capabilities(), "identity.serial": "OTHER"}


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
            (InventedTerm, "not in the vocabulary"),
            (UndeclaredKind, "does not declare"),
            (WrongType, "not a bool"),
            (BadSettingTerm, "cannot control the term"),
            (BadUsbId, "four hex digits"),
            (WrongSerial, "identity.serial is the device"),
        ):
            with self.subTest(cls.__name__), self.assertRaisesRegex(AssertionError, message):
                check_device(cls(), timeout=2.0)

    def test_the_driver_declaration_is_checked(self):
        with self.assertRaisesRegex(AssertionError, "driver api 2"):
            check_driver(WrongApi())


if __name__ == "__main__":
    unittest.main()

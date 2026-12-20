"""The RPLIDAR driver's declaration. `serial` (pyserial) is imported only when the driver detects or opens a device; the registry's check imports it to know it is installed."""

from outpost_sensor.device import Driver


class RplidarDriver(Driver):
    kinds = ("scan2d",)
    sdk = "serial"

    def detect(self):
        from outpost_sensor.drivers import rplidar_device

        return [rplidar_device.RplidarDevice(path, usb=(vid, pid), candidate=True) for path, vid, pid in rplidar_device.candidate_ports()]

    address_help = "name the port with --serial: a path such as /dev/ttyUSB0 or /dev/cu.usbserial-0001"

    def device_at(self, serial: str):
        """`--serial` is a port path (macOS /dev/cu.*, Linux /dev/ttyUSB*). A port that exists but is not among the candidates (its bridge has other ids) is named by its path,
        which `registry.find` asks here once `detect` has no device with that serial."""
        from outpost_sensor.drivers import rplidar_device

        if not serial.startswith("/dev/"):
            raise ValueError(f"{serial!r} is not a serial port path (it begins /dev/)")
        return rplidar_device.RplidarDevice(serial)

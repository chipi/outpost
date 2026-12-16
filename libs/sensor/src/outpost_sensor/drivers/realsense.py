"""The RealSense driver's declaration. No SDK import here: `realsense_device` imports pyrealsense2,
and only when the driver detects."""

from outpost_sensor.device import Driver


class RealSenseDriver(Driver):
    kinds = ("depth_image", "image")
    sdk = "pyrealsense2"

    def detect(self):
        from outpost_sensor.drivers import realsense_device

        return realsense_device.detect()

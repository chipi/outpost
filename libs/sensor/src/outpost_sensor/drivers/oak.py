"""The OAK driver's declaration. No SDK import here: `oak_device` imports depthai, and only when the
driver detects."""

from outpost_sensor.device import Driver


class OakDriver(Driver):
    kinds = ("depth_image", "image", "detections")
    sdk = "depthai"

    def detect(self):
        from outpost_sensor.drivers import oak_device

        return oak_device.detect()

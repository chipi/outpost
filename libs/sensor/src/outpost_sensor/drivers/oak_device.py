"""The OAK-D Lite through depthai 3.13.0 (the v3 API).

UNTESTED ON HARDWARE: written from depthai's own docstrings (3.13.0). The first run on the desk's
camera is the test; the lines to check first are marked CHECK.
"""

import datetime
import time

import depthai as dai  # imported only by the driver's detect()

from outpost_sensor.device import (
    Device,
    DeviceError,
    Frame,
    Identity,
    Intrinsics,
    Link,
    StreamMode,
    canonical_hash,
)

DEPTH_SIZE = (640, 400)  # StereoDepth's default size on the OAK-D Lite
COLOR_SIZE = (640, 400)
FPS = 30


class OakDevice(Device):
    def __init__(self, info: "dai.DeviceInfo"):
        self.info = info
        self.serial = info.getDeviceId()
        self._device = None
        self._pipeline = None
        self._queues: dict[str, object] = {}
        self._calibration = None

    def open(self) -> None:
        self._device = dai.Device(self.info)
        self._calibration = self._device.readCalibration()

    def close(self) -> None:
        self.stop()
        if self._device is not None:
            self._device.close()
            self._device = None

    def _need(self):
        if self._device is None:
            raise DeviceError("device not open")
        return self._device

    def identity(self) -> Identity:
        device = self._need()
        eeprom = self._calibration.getEepromData()
        try:
            firmware = device.getOSVersion()  # CHECK: may be empty on RVC2; the firmware is bundled with the SDK
        except Exception:
            firmware = ""
        return Identity(
            "Luxonis",
            str(eeprom.productName or device.getProductName() or "OAK"),
            device.getDeviceId(),
            firmware or f"bundled with depthai {dai.__version__}",
            f"{eeprom.boardName} {eeprom.boardRev}".strip(),
            dai.__version__,
        )

    def link(self) -> Link:
        speed = self._need().getUsbSpeed()  # UsbSpeed.SUPER, HIGH, ...
        # The port path is DeviceInfo.name ("0.1.4"); its depth says whether a hub is between (1.1 is direct).
        path = self.info.name or None
        hub = None if path is None else path.count(".") >= 2  # CHECK: against a direct and a hub plug
        return Link(speed.name, path, hub)

    def calibration(self) -> tuple[dict, str]:
        self._need()
        cal = self._calibration.eepromToJson()
        return cal, canonical_hash(cal)

    def intrinsics(self, stream: str) -> Intrinsics:
        self._need()
        mode = self.mode(stream)
        socket = dai.CameraBoardSocket.CAM_B if stream == "depth" else dai.CameraBoardSocket.CAM_A  # depth is the left mono's
        k = self._calibration.getCameraIntrinsics(socket, mode.width, mode.height)
        return Intrinsics(mode.width, mode.height, k[0][0], k[1][1], k[0][2], k[1][2])

    def streams(self) -> list[StreamMode]:
        return [
            StreamMode("depth", "depth_image", *DEPTH_SIZE, FPS, "16UC1"),
            StreamMode("color", "image", *COLOR_SIZE, FPS, "rgb8"),
        ]

    def start(self, names: list[str]) -> None:
        device = self._need()
        for name in names:
            self.mode(name)
        self.stop()
        pipeline = dai.Pipeline(device)
        queues = {}
        if "depth" in names:
            stereo = pipeline.create(dai.node.StereoDepth).build(autoCreateCameras=True, size=DEPTH_SIZE, fps=FPS)
            queues["depth"] = stereo.depth.createOutputQueue()
        if "color" in names:
            camera = pipeline.create(dai.node.Camera).build(dai.CameraBoardSocket.CAM_A)
            queues["color"] = camera.requestOutput(COLOR_SIZE, dai.ImgFrame.Type.RGB888i, fps=FPS).createOutputQueue()
        pipeline.start()
        self._pipeline, self._queues = pipeline, queues

    def stop(self) -> None:
        if self._pipeline is not None:
            self._pipeline.stop()
            self._pipeline = None
        self._queues = {}

    def read(self, timeout: float) -> Frame | None:
        # One queue per stream: poll each without blocking until the timeout.
        deadline = time.monotonic() + timeout
        while True:
            for name, queue in self._queues.items():
                msg = queue.tryGet()
                if msg is not None:
                    return Frame(
                        name,
                        msg.getSequenceNum(),
                        msg.getTimestampDevice() // datetime.timedelta(microseconds=1) * 1000,
                        msg.getFrame(),  # CHECK: RAW16 depth in mm as uint16 HxW, RGB888i as HxWx3 RGB
                        self.mode(name).encoding,
                    )
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.002)


def detect() -> list[OakDevice]:
    return [OakDevice(info) for info in dai.Device.getAllAvailableDevices()]

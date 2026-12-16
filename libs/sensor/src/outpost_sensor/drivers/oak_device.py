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
    Setting,
    StreamMode,
    canonical_hash,
    usb_link_kind,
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

    def capabilities(self) -> dict:
        """What is read from the device, plus the static facts of the OAK-D Lite (RFC-0046 section 3.4a: depth by passive stereo, no
        emitter, depth and its filters on the device). Time and sync are not checked, so they are left out."""
        ident = self.identity()
        link = self.link()
        caps = {
            "identity.maker": ident.maker,
            "identity.model": ident.model,
            "identity.serial": ident.serial,
            "identity.hardware_revision": ident.hardware_revision,
            "firmware.version": ident.firmware,
            "rate.modes_hz": sorted({m.fps for m in self.streams()}),
            "calibration.read": True,
            "calibration.write": True,
            "calibration.self": True,
            "record.native": "depthai record and replay",
            "depth.method": "passive_stereo",
            "depth.where": "device",
            "emitter.present": False,
            "depth.extended_range": True,
            "depth.subpixel": True,
            "depth.confidence": True,
            "filters.spatial": "device",  # CHECK: the RFC says "on the device"; which filters depthai offers is read from its StereoDepth config
            "filters.temporal": "device",
            "filters.decimation": "device",
            "streams.color": True,
            "streams.mono": True,
            "color.focus": "auto",  # the AF variant (OAK-D-LITE-AF, CAMERAS.md); a fixed-focus unit would say otherwise
            "align.depth_to_color": "device",
            "exposure.auto": True,
            "exposure.roi": True,
            "exposure.manual_us": True,
            "gain": True,
            "hdr": True,
            "compute.inference": True,
            "compute.encode": ["H.264", "MJPEG"],
        }
        kind = usb_link_kind(link.usb_speed)
        if kind:
            caps["link.kind"] = kind
        if link.usb_speed:
            caps["link.speed"] = link.usb_speed
        if link.port_path:
            caps["link.port_path"] = link.port_path
        try:
            baseline_cm = self._calibration.getBaselineDistance()  # CHECK: depthai gives centimetres, between the two monos
            caps["depth.baseline_m"] = round(float(baseline_cm) / 100.0, 5)
        except Exception:
            pass  # not read, so not declared
        try:
            imu = str(self._need().getConnectedIMU())  # CHECK: the IMU part's name, or "NONE"; unverified on this unit
            caps["imu.present"] = imu.upper() not in ("", "NONE")
            if caps["imu.present"]:
                caps["imu.part"] = imu
        except Exception:
            pass
        return caps

    def settings(self) -> list[Setting]:
        # None declared, so none applied (Device.apply refuses). CHECK: depthai 3 sets the stereo node's options when the pipeline is built, so a
        # setting here means rebuilding the pipeline on `start`; that is not written, and a declaration is not guessed without it.
        return []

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

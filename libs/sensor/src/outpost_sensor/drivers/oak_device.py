"""The OAK-D Lite through depthai 3.13.0 (the v3 API).

UNTESTED ON HARDWARE: written from depthai's own docstrings (3.13.0). The first run on the desk's
camera is the test; the lines to check first are marked CHECK.
"""

import datetime
import hashlib
import time
from pathlib import Path

import depthai as dai  # imported only by the driver's detect()

from outpost_sensor.drivers.oak_models import DEFAULT as MODEL
from outpost_sensor.device import (
    DETECTION_ENCODING,
    Box,
    DetectionSet,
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
# The colour image is the detector's input size (V7): a 4:3 view of the sensor, so a box in the model's image is a box in the colour image, with no crop
# between them. CHECK: that the sensor gives 512 x 384 without a crop of its own (the OAK-D Lite's colour sensor is 4:3).
COLOR_SIZE = (512, 384)  # the pinned model's input (oak_models.py)
FPS = 30


class OakDevice(Device):
    def __init__(self, info: "dai.DeviceInfo"):
        self.info = info
        self.serial = info.getDeviceId()
        self._device = None
        self._pipeline = None
        self._queues: dict[str, object] = {}
        self._names: list[str] = []
        self._calibration = None
        self._threshold = MODEL.default_threshold
        self._model_info: tuple[list[str], tuple[int, int]] | None = None  # (classes, input size) read from the archive once it is loaded and hashed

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
            StreamMode("detections", "detections", *COLOR_SIZE, FPS, DETECTION_ENCODING, image="color"),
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
            # The model this driver runs, from the pin table: the stream refuses to start unless the archive depthai loads hashes to it.
            "model.name": MODEL.zoo_identifier,
            "model.sha256": MODEL.sha256,
            "threshold": self._threshold,
            "compute.where": "device",
            "depth.per_box": True,  # CHECK: true only if SpatialDetectionNetwork gets depth aligned to the colour camera; read the first box's distance against a tape
        }
        if self._model_info is not None:
            caps["model.classes"], caps["model.input_px"] = list(self._model_info[0]), list(self._model_info[1])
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
        # Only the detector's threshold. CHECK: depthai 3 sets the stereo node's options when the pipeline is built, so a stereo setting here would mean
        # rebuilding the pipeline on `start`; that is not written, and a declaration is not guessed without it. The threshold is the network's, set the same way.
        return [Setting(
            "detections.threshold", "range", self._threshold, "The confidence below which the on-device detector drops a box.",
            "https://docs.luxonis.com/software-v3/depthai/depthai-components/nodes/spatial_detection_network/",
            unit="fraction", minimum=0.0, maximum=1.0, step=0.05, term="threshold",
        )]

    def apply(self, values: dict) -> None:
        for name, value in values.items():
            if name != "detections.threshold":
                raise DeviceError(f"no setting {name!r}")
            self._threshold = float(value)
        if "detections" in self._names:  # the network's threshold is set when the pipeline is built, so a running one is rebuilt
            self.start(list(self._names))

    def _load_model(self) -> "dai.NNArchive":
        """The pinned model's archive, hashed after depthai has loaded it (rule 7): a file that is not the pinned one is refused with the reason,
        and no other version is ever tried. CHECK: getModelFromZoo returns the archive's own path (it did in a scratch venv, 2026-12-16, 3.13.0)."""
        try:
            path = Path(dai.getModelFromZoo(dai.NNModelDescription(MODEL.zoo_identifier, platform=MODEL.platform), useCached=True, progressFormat="none"))
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except Exception as e:
            raise DeviceError(f"detections refused: the model {MODEL.zoo_identifier} could not be loaded from the model zoo: {e}") from None
        if digest != MODEL.sha256:
            raise DeviceError(f"detections refused: the archive {path.name} of {MODEL.zoo_identifier} has the sha256 {digest}; the driver pins {MODEL.sha256}")
        archive = dai.NNArchive(str(path))
        classes = list(archive.getConfigV1().model.heads[0].metadata.classes)  # CHECK: read the same way in the scratch venv; a different head layout would raise here
        self._model_info = (classes, tuple(archive.getInputSize()))
        return archive

    def start(self, names: list[str]) -> None:
        device = self._need()
        for name in names:
            self.mode(name)
        self.stop()
        detecting = "detections" in names
        archive = self._load_model() if detecting else None  # before the pipeline: a refusal leaves nothing running
        pipeline = dai.Pipeline(device)
        queues = {}
        stereo = None
        if "depth" in names or detecting:  # the spatial network needs depth whether or not the depth stream is shown
            stereo = pipeline.create(dai.node.StereoDepth).build(autoCreateCameras=True, size=DEPTH_SIZE, fps=FPS)
        if "depth" in names:
            queues["depth"] = stereo.depth.createOutputQueue()
        camera = None
        if "color" in names or detecting:
            camera = pipeline.create(dai.node.Camera).build(dai.CameraBoardSocket.CAM_A)
        if "color" in names:
            queues["color"] = camera.requestOutput(COLOR_SIZE, dai.ImgFrame.Type.RGB888i, fps=FPS).createOutputQueue()
        if detecting:
            # CHECK: build(camera, stereo, archive) asks the camera for its own output at the model's size and configures the depth source; whether it
            # aligns depth to the colour camera (so a box's distance is the box's) is read on the first run, against a tape measure.
            network = pipeline.create(dai.node.SpatialDetectionNetwork).build(camera, stereo, archive, fps=FPS)
            network.setConfidenceThreshold(self._threshold)
            queues["detections"] = network.out.createOutputQueue()
        pipeline.start()
        self._pipeline, self._queues, self._names = pipeline, queues, list(names)

    def stop(self) -> None:
        if self._pipeline is not None:
            self._pipeline.stop()
            self._pipeline = None
        self._queues = {}
        self._names = []

    def _detection_set(self, msg) -> DetectionSet:
        classes = self._model_info[0] if self._model_info else []
        boxes = []
        for d in msg.detections:
            # CHECK: xmin..ymax are fractions of the model's input image (0 to 1); spatialCoordinates are millimetres in the camera's frame, z forward, 0 with no reading
            x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in (d.xmin, d.ymin, d.xmax, d.ymax))
            if x1 <= x0 or y1 <= y0:
                continue
            z = float(d.spatialCoordinates.z)
            label = d.labelName or (classes[d.label] if 0 <= d.label < len(classes) else str(d.label))
            boxes.append(Box(label, min(1.0, max(0.0, float(d.confidence))), x0, y0, x1 - x0, y1 - y0, round(z / 1000.0, 3) if z > 0 else None))
        seq = msg.getSequenceNum()  # CHECK: the colour output's frame of the same camera shot has the same number
        return DetectionSet("detections", seq, msg.getTimestampDevice() // datetime.timedelta(microseconds=1) * 1000, seq, tuple(boxes),
                            MODEL.sha256, MODEL.zoo_identifier, self._threshold)

    def read(self, timeout: float) -> Frame | DetectionSet | None:
        # One queue per stream: poll each without blocking until the timeout.
        deadline = time.monotonic() + timeout
        while True:
            for name, queue in self._queues.items():
                msg = queue.tryGet()
                if msg is not None and name == "detections":
                    return self._detection_set(msg)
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

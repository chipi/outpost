"""The OAK-D Lite through depthai 3.13.0 (the v3 API).

UNTESTED ON HARDWARE: written from depthai's own docstrings (3.13.0). The first run on the desk's
camera is the test; the lines to check first are marked CHECK.
"""

import datetime
import hashlib
import json
import time
from dataclasses import replace
from pathlib import Path

import depthai as dai  # imported only by the driver's detect()
import numpy as np

from outpost_sensor.drivers.oak_models import DEFAULT as MODEL
from outpost_sensor.device import (
    DETECTION_ENCODING,
    Box,
    DetectionSet,
    Device,
    DeviceError,
    Dump,
    Frame,
    Identity,
    Intrinsics,
    Link,
    MakerFact,
    Setting,
    StreamMode,
    canonical_hash,
    usb_link_kind,
    with_maker_facts,
)

# The sizes this driver asks the pipeline for, not facts of the camera: `read` refuses a frame of any other size and says both, so a pipeline that
# gives another one (SpatialDetectionNetwork resizes its depth source in some builds) is reported on the first frame, not published wrong.
# CHECK on the first run: that depth arrives at 640 x 400 and colour at 640 x 480.
DEPTH_SIZE = (640, 400)
# 4:3 like the pinned model's input, so a box (fractions) lands on the colour image with no crop of ours. The model-size image the network reads is its own
# request, made inside SpatialDetectionNetwork.build and only when the detections stream starts.
COLOR_SIZE = (640, 480)
FPS = 30
ALIGN_TO = "CAM_A"  # the socket depth is aligned to: the colour camera, so a box's distance is the box's, and the depth intrinsics are this socket's
QUEUE = {"maxSize": 4, "blocking": False}  # a small queue that drops its oldest when the reader is slow; depthai 3.13.0's own default is 16, not blocking
PRESET, EXTENDED, SUBPIXEL, CONFIDENCE, MEDIAN = ("depthai.stereo_preset", "depthai.extended_disparity", "depthai.subpixel", "depthai.confidence_threshold",
                                                  "depthai.median_filter")
# The detector runs at this low confidence and the driver drops the boxes below the setting before they reach the reader: a change of the threshold then costs
# no rebuild (a rebuild reloads and re-hashes the 8 MB model and restarts every stream, which a recording sees as a gap). depthai 3.13.0 has a runtime config
# input on the parser (`detectionParser.inputConfig`, DetectionParserConfig) but whether the spatial network honours it is not verified on a device, and a
# lowered threshold that did nothing would be published as applied; the host filter is exact. Raising the floor above a setting's minimum is the only limit.
THRESHOLD_FLOOR = 0.05
# The two stereo options that go through the node's `inputConfig` on a running pipeline (CHECK on a device: that the RVC2 applies them there; the others,
# which the SDK sets on the hardware mode, are read at build and rebuild a running pipeline).
RUNTIME_STEREO = frozenset({CONFIDENCE, MEDIAN})
STEREO_DOCS = "https://docs.luxonis.com/software-v3/depthai/depthai-components/nodes/stereo_depth/"
# The value this driver declares from the maker's document and not from the device (RFC-0046 sections 3.4a and 3.6), for the model the document is about. The quote is the
# page's sensor table as fetched on 2026-12-16 (tags removed, whitespace collapsed) and found there verbatim.
OAK_D_LITE_AF = "OAK-D-LITE-AF"
OAK_D_LITE_FACTS = (MakerFact("color.shutter", "rolling", "https://docs.luxonis.com/hardware/products/OAK-D%20Lite",
                              "IMX214 Type Color DFOV / HFOV / VFOV 81° / 69° / 54° Size 1/3.06 Shutter Type Rolling Focus Auto", "the sensor table, Sensor 2"),)
# The stereo node's post-processing filters (`StereoDepthConfig.postProcessing`, depthai 3.13.0), all off at the start of a session (WORKSHOP-FROM-THE-VIEWERS R11:
# "off by default in a baseline session"): a bare StereoDepthConfig has them off (spatial, temporal and speckle disabled, decimation factor 1, the threshold's range 0 to
# 65535: read in a scratch venv, 2026-12-16), and `start` writes these over the preset's own values, so what is declared is what runs. The hole-filling filter is "RVC4 only" in
# the SDK's own docstring and the OAK-D Lite is an RVC2, so it is not declared.
SPATIAL, TEMPORAL, SPECKLE, DECIMATION, THRESHOLD_MIN, THRESHOLD_MAX = ("depthai.spatial_filter", "depthai.temporal_filter", "depthai.speckle_filter", "depthai.decimation_factor",
                                                                        "depthai.threshold_min_mm", "depthai.threshold_max_mm")
POST_PROCESSING_OFF = {SPATIAL: False, TEMPORAL: False, SPECKLE: False, DECIMATION: 1, THRESHOLD_MIN: 0, THRESHOLD_MAX: 65535}


class OakDevice(Device):
    def __init__(self, info: "dai.DeviceInfo"):
        self.info = info
        self.serial = info.getDeviceId()
        self._device = None
        self._pipeline = None
        self._stereo_node = None  # the running pipeline's stereo node and its config input queue, for the settings that need no rebuild
        self._stereo_queue = None
        self._queues: dict[str, object] = {}
        self._names: list[str] = []
        # `model_input` is the picture the network reads (opt-in, off until switched on): one mode, its size the pinned model's and, once the archive is loaded, the archive's own
        self._default_modes = {"depth": StreamMode("depth", "depth_image", *DEPTH_SIZE, FPS, "16UC1"), "color": StreamMode("color", "image", *COLOR_SIZE, FPS, "rgb8"),
                               "model_input": StreamMode("model_input", "image", *MODEL.input_px, FPS, "rgb8")}
        self._cur = dict(self._default_modes)  # the mode each stream has now: the default until `start` is given another (a rebuild keeps them)
        self._calibration = None
        self._threshold = MODEL.default_threshold
        self._model_info: tuple[list[str], tuple[int, int]] | None = None  # (classes, input size) read from the archive once it is loaded and hashed
        self._per_box = False  # set when a detection came with a distance: only then is it said that boxes have one
        # The stereo settings start at the SDK's own defaults (a bare StereoDepthConfig), and `start` applies all of them over the preset, so what is declared
        # is what runs. CHECK: that these are what a StereoDepth node holds before a preset changes them (a preset's own values are overridden here).
        defaults = dai.StereoDepthConfig()
        self._stereo = {
            PRESET: "DEFAULT",
            EXTENDED: bool(defaults.getExtendedDisparity()),
            SUBPIXEL: bool(defaults.getSubpixel()),
            CONFIDENCE: int(defaults.getConfidenceThreshold()),
            MEDIAN: defaults.getMedianFilter().name,
            **POST_PROCESSING_OFF,
        }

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
        return Link(speed.name, path, hub, "usb")

    def calibration(self) -> tuple[dict, str]:
        self._need()
        cal = self._calibration.eepromToJson()
        return cal, canonical_hash(cal)

    def intrinsics(self, stream: str) -> Intrinsics:
        self._need()
        mode = self.mode(stream)
        socket = getattr(dai.CameraBoardSocket, ALIGN_TO if stream == "depth" else "CAM_A")  # depth is in the aligned socket's view, not the left mono's
        k = self._calibration.getCameraIntrinsics(socket, mode.width, mode.height)
        model, coeffs = self._distortion(socket)
        return Intrinsics(mode.width, mode.height, k[0][0], k[1][1], k[0][2], k[1][2], model, coeffs)

    def _distortion(self, socket) -> tuple[str | None, tuple[float, ...]]:
        """The socket's distortion model (ROS's name for depthai's `CameraModel`) and its coefficients, as the calibration handler gives them: Perspective is
        depthai's 14 [k1,k2,p1,p2,k3,k4,k5,k6,s1,s2,s3,s4,tx,ty] (the OpenCV rational model), Fisheye its 4 [k1..k4]. A model of another kind is not named.
        CHECK on a device: that `getDistortionCoefficients` and `getDistortionModel` answer for CAM_A; that foxglove accepts 14 coefficients under
        "rational_polynomial" (ROS's has 8); and that the depth aligned to CAM_A is in the distorted or the undistorted view of that camera.
        R is not read: the stereo rectification rotations belong to the two mono sockets, which this driver does not stream, and depth is aligned to CAM_A."""
        try:
            kind = self._calibration.getDistortionModel(socket)
            coeffs = tuple(float(c) for c in self._calibration.getDistortionCoefficients(socket))
        except Exception:
            return None, ()  # not read, so not declared
        if kind == dai.CameraModel.Perspective:
            return "rational_polynomial", coeffs
        if kind == dai.CameraModel.Fisheye:
            return "equidistant", coeffs
        return None, ()

    def streams(self) -> list[StreamMode]:
        color, depth = self._cur["color"], self._cur["depth"]
        f = self._stereo[DECIMATION]  # the decimation filter divides the depth image's size on the device; CHECK: by exactly this (the size check in `read` says if not)
        if f > 1:
            depth = replace(depth, width=depth.width // f, height=depth.height // f)
        model = self._cur["model_input"]
        if self._model_info is not None:
            model = replace(model, width=self._model_info[1][0], height=self._model_info[1][1])
        return [depth, color, StreamMode("detections", "detections", color.width, color.height, color.fps, DETECTION_ENCODING, image="color"), model]

    def available_modes(self) -> dict[str, list[StreamMode]]:
        """Depth: the sizes the two mono sensors list (`CameraFeatures.configs`, CAM_B's), at the rates this driver asks for (`FPS`, 15) that the config's
        minFps to maxFps holds. Colour: the sizes CAM_A lists whose shape is 4:3 (the pinned model's, so a box lands on the image with no crop of ours).
        The defaults come first whether the SDK lists them or not. The SDK lists the sensor's ranges and not the steps inside them, so the rates are the
        driver's. CHECK on a device: that `configs` holds `width`, `height`, `minFps`, `maxFps` (named so in 3.13.0's `CameraSensorConfig`), that the
        stereo node and `requestOutput` accept each listed size at each rate, and that the colour camera's ISP can give the default 640 x 480 that is no
        sensor mode."""
        out = {n: [m] for n, m in self._cur.items() if n != "model_input"}
        try:
            by_socket = {c.socket: c for c in self._cameras()}
            for name, socket, shaped in (("depth", dai.CameraBoardSocket.CAM_B, lambda w, h: True), ("color", dai.CameraBoardSocket.CAM_A, lambda w, h: abs(w / h - 4 / 3) < 0.01)):
                feature = by_socket.get(socket)
                default = self._cur[name]
                found = set()
                for cfg in feature.configs if feature is not None else ():
                    if shaped(cfg.width, cfg.height):
                        found.update((cfg.width, cfg.height, r) for r in sorted({FPS, 15}) if cfg.minFps <= r <= cfg.maxFps)
                found.discard((default.width, default.height, default.fps))
                out[name] = [default] + [replace(default, width=w, height=h, fps=f) for w, h, f in sorted(found, reverse=True)]
        except Exception:
            pass  # the SDK did not list them, so the defaults are the only modes declared
        out["detections"] = [self.streams()[2]]
        out["model_input"] = [self.streams()[3]]
        return out

    def _cameras(self) -> list:
        return list(self._need().getConnectedCameraFeatures())  # CHECK: CameraFeatures.supportedTypes holds CameraSensorType, hasAutofocus is a bool

    def _maker_facts(self) -> tuple:
        return OAK_D_LITE_FACTS if self.identity().model == OAK_D_LITE_AF else ()

    def capabilities(self) -> dict:
        return with_maker_facts(self._read_capabilities(), self._maker_facts())[0]

    def capability_origins(self) -> dict:
        return with_maker_facts(self._read_capabilities(), self._maker_facts())[1]

    def _read_capabilities(self) -> dict:
        """What is read from the device or from what this driver runs (RFC-0046 section 3.4a, and CONTRACT.md "Drivers": only what is read). A fixed
        fact of the model (that depth is passive stereo, that there is no dot projector) is on the model's sensor page, not here."""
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
            # the three the stereo settings back, and the preset in use
            "depth.extended_range": True,
            "depth.subpixel": True,
            "depth.confidence": True,
            "depth.preset": self._stereo[PRESET],
            # the filters the post-processing settings back, which the stereo node runs on the device
            "filters.spatial": "device",
            "filters.temporal": "device",
            "filters.decimation": "device",
            "compute.inference": True,
            # The model this driver runs, from the pin table: the stream refuses to start unless the archive depthai loads hashes to it.
            "model.name": MODEL.zoo_identifier,
            "model.sha256": MODEL.sha256,
            "threshold": self._threshold,
        }
        if self._per_box:  # a box has had a distance: read from a detection, not assumed from how the network is built
            caps["depth.per_box"] = True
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
        try:
            caps["emitter.present"] = bool(self._need().getIrDrivers())  # CHECK: an empty list on an OAK-D Lite, the LM3644 on an OAK-D Pro (depthai's own docstring)
        except Exception:
            pass
        try:
            cameras = self._cameras()
            colour = [c for c in cameras if dai.CameraSensorType.COLOR in c.supportedTypes]
            caps["streams.color"] = bool(colour)
            caps["streams.mono"] = any(dai.CameraSensorType.MONO in c.supportedTypes for c in cameras)
            if colour:
                caps["color.focus"] = "auto" if colour[0].hasAutofocus else "fixed"
        except Exception:
            pass
        return caps

    def settings(self) -> list[Setting]:
        """The detector's threshold and the stereo node's five options, each a depthai 3.13.0 call made when the pipeline is built (`apply` says which
        change a running pipeline takes without a rebuild). CHECK: that each call takes effect through `StereoDepth.initialConfig` after `build`, and that the RVC2 accepts every
        preset the SDK lists (an unsupported one fails at `start`, and the reader reports that as its fault)."""
        presets = tuple(dai.node.StereoDepth.PresetMode.__members__)
        medians = tuple(dai.StereoDepthConfig.MedianFilter.__members__)
        return [
            Setting(
                "detections.threshold", "range", self._threshold, "The confidence below which a box is dropped (by the driver on the host; the detector runs at a floor of 0.05, so this cannot go lower).",
                "https://docs.luxonis.com/software-v3/depthai/depthai-components/nodes/spatial_detection_network/",
                unit="fraction", minimum=THRESHOLD_FLOOR, maximum=1.0, step=0.05, term="threshold",
            ),
            Setting(PRESET, "enum", self._stereo[PRESET], "The maker's named starting configuration of the stereo node (StereoDepth.build presetMode); the options below are applied over it.",
                    STEREO_DOCS, values=presets, term="depth.preset"),
            Setting(EXTENDED, "bool", self._stereo[EXTENDED], "Doubles the disparity search range, so nearer objects have a depth (StereoDepthConfig.setExtendedDisparity).",
                    STEREO_DOCS, term="depth.extended_range"),
            Setting(SUBPIXEL, "bool", self._stereo[SUBPIXEL], "Computes disparity between whole pixels, for finer depth at long range (StereoDepthConfig.setSubpixel).",
                    STEREO_DOCS, term="depth.subpixel"),
            Setting(CONFIDENCE, "range", self._stereo[CONFIDENCE], "How sure the matcher must be of a pixel's depth to keep it: a higher number keeps fewer pixels (StereoDepthConfig.setConfidenceThreshold).",
                    STEREO_DOCS, unit="level", minimum=0, maximum=255, step=1),
            Setting(MEDIAN, "enum", self._stereo[MEDIAN], "The size of the median filter applied to the depth, or none (StereoDepthConfig.setMedianFilter).",
                    STEREO_DOCS, values=medians),
            Setting(SPATIAL, "bool", self._stereo[SPATIAL], "The spatial post-processing filter, which smooths the depth between neighbouring pixels; off in a baseline session (postProcessing.spatialFilter).",
                    STEREO_DOCS),
            Setting(TEMPORAL, "bool", self._stereo[TEMPORAL], "The temporal post-processing filter, which smooths the depth over the last frames and keeps a pixel's value a few frames; off in a baseline session (postProcessing.temporalFilter).",
                    STEREO_DOCS),
            Setting(SPECKLE, "bool", self._stereo[SPECKLE], "The speckle post-processing filter, which removes small isolated patches of depth; off in a baseline session (postProcessing.speckleFilter).",
                    STEREO_DOCS),
            Setting(DECIMATION, "range", self._stereo[DECIMATION], "The decimation post-processing filter's factor: 1 is off, 2 halves the depth image's width and height, and so on; it must divide both (postProcessing.decimationFilter.decimationFactor).",
                    STEREO_DOCS, unit="x", minimum=1, maximum=8, step=1),
            Setting(THRESHOLD_MIN, "range", self._stereo[THRESHOLD_MIN], "The nearest depth kept: nearer pixels are dropped; 0 is off (postProcessing.thresholdFilter.minRange).",
                    STEREO_DOCS, unit="mm", minimum=0, maximum=65535, step=1),
            Setting(THRESHOLD_MAX, "range", self._stereo[THRESHOLD_MAX], "The farthest depth kept: farther pixels are dropped; 65535 is off (postProcessing.thresholdFilter.maxRange).",
                    STEREO_DOCS, unit="mm", minimum=0, maximum=65535, step=1),
        ]

    def apply(self, values: dict) -> bool:
        for name in values:
            if name != "detections.threshold" and name not in self._stereo:
                raise DeviceError(f"no setting {name!r}")
        if DECIMATION in values:
            f, depth = int(values[DECIMATION]), self._cur["depth"]
            if depth.width % f or depth.height % f:
                raise DeviceError(f"{DECIMATION} = {f}: the depth mode {depth.width} x {depth.height} does not divide by it")
        if THRESHOLD_MIN in values or THRESHOLD_MAX in values:
            low, high = values.get(THRESHOLD_MIN, self._stereo[THRESHOLD_MIN]), values.get(THRESHOLD_MAX, self._stereo[THRESHOLD_MAX])
            if low > high:
                raise DeviceError(f"{THRESHOLD_MIN} = {low} is above {THRESHOLD_MAX} = {high}")
        for name, value in values.items():
            if name == "detections.threshold":
                self._threshold = float(value)
            else:
                self._stereo[name] = int(value) if name in (CONFIDENCE, DECIMATION, THRESHOLD_MIN, THRESHOLD_MAX) else value
        stereo_running = bool({"depth", "detections", "model_input"} & set(self._names))
        changed = set(values) & set(self._stereo)
        if not stereo_running or not changed:
            return False  # the threshold is read per detection on the host; a stopped pipeline reads the values at its next start
        if changed <= RUNTIME_STEREO and self._stereo_queue is not None:
            try:
                config = self._stereo_node.initialConfig  # the node's own config, preset values kept; CHECK: that sending it changes the running node
                config.setConfidenceThreshold(self._stereo[CONFIDENCE])
                config.setMedianFilter(dai.StereoDepthConfig.MedianFilter.__members__[self._stereo[MEDIAN]])
                self._stereo_queue.send(config)
                return False
            except Exception:
                pass  # a queue the device refused: the rebuild below applies the same values
        self.start(list(self._names))
        return True

    def settings_dump(self) -> Dump | None:
        """The pipeline the device runs, as depthai serialises it (`Pipeline.serializeToJson`, 3.13.0: "Returns whole pipeline represented as JSON"), without its
        assets (the 8 MB model is named by its sha256 elsewhere): sorted keys, compact, so the same pipeline is the same bytes. None when no pipeline runs.
        CHECK on a device: that it serialises after `start`, what it holds of the stereo config and the node settings, and that the same pipeline gives the same bytes."""
        if self._pipeline is None:
            return None
        text = json.dumps(self._pipeline.serializeToJson(False), sort_keys=True, separators=(",", ":"))
        return Dump(text.encode(), "depthai-pipeline-json", f"{self.serial}-pipeline.json")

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

    def start(self, names: list[str], modes: dict[str, StreamMode] | None = None) -> None:
        device = self._need()
        for name in names:
            self.mode(name)
        self.stop()
        if modes is not None:  # a stream not asked for a mode is in its default; a rebuild for a setting (no `modes`) keeps what runs
            self._cur = {**self._default_modes, **modes}
        depth, color = self._cur["depth"], self._cur["color"]
        detecting = "detections" in names
        network_wanted = detecting or "model_input" in names   # the picture the network reads comes from the network node, so asking for it builds the node
        archive = self._load_model() if network_wanted else None  # before the pipeline: a refusal leaves nothing running
        pipeline = dai.Pipeline(device)
        queues = {}
        stereo = None
        if "depth" in names or network_wanted:  # the spatial network needs depth whether or not the depth stream is shown
            members = dai.node.StereoDepth.PresetMode.__members__
            stereo = pipeline.create(dai.node.StereoDepth).build(autoCreateCameras=True, presetMode=members[self._stereo[PRESET]], size=(depth.width, depth.height), fps=depth.fps)
            self._stereo_node, self._stereo_queue = stereo, stereo.inputConfig.createInputQueue(maxSize=1, blocking=False)
            config = stereo.initialConfig  # the settings, over the preset's own values; CHECK: they take effect through initialConfig after build
            config.setExtendedDisparity(self._stereo[EXTENDED])
            config.setSubpixel(self._stereo[SUBPIXEL])
            config.setConfidenceThreshold(self._stereo[CONFIDENCE])
            config.setMedianFilter(dai.StereoDepthConfig.MedianFilter.__members__[self._stereo[MEDIAN]])
            # CHECK on a device: that `postProcessing` is the node's own config (assignment through it reached a bare StereoDepthConfig in a scratch venv) and that an
            # RVC2 applies each of these; these rebuild a running pipeline (they are not in RUNTIME_STEREO)
            post = config.postProcessing
            post.spatialFilter.enable, post.temporalFilter.enable, post.speckleFilter.enable = self._stereo[SPATIAL], self._stereo[TEMPORAL], self._stereo[SPECKLE]
            post.decimationFilter.decimationFactor = self._stereo[DECIMATION]
            post.thresholdFilter.minRange, post.thresholdFilter.maxRange = self._stereo[THRESHOLD_MIN], self._stereo[THRESHOLD_MAX]
            stereo.setDepthAlign(getattr(dai.CameraBoardSocket, ALIGN_TO))  # CHECK: SpatialDetectionNetwork.build may set its own alignment and output size; read's size check says so
        if "depth" in names:
            queues["depth"] = stereo.depth.createOutputQueue(**QUEUE)
        camera = None
        if "color" in names or network_wanted:
            camera = pipeline.create(dai.node.Camera).build(dai.CameraBoardSocket.CAM_A)
        if "color" in names:
            queues["color"] = camera.requestOutput((color.width, color.height), dai.ImgFrame.Type.RGB888i, fps=color.fps).createOutputQueue(**QUEUE)
        if network_wanted:
            # CHECK: build(camera, stereo, archive) asks the camera for its own output at the model's size (the only model-size image, made only here) and
            # configures the depth source; that a box's distance is the box's (depth aligned to the colour camera) is read on the first run, against a tape measure.
            network = pipeline.create(dai.node.SpatialDetectionNetwork).build(camera, stereo, archive, fps=color.fps)
            network.setConfidenceThreshold(THRESHOLD_FLOOR)
            if detecting:
                queues["detections"] = network.out.createOutputQueue(**QUEUE)
            if "model_input" in names:
                # CHECK on a device: that `passthrough` carries the frame the inference ran on (depthai 3.13.0's own docstring says so), in the network's input size and colour order
                queues["model_input"] = network.passthrough.createOutputQueue(**QUEUE)
        pipeline.start()
        self._pipeline, self._queues, self._names = pipeline, queues, list(names)

    def stop(self) -> None:
        if self._pipeline is not None:
            self._pipeline.stop()
            self._pipeline = None
        self._stereo_node = self._stereo_queue = None
        self._queues = {}
        self._names = []

    def _detection_set(self, msg) -> DetectionSet:
        classes = self._model_info[0] if self._model_info else []
        boxes = []
        for d in msg.detections:
            # CHECK: xmin..ymax are fractions of the model's input image (0 to 1); spatialCoordinates are millimetres in the camera's frame, z forward, 0 with no reading
            if float(d.confidence) < self._threshold:
                continue
            x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in (d.xmin, d.ymin, d.xmax, d.ymax))
            if x1 <= x0 or y1 <= y0:
                continue
            z = float(d.spatialCoordinates.z)
            self._per_box = self._per_box or z > 0
            # CHECK on a device: that spatialCoordinates.x and .y are millimetres in the same frame as z, and the sign of y (the lab's camera frame has y DOWN; if depthai's is up, y_m is wrong in sign).
            # Not run on a camera: none was attached. A box with no depth reading (z 0), or whose message has no x or y, has no position.
            sx, sy = (getattr(d.spatialCoordinates, a, None) for a in ("x", "y"))
            pos = (round(float(sx) / 1000.0, 3), round(float(sy) / 1000.0, 3), round(z / 1000.0, 3)) if z > 0 and sx is not None and sy is not None else (None, None, None)
            label = d.labelName or (classes[d.label] if 0 <= d.label < len(classes) else str(d.label))
            boxes.append(Box(label, min(1.0, max(0.0, float(d.confidence))), x0, y0, x1 - x0, y1 - y0, round(z / 1000.0, 3) if z > 0 else None, *pos))
        seq = msg.getSequenceNum()  # CHECK: the colour output's frame of the same camera shot has the same number
        return DetectionSet("detections", seq, msg.getTimestampDevice() // datetime.timedelta(microseconds=1) * 1000, seq,
                            tuple(sorted(boxes, key=lambda b: -b.confidence)),  # the first is the best box; the detector's own order is not relied on
                            MODEL.sha256, MODEL.zoo_identifier, self._threshold)

    @staticmethod
    def _exposure_us(msg) -> float | None:
        """The frame's exposure time in microseconds. CHECK on a device: `ImgFrame.getExposureTime()` is a datetime.timedelta in depthai 3.13.0 and is filled for a camera
        frame (the frame's own metadata, not the setting); a frame that cannot say gives None, which the stats show as "not given", never a zero."""
        try:
            return msg.getExposureTime() / datetime.timedelta(microseconds=1)
        except Exception:
            return None

    def _model_frame(self, msg) -> Frame:
        """The network's input picture as an rgb8 frame. CHECK on a device: `ImgFrame.getCvFrame()` gives the passthrough frame as interleaved BGR whatever its planar or
        interleaved wire type, which is turned to RGB here; the size check says if the SDK gave another size than the model's."""
        data = np.ascontiguousarray(msg.getCvFrame()[..., ::-1])
        mode = self.mode("model_input")
        if tuple(data.shape[:2]) != (mode.height, mode.width):
            raise DeviceError(f"the model_input frame is {data.shape[1]} x {data.shape[0]}, the stream declares {mode.width} x {mode.height}: "
                              "the network's input is not the size the driver declared")
        return Frame("model_input", msg.getSequenceNum(), msg.getTimestampDevice() // datetime.timedelta(microseconds=1) * 1000, data, "rgb8")

    def read(self, timeout: float) -> Frame | DetectionSet | None:
        # One queue per stream: poll each without blocking until the timeout.
        deadline = time.monotonic() + timeout
        while True:
            for name, queue in self._queues.items():
                msg = queue.tryGet()
                if msg is not None and name == "detections":
                    return self._detection_set(msg)
                if msg is not None and name == "model_input":
                    return self._model_frame(msg)
                if msg is not None:
                    data = msg.getFrame()  # CHECK: RAW16 depth in mm as uint16 HxW, RGB888i as HxWx3 RGB
                    mode = self.mode(name)
                    if tuple(data.shape[:2]) != (mode.height, mode.width):
                        raise DeviceError(f"the {name} frame is {data.shape[1]} x {data.shape[0]}, the stream declares {mode.width} x {mode.height}: "
                                          "the pipeline gave another size than the driver asked for")
                    return Frame(name, msg.getSequenceNum(), msg.getTimestampDevice() // datetime.timedelta(microseconds=1) * 1000, data, mode.encoding,
                                 self._exposure_us(msg) if name == "color" else None)
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.002)


def detect() -> list[OakDevice]:
    return [OakDevice(info) for info in dai.Device.getAllAvailableDevices()]

"""The OAK driver with depthai replaced by a stub (the SDK's API is checked against 3.13.0 by hand; no camera here): what it declares, what
it builds on `start`, and what it refuses. The first run on the desk's OAK-D Lite is the real test; `outpost-sensor check --device oak` settles it."""

import importlib
import sys
import types
import unittest
from types import SimpleNamespace as NS
from unittest import mock

import numpy as np

from outpost_sensor.device import DeviceError, validate_settings
from outpost_sensor.vocabulary import validate_capabilities

KINDS = ["depth_image", "image", "detections"]


def make_dai():
    dai = mock.MagicMock()
    dai.__version__ = "3.13.0"
    dai.node.StereoDepth.PresetMode.__members__ = {n: n for n in ("FAST_ACCURACY", "FAST_DENSITY", "DEFAULT", "FACE", "HIGH_DETAIL", "ROBOTICS")}
    dai.node.StereoDepth.PresetMode.DEFAULT = "preset-default"
    dai.StereoDepthConfig.MedianFilter.__members__ = {n: n for n in ("MEDIAN_OFF", "KERNEL_3x3", "KERNEL_5x5", "KERNEL_7x7")}
    defaults = dai.StereoDepthConfig.return_value
    defaults.getExtendedDisparity.return_value = False
    defaults.getSubpixel.return_value = True
    defaults.getConfidenceThreshold.return_value = 55
    defaults.getMedianFilter.return_value = NS(name="MEDIAN_OFF")
    dai.CameraBoardSocket = NS(CAM_A="CAM_A", CAM_B="CAM_B", CAM_C="CAM_C")
    dai.CameraSensorType = NS(COLOR="COLOR", MONO="MONO")
    return dai


def camera(socket, types_, autofocus=False):
    return NS(socket=socket, supportedTypes=types_, hasAutofocus=autofocus, width=100, height=100)


def make_device(dai, ir=(), cameras=None):
    # a fresh import against this stub: the module keeps the `dai` it was imported with, and the package would otherwise hand a later test the first one
    import outpost_sensor.drivers as package

    with mock.patch.dict(sys.modules, {"depthai": dai}):
        sys.modules.pop("outpost_sensor.drivers.oak_device", None)
        oak_device = importlib.import_module("outpost_sensor.drivers.oak_device")
    if hasattr(package, "oak_device"):
        delattr(package, "oak_device")
    info = mock.MagicMock()
    info.getDeviceId.return_value = "0000000000000000AA"
    info.name = "0.1.4"
    d = oak_device.OakDevice(info)
    d._mod = oak_device
    d._device = mock.MagicMock()
    d._device.getDeviceId.return_value = "0000000000000000AA"
    d._device.getOSVersion.return_value = ""
    d._device.getUsbSpeed.return_value.name = "SUPER"
    d._device.getConnectedIMU.return_value = "NONE"
    d._device.getIrDrivers.return_value = list(ir)
    d._device.getConnectedCameraFeatures.return_value = cameras if cameras is not None else [
        camera("CAM_A", ["COLOR"], autofocus=True), camera("CAM_B", ["MONO"]), camera("CAM_C", ["MONO"])]
    d._calibration = mock.MagicMock()
    d._calibration.getEepromData.return_value.productName = "OAK-D-LITE-AF"
    d._calibration.getEepromData.return_value.boardName = "DM9095"
    d._calibration.getEepromData.return_value.boardRev = "R3M2E5"
    d._calibration.getBaselineDistance.return_value = 7.556
    d._calibration.getCameraIntrinsics.return_value = [[500.0, 0, 320.0], [0, 501.0, 200.0], [0, 0, 1]]
    return d


class TestSettings(unittest.TestCase):
    def setUp(self):
        self.dai = make_dai()
        self.d = make_device(self.dai)

    def by_name(self):
        return {s.name: s for s in self.d.settings()}

    def test_the_stereo_settings_are_declared_typed_with_their_terms_and_the_sdks_own_defaults(self):
        s = self.by_name()
        self.assertEqual(sorted(s), ["depthai.confidence_threshold", "depthai.decimation_factor", "depthai.extended_disparity", "depthai.median_filter",
                                     "depthai.spatial_filter", "depthai.speckle_filter", "depthai.stereo_preset", "depthai.subpixel", "depthai.temporal_filter",
                                     "depthai.threshold_max_mm", "depthai.threshold_min_mm", "detections.threshold"])
        self.assertEqual((s["depthai.stereo_preset"].type, s["depthai.stereo_preset"].term, s["depthai.stereo_preset"].value), ("enum", "depth.preset", "DEFAULT"))
        self.assertIn("ROBOTICS", s["depthai.stereo_preset"].values)
        self.assertEqual((s["depthai.extended_disparity"].type, s["depthai.extended_disparity"].term, s["depthai.extended_disparity"].value), ("bool", "depth.extended_range", False))
        self.assertEqual((s["depthai.subpixel"].type, s["depthai.subpixel"].term, s["depthai.subpixel"].value), ("bool", "depth.subpixel", True))
        c = s["depthai.confidence_threshold"]
        self.assertEqual((c.type, c.minimum, c.maximum, c.step, c.value, c.term), ("range", 0, 255, 1, 55, None))
        m = s["depthai.median_filter"]
        self.assertEqual((m.type, m.values, m.value, m.term), ("enum", ("MEDIAN_OFF", "KERNEL_3x3", "KERNEL_5x5", "KERNEL_7x7"), "MEDIAN_OFF", None))
        validate_settings(self.d.settings(), KINDS)
        for setting in s.values():
            self.assertTrue(setting.source.startswith("https://docs.luxonis.com/"))

    def test_apply_changes_the_declared_value_and_only_declared_names_are_accepted(self):
        self.d.apply({"depthai.subpixel": False, "depthai.confidence_threshold": 200, "depthai.median_filter": "KERNEL_5x5", "depthai.stereo_preset": "ROBOTICS"})
        s = self.by_name()
        self.assertEqual((s["depthai.subpixel"].value, s["depthai.confidence_threshold"].value, s["depthai.median_filter"].value, s["depthai.stereo_preset"].value),
                         (False, 200, "KERNEL_5x5", "ROBOTICS"))
        with self.assertRaises(DeviceError):
            self.d.apply({"depthai.nope": 1})

    def test_a_running_pipeline_is_rebuilt_for_the_options_the_node_reads_at_build_and_a_stopped_one_is_not_started(self):
        self.d.apply({"depthai.extended_disparity": True})
        self.dai.Pipeline.assert_not_called()
        self.d.start(["depth"])
        stereo = self.dai.Pipeline.return_value.create.return_value.build.return_value
        stereo.initialConfig.setExtendedDisparity.assert_called_with(True)
        for change in ({"depthai.extended_disparity": False}, {"depthai.subpixel": False}, {"depthai.stereo_preset": "FACE"}):
            before = self.dai.Pipeline.call_count
            self.assertTrue(self.d.apply(change), change)  # True: the streams restarted, which the reader must know
            self.assertEqual(self.dai.Pipeline.call_count, before + 1, change)

    def test_the_stereo_confidence_and_median_filter_change_on_a_running_pipeline_through_the_nodes_config_input_with_no_rebuild(self):
        self.d.start(["depth"])
        stereo = self.dai.Pipeline.return_value.create.return_value.build.return_value
        queue = stereo.inputConfig.createInputQueue.return_value
        self.assertFalse(self.d.apply({"depthai.confidence_threshold": 10, "depthai.median_filter": "KERNEL_5x5"}))
        self.assertEqual(self.dai.Pipeline.call_count, 1)
        stereo.initialConfig.setConfidenceThreshold.assert_called_with(10)
        stereo.initialConfig.setMedianFilter.assert_called_with("KERNEL_5x5")
        queue.send.assert_called_once_with(stereo.initialConfig)
        self.assertEqual(self.by_name()["depthai.confidence_threshold"].value, 10)

    def test_a_config_input_that_refuses_falls_back_to_a_rebuild_with_the_new_values(self):
        self.d.start(["depth"])
        stereo = self.dai.Pipeline.return_value.create.return_value.build.return_value
        stereo.inputConfig.createInputQueue.return_value.send.side_effect = RuntimeError("queue closed")
        self.d.apply({"depthai.confidence_threshold": 10})
        self.assertEqual(self.dai.Pipeline.call_count, 2)
        stereo.initialConfig.setConfidenceThreshold.assert_called_with(10)

    def test_the_detection_threshold_never_rebuilds_and_is_applied_on_the_host_over_a_low_device_floor(self):
        d = self.d
        d._model_info = (["person"], (512, 384))
        with mock.patch.object(d, "_load_model", return_value=object()):
            d.start(["detections"])
        network = self.dai.Pipeline.return_value.create.return_value.build.return_value
        network.setConfidenceThreshold.assert_called_with(d._mod.THRESHOLD_FLOOR)
        self.assertLess(d._mod.THRESHOLD_FLOOR, 0.1)
        d.apply({"detections.threshold": 0.8})
        self.assertEqual(self.dai.Pipeline.call_count, 1)
        box = lambda c: NS(xmin=0.1, ymin=0.1, xmax=0.4, ymax=0.5, label=0, labelName="person", confidence=c, spatialCoordinates=NS(z=1000.0))
        msg = NS(detections=[box(0.3), box(0.79), box(0.8), box(0.95)], getSequenceNum=lambda: 3, getTimestampDevice=lambda: __import__("datetime").timedelta(milliseconds=5))
        got = d._detection_set(msg)
        self.assertEqual([b.confidence for b in got.boxes], [0.95, 0.8])  # the first is the best box: highest confidence first, whatever order the detector gave
        self.assertEqual(got.threshold, 0.8)  # the set says the threshold it was filtered at
        d.apply({"detections.threshold": 0.2})
        self.assertEqual([b.confidence for b in d._detection_set(msg).boxes], [0.95, 0.8, 0.79, 0.3])
        self.assertEqual(self.dai.Pipeline.call_count, 1)

    def test_the_threshold_is_declared_from_the_floor_up(self):
        (t,) = [s for s in self.d.settings() if s.name == "detections.threshold"]
        self.assertEqual(t.minimum, self.d._mod.THRESHOLD_FLOOR)


class TestPostProcessing(unittest.TestCase):
    """R11: the stereo node's own post-processing filters as settings, all off in a baseline session, written over the preset's values at each start."""

    def setUp(self):
        self.dai = make_dai()
        self.d = make_device(self.dai)
        self.pipeline = self.dai.Pipeline.return_value
        self.node = self.pipeline.create.return_value

    def by_name(self):
        return {s.name: s for s in self.d.settings()}

    def test_every_filter_is_declared_and_off(self):
        s = self.by_name()
        self.assertEqual({n: s[n].value for n in ("depthai.spatial_filter", "depthai.temporal_filter", "depthai.speckle_filter", "depthai.decimation_factor",
                                                  "depthai.threshold_min_mm", "depthai.threshold_max_mm")},
                         {"depthai.spatial_filter": False, "depthai.temporal_filter": False, "depthai.speckle_filter": False, "depthai.decimation_factor": 1,
                          "depthai.threshold_min_mm": 0, "depthai.threshold_max_mm": 65535})
        self.assertEqual([s[n].type for n in ("depthai.spatial_filter", "depthai.decimation_factor", "depthai.threshold_min_mm")], ["bool", "range", "range"])
        validate_settings(self.d.settings(), KINDS)
        caps = self.d.capabilities()
        self.assertEqual((caps["filters.spatial"], caps["filters.temporal"], caps["filters.decimation"]), ("device", "device", "device"))
        validate_capabilities(caps, KINDS)

    def test_start_writes_the_off_values_over_the_preset_and_a_changed_one_rebuilds_with_it(self):
        self.d.start(["depth"])
        post = self.node.build.return_value.initialConfig.postProcessing
        self.assertEqual((post.spatialFilter.enable, post.temporalFilter.enable, post.speckleFilter.enable, post.decimationFilter.decimationFactor,
                          post.thresholdFilter.minRange, post.thresholdFilter.maxRange), (False, False, False, 1, 0, 65535))
        self.assertTrue(self.d.apply({"depthai.spatial_filter": True, "depthai.threshold_max_mm": 3000}))
        post = self.node.build.return_value.initialConfig.postProcessing
        self.assertEqual((post.spatialFilter.enable, post.thresholdFilter.maxRange), (True, 3000))

    def test_decimation_divides_the_declared_depth_size_and_one_that_does_not_divide_is_refused(self):
        self.assertEqual((self.d.mode("depth").width, self.d.mode("depth").height), (640, 400))
        self.d.apply({"depthai.decimation_factor": 2})
        self.assertEqual((self.d.mode("depth").width, self.d.mode("depth").height), (320, 200))
        self.assertEqual(self.d.intrinsics("depth").width, 320)
        with self.assertRaisesRegex(DeviceError, "does not divide"):
            self.d.apply({"depthai.decimation_factor": 3})
        self.assertEqual(self.d.mode("depth").width, 320)

    def test_a_minimum_above_the_maximum_is_refused_and_nothing_changes(self):
        with self.assertRaisesRegex(DeviceError, "above"):
            self.d.apply({"depthai.threshold_min_mm": 5000, "depthai.threshold_max_mm": 4000})
        self.assertEqual(self.by_name()["depthai.threshold_min_mm"].value, 0)


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.dai = make_dai()
        self.d = make_device(self.dai)
        self.pipeline = self.dai.Pipeline.return_value
        self.node = self.pipeline.create.return_value

    def test_the_stereo_node_gets_the_preset_the_settings_and_the_alignment_target(self):
        self.d.apply({"depthai.stereo_preset": "FACE", "depthai.subpixel": False, "depthai.median_filter": "KERNEL_7x7"})
        self.d.start(["depth"])
        build = self.node.build
        self.assertEqual(build.call_args.kwargs["autoCreateCameras"], True)
        self.assertEqual(build.call_args.kwargs["size"], self.d._mod.DEPTH_SIZE)
        config = build.return_value.initialConfig
        config.setSubpixel.assert_called_with(False)
        config.setMedianFilter.assert_called_with("KERNEL_7x7")
        config.setConfidenceThreshold.assert_called_with(55)
        build.return_value.setDepthAlign.assert_called_with("CAM_A")

    def test_no_colour_output_at_the_models_size_is_ever_asked_for_and_the_network_is_built_only_with_the_detections_stream(self):
        self.d.start(["depth", "color"])
        sizes = [c.args[0] for c in self.node.build.return_value.requestOutput.call_args_list]
        self.assertEqual(sizes, [self.d._mod.COLOR_SIZE])
        self.assertNotIn((512, 384), sizes)
        self.assertEqual([c.args[0] for c in self.pipeline.create.call_args_list].count(self.dai.node.SpatialDetectionNetwork), 0)

    def test_every_output_queue_is_small_and_never_blocks_the_device(self):
        with mock.patch.object(self.d, "_load_model", return_value=object()):
            self.d.start(["depth", "color", "detections"])
        built = self.node.build.return_value
        calls = (built.depth.createOutputQueue.call_args_list + built.out.createOutputQueue.call_args_list
                 + built.requestOutput.return_value.createOutputQueue.call_args_list)
        self.assertEqual(len(calls), 3)
        for call in calls:
            self.assertEqual(call.kwargs, {"maxSize": 4, "blocking": False})


class TestModes(unittest.TestCase):
    def setUp(self):
        self.dai = make_dai()
        self.d = make_device(self.dai, cameras=[
            NS(**{**camera("CAM_A", ["COLOR"], autofocus=True).__dict__, "configs": [NS(width=4056, height=3040, minFps=1, maxFps=30), NS(width=1920, height=1080, minFps=1, maxFps=60)]}),
            NS(**{**camera("CAM_B", ["MONO"]).__dict__, "configs": [NS(width=640, height=400, minFps=1, maxFps=120), NS(width=640, height=480, minFps=1, maxFps=120),
                                                                   NS(width=1280, height=800, minFps=1, maxFps=20)]}),
        ])

    def test_depth_modes_are_the_sensors_listed_sizes_at_the_rates_its_range_holds_the_default_first(self):
        depth = [(m.width, m.height, m.fps) for m in self.d.available_modes()["depth"]]
        self.assertEqual(depth, [(640, 400, 30), (1280, 800, 15), (640, 480, 30), (640, 480, 15), (640, 400, 15)])

    def test_colour_modes_are_the_listed_sizes_of_the_models_shape_only(self):
        color = [(m.width, m.height, m.fps) for m in self.d.available_modes()["color"]]
        self.assertEqual(color, [(640, 480, 30), (4056, 3040, 30), (4056, 3040, 15)])  # 1920 x 1080 is 16:9: a box would not land on it

    def test_detections_have_one_mode_the_colours_size_and_a_device_that_lists_nothing_offers_its_defaults(self):
        self.assertEqual(len(self.d.available_modes()["detections"]), 1)
        bare = make_device(make_dai())
        self.assertEqual({n: len(v) for n, v in bare.available_modes().items()}, {"depth": 1, "color": 1, "detections": 1, "model_input": 1})
        from outpost_sensor.device import validate_available_modes
        validate_available_modes(bare.streams(), bare.available_modes())

    def test_a_chosen_mode_is_what_the_pipeline_is_asked_for_and_what_streams_reports_and_a_rebuild_keeps_it(self):
        pipeline = self.dai.Pipeline.return_value
        node = pipeline.create.return_value
        depth = [m for m in self.d.available_modes()["depth"] if (m.width, m.height, m.fps) == (640, 480, 15)][0]
        color = [m for m in self.d.available_modes()["color"] if (m.width, m.height, m.fps) == (4056, 3040, 15)][0]
        self.d.start(["depth", "color"], modes={"depth": depth, "color": color})
        stereo = lambda: [c for c in node.build.call_args_list if "size" in c.kwargs][-1].kwargs
        self.assertEqual((stereo()["size"], stereo()["fps"]), ((640, 480), 15))
        node.build.return_value.requestOutput.assert_called_with((4056, 3040), self.dai.ImgFrame.Type.RGB888i, fps=15)
        self.assertEqual((self.d.mode("depth"), self.d.mode("color")), (depth, color))
        self.assertEqual((self.d.mode("detections").width, self.d.mode("detections").height), (4056, 3040))
        self.d.apply({"depthai.stereo_preset": "FACE"})  # a rebuild with no modes asked for: what runs stays
        self.assertEqual(stereo()["size"], (640, 480))
        self.d.start(["depth"], modes={})  # asked for none: the defaults
        self.assertEqual(self.d.mode("depth").width, 640)
        self.assertEqual(self.d.mode("depth").height, 400)


class TestDeclaredFromTheDevice(unittest.TestCase):
    def caps(self, **kw):
        return make_device(make_dai(), **kw).capabilities()

    def test_what_the_driver_only_assumed_is_not_declared(self):
        caps = self.caps()
        for term in ("depth.method", "compute.encode", "filters.hole_filling", "depth.per_box", "calibration.write", "calibration.self",
                     "record.native", "exposure.auto", "exposure.roi", "exposure.manual_us", "gain", "hdr", "align.depth_to_color", "depth.where", "compute.where"):
            self.assertNotIn(term, caps, term)
        validate_capabilities(caps, KINDS)

    def test_the_emitter_the_colour_focus_and_the_streams_are_read_from_the_device(self):
        caps = self.caps()
        self.assertEqual((caps["emitter.present"], caps["color.focus"], caps["streams.color"], caps["streams.mono"]), (False, "auto", True, True))
        pro = self.caps(ir=[("LM3644", 2, 0x63)], cameras=[camera("CAM_A", ["COLOR"], autofocus=False), camera("CAM_B", ["MONO"])])
        self.assertEqual((pro["emitter.present"], pro["color.focus"]), (True, "fixed"))
        none = self.caps(cameras=[camera("CAM_B", ["MONO"])])
        self.assertEqual((none["streams.color"], none["streams.mono"]), (False, True))
        self.assertNotIn("color.focus", none)  # no colour camera: nothing to say about its focus

    def test_the_identity_link_baseline_imu_and_model_are_read_or_pinned(self):
        from outpost_sensor.drivers import oak_models

        caps = self.caps()
        self.assertEqual((caps["identity.model"], caps["link.kind"], caps["depth.baseline_m"], caps["imu.present"]), ("OAK-D-LITE-AF", "usb3", 0.07556, False))
        self.assertNotIn("imu.part", caps)
        self.assertEqual((caps["model.sha256"], caps["model.name"], caps["compute.inference"]), (oak_models.DEFAULT.sha256, oak_models.DEFAULT.zoo_identifier, True))
        self.assertNotIn("model.classes", caps)  # read from the archive only once it is loaded and hashed
        self.assertNotIn("time.domain", caps)  # not checked, so not declared

    def test_the_settings_back_these_capabilities_and_nothing_else_is_claimed(self):
        caps = self.caps()
        self.assertEqual((caps["depth.extended_range"], caps["depth.subpixel"], caps["depth.confidence"], caps["depth.preset"]), (True, True, True, "DEFAULT"))

    def test_depth_per_box_is_declared_once_a_box_has_a_distance(self):
        d = make_device(make_dai())
        d._model_info = (["person"], (512, 384))
        msg = lambda z: NS(detections=[NS(xmin=0.1, ymin=0.1, xmax=0.4, ymax=0.5, label=0, labelName="person", confidence=0.9, spatialCoordinates=NS(z=z))],
                           getSequenceNum=lambda: 3, getTimestampDevice=lambda: __import__("datetime").timedelta(milliseconds=5))
        d._detection_set(msg(0.0))
        self.assertNotIn("depth.per_box", d.capabilities())
        d._detection_set(msg(1500.0))
        self.assertTrue(d.capabilities()["depth.per_box"])


class TestSizesAndIntrinsics(unittest.TestCase):
    def setUp(self):
        self.dai = make_dai()
        self.d = make_device(self.dai)

    def test_depth_intrinsics_are_those_of_the_socket_depth_is_aligned_to_at_the_declared_size(self):
        k = self.d.intrinsics("depth")
        self.d._calibration.getCameraIntrinsics.assert_called_with("CAM_A", *self.d._mod.DEPTH_SIZE)
        self.assertEqual((k.width, k.height, k.fx, k.cx), (*self.d._mod.DEPTH_SIZE, 500.0, 320.0))

    def test_the_lens_is_what_the_calibration_handler_gives_in_ROSs_names(self):
        coeffs = [0.1, -0.2, 0.001, 0.002, 0.03, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
        self.d._calibration.getDistortionCoefficients.return_value = coeffs
        self.d._calibration.getDistortionModel.return_value = self.dai.CameraModel.Perspective
        k = self.d.intrinsics("color")
        self.d._calibration.getDistortionCoefficients.assert_called_with("CAM_A")
        self.assertEqual((k.distortion_model, k.distortion, k.rotation), ("rational_polynomial", tuple(coeffs), None))
        self.d._calibration.getDistortionModel.return_value = self.dai.CameraModel.Fisheye
        self.d._calibration.getDistortionCoefficients.return_value = [0.1, 0.2, 0.3, 0.4]
        self.assertEqual((self.d.intrinsics("color").distortion_model, self.d.intrinsics("color").distortion), ("equidistant", (0.1, 0.2, 0.3, 0.4)))

    def test_a_model_depthai_has_no_ROS_name_for_or_a_handler_that_cannot_say_is_left_out(self):
        self.d._calibration.getDistortionModel.return_value = self.dai.CameraModel.Cylindrical
        self.d._calibration.getDistortionCoefficients.return_value = [1.0]
        k = self.d.intrinsics("color")
        self.assertEqual((k.distortion_model, k.distortion), (None, ()))
        self.d._calibration.getDistortionModel.side_effect = RuntimeError("no such camera")
        self.assertEqual(self.d.intrinsics("color").distortion_model, None)

    def test_the_declared_streams_have_the_sizes_the_pipeline_asks_for(self):
        modes = {m.name: m for m in self.d.streams()}
        self.assertEqual((modes["depth"].width, modes["depth"].height), self.d._mod.DEPTH_SIZE)
        self.assertEqual((modes["color"].width, modes["color"].height), self.d._mod.COLOR_SIZE)
        self.assertEqual((modes["detections"].width, modes["detections"].height), self.d._mod.COLOR_SIZE)

    def test_a_frame_of_another_size_than_declared_is_refused_with_both_sizes(self):
        depth = self.d._mod.DEPTH_SIZE
        frame = NS(getSequenceNum=lambda: 1, getTimestampDevice=lambda: __import__("datetime").timedelta(milliseconds=1), getFrame=lambda: np.zeros((384, 512), "<u2"))
        queue = mock.MagicMock()
        queue.tryGet.return_value = frame
        self.d._queues = {"depth": queue}
        with self.assertRaisesRegex(DeviceError, rf"512 x 384.*{depth[0]} x {depth[1]}"):
            self.d.read(0.1)


class TestModelInput(unittest.TestCase):
    """The network's input picture as an opt-in stream, the SDK stubbed: `SpatialDetectionNetwork.passthrough` is the frame the network was run on (depthai's own docstring: "Passthrough
    message on which the inference was performed"). Written carefully and NOT run on a device: the lines to check first are marked CHECK in the driver."""

    def setUp(self):
        self.dai = make_dai()
        self.d = make_device(self.dai)
        self.pipeline = self.dai.Pipeline.return_value
        self.node = self.pipeline.create.return_value

    def test_it_is_offered_as_one_image_mode_of_the_pinned_models_input_size_and_the_other_streams_are_as_they_were(self):
        modes = {m.name: m for m in self.d.streams()}
        self.assertEqual(list(modes), ["depth", "color", "detections", "model_input"])
        m = modes["model_input"]
        self.assertEqual((m.kind, m.encoding, (m.width, m.height), m.fps), ("image", "rgb8", (512, 384), self.d._mod.FPS))
        self.assertEqual([x.name for x in self.d.available_modes()["model_input"]], ["model_input"])
        self.assertEqual((modes["depth"].kind, (modes["color"].width, modes["color"].height), modes["detections"].image), ("depth_image", self.d._mod.COLOR_SIZE, "color"))

    def test_its_size_is_the_pins_and_the_archives_when_loaded(self):
        self.assertEqual(self.d._mod.MODEL.input_px, (512, 384))
        self.d._model_info = (["a"], (512, 384))
        self.assertEqual((self.d.mode("model_input").width, self.d.mode("model_input").height), (512, 384))
        self.assertEqual(self.d.capabilities()["model.input_px"], [512, 384])

    def test_switching_it_on_builds_the_network_and_reads_its_passthrough_through_a_small_queue_that_never_blocks(self):
        with mock.patch.object(self.d, "_load_model", return_value=object()):
            self.d.start(["model_input"])
        network = self.node.build.return_value
        self.assertEqual([c.args[0] for c in self.pipeline.create.call_args_list].count(self.dai.node.SpatialDetectionNetwork), 1)
        network.passthrough.createOutputQueue.assert_called_once_with(maxSize=4, blocking=False)
        self.assertEqual(set(self.d._queues), {"model_input"})   # no detections queue is read: the network runs for its picture only

    def test_it_is_not_asked_for_unless_switched_on(self):
        with mock.patch.object(self.d, "_load_model", return_value=object()):
            self.d.start(["depth", "color", "detections"])
        self.node.build.return_value.passthrough.createOutputQueue.assert_not_called()
        self.assertEqual(set(self.d._queues), {"depth", "color", "detections"})

    def test_a_frame_is_the_networks_picture_as_rgb8_and_one_of_another_size_is_refused_with_both(self):
        import datetime

        bgr = np.zeros((384, 512, 3), np.uint8)
        bgr[..., 0], bgr[..., 2] = 10, 200   # the SDK's own frame is BGR: the driver publishes RGB
        msg = NS(getSequenceNum=lambda: 4, getTimestampDevice=lambda: datetime.timedelta(milliseconds=1), getCvFrame=lambda: bgr)
        queue = mock.MagicMock()
        queue.tryGet.return_value = msg
        self.d._queues = {"model_input": queue}
        got = self.d.read(0.1)
        self.assertEqual((got.stream, got.encoding, got.data.shape, got.exposure_us), ("model_input", "rgb8", (384, 512, 3), None))
        self.assertEqual((int(got.data[0, 0, 0]), int(got.data[0, 0, 2])), (200, 10))
        queue.tryGet.return_value = NS(getSequenceNum=lambda: 5, getTimestampDevice=lambda: datetime.timedelta(milliseconds=2), getCvFrame=lambda: np.zeros((288, 512, 3), np.uint8))
        with self.assertRaisesRegex(DeviceError, r"512 x 288.*512 x 384"):
            self.d.read(0.1)


class TestExposure(unittest.TestCase):
    """The frame's exposure time, read from the SDK's frame (`ImgFrame.getExposureTime`, a timedelta); untested on a device: the stub's frame says what the driver asks of it."""

    def setUp(self):
        self.d = make_device(make_dai())
        mode = self.d.mode("color")
        self.shape = (mode.height, mode.width, 3)

    def frame(self, **over):
        import datetime

        return NS(getSequenceNum=lambda: 3, getTimestampDevice=lambda: datetime.timedelta(milliseconds=1), getFrame=lambda: np.zeros(self.shape, np.uint8), **over)

    def read(self, name, msg):
        import datetime  # noqa: F401

        queue = mock.MagicMock()
        queue.tryGet.return_value = msg
        self.d._queues = {name: queue}
        return self.d.read(0.1)

    def test_a_colour_frame_carries_the_exposure_time_in_microseconds(self):
        import datetime

        got = self.read("color", self.frame(getExposureTime=lambda: datetime.timedelta(microseconds=8123)))
        self.assertEqual(got.exposure_us, 8123.0)

    def test_a_frame_that_cannot_say_it_has_none_not_a_zero(self):
        self.assertIsNone(self.read("color", self.frame()).exposure_us)   # the stub frame has no getExposureTime

        def broken():
            raise RuntimeError("no exposure on this frame")

        self.assertIsNone(self.read("color", self.frame(getExposureTime=broken)).exposure_us)

    def test_a_depth_frame_has_none(self):
        import datetime

        depth = self.d.mode("depth")
        msg = NS(getSequenceNum=lambda: 3, getTimestampDevice=lambda: datetime.timedelta(milliseconds=1), getFrame=lambda: np.zeros((depth.height, depth.width), "<u2"),
                 getExposureTime=lambda: datetime.timedelta(microseconds=5000))
        self.assertIsNone(self.read("depth", msg).exposure_us)


if __name__ == "__main__":
    unittest.main()

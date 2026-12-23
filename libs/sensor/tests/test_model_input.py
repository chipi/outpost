"""The network's input picture as an opt-in stream (`model_input`, the operator's answer 10 of 2026-12-23): the fake offers it beside depth, colour and detections, a frame of it is the
colour image shrunk to the model's input size, it is off until a client switches it on, and the three existing streams are as they were. The real OAK's pass-through of the same
picture is checked against a depthai stub in test_oak_driver.py: it has not run on a device."""
import time
import unittest

import numpy as np

from outpost_sensor.drivers.fake import FakeDevice
from outpost_sensor.stream import compressed_image

from helpers import FoxgloveClient, Rpc, decode_compressed_image, free_reader


class TestFakeModelInput(unittest.TestCase):
    def test_it_is_offered_as_an_image_stream_of_the_models_input_size_only_by_a_device_that_runs_a_model(self):
        dev = FakeDevice()
        modes = {m.name: m for m in dev.streams()}
        self.assertEqual(list(modes), ["depth", "color", "detections", "model_input"])
        m = modes["model_input"]
        self.assertEqual((m.kind, m.encoding, (m.width, m.height), m.fps), ("image", "rgb8", (48, 36), modes["color"].fps))
        self.assertEqual(dev.capabilities()["model.input_px"], [48, 36])   # the declared input is the picture's size
        self.assertEqual([x.name for x in FakeDevice(inference=False).streams()], ["depth", "color"])
        self.assertEqual([x.name for x in dev.available_modes()["model_input"]], ["model_input"])

    def test_a_frame_is_the_colour_image_at_the_models_size_and_depends_only_on_its_sequence(self):
        dev = FakeDevice(realtime=False)
        dev.open()
        picture = dev.model_input(7)
        self.assertEqual((picture.shape, picture.dtype), ((36, 48, 3), np.uint8))
        colour = dev.color(7)
        self.assertTrue(np.array_equal(picture[5, 7], colour[5 * 48 // 36, 7 * 64 // 48]))   # each pixel is the colour image's pixel at the same place, by nearest neighbour
        self.assertTrue(np.array_equal(picture, dev.model_input(7)))
        self.assertFalse(np.array_equal(picture, dev.model_input(8)))

    def test_it_is_read_like_a_colour_frame_when_switched_on_and_not_before(self):
        dev = FakeDevice(realtime=False)
        dev.open()
        dev.start(["color", "detections"])
        got = {dev.read(0.1).stream for _ in range(12)}
        self.assertEqual(got, {"color", "detections"})   # the existing streams are as they were, with no model picture among them
        dev.start(["model_input"])
        f = dev.read(0.1)
        self.assertEqual((f.stream, f.encoding, f.data.shape, f.exposure_us), ("model_input", "rgb8", (36, 48, 3), None))
        self.assertEqual(f.sequence, 0)

    def test_the_model_size_can_be_set_and_is_the_declared_input(self):
        dev = FakeDevice(model_px=(32, 24))
        self.assertEqual((dev.mode("model_input").width, dev.mode("model_input").height, dev.capabilities()["model.input_px"]), (32, 24, [32, 24]))


class TestReaderModelInput(unittest.TestCase):
    def test_it_is_listed_off_and_published_as_a_jpeg_on_its_own_channel_once_switched_on(self):
        reader, server = free_reader(fps=30)
        rpc = Rpc(server.port)
        ws = FoxgloveClient(reader.ws_port)
        self.addCleanup(lambda: (ws.close(), rpc.close(), server.close(), reader.close()))
        listed = rpc.call("streams.list")["result"]
        self.assertEqual([m["name"] for m in listed["offered"]], ["depth", "color", "detections", "model_input"])
        self.assertEqual(listed["active"], [])
        ws.subscribe("/cam/model_input")
        self.assertEqual(next(c for c in ws.channels.values() if c["topic"] == "/cam/model_input")["schemaName"], "foxglove.CompressedImage")
        rpc.call("controller.acquire")
        rpc.call("streams.start", names=["model_input"])
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            kind, *rest = ws.next(1.0)
            if kind == "data":
                image = decode_compressed_image(rest[2])
                break
        else:
            self.fail("no model_input frame arrived")
        self.assertEqual(image["format"], "jpeg")
        self.assertEqual(rpc.call("streams.list")["result"]["active"], ["model_input"])


if __name__ == "__main__":
    unittest.main()

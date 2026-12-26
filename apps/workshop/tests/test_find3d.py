"""The Workshop's Find in 3D (RFC-0055 section 4, W1b): the depth held with the frame, the 5 x 5 median and its hole, the pinhole projection against a hand-computed case, the refusals
(`depth_not_aligned`, `intrinsics_unknown`, `no_depth`), the people rule and loopback-only on the new route, the camera's own position beside it. Over a fake LiteLLM on 127.0.0.1 and a
stand-in for the reader's control seam; never a real model and never a real device."""
import array
import base64
import json
import math
import unittest
import urllib.error
import urllib.request
from unittest import mock

from outpost_workshop import api, modelask

from test_app import page, unit
from test_model_ask import BOXES, FAKE, JPEG, KEY, REAL, Models, chat, sof

W, H = 640, 480
POINT_X, POINT_Y = 266.24, 199.68   # the fake model's answer (test_model_ask.POINT) in the 640 x 480 picture
K = {"width": W, "height": H, "fx": 500.0, "fy": 480.0, "cx": 320.0, "cy": 240.0}


def depth_body(w=W, h=H, fill=1500, cells=None, scale=None):
    """A 16UC1 upload: every pixel `fill` millimetres, with `cells` ({(col, row): mm}) set on top."""
    a = array.array("H", [fill] * (w * h))
    for (c, r), v in (cells or {}).items():
        a[r * w + c] = v
    return {"encoding": "16UC1", "width": w, "height": h, "data": base64.b64encode(a.tobytes()).decode(), **({"scale_m_per_unit": scale} if scale else {})}


def depth_of(rows, scale=0.001):
    """A held-depth dict for patch_depth: a 10 x 10 image of `rows` (a function (col, row) -> mm)."""
    return {"width": 10, "height": 10, "u16": array.array("H", [rows(c, r) for r in range(10) for c in range(10)]), "scale": scale}


class TestThePatch(unittest.TestCase):
    def test_the_median_of_the_valid_pixels_of_the_5_by_5_around_the_pixel_that_holds_the_point(self):
        got = modelask.patch_depth(depth_of(lambda c, r: 1000 + 10 * (r * 10 + c)), 5.9, 4.2)   # the pixel (5, 4): the patch is columns 3..7, rows 2..6
        values = sorted(1000 + 10 * (r * 10 + c) for r in range(2, 7) for c in range(3, 8))
        self.assertEqual((got["col"], got["row"], got["valid"], got["needed"]), (5, 4, 25, 13))
        self.assertEqual(got["depth_m"], values[12] * 0.001)   # the 13th of 25: the median
        self.assertEqual(got["patch"], [[True] * 5 for _ in range(5)])

    def test_an_even_number_of_valid_pixels_takes_the_mean_of_the_two_middle_ones_and_zeros_are_not_valid(self):
        zeros = {(3, 2), (4, 2), (5, 2), (6, 2), (7, 2), (3, 3)}   # 6 of the 25: 19 valid
        got = modelask.patch_depth(depth_of(lambda c, r: 0 if (c, r) in zeros else 1000 + 100 * c), 5, 4)
        values = sorted(1000 + 100 * c for r in range(2, 7) for c in range(3, 8) if (c, r) not in zeros)
        self.assertEqual((got["valid"], len(values)), (19, 19))
        self.assertEqual(got["depth_m"], values[9] * 0.001)
        self.assertEqual(got["patch"][0], [False] * 5)
        self.assertEqual(got["patch"][1], [False, True, True, True, True])

    def test_the_scale_turns_a_unit_into_metres(self):
        self.assertAlmostEqual(modelask.patch_depth(depth_of(lambda c, r: 2000, scale=0.0005), 5, 5)["depth_m"], 1.0)

    def test_13_of_25_is_enough_and_12_is_a_hole(self):
        def with_valid(n):
            ok = {(c, r) for r in range(3, 8) for c in range(3, 8)}
            keep = set(sorted(ok)[:n])
            return modelask.patch_depth(depth_of(lambda c, r: 800 if (c, r) in keep else 0), 5, 5)
        self.assertEqual((with_valid(13)["valid"], with_valid(13)["depth_m"]), (13, 0.8))
        hole = with_valid(12)
        self.assertEqual((hole["valid"], hole["depth_m"]), (12, None))
        self.assertEqual(sum(sum(r) for r in hole["patch"]), 12, "the patch says which 12 were valid")

    def test_pixels_outside_the_image_are_not_valid_and_a_point_at_the_corner_is_a_hole(self):
        corner = modelask.patch_depth(depth_of(lambda c, r: 900), 0.2, 0.7)   # the pixel (0, 0): 9 of 25 inside
        self.assertEqual((corner["col"], corner["row"], corner["valid"], corner["depth_m"]), (0, 0, 9, None))
        self.assertEqual(corner["patch"][0], [False] * 5)
        self.assertEqual([r[:2] for r in corner["patch"]][2], [False, False])
        edge = modelask.patch_depth(depth_of(lambda c, r: 900), 9.99, 5.0)   # the last column: 15 of 25 inside
        self.assertEqual((edge["col"], edge["valid"], edge["depth_m"]), (9, 15, 0.9))


class TestTheProjection(unittest.TestCase):
    def test_a_hand_computed_case(self):
        # fx 500, fy 480, cx 320, cy 240; the pixel (400, 300) at 2 m: X = 80 * 2 / 500 = 0.32, Y = 60 * 2 / 480 = 0.25, Z = 2, distance = sqrt(0.1024 + 0.0625 + 4)
        p = modelask.project(400, 300, 2.0, K)
        self.assertAlmostEqual(p["x_m"], 0.32, 12)
        self.assertAlmostEqual(p["y_m"], 0.25, 12)
        self.assertEqual(p["z_m"], 2.0)
        self.assertAlmostEqual(p["distance_m"], math.sqrt(4.1649), 12)
        self.assertAlmostEqual(p["distance_m"], 2.0408087, 6)

    def test_left_of_and_above_the_principal_point_are_negative_x_and_y(self):
        p = modelask.project(220, 140, 1.0, K)
        self.assertLess(p["x_m"], 0)
        self.assertLess(p["y_m"], 0)

    def test_the_colour_intrinsics_are_read_out_of_the_readers_calibration_or_are_none(self):
        self.assertEqual(modelask.color_intrinsics({"calibration": {"color": {**K, "distortion_model": "plumb_bob"}}, "sha256": "x"}), K)
        for bad in (None, {}, {"calibration": {}}, {"calibration": {"color": "x"}}, {"calibration": {"cameraData": []}}, {"calibration": {"color": {**K, "fx": 0}}}, {"calibration": {"color": {**K, "cx": "320"}}}):
            self.assertIsNone(modelask.color_intrinsics(bad), bad)


class Find(Models):
    device = FAKE
    allow_test_frames = True
    caps = {"align.depth_to_color": "device"}
    calibration = {"calibration": {"color": K}, "sha256": "abc"}

    def start(self, readers=None):
        super().start({"cam": ("127.0.0.1", 9)})
        self.asked = []

        def ask(address, methods, timeout=1.5):
            self.asked.append(methods)
            return {"device.capabilities": self.caps, "calibration.read": self.calibration}
        patch = mock.patch.object(api.seam, "ask", ask)
        patch.start()
        self.addCleanup(patch.stop)

    def add_camera(self, detector=True):
        provides = [{"kind": "depth_image", "id": "depth"}, {"kind": "image", "id": "colour"}] + ([{"kind": "detections", "id": "det"}] if detector else [])
        self.put_page(page("cam", provides=provides))
        self.put_units({"T-1": unit("tst"), "C-1": unit("cam", serial="2")})

    def hold(self, label="C-1", depth="default", **kw):
        return super().hold(label, **{**({"depth": depth_body()} if depth == "default" else {"depth": depth}), **kw})

    def find(self, frame, label="the red cube", people=True, **extra):
        return self.post("/units/C-1/model/find3d", {"frame": frame["frame"]["id"], "label": label, "model": "robot-er2", "mode": "live", "people_checked": people, **extra})


class Found(Find):
    def test_the_point_the_depth_under_it_the_position_and_where_each_comes_from(self):
        self.add_camera()
        f = self.hold()
        self.assertEqual(f["frame"]["depth"], {"width": W, "height": H, "scale_m_per_unit": 0.001})
        status, a = self.find(f)
        self.assertEqual((status, a["status"], a["segment"]), (200, "answer", "vision.point"), a)
        r = a["find3d"]
        self.assertEqual(r["state"], "found")
        self.assertEqual((r["item"]["label"], round(r["item"]["x"], 2), round(r["item"]["y"], 2)), ("red cube", POINT_X, POINT_Y))
        self.assertEqual((r["depth"]["median_m"], r["depth"]["valid"], r["depth"]["col"], r["depth"]["row"]), (1.5, 25, 266, 199))
        want = modelask.project(r["item"]["x"], r["item"]["y"], 1.5, K)
        self.assertAlmostEqual(r["position"]["x_m"], (r["item"]["x"] - 320) * 1.5 / 500, 12)
        self.assertAlmostEqual(r["position"]["x_m"], -0.16128, 5)   # (266.24 - 320) * 1.5 / 500, by hand
        self.assertAlmostEqual(r["position"]["y_m"], -0.126, 5)   # (199.68 - 240) * 1.5 / 480 = -40.32 * 0.003125
        self.assertEqual(r["position"]["z_m"], 1.5)
        self.assertAlmostEqual(r["distance_m"], want["distance_m"], 12)
        self.assertAlmostEqual(r["distance_m"], math.sqrt(0.16128 ** 2 + 0.126 ** 2 + 1.5 ** 2), 5)
        self.assertEqual(r["intrinsics"]["fx"], 500.0)
        self.assertEqual(r["provenance"]["point"], ["model"])
        self.assertEqual(r["provenance"]["depth"], ["device", "derived"])
        self.assertEqual((r["provenance"]["position"], r["provenance"]["distance"]), (["derived"], ["derived"]))
        self.assertEqual(len(self.provider.requests), 1)
        self.assertEqual(self.provider.requests[0][2]["model"], "robot-er2")
        self.assertIsNone(a["compare"], "the Compare agreement is Compare's, not Find in 3D's")

    def test_the_camera_box_that_holds_the_point_and_its_own_position_beside_it(self):
        self.add_camera()
        own = {"x_m": -0.15, "y_m": -0.10, "z_m": 1.48}
        boxes = [{**BOXES[0], **own}, BOXES[1]]
        f = self.hold(camera_boxes=boxes)
        self.assertEqual(f["camera"]["boxes"][0]["position"], own)
        cam = self.find(f)[1]["find3d"]["camera"]
        self.assertEqual((cam["label"], cam["position"]), ("block", own))
        d = cam["difference_cm"]
        self.assertAlmostEqual(d["x"], (-0.16128 + 0.15) * 100, 3)
        self.assertAlmostEqual(d["y"], (-0.126 + 0.10) * 100, 3)
        self.assertAlmostEqual(d["z"], (1.5 - 1.48) * 100, 3)
        self.assertAlmostEqual(d["distance"], (math.sqrt(0.16128 ** 2 + 0.126 ** 2 + 1.5 ** 2) - math.sqrt(0.15 ** 2 + 0.10 ** 2 + 1.48 ** 2)) * 100, 3)

    def test_a_detector_that_gives_only_a_distance_is_compared_along_the_axis_only(self):
        self.add_camera()
        cam = self.find(self.hold())[1]["find3d"]["camera"]   # BOXES[0] has distance_m 0.58 and no position
        self.assertEqual((cam["position"], cam["distance_m"]), (None, 0.58))
        self.assertEqual(cam["difference_cm"]["x"], None)
        self.assertEqual(cam["difference_cm"]["distance"], None)
        self.assertAlmostEqual(cam["difference_cm"]["z"], (1.5 - 0.58) * 100, 3, msg="Z against the distance along the axis, not against the model's distance")

    def test_a_point_outside_every_camera_box_and_a_camera_with_no_detector_have_no_camera_row(self):
        self.add_camera()
        self.assertIsNone(self.find(self.hold(camera_boxes=[BOXES[1]]))[1]["find3d"]["camera"])
        self.assertIsNone(self.find(self.hold(camera_boxes=None))[1]["find3d"]["camera"], "boxes not seen: nothing to match")
        self.add_camera(detector=False)
        self.detector = False
        self.assertIsNone(self.find(self.hold())[1]["find3d"]["camera"])

    def test_a_replay_reads_the_same_answer_back_and_is_recorded(self):
        self.add_camera()
        f = self.hold()
        live = self.find(f)[1]
        again = self.find(f, mode="replay")[1]
        self.assertEqual((again["call"]["mode"], len(self.provider.requests)), ("replay", 1))
        self.assertEqual(again["find3d"]["position"], live["find3d"]["position"])
        calls = self.get_json(f"/units/C-1/model/calls?frame={f['frame']['id']}")["calls"]
        self.assertEqual([(c["mode"], c["asked"]["segment"], c["asked"]["labels"]) for c in calls], [("live", "vision.point", ["the red cube"]), ("replay", "vision.point", ["the red cube"])])

    def get_json(self, path):
        return json.load(urllib.request.urlopen(self.base + "/api/v1" + path))

    def test_a_depth_scale_other_than_millimetres_is_used(self):
        self.add_camera()
        r = self.find(self.hold(depth=depth_body(fill=3000, scale=0.0005)))[1]["find3d"]
        self.assertEqual((r["depth"]["median_m"], r["position"]["z_m"], r["depth"]["scale_m_per_unit"]), (1.5, 1.5, 0.0005))


class Hole(Find):
    def test_too_few_valid_pixels_is_a_hole_with_no_depth_and_no_position(self):
        self.add_camera()
        cells = {(c, r): 0 for r in range(197, 202) for c in range(264, 269) if (c + r) % 2 == 1}   # 13 of the 25 zero: 12 valid
        f = self.hold(depth=depth_body(cells=cells))
        status, a = self.find(f)
        r = a["find3d"]
        self.assertEqual((status, r["state"], r["depth"]["valid"], r["depth"]["needed"], r["depth"]["median_m"]), (200, "hole", 12, 13, None))
        self.assertEqual((r["position"], r["distance_m"], r["camera"]), (None, None, None))
        self.assertEqual(sum(sum(row) for row in r["depth"]["patch"]), 12)
        self.assertEqual((r["item"]["label"], len(self.provider.requests)), ("red cube", 1), "the model was asked and its point is still shown")

    def test_one_more_valid_pixel_is_not_a_hole(self):
        self.add_camera()
        cells = {(c, r): 0 for r in range(197, 202) for c in range(264, 269) if (c + r) % 2 == 1 and (c, r) != (264, 197)}   # 12 zero: 13 valid
        self.assertEqual(self.find(self.hold(depth=depth_body(cells=cells)))[1]["find3d"]["state"], "found")


class Nothing(Find):
    answer = staticmethod(lambda body: chat("[]"))

    def test_a_model_that_finds_nothing_is_an_answer_with_nothing_to_read_depth_from(self):
        self.add_camera()
        status, a = self.find(self.hold())
        self.assertEqual((status, a["status"], a["find3d"]), (200, "answer", {"state": "nothing"}))


class NoAnswer(Find):
    answer = staticmethod(lambda body: (500, {"error": "down"}, {}))

    def test_a_gateway_no_answer_is_http_200_with_no_find(self):
        self.add_camera()
        status, a = self.find(self.hold())
        self.assertEqual((status, a["status"], a["reason"], a["find3d"]), (200, "no_answer", "unavailable", None))
        self.assertEqual(len(self.desk.calls.lines()), 1, "a failed call is recorded too")


class Refusals(Find):
    def test_depth_of_another_size_than_the_colour_is_422_and_nothing_is_sent(self):
        self.add_camera()
        f = self.hold(depth=depth_body(w=640, h=400))
        status, body = self.find(f)
        self.assertEqual((status, body["error"]["code"]), (422, "depth_not_aligned"))
        self.assertIn("640 x 400", body["error"]["message"])
        self.assertIn("640 x 480", body["error"]["message"])
        self.assertEqual(self.provider.requests, [])
        self.assertEqual(self.desk.calls.lines(), [])
        self.assertEqual(self.asked, [], "the reader is not even asked")

    def test_a_reader_that_does_not_say_its_depth_is_aligned_is_422_though_the_sizes_agree(self):
        self.add_camera()
        f = self.hold()
        for caps in ({}, {"align.depth_to_color": "none"}):
            type(self).caps = caps
            self.addCleanup(setattr, type(self), "caps", {"align.depth_to_color": "device"})
            status, body = self.find(f)
            self.assertEqual((status, body["error"]["code"]), (422, "depth_not_aligned"), caps)
            self.assertIn("does not say", body["error"]["message"])
        self.assertEqual(self.provider.requests, [])

    def test_a_host_aligned_depth_is_accepted_too(self):
        self.add_camera()
        type(self).caps = {"align.depth_to_color": "host"}
        self.addCleanup(setattr, type(self), "caps", {"align.depth_to_color": "device"})
        self.assertEqual(self.find(self.hold())[1]["find3d"]["state"], "found")

    def test_a_reader_with_no_colour_intrinsics_is_intrinsics_unknown(self):
        self.add_camera()
        f = self.hold()
        old = type(self).calibration
        self.addCleanup(setattr, type(self), "calibration", old)
        type(self).calibration = {"calibration": {"cameraData": [[0, {"intrinsicMatrix": [[1, 0, 2], [0, 1, 2], [0, 0, 1]]}]]}, "sha256": "x"}   # the shape of depthai's EEPROM JSON: no `color`
        status, body = self.find(f)
        self.assertEqual((status, body["error"]["code"]), (422, "intrinsics_unknown"))
        type(self).calibration = {"calibration": {"color": {**K, "width": 1280, "height": 960}}, "sha256": "x"}
        status, body = self.find(f)
        self.assertEqual((status, body["error"]["code"]), (422, "intrinsics_unknown"))
        self.assertIn("1280 x 960", body["error"]["message"])
        self.assertEqual(self.provider.requests, [])

    def test_a_frame_held_without_depth_is_409_no_depth(self):
        self.add_camera()
        status, body = self.find(self.hold(depth=None))
        self.assertEqual((status, body["error"]["code"]), (409, "no_depth"))
        self.assertEqual(self.provider.requests, [])

    def test_an_unreachable_reader_is_502(self):
        self.add_camera()
        f = self.hold()
        with mock.patch.object(api.seam, "ask", side_effect=api.seam.SeamError("refused")):
            status, body = self.find(f)
        self.assertEqual((status, body["error"]["code"]), (502, "reader_unreachable"))

    def test_bad_requests(self):
        self.add_camera()
        f = self.hold()
        for name, over in [("no label", {"label": None}), ("empty", {"label": "  "}), ("all objects", {"label": "*"}), ("several", {"label": "a, b"}), ("a number", {"label": 3})]:
            status, body = self.find(f, **over)
            self.assertEqual((status, body["error"]["code"]), (400, "bad_request"), name)
        self.assertEqual(self.find(f, model="nope")[1]["error"]["code"], "unknown_model")
        self.assertEqual(self.post("/units/C-1/model/find3d", {"frame": "C-1-0-0", "label": "x", "people_checked": True})[1]["error"]["code"], "no_such_frame")
        self.assertEqual(self.post("/units/C-1/model/find3d", [1])[1]["error"]["code"], "bad_request")
        self.assertEqual(self.provider.requests, [])

    def test_bad_depth_uploads_are_400(self):
        self.add_camera()
        good = depth_body(w=4, h=4)
        for name, depth in [("another encoding", {**good, "encoding": "mono16"}), ("not an object", "x"), ("a size that is no number", {**good, "width": "4"}), ("a size of zero", {**good, "width": 0}),
                            ("too large a side", {**good, "width": 5000}), ("not base64", {**good, "data": "!!"}), ("too few bytes", {**good, "height": 5}), ("a scale of zero", {**good, "scale_m_per_unit": 0}),
                            ("a scale above 1", {**good, "scale_m_per_unit": 2})]:
            status, body = self.post("/units/C-1/model/frames", self.upload(depth=depth))
            self.assertEqual((status, body["error"]["code"]), (400, "bad_request"), name)
        bad_box = {**BOXES[0], "x_m": 0.1}
        status, body = self.post("/units/C-1/model/frames", self.upload(camera_boxes=[bad_box]))
        self.assertEqual((status, body["error"]["code"]), (400, "bad_request"), "a position is three numbers or none")

    def test_a_depth_a_different_size_from_the_colour_is_held_and_refused_only_when_found_in_3d(self):
        self.add_camera()
        f = self.hold(depth=depth_body(w=64, h=48))
        self.assertEqual(f["frame"]["depth"]["width"], 64)
        self.assertEqual(self.ask(f)[1]["status"], "answer", "Compare does not need the depth")


class People(Find):
    device = REAL

    def test_the_people_rule_holds_on_the_new_route(self):
        self.add_camera()
        f = self.hold()
        status, body = self.find(f, people=False)
        self.assertEqual((status, body["error"]["code"]), (409, "people_not_confirmed"))
        self.assertEqual(self.provider.requests, [], "nothing left the lab")
        self.assertEqual(self.desk.calls.lines(), [])
        status, a = self.find(f, people=True)
        self.assertEqual((status, a["status"], a["what_was_sent"]["origin"], a["what_was_sent"]["people_checked"]), (200, "answer", "real", True))

    def test_a_real_frame_in_a_real_reader_has_its_depth_checks_before_the_tick(self):
        self.add_camera()
        status, body = self.find(self.hold(depth=depth_body(w=320, h=240)), people=False)
        self.assertEqual((status, body["error"]["code"]), (422, "depth_not_aligned"))


class Remote(Find):
    def test_a_forwarded_request_to_find3d_is_403_token_or_not_and_nothing_is_sent(self):
        self.add_camera()
        f = self.hold()
        before = len(self.provider.requests)
        body = json.dumps({"frame": f["frame"]["id"], "label": "x", "people_checked": True}).encode()
        for headers in ({"X-Forwarded-Host": "lab.example.org", "X-Workshop-Token": "x" * 20}, {"X-Forwarded-Host": "127.0.0.1:8070"}, {"X-Workshop-Token": "x" * 20}):
            req = urllib.request.Request(self.base + "/api/v1/units/C-1/model/find3d", data=body, headers={"Content-Type": "application/json", **headers}, method="POST")
            with self.assertRaises(urllib.error.HTTPError, msg=str(headers)) as cm:
                urllib.request.urlopen(req)
            self.assertEqual((cm.exception.code, json.loads(cm.exception.read())["error"]["code"]), (403, "remote_model_calls_off"), headers)
        self.assertEqual(len(self.provider.requests), before)
        self.assertEqual(self.asked, [], "the reader is not asked either")

    def test_the_server_binds_loopback_only(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")


class Visible(Find):
    def test_find3d_is_offered_only_for_a_unit_with_a_depth_stream_and_a_colour_one(self):
        self.add_camera()
        tools = self.j("/api/v1/units/C-1")[1]["model_tools"]
        self.assertEqual(tools["tools"], ["compare", "find3d"])
        self.put_page(page("cam", provides=[{"kind": "image", "id": "colour"}]))
        self.assertEqual(self.j("/api/v1/units/C-1")[1]["model_tools"]["tools"], ["compare"])
        status, body = self.post("/units/C-1/model/find3d", {"frame": "x", "label": "x", "people_checked": True})
        self.assertEqual((status, body["error"]["code"]), (404, "not_found"))

    def test_the_key_is_in_no_answer_of_the_new_route(self):
        self.add_camera()
        a = self.find(self.hold())[1]
        self.assertNotIn(KEY, json.dumps(a) + self.desk.calls.path.read_text())


class NotConfigured(unittest.TestCase):
    def test_a_workshop_with_no_gateway_has_no_find3d_route(self):
        import tempfile
        import threading
        from pathlib import Path

        from outpost_workshop.server import WorkshopServer
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "sensors").mkdir()
            (root / "units.json").write_text("{}")
            srv = WorkshopServer(0, api.Workshop(root / "sensors", root / "units.json", None))
            threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{srv.port}/api/v1/units/C-1/model/find3d", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
                with self.assertRaises(urllib.error.HTTPError) as cm:
                    urllib.request.urlopen(req)
                self.assertEqual((cm.exception.code, json.loads(cm.exception.read())["error"]["code"]), (404, "not_found"))
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()

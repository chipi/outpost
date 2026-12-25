"""The Workshop's model tools, W1a (RFC-0055): hold a frame, ask a model, the calls and a call's record, over a fake LiteLLM on 127.0.0.1 and a fake reader's browser face.
Never a real model: the only address a model call can reach here is the fake's. Standard library and the Workshop's own packages."""
import base64
import hashlib
import json
import os
import socket
import struct
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from outpost_workshop import api, framegrab, modelask
from outpost_workshop.server import WorkshopServer

from test_app import Base, page, unit

KEY = "sk-fake-canary-for-tests-wxyz"   # letters last, so a nanosecond timestamp cannot contain its tail
JPEG = (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + b"\xff\xc0\x00\x11\x08\x01\xe0\x02\x80\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01" + b"\xff\xd9")   # 640 x 480
BOXES = [{"label": "block", "confidence": 0.9, "distance_m": 0.58, "box": {"x0": 211.0, "y0": 158.0, "x1": 322.0, "y1": 242.0}},
         {"label": "disc", "confidence": 0.55, "distance_m": 0.64, "box": {"x0": 76.0, "y0": 334.0, "x1": 184.0, "y1": 388.0}}]


class FakeLiteLLM:
    """A LiteLLM on 127.0.0.1: `answer` is called with the request body and returns (status, payload, headers)."""

    def __init__(self, answer):
        self.answer, self.requests = answer, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                outer.requests.append((self.path, dict(self.headers), body))
                status, payload, headers = outer.answer(body)
                data = json.dumps(payload).encode()
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def chat(text, cost=0.0004):
    return 200, {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1115, "completion_tokens": 152, "cost": cost}}, \
        {"x-litellm-key-spend": "0.41", "x-litellm-key-max-budget": "5.0"}


POINT = '```json\n[{"point": [416, 416], "label": "red cube"}]\n```'                     # ER 2's [y, x] in 0 to 1000: pixel (266.24, 199.68) of 640 x 480
BOX = '[{"box_2d": [333, 332, 500, 500], "label": "red cube"}]'.replace("box_2d", "box")  # [ymin, xmin, ymax, xmax]: pixels x 212.5 to 320, y 159.8 to 240


def held(*boxes, detector=True):
    return framegrab.Grabbed(JPEG, 640, 480, 1798199998000000000, list(boxes), detector, "fake-detector 982053e097bb" if detector else None)


class Models(Base):
    detector = True
    answer = staticmethod(lambda body: chat(POINT))

    def setUp(self):
        self.provider = FakeLiteLLM(lambda body: type(self).answer(body))
        self.addCleanup(self.provider.close)
        super().setUp()   # which calls start()

    def start(self, readers=None):
        # the Base's Workshop has no models: this one is built over the fake LiteLLM and a key file of mode 0600
        self.key_file = self.root / "key.env"
        self.key_file.write_text(f"# the robotics-vision key\nLITELLM_API_KEY={KEY}\nLITELLM_API_BASE=http://127.0.0.1:1/v1\n")
        self.key_file.chmod(0o600)
        self.grabbed = held(*BOXES) if self.detector else held(detector=False)
        self.desk = modelask.ModelDesk(self.provider.url, self.key_file, {"robot-er2": "yx1000", "robot-vlm": "xy1000"}, self.root / "state", grab=lambda url, want_boxes=True: self.grabbed)
        self.workshop = api.Workshop(self.sensors, self.units_file, readers, self.root / "state", models=self.desk)
        self.server = WorkshopServer(0, self.workshop)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"
        live = mock.patch.object(self.workshop, "live", lambda label: {"label": label, "reader": {"name": "cam", "ws": "ws://127.0.0.1:9"}, "state": "live"})
        live.start()
        self.addCleanup(live.stop)

    def post(self, path, body=None):
        req = urllib.request.Request(self.base + "/api/v1" + path, data=json.dumps(body or {}).encode(), headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def add_camera(self, detector=True):
        provides = [{"kind": "image", "id": "colour"}] + ([{"kind": "detections", "id": "det"}] if detector else [])
        self.put_page(page("cam", provides=provides))
        self.put_units({"T-1": unit("tst"), "C-1": unit("cam", serial="2")})

    def hold(self, label="C-1"):
        status, body = self.post(f"/units/{label}/model/frames")
        self.assertEqual(status, 201, body)
        return body

    def ask(self, frame, labels=("red cube",), segment="vision.point", model="robot-er2", mode="live", people=True, label="C-1"):
        return self.post(f"/units/{label}/model/ask", {"frame": frame["frame"]["id"], "segment": segment, "labels": list(labels), "model": model, "mode": mode, "people_checked": people})


class NotConfigured(Base):
    def test_no_field_no_route(self):
        self.put_page(page("cam", provides=[{"kind": "image", "id": "colour"}]))
        self.put_units({"C-1": unit("cam")})
        status, body = self.j("/api/v1/units/C-1")
        self.assertEqual(status, 200)
        self.assertNotIn("model_tools", body)
        for method, path in [("POST", "/units/C-1/model/frames"), ("POST", "/units/C-1/model/ask"), ("GET", "/units/C-1/model/calls?frame=x"), ("GET", "/units/C-1/model/calls/abc")]:
            req = urllib.request.Request(self.base + "/api/v1" + path, data=b"{}" if method == "POST" else None, headers={"Content-Type": "application/json"}, method=method)
            with self.assertRaises(urllib.error.HTTPError, msg=path) as cm:
                urllib.request.urlopen(req)
            self.assertEqual(cm.exception.code, 404, path)
            self.assertEqual(json.loads(cm.exception.read())["error"]["code"], "not_found", path)


class Visibility(Models):
    def test_the_unit_says_what_is_offered_for_a_camera_and_nothing_for_other_units(self):
        self.add_camera()
        _, plain = self.j("/api/v1/units/T-1")
        self.assertNotIn("model_tools", plain, "a unit with no colour stream has nothing to hold")
        _, cam = self.j("/api/v1/units/C-1")
        tools = cam["model_tools"]
        self.assertEqual((tools["tools"], tools["camera_detector"], tools["contract_version"]), (["compare"], True, 1))
        self.assertEqual([m["alias"] for m in tools["models"]], ["robot-er2", "robot-vlm"])
        self.assertEqual([m["default"] for m in tools["models"]], [True, False])
        self.assertNotIn(KEY, json.dumps(cam))
        status, body = self.post("/units/T-1/model/frames")
        self.assertEqual((status, body["error"]["code"]), (404, "not_found"))

    def test_a_camera_without_a_detector_says_so(self):
        self.add_camera(detector=False)
        self.assertFalse(self.j("/api/v1/units/C-1")[1]["model_tools"]["camera_detector"])


class Hold(Models):
    def test_a_held_frame_has_an_id_a_picture_and_the_cameras_boxes(self):
        self.add_camera()
        body = self.hold()
        f = body["frame"]
        self.assertEqual((f["width"], f["height"], f["origin"], f["sha256"]), (640, 480, "real", hashlib.sha256(JPEG).hexdigest()))
        self.assertEqual(base64.b64decode(f["image"].split(",", 1)[1]), JPEG)
        self.assertEqual((body["camera"]["detector"], len(body["camera"]["boxes"]), body["camera"]["model"]), (True, 2, "fake-detector 982053e097bb"))

    def test_at_most_eight_are_held_and_an_unknown_one_is_a_404(self):
        self.add_camera()
        first = self.hold()
        for _ in range(8):
            self.hold()
        status, body = self.ask(first)
        self.assertEqual((status, body["error"]["code"]), (404, "no_such_frame"))

    def test_a_frame_expires(self):
        self.add_camera()
        f = self.hold()
        self.desk._clock_ns = lambda: time.time_ns() + (modelask.HELD_TTL_S + 1) * 1_000_000_000
        self.assertEqual(self.ask(f)[1]["error"]["code"], "no_such_frame")

    def test_a_reader_with_no_picture_is_a_409_with_its_words(self):
        self.add_camera()

        def none(url, want_boxes=True):
            raise framegrab.GrabError("the reader sent no colour picture: switch the Colour stream on")
        self.desk._grab = none
        status, body = self.post("/units/C-1/model/frames")
        self.assertEqual((status, body["error"]["code"]), (409, "no_frame"))
        self.assertIn("Colour stream", body["error"]["message"])


class Ask(Models):
    def test_the_people_rule_refuses_without_the_tick_and_sends_nothing(self):
        self.add_camera()
        f = self.hold()
        status, body = self.ask(f, people=False)
        self.assertEqual((status, body["error"]["code"]), (409, "people_not_confirmed"))
        self.assertEqual(self.provider.requests, [], "nothing left the lab")
        self.assertEqual(self.desk.calls.lines(), [], "no record is written for a request the page should not have made")

    def test_an_answer_is_in_pixels_agrees_with_the_camera_and_costs_what_the_provider_said(self):
        self.add_camera()
        f = self.hold()
        status, a = self.ask(f)
        self.assertEqual(status, 200, a)
        self.assertEqual((a["status"], a["model"], a["segment"], a["call"]["mode"]), ("answer", "robot-er2", "vision.point", "live"))
        it = a["items"][0]
        self.assertAlmostEqual(it["x"], 266.24, 1)
        self.assertAlmostEqual(it["y"], 199.68, 1)
        self.assertEqual((a["cost_usd"], a["spend"], a["original"]), (0.0004, {"key_spend_usd": 0.41, "key_max_budget_usd": 5.0}, None))
        self.assertEqual([m["camera"]["label"] for m in a["compare"]["matched"]], ["block"], "the point is inside the first box")
        self.assertEqual([c["label"] for c in a["compare"]["only_camera"]], ["disc"])
        self.assertEqual(a["compare"]["only_model"], [])
        self.assertEqual([r["camera"]["label"] for r in a["compare"]["rows"]], ["block"], "a row for each item of the answer, with its camera box")
        sent = a["what_was_sent"]
        self.assertEqual((sent["segment"], sent["labels"], sent["model"], sent["origin"], sent["people_checked"], sent["image_bytes"]), ("vision.point", ["red cube"], "robot-er2", "real", True, len(JPEG)))
        path, headers, body = self.provider.requests[0]
        self.assertEqual((path, headers["Authorization"]), ("/v1/chat/completions", f"Bearer {KEY}"))
        self.assertEqual(body["model"], "robot-er2")
        # the key is in the request and nowhere else: not in the answer, the unit, the calls file or the record
        calls_text = self.desk.calls.path.read_text()
        self.assertNotIn(KEY, json.dumps(a) + calls_text + json.dumps(self.j("/api/v1/units/C-1")[1]))
        self.assertEqual(oct(self.desk.calls.path.stat().st_mode & 0o777), "0o600")
        self.assertEqual(oct(self.desk.calls.folder.stat().st_mode & 0o777), "0o700")

    def test_a_replay_makes_no_call_and_gives_the_original_calls_numbers(self):
        self.add_camera()
        f = self.hold()
        live = self.ask(f)[1]
        status, again = self.ask(f, mode="replay")
        self.assertEqual(status, 200)
        self.assertEqual((again["status"], again["call"]["mode"], len(self.provider.requests)), ("answer", "replay", 1))
        self.assertEqual(again["items"], live["items"])
        self.assertEqual((again["original"]["latency_ms"], again["original"]["tokens_in"], again["original"]["cost_usd"]), (live["call"]["latency_ms"], 1115, 0.0004))
        status, third = self.ask(f, mode="live")
        self.assertEqual((third["call"]["mode"], len(self.provider.requests)), ("live", 2), "'Ask live again' is a new call")
        self.assertEqual(len(self.j("/api/v1/units/C-1/model/calls?frame=" + f["frame"]["id"])[1]["calls"]), 3, "a replay is a call too")

    def test_a_replay_with_nothing_to_replay_is_a_cache_miss(self):
        self.add_camera()
        f = self.hold()
        status, a = self.ask(f, mode="replay")
        self.assertEqual((status, a["status"], a["reason"]), (200, "no_answer", "cache_miss"))
        self.assertEqual(self.provider.requests, [])

    def test_boxes_are_matched_at_iou_half_and_each_camera_box_once(self):
        self.add_camera()
        type(self).answer = staticmethod(lambda body: chat(json.dumps([{"box": [333, 332, 500, 500], "label": "red cube"}, {"box": [330, 330, 500, 500], "label": "red cube 2"}, {"box": [10, 10, 60, 60], "label": "mug"}])))
        self.addCleanup(lambda: setattr(type(self), "answer", staticmethod(lambda body: chat(POINT))))
        f = self.hold()
        _, a = self.ask(f, segment="vision.detect")
        self.assertEqual(a["segment"], "vision.detect")
        self.assertEqual([m["item"]["label"] for m in a["compare"]["matched"]], ["red cube"])
        self.assertEqual(sorted(i["label"] for i in a["compare"]["only_model"]), ["mug", "red cube 2"])
        self.assertEqual([c["label"] for c in a["compare"]["only_camera"]], ["disc"])

    def test_an_empty_answer_is_an_answer(self):
        self.add_camera()
        type(self).answer = staticmethod(lambda body: chat("[]"))
        self.addCleanup(lambda: setattr(type(self), "answer", staticmethod(lambda body: chat(POINT))))
        _, a = self.ask(self.hold(), labels=("a screwdriver",))
        self.assertEqual((a["status"], a["items"], a["compare"]["only_model"]), ("answer", [], []))

    def test_each_reason_is_the_gateways_and_is_recorded(self):
        self.add_camera()
        cases = {"over_budget": lambda body: (429, {"error": {"message": "Budget has been exceeded! Key=robotics-vision (sk-...wxyz)", "type": "budget_exceeded"}}, {}),
                 "parse_failure": lambda body: chat("Sorry, I can see a cube but I cannot give coordinates."),
                 "unavailable": lambda body: (500, {"error": {"message": "402 RESOURCE_EXHAUSTED"}}, {})}
        f = self.hold()
        for reason, answer in cases.items():
            type(self).answer = staticmethod(answer)
            status, a = self.ask(f, labels=(reason,))
            self.assertEqual((status, a["status"], a["reason"]), (200, "no_answer", reason), a)
            self.assertNotIn("items", a)
            self.assertIsNone(a["compare"])
        type(self).answer = staticmethod(lambda body: chat(POINT))
        calls = self.j("/api/v1/units/C-1/model/calls?frame=" + f["frame"]["id"])[1]["calls"]
        self.assertEqual([c["reason"] for c in calls], list(cases), "failed ones too")
        self.assertNotIn(KEY, self.desk.calls.path.read_text())

    def test_bad_fields(self):
        self.add_camera()
        f = self.hold()
        fid = f["frame"]["id"]
        ok = {"frame": fid, "segment": "vision.point", "labels": ["cube"], "people_checked": True}
        for name, over, status, code in [("unknown model", {"model": "gpt-9"}, 422, "unknown_model"), ("no labels", {"labels": []}, 400, "bad_request"),
                                         ("a blank label", {"labels": [" "]}, 400, "bad_request"), ("51 labels", {"labels": [str(i) for i in range(51)]}, 400, "bad_request"),
                                         ("a segment of another kind", {"segment": "planning.propose"}, 400, "bad_request"), ("a mode", {"mode": "both"}, 400, "bad_request"),
                                         ("people_checked as text", {"people_checked": "yes"}, 400, "bad_request"), ("another unit's frame", {"frame": "T-1-1-1"}, 404, "no_such_frame")]:
            s, b = self.post("/units/C-1/model/ask", {**ok, **over})
            self.assertEqual((s, b["error"]["code"]), (status, code), name)
        self.assertEqual(self.provider.requests, [])

    def test_a_key_file_that_no_longer_passes_is_a_503_that_never_holds_the_key(self):
        self.add_camera()
        f = self.hold()
        self.key_file.chmod(0o644)
        status, body = self.ask(f)
        self.assertEqual((status, body["error"]["code"]), (503, "key_unreadable"))
        self.assertNotIn(KEY, json.dumps(body))
        self.assertEqual(self.provider.requests, [])


class NoDetector(Models):
    detector = False

    def test_a_camera_with_no_detector_has_no_compare(self):
        self.add_camera(detector=False)
        f = self.hold()
        self.assertEqual(f["camera"], {"detector": False, "model": None, "boxes": []})
        self.assertIsNone(self.ask(f)[1]["compare"])


class Calls(Models):
    def test_the_list_and_a_record(self):
        self.add_camera()
        f = self.hold()
        a = self.ask(f)[1]
        calls = self.j("/api/v1/units/C-1/model/calls?frame=" + f["frame"]["id"])[1]["calls"]
        self.assertEqual((len(calls), calls[0]["id"], calls[0]["n_items"], calls[0]["asked"]["labels"]), (1, a["call_id"], 1, ["red cube"]))
        self.assertEqual(self.j("/api/v1/units/C-1/model/calls?frame=other")[1]["calls"], [])
        status, rec = self.j("/api/v1/units/C-1/model/calls/" + a["call_id"])
        self.assertEqual(status, 200)
        r = rec["record"]
        self.assertEqual((r["segment"], r["model"], r["mode"], r["status"], r["cost_usd"], r["request"]["frame"]), ("vision.point", "robot-er2", "live", "answer", 0.0004, {"width": 640, "height": 480}))
        self.assertNotIn("data", json.dumps(r["request"]), "no picture in a record")
        self.assertNotIn(KEY, json.dumps(rec))
        self.assertEqual(self.j("/api/v1/units/C-1/model/calls/nope")[0], 404)


class Agreement(unittest.TestCase):
    def test_iou_and_inside(self):
        a, b = {"x0": 0, "y0": 0, "x1": 10, "y1": 10}, {"x0": 5, "y0": 0, "x1": 15, "y1": 10}
        self.assertAlmostEqual(modelask.iou(a, b), 50 / 150)
        self.assertEqual(modelask.iou(a, {"x0": 20, "y0": 20, "x1": 30, "y1": 30}), 0.0)
        self.assertEqual(modelask.iou(a, a), 1.0)
        self.assertTrue(modelask.inside(10, 10, a) and not modelask.inside(10.1, 5, a))

    def test_the_threshold_is_half_inclusive(self):
        cam = [{"label": "c", "box": {"x0": 0, "y0": 0, "x1": 10, "y1": 10}}]
        just = {"box": {"x0": 0, "y0": 0, "x1": 10, "y1": 5}, "label": "m"}      # IoU exactly 0.5
        under = {"box": {"x0": 0, "y0": 0, "x1": 10, "y1": 4.9}, "label": "m"}   # a little under
        self.assertEqual(len(modelask.compare([just], cam)["matched"]), 1)
        self.assertEqual(len(modelask.compare([under], cam)["matched"]), 0)

    def test_a_point_takes_the_smallest_box_that_holds_it_and_a_box_is_taken_once(self):
        big, small = {"label": "big", "box": {"x0": 0, "y0": 0, "x1": 100, "y1": 100}}, {"label": "small", "box": {"x0": 40, "y0": 40, "x1": 60, "y1": 60}}
        r = modelask.compare([{"label": "p1", "x": 50, "y": 50}, {"label": "p2", "x": 52, "y": 52}], [big, small])
        self.assertEqual([(m["item"]["label"], m["camera"]["label"]) for m in r["matched"]], [("p1", "small"), ("p2", "big")])
        r = modelask.compare([{"label": "p1", "x": 50, "y": 50}, {"label": "p2", "x": 52, "y": 52}], [small])
        self.assertEqual(([m["item"]["label"] for m in r["matched"]], [i["label"] for i in r["only_model"]], r["only_camera"]), (["p1"], ["p2"], []))

    def test_counts_when_nothing_overlaps(self):
        r = modelask.compare([{"label": "m", "x": 1, "y": 1}], [{"label": "c", "box": {"x0": 50, "y0": 50, "x1": 60, "y1": 60}}])
        self.assertEqual((len(r["matched"]), len(r["only_model"]), len(r["only_camera"])), (0, 1, 1))
        self.assertEqual(modelask.compare([], []), {"matched": [], "only_camera": [], "only_model": [], "rows": []})


class KeyChecks(unittest.TestCase):
    def test_the_startup_check_opens_nothing_and_applies_read_key_files_rules(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            p = Path(d) / "k.env"
            p.write_text(f"LITELLM_API_KEY={KEY}\n")
            p.chmod(0o600)
            self.assertIsNone(modelask.key_problem(p))
            p.chmod(0o640)
            self.assertIn("0600", modelask.key_problem(p))
            self.assertIn("absolute", modelask.key_problem("k.env"))
            self.assertIn("cannot stat", modelask.key_problem(Path(d) / "missing"))
            link = Path(d) / "link"
            link.symlink_to(p)
            self.assertIn("not a regular file", modelask.key_problem(link))
            self.assertNotIn(KEY, "".join(filter(None, [modelask.key_problem(p), modelask.key_problem(link)])))

    def test_from_installation(self):
        from runfile import installation as I

        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as d:
            key = Path(d) / "k.env"
            key.write_text(f"LITELLM_API_KEY={KEY}\n")
            key.chmod(0o600)
            gw = I.ModelGateway("https://litellm.example.test/v1", key, {"robot-er2": "yx1000"})
            self.assertEqual(modelask.ModelDesk.from_installation(None, Path(d)), (None, None))
            desk, why = modelask.ModelDesk.from_installation(gw, Path(d))
            self.assertIsNone(why)
            self.assertEqual(list(desk.models), ["robot-er2"])
            key.chmod(0o644)
            desk, why = modelask.ModelDesk.from_installation(gw, Path(d))
            self.assertIsNone(desk)
            self.assertIn("0600", why)
            self.assertNotIn(KEY, why)
            key.chmod(0o600)
            desk, why = modelask.ModelDesk.from_installation(I.ModelGateway("http://example.com/v1", key, {"m": "yx1000"}), Path(d))   # plain http to the public internet: the gateway refuses it
            self.assertIsNone(desk)
            self.assertIn("base_url", why)


class FakeFace:
    """A reader's browser face: the Foxglove WebSocket handshake, an advertise, and, once a client subscribes, a binary message per channel."""

    def __init__(self, with_boxes=True, with_colour=True):
        self.with_boxes, self.with_colour = with_boxes, with_colour
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.url = f"ws://127.0.0.1:{self.sock.getsockname()[1]}"
        self.subscribed = None
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    @staticmethod
    def frame(op, payload):
        n = len(payload)
        return bytes([0x80 | op]) + (bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n) if n < 65536 else bytes([127]) + struct.pack(">Q", n)) + payload

    def serve(self):
        conn, _ = self.sock.accept()
        with conn:
            conn.settimeout(5)
            head = b""
            while b"\r\n\r\n" not in head:
                head += conn.recv(4096)
            key = next(l.split(":", 1)[1].strip() for l in head.decode().split("\r\n") if l.lower().startswith("sec-websocket-key"))
            accept = base64.b64encode(hashlib.sha1(key.encode() + framegrab.GUID).digest()).decode()
            conn.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\nSec-WebSocket-Protocol: foxglove.sdk.v1\r\n\r\n".encode())
            channels = ([{"id": 1, "topic": "/cam/depth", "encoding": "protobuf", "schemaName": "foxglove.RawImage"}]
                        + ([{"id": 2, "topic": "/cam/color", "encoding": "protobuf", "schemaName": "foxglove.CompressedImage"}] if self.with_colour else [])
                        + ([{"id": 3, "topic": "/cam/detections", "encoding": "protobuf", "schemaName": "foxglove.ImageAnnotations", "metadata": {"model.name": "fake-detector", "model.sha256": "9" * 64}},
                            {"id": 4, "topic": "/cam/model_input", "encoding": "protobuf", "schemaName": "foxglove.CompressedImage"}] if self.with_boxes else []))
            conn.sendall(self.frame(1, json.dumps({"op": "serverInfo", "name": "fake"}).encode()))
            conn.sendall(self.frame(1, json.dumps({"op": "advertise", "channels": channels}).encode()))
            first = conn.recv(2)
            if len(first) < 2:   # the client gave up (no colour channel to subscribe to)
                return
            b0, b1 = first
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", conn.recv(2))[0]
            mask = conn.recv(4)
            data = b""
            while len(data) < n:
                data += conn.recv(n - len(data))
            msg = json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
            self.subscribed = {s["channelId"]: s["id"] for s in msg["subscriptions"]}
            from foxglove_schemas_protobuf.CompressedImage_pb2 import CompressedImage
            from foxglove_schemas_protobuf.ImageAnnotations_pb2 import ImageAnnotations
            if self.with_boxes:
                ann = ImageAnnotations()
                for lab, (x0, y0, x1, y1) in (("block 0.90 · 0.58 m", (211, 158, 322, 242)), ("disc 0.55", (76, 334, 184, 388))):
                    p = ann.points.add()
                    p.type = 2
                    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
                        pt = p.points.add()
                        pt.x, pt.y = x, y
                    t = ann.texts.add()
                    t.text = lab
                    t.position.x, t.position.y = x0, y0
                conn.sendall(self.frame(2, bytes([1]) + struct.pack("<IQ", self.subscribed[3], 7) + ann.SerializeToString()))
            time.sleep(0.05)
            if self.with_colour:
                img = CompressedImage()
                img.format, img.data, img.frame_id = "jpeg", JPEG, "cam_color"
                conn.sendall(self.frame(2, bytes([1]) + struct.pack("<IQ", self.subscribed[2], 1798199998000000000) + img.SerializeToString()))
            time.sleep(0.3)

    def close(self):
        self.sock.close()


class Grab(unittest.TestCase):
    def test_the_picture_and_the_boxes_come_off_the_browser_face(self):
        face = FakeFace()
        self.addCleanup(face.close)
        got = framegrab.grab(face.url, timeout=5)
        self.assertEqual((got.jpeg, got.width, got.height, got.captured_at_ns, got.detector, got.model), (JPEG, 640, 480, 1798199998000000000, True, "fake-detector 999999999999"))
        self.assertEqual(face.subscribed.keys(), {2, 3}, "colour and detections only: not the depth, not the model's input picture")
        self.assertEqual([(b["label"], b["confidence"], b["distance_m"]) for b in got.boxes], [("block", 0.9, 0.58), ("disc", 0.55, None)])
        self.assertEqual(got.boxes[0]["box"], {"x0": 211.0, "y0": 158.0, "x1": 322.0, "y1": 242.0})

    def test_a_camera_with_no_detections_channel(self):
        face = FakeFace(with_boxes=False)
        self.addCleanup(face.close)
        got = framegrab.grab(face.url, timeout=5)
        self.assertEqual((got.detector, got.boxes, got.model), (False, [], None))

    def test_no_colour_stream_says_so(self):
        face = FakeFace(with_boxes=False, with_colour=False)
        self.addCleanup(face.close)
        with self.assertRaises(framegrab.GrabError) as cm:
            framegrab.grab(face.url, timeout=1.5)
        self.assertIn("no colour stream", str(cm.exception))

    def test_jpeg_size(self):
        self.assertEqual(framegrab.jpeg_size(JPEG), (640, 480))
        with self.assertRaises(framegrab.GrabError):
            framegrab.jpeg_size(b"\xff\xd8\xff\xd9")


if __name__ == "__main__":
    unittest.main()

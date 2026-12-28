"""The Workshop's model tools, W1a (RFC-0055): hold a frame, ask a model, the calls and a call's record, over a fake LiteLLM on 127.0.0.1 and a fake reader's browser face.
Never a real model: the only address a model call can reach here is the fake's. Standard library and the Workshop's own packages."""
import base64
import hashlib
import json
import os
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

from outpost_workshop import api, modelask
from outpost_workshop.server import WorkshopServer

from test_app import Base, page, unit

KEY = "sk-fake-canary-for-tests-wxyz"   # letters last, so a nanosecond timestamp cannot contain its tail
JPEG = (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + b"\xff\xc0\x00\x11\x08\x01\xe0\x02\x80\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01" + b"\xff\xd9")   # 640 x 480
BOXES = [{"label": "block", "confidence": 0.9, "distance_m": 0.58, "x0": 211.0, "y0": 158.0, "x1": 322.0, "y1": 242.0},
         {"label": "disc", "confidence": 0.55, "distance_m": 0.64, "x0": 76.0, "y0": 334.0, "x1": 184.0, "y1": 388.0}]
REAL = {"identity": {"maker": "Luxonis", "model": "OAK-D", "sdk": "depthai 3.1"}}
FAKE = {"identity": {"maker": "Fake", "model": "FakeCam", "sdk": "fake-1"}}


def sof(width, height):
    """A JPEG stub of a size: only the header the server reads."""
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + b"\xff\xc0\x00\x11\x08" + struct.pack(">HH", height, width) + b"\x03\x01\x22\x00\x02\x11\x01\x03\x11\x01" + b"\xff\xd9"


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


class Models(Base):
    detector = True
    allow_test_frames = False
    with_data = False   # W1c: a machine data folder for the datasets (test_labels.py); without one the Workshop offers no Label
    device = REAL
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
        self.data = self.root / "data"
        if self.with_data:
            (self.data / "runs").mkdir(parents=True)      # what makes it a data folder (Datasets.usable)
        self.desk = modelask.ModelDesk(self.provider.url, self.key_file, {"robot-er2": "yx1000", "robot-vlm": "xy1000"}, self.root / "state", allow_test_frames=self.allow_test_frames,
                                       datasets=self.data / "datasets" if self.with_data else None)
        self.workshop = api.Workshop(self.sensors, self.units_file, readers, self.root / "state", models=self.desk)
        self.server = WorkshopServer(0, self.workshop)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(lambda: (self.server.shutdown(), self.server.server_close()))
        self.base = f"http://127.0.0.1:{self.server.port}"
        live = mock.patch.object(self.workshop, "live", lambda label: {"label": label, "reader": {"name": "cam", "ws": "ws://127.0.0.1:9", "device": self.device}, "state": "live"})
        live.start()
        self.addCleanup(live.stop)

    def post(self, path, body=None, headers=None):
        req = urllib.request.Request(self.base + "/api/v1" + path, data=json.dumps(body or {}).encode(), headers={"Content-Type": "application/json", **(headers or {})}, method="POST")
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def add_camera(self, detector=True):
        provides = [{"kind": "image", "id": "colour"}] + ([{"kind": "detections", "id": "det"}] if detector else [])
        self.put_page(page("cam", provides=provides))
        self.put_units({"T-1": unit("tst"), "C-1": unit("cam", serial="2")})

    def upload(self, jpeg=JPEG, boxes="detector", **over):
        w, h = modelask.jpeg_size(jpeg)
        if boxes == "detector":
            boxes = BOXES if self.detector else None
        return {"encoding": "jpeg", "width": w, "height": h, "data": base64.b64encode(jpeg).decode(), "captured_at_ns": 1798199998000000000, "camera_boxes": boxes, **over}

    def hold(self, label="C-1", **kw):
        status, body = self.post(f"/units/{label}/model/frames", self.upload(**kw))
        self.assertEqual(status, 201, body)
        return body

    def ask(self, frame, labels=("red cube",), segment="vision.point", model="robot-er2", mode="live", people=True, label="C-1", **extra):
        return self.post(f"/units/{label}/model/ask", {"frame": frame["frame"]["id"], "segment": segment, "labels": list(labels), "model": model, "mode": mode, "people_checked": people, **extra})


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
    def test_a_held_frame_has_an_id_the_pages_boxes_and_a_server_set_origin(self):
        self.add_camera()
        body = self.hold()
        f = body["frame"]
        self.assertEqual((f["width"], f["height"], f["origin"], f["sha256"]), (640, 480, "real", hashlib.sha256(JPEG).hexdigest()))
        self.assertNotIn("image", f)
        self.assertEqual((body["camera"]["detector"], [b["label"] for b in body["camera"]["boxes"]], body["camera"]["boxes"][0]["box"]), (True, ["block", "disc"], {"x0": 211.0, "y0": 158.0, "x1": 322.0, "y1": 242.0}))
        status, again = self.post("/units/C-1/model/frames", {**self.upload(), "origin": "sim"})
        self.assertEqual(again["frame"]["origin"], "real", "the body never sets the origin")

    def test_boxes_not_seen_are_null_and_never_an_empty_list(self):
        self.add_camera()
        unseen = self.hold(boxes=None)
        self.assertEqual((unseen["camera"]["detector"], unseen["camera"]["boxes"]), (True, None))
        a = self.ask(unseen)[1]
        self.assertEqual((a["status"], a["compare"]), ("answer", None), "no agreement is computed against boxes nobody saw")
        none_seen = self.hold(boxes=[])
        self.assertEqual(none_seen["camera"]["boxes"], [])
        b = self.ask(none_seen)[1]
        self.assertEqual((len(b["compare"]["only_model"]), b["compare"]["only_camera"]), (1, []), "a detector that saw nothing is an empty list, and the model's item is only the model's")

    def test_the_frames_route_takes_four_mib_and_the_others_one(self):
        self.add_camera()
        big = JPEG[:-2] + b"\x00" * (2 << 20) + b"\xff\xd9"   # 2 MiB: about 2.8 MiB in base64
        self.assertEqual(self.post("/units/C-1/model/frames", self.upload(jpeg=big))[0], 201)
        import http.client

        def declared(path, n):   # a body length declared and not sent: the refusal comes before the body is read
            c = http.client.HTTPConnection("127.0.0.1", self.server.port)
            c.putrequest("POST", "/api/v1" + path)
            c.putheader("Content-Type", "application/json")
            c.putheader("Content-Length", str(n))
            c.endheaders()
            r = c.getresponse()
            out = r.status, json.loads(r.read())["error"]["code"]
            c.close()
            return out
        self.assertEqual(declared("/units/C-1/model/frames", (4 << 20) + 1), (413, "too_large"))
        self.assertEqual(declared("/units/C-1/model/ask", (1 << 20) + 1), (413, "too_large"))

    def test_bad_uploads(self):
        self.add_camera()
        for name, over in [("a size that is not the JPEG's", {"width": 641}), ("png", {"encoding": "png"}), ("not base64", {"data": "!!"}), ("not a JPEG", {"data": base64.b64encode(b"hello world, not an image").decode()}),
                           ("boxes not a list", {"camera_boxes": "x"}), ("a box with no corner", {"camera_boxes": [{"label": "b"}]}), ("a time", {"captured_at_ns": -1})]:
            status, body = self.post("/units/C-1/model/frames", {**self.upload(), **over})
            self.assertEqual((status, body["error"]["code"]), (400, "bad_request"), name)

    def test_a_frame_expires(self):
        self.add_camera()
        f = self.hold()
        self.desk._clock_ns = lambda: time.time_ns() + (modelask.HELD_TTL_S + 1) * 1_000_000_000
        self.assertEqual(self.ask(f)[1]["error"]["code"], "no_such_frame")

    def test_at_most_eight_are_held_and_an_unknown_one_is_a_404(self):
        self.add_camera()
        first = self.hold()
        for _ in range(8):
            self.hold()
        status, body = self.ask(first)
        self.assertEqual((status, body["error"]["code"]), (404, "no_such_frame"))


class FakeReader(Models):
    device = FAKE

    def test_a_fake_readers_frame_is_not_a_real_frame(self):
        self.add_camera()
        status, body = self.post("/units/C-1/model/frames", self.upload())
        self.assertEqual((status, body["error"]["code"]), (422, "not_a_real_frame"))
        self.assertEqual(self.provider.requests, [])


class TestFrames(Models):
    device = FAKE
    allow_test_frames = True

    def test_with_the_flag_a_fake_readers_frame_is_sim_needs_no_tick_and_is_never_real(self):
        self.add_camera()
        f = self.hold()
        self.assertEqual(f["frame"]["origin"], "sim")
        status, a = self.ask(f, people=False)
        self.assertEqual((status, a["status"], a["what_was_sent"]["origin"], a["what_was_sent"]["people_checked"]), (200, "answer", "sim", False))
        self.assertNotIn("people_checked", json.dumps(self.desk.calls.lines()))
        self.assertEqual(len(self.provider.requests), 1)


class RealWithFlag(Models):
    allow_test_frames = True

    def test_the_flag_does_not_make_a_real_device_sim(self):
        self.add_camera()
        f = self.hold()
        self.assertEqual(f["frame"]["origin"], "real")
        self.assertEqual(self.ask(f, people=False)[1]["error"]["code"], "people_not_confirmed")


class Remote(Models):
    def test_every_model_route_refuses_a_forwarded_request_token_or_not(self):
        self.add_camera()
        f = self.hold()
        a = self.ask(f)[1]
        fwd = {"X-Forwarded-Host": "lab.example.org", "X-Workshop-Token": "x" * 20}
        before = len(self.provider.requests)
        for method, path in [("POST", "/units/C-1/model/frames"), ("POST", "/units/C-1/model/ask"), ("GET", "/units/C-1/model/calls?frame=" + f["frame"]["id"]), ("GET", "/units/C-1/model/calls/" + a["call_id"])]:
            req = urllib.request.Request(self.base + "/api/v1" + path, data=b"{}" if method == "POST" else None, headers={"Content-Type": "application/json", **fwd}, method=method)
            with self.assertRaises(urllib.error.HTTPError, msg=path) as cm:
                urllib.request.urlopen(req)
            self.assertEqual((cm.exception.code, json.loads(cm.exception.read())["error"]["code"]), (403, "remote_model_calls_off"), path)
        self.assertEqual(len(self.provider.requests), before)
        # what the Observatory's /workshop/ mount sends (apps/observatory server.py `_forward`): X-Forwarded-Host is the browser's Host, which is 127.0.0.1:8070 for a browser on this machine or
        # at the end of a tunnel; the Host is the Workshop's own. The value does not matter: the mark is that the mount set it.
        for headers in ({"X-Forwarded-Host": "127.0.0.1:8070"}, {"X-Forwarded-Host": "localhost"}, {"X-Workshop-Token": "x" * 20}):
            req = urllib.request.Request(self.base + "/api/v1/units/C-1/model/calls?frame=" + f["frame"]["id"], headers=headers)
            with self.assertRaises(urllib.error.HTTPError, msg=str(headers)) as cm:
                urllib.request.urlopen(req)
            self.assertEqual(cm.exception.code, 403, headers)
        req = urllib.request.Request(self.base + "/api/v1/units/C-1/model/calls?frame=" + f["frame"]["id"])
        self.assertEqual(urllib.request.urlopen(req).status, 200, "a direct request is local")

    def test_the_spend_is_not_in_a_remotely_forwarded_unit_answer(self):
        self.add_camera()
        self.ask(self.hold())
        here = self.j("/api/v1/units/C-1")[1]["model_tools"]
        self.assertEqual(here["spend"]["key_spend_usd"], 0.41)
        for host in ("lab.example.org", "127.0.0.1:8070"):
            req = urllib.request.Request(self.base + "/api/v1/units/C-1", headers={"X-Forwarded-Host": host})
            there = json.load(urllib.request.urlopen(req))["model_tools"]
            self.assertNotIn("spend", there, host)
        self.assertEqual(there["tools"], ["compare"])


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

    def test_a_stand_ins_answer_is_marked_and_never_replayed_as_a_models(self):
        self.add_camera()
        f = self.hold()
        self.desk.stand_in = self.desk.replays.stand_in = True
        self.ask(f)
        self.assertTrue(self.j("/api/v1/units/C-1")[1]["model_tools"]["stand_in"])
        (call,) = self.j("/api/v1/units/C-1/model/calls?frame=" + f["frame"]["id"])[1]["calls"]
        self.assertTrue(call["stand_in"])
        self.assertEqual(self.ask(f, mode="replay")[1]["status"], "answer")
        self.desk.stand_in = self.desk.replays.stand_in = False      # the same folder, a real gateway now
        self.assertEqual(self.ask(f, mode="replay")[1]["reason"], "cache_miss")
        self.ask(f)
        self.assertEqual([c["stand_in"] for c in self.j("/api/v1/units/C-1/model/calls?frame=" + f["frame"]["id"])[1]["calls"]], [True, True, False, False])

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


class Ask2(Models):
    def test_a_frame_over_the_size_limit_is_refused_and_nothing_is_sent(self):
        self.add_camera()
        f = self.hold(jpeg=sof(3840, 2160), boxes=None)
        status, a = self.ask(f)
        self.assertEqual((status, a["status"], a["reason"]), (200, "no_answer", "refused"))
        self.assertIn("2048", a["detail"])
        self.assertEqual(self.provider.requests, [], "nothing left the lab")
        ok = self.hold(jpeg=sof(2048, 1152), boxes=None)
        self.assertEqual(self.ask(ok)[1]["status"], "answer", "2048 px on the longest side is the limit and is allowed")

    def test_labels_are_capped_and_all_objects_is_alone(self):
        self.add_camera()
        f = self.hold()
        for name, labels in [("a label of 201 characters", ["x" * 201]), ("* with another", ["*", "cube"])]:
            status, body = self.post("/units/C-1/model/ask", {"frame": f["frame"]["id"], "segment": "vision.point", "labels": labels, "people_checked": True})
            self.assertEqual((status, body["error"]["code"]), (400, "bad_request"), name)
        self.assertEqual(self.ask(f, labels=("x" * 200,))[0], 200)
        self.assertEqual(self.ask(f, labels=("*",))[0], 200)

    def test_a_match_says_whether_the_labels_agree(self):
        self.add_camera()
        _, a = self.ask(self.hold())
        row = a["compare"]["rows"][0]
        self.assertEqual((row["camera"]["label"], row["item"]["label"], row["same_label"], a["compare"]["matched"][0]["same_label"]), ("block", "red cube", False, False))
        type(self).answer = staticmethod(lambda body: chat('[{"point": [416, 416], "label": "Block"}]'))
        self.addCleanup(lambda: setattr(type(self), "answer", staticmethod(lambda body: chat(POINT))))
        _, b = self.ask(self.hold())
        self.assertTrue(b["compare"]["rows"][0]["same_label"])

    def test_a_half_written_last_line_does_not_take_the_next_record_with_it(self):
        self.add_camera()
        f = self.hold()
        self.ask(f)
        with open(self.desk.calls.path, "ab") as fh:
            fh.write(b'{"id": "cut')
        a = self.ask(f, mode="live")[1]
        self.assertTrue(a["recorded"])
        calls = self.j("/api/v1/units/C-1/model/calls?frame=" + f["frame"]["id"])[1]["calls"]
        self.assertEqual(len(calls), 2, "both whole records are read; the cut line is not a call")
        self.assertEqual(self.j("/api/v1/units/C-1/model/calls/" + a["call_id"])[0], 200)

    def test_a_record_that_cannot_be_written_does_not_lose_the_paid_answer(self):
        self.add_camera()
        f = self.hold()
        with mock.patch.object(self.desk.calls, "append", side_effect=OSError(28, "No space left on device")):
            status, a = self.ask(f)
        self.assertEqual((status, a["status"], a["recorded"]), (200, "answer", False))
        self.assertIn("record could not be written", a["warning"])
        self.assertEqual(len(self.provider.requests), 1)
        self.assertEqual(self.ask(f, mode="live")[1]["recorded"], True)


class NoDetector(Models):
    detector = False

    def test_a_camera_with_no_detector_has_no_compare(self):
        self.add_camera(detector=False)
        f = self.hold()
        self.assertEqual(f["camera"], {"detector": False, "boxes": None})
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
            gw = I.ModelGateway("https://litellm.example.test/v1", key, {"robot-er2": "yx1000"}, True)
            self.assertEqual(modelask.ModelDesk.from_installation(None, Path(d)), (None, None))
            desk, why = modelask.ModelDesk.from_installation(gw, Path(d))
            self.assertIsNone(why)
            self.assertEqual((list(desk.models), desk.allow_test_frames), (["robot-er2"], True))
            key.chmod(0o644)
            desk, why = modelask.ModelDesk.from_installation(gw, Path(d))
            self.assertIsNone(desk)
            self.assertIn("0600", why)
            self.assertNotIn(KEY, why)
            key.chmod(0o600)
            desk, why = modelask.ModelDesk.from_installation(I.ModelGateway("http://example.com/v1", key, {"m": "yx1000"}, False), Path(d))   # plain http to the public internet: the gateway refuses it
            self.assertIsNone(desk)
            self.assertIn("base_url", why)


class Jpeg(unittest.TestCase):
    def test_jpeg_size(self):
        self.assertEqual(modelask.jpeg_size(JPEG), (640, 480))
        for bad in (b"", b"\xff\xd8\xff\xd9", b"GIF89a....."):
            with self.assertRaises(ValueError):
                modelask.jpeg_size(bad)


if __name__ == "__main__":
    unittest.main()

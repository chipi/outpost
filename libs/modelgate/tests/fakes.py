"""A fake provider on 127.0.0.1: the only thing the tests ever call."""

import base64
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from outpost_modelgate import ModelEntry, Registry

KEY = "sk-fake-canary-for-tests-wxyz"  # letters last: a key tail of digits turned up inside a nanosecond timestamp and failed leak_free about 1 run in 250
JPEG = b"\xff\xd8\xff\xe0fake-jpeg-bytes\xff\xd9"


class Drip:
    """A reply that promises `promised` bytes and sends one every `gap` seconds, `sent` of them."""

    def __init__(self, promised=1000, sent=20, gap=0.3):
        self.promised, self.sent, self.gap = promised, sent, gap


class FakeProvider:
    """`respond` is called with (path, headers, body dict) and returns (status, body bytes or dict, extra headers, delay s)."""

    def __init__(self, respond):
        self.respond = respond
        self.requests = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.requests.append((self.path, dict(self.headers), json.loads(body)))
                status, payload, headers, delay = outer.respond(self.path, dict(self.headers), json.loads(body))
                time.sleep(delay)
                if isinstance(payload, Drip):
                    try:
                        self.send_response(status)
                        self.send_header("Content-Length", str(payload.promised))
                        self.end_headers()
                        for _ in range(payload.sent):
                            self.wfile.write(b" ")
                            self.wfile.flush()
                            time.sleep(payload.gap)
                    except OSError:
                        pass
                    return
                data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
                try:
                    self.send_response(status)
                    for k, v in headers.items():
                        self.send_header(k, v)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)


def reply(status=200, payload=None, headers=None, delay=0):
    return status, payload if payload is not None else {}, headers or {}, delay


def chat(text, tin=1500, tout=300, finish="stop", cost=None):
    usage = {"prompt_tokens": tin, "completion_tokens": tout}
    if cost is not None:
        usage["cost"] = cost
    return {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": finish}], "usage": usage}


def frame(origin="sim", width=640, height=480, data=JPEG, ident="cam0-000123", at=1798199998000000000, **extra):
    f = {"id": ident, "width": width, "height": height, "encoding": "jpeg", "data": base64.b64encode(data).decode(),
         "captured_at_ns": at, "origin": origin}
    f.update(extra)
    return f


def vision(segment="vision.point", model=None, mode=None, labels=("cube",), **fr):
    r = {"contract_version": 1, "segment": segment, "frame": frame(**fr), "query": {"labels": list(labels), "max_items": 10}}
    if model:
        r["model"] = model
    if mode:
        r["mode"] = mode
    return r


def planning(model=None, pose_frame="base", **fr):
    mount = {"x": 0.0, "y": 0.0, "z": 0.5, "qw": 1, "qx": 0, "qy": 0, "qz": 0}
    r = {"contract_version": 1, "segment": "planning.propose", "frame": frame(**fr),
         "task": {"verb": "pick_place", "target": {"label": "cube"}, "destination": {"label": "bowl"}},
         "constraints": {"pose_frame": pose_frame, "surface_z_m": 0.02,
                         "camera": {"fx": 600.0, "fy": 600.0, "cx": 320.0, "cy": 240.0, "width": 640, "height": 480,
                                    "mount": mount}}}
    if model:
        r["model"] = model
    return r


def registry(url, **over):
    segs = ("vision.point", "vision.detect", "planning.propose")
    return Registry([ModelEntry("lite", "robot-vlm", "openai", url, segs, settings={"temperature": 0}, **over)],
                    {s: "lite" for s in segs})


# what the homelab's LiteLLM (v1.96.2) answered to real probes, 2026-12-25, as the coordinator relayed them
HASH64 = "9f8e7d6c5b4a39281706f5e4d3c2b1a0ffeeddccbbaa99887766554433221100"
LITELLM_401 = {"error": {"message": "Authentication Error, Invalid proxy server token passed. Received API Key = "
                         f"sk-...{KEY[-4:]}, Key Hash (Token) ={HASH64}. Unable to find token in cache or "
                         "`LiteLLM_VerificationTokenTable`", "type": "token_not_found_in_db", "param": "key", "code": "401"}}
LITELLM_403 = {"error": {"message": "key not allowed to access model. This key can only access models=['robot-vlm', "
                         "'robot-planner', 'robot-vlm-gemma']. Tried to access eval-gpt-mini",
                         "type": "key_model_access_denied", "param": "model", "code": "403"}}


BUDGET_429 = {"error": {"message": "Budget has been exceeded! Key=robotics-budget-probe (sk-...ab12) Current cost: "
                        "3.3e-06, Max budget: 1e-06", "type": "budget_exceeded", "param": None, "code": "429"}}

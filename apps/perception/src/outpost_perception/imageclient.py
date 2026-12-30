"""The client of the face's image socket (RFC-0053 4.3, Q15): a Unix socket, newline JSON-RPC 2.0, held by this process alone. `hello` answers `{name, version, contract: 2, methods:
["camera.image"]}`, and `camera.image` (no params) is a render at the call: `{status: "answer", frame, depth, intrinsics}` or `{status: "unavailable", reason}` with the reasons `no_camera` and `render_failed`.

The frame is `{id, width, height, encoding, data (base64), captured_at_ns, origin}`; the depth `{width, height, encoding: "uint16-mm", data (base64), impairment: {applied, preset}}`, row-major, the frame's
size, 0 meaning no return; the intrinsics `{fx, fy, cx, cy, width, height}`. This module does not decode the picture: the gateway is handed the frame's own bytes.

The camera contract is 2 since the first server of `camera.image` landed (RFC-0053 4.6, `runfile.cameracontract.CAMERA_CONTRACT`); this module keeps the RFC's number as its own constant,
held equal to it by its tests.
"""

import base64
import json
import socket
import struct

IMAGE_CONTRACT = 2
METHOD = "camera.image"
TIMEOUT_S = 10.0            # chosen: a render (about 10 to 15 ms measured by the computer vision session) and a 1 to 2 MB line on a Unix socket, with room for a loaded machine
DEPTH_ENCODING = "uint16-mm"
FRAME_KEYS = {"id", "width", "height", "encoding", "data", "captured_at_ns", "origin"}


class ImageError(Exception):
    """The image socket cannot be spoken to as the contract says: not an unavailable answer (that is a state), but a face that is not there or not what it says."""


def _call(path, method: str, timeout: float, **params):
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(timeout)
            s.connect(str(path))
            s.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}) + "\n").encode())
            line = s.makefile("rb").readline()      # no line limit: a frame and its depth are 1 to 2 MB of JSON
    except OSError as exc:
        raise ImageError(f"the image socket {path} did not answer {method}: {exc}") from None
    try:
        reply = json.loads(line)
    except ValueError:
        raise ImageError(f"the image socket {path} answered {method} with something that is not JSON") from None
    if not isinstance(reply, dict) or "result" not in reply:
        raise ImageError(f"the image socket {path} refused {method}: {str(reply.get('error') if isinstance(reply, dict) else reply)[:200]}")
    return reply["result"]


def hello(path, timeout: float = TIMEOUT_S) -> dict:
    """The face's hello, checked: the contract is 2 and `camera.image` is a method of it."""
    result = _call(path, "hello", timeout)
    if not isinstance(result, dict) or result.get("contract") != IMAGE_CONTRACT or METHOD not in (result.get("methods") or ()):
        raise ImageError(f"the image socket {path} says {result!r}: this process reads contract {IMAGE_CONTRACT} with {METHOD}")
    return result


def image(path, timeout: float = TIMEOUT_S, max_age_ms: int | None = None) -> dict:
    """One `camera.image` answer, checked for its shape. `{status: "unavailable", reason}` is returned as it is; an answer is `{status: "answer", frame, depth, intrinsics}` with the depth's
    values decoded: `depth["values"]` is the list of uint16 millimetres. `max_age_ms`: the face's last render will do when it is no older (`look.py`; a goal's ask never says so)."""
    result = _call(path, METHOD, timeout, **({} if max_age_ms is None else {"max_age_ms": max_age_ms}))
    if not isinstance(result, dict) or result.get("status") not in ("answer", "unavailable"):
        raise ImageError(f"camera.image: the result is {str(result)[:200]}, not an answer or an unavailable")
    if result["status"] == "unavailable":
        if not isinstance(result.get("reason"), str) or not result["reason"]:
            raise ImageError("camera.image: an unavailable answer names no reason")
        return result
    frame, depth, intr = result.get("frame"), result.get("depth"), result.get("intrinsics")
    if not isinstance(frame, dict) or set(frame) != FRAME_KEYS:
        raise ImageError(f"camera.image: the frame's keys are {sorted(frame) if isinstance(frame, dict) else frame!r}, not {sorted(FRAME_KEYS)}")
    if not isinstance(intr, dict) or not all(isinstance(intr.get(k), (int, float)) for k in ("fx", "fy", "cx", "cy", "width", "height")):
        raise ImageError("camera.image: the intrinsics are not {fx, fy, cx, cy, width, height}")
    out = {**result}
    if depth is not None:
        if not isinstance(depth, dict) or depth.get("encoding") != DEPTH_ENCODING or (depth.get("width"), depth.get("height")) != (frame["width"], frame["height"]):
            raise ImageError(f"camera.image: the depth is not {DEPTH_ENCODING} at the frame's size")
        raw = base64.b64decode(depth["data"])
        if len(raw) != 2 * depth["width"] * depth["height"]:
            raise ImageError("camera.image: the depth's bytes are not two per pixel")
        out["depth"] = {**depth, "values": list(struct.unpack(f"<{depth['width'] * depth['height']}H", raw))}
    return out

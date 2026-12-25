"""RFC-0052 sections 1 and 2: the request, the answer, the no-answer, the call summary and the call record, as plain dicts.

contract_version 1 is frozen by the first build. A reader refuses any other value; a new reason, field or closed-list
member is a new version, so nothing here is extended in place."""

import math
import re

CONTRACT_VERSION = 1

VISION_SEGMENTS = ("vision.point", "vision.detect")
FROZEN_SEGMENTS = VISION_SEGMENTS + ("planning.propose",)
PROVISIONAL_SEGMENTS = ("vision.describe", "vision.segment", "language.goals")

REASONS = ("timeout", "over_budget", "parse_failure", "cache_miss", "refused", "unavailable", "goal_ended")
MODES = ("live", "replay")
ORIGINS = ("sim", "recorded", "real")
ENCODINGS = ("jpeg", "png")
STEP_VERBS = ("move_to", "grip_open", "grip_close")

DEFAULT_MAX_ITEMS = 10
MAX_ITEMS_RANGE = (1, 50)
DEFAULT_STEP_LIMIT = 8

SUMMARY_KEYS = ("contract_version", "mode", "status", "reason", "request_sha256", "image_sha256", "latency_ms",
                "tokens_in", "tokens_out", "started_at_ns")
RECORD_KEYS = SUMMARY_KEYS + ("segment", "model", "provider_model_id", "settings", "prompt_template_version",
                              "parser_version", "request", "response_raw", "answer", "response_truncated", "cost_usd",
                              "served_model")

_FRAME_KEYS = {"id", "width", "height", "encoding", "data", "captured_at_ns", "origin", "people_checked"}
_CAMERA_KEYS = ("fx", "fy", "cx", "cy", "width", "height", "mount")
_MOUNT_KEYS = ("x", "y", "z", "qw", "qx", "qy", "qz")


_HEX64 = re.compile(r"[0-9a-f]{64}")


def is_int(v):
    # 64 bits is more than any count, size or nanosecond clock needs, and keeps a huge integer out of math and json
    return isinstance(v, int) and not isinstance(v, bool) and v.bit_length() <= 64


def is_num(v):
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return v.bit_length() <= 64
    return isinstance(v, float) and math.isfinite(v)


def is_text(v):
    return isinstance(v, str) and v != ""


def _keys(d, required, optional, where):
    if not isinstance(d, dict):
        return f"{where} must be an object"
    missing = [k for k in required if k not in d]
    if missing:
        return f"{where} lacks {', '.join(missing)}"
    extra = sorted(set(d) - set(required) - set(optional))
    if extra:
        return f"{where} has fields the contract does not define: {', '.join(extra)}"
    return None


def _frame(f):
    err = _keys(f, ("id", "width", "height", "encoding", "data", "captured_at_ns", "origin"), ("people_checked",), "frame")
    if err:
        return err
    if not is_text(f["id"]):
        return "frame.id must be a non-empty string"
    for k in ("width", "height"):
        if not is_int(f[k]) or f[k] < 1:
            return f"frame.{k} must be a positive integer"
    if f["encoding"] not in ENCODINGS:
        return "frame.encoding must be jpeg or png"
    if not isinstance(f["data"], str) or f["data"] == "":
        return "frame.data must be a non-empty base64 string"
    if not is_int(f["captured_at_ns"]) or f["captured_at_ns"] < 0:
        return "frame.captured_at_ns must be a non-negative integer"
    if f["origin"] not in ORIGINS:
        return "frame.origin must be sim, recorded or real"
    if "people_checked" in f and not isinstance(f["people_checked"], bool):
        return "frame.people_checked must be a boolean"
    return None


def _vision(req):
    q = req["query"]
    err = _keys(q, ("labels",), ("max_items",), "query")
    if err:
        return err
    labels = q["labels"]
    if not isinstance(labels, list) or not labels or not all(isinstance(x, str) and x.strip() for x in labels):
        return "query.labels must be a list of at least one non-empty string"
    labels = [x.strip() for x in labels]
    if "*" in labels and labels != ["*"]:
        return 'query.labels: "*" must be the only label'
    mi = q.get("max_items", DEFAULT_MAX_ITEMS)
    if not is_int(mi) or not MAX_ITEMS_RANGE[0] <= mi <= MAX_ITEMS_RANGE[1]:
        return "query.max_items must be an integer from 1 to 50"
    return None


def _planning(req):
    task, cons = req["task"], req["constraints"]
    err = _keys(task, ("verb", "target", "destination"), (), "task")
    if err:
        return err
    if task["verb"] != "pick_place":
        return "task.verb must be pick_place"
    for k in ("target", "destination"):
        err = _keys(task[k], ("label",), (), f"task.{k}")
        if err:
            return err
        if not isinstance(task[k]["label"], str) or not task[k]["label"].strip():
            return f"task.{k}.label must be a non-empty string"
    err = _keys(cons, ("pose_frame", "surface_z_m", "camera"), ("max_steps",), "constraints")
    if err:
        return err
    if not isinstance(cons["pose_frame"], str):
        return "constraints.pose_frame must be a string"
    if not is_num(cons["surface_z_m"]):
        return "constraints.surface_z_m must be a number"
    cam = cons["camera"]
    err = _keys(cam, _CAMERA_KEYS, (), "constraints.camera")
    if err:
        return err
    if not all(is_num(cam[k]) for k in _CAMERA_KEYS if k != "mount"):
        return "constraints.camera fx, fy, cx, cy, width and height must be numbers"
    err = _keys(cam["mount"], _MOUNT_KEYS, (), "constraints.camera.mount")
    if err:
        return err
    if not all(is_num(cam["mount"][k]) for k in _MOUNT_KEYS):
        return "constraints.camera.mount values must be numbers"
    ms = cons.get("max_steps", DEFAULT_STEP_LIMIT)
    if not is_int(ms) or ms < 1:
        return "constraints.max_steps must be a positive integer"
    return None


def _encodable(v, depth=0):
    """Whether every string in `v` (keys too) encodes as strict UTF-8 and every value is JSON's own kind."""
    if depth > 50:
        return False
    if isinstance(v, str):
        try:
            v.encode("utf-8")
        except UnicodeEncodeError:
            return False
        return True
    if v is None or isinstance(v, (bool, int, float)):
        return True
    if isinstance(v, list):
        return all(_encodable(x, depth + 1) for x in v)
    if isinstance(v, dict):
        return all(isinstance(k, str) and _encodable(k, depth + 1) and _encodable(x, depth + 1) for k, x in v.items())
    return False


def validate_request(req):
    """(request with defaults filled, None) or (None, why it is not a request of a frozen segment).

    The defaults are filled before the cache key is computed, so an absent max_items and an explicit 10 are one call."""
    if not isinstance(req, dict):
        return None, "the request must be an object"
    if not _encodable(req):
        return None, "the request holds a string that is not valid UTF-8, a value JSON has no form for, or nesting deeper than 50"
    if not is_int(req.get("contract_version")) or req["contract_version"] != CONTRACT_VERSION:
        return None, f"contract_version must be {CONTRACT_VERSION}"
    seg = req.get("segment")
    if seg in PROVISIONAL_SEGMENTS:
        return None, f"segment {seg} is provisional and not yet defined"
    if seg not in FROZEN_SEGMENTS:
        return None, "segment must be vision.point, vision.detect or planning.propose"
    body = ("query",) if seg in VISION_SEGMENTS else ("task", "constraints")
    err = _keys(req, ("contract_version", "segment", "frame") + body, ("model", "mode"), "request")
    if err:
        return None, err
    if "model" in req and not is_text(req["model"]):
        return None, "model must be a non-empty string"
    if req.get("mode", "live") not in MODES:
        return None, "mode must be live or replay"
    err = _frame(req["frame"]) or (_vision(req) if seg in VISION_SEGMENTS else _planning(req))
    if err:
        return None, err
    out = {k: v for k, v in req.items() if k != "frame"}
    out["frame"] = dict(req["frame"])
    out.setdefault("mode", "live")
    if seg in VISION_SEGMENTS:
        out["query"] = {"labels": [x.strip() for x in req["query"]["labels"]],
                        "max_items": req["query"].get("max_items", DEFAULT_MAX_ITEMS)}
    else:
        out["constraints"] = dict(req["constraints"])
        out["constraints"].setdefault("max_steps", DEFAULT_STEP_LIMIT)
        out["task"] = {"verb": req["task"]["verb"],
                       **{k: {"label": req["task"][k]["label"].strip()} for k in ("target", "destination")}}
    return out, None


def request_body(req):
    """What the call record's `request` holds and the cache key hashes: the query, or the task and constraints, and the
    frame's size (no `frame.data`), which the coordinate conversion depends on."""
    size = {"width": req["frame"]["width"], "height": req["frame"]["height"]}
    if req["segment"] in VISION_SEGMENTS:
        return {"query": req["query"], "frame": size}
    return {"task": req["task"], "constraints": req["constraints"], "frame": size}


def call_summary(*, mode, status, reason, request_sha256, image_sha256, latency_ms, tokens_in, tokens_out, started_at_ns):
    return {"contract_version": CONTRACT_VERSION, "mode": mode, "status": status, "reason": reason,
            "request_sha256": request_sha256, "image_sha256": image_sha256, "latency_ms": latency_ms,
            "tokens_in": tokens_in, "tokens_out": tokens_out, "started_at_ns": started_at_ns}


def answer_doc(req, model, result, call):
    """`result` is {"items": [...]} for a vision segment, {"proposal": {...}} for planning."""
    doc = {"contract_version": CONTRACT_VERSION, "status": "answer", "segment": req["segment"],
           "frame_id": req["frame"]["id"], "captured_at_ns": req["frame"]["captured_at_ns"], "model": model}
    doc.update(result)
    doc["call"] = call
    return doc


def no_answer_doc(segment, reason, detail, frame_id, captured_at_ns, call):
    return {"contract_version": CONTRACT_VERSION, "segment": segment, "status": "no_answer", "reason": reason,
            "detail": detail, "frame_id": frame_id, "captured_at_ns": captured_at_ns, "call": call}


def call_record(summary, *, segment, model, provider_model_id, settings, prompt_template_version, parser_version,
                request, response_raw, answer, response_truncated, cost_usd=None, served_model=None):
    """The summary and what is needed to recompute the key and read the call again; `answer` has no `call`."""
    rec = dict(summary)
    rec.update({"segment": segment, "model": model, "provider_model_id": provider_model_id, "settings": settings,
                "prompt_template_version": prompt_template_version, "parser_version": parser_version,
                "request": request, "response_raw": response_raw, "answer": answer,
                "response_truncated": response_truncated, "cost_usd": cost_usd, "served_model": served_model})
    return rec


def _summary_error(c):
    if not isinstance(c, dict) or set(c) != set(SUMMARY_KEYS):
        return "call must hold exactly the summary's fields"
    if c["contract_version"] != CONTRACT_VERSION:
        return "call.contract_version is not 1"
    if c["mode"] not in MODES or c["status"] not in ("answer", "no_answer"):
        return "call.mode or call.status is not in its closed list"
    if (c["status"] == "answer") != (c["reason"] is None) or (c["reason"] is not None and c["reason"] not in REASONS):
        return "call.reason is null exactly for an answer and otherwise one of the seven"
    if not isinstance(c["request_sha256"], str) or not _HEX64.fullmatch(c["request_sha256"]):
        return "call.request_sha256 must be a hex digest"
    if c["image_sha256"] is not None and (not isinstance(c["image_sha256"], str) or not _HEX64.fullmatch(c["image_sha256"])):
        return "call.image_sha256 must be a hex digest or null"
    if not is_int(c["latency_ms"]) or not is_int(c["started_at_ns"]):
        return "call.latency_ms and call.started_at_ns must be integers"
    if any(c[k] is not None and not is_int(c[k]) for k in ("tokens_in", "tokens_out")):
        return "call.tokens_in and call.tokens_out must be integers or null"
    return None


def check_answer(doc, frame=None):
    """None if `doc` is an answer or no-answer of contract_version 1 in the RFC's shape, else why not (a reader's check).

    With `frame` ({"width", "height"} in px), a vision answer's coordinates must also lie inside it."""
    if not isinstance(doc, dict):
        return "not an object"
    if doc.get("contract_version") != CONTRACT_VERSION:
        return "contract_version is not 1"
    status = doc.get("status")
    if status == "no_answer":
        err = _keys(doc, ("contract_version", "segment", "status", "reason", "detail", "frame_id", "captured_at_ns",
                          "call"), (), "no-answer")
        if err:
            return err
        if doc["reason"] not in REASONS:
            return "reason is not one of the seven"
        if not isinstance(doc["detail"], str) or not isinstance(doc["segment"], str):
            return "segment and detail must be strings"
        if doc["frame_id"] is not None and not isinstance(doc["frame_id"], str):
            return "frame_id must be a string or null"
        if doc["captured_at_ns"] is not None and not is_int(doc["captured_at_ns"]):
            return "captured_at_ns must be an integer or null"
        if (doc["frame_id"] is None) != (doc["captured_at_ns"] is None):
            return "frame_id and captured_at_ns are both null or both set"
        err = _summary_error(doc["call"])
        if err:
            return err
        if doc["call"]["status"] != "no_answer" or doc["call"]["reason"] != doc["reason"]:
            return "call disagrees with the no-answer"
        return None
    if status != "answer":
        return "status must be answer or no_answer"
    seg = doc.get("segment")
    if seg not in FROZEN_SEGMENTS:
        return "segment is not a frozen segment"
    err = _keys(doc, ("contract_version", "segment", "status", "frame_id", "captured_at_ns", "model", "call",
                      "items" if seg in VISION_SEGMENTS else "proposal"), (), "answer")
    if err:
        return err
    err = _summary_error(doc["call"])
    if err:
        return err
    if doc["call"]["status"] != "answer":
        return "call disagrees with the answer"
    if not isinstance(doc["frame_id"], str) or not is_int(doc["captured_at_ns"]) or not is_text(doc["model"]):
        return "frame_id, captured_at_ns and model must be a string, an integer and a string"
    if seg in VISION_SEGMENTS:
        return _items_error(seg, doc["items"], frame)
    return _proposal_error(doc["proposal"])


def _items_error(seg, items, frame=None):
    if not isinstance(items, list):
        return "items must be a list"
    for it in items:
        base = {"label", "confidence"}
        need = base | ({"x", "y"} if seg == "vision.point" else {"box"})
        if not isinstance(it, dict) or set(it) != need or not is_text(it["label"]):
            return "an item holds the fields of its segment"
        if it["confidence"] is not None and not (is_num(it["confidence"]) and 0 <= it["confidence"] <= 1):
            return "item.confidence must be 0 to 1 or null"
        coords = [it["x"], it["y"]] if seg == "vision.point" else None
        if coords is None:
            b = it["box"]
            if not isinstance(b, dict) or set(b) != {"x0", "y0", "x1", "y1"}:
                return "item.box holds x0, y0, x1, y1"
            coords = list(b.values())
        if not all(is_num(c) for c in coords):
            return "item coordinates must be numbers"
        if seg == "vision.detect" and (coords[0] > coords[2] or coords[1] > coords[3]):
            return "a box's corners are out of order"
        if frame is not None:
            extent = [frame["width"], frame["height"]] * 2
            if not all(0 <= c <= e for c, e in zip(coords, extent if seg == "vision.detect" else extent[:2])):
                return "an item's coordinates lie outside the frame"
    return None


def _proposal_error(p):
    err = _keys(p, ("checked", "pose_frame", "steps"), (), "proposal")
    if err:
        return err
    if p["checked"] is not False or p["pose_frame"] != "base" or not isinstance(p["steps"], list):
        return "a gateway proposal is unchecked, in the base frame, with a list of steps"
    for s in p["steps"]:
        if not isinstance(s, dict) or s.get("verb") not in STEP_VERBS:
            return "step.verb must be move_to, grip_open or grip_close"
        if s["verb"] == "move_to":
            if set(s) != {"verb", "pose"} or not isinstance(s["pose"], dict) or set(s["pose"]) != set(_MOUNT_KEYS) \
                    or not all(is_num(v) for v in s["pose"].values()):
                return "a move_to step holds a pose of x, y, z, qw, qx, qy, qz"
        elif set(s) != {"verb"}:
            return "a grip step holds only its verb"
    return None

"""RFC-0052 section 6: a thin adapter per route: prompt template, wire format, output parser.

OpenAICompatAdapter speaks chat/completions to LiteLLM. Its coordinate convention is the registered model's, not the
route's (`ModelEntry.coords`): the prompt asks for it and the parser converts it to pixels. It was only run against a fake
on 127.0.0.1 shaped from one real LiteLLM probe, never called by this library.

A route for another provider is another class with the same methods (wire, read, parse, prompt_template_version) added to
ADAPTERS. Which route Gemini Robotics-ER 2 takes is decided by a probe that has not run, so no native adapter is built (the
coordinator's decision, 2026-12-25); ER 2's convention, 0 to 1000 with y first, is `coords="yx1000"`."""

import json
import math
import re

from .canon import sha256_hex
from .contract import STEP_VERBS, is_int, is_num
from .transport import CallFailure, ParseFailure

COORDS = {
    "pixels": "in pixels from the image's top-left corner, x to the right and y downward.",
    "xy1000": "normalised to 0 to 1000 on each axis: 0 is the left or top edge and 1000 the right or bottom edge.",
    "yx1000": "normalised to 0 to 1000 on each axis: 0 is the top or left edge and 1000 the bottom or right edge.",
}
_ORDER = {"pixels": {"point": "[x, y]", "box": "[x0, y0, x1, y1]"}, "xy1000": {"point": "[x, y]", "box": "[x0, y0, x1, y1]"},
          "yx1000": {"point": "[y, x]", "box": "[ymin, xmin, ymax, xmax]"}}
_SHAPE = {"vision.point": "point", "vision.detect": "box"}
_FIND_NAMED = "Find only these objects: {labels}."
_FIND_ALL = "Find every distinct object you can see."
_VISION = ('Look at the image, which is {{width}} px wide and {{height}} px high. {{find}} Answer with JSON only, no other '
           'text: a list of at most {{max_items}} objects {{{{"label": <lowercase name>, "{shape}": {order}, '
           '"confidence": <0 to 1, only if you can state one>}}}} with the coordinates {conv} An empty list means you saw none.')
_PLANNING = ('You plan one pick-and-place for a robot arm from one image. The camera is a pinhole camera with these '
             'intrinsics in pixels and this mount pose in the robot base frame (metres, unit quaternion): {camera}. The '
             'surface the objects rest on is at z = {surface_z} m in the base frame. Task: pick the {target} and place '
             'it at the {destination}. Answer with JSON only, no other text: {{"steps": [...]}} with at most {max_steps} '
             'steps, each {{"verb": "move_to", "pose": {{"x": .., "y": .., "z": .., "qw": .., "qx": .., "qy": .., '
             '"qz": ..}}}} or {{"verb": "grip_open"}} or {{"verb": "grip_close"}}. A pose is a tool pose in the base '
             'frame, in metres, with a unit quaternion. Give no joint angles.')
_POSE_KEYS = ("x", "y", "z", "qw", "qx", "qy", "qz")
_FENCE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")
_NORMALISED = ("xy1000", "yx1000")


def _json_from_text(text):
    s = _FENCE.sub("", text.strip()).strip()
    try:
        return json.loads(s)
    except (ValueError, RecursionError):
        pass
    for open_, close in (("[", "]"), ("{", "}")):
        a, b = s.find(open_), s.rfind(close)
        if 0 <= a < b:
            try:
                return json.loads(s[a:b + 1])
            except (ValueError, RecursionError):
                pass
    raise ParseFailure("the model's text holds no JSON", text)


def _tokens(usage, name):
    v = usage.get(name)
    return v if is_int(v) else None


def _convert(values, n, coords, w, h, raw, box):
    """The model's numbers as pixels, x then y per pair, checked to lie inside the frame (0 to 1000 when normalised)."""
    if not isinstance(values, list) or len(values) != n or not all(is_num(v) for v in values):
        raise ParseFailure(f"a coordinate is not {n} numbers", raw)
    if coords == "yx1000":
        values = [values[1], values[0], values[3], values[2]] if box else [values[1], values[0]]
    out = []
    for i, v in enumerate(values):
        extent = w if i % 2 == 0 else h
        if not 0 <= v <= (1000 if coords in _NORMALISED else extent):
            raise ParseFailure("a coordinate is outside the frame", raw)
        out.append(v * extent / 1000 if coords in _NORMALISED else v)
    return out


class OpenAICompatAdapter:
    kind = "openai"
    parser_version = "openai-compat-3"

    def _template(self, segment, coords):
        if segment == "planning.propose":
            return _PLANNING
        shape = _SHAPE[segment]
        return _VISION.format(shape=shape, order=_ORDER[coords][shape], conv=COORDS[coords])

    def prompt_template_version(self, segment, coords):
        return "sha256:" + sha256_hex("\x00".join((self._template(segment, coords), _FIND_NAMED, _FIND_ALL)).encode())

    def prompt(self, req, coords):
        seg, t = req["segment"], self._template(req["segment"], coords)
        if seg == "planning.propose":
            c, task = req["constraints"], req["task"]
            return t.format(camera=json.dumps(c["camera"], sort_keys=True), surface_z=c["surface_z_m"],
                            target=task["target"]["label"], destination=task["destination"]["label"],
                            max_steps=c["max_steps"])
        labels = req["query"]["labels"]
        find = _FIND_ALL if labels == ["*"] else _FIND_NAMED.format(labels=json.dumps(labels))
        f = req["frame"]
        return t.format(find=find, width=f["width"], height=f["height"], max_items=req["query"]["max_items"])

    def wire(self, entry, req, key):
        f = req["frame"]
        data_url = f"data:image/{f['encoding']};base64,{f['data']}"
        body = dict(entry.settings)
        body.update({"model": entry.provider_model_id, "stream": False, "messages": [{"role": "user", "content": [
            {"type": "text", "text": self.prompt(req, entry.coords)},
            {"type": "image_url", "image_url": {"url": data_url}}]}]})
        return (entry.base_url.rstrip("/") + "/chat/completions", {"Authorization": f"Bearer {key}"},
                json.dumps(body).encode())

    def read(self, raw):
        """(the model's text, usage), usage being tokens_in, tokens_out and cost_usd (None when the reply gives none)."""
        try:
            doc = json.loads(raw)
            choice = doc["choices"][0]
            msg = choice["message"]
            if not isinstance(doc, dict) or not isinstance(choice, dict) or not isinstance(msg, dict):
                raise TypeError
        except (ValueError, KeyError, IndexError, TypeError, RecursionError):
            raise ParseFailure("the reply is not a chat completion", raw.decode("utf-8", "replace")) from None
        if choice.get("finish_reason") == "content_filter" or msg.get("refusal"):
            raise CallFailure("unavailable", "the provider refused the request")
        content = msg.get("content")
        if isinstance(content, list):
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        if not isinstance(content, str):
            raise ParseFailure("the completion has no text", raw.decode("utf-8", "replace"))
        usage = doc.get("usage") if isinstance(doc.get("usage"), dict) else {}
        cost = usage.get("cost")
        return content, {"tokens_in": _tokens(usage, "prompt_tokens"), "tokens_out": _tokens(usage, "completion_tokens"),
                         "cost_usd": cost if is_num(cost) else None}

    @staticmethod
    def _item_list(text):
        """The list of items a vision answer means. Besides a list: {"items": [...]}, a dict whose one value is a list
        ({"objects": [...]}), one bare object, and objects separated by commas with no brackets. Anything else is a parse failure."""
        try:
            doc = _json_from_text(text)
        except ParseFailure:
            s = _FENCE.sub("", text.strip()).strip()
            try:
                doc = json.loads("[" + s + "]")
            except (ValueError, RecursionError):
                raise ParseFailure("the model's text holds no JSON", text) from None
            if not doc or not all(isinstance(o, dict) for o in doc):
                raise ParseFailure("the model's text holds no JSON", text)
            return doc
        if isinstance(doc, dict):
            if isinstance(doc.get("items"), list):
                return doc["items"]
            lists = [v for v in doc.values() if isinstance(v, list)]
            if len(doc) == 1 and len(lists) == 1:
                return lists[0]
            if "label" in doc:
                return [doc]
            raise ParseFailure("the model's JSON is not a list of items", text)
        if not isinstance(doc, list):
            raise ParseFailure("the model's JSON is not a list of items", text)
        return doc

    def parse(self, req, text, entry):
        if req["segment"] == "planning.propose":
            return {"proposal": self._proposal(req, _json_from_text(text), text)}
        doc = self._item_list(text)
        w, h = req["frame"]["width"], req["frame"]["height"]
        shape = _SHAPE[req["segment"]]
        items = []
        for it in doc[:req["query"]["max_items"]]:
            label = it.get("label").strip() if isinstance(it, dict) and isinstance(it.get("label"), str) else ""
            if not label:
                raise ParseFailure("an item has no label", text)
            conf = it.get("confidence")
            conf = conf if is_num(conf) and 0 <= conf <= 1 else None
            if shape == "point":
                x, y = _convert(it.get("point"), 2, entry.coords, w, h, text, False)
                items.append({"label": label, "x": x, "y": y, "confidence": conf})
                continue
            x0, y0, x1, y1 = _convert(it.get("box"), 4, entry.coords, w, h, text, True)
            if x0 > x1 or y0 > y1:
                raise ParseFailure("a box's corners are out of order", text)
            items.append({"label": label, "box": {"x0": x0, "y0": y0, "x1": x1, "y1": y1},
                          "confidence": conf})
        return {"items": items}

    @staticmethod
    def _proposal(req, doc, raw):
        steps = doc.get("steps") if isinstance(doc, dict) else doc
        if not isinstance(steps, list) or not 1 <= len(steps) <= req["constraints"]["max_steps"]:
            raise ParseFailure("the proposal needs 1 to max_steps steps", raw)
        out = []
        for s in steps:
            verb = s.get("verb") if isinstance(s, dict) else None
            if verb not in STEP_VERBS:
                raise ParseFailure("a step's verb is not move_to, grip_open or grip_close", raw)
            if verb != "move_to":
                out.append({"verb": verb})
                continue
            pose = s.get("pose")
            if not isinstance(pose, dict) or not all(is_num(pose.get(k)) for k in _POSE_KEYS):
                raise ParseFailure("a move_to step has no pose of x, y, z, qw, qx, qy, qz", raw)
            if abs(math.sqrt(sum(pose[k] ** 2 for k in ("qw", "qx", "qy", "qz"))) - 1) > 0.01:
                raise ParseFailure("a pose's quaternion is not a unit quaternion", raw)
            out.append({"verb": verb, "pose": {k: pose[k] for k in _POSE_KEYS}})
        return {"checked": False, "pose_frame": "base", "steps": out}


ADAPTERS = {"openai": OpenAICompatAdapter()}

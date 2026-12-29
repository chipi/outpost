"""Whether a point a model gave for a coloured kind is on that colour, in the picture the model was sent. A small vision model names a colour that is not there (a grey cube called blue); the picture
itself says so, and nothing else is read. A kind whose vocabulary row has no `hue_deg` is never checked, and every number is the profile's. Points only: a box's centre was not tried."""

import base64
import colorsys
import struct
import zlib


class Unreadable(ValueError):
    """A picture this check cannot read: not an unfiltered 8-bit RGB PNG, which is what the simulated camera's face writes (`outpost_runner.image_face.png`)."""


def rows(png: bytes) -> tuple:
    """(width, height, the raw scanlines with their filter byte) of a PNG as the image face writes it. Not a general reader: any other kind is `Unreadable`, never guessed at."""
    try:
        if png[:8] != b"\x89PNG\r\n\x1a\n":
            raise Unreadable("not a PNG")
        width, height, depth, kind, _, _, interlace = struct.unpack(">IIBBBBB", png[16:29])
        if (depth, kind, interlace) != (8, 2, 0):
            raise Unreadable(f"a PNG of depth {depth}, colour type {kind}, interlace {interlace}")
        data, at = b"", 8
        while at < len(png):
            size, name = struct.unpack(">I4s", png[at:at + 8])
            data += png[at + 8:at + 8 + size] if name == b"IDAT" else b""
            at += 12 + size
        raw = zlib.decompress(data)
    except (struct.error, zlib.error) as exc:
        raise Unreadable(str(exc)) from None
    stride = 3 * width + 1
    if len(raw) != stride * height or any(raw[y * stride] for y in range(height)):
        raise Unreadable("its scanlines are filtered or short")
    return width, height, raw


def share(picture: tuple, u: float, v: float, hues: list, window_px: int, saturation_min: float, value_min: float) -> float:
    """The part, 0 to 1, of the square of `window_px` round the pixel (cut at the picture's edge) that has one of `hues` (degrees, both ends in) and is neither too grey nor too dark to have a hue."""
    width, height, raw = picture
    half, n, on = window_px // 2, 0, 0
    for y in range(max(int(v) - half, 0), min(int(v) + half, height - 1) + 1):
        for x in range(max(int(u) - half, 0), min(int(u) + half, width - 1) + 1):
            at = y * (3 * width + 1) + 1 + 3 * x
            hue, saturation, value = colorsys.rgb_to_hsv(*(c / 255 for c in raw[at:at + 3]))
            n += 1
            on += saturation >= saturation_min and value >= value_min and any(lo <= hue * 360 <= hi for lo, hi in hues)
    return on / n if n else 0.0


def sift(items: list, frame: dict, vocabulary: dict, rule: dict | None, kind_of) -> tuple:
    """(the items to go on with, what was dropped as the answer's `dropped` rows, why nothing could be checked or None). `rule` is `config.Config.colour`; None checks nothing."""
    checked = [i for i in items if "x" in i and "hue_deg" in vocabulary.get(kind_of(i["label"], vocabulary), {})]
    if rule is None or not checked:
        return items, [], None
    try:
        if frame["encoding"] != "png":
            raise Unreadable(f"encoding {frame['encoding']}")
        picture = rows(base64.b64decode(frame["data"]))
    except Unreadable as exc:
        return items, [], str(exc)
    kept, dropped = [], {}
    for item in items:
        if item in checked and share(picture, item["x"], item["y"], vocabulary[kind_of(item["label"], vocabulary)]["hue_deg"], rule["window_px"], rule["saturation_min"], rule["value_min"]) < rule["share_min"]:
            label = f"{item['label']}: not that colour at its point"
            dropped[label] = dropped.get(label, 0) + 1
        else:
            kept.append(item)
    return kept, [{"label": k, "n": n} for k, n in dropped.items()], None

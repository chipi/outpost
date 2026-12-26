"""The oracle for a run with a simulator: it reads the image, as a perfect vision model would.

In a run (`serve.py`, behind `slow_loop_c9.sh fake`) the frame comes from the host's image face in another process and the oracle cannot be told the pose it was rendered at: the gateway's request holds
the picture and the prompt and nothing else, and the robot moves between the capture and the request. So the oracle finds each cube in the picture itself, by its colour (a cube is the only strongly
coloured thing in the scene), and names the centre of what it sees: no pose, no timing, no truth. What it names is pinned against the segmentation render by `test_blob_pins.py`; the unit rehearsal's
pose-based oracle (`oracle.py`) is the independent reference it is compared with. Standard library only.
"""

import math
import struct
import zlib

import oracle as O

MIN_PIXELS = 10         # a cube smaller than this in the picture is not named (a real model would not point at three pixels)
COSINE = 0.985          # how close a pixel's colour direction must be to a cube's
SATURATION = 0.5


def decode(png: bytes) -> tuple:
    """(width, height, rows) of the 8-bit RGB PNG the image face writes (every scanline unfiltered); ValueError for another."""
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, ihdr = 8, b"", None
    while pos < len(png):
        n, kind = struct.unpack(">I4s", png[pos:pos + 8])
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", png[pos + 8:pos + 8 + n])
        elif kind == b"IDAT":
            idat += png[pos + 8:pos + 8 + n]
        pos += 12 + n
    w, h, depth, ctype = ihdr[:4]
    if (depth, ctype) != (8, 2):
        raise ValueError("not an 8-bit RGB PNG")
    raw, stride, rows = zlib.decompress(idat), w * 3, []
    for y in range(h):
        line = raw[y * (stride + 1):(y + 1) * (stride + 1)]
        if line[0] != 0:
            raise ValueError(f"scanline {y} is filtered")
        rows.append(line[1:])
    return w, h, rows


class View:
    """A picture, and where each cube's colour is in it: `masks[id]` is the list of its pixels."""

    def __init__(self, png: bytes, objects: list):
        self.w, self.h, rows = decode(png)
        targets = {}
        for o in objects:
            c = o["colour"][:3]
            n = math.sqrt(sum(v * v for v in c))
            targets[o["id"]] = tuple(v / n for v in c)
        self.masks = {o["id"]: [] for o in objects}
        items = list(targets.items())
        for y, row in enumerate(rows):
            for x in range(self.w):
                r, g, b = row[3 * x], row[3 * x + 1], row[3 * x + 2]
                hi = max(r, g, b)
                if hi < 6 or (hi - min(r, g, b)) < SATURATION * hi:
                    continue
                n = math.sqrt(r * r + g * g + b * b)
                best = max(items, key=lambda it: (r * it[1][0] + g * it[1][1] + b * it[1][2]) / n)
                if (r * best[1][0] + g * best[1][1] + b * best[1][2]) / n >= COSINE:
                    self.masks[best[0]].append((x, y))

    def box(self, oid):
        m = self.masks[oid]
        xs, ys = [p[0] for p in m], [p[1] for p in m]
        return (min(xs), min(ys), max(xs) + 1, max(ys) + 1)


class BlobOracle(O.Oracle):
    """The pose-free oracle: `pose_of` returns the picture's `View`, `visible` is what it shows, a box is the colour's own bounding box."""

    def __init__(self, objects: list, camera_size: tuple, variant: O.Variant = None):
        cam = O.Camera(camera_size[0], camera_size[1], 1.0, 1.0, camera_size[0] / 2, camera_size[1] / 2, {}, 0.0, 0.0)
        super().__init__(cam, [], objects, self._view, variant)
        self.objects_all = objects

    def _view(self, png: bytes):
        return View(png, self.objects_all)

    def visible(self, view) -> list:
        out = []
        for o in self.objects:
            m = view.masks[o["id"]]
            if len(m) >= MIN_PIXELS:
                out.append((o, sum(p[0] for p in m) / len(m) + 0.5, sum(p[1] for p in m) / len(m) + 0.5, math.nan))
        return out

    def box_of(self, view, solid):
        return tuple(float(v) for v in view.box(solid.name)) if len(view.masks[solid.name]) >= MIN_PIXELS else None

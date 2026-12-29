"""The picture-reading stand-in names a cube and not the furniture of its colour (blob.could_be_a_cube). Drawn pictures, no simulator.
Run: cd apps/perception && uv run python tests/rehearsal/test_blob.py"""

import math
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import blob  # noqa: E402
import world  # noqa: E402
from rig import Checks  # noqa: E402

check = Checks("BLOB")
W, H = 640, 480
F = W / 2 / math.tan(math.radians(blob.HFOV_DEG) / 2)
BLUE = next(o for o in world.objects() if o["kind"] == "blue_cube")
COLOUR = tuple(round(255 * v) for v in BLUE["colour"][:3]) if max(BLUE["colour"][:3]) <= 1 else tuple(BLUE["colour"][:3])


def picture(*boxes) -> bytes:
    """A grey picture with filled rectangles (left, top, right, bottom) in the blue cube's colour."""
    rows = [bytearray(b"\x80" * (3 * W)) for _ in range(H)]
    for x0, y0, x1, y1 in boxes:
        for y in range(max(y0, 0), min(y1, H)):
            for x in range(max(x0, 0), min(x1, W)):
                rows[y][3 * x:3 * x + 3] = bytes(COLOUR)
    chunk = lambda tag, body: struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + bytes(r) for r in rows))) + chunk(b"IEND", b"")


def cube_at(away_m, x=320) -> tuple:
    """Where a cube on the floor `away_m` ahead is in the picture."""
    foot = H / 2 + F * math.tan(math.atan(world.SETTLED["z_m"] / away_m) - math.radians(world.SETTLED["pitch_deg"]))
    half = F * world.CUBE_HALF_M / away_m
    return round(x - half), round(foot - 2 * half), round(x + half), round(foot)


named = lambda *boxes: len(blob.View(picture(*boxes), world.objects()).masks[BLUE["id"]]) >= blob.MIN_PIXELS
for away in (0.3, 0.6, 1.0, 2.0, 3.0, 4.0):
    check(f"a cube {away} m away is named", named(cube_at(away)), cube_at(away))
x0, y0, x1, y1 = cube_at(1.0)
check("a cube cut by the picture's side is named", named(cube_at(1.0, x=2)))
check("a cube half hidden is named", named((x0, y0, (x0 + x1) // 2, y1)))
check("a cupboard, tall and wide, is not", not named((380, 0, 640, 300)))
check("a cupboard at the picture's side is not", not named((600, 0, 640, 180)))
check("one close by, no wider than two cubes, is not: it reaches above the camera's height", not named((300, 0, 400, 300)))
check("a low bench is not: it is many cubes wide", not named((100, y0, 500, y1)))
check("a strip of a far cupboard between two chair legs is not", not named((436, 132, 437, 145)))
check("a cube beside a cupboard of its colour is still named, at the cube", (lambda m: m and max(p[0] for p in m) < x1 + 2)(blob.View(picture((x0, y0, x1, y1), (500, 0, 640, 300)), world.objects()).masks[BLUE["id"]]))
check.done() if hasattr(check, "done") else None

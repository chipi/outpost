"""A small picture of a thing, cut out of the picture it was seen in (RFC-0066 section 11, answer 2), for a person to look at: nothing decides by it. It reads what `colour.rows` reads, the
simulated camera's PNG; a frame in another form gives none."""

import struct
import zlib

ROOM = 2.6          # how much wider than the thing the cut is: a box seen from near fills 1.6 of its width from corner to corner, and a tile shows the middle 5/8 of the height
SIDE_MAX = 96       # pixels a side at most: about 8 kB of a rendered picture. A larger cut is thinned to it
SIDE_MIN = 24       # pixels a side at least, of a thing far away


def png(width: int, height: int, rows: list) -> bytes:
    """An 8-bit RGB PNG of `rows` (3 x width bytes each)."""
    chunk = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"".join(b"\x00" + r for r in rows), 9))
            + chunk(b"IEND", b""))


def cut(picture: tuple, det: dict, fx: float) -> tuple:
    """(the PNG of a square round the detection, the thing's own width in the picture in pixels, by which one picture of it is better than another). `picture` is `colour.rows`'."""
    width, height, raw = picture
    px, wide = det["evidence"]["px"], 2.0 * det["radius"] * fx / max(det["range_m"], 0.05)
    if len(px) == 4:
        u, v, wide = (px[0] + px[2]) / 2.0, (px[1] + px[3]) / 2.0, max(px[2] - px[0], px[3] - px[1])
    else:
        u, v = px
    side = min(max(round(wide * ROOM), SIDE_MIN), width, height)
    x0, y0 = min(max(round(u - side / 2.0), 0), width - side), min(max(round(v - side / 2.0), 0), height - side)
    n = min(side, SIDE_MAX)
    at = [i * side // n for i in range(n)]
    line = lambda y: y * (3 * width + 1) + 1
    return png(n, n, [b"".join(raw[line(y0 + j) + 3 * (x0 + i):line(y0 + j) + 3 * (x0 + i) + 3] for i in at) for j in at]), round(wide)

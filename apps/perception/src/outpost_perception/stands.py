"""What stands on the floor and is small enough to be a thing, from the distance picture alone: a box for each, with no name. For a person who watches the live picture: it says that something is
there, and no model is asked. Nothing decides by it.

The distance picture is read every STEP pixels. What is not floor is put together with its neighbours while the distance goes on from one to the next; a piece that is then low, narrow, stands on the
floor and is not cut by the picture's edge is a thing. A wall, a door frame and a cupboard are too high, a sofa too wide. What is cut at its top, or on both sides, by something nearer is a piece of what
is behind that: a wall between two table legs. A thing half behind a corner is cut on one side only. A thing that touches one of them is part of it, and is not found."""

import math

from outpost_perception import convert

STEP = 4
FLOOR_M = 0.02          # lower than this is the floor and its seams
HIGH_M, WIDE_M, LEAST_M = 0.45, 0.45, 0.03      # chosen: a thing is at most this high and wide, and at least so
FOOT_M = 0.06           # its lowest point seen is at most this high: a shelf's edge stands on nothing
GAP_M = 0.05            # one surface goes on: two neighbours' distances differ by less, or by GAP of the distance
GAP = 0.03
LEAST_PX = 12           # of the points read
CUT = 0.2               # chosen: a side is cut when more than this part of it ends at something nearer
BLIND_M = 1.0           # a piece this near that ends at no distance may go on nearer than the camera measures


def boxes(values, width: int, height: int, k: dict, mount: dict) -> list:
    """[{x0, y0, x1, y1 (pixels), distance_m, at: [ahead, left] of the robot, wide_m, high_m}], the nearest first. `values`: row-major uint16 millimetres, 0 for none."""
    rot = convert._rotation(*(mount.get(f"{n}_deg", 0.0) for n in ("roll", "pitch", "yaw")))
    cols, rows = width // STEP, height // STEP
    left = [-(STEP * i + STEP // 2 + 0.5 - k["cx"]) / k["fx"] for i in range(cols)]
    far, ups = [0.0] * (cols * rows), [0.0] * (cols * rows)
    for j in range(rows):
        v = STEP * j + STEP // 2
        b = -(v + 0.5 - k["cy"]) / k["fy"]
        line = values[v * width + STEP // 2:(v + 1) * width:STEP]
        base = rot[2][0] + rot[2][2] * b
        for i, mm in enumerate(line[:cols]):
            if mm:
                z = mm / 1000.0
                up = z * (base + rot[2][1] * left[i]) + mount["z_m"]
                ups[j * cols + i] = up or 1e-6
                if up > FLOOR_M:
                    far[j * cols + i] = z
    seen, out = bytearray(cols * rows), []
    for start in range(cols * rows):
        if seen[start] or not far[start]:
            continue
        seen[start] = 1
        piece, todo = [], [start]
        while todo:
            at = todo.pop()
            piece.append(at)
            i, z = at % cols, far[at]
            gap = max(GAP_M, GAP * z)
            for n in ((at - 1) if i else -1, (at + 1) if i < cols - 1 else -1, at - cols, at + cols):
                if 0 <= n < cols * rows and not seen[n] and far[n] and abs(far[n] - z) < gap:
                    seen[n] = 1
                    todo.append(n)
        thing = _thing(piece, far, ups, left, cols, rows, width, k, rot, mount)
        if thing:
            out.append(thing)
    return sorted(out, key=lambda t: t["distance_m"])


def _thing(piece: list, far: list, ups: list, left: list, cols: int, rows: int, width: int, k: dict, rot: tuple, mount: dict) -> dict | None:
    if len(piece) < LEAST_PX:
        return None
    i0, i1 = min(p % cols for p in piece), max(p % cols for p in piece)
    j0, j1 = min(piece) // cols, max(piece) // cols
    high, foot = max(ups[p] for p in piece), min(ups[p] for p in piece)
    z, inside = sorted(far[p] for p in piece)[len(piece) // 2], set(piece)
    wide = (i1 - i0 + 1) * STEP * z / k["fx"]
    if i0 == 0 or j0 == 0 or i1 == cols - 1 or high > HIGH_M or foot > FOOT_M or not LEAST_M <= wide <= WIDE_M or high < LEAST_M:
        return None
    cut = lambda step: (lambda e: sum((far[n] and far[n] < z) or (not far[n] and not ups[n] and z < BLIND_M) for n in e) > CUT * len(e))([p + step for p in piece if p + step not in inside])
    if cut(-cols) or (cut(-1) and cut(1)):
        return None
    u, v = STEP * (i0 + i1 + 1) / 2, STEP * (j0 + j1 + 1) / 2
    a, b = -(u - k["cx"]) / k["fx"], -(v - k["cy"]) / k["fy"]
    x, y = (z * (r[0] + r[1] * a + r[2] * b) for r in rot[:2])
    return {"x0": STEP * i0, "y0": STEP * j0, "x1": STEP * (i1 + 1), "y1": STEP * (j1 + 1), "distance_m": round(math.hypot(x, y), 2),
            "at": [round(x + mount["x_m"], 3), round(y + mount["y_m"], 3)], "wide_m": round(wide, 2), "high_m": round(high, 2)}

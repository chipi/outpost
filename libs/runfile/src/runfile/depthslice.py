"""A depth picture as one planar view: for each of a few columns, the nearest surface in a band of heights above the floor, in the robot's frame (x forward, y left, metres). What a lidar would
give, narrower: the navigator matches it against the map it knows (navcore.scanmatch).

    points = depthslice.points(values, width, height, k, mount)       values: row-major uint16 millimetres, 0 for no return; k: depthcamera.intrinsics; mount: the profile's block

The depth is the z along the optical axis and the mount turns by Rz(yaw) Ry(pitch) Rx(roll), a positive pitch looking down, as in RFC-0053 3.8.1. Standard library only."""

import math

COLUMNS = 60
ROWS = 48               # rows read in a column: a surface in the band spans many more
BAND_M = (0.08, 0.30)   # above the floor and its seams, and below most table tops: what stands on the floor and what the map's walls are at that height


def points(values, width: int, height: int, k: dict, mount: dict, columns: int = COLUMNS, band: tuple = BAND_M) -> list:
    rot = _rotation(mount)
    rows = [int((i + 0.5) * height / ROWS) for i in range(ROWS)]
    out = []
    for i in range(columns):
        u = int((i + 0.5) * width / columns)
        a = -(u + 0.5 - k["cx"]) / k["fx"]
        near = None
        for v in rows:
            mm = values[v * width + u]
            if not mm:
                continue
            z = mm / 1000.0
            b = -(v + 0.5 - k["cy"]) / k["fy"]
            x, y, up = (z * (r[0] + r[1] * a + r[2] * b) for r in rot)
            if band[0] <= up + mount["z_m"] <= band[1]:
                d = math.hypot(x, y)
                if near is None or d < near[0]:
                    near = (d, x + mount["x_m"], y + mount["y_m"])
        if near is not None:
            out.append((round(near[1], 4), round(near[2], 4)))
    return out


LOW_M = (0.03, BAND_M[0])      # what lies on the floor and is too low for the band: under it a thing cannot be told from the floor by a camera whose tilt is known to half a degree


def low(values, width: int, height: int, k: dict, mount: dict, reach_m: float, columns: int = COLUMNS, band: tuple = LOW_M) -> tuple:
    """(things, clear): in each column the nearest low thing within `reach_m`, and with none how far the floor was seen with nothing on it. Every row is read: a low thing is few rows high."""
    rot = _rotation(mount)
    things, clear = [], []
    for i in range(columns):
        u = int((i + 0.5) * width / columns)
        a = -(u + 0.5 - k["cx"]) / k["fx"]
        near = far = None
        for v in range(height):
            mm = values[v * width + u]
            if not mm:
                continue
            z = mm / 1000.0
            b = -(v + 0.5 - k["cy"]) / k["fy"]
            x, y, up = (z * (r[0] + r[1] * a + r[2] * b) for r in rot)
            d, up = math.hypot(x, y), up + mount["z_m"]
            if d > reach_m or up > band[1]:
                continue
            at = (d, x + mount["x_m"], y + mount["y_m"])
            if up >= band[0]:
                near = min(near, at) if near else at
            else:
                far = max(far, at) if far else at
        if near is not None:
            things.append((round(near[1], 4), round(near[2], 4)))
        elif far is not None:
            clear.append((round(far[1], 4), round(far[2], 4)))
    return things, clear


def _rotation(mount: dict) -> tuple:
    r, p, y = (math.radians(mount.get(f"{n}_deg", 0.0)) for n in ("roll", "pitch", "yaw"))
    cr, sr, cp, sp, cy, sy = math.cos(r), math.sin(r), math.cos(p), math.sin(p), math.cos(y), math.sin(y)
    return ((cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr),
            (sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr),
            (-sp, cp * sr, cp * cr))

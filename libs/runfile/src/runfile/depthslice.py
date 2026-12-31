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


BELOW_M = 0.05                 # a surface this far under the floor is seen through a hole in it: more than a body's tilt and a view's noise make of a floor within `reach_m`
FLOOR_ROWS = 160
FLOOR_CELL_M = 0.05


def ground(values, width: int, height: int, k: dict, mount: dict, reach_m: float, columns: int = COLUMNS) -> tuple:
    """(floor, missing) within `reach_m`, each place once per FLOOR_CELL_M: where the floor was seen, and where a ray went through the floor's height and met something BELOW_M or more under
    it. A missing place is where the ray crossed the floor's height, which is inside the hole, not what it met down there. A ray that met nothing says nothing."""
    rot = _rotation(mount)
    floor, missing = {}, {}
    for i in range(columns):
        u = int((i + 0.5) * width / columns)
        a = -(u + 0.5 - k["cx"]) / k["fx"]
        for j in range(FLOOR_ROWS):
            v = int((j + 0.5) * height / FLOOR_ROWS)
            mm = values[v * width + u]
            if not mm:
                continue
            b = -(v + 0.5 - k["cy"]) / k["fy"]
            dx, dy, dz = (r[0] + r[1] * a + r[2] * b for r in rot)
            z = mm / 1000.0
            up = z * dz + mount["z_m"]
            if up >= LOW_M[0] or dz >= 0:
                continue
            if up <= -BELOW_M:
                z, into = -mount["z_m"] / dz, missing
            elif up > -LOW_M[0]:
                into = floor
            else:
                continue
            if math.hypot(z * dx, z * dy) <= reach_m:
                x, y = z * dx + mount["x_m"], z * dy + mount["y_m"]
                into.setdefault((math.floor(x / FLOOR_CELL_M), math.floor(y / FLOOR_CELL_M)), (round(x, 3), round(y, 3)))
    return list(floor.values()), list(missing.values())


def free(values, width: int, height: int, k: dict, mount: dict, far_m: float, columns: int = COLUMNS, band: tuple = BAND_M) -> list:
    """The end points, in the robot's frame, of the columns whose ray met nothing up to `far_m`: a row with no return whose ray is still inside the band at `far_m`
    (it started in the band, so it never left it: a ray that goes up over a low thing or down to a floor is no free ray), in a column with no band point. The row that
    reaches farthest along the ground gives the end. A column with a return in the band is not free, whatever its other rows say."""
    rot = _rotation(mount)
    rows = [int((i + 0.5) * height / ROWS) for i in range(ROWS)]
    out = []
    for i in range(columns):
        u = int((i + 0.5) * width / columns)
        a = -(u + 0.5 - k["cx"]) / k["fx"]
        best, hit = None, False
        for v in rows:
            b = -(v + 0.5 - k["cy"]) / k["fy"]
            dx, dy, dz = (r[0] + r[1] * a + r[2] * b for r in rot)
            mm = values[v * width + u]
            if mm:
                z = mm / 1000.0
                hit = hit or band[0] <= z * dz + mount["z_m"] <= band[1]
                continue
            norm = math.sqrt(dx * dx + dy * dy + dz * dz)
            t = far_m / norm
            if dx * dx + dy * dy > 0 and band[0] <= mount["z_m"] + dz * t <= band[1]:
                reach = math.hypot(dx, dy) * t
                if best is None or reach > best[0]:
                    best = (reach, dx * t + mount["x_m"], dy * t + mount["y_m"])
        if best is not None and not hit:
            out.append((round(best[1], 4), round(best[2], 4)))
    return out


def _rotation(mount: dict) -> tuple:
    r, p, y = (math.radians(mount.get(f"{n}_deg", 0.0)) for n in ("roll", "pitch", "yaw"))
    cr, sr, cp, sp, cy, sy = math.cos(r), math.sin(r), math.cos(p), math.sin(p), math.cos(y), math.sin(y)
    return ((cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr),
            (sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr),
            (-sp, cp * sr, cp * cr))

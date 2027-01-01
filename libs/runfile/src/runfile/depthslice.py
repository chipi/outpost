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


TILT_DEG = 3.0                 # how far a body on its wheels is taken to lean at most: twice the camera robot's 1.24 standing and the 0.5 that braking adds, 2.98, rounded up. A fit that says more is not the floor and is not used
FLAT_M = 0.01                  # what the picture's floor departs from a plane by: a seam, a rug, the depth's own steps
LEVEL_ROWS, LEVEL_POINTS, LEVEL_TRIES = 80, 30, 60


def level(values, width: int, height: int, k: dict, mount: dict, reach_m: float, columns: int = COLUMNS // 2) -> tuple:
    """The mount as it is at this picture: with the pitch and roll that make the floor it shows level. A body does not stand as its drawing says, and a degree of pitch moves the edge of a hole
    1.7 m ahead by 0.3 m (2026-12-31: a stairwell seen twice as long as it is). (that mount, None), or (None, why) when too
    little floor is seen or what was fitted is no floor.
    The floor is the plane most of the points lie on, and at least a third of them, so that a stair below an edge or a low thing does not tilt it."""
    rot, slope = _rotation(mount), math.tan(math.radians(TILT_DEG))
    seen = []
    for i in range(columns):
        u = int((i + 0.5) * width / columns)
        a = -(u + 0.5 - k["cx"]) / k["fx"]
        for j in range(LEVEL_ROWS):
            v = int((j + 0.5) * height / LEVEL_ROWS)
            mm = values[v * width + u]
            if not mm:
                continue
            z, b = mm / 1000.0, -(v + 0.5 - k["cy"]) / k["fy"]
            x, y, up = (z * (r[0] + r[1] * a + r[2] * b) for r in rot)
            d, up = math.hypot(x, y), up + mount["z_m"]
            if d <= reach_m and abs(up) <= FLAT_M + slope * d:
                seen.append((x, y, up))
    if len(seen) < LEVEL_POINTS:
        return None, "too little floor"
    half, best, lean = len(seen) // 2, 0, None
    for i in range(0, half, max(1, half // LEVEL_TRIES)):           # two points, in columns well apart, and the camera's foot make a plane: the one most points lie on is the floor
        tried = _lean([seen[i], seen[i + half]])
        if tried is not None and max(map(abs, tried)) <= slope and (n := len(_on(seen, tried))) > best:
            best, lean = n, tried
    for _ in range(2):
        on = _on(seen, lean) if lean is not None else []
        lean = _lean(on) if len(on) >= max(LEVEL_POINTS, len(seen) // 3) else None
    if lean is None:
        return None, "no plane most of it lies on"
    c, s = math.cos(math.radians(mount.get("yaw_deg", 0.0))), math.sin(math.radians(mount.get("yaw_deg", 0.0)))
    pitch, roll = math.degrees(math.atan(c * lean[0] + s * lean[1])), -math.degrees(math.atan(c * lean[1] - s * lean[0]))
    if max(abs(pitch), abs(roll)) > TILT_DEG:
        return None, f"a lean of {max(abs(pitch), abs(roll)):.1f} degrees"
    return {**mount, "pitch_deg": mount.get("pitch_deg", 0.0) + pitch, "roll_deg": mount.get("roll_deg", 0.0) + roll}, None


def _on(points: list, lean: tuple) -> list:
    return [p for p in points if abs(p[2] - lean[0] * p[0] - lean[1] * p[1]) <= FLAT_M]


def _lean(points: list) -> tuple | None:
    """(a, b) of up = a x + b y through the points, by least squares; None when they lie in one direction only. Through the place under the camera: a body that leans a degree moves its camera's
    height by a millimetre or two, and a height left open would trade against the tilt when only a strip of floor is seen."""
    xx, yy, xy = (sum(p[i] * p[j] for p in points) for i, j in ((0, 0), (1, 1), (0, 1)))
    xu, yu = (sum(p[i] * p[2] for p in points) for i in (0, 1))
    det = xx * yy - xy * xy
    if det <= (len(points) * FLAT_M) ** 2:
        return None
    return (xu * yy - yu * xy) / det, (yu * xx - xu * xy) / det


BELOW_M = 0.05                 # a surface this far under the floor is seen through a hole in it: more than a body's tilt and a view's noise make of a floor within `reach_m`
FLOOR_ROWS = 160
FLOOR_CELL_M = 0.05


CORNER_COLUMNS = 4              # how many columns back a hole's edges are read from, to follow them to its corner
CORNER_M = 1.3                  # nearer than this: farther off the rows lie too far apart on the floor to say where the far edge runs, and the robot sees the corner again from nearer


def _corner(before: tuple, end: tuple, high_m: float, strip) -> None:
    """The two edges of a hole, each from its place in `before` to its place in `end`, followed until they meet. The next column saw no hole, so it crosses no more of one than leaves a ray less than
    LOW_M under the floor: where the edges' own course says more, they turned in between, and it is followed no farther than that allows."""
    was, now, off = math.dist(*before), math.dist(*end), math.hypot(*end[0])
    unseen = LOW_M[0] * off / high_m
    shorter = max((was - now) / CORNER_COLUMNS, now - unseen)           # from one column to the next
    if now >= was or off > CORNER_M or shorter <= 0:
        return                          # it gets no shorter: what ends it is the picture's side or a thing in front
    for n in range(1, int(now / shorter) + 1):
        k = n / CORNER_COLUMNS
        strip(*(tuple(e + k * (e - b) for b, e in zip(before[j], end[j])) for j in (0, 1)))


def ground(values, width: int, height: int, k: dict, mount: dict, reach_m: float, columns: int = COLUMNS) -> tuple:
    """(floor, missing, doubt) within `reach_m`, each place once per FLOOR_CELL_M: where the floor was seen, where a ray went through the floor's height and met something BELOW_M or more under
    it, and the strip behind such a place of which nothing can be said. A missing place is where the ray crossed the floor's height, which is inside the hole, not what it met down there. A ray
    that met nothing says nothing.

    The strip: from a low camera a ray meets the far side of a hole before it is BELOW_M down, over a quarter of the way to that edge (20 cm at 0.8 m, 46 at 1.8), and under LOW_M down it looks
    like floor. So each column, read outwards, is in doubt from its last missing place to the first floor after it, that floor's own place included; to the thing that stands there; or as far as
    it reaches.

    The corner: a ray that crosses only the corner of a hole meets its side before it is BELOW_M down, so the columns there see no hole at all. Where the hole gets shorter from column to column
    and then ends, its two edges are followed to where they meet, and what lies between them is in doubt too (2027-01-01, a body 2 cm over a stairwell's corner that counted as seen floor)."""
    rot = _rotation(mount)
    floor, missing, doubt = {}, {}, {}
    spans = []                          # per column, where it crosses the hole: from its first missing place to the floor beyond; None without one

    def put(into: dict, x: float, y: float) -> None:
        if math.hypot(x, y) <= reach_m:
            into.setdefault((math.floor((x + mount["x_m"]) / FLOOR_CELL_M), math.floor((y + mount["y_m"]) / FLOOR_CELL_M)), (round(x + mount["x_m"], 3), round(y + mount["y_m"], 3)))

    def strip(a: tuple, b: tuple) -> None:
        n = max(1, math.ceil(math.dist(a, b) / (FLOOR_CELL_M / 2)))
        for i in range(1, n + 1):
            put(doubt, a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)
    for i in range(columns):
        u = int((i + 0.5) * width / columns)
        a = -(u + 0.5 - k["cx"]) / k["fx"]
        first = None
        last = edge = None              # the last missing place, while no floor was seen beyond it; then the first floor there
        for j in reversed(range(FLOOR_ROWS)):
            v = int((j + 0.5) * height / FLOOR_ROWS)
            mm = values[v * width + u]
            if not mm:
                continue
            b = -(v + 0.5 - k["cy"]) / k["fy"]
            dx, dy, dz = (r[0] + r[1] * a + r[2] * b for r in rot)
            z = mm / 1000.0
            up = z * dz + mount["z_m"]
            if up <= -BELOW_M:
                z = -mount["z_m"] / dz
                last = (z * dx, z * dy)
                first = first or last
                put(missing, *last)
            elif dz < 0 and up <= -LOW_M[0] and math.hypot(x := -mount["z_m"] / dz * dx, y := -mount["z_m"] / dz * dy) <= CORNER_M:
                first, last = first or (x, y), (x, y)           # near by, this far under the floor is a hole's side and no tilt
                put(doubt, x, y)
            elif dz >= 0 or up > -LOW_M[0]:
                at = (z * dx, z * dy)
                if last is not None:
                    strip(last, at)
                    last, edge = None, at
                if dz < 0 and up < LOW_M[0]:
                    put(doubt if edge is not None and math.dist(at, edge) < FLOOR_CELL_M / 2 else floor, *at)     # more than one ray meets the side just under the edge
        if last is not None and (far := math.hypot(*last)) < reach_m:
            strip(last, (last[0] * reach_m / far, last[1] * reach_m / far))
        spans.append((first, edge) if first and edge else None)
    for side in (spans, spans[::-1]):
        for i in range(CORNER_COLUMNS, len(side) - 1):
            if side[i + 1] is None and side[i] and side[i - CORNER_COLUMNS]:
                _corner(side[i - CORNER_COLUMNS], side[i], mount["z_m"], strip)
    return ([p for q, p in floor.items() if q not in doubt], list(missing.values()), [p for q, p in doubt.items() if q not in missing])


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

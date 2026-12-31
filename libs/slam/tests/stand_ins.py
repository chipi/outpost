"""Two mappers that prove the bars, behind the same line: one is told the truth and must pass, one only believes the wheels and
must fail. `python stand_ins.py` is the second one as a program, for the process side."""

import math
import sys

from slam.line import FREE, UNSEEN, WALL, Answer, Ask, Home, Map, Moved, Start, View, from_line, to_line

RES = 0.05


class Wheels:
    """Draws every view where the wheels say the robot is."""

    def start(self, start):
        self.pose, self.cells, self.t = (0.0, 0.0, 0.0), {}, 0

    def moved(self, m):
        self.pose, self.t = (m.x, m.y, m.yaw), m.t_ns

    def view(self, v):
        x, y, a = self.pose
        c, s = math.cos(a), math.sin(a)
        put = lambda p: (x + c * p[0] - s * p[1], y + s * p[0] + c * p[1])
        o = put(v.origin)
        for ends, wall in ((v.free, False), (v.points, True)):
            for p in map(put, ends):
                n = max(1, int(math.hypot(p[0] - o[0], p[1] - o[1]) / RES))
                for i in range(n):
                    k = (math.floor((o[0] + (p[0] - o[0]) * i / n) / RES), math.floor((o[1] + (p[1] - o[1]) * i / n) / RES))
                    self.cells[k] = self.cells.get(k, 0) - 1
                if wall:
                    k = (math.floor(p[0] / RES), math.floor(p[1] / RES))
                    self.cells[k] = self.cells.get(k, 0) + 3
        return Answer(v.t_ns, self.pose, [[0.0] * 3] * 3, "ok", 0)

    def map(self):
        xs, ys = [k[0] for k in self.cells], [k[1] for k in self.cells]
        x0, y0, w, h = min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        at = lambda i, j: self.cells.get((x0 + i, y0 + j))
        cells = "".join(UNSEEN if (n := at(i, j)) is None else WALL if n > 0 else FREE for j in range(h) for i in range(w))
        return Map(self.t, 0, RES, (x0 * RES, y0 * RES), w, h, cells)

    def home(self):
        return Home("wheels", "1", [])

    def close(self):
        pass


if __name__ == "__main__":
    mapper = Wheels()
    for text in sys.stdin:
        m = from_line(text)
        said = {Start: mapper.start, Moved: mapper.moved, View: mapper.view}.get(type(m), lambda a: getattr(mapper, a.what)())(m)
        if said is not None:
            print(to_line(said), flush=True)

"""A mapper program for the tests, behind the line (slam.line) and nothing else: it answers every view with the pose of the movement it was given (from the first movement, as a mapper's frame begins there) and a map of three cells, and writes every
line it was sent to a log, so a test sees what the process passed on. `--die-after N`: ends after N views with a word on stderr; `--hang-after N`: answers N views and then nothing; `--lost-after N`: says `lost` from the Nth view on;
`--map-every N`: the answer's map counter is the number of views divided by N.

    python standin_mapper.py LOG [--die-after N] [--hang-after N] [--lost-after N] [--map-every N]"""

import argparse
import math
import sys
import time

from slam.line import Answer, Map, from_line, to_line, Moved, Start, View, Ask


def between(a, b):
    c, s = math.cos(a[2]), math.sin(a[2])
    dx, dy = b[0] - a[0], b[1] - a[1]
    return (c * dx + s * dy, -s * dx + c * dy, math.remainder(b[2] - a[2], math.tau))


ap = argparse.ArgumentParser()
ap.add_argument("log")
ap.add_argument("--die-after", type=int)
ap.add_argument("--hang-after", type=int)
ap.add_argument("--lost-after", type=int)
ap.add_argument("--map-every", type=int, default=1000)
args = ap.parse_args()
first = pose = None
t = 0
views = 0
with open(args.log, "a", buffering=1) as log:
    for text in sys.stdin:
        log.write(text)
        m = from_line(text)
        if isinstance(m, Moved):
            first = first or (m.x, m.y, m.yaw)
            pose, t = between(first, (m.x, m.y, m.yaw)), m.t_ns
        elif isinstance(m, View):
            views += 1
            if args.die_after is not None and views > args.die_after:
                print("boom: the stand-in mapper was told to end", file=sys.stderr, flush=True)
                sys.exit(3)
            if args.hang_after is not None and views > args.hang_after:
                time.sleep(3600)
            state = "lost" if args.lost_after is not None and views >= args.lost_after else "ok"
            print(to_line(Answer(m.t_ns, pose, [[0.01, 0, 0], [0, 0.01, 0], [0, 0, 0.001]], state, views // args.map_every)), flush=True)
        elif isinstance(m, Ask) and m.what == "map":
            print(to_line(Map(t, views // args.map_every, 0.05, (-0.05, 0.0), 3, 2, "#.?" + "..#")), flush=True)

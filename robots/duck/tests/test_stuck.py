"""Stuck detection (nav/stuck.py): walking commanded, the belief getting almost nowhere."""

import sys

from navcore.stuck import MIN_SAMPLES, StuckWatch
from duck.profile import load

STUCK = load("sim").locomotion.stuck
WATCH = (STUCK.window_s, STUCK.moved_max_m)

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


def walk(watch, seconds, speed, walking=True, hz=10):
    out = None
    for i in range(int(seconds * hz) + 1):
        t = i / hz
        out = watch.update(t, walking, (speed * t, 0.0)) or out
    return out


check("walking at 0.13 m/s (0.3 asked): not stuck", walk(StuckWatch(*WATCH), 6.0, 0.13) is None)
check("a tight arc at 0.08 m/s: not stuck", walk(StuckWatch(*WATCH), 6.0, 0.08) is None)
# ch16-s1 2026-11-17 at the bar: 0.3 asked, the belief 1-2 cm a second
at_bar = walk(StuckWatch(*WATCH), 6.0, 0.015)
check("at the bar: 0.3 m/s asked, the belief 1.5 cm a second: stuck, with the evidence",
      at_bar is not None and at_bar["moved_m"] < 0.05 and at_bar["seconds"] >= 2.7, at_bar)
check("standing (not walking): never stuck", walk(StuckWatch(*WATCH), 6.0, 0.0, walking=False) is None)
w = StuckWatch(*WATCH)
for i in range(MIN_SAMPLES - 1):
    w.update(i * 0.1, True, (0.0, 0.0))
check("too few samples: no verdict", w.update(0.95, True, (0.0, 0.0)) is None)
w2 = StuckWatch(*WATCH)
walk(w2, 2.0, 0.0)
w2.update(2.1, False, (0.0, 0.0))
check("a stop clears the window: the next stretch starts fresh", len(w2.samples) == 0)


def look_between(watch):
    """ch28-s5 (R5 rules, v2): 0.4 s of walking, a 2 s step_look and glance that never reach stuck.update (run.py
    continues before it), 0.5 s of walking again: the belief 3.4 cm in a window of 2.82 s, and the leg ended "stuck"."""
    out = None
    for i in range(5):
        out = watch.update(i * 0.1, True, (0.005 * i, 0.0)) or out
    for i in range(6):
        out = watch.update(2.3 + i * 0.1, True, (0.02 + 0.002 * i, 0.0)) or out
    return out


check("a look between two walks, the gap ignored (the default): stuck, as ch28-s5 ended",
      look_between(StuckWatch(*WATCH)) is not None)
check("a look between two walks, a gap over max_gap_s breaks the window: not stuck",
      look_between(StuckWatch(*WATCH, max_gap_s=0.5)) is None)
w3 = StuckWatch(*WATCH, max_gap_s=0.5)
check("max_gap_s: a stuck walk with no gap is still stuck", walk(w3, 6.0, 0.015) is not None)



def look_in_a_goal():
    """ch27-s4 and ch26-s3 of 2026-12-30: a goal leg with a short walk, a stand of 2.2 s for a look at the floor, and a walk that is slow to start, then goes."""
    from navsim import build

    def hook(nav, n):
        if n == 6:
            sim.v = (0.0, 0.0, 0.0)
            clock.t += 2.2
        if n == 16:
            sim.speed = 1.0

    clock, sim, nav = build((1.0, 2.5, 0.0), speed=0.05, hook=hook)
    return nav.go_to((3.0, 2.5), 40)


ended = look_in_a_goal()
check("a goal leg: standing for a look is not walking without moving, and the goal is reached", ended.get("status") == "reached", ended)


def turn_in_a_squeeze(away_s):
    """ch26-s3 of 2026-12-30: a turn that starts with 0.16 m of room (tight), has 0.18 m for `away_s` (the usual turn), then 0.16 m again: one turn, not two."""
    from navsim import build

    def hook(nav, n):
        if n == 3:
            sim.x -= 0.02
        if n == 3 + round(away_s / 0.1):
            sim.x += 0.02

    wall = [(x, 2.5 + y / 100) for x in (1.16, 1.30) for y in range(-30, 31, 3)]
    clock, sim, nav = build((1.0, 2.5, 0.0), hook=hook, blocked=wall, nearest_mm=280)     # 280 mm: under the 300 an arc needs
    return nav.go_to((0.4, 2.5), 20)


for away in (0.3, 1.0):
    ended = turn_in_a_squeeze(away)
    check(f"a turn on the spot that has more room for {away} s and then less is still the same turn: the goal is reached", ended.get("status") == "reached", ended)

print("STUCK", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)

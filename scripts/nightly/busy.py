#!/usr/bin/env python3
"""What the machine did in each second of a night, so a moment when the duck's control loop ran slow can be explained afterwards (the nights of 2026-12-26, 12-30 and 2027-01-01:
44.9, 39.9 and 44.9 Hz against the floor of 45, on a machine nearly idle by its 10 minute averages). It only reads /proc. Five lost ticks are a pause of about 0.1 s.

    busy.py record FILE          one JSON line a second, until the program that started it ends
    busy.py read FILE [N]        the N seconds (10) in which a thread of the simulated robot waited longest for a processor, and what else ran

A line: `at` (wall clock), `cpu` (busy share of each processor), `waits` (the time some work waited for a processor, memory or the disk, ms: /proc/pressure), `faults` and `reclaim` (pages
read back from disk, pages taken back), `forks`, `threads` (of the programs of WATCHED: ms it ran, ms it waited for a processor though it could run, times it was put aside, the
processor it was on; `nice` tells the night's own robots, 10, from those a host service keeps up on the machine, 0), `others` (the busiest other programs, with their niceness and the unit or container they belong to)."""

import json
import os
import sys
import time
from pathlib import Path

WATCHED = ("robotd", "body_server", "tofd", "mapd", "outpost-gate", "outpost-runner", "outpost-host", "outpost-connect", "duck.nav", "navcore")
LOOK_S = 5.0        # how often new programs are looked for
OTHERS = 6
TICK_MS = 1000 / os.sysconf("SC_CLK_TCK")
PROC = Path("/proc")


def text(path) -> str:
    try:
        return Path(path).read_text(errors="replace")
    except OSError:
        return ""


def stat_of(path) -> list | None:
    """[comm, the fields after it] of a stat file: fields[11] and [12] the time used, [16] niceness, [36] the processor."""
    s = text(path)
    if ")" not in s:
        return None
    head, _, tail = s.rpartition(")")
    return [head.partition("(")[2], tail.split()]


def watched() -> dict:
    """pid -> name of the simulated robot's programs."""
    found = {}
    for p in PROC.iterdir():
        if p.name.isdigit():
            words = text(p / "cmdline").split("\0")[:4]
            # by the first word that names one: an argument after it can name another (mapd is given `robotd-duck-a-map.toml`)
            name = next((w for a in words for w in WATCHED if w in a.rpartition("/")[2]), None)
            if name:
                found[int(p.name)] = name
    return found


def belongs(pid: str) -> str:
    """The systemd unit or container of a program, from its control group."""
    parts = [x for x in text(PROC / pid / "cgroup").strip().rpartition(":")[2].split("/") if x]
    return parts[-1][:48] if parts else ""


class Recorder:
    def __init__(self):
        self.last, self.known, self.looked = {}, {}, -LOOK_S

    def step(self, key, value: float) -> float:
        """How much a counter grew since the last second; 0 the first time it is seen."""
        before, self.last[key] = self.last.get(key, value), value
        return value - before

    def line(self) -> dict:
        now = time.monotonic()
        if now - self.looked >= LOOK_S:
            self.known, self.looked = watched(), now
        out = {"at": round(time.time(), 3), "cpu": [], "waits": {}, "threads": [], "others": []}
        for row in text(PROC / "stat").splitlines():
            name, *v = row.split()
            if name.startswith("cpu") and name != "cpu":
                busy, whole = sum(map(int, v[:3])) + sum(map(int, v[5:8])), sum(map(int, v[:8]))
                b, w = self.step((name, "b"), busy), self.step((name, "w"), whole)
                out["cpu"].append(round(100 * b / w) if w else 0)
            elif name == "processes":
                out["forks"] = self.step("forks", int(v[0]))
        for what in ("cpu", "memory", "io"):
            for row in text(PROC / "pressure" / what).splitlines():
                kind, *v = row.split()
                out["waits"][f"{what}_{kind}"] = round(self.step((what, kind), int(v[-1].partition("=")[2])) / 1000, 1)
        vm = dict(r.split() for r in text(PROC / "vmstat").splitlines())
        out["faults"] = self.step("faults", int(vm.get("pgmajfault", 0)))
        out["reclaim"] = sum(self.step(k, int(vm.get(k, 0))) for k in ("pgsteal_kswapd", "pgsteal_direct"))
        for pid, name in self.known.items():
            try:
                tasks = list((PROC / str(pid) / "task").iterdir())
            except OSError:
                continue
            for t in tasks:
                sched, st = text(t / "schedstat").split(), stat_of(t / "stat")
                if len(sched) != 3 or st is None:
                    continue
                ran, waited = (self.step((t.name, i), int(sched[i])) / 1e6 for i in (0, 1))
                aside = next((int(r.split()[1]) for r in text(t / "status").splitlines() if r.startswith("nonvoluntary")), 0)
                aside = self.step((t.name, "aside"), aside)
                if ran >= 1 or waited >= 1:
                    out["threads"].append({"of": name, "name": st[0], "pid": pid, "nice": int(st[1][16]), "tid": int(t.name), "ran": round(ran, 1), "waited": round(waited, 1), "aside": aside, "on": int(st[1][36])})
        rows = []
        for p in PROC.iterdir():
            if p.name.isdigit() and int(p.name) not in self.known and (st := stat_of(p / "stat")):
                used = self.step((p.name, st[1][19]), int(st[1][11]) + int(st[1][12])) * TICK_MS
                if used > 0:
                    rows.append((used, p.name, st[0], int(st[1][16])))
        out["others"] = [{"name": c, "ran": round(u), "nice": n, "of": belongs(p)} for u, p, c, n in sorted(rows, reverse=True)[:OTHERS]]
        return out


def record(path: Path) -> int:
    parent, r, n = os.getppid(), Recorder(), 0
    r.line()
    with open(path, "a") as f:
        while os.getppid() == parent:
            time.sleep(1.0 - time.time() % 1.0)
            f.write(json.dumps(r.line(), separators=(",", ":")) + "\n")
            f.flush()
            n += 1
            if n % 600 == 0:        # the counters of programs that ended are let go
                r.last = {k: v for k, v in r.last.items() if not (isinstance(k, tuple) and str(k[0]).isdigit() and not (PROC / str(k[0])).exists())}
    return 0


def read(path: Path, n: int = 10) -> int:
    rows = [json.loads(x) for x in text(path).splitlines() if x.endswith("}")]
    if not rows:
        print(f"no second was recorded in {path}")
        return 0
    worst = lambda r: max((t["waited"] for t in r["threads"]), default=0.0)     # noqa: E731
    print(f"{len(rows)} seconds; the {min(n, len(rows))} in which a thread of the robot waited longest for a processor:")
    for r in sorted(rows, key=worst, reverse=True)[:n]:
        t = max(r["threads"], key=lambda x: x["waited"], default=None)
        who = f"{t['of']}/{t['name']} (nice {t.get('nice', '?')}) waited {t['waited']:g} ms and ran {t['ran']:g}, on processor {t['on']}" if t else "no program of the robot"
        cpu = r["cpu"] or [0]
        print(f"{time.strftime('%H:%M:%S', time.gmtime(r['at']))}Z {who}; processors {sum(cpu) // len(cpu)} % busy; read from disk {r['faults']:g}, taken back {r['reclaim']:g}; beside it "
              + ", ".join(f"{o['name']} {o['ran']} ms (nice {o['nice']}, {o['of']})" for o in r["others"][:3]))
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("record", "read"):
        sys.exit(__doc__)
    sys.exit(record(Path(sys.argv[2])) if sys.argv[1] == "record" else read(Path(sys.argv[2]), *map(int, sys.argv[3:4])))

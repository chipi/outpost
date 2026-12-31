"""The truth added to a run by the process that has it (RFC-0021 step 2): a payload writes its run without the simulator's
truth, and the runner, which reads the truth itself, writes the official run. A format 2 tick holds its truth inside it
(wire.TICK_PARTS) and a run has one writer (mcapio.Recorder's lock), so the runner does not add to the payload's run: it
follows it (mcapio.Follower, live or finished) and copies every record into a run of its own, putting into each tick the
truth sample nearest it in wall-clock time (the row's `wall_ns`, kept in the tick's raw), and writing the map <- world
epoch the payload's writer could not (adapters/duck.py writes it from the first tick with a truth; so does this).

    log = TruthLog()                     # filled by the runner's sampler: log.add(wall_ns, [x, y, yaw], z, quat, sim_time, t=run seconds)
    copy = TruthCopy(payload_run_dir, official_run_dir, key, log.nearest)
    while running: copy.pump()           # live: the Observatory follows the official run, truth about a poll late
    copy.add(copy.last_t, "event", {...})  # the runner's own records (the verdict)
    copy.add_ahead(copy.run_time(sample_t), "event", {...})   # one at the time of a truth sample, which the copy may not have reached
    copy.truth_ended(log.last_ns)        # the sampler stopped (at the verdict): a tick past it is after the truth, not a gap in it
    copy.finish("passed")

    copy.add_part(reader_recording)      # before the first pump: a reader's recording (libs/sensor) merged into the run, see add_part

A tick with no sample within `max_gap_ns` keeps no truth and is counted (`unpaired`): the Observatory draws a tick with no
truth as it does on a real robot. Once the runner says the truth ended, a tick past its last sample by more than the gap is
counted apart (`after_truth`): the navigator's last tick, written as it is closed after the verdict, is not a gap in the truth. The payload's own `end` is not copied (its writer cannot know the course's verdict);
`finish` writes the runner's. Nothing here knows a robot or a simulator: a truth is a pose by wall-clock time."""

import bisect
import json
import math
import time
import uuid
from pathlib import Path

from runfile import sensors
from runfile.behind import Behind
from runfile.mcapio import Follower, PartFollower, Recorder
from runfile.se2 import compose, inverse

MAX_GAP_NS = 100_000_000       # a sample farther than this from a tick is not that tick's truth (0.1 s: 2 cm at 0.2 m/s)
PART_LAG_S = 1.0               # with a reader's part, the payload's records are copied this long after they were written (see add_part)


TURN_GAP_NS = 400_000_000      # a robot that turns 4 rad/s turns half a turn in about twice this


class TruthLog:
    """The truth samples, (wall_ns, pose [x, y, yaw], z, quat [w, x, y, z]) in wall-clock order, looked up by nearest."""

    def __init__(self, path: Path | None = None, behind: bool = False):
        """`behind`: for a program that drives (runfile.behind): a sample is in the file after `flush` or `close`, not at once."""
        self.ns, self.samples = [], []
        self._behind = behind
        self._fh = (Behind(open(path, "a")) if behind else open(path, "a")) if path else None      # every sample also as a line of JSON: the audit trail, the offline input

    def add(self, wall_ns: int, pose, z: float | None = None, quat=None, sim_time: float | None = None, joints=None,
            touches=None, t: float | None = None) -> None:
        if self.ns and wall_ns < self.ns[-1]:
            raise ValueError(f"truth sample at {wall_ns} before the last one at {self.ns[-1]}")
        s = {"wall_ns": int(wall_ns), "pose": [round(v, 4) for v in pose[:3]],
             "z": None if z is None else round(z, 4), "quat": None if quat is None else [round(v, 6) for v in quat]}
        if t is not None:               # seconds since the runner's sampler started: the clock the evaluator and the contact source time by
            s["t"] = round(t, 3)
        if sim_time is not None:        # the simulator's own time beside the wall clock's (ADR-0020 decision 3)
            s["sim_time"] = round(sim_time, 4)
        if joints is not None:          # the body's joint positions (simhost Sample.joints): what a contact check poses the model with
            s["joints"] = [round(v, 4) for v in joints]
        if touches:                     # the simulator's own touches since the sample before (simhost Sample.touches), floors left out
            s["touches"] = list(touches)
        self.ns.append(s["wall_ns"])
        self.samples.append(s)
        if self._fh:
            self._fh.write(json.dumps(s) + "\n")
            if not self._behind:
                self._fh.flush()

    def turned(self, from_ns: int, to_ns: int) -> float | None:
        """How far the robot turned between two instants, radians, left positive, whole turns counted: None with no sample near both, or where two samples are too far apart in time
        to tell which way it went between them."""
        a, b = (min(range(len(self.ns)), key=lambda i: abs(self.ns[i] - t), default=None) for t in (from_ns, to_ns))
        if a is None or b <= a or max(abs(self.ns[a] - from_ns), abs(self.ns[b] - to_ns)) > TURN_GAP_NS:
            return None
        total = 0.0
        for i in range(a, b):
            if self.ns[i + 1] - self.ns[i] > TURN_GAP_NS:
                return None
            total += math.remainder(self.samples[i + 1]["pose"][2] - self.samples[i]["pose"][2], math.tau)
        return total

    @property
    def last_ns(self) -> int | None:
        return self.ns[-1] if self.ns else None

    @classmethod
    def load(cls, path: Path) -> "TruthLog":
        log = cls()
        for line in Path(path).read_text().splitlines():
            if line.strip():
                s = json.loads(line)
                log.add(s["wall_ns"], s["pose"], s.get("z"), s.get("quat"), s.get("sim_time"), s.get("joints"), s.get("touches"), s.get("t"))
        return log

    def nearest(self, wall_ns: int, max_gap_ns: int = MAX_GAP_NS) -> dict | None:
        i = bisect.bisect_left(self.ns, wall_ns)
        best = min((j for j in (i - 1, i) if 0 <= j < len(self.ns)), key=lambda j: abs(self.ns[j] - wall_ns), default=None)
        if best is None or abs(self.ns[best] - wall_ns) > max_gap_ns:
            return None
        return self.samples[best]

    def pose_at(self, wall_ns: int, max_gap_ns: int = MAX_GAP_NS) -> tuple | None:
        """(the pose [x, y, yaw] at `wall_ns`, "interpolated") between the samples on both sides of it when each is within the gap, else (the nearest sample's pose, "nearest"), None with none
        in the gap. The yaw goes the short way round. For a moment that is no tick of a run: a turning robot moves far between two samples."""
        i = bisect.bisect_left(self.ns, wall_ns)
        if 0 < i < len(self.ns) and self.ns[i] != wall_ns and wall_ns - self.ns[i - 1] <= max_gap_ns and self.ns[i] - wall_ns <= max_gap_ns:
            a, b = self.samples[i - 1]["pose"], self.samples[i]["pose"]
            f = (wall_ns - self.ns[i - 1]) / (self.ns[i] - self.ns[i - 1])
            turn = math.remainder(b[2] - a[2], math.tau)
            return [a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), math.remainder(a[2] + f * turn, math.tau)], "interpolated"
        near = self.nearest(wall_ns, max_gap_ns)
        return None if near is None else (near["pose"], "nearest")

    def flush(self) -> None:
        """Every sample so far is in the file: before a checker reads it."""
        if self._fh:
            self._fh.flush()

    def close(self) -> None:
        if self._fh:
            self._fh.close()


class TruthCopy:
    def __init__(self, src_dir: Path, dst_dir: Path, key: str, truth, reset_per_goal: bool = False,
                 max_gap_ns: int = MAX_GAP_NS, run: dict | None = None, part_lag_s: float = PART_LAG_S, clock=time.time_ns):
        """`truth(wall_ns, max_gap_ns)` -> a TruthLog sample or None. `reset_per_goal`: every goal starts on a reset simulator
        with its own map (an evaluation), so each segment's first tick with a truth gets its own epoch, as DuckLog does.
        `run`: fields of the official run's record that are the runner's, not the payload's (its `kind`). `part_lag_s` and `clock` are for
        add_part only: with no part nothing here reads either."""
        self.src, self.dst, self.key, self.truth = Path(src_dir), Path(dst_dir), key, truth
        self.run_fields = dict(run or {})
        self.reset_per_goal, self.max_gap_ns = reset_per_goal, max_gap_ns
        self.follower = Follower(self.src, keep_raw=True)
        self.rec = None
        self.fresh = True            # the next tick with a truth opens a map <- world epoch
        self.src_end = None          # the payload's own end record, not copied
        self.ticks = self.paired = self.unpaired = self.after_truth = 0
        self.truth_end_ns = None     # the truth's last sample once the runner said it ended (truth_ended)
        self.max_gap_seen_ns = 0
        self.max_gap_t = None          # the run time of the tick paired with the farthest sample
        self.offset = 0.0            # added to the current source's times (0 for the first source)
        self._seg_next = 0           # the official run's segments are numbered as they are written, across sources
        self._held = None            # a segment with no goal, written only if the run goes on in the same source or ends
        self._ahead = []             # the runner's records at a time the copy has not reached yet: (t, kind, payload), in time order
        self.sampler_to_run = None   # the run's time less the sampler's, from the last tick paired with a sample that has a `t` (s)
        self.sources = 1
        self.parts = []              # the readers' recordings (PartFollower), merged as sensor records: add_part
        self.part_lag_ns, self.clock = round(part_lag_s * 1e9), clock
        self._pbuf = []              # a part's records read and not yet placed: (ns, record), in the reader's time order
        self._cals = {}              # topic -> [(ns, record)]: a calibration is a state, the latest before a window is carried to its start
        self._windows = []           # one per payload source: {"start": its run's started_at_ns, "offset": the source's offset, "end": ns or None}
        self._pending = []           # the payload's records held for the lag: (wall_ns, t, kind, payload), in time order
        self._hold_base = None       # the started_at_ns of the run the payload's records now being read belong to
        self._src_last_t = 0.0       # the last time (the source's own) copied from the current source: its window's end
        self.part_stats = {"merged": 0, "outside": 0, "late": 0}
        self._part_until_ns = None   # set by `finish(part_until_ns=)`: the last window takes the part's records up to here (RFC-0053 Q29)

    @property
    def last_t(self) -> float:
        return self.rec.last_t if self.rec else 0.0

    def next_source(self, src_dir: Path) -> None:
        """Copy the next payload run into the same official run, after the one before (an evaluation: a reset simulator and
        a new payload per goal). Its times follow the last record by a second, as DuckLog leaves a second between goals;
        its segments are numbered on from the last; its first tick with a truth opens a new map <- world epoch."""
        self.pump(final=True)
        if self.rec is None:
            raise ValueError(f"{self.src}: no run copied before the next source")
        if self.parts:                   # the reader's records of this source's window are placed before the offset of the next is taken
            self._close_window()
            self._flush_ahead(self._src_last_t + self.offset + 1e-9)
            self._hold_base, self._src_last_t = None, 0.0
        # A payload's run ends with a short segment of its own, no goal in it (what it logs while it stops); in one run
        # across goals those records were the next goal's. It is dropped when a next goal follows, kept at the very end.
        self._held = None
        self.src, self.follower = Path(src_dir), Follower(Path(src_dir), keep_raw=True)
        self.offset, self.fresh = self.rec.last_t + 1.0, True
        self.sources += 1

    def truth_ended(self, last_ns: int | None) -> None:
        """The truth's source stopped: `last_ns` is its last sample's wall clock. None (it took none) changes nothing: a run with no
        truth at all has every tick unpaired."""
        self.truth_end_ns = last_ns

    def _segment(self, t: float, p: dict) -> None:
        self.rec.add(t, "segment", dict(p, index=self._seg_next))
        self._seg_next += 1
        if self.reset_per_goal:
            self.fresh = True

    def pump(self, final: bool = False) -> int:
        """Copy what the payload has written since the last call; the number of records copied. With a part, the payload's records are held
        for the lag (`final`: no more, the source is over) and the reader's file is read first."""
        n = 0
        recs = self.follower.poll()
        if self.parts:
            self._poll_parts()
            recs = self._hold(recs, final)
        for t, kind, p in recs:
            if kind == "run":
                if self.rec is None:
                    run = {**p, **self.run_fields, "official": True, "key": self.key, "uuid": str(uuid.uuid4())}
                    if self.parts:
                        run["parts"] = [*(p.get("parts") or []), *self._part_entries()]
                    self.rec = Recorder(self.dst, run)
                elif self.sources == 1:
                    raise ValueError(f"{self.src}: a second run record")
                if self.parts:
                    self._open_window(p)
                continue                 # a later source's own run record: the official run has its own
            if self.rec is None:
                raise ValueError(f"{self.src}: a {kind} record before the run record")
            if kind == "end":
                self.src_end = p
                continue
            self._src_last_t = max(self._src_last_t, t)
            t += self.offset
            if self._held is not None:   # a segment with no goal that was not the run's last: written as it came, before what was held ahead of it
                self._flush_ahead(self._held[0])
                self._segment(*self._held)
                self._held = None
            self._flush_ahead(t)
            if kind == "segment":
                p = dict(p, **{k: round(p[k] + self.offset, 6) for k in ("t_start", "t_end")
                               if isinstance(p.get(k), (int, float))})
                if p.get("outcome") is None:
                    self._held = (t, p)
                else:
                    self._segment(t, p)
                n += 1
                continue
            if kind == "tick":
                self._pair(t, p)
            self.rec.add(t, kind, p)
            n += 1
        errors = self.follower.take_errors()
        if errors:
            raise ValueError(f"{self.src}: records that are not what they say: {errors[:3]}")
        return n

    def _pair(self, t: float, p: dict) -> None:
        self.ticks += 1
        wall = (p.get("raw") or {}).get("wall_ns")
        s = self.truth(wall, self.max_gap_ns) if isinstance(wall, int) else None
        if s is None:
            if self.truth_end_ns is not None and isinstance(wall, int) and wall > self.truth_end_ns + self.max_gap_ns:
                self.after_truth += 1
            else:
                self.unpaired += 1
            return
        self.paired += 1
        if abs(s["wall_ns"] - wall) > self.max_gap_seen_ns:
            self.max_gap_seen_ns, self.max_gap_t = abs(s["wall_ns"] - wall), round(t, 3)
        if s.get("t") is not None:
            self.sampler_to_run = t - (s["t"] + (wall - s["wall_ns"]) / 1e9)
        p["truth"] = list(s["pose"])
        if s.get("z") is not None and s.get("quat") is not None:
            p["truth_3d"] = {"z": s["z"], "quat": list(s["quat"])}
        if self.fresh:
            m2w = compose(tuple(p["truth"]), inverse(tuple(p["belief"])))
            self.rec.add(t, "epoch", {"map_to_world": [round(v, 5) for v in m2w]})
            self.fresh = False

    def add(self, t: float, kind: str, payload: dict) -> None:
        """The runner's own record (an invariant, the verdict), at `t` or the run's last time if that is later."""
        self.rec.add(max(t, self.rec.last_t), kind, payload)

    def run_time(self, sampler_t: float) -> float | None:
        """The run's time of a moment on the sampler's clock (a truth sample's `t`, which the evaluator and the contact source time by): the
        two clocks start apart, by about 0.1 s in the records, and run at one rate. None before a tick has been paired with a timed sample."""
        return None if self.sampler_to_run is None else sampler_t + self.sampler_to_run

    def add_ahead(self, t: float, kind: str, payload: dict) -> None:
        """The runner's record at run time `t`, which may be later than the last record copied: it is held until the copy passes `t`, so the
        file stays in time order (a record written ahead of a tick still to be copied would make that tick go back, and the reader drops it)."""
        if t <= self.rec.last_t and not self._ahead:
            self.add(t, kind, payload)
        else:
            self._ahead.append((max(t, self._ahead[-1][0] if self._ahead else t), kind, payload))

    def _flush_ahead(self, t: float, final: bool = False) -> None:
        if not self.parts:
            while self._ahead and self._ahead[0][0] <= t:
                self.add(*self._ahead.pop(0))
            return
        while True:                      # the runner's records and the reader's, in time order, never inside a tick (each is written whole)
            part = self._part_head(t, final)
            ahead = self._ahead[0] if self._ahead and self._ahead[0][0] <= t else None
            if part is None and ahead is None:
                return
            if ahead is not None and (part is None or ahead[0] <= part[0]):
                self.add(*self._ahead.pop(0))
            else:
                self._pbuf.pop(0)
                if part[0] < self.rec.last_t - 1e-9:     # the reader's file reached us after the copy passed this time
                    self.part_stats["late"] += 1
                else:
                    self.rec.add(part[0], "sensor", part[1])
                    self.part_stats["merged"] += 1

    # The reader's recording (ADR-0022's amendment, ADR-0042 decision 9). The runner is the official run's one writer: a reader writes its own
    # file, in wall-clock time, and the copy places each of its records at its payload source's `started_at_ns + t` (the source's offset
    # added), never at the record's own ns. A record outside the windows of the payload's runs (before the first, between two, after the last)
    # is cut. The records are written whole between the payload's, so no tick holds one; none passes through `_pair`, so none gets truth.
    def add_part(self, recording: Path) -> None:
        """Merge a reader's recording (libs/sensor `outpost.recording`) into the official run: before the first pump, because the run record
        names it (`parts`). A recording is followed as it is written, with the payload's records held `part_lag_s` behind the wall clock
        so that what the reader has flushed by then is there to be placed; a record that still comes after the copy passed its time is
        counted (`late`) and not written."""
        if self.rec is not None:
            raise ValueError("a part is added before the run record is written: it is named there")
        if any(Path(recording) == p.path for p in self.parts):
            raise ValueError(f"{recording}: added twice")
        self.parts.append(PartFollower(recording))

    def _poll_parts(self) -> None:
        for pf in self.parts:
            for topic, ns, schema, metadata, data in pf.poll():
                rec = {"topic": topic, "schema": schema, "metadata": metadata, "data": data}
                self._pbuf.append((ns, rec))
                if sensors.channel(topic).stream == "calibration":
                    self._cals.setdefault(topic, []).append((ns, rec))
            errors = pf.take_errors()
            if errors:
                raise ValueError(f"{pf.path}: records that are not what they say: {errors[:3]}")
        self._pbuf.sort(key=lambda r: r[0])

    def _part_entries(self) -> list:
        """The run record's `parts`, one per recording, from its `outpost.recording` metadata (read before the run record is written)."""
        out, names = [], set()
        for pf in self.parts:
            out.append(sensors.part_entry(pf.path, pf.meta, names))
        return out

    def _hold(self, recs: list, final: bool) -> list:
        """The payload's records the copy may take now: with a part, those at least `part_lag_s` old by the wall clock (a record's wall time is
        its source's `started_at_ns + t`), or all of them when the source is over. The run record is never held."""
        out = []
        for t, kind, p in recs:
            if kind == "run" or self._hold_base is None:
                if kind == "run":
                    self._hold_base = p["started_at_ns"]
                out.append((t, kind, p))
            else:
                self._pending.append((self._hold_base + round(t * 1e9), t, kind, p))
        cutoff = math.inf if final else self.clock() - self.part_lag_ns
        while self._pending and self._pending[0][0] <= cutoff:
            out.append(self._pending.pop(0)[1:])
        return out

    def _open_window(self, run: dict) -> None:
        w = {"start": run["started_at_ns"], "offset": self.offset, "end": None}
        self._windows.append(w)
        self._src_last_t = 0.0
        for topic, cals in self._cals.items():       # the latest calibration the reader logged before this run is the run's, at its start
            before = [c for c in cals if c[0] < w["start"]]
            if before:
                self.rec.add(self.offset, "sensor", before[-1][1])
                self.part_stats["merged"] += 1
                self._pbuf = [r for r in self._pbuf if r[1] is not before[-1][1]]
                self._cals[topic] = [before[-1], *(c for c in cals if c[0] >= w["start"])]     # kept: the next window may need it

    def _close_window(self) -> None:
        w = self._windows[-1] if self._windows else None
        if w is not None and w["end"] is None:
            w["end"] = w["start"] + round(self._src_last_t * 1e9)

    def _part_head(self, limit: float, final: bool) -> tuple | None:
        """The reader's next record that may be written, as (the official run's time, record), or None. Records before the first window and
        outside a window are cut (counted); one after a closed window, before the next run's has opened, waits unless the run is over. When the
        copy is finishing with a `part_until_ns`, the last window (only) takes the records after its end up to that time (RFC-0053 Q29): a record
        a perception process writes at the recording's stop falls after the navigator's last record and is not cut."""
        while self._pbuf:
            ns = self._pbuf[0][0]
            w = next((w for w in reversed(self._windows) if w["start"] <= ns), None)
            if w is not None and w["end"] is not None and ns > w["end"] and w is self._windows[-1] and not final:
                return None
            tail = (final and w is not None and w is self._windows[-1] and w["end"] is not None and w["end"] < ns
                    and self._part_until_ns is not None and ns <= self._part_until_ns)
            if not tail and (w is None or (w["end"] is not None and ns > w["end"])):
                self._pbuf.pop(0)
                self.part_stats["outside"] += 1
                continue
            t = (ns - w["start"]) / 1e9 + w["offset"]
            return (t, self._pbuf[0][1]) if t <= limit else None
        return None

    def finish(self, verdict: str | None = None, part_until_ns: int | None = None, amend_run: dict | None = None) -> Path:
        """What the payload wrote last, then the end (the runner's verdict, else the payload's), then the run compacted. `part_until_ns`: the wall
        time the reader's recording was stopped at (RFC-0053 Q29): the last window is extended to it, so a part's record after the payload's
        last, up to then, is merged and not cut; one after it, or in a gap between two windows, is cut as before. None: no extension. `amend_run`: fields the run
        record takes at the end (mcapio.compact), what the runner learns only from the parts it merged."""
        self._part_until_ns = part_until_ns
        self.pump(final=True)
        if self.rec is None:
            raise ValueError(f"{self.src}: no run to copy")
        if self._held is not None:       # the last source's own last segment: the run's last, kept, after what was held for before it
            self._flush_ahead(self._held[0])
            self._segment(*self._held)
            self._held = None
        if self.parts:
            self._close_window()
        self._flush_ahead(math.inf, final=True)
        end = dict(self.src_end or {"verdict": "ended"})
        if verdict is not None:
            end["verdict"] = verdict
        end["truth_copy"] = self.stats()          # its integrity, in the run file as well as the result (ADR-0033)
        self.rec.add(self.rec.last_t, "end", end)
        return self.rec.close(amend_run=amend_run)

    def stats(self) -> dict:
        out = {"ticks": self.ticks, "paired": self.paired, "unpaired": self.unpaired, "after_truth": self.after_truth,
               "max_gap_ms": round(self.max_gap_seen_ns / 1e6, 1), "max_gap_t": self.max_gap_t}
        if self.parts:
            out["parts"] = dict(self.part_stats)
        return out

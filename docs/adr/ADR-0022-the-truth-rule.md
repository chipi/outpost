# ADR-0022 — The truth rule: the navigator sees only what a real robot gives it

**Status:** Accepted (2026-11-19 and 2026-11-21) by the operator, with
[RFC-0021](../rfc/RFC-0021-sim-host-and-payload.md); written as an ADR on 2026-11-30.
**Amendment proposed 2026-12-17, not accepted:** decision 3 is to read "each source program writes
its own part; the runner is the official run's one writer", decided in direction by
[ADR-0042](ADR-0042-one-sensor-viewer.md) decision 9 (2026-12-16). The text is at the end of this
file ("Proposed amendment") for the operator to accept, change or refuse; decisions 1 to 4 below
stay as they are until then. The runner's merge is built
(`libs/runner/CONTRACT.md`) but nothing hands it a reader yet.
**Amended 2026-12-08** ([ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) decision 3,
[RFC-0038](../rfc/RFC-0038-navigator-for-any-robot.md) D9): "a goal, and nothing else" in decision 1
gains a map. A navigator may be given a map a real robot could be given (a prior map from a file, a
site's saved map). In a simulator the scene may be that map, as a deliberate known-map mode, named
in the run and never taken by an exploring run. The truth stays the runner's. Not built: the map
source is RFC-0038 step 6e.
**Date:** 2026-11-30
**Scope:** architecture: every simulated run, every evaluated run, every robot.

## Context

In a simulator the truth (where the robot really is, what it touched) is known. A navigator that
reads it is not being tested, a real robot has none, and in an arena it would be cheating. Until
RFC-0021 the duck's navigator and its simulator lived in one process tree, so nothing stopped the
truth from leaking into the thing under test. The operator, 2026-11-19: "can we separate sim as
host from payload?"

## Decision

1. **Three parts and an evaluator.** A *host* runs the simulator and provides the robot's sockets, a
   reset and the truth's port. A *payload* (the navigator, ours or anyone's) receives the robot's
   sockets and a goal, and nothing else: no truth, no host paths. The *runner* is the evaluator.
2. **The truth is the runner's alone**, for three uses: evaluating, the guardrails a real robot would
   report itself (contact, fall, drop clearance), and the recording.
3. **The runner is the run's one writer.** The payload writes its own run, without truth, into a
   folder the runner owns; the runner copies every record into the official run and puts the
   nearest truth sample into each tick, plus its own evaluated events.
4. **It is checked, not trusted.** The navigator's process is checked while it runs for any
   connection to the truth's port, and the import boundaries forbid the navigator the runner and
   the host library.

## Consequences

- Any navigator can be evaluated the same way, including one that is not ours (a second payload,
  `robots/duck/payloads/straight.py`, exists to prove it).
- A real robot has no truth: its runs have no truth guardrails and no truth-based verdict, and the
  guardrails that need the truth become the robot's own to report
  ([ADR-0024](ADR-0024-who-can-stop-or-act.md)).
- A format-2 tick holds its truth inside it, so there is one writer and no side file
  ([ADR-0007](ADR-0007-run-file-format-2.md)).
- Since 2026-11-21 every path keeps the rule: a course, an exploration, and Mission Control
  ([architecture](../architecture.md#the-rule-everything-follows)).

## Alternatives considered

- **A second writer or a side file for the truth:** rejected; it needs a format change and two
  writers of one run.
- **Trusting the navigator not to read the truth:** rejected; the rule is checked per run.

## Built

Yes: `libs/simhost`, `libs/runner` (`truthcopy.py`, `guard.py`), `scripts/check_boundaries.py`.

## Inventory

RFC-0021-1, RFC-0021-2 ([the inventory](INVENTORY.md)).

## Proposed amendment (2026-12-17, VIEWER-PLATFORM-PLAN step 2): the sources of the official run

**Status: Proposed. Written by the build session for the operator; not accepted, and nothing above
is changed by it.** On acceptance the header's "Amendment proposed" block becomes "Amended", with
the date, and this section moves into the decisions.

**Why.** ADR-0042 puts a second program, the sensor reader, on the robot's side of the seam. It
writes what it sees (frames, stats, detections) in a recording of its own. Decision 3 as written
has one source, the payload's run. Without an amendment the reader's frames would be written into
the payload's run, which the payload owns, or by the reader into the official run, which would then
have two writers.

**Decision 3 reads, replacing the text above (it keeps its number):**

> **The runner is the official run's one writer; each source program writes its own part.** The
> payload writes its run, without truth, into a folder the runner owns. A sensor reader writes its
> own recording, as a file of its own, in wall-clock time, and never into the payload's folder nor
> into the official run. The runner follows each part and writes the official run: it copies the
> payload's records, puts the nearest truth sample into each of the payload's ticks, adds its own
> evaluated events, and writes the reader's records between the payload's ticks, each placed by
> the payload's clock (the source's `started_at_ns + t` plus its offset), never by the record's own
> log time. Truth is added to the payload's
> ticks only: a reader's record carries none, and a reader's file with a channel that is not a
> sensor's (a pose, a tick, a truth channel) is refused, never skipped.

**How the merge keeps the rule** (all of it in `runfile.truthcopy`, the runner's):

- **Placement.** The official run's time is not wall-clock after the first goal of a multi-goal
  run (each source is shifted by its own offset), so a reader's record is placed at its payload
  source's `started_at_ns + t` plus that source's offset, never at the record's own log time.
- **Cut at the goal's boundaries.** A record before the first source's start, between two sources,
  or after the last source's last record is dropped and counted (`outside`). A calibration, which is
  a state, is carried from before a window to its start.
- **Between ticks.** A reader's record is written whole between the payload's records and never
  inside a tick; the reader never passes the truth pairing.
- **Named in the run.** The run record's `parts` names each recording (program, device, link,
  calibration and settings checksums, rate), so a replayed frame says what produced it.
- **The reader's lag.** The reader's file is read as it grows and reaches the disk late, so with a
  reader the copy runs a second behind the wall clock (`part_lag_s`, chosen, not measured); a record
  that still comes after the copy passed its time is counted (`late`) and not written. With no
  reader nothing changes: the official run is byte for byte what it was.

**Decisions 1, 2 and 4 stand.** The payload still receives the robot's sockets and a goal and
nothing else: the reader's recording is not given to it, and it reaches the navigator by no path.
The check of decision 4 is unchanged: `truth_connections` counts connections to the truth's port,
and the import table keeps `outpost_sensor` out of the runner, the host library, Mission Control and
the navigator, and `runfile.truthcopy` out of the reader (`scripts/check_boundaries.py`).

**Consequences if accepted.** The runner's CONTRACT.md already describes the merge;
[architecture](../architecture.md), where it says the runner copies the payload's run, gains the
reader's recording. A reader's frames in an official run are as authoritative as the run's own
records, because the runner wrote them from a file the reader owns, and they are time-aligned to
the run's records by the placement rule, not by the sensor's own clock, which stays a field of each
message. **Open:** the lag (1 s) and the reader's chunk size are not measured on a real camera; the
reader's recording policy (decimation, a cap, how a goal asks for the full stream) is ADR-0042
decision 9's and is not decided here.

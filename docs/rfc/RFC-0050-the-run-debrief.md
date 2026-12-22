# RFC-0050: The run debrief: a run told in sentences, each with its evidence

**Status:** Proposed, 2026-12-22. Nothing here is built.
**Date:** 2026-12-22
**From:** the operator's P3 (2026-12-22): "P3 as first thing after all UX work is done", the page
shown as a mockup on 2026-12-21 and accepted with [UXS-003](../uxs/UXS-003-the-instrument-look.md)
section 3.
**Builds on:** [RFC-0019](RFC-0019-anomaly-telemetry.md) (anomalies and the analysis's detectors,
`apps/observatory/src/observatory/anomalies.py`), [ADR-0022](../adr/ADR-0022-the-truth-rule.md)
(truth is the evaluator's, never the navigator's),
[ADR-0034](../adr/ADR-0034-one-version-of-each-file-format.md) (a run records the checksum of
the scene it was evaluated by, `evaluator_scene`), UXS-003 (Serif on this page only, the
footer, the status ladder).

## Summary

A new Observatory page, the **debrief**, tells one finished run of any robot in about ten sentences:
a headline, **What held**, **What was weak**, **Try next run** and **Ready for**. Every number in a
sentence is underlined and opens the records it was computed from; every sentence that happened
somewhere has a pin on the map and a time that opens the run view there. A sentence whose evidence
rests on a scene file the run did not record (no checksum, or a changed one) is drawn dashed and
says so. The sentences are not written by a model: each comes from a **rule**, code with an id, a
version, its words, what it needs and where its thresholds come from, in the shape the analysis's
detectors already have.

## 1. The problem

The run view shows everything a run recorded, at one moment at a time. To learn what a run *did*,
a person scrubs the timeline and reads the lanes, the Decided tab and the analysis's findings,
and adds it up in their head. Nothing on the page says "it reached 14 of 16 places" or "its belief
drifted to 11 cm in the last 20 s", and nothing says which of those facts rest on the simulator's
truth or on a scene file that may not be the one the run ran in.

## 2. What the page shows (the mockup, 2026-12-21)

- **The headline**: one sentence, Serif, the run's outcome and its largest fact.
- **What held** and **What was weak**: a sentence each, numbers underlined, a status mark (held is
  ok, weak is warn, by the status ladder), a pin. Clicking a sentence flies the map to its pin and
  lists its evidence: each record with its time, its words and its source (`events · refused`,
  `frames · truth`), and "Open the moment in Run".
- **Try next run**: at most three suggestions, each tied to a weak sentence or a missing input.
- **Ready for**: whether this run can serve a before-and-after comparison and a map to keep; a
  "partly" names what is missing.
- **How this was written**: the records read, the rules that ran and the ones that could not, with
  why.
- The map: the scene, the truth track, the pins. The bar's page switch gains **Debrief** beside
  Run (and Watch); the mockup's **Compare** is not in this RFC.
- The footer: Real (the run, its date, its source and ticks), Derived (what the rules computed),
  Not shown (each skipped rule's input).

## 3. Proposal

### 3.1 Rules, not prose

`apps/observatory/src/observatory/debrief.py` holds the rules. A rule reads a `Run` (as the
detectors do) and, when it needs them, the truth track and the scene, and returns zero or one
**claim**. Like a detector it has:

- an `id` and a `version` (change the rule or a threshold, bump the version);
- its **words**: a template with named numbers, `"Reached {n} of the {of} places it set out for,
  walking {m} m."`, written once, in the lab's writing rules (UXS-002);
- its **needs**: `events`, `truth`, `belief`, `scene`, `scene.rooms`, `anomalies`;
- its **verdict**: `held`, `weak`, or none (a fact with no judgement goes only in the headline's
  pool);
- its **thresholds**, each with its source in a comment, as `anomalies.DEFAULTS` does
  (a comment naming the profile key, the evaluator constant or the runs it was read from).

No language model writes or rewrites a sentence. A sentence is the rule's template filled with the
run's numbers; the same run and the same rule version give the same words.

### 3.2 The claim

```json
{"rule": "belief_drift", "version": 1, "verdict": "weak",
 "words": "Belief drifted: from {a} cm to {b} cm (median) in the last 20 s, {c} cm at worst.",
 "numbers": {"a": {"v": 2.0, "ev": [0]}, "b": {"v": 8.6, "ev": [0]}, "c": {"v": 11.2, "ev": [0]}},
 "at": [-2.9, 2.2], "t": 168.3,
 "basis": "recorded",
 "evidence": [{"t": [150.0, 169.2], "words": "median 8.6 cm, max 11.2 cm at 168.3 s", "from": ["frames.belief", "frames.truth"]}],
 "try": null}
```

- `numbers` are filled into `words` by the page, each as an underlined `.num` that opens its
  evidence rows (`ev` indexes `evidence`).
- `at` is a world point or null (no pin); `t` a time or a span, or null.
- `basis` is `recorded` (only the run's own records) or `scene-unrecorded` (it uses a scene file
  the run recorded no checksum of, or one changed since: `scenefile.changed_since`, the test
  `anomalies._scene_boxes_layout` already makes). A `scene-unrecorded` claim is drawn dashed with
  its caveat word, and Ready for says "partly".
- `try` names one fixed suggestion from the rule's own list, or null.

### 3.3 The truth rule

The debrief is the evaluator's, like the analysis: it may read the truth track and the scene. It
never reaches the navigator. A run without truth (a real robot's: `truth_connections` 0) skips
every rule that needs it, and the footer's Not shown lists them ("belief against truth: no truth,
a real run").

### 3.4 Where it runs and how it is kept

- `GET /api/v1/runs/{key}/debrief` returns `{headline, held, weak, try, ready, how}`; the MCP
  server gains `run_debrief`. A live run answers 409: a debrief is of a finished run.
- The result is kept in the derived index, keyed by run, rule id and version, as the analysis's
  findings are; a new rule version recomputes only its own claims.
- The page is `web/debrief/`, on the shell's bar and footer, with the run view's plan drawing for
  the map (shared, not copied).

### 3.5 The first rules (from the mockup; each to be checked against the runs it would judge)

| Rule | Held when | Weak when | Needs |
| --- | --- | --- | --- |
| `goals_reached` | all places reached | any not reached or refused | events |
| `hazard_margin` | never inside the stop distance of a hazard | inside it | truth, scene |
| `belief_early` / `belief_drift` | median under the tolerance | over it | belief, truth |
| `found_object` | the object reached | known but unreachable for long | events |
| `refused_legs` | none | any | events |
| `rooms_entered` | every room entered (exploration) | some never entered | truth, scene.rooms |
| `stood_still` | under a share | over it | frames.cmd |
| `analysis_clean` | no finding | a finding (its severity) | anomalies |

### 3.6 Arms, drones and other kinds of robot (ADR-0031)

The operator's ask (2026-12-22): the debrief should work for robotic arms, drones and other kinds
of robot too. [ADR-0031](../adr/ADR-0031-generalise-at-three-cases.md) decides how: an
abstraction across robots is built when three cases that differ on its axis have recorded runs;
until then the code stays specific behind the seams the lab has, and a new case's code goes beside
the old. So this RFC splits the debrief in two.

**Kind-neutral from the start, because it costs nothing now** (no robot's details are in these):

- **A rule is chosen by what the run holds, never by the robot's name or kind.** Its `needs` name
  records (`events`, `truth`, `belief`, `scene.rooms`, a joint state, an altitude); a rule whose
  needs a run does not have is skipped and listed under Not shown, the way a real run skips the
  truth rules. A drone's flight log or an arm's recording then gets exactly the rules that fit.
- **The claim, its evidence, `basis`, the verdict and Try next run** say nothing about motion or
  space: an arm's "picked 9 of 10" and a duck's "reached 14 of 16" are the same claim.
- **A pin's place is in the run's own view**, `at` as the run's pose gives it (a 2D floor point
  today). The page draws pins in the view the run view chooses for that run ("Views by what a run
  holds" in the platform ledger), so a drone's pins go where its 3D view puts them.
- **`goals_reached`, `refused_legs`, `stood_still` and `analysis_clean`** read events, commands
  and findings only; they hold for any robot that records goals, refusals and commands.

**Specific until the gate opens** (ADR-0031 decision 3): the rules that judge motion in a world.
`hazard_margin` and `rooms_entered` are a ground robot's (a floor, rooms, a drop to keep away
from). The questions a debrief would ask the other kinds are below, to show the claim holds them;
they are not designed, and their rules are written from recorded runs, beside the ground rules,
not as a general framework first:

| Kind | What its debrief would ask (not designed) | Its gate |
| --- | --- | --- |
| A multirotor drone | flight time against the battery; the altitude and geofence envelope held; drift while holding position; where it landed against where it was sent; link losses | the operator's drone: one recorded flight opens the pose's axis (ADR-0031 decision 5) |
| A fixed-wing drone, a boat, an underwater robot | the same envelope questions, with their own limits (stall speed, depth) | no case recorded or planned |
| A robotic arm | tasks done of tasks set (picks, places); cycle time; joint limits and singularities come near; contacts and force over a limit; the end effector against truth | no case recorded or planned |

The platform ledger (`docs/wip/PLATFORM-ROADMAP.md`) gains a row for the debrief's rules, so a
review of a generalising change finds it.

## 4. Steps

- **D-0**: `debrief.py` with three rules on events only (`goals_reached`, `refused_legs`,
  `found_object`), the claim shape, the API route and its tests on the fixtures the analysis
  uses. No page.
- **D-1**: the truth and scene rules, `basis`, the dashed claim, the index cache.
- **D-2**: the page: Serif sentences, underlined numbers, evidence rows, pins, the page switch, the
  footer; Playwright tests at 1440 and 390 px, dark and light.
- **D-3**: Try next run and Ready for, the MCP tool.

## 5. Open questions for the operator

1. **Thresholds.** Which numbers make a sentence weak (belief tolerance, standing still, a hazard
   margin)? Proposed: each rule takes its threshold from an existing source (the profile, the
   evaluator, a detector's `DEFAULTS`) and a rule with no defensible source states the fact without
   a verdict.
2. **Which runs.** Challenge runs and scenario sets have their own pass and fail; is the debrief
   for every finished run, or for explorations and Mission Control goals first?
3. **Compare.** The mockup's bar has Compare; a before-and-after page is its own RFC (rule 5 of
   AGENTS.md already asks for the comparison). Defer?
4. **The first other kind.** The drone is the nearest (it can fly now): which drone, and can its
   flight log be recorded into the data folder? That one flight opens the pose's axis and lets
   the drone's debrief rules be written from it. An arm has no case: is one planned?

## Not covered

- A debrief of a live run, or one updated as the run grows.
- Sentences in another language than English.
- The Workshop's recordings (bench runs have no goals and no truth; no rule here applies).
- Rules for drones, arms or any kind with no recorded run (section 3.6): named, not designed.
- Whether a person reading the page trusts a template sentence as much as the lanes: not tested
  with anyone.

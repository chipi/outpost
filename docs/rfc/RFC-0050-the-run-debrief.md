# RFC-0050: The run debrief: a run told in sentences, each with its evidence

**Status:** Accepted, 2026-12-22: revised the same day after an advisor's review, and the
operator's go on section 5's answers. Built: D-0 (section 4.1), D-1 (sections 4.2 and 4.3), D-2
(section 4.4) and D-3 (section 4.5).
**Date:** 2026-12-22
**From:** the operator's P3 (2026-12-22): "P3 as first thing after all UX work is done", the page
shown as a mockup on 2026-12-21 and accepted with [UXS-003](../uxs/UXS-003-the-instrument-look.md)
section 3.
**Builds on:** [RFC-0019](RFC-0019-anomaly-telemetry.md) (anomalies and the analysis's detectors,
`apps/observatory/src/observatory/anomalies.py`), [ADR-0022](../adr/ADR-0022-the-truth-rule.md)
(truth is the evaluator's, never the navigator's),
[ADR-0034](../adr/ADR-0034-one-version-of-each-file-format.md) (a run records the checksum of
the scene it was evaluated by, `evaluator_scene`), UXS-003 (the fonts, the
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

- **The headline**: one sentence, the run's outcome and its largest fact, chosen by a rule
  (`headline`, versioned like the others: the outcome, then the weak claim with the highest
  severity, else the held claim the rule list ranks first), never written freehand.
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
  Run (and Watch); the mockup's **Compare** is not on the bar: a before-and-after page is its own
  RFC, and Ready for's "a before-and-after comparison" is the hand-off to it (the claims, keyed by
  rule id and version, can be compared).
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
- its **verdict**: `held`, `weak`, or none (a fact with no judgement);
- its **thresholds**, each a key of the **profile the run was judged by**: an official run records
  `evaluator_profile` (`{path, checksum, version}`, `outpost_runner/remote.py`), and the rule reads
  that version through `runfile.profilestore`, never a constant in `debrief.py` (AGENTS.md rule
  1). The keys exist today: `evaluator.reached_m`, `error_budget.cliff_stop_m` (the mockup's
  0.60 m), `footprint.radius_m`, the profile's `anomalies` block. A rule whose key the profile
  lacks (a belief tolerance, a share of standing still) states the fact without a verdict; a
  verdict is wanted by adding the key to the profile, with its provenance. The found anomalies
  read their robot values the same way since 2026-12-22 (`anomalies.robot_values`: the run's
  `evaluator_profile` if its checksum still matches, else the robot's profile file as it is now);
  `anomalies.DEFAULTS` held the duck's in Observatory code until then.

No language model writes or rewrites a sentence. A sentence is the rule's template filled with the
run's numbers; the same run and the same rule version give the same words.

### 3.2 The claim

```json
{"rule": "belief_drift", "version": 1, "verdict": "weak",
 "words": "Belief drifted: from {a} cm to {b} cm (median) in the last 20 s, {c} cm at worst.",
 "numbers": {"a": {"v": 2.0, "ev": [0]}, "b": {"v": 8.6, "ev": [0]}, "c": {"v": 11.2, "ev": [0]}},
 "at": {"frame": "world", "p": [-2.9, 2.2]}, "t": 168.3,
 "basis": "recorded",
 "evidence": [{"t": [150.0, 169.2], "words": "median 8.6 cm, max 11.2 cm at 168.3 s", "from": ["frames.belief", "frames.truth"]}],
 "thresholds": {"belief_tolerance_m": {"v": 0.05, "profile": "sha256:..."}},
 "try": null}
```

- `numbers` are filled into `words` by the page, each as an underlined `.num` that opens its
  evidence rows (`ev` indexes `evidence`).
- `at` is a place in a named frame, `{frame, p}`, with as many coordinates as the run's pose has
  (two for a robot on a floor, three for a drone), or null (no pin); `t` a time or a span, or null.
- `evidence[].from` is a list of record names; the page writes them ("frames · truth").
- `thresholds` names each threshold the verdict used, its value and the checksum of the profile it
  came from; the cache key holds that checksum, since the same rule version with another profile
  can give other words.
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
| A multirotor drone | flight time against the battery; the altitude and geofence envelope held; drift while holding position; where it landed against where it was sent; link losses | the operator's DJI Mini 4 Pro: one recorded flight opens the pose's axis (ADR-0031 decision 5); section 3.7 |
| A fixed-wing drone, a boat, an underwater robot | the same envelope questions, with their own limits (stall speed, depth) | no case recorded or planned |
| A robotic arm | tasks done of tasks set (picks, places); cycle time; joint limits and singularities come near; contacts and force over a limit; the end effector against truth | no case recorded or planned |

The platform ledger (`docs/wip/PLATFORM-ROADMAP.md`) gains a row for the debrief's rules, so a
review of a generalising change finds it.

### 3.7 The first drone: the operator's DJI Mini 4 Pro (not verified; to check before its importer)

The advisor's account of what the drone can give, from memory, not checked against DJI's pages
today:

- **Its records.** The DJI Fly app's flight records (`.txt`) are encrypted from format 13 on;
  decoding needs a DJI developer key (DJI's FlightRecordParsingLib or `dji-log-parser` with a key;
  Airdata decodes on its servers). The video's caption track (SRT, "video captions" on) has time,
  latitude, longitude, relative altitude and the camera's settings with no key, at a lower rate:
  the cheapest first case. The Mobile SDK v5 may list the Mini 4 Pro (Android, an app key, the
  RC-N2 controller); to check at developer.dji.com before any plan rests on it.
- **The first case.** Time, latitude, longitude and altitude, a pose in a local east-north-up
  frame with its origin at the home point (the raw latitude and longitude kept beside it),
  velocity, attitude, the gimbal, battery percent and voltage, satellites, the link's quality, the
  flight mode, the sticks, the app's warnings as events. A six-degree-of-freedom pose.
- **Truth.** None: GPS is the drone's own estimate. The run is `real`, `truth_connections` 0, and
  every truth rule skips. An outside reference (a measured landing mark) is a later case.
- **Its first rules**, from telemetry and events only: `flight_envelope` (the highest altitude and
  the farthest distance against the limits set in the app, which are the drone's profile values),
  `landed_near_home`, `battery_budget` (percent per minute, percent at landing), `link_and_gps`
  (link losses, satellite dips).

The order is the ledger's: an importer for its flight log ("Recordings in"), one flight into the
data folder, then these rules from that recording. Nothing of the drone is built before D-0.

## 4. Steps

- **D-0** (built 2026-12-22): `debrief.py` with three rules on events only (`goals_reached`,
  `refused_legs`, `found_object`) and `headline`, the claim shape, the API route
  (`GET .../debrief`), and `tests/test_debrief.py` on the duck's fixture slices
  (`tests/fixtures/anomalies`) and two NXT challenge runs in MuJoCo, kept whole
  (`tests/fixtures/debrief`). No page. What it built differently from this list is in
  section 4.1.
- **D-1**: the truth and scene rules, `basis`, the dashed claim, the index cache.
- **D-2**: the page: the sentences, underlined numbers, evidence rows, pins, the page switch
  (Run, Debrief, Watch; no Compare), the footer; Playwright tests at 1440 and 390 px, dark and
  light.
- **D-3**: Try next run and Ready for, the MCP tool.

### 4.1 D-0 as built

- **No threshold is read yet.** None of the three rules judges against a number: a place is
  reached or not by the navigator's own word, a refusal is a refusal. So every claim's
  `thresholds` is `{}`, and `how.judged_by` names the profile the run was judged by (its
  `evaluator_profile` as recorded, or null). Reading a threshold from that profile through
  `runfile.profilestore` comes with the first rule that has one (D-1's `hazard_margin`,
  `error_budget.cliff_stop_m`), and the open question of section 5 is answered then.
- **A place** is an explorer's leg when the run has legs, else each walk the navigator makes:
  from the first event naming a goal (`clearance`, `plan`, `plan_kept`, `held_off`) to its last
  word (`reached`, `refused`, `stalled`; a refusal that names no goal, "no room to turn", ends
  the walk it was on). A walk is one place however its goal moves: the duck's goal moves a few
  centimetres as its map is corrected. A place with no word by the end says how the run ended.
  A refusal's reason is its `why`, else its decision's reason: the navigator's "no path on the
  map" is kept only there.
- **Checked against the evaluator** (2026-12-22): on the 940 runs of the data folder with an
  outcome (574 duck, 186 EV3, 180 NXT challenge runs), `goals_reached` is held on all 891 passes
  and weak on all 49 failures. A first definition (goals within 0.01 m are one place) was weak
  on 177 of the duck's passes, its moving goal split into two places; that is why a place is a
  walk. On the failures, the place's row gives the evaluator's own reason on 25 (no path, no
  room to turn, 15 s without getting closer); on 24 the run was stopped by its guardrail (the
  state stream went stale) and the row says so; on 4 the evaluator says "stuck", which the
  navigator recorded as no word on the walk. The check reads `goals_reached` only.
- **`found_object` has no "unreachable for long".** No profile key says how long is too long,
  so (section 5, answer 1) the claim states the time the object was first known and the tries,
  and is weak only when the run never stood at it. "Never saw" names no object: a `not_found`
  record has none (the event's own name takes the `kind` field), so its row keeps the
  navigator's reason ("no fridge: never seen").
- **Several objects** (`found_object` 2, 2026-12-30): a search for more than one says what it found,
  "Found {n} boxes: yellow, blue and red."; two of a kind within 0.3 m are one thing listed twice.
  That claim is the headline unless an evaluator judged the run, since the run's `not_found` only
  says that one of them is missing. Which one is missing is not in the run: the page asks Mission
  Control's goal run for it (`GET /goal-runs?run=`) and says so.
- **The headline** (`HEADLINE_VERSION` 2): the evaluator's outcome ("The evaluator failed it.")
  or, with none, how the run ended ("It ended: timeout."), then the weak claim the rule list
  ranks first, else the held one. The list ranks `found_object`, then `goals_reached`, then
  `refused_legs`; it carries the chosen claim's numbers and evidence and names it in `from`.
- **Words** today: "Reached {n} of the {of} places it set out for; {m} not reached.",
  "Reached all {of} places it set out for.", "Reached the one place it set out for.", "Did not
  reach the one place it set out for.", "Refused one leg.", "Refused {n} legs, all for one
  reason.", "Refused {n} legs, for {r} reasons.", "No leg was refused.", "Stood at the fridge
  at {t} s, on try {k}; it was known from {k0} s.", "Knew where the fridge was from {k0} s, but
  never stood at it: {k} tries.", "Never saw the object it looked for." (the object's own kind
  stands where "fridge" is). The mockup's "walking {m} m" needs the frames: D-1.
- **Not cached**: the route reads the whole run on each request; D-1 keeps it (section 4.3).

### 4.2 D-1, the profile a run was judged by (built 2026-12-22)

The operator's choice (2026-12-22), for section 5's open question: the run keeps a copy. The
Observatory's container mounts the data folder and the repository's `robots/` only, not the
installation's profile store, and a copy also serves a run read on another machine and the two
sides of a before-and-after comparison.

- The referee writes `evaluator_profile_copy` `{checksum, variant, profile}` (the profile as
  saved, `runfile.profilestore.copy_of`) into every official run, beside `evaluator_profile`: the
  goal runs (`GoalWatch`) and the batch courses (`remote.py`). The navigator is never given it.
  Run format 2, additive; the store keeps it, and the run route leaves it out of its answer.
- `anomalies.judged_profile(run, robots)` reads it, merged for its variant, in order: the copy
  when its checksum is the recorded one; else the recorded file with that checksum; else the
  robot's file as it is now, `exact` only when its checksum is still the recorded one. The found
  anomalies' robot values read through it; a debrief rule with a threshold gives a verdict only
  when `exact`, and states the fact otherwise.
- Runs from before 2026-12-22 have no copy: their thresholds are exact only while the
  repository's profile still has the checksum they recorded.

### 4.3 D-1, the rules on truth and the scene (built 2026-12-23)

- **`hazard_margin`**: the true position's closest approach to the scene's drops. Weak inside the
  judging profile's `error_budget.drop_lethal_m`, the ring the robot's own planner treats as
  lethal around a drop. The operator's choice (2026-12-23), over `cliff_stop_m` (the mockup's
  0.60 m): over the 73 duck apartment runs with truth, 18 came inside 0.35 m of the stairs and
  43 inside 0.60 m, many passing sideways as the navigator allows. A verdict only from an exact
  profile; otherwise the distance is a fact. Only the duck's profile has the key.
- **`rooms_entered`**: in an exploration, which of the scene's rooms the truth entered, with no
  threshold (inside the room's rectangle or not). A run to a place is not judged by rooms.
- **`analysis_clean`**: the found anomalies' own answer: held when nothing was found, and it says
  how many of the detectors could run ("found nothing, but only 3 of its 6 detectors could
  run").
- **`belief_drift`** and **`stood_still`**: facts (section 5, answer 1: no profile key gives
  them a verdict). `belief_drift` 2 leads with the worst: "It knew where it was to within {c} cm".
  The belief's median distance from the truth over the first and last 20 s and
  at worst; the share of the run with no speed and no turn commanded.
- **Facts**: a claim with no verdict goes in the answer's `facts`, never in held or weak, and is
  never the headline's pick.
- **`basis`**: the route reads the data folder's scene file; a claim from it is
  `scene-unrecorded` unless the run recorded that file's checksum and it is unchanged
  (`scenefile.changed_since`). The data folder's explorations record none, so their scene claims
  are dashed.
- **Kept**: in memory, the last 32 runs asked, as the found anomalies are, keyed by the run's
  files, its scene file, the judging profile's file and every rule's and detector's version.
  Section 3.4 says "in the derived index, as the analysis's findings are": the findings are kept in
  memory, not in the index, so the debrief is too. A new rule version recomputes the whole
  debrief, not only its own claims.
- **Not built**: the mockup's "walking {m} m" (no rule reads the gait yet); a threshold for
  belief drift or standing still (none in any profile); the drawing of a dashed claim (D-2's page).

### 4.4 D-2, the page (built 2026-12-23)

- **Where**: `/debrief/<robot>/<scene>/<run>` (`web/debrief/`), over `GET .../debrief`, which gains
  `track`: the truth's path, thinned to 800 points, for the map. The page writes no sentence of
  its own: the headline and every claim are the API's, its numbers filled in.
- **The sentences**: What held, What was weak, then "Measured, with no verdict" (the `facts`), in
  IBM Plex Sans (Serif until 2026-12-27, UXS-003); each number underlined in Mono
  (dashed for a `scene-unrecorded` claim, which
  also says "scene file not recorded with the run"); a status mark by the ladder (held ok, weak a
  warning, a fact neutral) with its word under the sentence. No label over the headline and no
  coloured left border on a sentence, though Recce's mockup has both (the design skill's bans).
- **The map**: the run view's top view (`three/views.js`, `three/build.js`, shared): the scene,
  the truth's track and numbered pins. Picking a sentence or a pin centres the map on it; claims at
  one place share one pin that names them all (the NXT's goal not reached and its refusal there).
- **The evidence**: the picked claim's records (time, words, source) and "Open the moment in Run"
  at its time; "How this was written": the records read, the rules that ran with their versions,
  those not applied and why, any that failed, the profile the run was judged by.
- **The bar and the footer**: Scenes / the scene / the run; the switch Run, Debrief, Watch (the
  run view's and the watch page's switch have Debrief too, hidden while the run is live); the
  footer's Real, Derived, Not shown.
- **Tests**: `tests/test_debrief_pages.py` (221 checks) at 1440 and 390 px, dark and light, on
  the duck's explore9 fixture and an NXT challenge run, with a live run's page.
- **Built after (2026-12-23)**: the map's belief track under the truth's (`belief_track`, in
  the world frame, thinned as the truth's; the caption names both lines), and the Commands button
  with Ctrl/Cmd+K (`web/debrief/verbs.js`): a verb per sentence, the next and previous weak
  sentence, open the picked moment in Run, open the run in Run or Watch, fit the map, the theme,
  copy the debrief as JSON. Nothing of D-2 is left unbuilt.

### 4.5 D-3, Try next run, Ready for and the MCP tool (built 2026-12-23)

- **Try next run** (`try`): at most three `{id, words, for}`, never freehand. Each weak claim's
  rule has its own fixed words (`debrief._try_for`), in the rule list's rank; then the inputs the
  run went without (`for: "input"`): no profile recorded, a profile that has changed since (only
  when the debrief looked it up), a scene file not recorded. Each weak claim also carries its own
  suggestion as `try`.
- **Ready for** (`ready`): `{version, comparison, map}`, each `{state: yes|partly|no, missing}`. A
  comparison needs goals (without them: no), then the truth, the profile it was judged by, that
  profile unchanged and the scene recorded (any missing: partly). A map to keep needs the
  navigator's map (without it: no), then the truth and the scene recorded. Ready for says whether
  the run can serve a comparison; the comparison itself is its own RFC.
- **Versions**: `TRY_VERSION` names the lists, in `how.try_version` and in the debrief cache's
  key.
- **The page**: "Try next run" under the sentences, each with the claim it is for (a click picks
  it); "Ready for" with a status badge (ready ok, partly a warning, not ready neutral) and what is
  missing.
- **The MCP tool**: `run_debrief(robot, scene, run)`, the same answer as the page's
  (`GET .../debrief`, added to the MCP server's read-only route list).
- **Tests**: `test_debrief.py` (70 checks) and `test_debrief_pages.py` (245), `test_mcp.py`.

## 5. The open questions, answered (the operator, 2026-12-22)

The operator asked an advisor to review this RFC and advise on its questions. The operator's go on
the four proposed answers, 2026-12-22: yes.

1. **Thresholds.** From the profile the run was judged by, by its recorded checksum (section
   3.1); a rule with no profile key states the fact without a verdict. Why: AGENTS.md rule 1, and
   a before-and-after comparison must know which profile judged each side.
2. **Which runs.** Every finished run with goals: explorations, goal runs and challenges (a
   challenge's own verdict is its headline); bench runs out. Why: one path, the core model's.
3. **Compare.** Its own RFC; off the bar (section 2).
4. **The first other kind.** The DJI Mini 4 Pro (section 3.7); no arm is planned.

The question this left open, whether the Observatory's container can read the installation's
profile store: it cannot, and the operator chose a copy kept with the run (section 4.2).

## Not covered

- A debrief of a live run, or one updated as the run grows.
- Sentences in another language than English.
- The Workshop's recordings (bench runs have no goals and no truth; no rule here applies).
- Rules for drones, arms or any kind with no recorded run (section 3.6): named, not designed.
- The DJI facts of section 3.7: from the advisor's memory, not checked against DJI's pages.
- Whether a person reading the page trusts a template sentence as much as the lanes: not tested
  with anyone.

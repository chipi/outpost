# RFC-0058: Go to an object the robot has only seen: `go_to_object` by perception

**Status:** Accepted by the operator, 2026-12-26, with every recommendation of section 12.
**Built:** steps a1 to a5 with the referee's `goal_check` (2026-12-27); a7's one live goal is run
(section 4). **Date:** 2026-12-26
**From:** [RFC-0053](RFC-0053-the-model-gateway-runner-and-host-side.md) Revision 1, step a0, which
asks for this design before anything else of stage (a). **Builds on:** RFC-0053,
[RFC-0038](RFC-0038-navigator-for-any-robot.md), [RFC-0016](RFC-0016-objects-and-semantic-map.md),
[ADR-0022](../adr/ADR-0022-the-truth-rule.md) (the truth rule). **Amends:**
[RFC-0040](RFC-0040-locations-and-prior-maps.md) section 3.3: a goal that names `via: "perception"`
may take a given map (D1). The rule stands for every other goal.

RFC-0053's Revision 1 (section 3.5, stage (a), step a0) asks for this design "written before
anything else of stage (a) and decided by the operator", who accepted it on 2026-12-26. It fixes
what the RFC leaves open: how a LEGO robot with no live map goes to an object that only a model has
seen. The interfaces stage (a) already fixes (the perception seam 3.2, the launch argument 3.4, a
detection's fields and placement 3.8, the goal-kind gate 3.10) are not redesigned here; this
document cites them.

How to read it. **Built** means the code is on `origin/main` at the commit this was written from
(b1166eb6), cited by file and line. **Built on a branch** meant done but not landed at that commit;
those commits are on main since ea1df663. **Proposed** means decided here and not built.
**Answered** means an answer of the operator's in RFC-0053 section 9 (Q30 to Q44, all answered on
2026-12-25). Line numbers are of b1166eb6; the c9 sections cited are `docs/wip/SLOW-LOOP-C9.md`
sections 7, 7a and 8.

## 1. What exists today (built)

### 1.1 The goal kind

- `go_to_object` is one of five goal kinds, `libs/missions/src/missions/goals.py:11` and
  `libs/runfile/src/runfile/navcontract.py:29`. Its params are exactly one of `kind`, `id`, `label`
  and an optional `area` (`libs/missions/src/missions/goals.py:53-56`); its defaults are "within
  0.35 m, facing within 45 degrees, within 300 s" (`goals.py:20`).
- The navigator does the work. `GoalRun._do_go_to_object`
  (`libs/navcore/src/navcore/server.py:522`) resolves the name against the semantic map (`kind_of`,
  `semantic_map.py:155`) or a seed's ids, and answers `not_found` for a name it does not know
  (`server.py:532`). Otherwise it runs the explorer with `find` set (`server.py:533-535`).
- The explorer's loop asks the semantic map for a **confirmed** object of that name
  (`SemanticMap.find`, `libs/worldmodel/src/worldmodel/semantic_map.py:261`; confirmed means
  `CONFIRM_N` = 3 sightings, `semantic_map.py:18`, `:78`) and, when it has one, goes and stands in
  front of it (`explorer.py:238-244`, `Explorer.go_to_object` at `:103`: `approaches`,
  `semantic_map.py:331`, on cells the cost map does not block, then `nav.go_to`, then a turn to
  face it). When it has none it explores frontiers of the live map (`explorer.py:252-271`).
- The result is `reached` with the object (id, kind, x, y, in the site frame) and the stand pose,
  or `failed`, or `not_found` with "nothing left to explore" or "the budget is spent"
  (`server.py:536-550`).

So today the object-to-pose resolution is the navigator's, from its own semantic map, built from
detections that a camera client feeds it (`Navigator.enable_objects`, `navigator.py:1790`). That is
the design stage (a) keeps (RFC-0053 3.8.3: "the navigator places it with its own pose estimate").

### 1.2 Why the generic LEGO navigator cannot take it today

Five separate refusals, each by design for a robot with no live map:

| Where | What it does | Cite |
| --- | --- | --- |
| the robot's profile | `capabilities.navigator.goal_kinds` is `["point"]`, and `recognisers` is `[]` | `robots/ev3-base-oak/profile.json:343-346`, `:418-421` (the sim variant) |
| Mission Control's gate | refuses a kind the navigator does not list | `apps/mission-control/src/mission_control/goals.py:33` |
| Mission Control's gate | refuses `go_to_object` on a `scene` or `prior` map: "needs a map that grows while the robot moves" | `goals.py:36-38` |
| the navigator API | refuses `go_to_object` with a prior map (`LIVE_MAP_KINDS`), and with no camera link (`no_camera`) | `libs/navcore/src/navcore/server.py:117`, `:733`; `libs/runfile/src/runfile/navcontract.py:36` |
| the referee | refuses `map_mode: scene` for `go_to_object`: "discovery goals are scored on what the robot finds, which a known map makes trivial" | `libs/runner/src/outpost_runner/scenemode.py:7-8`, `:52` |
| the generic payload | its goal kinds are `("point",)`; it refuses `--camera` | `libs/navcore/src/navcore/generic_payload.py:28`, `:96-100` |
| the navigator | `enable_objects` raises for a robot whose plugins give no object limits or landmark numbers | `libs/navcore/src/navcore/navigator.py:1798-1799` |

The reason behind most of them: the LEGO robots' localisation is dead reckoning and draws no map,
so their navigator plans on a map it is given (`generic_payload.py:8-10`, `:28`) and has no
frontiers to explore. RFC-0040 3.3 decided "no prior plus live map in v1"
(`docs/rfc/RFC-0040-locations-and-prior-maps.md`, sections 3.3 and 9).

### 1.3 What stage (c) built, and what the live runs measured

Built on `origin/main` (the perception process, `apps/perception/src/outpost_perception/`, and the
referee's after-the-run check, `libs/runner/src/outpost_runner/perceptioncheck.py`):

- a detection is the semantic map's own `Detection` (`semantic_map.py:33-50`) in the robot's frame
  at the capture, with `evidence {frame_id, answer_seq, captured_at_ns, request_sha256, px, scored,
  ranged_by}` (`convert.py:109`); `ranged_by` is `depth` or `ground_plane` (`convert.py:94`,
  `:101`); the depth at a pixel is the median of the non-zero values of a 5x5 window
  (`convert.py:15`, `:54`);
- the check pairs a detection with a scene object **of its own kind** (`perceptioncheck.py:126`).

Measured on 2026-12-26 (`SLOW-LOOP-C9.md` sections 7 and 7a; one goal each, the model `robot-er2`):

| Fact | Value | Where it matters here |
| --- | --- | --- |
| camera | 640x480, hfov 69 degrees, pitch 15 degrees, depth band 0.8 to 4.0 m | `robots/ev3-base-oak/profile.json:100-109`; range limits, section 6 |
| a model call | 1.6 to 3.2 s; the profile's period is 3 s, `max_answer_age_s` 8 s | staleness, section 5 |
| robot speed | `cruise_mps` 0.497, `yaw_max_rad_s` 4.2, both `assumed` | `profile.json:23-24`; staleness |
| footprint | circle, radius 0.11 m, lethal ring 0.15 m, inflated ring 0.31 m | `profile.json:11-17`; the stand point |
| in-band cubes | green at 2.22 m ranged by depth at 2.25 m; the grey box 2.19 m by depth | 7a item 2 |
| red at 0.78 m | zero depth (under 0.8 m), ground plane, placed 0.09 m from the cube | c9 section 7 table |
| blue at 4.22 m | zero depth (over 4.0 m), ground plane, **placed 2 m short** | c9 section 7 table, 7a item 2 |
| the grey box | the model called a box-shaped furniture piece a cube | c9 section 7 |
| the model's recall | 3 of 3 cubes in view found in one frame; `[]` three times when none was in view | c9 section 7 |
| first frame | captured before the truth log's first sample, so unplaced; **fixed on a branch** by the referee's two reads of the standing robot (`NavRunner._stood`, built on branch, landing with this stream) | c9 7a item 1 |

## 2. What the goal kind is, and who resolves the object to a pose

**Proposed: the kind is `go_to_object`, unchanged, with one new optional param.** Q41 (answered, A)
chose a goal parameter over a new kind. This design names it `via: "perception"`. It is the one key
beyond `kind`, `id`, `label` and `area` that `_params` must accept
(`libs/missions/src/missions/goals.py:55-56` refuses any other key today). A goal without `via`
keeps every rule it has today, so a duck or a seeded site is untouched.

Who resolves the name to a place, layer by layer:

1. **Mission Control** resolves nothing about the object. It checks the gate (3.10 of the RFC): the
   robot must have a recogniser with `interface: "perception"` that lists the goal's kind. It hands
   the params on.
2. **The navigator resolves the object**, from what it was given (section 3), in three steps: the
   name to a catalogue kind (`SemanticMap.kind_of`); the kind to a tracked object that the model's
   answers have confirmed; the object's pose in the map frame (the tracked `x`, `y`) to a stand
   point on its map (`approaches`, then `go_to`).
3. **The perception process resolves nothing to a world pose.** It gives robot-frame detections
   with a capture time (RFC-0053 3.8.1).
4. **The referee never resolves anything for the navigator.** It resolves the same name to the
   truth object afterwards, to judge (section 9), and the navigator is given nothing of it
   (ADR-0022, rule 2 of `AGENTS.md`).

## 3. What the navigator is given

Only what a real robot with this stack has. **Given** (all proposed except where marked):

- the goal: kind, params (`via`, and `kind` or `label` or `id`), `done_when`, a budget
  (`goal.start`, built);
- the robot's profile for `sim` or `real` (rule 1): the vocabulary and its nominal sizes, the
  camera's mount, field and range, the period, the cap, `assoc_m` (`profile.json:377-415`, built),
  plus what step a5 adds: the object limits `enable_objects` needs (`navigator.py:1798-1799`);
- the prior wall map the referee converts from the scene as it does for a `point` goal
  (`scenemode.hand_over`, built: `scenemode.py:84`), and the `start_pose` on it (built, contract
  1.10 and 1.11). The scene's `objects` are **not** in that map: `scenemap.py` does not mention
  them (a search for "object" in `libs/runfile/src/runfile/scenemap.py` finds nothing);
- one socket, `--perception` (RFC-0053 3.4), serving `perception.detect` (3.2).
  Built (a1, a2), and `navcore.perception` reads it (a3), though no goal opens it yet (a5). After a
  goal ends the socket answers `starting` again, so the next goal is never given the last one's
  answer.

**Not given**, and kept by the checks that exist: the truth pose, the host file, the installation,
the scene file (`FORBIDDEN_MODULES`, `scripts/check_boundaries.py`; `truth_connections`, built),
the image socket (the unknown-method test of RFC-0053 3.4, a1), the scene's object list and any
object pose, and the kind of the answer's frame pixels beyond the detection. The navigator's only
source of an object's label and place is the model's answer converted by the profile's camera
(RFC-0053 3.8.5, rule 2, with its tests).

## 4. The behaviour: look, confirm, approach, arrive

**Proposed, on a known wall map.** Option A of decision D1 (section 12); the live map is the
alternative.

1. **Start.** The goal arrives with `via: "perception"` and a prior map. The navigator refuses
   unless it has the perception link (a1) and the map (existing `map_refusal`, `server.py:95`),
   then takes the target as a kind: the label through the catalogue (`kind_of`), the kind as given.
   An unknown name is `not_found`, as `server.py:532` does today.
2. **Look.** Turn in place in steps of about the hfov (69 degrees, `profile.json:100`: six steps
   for a full turn), holding each heading for one period and a model latency, so each heading
   yields at least one answer. Detections integrate under the pose at the capture (RFC-0053 3.8.3).
   The search order (sweep only, or sweep then viewpoints) is D2.
3. **Confirm.** An object is confirmed after three answers that contain it (`CONFIRM_N`,
   `semantic_map.py:18`). At a 3 s period that is at least 6 s after the first sighting plus the
   model latency (RFC-0053 3.8.4). A robot that moves meanwhile adds sightings from new angles; one
   that holds still adds them from the same one. A far sighting ranged by the ground plane is not
   allowed to confirm by itself (D4, section 6).
   **Changed on 2026-12-30:** three answers from one place repeat one mistake. A thing a remote
   model saw is confirmed only once it was also seen from two places the robot stood at, more than
   `looking.forget.vantage_m` apart, or seen by the robot standing in front of it. Three answers
   from one place still make it a place to drive to, and that drive is the second look. A thing
   that is not there on arrival is dropped; one the robot could not get nearer to stays listed as
   not sure, and the search goes on. The duck's own recognisers keep three answers alone.
4. **Approach.** `approaches(object, pose, free)` on the prior map's cost map
   (`semantic_map.py:331`) gives the stand points; the nearest the planner can reach is the stand
   (`explorer.py:115`); `nav.go_to`; then turn to face (`explorer.py:121-125`). `stand_m` (the
   ring's radius) and the other limits are the profile's, never a constant (rule 1): it must exceed
   the lethal ring (0.15 m, `profile.json:16`) plus the cube's radius plus room to pivot. Its value
   is to be chosen and `assumed`, not decided here.
5. **Keep looking while moving.** Answers keep arriving; each moves the tracked position by
   `max(1/(n+1), 0.3)` of the difference (`semantic_map.py:181`), so the target's position improves
   as the robot nears it and its depth comes into band.
6. **Arrive and re-check** (D6). On reaching the stand point, the navigator waits for one answer
   captured after arrival. If that answer has the target kind within `assoc_m` (0.15 m,
   `profile.json:385`) of the tracked position, the goal is `reached`; if its detections are empty
   or elsewhere, the goal is `failed`, reason `target_not_where_it_was`. This catches a target that
   was moved. It costs one model call and a period.
   **Built on 2026-12-30: a thing the goal names, and nobody listed, is decided before the robot
   drives up to it.** One answer from 0.26 m took a teddy bear for a ball, and the goal ended
   there. When the profile has `decide_m` (`ev3-base-oak`'s simulator variant: 1.1 m, chosen),
   such a goal runs like this (`navcore.seen`):
   - The question names the profile's `lookalikes` beside the thing, so that the model has another
     name to give.
   - The robot drives to a place about `decide_m` from the thing with a clear line to it on the
     wall map. It is the thing when two of three new answers there name it, with a depth at its
     place, and it was also named from another standing place.
   - If not, it is dropped and the search goes on. It is gone to once more only after three new
     sightings.
   - With no place to look from, or no answers, the goal ends `failed` and says that it could not
     be checked: neither "found" nor "not there".
   - Once decided, the robot drives up and checks only that something stands there, with the range
     sensor, turning a cone's width to each side if need be. At that distance the model sees a
     part of the thing, and its name is not asked.
   **Seen from too near.** A named thing that stands nearer than the depth camera measures has a
   direction and no place (`too_near`, RFC-0053 section 3.2). The robot drives by the ordinary
   route to where it would have a depth, and looks again; what it sees there is decided as above,
   and the near answer itself confirms nothing. It does so once for a place and twice for a goal
   at most. With no place to look from, the goal says that it could not be checked.
   The kinds the profile lists keep steps 4 to 6 as they are. A wrong name can only keep a thing
   from being confirmed.
7. **Time.** The budget is the goal's own (`within_s`, 300 s by default, `goals.py:20`) and the
   goal's money (`budget.usd`, RFC-0053 3.9.3 as amended 2026-12-29). At the end of either, or at a
   `final` result (RFC-0053 Q39, answered: end `failed`, reason `perception_over_budget`), the goal
   is over.

**Built (a5, 2026-12-27), on stand-ins only:** `navcore.seen` (steps 1 to 7 above) behind the
navigator's server, and the lifted refusals of the navigator and the referee
(`libs/navcore/tests/test_go_to_seen.py`, a kinematic robot and a scripted model). Choices made while
building it:

- The robot stops looking round as soon as the kind is confirmed, so "the nearest" (D5) is the
  nearest of those confirmed by then; a nearer one at a heading not yet looked along is missed.
- A heading is left after one answer without the kind; with a sighting, after a second answer
  without it. An answer counts for a heading, or for the arrival, only if its picture was taken there.
- When the model left a heading unanswered and gave a reason, the goal is `failed`, never
  `not_found`. With no answer after the arrival it is `failed`, reason `target_not_checked`: a code
  this design did not have, since neither "it is there" nor "it is gone" is known.
- The one retry (D6) also follows an approach that failed, and takes only an object already
  confirmed: the robot does not look round a second time.

**The profile (a4+, 2026-12-27, the operator's go):** `ev3-base-oak`'s `sim` variant lists the
goal, the recogniser with the vocabulary's four kinds, and D9's values, all `assumed`:
`footprint.standoff_m` 0.25 (0.35 until the first runs),
`error_budget.assoc_m` and `unique_m` 0.15, and the duck's
`locomotion.step_over_m` 0.01 and `looking.forget` 0.25 m and 15 degrees. `test_kit_variants` allows
exactly these. The `real` variant has none.

**Run in MuJoCo (2026-12-27), the model replaced by the image-reading stand-in, no paid call.**
`ev3-base-oak` in `apartment-objects`, `scripts/slow_loop_c9.sh fake ... --object "red cube"`, seven
goals, one each:

| Case | End | By the truth |
| --- | --- | --- |
| facing the red cube, the first version | failed, `target_not_where_it_was` | stood 0.48 m from its centre, facing 41 degrees off it |
| the same, after the fix | reached | the red cube, 0.47 m from its centre, 4 degrees off |
| facing away from it | reached, at the third look | the red cube, 0.45 m, 4 degrees off |
| one answer in five empty | reached | the red cube, 0.47 m |
| the blue cube called green | reached | the red cube, 0.43 m |
| the green cube called red | **reached** | **the green cube**, 0.46 m; the red one was 1.11 m away |
| the yellow cube asked for | not_found | right: it was hidden at the one look that faced it |

The first failure was the robot's: the turn that ends an approach stops its command near the angle and
the EV3 coasts 33 degrees on, so the cube left the camera's field. `Seeker.face` slows down before the
heading, comes to rest and corrects; the look round uses it too.

What the runs show and nothing yet judges:

- the robot stood 0.38 to 0.42 m from the cube's side, over the goal's own `within_m` 0.35:
  `standoff_m` was 0.35 too, and the follower's `goal_tol_m` 0.15 comes on top. The operator set
  `standoff_m` to 0.25 the same day. Nothing enforces `within_m` for this goal. Four goals at 0.25:
  0.32 m facing the red cube, **0.40 m** facing away from it (the cube was placed 0.05 m off, and the
  robot stopped short), 0.29 m for the green cube, and 0.31 m from the wrong cube in the
  green-called-red case. So one of the three right ones is still over 0.35;
- `perception_check` counted every detection of the green-called-red run as matched, up to 1.55 m
  off: it had no limit of distance; it has one of 0.25 m since (RFC-0053 Q43, amended).
  `goal_check` says it plainly.
  The same case since: 6 matched, 6 false;
- the simulator's speed is not in these runs (`clock` is null for the LEGO robots' gate), so no
  real-time factor is claimed.

**Run once with the live model (step a7, 2026-12-27, the operator's go, at bc2cffbc).** The same robot
and scene, facing away from the red cube, `gemini-robotics-er-2-preview`, `build.remote` `live`:

- **reached the red cube:** 0.265 m from its side, 5 degrees off, 23 s after the start. The model's
  place for it was 0.021 m off. `truth_connections` and `perception_connections` both 0.
- 9 calls of the 50 allowed, $0.0214, each answered in 1.0 to 3.1 s.
- 13 detections: 11 matched, median error 0.006 m, largest 0.040 m; **2 false, both the blue cube,
  rightly named**. It was 4.3 m away, past the depth's 4 m, so its place came from the ground plane
  and was 0.35 and 0.58 m off. The match limit calls a misplaced answer false whatever its name.
- 3 missed, all the yellow cube: the check does not model what hides an object.

One goal of each is not a measurement. The core paths of `ev3-base-oak`, `ev3-base` and
`nxt-shooterbot` pass on this version.

**Compared (2026-12-30, MuJoCo, the free `robot-gemma4-12b-local`,
`apps/mission-control/tests/sim_find_things.py --homes 1 --tries 1`).** One home, one search for
each of five things, the same starts on both sides:

| Asked for | Before | With the decision first |
| --- | --- | --- |
| mug | stopped at the shoes, 60 s | not found, 306 s |
| ball | stopped at the rubber duck, 66 s | not found, 323 s |
| book | not found, 264 s | not found, 313 s |
| bottle | gave up beside it, 116 s | reached, 0.30 m, 120 s |
| teddy | gave up beside it, 132 s | reached, 0.22 m, 137 s |

No false `reached` on either side. A second run of the new side gave the same five ends. This is a
small sample in one home, not a rate. The price is time: a search that used to end at the wrong
thing now goes on. Not proven: the turn on arrival was never needed (`turned_deg` 0.0 in every
reached goal). Not solved by it: the mug seen from the side without its handle (called a red
cube), and the book, which this model does not name.

**The look from further off, compared the same evening:** the same five goals, 3 of 5 against 2 of
5, no false `reached`. The ball, missed in both earlier runs, was named from too near, seen again
from 1.5 m, decided and reached at 0.29 m (270 s). The step ran in that one search only. A first
version of the rule gained nothing: it looked only at how near the floor behind the thing was. One
search each in one home, the two sides not driven in the same hour. The bottle took 14 s longer than
before (134 against 120 s) and the teddy 19 s longer (149 against 130 s), although the step did not
run in either search: not explained.

## 5. Staleness

Every answer is a picture of the past. Facts: a call takes 1.6 to 3.2 s (c9 section 7); the robot's
cruise is 0.497 m/s and its yaw rate up to 4.2 rad/s (`profile.json:23-24`, both assumed). Placed
with the pose at the capture, a 3 s old answer is as good as the odometry between the two moments;
placed with the current pose it is up to 1.5 m or most of a turn wrong.

**Proposed rules** (RFC-0053 3.8.3 and 3.2 point 6 already say the first four; they are restated
because the goal depends on them):

- an answer is placed with the navigator's own pose at `captured_at_ns`, from a trail of `(t_ns,
  pose, epoch)` that is longer than `STATE_KEEP` (40 states, two seconds, `navigator.py:133`,
  `:230`, `:1005`), through `capture.pose_at` (`capture.py:38`); built for depth frames, not for
  this;
- an answer older than `max_answer_age_s` (8 s, `profile.json:381`) when it arrives, or one the
  trail cannot place, is dropped and counted (`perception_late`, `perception_unplaced`), never
  placed with the current pose;
- the same `seq` twice integrates once;
- an `unavailable` answer is no information, never absence, and `forget` is not called (Q35,
  answered: v1 has no forget);
- **new here: the arrival re-check (4.6) is the goal's defence against a picture that was true at
  the capture and false by the time the robot arrives.** An answer that the navigator used to
  confirm an object may be 11 s old by arrival (three periods plus a latency, plus the walk); an
  object that is static is unaffected, one that moved is caught;
- the clock: the states' `t_ns` and the face's `captured_at_ns` must be one wall clock
  (`capture.py:13`, `camera.py:52`); RFC-0053 3.7 lists it as not verified, and stage (c) shows the
  truth log and the capture agree to within a few milliseconds (c9 7a item 1: a nearest sample 2 ms
  from the capture). The first step of a3 is a test that holds it for the navigator's own states.

**Built and measured (a3, 2026-12-27).** The rules above are `navcore.perception` (`PoseTrail`,
`Intake`), with D4's bearing rule of section 6. The clock holds: the LEGO connector stamps a state
with its wall clock at receipt, and the paid run of 2026-12-27 read again at no cost
(`libs/navcore/tests/fixtures/perception_paid_run.json`) puts its three placed detections 0.009,
0.009 and 0.060 m from their cubes, by the navigator's own odometry at the capture; the pose at the
answer would have put them 1.2 to 3.3 m off. That is one run, three detections.

**Open, for a5:** the run's first picture was taken before the first odometry the run recorded, so
that answer, one paid call of four, cannot be placed. The recording starts at the goal's first
moment and the navigator's states come after it.

## 6. The range limits

The camera's depth is valid from 0.8 to 4.0 m (`profile.json:102-103`); outside it the face writes
0 (computer vision session, relayed 2026-12-26: the far plane is zeroed in the render and in the
face's depth encoding) and the converter falls back to the ground plane (`convert.py:101`, RFC-0053
Q37 option C). Measured:

| Range | Ranged by | Error measured | Cause |
| --- | --- | --- | --- |
| under 0.8 m | ground plane | red at 0.78 m: 0.09 m | the pixel's ray meets the floor close by; good |
| 0.8 to 4.0 m | depth | green at 2.22 m: 0.05 m; grey box as a cube: 0.42 m from the nearest real cube | median of a 5x5 window, `convert.py:54` |
| over 4.0 m | ground plane | blue at 4.22 m: **2 m short** (placed 0.18 m from the green cube) | a pixel near the horizon: one row of pixels is metres of floor |

Consequences for the goal, **proposed (D4)**:

- A detection `ranged_by: ground_plane` at a ground-plane range over the camera's `range_m` is a
  **bearing**, not a place. Its direction is as good as its pixel's column; its distance is not.
  The navigator may turn or move toward the bearing (the look of step 2 can use it to choose a
  heading) but it **does not confirm** an object from such a detection, and `approaches` is never
  planned from one. The object confirms when the robot is close enough for depth (or under 0.8 m
  for the ground plane to be good again).
- The `range_m` in `evidence` and `ranged_by` already carry what the rule needs. The rule needs the
  profile's `range_m` (4.0), which the navigator may read (a robot value, rule 1).
- A zero depth inside the band (an edge miss, an unlit cube) falls back to the ground plane
  silently today. Inside the band that is the wrong fallback near the horizon; the rule above
  covers it, because a ground-plane range over a few metres is distrusted whatever the reason.
- Nothing here changes the process: a detection's fields stay RFC-0053 3.8.1's.

Not measured: a cube at 3.5 to 4.0 m (the band's edge), the error of a median at an object's edge,
and a different light. They are measured by the zero-cost run of section 10 with the pixel oracle.

## 7. Ambiguity, no match, and a target that moves

### 7.1 Two cubes

Two separate problems.

**The vocabulary loses the colour.** The c9 profile has one kind, `cube`, with `red cube`, `green
cube`, `blue cube` and `yellow cube` as aliases (`profile.json:386-398`), because the check pairs
by kind (c9 section 3 item 3; `perceptioncheck.py:126`). The semantic map resolves an alias to its
kind (`semantic_map.py:155-167`), `find` then returns **the nearest confirmed object of that kind**
(`semantic_map.py:261-276`), and `integrate` merges two sightings of one kind within `assoc_m`
(`semantic_map.py:177-178`). With this vocabulary "go to the red cube" goes to the nearest cube of
any colour. This is the first thing a0 must fix, not a corner case.

**Two objects of the right kind.** Even with the colour in the kind, two red cubes exist in a world
that has two. `find` picks the nearest to the pose **at the time of each call**
(`semantic_map.py:273-274`) and the explorer asks again on every loop (`explorer.py:238-241`), so a
robot between two equal cubes can flip.

**Proposed:**

- D3: one kind per colour (`red_cube`, `green_cube`, ...) in the profile's vocabulary, each with its
  own words (`red cube`) as aliases. **Plain `cube` is no kind and no alias, so a goal that names it
  is refused** (the operator, 2026-12-26): `kind_of` returns the first kind an alias belongs to, so
  a shared alias would silently pick one colour. The model is then asked for the colours, the
  semantic map keeps them apart, the check pairs by colour. The cost is the scene's `objects[].kind`
  (`scenes/apartment-objects/scene.json`), which the check compares with
  (`libs/runfile/src/runfile/scenefile.py:32`, `OBJECT_FIELDS`), and the profile's vocabulary and
  the provenance lines. Option: leave the kind alone and carry the colour as the detection's
  `evidence`; rejected, because `find` and `integrate` read the kind.
- D5: the target is **latched**: the first confirmed object that the goal's name resolves to is the
  goal's target until it fails (a failed approach or a failed arrival re-check), and the goal says
  in its result which others of the kind it knew (`candidates`), so a run with two red cubes is
  read and not guessed. Nearest at the moment of latching, by the robot's own pose.
- A goal that names an **id** or a **label** (the operator's own name for one object) is not
  ambiguous by construction and is not handled by perception in v1: those names come from a site's
  seed (`server.py:313`, `:525-531`), which a perceived object does not have. `via: "perception"`
  with `id` or `label` is refused at the gate.

### 7.2 No match

| Case | Result | Code |
| --- | --- | --- |
| the name is not in the vocabulary | refused at the gate before the goal starts | `capability_refusal`, text of RFC-0053 3.10 (proposed) |
| the navigator does not know the kind | `not_found`, "no kind, label or id ... the navigator knows" | built, `server.py:532` |
| searched, found nothing | `not_found`, "no X found; the search is over / the budget is spent" | `server.py:549-550` (built) with new text |
| a model answered `[]` | no information about absence; it does not end the search (RFC-0053 3.2) | |
| found, cannot get to it | `failed`, "found but the robot could not get to it: ..." | built, `server.py:544-546` |
| a `final` perception result with nothing confirmed | `failed`, reason `perception_over_budget` or `perception_<reason>` | Q39 (answered) |
| arrived, the target is not there | `failed`, reason `target_not_where_it_was` | proposed, 4.6 |
| the goal has no perception link | `refused`, `no_perception` | proposed, replaces `no_camera` for this kind (`server.py:733`) |
| a prior map without `start_pose` | `map_needs_start_pose` | built, `server.py:119-121` |

A confident wrong answer (the grey box taken for a cube, c9 section 7) is a true detection of the
wrong thing and no code catches it; the arrival re-check does not either, because the box is still
there. It is the check's miss to count (`false_detections`), not the navigator's refusal, and it is
read in the live run (section 11, a7). A second look from another angle with depth changing the
object's size (`detect`, a box) is the model's own improvement (RFC-0053 Q33), outside this design.

**A way closed by remembered echoes alone is looked at once more (built 2026-12-28).** Before the
navigator refuses a route that only remembered range echoes close, it goes on to read them again,
once (`second_look`). Compared before and after on five of the bench's sentences, five times a side,
with stand-in answers and no paid call: 13 of 25 before, 15 of 25 after, no contact. All of the gain
is in one sentence (3, the green cube: 3 of 5, then 5 of 5); 5 and 15 passed every time on both sides,
8 and 9 (nothing there to find) never. Five runs a sentence do not tell a real change from luck. The
robot still can't say reliably that an object is not there.

### 7.3 A detection that moves

Q35 (answered, A): one answer is one sighting; `forget` is not called. So an object that is moved
stays tracked at its old place, and a sighting at its new place, farther than `assoc_m` (0.15 m),
becomes a **second** tracked object (`semantic_map.py:169-203`). `find` may then pick the old one
(nearest). Consequences, **proposed (D6):**

- the target latch (7.1) and the arrival re-check (4.6) are the whole defence: a moved cube sends
  the robot to the old place, the re-check finds nothing there, the goal says
  `target_not_where_it_was` and the latch is released so the next `find` can take the new object,
  once, within the budget;
- an object that moves **while** the robot approaches (pushed, rolling) is not supported in v1. Its
  sightings split into tracks; the goal may reach one and fail the other. This is said, not hidden;
  the arrival re-check bounds the damage to one wrong stand;
- a tracked object's `n` and `confirmed` do not decay, so a stale wrong object stays confirmed for
  the run's life. `forget` (`semantic_map.py:205-235`) exists for the camera path and is not called
  for perception in v1.

## 8. Refusal codes

All the codes this design adds or changes, with where each is raised.

| Code | Layer | When | Status |
| --- | --- | --- | --- |
| `capability_refusal` (text "this goal looks for an object through perception and this robot has no perception recogniser naming `<kind>`") | Mission Control, `goals.py` beside `:42-47` | `via: "perception"` and no recogniser entry with `interface: "perception"` listing the kind | RFC-0053 3.10, proposed |
| `capability_refusal` for `go_to_object` on a `scene` or `prior` map | `goals.py:36-38` | lifted only when `via: "perception"` and the recogniser is there; still refused without | proposed (D1) |
| `scene_map_explores` | the referee, `scenemode.py:52` | lifted under the same condition | proposed (D1) |
| `bad_map` for `LIVE_MAP_KINDS` | the navigator, `server.py:117` | lifted under the same condition | proposed (D1) |
| `no_perception` | the navigator, `server.py:733` | `via: "perception"` and no perception link | proposed |
| `bad_goal` | `missions/goals.py:55-56` | `via` with `id` or `label`, or any other value than `"perception"` | proposed |
| `not_found`, `failed`, `reached` | the goal's result | section 7.2 | built, with new texts |
| `perception_over_budget`, `perception_<reason>` | the goal's result, reason | a `final` result with nothing confirmed | Q39, answered |
| `target_not_where_it_was` | the goal's result, reason | arrival re-check fails | proposed |
| `perception_lost`, `perception_late`, `perception_unplaced` | anomaly and event counters | RFC-0053 3.2 and 3.8.3 | proposed (RFC) |
| `reader_refused` (a failed perception row, a held seam) | the referee | a goal whose perception process is not running | built, `navapi.py` goal start |

`NO_VERDICT_ANOMALIES` (`apps/mission-control/src/mission_control/goals.py:19`) is not touched: it
decides verdicts, so a change to it is a change to a gate (Q39's option C, not chosen).

**Built (a4, 2026-12-27):** the `via` parameter and its `bad_goal`, and Mission Control's gate with
the lifted map refusal (D1). A goal through perception with no `area` needs no site. **Turned
on** for `ev3-base-oak` in the simulator with step a4+ (section 4); every other robot refuses it.

## 9. How a run is judged by the truth afterwards

**Built:** the referee's check of the perception recording (`perceptioncheck.check`,
`libs/runner/src/outpost_runner/perceptioncheck.py`): each answer is placed in the world by the
truth pose at the capture (now with the standing robot's two reads, built on branch) and compared
with the scene's objects of its kind. It judges answers, not a goal. Its match limit is 0.25 m
(Q43) and it changes no verdict.

**Not built, and the part that decides a `go_to_object` run:** no code today judges a
`go_to_object` goal against the truth. The only comparison of a final pose with an object's pose is
Mission Control's fake (`apps/mission-control/src/mission_control/fake.py:594`, `:737`), which is
its own stand-in. The goal's state comes from the navigator (`reached`), the verdict from the truth
guardrails, not from where the robot stands.

**Proposed: a `goal_check` in `runner.json` beside `perception_check`, report only (D7):**

1. At the goal's end the referee resolves the goal's name to the truth object(s): the scene's
   `objects` whose `kind` the vocabulary says the name is (the referee reads the scene and the
   profile; the navigator reads neither). The resolution is the referee's own and is never sent.
2. It reads the truth pose of the robot at the end (the truth log's last sample, built) and the
   navigator's own claim from the result (`object` x, y in the site frame, the stand pose).
3. It reports, with the numbers and no threshold: the truth distance from the robot's centre to the
   target (and to the nearest object of another kind); whether the robot faces it within
   `done_when` (`within_m` 0.35, `facing_deg` 45, the goal's own numbers, `goals.py:20`); **which
   object** the robot is nearest (the right colour, or the wrong one); the navigator's claimed
   object position against the truth object's (the placement error of the whole chain); and the
   first time an object was confirmed against the first time the robot could see it (the truth's
   field of view at each truth sample, as `perceptioncheck._in_field` does).
4. It changes no verdict, no `as_expected`, no guardrail. A threshold, or making `reached` depend
   on it, is a change to a gate and the operator's (AGENTS.md 1a; Q43's precedent). The first runs
   are read, then the operator decides.
5. The run stays labelled `build.remote: live` when a model is called (ADR-0028's amendment) and is
   never compared as an arm until the lockstep simulator (RFC-0053 Q44).

**Built (a5++, 2026-12-27):** `outpost_runner.goalcheck`, on a hand-made truth log and scene. It says
when an object of the kind was first in the camera's field; the time it was confirmed is in the run's
decisions (`target`) and is not repeated beside it. The referee also refuses such a goal while the
perception process is off (`perception_off`).

Truth judges, never feeds back: no field of the check reaches the navigator or the process.

## 10. Tests, at zero cost first

Nothing below calls a paid model. The model is replaced by the gateway library's fake provider
(`libs/modelgate`, as stage (c)'s tests use, `apps/perception/tests/rig.py`).

1. **No process, no simulator.** `libs/navcore` tests with a scripted stand-in on the perception
   socket (the contract's stand-in, RFC-0053 3.2 tests): the pose trail and `pose_at` for a 3 s old
   answer, an answer older than the trail, a bracket too wide, an epoch change; the same `seq`
   once; `unavailable` leaves the map alone; three answers confirm; a far ground-plane detection
   does not confirm; the target latch and its release; the arrival re-check passing and failing.
   These are the three tests of RFC-0053 3.4 and a3's, plus this document's.
2. **The vocabulary, no process.** A test that the profile's vocabulary kinds and the recogniser's
   `kinds` are equal (RFC-0053 3.8.2), that no perception kind is a landmark (Q32), and that "red
   cube" resolves to a kind `green_cube` is not.
3. **The referee with stand-ins** (the shape of `libs/runner/tests/test_perception_hand_off.py`):
   the gate and the refusal codes of section 8; `goal_check` on a hand-made truth log and scene.
4. **A pixel oracle, MuJoCo, fake provider.** The fake provider cannot see, so a **test-side**
   model double answers with the pixel where the scene's object is projected at the capture (the
   projection of `scripts/slow_loop_c9_frames.py`, which reads the truth track and the scene). The
   truth is used to write the test's double, never by the navigator or the process; the double
   lives in the test and in no shipped program. It gives a perfect model, so a failure is the
   navigator's. Variants, each a test: a model that returns `[]` one time in five (c9: 20 %); a
   constant offset in pixels; the wrong colour on one object; an extra box called a cube; a late
   answer; an answer for an object out of band. The goal: "go to the red cube" from the c9 start on
   `ev3-base-oak`, under `outpost-host lock`, with `goal_check` read afterwards.
5. **Rule 5, before and after.** Stage (a) changes the generic navigator for every LEGO robot
   (RFC-0053 3.6): `make test-core-path ROBOT=nxt-shooterbot ENV=mujoco` and `ROBOT=ev3-base` stay
   as they report today, and a `point` goal on `ev3-base-oak` is the same with the perception link
   off.
6. **One capped live goal last** (a7), on the operator's go.

## 11. The build steps in order

RFC-0053's steps (3.5) with this document's additions (marked +). Each step ends green on its own
gate before the next starts; section 12 is decided, so a1 may start.

| Step | What | What it proves |
| --- | --- | --- |
| a0 | this design (done, 2026-12-26) | nothing runs; the choices of section 12 are made |
| a0+ | **the free geometry test first** (section 10.4's pixel oracle on stage (c)'s `point` goal), with D3's kinds in the profile and the scene | a mount, sign or colour error is caught with no paid call; no paid goal before it passes |
| a1 | `--perception` in both command builders, the generic payload's and the API's parsers; contract 1.13 and its files; the three tests of RFC-0053 3.4 | the navigator takes a socket and refuses one it has no profile for; a robot with no perception plugin is started byte for byte as today |
| a2 | the seam socket on the process (`perception.detect`, `perception.info`, `hello`), driven by the stand-in | one result, two carriers: what the process records is what it serves; `check_perception` on both |
| a3 | `PerceptionClient`, the pose trail, placement, integrate; the navigator tests of section 10.1 | a stale or unplaceable answer is never placed with the current pose; three answers confirm; the clock test |
| a4 | the catalogue entries from the profile (Q32), the recogniser `interface`, the gate (`goals.py`), the `via` param; **+ the vocabulary per colour (D3)**; the tests in `apps/mission-control/tests/test_goals.py` | the gate refuses and accepts as section 8 says; the kinds are one source |
| a4+ | **+ the LEGO profiles' goal kind and object limits** (`goal_kinds`, `stand_m`, `assoc_m`, landmark numbers) with provenance; `enable_objects` no longer raises for them | rule 1: every number is the profile's; a vanilla robot is unchanged |
| a5+ | **+ the lifted refusals (D1) and the behaviour of section 4**: look, confirm, latch, approach, arrive, re-check; the codes of section 8 | the loop on stand-ins (section 10.1) and in MuJoCo with the pixel oracle (10.4) |
| a5++ | **+ `goal_check` (section 9)** | the oracle run is judged by the truth: right object, distance, placement error |
| a7 | the live run: "go to the red cube" on `ev3-base-oak`, labelled `build.remote: live`, with the `perception` summary of RFC-0053 3.9.4 | a report, not a record; one goal is not a measurement. Its frames and recordings are kept outside any session scratch folder |

## 12. The operator's decisions

Decided 2026-12-26: the recommended option of each, D1 to D9, with plain `cube` refused (D3). The
alternatives and the costs are kept as they were weighed.

**D1. How a LEGO robot with no live map finds an object.** (A) **Look and go on the known wall map
(chosen).** The robot is given the walls as for a `point` goal and finds the object by
perception; no frontiers. *Cost:* the refusals of section 1.2 are lifted for `go_to_object` when
`via: "perception"` and a perception recogniser exist: `goals.py:36-38`, `server.py:117`,
`navcontract.py:36`'s use, `scenemode.py:52`. That amends RFC-0040 3.3 ("no prior plus live map")
and the `scenemode.py` reason ("a known map makes it trivial"): with perception the objects are not
in the map, so the goal is not trivial, and the run says `map: scene`. An ADR-0040 and RFC-0040
note is needed. (B) A live map for the LEGO robots (depth to a grid, with dead-reckoned pose that
drifts). *Cost:* a localisation plugin and mapping for a robot that has none, RFC-0038 step 6e and
a measurement campaign; weeks and its own RFC. Not recommended as the first.

**D2. The search.** (i) **Sweep from the start only (chosen for the first build)**: turn about
the start, then approach what is confirmed, else `not_found`. *Cost:* an object behind a wall or
beyond the band from the start is not found; a world with a target in the next room fails. (ii)
Sweep, then move to viewpoints chosen on the known map by what has not been in the camera's field
and band. *Cost:* a viewpoint planner and its tests, a new piece of code with no precedent in the
explorer. Build (i), read the live run, then decide on (ii).

**D3. The vocabulary.** **One kind per colour, plain `cube` refused (chosen).** *Cost:* a profile
edit, a scene edit (`objects[].kind` red_cube etc.) or a check that pairs by label, and the
provenance lines. Alternative: one `cube` kind, and "red cube" then goes to the nearest cube of any
colour, which section 7.1 shows is wrong for the goal.

**D4. Far sightings.** **A ground-plane detection beyond the camera's `range_m` is a bearing and
never confirms (chosen).** *Cost:* the target is found later (closer), and a cube seen only at
4 to 6 m waits for the robot to close in; a rule in `integrate`'s caller (the client), not in
`semantic_map.py`. Alternatives: trust it (the blue cube 2 m short sends the robot to the wrong
place), or ignore it (the robot never turns toward a far cube).

**D5. Two cubes of the kind asked.** **The nearest at the time the target is latched, latched until
it fails, the others listed in the result (chosen).** *Cost:* `candidates` in the result and a
latch in the explorer or a wrapper. Alternative: refuse as `ambiguous_target` when two are
confirmed; honest, and it makes a goal in a room with two red cubes impossible.

**D6. A moved target.** **The arrival re-check, with one retry on another object of the kind
(chosen).** *Cost:* one extra model call and a period per goal (3 to 6 s; 1 of 50 calls), and
a false `failed` when a model returns `[]` at the arrival (20 % in B2): the re-check should take
two answers, which is 6 s. Moving targets in motion are not supported.

**D7. The truth check of a goal.** **Report only, as c7 (chosen).** *Cost:* the operator reads
the first runs; no verdict changes. Alternative: a threshold on distance and colour now, which is a
change to a gate and has no measurement behind it.

**D8. The name of the goal param.** `via: "perception"` (this document's). The choice between a
flag and a kind was Q41 (answered). Only the spelling is open; no cost either way.

**D9. The object limits and the stand distance of the LEGO profiles.** Values for `stand_m`,
`assoc_m`, `unique_m`, vantage and the landmark numbers are the operator's to choose, with
provenance. Chosen: `assumed` values derived from the footprint (lethal ring 0.15 m, inflated
0.31 m), changed only by a measurement, and the first live run to say what to change. *Cost:* none
to choose; wrong ones show as `failed` approaches ("nowhere free to stand").

## 13. Not covered

- **Not run, not read here:** nothing of this design was run. The numbers of section 1.3 come from
  the two live goals and the zero-cost runs of 2026-12-26 (one goal each, two answers' worth of
  frames); they are not a measurement of the model.
- **Not designed:** the viewpoint planner of D2 (ii); the duck (RFC-0053 (b)); a live LEGO map (D1
  (B)); Mission Control's page for the new goal; the Workshop; a goal that names an `id` or a
  `label` by perception; the lockstep simulator (B3) that would let a perceived run be compared as
  an arm; an impaired depth (Q44's second half).
- **Not checked:** that `kind_of` resolves a per-colour vocabulary as section 7.1 assumes (read
  from `semantic_map.py:155-167`, not run); that the generic navigator's states and the face's
  stamps are one clock (RFC-0053 3.7); that a LEGO robot's odometry holds over the 11 s of section
  5 (dead reckoning drifts, `generic_payload.py:8-10`; no figure is measured); the cost of the
  arrival re-check in goal time; that `enable_objects` runs on a LEGO profile once it has limits
  (it raises today, `navigator.py:1798-1799`).
- **Not read:** `docs/wip/ARM-STEPS.md` A8, which also claims contract 1.13 (RFC-0053 section 8,
  row 6a: whichever lands second takes 1.14); `libs/navcore/src/navcore/generic.py` beyond the
  payload; the Observatory's display of the new events.
- **Landing:** this stream's commits (the truth log's standing reads, the depth files, the profile
  store, the c9 sections) were accepted and are being landed by the coordinator; the sha of each is
  not cited here.

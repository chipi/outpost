# The learned controllers' real-robot safety review

**Status:** draft, 2026-12-19, for the operator to decide. ADR-0028 decision 6: learned
controllers stay the simulator's until this review. Nothing here is decided: each choice is a
proposal, and each open question is a decision for the operator (L1 to L12, the end of this
file). Nothing was run to write it. No robot was touched, and no profile or code changed.

**No model qualifies today.** The learning arc is paused since 2026-12-01: every learned arm fails
the scenes the rules fail ([the plan](LEARNING-ARC-PLAN.md), "Where we are"). No model is
imported in the installation's folder, and none is named in the repository. This review sets the
bar for when one does. The real duck's own bring-up comes first
([the checklist](DUCK-BRINGUP.md)); until the duck is verified for `real` with the rules
navigator, no learned trial is considered.

## What is built, and what is not

| Part | State | Evidence |
| --- | --- | --- |
| A real profile cannot name a learned controller | built: `validate_profile` refuses `variants.real` merged naming `learned@<sha8>`, and a store save runs it | `libs/runfile/src/runfile/profile.py`, `robots/duck/tests/test_model_check.py` |
| The controller refuses to load on a real profile | built: `Learned.__init__` raises when `profile.variant != "sim"` | `robots/duck/src/duck/plugins/learned.py` |
| A model is named by its SHA-256; `learned@<sha8>` is its plugin name; loading refuses another file | built (ADR-0028 decision 2) | `learned.py` (`check_model`), `models.local_controller.sha256` |
| A model declares its robot and layer; a mismatch is refused | built (decision 3) | `learned.py` (`declaration`) |
| The model record (limits, slew, age, pose, rate, `trained_on`) and the installation's `models` folder | built (RFC-0044 step 6a, 2026-12-19) | `libs/runfile/src/runfile/modelrecord.py`, `outpost-runner model import` |
| The rules sit behind the model; a failing model brakes | built: a non-finite input or output, a wrong shape or an exception gives the brake; a stale frame or a zero request gives zero | `learned.py` (`command`, `_brake`, `ResidualCommand`) |
| The speed cap and the guardrails apply after the model's command | built: `Navigator.move` clamps `vx` to `max_speed` | `libs/navcore/src/navcore/navigator.py` |
| The failure of a model as an anomaly | **not built** | ADR-0028, "Built" |
| The promotion record (Mission Control), the Learning view, `libs/learning`, the request ledger | **not built** | ADR-0028, "Built" |
| A way to lift the real-profile refusal for one named model | **not built**: the refusal has no exception, by design until this review | `profile.py` |
| `--profile-version` and the six flags' removal (RFC-0044 step 6b) | **not built**: it waits on robotics-evals and microduck-nav | RFC-0044 section 11, decision 6 |
| A refusal of a model whose `trained_on` is empty or differs | partly: the run reports it (`trained_on_other_values`); the profile's validation of it is step 6b's | `modelrecord.trained_on_report` |
| G6, the real-robot gate of the learning plan | **not built**: "written with the safety review, not before" | `LEARNING-ARC-PLAN.md`, "To build" |
| A shadow mode for the controller (compute the command, send nothing) | **not built** | none found |
| Any learned model run on a real duck | never | |

## 1. What a learned controller may command

The one learned part is the duck's local controller (`local_controller`, the layer between the
follower's request and the walker). It adds a residual to the follower's request. It does not
choose goals, paths or stops.

| It may | Limit today | Where it is set |
| --- | --- | --- |
| Change the forward speed | the request plus at most 0.35 m/s of residual, never above the request's own speed (translation is scaled back to the request), at most 1.0 m/s per second of change | the model's record, `residual.limits[0]`, `slew[0]` |
| Change the turn rate | at most 0.75 rad/s of residual, 3.0 rad/s per second of change | `residual.limits[2]`, `slew[2]` |
| Command sideways | no: it is dropped unless the profile's `models.local_controller.options.lateral` is on. The model's own limit is 0.12 m/s (0 for the 10 Hz one), and at most 0.35 of the forward command | `lateral_limit`, `lateral_ratio` |
| Command anything while the data is old | no: a frame older than 0.25 s, no frame, or a zero request gives a zero command | `residual.max_age_s` |

It may not: move a joint, the head, a policy or a skill; call any robotd method but `robot.move`
through the gate with the lease; turn a pure pivot (the walker's turn floor is above the
residual's yaw limit, so a pivot request passes through as the rules would send it); lower a
guardrail; change a profile value; change its own options during a run.

Proposed for a real duck, each a decision:

| # | Proposal | Why |
| --- | --- | --- |
| P1 | `lateral` off for every real trial | sideways has never moved the real duck; the sideways track's step S6 ("the real duck sidesteps") is the operator's call and has not been run |
| P2 | forward speed no higher than the goal's `max_speed`, and in the first trials 0.2 m/s | the clamp is after the model, so a model cannot exceed it; 0.2 is the walker's slowest reliable speed |
| P3 | `floor` and `pivot` on only as they were when the evidence was gathered | they change what the walker is sent; evidence is for one configuration |
| P4 | the residual limits in the record are the ceiling: a record that raises one is a new model | the numbers are in the record, so a retrain can raise them |

## 2. The limits that hold whatever the model does

A learned run adds to these and removes none. Each must be verified on the real duck, by the
operator, before a learned trial. Every one is unverified on a real duck today.

| Limit | What it does | Built | Verified on the real duck |
| --- | --- | --- | --- |
| STOP | any client's STOP ends the lease and stops the robot; it needs no lease and is never refused (RFC-0017) | yes | no (checklist 5.2, 5.4) |
| The deadman | robotd's own 0.5 s without a command stops the motors; it is the only stop if the link drops (`control.deadman_s`) | robotd's | no (checklist 5.5, 5.6) |
| The lease | one holder; a command from another connection is refused; it ends on STOP, release or disconnect | yes | no |
| The speed cap | the navigator clamps every forward command to the goal's `max_speed`, after the model | yes | no |
| The goal's guardrails | `stuck`, `time_limit`, `no_go_area`; the robot side stands in for the truth: `fall` (the IMU's tilt at or over `fall_tilt_deg` for `fall_s`, or mapd lost as `fell`), `contact` (mapd lost as `bumped` or `carried`), `drop_clearance` (the drops the sensor has seen) | yes; proven against stubs | no; the numbers are `assumed` (45 degrees, 0.5 s) |
| The body's stops | a joint over `current_ma` for `current_s`, tracking, a motor at `hot_c`, the battery under `battery_min_pct` for `battery_low_s`, a slow loop, a state or depth stream silent past 3 s, robotd's verdict not healthy | yes | no; every number `assumed` (checklist step 6, rows 7 to 9) |
| The rules behind the model | a failing model brakes (ADR-0028 decision 4); the request it adds to is the rules' | yes | not on the robot |
| The cliff and reflex checks | the depth sensor's reflex and the drop checks sit in the navigator, whoever sends the request | yes | no; tuned on the simulator's ranges |
| The operator | a person with a hand on STOP, the floor clear, no drop reachable | the operator's | |

A learned goal names the same guardrails a rules goal does. A goal run for a learned controller
that lacks `max_speed`, `time_limit`, `stuck`, `contact`, `fall` and `drop_clearance` is not
started (proposed: a rule of the trial, not of the code: L5).

The model's failure is an anomaly in no run today (not built). Until it is, a brake is read from
the ticks' `decision` field (`brake`) and the plugin's `last_error`. Whether the run records
`last_error`: not checked.

## 3. The evidence the simulator must give before a real trial

Two sources set the bar: the learning plan's milestone A and adoption gate (the numbers in the
"From the plan" column), and what the real robot adds (the "Proposed" rows). The numbers are the
operator's to confirm (L3).

| # | Evidence | The evaluation | Number | Source | State |
| --- | --- | --- | --- | --- | --- |
| E1 | The rules navigator passes the gate on the same build | milestone A: challenges 29 to 31 at seeds 301 to 308, `avoidance_v2`, `avoidance_v1`, three repeats | 90 % on v2 (108 of 120), 85 % on the gating set, v1 at least 88 of 90 | the plan, "Milestone A" (targets provisional, reviewed once after the baseline) | in progress; not met |
| E2 | The learned arm beats the rules, paired by scene | adoption gate, step 5: v2 and v1, three repeats, Holm | a sign test p under 0.05 for better, no regression on v1 | the plan, criterion 5, step 5 | not run: no arm has passed a gate |
| E3 | No contact, no fall in any run | every run of every set, as the simulator's touches report it at 5 ms | 0 and 0, absolute | the plan, criterion 4 | rules: 3 contacts in baseline A; learned: not met |
| E4 | Sound runs only | rtf at least 0.95, truth paired, contact checked; no-verdict runs rerun | at most 5 % rerun | the plan, criterion 6 | rule exists; a pass is its own check |
| E5 | The rules do not regress | G5: the rules' own v2 and v1 results unchanged on the same build | equal within the harness's noise | the plan, G5 | not built |
| E6 | The evidence is for this exact model | every counted run records `learned@<sha8>`, the full `models.local_controller.sha256`, the options and the profile checksum | the sha256 to be tried equals every run's | RFC-0044 4.3 and 4.4 | built; used for none |
| E7 | The sensor the model saw is the real one | the real ToF's range kind, pitch, validity and noise measured (checklist step 6, rows 5 and 6), the simulator made to follow (RFC-0044 section 5, item 4), the evidence set run again | the depth impairment on and set from the real measurement (today NVIDIA's uncalibrated priors, `enabled` false) | proposed | not possible before the duck |
| E8 | A failing model brakes on a run | a fault injected into a simulated run (a NaN output, a wrong shape, an exception, a stale frame): the run brakes, the goal ends safe, the event is recorded | 0 contacts, 0 falls; the brake in the log | proposed | the code does it; no run shows it |
| E9 | The model's training matches the robot | the record's `trained_on.values` against the real profile | none differ, or the operator accepts each in writing. The models trained so far have it empty, which says nothing | RFC-0044 4.3 | not recorded for any model |
| E10 | Observation parity | `obs_parity.json`'s constructed states, the five fixtures | pass | `test_local_controller.py` | built |
| E11 | A rehearsal of the exact trial | the real goal first in the duck's simulator with this model, the same seeds, the same options | 0 contacts, 0 falls, reached | proposed | not run |
| E12 | The rules drove the same goal on the real duck first | the same goal, the same room, the same day | reached, no guardrail fired | proposed | after the checklist |

The simulator is not deterministic (K13): runs near a threshold flip, so a count is read with its
repeats, never a single run. A simulator retuned after a real measurement invalidates E1 to E3 and
E11: run them again.

## 4. How a model is named and pinned

| Rule | How |
| --- | --- |
| A model is its SHA-256 | of the `.onnx` file. Never a path, never "the newest" (AGENTS.md rule 7) |
| Its record | `<sha256>.onnx.json` beside it: robot, layer, task, observation layout, policy step, lateral limit, the residual's limits, slew, age and ratio, the floor depth, the default pose, `trained_on` (RFC-0044 4.3). A record missing a field is refused |
| Where it lives | the installation's `models` folder, put there by `outpost-runner model import <sha256>.onnx`, which refuses a file whose checksum is not its name. Not in git; the folder is the machine's, and its backup is not covered |
| How a profile names it | `plugins.local_controller` is `learned@<first 8 of the sha256>`, and `models.local_controller` holds the full 64 digits and the options. The first eight must match |
| How loading is held to it | the controller loads only the file the profile names; any other is refused; the robot and layer must match |
| How a run says which | the run's build identity carries `learned@<sha8>` and the profile checksum |

For a real duck, proposed (L4):

- The real profile names exactly one sha256, written by the operator, after this review is
  accepted and E1 to E12 are met. A different model is a new review of its evidence, not an edit.
- The profile checksum then changes, so the duck's `real` environment reads "verified, profile
  changed since" until the operator drives a goal on it again and writes `verified` anew
  ([the checklist](DUCK-BRINGUP.md), step 8). A learned model on `real` is thus never silently
  the verified one.
- The real profile's `plugins` and `models` are both listed whole (the merge replaces them); the
  other four interfaces keep the rules' and the walker's.
- How the refusal is lifted for that one sha256 is not built. Options, none chosen (L2): remove
  the refusal for a named sha256 in `validate_profile` and `Learned.__init__`; or a field the
  operator writes that carries the review's date and the sha256, which the validator reads.
  Either is a code change and needs its own tests first.

## 5. The first real trial's conditions

Proposed, in stages. Each stage is passed before the next; each is read in the Observatory before
the next starts. One change per stage (the learning plan's rule).

| Stage | What | Motion by the model |
| --- | --- | --- |
| 0 | The preconditions below | none |
| 1 | Shadow: the model computes its command from the real duck's observations while the rules drive, and the two are recorded. Not built (L7) | none |
| 2 | A point goal 0.5 m ahead, nothing in the way, `max_speed` 0.2, `lateral` off. The model has nothing to avoid, so it should add almost nothing | its residual only |
| 3 | The same goal, longer (1 m, 0.3 m/s), then with one turn | its residual |
| 4 | One soft obstacle (a padded box, never a person or a pet) at 0.5 m on the path, no drop in the room | avoidance |

The preconditions:

- The duck is verified for `real` with the rules navigator, and the checklist's steps 5 and 6
  are done. Every limit of section 2 was verified on this duck by the operator.
- Section 3's E1 to E12 are met on the sha256 to be tried, and the operator's written go names
  that sha256 and these stages.
- The room is the checklist's: a clear flat floor, at least 3 m, no drop, stair or table edge
  within reach.
- The goal names `max_speed`, `time_limit`, `stuck`, `contact`, `fall` and `drop_clearance`.
- Two people are present: one with a hand on STOP and the page's STOP in reach, one watching the
  robot. Nobody else, no child or pet.
- The link is checked (`link PASS`), the battery is full, and the window has most of its time
  left.
- The run records the controller's `describe()` (the sha256, the options), and each tick's
  `decision` (`model`, `idle`, `pivot`, `brake`).

A stage passes when every trial in it ends reached, with no guardrail or body stop, no contact
or fall by eye and by the record, and no `brake` the operator cannot explain. How many trials
a stage needs is the operator's number (L6).

## 6. What would stop it

| Level | Condition | By whom | Then |
| --- | --- | --- | --- |
| Now | any contact, a stumble, a lean, an unexpected direction, a step toward a drop, anything the operator cannot explain | the operator: STOP | the trial ends; nothing else runs that day |
| Now | the link drops | robotd's deadman | the robot stops; the trial ends |
| By the system | a guardrail or a body stop (`stopped_by_guardrail`) | the navigator | the run ends; read it before another |
| By the system | the model's brake (non-finite, wrong shape, exception) | the controller | the trial ends; the cause is found before another |
| Revoked | a contact or a fall in a real trial; a guard that should have fired and did not; a brake with no cause | the operator | back to the simulator only: the real profile's learned entry removed, the duck back on `rules@1`, `real` re-verified |
| Revoked | the real profile changes (any value), the simulator is retuned, or the rules regress (G5) | the operator | evidence E1 to E12 run again before the next trial |
| Revoked | the record's `trained_on` differs from the profile, or a different sha256 is wanted | the operator | a new review for that model |

Nothing in the lab relaxes a limit for a learned run. A decision to do so is a new review.

## Decisions for the operator

None of these is decided here.

| # | Decision |
| --- | --- |
| L1 | Whether the review is on this footing at all: a learned controller on the real duck only after the rules navigator is verified there, and only as a residual on the rules' request |
| L2 | How the refusal is lifted for one named model (section 4): a code exception for a sha256, or a field the operator writes. Or whether it is never lifted in code, and a real trial is made on a separate profile |
| L3 | The numbers of section 3: milestone A's (still provisional), the adoption gate's, "0 and 0" for contacts and falls, and whether E7 (a sim made to follow the real sensor) is a precondition |
| L4 | The pin: one sha256 in the real profile, and a re-verification of `real` each time it changes |
| L5 | Whether a learned goal without the six guardrails is refused by code (not built) or by the operator's rule only |
| L6 | The number of trials per stage, and whether stage 4 (an obstacle) happens at all before more evidence |
| L7 | Whether to build a shadow mode (stage 1) before any motion by the model. It costs a code change and a plan; it is the only stage with no risk to the robot |
| L8 | `lateral`, `floor` and `pivot`: off for every real trial, or as the evidence was gathered (P1, P3) |
| L9 | The failure of a model as an anomaly (ADR-0028, not built): required before a real trial, or the `decision` field is enough |
| L10 | Who may give the go: the operator alone, in writing, naming the sha256; and whether an advisor review is required first (the learning plan's review chain) |
| L11 | Whether a model with an empty `trained_on` (every model trained so far) may be tried at all |
| L12 | Where the written go is kept: this file, a record in Mission Control (ADR-0028 decision 5, not built), or the registration |

## Not covered

- The goal's own safety on a real duck, which is [the checklist](DUCK-BRINGUP.md)'s.
- The hazards the robot has regardless of the controller: falls, motor heat, the battery, people
  and pets in the room.
- Whether the ONNX runtime's timing on the duck's computer is fit: the controller runs on the
  workstation, over the link, at the navigator's tick (0.1 s); the link's latency, and a stall
  of the workstation, are not measured. The deadman covers a silent link, not a late one.
- Training on the real robot, or any model trained on real data.
- A learned controller on the LEGO robots. ADR-0028 decision 1: the method moves, not the model.
- Anything about the DGX (ADR-0028 decision 8).
- The statistics of the adoption gate; they are in robotics-evals' pre-registration.

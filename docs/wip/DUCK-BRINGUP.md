# The duck's bring-up checklist

**Status:** draft, 2026-12-19, for the operator. Written for the real Microduck's arrival in one
to two weeks ([the macro plan](MACRO-PLAN.md), "The timeline around the real duck"). Nothing in
it has been run, and no robot was touched. It decides nothing: each open question is a decision
for the operator (the last section).

**Who:** every step that touches the robot is the operator's (AGENTS.md rule 6). "O" is the
operator. "A" is work an agent may do at a desk, never at the robot. A real profile value, a
`verified` and `allow_real_runs` are written by the operator.

## What is built, and what is not

The first goal on the real duck cannot be driven from Mission Control today. Two parts of the core
path do not exist for a real duck. The hand drive and STOP, and the measuring scripts, do.

| Part | State | Evidence |
| --- | --- | --- |
| The duck's `real` environment in its registration | built, `draft` | `robots/duck/registration.json` |
| The duck's real profile | built, `variants.real` is `{}`: every real value is the base's, most `assumed` | `robots/duck/profile.json` |
| The link (`outpost-runner link up`, `check`) | built; proven on stand-ins; no ssh was ever run to a duck | `libs/runner/src/outpost_runner/link.py`, `test_link.py` |
| The gate (`outpost-gate`) | built; run on the simulator only | `libs/runner/src/outpost_runner/gate.py` |
| Mission Control's `duck-real` adapter (hand drive, STOP, offline reasons, `allow_real_runs`) | built; tested on stand-in sockets only | `apps/mission-control/src/mission_control/duck_real.py`, `test_duck_real.py` |
| The measuring scripts (`outpost-runner measure walk`, `range`, `cpu`; `score-sheet`) | built; proven on the simulator and stand-ins | `docs/wip/REAL-DUCK-MEASURE.md` |
| The calibration record format and its repo test | built; no real record exists | RFC-0044 4.2, `libs/runfile/tests/test_calibration_records.py` |
| The host service's `real` driver for the duck | built (2026-12-19): the duck's gate is `connections.duck-gate`, a Unix socket's path; tested on stand-in sockets only, nothing run on the duck | below, N1; `libs/simhost/tests/test_real.py` |
| A navigator (`outpost-runner referee`) for a real duck | built (2026-12-19): the host service starts the referee for a `real` entry; no placement, no truth; tested on a fake NXT brick and stand-in hosts, never on the duck | below, N2; `libs/runner/tests/test_navapi_real.py`, `apps/mission-control/tests/test_real_core_path.py` |
| `verified` for `real` | not built, by design: the operator writes it | RFC-0046, CAT-5 point 4 |

### Not built, with what is missing (N1 and N2 are built: their rows say what was missing and what now stands)

| # | Not built | What is missing |
| --- | --- | --- |
| N1 | **Built (2026-12-19).** The duck's `real` environment through the host service | Was: `Real.up` knew only `nxt-web` and `ev3-gate`, `robotd` was no gate program, and `connections` could not name a Unix socket. Now: `up` reads the robot.json backend (`robotd` allowed on `real` only, `host.REAL_GATE_PROGRAMS`) and gives `robots.duck.connections.duck-gate`, the path of a Unix socket (`runfile.installation.PATH_CONNECTIONS`); `up` is refused `no_connection` when it is not named. Nothing is started and nothing is asked of the socket. Tested on listening stand-in sockets (`libs/simhost/tests/test_real.py`) |
| N2 | **Built (2026-12-19).** A navigator on a real duck | Was: the referee read a simulator's row and the service started none for `real`. Now: with `duck-robot`, `duck-depth` and `duck-map` also named (the link's forwards: `~/.cache/duck-real/duck.sock`, `duck-tof.sock`, `duck-map.sock`), the row has a host of the kind `real` (`outpost_host.host.RealHost`: those sockets and the gate, no truth, no simulator) and the service starts `outpost-runner referee` beside it with `--gate` the duck's gate. It places nothing (`by_hand`), samples no truth, `truth_connections` is 0, and the run's record says `real` (no simulator, `evaluator_truth.available` false, build `sim@real`); an installation that names the variant `sim` for the duck refuses the start. How a real run is judged: ADR-0022 (no truth-based verdict): the navigator's own end and the operator's tape and film (step 7.6). With only `duck-gate` named the duck is up with no navigator, as before |
| N3 | A `verified-real.json` and a way to write it | `verifyrun.write` refuses `real`; its summary shape (`check_summary`) names five simulator stages. What a real check holds is not defined (D7) |
| N4 | A command that prints the real profile's checksum | `python -m runfile.registry states` prints draft, verified or stale, not the checksum |
| N5 | Scripts for pivot creep, the turn floor, the stop distance, step height, stuck detection, ToF latency, battery sag | `outpost-runner measure` has `walk`, `range`, `cpu` only. The simulator's probes (`robots/duck/sim/probes`) assume the simulator |
| N6 | Reviewed protocols with tolerances for the duck | RFC-0044 section 7 leaves them out of scope. `docs/wip/ROBOT-DEFAULTS.md` 6.4 has drafts (D2) |
| N7 | How the lab stands the real duck up | I found no code that stands the real robot (a search for stand-up in `robots/duck/src`, the runner and Mission Control). In the simulator the duck is stood by the simulator's bring-up. The real way is Pollen's (robotd's `robot.policies` and `robot.skills` are open methods in the profile) |
| N8 | A shadow check of the robot-side guards on a real duck | `fall`, `contact`, `drop_clearance` for a run with no truth are proven against stubs only (`REAL-DUCK-SAFETY-REVIEW.md`) |

N1 and N2 were a gap in the core path; they are built (2026-12-19) and tested on stand-ins. Steps
1 to 6 below do not need them. Step 7, the first goal, does.

### Older documents that use names the code no longer has

`REAL-DUCK-LINK.md`, `REAL-DUCK-MEASURE.md`, `REAL-DUCK-SAFETY-REVIEW.md`, `REAL-DUCK.md` and the
duck-real section of `apps/mission-control/CONTRACT.md` say `lab-link`, `lab-gate`,
`lab-nav-server`, `lab-measure-*`, `lab-score-sheet`, a host file with `truth_port: null` and a
`duck-sim` twin robot. Checked against the code on 2026-12-19:

| Old | Now |
| --- | --- |
| `lab-link up`, `lab-link check` | `outpost-runner link up`, `outpost-runner link check` |
| `lab-gate` | `outpost-gate` |
| `lab-nav-server --host FILE` | `outpost-runner referee` (no host file: the host service starts it, N2) |
| `lab-measure-walk`, `-range`, `-cpu` | `outpost-runner measure walk`, `range`, `cpu` |
| `lab-score-sheet` | `outpost-runner score-sheet` |
| the `duck-sim` twin for `sim_first` | `duck-sim.json` is gone (f779733c); the simulator is the duck's `pollen` environment. What `sim_first` looks for now: not checked (D10) |

These documents were not edited here. Their content (what to look at, the room, the measuring
procedures) still stands and this checklist leans on it.

## The order

| Step | What | Who | Needs |
| --- | --- | --- | --- |
| 0 | Before the box is opened | O, A | nothing |
| 1 | Unbox and identify | O | step 0 |
| 2 | Network and the link | O | step 1 |
| 3 | The installation entry and Mission Control | O, A | step 2 |
| 4 | Read-only checks (no motion) | O | step 3 |
| 5 | The first motions | O | step 4 |
| 6 | Measure the real values | O | step 5 |
| 7 | The first goal from Mission Control | O | N1 and N2 built, step 6 |
| 8 | Write `verified` for `real` | O | step 7 |

Stop at the first step that does not pass. Write down what happened before going on.

## Step 0. Before the box is opened

| # | Action | Who | Command or file |
| --- | --- | --- | --- |
| 0.1 | Decide what is built before the duck is driven by goal: D1 | O | this file, "Decisions" |
| 0.2 | Review the protocols and tolerances of step 6 (RFC-0044 section 7 says each is reviewed with its tolerance before a session): D2 | O | `docs/wip/ROBOT-DEFAULTS.md` 6.4 |
| 0.3 | Keep the real work away from the simulator: the operator's duck simulator and the nightly use the machine's installation. Use a second installation file for the real sessions (proposed, not verified: `--installation FILE`, `$OUTPOST_INSTALLATION`) | O | `libs/runfile/src/runfile/installation.py` |
| 0.4 | Prepare the room: a clear flat floor, at least 3 m ahead of the robot, no drop, stair or table edge within reach; nobody else in it; a person for STOP | O | `REAL-DUCK-SAFETY-REVIEW.md`, "The room" |
| 0.5 | Gather: a tape and a ruler, a kitchen scale, a phone to film, a power-off the operator can reach (what stops the duck by hand: D9) | O | |
| 0.6 | Read the licence note: nothing from Pollen's meshes or files is copied into the repository | O, A | `robots/duck/NOTICE.md` |

## Step 1. Unbox and identify

| # | Action | Who | Record |
| --- | --- | --- | --- |
| 1.1 | Note the serial, which head IMU board is fitted (BMI088 on `zero3`, or LSM6DSV16X on `beta`: the repository does not say), the battery | O | the session's raw notes |
| 1.2 | Find the software on the duck: the `microduck` commit its robotd runs. The simulator and the navigator were built against `094d4bb4` (`microduck`) and `0daab160` (`microduck_rl`) in `robots/duck/sim/pollen-pins.json`. How to read the version on the duck: not known here | O | the session's raw notes |
| 1.3 | If it differs from the pins: stop and ask (D3) | O | |
| 1.4 | Weigh it on a scale, with its battery. Measure the footprint: the largest extent from the turning centre, legs in the stand pose, and the height (profile `footprint.radius_m` 0.083, `height_m` 0.272, both from Pollen's model) | O | step 6, row 11 |

## Step 2. Network and the link

All commands run from `libs/runner` with `uv run`, or its `.venv/bin`. The link is
`REAL-DUCK-LINK.md`'s, with the new names.

| # | Action | Who | Command |
| --- | --- | --- | --- |
| 2.1 | Put the duck on the LAN. Open ssh: the face button opens it for 30 minutes; over USB it lasts until reboot; the developer image keeps it open (RFC-0002 section 3.3) | O | the duck |
| 2.2 | Confirm ssh with a key and no password (the link runs with `BatchMode`). `microduck@duck` is the RFC's address: use the real one | O | `ssh microduck@duck` |
| 2.3 | See the ssh command without running it | O | `outpost-runner link up --host microduck@duck --dry-run` |
| 2.4 | Bring the link up, in its own terminal, with the gate on the forwarded robot socket | O | `outpost-runner link up --host microduck@duck --gate ~/.cache/duck-real/duck-gate.sock --restart-gate` |
| 2.5 | Ask once: `link PASS`, three times over a minute | O | `outpost-runner link check --host microduck@duck --gate ~/.cache/duck-real/duck-gate.sock` |
| 2.6 | Watch for the first findings: does robotd accept a second connection beside the gate's (the check opens one every 2 s)? Are `robot.health`, `map.status` and `tof.stream` the real daemons' method names? If a socket reads `DEAD` on a working link, say which | O | `REAL-DUCK-LINK.md`, "Not verified" |
| 2.7 | Learn when the window closes: the gate does not reconnect, and a new gate has no lease. Start each session with most of the 30 minutes left | O | |

Nothing moves in this step. The link asks read-only questions.

## Step 3. The installation entry and Mission Control

| # | Action | Who | File |
| --- | --- | --- | --- |
| 3.1 | The installation entry for the duck's `real` environment: a host service entry with `host`, no `scene`, no `spawn`, and `allow_real_runs` false (the default) | O, A | the real-session installation (0.3) |
| 3.2 | The entry brings the duck up (N1, N2 built, 2026-12-19): in the real-session installation, `robots.duck.connections` names `duck-gate` (`~/.cache/duck-real/duck-gate.sock`, the link's `--gate`), `duck-robot` (`~/.cache/duck-real/duck.sock`), `duck-depth` (`duck-tof.sock`) and `duck-map` (`duck-map.sock`), and the `environments` entry for `duck` in `real` has no scene and no spawn. The service starts nothing of the link or the gate (the operator's `outpost-runner link up --restart-gate`, step 2); `up` gives the gate and starts the referee. The by-hand route (a `duck-real` robot file) stays for the older documents | O, A | the real-session installation, `libs/simhost/README.md` |
| 3.3 | Whether the by-hand route and the duck's `pollen` entry can live in one installation: not verified. `duck_real.py` refuses a `duck-real` file on a machine whose installation runs the duck as `sim`. This is why 0.3 proposes a file of its own | O | |
| 3.4 | Keep `"allow_real_runs": false` until step 5 says otherwise. With it false, Mission Control refuses every goal run, drive and calibration on the real duck; STOP is never refused | O | `duck-real.json` |
| 3.5 | Start Mission Control. The robot reads offline, with the reason, until each part is up | O | `apps/mission-control/CONTRACT.md` |

## Step 4. Read-only checks, no motion

The robot is on a stand or on the floor, not moving. The duck is not asked to move.

| # | Check | Pass | Who |
| --- | --- | --- | --- |
| 4.1 | Mission Control shows the robot online. Carry it, put it down: the pose and the `picked_up` flag move. Stop the link: it goes offline with the reason | as said | O |
| 4.2 | The body's health: the battery's volts and percent, the loop rate (profile `loop_min_hz` 45), the hottest motor (`hot_c` 60), robotd's verdict. Read for a minute: does anything the stops read (`StopWatch`) look wrong for a robot at rest? | no false stop | O |
| 4.3 | The ToF stream: frames arrive; the rate (the profile's note says about 15 Hz) | frames flow | O |
| 4.4 | Radial or axial, and the sensor's pitch: the first measurement, read-only | see step 6, row 5 | O |
| 4.5 | Whether robotd's `move.source` names a client of ours (the gate's name to robotd is `robotics-lab-gate`): the "someone else drives" alarm needs it | named | O |
| 4.6 | The other doors: the face button, another client of robotd, the camera console. List what can drive the robot besides the gate | listed | O |

## Step 5. The first motions

Order matters. Each line is done only when the one before it passed. A person has a hand on STOP
throughout. The floor is clear for 3 m. The battery is full.

Setting `allow_real_runs` to true is the operator's, after the items of `REAL-DUCK-SAFETY-REVIEW.md`
that need no motion are ticked. The drive and calibration need it. Whether to set it before 5.3
or to review the motion items after: D6.

| # | Action | Stop path tested | Pass | Who |
| --- | --- | --- | --- | --- |
| 5.1 | Stand it up the way Pollen documents (N7). Let it stand for 60 s. Read currents, temperatures, the IMU's tilt at rest | none yet | stands; no alarm; tilt noted | O |
| 5.2 | STOP while it stands: the page's STOP, then "stop all". The answer says `confirmed` and the lease ends | gate STOP | `confirmed` twice | O |
| 5.3 | The smallest steps by hand, at the lowest speed (`locomotion.slowest_mps` 0.2): one second, then three. Hand on STOP, nothing within 1 m. A pure turn from a stand under `stand_turn.min_rad_s` 1.1 does nothing; Mission Control refuses it `422 stand_turn_below_floor` | gate STOP | it walks about straight; the gain is noted | O |
| 5.4 | STOP while it walks, at 0.2 m/s: the page's STOP, then the robot's own | gate STOP, walking | it stops; `confirmed` | O |
| 5.5 | The deadman: while it walks by hand at 0.2 m/s, end `outpost-runner link up` (Ctrl-C). Robotd's own 0.5 s deadman is the only stop (the gate cannot send one to a robot it cannot reach). Film it; note the time to stop. Nothing in the repository proves this | robotd's deadman | stops within about 1 s | O |
| 5.6 | The same with the ssh window closing, and with Mission Control closed. Bring the link and the gate up again after (a new gate has no lease) | deadman, lease | stops | O |
| 5.7 | A longer hand walk, 1 m at 0.2 then 0.3 m/s (`cruise_mps`), on the floor you cleared. Record it through Mission Control | all | no stop for nothing; no stop missed | O |
| 5.8 | Read the run in the Observatory: the tilt in every tick, the body signals, the anomalies (`observatory anomalies`). Do not go on until the run reads sound | | readable | O, A |

Never test a fall on purpose. Never put the robot near a drop before the drop checks are measured
(`REAL-DUCK.md` section 3).

## Step 6. Measure the real values

Each value is measured by a protocol and written in a record (RFC-0044 4.2): one file per
session, `robots/duck/calibration/real/<date>-<protocol>.json`, never read at run time. A repo test
checks its shape and that each value it names exists in the profile.

```json
{"protocol": "duck-walk-tape", "protocol_rev": 1, "date": "2026-12-30", "by": "operator",
 "robot": "duck", "units": ["<serial>"],
 "conditions": {"battery_v_start": 8.0, "battery_v_end": 7.8, "floor": "tiles"},
 "raw": "<where the raw data is kept>",
 "values": {"localisation.odometry.scale": {"value": 1.0, "stat": "median", "n": 5,
                                             "tolerance": 0.1}}}
```

The tolerance is the protocol's, copied in. The protocol names in the table are proposed. No duck
protocol is reviewed (N6, D2).

| # | Value (profile key) | Now | Procedure | Tool | Who |
| --- | --- | --- | --- | --- | --- |
| 1 | `locomotion.cruise_mps`, `slowest_mps`: the speed gain against the speed asked | 0.3, 0.2; no `provenance`; the simulator's gain is in `REAL-DUCK-MEASURE.md` | straight legs on a tape at 0.2 and 0.3 m/s, each floor type, five legs each | `outpost-runner measure walk --real --interactive --gate ~/.cache/duck-real/duck-gate.sock --speeds 0.2,0.3` | O |
| 2 | `localisation.odometry.scale` and `by_speed` | 1.0, `assumed`; "not measured on the real duck: no scale applied" | the same legs: tape over believed. See D5: where the correction lives | the same, or Mission Control's calibration card | O |
| 3 | `locomotion.stand_turn.min_rad_s`, `yaw_max_rad_s`, `kick_rad_s` | 1.1 `assumed`; 1.0; 1.2 | pivot from a stand at 0.9, 1.0, 1.1, 1.2 rad/s asked, five starts each; then five full turns by a mark at 0.5, 0.8, 1.0, 1.2: achieved against asked | by hand through the page's drive; no script (N5) | O |
| 4 | `locomotion.pivot.vx_mps` and the pivot's seven numbers | 0.0, `assumed`; the simulator creeps 0.27 m a turn | pivot on a mark, measure the drift per full turn | by hand (N5) | O |
| 5 | `sensors.tof8x8.mount.pitch_offset_deg`, `range_kind` | 3.0, axial, `assumed` (mapd's own) | a flat vertical board square to the standing duck at 0.25, 0.5, 0.75 m; head in the walking pose | `outpost-runner measure range --socket ~/.cache/duck-real/duck-tof.sock --tape-m 0.5 --rows 0-5` (read-only) | O |
| 6 | `sensors.tof8x8.range_m`, accuracy, latency; `emergency_mm` 150, `reflex_ahead_m` 0.30 | 4.0 m; none; 0; stop distance unmeasured | a grey (17 %) and a white card at 0.5 to 2.0 m: the share of valid zones; latency by film against the stream's stamps; stop distance at 0.2 and 0.3 m/s, five repeats | by hand (N5); `ROBOT-DEFAULTS.md` 6.4 a, b, e | O |
| 7 | `robot_guards.fall_tilt_deg`, `fall_s` | 45, 0.5, `assumed` | the IMU's pitch and roll over every walk of step 5 and 6 (the run records it each tick); a hand-held tip. Never a fall | the Observatory run; `score-sheet` "trunk tilt" rows | O, A |
| 8 | `health.battery_min_pct`, `battery_low_s` | 15, 10, `assumed` | percent and volts at rest, walking, and the sag in a step. Running it down to brown-out on the floor: D8 | the run's body signals | O |
| 9 | `joints.limits`: `current_ma` 900, `current_s`, `tracking_rad` (null), `hot_c`, `loop_min_hz`, `loop_slow_s` | `assumed`; from Pollen's code, not the robot | read the currents, tracking error, temperatures and loop rate over the recorded walks. The profile names `sim/probes/body_limits.py` for this; whether it reads a real run: not verified | the Observatory; the probe | O, A |
| 10 | `control.deadman_s` | 0.5 | the time to stop in 5.5 | the film | O |
| 11 | `footprint` (`radius_m`, `height_m`), mass | 0.083, 0.272 from Pollen's model | tape and scale | by hand | O |
| 12 | `anomalies.*` (the head's walking pose, stale-stream seconds), `localisation.fix`, `closure` | `assumed`, from the simulator's recordings | record walks and read which anomalies fire and whether they are right (`REAL-DUCK.md` section 7, item 3) | `observatory anomalies` | O, A |
| 13 | CPU of mapd on the board | none | four 120 s runs, map off and on, standing and walking | `ssh microduck@duck python3 - --seconds 120 --label map-off-standing < libs/runner/src/outpost_runner/measure_cpu.py`; not verified that the duck has `python3` | O |

Not for the first goal: the camera (the navigator refuses `go_to_object` and `inventory` without
one; point goals work), drop and step checks (`cliff.py`, `side_drops.py`: tuned on simulated
ranges, re-checked at a real edge from 0.6 m, slowly, only after the first goals), bar height,
stuck detection on carpet. Until then no drop is reachable.

### What a measurement does to the profile

RFC-0044 section 5, in order. The operator writes each change.

| # | If | Then |
| --- | --- | --- |
| 1 | the value is within the protocol's tolerance of the profile's | its `provenance` becomes `real-measured`; no number changes |
| 2 | it is outside | the real value goes into the **base** profile; derived values are recomputed in the same change (`min_passage_width_m` follows `footprint.alert_m` and the plan loss); a model whose `trained_on` holds it is marked |
| 3 | after 2 | the simulator follows: retune once against the whole session, accepted only if every value measured before still agrees in tolerance. The duck's retune is a recorded patch in `robots/duck/sim/patches/` |
| 4 | the simulator cannot follow | the simulator's value goes in `variants.sim`, with a `why` |

[The macro plan](MACRO-PLAN.md) said the measured values go "into its `real` variant"; RFC-0044
section 3, position 2, and section 5 put a differing real value in the base. They disagreed (D4).
**D4 decided 2026-12-19 (the operator): RFC-0044 section 5 holds**, the base profile, as the table
above says; the macro plan's timeline point 3 is corrected to match.
Any change to a value makes the duck's `pollen` environment read "verified, profile changed
since", so it is re-verified with `make test-core-path ROBOT=duck ENV=pollen VERIFY=1`, which
needs the operator's duck simulator down.

## Step 7. The first goal from Mission Control

Needs N1 and N2 (built, 2026-12-19: on stand-ins, never on the duck), the values of step 6 in,
and the operator's go.

| # | Action | Who | Where |
| --- | --- | --- | --- |
| 7.1 | The real environment up through Mission Control: the environment chosen, `up` (N1 and N2 built: the gate and the referee come from the entry) | O | Mission Control |
| 7.2 | `"allow_real_runs": true` for this entry, and Mission Control restarted. To undo: false, restart | O | the installation or `duck-real.json` |
| 7.3 | Rehearse the same goal in the duck's simulator with `sim_first`. What the rehearsal looks for now: D10 | O | Mission Control |
| 7.4 | The goal: a point 0.5 m ahead on the cleared floor, the site's dock where the robot stands. Guardrails named (proposed): `max_speed` 0.2 (below the simulator's cruise until the walking is seen on this floor), `time_limit`, `stuck`, `contact`, `fall`, `drop_clearance` | O | the goal |
| 7.5 | Hand on STOP. Start the goal. Watch the Observatory's live page | O | |
| 7.6 | Read the run: the profile it ran (its checksum), `not_enforced` (with no truth: `no_go_area` is not enforced), the guardrails that fired, the anomalies, where it ended against the tape (there is no truth: a tape mark and a film) | O, A | the Observatory |
| 7.7 | A second goal only after reading the first. Then one at 0.3 m/s. Then a goal with a turn | O | |

The first goal passes (proposed) when the run reached its goal within the profile's
`goal_tol_m` 0.15 by tape, no guardrail or body stop fired, and the run reads sound in the Observatory.

## Step 8. Write `verified` for `real`

Only the operator, after a goal driven on the real robot from Mission Control (RFC-0046, CAT-5
point 4; AGENTS.md rule 6). No code writes it: `verifyrun.write` refuses `real`, the Makefile and
`test_core_path.py` refuse `ENV=real`, and the nightly cannot re-verify it.

| # | Action | Who | File or command |
| --- | --- | --- | --- |
| 8.1 | The profile's values are final. A value changed after the goal makes `real` read stale at once | O | `robots/duck/profile.json` |
| 8.2 | The goal's Observatory run key, from step 7 (`duck/<scene>/<run>`: a relative name, never a path, an address or a port) | O | the Observatory |
| 8.3 | The merged real profile's checksum: `runfile.catalogstatus.profile_sha256` of the real variant's merged profile. No command prints it (N4) | O | |
| 8.4 | `verified-real.json` beside the registration: `summary`, `robot`, `environment`, `stages`, `commit`, `profile_sha256`, `date`, `run_keys`, no other field. The stages for a real robot are not defined (N3, D7) | O | `robots/duck/verified-real.json` |
| 8.5 | In `registration.json`, `real` becomes `{"status": "verified", "verified": {"at", "by", "commit", "profile_sha256", "check"}}` with `check` the file name of 8.4. `by` names the operator and the run | O | `robots/duck/registration.json` |
| 8.6 | Check it reads `verified`, not `stale` | O | `python -m runfile.registry states robots/duck/registration.json` |
| 8.7 | Commit with the run key in the message | O | |

A draft is a warning, not a lock: Mission Control drives a draft environment too.

## Decisions for the operator

None of these is decided here.

| # | Decision | What it blocks |
| --- | --- | --- |
| D1 | N1 and N2, the duck's `real` on the core path: **built** (2026-12-19, branch `real-core-path`), on stand-ins; the operator reviews them before step 7 | step 7 |
| D2 | Review each protocol and its tolerance before the session (the drafts: 10 % for speeds and turn rates, 10 ms for latency, drift within 30 % across two runs) | step 6 |
| D3 | If the duck's software differs from Pollen's pins: re-pin, update the simulator, or run on the difference | steps 1 and 6 |
| D4 | A differing real value: the base (RFC-0044 section 5) or `variants.real` (the macro plan)? **Decided 2026-12-19: the base**; the macro plan is corrected | step 6 |
| D5 | The odometry correction: robotd's own `[odometry]` table on the duck, or the profile's `odometry.scale`? The profile's text says a scale there would apply twice if robotd already scales | step 6, row 2 |
| D6 | When to set `allow_real_runs`: before the motion items of the safety review, or after | step 5 |
| D7 | What a real `verified-real.json` holds: the stage names for a real robot (placement is by hand, there is no bring-up by code) | step 8 |
| D8 | Whether to run the battery down to brown-out on the floor for `battery_min_pct` | step 6, row 8 |
| D9 | What stops the duck by hand (a switch, the battery, Pollen's own control), who holds it, and whether a second person watches | step 5 |
| D10 | What `sim_first` rehearses against now that the duck's simulator is an environment of the same robot | step 7 |

## Not covered

- This is not a hazard analysis. The duck's falls, motor heat, the battery, a child or a pet in the
  room, the Wi-Fi: add them.
- Nothing was run to write this. The link, the gate, the adapter and the scripts were read, not
  tried on a duck.
- How robotd, mapd and tofd answer on a real duck (method names, a second connection, a frame's
  shape) is unverified.
- The Pi's own software, Pollen's image and its update path.
- The camera and object goals.
- The learned controllers: [the safety review](LEARNED-REAL-SAFETY-REVIEW.md). Until it is done,
  the duck runs the rules navigator only.

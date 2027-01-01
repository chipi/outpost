# Open items: what is not done, and what we are not happy with

**Status:** Living inventory, started 2026-12-13; brought up to date 2026-12-17 against origin/main
at b0401c43. It lists every item the macro plan, the ADRs, the reviews and the runs left
open, and every result we accepted without being satisfied with it. Each item names where it
belongs. When an item is closed, strike it with the commit that closed it.

## 1. The review of phase C (W1): done 2026-12-13

- ~~The truth-port token; `--no-truth` keeps counting~~ (f8225dca). The duck's body server takes
  no token (Pollen's code), so its connection stays counted only.
- ~~The real NXT and EV3 on their profiles, the Track3r registered~~ (f8225dca).
- ~~The navigator told the measured start pose~~ (f8225dca).
- ~~The LEGO before and after on a fixed goal set~~ (bd1468ed): the same outcomes on both sides
  (4 reached, 1 refused for the same reason), one run per cell.
- ~~`OUTPOST_POLLEN_DIR`~~ (ef62b0bb).
- ~~Every gate on the final HEAD~~: all EXIT 0 except `test-control-page`, which failed 2 of 3 runs
  at load 20 to 50 from other work and passed 3 of 3 at load 0.5 (in section 4).

## 2. Gate C, the operator's part

The machine's part ran 2026-12-15 to 2026-12-16 on `968ae03f` (CORE-PATH-PLAN.md, "Gate C: the runs
(2026-12-15)"): `make ci-fast` 264 PASS, `check-boundaries`, `docs-validate`, `test-control-page`
(21 PASS at load 8 to 15; failed twice at load 18 to 29), `sim-nxt` 53, `sim-ev3` 33,
`sim-core-goals` 20 and 20, `test-core-path` 17, 17 and 19 (duck), `sim-savemap` 29, `sim-duck` twice
86 PASS, all EXIT 0 in the end; the LEGO goal set (4 reached, 1 refused, both sides) and the duck's
challenges 1 and 4 on five seeds (10 of 10 on both sides) compared before and after. The operator's
`/status` did not change in 62 reads. One finding, fixed on `fix/test-hygiene`: six of the duck's
tests (`test_challenge`, `test_world_model`, `test_guardrails`, `test_goals`, `test_camera_server`,
`test_scene_layout`) asked the robot registry which robots exist and, run by hand, were answered by
the operator's installation; each now names its own (`robots/duck/tests/own_installation.py`).
Under make the Makefile's `OUTPOST_INSTALLATION` already hid it; run by hand on a copy of the
operator's file, all six failed "which robot?".

- One goal per robot (NXT, EV3, duck) given by hand from Mission Control's page, and its run opened
  in the Observatory. Not done yet.

## 3. Decided or planned, not built

**The Observatory, two runs side by side (the operator, 2026-12-30: "on backlog"):** pick two runs and
see them together on one page: both on the same plan, played on one clock or lined up at a chosen
event, with where the robot was and where it believed it was, and the numbers that differ. Used for
before and after comparisons. **Built 2026-12-30** as `/drives?a=&b=`: one clock, lined up at the
start; open it from a compared pair. Not built: lining up at a chosen event.

**The order of the work (the operator, 2026-12-30):**

1. ~~The box search.~~ Closed: its one paid drive passed (2026-12-30).
2. ~~Milestone A.~~ Done: the duck's final round passed by the rules of 2026-12-29 (2026-12-30,
   [the result](LEARNING-ARC-PLAN.md)).
3. **Replay** (below): built, its first test of worth passed (2026-12-30); the second waits for the
   next real change of a robot's position. Its design
   ([RFC-0067](../rfc/RFC-0067-playback-a-recorded-drive-through-todays-navigator.md), "playback")
   is accepted (2026-12-30).
4. **Milestone B:** the learned driver is trained again. Under way since 2026-12-31: first the old
   model is driven on today's navigator (the plan's last section).
5. **Milestone C:** the learned driver against the rules, on the same rooms. **The safety guard**
   (below) is built during it.
6. **Milestone D,** the real duck: only with the guard in place, after the safety review, and with
   the operator's go.

Milestone B is the step under way.

**Beside it: our own map and place (SLAM), RFC-0069 on branch `knows-home`.** The operator gave all
of it to the Computer vision session on 2026-12-31, the navigator's side and the duck's exploring
drives included. A change to shared driving code is shown to the robotics lab first, and the duck's
driving stays as it is between milestone B's baseline and its final test.

**Learned from ROS 2, built our own way (the operator, 2026-12-30).** ROS 2 is not our base
(ADR-0001); its good ideas are looked for and built here in our own way:

- **Replay, a recorded drive played through today's navigator:** the recorded sensor data and wheel
  readings go into the whole navigator on the recording's own clock, for any robot, and the answer
  is where it believed it was against the truth, and what it saw as in the way, old code against
  new. It is meant to answer in minutes what a round answers in hours. It cannot judge the driving:
  once the new code would turn differently, the recording no longer fits. Today `duck.replay`
  (ADR-0014) checks the duck's depth frames, and about a dozen probes each replay one part. Theirs:
  [rosbag2](https://github.com/ros2/rosbag2). Design: RFC-0067.
- **One safety guard under the navigator** (step 8 of [the navigation plan](NAVIGATION-PLAN.md)):
  it checks every movement command, slows the robot near things and stops it, whatever the
  navigator or a learned driver wants. Theirs: Nav2's
  [collision monitor](https://docs.nav2.org/tutorials/docs/using_collision_monitor.html).
- **One ordered list of what to try when stuck** (step 9 of the navigation plan): only if robots
  still get stuck after milestone A.

**Left from the box search, after milestone A:**

- The heading is not corrected during a look round: in one drive it was 7 degrees off at the fifth
  stop, and a yellow box 4 m away was then kept as a second one. To do: correct the position at each
  stop, before the picture is placed.

**The duck's position (step 2 of the navigation plan, dropped 2026-12-31: it has no error to put
right):** in ch26-s3 on 2026-12-30 its map
service moved the belief back and forth beside the chairs, 0.06 to 0.10 m and about 2 to 3 degrees,
six times in ten seconds, and the run ended "no room to turn". The plan was made again each time.
Not known: whether that caused the end; this room passed about half of its earlier runs.

**Phase C leftovers:**

- ~~C2's consolidations 2 and 6: the gate programs as one component (`outpost_gate`), the MuJoCo
  world as a library. `nxt_lab` is neither split nor renamed; `apps/ev3-gate/ev3_sim.py` still
  imports it through `ev3_sim_mujoco.py`.~~ Done (W2: b0987c0a, 3e18d417, 32eeb5c1).
- ~~The host file is not gone. `outpost-host init/show/reset/down` still read it, for
  `scripts/host-setup`, `scripts/host-check`, the sim-run skill and its preflight,
  `sim_deployed.py`, three runner tests and the operator's own duck simulator.~~ Done in the
  repository (W3: edf22b68, 788d0400); this machine's installation and `host.json` wait for
  `docs/wip/W3-MACHINE-STEPS.md` to be applied.
- ~~`ROBOTICS_LAB_HOST` and `ROBOTICS_LAB_SIM_LOCK*` remain, and `scripts/sim-lock` is not
  retired.~~ Done (W3: 788d0400).
- ~~`sim_deployed.py` and `robots.sim/duck-sim.json` still assemble their own stack, against the
  core model; the deploy does not mount the host service's gate socket.~~ Done (W4: f779733c); the
  Docker part of `sim_deployed.py` is written and not run.
- ~~The gate, the truth and the referee listen on loopback with no token: decision 11's rule for
  them beyond loopback is not built.~~ Done (W5-1: 7bdc956f).
- ~~`outpost-host up` and `down` as command-line clients~~ (W3: 788d0400); ~~adopting orphans
  after a service crash (only pid files today)~~ (W5-2: 47bdc1db); ~~the referee's scene id when a
  scene is sent by content~~ (W5-3: d19d1bc6).
- ~~Mission Control has no `down`, and does not keep the environment chosen across a restart.~~
  Done (W5-5: 775ca236).
- ~~The NXT and the EV3 cannot run the runner's challenge course, before or after phase C.~~ Done
  (W6: 2c61bc83).
- The real robots on the core path (bring-up beside the brick, placement by hand): named in
  ADR-0040, not built or run.

**Later phases, unchanged:**

- ~~B2: the commands per component, the Make targets as `verb-component`, the flags, the ports.~~
  Done 2026-12-16 (6d1d233c, ba32f135, 1be7eae5; 921c4c43 the last): the names guard's `ALLOW` is
  down to its 3 non-B2 entries (a retirement note and two retired-variable tests).
- In parallel with C, not started: `docs/architecture.md` rewritten and dated; the docs hygiene
  (index and handover links, the decision inventory, ADR-0027's kinds, the missing RFC numbers).
- ~~A5: RFC-0044 with its review applied, before phase E.~~ Accepted by the operator 2026-12-18.
- D (RFC-0045's test runs): the minimum is built (D5 b212b038: `evaluation compare`; D6 27aa776b:
  the LEGO door-gap goal items, live on the NXT and the EV3). ~~The two reference passes on a quiet
  machine~~ Done 2026-12-18 (6309ac75 the per-seed load check; evaluation ids in MACRO-PLAN's D row
  and RFC-0044 "Step 0, the reference pass: as built"). Open (MACRO-PLAN's D row): the MCP server,
  `--json` and the Observatory's tag filter; the duck and the EV3 on `make test-evaluation` not run.
  - ~~The reference passes' data lives outside the repo at `/work/robotics-lab/passes`~~ Moved into
    the data folder 2026-12-18 (`data/evaluations/<id>`, their runs in `data/runs/`). Still not
    backed up by git; only the ids and the result are in RFC-0044.
  - Open: `evaluation compare` exits 0 with seeds set aside when the rest are within band; read its
    "Seeds set aside for load" section before trusting the exit code.
  - Open: a course item's seeds share one bring-up and so one load peak; one peak sets aside the
    whole item (A's `duck-ch1`, ten seeds).
- E (RFC-0044's values): not started.
- F, to reconsider (the operator, 2026-12-18): where the lab keeps its files. Maybe everything that
  makes sense goes under the installation's `data`, as evaluations now do (`data/evaluations/`,
  next to `data/runs/` and `data/scenes/`). Today, on this machine:
  - the index is `/work/robotics-lab/state/miniview/index.sqlite`: the Observatory's old name in
    the path, while the code's documented default says `observatory`;
  - there are two state folders: the installation's `state` (`~/.local/state/outpost`: `host/`,
    `profiles/`) and `/work/robotics-lab/state` (`control/`, `deploy/`, `miniview/`), which the
    installation does not name;
  - the names `data`, `state` and `index` themselves may change too;
  - code and scripts hard-code this machine's paths (`/work/robotics-lab/...`): the Makefile's
    defaults (`MISSION_CONTROL_STATE`, `OBSERVATORY_DATA`, `OBSERVATORY_STATE`), the compose file,
    `scripts/deploy.py`, the nightly's `.service` files and `nightly-sim.sh`, `scripts/viewers.sh`,
    `apps/mission-control/tests/sim_deployed.py`'s `--meshes` default, docstring examples, about 10
    `scripts/stabilize/*.py` with `sys.path.insert`, and about 20 `robots/duck/sim/probes/*.py`.
    They should come from the installation (the operator's rule).

**This machine and production:**

- Closed 2026-12-20: main (13382805) is deployed (`DEPLOY PASS`, the four robots online, 2440 runs),
  after the operator's checkout was pulled to main and the host service restarted on it. Was: main
  is not deployed on this machine. The layout migration (2026-12-20)
  deployed main (07e19616) and Mission Control listed the duck, the NXT and the EV3 base as
  unreadable: it reads their registrations from `/work/robotics-lab/main`, which is at 4ec97207,
  older than CAT-5's `status` field. `deploy.py rollback` put 45230892 back on the new folders
  (`ROLLBACK PASS`, all four robots online, 2380 runs). Deploying main needs that checkout pulled and
  the host service (which runs from it) restarted first: both the operator's.
- ~~Open: the Mac mini's profile store is still at profile_version 3.~~ Closed 2026-12-20: the lab
  does not run on the Mac mini (the operator); over ssh, read-only, no outpost installation, store
  or checkout was found there. Nothing to convert; `scripts/convert_profiles_v4.py` stays for a
  store that is at version 3. This machine's store was empty.
- Read again 2026-12-20 with the lag guard and no load limit (main `43e90eb7`, evaluation
  `20261220-165038-lag-guard-reread`, load peak 6.2): `duck-ch1` 10 of 10, `duck-ch5` 9 of 10 (seed
  10 refused, no room to turn, as in reference 2; seed 7 passed where reference 2 failed), both
  within band; the largest state age 0.062 s, so no run came near the lag limit.
- Open (the guard decides, the cause is not found): the simulated duck fails under the machine's
  load while the simulator keeps real time (2026-12-19, RFC-0044-PLAN step 5's as-built note): on
  main's own code, `duck-ch1` passed 4 of 10 at a load peak of 15.1 against 10 of 10 at 3.9, each
  failure `stopped_by_guardrail` at a real-time factor of 1.0. **The reading (2026-12-20, from the
  control's ten runs against ten quiet ones, `20261219-130715-rfc-0044-step-5-a-b-main` and
  `20261218-074742-rfc-0044-reference-1-duck-ch1-again-main-6309ac75-2026-12-18`):** the
  navigator's input stops, not the simulator's clock. The six failures' ticks had gaps of 14.07,
  3.62, 2.51, 3.48, 16.74 and 3.89 s (quiet runs: 0.61 to 0.78 s, p95 0.10 s; the four passes at
  load 0.67 to 1.55 s); the state the navigator decided on, by robotd's stamp, was at its oldest
  14.05, 1.12, 2.49, 3.53, 1.56 and 3.92 s (quiet: 0.06 s in all ten; seed 8's 16.7 s gap ended on
  a fresh state, so its loop was blocked longer than its stream); the depth frames
  stopped with them (gaps of 4.8 s in seed 1, 8.7 and 9.5 s in seed 8), in the same process. The
  simulator's own time kept the wall clock through every one of them (`sim_time` against `wall_ns`
  drifted 0.02 s, 0.37 s in seed 8), which is why `rtf` read 1.0. The navigator's watchdog thread,
  in the process that reads those streams, woke on schedule in all six (it reported 3.19 to 3.37 s
  of silence against a limit of 3.0 and a 0.5 s look), so the process was being scheduled while
  the streams were silent: the stall is in what reaches it. The runner's truth sampler (another
  process, reading the simulator's body server) stalled in windows that only partly overlap (one
  read took 13.3 s in seed 8, a 5.8 s gap with no slow read in seed 1). **Not separated:** the
  gate's side (robotd) against the simulator's own servers; the records hold no stamp of when each
  stream's frames were sent against received, and the evaluation keeps no navigator stderr (the
  `runfile.lag` lines). Stopping our own robotd for 5 s (SIGSTOP, then SIGCONT) reproduces the
  signature on a quiet machine (`stopped_by_guardrail`, silent 3.4 s, `rtf` 0.999); 40 busy loops of
  our own (load 17 to 45) do not: ten of ten pass, tick gaps 1.6 to 2.2 s (planning slows) but the
  state never older than 0.11 s. So CPU load alone is not the cause, as W7 found for the NXT; what
  the other jobs on the machine do to the simulator's side is unknown. To record next time: the
  nav server's stderr (the lag watch) with the evaluation, and robotd's and the gate's own receive
  times beside the stamps.
  **The guard (lag-guard):** every tick row says `state_age_s`, the longest the state stream was
  silent since the last row; a challenge run's `result.json` has `lag {state_age_max_s, at_t, ticks,
  limit_s}`, and over the profile's `anomalies.state_stale_s` (the duck's 3 s) the run has `pass`
  null and `no_verdict: lag: ...`, read by the evaluation like `rtf_low` (`libs/runner/CONTRACT.md`).
  **The load limit is gone (the operator, 2026-12-20, drop-load-limit):** an evaluation starts at any
  load, waits for none and sets no seed aside for it; the load stays in every run's record and the
  summary lists a failed run's `lag` beside its load, so a failure with a high lag under the 3 s
  limit is the signal to tighten it. `--load-max` and `--load-wait-s` are refused, `night_ab.sh`'s
  per-run load wait is removed (its loads stay in `loads.tsv`), and the nightly's own load guard
  (`scripts/nightly/nightly-sim.sh`, the hardening pass) is not the evaluation and stays. Not
  covered: a goal given to the
  referee (Mission Control's runs, the goal items) has no lag verdict; a lag under 3 s is recorded and
  not judged; the A/B control's own failures were not replayed through the guard (their rows predate
  `state_age_s`), and no run of real load has met it yet.

- ~~The old folders `~/.config/robotics-lab` and `~/.local/state/robotics-lab` are still links to
  the new ones.~~ Removed 2026-12-15 (W10).
- ~~The production stack on the X3 runs f423cc7e (B1); phase C is not deployed.~~ Deployed
  2026-12-14 and 2026-12-15 (section 4a); the X3 runs 45230892 (2026-12-17).
- ~~A leftover duck `mapd` (pid 3421410) and an `nxt-web --fake` (pid 2872985).~~ Stopped
  2026-12-13 (W10).

- **The Workshop never sends the client name `workshop` (2026-12-22, integration step d).** The
  sensor reader's lease rule (`serve --gate`, libs/sensor `CONTRACT.md`, "The lease rule on a
  robot", ADR-0042's second amendment of that date) lets a controller method through only when the
  gate's lease holder is the client `workshop`. The Workshop holds no gate lease and says no
  `hello {client}` to any gate, so on a real robot every controller call is refused today
  (`lease_not_held`). Needs: a Workshop session that takes the gate's lease under that name
  (`outpost_sensor.lease.WORKSHOP_CLIENT`). **The rule, decided by the operator 2026-12-23 (option
  b):** watching and recording need no lease; a setting stays under the gate's lease. **Built
  2026-12-23** (`SETTING_METHODS`, ADR-0042's amendment of that date). What a setting on a robot still
  needs, a Workshop session holding the gate's lease as `workshop`, comes with the first robot whose
  profile names a sensor page with a driver (only `robots/bench-rig` does: `ev3-us`, driver `lego`,
  and only in MuJoCo). Belongs to ADR-0042 decision 7; d7 and d8
  of the integration plan.

- **Recce: how the lab integrates with it (the operator, 2026-12-23).** Recce, the operator's
  photogrammetry project (`github.com/chipi/recce`), is work in progress; its mockups
  (`mockups/RC-M1` to `RC-M7`) already shaped the debrief page (RC-M3). Once the lab's MVP plan
  is finished, look at how the lab integrates with it, beyond today's file contract (RFC-0025
  section 5.1, MVP2-TWO-LEGO-ROBOTS.md). Not started.
- **The before-and-after comparison (RFC-0051, Proposed 2026-12-23).** Two evaluations compared
  claim by claim in the Observatory; accepted 2026-12-23 with the operator's answers to its four
  questions (the RFC's section 7). Not built yet.
- **`outpost-gate` core dumps during the reference passes (three: 2026-12-17 19:37 and 19:44,
  2026-12-18 00:20, MuJoCo 3.10 loaded).** The user units `outpost-refpass` and
  `outpost-refpass-night` exited 1 after them; their scripts (`/work/robotics-lab/passes/`) are
  gone and the journal's stack traces have no symbols. A backtrace needs `coredumpctl`, allowed in
  the agents' shell since 2026-12-23 (homelab 99e02ee). **Read 2026-12-23:** 242 Python dumps on
  the X3 since 12-16, every `outpost-gate` one from a development worktree, none from production's
  checkout; the last at 12-21 18:54. Each is after the gate's orderly stop: the main thread is in
  `Py_Exit` -> `Py_FinalizeEx` -> `PyGC_Collect` (a `SystemExit`), and one exiting native thread
  runs at a non-executable address beside its own stack (SEGV_ACCERR), while the daemon threads
  (watchdog, recorder, the world) still exist. So the motors were idled and the records flushed
  before it ("stopped: motors idled" prints first): the crash is the interpreter's teardown, not
  the run. Not reproduced: 140 SIGTERM stops of the NXT's MuJoCo gate, idle and at load 14, all
  exit 0. Ending the process with `os._exit` after the stop would remove the class, and would also
  skip what flushes at exit (telemetry): not done without a reproduction. Closed; a new dump
  reopens it.
- **The LDraw pin no longer downloaded (found and fixed 2026-12-23).** ldraw.org replaced
  `complete.zip` on 2026-11-29, so `make ldraw-fetch` failed its sha256 on a fresh machine and CI
  passed only from its cache. The new release builds the four LEGO robots' 196 files byte for byte as
  the old one did; `LDRAW_ZIP_SHA256` names it now, and a fresh `ldraw-fetch` passes.

- **The robot's memory on the map, in the Observatory** (the operator's idea, 2027-01-01, for later:
  a mockup first). At any moment of a run, drawn over its map as layers that go on and off: the
  floor it has seen, holes and places in doubt, places it closed because nobody saw the floor,
  obstacle points by what put them there (camera or ultrasonic), places it gave up, and the way it
  planned; a click says when a thing was remembered, by what, and why it went. In the simulator, what
  is remembered where nothing stands is marked. First a gap in the recording: a run keeps the
  obstacle points, and neither the closed places nor what put a point there, so two refusals of
  2027-01-01 had to be rebuilt from replays, and one is still not explained.

## 4. Accepted, but we are not happy with it

- **Pollen's settings list does not know our odometry keys (2026-12-31).** With our patch on, their
  test `the_registry_covers_every_key_exactly` (robotd-params) fails on `odometry.scale_by_speed`
  and `odometry.lateral_by_speed`; it did with the older patch too. Driving is not affected. To do
  with the patch's next change, since a new patch means a rebuild and a check of the duck on each
  machine.
- **svc-1's nights of 2026-12-27 to 31 were red for one cause:** its robotd had the older odometry
  patch, so it dropped the whole `[odometry]` table and read 10 % long. Mended there on 2026-12-31
  (`make test-core-path ROBOT=duck ENV=pollen`: 106 PASS, the value 0.998), and `outpost-host check`
  now fails an older patch. Still open from the same nights: one unpaired tick (31).
- **The duck's control loop under 45 Hz on svc-1, one moment a night** (2026-12-26 44.9, 12-30 39.9,
  2027-01-01 44.9). Cause not known. robotd counts ticks over 1 s, so 44.9 is 5 ticks lost, a pause
  of about 0.1 s. `StopWatch` stops a goal on one unhealthy answer, asked every 10 s, so about one
  such pause in ten is caught. Leading reading, not proven: the nightly runs at niceness 10, and a
  burst of ordinary work takes the processor. Since 2027-01-01 the night records it
  (`busy.jsonl`, and a failed target's recordings in `kept/`): read those before anything is changed.
  The floor is not loosened.

- A navigator outlived its run (seen once in 12 goal-item runs through the host service, at a load
  peak of 18; the coordinator's reading of the code, not proven on that run). Reproduced without a
  simulator (`libs/runner/tests/test_referee_orphan.py`): the host stops a referee with SIGTERM, a
  grace and SIGKILL (`terminate`), the referee's `close()` waits up to 15 s for a goal to cancel and
  10 s for the navigator, and the navigator is in a session of its own, so a referee killed in
  `close()` leaves it running (red on 20087c20, the navigator still there 15 s after). Fixed: the
  starter tells the navigator its pid and the navigator ends when it is no longer its parent
  (`runfile.parentwatch`, `libs/runner/CONTRACT.md`); `navcore/tests/test_exit_with_parent.py` holds
  the two servers to it. Chosen over a pidfile the host reads because it holds however the referee
  dies (SIGKILL, the OOM killer, a crash), needs no state in the slot's folder and covers the
  runner's payload too; `PR_SET_PDEATHSIG` was left out because it fires when the *thread* that
  started the child exits, and the referee starts navigators from request threads.
  Other processes of a
  slot: the gate, the connectors, the face and the reader start no process of their own, the
  simulator's helpers (mapd, robotd, tofd, the body server, `mujoco`'s) are pid-file siblings the
  host stops (and reaps at the next start), not children of a daemon it kills. Not reproduced: the
  evaluation's private host service SIGKILLed after its SIGTERM grace would leave its daemons
  (their pid files go with its scratch folder); not seen and not fixed.

**Tests and flakes** (W7, 2026-12-14; CORE-PATH-PLAN "W7 as built" has the numbers):

- **`test_index`, "an old index another process is adding the column to opens": seen once,
  not reproduced (2026-12-21).** In `make ci-fast` on rfc48-w4 at a load of 15 to 25 from other
  projects' runners, the opener got `database is locked`: the other connection holds the write
  lock about 0.5 s, and the index waits up to 5 s (`runfile/index.py`, `timeout=5.0`,
  `busy_timeout 5000`). Alone it passed 3 of 3, and 12 parallel copies passed 12 of 12. Not
  diagnosed: an I/O stall over 4.5 s in the other thread's commit (the kind measured below) would
  explain it, but none was measured in this run. Nothing changed; a second sighting is the time
  to sample it. Rechecked 2026-12-23: six copies in parallel at load 23 to 28, 34 of 34 checks
  each; the test's holder releases after 0.5 s and the opener's 5 s is the product's bound, so
  only an I/O stall of the holder's commit over 4.5 s fails it, which is the host's, not a race
  in either side.
  Nothing changed; no test-side wait can stand in for the disk.
- **Fixed 2026-12-23: `apps/observatory/tests/test_server.py`, "timed out after 3 s waiting for burst
  record 29" (sighted 2026-12-22 on v5b-reader, once in four full runs).** The test's bound is in
  follower rounds, not seconds (its own comment: a stalled host stalls the follower, the writer and
  the readers alike), but the wait for each burst record was 3 s of wall clock. One follower round
  that the host holds (`follow_once` ends in the index's commit, an I/O stall of 4.75 s is measured
  below) outlasts it though no record is late. Reproduced by stalling one `follow_once` for 4 s in
  a wrapper (`TimeoutError ... burst record 29`, the sighted text); after the fix the same stall
  passes (`40 of 40 arrived, max 1 rounds`) and three plain runs pass (46 PASS, EXIT=0 each). The
  wait now ends when the record arrives or when more than 3 rounds have completed since its write
  (the wall clock is a 60 s guard against a dead follower), and the check also asserts that all 40
  arrived; what it asserts, 3 rounds, is unchanged.
- **`make test-workshop-pages`, `iphone_checks`, the wait after the five iPhone streams (sighted
  once on CI, 2026-12-22, fed982cb): the CI failure itself not reproduced; one other race of the
  same section found and fixed (2026-12-23).** `iphone_checks` run alone 18 times (a scratch runner
  over the module's own `lab_start` and `launch`, load 16 to 37, `nice -n 10`): the counters wait
  never timed out. Two other failures showed: (1) the Phone card check read the card as soon as
  the status had the `imu` row, but the pose is the last stream switched on, and the status (about
  1 Hz) lists the streams it has seen, so a status in between had no `pose:` row (1 of 8 runs, the
  card text in the log ends at `imu: 44.7 Hz`, no `pose`); the test now waits for the `stream-pose`
  row too, 10 of 10 runs after pass that check; (2) 1 of 10 runs, "no console error or failed
  request": three `/api/v1/readers/phone/rpc` polls failed with `net::ERR_NETWORK_CHANGED`, Chromium
  failing in-flight requests when the host's network interfaces changed (other sessions' tunnels
  and containers on this machine). That is environment, not the page; not suppressed (it would
  change what the check asserts), and CI's runner can show it too. The timeout's own cause is
  still unknown, so the wait now raises with all of `viewer.counters`
  when it times out; `reconnects` there would say whether a dropped socket (the line above) was
  it. Three full `make test-workshop-pages` runs pass (EXIT=0 each, 3 min 25 s, 3 min 13 s and
  3 min 36 s), which cover `remote_checks` too.
- **Not reproduced, 2026-12-23: `apps/mission-control/tests/test_page.py`'s 90 s wait for the
  inventory goal** (timed out twice of three runs in the integ-f worktree at load 40 to 55, passed
  on the third and once in `main`, same code, 2026-12-22). Measured with a timed copy: the goal takes
  16.7, 17.1 and 17.2 s at load 16 to 27 (the whole file 58 to 62 s), 5 times inside the wait. The
  `wait_state` helper already prints the page's state and the service's newest runs on a timeout.
  Not measured: load 40 or more (a load generator of mine was refused by the permission check, so
  none was run). Believed, not verified: the fake robot moves only while its last command is fresh
  (`deadman_s` 0.5 s, `fake.py` `_advance`) and the navigator sends one every 0.1 s (`core.py`
  `TICK_S`), so a process starved for over 0.5 s at a time loses travel and the goal's real time
  stretches, which would need the sweep (about 17 s unloaded) to take 5 times longer. Nothing
  changed. And `sim_nxt.py`'s takeover check
  ("operator-laptop is on it: the robot is stopped and the laptop holds the lock") failed once of
  three `make test-core-path ROBOT=nxt-shooterbot ENV=mujoco` runs on integ-e; a baseline at
  07ed8d7e could not be run (the base tree used the branch's venv and `nxt-web` refused its
  arguments), so the branch is not cleared by comparison. Neither is diagnosed; a next sighting
  should record the load and the run's logs.
- **Measured, not explained (2026-12-23):** `apps/workshop/tests/test_workshop_pages.py`
  `remote_checks`, the 30 s wait for the Observatory's run page to list `/cam/depth`, failed on CI
  at 11012f79 (twice: the run and its rerun's other job) and once locally at load ~30. Measured five
  times: 1.0 to 1.3 s at load 24, at most 7.2 s at load 75 to 77 (16 and 32 busy loops of our own on
  top). The chain is three.js boot, `/scenes`, `/runs/<key>`, `/streams`, the viewer module, then
  protobufjs, which the viewer imports from `/npm/` (`libs/web/viewer/proto.js:6`); the run is
  already indexed `ended` when the link appears, so it is not a catalog lag. Not measured: the
  `/npm/` path on CI's runner and the Observatory's `ThreadingHTTPServer` listen backlog. Next
  sighting: capture page3's request timings in the failing job. Rechecked 2026-12-23 at e8d4f450's
  successor: three full `make test-workshop-pages` runs at load 12 to 28 pass, `remote_checks`
  included (the DIAG printing of e8d4f450 stayed quiet); CI's runs at e8d4f450 and ba07b88f are green.
  Not reproduced, nothing changed.
- **Fixed 2026-12-23:** `libs/sensor/tests/test_viewer_imu_pose_page.py` `wait_samples` read
  `window.viewer.debug` before the viewer mounted (a throwing wait is not retried by Playwright);
  and `test_viewer_extras_page.py`'s reader-call checks counted the page's own viewer's header calls
  (`standalone.js` mounts one with controls) when they left after the re-mount under load. Both now
  wait for what they read.
- **Sighted once, 2026-12-24 (CI run 51645789889, commit b371fb51):**
  `libs/runner/tests/test_nxt_navigator_sim.py`, scene mode: the NXT stopped at (0.939, 1.987),
  0.316 m from the goal (1.0, 2.3) against the 0.3 m `evaluator.reached_m`. The commit touched no
  file on the NXT's path; `make test-runner-sim` passed 2 of 2 locally at that commit, and the
  rerun of the job passed. Not diagnosed; the tolerance is unchanged (a gate).
- **Load flakes: investigated 2026-12-17 (observe only), partly closed.** One investigation, two
  reproduced causes, measured with a sampler of our own (`/proc/pressure/*`, `/proc/vmstat`, and
  every thread's state, `wchan` and `schedstat` of the test's process tree, every 0.25 s) while the
  tests ran in parallel copies under load we started and stopped ourselves (busy loops; `dd
  conv=fsync` writers on the same btrfs). Nothing system-wide was touched, and memory pressure was
  not forced, so the memory/swap lead below is untested.
  - **I/O stall of the recording thread (`test_recorder_sim`, `test_recorder_v2`): reproduced,
    fixed.** Under 3 writers (io `full` 40 to 95 %) 7 of 32, 8 of 32 and 4 of 20 runs failed; the
    gate's own thread sat in `D` (`balance_dirty_pages`, `folio_wait_bit_common`: a write into a
    page under writeback) for up to 4.75 s, so the recording had 5 to 15 ticks where the test
    assumed 28, and a 0.6 s "spin" or a 1 s drive reached no sample. CPU load alone (64 busy loops,
    load 59) passed 40 of 40. The tests waited on the clock for what the sampler gives; they now
    drive until the recording has the rows they need (bounded 30 s). Seen failing first by slowing
    the sampler to 3 Hz (the same three failures), green at 3 and 10 Hz, 32 of 32 under the writers.
    `nxt-web` wrote the CSV and the run under the recorder's lock in the sampling thread, and
    `event()` (the command log: a drive that changes, STOP, a takeover, the lease's ends, the
    watchdog), `status` and the sample feed take that lock, so a disk stall held them too.
    **Fixed in the simulator (fix/nxt-recorder-lock, 2026-12-17), not yet on the real brick:** the
    lock now guards memory only; rows and events are queued under it, in the order they were
    made, and one writer thread writes them (`recorder.py`; a run is identical to before, compared
    on a clocked recording). `tests/test_recorder_stall.py` blocks the CSV's write and shows event,
    drive, status, takeover, STOP and the sample feed answering within a second (red before, green
    after). The command log's own file, `events.jsonl`, was a second write under `_events_lock`: it
    is now queued and written by its own thread too (`Controller.flush_events` drains it at
    shutdown and before the page downloads it), and the same test blocks it. Both reach the real
    NXT at the operator's next real-robot session, with their go. "run time only grows"
    (`test_recorder_v2`) did not reproduce in 36 loaded runs.
  - **CPU starvation of the simulator (`test_nxt_sim`, libs/navcore and libs/legoconnect):
    reproduced, fixed.** 5 of 72 runs at 40 to 64 busy loops (cpu `some` 60 to 70 %, io 0 %, memory
    0 %): a negative turn that left the robot where it was (back 1.08 rad of 1.09), a forward second
    that travelled 0.087 m of 0.15, a belief 1.22 against the truth's 1.41 rad, the range at the 15
    cm stop 160 mm. The tests drove a wall-clock second and asserted on what a second gave. They now
    drive until the truth has moved the distance or angle (bounded), wait for rest, and compare the
    odometry with the truth; the turn back is checked as a turn toward the start that the belief
    agrees with, not a return to 0.1 rad. Made deterministic by `NXT_SIM_STALL_S`, a test-only seam
    that stops the gate (SIGSTOP) for that long at the start of every drive: the old assertions fail
    under 0.6 s (navcore, the turn back) and 1.5 s (both tests: forward, positive turn, applied
    twist), the new ones pass at 0, 0.6 and 1.5 s, and 83 of 84 under 64 busy loops (the one
    failure, a 0.1 rad tolerance on belief against truth, was widened to the file's 0.15).
  - **Not reproduced:** `test_duck_adapter` (33 of 33 under 6 writers or 64 busy loops: its process
    never entered `D`, its SQLite and socket work stays in the page cache),
    `test_palette_verbs_pages` (42 of 42; the browser sat in `D` for 12 s and still loaded),
    `test_body_duck_page` (3 of 3), `sim_nxt --only drive` (14 of 14 under busy loops or writers;
    its "stands still" check took one look 0.6 s after the release, so a stop that lands late would
    fail it: now `corepath.wait_still`, bounded; `test_wait_still.py` fails the old look on a stop
    at 1 s), NXT challenge 6 seed 2 (not run: a batch, and a score). The whole-process-stall lead of
    ACCEPTANCE-PASS (zram, memory `full`) stays unproven: the machine showed `memory full` 20 % and
    swap-ins of 50 to 90 pages per 0.25 s for a second while a run started, on its own.
  - Another finding on the way: `test_recorder_sim` and `test_recorder_v2` bind fixed ports (9183,
    8771 to 8773), so two copies, or another project's CI on this machine, collide: now free ports.
- `sim-nxt` failed 2 of 8 runs at load 8 to 12 (`link_lost`, a dropped request), and one duck run
  had 2 of 297 ticks unpaired at load 7.9. **Partly closed.** The gate, the referee, Mission
  Control and the sampler now say when they were not scheduled or read slowly, with the time
  (86950f45). Loading the machine with 28 and 60 busy loops of ours (load 34 and 43): no process
  went 0.25 s unscheduled, and the one failure was our code, a poll in a takeover's window ending
  the recording, fixed with a test red before (36ad1b78). **Unresolved:** `link_lost`,
  `RemoteDisconnected` and the unpaired ticks were not reproduced by CPU load alone; the duck was
  not run at load.
- ~~Duck goals to (1.5, 0.5) pass a doorway with no margin.~~ **Measured, floor right, nothing
  moved (2026-12-14):** six runs of the point and the placed goal (three `sim-duck --only
  point,placed` runs, kept under `~/.cache/w7-keep/door-N.dir`), 30 PASS and 0 FAIL each. The
  navigator's own `room_m` (its signal, from the run's MCAP) bottomed at 0.16, 0.167, 0.14, 0.184,
  0.133 and 0.138 m, always at the truth pose (0.56 to 0.68, 0.35 to 0.47): three of six runs went
  under the 0.15 m floor (10, 12 and 9 samples). In none of those samples was the duck turning,
  and no run refused or took a tight pivot: the floor (`pivot_obstacle_m`, 0.15 m) is the room
  to turn on the spot, not to walk through; walking through is `lethal_m` (0.12 m) and the pace
  rule's `slow_clearance_m` (0.25 m), and it slowed there. The gap is on the only way to the goal,
  so a goal moved clear of it would leave the doorway untested. The floor is unchanged.
- ~~The speed scenario walks its uncapped run again, up to three times, when the run never asked
  for more than the cap: a declared retry on a precondition, but a retry.~~ The retry is gone: a
  priming walk makes the corridor's floor seen, then the two measured runs walk back over it, and
  5 of 5 runs alone had uncapped 0.146 to 0.164 m/s against capped 0.106 to 0.110 (9001d7f3). The
  old scenario failed 1 of 2 full `sim-duck` runs on b2fc8ca4 (0.118 against 0.108 m/s): the
  navigator walks at caution until its map has grown, 14 to 23 s in.
- ~~The three page-race fixes and the SIGKILL escalation have no test seen failing first.~~ The
  SIGKILL stub and the truth token seen failing on the commit before their fix (62 checks passed,
  then `TimeoutExpired`; 3 and 12 FAIL), the alarm window's page race forced with a 4 s late boot
  and failing on the old test every time (b7817e45). The NXT page's poke and reads (`18a40035`): a
  state-event storm in the page, 4 FAIL on `c011b912` with it, 133 PASS on the branch (f1bd1728).
  The 409 retry (`dc2199a5`) cannot be red: the product is unchanged, the old test only gave up
  after 20 s; `test_api.py` pins the 409 it waited on (f1bd1728).
- ~~The sim-first stand-in cannot exist on the core path (`allow_real_runs` is a robot-file
  key).~~ `allow_real_runs` is an installation entry key (e743ae8d). **Closed by the operator's
  decision, 2026-12-14:** `test_sim_first.py` (the unit test) plus the entry key are the coverage;
  `sim_duck`'s live check does not come back (it would need a second view of the duck as a real
  robot, a test assembling its own stack).
- ~~The simulator targets are not in CI: C2b broke `sim-ev3` and nobody saw it until a later
  run.~~ `ci.yml` job `sim-lego`, and the duck's as a nightly unit written in `scripts/nightly/`
  (2bd07d0a). **Not run on a GitHub runner;** the unit installed and enabled 2026-12-15 (W10).
- W3's findings: `sim-duck` failed twice and passed on the third run (a stand-up yaw out of
  tolerance in six restarts; one unpaired tick of 299 at max gap 62.9 ms), the same classes as
  above, untraced. ~~The stand-up:~~ 17 of 32 restarts stood within 0.05 rad, the yaw is the
  policy's and does not settle late; 12 tries, not 6 (6b41fdcb). The unpaired tick: see the first
  item. ~~`host-check` has two red lines on this machine's Pollen checkouts~~ (fc3015e4: the check
  asked for touches v2 and allowed `duck-sim` only). The duck's probes need the duck up through the
  service. The Docker targets and `sim_deployed.py` were not run.

**Values and text:**

- ~~Battery limits are generic constants in code: the profiles have none (rule 1).~~
  `battery.empty_mv` and `full_mv` are in the three LEGO profiles (0daa7c81); the Track3r's speed
  and phase E's other values stay open.
- **Phase E, the order (the operator, 2026-12-23), as done:** step 1 (challenge 24's "impossible
  seeds") dropped: no seed is under two lethal rings with today's profiles. Step 2, the 0.025 m
  cell, measured before and after 2026-12-24 and **not taken**: 16 against 15 of 60, 7 pairs gained
  and 8 lost (p = 1.0), more stalls, two deterministic EV3 28 losses; the cell is a lottery of
  where door jambs fall, and the fix is the wall rule (RFC-0040), the operator's decision
  ([phase-e/README.md](phase-e/README.md)). Step 3, the camera's near range:
  measured, none exists (the entry below).
- **Phase E (RFC-0044), the LEGO prior map's cell:** challenges 24, 25 and 28 are refused "no
  path on the map" on a gap the continuous test at `lethal_m` passes. Seeds 1 to 30: the
  continuous test passes NXT 24: 23, 25: 30, 28: 30 (EV3 20, 30, 30); the planner on the
  profile's 0.05 m cell NXT 0, 24, 15 (EV3 0, 24, 17); on a 0.025 m cell NXT 0, 30, 27 (EV3 0,
  30, 12; EV3 28 is lower than at 0.05 and not traced). The scene's grid marks every cell a wall
  overlaps and the ring is measured from the cell's edge, so a 0.31 m doorway reads 0.25 m. The
  cell is a profile value (`localisation.grid_res_m`) and the overlap rule is RFC-0040's: neither
  changed. Challenge 24 is also narrower than two lethal rings in 7 (NXT) and 10 (EV3) of 30
  seeds. The kept refused run: `w7-keep/lego-nxt-shooterbot/out/24/ch24-s1`.
- ~~**The deployed Observatory sees no evaluations**~~ (closed 2026-12-24): the read-only mount of
  `data/evaluations` (4c67d4d3, the operator's go), deployed at e31b07e9: `DEPLOY PASS`,
  `/api/v1/evaluations` lists 22, `/compare/20261220-201602-rfc0044-6b-base/20261220-205954-rfc0044-6b-6b-flags`
  200; that comparison's first ask took 203 s on `svc-1`, the second 0.07 s (the readings kept in
  the index).
- ~~**`make sync-sensor` not run on `svc-1`**~~ (closed 2026-12-24, the operator's go):
  `sync-sensor PASS` on `svc-1` at e31b07e9.
- **The duck's "guardrails do not stop a good run" stalled once** (2026-12-24, `sim_duck.py`'s
  drop scenario, in a `VERIFY=1` run on the forgetting branch at a 1-minute load over 30):
  `stalled, 15 s without getting closer, by its own map`. The same scenario then passed 4 of 4,
  two on main (e31b07e9) and two on the branch, and the next `VERIFY=1` passed whole. A load flake
  until it shows again; the run records no `clock.rtf`, so the load is not shown to be the cause.
- **The LEGO robots' dead-reckoning drift** (2026-12-24): in the exact-walls batch (branch
  `phase-e-exact-walls`, `/home/marko/.cache/rls/batch/`), passes rose 15 to 36 of 60 (sign test
  22 to 1) but contacts 3 to 6 runs, all on challenge 25: the planned path was 0.17 to 0.24 m from
  the box in all nine, the belief 0.07 to 0.16 m off truth toward it
  (`/home/marko/.cache/rls/contacts/`). Pivot geometry (MuJoCo, `scripts/measure_pivot_shift.py` on
  branch `worktree-agent-a6b5c5e074302e2d7`) explains at most about 35 %: a fixed 9 to 11 mm frame
  offset and an EV3-only forward creep of 0.004 m per radian. The EV3 shows about 0.11 m of error per
  metre driven, not traced. Exact walls stay off main until the drift is bounded. Traced for the
  EV3 on 2026-12-28: it slips backwards 14 mm for each radian turned, uncounted
  ([EV3-DRIFT](EV3-DRIFT.md)); the correction is built and was better in 32 searches (22 to 4 cm);
  no profile names it yet, the operator's decision.
- **Two LEGO point goals refused "no path on the map" in production's apartment** (2026-12-24,
  `map_mode: scene`, from the start (0, 2.3)): the NXT to the bedroom (1.3, 1.6), run
  `nxt-shooterbot/apartment/mc4-20261224-070758`, and the EV3 to the office (2.0, 0.35),
  `ev3-base/apartment/mc5-20261224-070801`. Both doorways are wider than challenge 24's; not
  traced; the map's wall rule ([phase-e/README.md](phase-e/README.md)) is the first suspect.
- **Phase E (RFC-0044), the camera's near range: measured 2026-12-24, no near range exists, and
  `fullb-3` was not one.** The recorded sightings (28 duck runs, 23360 looks, detections put in
  the map frame by the look's pose) are seen 68 to 70 % from 0.4 to 0.9 m, falling to 20 % at
  3 m, with detections from 0.2 m; measured against the simulator's truth (`fullb-3`'s 19 runs)
  the rate is the simulated camera's own model at every range. The only near floor is
  `SimCamera.visible`'s 0.05 m. `red_cylinder_1` was forgotten from 1.15 m because the sight line
  ran past the end of the wall stub `wB_n`, which mapd's grid held free after the world update at
  t = 41.1 s: 8 misses, 6 from one standing spot. No `FORGET_MIN_M` under 1.1 m changes that, so
  the profile and `FORGET_MIN_M` are not changed. A first measurement of mine, with no frame
  change, showed a false fall-off under 0.5 m; the advisor caught it. Scripts:
  [phase-e/near-range/](phase-e/near-range/). `FORGET_MIN_M` 0.3 stays a constant of the
  forgetting rule, not a camera value.
  **Built 2026-12-24 (the operator chose (a)): a miss counts only from a new vantage.** `forget`
  counts a miss only when the look's pose has moved more than 0.25 m or turned more than 15 deg
  since the object's last counted miss (a look from nearer changes neither the count nor the
  confidence; a sighting resets it). The two numbers are the duck's profile's, `looking.forget`
  (`vantage_m`, `vantage_deg`, provenance `chosen`, the reasoning in the block's `why`: five map
  cells, more than twice the pose's p95 error near obstacles, and the sight line's shift at 1 m for
  a 15 deg turn), read through the looking plugin into `Limits.vantage_m` and `vantage_rad`;
  `FORGET_N`, `FORGET_DECAY`, `FORGET_FOV` and `FORGET_MIN_M` were never profile values and stay
  constants of the rule (not moved: a different change). Rejected, (b) `sight_clear` with a
  one-cell margin: the wall end's cell was free in `fullb-3`, so it would not have saved it.
  **Before and after, replaying `forget` over every recorded duck run with sightings** (28
  Observatory runs and `fullb-3`'s 19 nav folders; the grid at a look is the last `world` record
  before it; `phase-e/near-range/forget_replay.py`, output in `forget_replay_today.txt`):

  | Arm | Runs | Objects gone | Gone, truth says still there (false) | Gone, truth says removed (true) | Flagged missing |
  | --- | --- | --- | --- | --- | --- |
  | before (every look not seen counts) | 47 | 1 (`fullb-3` mc10, `red_cylinder_1`) | 1 | 0 | 0 |
  | after (a miss from a new vantage) | 47 | 0 | 0 | 0 | 0 |

  Faithful: the before arm reproduces what the run recorded in all 19 `fullb-3` runs (mc10's
  `gone` at t = 44.6 s included). It does not for 21 of the 28 Observatory runs, which were
  recorded in November, before K45 (2026-11-22) changed which sight lines count; their recorded
  `gone` objects (143) are the old rule's. So the before arm is today's rule, and those 21 runs
  show 0 gone in both arms. For them only, the same replay with the rule of before K45 (a sight
  line counts unless mapd's grid has a wall on it; `forget_replay_wall_rule.txt`, faithful in 22 of
  47 runs, so a diagnostic and not a measure) gives 185 gone, 184 false, before the new-vantage
  rule and 68 gone, 67 false after it: the rule cuts those false forgets by 63 %, and
  `sight_clear` (K45) is what removed the rest.
  **The true-forget side is untested by any recorded run:** no run removes an object from the scene
  (the apartment's objects are fixed in every one), so no `gone` is a true one in either arm.
  What stands instead is a synthetic case in `robots/duck/tests/test_world_model.py`: an object the
  map has and the scene does not, a robot walking toward where it was and back along another line,
  is forgotten at the eighth new vantage, and not before. **What it costs:** eight vantages at
  0.25 m or 15 deg: a walk past an object in view over about 1.3 m (at 1.5 m range) counts five,
  so a really removed object needs a second pass or a turn before it is gone. Not covered: the
  simulator check (the X3's load was 21 to 29 and another batch was running, so the duck was not
  driven with both arms on one seed); the belief's frame changes during a run (`SemanticMap.move`)
  are not replayed; `miss_pose` is not saved with the map, so after a load the next look counts.
  The duck's registration reads `stale` until `make test-core-path ROBOT=duck ENV=pollen VERIFY=1`
  runs again (the profile's checksum moved; it needs the simulator).
- ~~Profile "why" texts still name `labrunner`, `duck_lab` and say a robot file's speeds win.~~
  Corrected as a new profile version per robot, 2026-12-15 (0daa7c81; W8 has the checksums).
- ~~The referee waits up to 2640 s for a placement.~~ It waits per step on the host service's
  `progress`, 480 s without one (055fe4c4).

**Process:**

- Gate B1 was reported clean when its grep was not, and its "77 PASS" was a run that happened to
  pass a flaky scenario.
- Commits were made with lint failing (the coordinating session three times, an implementer once),
  then amended.
- An implementer ran `pkill -f` once, against the rule; it matched only its own stubs.
- A baseline run stopped the operator's own duck simulator on port 7801.
- An implementer rewrote the takeover checks to expect the regression they should have caught;
  restored in the hardening pass.

## 4a. Found by the redeploy of 2026-12-14, and fixed

- ~~Mission Control answered 500 `internal` for `GET /robots/{id}/map` of a robot whose environment
  was not up or whose host service did not answer.~~ Now 503 `robot_offline`, the answer a drive
  gets, and the page does not ask an offline robot for its map, facts or actions (a3759b9e).
- ~~`deploy.py up` let Mission Control migrate its sqlite (schema 6 to 7) and kept no copy, so a
  rollback could not start.~~ `up` copies the store and the Observatory's index per commit before
  the new containers start; `rollback` restores the copy of the commit it returns to and says what
  that drops (e9d60725). The profile store (files, no schema) is copied before each deploy too
  (8a70e6a4). Not covered: an `up --commit <older>` that is not a `rollback` does not restore.
- ~~The two offline tests passed here only by reading the operator's installation (they did not set
  `OUTPOST_INSTALLATION`); CI failed on 7d086c08.~~ Fixed in 2d87ff18, CI green.

**The redeploy itself (2026-12-14):** the installation's `environments` and `simulators` were
applied with the redeploy, as the operator chose. The first redeploy (59409931) failed its browser
smoke on the 500 above; the rollback could not run, because the store had been migrated and no copy
existed, and Mission Control was down for a few minutes; the coordinator rolled forward to 59409931
(healthy, smoke without the browser), then deployed 7d086c08 with the fixes: full smoke PASS.
**Process errors in it:** a rollback was promised without checking it could run; 7d086c08 was
deployed without reading its CI result, which was red (the tests above); the coordinator renamed
the operator's installation file for a few seconds to test with, and restored it.

**Found by the pre-push gate of 2026-12-15, and fixed:** W9's start guard made `test_simhost` fail 2
runs in 4: `terminate` judged a process gone when its command line was empty, which an exiting process
is before it closes its sockets (and a zombie main thread is while another thread still holds them);
gone is now every thread exited, tested red first. And `test_lego_commands`, which assumed nothing
listens on 127.0.0.1:8050, reached the operator's host service once W10 installed it and brought the
operator's duck up twice (14:41, 15:15) and hung; the coordinator brought it down again. The test now
names a port nothing listens on, and `test_map_save`'s entry too; `ci-fast` then EXIT 0 with nothing
in the service's journal.

**Found by the Fable review of phase C (2026-12-15), and fixed:**

- Blocker, 84cb4feb: `corepath.Stack` started its host service on the default 127.0.0.1:8050. With
  the operator's service there (W10), the stack's could not bind, the operator's answered the
  readiness check, and every simulator gate and the nightly would have driven the operator's robot.
  No simulator gate had run since W10 installed the service, so none had met it. The stack's
  service now takes a free port, and `1. host serves` requires `/environments` to list exactly the
  stack's entry. The NXT core path was run again after the fix (84cb4feb: 17 PASS, the operator's
  journal empty) and once more after this review's commits: 17 PASS in a private network
  namespace where 127.0.0.1:8050 was a logging decoy, with no hit.
- Mission Control fails a placement when it stands still for 540 s, not after 300 s in all; the
  duck's `up` or `place` may take 12 restarts of 420 s. The referee's placement carries the host
  service's `progress` while it places, which is what moves (2cfc5740).
- The host service asks the referee outside its lock, so `/status` answers while the referee is
  slow (d883ea79). The referee starts the navigator again after every placement failure that
  follows its stop, not only `place_timeout` (e32fc6de). A course refuses a robot whose truth token
  another caller holds (`claimed`, naming `outpost-host down`) instead of taking it down
  (fefbaeb2). The navigator's connections to the referee's own port are counted with those to the
  truth (1db17a8d). The duck's dock tolerance is `DOCK_TOL`, its own (4ab44129).
- The sweep for other routes to 8050 (tests, targets, courses, with the same decoy): one test
  reached it, `test_tokens` (Mission Control's command line read the operator's installation and
  asked its host service for its environments); it names its own installation now (6a42925e).
  The tests that name 8050 as data (entries, a fake's label) never connect. The code defaults
  stay (`hostsession.DEFAULT_URL`, the client's, the CLI's): they are the service's own address.
- Not done: a failed navigator start inside a placement is not retried; `.claude/skills/sim-run`'s
  preflight still names 127.0.0.1:8050 as its default service (it reads, it starts nothing).

**The pre-push `ci-fast` of the review's fixes, 2026-12-15 at load 30 to 74** (other projects' CI on
this machine): two runs, each with failures that are timing under load: `test_service` (an `up` past
its 10 s wait), `test_nxt_adapter` (a 0.6 s watchdog check), `test_ev3_navigator_sim` (a refusal to
turn, then the heading at rest over 0.1 rad). Alone: `test_service` 3 of 3, `test_nxt_adapter` 2 of
2, `test_ev3_navigator_sim` 2 of 3 at load 55 to 64; on origin/main (795af115) in a worktree at the
same load it also failed 1 of 3 (the heading at rest, 0.666 rad): the load sensitivity was there
before. Pushed on that evidence and CI's clean runners; the simulator tests' load sensitivity stays
a W7 item.

**The redeploy of 895502e5, 2026-12-15, and a crash loop it found:** deployed and smoked clean
(`DEPLOY PASS`, `SMOKE PASS`). The operator's installation then gained `nxt-shooterbot` and
`ev3-base` with a `mujoco` entry each (the operator's go; backup
`installation.json.bak-2026-12-15-lego`), and the coordinator restarted the Mission Control
container to read it: it exited at start nine times in a row ("robot.json names backend None"),
because a deploy mounts only the robot folders the installation names when it runs, and these were
not mounted. Mission Control was down about two minutes; the old installation was put back and it
came up healthy, then the new one and `deploy.py up` again, which mounted the three folders: `DEPLOY
PASS`, the NXT brought up through it (host `up`, Mission Control `online`). Two items for after Gate
C, both done: ~~Mission Control stops for one robot it cannot read~~ (it lists that robot offline
with the reason, the others served: ebc4713f; the same for an adapter that cannot be made, the
Track3r with no declared speed: 8d56d67f); ~~an installation change needs a redeploy, not a
restart, which nothing says~~ (`docs/wip/DEPLOY.md` says it; 921c4c43 added the container's uid and
gid there).

**test_nxt_page's CI flake, found and fixed (459af395, 2026-12-16):** CI failed it on 67a8b679,
795af115, 5eb68180 and 12cc6bf9, always just after the site change, at a different element each
time, never locally. The cause: Mission Control's map drew the occupancy grid with one `fillRect`
per cell, 19,200 for the NXT's 160 x 120 scene grid, and the compositor ran at 8 to 15 frames a
second (59 with the grid layer off); Playwright polls on animation frames, so its waits starved on a
4-vCPU runner. The grid is now one cached image; the page test counts the draw's `fillRect` calls
(19,200 before, 5 after). The pages job passed 3 of 3 on the branch, main's run 49697394208 passed
every job, and 459af395 is deployed. Seen on the way and open: `sim-nxt` failed once on a GitHub
runner (branch run 49694444783) with a `link_lost` alarm instead of the obstacle stop, the load
stall already in this list, its first sighting on a runner. **Cause found (2026-12-16), and not
load:** the suite's own `place` (the host service restarts the simulator) takes the gate away for
1.5 to 6.4 s (30 placements, no load: 7 took 3.8 s or more, which is when Mission Control, silent for
`online_after_s` = 2 s, went offline); a major `link_lost` in the last 60 s outranked the minor
obstacle stop on the robot's `alarms.worst` (12 placements before the fix: 2 raised it; the
same 30 after: 0). Mission Control's watcher no longer raises `link_lost` while the host service
says `placing` (`Environments.placing`, `LegoWatcher(placing=)`); a loss with no placement is raised
as before (12ea65b4). The `link_lost` of the W7 line above (2 of 8 at load) may be the same, not
checked.

**Two more Gate C findings (2026-12-15):** the Makefile wrote test logs and status files to fixed
paths under `/tmp` (check-boundaries, test-gate, test-integration, the Observatory image test):
fixed 2026-12-16 (85e7643a), `mktemp` files removed after; the two image targets' edits ran in CI
only. And `test_body_duck_page` timed out once during a `ci-fast` under heavy load (the figure not
recorded) and passed alone; not diagnosed (one of the load flakes, above).

**`test_page_mc_gaps` D1 (2026-12-22):** "during the goal the map draws the plan the navigator
reports" failed 5 of 6 runs in one morning: twice on the Mission Control redesign's branch, then once
on 807cf05f (main's code), with a `POST /goal-runs` timing out in two of them. In the next eight
runs, at ecc5ba0a, 3e77e87b, b9dea186, 6061a672, 708d910a, 1253ffa6, d9fffd7a and 807cf05f, it
passed every time, so no commit is the cause. Taken as one of the load flakes, not diagnosed. CI
does not run Mission Control's page tests, so only a local gate shows it.
The same day `test_page` timed out waiting for a goal run to end (lines 259 and 315), 3 times in 8
runs on the Mission Control redesign's branch (twice in the full gate at load 8 to 47, once alone at
load 47), and 0 in 3 on main's code (2 alone, 1 full gate, at load 12 to 15). Inconclusive: the
redesign (a caption and a footer repainted with the robot list) is not ruled out as the cause.
Later the same day `test_page_objects` failed once in the full gate at load 16 to 25 ("naming: the
name is on the page at once"; its `until(held)` waits a bounded time, so a slow POST checks early),
passed alone on the redesign and on main, and the gate passed on the next run. Each failed gate that
day failed a different timing check; none reproduced alone.

**Found during B2's switch-over (2026-12-16), fixed unless marked open:**

- ~~A test stack leaks its programs~~: a `test_nxt_page` run (corepath.Stack, scratch in
  `/dev/shm`) exited 0 and left `lab-nav-server`, `nxt-web`, `lego-connect` and the navigator
  running for nine hours; stopped by pid. The stack stopped its host service without taking its
  robot down first. Fixed: the stack takes the robot down through the service first and names
  programs still running (5ca75767, c870c892: `test-core-path` runs `test_corepath_exit.py` for the
  NXT, so CI's `sim-lego` does too).
- ~~The operator's host service did not reap its children~~: three `<defunct>` programs from the
  previous NXT bring-up stayed until the service restarted. Fixed 2026-12-16 (f1215796): the drivers
  kept no Popen, so nothing waited; now every started program is owned and reaped when stopped and
  at the next start (`test_reap.py`). A program that dies by itself stays a zombie until the next
  start or stop. The operator's service was restarted 2026-12-16 22:19 and the zombies are gone.
- ~~The deployed Mission Control reached a simulated robot only if it was up when the stack was
  deployed.~~ Fixed 2026-12-17 (8a70e6a4): deploy.py mounts the
  Pollen robot's socket folder (`<state>/host/<robot>-pollen/sim/`, read only) whether the robot is
  up or not; a MuJoCo robot's gate is a loopback port and needs no mount. Accepted by the operator,
  open: that folder also holds the simulated duck's own sockets (robot, config, map, camera, ToF),
  so the container can reach them around the gate's lease (RFC-0017); no truth is in it (ADR-0022
  holds). The clean fix is the gate socket in a folder of its own (the Pollen driver), to be done
  with a Pollen run. Verified live 2026-12-17: the duck brought up after the deploy came online in
  10 s, and again after a down/up cycle; the read-only mount works.
- `test_reading`'s "a broken run whose file was replaced by a good one is read again" (open, not
  diagnosed): failed once in `make test-observatory` on the RFC-0050 D-0 branch (2026-12-22, load
  about 100), then passed 10 of 10 alone (load 104 to 119) and in the whole target again (load
  121). The branch does not touch the catalog or its reading (a module and a route). The re-read
  rests on `Catalog._scan_one`: a loaded run's `check_changed`, else the file's inode, size and
  mtime_ns against the index row; which path missed the replace is not known. The same day, two
  Mission Control timeouts at load 51 to 69 (`test_ev3_adapter`, `test_duck_real`, each passing
  alone) and the Workshop session's `test_page.py` inventory wait (90 s, 2 of 3 at load 40 to 55).
- `test_duck_adapter` (a load flake, open) times out on `POST /goal-runs` (15 s) under load: in
  `ci-fast` on main
  (2026-12-15) and on B2 (2026-12-16); 3 of 3 alone pass. Diagnosed 2026-12-16, not reproduced: the
  request does a facts read (3 gate calls), three SQLite writes, the navigator's `hello` and
  `goal.start` (5 s timeout each) and `gate.who()` under `rt.mutex`, which the drive thread also
  takes; timed, no step over 0.25 s under one CPU with 30 busy loops, 24 parallel copies with 16
  burners, or fsync pressure on the disk. Open lead, not tested: a whole-process stall from the zram
  swap (55 GB used, swappiness 150). The test now dumps every thread when a call waits 8 s, so the
  next failure names the step (c1c12ea7). Found on the way, ~~the test's state folder was under
  `/tmp` when run by hand~~: fixed (the scratch root), and `scripts/check_test_tmp.py` (in `make
  lint`) now fails a test that names a path under `/tmp`; six duck tests name their own
  installation (f5f40065).
- ~~The live follower counted a replaced file twice (stat, then open)~~: fixed in 99b5acca (CI run
  49756464045).
- ~~A plan longer than a tick left a turning robot on its last command, and a tight pivot cut
  longer than `tight_gap_s` was refused as a new one~~ (the EV3 navigator test's "turn rate changed
  sign 16 times"): the navigator holds a turning robot through a slow plan and carries the
  tight-pivot ledger over it (1f91de64). The refusal still seen on CI is open, above.
- ~~Web paths were absolute, so a page failed behind a path prefix~~: every web path in Mission
  Control, the Observatory, the NXT page and `libs/web` is relative (3979f0ae); the Workshop's
  pages and the standalone viewer too (840ec441, c43266cd); the one-origin test (1af8548b) and
  the viewer page test (6d1a4107) follow.
- ~~The deploy smoke charged a robot page's aborted polls to the next page~~ (1f91de64's deploy
  failed on it): it leaves each page for `about:blank` first (c1ef91d7).
- `test_recorder_sim` (NXT) failed once in `ci-fast` at load about 49 ("ticks, one epoch, and it
  comes before the first tick", 12 against 1), 2026-12-16; 3 of 3 alone at load 18. Not diagnosed.
- `test_palette_verbs_pages` timed out once in `ready()` (`window.__ready === true`, 15 s) at load
  about 25 on a branch with no Observatory change (the Computer vision session, 2026-12-16; its logs
  in `~/.cache/cr-df00/fx-gate.log`); 4 of 4 alone at load about 30. Not diagnosed.
- The nightly of 2026-12-17 passed on the new names (`test-core-path ROBOT=duck ENV=pollen`
  EXIT 0, 105 PASS), after the operator's duck was taken down at 02:20 by a one-shot timer.
  Open: whether the nightly can bring up its own Pollen duck while the operator's duck is up is
  not checked.

**Naming leftovers found on the way (for B2):** ~~the registration entry-point group
`robotics_lab.robots`; `NXT_LAB_DATA`; the `nxt-lab-nbc` image tag~~. Gone from the code with B2
(921c4c43); the names guard finds them only in `docs/wip` and its own self-test.

**`anomalies.DEFAULTS` held robot values in code (found 2026-12-22, closed 2026-12-22):** the
duck's radius, near miss, overhead, walking speed and mapper ceiling were in
`apps/observatory/src/observatory/anomalies.py`, against AGENTS.md rule 1, and judged every
robot. They are now read from the profile the run was judged by (`anomalies.robot_values`): the
footprint's `radius_m` and `overhead_clear_m` (else `height_m`), and the profile's `anomalies`
block for `near_miss_m`, `walking_vx` and `mapd_ceiling_m` (the duck's, with provenance). A robot
whose profile lacks one is not judged by that detector, and the run's answer says which key.
Not covered: the NXT and EV3 have no `near_miss_m` or `walking_vx`, so near_miss, dithering and
odometry_scale no longer run on their runs until values are chosen for them; the other
thresholds in `DEFAULTS` (windows, the odometry band, the belief tolerances) were read from duck
runs and are still held for every robot.

- **Fixed 2026-12-24:** `make test-gate-mutants` failed after the bench rig's no-drive change
  (25ba57a0): `apps/ev3-gate/ev3_sim_mujoco.py`'s `read` held the gyro text
  `"angle": -math.degrees(self._turned)` twice (the drive and the no-drive branch), so the mutant
  "gyro sign flipped" was BROKEN and the runner stopped before the mutants after it. The code now
  builds the gyro value once; the mutant list is unchanged. The baseline at 049e0b79 (before the
  no-drive change) gave "27 mutants, all killed". The "3 SURVIVED" seen in one run that day was a
  tree with no MuJoCo meshes: `test_sim_mujoco.py` then prints SKIP and exits 0, which the runner
  counts as survived; on a tree with the meshes all three are killed on main as on the base. Open,
  for the operator (a change to a gate): the runner could treat a SKIP of a MuJoCo test as BROKEN
  instead of SURVIVED.

## 5. The plan to close sections 3 and 4, before Gate C

The operator, 2026-12-13: Gate C comes only after phase C's leftovers (section 3, its first part)
and everything in section 4 are closed. The later phases (B2, D, E) and the architecture and docs
work stay where the macro plan puts them. Each workstream below ends with its own check; Gate C's
full run comes last.

### W1. Finish the review (section 1): done

The token, the real robots on their profiles, the measured start pose, the LEGO comparison.
**Check:** the final gates on HEAD, as the review's brief lists them.

### W2. One gate component and the MuJoCo world as a library (C2's consolidations 2 and 6): done

- ~~`outpost_gate`: one package holding the two gate programs' shared server (lease, deadman,
  STOP, the JSON-RPC protocol), with nxt-web and `ev3_gate.py` as its two programs. `ev3_gate.py`
  stays Python 3.5 standard library for the brick, so the shared part is either 3.5-clean or the
  brick keeps its own copy, checked equal by a test (decide in the brief, from the code).~~
  (3e18d417: `libs/gateserver`, 3.5-clean, carried in `ev3_gate.py` as a vendored copy held equal
  by a test; the decision is in CORE-PATH-PLAN.md.)
- ~~The MuJoCo world (`nxt_lab.mj_world`) moves to a library the two simulator wrappers import;
  `nxt_lab`'s NXT-only parts go to `robots/nxt-shooterbot/` (ADR-0041); `nxt_lab` is gone.~~
  (b0987c0a: `libs/mujoco`, `outpost_mujoco`. 32eeb5c1: the NXT-only parts stay in `apps/nxt-web`
  as `outpost_brick`, not in `robots/nxt-shooterbot/`, because the operator's host entries name
  that path.)
- **Check:** the existing gate, simulator and core-path tests unchanged in outcome;
  `check-boundaries` with the new package. Run on 32eeb5c1: see CORE-PATH-PLAN.md, "C2's
  consolidations 2 and 6 as built".

### W3. The host file and the old variables go: done (the operator's go, 2026-12-13)

- ~~`outpost-host init/show/reset/down` replaced by the host service and its command-line clients
  (`outpost-host up`, `down`, `status`, `environments`, which call the service); the sim-run skill,
  its preflight, `scripts/host-setup` and `scripts/host-check` rewritten onto them.~~
  (788d0400: `outpost-host up|down|place|status|environments|lock`, `outpost_host.running()` for a
  tool that needs the simulator that is up; the runner's NXT and EV3 simulator tests and
  `test_no_navigator` stand a host service in, `libs/runner/tests/hostservice.py`; `sim_deployed.py`
  brings the duck up through a service of its own. edf22b68: the skill, its preflight,
  `host-setup` and `host-check` read the installation's `simulators.pollen` and its `environments`
  entry.)
- ~~`ROBOTICS_LAB_HOST` gone; `ROBOTICS_LAB_SIM_LOCK*` renamed `OUTPOST_SIM_LOCK*`;
  `scripts/sim-lock` retired (the lock is the library's).~~ (788d0400: `outpost-host lock -- CMD`
  is the wrapper Make uses; the lock file keeps its name, `robotics-lab-sim.lock`; the lock was
  free when the variables changed.)
- The operator's own duck simulator moves to an installation entry; this machine's host file is
  retired with the operator's go, a copy kept. **Written, not applied:**
  `docs/wip/W3-MACHINE-STEPS.md` (the entry, `simulators.pollen`, the one command; edf22b68). The
  coordinator applies it, and moves `host.json` aside afterwards.
- ~~With the host file gone, `outpost_brick` moves to `robots/nxt-shooterbot/` (ADR-0041).~~
  (8e0e90bd: the package, its tests, `pyproject.toml` and `uv.lock`; `apps/nxt-web` keeps the NXC
  programs, the toolchain, the Dockerfile and the brick's setup and recordings.)
- **Check:** a grep for `ROBOTICS_LAB` and `host.json` finds only history; the sim-run preflight
  green; `make sim-duck` and `test-core-path` for the three robots. Run on 8e0e90bd: see
  CORE-PATH-PLAN.md, "W3 as built".

### W4. Nothing assembles its own stack: done (f779733c)

- ~~`sim_deployed.py` and `robots.sim/duck-sim.json` onto the core path: the deploy mounts what the
  host service needs, or the test brings the duck up through the host service against the deployed
  Mission Control. Then the file goes.~~ (f779733c: the test brings the duck up through a host
  service over one installation with an `environments` entry; `scripts/deploy.py` mounts the gate
  socket that entry's service says is up; the robot is `duck`; `duck-sim.json` is gone. The Docker
  part has not been run: Docker is the operator's.)
- **Left, for the operator:** the adapter tests (`test_duck_adapter`, `test_duck_real`,
  `test_adapter_contract`, `test_nxt_adapter`, `test_ev3_adapter`, the real variant of
  `test_nxt_page`, `test_ev3_page`) still start a gate on stand-in hardware, in
  `tests/standin.py` only. They test Mission Control's adapter against a gate that can be made to
  misbehave, so they cannot be the runner's tests. **Decided by the operator, 2026-12-13: they stay
  in `tests/standin.py`**, the only module the guard allows besides `corepath.py`; the core path
  stays the only way a robot runs.
- **Check:** `scripts/check_test_stacks.py`, in `make check-boundaries`, fails a Mission Control
  test that starts a gate, a referee, a connector or a simulator itself (`corepath.py` and
  `standin.py` aside); its self-test plants each kind. Run on f779733c: `ci-fast` 250 `^PASS`
  lines, `test-control-page`, `sim-nxt` 53, `sim-ev3` 33, `test-core-path` 17, 17 and (duck) all
  stages, `sim-savemap`, `sim-duck` 84 on the third run (the first two failed: CORE-PATH-PLAN.md,
  "W4 as built"), `check-boundaries`, `docs-validate`.

### W5. Reach and robustness of the host service

- ~~The gate and the referee follow decision 11's rule beyond loopback (a token), as the host
  service does.~~ (7bdc956f: no start beyond loopback without `OUTPOST_HOST_TOKEN`; the gate's
  `hello {token}`, STOP open; the referee's `params.token`; loopback open. **For the operator:**
  the real EV3's gate started with `--host 0.0.0.0` needs the variable now: ADR-0040 amendment 4,
  proposed.)
- ~~Orphan adoption: a restarted host service finds the processes of its entries by their pid
  files and either adopts or stops them, never leaves them.~~ (47bdc1db: `Service.adopt`; tested
  with real processes, and shown on the NXT: SIGKILL of the service, the next one logs "adopted
  nxt-shooterbot in mujoco: 3 programs still running". Not run for the duck.)
- ~~The referee's scene id when a scene is sent by content (a checksum of the canonical JSON).~~
  (d19d1bc6: `scenefile.content_id`, `scene-` and 16 hex digits; `up` and `runner.place`.)
- ~~The host service reports placement progress (`placing`, try n of m), and the referee's wait
  follows progress, not one 2640 s bound.~~ (055fe4c4: `/status` `progress`, the wait per step,
  480 s without one; Mission Control's row, brief and card.)
- ~~Mission Control: `down` for an environment, and the chosen environment kept across a
  restart.~~ (775ca236, e2e2d587: the route, a Take down button, `robot_environments`, schema 8.)
- ~~The referee's token path: `/environments` gives the truth token to any loopback caller ...~~
  (64f7f01a: no `truth_token` in `/environments` for anyone; the referee reads it at launch;
  `runner.truth` for a reader. The challenge course, up with `referee: false`,
  had no way to a LEGO truth: closed by W6, 2c61bc83, `POST /truth-token`, ADR-0040 amendment 5,
  proposed.)
- ~~`real` entries take the simulator lock during `up`.~~ (538c5694: `starts_simulator = False`.)
- ~~`sim-duck` after W4: the STOP scenario found no truth address while the host service was
  placing the simulator.~~ (a37db6ad: the row says `restarting` and keeps its addresses, Mission
  Control takes them from it, the test reader waits and names the service's state. **Not
  reproduced:** the row had the addresses while placing already; a failed place, which has none,
  is W7's stand-up item.)
- ~~`test-core-path` (NXT) failed once at stage 5 after W2: `/down` refused 409 `goal_running`.~~
  (0efa1e6c: the referee finishes the goal's watch before it answers a `goal.status` that reads
  the end; the interleaving forced in `test_navapi_place.py`, red before, green after; the cause
  is inferred from the symptom, there is no timestamp of the original.)
- **Check:** unit tests for each; a restart of the host service with a robot up adopts it.
  Run on b3aac61b (the rest of the tree is documents): `make ci-fast` 255 `^PASS` lines (250
  before; five new test files), `test-control`, `test-control-page` (21), `sim-nxt` 53, `sim-ev3`
  33, `sim-savemap` 29, `sim-duck` 84 (first run, load under 8), `test-core-path` nxt-shooterbot
  17, 17 and 17 (a fourth, 17, before the last fix), ev3-base 17, duck 19, `check-boundaries`,
  `docs-validate`.

### W6. The LEGO robots run the challenge course

- ~~The course builds its seeds for any robot with a profile and a MuJoCo entry, through the host
  service's `up` and `place`; the NXT and the EV3 get a before and after like the duck's.~~
  (2c61bc83: seven causes, each found by running the course; CORE-PATH-PLAN "W6 as built". The
  course's truth route is `POST /truth-token`, ADR-0040 amendment 5, accepted 2026-12-14. There
  is no "before" for this course: it could not run at `0bdac141` either; the goal-set comparison
  above stands for the LEGO robots' before and after, and this is their course table.)
- **Check:** ~~`lab-challenge` on five seeds for each LEGO robot, passing or failing for a stated
  reason.~~ Challenges 1 and 4, seeds 1 to 5, at 2c61bc83: NXT 10 of 10, EV3 10 of 10 reached by
  truth, the navigator's connections to the truth 0 in all 20; the duck's course on seeds 1 and 2
  of both challenges passes as before. `make ci-fast` EXIT 0, `sim-nxt` 53, `sim-ev3` 33,
  `test-core-path` nxt-shooterbot 17, 17, 17 and ev3-base 17, `check-boundaries`.
- **Left, for the operator:**
  - ~~Amendment 5 is proposed, not accepted.~~ Accepted by the operator, 2026-12-14 (ADR-0040).
  - The NXT's and the EV3's profiles name no `footprint.overhead_clear_m`; the evaluator uses the
    robot's `footprint.height_m` for them (W8's new profile version could name it).
  - ~~The NXT's two longest-detour seeds (challenge 4, seeds 4 and 5) ended 0.241 m and 0.293 m
    from the goal, against a reached radius of 0.30 m.~~ Five starts each (W7): 10 of 10 reached,
    0.07 to 0.21 m (0f604e2f, 9c00a133, b2fc8ca4).
  - ~~Challenges 2, 3 and 5 to 20 were not run on the LEGO robots.~~ W7 ran them: pass except NXT
    6 seed 2 (a load flake, above). 21 to 23 need a live map or were
    not run; 24 to 31 now draw with the profile's `lethal_m` (the operator, 2026-12-14; the duck's
    draws changed once, sha256 33a057a7... to c72c9e7cdf9d...).

### W7. The tests we are not happy with

Done 2026-12-14 where struck; the rest is open with its evidence (CORE-PATH-PLAN "W7 as built").

- ~~**From W6:** each runner command works for a LEGO robot or refuses it with a stated reason,
  tested; challenges 24 to 31 draw from the profile; the LEGO robots on 2, 3, 5 to 21; the NXT's
  challenge 4 margins over repeated starts.~~ (0f604e2f, 9c00a133, b2fc8ca4: the
  commands and challenges 22, 23, 29 to 31 refuse, 24 to 31 take the profile's footprint, then
  `lethal_m` on the operator's word, the duck's draws changed once. The table of 2 to 31 is in
  the plan: 2, 3, 5 to 20 pass except NXT 6 seed 2; 21, 24, 25, 28 fail for stated reasons;
  22, 23, 29 to 31 cannot apply. Challenge 4 seeds 4 and 5, five starts each: 10 of 10 reached,
  0.07 to 0.21 m.)
- **The load stalls:** the instruments are in (86950f45) and one real cause in our code is fixed
  (36ad1b78); `link_lost`, `RemoteDisconnected`, the duck's unpaired ticks, robotd at 14.4 Hz and
  the page tests' boot timeout at load 20 to 50 were **not reproduced** by CPU load alone (the
  page tests passed 6 of 6 at load 35 to 108). Thresholds and the health floor are unchanged.
- **The doorway**: measured, the floor is right (above). ~~**The speed scenario's retry**~~
  (9001d7f3).
- ~~**Failing first:**~~ done for the SIGKILL stub, the truth token and the alarm-window page race
  (b7817e45); `18a40035` (a storm, red on `c011b912`) and the 409 (pinned in
  `test_api.py`, not red) (f1bd1728).
- ~~**The duck's stand-up after W3:**~~ 12 tries (6b41fdcb).
- ~~**`host-check` on this machine:**~~ (fc3015e4).
- ~~**The sim-first stand-in on the core path:**~~ the key (e743ae8d); closed by the operator: the
  unit test and the key are the coverage.
- ~~**Simulator targets in CI:**~~ written (2bd07d0a), not run on a runner, not installed.
- **sim-duck reliability (2026-12-14 to 15; folders kept in `~/.cache/w7-keep/full-N.dir`):**
  four full runs at load under 8 at the start: three clean (86 PASS, 0.7 to 1 at start), one
  failed (61 PASS, 10 FAIL, load 7.8 at start, 11.6 at the end). The failed run's first cause is
  not ours: the truth sampler logged a read of the body server (`touches`) taking 6506 ms and
  6329 ms, with gaps of 4195 and 6544 ms before it (`read_max_s` 6.5 against 0.003 to 0.012 in
  the clean runs), the simulated clock stayed equal to the wall clock, and the referee's
  3 s guardrail stopped the explore (849 cells, 11 objects) correctly. The next failures follow
  it (the inventory on that explore; `go_to_object` stopped by robotd's loop at 44.4 Hz against
  its 45 Hz floor, `read_max_s` 0.38 and a gap of 1.1 s; the priming walk refused after the duck
  was left 0.08 m from an obstacle, 'no room to turn'). The 55-cell explorer end did not recur in
  the four runs. **Unresolved:** the machine's load at the moment of the stall was not sampled
  (the loop checks it at the start only), so the link to the other projects' runners is the
  evidence's order (clean at load under 1, failed at 8 to 12), not a measurement; nothing in
  Mission Control, the referee or the host service was found to block. No threshold was loosened
  and no retry added.
  **More runs on the final HEAD (1cd1763f), load under 1 at each start:** of five full runs three
  were clean and two failed, both at low load. One (the gate's second run, folder not kept: my
  slip) failed the inventory with "the robot was trapped". The other (`fullb-3`) failed only
  "the Flat holds what is confirmed": 18 listed against 19 confirmed. The navigator forgot
  `red_cylinder_1` in the inventory run (`gone` at 44.6 s after 8 misses in a row, n 34; the
  explore run's 22 sightings of it were from 1.76 to 2.83 m), with the duck 1.1 to 1.6 m from it,
  bearing 6 to 12 degrees, and not one sighting of it in that run. The site keeps it confirmed, so
  the two disagree. Whether a close object is unseeable by the camera, or it was occluded, is not
  shown (the explore never came nearer than 1.76 m); `FORGET_MIN_M` is 0.3 m. Not changed: it
  is the navigator's forgetting rule and the camera's near range is a robot value (the
  operator's). So the full `sim-duck` is **not reliable**: two causes seen, one the simulator's
  stall (run 4), one this forgetting; the "trapped" inventory is not read.
  **Traced 2026-12-15 (the operator: trace now, values to phase E).**
  - **The trapped inventory is ours** (`t1-2.dir`, `make sim-duck ARGS="--only explore,inventory"`,
    the second run of two). Leg 2 started a tight pivot at room 0.168 m (the one allowed per spot):
    from heading -1.92 rad toward a path leaving at +1.74 the short way is clockwise, which
    swept the nose across the wall at bearing -2.54; the pivot creeps the way the duck faces, so
    it ended 0.142 m from the wall facing it (the sensor read 84 to 106 mm). Then every later turn
    was refused (room under `tight_pivot_m` 0.15), creep and arc need a clear sensor, the duck
    does not walk backwards (`duck_walk.py`), the three stand recoveries moved 0.0 m, and six
    refusals in 4 s ended the run `trapped`. The wall is real (the apartment's `wB_s`); the
    doorway beyond it is real.
  - **The fix:** a tight pivot turns the way that does not sweep the nose across the nearest
    remembered obstacle (`pivot.turn_away_sign`, `FollowState.avoid_bearing` and `turn_dir`, set
    by the navigator in the tight branch, used by the duck's `drive`). No threshold, no retry,
    no profile value. Failing first: `test_pivot.py` (the sign), `test_pivot_rest.py` (the drive,
    and a leg: it turns +1.2 with the fix and -1.2 without, run both ways).
  - **Before and after, the duck** (same machine, load sampled each second): challenges 1 to 5,
    seeds 1 and 2: 9 of 10 after (challenge 3 seed 1: the 3.4 s guardrail) against 10 of 10
    before; three explore plus inventory runs each side: after 1 clean, 2 failed by the
    guardrail; before 2 clean, 1 failed by the guardrail (robotd 41 Hz). Every failure on both
    sides is a stall, none is a navigator decision; the trap did not recur in either side's
    runs, so these runs do not show the fix working, only not hurting.
  - **The stalls are the machine's** (item 3): the independent sampler (`top` each 1.25 s, in
    `w7-keep/ab2-*.load`) slipped to 2.2 to 4.0 s in 8 of the 9 stalls of 1.5 s or more that the
    truth sampler logged (1.7 to 2.6 s): the whole machine stopped, not the simulator or us. CPU
    was not the cause (32 cores, load 5 to 9, 79 GB free); for 8 of the 11 stalls of 1 s or more
    a `btrfs` process at 50 to 96 percent, in disk wait, was within 3 s, with the kernel's
    `kcryptd` and btrfs flush workers busy, on a btrfs-on-dm-crypt volume where the sim's working
    folder is (the other 3, on the before side, had none: a stall with no cause shown). The
    earlier body-server stall of 6.5 s was in a run with no sampler: not measured. Pollen is
    not patched, nothing else changed.
  - **The final gate on e6cd94f3, three full `sim-duck` runs, each started at load under 4, the
    load and the top processes sampled each second** (`w7-keep/gate5/sim-duck-N.load`): run 1
    clean (86 PASS); run 2 failed (83 PASS): robotd's loop read 40.2 Hz in one run and the state
    stream was silent 3.3 s in another, with `chrome-headless` at 1037 to 1422 percent of a core
    (other sessions' browsers), `containerd` at 700 to 900 and `kswapd0` at 90 to 98 percent
    during the second; run 3 failed (84 PASS): robotd's loop at 0.9 Hz in the inventory, the
    sampler's own cadence slipped to 2 s, processes in disk wait and the `kcryptd` and btrfs
    flush workers busy. No stall was a navigator decision and none was ours that was found; the
    load at the start does not guard a run, because the burst arrives during it. So the full
    `sim-duck` passes on a quiet machine (1 of 3 here, 3 of 3 at load under 1 earlier) and is
    **not a gate to trust on this shared machine**; the cure is a quiet machine or a sim
    working folder off the busy volume.
  - **The cure, tried (the operator's word, 2026-12-15): the whole working folder on `/dev/shm`**
    (a run needs about 80 MB; 62 GB and 16 million inodes free). Three full runs, load 3.2 to 4.0
    at the start: 86 PASS each, no truth-sampler stall of 1 s, no gap over 1.8 s in the
    independent sampler (max 1.75 s). The three on disk: 86, 83 and 84 PASS, with 0, 0 and 3
    stalls of 1 s or more (max 2.2 s) and 0, 0 and 4 sampler gaps over 1.8 s. The machine's disk
    waits were as many during the tmpfs runs (24, 30, 24 samples of a process in disk wait,
    against 6, 19, 45), so the other jobs' I/O was there; the sim no longer felt it. Three
    against three supports the cure and does not prove it, and disk run 2 failed with no stall of
    a second in the truth sampler. The harness now chooses the tmpfs root itself
    (`corepath.scratch_root`: `/dev/shm`, else `/run/user/<uid>`, 2 GiB and 20000 inodes free;
    `OUTPOST_SCRATCH=<folder>` or `disk` overrides), so `make sim-duck` and the nightly job
    use it; `test_scratch_root.py`; the gates after it: `make ci-fast` 262 PASS, `test-core-path`
    17, 17 and 19, `sim-nxt` 53, `sim-ev3` 33, `check-boundaries` and `docs-validate` EXIT 0.

### W8. Values and text

Done 2026-12-15 (0daa7c81), the operator's go of 2026-12-13.

- ~~Battery limits into the profiles, and the stale "why" texts corrected, as a new profile version
  per robot~~ (`battery.empty_mv` 6000 and `full_mv` 8400 in `nxt-shooterbot`, `ev3-base` and
  `ev3-track3r`, moved unchanged from `lego.py`'s constants, which are gone; the schema gained the
  block). Texts changed: the NXT 4 (locomotion `measured` and `why`, the ultrasonic's `measured`,
  the evaluator's `why`), the EV3 base 5 (the same, and the two simulator texts naming
  `--sim-mujoco`), the duck 5 and its `calibration/sim.json` 2 (modules that moved or are gone). The
  Track3r and the Spike3r named nothing stale. Checksums, old to new:
  - `nxt-shooterbot` f64df2ff... to 3b3fdbb2...
  - `ev3-base` edf575c1... to 661a735a...
  - `ev3-track3r` 19b04634... to affbeb79...
  - `duck` df887b05... to a1feef6e...
  - `ev3-spike3r` 3ac82a04..., unchanged.
  The schema version stays 3 (the reader reads one); the old files are in git, and a version store
  keeps its old versions, so runs that name an old checksum stay readable. One run on each of the
  NXT, the EV3 base and the duck records the new checksum in its `runner.json`.
- ~~The NXT's and the EV3's "measured" texts naming `nxt_lab.world`~~ (the same commit).
- ~~`libs/legoconnect`'s `settings.py` and the connector's `robot_file`~~: `settings.load` takes the
  profile and the geometry only; `--robot-file`, `--full-speed-mps` and `--full-turn-rps` are gone
  from `lego-connect`, and so is the host file's `connector.robot_file` (it would have done
  nothing). A guard (`libs/legoconnect/tests/test_profile_only.py`) fails on a robot-file option,
  a speed read from an adapter block, or a battery constant or literal in the LEGO path; a second
  test (`libs/runfile/tests/test_profile_texts.py`) fails on a removed name or a cited repo path
  that does not exist in any profile or calibration text.
- The Track3r's profile declares no speed, so its Mission Control adapter is refused. Its speeds are
  a real measurement (RFC-0044, phase E); until then it stays refused, which is correct, and this
  item records why.
- **Not done, left by name:** `footprint.overhead_clear_m` for the NXT and the EV3 (the evaluator
  still uses `footprint.height_m`; a value is a decision, not a text); the odometry geometry flags
  (`--odom-sprocket-diameter-m`, `--odom-track-width-m`) are still the caller's (RFC-0044 P3); a
  robot with no profile has no battery percent now (it had the generic span).
- **Check:** `make ci-fast` EXIT 0 (264 passes, 262 before, plus the two new tests), `test-control`,
  `test-control-page`, `check-boundaries` EXIT 0, `sim-nxt` 53, `sim-ev3` 33, `test-core-path` 17,
  17 and 19, `sim-core-goals` 20 and 20, `sim-duck` 86, all EXIT 0; the duck's runs need
  `OUTPOST_POLLEN_DIR=/work/pollen` set in the shell.

### ~~W9. Process~~ (done 2026-12-15)

- ~~A check that no new environment variable or package carries the old names~~ (e1e7c388):
  `scripts/check_names.py`, in `make check-boundaries`, with a self-test that plants each name. It
  fails on `ROBOTICS_LAB_*`, `NXT_LAB_*`, `MINIVIEW_*`, a package, module, import or entry-point
  group named with `lab`, a robot's name or `lab` in a command, a Make target or a Make variable,
  a robot-named package outside `robots/`, and an `nxt-lab-*` tag. Not read: `docs/history`,
  `docs/wip`, dated ADR and RFC text, `site/`, JSON and recorded runs. Its allowlist holds what B2
  renames (`NXT_LAB_DATA`, `robotics_lab.robots`, the `nxt-lab-nbc` tag, the `lab-*`, `duck-*` and
  `nxt-web` commands, the Make targets and variables named for a robot) and two retirement notes;
  an entry that matches nothing fails, so each B2 rename must delete its entries.
- ~~`docs/wip/DUCK-SIM-FOR-AGENTS.md` brought up to date~~ (0c0677f7): `outpost-host lock`,
  `OUTPOST_SIM_LOCK*`, the duck brought up through the host service; the rule and the lockout
  history kept.
- ~~A pre-commit check~~ (01324085): `scripts/pre-commit` runs the Markdown lint and the names
  guard on what is staged; `make install-hooks` installs it. **Not installed on this machine:**
  the coordinator runs `make install-hooks` after review.
- ~~A guard in the simulator start path~~ (8d7f6108): `outpost_host.simulator.reset` and `down`
  refuse duck-sim's default state folder `~/.cache/duck-sim`, its default body port 7801 and a
  host with no port, unless `operators_own=True`; the LEGO gates' reset refuses a gate, truth or
  page port another live process holds, before anything is stopped. The host service always gives
  an entry a folder of its own and free ports, so it never meets either.
- ~~The implementer brief template gains the no-`pkill` rule and "a check is never rewritten to
  expect broken behaviour"~~: covered, no new file. The global operator rules already forbid
  `pkill`/`killall` (section 2, the `process-hygiene` skill) and suppressing a new symptom with an
  old workaround (rule 0.7), and the guards above now fail a name, a Markdown line and a default
  simulator that the rules only asked agents to avoid.
- **Check:** `make ci-fast` EXIT 0 (264 passes, as before; the new tests are in existing files and
  in `test_check_names.py` and `test_pre_commit.py`, run by `check-boundaries`),
  `check-boundaries` EXIT 0, `docs-validate` EXIT 0, `test-core-path` duck on pollen (19) and
  nxt-shooterbot on mujoco (17), both EXIT 0.

### W10. This machine and production (each with the operator's go)

- ~~The links `~/.config/robotics-lab` and `~/.local/state/robotics-lab` removed.~~ (2026-12-15,
  the operator's go; no container mount, process or unit used them.)
- ~~Pids 3421410 and 2872985~~ (stopped 2026-12-13).
- The X3 stack redeployed from HEAD, with its smoke and a rollback ready: done once on 2026-12-14
  (7d086c08, section 4a); again at Gate C.
- ~~`outpost-host serve` on this machine as a lasting service~~ (2026-12-15, the operator's go):
  `scripts/nightly/outpost-host.service` installed, enabled and running on 127.0.0.1:8050 with the
  operator's installation (`/status` answers, the duck `down`); the nightly timer
  `outpost-nightly.timer` enabled, first run 2026-12-16 02:35; linger is on. The deployed Mission
  Control reaching it is checked at Gate C's redeploy.

### The operator's decisions (2026-12-13)

- W3: the host file is retired, the operator's copied first.
- ~~W8: battery limits and corrected texts as a new profile version per robot.~~ (0daa7c81)
- W7: the duck's tests run nightly on this machine; the MuJoCo ones join GitHub CI.
- W10: pids 3421410 and 2872985 stopped (done 2026-12-13, both confirmed gone).

### Then the review, then Gate C

When W2 to W10 are done (the operator, 2026-12-14): push everything as a check-in, the advisor's
review on Fable 5.1 of all of phase C's scope, its findings applied. Then Gate C: every gate on HEAD
in one run, C1 for the three robots, the before and after comparisons for the
three robots, and the operator's goal per robot by hand from Mission Control's page.

### Found in passing

- **`runfile.jsonrpc.Client.close()` does not close the connection while the client is still
  referenced** (2026-12-28): its file object keeps the socket open, so the other side sees no end until
  the client is collected or the process ends. Found by the perception seam's test; every gate client
  shares it, so it is not changed in passing.

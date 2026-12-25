# Navigator v2 and the simulator's firmware-in-the-loop: the plan

**Nothing here is built or decided.** Every item is a proposal for the operator to accept, change or
drop (rule 4: built and decided are kept apart). **Milestone A comes first**
([the plan](LEARNING-ARC-PLAN.md), "Milestone A: done when"); this is v2. No item starts before
milestone A is closed or the operator says so, and none touches its criteria or the sealed round.

Written 2026-12-25 from two research notes, both read whole: ideas from
ShisatoYano/AutonomousVehicleControlBeginnersGuide (MIT, a teaching repo) for the navigator, and
ideas from Athrill3's firmware-in-the-loop drone post for the simulator and the robots. Nothing was
run, built or installed for this page. Two corrections to the notes, checked at head 476851fb:

- The drift findings are on `main` (dc2a1367 is an ancestor of this head), in
  [the findings](LEARNING-ARC-FINDINGS.md): "The duck's map drift: where it comes from" and "The
  odometry correction in navigation: kept". Every figure below is from them unless stated.
- Several line numbers in the navigator note were off by up to six lines. Those below were read
  here; a cited name is the stable reference.

## The measured problems each item answers

All in the simulator, depth impairment on. The real duck, NXT and EV3 are unmeasured for each.

| Id | Problem | Source |
| --- | --- | --- |
| P1 | The odometry at 0.2 m/s under-reads: 3.1 cm per metre against 0.3 at 0.3 m/s; 72 % of walking ticks are at 0.2. Corrected in robotd and kept: 67 of 72 against 55, paired 15 against 3, exact McNemar p = 0.008 | map drift 1; odometry correction |
| P2 | mapd's fixes add nothing: belief error equals the odometry's, 49 % of fixes move it toward the truth; 97 % of `memory_moved` events are the 1.15 deg threshold | map drift 1, 2 |
| P3 | The depth impairment puts 2.04 cm rms on wall points, as much as the odometry (2.30); the drawn bias and scale explain little | map drift 3 |
| P4 | 23.2 % of remembered points near the duck sit over 3 cm into free space; the memory has no age (`navigator.py:405`) | map drift 3 |
| P5 | Failures sit where a gap is within a few cm of the common error: 33 of 42 are stalls (`NO_PROGRESS_S` 15 s, `goals.py:14`), 8 refusals; the attribution is a correlation | map drift 5 |
| P6 | Contacts come from obstacles not in the memory: every contact in the odometry A/B is ch25-s2's low box (8.2 cm), at most one point of it remembered | "The three contacts came from memory"; odometry correction |
| P7 | Thin obstacles: a chair leg touched at 0.078 m, the jaw into `chair3_leg1` by 2.2 mm; one 8x8 zone is 5.6 deg, about 6 cm at 0.6 m | "`reframe` in the simulator: not kept" |
| P8 | Load: robotd under its 45 Hz floor, lag no-verdicts, rtf under 0.95, body-server disconnects; the A/B's "lag max" 0.62, 0.99, 2.45 s, cause not found | OPEN-ITEMS; CORE-PATH-PLAN; K13 |
| P9 | The NXT's and EV3's `latency_ms` is 0, "unknown, not measured" (`latency_measured` in their profiles); nothing tests the deadman or lease under a real-shaped link | the profiles |

## The order

| Step | Item | Gate to the next |
| --- | --- | --- |
| 0 | Milestone A closed, or the operator's word | the final round read |
| 1 | A1a: read mapd's matcher | a written answer |
| 2 | A2: obstacle memory with evidence, ageing, careful clearing | offline: carved share near a true obstacle about 0; criteria 1 to 4 clean; the paired lab |
| 3 | A1b: a scan aligner, only if A1a leaves a gap | offline wall residual falls |
| 4 | A3: online odometry estimation | offline convergence to 0.877 and 0.025; needs A1's reference |
| 5 | A4: candidate motions, only if stalls are veto loops | the stall classification |
| 6 | A5: wall-line fitting | offline gap-width error falls |
| B1 | link latency and fault proxy | one real link measurement (the operator's) |
| B2 | CPU-quota test legs | one real-board speed ratio (the operator's) |
| B3 | lockstep MuJoCo with the LEGO gate | an ADR-0027 amendment, decided first |
| B4 | ev3dev userland in QEMU | B1 and B2 done, a gap still named |
| B5 | Athrill | the operator's decision after B1 to B4 |
| C1 | Gemini Robotics-ER, offline accuracy on recorded and rendered frames | its points against the truth, per object and range |
| C2 | Gemini as a pointing plugin: "go to the object" goals | C1 good enough; ADR-0028's amendment decided |
| C3 | Gemini planning missions through Mission Control | C2; STOP and every guard unchanged |

The tracks are independent; C waits for the cameras on the LEGO robots. Within A the order
follows what the findings leave after the odometry correction: P4, P6, P5.

## How every item is evaluated

1. **Offline replay first**, on the 273 recorded runs and their `world` snapshots. The scripts are in
   `/home/marko/.cache/rls/drift/`, outside the repo; an item that needs them first moves what it
   uses into `scripts/`.
2. **Criteria 1 to 3 as no-regression, 4 as the stop rule.** Contact is read by `contact_samples`
   (`libs/runner/src/outpost_runner/contact.py`); any new contact stops the arm.
3. **The paired lab:** a `--nav-fix` arm (`NAV_FIXES`, `libs/runner/src/outpost_runner/remote.py:62`,
   off by default) on the 12 flaky scenes of criterion 5 or harder ones (ch24, ch25's low box,
   ch28), six repeats, `--seed s --depth-impairment s`, interleaved, exact two-sided McNemar.
4. **The power problem, before any arm runs.** Against `odo` (67 of 72) a new arm can fix at most 5:
   5 against 0 gives exact p = 0.0625, so criterion 5 cannot pass on those 72 pairs. For scale: 15
   against 3 gives 0.0075, 9 against 1 gives 0.021, 7 against 1 gives 0.070. Decided for
   milestone A (the operator, 2026-12-25): criterion 5 compares against main before that day's
   work (b371fb51, robotd v1). A v2 item compared against the arm it builds on needs 12 repeats
   (144 pairs; 6 against 0 passes) or the stretch scenes; which, is decided per item.
5. Criterion 6 (rtf at least 0.95) guards each item's tick cost; criterion 7 is re-checked when
   the memory's error terms change.

**Dependencies.** navcore imports no numpy (`libs/navcore/pyproject.toml`: runfile, worldmodel,
robotgate). Every item is standard library only. A new dependency (numpy, scipy, QEMU, Athrill) needs
the operator's approval first; each item says whether it has one.

## Track A: the navigator

### A1a. Read mapd's matcher

- **Add:** a note, no code: what `maploc` `track` matches (frames to keyframes or to a grid), at
  what rate, with what gates, and what it does in an unobservable direction. Pollen's source is
  pinned in `robots/duck/sim/pollen-pins.json`.
- **Where:** a section in [the findings](LEARNING-ARC-FINDINGS.md).
- **Problem:** P2. The findings say the matcher "was read, not run"; RFC-0035 section 3 says mapd's
  keyframes are linked by the odometry and "scan matching does not correct the scale". If mapd
  already matches scans, the result we measured is that matcher's, and a second one would repeat it.
- **Rules:** reading only. **Dependency:** none. **Gate:** A1b and A3 wait for it.
- **Not covered:** running it; the real duck's mapd; Pollen's code is not ours to change (robotd's
  patch is the one exception, RFC-0035).

### A1b. A scan-to-memory aligner, only if A1a leaves a gap

- **Add:** align each fresh frame (up to 64 points, about 0.4 s apart) to the memory within about
  0.8 m and apply a small rigid correction to the belief. The AVCBG repo has no matcher: its
  `ndt_map.py` is a representation with no registration step. The aligner is ours to write.
- **Where:** a new `libs/navcore/src/navcore/align.py`, called from `Navigator._remember_frame`
  (`navigator.py:924`), applied through the `Localizer` (`frames.py:80`) so `memory_delta`
  (`frames.py:201`) moves the memory. Behind `--nav-fix align`.
- **Problem:** P1 and P4 where nothing corrects the odometry: the real duck and the LEGO robots
  (`plugins/dead_reckoning.py`).
- **Limits:** one 45 deg view of one wall observes only the offset perpendicular to it; a corridor
  leaves the along-corridor drift free; a per-run sensor bias is common to every point and looks like
  an offset (P3).
- **Rules:** truth rule fits (own sensor, own memory). Profile rule: the match distance, minimum
  points and maximum correction per frame are profile numbers with `provenance`.
- **Dependency:** none, about 150 lines. **Evaluation:** offline, the "odometry, relative" wall term
  (2.6 cm rms) and the 12.3 % over 3 cm into free space, with and without; then the lab.
  **Gate:** the residual falls and `memory_moved` events do not rise.
- **Not covered:** the LEGO robots' one echo (`range1d`), too little to align; the real duck.

### A2. The obstacle memory with evidence, ageing and careful clearing

- **Add:** per-cell evidence in place of the add-only point memory: a hit raises, a ray through
  lowers, both clamped; an age; clearing of stale and drifted points; a per-range floor-noise model
  for the low band in place of the flat `LOW_FRAMES = 3`. AVCBG's `log_odds_grid_map.py`
  (`update_ray`, Bresenham) is the textbook form; a zone is a cone, so the inverse sensor model is
  ours.
- **Where:** `libs/navcore/src/navcore/memory.py` (`persistent_low`, line 10; `LOW_FRAMES`, line 7),
  `Navigator._remember` (`navigator.py:910`), `_remember_low` (940), `forget_blocked_near` (1266).
  The cost grid reads the memory as `explained_by` (`grid.py:136`, `navigator.py:908`) and keeps its
  exact-point clearance model. Behind `--nav-fix evidence`. It sits beside `low-reach` and
  `arc-room` (both in `NAV_FIXES`, built on `duck-low-reach-arc-room`; their lab result is not in the
  findings) and builds on that result when it exists.
- **Problem:** P4 (the drift part: a bias common to old and new returns moves both, and carving
  does nothing about it), P6 (the low box seen 0.6 to 1.7 m out against `layer_m` 0.6 and
  `low_reach.layer_m` 1.0), part of P5 (a gap closed by a phantom point).
- **The risk is P7: erasing thin chair legs.** A ray through a zone that a 3 cm leg half-fills would
  erase a real obstacle behind a miss, and contacts are absolute (criterion 4). So the carving rule
  is conservative: carve only where the zone's return is farther than the point by more than the
  range noise at that range; only on fresh frames, placed at their capture pose; never the low band;
  never inside `min_range_m` (0.12, `robots/duck/profile.json:373`); never a cell seen as an
  obstacle in N frames. The first arm ships with clearing off (evidence and age only); clearing is
  a second arm.
- **Rules:** truth rule fits. Profile rule: the weights, clamps, carve margin, N and the
  floor-noise model are profile values with `provenance`; AVCBG hard-codes them, and copying that
  breaks rule 1.
- **Dependency:** none, pure Python on `dict` cells (about 64 zones x 20 cells a frame, not measured).
- **Evaluation:** offline: of the points over 3 cm into free space, the share removed (the gain);
  of the points within 3 cm of a true obstacle (`scene.xml` boxes), the share removed, which must be
  about zero (a leg is that number). Then criteria 1 to 4, then the lab on ch25-s2 and the 12 flaky
  scenes (see the power problem). **Gate:** the second share about zero and 0 contacts.
- **Not covered:** the real sensor (the impairment is NVIDIA's priors, not measured); moving
  obstacles; the LEGO robots; the camera's object forgetting (`looking.forget`, its own rule).

### A3. Online odometry estimation

- **Add:** a constant-parameter filter over the odometry's own parameters (`scale_by_speed`,
  `lateral_by_speed`), after AVCBG's `ukf_ext_params_calibrator.py` (a UKF for a sensor's mount).
  It estimates from the fixes against the odometry and writes a measurement with provenance, never
  a constant in code.
- **Where:** a calibration step beside the profile store (RFC-0034's measurements), not in the
  navigator's tick. The simulator's correction lives in robotd
  (`robots/duck/sim/patches/robotd-odometry-scale.patch`, `robotd-sim.toml`: 0.877 and 0.025 at
  0.2 m/s) because "a correction made in the navigator is undone at the next fix" (RFC-0035
  section 14); the estimator feeds that table and does not repair the belief.
- **Problem:** P1 on the real duck and the LEGO robots, where the table is unmeasured or absent.
- **The limit:** mapd's pose is built from the odometry (P2), so their difference is zero if the
  matcher adds nothing. The estimator needs an independent reference: A1b's aligner, or the walls.
  Without one it estimates nothing. The note's arithmetic, not measured: about 5 mm a second of
  sideways error against 3.3 mm of independent fix noise, so 20 to 30 s of walking.
- **Rules:** truth rule fits; profile rule fits only if the output is a profile measurement.
- **Dependency:** none. Real-robot runs and any change to a real variant are the operator's
  (project rule 6).
- **Evaluation:** offline on the 273 runs: does it converge to 0.877 and 0.025 at 0.2 m/s and to
  1.000 and 0.000 at 0.3? Then a simulator run from a wrong table (0.851, 0.0): does it recover?
  **Gate:** both, and A1's reference exists.
- **Not covered:** the real duck's play (unmeasured, `REAL-DUCK-MEASURE.md`); heading (yaw gain
  0.997 on the spot; not the dominant term).

### A4. Choosing among candidate motions, only if stalls are veto loops

- **Add:** the sweep guard's test run for several candidates (straight, arcs, creep, turn on the
  spot) with the choice going to progress and clearance, in place of a veto and a replan. AVCBG's
  `dwa_controller.py` is the idea: a window of reachable motions, each predicted and scored.
- **Where:** `libs/navcore/src/navcore/sweep.py` (`sweep_hit`, line 14; the navigator's
  `_sweep_hit`, `navigator.py:845`, called at 1705). Each candidate's predicted motion comes from the
  locomotion plugin (`duck_walk`, `diffdrive.py`), not a unicycle: the duck crabs and creeps in a
  pivot. The candidate set is a profile value. Behind `--nav-fix candidates`.
- **Problem:** the 33 stalls of P5, only if they are veto loops. That is not shown: the findings'
  attribution is a correlation, and the sweep guard's keep decision is not in them.
- **Rules:** truth rule fits (memory only; it cannot help with what is not in memory, P6).
- **Dependency:** none, 150 to 250 lines.
- **Evaluation:** first classify the stalls and refusals of the `odo` arm (5 stalls, 1 contact,
  `/work/microduck-nav-runs/r6/night-odo/`) by veto and replan counts in the last 15 s. No veto
  loops: drop the item. Otherwise replay the chosen candidate offline, then McNemar on the stalls'
  scenes. **Gate:** the classification.
- **Not covered:** `LocalController` (`interfaces.py:274`), which holds this slot for the learned
  controller, the simulator's until the safety review (rule 7).

### A5. Wall-line fitting for gap width

- **Add:** a robust line fit (RANSAC, AVCBG's `ransac_line_fitter.py`) on the wall points near a
  gap, so the gap width and the planner's wall use the line. It averages random error and rejects
  outliers such as the navigator's own probe points (8 % of the memory).
- **Where:** the clearance model's point input (`navigator.py:908`, `grid.py:91`, `grid.py:306`).
  Behind `--nav-fix wall-lines`.
- **Problem:** P4 in part. It cannot remove a bias common to a whole wall, and how much of the
  sensor's 2.0 cm is random is unknown.
- **Rules:** truth rule fits; inlier distance and minimum inliers are profile values.
- **Dependency:** none (standard library).
- **Evaluation:** offline: gap-width error against `scene.xml` over the 273 runs, before and
  after. **Gate:** the error falls. Last, small, safe.
- **Not covered:** curved or cluttered edges; a chair's legs are not a line.

## Track B: the simulator and the robots

"The navigator works in the simulator" is not "the robot works". The problems are P8 and P9. Nothing
here models the robot's mechanics: K8, K41 and K49 (the simulator's odometry and gait) are not
firmware problems and stay open for a real measurement.

### B1. The link latency and fault proxy on the gate

- **Add:** a proxy on the gate's TCP socket, between the connector and the gate: delay, jitter,
  drops and reordering, with numbers from a real Bluetooth or Wi-Fi round trip.
- **Where:** `libs/gateserver/src/outpost_gate/` (the one server both gate programs use: the lease
  and the JSON-RPC protocol) and `libs/simhost/` as an environment option, so a test, a challenge
  and Mission Control share one bring-up (core path). The measured shape goes in `latency_ms` and
  `latency_measured` of the NXT's and EV3's profiles.
- **Problem:** P9, and the liveness rule behind `link_lost` and `RemoteDisconnected`
  (`online_after_s`, wall time): a test that sets the link's shape instead of waiting for load.
- **Rules:** truth rule fits (below the navigator). Profile rule: the shape's numbers are profile
  values, `provenance: measured` once measured; until then placeholders marked "assumed".
- **Dependency:** none (standard library sockets). **Needs the operator:** one real link
  measurement (project rule 6).
- **Evaluation:** `sim_nxt` and `sim_ev3` with the proxy on: the deadman, the lease and `lag`
  no-verdicts seen on purpose. **Gate:** the measurement.
- **Not covered:** CPU, firmware, the AVR motor controller, the ultrasonic's polling.

### B2. CPU-quota test legs

- **Add:** a leg that runs the EV3 gate, and the duck's robotd and mapd, under a CPU quota (cgroup
  `cpu.max` or `taskset`, with a stress neighbour), sized from one measurement on the real board:
  its single-thread speed against the workstation's.
- **Where:** `libs/simhost/` (the host service starts the process under the quota) and a leg of the
  core-path suites; the quota is a profile or installation value.
- **Problem:** P8. It reproduces the 45 Hz floor and the lag no-verdicts with a known cause, not by
  accident at load 15. OPEN-ITEMS records that load alone is not always the cause (load 17 to 45 of
  our own passed), so the leg also tells which cases are load.
- **Rules:** truth rule fits; the ratio is a measurement. **Dependency:** none beyond Linux's
  cgroups. **Needs the operator:** the board's ratio.
- **Evaluation:** floor and lag counts under the quota against without. **Gate:** the ratio.
- **Not covered:** the board's cache, memory and I/O; x86 against ARM is a rough scale.

### B3. Lockstep MuJoCo with the LEGO gate

- **Add:** a stepped virtual clock for the LEGO simulator: the gate program and `MjWorld` advance
  on an injected clock, the navigator on the same one. For the NXT and the EV3, rtf becomes a speed
  and not a validity condition, and a batch can run faster than real time.
- **Where:** `apps/ev3-gate/ev3_sim_mujoco.py`, `libs/mujoco/`, the gate server's clock, the
  referee and runner (`libs/runner`), and the navigator's clock reads.
- **Problem:** P8 for the LEGO robots, K13's cause 1 (physics paced by wall time) for them.
- **A decision first:** ADR-0027 decision 4 ("the platform keeps wall time"; a run under the rtf
  threshold is `rtf_low`, no verdict) needs an amendment: virtual time as an environment option, the
  rtf and lag guards kept as the pre-real check. RFC-0025 section 8.4 left a pause-and-step clock
  open. A clock does not break the truth rule, but its source is a new seam to show in
  [the architecture](../architecture.md).
- **Dependency:** none. **Evaluation:** one run twice gives one trace; the LEGO challenges' pass
  counts against the wall-clock path (paired); no lag no-verdicts under load.
- **Not covered:** the duck (Pollen's robotd and body server read the wall clock, K13; whether a
  clock can be injected without patching them is unknown); real-robot timing.

### B4. ev3dev userland in QEMU

- **Add:** `ev3_gate.py` (standard library, Python 3.5 syntax, never run on a brick) run on the
  ev3dev armel userland under QEMU, against a fake sysfs or a small sysfs model MuJoCo feeds. QEMU
  has no TI AM1808 board, so the kernel and drivers do not boot as on the brick: userland only.
- **Where:** `apps/ev3-gate/tests/`, a leg of `sim_ev3`.
- **Problem:** the Python 3.5 and armel fit of the one file that runs on the brick, and a rough
  CPU-speed check. Its logic already runs unmodified in the simulator.
- **Dependency:** QEMU and an ev3dev rootfs: **new, the operator's approval first.**
  **Gate:** B1 and B2 done, and a gap they leave is named.
- **Not covered:** drivers, sensor timing, cycle accuracy.

### B5. Athrill, last

- **Add:** Athrill with its armv8a target for the duck's Linux (the aarch64 builds of robotd and
  mapd under an emulated CPU), and a new ARM7TDMI target for the NXT.
- **Why last:** Athrill has no ARM7TDMI (NXT) or ARM926 (EV3) core; the NXT needs a target, the
  AT91SAM7 peripherals, the AVR and the Bluetooth chip: months. The duck's board is not named in
  the repo. The emulation is functional, not cycle accurate, so the serial, Bluetooth and CPU-limit
  gaps stay mostly open. The project is young: a 2026 rewrite, one vendor. B1 and B2 reach most
  of the gain.
- **Dependency:** Athrill: **new, the operator's approval first.** **Not covered:** everything; a
  decision for after B1 to B4.

## Track C: Gemini Robotics-ER for perception and missions

Gemini Robotics-ER takes an image and a question and returns points, boxes, trajectories or a
plan, in seconds. It is eyes and a planner, never the driver: the navigator, its guards and STOP
keep the robot safe. The model facts (`gemini-robotics-er-2-preview`, pricing, the free tier's data
use) are from the arm plan's research (`docs/wip/ARM-RESEARCH.md` on the `arm-plan` branch),
not checked here.

**The cameras.** The LEGO robots get the operator's OAK-D Lite and Intel RealSense D435f (work in
progress): [RFC-0039](../rfc/RFC-0039-lego-sensor-kits.md) section 2.2 puts them at the front,
tilted down, rendered in MuJoCo from a camera at the mount; the drivers exist
([ADR-0042](../adr/ADR-0042-one-sensor-viewer.md): `oak`, `realsense`) and nothing has run on a
real camera. The duck's camera today is a stand-in that returns guessed detections, not images
(`robots/duck/profile.json`, `sensors.camera`; `libs/runner/src/outpost_runner/sim_camera.py`);
whether Pollen's simulator renders a frame, and whether the real duck has a camera, is not checked.
So the LEGO robots come first.

### C1. Offline accuracy first

- **Add:** a script that sends recorded or rendered frames with a question ("where is the blue
  box") and compares the returned points with the simulator's truth for that object: error per
  object, range and lighting; how often it answers nothing or the wrong object; time per call.
- **Where:** `scripts/`, outside every run; it never produces an evaluated run (it assembles its own
  stack, so it is a probe, not the core path).
- **Rules:** truth is used only to judge. **Dependency:** none (standard library HTTP); a key in a
  gitignored file, never in a commit; Google's SDK would be new and the operator's to approve.
  Frames from the operator's home stay off the free tier until its data terms are read.
- **Gate:** the error small enough to aim the navigator (a number to set from the navigator's own
  goal tolerance), and the operator's go on the cost.

### C2. A pointing plugin: "go to the object"

- **Add:** a perception plugin that turns a camera frame and an object's name into a bearing and a
  range (from the depth image), and a goal for the navigator. The navigator plans and drives; the
  plugin only names where.
- **Where:** a new image method beside `camera.info` and `camera.detect` (the camera seam returns
  detections today, not images), the plugin behind its interface in the profile's `plugins`, its
  numbers (rate, timeout, minimum confidence) profile values with provenance.
- **Rules:** the truth rule holds: the frame is the robot's own camera's, real or rendered at the
  mount. ADR-0028 needs an amendment first: a remote model has no checksum; only runs replayed from
  a recorded-answer cache can be evaluated, and the cache's hash is in the model's name. The API key
  is kept out of the navigator's environment (the allowlist of
  `libs/runfile/src/runfile/childenv.py`, RFC-0053 part 2; it was `NOT_INHERITED` in
  `libs/runner/src/outpost_runner/remote.py`) and handed to the plugin's process only.
- **Evaluation:** a goal set of named objects in the LEGO scenes, paired arms (the plugin against
  the scene's known object position), contacts as the stop rule.

### C3. Missions through Mission Control

- **Add:** Gemini as a mission planner calling Mission Control's API as tools ("the EV3 to the
  door, then the NXT to the box"). Mission Control and the navigators run it.
- **Rules:** STOP, guardrails and refusals unchanged; Gemini never sends a motion command.
  **Evaluation:** a mission set judged by the referee's truth, not by Gemini.
- **Not covered:** the real robots (rule 6); the duck until its camera is checked.

## Not to take

| Idea | Reason |
| --- | --- |
| EKF, UKF or particle filter for the pose | Nothing to fuse: the fixes carry nothing the odometry lacks (P2), and a filter cannot remove an error no measurement carries; fix noise and memory moves are never the largest term in the 42 failures |
| IMU fusion | Heading is not the dominant term |
| Hybrid A*, state lattice, RRT family, PRM, GA, PSO, ACO, Q-learning | The search is not failing: A* returns a path on a 5 cm grid and the failures are in the margins; these plan for a turning radius or a high dimension |
| D* | P8's lag grew with replans, but the planner was not shown to be the cause; profile the tick first |
| Stanley, rear-wheel feedback, LQR, MPC | Ackermann models; the duck has a gait, the LEGO robots are differential drive; MPC adds casadi and do-mpc |
| MPPI | `LocalController` is that slot, the simulator's until the safety review (rule 7) |
| L-shape fitting, clustering, VFH, kd-tree, CV/CTRV | They assume 360 deg scans or moving agents; 64 points at 0.2 to 0.6 m give no rectangle's orientation |
| Potential field | Local minima; we have a tuned quadratic margin (`margin_cost`, `grid.py:27`) |
| Floor-based sensor-mount calibration | The drawn bias and scale explain about 14 % of the sensor term; the head bobs; pitch and bias are confounded |
| Elastic bands | Small expected gain; a distance transform to write or scipy to add |
| Copying AVCBG code | MIT allows it, but its constants are hard-coded (rule 1), it needs numpy and Python 3.14, and its own notes call it a teaching repo |
| Gazebo-as-functions or Hakoniwa lockstep for the duck | Pollen's daemons read the wall clock; patching them is not ours (K13) |
| The post's numbers (2 us sync, 75 us a call, 1.2x real time) as ours | Not verified; the linked posts were not fetched |

## Not covered by this plan

- No item has been run. Every gain, cost and effort figure is an estimate from the findings'
  numbers; the carve cost per frame and the estimator's signal to noise are the least certain.
- Pollen's matcher (`maploc`), the lab result of `duck-low-reach-arc-room` and the sweep guard's
  keep decision were not read for this page; A1a and A2 depend on them.
- The LEGO robots' challenge records: whether A2, A3 and A5 carry to `range1d`'s one echo is a
  question, not a claim.
- AVCBG's book chapters, most component bodies and tests; Athrill's licence in full; whether
  Athrill builds here.
- Any date: milestone A's finish is not predicted and this plan sets none.

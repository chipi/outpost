# RFC-0042: The Workshop: a bench for every sensor, its seams with Mission Control and the Observatory, and its phases

**Status:** Proposed, 2026-12-09. The plan, its timing and its phases accepted by the operator the
same day ([the plan](../wip/WORKSHOP-PLAN.md)); the product is
[PRD-007](../prd/PRD-007-workshop.md); the sensor profile and unit formats are
[RFC-0043](RFC-0043-sensor-profiles-and-units.md). Revised 2026-12-09 after the advisor's review
([docs/wip/ADVISOR-REVIEW-2026-12-09-WORKSHOP.md](../wip/ADVISOR-REVIEW-2026-12-09-WORKSHOP.md));
the operator accepted all its findings. Revised 2026-12-15 with the cameras' first day and the
operator's answers ([the requirements and their evidence](../wip/WORKSHOP-FROM-THE-VIEWERS.md)):
the viewer and its sensor reader, one viewer shared with Mission Control and the Observatory, the
device's own calibration and firmware as inputs, the link, drops and streams, and detection
benches. Built in part, 2026-12-16: see "Built" at the end.
**Date:** 2026-12-09
**Builds on:** [ADR-0038](../adr/ADR-0038-apps-on-one-platform.md) (apps on one platform,
section 3.1), [RFC-0033](RFC-0033-seams-and-standards.md) (the seam register),
[RFC-0039](RFC-0039-lego-sensor-kits.md) (the sensor kits),
[RFC-0038](RFC-0038-navigator-for-any-robot.md) (`range1d@1`),
[ADR-0021](../adr/ADR-0021-one-design-system-and-3d-stage.md) (one design system and 3D stage).

## 1. Motivation

PRD-007 says what the Workshop is for: every sensor listed with sourced facts, benched in a
simulator and live, the two compared, and our settings changed with evidence. This RFC says where
it runs, what it reads and writes, which seams it uses or adds, and in what order it is built.

## 2. What there is (read 2026-12-09, on main)

- **Sensor numbers** are in each robot profile's `sensors` block, validated by `SENSOR_KINDS`
  (`libs/runfile/src/runfile/profile.py:202-231`): kinds `tof8x8`, `camera`, `range`, `colour`,
  `gyro`, `imu`, `odometry`, `scan2d`, `image`, `depth_image`, with ROS-shaped fields
  ([SENSORS-VS-ROS](../wip/SENSORS-VS-ROS.md)). The EV3 base's `range` says `range_m: 2.55` and
  "assumed, not measured" (`robots/ev3-base/profile.json`).
- **Live readings** already reach Mission Control: `GET /api/v1/robots/{id}` carries
  `status.sensors` under the ids of `capabilities.sensors` (the NXT's ultrasonic as `{range_m}`),
  read with no lease (`apps/mission-control/CONTRACT.md`), at the robot's `rates.state_hz` (2 in
  `apps/mission-control/robots.ev3/ev3-1.json:20`), at most `max_state_hz` (10). The LEGO connector
  streams the range as frames on a second socket
  (`libs/legoconnect/src/outpost_connect/connector.py:92-154`), polling the gate at `POLL_HZ` 20
  (line 27).
- **Leases** are the gate's; Mission Control's `POST /robots/{id}/lock` acquires one; STOP needs
  none (`apps/mission-control/CONTRACT.md:90-100`).
- **Runs**: format 2, written by every writer and read by the Observatory
  (`apps/observatory/CONTRACT.md`, "Runs on disk"). Mission Control reaches the Observatory only
  through its API (ADR-0038 rule 4).
- **Simulators**: `libs/simhost` (host kind, seam 5), scene files `runfile.scenefile` (seam 12),
  the LEGO robots in MuJoCo ([RFC-0037](RFC-0037-lego-in-mujoco.md)).
- **Apps**: `apps/mission-control`, `apps/observatory`, `apps/nxt-web`, `apps/ev3-gate`; one web
  library `libs/web` and one origin, the Observatory forwarding `/control/` to Mission Control.

## 3. Proposal

### 3.1 Its place under ADR-0038

[ADR-0038](../adr/ADR-0038-apps-on-one-platform.md) (accepted 2026-12-09, superseding ADR-0025)
adds an app by the state it owns. The Workshop's job is neither operating a robot nor explaining a
run: it is **testing a sensor**, and most of its sensors are not on a robot (a camera on the desk,
a lidar on order). Under its rules:

1. **The state it owns (rule 7):** units, and proposals to change sensor pages, bench files and
   adapters (whose writer is the repository, by reviewed change). Bench sessions are runs; the
   program that records them writes them.
2. **Same platform (rule 5):** one more process behind the same origin and shell (`/workshop/`,
   forwarded as `/control/` is), the same `libs/web`, ADR-0021's design system. ~~No new container.~~
   **Amended 2026-12-21: reversed.** The operator, 2026-12-21: "We should by default start all 3
   apps". The Workshop is a container of its own in the deployed stack (`scripts/deploy.py`, the
   third service beside the Observatory and Mission Control, `apps/workshop/Dockerfile`), so "No new
   container" no longer holds; the one origin does. Built in code, **not run**: no image has been
   built or run and no deploy has happened.
   The sensor reader is a separate program on each machine with sensors, whose streams pages reach
   outside the origin (ADR-0042 decision 5).
3. **What it never does (rules 1 to 3):** drive, hold STOP, write a profile version, edit a
   robot profile's robot-side numbers (port, mount, reflex), or write to git. It asks Mission
   Control for a lease or a motion bench (rule 2), and writes proposals as files (section 3.7).
4. **Robot calibration stays Mission Control's** (odometry, the error budget's terms), and so does
   every bench that needs the robot to move: **decided by the operator 2026-12-09**, a bench file
   that says `needs_motion` is run by Mission Control as a calibration under a lease; the Workshop
   asks for it through Mission Control's API and reads the session. A unit's sensor calibration (a
   range offset, a camera's intrinsics) is the Workshop's to propose and its record to own; it is
   applied as a profile version on that machine, which Mission Control writes (RFC-0043 section
   3.4). Open question Q2, decided.

The alternative, the Workshop as Mission Control pages, is in section 6.

### 3.2 What it holds

| Object | Where | Owner |
| --- | --- | --- |
| Sensor page (a model) | `sensors/<id>/sensor.json` in the repository (RFC-0043) | reviewed like code |
| Unit (a physical sensor) | the Workshop's units file under the installation's `state` folder, which the installation file's `units` key points to (RFC-0043 section 3.3); each unit has a `history` of `{at, where, by}`, appended on accept | the operator's machine |
| Bench | `sensors/benches/<kind>/<name>.json` plus its scene file | reviewed like code |
| Session | a run, format 2, extended, key `workshop/<bench>/<run>` (section 3.5) | the run store |
| Proposal | a proposal file (the diff plus the evidence) in the Workshop's state folder; an agent or the operator opens the pull request by the usual path; the app has no git write or push rights | the operator accepts |
| Adapter | `libs/sensorsim` (new): one adapter per kind, attached to a body, so the same code serves a bench stand and a robot; RFC-0039's kits use it | reviewed like code |

The Workshop keeps a small SQLite index (search, facets, last session) rebuilt from these; it is
never the source.

### 3.3 Seams

| Seam | Use | New? |
| --- | --- | --- |
| Sensor profile (`runfile`, JSON Schema) | read by Mission Control, the runner and the navigator; the Workshop proposes changes | new, 19 in RFC-0033's register, added with W0a |
| Unit record (the Workshop's units file) | read by Mission Control (the Body inspector, later) and the runner | new, 20, added with W0a |
| Run format (8) | a session is a run: `kind: "bench"`, `units`, `bench`, `mode` (simulator name or `live`), `role`, and its inputs (section 3.4), added to `libs/runfile/src/runfile/schemas.py` additively (ADR-0034 decision 3) | extended, additive |
| Gate and leases (3), LEGO connector (18), camera socket (7) | every live session on a robot takes the lease (`POST /robots/{id}/lock`) and never calls drive, so no mission starts on it; a unit on the desk takes none. The LEGO connector's own `robot.state` read takes no lease (`outpost_connect.connector`, its module docstring; `robot.state` is one of the gate's lease-free reads), so a live session reads LEGO sensors while another client holds the lease | existing |
| Simulator host (5), scene file (12) | bench scenes are scene files; one simulator job under the lock | existing |
| Bench case | the Observatory hands a run key, a tick window, a pose and a target to the Workshop | new, small: a URL with the run key and window, no new store |
| Mission Control calibration (10) | a `needs_motion` bench: the Workshop asks Mission Control to run it as a calibration of kind `bench`, which takes the lease, drives, and records the session | existing API, a new calibration kind |
| Navigator A/B | stage 8: a proposal of navigator numbers runs the navigator's bench (today `lab-challenge` A/B) with the old and the new profile | existing command; navigators already take `--profile`, so the override is new for `lab-challenge` only, and the new profile is the proposal branch's file (RFC-0043 section 3.4) |
| Workshop API | pages and agents ↔ the Workshop: HTTP JSON, versioned in `apps/workshop/CONTRACT.md`, an MCP server like the Observatory's | new, 21, added with W0b |

A sensor on the desk (a camera on USB) is read by the sensor reader on the machine it is plugged
into, never by the Workshop's process ([ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) decision
3); no gate is involved and no robot is leased.

Added 2026-12-15, aligned with [ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) (accepted
2026-12-16), which governs where the two disagree:

| Seam | Use | New? |
| --- | --- | --- |
| Sensor reader | the one process that opens a device read with its maker's SDK (the two cameras, the RPLIDAR, the Pi's ToF and IMU; not the duck's or the LEGO sensors), on the machine it is plugged into (the X3 first; the Mac later if the operator wants one). Its clients: the Workshop (the control seam, one controller), a robot's navigator (seam 7, `CAMERA_CONTRACT`, detections only), the viewer in any page and Lichtblick (the browser face: Foxglove WebSocket over TLS), and its own recording. On a robot the host service starts it (ADR-0042 decision 3) | browser face and control seam new, to be registered in RFC-0033's register when built; the navigator's face is seam 7 |
| Viewer messages (run format, 8) | the shared viewer's input (section 3.8), per sensor: images (`foxglove.RawImage`, `foxglove.CompressedImage`, `foxglove.CompressedVideo`), point clouds, intrinsics (`foxglove.CameraCalibration`), detections (`foxglove.ImageAnnotations`), scans (`foxglove.LaserScan`), and `/<sensor>/stats` (ours), named and mapped as ADR-0042 decision 8 says | extended, additive (ADR-0034 decision 3) |

### 3.4 The onboarding stages

A sensor goes through eight stages ([Onboarding a sensor](../wip/SENSOR-ONBOARDING.md), where they
were walked through with the NXT ultrasonic, the EV3 gyro, the OAK-D Lite and the D435f): 1 listed,
2 modelled, 3 sensitivity, 4 live baseline, 5 fitted, 6 confirmed, 7 settings, 8 in use. Stages 2,
3, 5 and 6 are per simulator; 4 and 6 also per unit.

- **A stage's state is computed, never stored.** Each session records the identities of its
  inputs: the adapter's version (the run header's additive `build` field,
  `apps/observatory/CONTRACT.md:46-48`), the bench file's checksum (as `evaluator_scene {id, path,
  checksum}`), the sensor page's git blob id, the unit record's hash, and the settings used. The
  states come from: the sensor page (stage 1); a `conformance.json` that the conformance test
  writes beside the adapter, CI running the same test as a gate (2); sessions and their roles
  (`sweep`, `baseline`, `fit`, `held_out`: 3 to 6); the proposal file in the Workshop's state
  folder, computed locally, not from GitHub (7); the navigator A/B run (8). The Workshop's index
  caches it.
- **States:** done; next (its inputs are ready); blocked, naming what it waits for (a unit on
  order, `needs_render` without a renderer, a dependency not approved, a live rate below the
  bench's); stale (an input changed after it was done: a new adapter version makes stages 3 to 6
  stale for that simulator; a new unit calibration makes stage 6 stale for that unit).
- **The device's side is an input too** (added 2026-12-15). A live session records the SDK
  version, the device firmware, the host's OS and **the device's active calibration, by its
  hash**, read from the device at the start (`rs-enumerate-devices -c`; depthai
  `readCalibration()`). A device can change its own calibration outside the lab: the OAK-D Lite
  keeps Factory, External and Recalibration entries and OAK Viewer's Dynamic Calibration wrote one
  and made it the one used, 2026-12-15. A calibration or firmware that differs from the unit
  record makes that unit's stages 4 and 6 stale, with the reason ("the device's calibration
  changed since the last session"); live sessions are not refused (the operator, 2026-12-15). The
  unit record keeps the factory calibration read at first confirmation, and the depth camera
  adapter reads the unit's baseline and focal lengths where a unit is named.
- **A held-out session** is chosen before the fit and never used by it. "The fit" lives in the
  proposal file: the diff, the evidence and the sessions the fit used.
- The sensor page leads with the stages and the next action. The catalog shows the furthest stage
  as the maximum over (simulator, unit), with a count: "6 for 1 of 2 units".

### 3.5 Benches and sessions

- **A bench** is a file: the kind, the scene (a scene file with a stand: a body carrying the
  sensor's mount, so no robot is needed in a simulator), the targets and their true poses, the
  procedure (steps: move a target, wait, record N readings), the gap rules (per kind:
  `range_error_mm`, `lost_returns`, `angle_error_deg`, `rate_hz`, ...), and:
  - `truth`: the source and its error (`tape` ±2 mm, `iphone`, `marker`, `calibration`, `sim`); a
    gap rule tighter than the truth's error is refused when the file is read. The iPhone has its
    own tape bench before it is a truth source with an error. A truth unit must itself be at
    stage 6, or be an external instrument (a tape): the D435f is not the gyro's truth until it is
    confirmed;
  - `score`: one number from the gap rules (for example the mean depth error under 2 m plus a
    penalty for fill under 90 %), so a sweep ranks settings;
  - `needs_motion` (Mission Control runs it, section 3.1), `needs_render` (a renderer: the host
    check probes `MUJOCO_GL`), `rate_hz_min` (the live path's measured rate must reach it);
  - `fit: {min_sessions: 3, held_out: 1}` and a spread rule (Q6).

  The same file runs in every simulator and live; live replaces the target moves with prompts to
  the operator ("put the board at 0.50 m").
  A LEGO sensor's live reading goes through the connector, whose `robot.state` read takes no lease
  (`libs/legoconnect/src/outpost_connect/connector.py`, its module docstring), so a live session reads
  while another client holds the lease.
- **Standard tests per kind** (the mockup's Kinds board): a range sensor: range error at distances,
  cone width (a post swept across), surfaces (dark, glossy, angled), close range, rate. A 2D lidar:
  range error, dark and glossy, angular step, frame and direction, rate, close range. A depth
  camera: depth error by distance, fill rate, edges, IR interference, extrinsics to colour, and a
  recalibration against the factory calibration (the same bench, both restorable on the device; a
  maker's tool reports its own improvement, which this measures). An IMU: bias at rest, scale on a
  turntable, drift. **Detections** (a kind, added 2026-12-15, the operator): objects of known
  classes at known poses, the truth a tape or a marker; how often a box is right and wrong per
  class and distance, and the box's distance where depth is aligned; the score ranks a model or a
  threshold.
- **A session** is a run with `kind: "bench"`, in the one run store (Q4). Its header carries what a
  run's header requires: a `robot {name, radius, height}` and a `scene`
  (`libs/runfile/src/runfile/schemas.py:41-42`, `apps/observatory/CONTRACT.md:33-36`). A stand is
  the run's robot: `{name: "stand", radius, height}` from the bench scene, under the key
  `workshop/<bench>/<run>`. It adds its `units` (a list: one, or several in a comparison session,
  two cameras on one bench), its `bench`, `mode` and role (`sweep`, `baseline`, `fit`,
  `held_out`, or `explore`, below), the input identities of section 3.4, the readings, the truth,
  the settings used, a
  result per step and the score, and a report (`report.json` and renders of the bench scene: the
  sensor, its beam, frustum or rays, the targets, the hits). The Observatory lists and opens
  sessions like any run; the Workshop links to them (ADR-0038 rule 6).
- **Unit confirmation:** a live session starts by confirming its units: from the serial where the
  device reports one (the cameras' SDKs, the lidar), by the operator where it has none (LEGO
  sensors, by the label on the unit).
- **Live rate:** a live session first measures the rate on the path it uses; under the bench's
  `rate_hz_min` it stops, blocked. A LEGO sensor's own rate cannot be measured on either path:
  through Mission Control, `status.sensors` arrives at `rates.state_hz` (2 for the EV3, at most
  `max_state_hz` 10; `apps/mission-control/CONTRACT.md`, the `state` stream), and through the
  connector the gate is polled at `POLL_HZ` 20. The kind's `rate` test measures the path, not the
  sensor. W2a uses the connector path for LEGO benches. A camera's or the lidar's SDK gives the
  device's rate.
- **Image and depth streams:** each step keeps its statistics; raw frames only N per step as
  16-bit PNG (640×480×16 bit at 30 Hz would be about 18 MB/s). Nothing is deleted after a time: a
  recorded run is never rewritten (ADR-0034 decision 4; `libs/runfile/src/runfile/retention.py`
  moves old runs out whole and deletes none). N is decided at record time by role: `sweep` keeps 0
  raw frames; `baseline`, `fit` and `held_out` keep N (5).
- **An `explore` session** (added 2026-12-16; the viewer's Record, PRD-007 FR10) is a session with
  no bench: `bench` null, the run's robot the stand (`{name: "stand"}`) or, for a unit on a robot,
  that robot, `scene` null, one step from Record to stop. It keeps the streams the viewer showed,
  frames decimated to a few a second unless the operator asks for the full stream, and a duration
  cap (5 minutes until measured otherwise), since a recorded run is never rewritten. It carries the
  same input identities as a bench session and never counts towards a stage. The standalone page
  does not record (ADR-0042 decision 9).
- **Where sensor streams are written** (added 2026-12-16, the operator: video streams bring a lot of
  data, so the folder they go to is a global setting). Every program that writes sensor streams (the
  Workshop's recordings now; a robot run's full stream on request later, ADR-0042 decision 9) writes
  them under **one per-machine setting, the recordings folder**: in the MVP the Workshop's own
  configuration, at integration a key of the installation file (`recordings`, beside `units`, added
  to `runfile.installation`'s keys additively; built 2026-12-21, below). Any folder on any disk;
  unset, it defaults to a
  `recordings` folder in the machine's state folder, so a fresh checkout records with no setup. The
  operator points it at external disks on the Mac and the X3; that is configuration, not a rule. Two
  checks, at each recording's start: a folder that was set and does not exist is reported, not
  created (an unplugged disk shows this way); and recording stops cleanly when free space falls
  under a stated minimum. The run store's own folders are not moved by this setting; how a recording
  that becomes a session (V5b) references its streams is designed with V5b.
- **Simulator sessions: `lab-bench`.** A command in `libs/runner`, using `libs/sensorsim` and
  `libs/simhost`, runs a bench in a simulator and writes the session. The Workshop and CI both
  call it; the app never hosts MuJoCo.
- **A camera's live session, added 2026-12-15** (what the first day showed,
  [the evidence](../wip/WORKSHOP-FROM-THE-VIEWERS.md)): it records the **link** (USB version or
  speed, the port path, through a hub or not), and a bench whose modes the link cannot carry is
  blocked with the reason (on USB 2 the D435f offered depth only up to 640x480 at 15 fps, seen once
  on one cable); it counts
  **drops** per stream from the frame sequence numbers, per step, against the bench's limit; it
  starts only **the streams the bench names** (depth and colour together through a hub dropped
  frames, depth alone did not); and it keeps the SDK's errors and warnings with their times.
- **The wall recording waits for live mode** (the operator, 2026-12-15). The makers' recordings
  (`.bag`, depthai's) are not imported; the first wall sessions are recorded by the Workshop as
  `baseline` sessions.
- **Live compare** runs the same bench in a simulator and live and plots both against the truth per
  step, flagging steps outside the gap rules.

### 3.6 Writing a simulator adapter

- **Adapters per kind** in `libs/sensorsim`, each attached to a body: range fan (the NXT's nine
  rays move here from `apps/nxt-web/src/nxt_lab/mj_world.py`), 2D scan fan, ToF grid, depth camera
  (stereo error by distance and baseline, holes, MinZ, a projector term), gyro and IMU (the EV3
  engine's exact gyro, `apps/ev3-gate/ev3_sim_mujoco.py:11-13`, moves here and gains drift and
  scale).
- **A conformance test per kind**, from the kind's contract: the message's shape and units (ROS
  `sensor_msgs`), the frame (REP-103), special values (REP-117: `+inf` beyond range, `-inf` too
  close, `NaN` invalid), the rate, the mount against the robot profile. For the gyro, the sign: the
  EV3 engine reads clockwise positive, "not verified on a brick"
  (`apps/ev3-gate/ev3_sim_mujoco.py:11-13`), where REP-103 has counter-clockwise positive; a
  stage-2 check. The test writes `conformance.json` beside the adapter (section 3.4).
- **A scaffold** from the sensor page: the MJCF body and sites (size and mass from the facts), the
  rangefinders, the adapter function into the kind's shape, with TODOs where the sensor differs
  from MuJoCo (MuJoCo returns -1 for no hit; the RPLIDAR C1's frame is left-handed and clockwise).
- **Golden recordings**: a live session replayed into the adapter's scene; the gap rules compare.
- **Noise fitting**: MuJoCo's sensor `noise` "does not affect the simulation" (its modelling
  guide), so noise and dropouts are the adapter's; the Workshop fits them per surface from
  sessions and proposes them.
- **Claude**: handed the sensor page, the kind's contract, the scaffold and the failing checks;
  its change is a proposal like any other.

### 3.7 Settings and proposals

Settings are of three kinds (RFC-0043 section 3.2), each checked its own way before it is
proposed:

| Kind | Examples | Checked by |
| --- | --- | --- |
| `navigator` | range, cone, minimum range, MinZ | the navigator A/B run, old profile against new (stage 8) |
| `sim.<simulator>` | noise, dropouts per surface, bias, scale | the held-out live session against the fitted simulator (stage 6) |
| `driver` | depthai's preset and confidence, RealSense's visual preset and laser power | the live bench score |

A session stores the full driver settings the device ran with, in the maker's own format (a
RealSense preset file, a depthai pipeline's JSON) with its hash, post-processing filters included
(each one a `driver` setting, off in a `baseline` session); a `driver` proposal names that file.
A detection setting (the model's checksum, the threshold) is a `driver` setting too.

A proposal names the field, the old and new value, the sessions as evidence, and the robot
profiles that name the sensor (RFC-0043 section 3.4). The app writes it as a proposal file in its
state folder: the diff plus the evidence. For a sensor-page change, the diff is the page and every
robot profile naming that `sensor`; an agent or the operator opens the pull request by the usual
path, and the operator merges. A unit change is the unit record's edit, shown as a diff and
written only on the operator's accept; a calibration is then applied as a profile version on that
machine through Mission Control. The app has no git write or push rights.

### 3.8 Where it shows itself

- The Workshop's own pages: Inventory, Sensors, a sensor page, Benches, Adapters, Sessions.
- The Observatory: sessions as runs; "send to the Workshop" on a moment of a run (the bench case).
- Mission Control: after the Workshop, the Body inspector (D7) reads sensor pages and units, so a
  part shows its sensor's facts and its unit's calibration.
- **The viewer, one component in four places** (added 2026-12-15, the operator: "some common
  viewer"; governed by [ADR-0042](../adr/ADR-0042-one-sensor-viewer.md)). The Workshop's viewer
  page (PRD-007 FR10: a unit live, settings changed, learning aids, Record as an `explore`
  session, Snapshot, detection for a device that runs a model) is built as a component of
  `libs/web`, beside the 3D stage (ADR-0021). It draws the viewer messages of section 3.3 and does
  not know their source. The Workshop's page connects to the desk's sensor reader and may change
  settings through the control seam; Mission Control's page connects to a robot's sensor reader
  directly, at the address Mission Control gives it, and changes nothing; the Observatory's replays
  a recorded run at the playhead (no commands, ADR-0005); the standalone page
  (`outpost-sensor view`) connects to a reader with no app running and does not record. No app
  forwards a stream. The truth rule holds (ADR-0022): the viewer shows what the sensor gave;
  simulator truth appears only where a page already shows it.

## 4. Steps

Ordered as the operator accepted, 2026-12-09 ([the plan](../wip/WORKSHOP-PLAN.md), "Order").

| Step | What | When |
| --- | --- | --- |
| W0a | RFC-0043's schemas: `sensor.json`, units, the robot profile's reference; seams 19 and 20; the sixteen sensor pages from the 2026-12-09 research. First artifact: the list of the sixteen ids (nxt-us, nxt-light, nxt-sound, nxt-touch, nxt-col, ev3-us, ev3-gyro, ev3-col, ev3-touch, ev3-ir, oak, d435, iphone, tof, imu, lidar) | Phase 0, before RFC-0039 is built |
| W0b | `apps/workshop`: Inventory and Sensors, read only; the index; the API and its MCP (seam 21); the stages, computed (stage 1 only, the rest blocked) | Phase 0 |
| W1a | `libs/sensorsim`: the range fan moved out of nxt-web, the gyro adapter, conformance tests per kind in CI (stage 2); bench stands in scene files | Phase 1, with RFC-0039's lidar step |
| W1b | Bench files (truth, score, `needs_*`, `fit`), sessions as runs with roles, units and input identities, reports with renders, sweeps (stage 3); `lab-bench` in `libs/runner`; the host check's renderer probe | Phase 1 |
| W1c | The lidar's and the depth cameras' adapters; the Adapters page | Phase 1 |
| W2a | Live mode, the cameras first (depthai, pyrealsense2: approval first), then the LEGO sensors through the connector path; unit confirmation; the rate check (stage 4); the sensor reader (ADR-0042); the link, drops and stream checks; the device's calibration and firmware as inputs | Phase 2 |
| W2a+ | The viewer: the `libs/web` component, the viewer messages in the run format, the Workshop's viewer page with Record and Snapshot, detection for a device that runs a model (added 2026-12-15) | Phase 2, with W2a |
| W2b | Fitting, held-out confirmation, live compare, comparison sessions (stages 5, 6) | Phase 2 |
| W2c | Proposals of the three kinds; `needs_motion` benches as Mission Control calibrations, which is real work (below); the navigator A/B for stage 8 | Phase 2 |
| W2d | The bench case from the Observatory | Phase 2 |
| W2e | Detection benches (the kind `detections`), added 2026-12-15 | Phase 2, after W2a+ |
| W3 | The Body inspector reads sensor pages and units; Mission Control's and the Observatory's feeds into the shared viewer | after the Workshop |
| W4 | The Gazebo column | with MVP 2 |

**W2c is real work.** A calibration is driven by the navigator (`libs/runner/CONTRACT.md`, the
navigator API 1.3 section; `apps/mission-control/CONTRACT.md`: a procedure is `available` where the
robot's navigator drives it). The LEGO navigator has no calibration procedure
(`libs/navcore/src/navcore/generic.py:12`, `server.py:41`), and Mission Control's `PROCEDURES` set a
value (`apps/mission-control/src/mission_control/calibration.py:49-64`, `keep` at 253-286). A
calibration leaves no run-store run today. W2c therefore holds:

- bench procedures in navcore (`turn_deg`, `rest`) listed under `calibration.list`;
- the navigator writing a run for a calibration;
- `PROCEDURES` allowing a procedure that sets nothing and returns a run key.

The EV3 gyro's benches wait for this (PRD-007, success criteria).

## 5. Open questions

1. **The platform rule.** Decided by the operator 2026-12-09: ADR-0025 is superseded by
   ADR-0038 (apps added by the state they own); section 3.1 places the Workshop under it.
2. **Unit calibration's owner.** Decided 2026-12-09: the Workshop owns the unit record (value and
   evidence) and proposes; Mission Control writes the accepted value as a profile version on that
   machine (RFC-0043 section 3.4).
3. **Where units live.** Decided 2026-12-09: per machine, in a Workshop-owned file under the state
   folder that the installation file points to (`"units": "<path>"`); nothing private in the
   repository. Built 2026-12-21: the installation's `units`, else `<data>/state/workshop/units.json`
   (`runfile.layout.units`), made empty when the Workshop starts if it is missing.
4. **Sessions in the run store.** Decided 2026-12-09: one run store (one reader, one format); the
   new fields are additive (section 3.5).
5. **Live on a robot.** Decided 2026-12-09: every live session on a robot takes the lease and
   never calls drive; a unit on the desk takes none. (A bench that moves the robot is Mission
   Control's calibration, with its lease.)
6. **How many sessions a fit needs**, and how far a held-out session may differ before stage 6
   fails. Decided, provisional (2026-12-09): the rule is data in the bench file,
   `fit: {min_sessions: 3, held_out: 1}`, plus a spread rule: the held-out score is no worse than
   the worst fit session's by more than a stated fraction (the fraction is set in the bench file
   with the first bench). Revised when the first fits show their spread.
7. **Where live mode runs.** Decided 2026-12-15: the cameras are plugged into the machine that runs
   the Workshop, the X3 first; the sensor reader is its own process (section 3.3), so a reader on
   the Mac later is the same program. Whether the Mac gets one: open.
8. **A device calibration changed outside the lab.** Decided 2026-12-15: the unit's live stages
   are marked stale; sessions are not refused (section 3.4).
9. **Detection.** Decided 2026-12-15: viewed (section 3.8) and benched (section 3.5, W2e).
10. **The makers' recordings.** Decided 2026-12-15: not imported; the wall test waits for live
    mode (section 3.5).

## 6. Alternatives considered

- **Workshop pages in Mission Control.** No new process; but Mission Control holds the lock and
  STOP, and ADR-0038 rule 1 keeps the heavy work off that path. Benches render 3D scenes and
  replay recordings.
- **Workshop pages in the Observatory.** Breaks ADR-0005: the Observatory sends no commands, and
  live mode and proposals are actions.
- **A database of sensors instead of files.** Facts with sources are reviewed like code; a file in
  the repository is diffable and needs no migration.
- **ROS 2 for live mode.** A new runtime for the lab; the drivers we need have SDKs we can call
  directly.

## 7. Not covered

- Rigs of several sensors, time sync and latency, hardware discovery, checkerboard calibration
  (OpenCV), sensor pictures from STEP files: in the plan's "Open".
- The navigator's bench: its own PRD and RFC, before MVP 2.
- Access control beyond the operator and agents (one operator today).
- Whether three fit sessions make a fit trustworthy: Q6 is provisional.

## 8. Not verified

- Whether the Observatory requires a run's `robot.name` to equal the first part of its key (the
  stand's name is `stand`, its key's first part `workshop`): not checked. The schema types `kind`
  as a string (`schemas.py:41-42`).
- The live rates in section 3.5 are read from the robot file and the contract, not measured.
- The cameras' libraries on the X3 (2026-12-15, [the notes](../wip/lego-v1/CAMERAS.md)):
  librealsense 2.58.1 (the C library and its tools, from the AUR with a local fix) and depthai
  3.13.0 (in a venv of its own, Python 3.12) are installed, outside the lab's venvs, and have not
  seen a device on the X3; `pyrealsense2` (the Python binding, a Linux wheel on PyPI) is not
  installed. On the Mac both cameras ran in the makers' viewers.

## Built

Built in part, 2026-12-16 (main at `03c4711a`, and the code pass after it). **Nothing has run on a
real camera.** The decisions above stand as written; this section says what is built, and where
the code differs from them.

**Built:** the sensor reader (`libs/sensor`), the viewer component (`libs/web/viewer`), the
Workshop's Inventory, Sensors by kind, sensor, Drivers, Discover and live unit pages
(`apps/workshop`) and two sensor pages (`sensors/oak`, `sensors/d435`): steps V1 to V4, V5a, V6 and
V7 of [the build plan](../wip/WORKSHOP-BUILD-PLAN.md), with the commits. A Record is an MCAP file
the reader writes, not a session in the run store.

**Where the code differs from section 3.5:**

- **An `explore` session** (the Record bullet): a Record is an MCAP file in the reader's recordings
  folder (V5a), with the unit, link, calibration and settings in its metadata; it is not a run in
  the run store, and the Observatory does not list it (V5b).
- **Where sensor streams are written:** the setting is each reader's `--recordings` flag, not one
  per-machine setting; unset, `<state>/recordings` (`--state`, else the platform's per-user
  folder). The lab's installation file (`--installation`; built 2026-12-21, integration step a: the
  Workshop's
  own stand-in file is retired) has a `recordings` key (`runfile.installation`), the machine's one
  folder, and the Workshop asks each reader's `record.status` and warns on the unit page when a
  reader records elsewhere; it starts no reader, so it cannot pass the folder on. The check applies
  only when `recordings` is named. The installation's `recordings` also moves the layout's default
  (`<data>/state/recordings`) for the programs that write there; the reader's own flag is unchanged
  ([the platform plan](../wip/VIEWER-PLATFORM-PLAN.md), step 3).

**Not built:** benches, adapters, sessions as runs, `lab-bench`, fitting and proposals,
`libs/sensorsim`, stages 2 to 8, the SQLite index (the Workshop reads its files at each request),
the Workshop's MCP server, the Workshop in a deploy (the `/workshop/` mount is built, 2026-12-21:
the Observatory forwards it; `scripts/deploy.py` starts the Workshop as the third container in code,
2026-12-21, **not run**: no image built, no deploy), the bench case, and the other fourteen of the
sixteen sensor pages. In the viewer and the Workshop's unit page, from PRD-007 FR10 and section 3.8:

- the driver's log channel (the SDK's errors and warnings with their times);
- the depth and colour fields of view drawn in the viewer;
- the channels `/<sensor>/infra1`, `/infra2`, `/points`, `/scan` and `/video`, and so infrared
  images and any viewer panel for them; the point cloud is built from the depth image and coloured
  by depth, not by the colour image;
- named presets: a preset is a file named by the sha256 of its settings, with a note, not a name
  the operator chooses; with the reader's help it keeps the maker's own dump of the settings
  beside it (R10), and applying it applies our name and value list only;
- Mission Control's and the Observatory's viewer pages; the Observatory's replay of a recorded run.

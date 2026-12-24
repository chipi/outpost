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
   container" no longer holds; the one origin does. Built in code; **run since 2026-12-23**, when the
   stack with the Workshop was deployed to `svc-1` (`DEPLOY PASS`, HANDOVER-2026-12-23); the
   Workshop's container has never run a real reader.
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
  does not record (ADR-0042 decision 9). (**Since 2026-12-22 its key is `stand/unmapped/<run>` and
  the reader writes it as a run: [the amendment](#amendment-of-2026-12-22-a-recording-is-a-run-from-the-start-v5b-redesigned).**)
- **Where sensor streams are written** (**superseded 2026-12-22 for sensor runs by
  [the amendment](#amendment-of-2026-12-22-a-recording-is-a-run-from-the-start-v5b-redesigned):
  they go to the run store, `layout.runs`; the text below is kept as it was decided**; added
  2026-12-16, the operator: video streams bring a lot of data, so the folder they go to is a
  global setting). Every program that writes sensor streams (the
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
  that becomes a session (V5b) references its streams is designed with V5b (answered
  2026-12-22: it does not reference them; the recording is the run).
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
  rays: **the fan is in `libs/mujoco`** since ADR-0039, `outpost_mujoco.mj_world._add_ultrasonic`
  and `range_cm`; `apps/nxt-web` no longer has it, so nothing moves out of it; corrected
  2026-12-22), 2D scan fan, ToF grid, depth camera (stereo error by distance and baseline, holes,
  MinZ, a projector term), gyro and IMU (the EV3 engine's exact gyro,
  `apps/ev3-gate/ev3_sim_mujoco.py:11-13`, moves here and gains drift and scale).
- **A conformance test per kind**, from the kind's contract: the message's shape and units (ROS
  `sensor_msgs`), the frame (REP-103), special values (REP-117: `+inf` beyond range, `-inf` too
  close, `NaN` invalid), the rate, the mount against the robot profile. For the gyro, the sign:
  the EV3 engine reads clockwise positive, "not verified on a brick"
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
| W3 | The Body inspector reads sensor pages and units; Mission Control's and the Observatory's feeds into the shared viewer | after the Workshop. **Built in part (2026-12-22, integration step f):** the robot page's camera card shows a read-only line per reader naming the unit behind it (label, serial, the page's name as the model, else the page id), from the host service's `unit` on the reader row (`runfile.sensorreaders`), with a link to the Workshop's `units/<label>` only where Mission Control knows the Workshop's base (behind the Observatory, or the installation's `observatory`). **Not built:** the inspector's other sensors (only readers' units), any page's facts beyond its name, the Observatory's feed into the viewer, and a run on a real robot (tested with stand-in readers and a fake host service) |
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
  stand's name is `stand`, its key's first part `workshop`): not checked (checked 2026-12-22: it
  does not, and the amendment decides that it will, for kind `bench`;
  [the amendment](#amendment-of-2026-12-22-a-recording-is-a-run-from-the-start-v5b-redesigned)).
  The schema types `kind` as a string (`schemas.py:41-42`).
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
  the run store, and the Observatory does not list it (V5b; superseded in design 2026-12-22,
  [the amendment](#amendment-of-2026-12-22-a-recording-is-a-run-from-the-start-v5b-redesigned)).
- **Where sensor streams are written** (superseded in design 2026-12-22 for sensor runs: see the
  amendment at the end): the setting is each reader's `--recordings` flag, not one
  per-machine setting; unset, `<state>/recordings` (`--state`, else the platform's per-user
  folder). The lab's installation file (`--installation`; built 2026-12-21, integration step a: the
  Workshop's
  own stand-in file is retired) has a `recordings` key (`runfile.installation`), the machine's one
  folder, and the Workshop asks each reader's `record.status` and warns on the unit page when a
  reader records elsewhere; it starts no reader, so it cannot pass the folder on. The check applies
  only when `recordings` is named. The installation's `recordings` also moves the layout's default
  (`<data>/state/recordings`) for the programs that write there; the reader's own flag is unchanged
  ([the platform plan](../wip/VIEWER-PLATFORM-PLAN.md), step 3).

**Not built** (as of the 2026-12-16 section; [the amendment of 2026-12-22, bench
sessions](#amendment-of-2026-12-22-bench-sessions-on-the-bench-rig-w1b-first-slice) builds the
first benches and sessions as runs, for one range bench in MuJoCo): benches, adapters, sessions as
runs, `lab-bench`, fitting and proposals, `libs/sensorsim`, stages 2 to 8, the SQLite index (the
Workshop reads its files at each request), the Workshop in a deploy
(the `/workshop/` mount is built, 2026-12-21: the Observatory forwards it; `scripts/deploy.py`
starts the Workshop as the third container in code, 2026-12-21, **not run**: no image built, no
deploy), the bench case, and the other fourteen of the sixteen sensor pages. In the viewer and the
Workshop's unit page, from PRD-007 FR10 and section 3.8:

- the driver's log channel (the SDK's errors and warnings with their times);
- the depth and colour fields of view drawn in the viewer;
- the channels `/<sensor>/infra1`, `/infra2`, `/points`, `/scan` and `/video`, and so infrared
  images and any viewer panel for them; the point cloud is built from the depth image and coloured
  by depth, not by the colour image;
- named presets: a preset is a file named by the sha256 of its settings, with a note, not a name
  the operator chooses; with the reader's help it keeps the maker's own dump of the settings
  beside it (R10), and applying it applies our name and value list only;
- Mission Control's and the Observatory's viewer pages; the Observatory's replay of a recorded run.

## Amendment of 2026-12-22: a recording is a run from the start (V5b, redesigned)

**Status: decided by the operator, 2026-12-22. Decided, not built: nothing below is in the code.**
It supersedes section 3.5's "Where sensor streams are written" bullet and the old wording of V5b
(a recording written as an `explore` session after the fact; `docs/wip/WORKSHOP-BUILD-PLAN.md`,
row V5b). The old text above is kept; where it differs, this amendment wins. The robotics lab's
areas (`libs/runfile`, the Observatory, `libs/web`, the deploy) are marked **[lab]** in the steps.

The operator's words, in order. First, on V5b's first design (a copy of the recording into the run
store after the fact): "Why copy? Maybe a recording needs to become a run from the start." Then:
"Option A, maybe it all goes to the data folder." Asked whether the iPhone's channels belong in
this work, the operator answered: "In this work." Rejected: **import after** (a copy of the file
into a run) and **a run that points at a file outside the data folder**.

**The operator's answers of 2026-12-22, recorded as decided** (they close what this amendment
first left open):

1. Snapshots become runs, role `snapshot` (A5).
2. The installation's `recordings` key is removed now. A file that still has it is refused with a
   message that says what to delete (A6). The operator's own installation file has no `recordings`
   key today (checked 2026-12-21).
3. Old recording files stay where they are: no import (A6).
4. The reader may gain `protobuf` and `foxglove-schemas-protobuf` through `runfile` (A2).

The decision in one sentence: pressing Record in the Workshop opens a run in the run store, the
sensor reader writes its frames into that run as it reads them, and everything, recordings included,
lives under the installation's data folder. Verified against the code at `c5626054`; each claim
carries the file and line it was read at.

### A1. Record opens a run

The run's record (its first message, `new_run`, `libs/runfile/src/runfile/mcapio.py:40`):

| Field | Value | Why |
| --- | --- | --- |
| key | `stand/unmapped/<run>`; `<run>` is the unit's label made lower case with the UTC start, for example `oak-1-20261222t101500z` | `keys.PART` allows lower case letters, digits, `-` and `_` only (`keys.py:6`); the label as the operator wrote it is kept in `session` |
| `robot` | `{"name": "stand"}` | `validate._run` requires a name and nothing else (`validate.py:31`); the RFC's `radius` and `height` are not needed for a bench with no body |
| `scene` | `unmapped` | `validate._run` requires a non-empty scene (`validate.py:28`); `unmapped` is the scene ADR-0013 made for a run with no layout (`catalog.py:57`); the catalog lists it as a scene of kind `no layout` (`catalog.py:484-485`) and Mission Control never offers it as a world (`worlds.py:17`, `NOT_WORLDS`) |
| `kind` | `bench` | the run kind section 3.5 gave sessions; no code in `libs/runfile/src` or `apps/observatory/src` branches on it (a search found none) |
| `session` | below | additive, kind `bench` only |
| `parts` | one entry, as `TruthCopy._part_entries` builds it (`truthcopy.py:294-313`): program, version, host, sensor, device, link, `calibration_sha256`, `settings_sha256`, `rate_hz`, `streams` | one shape for what produced a sensor's records, on a desk run and on a robot's; the Observatory's `.../streams` already returns it (`server.py:782-783`) |
| `writer` | `{"program": "outpost-sensor", "version": <the reader's>}` | the program that writes the run is the reader |

**The key's first part is the robot's name, and that is checked for these runs.** Section 8 left it
open whether the Observatory requires it; it does not: `validate._run` checks the key's shape only
(`validate.py:21-25`) and `catalog.py:156` compares the record's key with the folder, never the
robot with the key. The check is new and is for kind `bench` only (the NXT importer's `nxt` already
satisfies it, ADR-0013; a rule for every kind could break runs written before it, which a recorded
run being never rewritten forbids us to fix). A `bench` run whose `robot.name` is not its key's
first part is a broken run's record, as one whose key is not its folder's is (`validate.py:9`).
This supersedes section 3.5's key `workshop/<bench>/<run>` for sessions: a future bench session's key
is `stand/<bench>/<run>`.

**Can `stand` collide with a registered robot?** Not today: `robots/` holds `duck`, `ev3-base`,
`ev3-spike3r`, `ev3-track3r`, `ldraw` and `nxt-shooterbot` (`ls robots`, 2026-12-22), and the
registry's names are the entry points of group `outpost.robots` plus the installation's `robots`
files (`registry.py:183-185`), which this checkout cannot list for other machines. Nothing keeps a
robot named `stand` from being registered tomorrow, and its runs would then share `stand/...` with
the benches'. So the name is reserved: `runfile.sensors.STAND = "stand"`; `registry.load_registration`
and the installation's `robots` check (`installation.py:194-196`) refuse it with a line that says
why; a test lists `robots/*` and `registry.names()` and fails on it. The operator's stand is not a
robot: no description, no simulator, no goals.

**`session`**, the run header's account of what produced it. Kind `bench` only; `validate._run`
refuses it on any other kind (`validate.py:21-52` shows how a field is checked). It joins the whitelist
of keys `Store.apply` copies from the record into the run (`store.py:90-92`: a key not named there
is dropped, so without this the Observatory would never show it). Who gives each part:

```text
"session": {
  "role": "explore" | "snapshot",         # the Workshop gives these five
  "bench": null,
  "note": "",
  "units": [{"label": "oak-1", "sensor": "oak"}],
  "preset": {"name": ..., "sha256": ...} | null,
  "device": {maker, model, serial, firmware, hardware_revision, sdk, usb_vid, usb_pid},   # the reader
  "link": {usb_speed, port_path, through_hub, kind, address},
  "settings": {"<name>": value},
  "settings_dump": {"sha256", "format", "name"} | null,
  "modes": {"<stream>": {name, kind, width, height, fps, encoding, image}},
  "capabilities": {...}, "capability_origins": {...},
  "calibration_sha256": "...",
  "model": {"sha256", "name"} | null,
  "reader": {"version", "contract", "host_os"},
  "recording": {"decimate_hz": 5.0 | "full", "max_s": 300.0, "streams": [...]}
}
```

The reader's keys are what its recorder puts in the plain file's `outpost.recording` metadata today
(`recorder.py:168-195`, `_header`: `unit.*` from `Identity`, whose `sdk` is the maker SDK's version,
so the depthai version where there is one; `link.*`, `calibration.sha256`, `capabilities`,
`settings`, `settings_dump.sha256`, `modes`, `model.sha256`, `reader.version`, `host.os`). The
Workshop's keys are what only it knows: the unit's label, the operator's note, the role, and the
preset. A named preset is **not built** ("Not built" below), so `preset` is `null` until it is.
The reader refuses a Workshop key that collides with one of its own. Full calibration stays in the
`/<sensor>/calibration` channel; `session` holds its sha256. The maker's settings dump
(`settings_dump`, R10) is a file today (an attachment of the plain MCAP, `recorder.py:_attach`); a
run has no attachments, so the reader writes the dump bytes to `<run>/settings-dump/<name>` beside
the run's file and `session` carries the sha256 (a new place in a run's folder, not read by any
code today: decided here, **not verified** against the Observatory's folder scan).

### A2. The reader writes the run

**One process owns the writer.** `Recorder` is the only writer: it creates `writer.lock` with
`O_CREAT | O_EXCL` (`mcapio.py:99`), opens `run.live.mcap` with mode `"xb"` (`mcapio.py:105`),
and keeps the MCAP writer's schema and channel numbers in memory (`mcapio.py:116-120`). A second
process cannot open the same run (`WriterBusy`, `mcapio.py:100-102`), and one that appended to the
file would not know the first's channel numbers. So "the Workshop opens the run and the reader
appends" is not possible without a second writer design; it is not chosen.

**Decided: the reader is the one writer, and the Workshop passes the header as data.**
`record.start` gains a parameter `run`: the run record without the fields only the writer can know
(`uuid`, `started_at_ns`, `started_at_source`, `writer`) and with the Workshop's part of `session`.
The reader checks it with `runfile.validate.check` before it opens anything, adds its own part of
`session` and its `parts` entry, takes `started_at_ns` from its own clock at that moment, and opens
the `Recorder` at `keys.run_dir(data, key)`. The reader never mints a key, a robot, a scene or a
kind, and never reads the units file or the presets: identity is data it is given. Why the reader:
it owns the device, the arrival clock, the queue and the thread that writes (`recorder.py:377`,
`_work`), so no frame crosses a process; and the measured half of `session` is what it already
builds. A key that exists answers `Refused("run_exists")` (from `WriterBusy`); the Workshop mints
the next key. A `record.start` with no `run` keeps today's behaviour: a plain MCAP file in the
reader's own folder. That is the robot-part path (A7): the host service starts a reader per robot
whose profile names a sensor page with a driver
(`libs/simhost/src/outpost_host/reader.py`, since 2026-12-22; the registration's `reader`
switch it was started by is gone), with `--state` and no data folder, and that reader has no runs folder.

**The boundary change.** `scripts/check_boundaries.py:106` gives `outpost_sensor` an empty allowed
set; it becomes `{"runfile"}`. The `FORBIDDEN_MODULES` entry (`check_boundaries.py:135`:
`runfile.truthcopy`, `runfile.scenefile`, `runfile.scenemap`) stays: `runfile` holds those, so the
allowed set alone would let the truth in. `robotgate` stays out until the lease check (ADR-0042
decision 7) is built. The Workshop's allowed set stays `{"runfile"}` (`check_boundaries.py:108`)
and its `FORBIDDEN_MODULES` entry gains `runfile.catalog`, `runfile.index`, `runfile.mcapio` and
`runfile.store`, the modules Mission Control may not import (`check_boundaries.py:130-132`): the
Workshop builds and checks a header, never opens the run store. The reader's environment gains
`runfile`'s dependencies, `protobuf` and `foxglove-schemas-protobuf`
(`libs/runfile/pyproject.toml:6-10`; the reader has `mcap` already, `libs/sensor/pyproject.toml`):
**approved by the operator, 2026-12-22**. The reader also gains an `--installation` flag to find
`layout.runs(inst)`. The part-merge's `_part_entries` lives in `truthcopy`, which the reader may
not import, so the entry builder moves to `runfile.sensors` and `truthcopy` calls it.

**How a frame reaches the Recorder.** Today the reader's recorder logs typed Foxglove messages
into its own `foxglove.Context` (`recorder.py:203-215`); the browser face keeps doing that. The
`Recorder` takes a record `{topic, schema, metadata, data: bytes}` (`mcapio.py:_sensor`,
`wire.py:280`). The recording path therefore serialises each message once and hands the bytes
over. The pinned SDK's messages have `encode() -> bytes` (`foxglove/_foxglove_py/messages.pyi`,
foxglove-sdk 0.33.0, in `libs/sensor/.venv`), and the reader's own messages already return bytes
(`imuproto.encode`, `statsproto.encode`). **Not verified:** that the SDK's `encode()` gives the same
bytes as `channel.log`, that its descriptor equals `runfile.schemas.descriptor_set`'s, and what
one more serialisation costs a 30 Hz depth stream. A test in the step that builds it decides the
first two; `make test-run-compat` opens the result in Rerun and the Observatory.

**Time order.** `Recorder.add` raises `ValueError` when `t < last_t - 1e-9` (`mcapio.py:213`) and
a sensor record's log time is `started_at_ns + t`. All writes already happen on one thread
(`_work`), but the arrival time is taken on three others before the item is queued
(`recorder.py:316`, the pump; the reader's tick; `:338`, the phone's status), so two items can
reach the queue in the other order. The writer thread therefore sets
`t = max((arrival_ns - started_at_ns) / 1e9, last_t)` and counts each clamp (`reordered`, in the
run's `end`). The device's own clock is never the log time: it stays in the message
(`mcapio.py` module docstring; `runfile/sensors.py` docstring). `FLUSH_S` (0.5 s, `recorder.py:41`)
stops mattering: `Recorder._emit` flushes after every record (`mcapio.py:134`, `_emit`).

**Who writes `end`, and compaction.** The reader: `close()` writes an `end` if none was written
(`mcapio.py:225-230`); the reader adds `reason`, `why`, `frames`, `dropped_frames`, `reordered` and
`duration_s` to it, as the plain file's `outpost.recording.end` has them now (`recorder.py:411`);
`validate._end` requires only `verdict` (`validate.py:237`). The verdict is `ended` for every
reason the reader ends cleanly (stop, cap, low disk, a stopped stream); a write error leaves the
run for `observatory repair`, which closes a dead writer's run as `stopped`. `close()` then runs
`compact`, `run.live.mcap` to `run.mcap` with zstd chunks (`mcapio.py:298`). `record.stop` does
not wait for it (`STOP_WAIT_S = 5.0` today, `recorder.py:42`): the writer thread answers when `end`
is on disk, `record.status` says `compacting`, and the Observatory already treats a file being
compacted as live (`catalog.py:361`). Compaction holds the live file and `run.mcap.tmp` together
(`mcapio.py:compact`); on a disk this full the reader compacts only when the free space exceeds the
live file's size, and otherwise leaves a closed `run.live.mcap` with its `end`, which
the catalog already reads as ended by its `end` record (`catalog.py:354-355`) and `compact`
can finish later, "wherever the file is" (`mcapio.py:299-302`). Not measured: how long a
compaction takes.

**The caps stay, by the recorder's own constants** (`recorder.py:36-42`): the duration cap
`MAX_S = 300.0`, a longer request refused, not clamped; the decimation `DEFAULT_DECIMATE_HZ = 5.0`
(0 records every frame); the free-space minimum `DEFAULT_MIN_FREE_BYTES = 2_000_000_000`, checked at
the start and every `CHECK_S = 1.0`, now against the disk of `layout.runs(inst)`; the queue of
`QUEUE_FRAMES = 16`, whose overflow is counted as `dropped_frames` and never slows the live stream.
`COMPRESSION = None` (`recorder.py:46`) was chosen because the browser reads the file's chunks and
has no zstd; the Observatory decompresses for the page (`apps/observatory/CONTRACT.md`, "`.../streams`
and `.../stream`"), so that reason is gone, and the live file stays unchunked (it is `Recorder`'s).

**Liveness: a heartbeat.** `catalog.status` (`catalog.py:347-366`) calls a run live while the
writer's process is alive or the live file grew within `STOPPED_AFTER_S = 120.0` seconds
(`catalog.py:30, 362`); after that the run is `stopped` for good (`ld.mark_stopped()`,
`catalog.py:363-364`). The Observatory's container cannot use the reader's process id (A3), so a
run's liveness there is growth alone, and a run whose streams go quiet for two minutes (a stream
stopped on the unit page, a paused phone) would be lost. So while a run is open the reader writes
a heartbeat: a new run-record kind `alive`, a small JSON message on `/miniview/alive` (`{}`),
written whenever nothing else has been written for `HEARTBEAT_S = 30.0` seconds. The rule asked of
it is at most `STOPPED_AFTER_S / 2` = 60 s between writes; 30 s leaves room for a busy writer
thread. `HEARTBEAT_S` lives in `runfile.mcapio` beside the lock, and a test holds it at or under
half of `catalog.STOPPED_AFTER_S`. The phone's `phone_status` (about 1 Hz) is also growth, but the
reader does not rely on it: one rule for every device. The kind is additive: `wire.KINDS`,
`validate.CHECKS` and `Store.apply` (a no-op) learn it, since an unknown kind is a rejected record
(`validate.py`, `check`: "unknown kind"). Test: a run whose lock is foreign, idle for longer than
the window (the constants patched to a second or two), stays live with heartbeats and is `stopped`
without them. The reader no longer relies on its `stats` message for growth; that earlier idea (the
tick rate was never verified) is dropped.

### A3. The Observatory follows it

No new route. A live run is listed and followed as any run: `GET /api/v1/runs`, `.../runs/{key}`,
`.../streams` (its `live` flag, and a live file's records "walked once, headers only"),
`.../stream` and `.../live` (the API table of `apps/observatory/CONTRACT.md` and its seek-path section).
The Observatory mounts `<data>/runs` read only (`apps/observatory/compose.yml:2`), so the reader,
on the host, is the one writer of the folder. Changes to the Observatory's code: `session` in the
whitelist (A1), and `unit`, `serial` and `role` in the list (A4). A run with no ticks and no
signals (only a run record, sensor records and `end`) is a shape no run has today. **Not
verified:** that the index and the pages take it; the fixture of step 3 is how that is found out.
The title of a run is `run_title("bench", "unmapped")` (`catalog.py:60`), "Bench", the same for
all of them; the list's `unit` lets a page say "Bench of oak-1". Retention treats a `bench` run as not
official (`retention.py:24`, `OFFICIAL_KINDS`), so `observatory archive` may move it out of the data
folder after `archive_after_days`; it moves, deletes nothing, and refuses a target on another
filesystem, so **it frees no space** (`retention.py` module docstring).

**A PID is believed only in the namespace that wrote it.** Today `writer.lock` holds
`{pid, host, started_at_ns}` (`mcapio.py:103`), and `writer_alive` believes the PID when `host`
equals the reader's `socket.gethostname()` (`mcapio.py:75-82`). Inside the Observatory's container
the host reader's PID means nothing, and if the container reports the host's name (not verified for
this deploy; a container started with the host network is the case to check) the PID could be an
unrelated process there, so the run would read as live forever. The same holds for a referee's run
read from another namespace. Decided, additive: the lock also holds `boot_id` (the contents of
`/proc/sys/kernel/random/boot_id`) and `pid_ns` (the inode of `/proc/self/ns/pid`), written when
the lock is created. `writer_alive` believes a PID only when the lock's `host`, `boot_id` and
`pid_ns` all equal the reader's own; a lock that holds them and a process that cannot read its own
(no `/proc`, as on macOS) does not believe the PID; a lock written before the change has neither
field and keeps today's rule (host only), which is the one case that stays as it was. Where the
PID is not believed, only the file's growth and the heartbeat decide, and `lock_is_foreign`
(`mcapio.py:84-86`) says so. Test: a lock written with another `pid_ns` and the PID of the test's own
process is not alive; one with this process's namespace is. A lock file's extra keys harm no
reader: `lock_info` returns the JSON as is (`mcapio.py:68-72`).

**The run page's sensor panel is the robotics lab session's step** (its first part built 2026-12-22:
`docs/wip/VIEWER-PLATFORM-PLAN.md`, step 5b, "Built"), step 5b of
`docs/wip/VIEWER-PLATFORM-PLAN.md` ("the Observatory draws and inspects through the component";
this RFC's "Built" lists the Observatory's viewer page and replay as not built). This amendment
does not design it: it gives that session a run to draw (the fixture, step 3) and a place in the
list.

### A4. "This unit's runs"

The Workshop's list of recordings (today `record.list`, from the reader's folder, `control.py:157`)
becomes the unit's runs, read through the Observatory's API, never the data folder: one writer per
folder, apps read runs through the Observatory (`AGENTS.md`, rule 3, which shapes Mission Control
this way, `check_boundaries.py:130-132`; the robotics lab asked for the same shape for the
Workshop).

**Does a filter exist?** Partly. `GET /api/v1/runs?robot=&scene=&status=&limit=` (the API table of
`CONTRACT.md`; `server.py:611` calls `cat.list_runs(q.get("robot"), q.get("scene"),
q.get("status"))`; `index.runs` filters on those three columns, `index.py:183-190`).
`?robot=stand` works the day the first run exists. There is no filter by unit or serial, and the
index has no such column (`RUN_COLS`, `index.py:50-51`). Decided: three explicit columns, `unit`,
`serial` and `role`, read from `session` and **NULL for a run that is not a bench run** (a robot's
run has no `session`). The query is `GET /api/v1/runs?unit=&serial=&role=`, alongside `robot`,
`scene` and `status`; every filter given must match (AND). The unit's label is the operator's name
and the key of the units file; the serial is the device's and stays when a unit is relabelled (a
LEGO sensor has none). `role` is a filter of its own so that snapshots do not crowd a unit's list:
the unit page asks for `role=explore`, and a snapshot list asks for `role=snapshot`. The list
items gain `unit`, `serial` and `role` (the note is in the run's info, not the list). The
columns are added the way `outcome` was
(`index.py:69-90`, `_add_columns`: the file signature is forgotten and each run is read once
more), and the index stays derived. Test: the index holds one robot run and two bench runs of
different units; `?robot=stand&unit=x` returns only that unit's runs, `?role=snapshot` only
snapshots, and a robot run has NULL in the three columns and is returned by none of the three
filters. Before this exists a page could list `?robot=stand` and read each run's summary: N+1
requests, not chosen.

The Workshop's server makes the request, at the installation's `observatory` URL
(`installation.py:150`; no Workshop code reads it today, found by a search of `apps/workshop/src`).
The Workshop's container needs a route to the Observatory's address (the deploy, step 9); it needs
no runs mount (`scripts/deploy.py:293-298` mounts no recordings folder today and mounts no runs
folder either). Replay on the unit page uses the Observatory's `.../streams` and `.../stream`,
through the viewer's recorded source (`libs/web/viewer/CONTRACT.md`), not the reader's recordings
server (ADR-0042's amendment of this day, decision 5).

### A5. Snapshots

**Decided by the operator, 2026-12-22: a snapshot is a run**, kind `bench`, `session.role`
`"snapshot"`, key `stand/unmapped/<unit>-<utc>-snap`: one record time, one message per channel plus
calibration and stats, then `end`. Today it is a one-message MCAP file in the recordings folder
(`recorder.py:432`, `snapshot`). A snapshot is listed, linked and replayed like any run and carries
the same `session`. The cost is one more run in the list for each snapshot, a few megabytes each (a
848 x 480 depth frame is 814,080 bytes, A9); the `role` filter (A4) keeps them out of the unit's
list of recordings.

### A6. The recordings folder setting

Today the key has four readers: `runfile.installation` (`installation.py:71-72`, `recordings`),
`layout.recordings` (`layout.py:117-119`, default `<data>/state/recordings`), the reader's
`--recordings` (`cli.py:274`) and the Workshop's check that each reader records where the
installation says (`api.py:288-300`).

- **Sensor runs go to `layout.runs(inst)`**, `<data>/runs` (`layout.py:51-52`). The reader's
  `--recordings` and the Workshop's folder check stop applying to them; the Workshop instead
  compares the folder the reader reports in `record.status` with `layout.runs(inst)`.
- **Decided by the operator, 2026-12-22: the top-level `recordings` key is removed now.** It
  leaves `KEYS` and `Installation.recordings` (`installation.py:72, 159`), and `layout.recordings`
  and its entry in `FOLDERS` go. A file that still has it is refused, by every app, before the
  generic "unknown keys" error (`installation.py:184-186`), with this message (the text the build
  uses): "FILE: the key `recordings` is gone (RFC-0042's amendment of 2026-12-22). Sensor
  recordings are now runs, written under the data folder's `runs`. Delete the line `"recordings":
  ...` at the top level of this file. Mission Control, the Observatory and the Workshop all read
  this file and each refuses to start until it is deleted. Do not delete `recordings` inside a
  reader's entry under `readers`: that is a port, and stays. Recordings made before are left where
  they are." All three apps read the one file (`installation.py:71`), so one stale line stops all
  three, which is why the message says exactly what to do. The operator's own file has no such key
  (checked 2026-12-21), so nothing stops on that machine; another machine's file is not known.
  Test: a file with the top-level key is refused with a message that contains "Delete the line"; a
  file with `readers.<name>.recordings` is accepted; no other key's error changes. The reader's
  own `readers.<name>.recordings`, a port (`installation.py:81`, `READER_KEYS`), is a different
  key and stays until the recordings server goes (ADR-0042's amendment, decision 5).
- **Existing recording files** stay where they are: no move and no import (decided by the
  operator, 2026-12-22). The reader's recordings server can keep serving them while it runs with
  `--recordings`; Lichtblick and Rerun open them as plain MCAP. The makers' recordings were not
  imported either (section 5, question 10).
- **Mounts and the deploy.** The reader is a host process: nothing in `scripts/deploy.py`,
  `compose.yml` or `apps/workshop/compose.yml` starts it (a search of those three files for
  `outpost-sensor` and `outpost_sensor` found none); the operator starts it by hand (`api.py:372`
  prints the command), and the host service starts one per robot with the registration's switch.
  The Observatory's container already mounts `<data>/runs` read only, so a run the reader writes
  on the host appears with no deploy change. The reader needs write access to `<data>/runs`:
  `scripts/deploy.py:752` creates it as the deploying user, and the reader runs as the operator.
  The Workshop's container needs **no** runs mount, because it reads through the Observatory. A
  reader on another machine writes into that machine's data folder, which that machine's
  Observatory reads: one data folder per machine, as today.

### A7. Robot runs

On a robot, the sensor's records reach the official run through the runner's copy of the reader's
recording (`TruthCopy.add_part` and `PartFollower`, ADR-0042 decision 9). **This stays for now.**
Writing the part straight into the robot's run is a later follow-up, which the operator was told.
**One correction to what the operator was told, found by this amendment:** the copy is built and
tested (`libs/runfile/tests/test_part_merge.py`) but nothing calls `add_part`: `navapi.py:109` and
`remote.py:254` build `TruthCopy` with no part, and `docs/wip/VIEWER-PLATFORM-PLAN.md:446` and
`:628` say "`add_part` has no caller" (a search of `*.py` outside `libs/runfile` and the tests
found none). The host service starts a reader per robot and gives the runner its recordings
folder (`outpost_host/reader.py:76-79`, `recordings_dir`), and the runner does not read it. This
amendment does not change that. The reader's plain-file mode (A2) is what that path needs.
The one-writer rule also means the follow-up is not "the reader writes into the robot's run": the
runner is the official run's one writer (ADR-0042 decision 9); the follow-up is designed when it is
taken.

### A8. The iPhone's channels in the run format

`runfile.sensors.STREAMS` has ten streams (`sensors.py:14-25`) and `PartFollower` rejects a
message on any other topic (`mcapio.py:507`, `PartFollower._iter_take`), so the four channels ADR-0042's
iPhone amendments added are named here. Additive under ADR-0034 decision 3 (an optional addition
needs no new version): the run format stays 2, and a recorded run is never rewritten. What the
reader sends is in `libs/sensor/src/outpost_sensor/stream.py` (`ImuChannel`, `PoseChannel`,
`PhoneStatusChannel`, `raw_image`), `drivers/iphone.py:96-100` (the stream names and modes) and
`kinds.json`.

| Stream (topic `/<sensor>/<stream>`) | Schema | Encoding | What the reader sends |
| --- | --- | --- | --- |
| `imu` | `outpost.Imu` | protobuf, ours | ROS's Imu: header (`stamp`, `frame_id` `<sensor>_imu`), orientation, angular velocity, linear acceleration, each with a covariance (-1 for an orientation the device does not give), and `magnetic_field_ut` (`imuproto.py`, `Imu.proto`) |
| `pose` | `foxglove.PoseInFrame` | protobuf | the camera's pose in the frame `<sensor>_world`; the channel's metadata holds `frame_id`, `tracking.published` (`normal`), `tracking.states` and a note; only a pose whose tracking is `normal` is published and recorded (ADR-0042, decided 2026-12-20) |
| `depth_confidence` | `foxglove.RawImage` | protobuf, `mono8` | the device's per-pixel confidence of its depth image |
| `phone_status` | `outpost.PhoneStatus` | protobuf, ours | thermal state, battery (absent allowed), charging (absent allowed), CPU in percent of one core, each stream's rate and drops, the pose's tracking state and its reason; header `frame_id` `<sensor>_phone` (`phonestatusproto.py`, `PhoneStatus.proto`) |

Changes in `runfile`, in the pattern `sensorstats.py` set: the four names join `STREAMS`;
`runfile` holds a copy of the descriptors of `outpost.Imu` and `outpost.PhoneStatus` (modules like
`sensorstats.py`, because `runfile` imports nothing of the repository), a test loads
`libs/sensor`'s `.proto` files and tables and holds both copies equal, byte for byte, as it does for
`SensorStats` (`sensorstats.py` docstring); `schemas.schema_for` returns them
(`schemas.py:103-110`); `foxglove.PoseInFrame` and `foxglove.RawImage` already resolve through
`foxglove_schemas_protobuf` (`schemas.py:105-107`; `foxglove.PoseInFrame.json` is in
`runfile/schemas/`). A stream name is not a sensor name, so `RESERVED` is not touched
(`sensors.py:13`). Channel metadata reaches the file: `Recorder._sensor` registers it with the
channel (`mcapio.py`, `_sensor`). A run holding these channels needs code that knows the names to
draw them; the Observatory's older code reports the topic as not a sensor channel
(`validate._sensor`, `validate.py:241-246`). The viewer's panel for `depth_confidence` is not
built, as ADR-0042 says; this changes nothing there.

### A9. Disk

The X3's data disk is 94 % full: 117 GB free of 1.9 TB (the operator's `df`, 2026-12-22); `df -h
/work` in this session printed `1.9T 1.8T 115G 94%`. **Not verified:** that `<data>` is on that
filesystem. The arithmetic below is **not measured**; it is multiplication, and the colour size is
an assumption.

| Item | Arithmetic | Result |
| --- | --- | --- |
| one depth frame, 848 x 480, 16UC1 (2 bytes a pixel) | 848 x 480 x 2 | 814,080 bytes |
| one run at the defaults: 5 Hz (`DEFAULT_DECIMATE_HZ`), 300 s (`MAX_S`) | 1,500 frames x 814,080 | 1,221,120,000 bytes, 1.22 GB |
| colour, JPEG (assumed 50 to 100 KB a frame; not measured) | 1,500 x 50 to 100 KB | 75 to 150 MB |
| colour, raw `rgb8`, if a driver sent it | 848 x 480 x 3 x 1,500 | 1,831,680,000 bytes, 1.83 GB |
| calibration and stats | hundreds of bytes a message (not measured) | negligible |
| one full-length run, depth and JPEG colour | 1.22 GB + 0.075 to 0.15 GB | about 1.30 to 1.37 GB |
| the full stream, no decimation | ADR-0042 decision 10 names "a 24 MB/s stream"; x 300 s | about 7.2 GB |
| how many full-length runs fit | (117 GB - the 2 GB minimum) / 1.30 to 1.37 GB | about 84 to 88 |

The live file is uncompressed. **Does zstd help depth? Unmeasured.** `compact` writes zstd chunks
(`mcapio.py:298`) whatever the content, and a depth image's flat areas and holes may compress, or
may not; the first run on the X3 settles it by comparing `run.live.mcap` with `run.mcap`
(step 6). While it compacts the disk holds both files (A2). Retention frees nothing here (A3).

### Steps

All **decided, not built**. Each is small and pushable; **[lab]** marks the robotics lab's areas
(`libs/runfile`, the Observatory, `libs/web`, the deploy), where the lab's session reviews or
builds. Steps 1 to 5 are built by computer vision with the robotics lab's review: each diff is
sent to the lab before it is pushed. Step 9 needs the operator's go. Step 11 is the lab's. A step's
make target is the one that covers it.

| # | Step | Areas | Make |
| --- | --- | --- | --- |
| 1 | The four iPhone channels: `STREAMS`, the two descriptor copies, `schema_for`, the equality test; `PartFollower` takes them | **[lab]** `libs/runfile` | `make test-libs`, `make test-sensor` |
| 2 | `session` and the stand: `new_run(session=)`, `validate` (kind `bench` only; `robot.name` equals the key's first part for `bench`), the `Store.apply` whitelist, `STAND` reserved in `registry` and `installation`, the CONTRACT line | **[lab]** `libs/runfile`, Observatory | `make test-libs`, `make test-observatory` |
| 3 | **The fixture, early:** `apps/observatory/tests/make_stand_fixture.py` writes through `Recorder` a run of the shape no run has today: `/miniview/run` (`stand/unmapped/fixture-oak-1`, `bench`, a `session`), sensor records on `/oak/depth`, `/oak/color`, `/oak/calibration`, `/oak/stats` and the four iPhone channels, `end`; no ticks, no signals. Two forms: finished, and live (`run.live.mcap` and a held lock). A test asserts the index lists it, `.../streams` and `.../stream` serve it, the summary carries `session`, and nothing raises. This is what the lab's page test uses | **[lab]** Observatory | `make test-observatory`; the lab adds `make test-observatory-pages` |
| 4 | The list: explicit `unit`, `serial` and `role` columns (NULL for a non-bench run), the filters `?unit=&serial=&role=` combined with AND, the list items' new fields, `run_title` for a bench; the CONTRACT rows; the test of A4 | **[lab]** Observatory, `libs/runfile` | `make test-observatory` |
| 5 | `part_entry` moves from `truthcopy` to `runfile.sensors`; `truthcopy` calls it; the part-merge digests do not change. Also the lock's `boot_id` and `pid_ns` with `writer_alive` believing a PID only in its own namespace, and the `alive` record with `HEARTBEAT_S` (A2, A3), each with its test | **[lab]** `libs/runfile` | `make test-libs`, `make test-runner-sim` |
| 6 | The reader writes runs: `--installation`, `record.start`'s `run` parameter, the writer thread through `Recorder`, the time clamp, the caps against `layout.runs`, `end`, compaction after stop, the check-boundaries change; the plain-file mode kept. The dependencies are approved. **Built 2026-12-22 (A2, against the fake device only; `libs/sensor/CONTRACT.md`, "A recording as a run"; the reader's tests are `libs/sensor/tests/test_run_writer.py`). Not run: a real camera, the X3, its sizes, compaction time and zstd on depth; the first measured run on the X3 is still to do.** | `libs/sensor`, `scripts/check_boundaries.py` | `make test-sensor`, `make check-boundaries`, `make test-run-compat` |
| 7 | Snapshots as runs, role `snapshot` (decided; **built 2026-12-22 with step 6**, the fake device only) | `libs/sensor` | `make test-sensor` |
| 8 | **Built 2026-12-22** (against the fake device and a real Observatory, no camera; `apps/workshop/CONTRACT.md`, `/units/{label}/runs`; the page links each run to the Observatory's page instead of replaying it through the viewer, because the Observatory sends no CORS header; the folder check goes with step 10). The Workshop: Record builds the header and calls `record.start`; the unit page's list of runs through the Observatory; replay through `.../streams`; `record.list` and the folder check retired for runs; `FORBIDDEN_MODULES` for `outpost_workshop` | `apps/workshop`, **[lab]** `libs/web` (the viewer's recorded source) | `make test-workshop`, `make test-workshop-pages`, `make test-viewer-run-real` |
| 9 | The deploy: the Workshop's container reaches the Observatory's address; **precondition:** the reader's run mode (step 6) stays off on a machine until that machine's Observatory knows the `alive` record (the commit that adds `runfile.mcapio.HEARTBEAT_S`; an older one counts each heartbeat as a reject), checked by the deploy smoke; the reader's start line and write access documented; nothing mounted. Adding the columns re-reads every run once at the first Observatory start after the deploy (about 2662 runs on the operator's index), so a slow first `/api/v1/runs` is expected. **Prep built 2026-12-22, not deployed, nothing run on the X3:** the Observatory's health lists `record_kinds` (`alive` among them; its CONTRACT); the Workshop refuses Record and Snapshot, and does not ask the reader, unless that Observatory lists `alive` (`409 observatory_older` or `no_observatory`, `502 observatory_unreachable`; `apps/workshop/CONTRACT.md`, tests in `apps/workshop/tests/test_runs.py`); the deploy smoke fails an Observatory without `alive` when the Workshop is in the stack; `docs/wip/DEPLOY.md` has the reader's start line, its write access to `<data>/runs`, that the deploy does not start it, and the slow first list. Left: the deploy itself. **Needs the operator's go before it is run** | **[lab]** deploy | `scripts/deploy.py up --commit <sha> --dry-run`; not run |
| 10 | **Built 2026-12-22** (the refusal is in `runfile.installation.parse`, before the unknown-keys error; tests in `libs/runfile/tests/test_installation.py`, `test_layout.py`, the Workshop's `test_recordings.py`, `test_desk.py` and `scripts/test_deploy.py`). Remove the `recordings` key: the refusal with its message, `layout.recordings`, the Workshop's folder check and `seam.from_installation`'s folder; with a test (A6) | `libs/runfile`, `apps/workshop` | `make test-libs`, `make test-workshop` |
| 11 | The Observatory's run page sensor panel | **[lab]**, theirs alone (step 5b of the platform plan) | `make test-observatory-pages` |
| 12 | Follow-up, not now: wire `add_part` to a caller; then write the part into the robot's run | **[lab]** runner, `libs/runfile` | `make test-runner-sim` |

### Decisions for the operator

Decided on 2026-12-22 and moved into the text: snapshots as runs (A5), the `recordings` key
removed (A6), no import of old files (A6), the reader's dependencies (A2). Still the operator's:

1. **`robot.name` equals the key's first part for kind `bench`**, the key of a future bench
   session `stand/<bench>/<run>`, and `stand` reserved as a robot name (A1). The equality was the
   operator's; the reservation and the future key are this amendment's proposal.
2. **Step 9, the deploy:** the go to build and run it.

### Not covered / not verified

Not covered: the Observatory's sensor panel (the lab's step 5b); bench sessions and their files, the
simulator's `lab-bench`, and fitting; the reader on a machine other than the one holding the data
folder; where the Observatory shows a `bench` scene (`unmapped`) in its scenes list beyond the
catalog's rule; named presets (not built); what the lab's own disk growth, outside the Workshop,
does to the 94 %; the robot-run path beyond A7; the MCP `list_runs` tool does not take `unit`,
`serial` and `role` (added when an agent needs a unit's runs).

Not verified: that the index and the pages take a run with no ticks and no signals (step 3 finds
out); that the SDK's `encode()` equals `channel.log`'s bytes and the descriptors match (A2); the
cost of serialising each frame twice; whether a container takes the host's hostname in this deploy
(A3); the reader's `record.start` contract number and whether a new parameter needs a bump; that
`<data>` is on the nearly full filesystem; the colour frame's size, the compaction time and zstd's
gain on depth (A9); that the Observatory ignores a `settings-dump/` folder inside a run (A1); how
the Workshop's container reaches the Observatory in the deploy, and that the deploy builds at all
(the Workshop's image has not been built); a second machine's installation file, which may still
have the `recordings` key; the `docs-validate` build is the only check this amendment has had:
**no code was run, changed or tested**.

## Amendment of 2026-12-22: bench sessions on the bench rig (W1b, first slice)

**Status: built (first slice), 2026-12-22, on main.** One range
bench, in MuJoCo, on a rig of its own. Each default below is marked **default chosen by the agent,
open for the operator to change**; what the operator decided is marked so. The sim truth has error
0, so a session on it tests the simulated sensor's **conformance to the sensor's page and to the
bench's rule**, never a real sensor.

**Decided by the operator, 2026-12-22:** a sensor is benched on **a dedicated rig, the bench rig**
(`robots/bench-rig`, robot id `bench-rig`), not on the EV3; Mission Control does not drive it.
**Planned, not built (the operator, 2026-12-22):** several sensors on one rig, to bench
interference between them; the bench file and the session have one sensor today.

### B1. A robot with no drive is a profile that says so: `body.drive` is "none"

No new registration field, and nothing in `robot.json` besides `backend`. The profile **declares**
it, and nothing infers it from a missing block (the lab's review, 2026-12-22): `body.drive` is
`"none"` (`runfile.profile.NO_DRIVE`, one of `DRIVES`). Any other robot still needs its
`locomotion` block and plugin; a robot that declares `none` has neither, and is refused if it
names one. Every reader decides from `body.drive`. **Built:**

| Where | What it does with `body.drive` "none" |
| --- | --- |
| `runfile.profile` | `none` is a drive; `locomotion` (block and plugin) is required unless the profile declares it, and refused if it does; no existing profile's checksum changes |
| `libs/mujoco` | `WorldParams.from_profile` sets `drive` false and `speed_m_s` None, and asks for no `cruise_mps`; `MjWorld` needs no wheel joints, wheel radius or chassis mesh, and refuses a tacho or track geometry in a sentence |
| `apps/ev3-gate` | the simulated brick assumes no wheels or tachos: its `robot.state` has `None` for positions, joints, tacho, speeds and joint velocities, and `robot.move` is refused with the gate's typed error `no_drive` (-32000, `data.gate`), before it resets any stop; STOP is unchanged |
| `libs/simhost` | the host has no `connector` block, so no outpost-connect starts and nothing waits for its `odom` |
| Mission Control | the lego adapter stays up with no `cruise_mps` (a profile that declares locomotion without one is still refused), the list says `driveable: false`, a goal, alone or in a group that has the rig in it, is refused `409 no_drive` before `robot_offline`, and `/robots/<r>/environments` still lists it |

`robots/bench-rig/`: a registration with no `payload` and no `navigator_api` (`mujoco` draft,
`real` draft, placements `workstation`); `robot.json` `{"backend": "ev3-gate"}`; a
**hand-written** `robot.xml` (a free body `chassis`, a base disc that collides as the EV3's wheels
do, a post, and the `ultrasonic` site); a profile that declares `body.drive` "none", has no
`locomotion` and `sensors.range {kind, sensor: "ev3-us", port "4", range_m 2.55, fov_deg 30,
mount {0, 0, 0.10}}`, its values **assumed** as the EV3's are, with `page_why` for the fov (the
page's 90 degree receive angle against the simulator's 30 degree cone) and for the range (the
page's 250 cm against the simulator's 255). A test holds the xml's site equal to the profile's
mount. The rig's
size and mass are assumed, not weighed. `make test-core-path ROBOT=bench-rig` is **refused** by
the Makefile, pointing to `make test-bench-rig` (the operator approved this change of a gate;
before it an unknown `ROBOT` ran `sim_nxt.py` silently).

### B2. The bench file (default chosen by the agent, open for the operator to change)

`sensors/benches/<kind>/<id>.json`, its `id` its file's name; `outpost_runner.bench.check` reads it:

```text
{"bench_version": 1, "id", "kind": "range", "sensor": <a sensor page's id>, "robot": <the robot that carries it: a field, `bench-rig` in the file there is>,
 "target": <the wall's box>, "scene": {"id", "bounds", "boxes"}, "steps": [{"distance_m", "n_readings"}],
 "truth": {"source": "sim|tape|iphone|marker|calibration", "error_mm"}, "rules": {"range_error_mm"}, "score": {"penalty_mm"},
 "needs_motion", "needs_render", "rate_hz_min"}
```

A rule tighter than the truth's error is refused when the file is read (section 3.5). The scene is
inline static boxes sent to the host service by content: no `scenes/` entry exists for it, so
Mission Control offers no world for it. The wall is square to the heading (yaw 0). **Built:** the
file `sensors/benches/range/ev3-us-distance.json` (a wall at 0.2, 0.5, 1 and 2 m, five readings
each, rule 10 mm, the ev3-us page's stated accuracy of 1 cm, penalty 50 mm, minimum rate 2 Hz, the
profile's `rates.state_hz`). **Not built:** the other kinds' files and gap rules (`lost_returns`,
`angle_error_deg`, `rate_hz`), `fit`, the spread rule, live prompts.

### B3. Placement, the truth and the score (defaults chosen by the agent)

The robot is placed so the sensor is `distance_m` from the wall's face, on its centre line, facing
it: the pose is computed from the wall and the **profile's mount**, never a constant. The truth is
the beam's length to the wall's plane from the pose the simulator says the robot has (the
Sampler), and the profile's mount. The score is one number, lower is better: the mean over the
measured steps of each step's mean absolute error in mm, plus the penalty for every step outside
the rule; a step with no return at all is outside it and leaves the mean to the others. A step's
result keeps the truth, the readings (`null` is no echo), the lost count, the mean absolute error,
the signed bias and whether it is within the rule.

**The simulated sensor rounds to whole centimetres** (`libs/mujoco`
`WorldParams.us_resolution_cm`, the world's own), so up to 5 mm of any step's error is rounding:
half of the 10 mm rule. The report says so (`notes`, kind `quantisation`), so a step outside the
rule is not mistaken for the adapter's fault.

### B4. The session is a run (defaults chosen by the agent)

- **Key** `<robot>/<bench scene id>/<run>`, e.g.
  `bench-rig/bench-range-wall/ev3-us-distance-20261222t101500z`: the run format wants a bench
  run's robot to be its key's first part (amendment A1), and a stand is not a robot in MuJoCo. It
  supersedes section 3.5's `workshop/<bench>/<run>` for a session on a robot in a simulator;
  `stand/<bench>/<run>` stays for a stand.
- **Header:** kind `bench`, `robot {name, radius, height}` from the profile's footprint,
  `provenance` (`runfile.provenance`; the bench's `sensor` page is laid over the profile's range
  sensor, whose own entry names none yet), and `session`: `role` (`baseline` by default; `sweep`,
  `fit`, `held_out`), `bench`, `kind`, `units` (`<sensor>-sim`), `mode` `sim`, `inputs` (the
  profile's sha256, the scene's checksum, the bench file's sha256, the versions: program, commit,
  dirty), `truth`, `rules`, `steps` (each step's result), `score` and `notes`.
- **Events:** one `bench-step` per step with its result in `raw`; `end` has verdict `ended`, the
  `score` and the `bench`. Pass or fail is `session.score.within_rules`, not the verdict.
- **`report.json`** beside `run.mcap` (a place runs have: the reader's `settings-dump/`); nothing
  reads it today. Renders of the scene are **not built**.
- `validate` and `store` needed no change: the session already fits A1's shape.

### B5. The command (default chosen by the agent)

`outpost-runner bench run FILE [--host-service URL] [--environment E] [--data DIR] [--run NAME]`
(ADR-0041 folded the `lab-*` commands into `outpost-runner`; section 3.5's `lab-bench`). It brings
the robot up through `hostsession.Session` (the core path), places it for each step, waits one
gate tick (0.05 s) and reads `robot.state.range_m` through the gate with no lease, takes the truth
from the Sampler, writes the session, and takes the robot down if it brought it up. **Built and
run** on a private host service: `make test-bench-rig` (not in `ci`, which would be a change of a
gate; it takes the simulator lock): up, the truth pose is the start, the gate's `range_m` against
the truth at four distances, `robot.move` refused, down, then the command and its run. About 14 s.

### Built, and not built

**Built:** B1 to B5 above, for the EV3 ultrasonic on the bench rig in MuJoCo. **Not built:** a
live session (prompts, the connector's path, unit confirmation, the rate check), the other kinds'
benches and adapters, fitting, held-out confirmation, the Workshop's use of a session (the
Workshop's kind table says range benches are **built**, which means the file exists; no session
shows there yet), the bench rig's `real` environment, the interference bench (several sensors on a
rig), the bench case from the Observatory, `libs/sensorsim` (the fan stays in `libs/mujoco`), and
a run of the command against the operator's own host service on 8050. **Not verified:** that the
hand-written model matches any real post; that the free body's pose is the site's frame origin to
better than the 1 mm the test holds; the simulated sensor on a brick.

## Amendment of 2026-12-23: the Workshop's MCP server is built, read only

The operator, 2026-12-23: the Workshop may depend on `mcp>=2.3.0` for a **read-only** MCP server:
the inventory, the units, the sensors and the lessons, **no write tools**. Seam 21's "an MCP server
like the Observatory's" (section 3.3, W0b) is built that way: `outpost_workshop.mcp_server`, started
by `outpost-workshop mcp --url U` (or `OUTPOST_WORKSHOP_URL`; there is no default address), over
stdio, a client of the HTTP API through an allow-list of GET routes. Its six tools are
`get_inventory` (`/units`), `get_unit`, `list_sensors`, `get_sensor`, `list_lessons` and
`get_lesson`. It cannot accept a unit, save a preset, promote a page, re-record a unit or call a
reader, and the live state, a unit's runs, discovery, the drivers and the kinds are not tools.
Tests: `apps/workshop/tests/test_mcp.py` (in `make test-workshop`). Not run: no agent has used it
against a real Workshop, and the deploy's image does not start it (an agent starts the command
beside a running Workshop).

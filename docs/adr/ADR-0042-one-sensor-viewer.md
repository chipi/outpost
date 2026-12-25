# ADR-0042 — One sensor viewer: four layers, one sensor reader with two faces, a Foxglove stream, four places to view

**Status:** Accepted, 2026-12-16, by the operator, after two advisor reviews and the robotics lab
session's review ([the record](../wip/WORKSHOP-FROM-THE-VIEWERS.md#adr-0042-reviews)). Choices
marked "(the operator)" were the operator's own; the rest were proposed and accepted with the ADR.
Amends [ADR-0002](ADR-0002-viewers-rerun-and-lichtblick.md) decision 5,
[ADR-0005](ADR-0005-miniview-api-live-from-the-start.md)'s alternative on the Foxglove WebSocket
protocol, and limits [ADR-0038](ADR-0038-apps-on-one-platform.md) rule 5 for sensor streams.
Decides the direction of an amendment to [ADR-0022](ADR-0022-the-truth-rule.md) decision 3, to be
written after Gate C closes (decision 9). Built in part, as the Workshop MVP, 2026-12-16: see
"Built" at the end for what is built, what is not, and where the code or the world differs from a
decision. **The decisions below are as the operator accepted them** (711d7f89); on 2026-12-16 the
Context was corrected against the code (the operator: "fix the ADR's errors against the code"),
and what the platform plan found wrong in the decisions is listed under "Built", not written into
them.
**Date:** 2026-12-15, revised 2026-12-16 (the Context corrected against the code)
**Context documents:** [PRD-007](../prd/PRD-007-workshop.md) FR10,
[RFC-0042](../rfc/RFC-0042-the-workshop.md) sections 3.3 and 3.8, [RFC-0033](../rfc/RFC-0033-seams-and-standards.md),
[ADR-0003](ADR-0003-miniview-drawing-three-js.md), [ADR-0007](ADR-0007-run-file-format-2.md),
[ADR-0021](ADR-0021-one-design-system-and-3d-stage.md), [ADR-0034](ADR-0034-one-version-of-each-file-format.md),
[ADR-0040](ADR-0040-the-core-path.md), [ADR-0041](ADR-0041-one-ecosystem-one-naming.md)

## Context

A sensor is seen in four places: on the desk in the Workshop (PRD-007 FR10), on a running robot in
Mission Control, in a recorded run in the Observatory, and on its own. On 2026-12-15 the operator
ran the D435f and the OAK-D Lite in their makers' viewers and asked for one common viewer that also
runs standalone. The lab already has: MCAP with Foxglove schemas, protobuf-encoded, as the record
(ADR-0001, ADR-0007; `libs/runfile/src/runfile/wire.py`); the Observatory drawing depth in three
places: the navigator's derived depth points with three.js (`apps/observatory/web/three/build.js`),
the duck's raw 8 x 8 depth frame as a 2D canvas, one rectangle per cell, fed by JSON arrays from
`GET .../sensor?t=` and held whole in the server's memory (`web/shell/shell.js`,
`server.py`, `store.py`), and the inspector's tables over that frame; one 3D stage
(`libs/web/stage`, ADR-0021); the navigator's camera seam (seam 7, `CAMERA_CONTRACT`: `hello`,
`camera.info`, `camera.detect`), served in the simulator by `outpost_runner.camera`, which runs in
the referee's process and reads the simulator, and, per `navcore/camera.py`, "on a real duck … the
camera's detector". The navigator already records every `camera.detect` answer as a `sighting`
record (`navcore/navigator.py`).

The rules it meets: ADR-0002 decision 5 ("not as a viewer of our own"); ADR-0005 (pages draw, no
data logic; the Foxglove WebSocket protocol "kept for the robot-to-lab bridge"); ADR-0038 rule 1
(nothing heavy on the STOP path), rule 2 (one writer), rule 5 (one origin); ADR-0022 (the truth
rule; decision 3, the runner the run's one writer); RFC-0033 section 3.1 (JSON-RPC, one object per
line, between our parts); AGENTS.md rule 1 (the profile is a robot value's only source). Depth at
848x480x16 bit at 30 Hz is about 24 MB/s.

## Decision

1. **Four layers; only the top differs per place.** Messages (Foxglove schemas, the same live and
   recorded); sources (a sensor reader, a run at the playhead, a simulated sensor); the viewer
   component (`libs/web/viewer`, beside `libs/web/stage`); pages (the Workshop with controls,
   Mission Control view only, the Observatory replay, and the standalone page).

2. **The sensor reader's scope.** A sensor the lab reads with its maker's SDK: the D435f, the
   OAK-D Lite, the RPLIDAR C1, and the Pi's ToF and IMU later. Not the duck's devices (Pollen's
   programs own them; its depth reaches the navigator on the host's `depth` socket) nor the LEGO
   sensors (the gate and the connector's `range.stream`, seam 18). They keep their paths; the viewer
   reads their recorded channels.

3. **One reader owns a device (the operator).** One program (package `outpost_sensor`, command
   `outpost-sensor serve|view`, ADR-0041) is the only process that opens the device, and fans out.
   - **On a robot** the host service starts it as a program, as the mujoco kind starts the LEGO
     connector: its pid and sockets go into `Running.addresses` and the adoption files (ADR-0040
     amendment 4), so a service restart neither orphans it nor leaves the USB device held; it stops
     by `terminate()`, whose exit check waits until every thread of the process is gone
     (`simulator.py`'s `_gone`). It runs on the machine the device is plugged into, so that entry's
     `host` is that machine's service. For a `real` robot it is the first program the `real`
     driver starts, and it takes **no simulator lock**. As built, the `real` driver starts nothing
     and has no `restore` or `programs`, and `Service.adopt` skips such a driver
     (`outpost_host/service.py`), so a restart would orphan the reader: this needs an ADR-0040
     amendment (the `real` driver's programs and restore), written after Gate C.
   - **On the desk** `outpost-sensor serve` runs on the machine with the device (the X3 first, the
     Mac later if wanted, the operator); the Workshop's installation names its address.
   - **Addresses** come from the host service or the installation only; there is no default port,
     and its tests take free ports.

4. **Two faces.**
   - **The navigator's face** is seam 7: JSON-RPC, `hello` with `CAMERA_CONTRACT`, `camera.info`,
     `camera.detect`; detections and derived values, never raw frames. It is a host-kind socket
     handed to the payload as one of the robot's sockets (ADR-0022 decision 1). **In a simulator
     the face is not `outpost_sensor`'s**: it is `outpost_runner.camera`, which reads the simulator
     and so may not live in `outpost_sensor` (decision 11). Today it runs in the referee's process;
     it becomes a program the host service starts (the platform plan's step 4). (Built 2026-12-19,
     for a robot whose profile names a sensor page with a driver, since 2026-12-22 (the temporary
     registration switch is gone): any other robot still has it in the referee's process;
     [the plan's step 4](../wip/VIEWER-PLATFORM-PLAN.md).) The duck's body
     server takes no token (ADR-0040 amendment 3) and the LEGO kinds have no camera socket yet, so
     no truth token applies to it today. A simulated sensor never runs in the payload. One reader
     program per real device; one simulated face per simulated robot; no second path to the
     navigator.
   - **The browser's face** is the Foxglove WebSocket protocol (the operator), protobuf-encoded as
     the record is (ADR-0007), so Lichtblick shows a live sensor and a recording is what the stream
     carried. **Amended 2026-12-23 (the operator):** it is reached from another machine over TLS
     (`wss://`), which **Caddy terminates**, as decided on 2026-12-17; the reader stays on loopback
     behind Caddy and never carries TLS, and no `tailscale serve` path is used for it. Loopback by
     default; a request that is not local needs a token in an `OUTPOST_*` variable
     (`OUTPOST_SENSOR_TOKEN`), as ADR-0040 decision 11's pattern, and an allowed Host and Origin
     (the amendment of 2026-12-23, below).

5. **Streams go from the reader to the page directly (the operator).** Mission Control gives its
   page the reader's browser address and never carries frames. That address cannot be derived from
   what exists: an entry's `host` is the configuration URL of a host service
   (`runfile/installation.py`) and a service's addresses are loopback ports. Where the browser
   address comes from: the installation names a `wss://` base per reader (`ws_public`, decided
   2026-12-23; the reader does not carry TLS, Caddy does). A missing or unreachable address leaves
   the robot
   listed with the reason; it never stops Mission Control. No app forwards a stream (the Workshop
   and the Observatory included). This limits ADR-0038 rule 5 (one origin) for sensor streams only.
   Mission Control's page loads the viewer and three.js only when it is opened (ADR-0021
   decision 3).

6. **Derived numbers come from the source (the operator).** Fill rate, drops and rate per stream,
   depth and its spread at a point or region: a channel `/<sensor>/stats` of our own schema. A point
   or region is a view parameter of one connection, not a device setting, so a view-only page may
   set it. A replay shows the recorded stats; nothing is recomputed in a page (ADR-0005).

7. **Control: a JSON-RPC seam with one controller.** `hello` with a contract number; list devices
   (identity, link), start and stop named streams, apply settings, read the calibration, snapshot,
   record. One controller at a time; Mission Control's and the Observatory's pages never control.
   - **On the desk** settings are free; a session's settings last until it ends.
   - **On a robot** the reader's settings are the profile's `driver` settings (RFC-0043), a maker's
     preset named by its checksum, never by path (AGENTS.md rules 1 and 7). The Workshop changes
     them only inside a live session that holds the gate's lease; the session records them and the
     reader restores the profile's at its end. Settings are refused while anyone else holds the
     gate's lease or a goal runs. The reader asks the gate `gate.who` (it imports the `robotgate`
     client, never `outpost_host` or the installation), because test runs and courses run without
     Mission Control.
   - Rejected: the Foxglove protocol's own parameters and services, which carry no lease rule.

8. **The channels.** Per sensor: `/<sensor>/depth` (`foxglove.RawImage`, 16UC1, mm; compression
   open, raw first, a lossless format measured later), `/<sensor>/color` (`foxglove.CompressedImage`),
   `/<sensor>/video` (`foxglove.CompressedVideo`, the OAK's on-device H.264 passed through),
   `/<sensor>/infra1`, `/<sensor>/infra2`, `/<sensor>/calibration` (`foxglove.CameraCalibration`),
   `/<sensor>/points` (`foxglove.PointCloud`), `/<sensor>/detections` (`foxglove.ImageAnnotations`),
   `/<sensor>/scan` (`foxglove.LaserScan`), `/<sensor>/stats` (ours). Frames by REP-103 and
   REP-117; added to the run format additively (ADR-0034 decision 3). **The rule is decided now:**
   new sensors use per-sensor names; the duck's channels move when it gets a reader. Until then the
   component reads old runs through this table:

   | Old channel | What it is | Read as |
   | --- | --- | --- |
   | `/depth/raw`, `/depth/status`, `/miniview/depth_frame` | one depth-frame record of three messages (`wire.py`): the duck's raw 8 x 8 ToF distances, their statuses, the frame's pairing | the duck's sensor depth image |
   | `/depth` | the navigator's derived depth points in frame `map`, written inside a tick (`wire.py`) | a navigator layer, not a sensor channel: drawn as the Observatory draws it today |

9. **Who writes, and what a goal run keeps.**
   - **Direction decided now:** each source program writes its own part; the runner is the official
     run's one writer, merges the parts in log-time order, adds truth to the payload's ticks only,
     cuts a reader's stream at its own goal boundaries, and remaps channel and schema ids. Each part
     is written in wall-clock time (a sensor's own clock is a field, never the log time); the
     official run's time is not wall-clock after the first goal of a multi-goal run
     (`truthcopy.py`), so the merge maps each part's wall time through that goal's window and
     offset. A reader's records never carry truth.
   - **After Gate C closes** (the robotics lab session: Gate C validates `TruthCopy` as built): the
     formal amendment of ADR-0022 decision 3, and the runner's change (a second follower merged by
     log time; today `TruthCopy` follows one source at a time, `libs/runfile/src/runfile/truthcopy.py`).
   - **A goal run keeps:** every `camera.detect` answer the navigator used, at the rate it used it
     (built already: the navigator's `sighting` records);
     stats always; frames decimated to a few a second, the rate written into the run's conditions;
     the full stream only on request, with a duration cap, under the existing retention.
   - **On the desk** the reader's recording is a Workshop session (role `explore`, RFC-0042).
     The standalone page does not record.

10. **The component's contract** is `libs/web/viewer/CONTRACT.md`: a page gives it an element, a
    source (live: a `wss://` URL and token; recorded: a run key and playhead through the
    Observatory's API, which needs a new seek path: today's raw-frame path sends whole JSON frames
    and a 24 MB/s stream cannot take it) and whether controls are on. Three.js vendored, no build
    step; it renders headless for bench reports (ADR-0003). It draws an image as one texture upload
    and a point cloud as one buffer updated in place, never one draw per pixel, cell or point, and
    drops a frame it is too slow for. Its page tests are a target of their own,
    `test-viewer-pages` (`test-viewer` is taken by an alias until B2), separate from Mission
    Control's at first.

11. **Boundaries** (`make check-boundaries`): `outpost_sensor` may import `runfile` and
    `robotgate` only, and a `FORBIDDEN_MODULES` entry keeps the truth's modules out of it
    (`runfile` itself holds `truthcopy` and `scenefile`, so the allowed set alone does not);
    `navcore`'s and `outpost_host`'s allowed sets stay as they are, which keeps the reader out of
    the navigator. `libs/web/viewer` imports nothing from an app: `check_boundaries.py` reads
    Python only, so a test in `make test-web` checks it.

12. **Amendments.** ADR-0002 decision 5: Rerun and Lichtblick stay the external viewers on the
    same MCAP (decisions 1 to 4 stand; the compatibility test gains the new channels); the lab's
    pages draw with this component. ADR-0005's alternative: the Foxglove WebSocket protocol now
    reaches pages, its reason (page logic) answered by decision 6. ADR-0038: rule 5 as decision 5
    says; rule 2's table gains "a device's live settings: its sensor reader, one controller".

13. **A detection model is perception**, named by its checksum (rule 7). ADR-0028 decision 6 is
    about learned controllers; it applies here only if a real robot's navigator acts on detections,
    which needs its own review then.

## Consequences

- Positive: one drawing of a sensor in four places; desk, robot, simulator and replay compared in
  one view; Lichtblick live for free; one reader for the desk and the robots; the navigator's
  camera seam reused, not duplicated.
- Negative: new dependencies, each named with its version for the operator's go at build time: the
  Foxglove WebSocket server, a vendored protobuf decoder for the page, an image encoder if the
  D435f's colour is compressed on the host. The Observatory grows (`runfile/schemas.py` knows five
  Foxglove schemas; `wire.py`, the reader and the inspector gain the rest). The runner's merge is
  new code with its own tests. A reader per machine with sensors, and its token.
- Neutral: RFC-0033's register gains the browser face and the control seam when built (the
  navigator's face is seam 7).

## Alternatives considered

- **Rerun or Lichtblick embedded as our viewer.** Our pages need the lab's controls, design system
  and stage; both stay for research.
- **Our own stream protocol.** No dependency, more code, no live Lichtblick.
- **Raw frames to the navigator over JSON-RPC.** Breaks RFC-0033 section 3.1 or needs a binary
  exception, and puts 24 MB/s through the payload; the navigator consumes detections.
- **The navigator records the frames it consumed.** The first fix proposed; refused by review: the
  volume, and a navigator that consumes only detections records no frames.
- **Streams through Mission Control or the Observatory.** One origin, against ADR-0038 rule 1.
- **The reader asks Mission Control about leases.** Breaks test runs and courses, which have none.
- **A separate repository now.** The design system, stage and boundary checks are here; extract
  later if the boundary holds.

## Built

Partly: the Workshop MVP, on main at `03c4711a` (2026-12-16), as new code that changes nothing on
the core path. **Nothing has run on a real camera**: the OAK and RealSense drivers are written from
their SDKs' documents, and Lichtblick was never opened against the reader or a recording. The tests
run on a fake device.

Found on 2026-12-16 and fixed the same day: the MVP as first merged departed from decision 5 (a
recording's bytes went from the reader to the Workshop over the control seam, and the Workshop and
`outpost-sensor view` forwarded them to the page) and from decision 8 (detections as our JSON schema
`outpost.Detections` with a second `/annotations` channel, and colour as `RawImage` `rgb8`), without
the operator's approval, and the documents presented them as settled. The code now does what
decisions 5 and 8 say; the lines below describe it.

Built, and where (`libs/sensor`, `libs/web/viewer`, `apps/workshop`, `sensors/`):

- **Decisions 1 to 3, on the desk.** The reader `outpost_sensor` (`libs/sensor`, `outpost-sensor
  drivers|list|check|serve|view`) with the drivers `fake`, `oak` and `realsense`: V2 `0b52f472`,
  `de61673e`, the capability vocabulary and typed settings `066f570f`, `outpost-sensor check`
  `9f50d546`. The Workshop (`apps/workshop`, `outpost-workshop serve`): V4a `a5e86a9b`, V4b
  `2a6f181a`. The sensor pages (`sensors/oak`, `sensors/d435`): V1 `fa5fdf46`.
- **Decision 4, the browser's face, in part.** The Foxglove WebSocket on loopback, protobuf for the
  Foxglove schemas and for `/<name>/stats` (`outpost.SensorStats`: a `.proto` in `libs/sensor`, its
  descriptor advertised like theirs; it was JSON until 2026-12-16). No TLS and no token at that
  date; the token is built since 2026-12-23, TLS is not (the remote entrance amendment, below).
- **Decision 6.** `outpost.SensorStats` at the source, a region as a view parameter, and a held
  reading's difference and verdict from the reader too (`stats.hold`, `stats.compare`), so the
  Workshop's page only draws them.
- **Decision 7, on the desk.** The control seam with one controller; settings revert when the
  controller releases (`eed1508d`).
- **Decision 5, the recordings.** The reader serves its own recordings over HTTP on a loopback port
  of its own (`outpost-sensor serve --recordings-port`): GET only, byte ranges, CORS for a loopback
  origin. No app forwards them: the Workshop and `view` give the page the reader's address;
  `record.read` is not in the control seam. (The rest of decision 5, the browser address from the
  installation, TLS, was not built then; the public bases are built since 2026-12-23, TLS is not.)
- **Decision 8, in part.** Per sensor `/<name>/depth` (`foxglove.RawImage`, `16UC1`),
  `/<name>/color` (`foxglove.CompressedImage`, JPEG, encoded by the reader at Pillow's default
  quality: the reader's current choice, not a decision of this ADR), `/calibration` (one
  `foxglove.CameraCalibration` for each image stream, its `frame_id` the image's, with the device's
  own distortion model, coefficients and rectification rotation where the driver reads them: not
  checked on a device), `/stats` (protobuf), and for a model on the chip `/<name>/detections`
  (`foxglove.ImageAnnotations`: an outline and a label "person 0.87 · 1.42 m" for each box, the
  model's sha256 in the channel's metadata).
- **Decision 9, the desk's half.** The reader records and snapshots to uncompressed MCAP in its
  recordings folder (V5a `02612837`, `be2b3b2b`).
- **Decision 10, the component.** `libs/web/viewer`: V3 `87ab13fc`, the file source (V5a), learning
  aids (V6 `2b05a4d1`), detection (V7 `95101a7b`). Its import rule is `libs/web/tests/test_viewer_imports.py`,
  run by `make test-web`. Its page tests are `make test-viewer-pages` (and the Workshop's,
  `make test-workshop-pages`), in `ci` and the CI pages job since `03c4711a`.
- **The navigator's face, the reader's side (decision 4, seam 7; corrected 2026-12-23).**
  `outpost_sensor.face` (`7c1fb00f`, `3891b3e3`, `427b8c2f`): a reader started with
  `--camera-socket` and `--camera-config` answers `hello` (`CAMERA_CONTRACT`), `camera.info` and
  `camera.detect` on a Unix socket, mapping the latest `DetectionSet` (the model named by its
  checksum). `libs/sensor/tests/test_face.py` runs `cameracontract.check_face` over it with the fake
  device (16 tests, OK on 2026-12-23). The entry that said the face was not built was out of date.
- **Decision 13.** A detections stream's device declares `model.sha256`; the detections channel's
  metadata and the recording's header name the model by the sha256 of its archive, and the reader
  refuses to publish or record a set that does not name it or names another; the OAK driver runs one
  pinned model and refuses a file whose hash differs.
- **The review's fixes**, A1 to A8 and B1 to B8 of
  [the findings](../wip/WORKSHOP-REVIEW-FINDINGS.md) (`c82f386f` to `03c4711a`).
- **The rules, checked.** The review of 2026-12-16 checked AGENTS.md rules 1, 2, 3 and 7 against
  the MVP and found no breach (R1 findings 18 and 19, R2 finding 15). Nothing writes a profile or
  sets a robot value (the Workshop writes its units file and its presets, the reader its
  recordings); no path reaches simulator truth; `outpost_sensor` and `outpost_workshop` import
  nothing of the repository (`make check-boundaries`: PASS, run on 2026-12-16); the OAK's model is
  pinned by sha256.

**Not built:**

- **The navigator's face on a real robot (decision 4, seam 7).** The reader's side is built (see
  "Built" below, corrected 2026-12-23): `outpost_sensor.face` answers `hello`, `camera.info` and
  `camera.detect`. Not built: the launcher that writes the face's config from the robot's profile (no
  profile has a camera mount, a vertical field of view or a class-to-kind map), the class-to-kind map
  (the operator's, per robot), and any run over a real camera. The simulated face stays
  `outpost_runner.camera`.
- **Decision 3, the Workshop's readers.** The Workshop takes its readers from the lab's installation
  file (`outpost-workshop serve --installation`: `readers` with their `control`, `ws` and `recordings`
  ports, and the machine's `recordings` folder); the flag `--reader` is removed. Until 2026-12-21
  that file was the Workshop's own stand-in; it is now `runfile.installation`'s (the amendment of
  2026-12-21, below).
- **Decision 11, the boundary row.** `scripts/check_boundaries.py` has a `FORBIDDEN_MODULES` row for
  `outpost_sensor` (`runfile.truthcopy`, `runfile.scenefile`, `runfile.scenemap`), with a self-test.
  The allowed set stays empty (stricter than the decision's "`runfile` and `robotgate` only"). There
  is no `check_test_stacks.py` row: that check is about Mission Control's tests.
- **Decisions 3 and 5, on a robot.** The host service does not start or adopt a reader, the `real`
  driver is unchanged, Mission Control and the Observatory have no viewer page, and no browser
  address comes from the installation. TLS (`wss://`) and the token: see the amendment of
  2026-12-23 for what is built (the token, the public bases) and what is not (any TLS, Caddy, a
  host-started reader's flags).
- **Decision 7, on a robot.** The lease rule (`gate.who`): the reader imports no `robotgate`.
- **Decision 8, the rest.** The reader does not publish `/video`, `/infra1`, `/infra2`, `/points`
  or `/scan`. The run format knows every channel of decision 8 since VIEWER-PLATFORM-PLAN step 1
  (`f86b9cba`): `runfile.sensors` (the stream table, the reserved roots, the old channels) and
  `runfile.sensorstats` (a copy of the reader's `outpost.SensorStats`, held equal by a test). No
  run holds a sensor channel yet: the runner's merge is step 2.
- **Decision 9, the merge (step 2, `2a455706`).** The runner merges a reader's recording into the
  official run: `TruthCopy.add_part` follows the reader's plain MCAP file (not a run folder) and
  places each record by the payload's clock (`started_at_ns + t`), never by the record's log time;
  the rate in the conditions is the `parts` entry's `rate_hz` only. The reader's side
  (`9f271824`): a frame is on disk within 0.5 s while recording, and `record.start` answers with
  the file and its metadata on disk. ADR-0022 is amended (the operator, 2026-12-17, `d98c0516`):
  each source writes its own part, the runner is the official run's one writer, a reader's records
  are placed by the payload's clock. **Not built:** a goal run's kept frames, a recording as a run
  in the run store (V5b).
- **Decision 10, the run source (step 5a, `dca38150`).** The viewer's `run(api, key, playhead)`
  reads a run through the Observatory's seek API, agreed with the robotics lab on 2026-12-17; it is
  tested against a stub of that API, and the Observatory's own path is step 5b. **Not built:**
  "renders headless for bench reports (ADR-0003)": the page tests draw the component in headless
  Chromium, but nothing renders it for a bench report.
- **Decision 11, as written.** `outpost_sensor` allowed `runfile` and `robotgate`: a departure, item
  11 below.
- **Decision 12.** Built in step 1 (`f86b9cba`): `test_run_compat` writes a run with a message on
  every sensor channel; Lichtblick's checks in it are still skipped.

### Corrections, and where the code differs from a decision (2026-12-16)

Items 1 to 10 are the corrections the robotics lab session found while planning the platform work
([VIEWER-PLATFORM-PLAN](../wip/VIEWER-PLATFORM-PLAN.md) section 11). The operator asked for them
("fix the ADR's errors against the code"), and they were written into the decision text in
`23673bb7`; the decisions above carry them. Item 11 is different: a place where the code departs
from a decision, found by the review of the Workshop MVP
([the findings](../wip/WORKSHOP-REVIEW-FINDINGS.md)), which the operator has not decided.

1. **Decision 8's table** says `/depth` is "the duck's points". It is the navigator's derived depth
   points in frame `map`, written inside a tick (`wire.py`), and `/depth/raw`, `/depth/status` and
   `/miniview/depth_frame` are one depth-frame record of three messages: the duck's raw 8 x 8 ToF
   distances, their statuses and the frame's pairing.
2. **The Context** named only `apps/observatory/web/three/`; the raw depth frame is a 2D canvas fed
   by JSON arrays from `GET .../sensor?t=` and held whole in the server's memory. The Context is
   corrected. **Decision 10's recorded source** (a run key and a playhead through the Observatory's
   API) needs a seek path that does not exist: today's raw-frame path sends whole JSON frames, and a
   24 MB/s stream cannot take it.
3. **Decision 4** puts the simulated face "under the truth token". No token applies to what exists:
   the duck's body server takes none (ADR-0040 amendment 3) and the LEGO kinds have no camera
   socket yet.
4. **Decisions 4 and 11** can be read as one reader program with both faces. The simulated face
   reads the simulator and so stays `outpost_runner`'s (`outpost_runner.camera`, today in the
   referee's process; the platform plan's step 4 makes it a program the host service starts); the
   reader's two faces are the browser's and the control seam.
5. **Decision 3** says a `real` robot's reader survives a service restart. As built, the `real`
   driver starts nothing and has no `restore` or `programs`, and `Service.adopt` skips such a
   driver (`outpost_host/service.py`), so a restart would orphan the reader. This needs an
   ADR-0040 amendment (the `real` driver's programs and restore), written after Gate C.
6. **Decision 5** says Mission Control gives its page the reader's address "as it gives `host` in
   `GET /robots/{id}/environments`"; `host` is configuration (the configuration URL of a host
   service, `runfile/installation.py`; a service's addresses are loopback ports), not a browser
   address. Where the browser address comes from (the installation naming a `wss://` base per
   reader, or the reader carrying TLS) is open, with the TLS path of decision 4.
7. **Decision 9** says the merge is by wall-clock log time. The official run's time is not
   wall-clock after the first goal of a multi-goal run (`truthcopy.py`), so the merge has to map
   each part's wall time through that goal's window and offset.
8. **Decision 9** does not say that the navigator already records every `camera.detect` answer it
   used, as a `sighting` record (`navcore/navigator.py`): "a goal run keeps" that part is built.
9. **Decision 11** says the allowed set keeps the truth out of the reader. It does not: `runfile`
   itself holds `truthcopy` and `scenefile`. A `FORBIDDEN_MODULES` entry does, and the viewer's
   import rule needs a JS test (`libs/web/tests/test_viewer_imports.py`).
10. **Decision 10** implies no test name; `test-viewer` is taken by an alias until B2, and the
    target is `test-viewer-pages`.
11. **Decision 11, as built: a departure.** It says `outpost_sensor` may import `runfile` and
    `robotgate` only, with a `FORBIDDEN_MODULES` entry. `scripts/check_boundaries.py` gave both
    `outpost_sensor` and `outpost_workshop` an **empty** allowed set (stricter than the decision; the
    Workshop's is `{runfile}` since 2026-12-21, see the amendment of that day; the reader's is still
    empty),
    has the `FORBIDDEN_MODULES` entry for `outpost_sensor` (`runfile.truthcopy`,
    `runfile.scenefile`, `runfile.scenemap`) with a self-test, and has no `check_test_stacks.py` row
    for either. The MVP imported nothing of the repository (the reader still imports nothing). **No
    operator decision to import nothing
    is quoted in the documents** (`docs/architecture.md` calls the MVP "new code beside the core
    path": it imports nothing of the lab; that is a description, not a decision), so this is a
    departure from decision 11 until the operator accepts it or says otherwise. Integration widens `outpost_sensor`
    to `{runfile, robotgate}` and adds the `check_test_stacks.py` row in the same change
    ([the platform plan](../wip/VIEWER-PLATFORM-PLAN.md), step 7).

## Amendment of 2026-12-20: three channels for the iPhone

Accepted by the operator on 2026-12-20, with
[RFC-0046's amendment of that day](../rfc/RFC-0046-bring-your-own-sensor.md) (the iPhone as a
sensor, section I3). Decision 8 gains three channels; its own text is unchanged:

1. `/<name>/imu`: the IMU as a protobuf `outpost.Imu` following ROS's Imu (orientation, turn rate,
   acceleration), with the magnetic field beside it.
2. `/<name>/pose`: a visual-inertial pose as `foxglove.PoseInFrame` in the device's own world
   frame, with the tracking state in the channel's metadata (the `odometry` kind).
3. `/<name>/depth_confidence`: a depth image's per-pixel confidence as `foxglove.RawImage`,
   `mono8`.

Built 2026-12-20 (RFC-0046, step IP-2a): the reader publishes and records them for the `iphone`
driver, against the phone simulator. Built 2026-12-20 (IP-2b): the viewer's IMU panel and pose
panel (`libs/web/viewer/CONTRACT.md`), against a stub. Not built: a viewer panel for
`/<name>/depth_confidence`, and the run format does not name the three yet
(`runfile.sensors.STREAMS`).

**Decided by the operator, 2026-12-20, on the pose's tracking state.** A channel's metadata is fixed
when it opens, so it cannot carry a state that changes. The channel's metadata names the states, and
only a pose whose tracking is `normal` is published and recorded: a `limited` or `not_available`
pose is counted and withheld, and the reader's `streams.list` says why. Publishing every pose with
its state would need a schema of ours instead of `foxglove.PoseInFrame`, and was not chosen.

## Amendment of 2026-12-20 (second): a fourth channel, the phone's status

Accepted by the operator on 2026-12-20, so that the phone's telemetry is recorded for the
onboard-computer evaluation ([RFC-0047](../rfc/RFC-0047-the-phone-app-design.md), section 9).
Decision 8 gains a fourth channel for the iPhone, beside the three above; its own text is unchanged:

- The fourth: `/<name>/phone_status`, the phone's own state as a protobuf `outpost.PhoneStatus` (thermal
   state; battery, from 0 to 1, or absent; whether it is charging, or absent; the app's CPU in
   percent of one core; the rate and the drops of each stream it sends; the pose's tracking state
   and its reason), its header stamped with the message's `t_ns`, the phone's clock. It is not a
   sensor, so the kind table has no new kind. It is not a stream the operator switches: it follows
   the streams, as the phone's `status` message does (RFC-0047 section 4.3: asked for with the first
   stream, stopped with the last), and is recorded with them. A phone that does not offer `status`
   has no such channel.

Built 2026-12-20 (RFC-0046, step IP-2a, a follow-up): the reader publishes and records it for the
`iphone` driver, against the phone simulator, and the viewer draws it as a card (`libs/web/viewer/CONTRACT.md`).

## Amendment of 2026-12-21: the Workshop reads the lab's one installation file

Decided by the operator on 2026-12-21: Observatory, Mission Control and the Workshop are lenses of one
platform, so the Workshop reads the lab's one installation file. Decision 3's addresses and decision
11's
allowed set are changed as follows; the decisions' own text is unchanged.

1. **The stand-in is retired.** The Workshop's own installation-style file is gone. `readers`
   (`{NAME: {"host"?, "control", "ws"?, "recordings"?}}`), `recordings`, `units`, `catalog` and
   `catalogs` are
   optional keys of `runfile.installation`, and `runfile` checks their shape. The Workshop refuses a
   reader
   host that is not loopback. A Workshop file from before integration (no `"installation": 1`) is refused
   with the line to add.
2. **Decision 11's note.** The Workshop may import `runfile`, but not `runfile.truthcopy`,
   `runfile.scenefile` or `runfile.scenemap` (`scripts/check_boundaries.py`: an allowed set of
   `{runfile}` and a `FORBIDDEN_MODULES` entry). `apps/workshop` depends on `runfile` by path, which
   brings `mcap`, `protobuf` and the Foxglove schemas: it is no longer standard library only. The reader
   (`outpost_sensor`) is unchanged and imports nothing of the repository.
3. **Defaults.** `runfile.layout` gives the Workshop's files a place: `<data>/state/workshop` (the units
   file and `presets/`), `<data>/state/workshop/units.json` and `<data>/state/recordings`.

Built 2026-12-21 (integration step a): the tests and one local start of `outpost-workshop serve`
ran. Not
built or not run: the real readers against the new file on the operator's machines; the `/workshop/`
mount; the reader's widening to `{runfile, robotgate}`.

## Amendment of 2026-12-22: a recording is a run from the start

**Status: decided by the operator, 2026-12-22. Decided, not built.** The design, its steps and
what is not verified are in
[RFC-0042's amendment of the same day](../rfc/RFC-0042-the-workshop.md#amendment-of-2026-12-22-a-recording-is-a-run-from-the-start-v5b-redesigned).
The operator: "Why copy? Maybe a recording needs to become a run from the start", then "Option A,
maybe it all goes to the data folder." Decisions 5, 9 and 11 are changed as follows; their own text
above is kept, and where it differs this amendment wins.

1. **Decision 9, on the desk.** "On the desk the reader's recording is a Workshop session (role
   `explore`, RFC-0042). The standalone page does not record" stands, and the session is a run
   from its first frame: key `stand/unmapped/<run>`, kind `bench`, robot `{"name": "stand"}`, an
   additive `session` object in the run record, written by the reader through `runfile`'s
   `Recorder` into `<data>/runs`, compacted at stop. The reader is that run's one writer
   (`mcapio.py:99` creates `writer.lock` exclusively, so two processes cannot write one run); the
   Workshop gives it the run's header as data in `record.start`, and the reader never builds
   identity itself. The direction decided above stands for a goal run on a robot: each source writes
   its own part and the runner is the official run's one writer. A desk run is not an official run
   (kind `bench`), and a reader's records still never carry truth. Snapshots are runs too, role
   `snapshot` (the operator, 2026-12-22; RFC-0042's amendment, A5). The channels of the iPhone are
   named in the run format: `/<sensor>/imu` (`outpost.Imu`), `/<sensor>/pose` (`foxglove.PoseInFrame`),
   `/<sensor>/depth_confidence` (`foxglove.RawImage`, `mono8`) and `/<sensor>/phone_status`
   (`outpost.PhoneStatus`), added to `runfile.sensors.STREAMS` additively under
   [ADR-0034](ADR-0034-one-version-of-each-file-format.md) decision 3: the format stays 2. This
   resolves the first amendment's "the run format does not name the three yet".
2. **Decision 11, the reader gains `runfile` now.** The decision allowed `{runfile, robotgate}` "at
   integration"; the amendment of 2026-12-21 gave the Workshop `{runfile}` and left the reader
   unchanged. The reader's allowed set in `scripts/check_boundaries.py` becomes `{"runfile"}`
   (empty today, line 106). The `FORBIDDEN_MODULES` entry stays (`runfile.truthcopy`,
   `runfile.scenefile`, `runfile.scenemap`): `runfile` holds them, so the allowed set alone would let
   the truth into the reader. `robotgate` waits for the lease check of decision 7. The Workshop's
   allowed set stays `{runfile}`, and its `FORBIDDEN_MODULES` entry gains `runfile.catalog`,
   `runfile.index`, `runfile.mcapio` and `runfile.store`, so it builds a header and never opens the
   run store, as Mission Control does not (`AGENTS.md`, rule 3). The reader's environment gains
   `runfile`'s dependencies, `protobuf` and `foxglove-schemas-protobuf`: approved by the operator,
   2026-12-22.
3. **Decision 5, the reader's recordings server.** Streams still go from the reader to the page
   directly, live (the Foxglove WebSocket), and no app forwards one. A recorded run's replay does
   not go through the reader: it is the Observatory's seek path (`.../streams`, `.../stream`),
   which decision 10 already named as the recorded source, and which the Observatory serves from
   the run store it owns (the Observatory decompresses, so the "no zstd in the browser" reason for
   the uncompressed recordings is gone). The recordings server (`recordings.py`, started with
   `--recordings-port`) is therefore no longer used by the Workshop's unit page. It is **not
   removed yet**: it serves recordings made before this change while the reader runs with
   `--recordings`, and the robot-part path keeps the reader's plain-file mode, which the host
   service starts with `--recordings-port 0` (`libs/simhost/src/outpost_host/reader.py:106`) until
   the runner writes a robot's sensor part straight into its run (a later follow-up, RFC-0042's
   amendment, A7). It is removed with that follow-up, and with it the reader's `recordings` address
   in the installation's `readers`.

**Consequences.** A recording is listed, followed live and replayed by the Observatory with no new
route; the Workshop's list of "this unit's runs" is read through the Observatory's API; the
installation's top-level `recordings` key is removed, and a file that still has it is refused
with the line to delete (the operator, 2026-12-22; RFC-0042's amendment, A6). A run's
`writer.lock` records the writer's `boot_id` and PID-namespace inode so a PID is believed only in
its own namespace, and a writer idle for a while writes an `alive` record, so a live run is not
read as stopped (RFC-0042's amendment, A2 and A3).
The Observatory's run page sensor panel stays the robotics lab session's step (the platform
plan's step 5b). **Not verified:** that the pinned SDK's `encode()` gives the bytes
`channel.log` writes, and that a run with no ticks and no signals opens in the Observatory's pages
(RFC-0042's amendment, "Not covered / not verified"). No code was changed by this amendment.

## Amendment of 2026-12-22 (second): the lease rule, and four defaults for the host's reader

**Status: decided as a default by the agent, 2026-12-22, open for the operator to change. Built
2026-12-22 (integration step d1 to d6) against stand-ins only: no real camera and no real gate ran.**
The operator did not choose these and asked the agent to work on what it can finish without hardware
(integration step d, [the platform plan](../wip/VIEWER-PLATFORM-PLAN.md) steps 3 and 7). Each is the
plan's own recommendation, taken as a session default; none is the operator's decision, and each
changes if the operator says so. Decisions 3, 7 and 11 are changed as follows; their own text
above is
kept, and where it differs this amendment wins.

1. **The lease rule, decision 7 made concrete (a default; replaced, amendment of
   2026-12-23).** The reader gains
   `--gate HOST:PORT` (or a
   Unix socket's path: the duck's gate is one). With it, the controller's methods
   (`controller.acquire`, `streams.start`, `settings.apply`, `record.start` and `snapshot`) ask
   the gate `gate.who` and are refused, `-32000` with a named `data.code`, unless the gate's
   holder is the Workshop's client, `workshop`. Reads stay free, and so are `controller.release`,
   `streams.stop` and `record.stop` (they still need the controller): a goal that takes the gate
   must never trap a stream or a recording.
   - `lease_held_by_other`: someone else holds the gate (a goal, Mission Control, a takeover).
   - `lease_not_held`: nobody holds it, so the Workshop is not in a live session.
   - `gate_unreachable`: the gate does not answer, or answers something that is not `gate.who`. An
     unreachable gate means refuse: a reader that cannot see the gate cannot tell a goal from a
     bench.
   - With no `--gate` the reader behaves as before (the desk, a stand-in, a test).
   - The name `workshop` is defined once, in `outpost_sensor.lease.WORKSHOP_CLIENT` and in the
     reader's CONTRACT; the Workshop does not hold a gate's lease yet, so nothing in the repository
     says it today, and the Workshop's own session code takes the name from the contract when it
     does.
2. **Decision 11, the reader gains `robotgate` (a default).** The reader's allowed set in
   `scripts/check_boundaries.py` becomes `{runfile, robotgate}`; `FORBIDDEN_MODULES` stays. It
   imports `robotgate` for the protocol number (`check_protocol`) and nothing else of it.
3. **Decision 3, the host finds the reader's device from the profile (a default).** The host service
   starts a reader for a `real` entry when the robot's merged profile names a sensor page
   (`sensors.<id>.sensor`, RFC-0043) whose page has a `driver`; the device is the page's driver, the
   serial is the unit's (the Workshop's units file, found by the unit's `where {robot, port}` against
   the profile's `sensors.<id>.port`; see RFC-0043's amendment of the same day). The registration's
   temporary `reader` switch is removed. A simulated environment never gets a real reader.
4. **Driver settings on a robot (a default): none.** Until a real camera is on a robot the reader
   starts with the maker's defaults and no setting. Decision 7's "the profile's `driver` settings" is
   unchanged and waits for RFC-0043's `driver` settings to reach the profile (open there). A constant
   in the host or in the reader would be a rule 1 bug, so there is none.
5. **A reader that fails does not block bring-up (a default).** The plan's reading of decision 5
   ("never stops Mission Control"; "the robot listed with the reason") becomes the rule: the robot
   comes up, and the reader's row says `failed` with the reason. This **changes what was built on
   2026-12-18** (the plan's step 3, "a reader that fails to start fails the robot's `up`", closed by
   the operator then for the fake): the fake reader's behaviour and its tests change with it. The
   operator's 2026-12-18 answer was about the fake stand-in, which this amendment removes with its
   switch; if the operator wants the earlier rule back for a real camera, it is one branch in
   `outpost_host.reader`.

**Built** (2026-12-22): points 1 to 5, each with its tests: libs/sensor's `--gate` and
`lease.py` (a stub gate: held by another, free, held by `workshop`, unreachable, none), the
reader's allowed set and its self-test, `runfile.sensorreaders`, `outpost_host.reader` and
`service.py`. The lease rule ran once against a real gate program, `nxt-web --fake`'s (nobody
holds it: `lease_not_held`). **Not built:** driver settings from the profile (point 4 is
"none"); more than one reader per robot (a profile that names two sensors with a driver gets a
failed row). **Not verified:** that the Workshop's client name is `workshop` on any wire (nothing
sends it yet), the gate's `hello {client}` name rules for a Workshop session, a duck gate's Unix
socket (the code takes a path; no test ran one against a real gate), and any device. Hardware
steps (the D435f on the X3 under the service, then a restart of the service; a Workshop session
that holds the lease and sets a setting) are the operator's (AGENTS.md rule 6).

## Amendment of 2026-12-23: the lease rule is the operator's

**Status: decided by the operator, 2026-12-23. Built the same day** (`outpost_sensor.lease`,
`SETTING_METHODS`). It replaces item 1 of the second amendment of 2026-12-22, which was a default
chosen by the agent: **watching and recording need no lease; a setting does.** With `--gate`, only
`settings.apply` asks the robot's gate `gate.who` and is refused unless the holder is `workshop`.
`controller.acquire`, `streams.start`, `record.start`, `snapshot`, the stops and
`controller.release` ask the gate nothing; they still need the reader's controller. Why: a stream or
a recording changes nothing the navigator reads (ADR-0022), while a setting changes the device under
it. The refusal codes are unchanged. Not built: a Workshop session that takes the gate's lease as
`workshop`, which a setting on a robot's reader needs. Only `robots/bench-rig` names a sensor page
with a driver today (`ev3-us`, driver `lego`, the second amendment of this date), so its simulated
reader is the one the host starts with `--gate`.

## Amendment of 2026-12-23: the remote entrance

**Status: decided by the operator, 2026-12-23 (the four decisions below). Built the same day against
stand-ins only: nothing spoke TLS, no Caddy ran, no other machine opened a reader.** Decision 4's
"reached over TLS" and the "open" of decisions 4 and 5 are closed as follows. The operator's words
are the decisions; the agent's choices are marked as defaults.

The operator's decisions:

1. **Caddy terminates TLS for the remote entrance** (as decided 2026-12-17, now written in decision
   4): the reader stays on loopback behind Caddy.
2. **A reverse proxy is a TLS terminator, not an app that forwards a stream** (decision 5 is kept).
   Caddy ends TLS and passes bytes to the reader's two ports; it does not know the token, and no app
   (the Workshop, the Observatory) forwards a stream or a recording.
3. **One shared token**, in the reader's environment variable `OUTPOST_SENSOR_TOKEN` (the
   `OUTPOST_*` pattern of ADR-0040 decision 11), kept out of the allowlist of
   `runfile.childenv` (RFC-0053 part 2; `NOT_INHERITED` in `outpost_runner.remote` held it until
   2026-12-25) so that a child process, a navigator's, does not inherit it. The operator types it
   in the page once. It is rotated by restarting the reader with a new value.
4. **Remote use is view only; control stays on loopback.** The control seam is not behind Caddy, and
   the page opened away from the reader's machine has no settings and no stream switches.
5. **The Workshop's POSTs reached remotely through the Observatory's `/workshop/` mount need the
   same token.** Loopback behaviour is unchanged.

What was built, and what was not:

- **Built, the reader** (`outpost_sensor.entrance`, `wsgate`, `recordings`): with the token set, the
  browser face and the recordings server answer a request that is local as before, except that an
  Origin it carries must be a loopback page's (403 `bad_origin`; a tool that sends none passes),
  and one that is not (Caddy's: Caddy's connection is from loopback, so the request's own Host and
  its `X-Forwarded-*` headers decide, not the address) only with an allowed Host, an Origin that is
  a loopback or an allowed host's (when it carries one) and the token. The SDK's WebSocket server
  has no hook for either, so with an entrance it is on a
  loopback port of its own and a gate on `--ws-port` checks the opening request and then passes the
  connection through byte for byte. Tests: `libs/sensor/tests/test_entrance.py`.
- **Built, the public bases** (`runfile.installation`, additive): a reader's `ws_public` (`wss://`)
  and `recordings_public` (`https://`). The Workshop's `/units/{label}/live` gives both beside the
  loopback `ws` and `recordings`, which are unchanged.
- **Built, the viewer** (`libs/web/viewer`): `live(url, {token})` and `recorded(url, {token})`,
  opt-in; with none, the source and the request are what they were.
- **Built, the Workshop's page and POST check.** Opened away from the reader's machine the unit page
  is view only: with the reader's public base it asks for the token in a field of its own, keeps it
  in `sessionStorage` only and mounts the viewer with no controls; without one it keeps
  `#remote-gap`. The Workshop refuses a POST forwarded from a Host that is not loopback unless it
  carries the token (`X-Workshop-Token`). Tests: `apps/workshop/tests/test_remote_post.py` and the
  page test's `remote_checks`.
- **Built, the example** `deploy/caddy/Caddyfile.example` and [the
  recipe](../recipes/reader-behind-caddy.md). **Not run.**
- **Not built.** Any TLS: no Caddy ran and no certificate was fetched. The host service starts a
  reader for a `real` robot with neither the token nor `--allow-host`, so a host-started reader has
  no remote entrance. `scripts/deploy.py` does not give the Workshop the token. No viewer replays a
  recording remotely (`recorded` takes the token and the Workshop's page does not use it). No limit
  on wrong tokens (the gate on `--ws-port` judges a request head within 10 s and closes a new
  connection at once past 32 whose heads are not yet judged, and the viewer does not retry a refused
  token, but a client that keeps trying wrong tokens is not stopped). No other machine opened a reader.

Defaults chosen by the agent, open for the operator to change:

- **The token travels as the query parameter `token`, on both ports.** The viewer already sent it so
  (its contract since V3), a browser cannot set a WebSocket's headers, and Lichtblick can be given a
  URL and nothing else. A subprotocol would keep it out of URLs but not out of a client that cannot
  set one. The cost is that a URL with a query is what an access log writes, so the Caddyfile
  deletes `token` from the log.
- **The token is 16 to 128 characters of `A-Z a-z 0-9 . _ ~ -`**, URL-safe as it is.
- **A request is local** when its Host is the reader's own loopback address and it carries no
  forwarding header. A loopback request with a forwarding header is a Caddy's, and is remote.
- **`--allow-host` lists public host names**, the reader's and the page's, with the port when not
  the scheme's default. A token with no host starts a reader that refuses every remote request; a
  host with no token does not start.
- **The Workshop asks for the token at its own POST door**, not in the Observatory's forward. The
  Observatory's change is two things the Workshop cannot know otherwise: it passes the Host the
  browser used as `X-Forwarded-Host` (replacing any the client sent) and the page's
  `X-Workshop-Token`. It decides nothing. A Workshop with no token refuses every such POST
  (`remote_posts_off`).
- **The unit's endpoint gives both addresses** (`ws` and `ws_public`), and the page chooses by where
  it is opened; it does not replace the loopback address.

## Amendment of 2026-12-23 (second): readers for the LEGO sensors

**Status: the operator decided on 2026-12-23 to "build readers" for the EV3 colour, infrared, touch
and ultrasonic sensors (and the NXT ones where they share a path), in answer to question 12 of [the
Workshop-from-the-lessons list](../wip/WORKSHOP-FROM-THE-LESSONS.md), and approved the mockups of
their four views (the marking, question 13, is "proposed / example / source", extended below to six
words). Everything under "Defaults chosen by the agent" is the agent's choice, made from the code,
open for the operator to change. Built the same day against the EV3 gate's fake hardware, a stand-in
gate, the MuJoCo EV3 (the ultrasonic only) and headless Chromium. Nothing ran against a real
brick.**

This changes decision 2 ("the LEGO sensors are read through the gate and the connector"): they are
also read by the reader's `lego` driver, **through the gate**, which is the one way the lab talks to
a brick (the core model, AGENTS.md): the driver asks `hello` and `robot.state` and nothing else, so
it adds no second path to a brick and takes no lease (a read: `robotgate.READS`).

**What the code gave, and so what was built:**

- The NXT gate's `robot.state` already had `sensors: {port: {kind, value, label?}}` for the touch,
  light, sound, colour and ultrasonic sensors. The EV3 gate had only `range_m` and the gyro. It now
  gives the **same shape** (`ultrasonic`, `color`, `infrared`, `touch`): from its fake hardware
  (`fake.set sensors`), from ev3dev's sysfs by each sensor's `driver_name` and port (`address`,
  "ev3-ports:in4"; from the documentation, not read on a brick) and, in MuJoCo, the ultrasonic on
  the port the profile names. `range_m` and the rest are unchanged.
- The simulators model the ultrasonic only (RFC-0044's profile, `libs/mujoco`). **MuJoCo has no
  colour, infrared or touch sensor**, and the NXT's simulated colour and touch read empty by its own
  words. So the tested simulator path is the ultrasonic; the colour, infrared and touch views are
  tested against the EV3 gate program's fake hardware, a real gate program over a real reader.

**Decisions (defaults chosen by the agent):**

1. **A driver `lego` (`libs/sensor`), one device: the robot's gate.** Reached at `--serial
   HOST:PORT` (or a Unix socket), as a phone is. It has one stream for each sensor the gate lists,
   named for its kind and port: `range4` (ultrasonic, kind `range`, cm), `proximity3` (infrared:
   kind `range`, the page's own id for it, the value a level from 0 to 100, unit `level`), `colour2`
   (kind `colour`: `reflected` or `ambient` in %, or `colour_id` and the gate's name for it, as the
   gate's mode says) and `touch1` (kind `touch`: `pressed`, and `edges`, the changes the driver saw
   between its polls). A sensor the driver has no stream for (the NXT's light and sound, the gyro)
   is left out and named in `telemetry.left_out`. **No new kind**: the infrared sensor's page
   already provides kind `range`; `range`, `colour` and `touch` become kinds the reader publishes
   (`KINDS`, `kinds.json`).
2. **The message is `outpost.Reading`** (`readingproto.py`, written as `outpost.Imu` is): the
   stream's kind, the sensor's own mode word, `valid` (false for an ultrasonic with nothing in
   range), and named values with a unit and, where the gate names one, a text. Nothing is converted:
   a level stays a level.
3. **The gate's values, never the truth** (ADR-0022). The driver reads `robot.state` only; a test
   holds it to `hello` and `robot.state` and that no `sim.*`, `fake.*`, move or lease method is
   asked. The gate stamps nothing, so a sample's time is the driver's receipt, and **a stream's rate
   is the rate as delivered through the gate**: the driver polls at 20 Hz (the connector's
   `POLL_HZ`, RFC-0042's note on a LEGO sensor's rate), the reader measures what arrives, and the
   Workshop says "as delivered through the gate". The sensor's own rate is not measured on this
   path.
4. **Units have no serial.** The device's serial is the gate's address. A LEGO unit (no serial) is
   found live by the units file's `where {robot, port}`: the reader **named for the robot** (the
   host names it so) whose gate device has a stream of the page's kind on that port; the operator
   confirms the unit by the label on it (RFC-0042, "Unit confirmation"). A unit with a serial is
   still found by serial alone. The Live column says the same. **Where d6's line is:** d6 refuses a
   robot's unit with no serial because the reader would *guess a device*; here the device is the
   robot's own gate, not found by a serial, so the rule is for hardware drivers and does not apply
   (`runfile.sensorreaders.GATE_DRIVERS = {lego}`).
5. **The host starts one reader for a robot whose profile names LEGO pages with the driver, real or
   simulated.** The seven LEGO pages (the ultrasonic, colour and touch sensors of both bricks and
   the EV3's infrared sensor) name `driver: lego`. A simulated entry gets it too: the simulator's
   gate gives the robot's own readings as a brick's does, and `names_a_driver` no longer takes a
   LEGO page for a camera (no simulated camera's face for it). Two LEGO sensors share the one
   reader; a LEGO page beside a camera's page is still the "one reader per robot, none picked by
   guess" failure row. **`robots/ev3-base`'s profile is not changed**: naming `ev3-us` there changes
   its profile checksum and marks its verified MuJoCo status stale until `make test-core-path
   ROBOT=ev3-base ENV=mujoco VERIFY=1` is run (the operator's). `bench-rig` already names `ev3-us`.
6. **The streams run from the reader's start** (`Device.autostart`): reading a gate changes nothing,
   and the lease rule (decision 7, the second amendment of 2026-12-22) would refuse a
   `streams.start` with `lease_not_held` where nobody holds the robot. The Workshop's switch for a
   LEGO stream is therefore fixed on and disabled, and a LEGO unit's page has no settings: a setting
   is a write, and writes need the gate's lease.
7. **The Workshop's four views** (`GET` and `POST /units/{label}/lego-view`, `legoview.py`;
   `web/legoview.js`): echo (the cone, the reading shown to the accuracy with the last digit greyed,
   the dead zone, the temperature entry), proximity (a level and "far or absent", the delivered
   interval against the maker's, the distance moved between readings), light (the same surface at
   two heights, lights on and off against LEGO's two statements, a calibration panel whose stale
   flag is the black reference read again) and touch (the polled edges, Pressed and Bumped against
   the edges, a debounce window). **Every number has one of six marks**: `source` (a fact of the
   sensor's page), `assumed` (a lesson's value), `example`, `measured` (this unit, now, as delivered
   through the gate), `derived` and `not measured`; a fact the page does not give (the NXT's beam
   angle) is `not measured`, never a guess. The viewer draws a `Reading` panel and gives the page
   its readings (`onReading`, `readings`), opt-in; the page does the rest.

**Not built, and not covered:**

- **Any real brick**: the EV3 gate's sysfs reads, the lego driver against a real gate, the driver's
  sending of `OUTPOST_HOST_TOKEN` in `hello` to a gate bound beyond loopback (tested against a
  stand-in gate only) and the USB path ("on the desk, a brick on USB") are untested here
  (AGENTS.md rule 6).
- **A colour sensor's other modes**: the gate puts the colour sensor in reflected light and reads
  that; ambient light and the colour number on an EV3 need a mode change, which is a write. So the
  light view's ambient reading and its stale flag from a change of ambient light are `not measured`;
  the NXT's colour number is read, and its light view says it has no reflected level.
- **Benches**: the infrared light-and-dark bench, the echo sweep, the wall turn, "who else is
  pinging", the touch raw voltage and a measured bounce. The views name each as `not measured`.
- **Simulated colour, infrared and touch sensors** (`libs/sensorsim` and MuJoCo models do not exist
  for them) and **recording a LEGO stream as a run** (the run format has no `outpost.Reading`; a
  plain recording is the reader's own).
- **The NXT light and sound sensors and the gyro** through the reader; **the remote page** (the
  views POST, and remote use is view only: a remote unit page keeps its old view).
- The kinds table and its Workshop copy now say `range`, `colour` and `touch` have a message, a
  viewer panel and a conformance test; the benches and the simulator adapter stay not built.

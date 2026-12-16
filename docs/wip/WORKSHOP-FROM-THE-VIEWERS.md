# The Workshop: requirements from the cameras' first day

**What this is:** requirements for the Workshop ([PRD-007](../prd/PRD-007-workshop.md),
[RFC-0042](../rfc/RFC-0042-the-workshop.md), [RFC-0043](../rfc/RFC-0043-sensor-profiles-and-units.md))
drawn from what the makers' own tools showed on 2026-12-15: `realsense-viewer` 2.59.2 with the
D435f and OAK Viewer 1.6.3 with the OAK-D Lite, on the operator's Mac. The evidence is in
[the cameras' notes](lego-v1/CAMERAS.md). **Status: the operator answered the four questions
2026-12-15 (below); the accepted items are folded into PRD-007 and RFC-0042 the same day, which
are the documents of record. Built in part, 2026-12-16: see their "Built" lines.** This file keeps
the evidence behind each item. Each item says whether it confirms what PRD-007 and RFC-0042
already said, adds to them, or changes them.

## What the two tools do, in short

| Feature | realsense-viewer (D435f) | OAK Viewer (OAK-D Lite) |
| --- | --- | --- |
| Device identity | name, serial, ASIC serial, firmware, product id, USB type, physical port, IMU type | device id (mxid), board name and revision, product (OAK-D-LITE-AF), platform (RVC2), USB port |
| Link | USB type badge (2.1 / 3.2); the modes offered shrink on USB 2 | the USB speed (`HIGH` / `SUPER`) |
| Streams | depth, infrared 1 and 2, colour; resolution, rate and format per stream | depth, point cloud, left and right H.264, colour; fixed pipelines (Stereo 3D, Vision AI, Dynamic Calibration) |
| Driver settings | preset (saved and loaded as a file), emitter (laser), auto exposure and ROI, advanced controls, post-processing filters | stereo presets, maximum distance, the pipeline's own settings |
| Health | a log of errors, warnings and info; a frame-drops-per-second graph | logs; no drop graph seen |
| 3D | point cloud with colour texture, export (`.ply`), measure | point cloud |
| Recording | record a `.bag` | not seen in the viewer (depthai has a record and replay API) |
| Calibration | read only (`rs-enumerate-devices -c`) | **Dynamic Calibration writes the device**: keeps Factory, External and Recalibration entries, one marked Used, any restorable; reports its own quality numbers |
| On-device processing | depth only | depth, encoding and detection on the camera; the pipeline graph shows the nodes |

## Requirements

Each item: what was seen, the requirement, and where it lands.

### Identity and link

**R1. A live session records the link, and a bench states the link it needs.** *Adds to* RFC-0042
section 3.5 (live rate) and PRD-007 FR5.
Seen: two of the operator's USB-C cables gave USB 2 (`2.1`, `UsbSpeed.HIGH`); on USB 2 the D435f
offered depth only up to 640x480 at 15 fps. Nothing else looked wrong: the viewer ran, with fewer
modes. A session records the link (USB version or speed), the physical port path, and whether it
went through a hub (the port path's depth: `1-2.4-3` is behind a hub). A bench names the modes it
needs; a link that cannot carry them blocks the session with the reason ("USB 2: 848x480 at 30
needs USB 3"), the way a rate below `rate_hz_min` does.

**R2. Unit confirmation reads the device's own identity.** *Confirms* RFC-0043 section 3.3 and
RFC-0042 section 3.5 (unit confirmation), with the fields named.
Seen: the D435f reports its serial (243222072953), ASIC serial and firmware (5.17.3.10); the OAK
reports its device id (1944301011F7077E00), board and revision (DM9095, R3M2E5) and product
(OAK-D-LITE-AF). The unit record's `serial`, `hardware_revision` and `firmware` are filled from
these, and the session checks them. Product variants matter: the `-AF` is the autofocus colour
camera, a different sensor page fact from the fixed-focus model.

**R3. A session records the SDK and firmware versions.** *Adds to* RFC-0042 section 3.4's input
identities.
Seen: the X3 has librealsense 2.58.1, the Mac 2.59.2; depthai 3.13.0 on both. The input identities
list the adapter version, the bench, the sensor page and the unit; for a live session the driver
side is an input too: the SDK version, the device firmware, and the host's OS. A firmware update
makes the unit's live stages (4 and 6) stale, like a new calibration.

### Calibration

**R4. A session records which calibration the device used, by its hash.** *Changes* RFC-0042
section 3.4 ("a new unit calibration makes stage 6 stale").
Seen: OAK Viewer's Dynamic Calibration rewrote the device's calibration on its own at 19:57; the
device now keeps Factory, External and Recalibration entries and uses one of them. RFC-0042
assumes a calibration changes only through the Workshop's proposal; here it changed outside the
lab, from the maker's tool. So every live session reads the active calibration from the device
(`rs-enumerate-devices -c`, depthai `readCalibration()`), stores its hash among the input
identities, and a hash that differs from the unit record's is shown as stale: "the device's
calibration changed since the last session".

**R5. The unit record keeps the factory calibration, read from the device.** *Adds to* RFC-0043
section 3.3.
Seen: both cameras' factory calibrations were read in seconds: the D435f's baseline 50.09 mm,
intrinsics per stream and extrinsics between streams; the OAK's baseline 74.73 mm, intrinsics of
each camera, calibrated 2025-10-12. These are the unit's values; the sensor page holds the maker's
nominal ones (75 mm, 50 mm). The unit record keeps the factory calibration file (or its hash and
path) at first confirmation, before anything can rewrite it, and the depth camera adapter reads
the unit's baseline and focal lengths where a unit is named.

**R6. A recalibration is something to bench, not to trust.** *Adds a bench* to the depth camera's
standard tests (RFC-0042 section 3.5).
Seen: Dynamic Calibration reported its own numbers: epipolar error 0.68 → 0.32 px, a
"theoretical" depth improvement of 1.6 % at 1 m to 18 % at 10 m. These are the tool's estimate. A
comparison session on the same bench, factory against recalibrated (restorable from the device),
measures the claim; the result decides which calibration the unit uses, as a `driver` setting with
its evidence.

### Streams, rate and drops

**R7. A live session measures drops, not only the rate.** *Adds to* RFC-0042 section 3.5 (live
rate).
Seen: with the D435f's depth and colour both at 30 fps through the hub, the viewer counted 2 to 4
dropped frames a second, once about 12; with depth alone, none while watched. An average rate hides
this. A session counts gaps in the frame sequence numbers (both SDKs number frames) per stream and
per step; a bench states the drops it tolerates; the report shows drops per step beside the
readings.

**R8. A bench names the streams it needs, and only those run.** *Adds to* RFC-0042 section 3.5.
Seen: turning colour off stopped the drops. A depth-error bench needs depth only; an
extrinsics-to-colour bench needs both. The bench file lists its streams with resolution, rate and
format; the session starts only those, and records what it started.

**R9. Depth and colour see different fields of view.** *Confirms* the "extrinsics to colour" test
(RFC-0042 section 3.5), with a number.
Seen: the D435f's depth sees 89.5° x 58.6° at 848x480, its colour 55.5° x 43.0° at 640x480, 14.7 mm
apart. A coloured point cloud is coloured only in the middle. The depth camera adapter models both
frustums from the unit's calibration, and the report draws both.

### Driver settings

**R10. Driver settings are recorded whole, in the maker's own format.** *Adds to* RFC-0042
section 3.7 (`driver` settings) and PRD-007 FR6.
Seen: the RealSense viewer shows a preset ("Custom"), emitter (laser), auto exposure, advanced
controls and post-processing filters, and saves and loads a preset as a file; depthai has stereo
presets (`DEFAULT`, `ROBOTICS`, `HIGH_DETAIL`, `FAST_DENSITY` and others, depthai 3.13.0) and
serialises a pipeline to JSON. A session stores the full settings the device ran with, as the
maker's preset or pipeline file plus its hash, not only the few fields a bench varied; a `driver`
proposal names the file.

**R11. Post-processing is part of the settings.** *Adds to* R10.
Seen: the viewer's post-processing was off; the D435f's depth had holes and the OAK's edges were
blocky. Filters (spatial, temporal, hole filling) change exactly what the benches measure (fill
rate, edges). Each is a `driver` setting, off by default in a baseline session, and a sweep can
try them.

### Health

**R12. The driver's log goes into the session.** *Adds to* PRD-007 FR6.
Seen: the RealSense viewer logged `failed to open usb interface`, `acquire_power failed` and a
`global_timestamp_reader` error, after which both streams ran. A session keeps the SDK's errors
and warnings with their times, so a bad session can be told from a bad sensor afterwards.

**R13. Live mode runs where the camera is plugged in, with the access it needs.** *Changes*
RFC-0042 section 3.1 (one process behind the origin) and its "Not verified" (depthai and
pyrealsense2 on "this machine").
Seen: the cameras were plugged into the Mac; the Workshop would run on the X3. On macOS the
RealSense tools needed `sudo` (without it no device was found); on Linux librealsense needs its
udev rules and the OAK its `03e7` rule; the official `pyrealsense2` has no macOS wheel. Either the
cameras are benched only on the machine that runs the Workshop, or live mode has a small reader
process on the desk machine that streams to the Workshop. See question 1.

### What the viewers show, for the Workshop's pages

**R14. The live view needs what both viewers converge on.** *Adds to* PRD-007 FR5 (live compare),
under ADR-0021's design system and 3D stage.
Seen in both: a colourised depth image with a maximum-distance control; a point cloud with the
colour texture; the device's identity and link in the header; a drop or rate graph (RealSense);
holes shown as black. The Workshop's live view shows the same, plus what neither viewer has: the
bench's targets and truth drawn in the same 3D view, the gap rules per step, and the simulator's
reading beside the live one.

**R16. A viewer inside the Workshop: a unit live, with no bench.** *Adds to* PRD-007 FR5; asked
by the operator, 2026-12-15 ("sort of a viewer inside workshop as well").
Live mode in PRD-007 serves benches. The operator also wants what the makers' viewers give: pick a
unit, see it live, change its settings and watch the effect. In the Workshop that is a page per
unit with:

- the device's identity, link (R1), SDK and firmware (R3) and the active calibration (R4) in its
  header;
- the streams the device offers, each switched on or off, with resolution, rate and format (R8);
- depth colourised with a range control, the point cloud with colour, infrared and colour images,
  both frustums (R9);
- the driver settings and post-processing, changed live (R10, R11), saved as a named preset file;
- rate and drops per stream (R7) and the driver's log (R12);
- **Record**: a short recording kept as a session with its own role (`explore`, not one of the
  stage roles), so what was seen in the viewer is a run in the Observatory, with the unit, link,
  settings and calibration attached; it never counts towards a stage;
- **Snapshot**: one frame of each stream, kept with the same identities.
- **Learning the camera** (the operator: "so I can see live, adjust the camera and learn about
  it"): each control says what it does and where that comes from (the sensor page's facts and the
  maker's documents, with the link); live numbers update as a setting changes (fill rate, depth and
  its spread at a point or region the operator picks, drops), so the effect is a number, not an
  impression; and a before and after: hold a reference frame, change one setting, see the two side
  by side with the numbers' difference. A note typed there is kept with the recording.

The viewer is in the Workshop, not beside it, so its settings and recordings carry the same
identities as a bench session, and a preset tried in it can become a `driver` proposal after a
bench scores it. It reads one unit at a time; a second page reads the other camera.

**R17. Detection in the viewer, on a camera that runs a model.** *Adds to* R16; asked by the
operator, 2026-12-15 ("for a camera that supports AI, have that detection option as well").
Seen: OAK Viewer's Vision AI ran a COCO-trained detector on the OAK-D Lite's chip over a 1024x576
colour stream and drew boxes with labels and confidences; it also showed the mistakes (a painting
as "tv 45%", railings as "chair" at 30 to 75%). In the Workshop's viewer:

- the option appears only for a unit whose sensor page says the device runs models (the OAK-D
  Lite: yes; the D435f: no);
- the model is named by its checksum, never by a path or "the newest" (AGENTS.md rule 7), with its
  name, its classes and its input size shown;
- boxes, labels and confidences over the colour image, a confidence threshold control, and, where
  depth is aligned, each box's distance;
- a recording keeps the detections with the frames and the model's checksum, so the Observatory
  can replay what the camera saw and what it took it for.

This is viewing and recording only. Benching a detector (how often it is right, against a known
scene) is question 3.

**R18. One sensor viewer for the Workshop, Mission Control and the Observatory.** *Adds to*
ADR-0021 (one design system and 3D stage) and RFC-0042 section 3.8; asked by the operator,
2026-12-15 ("how this would integrate with the Observatory when robots run and cameras work
outside the Workshop … some common viewer").
A camera is seen in three places: on the desk in the Workshop (R16), on a robot during a mission
in Mission Control, and afterwards in a run in the Observatory. What exists today (read
2026-12-15): the Observatory draws the duck's depth frames from a run (`/depth/raw` as
`foxglove.RawImage` 16UC1, `/depth` as `foxglove.PointCloud`, the eye view from the sensor's pose,
camera sightings; `apps/observatory/CONTRACT.md`); Mission Control has the latest sighting
(`GET /api/v1/robots/{id}/sighting`) and no image stream; `libs/web/stage` is the 3D stage both
apps share. The requirement:

- **One viewer component in `libs/web`**, beside the stage: depth image, colour and infrared
  images, the point cloud, both frustums, detections, rate and drops, the device header. It draws
  messages; it does not know where they come from.
- **One message shape for all three sources**: the run format's (Foxglove schemas: `RawImage` and
  `CompressedImage` for images, `PointCloud`, `CameraCalibration` for the intrinsics,
  `ImageAnnotations` for detections), so a recording is exactly what the viewer showed, and the
  Observatory replays a Workshop recording and a robot's run the same way.
- **Three feeds, each owned by its app**: the Workshop's live feed (a desk unit through the
  maker's SDK); Mission Control's live feed (a camera on a robot, through the robot's own path,
  never the Workshop's); the Observatory's replay feed (a run, at the playhead).
- **Controls stay with the owner** (ADR-0038, ADR-0005): the Workshop's viewer changes settings;
  the Observatory's never does (it sends no commands); Mission Control's shows the camera of a
  robot it operates and changes nothing during a mission (a setting changed mid-run would make the
  run unexplainable). The same component, with its controls on or off by the page.
- **The truth rule holds** (ADR-0022): the viewer shows the navigator's inputs; simulator truth
  appears only where the page already shows it (the Observatory's truth layers), never in a feed
  the navigator reads.

What this changes: the Workshop's viewer is built as the shared component, not as Workshop-only
pages, and the run format gains the image, calibration and annotation channels additively
(ADR-0034 decision 3).

**R15. Recordings from the makers' tools can be imported.** *Not taken now: the operator chose to
wait for the Workshop's live mode (question 4).* *Would have confirmed and extended* RFC-0042
section 3.5 ("a wall recording … imports later as a `baseline` session").
Seen: the RealSense viewer records `.bag`; depthai has a record and replay API
(`enableHolisticRecord`, `enableHolisticReplay`). The wall test will be recorded with these before
the Workshop exists. An importer reads a `.bag` (and a depthai recording) with the unit label, the
tape distances and the frames kept per distance, into a session of format 2.

## Out of scope, noted

- **Benching on-device detection.** Viewing it is in (R17, the operator, 2026-12-15). Measuring a
  detector's accuracy is not testing a sensor (PRD-007's goals) and sits closer to the semantic map
  (ADR-0019, RFC-0016). See question 3.
- **Room scans and Gaussian splats** (RTAB-Map, Brush): a map, not a sensor test; ADR-0035's prior
  map from a file.

## Open questions for the operator

1. **Where does live mode run?** (R13, R16) (a) Cameras are plugged into the machine that runs
   the Workshop (the X3, Linux: udev rules, no `sudo`, librealsense and depthai already
   installed), and the viewer (R16) is opened in a browser on any machine, the Mac included; (b) a
   reader process on the desk machine streams to the Workshop over the tailnet. (a) is simpler and
   matches RFC-0042; (b) is a new seam. With R16 the screen is no longer a reason for (b).
   **The operator, 2026-12-15: "on the X3, but maybe also on the Mac".** Read as: the X3 first;
   the camera reader is its own process with its own small interface from the start, so a reader
   on the Mac later is the same program on another machine, not a redesign. Whether the Mac gets
   one stays open.
2. **An outside calibration change** (R4). **Decided, the operator 2026-12-15: mark the unit
   stale**; live sessions are not refused.
3. **On-device detection.** In the viewer (R17), and **benched too: decided, the operator
   2026-12-15**. A sensor kind `detections`, with its own benches against a known scene.
4. **Recordings** (R15). **Decided, the operator 2026-12-15: wait** for the Workshop's live mode;
   the wall test is recorded there. The importer is not needed now.

**The rule behind them (the operator, 2026-12-15):** "the idea is that I can do all in the
Workshop for daily work, and research I can do in those two apps." The Workshop covers the daily
work with a sensor (view, adjust, record, bench, propose); the makers' tools stay for research and
are not copied feature by feature. What they change on a device (a recalibration, a firmware
update) the Workshop finds at the next session and marks stale (R3, R4).

## ADR-0042 reviews

[ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) (one sensor viewer, R18) was reviewed three times
before it was accepted, 2026-12-15 and 16:

1. **An advisor (Fable)** against the cited ADRs and contracts: three blockers (who writes a
   robot's sensor frames into its run, against ADR-0022 decision 3; a navigator-facing seam with no
   transport, contract, starter or boundary rows; settings that could bypass the profile, and a
   wrong lease condition) and eight should-fixes (TLS from an HTTPS page, the protobuf encoding and
   its browser decoder, a false precedent for addresses, RFC-0042 contradicting the ADR in four
   places, `explore` sessions outside RFC-0042's session rules, the reader's scope, ADR-0005's
   reversed alternative, ADR-0041's naming).
2. **A second advisor (Fable)** verifying each finding: the three blockers confirmed; six
   citations corrected; the first fix for who writes ("the navigator records what it consumed")
   refused, since it puts about 24 MB/s through the navigator and records nothing when the navigator
   consumes only detections; the reader asks the gate, not Mission Control, since test runs and
   courses have no Mission Control; the navigator's face is the existing seam 7.
3. **The robotics lab session** from the core path: the runner's merge is new code (`TruthCopy`
   follows one source at a time), with wall-clock log time, goal-boundary cuts and id remapping;
   land the ADR-0022 amendment after Gate C; the reader in the host service's adoption files, no
   simulator lock for a real robot, no default port; a recording policy for goal runs; decide the
   channel naming rule now, migrate the duck later.

The operator accepted the three resulting decisions (ADR-0042 decisions 8 and 9), 2026-12-16.

## Not covered

- Everything here comes from one evening with two viewers on one Mac, read from screenshots and
  command output: the drops were watched, not counted over a timed window; the OAK's rate and drops
  were not seen at all.
- Whether the OAK-D Lite has an IMU (RFC-0043 lists one in `provides`; the calibration file has an
  `imuExtrinsics` entry): not read from the device.
- The viewers' other features (RealSense's measure tool, advanced-mode JSON contents, OAK Viewer's
  Advanced pipeline) were not opened.
- The X3's install was checked without a camera plugged in.

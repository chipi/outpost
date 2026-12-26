# PRD-007: the Workshop, every sensor we own, on a bench, in each simulator and live

**Status:** Accepted, 2026-12-09, and built in part (see "Built"). FR12 (added 2026-12-25) is
Proposed: W1a (`2f7a1b5a`), W1b (`62954282`) and W1c (`3a817b96`) are built and on
`main`; W1d is not built. FR12's
server side is in [RFC-0055](../rfc/RFC-0055-the-workshops-model-tools.md) (W1a and W1b; accepted by
the operator 2026-12-26) and [RFC-0056](../rfc/RFC-0056-the-workshops-dataset-and-score.md) (W1c and
W1d; accepted by the operator 2026-12-26). The revision history is in "Changes" at the end.

- **Authors**: drafted by an agent for Marko Dragoljevic
- **Surfaces**: the Workshop (new; [RFC-0042](../rfc/RFC-0042-the-workshop.md) section 3.1 places it
  under [ADR-0038](../adr/ADR-0038-apps-on-one-platform.md)), Mission Control (leases, the Body
  inspector later), the Observatory (bench cases, sessions as runs)
- **Related RFCs**: [RFC-0042](../rfc/RFC-0042-the-workshop.md) (the app, its seams, its phases),
  [RFC-0043](../rfc/RFC-0043-sensor-profiles-and-units.md) (sensor profiles, units, schemas),
  [RFC-0039](../rfc/RFC-0039-lego-sensor-kits.md) (the sensor kits the benches serve),
  [RFC-0033](../rfc/RFC-0033-seams-and-standards.md) (the seam register),
  [RFC-0038](../rfc/RFC-0038-navigator-for-any-robot.md) (`range1d@1`, the navigator's use of a
  range sensor)
- **Mockup**: <https://claude.ai/artifact/GaQCaduKNDyq88t3TSakJg> (twelve boards: inventory,
  sensors, a sensor page, adding a sensor, kinds, benches for the ultrasonic, the depth cameras and
  the lidar, live compare, sessions, profiles, writing an adapter)

## Summary

The lab has sixteen sensors on hand or on order, from a 2006 LEGO ultrasonic to two depth cameras
and a lidar, and each robot's navigator trusts what its profile says about them. Those numbers are
mostly assumed: the EV3 ultrasonic's profile says 2.55 m where LEGO says 250 cm, the NXT's cone of
30° has no source, and MuJoCo's rangefinders are exact where the real sensor is not. There is no
place to look a sensor up, put it in front of a known target in a simulator and in the room, see
where the two disagree, and change the numbers with the evidence attached. The Workshop is that
place.

## Background & Context

- **The operator's brief** (2026-12-09): "inventory of all sensors... see how that particular
  sensor works in the context of a particular sim... calibrate sensor in a real life... live
  mode... expand observatory with more lines per sensor... close the loop". On hand: the OAK-D
  Lite, the D435f, an iPhone 15 Pro, every NXT and EV3 sensor; on order: the duck's 8x8 ToF, a
  BNO085 IMU, an RPLIDAR C1. "I want from start to make it supportable for all of those."
- **Where sensor numbers live today.** A robot profile's `sensors` block holds kind, port, range,
  cone, mount and the navigator's reflex numbers together (`libs/runfile/src/runfile/profile.py`,
  `SENSOR_KINDS`). Two robots with the same sensor repeat its facts; a fact carries no source; a
  physical unit has no identity.
- **What a wrong number costs.** Acceptance gap N7 (fixed in `cb702ae`): cone-edge echoes were
  remembered on the beam's axis, and 11 of 29 points fell in a door gap; the fix needed the cone's
  width, which for the NXT is assumed. The navigator is only as good as these numbers.
- **The simulators.** MuJoCo runs today; its sensor `noise` attribute "does not affect the
  simulation" (MuJoCo's modelling guide), so a simulated ultrasonic or lidar is perfect unless an
  adapter adds the real sensor's faults. Gazebo comes with MVP 2.
- **Who owns what**
([architecture](../architecture.md#who-owns-what-and-where-each-part-shows-itself)):
  Mission Control operates robots, the navigator navigates, the Observatory shows what happened, the
  Workshop owns sensors. It never drives a robot.

## Goals

1. Every sensor we own or order is listed, with its maker's facts, each linked to where it was read.
2. Any sensor can be put on a bench: a known scene, a known target, a procedure, in MuJoCo first and
   live, and the two compared with written gap rules.
3. The numbers a robot uses ("our settings") come from bench sessions, are proposed with the
   session as evidence, and are reviewed like code.
4. A sensor's profile is one file per model, a unit's record one entry per physical sensor, and a
   robot profile refers to both; standards (ROS messages, REPs, JSON Schema) decide field names and
   units.
5. Writing a simulator adapter for a new sensor is a guided job with a test that says when it is
   done, which Claude can be handed.
6. The daily work with a sensor is done in the Workshop: see a unit live, adjust it and learn what
   each setting does, record what was seen, bench it, propose. The makers' own tools stay for
   research (the operator, 2026-12-15: "I can do all in the Workshop for daily work, and research
   I can do in those two apps").
7. A camera is seen the same way on the desk, on a running robot, in a recorded run and on its own:
   one viewer, shared by the Workshop, Mission Control, the Observatory and a standalone page
   ([ADR-0042](../adr/ADR-0042-one-sensor-viewer.md)).

## Non-Goals

- Driving a robot, holding STOP, or planning anything: Mission Control's and the navigator's.
- Replacing the Observatory's run views: a session is a run, and the Observatory shows it.
- Factory calibration (intrinsics from a checkerboard): later, it needs OpenCV, a new dependency.
- Firmware updates. Drivers beyond the repository's own and the generic ones
  ([RFC-0046](../rfc/RFC-0046-bring-your-own-sensor.md): `uvc`, `foxglove`, the ROS 2 bridge): a
  driver for a sensor the lab does not own is its owner's, brought as a separate program.
- The navigator's own bench (testing a navigator version against scenes): a separate PRD, after
  this one and before MVP 2 (the operator, 2026-12-09).
- Gazebo before MVP 2.
- Copying the makers' viewers feature by feature (`realsense-viewer`, OAK Viewer): they stay the
  research tools. What they change on a device (a recalibration, a firmware update) the Workshop
  finds at the next session and marks the unit stale.
- Importing the makers' recordings (`.bag`, depthai's): the first recordings are made in the
  Workshop's live mode (the operator, 2026-12-15).

## Personas

- **The operator** owns the sensors, mounts them, runs live sessions, and accepts or rejects
  proposals.
- **An agent** (Claude) drafts a new sensor page from the maker's documents, writes and fixes
  simulator adapters against conformance checks, runs simulator sessions, and writes proposals.
- **The navigator** (a reader, not a person): consumes the resolved numbers through the robot
  profile.

## User Stories

1. As the operator, I search the inventory for "lidar" and see each unit, its maker, where it is,
   since when, and its last session.
2. As the operator, I open a unit and go to its sensor's page: the maker's documents, the facts
   with sources, pictures from several sides with measurements, which simulators model it, our
   settings.
3. As the operator, I add a unit of a known model: label, serial, where, when; it goes in the
   Workshop's units file, and nothing changes in the repository.
4. As the operator, I add a new model: an agent drafts its page from the maker's documents, each
   fact with a quote and a link; I keep or drop each; it is proposed to the repository.
5. As the operator, I run the ultrasonic's "wall at distances" bench in MuJoCo, then live with the
   same unit, and see per step where live leaves the simulator's tolerance.
6. As the operator, I accept a proposal that sets the EV3 ultrasonic's cone from three sessions;
   the change edits the sensor page and every robot profile that names the sensor, in one pull
   request.
7. As an agent, I scaffold the RPLIDAR C1's MuJoCo adapter, run its conformance checks, and fix the
   failing ones.
8. As the operator, I see in the Observatory a moment where the robot misjudged a wall, and send it
   to the Workshop as a bench case.
9. Later: in Mission Control's Body inspector, a part shows its sensor's facts and its unit's
   calibration (D7's follow-up).

## Functional Requirements

### FR0: The onboarding stages, on the sensor page

Every sensor goes through eight stages ([Onboarding a sensor](../wip/SENSOR-ONBOARDING.md)):
listed, modelled, sensitivity, live baseline, fitted, confirmed, settings, in use. The order is a
loop, not "simulator first": a simulator's sensors are exact, so the real error comes from live
sessions, is fitted into the adapter, and a held-out live session confirms the fit. Stages 2, 3, 5
and 6 are per simulator; stages 4 and 6 also per unit. The sensor page leads with the stages: each
one done, next, blocked (with what it waits for) or stale (an earlier stage changed), its evidence,
and the next action as a button. The catalog shows each sensor's furthest stage.

### FR1: Inventory of units

A list of every physical unit: label, sensor model (linked to its page), maker, kind, where it is
(a robot and port, a shelf, on order), since when, last session, status (traffic light: green ok,
yellow not sure or no data, red not working). Search, facets (kind, maker, where, live), sortable
columns, paging. A details panel: serial, purchase and mount dates, history,
its calibration, its sessions. No simulator column: that is the sensor page's.

### FR2: Sensor pages and the catalog

One page per model, shared by its units, listed under "Sensors" with the same list behaviour as
FR1. A page holds: official documents (datasheets, guides, developer kits, SDKs, product pages);
facts, each with a value, a unit, a source link and a quote; pictures (small in lists, large from
several axes with measurements, to help mount it); the simulators that model it and how well;
the live driver; our settings with their evidence.

### FR3: Adding a sensor

A known model: a unit record, in the Workshop's units file (per machine, under the state folder,
pointed to by the installation file). A new model: its page first, drafted by an
agent from the maker's documents, every fact with a quote and a link, kept or dropped one by one,
then proposed to the repository and reviewed like code.

### FR4: Benches

A bench is a file (the scene, the procedure, the truth source, the gap rules, the score),
independent of the UI. Each kind has standard tests ([RFC-0042](../rfc/RFC-0042-the-workshop.md)
section 3.5: range error, cone width, dark and glossy, frame and direction, rate, close range and so
on). A bench runs in MuJoCo, later Gazebo, and live, with the same scene and procedure; in a
simulator the sensor sits on a stand, so no robot is needed. Each session writes a report with
renders of the bench scene (the sensor, its beam, frustum or rays, the targets, the hits).

- **Truth:** every bench names its truth source and its error (a tape ±2 mm, the iPhone, a marker,
  a Mission Control calibration, the simulator); a gap rule tighter than its truth is refused.
- **Score:** every bench defines one number from its gap rules, so a sweep ranks settings.
- **Motion:** a bench that needs the robot to move (a gyro turned 90°) is run by Mission Control as
  a calibration under a lease; the Workshop asks for it and reads the session (the operator,
  2026-12-09).

### FR5: Live mode and live compare

Live mode reads a unit on a robot, the robot still (a bench that moves it is Mission Control's
calibration), and a unit on the desk through its maker's SDK. Every live session on a robot takes
the lease (`POST /robots/{id}/lock`) and never calls drive; a desk unit takes none. LEGO sensors
are read on the connector's path; its `robot.state` read takes no lease
(`outpost_connect.connector`),
so a live session reads while Mission Control holds the lease. The session first measures the
read rate of its path and stops if the bench needs more; the kind's `rate` test measures the
path, not a LEGO sensor's own rate
(through Mission Control `status.sensors` arrives at 2 Hz, at most 10; the connector polls the gate
at 20). Live compare shows,
step by step, the simulator's value, the live value and the ground truth, and flags each step
outside the gap rules. Cameras first (they need depthai and pyrealsense2: new dependencies, the
operator's approval first).

A live camera session also records and checks what the first day showed matters
([evidence](../wip/WORKSHOP-FROM-THE-VIEWERS.md)): the **link** (USB 2 or 3, the port path, a hub:
two of the operator's USB-C cables gave USB 2, where the D435f offered depth only up to 640x480 at
15 fps, seen once on one cable), and a bench whose modes the link cannot carry is blocked with
the reason; **drops** per
stream from the frame sequence numbers, against a limit the bench states (depth and colour
together through a hub dropped frames, depth alone did not); and only **the streams the bench
names** are started. Cameras are plugged into the machine that runs the Workshop (the X3 first;
the sensor reader is its own process, so a reader on the Mac later is the same program; the
operator, 2026-12-15).

### FR6: Sessions

Every bench run is a session, recorded as a run (the run format, extended): which units (one, or
several in a comparison), which bench, which simulator or live, which settings, the result per
step. A live session starts by confirming the unit: from its serial where the device reports one,
by the operator where it has none (LEGO sensors). Image and depth streams keep their statistics
per step and only a few raw frames. A sessions list with the FR1 list behaviour; each session
opens in the Observatory.

A live session also keeps: the SDK and firmware versions; **the device's active calibration, by
its hash** (the OAK-D Lite keeps several calibrations and the maker's viewer rewrote it on its own,
2026-12-15); the full driver settings in the maker's own format (a RealSense preset file, a
depthai pipeline's JSON), post-processing included; and the driver's errors and warnings with
their times. A calibration or firmware that differs from the unit record marks the unit's live
stages stale (the operator, 2026-12-15: stale, not refused). The unit record keeps the factory
calibration read at first confirmation.

### FR7: Our settings and proposals

Settings are of three kinds, each checked its own way: the **navigator's** numbers (range, cone,
MinZ) by the navigator's A/B run with the old and the new profile; the **simulator's** terms
(noise, dropouts) by a held-out live session; the **driver's** settings (presets, thresholds, laser
power) by the live bench score. From one or more sessions, the Workshop proposes a change to a
sensor page's settings or a unit's calibration, with the sessions as evidence. The app writes a
proposal file (the diff plus the evidence) in its state folder; an agent or the operator opens the
pull request by the usual path, and the app has no git write or push rights. The operator accepts
or rejects. An accepted sensor-page change lands as one pull request that edits the page and every
robot profile naming the sensor; an accepted unit calibration is applied as a profile version on
that machine through Mission Control.

### FR8: Writing an adapter

For each kind, a conformance test from its contract (the ROS message's shape, units, frames,
REP-117's special values, rates). The Workshop writes a scaffold from the sensor page (the MJCF and
the adapter code), runs the checks, replays a recording of a real unit against it, fits noise and
dropout terms from sessions, and can hand the failing checks to Claude.

### FR9: Bench cases from the Observatory

A moment of a run (pose, target, window of streams) is sent to the Workshop as a bench case, and a
session can be run against it.

### FR10: The viewer

A page per unit to see it live with no bench, change it and learn from it (the operator,
2026-12-15: "so I can see it live, adjust the camera and learn about it"):

- the header: the device's identity, link, SDK, firmware and active calibration;
- the streams the device offers, each on or off, with resolution, rate and format; depth
  colourised with a range control, the point cloud with colour, infrared and colour images, the
  depth and colour fields of view;
- the driver settings and post-processing changed live, saved as a named preset;
- rate and drops per stream, and the driver's log;
- learning: each control says what it does, with its source (the sensor page, the maker's
  documents); live numbers (fill rate, depth and its spread at a point or region, drops) update as
  a setting changes; a before and after, a held frame beside the live one with the numbers'
  difference; a typed note;
- **Record** (a session with the role `explore`, never counted towards a stage, opened in the
  Observatory) and **Snapshot**;
- **Detection**, for a unit whose device runs a model (the OAK-D Lite, not the D435f): the model
  named by its checksum, never by a path or "the newest"; boxes, labels and confidences over the
  colour image, a confidence threshold, each box's distance where depth is aligned; recorded with
  the frames.

**One viewer, four places** ([ADR-0042](../adr/ADR-0042-one-sensor-viewer.md)). The viewer is a
component of the shared web library, beside the 3D stage, and draws messages in the run format's
shapes (Foxglove schemas). Each page connects it to a source: the Workshop's to the desk's sensor
reader, with settings changes; Mission Control's to a running robot's sensor reader, directly, and
changes nothing during a mission; the Observatory's to a recorded run at the playhead, with no
commands; a standalone page to a reader with no app running, and it does not record. A Workshop
recording and a robot's run replay the same way, at the frame rate their recording policy kept
(ADR-0042 decision 9).

### FR11: Detection benches

On-device detection is benched like any sensor (the operator, 2026-12-15): a kind `detections`,
its benches against a known scene (objects of known classes at known poses; the truth a tape or a
marker), its numbers how often a box is right and wrong per class and distance, and the score
ranking a model or a threshold. A detection setting (the model's checksum, the threshold) is a
`driver` setting, proposed with its sessions like any other.

### FR12: A model run on a unit's frames (amendment of 2026-12-25, Proposed)

**What it is for, and for whom.** The operator wants to see what a vision model finds in the lab's
own frames, from a unit he owns, with the model's answer drawn over the frame, labelled with its
source and model, and every call recorded. It serves the arm plan's first experiment (a point or a
box for a named object) and, through the same route, any later vision model. The surface is the
unit page's live view toolbar; the gateway behind it is not a surface
([RFC-0052](../rfc/RFC-0052-the-model-gateway.md)).

**Journeys: decided by the operator, 2026-12-25.** AI inside the Workshop: W1 is the first use
case, W2 comes next and W3 later. Each is checked below against `apps/workshop` and its
`CONTRACT.md`, read 2026-12-25. Since then W1a, W1b and W1c are built and on `main`; W1d and
the rest are not built.

- **W1 (first), in four tools: W1a to W1d. Ask a model about a unit's frame** (vision: detect and
  point). Decided by the operator on 2026-12-25 after two rounds of
  [a mockup](https://claude.ai/artifact/XyPeksa4Aga5J26b7NCsnZ) (version 2): "approved, with every
  recommendation". It replaces the single tool this section first described. W1a, W1b and W1c
  are built and on `main` (`2f7a1b5a`, `62954282`, `3a817b96`). W1d is designed and not built.
  - **Fully optional.** A Workshop machine with no `gateway` block in its installation file, or a
    key file that fails its mode check, has no model feature: no button, not even a disabled one,
    and no route answers (RFC-0055 section 1). A configured one has a single "Ask a model" button
    in the live view's toolbar. It opens a drawer, closed by default, and the choice is remembered
    per viewer. On a desktop the drawer is docked to the right of the live view; at 1,099 px and
    below it is a full-screen panel. The live view and the camera's boxes are never changed.
  - **The tools work on a held copy of one real frame,** not on the moving live view. Real frames
    only for now: a recorded or simulated frame on a unit page waits for a source the page does not
    have. The drawer's four tabs share the held frame, the question box, the model choice, the key's
    spend and the people tick. The spend line reads as the last reply reported it, with its time:
    "Key spend: $0.41 of $5.00 used, as LiteLLM last reported it", and "not known yet" before the first
    call. The mockup's "last 30 days" is dropped, because the reply headers give no window. As built,
    W1a shows no time.
  - **W1a, Compare.** The model's boxes or points beside the camera's own: matched (IoU 0.5 or more
    for boxes; a point inside a camera box for points), only the camera, only the model. A box with
    no `confidence` is drawn and labelled "none given", never as 0. On a unit with no detector of
    its own (the D435f) the camera layer does not exist and the page says so. The model layer is
    dashed, in the `--data-seen` colour.
  - **W1b, Find in 3D.** The model's point, the depth under it (the median of the valid pixels in
    the 5 x 5 patch around it), the position in metres in the camera's frame (x right, y down, z
    forward) and the distance, each row marked model, device or derived, beside the OAK's own
    spatial position for the matching box. A hole in the depth is a state with a sentence, not an
    invented number. The server does the depth read and the projection from the camera's own
    calibration (its intrinsics, which its reader publishes), not from a robot profile (ADR-0005;
    FR12.1). RFC-0055 section 4.
  - **W1c, Label.** The model's boxes arrive as proposals. A person accepts, edits, drags an edge,
    rejects, or draws a box by hand. Only accepted boxes are saved as a labelled frame, each with
    its provenance (the proposing model and the call, edited or not, or "drawn by hand", and who
    confirmed, when). **A rejected box is kept as a recorded negative**: the model proposed it and a
    person said no, which scores a detector later. The tab shows the dataset's counts (frames, boxes,
    labels) and an Export. RFC-0056. **Built (2026-12-26, W1c):** the tab, the routes, the draft,
    freeze and the COCO and YOLO exports, with the people tick sent again on every save. Offered only
    where the Workshop's installation names a writable `data` folder (the deployed container mounts
    none yet, so it has no Label); no held-out set can be made. Not run on a real camera.
  - **W1d, Score.** One table, a row per detector (the OAK's chip, each cloud model, a local
    detector for the D435f): recall and precision at IoU 0.5, centre error, median latency, cost
    per frame, where it runs and which loop it could serve. The D435f's "local detector" row reads
    "not built". "Run the score" shows the number of calls and the cost before it runs, and a score
    run shares the vision key and its $5 cap with Ask, so a batch counts against the same budget (the
    operator, 2026-12-26, replacing the separate cap decided 2026-12-25). Until real figures exist
    the page says the table's figures are examples.
  - **Also decided, from round 1:** "Ask live again" on a replayed answer (a replay would otherwise
    be the only outcome of asking twice); a replay shows the original call's latency, cost and
    tokens, labelled as the original's; the model aliases `robot-er2` and `robot-vlm` (LiteLLM's
    names, not the `er2` of RFC-0052's examples); several labels in the question separated by
    commas, "all objects" alone; and a calls drawer listing every call on the held frame, failed
    ones too, each opening its call record.
  - Where the unit has an on-device detector (the OAK; the detections view serves an OAK unit
    only, `/units/{label}/detections-view`), the model's boxes sit beside the device's. That is new:
    the view today takes the camera's boxes (its POST takes up to 200, `{label, confidence,
    distance_m, x0..y1}`, and "computes only and keeps nothing").
  - Asking again for the same frame is answered from the cache, labelled "replayed", with no call.
  - A call that fails shows which of the seven reasons in a sentence and no overlay, never an old
    answer as the new one.
  - Success: the use 4 threshold below. Q11 allows real frames, on the paid tier. The people
    rule (the operator's, 2026-12-25): before a recorded or real frame is sent, the page asks the
    operator to confirm "no people in this frame"; without it the frame is not sent. The same
    confirmation covers a frame saved by Label.
  - **Chosen in the W1a code, accepted by the operator 2026-12-26:** nine choices, each with its
    effect, in [RFC-0055](../rfc/RFC-0055-the-workshops-model-tools.md) section 7. In short: the
    settings are a `gateway` block in the installation file; the page uploads the frame and the
    camera's boxes; the model routes answer a direct request only, never one through the
    Observatory's mount; a fake reader's frame is refused unless the installation allows test
    frames; calls are JSON lines; a picture may be 2048 px on its longest side; agreement is a
    greedy IoU 0.5 match; a replay comes from the earliest live answer; the spend is the last
    reply's.
  - **Where labelled frames are kept (accepted by the operator, 2026-12-26).** In the Workshop machine's
    data folder, in `datasets/` and a separate `heldout/`, as RFC-0054 (proposed) names them: a
    dataset is a name, a revision and a sha256, and the held-out set is its own frozen artefact. The
    frames are pictures of a real room and stay on that machine. RFC-0056 section 1 gives the
    format.
  - **Open, checked in the code on 2026-12-25 (the answers are not decisions).**
    - Does the OAK's detection message carry x, y, z? No: the camera has them and the driver drops
      them. `oak_device.py` reads `spatialCoordinates.z` only and publishes `Box.distance_m`
      (metres, or none); the page's boxes are `{label, confidence, x0..y1, distance_m}`. A
      position in the OAK's own frame needs the driver to keep x and y: a change to `libs/sensor`,
      not to the Workshop. Until then the "device" row of Find in 3D is a distance only.
    - Is the depth aligned to the colour camera? The OAK driver asks for it
      (`setDepthAlign(CAM_A)`, `ALIGN_TO`) and the code marks it `CHECK`: not run on a device. The
      sizes differ: depth 640 x 400, colour 640 x 480 (`DEPTH_SIZE`, `COLOR_SIZE`), so a colour
      pixel is not the same index in depth, and whether the aligned depth covers the colour view
      is unverified. The D435f's alignment was not read.
- **W2 (next). Identify a part from a photo** (vision: describe). The operator gives a photo of a
  sensor or a LEGO part; the model proposes what it is and the matching sensor page or profile
  entry. It is a suggestion the operator confirms; nothing is written without that. It bears on an
  open item: the handover of 2026-12-24 lists LEGO parts that the profiles do not name (the
  infrared sensor of `ev3-track3r`; `nxt-touch`, `ev3-col` and `ev3-touch`, which have pages and
  no profile). The Workshop has no photo-upload route
  today (none is in `CONTRACT.md` or `server.py`), so W2 needs a new route and a place the photo
  is kept.
- **W3 (later). Explain this pixel or this reading** (language). Beside a depth, scan or ToF view, a
  plain-words explanation of a value, tied to its lesson. It waits for the language segment's own
  RFC (RFC-0052 section 8) and is listed only as later.

**Rules for all three.**

- The Workshop's server calls the gateway; the page computes nothing (ADR-0005; `CONTRACT.md`
  says "A page draws it and computes nothing").
- A model answer carries a new provenance label, **model**, beside the contract's `nominal`,
  `constant`, `assumed` and `derived` and the pages' `source`, `calibrated`, `measured` and
  `not measured`. The label is new: it changes `CONTRACT.md`'s label list and
  `libs/web/provenance.js`. A model answer is never drawn as measured.
- A model answer never feeds a measured fact or a profile value without the operator's
  confirmation (AGENTS.md rule 1: a profile value comes through a proposal he accepts, PRD-007
  open question 3).
- STOP and robots are not involved: the Workshop's call is on one frame, and no robot acts on it.

**Requirements.**

- **FR12.1** [Proposed] The browser never calls a provider, holds no key and computes nothing: the
  Workshop's server calls `libs/modelgate`; the key's file path is `gateway.key_file` in the installation
  file, not an environment variable, and the key is read only when it calls. This amends RFC-0052
  section 3 for the Workshop (RFC-0055 section 8). Score runs use the same key, so "one key per segment"
  holds (RFC-0056 section 4).
- **FR12.2** [Proposed] An overlay names its source, the model's alias, the segment and whether it
  is live or replayed. A box with no `confidence` is drawn (the model gives none); the detections
  view's contract takes a box with none, or the comparison lives beside it.
- **FR12.3** [Proposed] Every call is recorded, the failed ones too, as a call record (RFC-0052
  section 2) in a line of `<state>/calls/calls.jsonl` (RFC-0055 section 5).
- **FR12.4** [Proposed] Cloud egress follows the operator's answer to Q11 of the arm plan
  (2026-12-25, recorded in its "Decided" section): simulator frames on either tier; recorded real
  frames and run text on Google's paid tier only. A frame with a person in it is not sent: the
  operator's rule of 2026-12-25 (RFC-0052 section 10).

**How we know it works.** This runs through B2's command (the arm plan's first experiment), not
through the drawer. The drawer works on a real unit's frames and refuses a fake reader's unless the
installation sets `gateway.allow_test_frames` (then it marks them simulated), and no MuJoCo-render
unit exists on a unit page. The arm plan's use 4 and its threshold: on T1 (MuJoCo renders with cubes
at known poses, projected to pixels), over 200 frames, ER 2's point-in-box rate is at least
Qwen3-VL's, the cost per frame is stated and is at most $0.01, and a replay of the recorded calls
makes no call (a test with the network blocked). These thresholds are the plan's recommendations;
the operator owns them.

**Non-goals.**

- No model in a unit's live stream: frames are recorded or rendered, and the call is on one frame.
- No key, and no provider call, in the browser.
- No navigator or robot acts on the Workshop's answer. A model's answer is shown, and a model is
  the simulator's (ADR-0028 decision 6).
- No language (text) model here: RFC-0052 defers that segment.
- No benching of the model's answers as a sensor kind in the run store. W1d's Score is the
  Workshop's own table; a `detections` bench with a `labels` truth source would be an amendment of
  RFC-0042 (RFC-0054 (proposed) proposes it), and RFC-0056 section 3 says how the two relate.

## Success Criteria

- Every sensor the operator owns or has ordered has a sensor page with at least its range (or its
  equivalent) and its interface sourced. The catalog is open: sensors are added and removed as they
  come (the operator, 2026-12-16: "the ones I have are just the ones I have"), and a person who is
  not us can bring a sensor of a supported kind without a rebuild
  ([RFC-0046](../rfc/RFC-0046-bring-your-own-sensor.md)). On 2026-12-09 that was sixteen: nxt-us,
  nxt-light, nxt-sound, nxt-touch, nxt-col, ev3-us, ev3-gyro, ev3-col, ev3-touch, ev3-ir, oak,
  d435, iphone, tof, imu, lidar.
- The EV3 ultrasonic's range and the NXT ultrasonic's cone are set from bench sessions, not
  assumed, and the robot profiles carry them (written when the proposal is accepted).
- The RPLIDAR C1's MuJoCo adapter passes its kind's conformance checks.
- For each depth camera, a report with a per-step verdict exists: one live session against its
  MuJoCo bench, each step marked inside or outside the written gap rules. Closing the gaps it
  names is the stage-6 criterion below. It depends on the approval of depthai and pyrealsense2.
- A bench file, a session and its report can be read without the Workshop running.
- The NXT ultrasonic, the EV3 gyro, the OAK-D Lite and the D435f each reach stage 6 (confirmed) in
  MuJoCo, and the sensor page shows every stage's evidence. The pass rule is data in the bench
  file, `fit: {min_sessions: 3, held_out: 1}` plus a spread rule (the held-out score no worse than
  the worst fit session's by more than a stated fraction), provisional
  ([RFC-0042](../rfc/RFC-0042-the-workshop.md) Q6). The cameras depend on the depthai and
  pyrealsense2 approval; the EV3
  gyro depends on W2c (a calibration the LEGO navigator does not have today, RFC-0042 section 4).
- The iPhone has its own tape bench before it is a truth source with an error. A truth unit must
  itself be at stage 6, or be an external instrument: the D435f is not the gyro's truth until it
  is confirmed.

## Open questions for the operator

1. **The third app.** Decided by the operator 2026-12-09: ADR-0025 is superseded by
   [ADR-0038](../adr/ADR-0038-apps-on-one-platform.md): an app is added by the kind of state it
   owns, and the Workshop owns units and sensor-page proposals (RFC-0042 section 3.1).
2. **Where a unit's record lives.** Decided by the operator 2026-12-09, on the advisor's
   recommendation: per machine, in a Workshop-owned file under the state folder that the
   installation file points to (`"units": "<path>"`); not in the repository.
3. **Who writes an accepted unit calibration.** Decided 2026-12-09: the Workshop owns the unit
   record (value and evidence) and proposes; Mission Control writes the accepted value as a
   profile version on that machine. A bench that needs motion is Mission Control's calibration
   (the operator, 2026-12-09).
4. **Where live mode runs.** Decided 2026-12-15: the cameras are plugged into the machine that runs
   the Workshop, the X3 first; the sensor reader is its own process so a reader on the Mac later
   is the same program. Whether the Mac gets one stays open.
5. **A device calibration changed outside the lab.** Decided 2026-12-15: the unit is marked stale;
   live sessions are not refused.
6. **Detection.** Decided 2026-12-15: in the viewer (FR10) and benched (FR11).
7. **The makers' recordings.** Decided 2026-12-15: not imported; the wall test waits for the
   Workshop's live mode.

## Not covered

- Rigs of several sensors (extrinsics between them), time synchronisation and latency measurement,
  hardware discovery (finding a plugged sensor): listed in the plan's "Open", not designed.
- Checkerboard calibration, sensor pictures from makers' STEP files (a converter is a new
  dependency), the Gazebo column's details.
- How the navigator's bench shares code with this one.
- Not checked (FR12, W2): the state, since 2026-12-24, of the handover's item on LEGO parts that
  the profiles do not name.
- Costs: no paid API or GPU is needed; live mode needs the robot leased, which blocks missions on
it.
  FR12 (2026-12-25) needs a paid API call per frame, under a $5 cap per key that the operator mints
  (RFC-0052 section 5).

## Related Documents

- [RFC-0055](../rfc/RFC-0055-the-workshops-model-tools.md): the Workshop's model tools, the server
  side of W1a and W1b
- [RFC-0056](../rfc/RFC-0056-the-workshops-dataset-and-score.md): the dataset and Score, the server
  side of W1c and W1d
- [RFC-0052](../rfc/RFC-0052-the-model-gateway.md) and
  [ADR-0044](../adr/ADR-0044-one-model-gateway-segmented-by-capability.md): the gateway behind FR12
- [The Workshop plan](../wip/WORKSHOP-PLAN.md)
- [Requirements from the cameras' first day](../wip/WORKSHOP-FROM-THE-VIEWERS.md), with
  [the cameras' notes](../wip/lego-v1/CAMERAS.md)
- [Onboarding a sensor: the stages and the fourteen gaps](../wip/SENSOR-ONBOARDING.md)
- [The profile's sensor kinds against ROS](../wip/SENSORS-VS-ROS.md)
- [The architecture: who owns
what](../architecture.md#who-owns-what-and-where-each-part-shows-itself)

## Built

As of 2026-12-16, in part. **Nothing has run on a real camera**, and Lichtblick was never opened
against the reader or a recording.

- **Built:** FR1 to FR3 (the Inventory, Sensors by kind, two sensor pages, adding a unit by
  discovery; no agent drafts a page); FR10, the viewer, for the OAK-D Lite and the D435f, tested on
  a fake device (`libs/sensor`, `libs/web/viewer`, `apps/workshop`; V1 to V4, V5a, V6, V7 of
  [the build plan](../wip/WORKSHOP-BUILD-PLAN.md), with the review's fixes).
- **Not built:** benches and sessions (FR4 to FR9 and FR11), proposals, fitting, the simulator
  adapters.
- **Not built in FR10:** the driver's log, and the depth and colour fields of view drawn; infrared
  images and the channels `/infra1`, `/infra2`, `/points`, `/scan` and `/video`, and a point cloud
  coloured by the colour image (it is coloured by depth); named presets (a preset is a file named by
  the sha256 of its settings, with a note); Record as a session in the run store, opened in the
  Observatory (V5b: a recording is an MCAP file in the reader's recordings folder); the
  Workshop's mount (`runfile`'s installation holds the Workshop's keys, `units`, `readers`,
  `catalog` and `catalogs`, since 2026-12-21; its `recordings` key is gone, RFC-0042's
  amendment of 2026-12-22), the SQLite
  index and the Workshop's MCP server; the viewer in Mission Control and in the Observatory.
- **FR12 (2026-12-25):** `libs/modelgate` is on `main`; the Workshop on `main` does not use it. W1a
  is built and not merged (see Status); W1b to W1d are not built.

## Changes

- **2026-12-26:** the operator accepted RFC-0056: labelled frames live in the Workshop machine's data
  folder, and Label (W1c) is built before Score (W1d).
- **2026-12-26:** the operator accepted RFC-0055, with all nine of its W1a choices as written, and
  decided that Score shares the vision key: no second key and no second cap (RFC-0056).
- **2026-12-25:** FR12 added, a model run on a unit's frames, server side
  ([RFC-0052](../rfc/RFC-0052-the-model-gateway.md),
  [ADR-0044](../adr/ADR-0044-one-model-gateway-segmented-by-capability.md)). The operator decided
  the order of its journeys, then W1 as four optional tools, W1a to W1d, from a mockup (round 2,
  version 2), with every recommendation. Server side: RFC-0055 and RFC-0056.
- **2026-12-16:** built in part: see "Built".
- **2026-12-15:** revised with the cameras' first day on the makers' viewers and the operator's four
  answers ([the requirements and their evidence](../wip/WORKSHOP-FROM-THE-VIEWERS.md): a viewer per
  unit, detection, one viewer shared with Mission Control and the Observatory, the link, drops and
  the device's own calibration).
- **2026-12-09:** revised after the advisor's review
  ([the record](../wip/ADVISOR-REVIEW-2026-12-09-WORKSHOP.md)); the operator accepted all its
  findings.
- **2026-12-09:** drafted from the operator's brief and three rounds of feedback on the mockup the
  same day; the plan, its timing and its phases accepted by the operator
  ([the plan](../wip/WORKSHOP-PLAN.md)).

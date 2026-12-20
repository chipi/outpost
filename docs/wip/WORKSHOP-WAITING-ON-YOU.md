# The Workshop: what is waiting on the operator

**What this is:** the running list of what the Workshop's build needs from the operator, kept by
the session building it ([the build plan](WORKSHOP-BUILD-PLAN.md)) while the operator travels.
Newest state first; an item leaves the list when it is answered. Last updated 2026-12-16, main at
`03c4711a`. Every finding of the three reviews of the MVP and where it stands:
[the findings](WORKSHOP-REVIEW-FINDINGS.md).

## Where the build is

"Merged" means the code is on main and its tests pass on a fake device. **None of these is done**:
each "done when" in the build plan needs a camera, Lichtblick or you, and nothing has run on a real
camera. Lichtblick was never opened against the reader or a recording.

| Step | State |
| --- | --- |
| V1, the open sensor catalog | merged (`fa5fdf46`), not done: validation is Python rules, there are no JSON Schema files, and two pages exist, not sixteen |
| V2, the sensor reader | merged (`0b52f472`, `de61673e`), not done: the OAK and RealSense drivers have not touched a camera, and the reader has not been opened in Lichtblick |
| BYO-2, the capability vocabulary and typed settings | merged (`066f570f`), not done: the drivers' `CHECK` lines wait for `outpost-sensor check` on a real device |
| V3, the viewer component and the standalone page | merged (`87ab13fc`, `984a8f74`), not done: drawn from a fake 64 x 48 camera only; you have not seen either camera in it |
| V4a, the Workshop app, read only (Inventory, Sensors by kind, sensor page, Drivers) | merged (`a5e86a9b`, `7e5a8275`), not done: nobody has opened it on the Mac |
| V4b, the live unit page, generated controls, presets, the stale check, Plug it in | merged (`2a6f181a`, and `eac7502c`, Re-record from the device), not done: the stale check ran on fixtures; the D435f needs the X3 |
| V5a, local recordings | merged (`02612837`, `be2b3b2b`), not done: fake frames only; no file opened in Lichtblick; the disk rate of an 848 x 480 stream is not measured |
| V6, learning aids | merged (`2b05a4d1`, `8e2f2051`), not done: needs the D435f's laser power changed on the X3 and the fill rate read |
| V7, detection | merged (`95101a7b`, `ab5683be`), not done: the OAK's pipeline cannot be built without a device; the pinned model is checked by hash only |
| The review's fixes, A1 to A8 and B1 to B8 | merged (`c82f386f` to `03c4711a`); their evidence is in [the findings](WORKSHOP-REVIEW-FINDINGS.md); the page tests are in `ci` since `03c4711a` |

Each step is gated locally (`make ci-fast`, or the targets that cover it) and pushed to main with
no pull request (the operator, 2026-12-16).

## Needs you at the laptop

1. **The OAK through our own reader, on the Mac.** The first time the `oak` driver touches a
   camera. With the OAK on the hub, its own cable, in this order:

   ```sh
   cd ~/Projects/robotics-lab && git checkout main && git pull
   cd libs/sensor && uv sync --frozen --extra oak
   uv run outpost-sensor drivers
   uv run outpost-sensor list
   mkdir -p ~/workshop-state
   uv run outpost-sensor check --device oak --report ~/workshop-state/oak-check.json
   ```

   (`--report` also writes the check as JSON with the serial removed: the evidence Promote reads,
   below.)

   **`check` comes before `serve`.** It opens the camera with no reader running, prints every value
   it reads (identity, link, calibration, each capability and setting, each stream's first frame and
   intrinsics) and each check as `PASS` or `FAIL` with what it saw, then
   `CHECK oak: N passed, M failed`. Its exit code is 0 when all pass, 1 on any FAIL, 2 when the
   driver or the camera is not found. It settles the driver's `CHECK` lines (firmware field, hub
   guess, frame shapes, baseline units, IMU query, filter names). Paste the whole output, FAILs
   included; do not trim it. Options when needed: `--serial S`, `--streams depth,color`,
   `--frames 5`, `--timeout 10`.

   Then the reader. **Pass `--state` and `--recordings`**: without them recordings go to
   `~/Library/Application Support/outpost/recordings`, on the Mac's internal disk. `--recordings`
   takes any folder on any disk and the folder must exist (it is reported, never created);
   `--state` is the reader's state folder.

   ```sh
   mkdir -p ~/workshop-state/recordings
   uv run outpost-sensor serve --device oak --name oak1 --ws-port 8765 --control-port 8766 --recordings-port 8767 \
     --start depth,color --state ~/workshop-state --recordings ~/workshop-state/recordings
   ```

   (Recordings go to a work folder on the internal disk for testing, as you said; an external
   disk's folder replaces it later. `serve` prints
   `recordings: http://127.0.0.1:8767/`, the reader's own recordings server, and `recordings folder:
   <folder>` last.) Then, in a second terminal, our own viewer page:

   ```sh
   cd ~/Projects/robotics-lab/libs/sensor
   uv run outpost-sensor view --port 8080 --ws ws://127.0.0.1:8765 --control 127.0.0.1:8766 --recordings http://127.0.0.1:8767/
   ```

   and open <http://127.0.0.1:8080> in the browser: depth, colour, the point cloud, the stats and
   the device header. Paste the output of `drivers` and `list`, of `serve` and `view` if they fail,
   and a screenshot of the page. Ctrl-C stops each.

   **Then the Workshop itself** (V4b), with the same reader still running, in place of `view`:

   ```sh
   mkdir -p ~/workshop-state && cp ~/Projects/robotics-lab/apps/workshop/tests/fixtures/units.json ~/workshop-state/units.json
   echo "{\"readers\": {\"oak1\": {\"control\": 8766, \"ws\": 8765, \"recordings\": 8767}}, \"recordings\": \"$HOME/workshop-state/recordings\"}" > ~/workshop-state/installation.json
   cd ~/Projects/robotics-lab/apps/workshop && uv sync --frozen
   uv run outpost-workshop serve --port 8090 --units ~/workshop-state/units.json --state ~/workshop-state --installation ~/workshop-state/installation.json
   ```

   and open <http://127.0.0.1:8090>: Inventory (your two cameras), Sensors by kind, Discover (the
   OAK found as your unit `OAK-1`), and `OAK-1`'s page: live view, settings generated from what the
   camera declares, presets, and the stale check.

   **What to expect on `OAK-1`'s page, and what to do.**

   - **The unit will most likely show stale** ("the device's calibration changed since the unit
     record's", with the first 12 characters of both hashes). The record holds the hash of the
     calibration file saved on 2026-12-15 before Dynamic Calibration, which then rewrote the
     calibration on the camera (`apps/workshop/tests/fixtures/units.json`, `OAK-1`'s notes). Stale
     never blocks the view. Read
     the stale line, which names what differs, and paste it. If the camera's calibration is the one
     you want recorded, press **Re-record from the device**: it replaces the record's firmware and
     calibration hash with the reader's and writes the units file (a copy, in `~/workshop-state`).
     The old firmware and the old hash stay in the history entry's `by` text (see "Decided"
     below). The D435f's record holds no hash yet, so its check says "not recorded", not stale.
   - **The OAK's stereo settings** (A5). Its settings list now declares the stereo node's five
     options (`depthai.stereo_preset`, `depthai.extended_disparity`, `depthai.subpixel`,
     `depthai.confidence_threshold`, `depthai.median_filter`), its post-processing filters
     (`depthai.spatial_filter`, `depthai.temporal_filter`, `depthai.speckle_filter`,
     `depthai.decimation_factor`, `depthai.threshold_min_mm`, `depthai.threshold_max_mm`, all off
     at the start) and `detections.threshold`, all read from what the pipeline runs and none ever
     run on a camera. depthai reads the stereo options
     when the pipeline is built, so **changing one rebuilds the running pipeline** and the streams
     restart (a recording sees the restart: finding B9, open). Try each once; say which the camera
     refuses.

   **Then the still scene** (C6), with the reader and the Workshop still running and the camera
   pointed at a scene where nothing moves (a wall, the tripod fixed): on `OAK-1`'s page draw a region
   on the depth image (the region's numbers are only recorded while one is set), press Record, leave
   everything still for about 60 s, press Stop, and **send the recording file** (it is in the
   `--recordings` folder). The comparison's tolerances (`outpost_sensor/compare.py`, 1 Hz, 0.5 %, 0.1
   mm, ...) are chosen, not measured; the recording's `/oak1/stats` channel holds each number's
   series over that minute, and each tolerance is set from how much its number varies on its own.
   Reading those series out of the file needs a small script that is not written yet (the project
   encodes the stats and has no decoder): it is written when the file arrives.

   **Then Promote** (CAT-4), only if `check` printed no FAIL: in the Workshop open the OAK's
   sensor page (Sensors, then the OAK), give `~/workshop-state/oak-check.json` in the Promote panel
   and your name, read the comparison, and confirm. It writes `status: verified` and
   `check-<date>.json` into `sensors/oak/` of the checkout; commit and push that from the Mac
   (`cd ~/Projects/robotics-lab && git add sensors/oak && git commit -m "OAK verified" && git push`;
   its remote is HTTPS, so the push asks for GitHub credentials if the Mac holds none).

   **The private catalog on the Mac** is in place since 2026-12-18 (`~/Documents/Outpost/catalog`,
   copied from the X3's clone, `origin` the private repository). macOS keeps Terminal out of
   Documents until allowed: System Settings, Privacy & Security, Files & Folders, Terminal,
   Documents Folder; then reopen Terminal.

   A Foxglove-compatible viewer also works on `ws://localhost:8765`, but our server speaks only
   the subprotocol `foxglove.sdk.v1`, so a client offering only `foxglove.websocket.v1` is refused
   (not checked against Lichtblick).
2. **The D435f, when the X3 is reachable again.** Its Python binding has no Mac build, so its first
   run is on the X3: plug it into the X3 and say so; the commands are the same with
   `uv sync --frozen --extra realsense`, `--device realsense`, and `check --device realsense`
   before `serve`.

## Decisions, none blocking

0. **Your recordings folders**, when convenient: the folder on your external disk for sensor
   recordings on the Mac and on the X3. Today it is the `--recordings` flag of each reader (RFC-0042
   section 3.5, "Where sensor streams are written"); the installation file's `recordings` key
   comes with integration. Until then a reader without the flag writes to `<state>/recordings`.

1. **Intel's USB vendor id on the D435f's page** (parked, 2026-12-17, below). Its `match` has the
   product id `0B07` and no vendor id, because `8086` is written nowhere in the repository. Add it
   (with a source), or leave it out.
2. **RFC-0046** (bring your own sensor): **accepted by you, 2026-12-17.** BYO-2 has still not run
   against a real camera.
3. **The remote entrance** (Caddy, decided 2026-12-17, below): when a page and a camera are on
   different machines, pages reach readers through one encrypting entrance: Caddy (automatic
   certificates, a new dependency) or a small forwarder of our own. Not needed while everything
   runs on one machine.
4. **The mockup's Viewer board** (update it, 2026-12-17, below): show a "declared by this camera"
   panel (capabilities and settings from the declaration) in place of OAK-flavoured settings.
5. **The review's open decisions:** C1, C3 and C6 to C8 are decided (2026-12-17); C2 stays open
   until integration (step 5b) in [the findings](WORKSHOP-REVIEW-FINDINGS.md).
6. **Four LEGO sensor questions, parked by you (2026-12-18), answered 2026-12-19:** (a) a `sound`
   kind for the NXT sound sensor (LEGO's archived 9845 page says dB and dBA): **waits until the
   sensor is in hand**, then its output is measured and the kind defined; (b) the NXT colour
   sensor's part number, (c) the NXT ultrasonic's range, (d) the EV3 infrared `range_m` 0.7:
   **measure at the robots**, the checklist below (also in [LEGO-V1](LEGO-V1.md)). No profile value
   changed for them.

   **At the robot (yours, AGENTS.md rule 6; nothing measured yet):**

   - [ ] **Colour sensor part number.** Read the number printed on the sensor and the set's box
     (notes: 9694; LEGO's archived list: "10286 Color Sensor"). The value goes to
     `sensors/nxt-col/sensor.json` (it cites 10286) and [NXT-PARTS](NXT-PARTS.md) (9694).
   - [ ] **NXT ultrasonic range.** Face a wall at known distances; write down where the reading
     stops giving an echo, and its error at each distance. The value goes to
     `robots/nxt-shooterbot/profile.json` `sensors.ultrasonic.range_m` (2.55 today, the register's
     ceiling), provenance `measured`, and to the sensor page.
   - [ ] **EV3 infrared range.** Read `IR-PROX` (0 to 100 percent) against known distances; what
     distance is 100 percent. The value goes to `robots/ev3-track3r/profile.json`
     `sensors.infrared.range_m` (0.7 today), provenance `measured`, and the gate's factor in
     `apps/ev3-gate/ev3_gate.py` (line 495).
7. **Your private catalog repository:** created 2026-12-18 at your go, private,
   `chipi/outpost-catalog-private`, cloned on the X3 to the default folder
   (`~/Documents/Outpost/catalog`), with the Workshop's README and an empty `sensors/`; on the Mac
   in the same folder (above).

## Decided while you were away (veto if you disagree)

- **The page's protobuf decoder** (V3, 2026-12-16): protobufjs's single-file build cannot read the
  schema the reader advertises (`fromDescriptor` lives in a separate CommonJS file). Taken instead:
  protobufjs 7.5.4's own prebuilt ES-module build from jsDelivr, vendored unchanged under
  `libs/web/vendor/npm/` with its licence and sha256s, loaded through an import map. No decoder code
  of ours. The alternatives were a small converter of our own, wrapping the CommonJS file, or the
  protocol's JSON encoding (a third more bytes for images).

## Decided by you, 2026-12-20 (recorded)

- **The iPhone as a sensor** (RFC-0046's amendment of 2026-12-20, accepted): our own app in
  `apps/iphone/`, signed with your developer account; ADR-0042 gains `/imu`, `/pose` and
  `/depth_confidence`; only a pose with `normal` tracking is published.
- **ARKit's pose as a robot sensor**, on four conditions (RFC-0046 amendment, section I3): recorded
  with its tracking state, never the scoring truth, simulated with the phone's errors and never
  from the simulator's truth, out of the navigator's decisions until measured against an
  independent reference.
- **New dependencies:** `websockets` 17.4 and `pyserial` 3.5, in `libs/sensor` only.
- **The lidar** (RPLIDAR C1): its first run on the Mac, then the X3.
- **JetPack 6.2** for the Jetson Orin Nano Super (the release the Jetson AI Lab index serves).
  The rest of the Jetson questions wait until you take it up: boot medium, first robot's sensors,
  ROS 2.
- **Parked:** an Android app, until a phone is in hand (the phone wire is kept phone-neutral).

## Decided by you, 2026-12-17 (recorded)

- **Integration released; Gate C closed as it stands.** The hand-driven goal per robot is no wait
  for the viewer integration. The order and the split with the robotics lab session are in
  VIEWER-PLATFORM-PLAN, section 1, "Who does what".
- **Intel's vendor id on the D435f page: parked** until a real camera is attached and tested.
- **The remote entrance: Caddy** (built when a page and a camera are on different machines; it is a
  new dependency, approved with this choice).
- **The recordings folders: proposed, not set.** The X3 has no external disk now (one 1.9 TB
  internal disk, 375 GB free): `/srv/robotics-lab/recordings` until one is plugged in. The Mac
  had none mounted on 2026-12-17 (read by the prod session); for testing, a work folder on its
  internal disk will do (the operator, through the prod session, 2026-12-17):
  `~/workshop-state/recordings`, in the commands above. Then `/Volumes/<disk>/outpost/recordings`.
- **The mockup's Viewer board: update it** to what is built (the operator's go).
- **C6, the comparison's tolerances: kept for now, marked as chosen, not measured.** The numbers in
  `libs/sensor/src/outpost_sensor/compare.py` (1 Hz, 0.5 %, 0.1 mm, ...) stay as they are, and
  `compare.py` and `libs/sensor/CONTRACT.md` say they are chosen. They are set from the first real
  camera run: a still scene of about 60 s, how much each number varies on its own, each tolerance
  from that (the step is in "Needs you at the laptop", item 1).

## Decided by you, 2026-12-16 (recorded)

- **C5, the dependencies taken without a veto line: approved.** `mcap` 1.6.0 and `numpy` 2.5.5
  (`libs/sensor/pyproject.toml`), and the vendored `@mcap/core` 2.4.0, `@foxglove/crc` 0.0.3 and
  `heap-js` 2.7.1 (`libs/web/vendor/npm/README.md`, with their licences and sha256s).
- **C4, every path relative: done.** The Workshop and the viewer (`c43266cd`, `840ec441`), the
  other apps and `libs/web` by the robotics lab session (`1af8548b`); `scripts/check_web_paths.py`
  checks all of them in `make lint`.
- **B13 and B14: go.** The viewer's live source uses Foxglove's own client,
  `@foxglove/ws-protocol` 0.8.0, with `debug` 4.4.0, `eventemitter3` 5.0.1 and `ms` 2.1.3, all MIT
  (`8b9b992c`); the OAK-1 calibration file is a committed test fixture (`faec3671`).
- **The code pass's choices: approved.** The OAK's device detection threshold is 0.05 and the
  setting filters above it on the host; a sensor page's links are `https://` only; the drivers
  listed are the reader's; the standalone viewer's top bar is static markup.
- **The documents pass's two proposals: confirmed.** RFC-0033 seams 22 to 24; the installation
  keys `units` and `recordings` in VIEWER-PLATFORM-PLAN step 3.
- **A4, "Re-record from the device" and the history.** It keeps the old firmware and calibration
  hash in the history entry's `by` text, because a history entry is fixed at `{at, where, by}`
  (RFC-0043 section 3.3); no field is added.
- **ADR-0042 decisions 5 and 8, as decided from the start.** `/color` is `CompressedImage` (JPEG),
  `/detections` is `ImageAnnotations` (the model's sha256 in the channel's metadata and the
  recording's header), the reader serves its own recordings and no app forwards them. **Pillow
  13.0.0** in `libs/sensor`: approved.
- **The fake stays synthetic** until you record a fixture from a real camera; then it replays it.
- **The build plan's sixteen sensor ids are dropped:** pages are added as hardware comes.
- **Kept for now** (not ADR decisions): uncompressed recordings, the 2 GB floor and the recorder's
  limits, the Workshop's HTTP proxy with one controller shared by its tabs, a recording that goes
  on after the controller releases, the reader-name rule and its reserved names, the `list` and
  `check` commands, the Host, Origin and size checks.
- **R10, the settings a session ran with: both.** Our name/value list and the maker's own dump
  (RealSense advanced-mode JSON, the OAK's serialised pipeline) with its sha256. Built (the code
  pass after 2026-12-16): a recording has the dump as an MCAP attachment with its hash in the
  header, a preset keeps it beside it by its sha256, and the unit page shows the hash; neither
  driver's dump has run on a device.
- **Lichtblick against the reader:** tested at the very end, when everything else is done.

## Answered (kept for the record)

- 2026-12-16: the viewer first; the Workshop in parallel with B2, D and E, integrated later; the
  Mac first while travelling, the operator running the commands; no pull requests; merge to main
  when the gate passes; all dependencies of the build plan approved; in-process drivers the
  repository's own, outside drivers as separate programs; device specifics declared in a
  vocabulary for every kind.

# Handover: computer vision and the Workshop, 2026-12-24

**Written 2026-12-24 against `14a612c0`** (main was `4213e94a` at the start; the only commit after
`14a612c0` was a documents commit). It covers the computer vision session's two batches,
`11012f79..e8d4f450` (37 commits, 2026-12-22 to 23) and `8f8015bd..14a612c0` (82 commits,
2026-12-23 to 24), and adds to [the handover of 2026-12-24](HANDOVER-2026-12-24.md), which covers
the other work of that night. Statements were read in the code or in a commit message; the test
suites were **not re-run**, so "built" means "the code is there and its commit says its tests
passed". **This note is on the branch `cv-docs`, which is not pushed**: the file is not on main
(and not on `svc-1`) until the branch is merged. `make docs-validate` and `make lint` on the
branch: DOCSLINT_RESULT.

Terms used below: **`svc-1`** is the production machine (the deployed Observatory, Mission Control
and Workshop); the **X3** is the operator's workstation; the **MBP** is the operator's MacBook; the
**C1** is the Slamtec RPLIDAR C1 lidar; **seam 7** is the navigator's camera interface
(`camera.info`, `camera.detect`, ADR-0042 decision 4); **the Live column** is the Workshop
Inventory's column saying whether a unit's reader is up (`live`, `stale`, `offline`, `unplugged`,
`no_reader`).

## What you decide, in short

**Nothing in this work has touched a real device.** Everything ran on fakes and stand-ins (the
table below). Four decisions, in this order (details in
[What the operator must do](#what-the-operator-must-do-in-order)):

1. **Answer the four unit questions and approve installing the 10-unit file on `svc-1`**
   (Phase 1).
2. **Choose Phase 2:** (a) a Workshop on each machine that has sensors (recommended), or (b) a
   remote control link from `svc-1`. Not decided.
3. **Approve `make sync-sensor` on `svc-1`, and the SDK installs** (`depthai`, `pyrealsense2`).
4. **Run the experiments** once the devices are plugged in (the views mark each "not measured").

**Decided by the operator, 2026-12-24 (evening):** deploy b371fb51 to svc-1 (the go to be given
in the robotics lab's chat); the 10-unit file is installed on svc-1 (`units.json`, the old empty
file kept as `units.json.old-2026-12-24`; the Workshop's API reads back 10 units, each `ok`);
phase 2 is option (a), a Workshop on each machine that has sensors; the two gate changes already
on main (the `/learn` lint path, `mcp` allowed in `mcp_server.py`) stay.

## What is built and deployed (code only)

`14a612c0` is deployed on `svc-1` (`DEPLOY PASS commit 14a612c0bbfa`, `SMOKE PAGES PASS`; rollback
`scripts/deploy.py rollback` to `f61b9ddc`). Everything below is in that deploy as code.
**Production has no sensor units and no readers**, so none of it has run against a device there.

### The reader (`libs/sensor`)

- **The remote entrance** (ADR-0042's amendment of 2026-12-23): `OUTPOST_SENSOR_TOKEN`,
  `serve --allow-host`, a gate on `--ws-port` (`wsgate.py`) and the same verdict on the recordings
  server. View only: the control seam stays on loopback. A navigator's process does not inherit
  the token.
- **The `lego` driver:** a LEGO robot's sensors read through its gate (`robot.state`), as
  `outpost.Reading` streams; one reader per robot whose profile names LEGO sensor pages. The EV3
  gate's `robot.state` gives sensors by port in the NXT gate's shape (`apps/ev3-gate/ev3_gate.py`'s
  protocol table).
- **Streams and stats:** `exposure_us` in the stats, the opt-in `model_input` stream (the
  network's input picture), the lease rule "watching and recording need no lease; a setting does",
  and seam 7's reader side (`outpost_sensor.face`, checked by `check_face` over the fake device).
- **The viewer** (`libs/web/viewer`): token opt-in on `live` and `recorded`, a refused token is not
  retried, `depthScale`, `depthError`, `scanView`, `setRuler`, `depthGrid`, `imuHistory`,
  `detectionHistory`, `modelPicture`, `pixelFootprint` and the `Reading` panel, all off by default.

### The Workshop (`apps/workshop`)

- **Lessons on screen:** the Learn page, "How it works" on the sensor and unit pages, the palette
  verbs; 10 lessons (counted in `lessons/`) with KaTeX formulas, 12 SVG figures (counted), charts
  drawn by the server and further reading, after the scientific review of 2026-12-23.
- **A view per sensor, each number marked** (source, assumed, example, measured, derived, device,
  not measured), from the operator's answers of 2026-12-23
  ([status per sensor](WORKSHOP-FROM-THE-LESSONS.md)): stereo depth (`depth-error`), lidar
  (`scan-view`), time of flight (`tof-view`, and the unit's new `camera` field), inertial
  (`imu-view`), detections (`detections-view`), camera image (`camera-view`), the iPhone's
  measurement views (`measured`, `measure`, `camera-ruler`) and the four LEGO views (`lego-view`).
- **A read-only MCP server** (`outpost-workshop mcp`), six GET tools.
- **The remote page is view only:** the token asked in the page, a POST from another machine needs
  `X-Workshop-Token`, and the Observatory's `/workshop/` forward passes the Host and the token. The
  installation file takes `ws_public` and `recordings_public`.

### The bench rig and the runner

- **`robots/bench-rig`** (a profile with `body.drive` "none"), `outpost-runner bench run` and
  `make test-bench-rig` (not in CI): one range bench, the EV3 ultrasonic, in MuJoCo, written as a
  run of kind `bench`. A robot with no drive is carried through the profile, MuJoCo, the EV3 gate,
  the host service and Mission Control (`driveable: false`, `409 no_drive`).

### Documents

The contracts and RFCs of the two batches (ADR-0042, RFC-0042, RFC-0043, RFC-0049, the Workshop,
viewer, sensor and runner contracts), [the Caddy recipe](../recipes/reader-behind-caddy.md) and
`deploy/caddy/Caddyfile.example`. A truth pass over them against the code is in the commits of
the branch `cv-docs` after `4213e94a`; each commit message names the docs it corrected.

## What is verified only on fakes or stand-ins

"Fake" means `libs/sensor`'s fake device, the phone simulator, a fake C1 on a pseudo-terminal, the
EV3 gate's fake hardware or a stand-in gate.

| What | Verified against | Not verified |
| --- | --- | --- |
| The OAK-D Lite (driver, detections, depth) | the fake device and a stub of the depthai SDK | any frame from a real OAK; `getExposureTime()`; the `passthrough` output for `model_input` (marked `CHECK` in the driver); that depth is aligned to the colour camera; the depth region and scale factor the pipeline uses |
| The OAK's calibration | a made-up file of the real shape (`libs/sensor/tests/fixtures/oakd-lite-calibration.json`) | the layout of a calibration read from a device; the calibrated error line on a real unit |
| The D435f | the fake device | pyrealsense2 on a device; the `actual_exposure` metadata; its shutter (the datasheet states none); its saved calibration is a text dump with no hash |
| The C1 | the fake C1 (10 revolutions a second, a room of two walls) | a real C1; the `match` pattern `RPLIDAR model 0x4?` (no source gives the C1's own byte); points per scan (the reader bins to 360 beams and gives no count) |
| The iPhone 15 Pro | the phone simulator (colour image 64 by 48) | a real phone; the LiDAR's range, error and field of view (Apple publishes none); the camera ruler's click precision; the phone's exposure |
| The VL53L8CX time-of-flight sensor | a fake sensor (8 x 8, 15 Hz) | there is no driver; no real sensor was read; per-zone status is not in the stream |
| The BNO085 | nothing: there is no driver | its panels say "no data: needs a BNO085 driver"; the fused outputs |
| The EV3 gyro's rate | nothing: its rate does not reach the reader | the time since reset; the reset button |
| The LEGO bricks (NXT, EV3) | the EV3 gate's fake hardware, a stand-in gate, MuJoCo for the ultrasonic only | any brick; colour, infrared and touch in any simulator (MuJoCo models none) |
| The real-brick sysfs reads | written from ev3dev's documentation (`driver_name`, `address` such as `ev3-ports:in4`) | a read on a brick; USB and Wi-Fi paths |
| `OUTPOST_HOST_TOKEN` over a non-loopback gate | a stand-in gate that asks for it in `hello` (the driver sends it, read in `drivers/lego.py`) | a real gate bound beyond loopback |
| The remote entrance with real TLS and Caddy | a stand-in terminator that does no TLS; `test_entrance.py` | a certificate; Caddy running the example file; the log filter that drops `token`; any other machine opening a reader; a per-client limit on wrong tokens (there is none; the gate only caps unjudged connections at 32) |
| `exposure_us` and `model_input` on devices | the fake gives both | the OAK's and the D435f's reads; the network's picture and its colour order |
| The Workshop in production | the deploy's smoke, which loads the pages | a real reader behind it (the container has never run one); the MCP server used by an agent |
| Recording a reader's stream as a run | the fake device (RFC-0042 step 6) | sizes, compaction time and zstd on depth on the X3 |
| Seam 7 over a camera | `check_face` over the fake device | any camera; no launcher writes its config from a profile |

The simulated bench (`make test-bench-rig`) tests the simulated sensor against its page; its truth
has error 0, so it says nothing about a real sensor.

## Open items

1. **`make test-gate-mutants`: fixed in this branch.** The bench rig's no-drive change had put the
   gyro text in `apps/ev3-gate/ev3_sim_mujoco.py` twice, so one mutant was BROKEN and the run
   stopped; the code now builds the gyro value once (the mutant list is unchanged). Three MuJoCo
   "survivors" seen once were a tree without meshes (the test skips and exits 0); with meshes all
   are killed. Open for the operator: whether the runner should treat a skipped MuJoCo test as
   BROKEN. [OPEN-ITEMS](OPEN-ITEMS.md), the entry "Fixed 2026-12-24: `make test-gate-mutants`".
2. **The `remote_checks` wait for `/cam/depth` is measured, not explained.** The 30 s wait for the
   Observatory's run page failed on CI (twice at `11012f79`) and once locally at load about 30;
   measured 1.0 to 1.3 s at load 24 and at most 7.2 s at load 75 to 77. Next sighting: capture the
   page's request timings in the failing job. OPEN-ITEMS, "Measured, not explained (2026-12-23)".
3. **`make sync-sensor` has not run on `svc-1`.** The deploy moved the checkout to `14a612c0`,
   whose `libs/sensor` declares the `lego` reader. Nothing on production needs it yet (no
   production robot names a sensor page, no lock file changed), and it changes a production venv,
   so it is the operator's to approve. OPEN-ITEMS, "`make sync-sensor` not run on `svc-1`".
4. **Production has no units and no readers.** `svc-1`'s units file is 3 bytes
   (`/work/robotics-lab/data/state/workshop/units.json`), so its Workshop lists nothing. Phase 1
   fills it; Phase 2 decides where the readers run.
5. **Found by the truth pass:** the Workshop's container is deployed but has never run a real
   reader; only `robots/bench-rig` names a sensor page with a driver (`ev3-us`), so it is the only
   robot whose reader the host starts with `--gate`; a setting on a robot's reader is refused until
   a Workshop session holds the gate's lease as `workshop` (OPEN-ITEMS, the lease entry).

## Phase 1 of the operator's installation: the units file

A draft of 10 units is in the repository as
[`units-draft-2026-12-24.json`](units-draft-2026-12-24.json). It loads in the Workshop's own
checker. From a checkout that has it, this printed `OK 10 units`:

```sh
PYTHONPATH=apps/workshop/src libs/runfile/.venv/bin/python -c "from pathlib import Path; from outpost_workshop import units; ids={p.name for p in Path('sensors').iterdir() if (p/'sensor.json').exists()}; r=units.load_units('docs/wip/units-draft-2026-12-24.json', ids); print('OK', len(r), 'units')"
```

| Unit | Page | Where |
| --- | --- | --- |
| `OAK-1`, `LIDAR-1`, `PHONE-1`, `TOF-1`, `IMU-1` | `oak`, `lidar`, `iphone15pro`, `tof`, `imu` | `desk`: "X3 or MBP, not yet set" |
| `D435F-1` | `d435` | `desk`: `X3` (pyrealsense2 is Linux only, `libs/sensor/pyproject.toml`, so a Mac cannot read it) |
| `NXT-US-1`, `NXT-COL-1` | `nxt-us`, `nxt-col` | `nxt-shooterbot`, ports 4 and 3 |
| `EV3-US-1`, `EV3-GYRO-1` | `ev3-us`, `ev3-gyro` | `ev3-base`, ports 4 and 2 |

The four LEGO units come from the robots' profiles (`sensors`, by port); the page was chosen from
the profile's kind, because the profiles do not name the model. No unit has a serial or firmware.

**How the file reaches `svc-1`:** once this branch is merged, it is on main at
`docs/wip/units-draft-2026-12-24.json` in `svc-1`'s checkout (after the checkout is moved to that
commit). Until then it exists only on the branch.

**To install it, once the operator says yes** (not run; production is the operator's):

```sh
cd /work/robotics-lab/data/state/workshop
cp -p units.json units.json.old-2026-12-24
cp <svc-1's checkout>/docs/wip/units-draft-2026-12-24.json units.json
```

- **Check:** the Workshop's Inventory (`/workshop/` on the deployed Observatory) shows 10 units,
  each with "no reader" in the Live column. The Workshop reads the units file at each request, so
  no restart is needed.
- **Undo:** `cp -p units.json.old-2026-12-24 units.json` in the same folder (the old file, 3 bytes,
  is kept).

**The operator's open questions, which change the draft:**

1. Which machine each USB sensor is on (the X3 or the MBP): five `desk` units say "not yet set".
   The D435f is already the X3.
2. The serials, and the firmware. A unit with no serial is "no reader" in the Live column; how a
   serial gets in at the first plug-in is RFC-0042's "Unit confirmation", not run with this draft.
3. NXT port 3: colour or light. The draft says colour (`nxt-col`) because the profile's key is
   `colour`; the lab also has an NXT light page (`nxt-light`).
4. LEGO parts the profiles do not name: the draft has none for `ev3-track3r`, whose profile lists
   an infrared sensor on port 4 (`ev3-ir` has a page; the model is not named, so it was not
   guessed), and none for the NXT touch sensor (`nxt-touch`) or the EV3's colour and touch sensors
   (`ev3-col`, `ev3-touch`), which have pages but appear in no profile. Say which are on the
   robots.

## Phase 2: where the readers run (not decided)

**The facts (read in the code).** The USB sensors will be on the X3 and/or the MBP. Production's
Workshop runs on `svc-1` and talks only to readers on loopback: `require_loopback` in
`apps/workshop/src/outpost_workshop/seam.py` refuses any other reader address. The remote entrance
is view only (ADR-0042's amendment of 2026-12-23: control stays on loopback, the control seam is
never behind Caddy). So `svc-1`'s Workshop cannot reach a reader on another machine today.

**Option (a): a Workshop on each machine where the sensors are.** Each such machine runs
`outpost-sensor serve` and `outpost-workshop serve` on loopback.

- Needs no new reader code (read in the code: both commands take loopback addresses and their own
  `--units`). **Not verified:** the Workshop and the Observatory have not been run on the MBP.
- Recordings go into that machine's data folder, read by that machine's Observatory. *From the
  RFC text* (RFC-0042 A6: one data folder per machine), not checked in code.
- The X3's data disk was 94 % full on 2026-12-22 (117 GB free; RFC-0042 A9, the operator's `df`),
  and a full-length depth run is about 1.3 GB by that RFC's arithmetic (not measured), so free
  space on the X3 first.
- Each machine has its own units file, so the draft splits by machine. *Read in the code*
  (`--units PATH`).
- Another browser could watch a machine's reader view only through Caddy. **Design only:** the
  entrance is built against stand-ins and has never run with TLS or another machine.

**Option (b): a control link from `svc-1` to readers on the X3 or the MBP,** behind the token. It
needs the entrance extended beyond view only: the control seam (JSON-RPC) reachable through TLS,
`require_loopback` replaced by a list of allowed remote readers, the Workshop's reader proxy and
its POSTs authenticated to them, and the lease rule decided for settings and recordings started
from another machine. It reverses the operator's decision of 2026-12-23 that remote use is view
only, and its token and TLS paths have never run.

**Recommendation: (a).** The first runs on real devices need hands at the device (plugging in,
holding a unit still, a ruler, a target), so the person is at that machine anyway. (a) needs no new
reader code and opens no control port; (b) adds a network-reachable control path before any device
has been read once, and its first test would be TLS and Caddy, both unrun. The price of (a): no
single Inventory across machines, and each machine needs the repository, a `libs/sensor` venv and
the SDKs. Revisit (b) when a second machine's sensors have to be driven from `svc-1`. **This is a
recommendation; the operator has not decided.**

## What the operator must do, in order

1. **Answer the Phase 1 questions** (machine, serials, NXT port 3, the LEGO parts) and **say yes
   to the install** of the units file.
2. **Decide Phase 2 (a) or (b) before you plug anything in,** because it fixes which machine each
   device is on.
3. **Plug in the devices** on the chosen machines. Run `make sync-sensor` on each machine that
   runs a reader; the one on `svc-1` is open item 3.
4. **Approve the SDK dependencies.** `libs/sensor`'s optional extras pin `depthai==3.13.0`
   (`oak`) and `pyrealsense2==2.59.2.11152` (`realsense`, Linux only). Neither is installed by
   default, and installing them is a scope decision (the global AGENTS.md, section 1).
5. **Decide whether to put `ev3-us` in `robots/ev3-base`'s profile** (OPEN-ITEMS calls this
   d7/d8). Cost: its checksum changes, and its verified MuJoCo status goes stale until you run
   `make test-core-path ROBOT=ev3-base ENV=mujoco VERIFY=1`. If d8 means something else, it is
   unknown: the integration plan that defines d7 and d8 is not in the repository.
6. **The calibration read.** Read the OAK's calibration on the device so the depth view's
   "calibrated" line has a real file behind it; today it rests on the fixture. The D435f's saved
   calibration has no hash and gives no calibrated line.
7. **The experiments.** The views mark each of these "not measured" until someone does them: the
   iPhone's LiDAR bench (0.5 to 4 m, by target and light) and smallest object, the camera ruler
   (two clicks on a ruler at a taped distance), a held-still IMU window on the phone, the C1's spin
   rate against 8 to 12 Hz, the OAK's blur with a real exposure, and the LEGO steps (two heights,
   lights on and off, a press log). The stream numbers and the ruler can be kept as measured facts;
   **the bench that makes a session and its result format are not built** (RFC-0049 step L-4), so
   the bench cells cannot hold a number yet.

# Handover: computer vision and the Workshop, 2026-12-24

**Written 2026-12-24 against `14a612c0`** (main was `4213e94a` when this was written; the only
commit after `14a612c0` is a documents commit). It covers the computer vision session's two
batches, `11012f79..e8d4f450` (37 commits, 2026-12-22 to 23) and `8f8015bd..14a612c0` (82
commits, 2026-12-23 to 24), and adds to [the handover of 2026-12-24](HANDOVER-2026-12-24.md),
which covers the other work of that night. Every statement was read in the code at `4213e94a` or
in a commit message; **I did not re-run the test suites**, so "built" below means "the code is
there and its commit says its tests passed", not "I ran it today". The truth pass over the
contracts that went with this note is in the same branch (`cv-docs`).

## What is built, and in production at `14a612c0`

`14a612c0` is deployed on `svc-1` (`DEPLOY PASS commit 14a612c0bbfa`, `SMOKE PAGES PASS`, rollback
`scripts/deploy.py rollback` to `f61b9ddc`; the other handover has the details). Everything below
is in that deploy as code. **Production has no sensor units and no sensor readers**, so none of it
has touched a device there (see "Open items").

### The reader (`libs/sensor`)

- **The remote entrance** (ADR-0042's amendment of 2026-12-23): `OUTPOST_SENSOR_TOKEN`,
  `serve --allow-host`, a gate on `--ws-port` (`wsgate.py`), the same verdict on the recordings
  server; the token is in `NOT_INHERITED` of the runner so a navigator never has it. View only:
  the control seam stays on loopback.
- **The `lego` driver:** a LEGO robot's sensors read through its gate (`robot.state`), as
  `outpost.Reading` streams; one reader per robot whose profile names LEGO sensor pages. The EV3
  gate's `robot.state` now gives sensors by port in the NXT gate's shape.
- **Streams and stats:** `exposure_us` in the stats, the opt-in `model_input` stream (the
  network's input picture), the lease rule changed to "watching and recording need no lease; a
  setting does", the navigator's face (seam 7, `outpost_sensor.face`, checked by `check_face`).
- **The viewer** (`libs/web/viewer`): token opt-in on `live` and `recorded`, a refused token is not
  retried, `depthScale`, `depthError`, `scanView`, `setRuler`, `depthGrid`, `imuHistory`,
  `detectionHistory`, `modelPicture`, `pixelFootprint` and the `Reading` panel, all off by default.

### The Workshop (`apps/workshop`)

- **Lessons on screen:** the Learn page, "How it works" on the sensor and unit pages, the palette
  verbs; ten lessons with KaTeX formulas, 12 SVG figures, server-drawn charts and further reading,
  after the scientific review of 2026-12-23.
- **A view per sensor, each number marked** (source, assumed, example, measured, derived, device,
  not measured), built from the operator's answers of 2026-12-23 ([the per-sensor status](WORKSHOP-FROM-THE-LESSONS.md)):
  stereo depth (`depth-error`), lidar (`scan-view`), time of flight (`tof-view` and the unit's new
  `camera` field), inertial (`imu-view`), detections (`detections-view`), camera image
  (`camera-view`), the iPhone's measurement views (`measured`, `measure`, `camera-ruler`) and the
  four LEGO views (`lego-view`).
- **A read-only MCP server** (`outpost-workshop mcp`), six GET tools.
- **The remote page is view only:** the token asked in the page, a POST from another machine
  needs `X-Workshop-Token`, the Observatory's `/workshop/` forward passes the Host and the token.
  The installation file takes `ws_public` and `recordings_public`.

### The bench rig and the runner

- **`robots/bench-rig`** (a profile with `body.drive` "none"), `outpost-runner bench run`, and
  `make test-bench-rig` (not in CI): one range bench, the EV3 ultrasonic, in MuJoCo, written as a
  run of kind `bench`. A robot with no drive is carried through the profile, MuJoCo, the EV3 gate,
  the host service and Mission Control (`driveable: false`, `409 no_drive`).
- `OUTPOST_SENSOR_TOKEN` is not inherited by a navigator's process.

### Documents

ADR-0042's amendments, RFC-0042's two amendments, RFC-0043's `camera` field, RFC-0049's amendments,
the Workshop, viewer, sensor and runner contracts, the Caddy recipe
([reader behind Caddy](../recipes/reader-behind-caddy.md)) and `deploy/caddy/Caddyfile.example`.

## What is verified only on fakes or stand-ins

Nothing below has run on the real thing. "Fake" is `libs/sensor`'s fake device, the phone
simulator, a fake C1 on a pseudo-terminal, the EV3 gate's fake hardware or a stand-in gate.

| What | Verified against | Not verified |
| --- | --- | --- |
| The OAK-D Lite (driver, detections, depth) | the fake device and a stub of the depthai SDK | any frame from a real OAK; `getExposureTime()`; the `passthrough` output for `model_input` (marked `CHECK` in the driver); that depth is aligned to the colour camera; the depth region and scale factor the pipeline uses |
| The OAK's calibration | a made-up file of the real shape (`libs/sensor/tests/fixtures/oakd-lite-calibration.json`) | the layout of a calibration read from a device; the calibrated error line on a real unit |
| The D435f | the fake device | pyrealsense2 on a device; the `actual_exposure` metadata; its shutter (the datasheet states none); its saved calibration is a text dump with no hash |
| The RPLIDAR C1 | the fake C1 on a pseudo-terminal (10 revolutions a second, a room of two walls) | a real C1; the `match` pattern `RPLIDAR model 0x4?` (no source gives the C1's own byte); the points per scan (the reader bins to 360 beams and gives no count) |
| The iPhone 15 Pro | the phone simulator (colour image 64 by 48) | a real phone; the LiDAR's range, error and field of view (Apple publishes none); the camera ruler's click precision; the phone's exposure |
| The VL53L8CX time-of-flight sensor | a fake sensor (8 x 8, 15 Hz) | there is no driver; no real sensor was read; per-zone status is not in the stream |
| The BNO085 | nothing: there is no driver | its panels say "no data: needs a BNO085 driver"; the fused outputs |
| The EV3 gyro's rate | nothing: its rate does not reach the reader | the time since reset; the reset button |
| The LEGO bricks (NXT, EV3) | the EV3 gate's fake hardware, a stand-in gate, MuJoCo for the ultrasonic only | any brick; colour, infrared and touch in any simulator (MuJoCo models none) |
| The real-brick sysfs reads | written from ev3dev's documentation (`driver_name`, `address` such as `ev3-ports:in4`) | a read on a brick; USB and Wi-Fi paths |
| `OUTPOST_HOST_TOKEN` over a non-loopback gate | a stand-in gate that asks for it in `hello` | a real gate bound beyond loopback |
| The remote entrance with real TLS and Caddy | a stand-in terminator that does no TLS; `test_entrance.py` | a certificate; Caddy running the example file; the log filter that drops `token`; any other machine opening a reader; a limit on wrong tokens (there is none) |
| `exposure_us` and `model_input` on devices | the fake gives both | the OAK's and the D435f's reads; the network's picture and its colour order |
| The Workshop in production | the deploy's smoke, which loads the pages | a real reader behind it (the container has never run one); the MCP server against an agent |
| Recording a reader's stream as a run | the fake device (RFC-0042 step 6) | sizes, compaction time and zstd on depth on the X3, whose data disk was 94 % full on 2026-12-22 |
| The navigator's face over a camera | `check_face` over the fake device | any camera; no launcher writes its config from a profile |

The simulated bench (`make test-bench-rig`) tests the simulated sensor against its page; its truth
has error 0, so it says nothing about a real sensor.

## Open items

1. **`make test-gate-mutants` fails on main.** The mutant "gyro sign flipped" names a text that
   `apps/ev3-gate/ev3_sim_mujoco.py` now has twice (the drive and the no-drive branch), so the
   runner stops before any mutant runs. The target is not in CI. A mutant list is a gate, so the
   change needs the operator's go. [OPEN-ITEMS](OPEN-ITEMS.md), the entry starting "`make
   test-gate-mutants` fails".
2. **The `remote_checks` wait for `/cam/depth` is measured, not explained.** The 30 s wait for the
   Observatory's run page failed on CI (twice at `11012f79`) and once locally at load about 30;
   measured 1.0 to 1.3 s at load 24 and at most 7.2 s at load 75 to 77. Next sighting: capture the
   page's request timings in the failing job. OPEN-ITEMS, "Measured, not explained (2026-12-23)".
3. **`make sync-sensor` has not run on `svc-1`.** The deploy moved the checkout to `14a612c0`,
   whose `libs/sensor` declares the `lego` reader. Nothing on production needs it yet (no
   production robot names a sensor page, no lock file changed), and it changes a production venv, so
   it is the operator's to approve. OPEN-ITEMS, "`make sync-sensor` not run on `svc-1`".
4. **Production has no units and no readers.** `svc-1`'s units file is 3 bytes
   (`/work/robotics-lab/data/state/workshop/units.json`), so the Workshop there lists nothing. Phase
   1 below fills it; Phase 2 decides where the readers run.
5. **From the truth pass** (this branch): the Workshop's container is deployed but has never run a
   real reader; only `robots/bench-rig` names a sensor page with a driver, so it is the only robot
   whose reader the host starts with `--gate`; a setting on a robot's reader is refused until a
   Workshop session holds the gate's lease as `workshop` (OPEN-ITEMS, the lease entry).

## Phase 1 of the operator's installation: the units file

A draft of 10 units is in this repository as
[`units-draft-2026-12-24.json`](units-draft-2026-12-24.json) (copied from the session's scratch
folder so it is not lost). It loads with the Workshop's own checker: `units.load_units` over
`sensors/` at `4213e94a` answered `OK 10 units`.

| Unit | Page | Where |
| --- | --- | --- |
| `OAK-1`, `D435F-1`, `LIDAR-1`, `PHONE-1`, `TOF-1`, `IMU-1` | `oak`, `d435`, `lidar`, `iphone15pro`, `tof`, `imu` | `desk`: "X3 or MBP, not yet set" |
| `NXT-US-1`, `NXT-COL-1` | `nxt-us`, `nxt-col` | `nxt-shooterbot`, ports 4 and 3 |
| `EV3-US-1`, `EV3-GYRO-1` | `ev3-us`, `ev3-gyro` | `ev3-base`, ports 4 and 2 |

The four LEGO units come from the robots' profiles (`sensors`, by port); the page was chosen from
the profile's kind, because the profiles do not name the model. No unit has a serial or firmware.

**To install it, once the operator says yes** (not run; production is the operator's):

```sh
cd /work/robotics-lab/data/state/workshop
cp -p units.json units.json.old-2026-12-24
cp <a checkout with this branch>/docs/wip/units-draft-2026-12-24.json units.json
```

The old file (3 bytes) is kept beside it. The Workshop reads the units file at each request, so no
restart is needed; I have not run this, and the draft is on this branch only until it is merged,
so the copy needs a checkout that has it.

**The operator's open questions, which change the draft:**

1. Which machine each USB sensor is on (the X3 or the MacBook): the six `desk` units say "not yet
   set".
2. The serials, and the firmware. A unit with no serial is "no reader" in the Live column; how a
   serial gets in at the first plug-in is RFC-0042's "Unit confirmation", which I did not run with
   this draft.
3. NXT port 3: colour or light. The draft says colour (`nxt-col`) because the profile's key is
   `colour`; the lab has an NXT light page too (`nxt-light`).
4. LEGO parts the profiles do not name: the draft has none for `ev3-track3r`, whose profile lists
   an infrared sensor on port 4 (`ev3-ir` has a page; the model is not named, so I did not guess),
   and none for the NXT touch sensor (`nxt-touch`) or the EV3's colour and touch sensors
   (`ev3-col`, `ev3-touch`), which have pages but appear in no profile. Say which are on the
   robots.

## Phase 2: where the readers run (not decided)

**The facts.** The USB sensors will be on the X3 and/or the operator's MacBook. Production's
Workshop runs on `svc-1` and talks only to readers on loopback: `seam.py`'s `require_loopback`
refuses any other reader address, and the remote entrance built on 2026-12-23 is view only
(ADR-0042's amendment: control stays on loopback, the control seam is never behind Caddy). So
`svc-1`'s Workshop cannot see a reader on another machine today.

**Option (a): a Workshop on each machine where the sensors are.** The X3 and the MacBook each run
`outpost-sensor serve` and `outpost-workshop serve` on loopback. No new code. Recordings go into
that machine's data folder, read by that machine's Observatory (RFC-0042 A6: one data folder per
machine). Each machine has its own units file, so the draft splits by machine. The remote entrance
(token, Caddy) can still let another browser watch, view only.

**Option (b): a control link from `svc-1` to readers on the X3 or the MacBook,** behind the
token. It needs the entrance extended beyond view only: the control seam (JSON-RPC) reachable
through TLS, `require_loopback` replaced by a list of allowed remote readers, the Workshop's
reader proxy and its POSTs authenticated to them, and the lease rule decided for settings and
recordings that start from another machine. It reverses the operator's decision of 2026-12-23
that remote use is view only, and it has the token and TLS paths that nothing has run yet.

**Recommendation: (a).** The first runs on real devices need hands at the device (plugging in,
holding a unit still, a ruler, a target), so the person is at that machine anyway. (a) needs no
code and exposes no control port; (b) adds a network-reachable control path before any device has
been read once, and its first test would be TLS and Caddy, which are themselves unrun. The price
of (a): no single Inventory across machines, and each machine needs the repository, a `libs/sensor`
venv and the SDKs. Revisit (b) when a second machine's sensors have to be driven from `svc-1`.
**This is a recommendation, not a decision: the operator has not decided it.**

## What the operator must do, in order

1. **Answer the Phase 1 questions** (machine, serials, NXT port 3, the LEGO parts) and **say yes
   to the install** of the units file.
2. **Decide Phase 2 (a) or (b)** (not on the list I was given, but the machine for each device
   follows from it, so it comes before the plugging in).
3. **Plug in the devices** on the chosen machines. `make sync-sensor` on each machine that runs a
   reader (the one on `svc-1` is open item 3).
4. **Approve the SDK dependencies.** `libs/sensor`'s optional extras pin `depthai==3.13.0`
   (`oak`) and `pyrealsense2==2.59.2.11152` (`realsense`, Linux only). Neither is installed by
   default; installing them is a scope decision (AGENTS.md section 1).
5. **d7 and d8 of the integration plan.** OPEN-ITEMS ties them to the Workshop holding a gate's
   lease and to a profile naming a sensor page with a driver; RFC-0043 and the viewer plan tie d7 to
   the LEGO profiles not being edited. The integration plan itself is not in the repository, so I
   cannot say what d8 asks. Naming `ev3-us` in `robots/ev3-base`'s profile changes its checksum and
   marks its verified MuJoCo status stale until `make test-core-path ROBOT=ev3-base ENV=mujoco
   VERIFY=1` is run (the operator's).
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

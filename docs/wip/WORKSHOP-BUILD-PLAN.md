# The Workshop and the viewer: the build plan

**Status:** a draft for the operator, 2026-12-16. **Built (2026-12-16, main at `03c4711a`):** the
MVP, V1 to V4, V5a, V6 and V7, in `libs/sensor`, `libs/web/viewer`, `apps/workshop` and `sensors/`,
with the review's fixes A1 to A8 and B1 to B8 ([the findings](WORKSHOP-REVIEW-FINDINGS.md)); "Where
each step stands" below gives the commits and the gates. **Not built:** V5b and V8 to V10, and the
platform plan's integration. **No step's "done when" is met yet**: nothing has run on a real
camera, and Lichtblick was never opened against the reader or a recording. It turns
[PRD-007](../prd/PRD-007-workshop.md), [RFC-0042](../rfc/RFC-0042-the-workshop.md),
[RFC-0043](../rfc/RFC-0043-sensor-profiles-and-units.md) and
[ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) into steps that stand the Workshop up. It covers
the **new code** (the sensor reader, the viewer component, the Workshop app). The refactor of the
existing platform that these need (the run format, the runner's merge, the host service, the
Observatory, Mission Control) is the robotics lab session's plan,
[VIEWER-PLATFORM-PLAN](VIEWER-PLATFORM-PLAN.md) (on main, 646a036b); the two are ordered together in
"Interlocks" below.

## The goal of the first part

The operator's daily tool first (PRD-007 goal 6): the D435f and the OAK-D Lite on the X3, seen live
in the Workshop's viewer from a browser on the Mac, adjusted, recorded as runs the Observatory
opens, then benched. Simulator benches, fitting and proposals follow.

## A decision for the operator: the order

[The Workshop plan](WORKSHOP-PLAN.md) (accepted 2026-12-09) orders Phase 0 (sensor pages, units,
the inventory, read only), Phase 1 (MuJoCo benches for the ultrasonic and the lidar), Phase 2 (live
mode, the cameras first). Its prerequisites are met: RFC-0040 S4 and S6 are built (2026-12-10).

**Decided (the operator, 2026-12-16): the viewer first.** Phase 0 stays, but the cameras' live
viewer (Phase 2's first part, W2a and W2a+) comes ahead of Phase 1, because the cameras are on the
desk, the lidar is on order, and the viewer is the tool the operator asked for. Phase 1's
simulator benches follow, starting with the depth camera's wall bench.

**Released, in parallel (the operator, 2026-12-16):** "the Workshop now goes in parallel with B2,
D and E, and later we integrate." [MACRO-PLAN](MACRO-PLAN.md) had it in phase F, after E. So the
MVP is built now as new code that changes nothing on the core path: new packages and files only
(`outpost_sensor`, `libs/web/viewer`, `apps/workshop`), no edit to `libs/runfile`, the runner, the
host service, the Observatory or Mission Control. The platform plan's steps, which do change those,
stay in MACRO-PLAN's queue and are the later integration. Built on a branch of its own, so the
core-path work on `main` is not disturbed.

**A Workshop MVP on its own first** (the operator, 2026-12-16: "why V5 before we make the
Workshop MVP on its own?"). The MVP is V1 to V4 with V5a, V6 and V7: the Workshop, the reader and
the viewer standing alone, recording to local files. Joining the Observatory and the run store
(V5b) waits for the platform plan and comes after the MVP.

**The Mac first, while the operator travels** (2026-12-16: only the laptop and the cameras, no
access to plug them into the X3 for four to five days). ADR-0042 decision 3 allows a reader on the
Mac; it comes first now. The code is written and tested here with fake devices; every live check
runs on the Mac, the reader on `localhost`, the standalone page or the Workshop on the same
machine, so no TLS is needed yet (a `localhost` page is a secure context). On macOS the RealSense
needs `sudo` and its official Python binding has no macOS wheel (see the cameras' notes); the OAK
needs neither, so the OAK leads on the Mac and the D435f follows. This session cannot reach the
Mac; the operator runs the live commands there and pastes the output (the operator, 2026-12-16).

## Steps

Each step: what, where, its gate, what it waits on, and when it is done. "Approval" means a new
dependency named with its version for the operator's go (AGENTS.md: no new dependency without it).

| # | Step | Where | Waits on | Done when |
| --- | --- | --- | --- | --- |
| V1 | **Sensor pages and units, the minimum** (W0a, cameras first): RFC-0043's schemas for `sensor.json` and the units file; ~~the sixteen ids~~ (dropped by the operator, 2026-12-16: pages are added as hardware comes); the pages `oak` and `d435` from the 2026-12-09 research and the facts read on 2026-12-15 (baselines, FOVs, firmware); the units file with the two cameras (serials, firmware, factory calibration hashes) | `sensors/`, the schemas in `apps/workshop` until integration moves them to `libs/runfile` (RFC-0043 is Proposed), the units file in the Workshop's state folder | — | the schemas validate both pages and the units file in CI; the Workshop reads them |
| V2 | **The sensor reader, desk mode** (ADR-0042 decisions 3, 4, 7): `outpost_sensor` with a RealSense and a depthai driver; device list with identity, link (USB speed, port path, hub), firmware and the calibration's hash; start and stop named streams; the `/stats` channel (rate, drops from sequence numbers, fill); the control seam (JSON-RPC, `hello`); the browser face (Foxglove WebSocket, protobuf); `outpost-sensor serve` | `libs/sensor` (package `outpost_sensor`), its own uv project and venv | approval: pyrealsense2, depthai, the Foxglove WebSocket server, protobuf | on the Mac, the OAK-D Lite's (then the D435f's) depth and colour seen live through the reader, first in Lichtblick (a ready-made viewer that reads the Foxglove stream, so the reader is proven before V3 exists); tests with a fake device (no hardware in CI) pass; `make check-boundaries` with the new row |
| V3 | **The viewer component, first version** (ADR-0042 decisions 1, 6, 8, 10): depth colourised with a range control, colour, the point cloud on the 3D stage, the header (identity, link, firmware, calibration), stats and drops; the live source (`wss://`, token); `outpost-sensor view`, the standalone page | `libs/web/viewer` | V2; approval: a protobuf decoder, vendored; the TLS path decided (reader TLS or a `tailscale serve` path) | the operator sees both cameras in the Mac's browser from a reader on the same Mac; a headless test draws a recorded fixture |
| V4 | **The Workshop app, the skeleton** (W0b): the process behind the origin at `/workshop/`; Inventory and Sensors read only, from V1; the Workshop API and its MCP (seam 21); a unit's page with the viewer and the controls (streams on and off, driver settings, presets saved by checksum); unit confirmation by serial; the calibration and firmware checked against the unit record, the unit marked stale on a change (RFC-0042 section 3.4) | `apps/workshop`, `apps/workshop/CONTRACT.md` | V1 to V3 | the operator opens a unit, changes the D435f's preset and sees the effect; a changed calibration shows the unit stale |
| V5a | **Record and Snapshot, local** (PRD-007 FR10): the reader records the streams the viewer shows to an MCAP file in the machine's **recordings folder** (RFC-0042 section 3.5, "Where sensor streams are written": one per-machine setting, any folder, a default in the state folder), decimated, with a 5-minute cap, with the unit, link, settings and calibration in its header; the viewer replays it; Lichtblick opens it | `outpost_sensor` (recorder), `libs/web/viewer` (a file source), `apps/workshop` | V4 | a recording of each camera replays in the Workshop's viewer and opens in Lichtblick |
| V5b | **Recordings as runs** (RFC-0042 section 3.5 `explore`): the same recording written as an `explore` session in the run store, listed and replayed by the Observatory. After the MVP | `outpost_sensor`, `apps/workshop` | V5a; the platform plan's run format and Observatory steps | a recording lists and replays in the Observatory with its identities **Redesigned 2026-12-22 (decided, not built): a recording is a run from the start, written by the reader into the data folder; the steps are in [RFC-0042's amendment](../rfc/RFC-0042-the-workshop.md#amendment-of-2026-12-22-a-recording-is-a-run-from-the-start-v5b-redesigned); the wording of this row is superseded.** |
| V6 | **Learning the camera** (FR10): each control explained with its source; live numbers at a picked point or region; before and after with the difference; notes kept with the recording | `libs/web/viewer`, `apps/workshop` | V4 | the operator changes the D435f's laser power and reads the fill rate's change in numbers |
| V7 | **Detection in the viewer** (FR10, R17): the OAK's on-device model, named by checksum, boxes and distances, the threshold; `/detections` recorded | `outpost_sensor` (depthai driver), `libs/web/viewer` | V4, V5a | the OAK's detections over its colour, recorded and replayed |
| V8 | **The wall bench, live** (W1b's minimum, W2a): the bench file (truth `tape` ±2 mm, steps 0.3 to 3 m and the textured surface, gap rules, score); `baseline` sessions for both cameras; the factory against the recalibrated OAK (R6) | `sensors/benches/depth/`, `apps/workshop` | V5b | stage 4 (live baseline) for both cameras; the report per step; the wall test of [Day 1](DAY1-1-CAMERAS.md) done |
| V9 | **The depth camera in MuJoCo** (W1a, W1c): `libs/sensorsim`'s depth adapter (stereo error by distance from the unit's baseline and focal length, holes, MinZ, the projector term), its conformance test, the wall bench's stand scene; `lab-bench`; the renderer probe (`needs_render`) | `libs/sensorsim`, `libs/runner`, `scenes/` | V1, V8; the platform plan's host service and simulated-face steps | stages 2 and 3 for both cameras; the same bench side by side, simulator and live, in one viewer |
| V10 | **Fit, confirm, propose** (W2b, W2c): fit the adapter's terms from three sessions, a held-out session, a `sim.mujoco` and a `driver` proposal file | `apps/workshop`, `libs/sensorsim` | V8, V9 | stage 6 for one camera with its evidence on the sensor page |

### Where each step stands (2026-12-16, main at `03c4711a`)

Three parts per step: the code merged (the commits), gated locally and in CI (which targets), and
whether the "done when" above is met. Gates: `make test-sensor` and `make test-workshop` are in
`ci-fast`; `make test-viewer-pages` and `make test-workshop-pages` are in `ci` and the CI pages job
since `03c4711a`; `make test-web` (in `ci-fast`) holds the viewer's import rule. The `ci` run of
`03c4711a` was in progress when this was written, and I did not re-run the gates for this
document.

| # | Code merged | Gated | Done when met? |
| --- | --- | --- | --- |
| V1 | `fa5fdf46`; `driver` and `match` in `066f570f`; two pages (`oak`, `d435`); the sixteen ids are dropped (the operator, 2026-12-16) | `test-workshop` | **No.** Validation is Python rules; the JSON Schema files the row names are not built |
| V2 | `0b52f472`, `de61673e`, `420cf93c` (wired into `ci-fast`), `066f570f` (capabilities and typed settings), `9f50d546` (`outpost-sensor check`) | `test-sensor`; `check-boundaries` has the row with an empty allowed set | **No.** Needs the OAK on the Mac, seen in Lichtblick; the drivers have not touched a camera |
| V3 | `87ab13fc`, `984a8f74` | `test-viewer-pages`, `test-web` | **No.** Needs both cameras in the Mac's browser; drawn from a fake 64 x 48 camera only |
| V4 | V4a `a5e86a9b`, `7e5a8275`; V4b `2a6f181a`; `eac7502c` (Re-record from the device) | `test-workshop`, `test-workshop-pages` | **No.** Needs the operator to change the D435f's preset on a unit and see a changed calibration shown stale; the stale check ran on fixtures only |
| V5a | `02612837`, `be2b3b2b` | `test-sensor`, `test-workshop`, `test-viewer-pages` | **No.** Needs a recording of each camera replayed and opened in Lichtblick; fake frames only |
| V6 | `2b05a4d1`, `8e2f2051` | `test-workshop-pages`, `test-viewer-pages` | **No.** Needs the D435f's laser power changed on the X3 and the fill rate read |
| V7 | `95101a7b`, `ab5683be` | `test-sensor` (`test_detections`), `test-viewer-pages` | **No.** Needs the OAK's detections over its colour, recorded and replayed; the pipeline cannot be built without a device, so the chip's path is unrun |
| V5b, V8 to V10 | not built | none | No |

**Later, in this order unless the operator says otherwise:** the RPLIDAR C1 when it arrives (a
`scan` driver in the reader, the scan panel, its MuJoCo fan); detection benches (W2e); the LEGO
sensors through the connector (W2a's second half); Mission Control's robot view (after the platform
plan's Mission Control step); the bench case from the Observatory (W2d); the Body inspector (W3).

## Interlocks with the platform plan

With [VIEWER-PLATFORM-PLAN](VIEWER-PLATFORM-PLAN.md) (the robotics lab session, 2026-12-16; its
order 1, 5a, 2, 3, 4, 5b, 6, with 7 alongside; its steps queued behind Gate C, B2, D and E):

- **The MVP (V1 to V4, V5a, V6, V7) needs nothing from it** and touches none of its files.
- **V3 is its step 5a**, and is built here, in the MVP, as new files: the component is written
  first, on its own tests and fixtures, not from the Observatory's code (the Observatory's raw
  frame draws one rectangle per cell, which at 848 x 480 is about 400,000 draws a frame). Its
  draw rules are part of the contract: one texture upload per image, one buffer per point cloud,
  a slow frame dropped. Its page tests are `test-viewer-pages`. Until step 1 lands, V3's fixtures
  come from the reader's own recordings (V5a), with the Foxglove schemas `runfile` already locks.
- **V5b needs** its step 1 (the run format's schemas and channels) and step 5b (the Observatory's
  seek path).
- **V9 needs** its steps 3 and 4 (the host service starting programs; the simulated face).
- **Integration** is its steps 1, 2, 3, 4, 5b and 6 in its order, after the MVP; nothing in the MVP
  waits on Gate C or the runner's merge, since desk units record their own files.

## Dependencies to approve

| Dependency | Where | Step |
| --- | --- | --- |
| `pyrealsense2` (Linux wheel) | `outpost_sensor`'s venv | V2 |
| `depthai` (3.13.0 seen on 2026-12-15) | `outpost_sensor`'s venv | V2 |
| a Foxglove WebSocket server for Python | `outpost_sensor`'s venv | V2 |
| `protobuf` (Python) | `outpost_sensor`'s venv (the run format already writes protobuf) | V2 |
| a protobuf decoder for the page, vendored | `libs/web/vendor` | V3 |

Versions are named in each step's change for the go; none is installed by this plan.

## How each step is checked

- No hardware in CI: the reader's drivers have a fake device, **synthetic** (the operator,
  2026-12-16: it stays synthetic until a fixture is recorded from a real camera; then it replays
  that fixture; the plan's earlier "replays a recorded fixture" is not built); the live checks on
  the X3 are run by hand and recorded in the step's change.
- The viewer's page tests are separate from Mission Control's `test-control-page` at first
  (the robotics lab session, 2026-12-16).
- Docs for each step: `make docs-validate`; imports: `make check-boundaries`; every push:
  `make ci-fast`.
- No step moves a robot's behaviour until V9 changes nothing the navigator reads; a step that does
  (a reader on a robot) gets the before and after comparison of AGENTS.md rule 5.

## Not covered

- The platform refactor (the other plan).
- Estimates of effort: not made.
- The TLS path for the browser face and depth compression: open in ADR-0042, decided at V3.
- The Mac reader: the same program, if the operator wants it later.

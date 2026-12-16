# ADR-0042 — One sensor viewer: four layers, one sensor reader with two faces, a Foxglove stream, four places to view

**Status:** Accepted, 2026-12-16, by the operator, after two advisor reviews and the robotics lab
session's review ([the record](../wip/WORKSHOP-FROM-THE-VIEWERS.md#adr-0042-reviews)). Choices
marked "(the operator)" were the operator's own; the rest were proposed and accepted with the ADR.
Amends [ADR-0002](ADR-0002-viewers-rerun-and-lichtblick.md) decision 5,
[ADR-0005](ADR-0005-miniview-api-live-from-the-start.md)'s alternative on the Foxglove WebSocket
protocol, and limits [ADR-0038](ADR-0038-apps-on-one-platform.md) rule 5 for sensor streams.
Decides the direction of an amendment to [ADR-0022](ADR-0022-the-truth-rule.md) decision 3, to be
written after Gate C closes (decision 9). Nothing here is built.
**Date:** 2026-12-15, revised 2026-12-16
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
(ADR-0001, ADR-0007; `libs/runfile/src/runfile/wire.py`); the Observatory drawing depth and point
clouds with three.js (ADR-0003; `apps/observatory/web/three/`); one 3D stage (`libs/web/stage`,
ADR-0021); the navigator's camera seam (seam 7, `CAMERA_CONTRACT`: `hello`, `camera.info`,
`camera.detect`), served in the simulator by the runner from the truth (`outpost_runner.camera`)
and, per `navcore/camera.py`, "on a real duck … the camera's detector".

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
     by `terminate()` with the exit test that waits for every thread. It runs on the machine the
     device is plugged into, so that entry's `host` is that machine's service. For a `real` robot it
     is the first program the `real` driver starts, and it takes **no simulator lock**.
   - **On the desk** `outpost-sensor serve` runs on the machine with the device (the X3 first, the
     Mac later if wanted, the operator); the Workshop's installation names its address.
   - **Addresses** come from the host service or the installation only; there is no default port,
     and its tests take free ports.

4. **Two faces.**
   - **The navigator's face** is seam 7: JSON-RPC, `hello` with `CAMERA_CONTRACT`, `camera.info`,
     `camera.detect`; detections and derived values, never raw frames. It is a host-kind socket
     handed to the payload as one of the robot's sockets (ADR-0022 decision 1). In a simulator the
     runner's `outpost_runner.camera` *is* this face, host-side, under the truth token; a simulated
     sensor never runs in the payload. No second path.
   - **The browser's face** is the Foxglove WebSocket protocol (the operator), protobuf-encoded as
     the record is (ADR-0007), so Lichtblick shows a live sensor and a recording is what the stream
     carried. It is reached over TLS (`wss://`): either the reader carries TLS or a `tailscale serve`
     path reaches it (open; the builder picks with the operator). Loopback by default; a token in an
     `OUTPOST_*` variable, beyond loopback only with it, as ADR-0040 decision 11's pattern.

5. **Streams go from the reader to the page directly (the operator).** Mission Control gives its
   page the reader's address as it gives `host` in `GET /robots/{id}/environments`, and never carries
   frames. A missing or unreachable address leaves the robot listed with the reason; it never stops
   Mission Control. No app forwards a stream (the Workshop and the Observatory included). This limits
   ADR-0038 rule 5 (one origin) for sensor streams only. Mission Control's page loads the viewer and
   three.js only when it is opened (ADR-0021 decision 3).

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

   | Old channel | Read as |
   | --- | --- |
   | `/depth/raw` (with `/depth/status`, `/miniview/depth_frame`) | the duck's ToF depth frame |
   | `/depth` | the duck's points |

9. **Who writes, and what a goal run keeps.**
   - **Direction decided now:** each source program writes its own part; the runner is the official
     run's one writer, merges the parts by wall-clock log time (a sensor's own clock is a field,
     never the log time), adds truth to the payload's ticks only, cuts a reader's stream at its own
     goal boundaries, and remaps channel and schema ids. A reader's records never carry truth.
   - **After Gate C closes** (the robotics lab session: Gate C validates `TruthCopy` as built): the
     formal amendment of ADR-0022 decision 3, and the runner's change (a second follower merged by
     log time; today `TruthCopy` follows one source at a time, `libs/runfile/src/runfile/truthcopy.py`).
   - **A goal run keeps:** every `camera.detect` answer the navigator used, at the rate it used it;
     stats always; frames decimated to a few a second, the rate written into the run's conditions;
     the full stream only on request, with a duration cap, under the existing retention.
   - **On the desk** the reader's recording is a Workshop session (role `explore`, RFC-0042).
     The standalone page does not record.

10. **The component's contract** is `libs/web/viewer/CONTRACT.md`: a page gives it an element, a
    source (live: a `wss://` URL and token; recorded: a run key and playhead through the
    Observatory's API) and whether controls are on. Three.js vendored, no build step; it renders
    headless for bench reports (ADR-0003). Its page tests are separate from Mission Control's at
    first.

11. **Boundaries** (`make check-boundaries`): `libs/web/viewer` imports nothing from an app;
    `outpost_sensor` may import `runfile` and `robotgate` only; `navcore`'s and `outpost_host`'s
    allowed sets stay as they are, which keeps the reader out of the navigator and the truth out of
    the reader.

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

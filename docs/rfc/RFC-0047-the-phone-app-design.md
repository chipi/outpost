# RFC-0047: The phone app: design

**Status:** Accepted by the operator, 2026-12-20 (scope and the six decisions); steps P-0 to P-6 built
(the wire's `status` type and the golden files; the app's project, wire codec, server, capture,
motion source and status model, tested in the iOS simulator only); nothing has run on a phone.
The reader's side is built (RFC-0046, IP-1 to IP-2c).
**Date:** 2026-12-20
**Builds on:** [RFC-0046](RFC-0046-bring-your-own-sensor.md) (amendment of 2026-12-20, "The iPhone
as a sensor": the decision to write our own app, its wire and its channels),
[ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) (the three channels),
[RFC-0039](RFC-0039-lego-sensor-kits.md) (section 2.5: the phone as truth; section 5: the Jetson),
[ADR-0022](../adr/ADR-0022-the-truth-rule.md) (the truth rule).

The operator's words (2026-12-20): "Minimal, but cool and world class ... think of this as a
possible future onboard computer as well, so create some design space for evaluation." The design
is the MVP; section 9 is a design space, not a decision, and adds one hook: telemetry (4.3).
The operator's six decisions of 2026-12-20 are in
[PRD-008](../prd/PRD-008-the-phone-app.md), "Decided 2026-12-20".

Facts cite their file; an Apple fact not tried on the phone is marked **not tried**.

## 1. Motivation

RFC-0046 decided to build the app. Open is how to make it small, steady and honest, and what it
must report so that "could the phone be the robot's computer?" has data. The wire
(`apps/phone/WIRE.md`), the driver (`libs/sensor/src/outpost_sensor/drivers/iphone.py`) and a
Python phone simulator (`libs/sensor/tests/phone_sim.py`) are built and tested against each
other; the app is the one party not written.

## 2. What the reader already expects

From `drivers/iphone.py`, `phonewire.py` and `phone_sim.py` (read 2026-12-20):

- A WebSocket server on the phone at an address the operator gives (`--serial HOST:PORT`); no
  discovery.
- `hello` first, with `wire` 1, `platform`, `model`, `os`, `app`, and `streams` giving `hz` and, for
  images, `width` and `height`. A `wire` other than 1 closes the connection.
- Nothing sent until the reader sends `{"start": [types]}`; unknown or unsupported types are
  answered `{"error": ...}` and nothing is applied.
- `seq` per type, from 0, reset on a new start; a gap is a drop. `t_ns` is the phone's monotonic
  clock, one clock for all types.
- The reader publishes a pose only while its state is `normal`; others are counted and withheld
  (`libs/sensor/CONTRACT.md`).
- No reconnect in the driver (`libs/sensor/CONTRACT.md`): the app accepts a new connection at any
  time. The simulator's rates (33, 100 and 50 Hz, `phone_sim.py`) are not the phone's.

## 3. Proposal: the parts

SwiftUI for the one screen. Four components, each behind a protocol so the wire encoder and the
policies are testable without a phone:

| Part | Does | Apple API (all **not tried** here) |
| --- | --- | --- |
| `CaptureSession` | ARKit world tracking with scene depth; delivers colour, depth, confidence, intrinsics, pose per frame | `ARSession`, `ARWorldTrackingConfiguration`, `frameSemantics` `.sceneDepth` |
| `MotionSource` | the IMU at its own rate | Core Motion `CMMotionManager` device motion |
| `WireServer` | accepts one reader, sends binary messages, receives control text | Network.framework `NWListener` with `NWProtocolWebSocket` |
| `StatusModel` | the numbers on the screen and in `status` | `ProcessInfo`, `UIDevice`, Mach task info |

Rules:

- **One clock.** Every message's `t_ns` is the monotonic uptime clock in nanoseconds: ARKit's
  `ARFrame.timestamp` and Core Motion's `timestamp` are seconds on the same uptime clock per
  WIRE.md, converted once in one function. The app never uses wall time. Whether the two share the
  clock on the 15 Pro is the first on-device check (RUNBOOK section 7, item 4).
- **One reader at a time.** A second connection is refused: simple drop policy (section 5) and the
  MVP's only access control (section 7).
- **Streams are demand-driven.** Nothing is captured or encoded for a stream that is off, and none
  is on at launch: only the reader starts or stops one, the screen has no switches. ARKit runs
  while colour, depth, confidence or pose is on; Core Motion while `imu` is. Depth, IMU and pose
  rates are what ARKit and Core Motion give, reported in `hello`; colour is the default of 5.1.

## 4. The wire

### 4.1 No change for the four sample types

`color`, `depth`, `depth_confidence`, `imu` and `pose` are as `apps/phone/WIRE.md` has them. The app
encodes them; the Python codec (`outpost_sensor/phonewire.py`) is the reference.

### 4.2 Changes needed, listed

One change, agreed by the operator (PRD-008 decision 6), made in step P-0:

- **A new type `status`**, no payload, startable like the others, so a reader that never starts it
  never sees it. About 1 Hz. Fields: `thermal` (`nominal`, `fair`, `serious`, `critical`),
  `battery` (0 to 1 or `null`), `charging` (bool), `cpu_pct` (the app's process, 0 to 100 per core
  summed, a number), `streams` (per stream, the measured rate and the drop count), `tracking`
  (the pose's state, so it is known when no pose is sent). It is additive and `wire` stays 1, but
  the codec rejects an unknown type today (`phonewire.py`, "unknown type"), so the codec and the
  simulator change in the same step (P-0). Without it the evaluation would read the screen by eye,
  losing the hour-long record section 9 wants.

Nothing else in the wire changes in the MVP. Colour's size and rate cannot be asked for: `start`
takes types only (WIRE.md). Step P-8, after the MVP, adds an optional per-type request.

### 4.3 Telemetry, why it is in the MVP

Section 9's questions (headroom while streaming, heat over an hour, battery drain) cannot be
answered afterwards from a phone that did not record them, and the lab's reader already records
what it receives. `status` costs a few hundred bytes a second. This is the only hook the design
space adds to the MVP.

**The status is recorded (accepted by the operator, 2026-12-20; ADR-0042's second amendment).** The
reader publishes each `status` message as the channel `/<name>/phone_status`
(`outpost.PhoneStatus`) and its recorder writes it with the streams, so the hour-long record of
section 9 is made by the reader and not by reading `streams.list`. It is no stream the operator
switches: it follows the streams, as the first stream starts it and the last stops it. Built
2026-12-20 against the phone simulator (`libs/sensor/CONTRACT.md`, "The phone's status"); the app
that sends it is P-6.

- `thermal`: `ProcessInfo.thermalState`
  (<https://developer.apple.com/documentation/foundation/processinfo/thermalstate>); `battery`,
  `charging`: `UIDevice` battery monitoring; `cpu_pct`: the process's CPU time over wall time from
  Mach `task_info`. All **not tried**.
- `cpu_pct` is the app's own, not the phone's total, and says nothing of the GPU or the Neural
  Engine; the evaluation may need Instruments on the Mac (section 9).

## 5. Threading and back-pressure

The rule: **ARKit's delegate and Core Motion's handler never wait on the network.** The delegate
copies what it needs (it must not retain the `ARFrame`, which holds a pool buffer ARKit reuses; not
tried) and returns.

| Stream | Policy when the reader is slow | Why |
| --- | --- | --- |
| `color` | drop the oldest, keep the newest frame | a late image is worthless; JPEG cost is spent only on frames that will be sent |
| `depth`, `depth_confidence` | same, and the pair is dropped together | the confidence's `t_ns` equals the depth's (WIRE.md) |
| `pose` | keep the newest | each pose is a full state |
| `imu` | a ring of a few hundred samples; drop the oldest when full | an integrator wants every sample, so the loss is counted and visible in `seq` |
| `status` | keep the newest | a state |

- A drop is a gap in `seq` (WIRE.md); the app also counts drops per stream for the screen.
- The send queue is bounded by bytes. `NWConnection.send` has a completion; the next message of a
  stream is not handed over until the previous one completed (**not tried**: Network.framework's
  behaviour with many outstanding sends).
- Depth and confidence are small (256 x 192 by a third-party document, RFC-0046 I2; Apple's pages
  read give none), so they are sent raw. Colour is the load.

### 5.1 JPEG on the device

Colour is encoded on a background queue, one frame at a time, at a fixed quality
and the chosen default size, about 640 x 480 at 15 Hz (PRD-008 decision 4; chosen, not measured).
Candidates: Image I/O's `CGImageDestination` or `CIContext.jpegRepresentation`.
**Which is faster and cooler on the 15 Pro is not known**; P-4 measures both.
A frame arriving while one is encoding is dropped, not queued.

## 6. Power, thermal and lifecycle

- **Foreground only.** ARKit is interrupted in the background (RUNBOOK section 6, citing Apple's
  `sessionWasInterrupted`, **not tried**). The app is not designed to stream locked or backgrounded.
- **Keep awake** while streaming: `isIdleTimerDisabled` (RUNBOOK 6); its cost is unknown.
- **Interruption.** On `sessionWasInterrupted` the app keeps the connection, sends one `pose` with
  `tracking` `not_available`, says so on screen, and resumes on `sessionInterruptionEnded`.
- **Thermal.** The app reports and shows `thermal`; at `serious` it warns and changes nothing, since
  a surprise change of rate on a robot corrupts a run. Whether it should lower rates waits for E2
  (section 9). Apple's guidance on reducing work at `serious` is **not read here**.
- **Connection loss.** The server keeps listening. A new reader gets a fresh `hello` and its
  streams start off.
- **Local network permission:** the first connection may need a prompt accepted (RUNBOOK 4, **not
  tried**).

## 7. Security

Today: plain `ws://` on the local network, no authentication, one reader at a time. Anyone on the
same Wi-Fi who learns the address and port can start streams and read the phone's camera and LiDAR.

Minimal mitigations, from smallest:

| Option | What | Cost |
| --- | --- | --- |
| A | none beyond one reader, the streams being visibly on (a screen indicator), and the system's own camera indicator | nothing; accepts the risk |
| B | a pairing code on the screen, sent by the reader as the first control message; the wire and the driver change | one field, one reader flag, a code shown |
| C | TLS with a pinned certificate | the reader and the app both change; certificates to manage |

Decided (PRD-008 decision 3): A for the MVP, at the desk on home Wi-Fi. B is required before the
phone goes on a robot; step P-6b is that gate.
The iOS local-network prompt consents the app, it does not authenticate
readers.

## 8. Testing

1. **The wire encoder, in Swift.** The encoder is a pure function from a sample to bytes. Its unit
   test compares bytes with **golden headers** from the Python codec: P-0 adds a small script and
   a folder of files (one header-and-payload per type) generated by `phonewire.py`, checked in,
   and a Python test that the codec still produces them. The Swift test reads the same files.
   No golden files exist today; this is new, small work.
2. **The policies** of section 5, in Swift, with a stalled fake connection: the delegate returns
   in a stated time and the counts are right.
3. **The reader's side, no phone:** `make test-sensor`.
4. **On the device:** `outpost-sensor check --device iphone --serial HOST:PORT`, then the units
   and frames check (RUNBOOK section 7, item 4), then the hour (section 9 measures).
5. **ARKit** is device-only (RUNBOOK section 7, item 2); UI and server logic run in the
   simulator. Nothing "works" until it has run on the phone (RUNBOOK section 9).

## 9. Design space: the phone as an onboard computer (for evaluation, not decided)

Could the phone be a robot's computer, not only its sensor? Nothing here is decided, and only
`status` (4.3) enters the MVP.

### 9.1 What could run on the phone

| Candidate | Notes | State |
| --- | --- | --- |
| On-device detection (Core ML) | a model on the Neural Engine; pairs with the Workshop's detection (PRD-007) | not tried |
| Mapping from ARKit's mesh or depth | ARKit's scene reconstruction exists on LiDAR devices | not tried |
| The navigator (`navcore`) | Python; no port to iOS exists | not tried |
| The gate (the robot's socket server) | needs a link to the robot's motors (9.2) | no link known |

### 9.2 What limits it

- **No wired link to a LEGO brick.** The phone has no USB host for a brick in the way the lab's
  machines have (the NXT and EV3 are wired or paired today by `libs/legoconnect`). Bluetooth LE to
  an EV3 or NXT from iOS is **unverified**: LEGO's bricks use classic Bluetooth, and iOS exposes
  classic Bluetooth serial only to MFi accessories; neither fact was checked here.
- **Thermal and battery.** ARKit with LiDAR is expected to heat the phone; how fast, and what iOS
  then does to the rates, is unmeasured. The phone's battery is also the robot's, and its drain
  with ARKit is not verified (RFC-0046, "Not verified").
- **Background rules.** iOS stops ARKit in the background (RUNBOOK section 6): the screen stays
  on and the app foremost.

### 9.3 What it would change in the lab's core model

- **Where the payload runs.** The navigator today runs in `outpost-runner referee` on a machine; a
  phone-run navigator would be a payload on a different host, in ADR-0022's terms (a payload gets
  the robot's sockets and a goal, nothing else). That is a host kind and a seam, not a rewrite
  (RFC-0021, RFC-0028), but only if the phone can reach the robot's gate.
- **ADR-0022.** A phone that both measures (the pose) and decides is no longer a reference only;
  RFC-0046 I3's four conditions would have to be met first.
- **Learned controllers.** Simulator only until the real-robot safety review (ADR-0028 decision 6),
  so a Core ML controller on a real robot is out until then.
- **The host service** gives a robot's gate and referee addresses (`AGENTS.md`); a phone-hosted
  payload needs a host kind that says where it runs. None exists.

### 9.4 Against the Jetson Orin Nano Super

The operator has the developer kit (RFC-0039 section 5, "The Jetson"). That section's
recommendation is the desk first, as the cameras' host, and on a robot only after a weight and
tipping check; it calls the kit several times a Pi 5's weight and power (not measured).

| | Phone | Jetson Orin Nano Super |
| --- | --- | --- |
| Sensors | LiDAR, camera, IMU, pose built in | cameras attached, no LiDAR or pose |
| Compute | a mobile SoC with a Neural Engine; no CUDA | an NVIDIA GPU; CUDA, ROS 2 images (`docs/wip/DAY1-3-JETSON.md`) |
| Robot link | none known (9.2) | USB, GPIO, Ethernet |
| Software | Swift, Core ML, no Python | Ubuntu, Python, the lab's code |
| Weight, power | about 187 g, own battery | several times a Pi 5's, not measured |
| Own battery | yes | no |

Reading: the phone as a sensor is clear, as a brain unproven; the Jetson fits the core model's
shape today (a Linux host). A comparison to evaluate, not a finding: no compute cell was measured.

### 9.5 The measurements that would decide it

Each is an experiment the MVP makes possible; the app only reports, and the reader records.

| # | Measurement | What the MVP provides |
| --- | --- | --- |
| E1 | CPU headroom while streaming all four streams | `cpu_pct` in `status`; Instruments on the Mac for GPU and Neural Engine |
| E2 | Thermal state over an hour on a robot, screen on | `thermal` in `status`, with `t_ns`, recorded by the reader (the `/<name>/phone_status` channel, built 2026-12-20) |
| E3 | Latency phone to reader, and to a robot's gate | `t_ns` against the reader's clock (needs an offset method, below) |
| E4 | Battery drain over an hour | `battery` and `charging` in `status` |
| E5 | Rates held under a slow reader | per-stream rate and drops in `status` |
| E6 | Wi-Fi throughput with colour, depth and IMU together | the reader's byte counts; `seq` gaps |

E3's clock: `t_ns` is not comparable with the reader's clock (WIRE.md), so latency needs an offset
estimate; none exists and the MVP does not add one. Until then E3 is measured by hand (a flash
seen by the camera against a reader timestamp).

If E1 to E4 come out well, the next question is a link to the robot (9.2).

## 10. Build, signing and steps

The build is `apps/iphone/RUNBOOK.md`: Xcode on the operator's Mac, not in CI, the operator's
paid account, Debug and Release bundle ids, its Info.plist keys. This RFC adds no key and no Swift
package: Network.framework, ARKit, Core Motion and Image I/O are system frameworks.

Steps, each small and with what proves it. The hardware ones are the operator's.

| Step | What | Proof |
| --- | --- | --- |
| P-0 | Golden headers from the Python codec; the `status` type in WIRE.md, the codec and the simulator | `make test-sensor` passes with the golden test. **Built 2026-12-20:** `status` in WIRE.md, the codec, the simulator and the `iphone` driver (`streams.list`'s `telemetry`); the golden files are `apps/phone/golden/`. **Then, 2026-12-20:** the status is the recorded channel `/<name>/phone_status` (ADR-0042's second amendment), published, recorded and drawn as the viewer's Phone card, against the simulator |
| P-1 | The Xcode project, bundle ids, the one screen with the address | runs in the simulator. **Built 2026-12-20:** `apps/iphone/PhoneSensor.xcodeproj`; built and launched in the iOS 27.2 simulator (Xcode 27.3) and screenshotted; the screen's other items are placeholders |
| P-2 | `WireEncoder` in Swift, with the golden test | Swift unit tests pass against the same files. **Built 2026-12-20:** encoder, decoder and control messages for every WIRE.md type; `xcodebuild test` on the simulator, 12 tests of the golden files pass (payloads byte for byte, headers by decoded value, and byte for byte too except the pose's integer-valued matrix) |
| P-3 | `WireServer`: hello, start, stop, errors, one reader | `outpost-sensor check --device iphone` against the simulator build of the app reaches `hello` and an `error` reply. **Built 2026-12-20:** the server on Network.framework with a synthetic source compiled for the simulator only; 13 server tests over a real loopback WebSocket; `outpost-sensor check --device iphone --serial 100.107.61.94:8765` (the Mac's tailnet address, the app in its simulator) passed 63 checks, 0 failed, and a refused start got `{"error": ...}`. The drop policy is the simple form (one send in flight per type, the newer sample dropped and counted); the keep-newest policies are P-4 |
| P-4 | `CaptureSession` and JPEG, the delegate rule and the drop policies | on the phone: the check passes for colour and depth; delegate time and drops printed. **Built 2026-12-20, simulator-tested; on-phone proof pending (RUNBOOK 2b):** ARKit session, Core Image JPEG (Image I/O not tried, no measurement), `Outbox` with the section 5 policies, source drops spend `seq`; unit tests for depth and confidence conversion, intrinsics scaling, the policies against a stalled connection |
| P-5 | `MotionSource` and the pose with tracking states | on the phone: the units and frames check (RUNBOOK 7.4); the pose appears in the Workshop. **Built 2026-12-20, simulator-tested; on-phone proof pending:** device motion at 100 Hz, pose per ARKit frame with all three states sent (WIRE.md; the reader withholds non-`normal`), tracking-state mapping tested |
| P-6 | `StatusModel`, interruption, keep-awake, errors, appearance, accessibility | an hour on the desk with `status` recorded; a VoiceOver walk. **Built 2026-12-20, simulator-tested (59 tests); on-phone proof pending:** one model feeds the screen rows and the 1 Hz `status`; keep-awake, interruption and background notes, plain errors, VoiceOver labels, Dynamic Type |
| P-6b | Pairing code (option B): shown on the screen, sent first by the reader; WIRE.md, codec, driver, simulator and app change. **Gate: no phone on a robot before it** | `make test-sensor` with a wrong and a right code; the code on the phone |
| P-7 | On a robot (RFC-0046 IP-5) | the operator's; E1 to E6 recorded; needs P-6b; no robot moves without the operator's go |
| P-8 | After the MVP: the reader asks for a colour size and rate (an optional per-type request in `start`; WIRE.md, codec, driver, simulator, app) | `make test-sensor`; the phone honours a request |

## 11. Alternatives considered

- **Record3D:** USB only, no IMU; **Sensor Logger:** no live depth, no pose; **Arvos,
  SensorStream:** closed source, Arvos's depth a 5 Hz point cloud (all RFC-0046 I1).
- **A web app with WebXR:** its LiDAR depth and pose support on iOS was not checked, and a page
  cannot hold a server socket.
- **A Capacitor shell (as Orrery and Close Listening use):** no scene depth without a native
  plugin; their web parts do not transfer (RUNBOOK).

## 12. Not verified

- Every Apple API named: ARKit scene depth on the 15 Pro, its size and rate, `NWListener` with
  WebSocket, outstanding-send behaviour, `thermalState` thresholds, `isIdleTimerDisabled` on a
  robot, the local-network prompt, `task_info` for CPU.
- Whether ARKit's and Core Motion's timestamps share a clock; WIRE.md's frames and units on iOS.
- Rates, latency, throughput, battery and thermal behaviour: targets, none measured.
- Bluetooth from iOS to an EV3 or NXT; the Jetson's weight and power.

## 13. Not covered

- Android, the App Store, an on-phone mapping design, the `depth_confidence` panel, the code.

## Open questions

Decided by the operator, 2026-12-20: `status` in the wire now (4.2, PRD-008 decision 6); security
option A for the MVP and B before a robot (7, decision 3). Still open: whether thermal `serious`
lowers rates, once E2 shows what happens (6).

# PRD-008: the phone app, an iPhone that is a sensor for the lab

**Status:** Draft, 2026-12-20, for the operator to agree the scope. Nothing here is built: the
reader's side is (RFC-0046, amendment of 2026-12-20, steps IP-1 to IP-2c), the app is not
(`apps/iphone/` holds a runbook only).

- **Authors**: drafted by an agent for Marko Dragoljevic
- **Surfaces**: the app on the phone (new); the Workshop and the sensor reader see it as a sensor
- **Related**: [RFC-0047](../rfc/RFC-0047-the-phone-app-design.md) (the design),
  [RFC-0046](../rfc/RFC-0046-bring-your-own-sensor.md) (the decision to build it),
  [RFC-0039](../rfc/RFC-0039-lego-sensor-kits.md) section 2.5 (the phone as truth),
  [PRD-007](PRD-007-workshop.md) (the Workshop), the phone wire
  (`apps/phone/WIRE.md`)

The operator's ask (2026-12-20): "Minimal, but cool and world class." Agree the exact scope in the
PRD and RFC first. "Think of this as a possible future onboard computer as well, so create some
design space for evaluation."

## Summary

The iPhone 15 Pro has a colour camera, a LiDAR depth sensor, an IMU and a visual-inertial pose.
The lab cannot read them live today, because the researched apps fall short (RFC-0046 I1). This
product is one small app that streams those four things over Wi-Fi to the lab's sensor reader,
honestly and without fuss, so the phone is a sensor on the desk and on a robot.

## Who uses it

- **The operator, at the desk:** starts the app, reads an address off the screen, gives it to the
  reader, sees the phone in the Workshop.
- **The operator, with the phone clamped on a robot** (the EV3 base, RFC-0039 section 2.5): starts
  the app, puts the phone on the robot and leaves it. Looks at it only to see why a stream stopped.

There is no other user. An agent never touches the phone; it reads the reader.

## Jobs

1. **Be a sensor for the reader:** colour, LiDAR depth with its confidence, the IMU and ARKit's
   pose, on one clock, as `outpost-sensor` kinds.
2. **Be a truth reference on real runs** (RFC-0039 section 2.5): the pose, recorded beside the
   robot's odometry, on the pose's four conditions (RFC-0046 I3): recorded with its tracking state,
   never the truth a run is scored against, never passed through from the simulator's truth, out of
   the navigator's decisions until measured.
3. **Make the evaluation of a phone as a robot computer possible** later, by reporting its own
   health from day one. The MVP does not run anything else on the phone (RFC-0047 section 9).

## MVP scope

The MVP is these twelve items and nothing else.

1. One screen, no navigation, no settings screen.
2. The address and port the reader needs, large, copyable.
3. A server that speaks the phone wire, version 1, and sends only what the reader starts.
4. Four streams: colour, depth with its confidence, IMU, pose; the reader starts and stops each.
5. A switch per stream on the screen, for the desk (the reader's start and stop override it).
6. The tracking state of the pose and the reason, in words.
7. Per stream: the rate now and the drops counted, and whether a reader is connected.
8. The phone's thermal state, battery level and charging, and the app's CPU use, on the screen
   and in the status message (RFC-0047 section 4.3).
9. The screen stays on while streaming; the app says so when it is interrupted or backgrounded.
10. Light and dark appearance, and Dynamic Type, from the system.
11. Errors in plain words with what to do (no Wi-Fi, no LiDAR, camera refused, port busy).
12. No data leaves the phone except to the connected reader; nothing is stored on the phone.

## What "world class" means here

Each is a quality that can be checked on the phone; the numbers are targets to measure.

- **Instant start:** the address is on screen within 1 s of launch (target), streams start on the
  reader's word with no further tap.
- **Honest status:** every stream shows live, stale, off or failed; a stream is never shown as live
  when the reader gets nothing.
- **Survives Wi-Fi drops:** a lost connection returns the app to waiting, without a restart; the
  reader reconnects and gets `hello` again.
- **Steady rates:** each stream holds its advertised rate to within a margin the measurement sets,
  and a slow reader costs drops on that stream, never a stalled ARKit.
- **No data not asked for:** a stream the reader has not started is not captured or encoded.
- **Accessible:** VoiceOver labels on every control, Dynamic Type, contrast in both appearances,
  no meaning carried by colour alone.
- **One-handed:** every control is in reach of a thumb in portrait; no gesture is needed.
- **Clear errors:** each failure names its cause and its fix in one sentence.
- **Small:** one screen; a stranger reads it without a manual.

## Success criteria

Measured on the operator's phone; each number is a **target, not a fact**. None is measured.

| Criterion | Target | How |
| --- | --- | --- |
| `outpost-sensor check --device iphone --serial HOST:PORT` | passes | RUNBOOK section 7 |
| Rate of colour, depth, confidence | within 10% of `hello`'s `hz` over 5 min | the reader's stats |
| IMU and pose rate | within 10% of `hello`'s `hz` over 5 min | the reader's stats |
| Latency, phone to reader | median under 100 ms, colour | RFC-0047 section 8 |
| Drops, all streams | under 1% of `seq` over an hour | `seq` gaps |
| An hour on a robot | thermal state stays below `serious` (see RFC-0047 section 4.3) | status |
| Battery over that hour | drain recorded; no target until measured | status |
| Reconnect after a Wi-Fi drop | streams resume within 10 s, no restart | by hand |

## Out of scope

- Android (the wire is phone-neutral; an app is another PRD).
- App Store release and TestFlight as a goal (RUNBOOK section 8 keeps it optional).
- Recording on the phone: the reader records (RFC-0046); the phone keeps nothing.
- Navigation, mapping or detection on the phone. They are a design space to evaluate
  (RFC-0047 section 9), not scope.
- Discovery on the network, authentication, and accounts (RFC-0047 section 7 names the risk).
- Controlling a robot from the phone, or any use of the phone's microphone, GPS or other cameras.

## Open questions for the operator

1. **Stream switches on the screen (MVP 5).** Keep them for the desk, or leave all control to the
   reader and keep the screen read-only? Read-only is smaller.
2. **Which streams default on at launch.** None until the reader asks (least data), or all (nothing
   to wait for)?
3. **Pairing code.** The wire has no authentication. Accept the risk on a home network for the MVP
   (RFC-0047 section 7, option A), or add a code shown on the screen (option B)?
4. **Colour size and rate.** WIRE.md's example is 1920 x 1440 at 30 Hz (an example, not
   verified on the phone). Stream it, or a smaller image by default to spare Wi-Fi and heat?
5. **Name and bundle id.** "Phone Sensor" and `io.github.chipi.robotics-lab.iphone` are proposals
   (RUNBOOK section 3).
6. **Telemetry in the status message (MVP 8).** It adds a wire message (RFC-0047 section 4.3).
   Agree to a wire change for it now, or wait for the evaluation to ask?

## Not covered

- The design: [RFC-0047](../rfc/RFC-0047-the-phone-app-design.md).
- The build, signing and install: the runbook, `apps/iphone/RUNBOOK.md`.
- Whether any Apple behaviour named here holds on the phone: none was tried.

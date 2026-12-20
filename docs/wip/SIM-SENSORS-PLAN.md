# Simulated sensor models: the plan

**Status: agreed by the robotics lab and the computer vision session, approved by the operator on
2026-12-20. Nothing of it is built.** It builds RFC-0042 section 3.6 (`libs/sensorsim`) and
RFC-0039's step 5 (the lidar in MuJoCo).

## Scope

The LEGO robots in MuJoCo only. The duck's sensors are Pollen's simulator's and stay so (ADR-0042
decision 2).

## One producer, two consumers

- **The producer.** The models run inside the host's simulator process, the one that owns the
  MuJoCo world: `libs/sensorsim`, one adapter per kind, each a function of the MuJoCo state, the
  mount and the page's terms. The `mujoco` host kind serves them on a sim sensor socket per robot,
  in the entry's folder, named in `Running.addresses`.
- **Consumer 1, the reader.** A `sim` driver of `outpost_sensor` reads that socket and publishes
  the channels the real driver does: one fan-out, recording, stats and browser face. The reader
  imports nothing of the simulator (ADR-0042 decision 11).
- **Consumer 2, the navigator,** through its existing seams only (seam 7's face, a scan plugin, the
  8x8): it sees the numbers the reader shows. No simulated sensor runs in the payload, and no truth
  goes through these sockets (ADR-0022).
- **Rejected:** the host publishing the Foxglove channels itself, a second face beside the reader's.

## The wire

The phone wire's message format (`apps/phone/WIRE.md`: a 4-byte header length, a JSON header, the
payload), as a length-prefixed stream on the Unix socket, with no WebSocket: one codec,
`outpost_sensor.phonewire`. `t_ns` is the simulation's time. Every header says `source: "sim"`, so
a recording can never pass a simulated reading off as a real one. WIRE.md gains `scan` and these
fields.

## Where each number comes from (rule 1)

- From the robot's profile (`load_profile(path, variant)`, the `sim` variant): the mount, which
  sensor page each `sensors.<id>` names, and the settings it picks.
- From the sensor page's facts, reached through the profile, never copied: range, blind range,
  field of view, intrinsics, baseline, angular step and rate.
- From the page's `sim.mujoco` block: the adapter's terms (noise, dropouts, holes). They start null,
  `why: "not fitted"`: the models are clean until the Workshop fits them from recordings.
- No constant in `libs/sensorsim`; the profile-source guard scans it.

## Who builds what

- **The robotics lab:** `libs/sensorsim` and its adapters; the mounts in the MuJoCo world; the sim
  sensor socket, its start, stop and adoption; the navigator-side plugins; the profiles' `sensors`
  entries (assumed mounts marked); `make test-core-path` with a kit and the before and after
  (rule 5).
- **Computer vision:** the wire's additions; the reader's `sim` driver; the kinds' message
  contracts; the conformance run against the sim driver (shape, units, REP-103 frame, REP-117
  special values, rate, mount); the viewer panels; later, the Workshop's noise fitting.
- **Shared:** one conformance run per kind, real against simulated, on the same scene where
  possible.

## Order

1. The RPLIDAR C1 (`scan2d`): a 360-degree rangefinder fan at the mount; MuJoCo's -1 becomes +inf.
   The C1's clockwise frame is converted to REP-103 in one place, the real driver.
2. The IMU: MuJoCo's gyro, accelerometer and orientation at a site (the iPhone's first, the BNO085
   later). The EV3 gyro's model moves into `libs/sensorsim`, its clockwise-positive sign kept and
   flagged as not verified on a brick.
3. The depth cameras, the OAK first, then the D435: MuJoCo's offscreen depth and colour at the
   mount, intrinsics from the page; rendered on this machine first, measured.
4. The iPhone 15 Pro: its depth and IMU reuse 2 and 3. Its ARKit pose is built from the robot's
   state with the phone's estimate errors, never from the simulator's truth, and stays out of the
   navigator's decisions until measured (RFC-0046's amendment of 2026-12-20, section I3).

First robot: the EV3 base with the C1 and an IMU. Each step lands behind its own test seen failing
first, and closes with a before and after.

## Decided with it

- ADR-0042 decision 4 is kept: the simulated navigator face stays `outpost_runner`'s, fed from the
  same producer.
- Noise: clean until fitted.

## Not checked

That MuJoCo's offscreen renderer runs headless on this machine; the C1 page's angular step and rate
facts.

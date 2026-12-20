# The phone wire, version 1

RFC-0046, amendment of 2026-12-20 (I2). **Status: written; the codec, a simulator and the
reader's `iphone` driver are built, no app exists yet.** The `status` type below is RFC-0047
section 4.2's addition (P-0, 2026-12-20); `wire` stays 1 because it is additive. Golden messages
from the codec, which an app's encoder is tested against, are in
[`golden/`](golden/README.md). The codec is
`libs/sensor/src/outpost_sensor/phonewire.py`, the driver
`outpost_sensor/drivers/iphone.py`. The wire is phone-neutral: an iPhone app now (`apps/iphone/` when
built), maybe an Android app later.

## Transport

The phone runs a WebSocket server; the reader connects. One sample is one **binary** message:

| Bytes | What |
| --- | --- |
| 4 | header length `N`, unsigned, big-endian |
| `N` | the header: UTF-8 JSON, one object |
| rest | the payload (empty for the types with none) |

The reader's control messages are **text** messages (JSON). Nothing else is sent.

## The header

Every header has:

- `type`: one of the types below.
- `seq`: an integer from 0, counted **per type**, up by 1 each message. A gap is a drop.
- `t_ns`: the phone's monotonic clock in nanoseconds, an integer. On iOS this is the uptime clock
  ARKit's frame timestamps and Core Motion's sample timestamps share, so all types line up on the
  phone. It is not wall time and not comparable with the reader's clock.

## Types

`hello`, no payload; sent once, first, on connect:

- `wire`: 1.
- `platform`: `"ios"` or `"android"`.
- `model`, `os`, `app`: strings (device model, OS version, app version).
- `streams`: an object, type name to what the phone can send: `{"color": {"width": 1920, "height":
  1440, "hz": 30}, "depth": {"width": 256, "height": 192, "hz": 30}, "imu": {"hz": 100}, ...}`.
  Each entry has `hz` (number) and, for the image types, `width` and `height` (integers). A phone
  that sends `status` lists it too, `{"hz": 1}`; a phone that does not list it is not asked for it.

`color`, payload a JPEG:

- `width`, `height`: pixels of the JPEG.
- `fx`, `fy`, `cx`, `cy`: the intrinsics in pixels, for this image size.

`depth`, payload uint16 little-endian millimetres, row-major, `width * height * 2` bytes; 0 means
no measurement:

- `width`, `height`; `fx`, `fy`, `cx`, `cy` scaled to the depth size.

`depth_confidence`, payload uint8 per pixel, row-major, `width * height` bytes, values 0 (low), 1
(medium), 2 (high); the same size as the depth it belongs to:

- `width`, `height`. Its `t_ns` equals the depth message's.

`imu`, no payload:

- `accel_mps2`: 3 numbers, metres per second squared, the device frame: the **specific force**,
  what an accelerometer measures, so a device at rest reads +9.81 along the axis that points up (ROS's
  `Imu.linear_acceleration`; the reader passes it through). On iOS the device frame is x to the right,
  y toward the top of the screen, z out of the screen, portrait: a phone lying face up reads z of +9.81,
  held upright y of +9.81. Core Motion's `gravity` and `userAcceleration` point the other way (a phone
  face up has gravity z of -1 g), so the app sends `-(userAcceleration + gravity) * 9.80665`.
- `gyro_rps`: 3 numbers, radians per second, the device frame's axes, right-hand rule: a turn
  counter-clockwise seen from +z (screen facing you, turning left) is positive about z. It is Core
  Motion's `rotationRate`, sent as is.
- `mag_ut`: 3 numbers, microtesla, or `null`.
- `attitude_q`: `[x, y, z, w]`, or `null`: the rotation from Core Motion's reference frame (z up,
  yaw arbitrary: `xArbitraryCorrectedZVertical`) to the device frame, as `CMDeviceMotion.attitude`
  gives it, sent as is. Not verified on a device.

`pose`, no payload:

- `transform`: 16 numbers, a 4 x 4 matrix **column-major**: the camera's pose in the world.
- `tracking`: `"normal"`, `"limited"` or `"not_available"`.
- `reason`: a string for `limited`, else `null` or absent.

`status`, no payload; the phone's own state, about 1 Hz (RFC-0047 sections 4.2 and 4.3). Not a
sensor: it has no stream, no size and no image, and a reader that never starts it never sees it.

- `thermal`: `"nominal"`, `"fair"`, `"serious"` or `"critical"`, the four names of iOS's
  `ProcessInfo.thermalState`.
- `battery`: a number from 0 to 1 (a fraction of full), or `null` when the phone does not say.
- `charging`: `true` or `false`, or `null` when the phone does not say.
- `cpu_pct`: a number >= 0, the app's own process, in percent of one core summed over cores (so
  200 is two cores busy). It says nothing of the GPU or the Neural Engine.
- `streams`: an object, a type name (`color`, `depth`, `depth_confidence`, `imu`, `pose`) to
  `{"rate_hz": number >= 0, "drops": integer >= 0}`: the rate the phone measured sending that type
  over the last interval, and the messages it dropped since that type was started (the same drops
  a reader sees as gaps in `seq`). Only started types are listed; `{}` is valid.
- `tracking`, `reason`: the pose's state as in `pose`, kept here so it is known when no pose is
  being sent.

`status` has its own `seq`, counted from 0 like every type. Whether a reader is connected is not
a field: only one reader is served, and it is the one receiving the message.

## Frames and units (iOS)

Lengths metres in the pose and millimetres in the depth payload. ARKit's world frame: right-handed,
metres, y up (gravity), its origin where the session started. ARKit's camera frame: x right, y up,
z toward the viewer (the camera looks along -z), as the sensor's landscape-right image sees it. The
intrinsics follow the image: pixel origin top-left, `cx`, `cy` in pixels. Core Motion's device
frame: x right, y up, z out of the screen, portrait. Not verified on a device.

Android: to be written with the first Android device.

## Control: reader to phone

Text messages, JSON objects:

- `{"start": [types]}` starts those types; `{"stop": [types]}` stops them.
- The phone sends only started types. After connect nothing but `hello` is sent until a start.
- The startable types are `color`, `depth`, `depth_confidence`, `imu`, `pose` and `status`.
  `hello` is not startable. A type the phone cannot send, or an unknown one, is answered with the
  text message `{"error": "<what>"}`, and **nothing** in that message is applied.
- A malformed control message is answered `{"error": ...}` too.

## Current choices (not fixed by the amendment)

- Error replies are text `{"error": string}` and nothing else.
- `hello`'s `streams` entries carry `hz` and, for images, `width` and `height`; the amendment names
  "sizes/rates" only.
- A start of an already-started type, and a stop of a stopped one, is accepted and does nothing.
- A `seq` restarts at 0 when a type is started again after a stop.
- The wire has no version negotiation: a reader that gets `wire` other than 1 closes.
- Floating-point header values are JSON numbers; non-finite values are not allowed.
- `depth_confidence` is its own message, not part of `depth`'s payload.
- `status` is not in the sample types: the reader's `iphone` driver asks for it with the first
  stream it starts (when the hello lists it) and stops it with the last, shows it in
  `streams.list`'s `telemetry`, and publishes and records each message as `/<name>/phone_status`
  (`outpost.PhoneStatus`, ADR-0042's second amendment of 2026-12-20); it is no stream the
  operator switches.
- `status.streams` keeps `rate_hz` and `drops` per type; RFC-0047 4.2 says "the measured rate and
  the drop count" only.

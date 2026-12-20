# The lidar track: the RPLIDAR C1 in the sensor reader

Status: **driver, channel, panel and Workshop parity built 2026-12-20; no C1 has been run.**
The operator ordered the C1 on 2026-12-08
([RFC-0039](../rfc/RFC-0039-lego-sensor-kits.md) step 5, the lidar first).
This note lists the track's steps, what each stands on, and what is not built. The detail of what
was built is in `libs/sensor/CONTRACT.md` ("The RPLIDAR C1"), with every protocol constant beside
the Slamtec line it comes from, and in the viewer's contract (`libs/web/viewer/CONTRACT.md`, "The
scan panel").

| Step | State | What it stands on |
| --- | --- | --- |
| 1. The driver `rplidar` (pyserial 3.5, approved 2026-12-20) | built, tested against a fake C1 on a pseudo-terminal | Slamtec's published SDK and ROS driver: the C1's protocol PDF answered 403 and was not read |
| 2. `/<sensor>/scan` as `foxglove.LaserScan` (ADR-0042 decision 8), recorded | built | the range limits in the channel's metadata (the message has no field for them) |
| 3. The viewer's scan panel | built, page-tested against a stub | `libs/web/viewer`, rank 3 |
| 4. `scan2d` in the kind table: message, viewer panel and conformance test built | built | `libs/sensor/src/outpost_sensor/kinds.json`, the Workshop's copy kept byte-equal |
| 5. Workshop parity: Discover, the unit page, the Sensors page and Promote for a scan stream | built 2026-12-20, page-tested against the fake C1 behind a real reader | `apps/workshop/CONTRACT.md`, "The RPLIDAR C1 at the desk": the table of what the Workshop does for a depth camera and what it does for the C1, and why where it differs |
| 6. The first real run, on the Mac and then on the X3 (the operator's: robot hardware is the operator's) | not built | `outpost-sensor check --device rplidar --serial /dev/cu.usbserial-...` and a first session; then the sensor page's `status` becomes `verified` |
| 7. A simulated lidar in MuJoCo, matching this driver's frame (the robotics lab's `libs/sensorsim`) | not built | the frame and special values below |
| 8. A scan reaching a navigator, and SLAM Toolbox as the map source (RFC-0039 step 5) | not built, not started | RFC-0025, RFC-0038 |

What the robotics lab's simulated lidar must match, so a real and a simulated scan are the same
message: `foxglove.LaserScan`, REP-103 angles (x forward, y left, counterclockwise positive), 360
beams of 1 degree from `-pi` (`start_angle` `-pi`), ranges in metres with REP-117's special values
(`+inf` beyond the maximum, `-inf` nearer than the minimum, `NaN` invalid), the limits from the
sensor page's facts (0.05 m and 12 m), intensities 0 to 63.

## Open, for the first real run

- Which way the C1's zero points. The driver uses the mapping of Slamtec's own ROS driver (a
  device angle `a` is the bearing `pi - a`: 90 degrees on +y, zero behind x); Slamtec's datasheet
  figure was not read. Put an object on one known side of the C1 and read the scan.
- That `Standard` answers the plain `scan` command with five-byte nodes (type `0x81`). If not,
  `start` refuses with the type it got, and the capsule formats are the next work.
- The C1's model byte and its USB bridge's ids: the sensor page's `match` is `RPLIDAR model 0x4?`
  (the C series by Slamtec's SDK, a pattern that stands in for the C1's own byte), and `list`
  finds ports by Slamtec's udev rule for its RPLIDAR adapter (10C4:EA60), which may not be the
  C1's; the Workshop's offer says the ids are a candidate filter only. Read both from a unit and
  make the pattern its byte.
- The Workshop side, from the operator: the first real run on the Mac and then the X3 is where
  Discover's candidate path, Promote against a real report and the page's `verified` are first
  met by a C1. The Workshop's own behaviour for the C1 (no settings, no calibration, no Hold) is
  built and page-tested against the fake only.
- The 2 s silence limit, the 100 ms after a stop and the DTR line for the motor are the SDK's, not
  measured.
- Whether the viewer's 360 beams look right against the real room, and whether 1 degree is the
  grid wanted.

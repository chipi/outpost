# The Workshop: what the lessons say to show

**What this is:** features, options and ways of drawing each sensor's data in the Workshop, taken
from what the lessons of [RFC-0049](../rfc/RFC-0049-teaching-the-science-of-sensors.md) work out
about it. The operator asked for it on 2026-12-22: "learn from these lessons how to enhance the
Workshop modes for these sensors, with more features, options and how we visualise data". **Status:
a list of candidates, none decided and none built.** It is input for the Workshop's redesign from
[UXS-003](../uxs/README.md), which comes after Mission Control's; each item is decided there, with
the operator, before anything is built. A section is added as each lesson lands.

**The order (the operator, 2026-12-22):** "after we implement the new UX from the mockup, we should
add lessons and then go sensor by sensor and expand with these ideas, but first show me mockups
for each". So: (1) the Workshop is rebuilt from the UXS-003 mockup; (2) the lessons get their
screens (the Learn list, "How it works" on each sensor and unit page); (3) sensor by sensor, a
mockup of that sensor's ideas from this list goes to the operator first, and only what they
approve is built.

Each row names the lesson's finding, what the Workshop could show, and whether the live data for
it exists today. "Today" is the reader's streams as built (`libs/sensor/CONTRACT.md`).

## Stereo depth: the OAK-D Lite and the D435f (`lessons/stereo-depth`)

| The lesson's finding | What the Workshop could show | Live data today |
| --- | --- | --- |
| Depth error grows with distance squared (`Z^2 * dd / (f * B)`) | An error band on the depth view: hovering a pixel reads "1.00 m ± 3.9 mm" | Depth image, yes. Uses the nominal `f` and `B` until the unit's stereo calibration is read (L-3, the operator) |
| The two cameras differ by baseline (7.5 cm against 5 cm) | The compare route's curve (error at 1, 2 and 4 m) beside the live view, for the two units on the desk | Yes: `GET /lessons/stereo-depth/compare` |
| A useful range follows from baseline, focal length and disparity limits | The depth colour scale clipped to the useful range, "too near" and "too far" shaded | Depth image, yes. The near limit needs the unit's disparity range (not read today) |
| The maker's "below 2 % below 4 m" means about 0.16 px of disparity error (OAK) | The measured error at the tape-measure distances against that line (the L-4 experiment as a bench mode) | Needs the L-4 bench and a target |

## Scanning lidar: the RPLIDAR C1 (`lessons/scanning-lidar`)

| The lesson's finding | What the Workshop could show | Live data today |
| --- | --- | --- |
| The gap between neighbouring points grows with distance (13 mm at 1 m, 15 cm at 12 m) | Range rings on the scan panel labelled with the point spacing at that ring | Scan, yes (the scan panel is built) |
| Nothing nearer than 5 cm is measured | The blind range drawn as a dead circle at the centre | Yes |
| Along-beam error (±30 mm) against across-beam error (half the gap); they cross near 4.8 m | An option to draw both error bars on the points, so the operator sees which dominates where | Yes; the values are the maker's |
| The spin rate (8 to 12 Hz) sets the angular step | The measured spin rate and points per turn beside the maker's, flagged when they differ | The reader reports rate and points per scan in its stats; not compared to the facts today |

## Time-of-flight zones: the VL53L8CX and the iPhone 15 Pro (`lessons/tof-zones`)

| The lesson's finding | What the Workshop could show | Live data today |
| --- | --- | --- |
| A zone's footprint grows with distance (10 cm at 1 m, 41 cm at 4 m at 8 x 8) | Each zone drawn at its measured distance with its footprint, not as an even grid | The 8 x 8 grid, yes |
| A small object fills part of one zone and is averaged | The zone grid laid over the colour image of a camera beside it, so the operator sees what each zone covers | Needs a camera next to the ToF and their relative mount (not recorded today) |
| Ambient light and dark targets cut the range (39 % of the dark range at 5 kLux) | A "range now" indicator against the maker's dark and bright figures | Per-zone status from the driver, if it reports one: not checked |
| Apple publishes no range, resolution or field of view for the LiDAR | A measurement panel that records what the phone actually gives (range, resolution, rate) as the first facts on its page | The phone's depth stream, yes |

## The other way round

A lesson's experiment (RFC-0049 L-4) and a Workshop bench (RFC-0042 V8) are the same thing: a
guided set of measurements against a prediction. Each lesson with an experiment is a candidate
bench mode on the unit page.

## Not covered

- Nothing here is designed: no screen, no layout, no option names. UXS-003 decides those.
- The lessons not yet written (inertial, camera image, detections, the LEGO sensors) add their
  sections when they land.
- "Live data today" was read from the contracts, not checked on each device.

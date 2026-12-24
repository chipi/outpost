# The Workshop: what the lessons say to show

**What this is:** features, options and ways of drawing each sensor's data in the Workshop, taken
from what the lessons of [RFC-0049](../rfc/RFC-0049-teaching-the-science-of-sensors.md) work out
about it. The operator asked for it on 2026-12-22: "learn from these lessons how to enhance the
Workshop modes for these sensors, with more features, options and how we visualise data". **Status:
a list of candidates. The operator decided on 2026-12-23 which to build (the answers below); a row
marked Built is built as of `14a612c0`, and a row with no such word is still a candidate.**
It was input for the Workshop's redesign from [UXS-003](../uxs/README.md), which is built. A
section is added as each lesson lands.

**Answers (the operator, 2026-12-23): question 12, "build readers"** for the EV3 colour, infrared,
touch and ultrasonic sensors and the NXT ones where they share a path (built the same day,
ADR-0042's amendment of that date: the four views below marked built, against fakes and the
simulator's ultrasonic, never a brick); **question 13, marking**: "proposed / example / source" for
the built pages too, an unmeasured fact shown as "not measured" (built as six marks: source,
assumed, example, measured, derived, not measured).

**The order (the operator, 2026-12-22):** "after we implement the new UX from the mockup, we should
add lessons and then go sensor by sensor and expand with these ideas, but first show me mockups
for each". So: (1) the Workshop is rebuilt from the UXS-003 mockup; (2) the lessons get their
screens (the Learn list, "How it works" on each sensor and unit page); (3) sensor by sensor, a
mockup of that sensor's ideas from this list goes to the operator first, and only what they
approve is built.

Each row names the lesson's finding, what the Workshop could show, and whether the live data for
it exists today. "Today" is the reader's streams as built (`libs/sensor/CONTRACT.md`).

## The operator's answers to the sensor mockups (2026-12-23)

The mockups (17 pages, made 2026-12-23, shown to the operator) and these answers decide what is built.
Each answer is the operator's, in chat:

1. **Stereo (OAK, D435f):** yes to the error on hover, the colour scale clipped to the useful range
   and the bench against the maker; **no to the OAK-against-D435f curves: a sensor's views are about
   that sensor only.**
2. **Colour scale:** spaced by 1 / distance.
3. **The D435f's far limit:** the near limit only; follow the maker's specification, never a rule
   borrowed from another maker.
4. **Nominal numbers:** yes, and show both: the nominal value and, once the unit's calibration is
   read, the calibrated one.
5. **The assumed disparity error (0.125 px):** yes, the default, labelled assumed, changeable.
6. **Lidar:** yes to all four (spacing on the rings, the blind circle, error bars with the zoom
   panels, the spin rate against the maker's).
7. **iPhone:** yes to all five (the measurement bench, the smallest object, what the stream gives
   now, the Measured tab, the camera ruler).
8. **ToF:** yes to all three (footprints, the zone grid over a camera image with the camera and its
   mount recorded on the unit, the range-now bar).
9. **Inertial:** yes to all, the panels that wait for the BNO085 driver and the EV3 gyro rate
   included.
10. **Detections:** yes to all five, the driver change for the model's picture included.
11. **Camera image:** yes to the pixel footprint and the blur estimate (exposure time added to the
    reader); **no to the two-camera comparison.**
12. **The LEGO sensors (colour, IR, touch, echo):** build their readers.
13. **Marking:** yes: "proposed / example / source", and "not measured" for an unmeasured fact, on
    the built pages too.

## Stereo depth: the OAK-D Lite and the D435f (`lessons/stereo-depth`)

Built 2026-12-23 on the unit page of both cameras (the Workshop CONTRACT's "The depth view of a
stereo unit"; the operator's answers 1 to 5 and 13): P1, P2 and P4. P3, the OAK against the D435f,
is **not built**: the operator said a sensor's views are about that sensor only. Not run on a
camera: the test reader is the fake's (a flat wall at 1 m), made the OAK's or the D435f's by routes,
and the calibrated numbers are those of the made-up OAK calibration fixture.

| The lesson's finding | What the Workshop shows | State |
| --- | --- | --- |
| Depth error grows with distance squared (`Z^2 * dd / (f * B)`) | **Built.** Hovering a depth pixel reads "1.00 m ± 3.9 mm nominal" and, when the unit's saved calibration is read, "1.00 m ± 3.8 mm calibrated", then "dd 0.125 px assumed"; the disparity error is a number in Depth controls. The coefficient is the API's (`GET /units/{label}/depth-error`), from the lesson's own formula | Built. The calibrated line needs the unit's factory calibration saved beside the units file with its hash; the OAK's layout is the fixture's, not read on a device; the D435f's saved calibration is a text dump with no hash, so it shows nominal only |
| The two cameras differ by baseline (7.5 cm against 5 cm) | The compare route's curve beside the live view | **Not built, by the operator's answer**: a sensor's views are about that sensor only. The route (`/lessons/stereo-depth/compare`) stays, and "Learning the camera" has the lesson's own text |
| A useful range follows from baseline, focal length and disparity limits | **Built.** The depth colour scale clipped to the maker's useful range from the page's facts (the OAK's 0.8 to 12 m; the D435f's near limit 0.175 m only, no far limit and none borrowed), spaced by 1 / distance, a pixel outside it shaded with no number, a legend with its ticks | Built (`depthScale` of the viewer, off by default). The disparity range is not read: the near limit is the maker's figure, not the unit's |
| The maker's "below 2 % below 4 m" means about 0.16 px of disparity error (OAK) | **Built.** "Bench against the maker" in Learning the camera: the model's error and the maker's line at 1, 2 and 4 m, a measured column of "not measured", the unit's bench sessions read from the Observatory (none exist) with how a session is made | The panel is built; **the bench that makes a session is not**, nor the result format that would put a measured number in a cell (RFC-0049 step L-4). The D435f's page states no accuracy, so it has no maker line |

## Scanning lidar: the RPLIDAR C1 (`lessons/scanning-lidar`)

Built 2026-12-23 on the unit page (the Workshop CONTRACT's "The scan view of a lidar unit"; the
operator's answers 6 and 13): all four rows. Not run on a C1: the reader is over the fake C1 (10
revolutions a second). The step of the rings is the maker's, **labelled so**, because the reader
gives no point count of a scan (its scan is binned to 360 beams); the API takes a count for a reader
that does. A spin rate inside 8 to 12 Hz is a note, not a warning. Not built: a click on a point to
zoom to it (three fixed distances instead), the mockup's drawn example room.

| The lesson's finding | What the Workshop could show | Live data today |
| --- | --- | --- |
| The gap between neighbouring points grows with distance (13 mm at 1 m, 15 cm at 12 m) | Range rings on the scan panel labelled with the point spacing at that ring | **Built.** Scan, yes (the scan panel is built); the labels are the API's gap at 1 m times the ring's radius |
| Nothing nearer than 5 cm is measured | The blind range drawn as a dead circle at the centre | **Built.** Yes |
| Along-beam range accuracy (±30 mm) against the spacing between samples across the beam (half of it is how far a feature can lie from the nearer sample, **not an error**: the maker gives no bearing error); half the spacing equals the accuracy near 4.8 m | An option to draw the accuracy bar along the beam and the half-spacing bar across it on the points, so the operator sees which is larger where | **Built.** Yes; the values are the maker's; three zoom panels and a chart, the distance where they are equal from the API (the lesson was reworded after the scientific review of 2026-12-23: the bars are the accuracy and the spacing, not two errors) |
| The spin rate (8 to 12 Hz) sets the angular step | The measured spin rate and points per turn beside the maker's, flagged when they differ | **Built**, with one difference: the reader's stats give the rate only, not points per scan, so the points a turn and the step at that rate are marked assumed (the maker's sample rate is assumed to hold) |

## Time-of-flight zones: the VL53L8CX and the iPhone 15 Pro (`lessons/tof-zones`)

Built 2026-12-23 for the iPhone's rows (the Workshop CONTRACT's "The measurement views of the
iPhone"; answers 7 and 13): the measurement panel is the Measure tab's LiDAR bench and
smallest-object panel (every cell **not measured**: the bench that makes a session and its result
format are not built), "What the stream gives now" with Keep as measured facts, and a Measured tab
on the sensor page; measured facts live in the state folder apart from the maker's. The VL53L8CX's
rows (answer 8) are built too (2026-12-23, the Workshop CONTRACT's "The zone view of a time-of-flight
unit"), over a fake sensor only: the reader has no VL53L8CX driver, and the reader's stream has no
per-zone status.

| The lesson's finding | What the Workshop could show | Live data today |
| --- | --- | --- |
| A zone's footprint grows with distance (10 cm at 1 m, 41 cm at 4 m at 8 x 8) | Each zone drawn at its measured distance with its footprint, not as an even grid | **Built** (top view of one row, the API's footprint; run on the fake sensor) |
| A small object fills part of one zone and is averaged | The zone grid laid over the colour image of a camera beside it, so the operator sees what each zone covers | **Built**: the unit's new `camera` field records the camera and its mount (measured or assumed); the grid is laid over that camera's image. Not built: the camera's lens distortion, a form to record the mount |
| Ambient light and dark targets cut the range (39 % of the dark range at 5 kLux) | A "range now" indicator against the maker's dark and bright figures | **Built** for the range now against the maker's three ranges; **per-zone status is not given by the reader** and the page says so (not measured) |
| Apple publishes no range, resolution or field of view for the LiDAR | A measurement panel that records what the phone actually gives (range, resolution, rate) as the first facts on its page | **Built** for the stream's numbers (size, rate, valid pixels, kept as measured facts); the bench for range and error is **not built** |

## Inertial: the BNO085, the iPhone 15 Pro's IMU and the EV3 gyro (`lessons/inertial`)

| The lesson's finding | What the Workshop could show | Live data today |
| --- | --- | --- |
| A gyro reads a rate, not an angle: the angle is the rate added up, so a bias grows as bias times time (an assumed 0.1 deg/s is 1 deg in 10 s, 6 deg in a minute, 60 deg in ten minutes) | A drift plot: the integrated heading of a unit held still, a straight line from zero, with the maker's or the assumed slope drawn beside it | **Built** for the phone's unit (the window marked on the page, the API integrates it; run on the simulator). The BNO085 and the EV3 gyro: the panel says "no data: needs a BNO085 driver" / "the gyro's rate through the connector" |
| At rest the gyro's mean reading is its bias, and the spread around it is its noise | A bias estimate from a still period: the mean and the spread of the angular velocity over a chosen window, with the angle error it implies after one minute and ten | **Built** (the operator marks the window; the page says the Workshop cannot tell) |
| An accelerometer at rest reads gravity (9.81 m/s2), whatever its tilt | Gravity's magnitude as a sanity check: the length of the acceleration vector at rest against 9.80665, flagged when it is off, which also catches a wrong unit or a scale error | **Built** (flag beyond 5 %, assumed) |
| Noise grows as the square root of time, bias as time: after a minute the assumed bias does about 150 times the harm of noise of the same size | The two curves on one plot, fitted from a still recording: how long until the bias, and not the noise, is the error | **Partly built**: the time after which the window's bias outdoes its noise, from one window; the lesson's assumed figures in Learning the sensor. Fitting over window lengths and from a recording is **not built** |
| Fusion keeps tilt from gravity and heading from the magnetometer, and the BNO08X does it on the chip (rotation vector 3.5 deg dynamic, game rotation vector drifting 0.5 deg/min, both from the maker's simulation) | The unit's orientation output beside the raw integration of its own gyro, so the operator watches the two come apart | **Built** for the phone's orientation beside the raw integration (the angle turned, and the gap); the BNO085's maker figures and crossing times shown, its fused outputs: no data, needs the driver |
| The EV3 gyro's angle drifts and LEGO states no rate: only 3 deg within 90 deg, and a reset clears the error | A "time since reset" beside the angle and the error the assumed or measured bias has built since; a reset button on the bench | **Partly built**: the 3 degrees within 90 and the 30 s budget are shown; the time since reset and the reset button are **not built** (no gyro rate in the reader): the panel says what it needs |
| A rate past the range gives unreliable angles (440 deg/s on the EV3, 2000 on the BNO08X) | A warning on the plot when the rate reaches the range, so a saturated stretch is not integrated as if it were true | **Partly built**: the range is the page's fact (2000 and 440 deg/s) and the samples at it are counted; the phone has none (Apple states no range); a drawn band on the plot is **not built** |

Built 2026-12-23 (the Workshop CONTRACT's "The inertial view", the operator's answer 9), on the phone
simulator and, for "no data", on units no reader has.

## On-camera detections: the OAK-D Lite (`lessons/detections`)

Built 2026-12-23 on the OAK unit's page (the Workshop CONTRACT's "The detections view and the camera
view"; answers 10 and 13): the expected width beside the drawn one, box width against depth with the
two distance readings and their errors, the margin over the threshold and the flicker, the model's
checksum on the page and the network's picture (a new opt-in `model_input` stream; the OAK's is the
network's passthrough, **written against a stub and not run on a device**). Run over the fake camera
only. Not built: the recording mode, the depth region, the right-or-wrong panel, a model change
flagged between runs.

| The lesson's finding | What the Workshop could show | Live data today |
| --- | --- | --- |
| A box's width falls as one over the distance (233 px at 1 m, 58 px at 4 m for a 0.5 m object) | For a box with a known object width, the width it should have at the box's measured distance, drawn dashed beside the real box | **Built** (`Boxes now`). Boxes in colour pixels and, where depth is aligned, a distance: the `detections` stream. The page sends the device's own focal length when the reader has the colour stream's calibration, with the nominal one (from the 69 degrees) beside it; the object's width is the operator's, marked assumed |
| The size gives a distance only for an object of known size; the depth image needs none, and the two errors cross near 2.3 m | Two distance readings on a box, by size and by depth, with each one's error band, and where they part | **Built**: the two distances with their errors (by size derived, by depth the maker's 2 % below 4 m), the object width typed by the operator and marked assumed (no live reading of it exists), and the crossing from the API (2.33 m for 0.5 m) |
| The camera's threshold decides which boxes exist at all; a box 0.05 over it is one frame from vanishing | Each box's margin over the camera's threshold, a flicker count for boxes near it, and a plain note that the viewer's floor only hides | **Built** (the margin, a box within 0.1 flagged near, the flicker count): the confidence is in each box's label and the threshold a reader setting (`detections.threshold`); run over the fake camera only |
| The message does not say what the threshold was, so dropped boxes cannot be recovered | A recording mode that sets the camera's threshold low and filters at view time, with the camera's setting written beside the run | The setting exists; whether a recording keeps the value used is not in the contract |
| The model is named by its checksum, and the same checksum means the same network | The model's name and checksum on the unit page and beside every run, a change flagged between two runs | **Built** for the unit page (name, twelve-character checksum, threshold and input size, marked device, from the reader); **not built**: the checksum beside every run and a change flagged between two runs. Not run on a camera |
| The network sees a shrunk picture (0.8 of the colour image for the lab's pin) | The model-size image beside the colour one, the box drawn on both, and the box's size in each | **Built**, not run on a device: the opt-in `model_input` stream (the network's input picture, 512 x 384 for the pinned model; the OAK's is the network's `passthrough`, written against a stub), drawn on its own canvas with the boxes over it |
| The distance is the median of the depth in a scaled copy of the box; a thin object reads the background | The depth region the camera used, drawn on the depth image, and the fraction of it that is the object | No: the scale factor and method the pipeline sets are not in the contract, and the region is not published |
| The confidence is a score, not shown to be a probability | A panel that keeps the operator's own right-or-wrong calls on boxes and plots them against the confidence | No live data: needs a labelled bench (RFC-0049 L-4 shape) |

## Camera image: the colour cameras of the OAK-D Lite and the D435f, and the iPhone's main camera (`lessons/camera-image`)

The phone's ruler row is built 2026-12-23 (the camera ruler in the Measure tab of the unit page: two
clicks on the colour frame, the API computes the field of view and the pixel footprint; answer 7).
The pixel footprint on hover and the blur estimate are built 2026-12-23 for the OAK, the D435f and
the phone (answer 11); `exposure_us` is in the reader's stats (the fake's; the OAK's and the D435f's
read from the SDK frames, **not run on a device**; the phone's is not given). **Not built, by the
operator's answer: the two-camera comparison.** Not built: the slant test. Not run on a phone.

| The lesson's finding | What the Workshop could show | Live data today |
| --- | --- | --- |
| One pixel covers more of the scene with distance (0.65 mm at 2 m on the OAK, 1.4 mm on the D435f, 0.38 mm on the phone if its two assumptions hold) | Hover a pixel of the colour image: "this pixel covers 1.4 mm here", using the depth under the cursor | Colour and depth, yes, on the OAK and the D435f (the OAK's depth is aligned to the colour camera). **Built** (pixel footprint on hover): the focal length is the device's own calibration where the reader gives it, with the nominal one beside it |
| Two cameras with the same 69 degree view differ in pixels across it (4208 against 1920): the OAK resolves detail 2.2 times finer in the pixel count alone | The two cameras' images of one scene side by side, with the smallest feature each can tell apart at the distance shown | Both colour streams, yes. The compare route is stereo-shaped, so none exists for this lesson |
| Motion blur is speed x exposure over what a pixel covers (15 px at 1 m, 0.5 m/s, 10 ms, OAK) | A blur estimate on the live image from the frame's exposure time and the measured motion | **Built** (the answer 11 blur estimate): `exposure_us` is in the reader's stats (the fake's; the OAK's `getExposureTime()` and the D435f's `actual_exposure` read from the SDKs' frames, **not run on a device**; the phone's is not given, and the row says so) |
| A rolling shutter slants a moving edge, up to about 13 px at 2 m for the OAK's colour camera (a bound from the frame time); the OAK's stereo pair is global | A "slant test" bench mode: a straight edge moved across the view, the slant measured against the bound | Colour image, yes; needs a target and a mover, and the readout time is in no document read |
| Apple publishes no field of view, size or shutter for the main camera, so the phone's footprint rests on two assumptions | A measurement panel: a ruler at a known distance gives the field of view and the pixel footprint, kept as the first facts of the phone's page | The phone's image stream and its intrinsics, built and not run on a phone (RFC-0049 section 2.2) |

## Light and colour: the EV3 and NXT colour sensors and the NXT light sensor (`lessons/light-and-colour`)

**Built 2026-12-23 (the agent, against fakes: no brick ran):** the unit page's view of this sensor
from the live reading through the gate (the reader's `lego` driver, polled at 20 Hz, so every rate
is "as delivered through the gate"); see ADR-0042's second amendment of 2026-12-23 and the
Workshop CONTRACT's `lego-view`. The "Live data today" column below was written before that driver
and says there is no reader; it is out of date for what is listed here as built.
**Built:** the same surface at two heights, lights on against lights off, and a calibration panel
whose stale flag is the black reference read again. **Not built:** the ambient and colour-number
modes (the gate reads reflected light only, so the ambient level is "not measured"), the raw-value
sweep, the spot-size panel, the NXT light sensor's sample interval.

| The lesson's finding | What the Workshop could show | Live data today |
| --- | --- | --- |
| A reflected-light reading is the lamp's light that came back, not a distance; the same number comes from a near grey and a far white | A "same surface, two heights" step on the unit page: the reading at each height beside the idealised fall (a ratio of 3 in height is one part in 9 of the light, the lesson's own model) | No. The Workshop's reader has no `colour` channel; the LEGO sensors reach the lab only through the gate and the connector (RFC-0049 section 2.2) |
| LEGO's kit says the EV3 sensor cancels the backlight; LEGO's help page says the reflected reading includes the room's light | A guided "lights on, lights off" step that reads one surface twice and shows the difference against each of the two statements, with the result kept on the unit | No, same as above. The step needs the reflected reading of a unit |
| Calibrating with a black and a white reference rescales the reading, and goes wrong when the light changes (the lesson's example: 10 of room light moves a reading of 50 to 65.6) | A calibration panel: read black, read white, store both with the date and a note of the light; show the calibrated reading and flag a calibration older than a change in ambient reading | No: needs the reflected reading and, for the flag, the ambient one. The EV3 sensor has both modes; the page's units file holds no calibration of this kind |
| The EV3's colour block names 7 colours and "no colour"; the raw reading has 4096 values and its content in colour mode is not documented | A sweep of surfaces drawn as the raw value against the colour number the block gave, so a reader sees where one name ends and the next starts | No: the raw block is the EV3 software's; the Workshop reads neither. A run recorded by the gate would be the first source |
| LEGO gives no spot size, beam angle or curve of reading against height for any of the three sensors | A measurement panel that slides an edge or a line under the sensor and records the reading against position, to write the first spot figure as a fact of the page, labelled measured | No: needs the reflected reading and a known motion (a tape or a rig) |
| The NXT light sensor is read by the brick's analog input, 333 samples a second, one every 3 ms; its converter has 10 bits | The sample interval seen in a recording against the page's 3 ms; the number of distinct values a steady light gives | No: the NXT sensors are not in the reader |

## Echo ranging: the EV3 and NXT ultrasonic sensors (`lessons/echo-ranging`)

**Built 2026-12-23 (the agent, against fakes: no brick ran):** the unit page's view of this sensor
from the live reading through the gate (the reader's `lego` driver, polled at 20 Hz, so every rate
is "as delivered through the gate"); see ADR-0042's second amendment of 2026-12-23 and the
Workshop CONTRACT's `lego-view`. The "Live data today" column below was written before that driver
and says there is no reader; it is out of date for what is listed here as built.
**Built:** the receiver's sensitivity width drawn as a cone (from the maker's receive angle: not a
sharp edge, and the usable cone is narrower), the reading shown to the accuracy with the last
digit greyed, the dead zone, and a temperature entry. **Not built:** the sweep bench for the narrow
post, the wall-turn curve, "who else is pinging". MuJoCo models the ultrasonic only, so that is
the one tested through a simulator; the EV3 gate's fake hardware stands in for the rest.

| The lesson's finding | What the Workshop could show | Live data today |
| --- | --- | --- |
| The beam is a cone: about 2 m wide at 1 m and 5 m wide at 2.5 m for the EV3's 90 degrees (the receive angle only) | A cone drawn on a top-down view in front of the sensor, widening with the reading, so the operator sees what the sensor can hear beside the line it points along | No reader for either LEGO ultrasonic sensor in `libs/sensor` today (read from its contract, not run). No angle either: LEGO gives none for the NXT, and the EV3's is the maker's, not measured |
| A narrow post fills about 2 % of the cone at 1 m and may not be heard; a wall behind it is | A "sweep" bench: a narrow target moved across the front while the reading is recorded, giving the measured cone and the smallest target seen | Not today: the reading is the robot's, through its gate, and the Workshop's reader has no driver for the LEGO sensors |
| A wall turned 20 degrees reads 6 cm short at 1 m (the nearest point wins) | The reading plotted against the wall's turn angle, with the cosine curve over it | Not today (no reader for the sensor); the turn angle also needs the operator to enter it or a turntable |
| The resolution (0.1 cm) is ten times finer than the accuracy (1 cm) | The reading shown to the accuracy and the last digit greyed, so the display does not claim more than the maker does | Not today (no reader); the display rule needs only the reading |
| Warm air moves the reading: 3.5 % faster sound is 8.5 cm short at 2.5 m if the sensor does not correct | A temperature entry or a thermometer reading next to the distance, and the correction the lesson would apply | Not today (no reader); the temperature only if the operator types it. Whether the sensor corrects is not published |
| Nothing nearer than about 3 cm is seen (EV3) | The dead zone drawn at the sensor's face, and a reading that jumps to the wall behind flagged as "inside the dead zone" | Not today (no reader); the 3 cm is the maker's |
| Two sensors in one room interrupt each other; the EV3 has a listen mode that reports another sensor | A "who else is pinging" indicator from the listen mode, and a warning when two ultrasonic sensors are on the desk | Not today (no reader). The listen mode is a mode of the EV3 sensor; whether its gate offers it is not checked. LEGO's NXT page names none |

## Infrared proximity: the EV3 infrared sensor (`lessons/ir-proximity`)

**Built 2026-12-23 (the agent, against fakes: no brick ran):** the unit page's view of this sensor
from the live reading through the gate (the reader's `lego` driver, polled at 20 Hz, so every rate
is "as delivered through the gate"); see ADR-0042's second amendment of 2026-12-23 and the
Workshop CONTRACT's `lego-view`. The "Live data today" column below was written before that driver
and says there is no reader; it is out of date for what is listed here as built.
**Built:** the level read as "far or absent" at its undetected value, the interval between readings
against the maker's, and the distance moved between two readings. **Not built:** the two-target
bench, a measured range, beacon mode.

| The lesson's finding | What the Workshop could show | Live data today |
| --- | --- | --- |
| The proximity value is a reflected level on a scale of 0 to 100, not a distance, and 100 also means "not detected" | The raw value with a plain note that it is relative, and 100 drawn as "far or absent" rather than as a far distance | The EV3 reaches the Workshop through the gate and the connector, not the reader; no driver for the infrared sensor in `libs/sensor` today: not checked on a brick |
| The same wall reads differently by colour: in the lesson's model a dark surface at 0.1 reflectance reads like a light one at 0.8 from a third of the distance | A bench with two targets, a light and a dark, at marked distances, plotting the readings so the operator sees the curves part | No: needs a bench and the readings; the reflectances are assumed |
| A new reading arrives every 50 ms (20 Hz), so an approaching object moves 15 mm between two readings at an assumed 0.3 m/s | The reading rate seen on the stream beside the maker's 50 ms, and the distance an object could cover between readings at a speed the operator enters | The rate is a fact on the page; the stream's own rate: no source today |
| LEGO gives no maximum range in a length, only a nearer limit of about 1 cm | A measured range, from a recording against a tape, as the first range fact on the page, beside LEGO's "none stated" | No live data; a bench of the L-4 shape |
| Beacon mode is a level of the beacon's own signal, with a heading of -25 to 25 | The mode on the unit page, and a heading and proximity plot for a beacon moved around the sensor | Same as the first row: no reader driver |

## Touch: the EV3 and NXT touch sensors (`lessons/touch`)

**Built 2026-12-23 (the agent, against fakes: no brick ran):** the unit page's view of this sensor
from the live reading through the gate (the reader's `lego` driver, polled at 20 Hz, so every rate
is "as delivered through the gate"); see ADR-0042's second amendment of 2026-12-23 and the
Workshop CONTRACT's `lego-view`. The "Live data today" column below was written before that driver
and says there is no reader; it is out of date for what is listed here as built.
**Built:** the edge log of the presses as polled, Pressed and Bumped against the edges, and a
debounce window. **Not built:** the raw voltage and its timing (the gate gives the state only), a
measured bounce, the NXT touch reader's own path.

| The lesson's finding | What the Workshop could show | Live data today |
| --- | --- | --- |
| LEGO gives no bounce time, debounce or sample rate, so any count of presses depends on both | A raw edge log of a press with the timestamps of every change, so the operator sees the bounce of that unit and its length | The EV3's touch state comes through the gate; the raw voltage and its timing: not in the reader or the gate today |
| A press shorter than the program's loop is missed by Pressed and kept by Bumped (an assumed 80 ms tap against a 500 ms loop: seen 16 % of the time) | A presses-and-Bumped counter side by side with a count from the raw edges, so a miss shows as a difference | The state, yes through the gate; the Bumped memory is the EV3 software's, not read today |
| A debounce window trades delay for a clean edge (10 ms: at most 50 press cycles a second) | A debounce window setting on a bench, with the count it gives for a recorded press | No: needs the raw edges and a recording |
| The NXT page gives "single or multiple button presses" and no more | A page note that the NXT's states and rate are not stated by LEGO, and a measured count as a first fact | No NXT touch reader; the NXT's brick program has its own path: not checked |

## The other way round

A lesson's experiment (RFC-0049 L-4) and a Workshop bench (RFC-0042 V8) are the same thing: a
guided set of measurements against a prediction. Each lesson with an experiment is a candidate
bench mode on the unit page.

## Not covered

- Nothing here is designed: no screen, no layout, no option names. UXS-003 decides those.
- The lessons not yet written add their sections when they land.
- "Live data today" was read from the contracts, not checked on each device.

# PRD-009: learning the science of sensors, in the Workshop

**Status:** Proposed, 2026-12-21; lessons built 2026-12-22 for the stereo depth, the lidar, the
ultrasonic echo (one level), the time-of-flight zones and light and colour, with no screen (see
RFC-0049). The two halves, lessons and deep integration into
the Workshop, are the operator's ask; the scope below is a proposal for the operator to accept.
Three of its four questions were answered the same day (see the end); the notebook's form is open.

- **Authors**: drafted by an agent for Marko Dragoljevic
- **Surfaces**: the Workshop (`apps/workshop`): the sensor page and the unit page. The Observatory
  only later, as the home of an experiment's run (not built, see FR7)
- **Related**: [RFC-0049](../rfc/RFC-0049-teaching-the-science-of-sensors.md) (the design),
  [PRD-007](PRD-007-workshop.md) (the Workshop),
  [RFC-0042](../rfc/RFC-0042-the-workshop.md) (stages, benches, sessions, settings),
  [RFC-0043](../rfc/RFC-0043-sensor-profiles-and-units.md) (sensor pages, facts with quotes),
  [RFC-0046](../rfc/RFC-0046-bring-your-own-sensor.md) (kinds, catalogs),
  [ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) (the sensor viewer and its channels)

The operator's ask (2026-12-21): "Look at this and think how to build educational aspect to all
sensors in workbench, to bring more experience and how things work, and also be able to use
workbench to learn about science behind it all." After reading the proposal: "Yes, let's build PRD
and then RFC, so we have both lessons and deep integrations into workbench." ("Workbench" is the
Workshop.)

## Summary

The Workshop lists every sensor the lab owns, with the maker's facts and a live view of those that
have a reader. It does not say why a sensor behaves as it does. This product adds the science to
each sensor in two forms. **Lessons** explain how a kind of sensor works, at three levels, with
formulas that take their numbers from the Workshop's own data. **Deep integration** puts those
formulas on the sensor in front of you: click a pixel of a live depth image and the Workshop works
the equations with this unit's calibration and this frame's depth, every number linked to where it
came from.

The first lesson is stereo depth on the OAK-D Lite: how a disparity becomes a distance, why the
error grows with the square of the distance, and how a pixel becomes a point in space. It is based
on a handbook the operator supplied ("Stereo vision: from first principles to 3D robotics", eight
pages), whose numbers are nominal and illustrative; here they come from the unit.

## Who uses it

- **The operator, learning while building robots.** Has a sensor on the desk, wants to know why
  its numbers are what they are, and to set a robot's sensor values with understanding.
- **A newcomer to the lab.** Knows some programming, not the physics. Opens a sensor, reads how it
  works from the beginning, and checks it against the real unit.

An agent does not use this product; it reads the same facts through the Workshop's API.

## Jobs

1. **Understand a sensor's principle:** read a lesson at one of three levels (beginner,
   uncertainty, 3D), beside the facts of the sensor it is about.
2. **See the principle on a live unit:** pick a point on a live view and see the working with this
   unit's numbers.
3. **Check what the catalog says against physics:** a quoted fact either agrees with the
   calculation from first principles, or the page shows the working where it does not.
4. **Measure and compare:** run a guided experiment on a real unit, see the error against the
   formula's prediction, and compare two sensors on one scene.
5. **Take the work away:** export the lesson as a Python script with this unit's numbers filled in.

## What exists today

Each line says built or not built, as the repository's `AGENTS.md` rule 4 asks.

| Thing | State |
| --- | --- |
| Sensor pages with facts, each with a source, quote and date (`sensors/<id>/sensor.json`) | Built; sixteen pages, all `draft` |
| The unit page with a live viewer, depth hover readout, region statistics, point cloud | Built; tested on a fake device, not run on a real camera |
| The unit's intrinsics (`fx`, `fy`, `cx`, `cy`) in the live view | Built in the reader and viewer; not run on a device |
| The unit's baseline, read from its calibration file | Available in the file; no code reads it for a lesson. Not built |
| The Workshop's own "Learning the camera" section | Built; it holds and compares measured numbers. It is not a lesson |
| Lessons, "How it works", "Explain this pixel", physics checks, experiments, comparison, export | Not built |
| Benches (`sensors/benches/<kind>/`) | Not built for any kind |
| A recording as an Observatory run | Not built (RFC-0042 step V5b) |
| Links between the Workshop and Mission Control or the Observatory | Not built; the Workshop is a sibling |

The Workshop's design changes are on hold behind UXS-003, the shared design round with the robotics
lab, pending an advisor review. UXS-003 is not in this repository yet. This PRD and its RFC are
documents: every screen they describe follows UXS-003, and none is built before it settles.

## Functional requirements

Each requirement is **not built**.

### FR1: A "How it works" lesson for every sensor kind

A lesson is a document in the repository, one for each way a sensor measures, at three levels. The
levels follow the handbook: the idea and the basic formula; the uncertainty (how wrong, and why);
and where it sits in 3D. A sensor page shows the lessons that apply to it beside its facts.

| Lesson | Sensors | Science |
| --- | --- | --- |
| Stereo depth | OAK-D Lite, D435f | disparity, `Z = fB/d`, error growing as `Z²`, deprojection |
| Lidar | RPLIDAR C1 | direct time of flight, angular step, blind range, axial against radial range |
| Echo ranging | EV3 and NXT ultrasonic | echo timing at the speed of sound, the beam, the round trip |
| Zone time of flight | VL53L8CX | 940 nm pulses, a 65 degree field in 4x4 or 8x8 zones, ambient light |
| Detections | OAK-D Lite | a detector on the camera: boxes, classes and a confidence, a box's size and distance, the confidence threshold |
| Inertial | IMU, EV3 gyro, the iPhone's | turn rate, gravity, integration and drift, fusion on the chip |
| Light and colour (built 2026-12-22, no screen) | EV3 colour, NXT colour, NXT light | reflected against ambient light, height, spot and tilt, calibration with a black and a white reference, colour mode's few names against the raw number |
| Infrared proximity | EV3 infrared | a reflected level and not a distance, two parts turned outward, colour and sunlight, beacon mode |
| Touch | EV3 and NXT touch | a switch, bounce and debounce, how often a program looks, Bumped as a count of presses |
| The phone | iPhone 15 Pro | LiDAR, camera and motion fused into a pose |

A lesson uses only values it can name: a catalog fact, this unit's calibration, a live reading or
a physical constant. It never types a sensor's number into its text. Where a lesson needs a fact
the page does not have, the fact is added to the page first, with its quote and source
([RFC-0043](../rfc/RFC-0043-sensor-profiles-and-units.md) section 3.2).

### FR2: Honest labels on every number

Every number in a lesson or a worked equation carries one label: **nominal** (the maker's page),
**this unit** (its calibration), **measured** (a reading in this session), **constant** (a physical
constant with a source), **assumed** (the lesson's own choice, such as a 0.125 pixel error), or
**derived** (computed from others, listing their labels). A derived number is computed by the
Workshop's server and labelled derived; the pages compute nothing
([ADR-0005](../adr/ADR-0005-miniview-api-live-from-the-start.md), decision 1).

### FR3: Explain this pixel

On the unit page of a depth camera, a click on the live depth image opens a panel that works the
lesson's equations for that pixel: `u`, `v`; the depth `Z` of this frame; the disparity `d = fB/Z`;
the depth error for a stated disparity error; `X`, `Y`, `Z`; the range from the camera. Each number
links to its evidence: `f` and `cx` to the unit's calibration (by its hash), `B` to the sensor
page's fact and its quote, `Z` to this frame (the stream and the device's timestamp). A unit whose
calibration is not the one on record is shown as stale and its numbers as nominal.

### FR4: Physics checks of the catalog

A fact the lesson can compute carries a check: the computed value, the working, and a verdict,
agrees or disagrees. The EV3 ultrasonic page says 15 ms between new values at 250 cm; the echo
takes 2 × 2.5 m / 343 m/s, 14.6 ms, which agrees. A disagreement is a finding to open on the
page's fact, never a silent correction.

### FR5: Experiments are benches with a lesson around them

The error-against-distance experiment guides the operator: place a target at 0.5, 1, 2 and 4 m,
measure the true distance with a tape, take repeated readings at each, and plot the measured error
and spread against the formula's curve for this unit's `f` and `B`. It is the depth camera's
standard bench ([RFC-0042](../rfc/RFC-0042-the-workshop.md) section 3.5) with the lesson as its
guide, so learning and calibrating are one activity. The first version keeps its results with the
unit in the Workshop's state folder; it does not need the Observatory (FR7).

### FR6: Compare sensors on one scene

Show the predicted error curves of two or more depth sensors for the same scene, from their pages'
facts (the OAK-D Lite's 75 mm baseline against the D435f's), then the measured ones. The lesson
keeps axial depth `Z` apart from radial range. The lesson does not draw a stereo curve for a sensor
that does not measure by stereo; the iPhone's LiDAR is compared by measurement only.

### FR7: Experiments as runs in the Observatory

When the Workshop's recording becomes a session
([RFC-0042](../rfc/RFC-0042-the-workshop.md) step V5b), an experiment is recorded as one, listed
and replayed in the Observatory, and its session identifies the evidence for a sensor setting (for
example the navigator's `range_min_m` on the OAK page). This depends on work that is not built and
on the Workshop being joined to the Observatory; FR5 does not wait for it.

### FR8: A notebook to take away

Each lesson exports as a Python script with this unit's baseline and `K` matrix filled in and, if
a snapshot exists, the name of a recorded frame to load. The script runs on the operator's own
Python; the lab gains no dependency.

## Out of scope

- Changing any sensor value, profile or robot behaviour. A lesson and an experiment never feed the
  navigator ([ADR-0022](../adr/ADR-0022-the-truth-rule.md)); a setting changes only by the
  Workshop's proposal path ([RFC-0042](../rfc/RFC-0042-the-workshop.md) section 3.7).
- Quizzes, grading and accounts.
- Factory calibration with a checkerboard (it needs OpenCV; PRD-007 puts it later).
- Latency lessons or checks: the reader does not measure latency, and the lab's rule is that
  latency is measured, never declared ([RFC-0046](../rfc/RFC-0046-bring-your-own-sensor.md)
  section 3.4a).
- A learning app separate from the Workshop, and Jupyter as the place where lessons live.
- The LEGO sensors' live views: they are read through the gate and the connector, and have no
  reader channel ([ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) decision 8). Their lessons work
  from the catalog and a typed reading only.

## Success measures

Each is a target, not a fact; none is measured.

| Measure | Target |
| --- | --- |
| A newcomer explains why the OAK's depth error at 4 m is about 16 times the error at 1 m, using the numbers their own unit's panel shows | 3 of 3 newcomers, in a sitting |
| Every number in a lesson resolves to a fact, a calibration key, a live value or a constant | 100%, checked in CI |
| Every worked example in a lesson recomputes to the figure printed | 100%, checked in CI |
| Physics checks on the catalog | every fact a lesson can compute has one |
| A pixel's explanation appears after a click | under 1 s on the desk (to be measured) |
| An experiment's measured error at 1, 2 and 4 m is shown against the prediction | for the OAK-D Lite on a real unit; not yet run |

## Questions answered by the operator (2026-12-21)

1. **The handbook.** It was written by an agent for the operator, from their questions and their
   learning path, so a lesson may reuse its wording and figures. The figures are recomputed from
   the lesson's own `examples` (RFC-0049 section 3.4), not copied as numbers.
2. **When the screens are built.** The lesson files, the loader, the checks and the API come
   first; every screen waits for UXS-003. ("yes")
3. **Which sensor after the OAK.** The Intel RealSense D435f, then the lidar, then the iPhone.
   The D435f's page needs a sourced baseline fact first; it has none today. The ultrasonic and the
   rest follow.

## Open question

- **The notebook's form (question 4).** A plain `.py` script with `# %%` cells, or an `.ipynb`
  file? The operator asked for an explanation and has not chosen. Recommendation: the `.py`: it
  runs anywhere, VS Code shows its cells, and it reads in a diff; an `.ipynb` needs Jupyter. It is
  the last step (RFC-0049 L-10), so it can wait.

## Not covered

- The design: [RFC-0049](../rfc/RFC-0049-teaching-the-science-of-sensors.md).
- The look of any screen: UXS-003.
- Whether the handbook's equations suit a given unit's real lens (distortion, rectification): the
  OAK lesson says what it ignores, and a check on a device settles the rest.
- Nothing here was run on a real sensor.

# RFC-0049: Teaching the science of sensors: lessons, and their integration into the Workshop

**Status:** Proposed, 2026-12-21; steps L-0, L-1, L-2 and L-6 built 2026-12-22 (the loader, the lint,
the constants, the stereo lesson for the OAK and the D435f, the lesson routes, the comparison and the
two physics checks), the lidar lesson of L-7, the time-of-flight zones and inertial
lessons of L-8, the full echo-ranging lesson of L-9, the camera-image lesson of L-13 and the light
and colour lesson of L-14 and the infrared and touch lessons of L-15 and L-16 built 2026-12-22, the
rest not built. The screens (step 6 of the Workshop's order: the Learn page, "How it works" on the
sensor and unit pages, the palette verbs) built 2026-12-23, and the visual lessons (formulas in
TeX set by KaTeX, SVG figures) built 2026-12-23, see the last amendment.
**Date:** 2026-12-21
**Product:** [PRD-009](../prd/PRD-009-learning-the-science-of-sensors.md), from the operator's ask of
2026-12-21: "think how to build educational aspect to all sensors in workbench ... and also be able
to use workbench to learn about science behind it all", then "so we have both lessons and deep
integrations into workbench".
**Builds on:** [RFC-0042](RFC-0042-the-workshop.md) (stages, benches, sessions, settings, sections
3.4 to 3.7), [RFC-0043](RFC-0043-sensor-profiles-and-units.md) (the sensor page and its facts,
section 3.2), [RFC-0046](RFC-0046-bring-your-own-sensor.md) (kinds, maturity, catalogs, the
amendment of 2026-12-18), [ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) (the reader, its
channels, derived numbers from the source), [ADR-0005](../adr/ADR-0005-miniview-api-live-from-the-start.md)
(pages draw, they do not compute).
**Design:** the screens follow UXS-003, the shared design round with the robotics lab. Workshop
design changes are on hold behind an advisor review, and UXS-003 is not yet in this repository.
This RFC specifies data, files, routes and checks; where it says a section or a panel, the
arrangement is UXS-003's.

## 1. Motivation

The Workshop shows what a sensor is and what it reads. It does not show why it reads that. The
operator, who owns the sensors and builds the robots, asked to learn the science behind each one
inside the Workshop, and to have it integrated with the live unit and not as a separate manual.

The material exists: a handbook the operator supplied
("Stereo vision: from first principles to 3D robotics", eight pages) takes stereo depth from
disparity, through the error that grows with the square of the distance, to deprojection and point
clouds. Its numbers are, in its own words, "nominal illustrative calibration, not measurements from
your camera". The Workshop holds the real ones: the maker's facts with quotes, the unit's
calibration file, and the live frame. This RFC joins the two so that a worked equation uses the
unit's numbers, each linked to where it came from.

## 2. What there is (read 2026-12-21, on main at `8ebffcd1`)

### 2.1 The Workshop is a sibling of the lab

`libs/sensor` imports nothing of the repository's (`scripts/check_boundaries.py`,
`ALLOWED["outpost_sensor"]` is an empty set). `apps/workshop` imports `runfile` only, since 2026-12-21
(`ALLOWED["outpost_workshop"]` is `{runfile}`, never its truth modules), to read the lab's one
installation file; it has no link to or from Mission Control or the Observatory. The decisions that
would join them exist and are not built (RFC-0042
sections 3.5 and 3.8, ADR-0042 decisions 3, 5 and 9, RFC-0043 section 3.4, RFC-0046 CAT-3). A
Workshop recording is an MCAP file in the reader's recordings folder, not a run: RFC-0042 step V5b
is not built, so the Observatory does not list it.

### 2.2 What each piece the lessons need is, built or not

| Thing | State | Where |
| --- | --- | --- |
| Sensor pages: facts with `value`, `unit`, `source`, `quote`, `read_at`; some with a vocabulary `term` | Built; sixteen pages, all `draft` | `sensors/<id>/sensor.json`, `apps/workshop/src/outpost_workshop/sensorpage.py` |
| OAK page facts a stereo lesson needs: baseline, mono and colour field of view, error under 4 m, ideal range, `min_z_m` | Built | `sensors/oak/sensor.json`: `stereo_baseline_m` (term `depth.baseline_m`, 0.075 m), `mono_hfov_deg` (73), `colour_hfov_deg` (69), `depth_error_below_4m_pct` (2), `stereo_ideal_range_m`, `min_z_m` |
| D435 page baseline fact | Not built: the page has none | `sensors/d435/sensor.json` |
| Lidar page: sampling rate, blind range, method | Built: `sample_rate_hz` 5000, `blind_range_m` 0.05 (term `scan.range_min_m`), `ranging_method` DTOF | `sensors/lidar/sensor.json` |
| Lidar scan rate, angular resolution, range accuracy and resolution | Built 2026-12-22 (L-7), from the maker's Spec page: `scan_frequency_typ_hz` 10, `scan_frequency_min_hz` 8, `scan_frequency_max_hz` 12, `angular_resolution_deg` 0.72, `range_accuracy_mm` 30, `range_resolution_mm` 15; none names a vocabulary term, because the C1's reader reports none of them and Promote would count a named term the device lacks as `not_reported` | `sensors/lidar/sensor.json` |
| The colour cameras' pixels, field of view, rate and shutter | Built 2026-12-22 (L-13), each with its quote and place: on `sensors/oak` the active pixels (4208 x 3120), the rate written with them (60 fps), the vertical field of view (54 deg, the product page) and the colour and mono shutters (rolling, global; the maker's datasheet, which is a second document of the page); on `sensors/d435` the colour field of view (69 deg horizontal, 42 vertical), the colour sensor (OV2740) and the largest colour stream (1920 x 1080 at 30 fps); on `sensors/iphone15pro` the focal length (24 mm) and the pixel count (48 million) of Apple's "48MP Main: 24 mm" line. None names a vocabulary term | `sensors/oak`, `sensors/d435`, `sensors/iphone15pro` |
| EV3 colour and NXT light facts for a light lesson | Built 2026-12-22 (L-14), quoted from LEGO's documents: `sensors/ev3-col` (best distance in module distances, peak sensitivity 900 nm, backlight cancelling at 1000 Hz, the 100 top, 7 colours, the LEDs, the raw range 4095, calibration, the room's light) and `sensors/nxt-light` (the brick's 333 Hz, 10-bit converter and 3 ms, the schematic's labels); `sensors/nxt-col` has only its product sentence | `sensors/ev3-col/sensor.json`, `sensors/nxt-light/sensor.json` |
| EV3 ultrasonic: maximum range, update interval, carrier, receive beam angle | Built: `range_max_cm` 250, `update_interval_ms_at_max_range` 15, `carrier_khz` 40, `receive_beam_angle_deg` 90 | `sensors/ev3-us/sensor.json` |
| Ultrasonic facts of the echo-ranging lesson | Built 2026-12-22 (L-9), each quoted from LEGO's own documents. EV3: `resolution_cm` 0.1, `burst_pulses` 12, `min_range_cm` 3, and the statements `reports_nearest_object`, `listen_mode`, `hard_surfaces_work_best`, `soft_targets_may_be_missed`, `rounded_or_angled_targets_harder`, `wide_field_of_view`. NXT, from LEGO's 2009 Overview page: `range_max_cm` 255, `precision_cm` 3, and the statements `measures_echo_time`, `large_hard_targets_read_best`, `soft_curved_thin_small_targets_difficult`, `sensors_in_one_room_interrupt`. None names a vocabulary term | `sensors/ev3-us/sensor.json`, `sensors/nxt-us/sensor.json` |
| A physical constant (speed of sound) in the catalog | Not built. The lab's documents use 343 m/s in prose only | |
| The unit's depth intrinsics `fx fy cx cy`, width and height | Built in the reader and the viewer; not run on a device | `Device.intrinsics(stream)` (`libs/sensor/src/outpost_sensor/device.py`), the `/<name>/calibration` channel (`foxglove.CameraCalibration`), `libs/web/viewer/viewer.js` (`calibrations`) |
| Which camera those intrinsics are | The colour camera's: the OAK depth is aligned to `CAM_A` (`ALIGN_TO` in `drivers/oak_device.py`) | |
| The unit's baseline | In the calibration file only: `calibration.read` returns `{calibration, sha256}`, the device's `eepromToJson()`. No code extracts a baseline from it. Not built | `libs/sensor/CONTRACT.md` (`calibration.read`, `calibration.file`) |
| The Workshop keeps a unit's calibration file and hash and marks a unit stale when the device's hash differs | Built | `factory_calibration` in the units file; `stale` of `GET /units/{label}/live` |
| The D435f's calibration hash | Not recorded: "not yet read by the reader" | `apps/workshop/tests/fixtures/units.json` |
| A depth value at one pixel | The viewer shows it from the frame on screen (hover). The reader has no read for it. `stats.region` gives the mean, spread and fill of a region, per connection. Not built as a read | `libs/web/viewer/viewer.js`; `libs/sensor/CONTRACT.md` (`stats.region`) |
| The reader's numbers | `SensorStats`: frames, drops (cumulative since start) and `rate_hz`. **No latency is measured** | `libs/sensor/src/outpost_sensor/stats.py` |
| The iPhone's intrinsics | In each image message; kept as the stream's `intrinsics()`. Built; not run on a phone | `drivers/iphone.py` |
| The unit page's "Learning the camera" | Built: the numbers table, Hold and the verdict. It compares measured numbers; it teaches nothing | `apps/workshop/CONTRACT.md`, "The pages" |
| A sensor page "How it works", "Explain this pixel", physics checks, lessons | Not built | |
| Benches | Not built for any kind: `sensors/benches/` does not exist and every kind's `benches` is "not built" | `libs/sensor/src/outpost_sensor/kinds.json` |
| A recording as a session, a result as a setting's `evidence` | Not built (V5b). A setting's `evidence` holds session ids; the OAK's `range_min_m` has `evidence: []` and `value: null` | `sensors/oak/sensor.json` |
| Viewer channels per kind | Built for `depth_image`, `image`, `scan2d`, `imu`, `odometry`, `detections`. Not built for `range`, `colour`, `gyro`, `touch`, `tof8x8`, `camera`: the LEGO sensors come through the gate and the connector | `kinds.json` |

### 2.3 Where the proposal differs from what exists

These are the places where the idea the operator read is not yet the code:

- **The depth intrinsics are the colour camera's, not the stereo pair's.** The OAK depth image is
  aligned to the colour camera, so the reader's `fx` and `cx` give `X` and `Y` correctly, but the
  disparity of a pixel belongs to the stereo pair's rectified focal length. `d = fB/Z` therefore
  needs the pair's `f` and `B`, from `calibration.read`, and not the depth channel's `K`.
- **The baseline is not available from the reader.** Only the full calibration holds it, and no
  code reads it. The fixture of an OAK calibration (`libs/sensor/tests/fixtures/oakd-lite-calibration.json`)
  is made up ("a made-up file of the OAK-D-Lite calibration's shape", its test's docstring), so it
  proves the shape and nothing about a unit.
- **There is no "Learn" level, and the sensor page has no tabs.** "Learning the camera" already
  names the unit page's numbers table, so the new part is "How it works", a section.
- **A recording does not become a run.** Experiments cannot land in the Observatory, and cannot
  be a setting's evidence, until V5b. Section 3.5 keeps their results with the unit meanwhile.
- **The iPhone's LiDAR is not stereo.** The `Z²` law is stereo's. A predicted curve is drawn only
  for stereo sensors; the iPhone is compared by measurement.
- **Pages compute nothing** (ADR-0005 decision 1; ADR-0042 decision 6). The proposal said derived
  values are "computed in the page"; here the Workshop's server computes them and the page draws.

## 3. Proposal

### 3.1 Lessons are files in `lessons/`

A lesson is a folder at the repository root, outside `sensors/` (whose folders are sensor models:
`sensorpage.catalog()` refuses a folder without a `sensor.json`) and outside `docs/` (the strict
docs build would print its placeholders as text):

```text
lessons/
  constants.json            physical constants, each with source, quote and date
  stereo-depth/
    lesson.json             what it applies to, its inputs, formulas, examples and checks
    basics.md               level 1
    uncertainty.md          level 2
    3d.md                   level 3
```

A lesson is named for a way of measuring, not for a kind: stereo depth serves two cameras, and the
iPhone's LiDAR is also a `depth_image` that stereo's formulas do not describe. `lesson.json`:

```json
{
  "lesson_version": 1,
  "id": "stereo-depth",
  "title": "Stereo depth: from disparity to a point in space",
  "sensors": ["oak"],
  "levels": [
    {"id": "basics", "title": "Beginner", "file": "basics.md"},
    {"id": "uncertainty", "title": "How wrong, and why", "file": "uncertainty.md"},
    {"id": "3d", "title": "A pixel in space", "file": "3d.md"}
  ],
  "inputs": {
    "B": {"from": "fact", "term": "depth.baseline_m", "unit": "m",
          "unit_source": {"from": "calibration", "path": "cameraData.1.extrinsics.translation.x",
                          "scale": 0.01, "abs": true}},
    "hfov": {"from": "fact", "key": "mono_hfov_deg", "unit": "deg"},
    "W": {"from": "stream", "name": "depth.width", "unit": "px"},
    "Z": {"from": "live", "name": "depth.z_mm", "unit": "mm"},
    "dd": {"from": "assumed", "value": 0.125, "unit": "px", "why": "a subpixel matching error"}
  },
  "formulas": {
    "f": {"expr": "W / (2 * tan(radians(hfov) / 2))", "unit": "px"},
    "d": {"expr": "f * B / Z", "unit": "px"},
    "dZ": {"expr": "Z * Z * dd / (f * B)", "unit": "mm"}
  },
  "sources": [{"input": "B"}, {"input": "hfov"}, {"input": "W"}, {"input": "Z"}, {"input": "dd"},
              {"text": "Text adapted from the handbook ..."}],
  "examples": [{"given": {"B": 0.075, "hfov": 73, "W": 640, "Z": 4000, "dd": 0.125},
                "expect": {"f": 432.46, "dZ": 61.66}, "tolerance": 0.005}],
  "checks": []
}
```

The file shows the shape. Each real key must exist when the lesson is written; the keys above are
`oak`'s (`stereo_baseline_m` carries the term `depth.baseline_m`, `mono_hfov_deg` is a fact key).
The calibration path is the depthai file's `cameraData`, a list of `[socket, record]` pairs
addressed by socket; the scale 0.01 assumes the file holds centimetres, which the fixture suggests
and a device must confirm (section 8).

- **Applies to** is an explicit list of sensor ids in the shared catalog (`"sensors": ["oak"]`; the
  D435 joined the stereo lesson at L-6, 2026-12-22); a private model adopting a lesson by its
  terms is later.
  A lesson must name at least one, so that a sensor page lists its lessons and a Learn page links
  each lesson back to its sensors.
- **Sources** (decided 2026-12-22, section 3.3 check 8): a top-level `sources` list credits where
  the lesson's data and words come from. An entry is `{"input": "B"}`, naming an input, or
  `{"text": "..."}`, crediting the lesson's wording. Every input has exactly one entry and at least
  one `text` entry exists. The entry holds no source of its own: the page renders it from the
  input (a fact's page, key, source and quote; a constant's source and quote from
  `constants.json`; an assumed value labelled assumed, with its `why`), so a quote is never copied
  and cannot drift from its page. Each level file may end with the reserved slot `{{sources}}`,
  which the page fills with that list; `sources` therefore cannot name an input or a formula.
- **Levels** are Markdown files. The three the handbook has: basics (the idea and the basic
  formula), uncertainty (the derivative and the error law), 3D (deprojection, `K`, range, point
  clouds). A lesson may have fewer, never other names, so the pages can offer the same three.
- **Prose never types a value.** A slot, `{{B}}` or `{{dZ}}`, names an input or a formula and is
  filled from section 3.2. A number with a unit in prose outside a slot and outside a declared
  example fails the lint of section 3.3. Equations are written in plain text and code format, as
  the repository's documents do.

### 3.2 Inputs, labels and evidence

An input has a `from`. Each source has a label, and each carries an **evidence handle** that the
page renders as a link:

| `from` | Label | Resolved from | Evidence handle |
| --- | --- | --- | --- |
| `fact` | nominal | a fact of the sensor page, by `key`, or by vocabulary `term` where the fact carries one | page id, fact key, value, unit, `quote`, `source`, `read_at` |
| `calibration` | this unit | the unit's calibration file (`calibration.read`) by `path`, with a `scale` and `abs` to reach the input's unit | unit label, calibration `sha256`, the path, whether the record's hash equals the device's |
| `stream` | this unit | the stream's mode or intrinsics from the reader (`/<name>/calibration`, `streams.list`) | reader, stream, the frame's `frame_id` |
| `live` | measured | a reading the reader gives for this frame | reader, stream, the device's timestamp, the pixel |
| `constant` | constant | `lessons/constants.json` by key | source, quote, `read_at` |
| `assumed` | assumed | the lesson's own value | the `why`; the page lets the reader change it |
| a formula | derived | the expression over other inputs | the labels of its inputs, and the expression |

A `fact` input is nominal. If the lesson names a `unit_source`, the value from this unit's file
replaces it when a unit is chosen, and the label becomes this unit. Both values are shown: the OAK
page says 75 mm and the unit's file may say another number. The difference is part of the lesson.
A unit whose recorded calibration hash differs from the device's (`stale` of
`GET /units/{label}/live`) is shown with its nominal values and a note, never with the stale file.

**Units are checked, not trusted.** Every unit an input or a formula names is in a conversion table
to base units (`m`, `s`, `px`, `rad`; `mm`, `cm`, `deg`, `kHz` and the other units the pages use),
and a unit the table lacks refuses the lesson. Values are evaluated in each input's own unit, as the
lesson's examples give them (`hfov` in `deg`, `radians(hfov)` as written); the evaluator carries each
number's dimension and scale, derives the unit of an expression from its inputs, refuses a mismatch
with the unit the formula declares, and converts the result to that declared unit (decided at L-0,
2026-12-22). A fact whose unit differs from its input's is converted when it is the same dimension
and refused when it is not. A fact with no number (`value: null`) is a refused input (decided at
L-0).

**Expressions are evaluated by a small evaluator, not by Python's `eval`:** the syntax tree allows
numbers, names of inputs and formulas, `+ - * / **`, and the calls `sqrt`, `tan`, `atan`,
`radians`, `degrees`, `abs`, `min` and `max`. Anything else refuses the lesson.

**A constant is not a robot value.** `lessons/constants.json` holds physics only (the speed of
sound at 20 degrees Celsius and its dependence on temperature, the speed of light). It never holds
a sensor's or a robot's value, so AGENTS.md rule 1 ("the profile is the only source of a robot
value") and the catalog's rule for sensor values are untouched. Each constant carries a source, a
quote and a date as a fact does; none is read yet.

### 3.3 How a lesson is validated

`apps/workshop/tests/test_lessons.py` (not built) reads `lessons/` and `sensors/` by path, as the
Workshop's other tests read `sensors/`, and fails when:

1. a `fact` input names a key or term the listed sensors lack, or a `sensors` id has no page;
2. a unit is not in the conversion table, or a formula's derived unit differs from its declared one;
3. a slot in a level file names nothing, or an input or formula is used by no level;
4. a number with a unit appears in prose outside a slot and a declared example;
5. an example does not recompute: each `expect` value is recomputed from `given` and must agree
   within `tolerance` (relative). The handbook's figures are the first examples: 432.5 px,
   32.4375 px at 1 m, and 3.85, 15.41, 61.66 and 246.65 mm of error at 1, 2, 4 and 8 m for a
   0.125 px error (recomputed here: 3.854, 15.416, 61.663 and 246.654 mm for `f` = 432.455 px; the
   handbook's last figure, 246.63, uses 432.5);
6. a `checks` entry (section 3.4) names a fact the page lacks;
7. any lesson file mentions a robot, `profile.json` or a path under `robots/`;
8. the lesson has no `sources` list, the list names an input the lesson lacks or names one twice,
   an input has no entry, or no entry credits the text (added 2026-12-22, section 3.1).

**Decided at L-0 (2026-12-22), how the checks above are read:**

- The sample in section 3.1 is a shape only; it is not a lesson that passes the lint.
- A lesson has at least one level; examples are optional.
- Check 3: an input or formula is used when a slot names it, or when the expression of a used
  formula names it (transitively); an input that only feeds a slotted formula needs no slot.
- Check 4: a number followed by a unit of the table, or `%`, in a level file, code spans included,
  fails unless its value equals a number in some example's `given` or `expect`.
- Check 5 runs only on a lesson whose checks 1 and 2 passed, so one fault gives one finding.

**Decided at L-1 (2026-12-22), on the operator's rule that every lesson credits where its data comes
from so it can be trusted:** check 8 and the `sources` list of section 3.1. The check reads the
shape of the list and its coverage of the lesson's own `inputs`; the inputs of a `checks` entry are
credited by the check itself and are not in `sources`. A fact's own `source` and `quote` are
required by the sensor page's loader, so check 8 does not test them again.

**Decided at L-2 (2026-12-22), the order of the Learn list is data:** `lessons/order.json`,
`{"order": [id, ...]}`, is the order the list follows (a lesson it does not name follows, by id). The
lint reports it as check 0, like a file that cannot be read: an order that names a lesson with no
folder, a lesson folder the order does not name, an id given twice, a missing or malformed file.

The check that a lesson's prose agrees with its formulas is the example: the numbers a reader sees
in the sentence are slots, so a changed fact changes the sentence and the example fails loudly.

### 3.4 Where it shows in the Workshop

Built at L-2 (2026-12-22), additive to the Workshop's contract, which stays number 1: the two
lesson routes, `lessons` and `checks` on `/sensors/{id}`, and the physics checks below. Every other
route of this section (explain, compare, notebook, results) is **not built**. (The screens for the
built routes came on 2026-12-23: the amendment "what the lesson screens showed", below.) The
shape of what the built routes answer is in `apps/workshop/CONTRACT.md`,
"Lessons". All derived numbers are computed by `apps/workshop/src/outpost_workshop/lesson.py` and
`lessonview.py` (standard library only) and drawn by the pages.

**Lessons are seen in context first, and also together** (operator, 2026-12-22): a lesson shows on
each sensor page that lists it ("How it works"), and a learning section lists every lesson stacked,
each pointing back to the sensors it covers (its `sensors`). The routes and screens are L-2 and the
design's; this decision only fixes the data each lesson must carry.

**The sensor page, "How it works" (routes built at L-2).** `GET /api/v1/lessons` lists each lesson
with its sensors.
`GET /api/v1/lessons/{id}?sensor=ID` answers the lesson with every slot resolved from the page's
facts: nominal values only, each with its handle. The sensor page gets a section for each lesson
that lists the sensor, offering its levels. No unit, no live reader and no simulator are needed,
so it works for every sensor, including the LEGO ones that have no reader channel. The sensor
page's own answer (`/sensors/{id}`) gains `lessons`: the ids that apply.

**Physics checks, annotations on facts.** A lesson's `checks` list says which fact it can compute:

```json
{"sensor": "ev3-us", "fact": "update_interval_ms_at_max_range",
 "inputs": {"range_max": {"from": "fact", "key": "range_max_cm", "unit": "cm"},
            "c": {"from": "constant", "key": "speed_of_sound_air_20c"}},
 "expr": "2 * range_max / c", "unit": "ms", "agree": "fact_precision"}
```

`agree: fact_precision` means the computed value, rounded to the fact's significant figures,
equals the fact: 2 × 2.5 m / 343 m/s is 14.58 ms and the fact says 15 ms, so it agrees. The sensor's
answer carries, for each checked fact, `{computed, unit, working, verdict}` with the verdict
`agrees` or `disagrees`; the page shows it beside the fact. A `disagrees` is shown with its working
and is never applied: the page's fact stands, with its quote, until a person changes it by the
catalog's reviewed path.

Built at L-2 (2026-12-22), and run against the catalog's pages: the check entry is `sensor`,
`fact`, `inputs`, `expr`, `unit` and `agree`, and `agree` is `fact_precision` or `implication`. The
sensor's answer carries `checks` (not nested under the fact) with `{lesson, fact, fact_value,
fact_unit, computed, unit, working, rule, inputs, verdict}`, and `compared` for `fact_precision`;
the verdict is `agrees`, `disagrees` or, for an implication, `implies`. The significant figures of
a fact are the digits of its value without the trailing zeros of a whole number (15 has two, 250
has two, 14.6 has three), and halves round up. Results: the EV3 ultrasonic's update interval
**agrees** (14.58 ms computed, the fact 15 ms), and the OAK's 2 % **implies** a disparity error of
0.1622 px, as worked below. The ultrasonic's check lives in `lessons/echo-ranging/` (built at L-2 as
one level, the round trip, and widened at L-9 to three levels and two sensors), and the OAK's in
`stereo-depth`, beside the formula `dd_maker` that gives the same number. Two checks are worked, as
follows:

- the EV3 ultrasonic, above: agrees;
- the OAK's `depth_error_below_4m_pct`: 2 % of 4 m is 80 mm, and the error law gives that at a
  disparity error of 0.162 px (`0.02 × 4 × f × B / 4²` with `f` 432.455 px, `B` 0.075 m). This is
  an implication, not a verdict: the lesson states it ("the maker's figure holds only with
  matching finer than a fifth of a pixel") and gives no `agrees`.

**The unit page, "Explain this pixel".** `GET /api/v1/units/{label}/explain?lesson=ID&stream=depth&x=U&y=V`
(and an optional `dd` for the assumed error) answers the lesson's formulas for one pixel:

```json
{"unit": "OAK-1", "lesson": "stereo-depth",
 "pixel": {"x": 400, "y": 200, "valid": true},
 "frame": {"reader": "x3", "stream": "depth", "time_ns": 0, "width": 640, "height": 480},
 "calibration": {"sha256": "...", "stale": false},
 "steps": [{"name": "d", "expr": "f * B / Z", "value": 0.0, "unit": "px", "label": "derived",
            "inputs": [{"name": "f", "label": "this unit"}, {"name": "B", "label": "this unit"},
                       {"name": "Z", "label": "measured"}],
            "evidence": {"kind": "derived"}}]}
```

The numbers are placeholders; the shape is the proposal. A pixel with depth 0 (no reading) answers
`valid: false` and no steps, as the viewer draws it black. The steps are the lesson's formulas in
order: `u`, `v`; `Z` of the frame; `d = fB/Z`; `ΔZ` for `dd`; `X = (u − cx)Z/fx`,
`Y = (v − cy)Z/fy`; the range `sqrt(X² + Y² + Z²)`, which differs from `Z` and is the number a
radial sensor gives. A click on a depth pixel calls it. Each step's inputs link to their handles:
`f` and `B` to the calibration section of the unit page (by hash) and to the sensor page's fact and
quote, `Z` to the frame.

**Experiments.** An experiment is a bench with a lesson around it (section 3.5).

**Comparison.** `GET /api/v1/lessons/{id}/compare?sensors=oak,d435&z=0.5,1,2,4,8` answers each
sensor's predicted error at each distance from its page's facts with one assumed `dd` for both,
so the difference comes from `f` and `B` and not from a different assumption. A sensor whose page
lacks an input answers `{"missing": ["depth.baseline_m"]}` and is not drawn. A measured curve is
added from experiment results (section 3.5) or sessions. The lesson keeps two distances apart:
`Z` is along the optical axis, the range is along the ray to the point.

**Built at L-6 (2026-12-22): the comparison.** `GET /api/v1/lessons/{id}/compare?sensors=oak,d435&z=1,2,4&dd=PX&d=PX`
answers, for each sensor in the order asked, the focal length in pixels, the depth error at each
distance for one `dd`, the disparity of a point at each distance and the depth of one disparity
(`d`), each from the lesson's own formulas, and names which numbers are the page's facts (with their
quote and source) and which are assumed and shared. The distances are in metres in the query and in
millimetres in the answer; the default is 1, 2 and 4 m, not the sketch's five. The lesson says which
inputs and formulas it varies and reads in a `compare` block, so the route knows no formula by
name. A sensor whose page lacks an input is `{missing: [...]}` (the fact's term or key) and is not
drawn. The measured curve is not built (it waits for experiment results, L-4). The full shape is in
`apps/workshop/CONTRACT.md`, "Lessons".

**The notebook.** `GET /api/v1/units/{label}/notebook?lesson=ID` answers `text/x-python`: the
lesson's formulas as Python, `K` and the baseline filled in with a comment on every number giving
its label and handle, the `dd` it assumed, and, if the reader has a snapshot
(`record.list`, built), its file name to load. A driver setting in it comes from the unit's
preset and the maker's dump kept with that preset, never from a recording. The script imports
`numpy` as the handbook's does; that is the reader's own environment, not the lab's.

### 3.5 Experiments: a bench with a lesson, results kept with the unit first

A bench file is RFC-0042 section 3.5's: kind, scene, targets, procedure, gap rules, `truth`,
`score`. It gains one additive key, `lesson`: `{"id": "stereo-depth", "experiment": "error-vs-distance"}`.
The depth bench of RFC-0042 (V8) is the file the OAK experiment is. Its steps are the handbook's:
a textured target at 0.5, 1, 2 and 4 m; the truth a tape (`tape`, ±2 mm); repeated readings per
step; mean error and standard deviation against the truth; then repeat on a plain surface and in
different light; then move the target sideways at a fixed `Z` and watch `X` change while `Z` does
not.

Two facts of the OAK shape the steps. `min_z_m` is 0.8 m at 800p without extended disparity, so
a 0.5 m step is marked "expected: no reading" for that mode, and the experiment starts its
distances where the unit's mode has readings. And the error at 4 m compared with 1 m is the lesson's
point, so the 1 m and 4 m steps are required, the others optional.

**Until V5b, results are kept with the unit, not in the Observatory.** Benches, sessions and the
link to the Observatory are not built, and the Workshop is not joined to Mission Control or the
Observatory. The first experiments therefore need none of them:

- The page prompts each step ("put the board at 1.00 m") and the operator types the tape
  distance. The page sets this connection's `stats.region` on the board's centre (built), and the
  Workshop reads the reader's `mean_mm`, `std_mm` and `fill` for it: the reader computes them,
  as ADR-0042 decision 6 asks.
- The Workshop computes the error against the tape, the prediction for this unit's `f` and `B`,
  and the ratio between the steps, and the page draws the points on the predicted curve.
- On Save the Workshop writes **one results file** in its state folder,
  `lesson-results/<sha256>.json`, named by the hash of its bytes as presets are: the unit label,
  the lesson and experiment, each step's tape distance (with its ±2 mm), `n`, the reader's numbers,
  the calibration hash, the firmware and the reader's settings in force. It is the Workshop's
  fourth write (the contract names three), additive. The unit page lists the unit's results beside
  its history.
- A results file is **not a setting's evidence**: `evidence` holds session ids (RFC-0043 section
  3.2), and none exists. The unit page says so beside Save. The OAK's `range_min_m` stays
  `null` with `evidence: []` until a session earns it.

**When V5b and the bench files exist,** the same experiment runs as a session (`kind: "bench"`,
the stand as the run's robot, RFC-0042 section 3.5), the Observatory lists it, and the session id is
the evidence of a proposal (section 3.7 of RFC-0042). Joining the Workshop to the Observatory is
that work's, not this RFC's. A run header's `kind` is a string in `libs/runfile` (`schemas.py`),
and whether the Observatory opens a run whose key begins `workshop/` is not checked (RFC-0042
section 8).

### 3.6 What each piece needs from the reader

| Piece | Needs | Has it today |
| --- | --- | --- |
| Sensor page lessons, physics checks, comparison from facts | The sensor pages and the constants file | Yes, for the facts listed in section 2.2; the lidar scan rate, the D435's baseline and the constants are missing |
| Explain this pixel: `Z` and its frame | A depth value at one pixel with its device timestamp | Not as a read. Options: a new read `stats.pixel {stream, x, y}` answering `{z_mm, time_ns, width, height}`, or a 1 by 1 `stats.region`. Choose at step L-3 after checking that a region set by the Workshop's own connection does not disturb a viewer's |
| `cx`, `cy`, `fx`, `fy` of the depth stream | `/<name>/calibration` | Yes, as the colour camera's, aligned |
| The stereo pair's `f` and `B` | `calibration.read`, the file's `cameraData` and `stereoRectificationData` | The file, yes; an extraction for the OAK, no |
| The same for a D435f | `rs.intrinsics` and the extrinsics | No: `pyrealsense2` was never run on a device, and the unit's hash is not recorded |
| The unit's calibration is the device's | the record's hash against `calibration.read`'s | Yes (`stale`) |
| An experiment's numbers | `stats.region` (`mean_mm`, `std_mm`, `fill`) | Yes |
| An experiment's drops and rate | `SensorStats` | Yes. No latency, and this RFC uses none |
| A lesson's `K` for the phone | the image message's `fx fy cx cy` | Yes; not run on a phone |

### 3.7 Seams and the truth rule

- **A lesson never feeds the navigator** ([ADR-0022](../adr/ADR-0022-the-truth-rule.md)). Lessons,
  results and explanations are Workshop data. No package that a navigator imports reads
  `lessons/`, and `navcore` may not import `outpost_workshop`. A setting reaches a robot only by
  RFC-0042 section 3.7's proposal path, which this RFC does not change.
- **Rule 1.** A lesson holds no robot value: constants are physical, inputs are facts, calibration
  or readings. Test 7 of section 3.3 keeps `lessons/` out of `robots/`.
- **Imports.** The loader and evaluator are in `apps/workshop` and add no import: the Workshop's
  allowed set stays empty. The reader's new read, if any, is in `libs/sensor`, whose set is also
  empty. `make check-boundaries` is the gate. No lesson file depends on a package.
- **Derived numbers come from the source** (ADR-0042 decision 6). Statistics of a region or a
  pixel are the reader's. The lesson's formulas (`d`, `ΔZ`, `X`, `Y`, range) are not statistics of
  a stream: they need the catalog, which only the Workshop holds. They are therefore the Workshop's
  server's, never the page's. This reading of decision 6 is stated here so the operator can reject
  it (section 5).
- **A simulator's face carries no truth to a lesson.** A reader's records never carry truth
  (ADR-0042 decision 9). A simulator-truth reference (`truth: sim`) belongs to a bench, and the
  adapters it needs (`libs/sensorsim`) are not built.

### 3.8 The first lesson in detail: stereo depth on the OAK

The three levels, with the handbook's content and the Workshop's sources:

| Level | Content | Numbers from |
| --- | --- | --- |
| Basics | disparity `d = uL − uR`; the baseline; `f = W / (2 tan(θ/2))`; `Z = fB/d`; the 1 m example | `B` fact `stereo_baseline_m`, `θ` fact `mono_hfov_deg`, `W` the stream, then this unit's file where present |
| Uncertainty | `∂Z/∂d = −fB/d²`; `\|ΔZ\| ≈ Z²\|Δd\|/(fB)`; error at 1, 2, 4, 8 m; the maker's "below 2 % under 4 m" as an implication | the same, `dd` assumed |
| 3D | `X = (u−cx)Z/fx`, `Y = (v−cy)Z/fy`; range against `Z`; the `K` matrix; a point cloud | the depth stream's `K`; the viewer already builds the cloud from them |

The lesson says plainly what it ignores: lens distortion, the device's rectification, and that the
depth is aligned to the colour camera, which makes the pixel's `d` a derived number and not one the
device reports.

## 4. Steps

Each step ends with `make test-workshop`, `make check-boundaries` and `make docs-validate`, plus the
gates named. The order is the operator's (2026-12-21, PRD-009 question 3): the OAK's stereo first,
then the D435f's, then the lidar, then the iPhone, then the ultrasonic and the rest. No screen
was built before UXS-003 settled (it did, and the screens are built since 2026-12-23: the amendment
below); the data steps did not wait.

| Step | What | Tests |
| --- | --- | --- |
| L-0 (built 2026-12-22) | `lessons/`, the loader and evaluator (`lesson.py`), `constants.json` with the speed of sound read from a source, the lint of section 3.3; `--lessons DIR` beside `--sensors`. No route, no screen | `apps/workshop/tests/test_lessons.py`: the checks, and a bad lesson of each kind refused |
| L-1 (built 2026-12-22) | The stereo lesson for `oak` (`lessons/stereo-depth/`), three levels, nominal values only; the handbook's examples as `examples`; its wording may be reused (PRD-009, question 1, answered 2026-12-21; its figures are images and are not carried: a lesson file has no place for one). Check 8 and the `sources` list were added with it | `apps/workshop/tests/test_lesson_stereo.py`: the examples recompute; lint passes |
| L-2 (built 2026-12-22, no screen) | `GET /lessons`, `/lessons/{id}?sensor=ID`, `lessons` and `checks` on `/sensors/{id}`, the physics checks (the EV3 ultrasonic's, the OAK's 2 % implication), the minimal `echo-ranging` lesson; the contract entry, additive; the deploy smoke asks `/api/v1/lessons` for at least one lesson | `apps/workshop/tests/test_lesson_api.py`, over a temporary copy of `sensors/` and `lessons/`; `scripts/test_deploy.py`; `make test-workshop-pages` after UXS-003 for the section |
| L-3 | The unit's inputs: the OAK extraction from `calibration.read`; the pixel read (`stats.pixel` or the region); `GET /units/{label}/explain`; the stale rule. **Read the OAK calibration on a device first** (section 8) | `libs/sensor` tests with the fake device (give the fake a stereo calibration); explain over the made-up fixture, labelled as such; `make test-sensor` |
| L-4 | The error plot and the experiment's guided steps, results kept with the unit (`lesson-results/`), the prediction and the measured points; one bench file for the depth bench with the `lesson` key | `test_lessons.py`, API tests for the results file's hash and its refusal when the unit is stale |
| L-5 | The first run on a real OAK: steps at 1, 2 and 4 m against a tape | the run's results file is the evidence; not a CI test |
| L-6 (built 2026-12-22, no screen) | The D435f: its baseline and its VGA depth field of view are facts on `sensors/d435`, quoted from the maker's datasheet (Table 3-49, the D435/D435i/D435f/D435if/D436 column); the stereo lesson covers `d435` (`sensors`, a fact input's `keys`, an input's `sensors`, a level's `only` block); `GET /lessons/{id}/compare` and the lesson's `compare` block. What is sourced: `B` 0.05 m, `hfov` 75 deg (VGA, at 2 m). What is assumed, the same for both sensors: the image width 640 px, the disparity error 0.125 px, the disparity read 20 px, and the distances | `test_lesson_d435.py` (the facts), `test_lesson_sensors.py` (the lesson over several sensors), `test_lesson_compare.py` (the D435f's render and the comparison); lint and examples for both sensors |
| L-7 (built 2026-12-22, no screen) | The lidar lesson `scanning-lidar` (direct time of flight, the angular step, the gap between points at 1, 4 and 12 m, the blind range, the range accuracy along the beam against the spacing between samples across it; reworded after the scientific review of 2026-12-23: half the spacing is what can hide and not a position error, and the maker gives no bearing error), after `stereo-depth` in `order.json`. The scan rate and the rest were read from the maker's Spec page (`https://www.slamtec.com/en/c1/spec`) as facts on `sensors/lidar`, each with its quote. What is sourced: the range, the blind range, the sample rate, the coverage, the scan rate (typical, lowest, highest), the angular resolution, the range accuracy and the range resolution, and the speed of light (NIST). What is assumed: the round trip's 2, and the distances 1 and 4 m. Two physics checks: the angular resolution (`cover * freq / rate`, `fact_precision`: 0.72 deg, agrees) and the range resolution as a round-trip time (`implication`: about 100 ps). New with it: a `geometry` level, and `ns` and `ps` in the unit table | `test_lesson_lidar.py` (the facts, the lesson and its numbers, the routes); lint, examples; the viewer's scan panel is built (the `scan2d` channel, section 2.2) |
| L-8 (the zones lesson and the inertial lesson built 2026-12-22, no screen) | The iPhone: its LiDAR by measurement (it is not stereo: no Z² curve) and the inertial lesson (IMU, EV3 gyro, iPhone); drift is shown from a recorded or live `imu` stream where a reader has one. **Built:** `lessons/tof-zones` for `tof` (the STMicroelectronics VL53L8CX, 8x8 zones) and `iphone15pro` (its `lidar` stream): light's round trip, a zone's footprint, the limits. What is sourced: on `sensors/tof`, quoted from ST's datasheet DS14161 Rev 12, the nearest range, the detection volume (45 degrees each way), the 64 zones, the characterised rates (15 Hz in 8x8, 30 Hz in 4x4), the 8x8 accuracy near and far, three ranges of Table 19 and the SPAD receiver; on `sensors/iphone15pro`, one more fact, Apple's "Night mode portraits enabled by LiDAR Scanner". What is assumed: the distances 1 and 3 m, a 50 mm object, and, for the phone only, 5 m, the one distance Apple states for a LiDAR Scanner, which is in the press release for the 2020 iPad Pro and not for the iPhone 15 Pro. What Apple does not publish: any range, resolution, point count, field of view or accuracy of the LiDAR Scanner, so the phone has no footprint and no physics check; its error waits for a measurement. Two implications on `tof`: what the 65 degree diagonal implies per side against the 45 degree detection volume, and the picoseconds the 11 mm accuracy implies. No `compare` block (see the amendment below). **Built, the inertial part:** `lessons/inertial` for `imu` (the CEVA BNO085; the datasheet covers the BNO085 and the BNO086), `iphone15pro` (its `imu` stream) and `ev3-gyro`, after `tof-zones` in `order.json`: what an accelerometer and a gyro measure (specific force with gravity, a rate and not an angle), a bias becoming a growing angle (bias times time), noise against bias (the square root of time against time) and fusion. What is sourced: on `sensors/imu`, quoted from CEVA's BNO08X datasheet Revision 1.17 with section and page, the two statements of what the accelerometer and the gyro measure, the zero rate offset as a cause of drift, the maximum report rates (gyroscope 400 Hz, accelerometer 500 Hz, rotation vector 400 Hz, gyro rotation vector 1000 Hz), Figure 6-14's rotation error (3.5 degrees dynamic, 2.0 static), its tilt error (2.5 degrees) and its heading drift (0.5 degrees a minute, game rotation vector), the gyroscope's dynamic accuracy (3.1 degrees a second), "typically accurate to 5" degrees, that the figures come from simulation, and that the magnetometer corrects yaw; on `sensors/ev3-gyro`, quoted from LEGO's Hardware Developer Kit (page 29 of 31) and the EV3 Help page, the 90 degree span of the 3 degree accuracy, that the angle accumulates the rate, that a faster rotation than the range gives unreliable angles, the zero rate at rest and that a reset clears the error; standard gravity (NIST) in `constants.json`. What is assumed: a gyroscope bias of 0.1 degrees a second (6 a minute) and a noise of 0.1 degrees a second, because no maker of the three states either, the times 10 s, 60 s and 600 s, and the 360 degrees of a turn. What Apple publishes: "High dynamic range gyro" and "High-g accelerometer" and nothing numeric, so the phone has the assumed bias only and no check. Two implications: the angle the gyro's range covers between two readings (the EV3: 0.44 degrees; the BNO08X: 5 degrees). New in the unit table: `deg/min`, `g` and `m/s2`. No `compare` block. The drift from a recorded or live `imu` stream is the later experiment step and is not built | `test_lesson_inertial.py`: the facts and their quotes, the constant, the lesson's numbers for the three sensors, the sources, the checks, the three pages list it, the order; `test_lessons.py` for the units; lint and examples |
| L-9 (echo ranging built 2026-12-22, no screen; contact, the touch lesson, built in L-16) | The rest: echo ranging (the EV3 and NXT ultrasonic), and contact, the touch sensors (built in L-16; the infrared proximity is L-15; the zone time of flight is L-8, reflected light is L-14). **Built:** `lessons/echo-ranging` widened in place (its id, its place in `order.json` and its update-interval check kept) to the levels `basics`, `geometry` and `uncertainty` for `ev3-us` and `nxt-us`: the round trip, the speed of sound at 20 and 40 degrees Celsius, the beam as a cone (the spot's width at a distance, the wavelength, a narrow post, a wall seen at an angle), the maker's accuracy and resolution, the temperature's effect on a reading, soft and angled targets, the minimum range, and two sensors in one room. What is sourced: for the EV3, the Hardware Developer Kit (page 28 of 31) and the EV3 Help page \"Using the Ultrasonic Sensor\": the range, the update interval, the accuracy, the resolution (0.1), the carrier, the burst of 12 pulses, the receive beam angle (90 degrees), the minimum range (about 3 cm) and the maker's sentences on soft, angled and wide-field targets and on the listen mode; for the NXT, LEGO's 2009 Overview page: the range (255 cm), the precision (plus or minus 3 cm) and its sentences on echo timing, hard and soft targets and two sensors in a room; the speed of sound at 20 and 40 degrees (NDE-ed) as constants. What is assumed: the round trip's 2, the speed of sound the sensor divides by (343 m/s, to size the temperature effect), 1 m for the cone and the wall, a 30 mm post, a 20 degree turn, and 1 m between two sensors. Not published by LEGO, so not in the lesson: any NXT beam angle, resolution, minimum range or update interval, the EV3's transmit pattern, any figure for soft or angled targets, what sets the minimum range, and whether either sensor corrects for temperature. Physics checks: the update interval (`fact_precision`, agrees: 14.58 ms against 15 ms), and three implications in microseconds, the EV3's 0.1 cm resolution (5.83), its 3 cm minimum range (174.9) and the NXT's 3 cm precision (174.9). No `compare` block (see the amendment below) | `test_lesson_echo.py`: the facts and their quotes, both renders, every number recomputed by hand, the sources, the checks, both pages list it, the order; lint and examples |
| L-10 | The notebook export | the exported script compiles, and the examples it prints equal the lesson's |
| L-11 | With V5b and V8 (not this RFC): the experiment as a session, the Observatory link, evidence on a setting | named when those are built |
| L-12 (built 2026-12-22, no screen) | The detections lesson `detections` for `oak` (the camera's `detections` stream): what a detector gives, run on the camera's own processor, the model named by its checksum; a box's size in pixels from the colour camera's focal length (`f` from its field of view and the image's width), a distance by size and by depth inside the box; the confidence threshold's trade-off and what the confidence is not. Last in `order.json`. Seven facts were added to `sensors/oak`, each quoted from Luxonis' own pages (the OAK-D Lite page, the DepthAI pages for DetectionNetwork, ImgDetections and SpatialDetectionNetwork, and the model zoo's page of the YOLOv6 Nano): the RVC2's 4 TOPS and 1.4 TOPS for AI, the colour VFOV (54 deg), the model's 80 classes, the confidence's range (0 to 1), the rule that a box is kept when its confidence is greater than the threshold, and the median as the default depth method. What is sourced: those, the colour HFOV (69 deg) and the maker's 2 % depth claim. What is assumed: the colour image's width (640 px), the model input's width (512 px, the lab's pin), an object 0.5 m wide at 1, 2 and 4 m, a box edge 2 px off, an 80 px box, made-up confidences (0.87, 0.55), the thresholds 0.3, 0.5 (Luxonis' own example value) and 0.7, and 100 boxes. One implication, no verdict: the vertical field of view a 4:3 image implies (54.5 deg; the maker gives 54). No model accuracy figure and no checksum is typed: the checksum is the reader's pin, not a maker's fact. No `compare` block (see the amendment below). New with it: `TOPS` in the unit table, the only change to `lesson.py` | `test_lesson_detections.py` (the facts, the numbers, the render with its sources, the sensor page, the check, the 404 of `compare`); lint, examples |
| L-13 (built 2026-12-22, no screen) | The camera lesson `camera-image` for `oak` (the colour stream), `d435` (the colour stream) and `iphone15pro` (the `main` stream), last in `order.json`: the pinhole model, the focal length in pixels from the field of view and the image width, what one pixel covers at 1, 2 and 4 m, the width the field of view covers, an object's size in pixels, motion blur (speed x exposure over what a pixel covers), the slant of a rolling shutter against a global one, and resolution against what can be told apart. Levels `basics`, `geometry`, `uncertainty`; no id and no unit was added. What is sourced: the horizontal field of view of the OAK (69 deg) and the D435f (69 deg), the OAK's and the D435f's pixel counts and top frame rates, the OAK's vertical view and shutters, the iPhone's focal length and pixel count. What is assumed: the distances 1, 2 and 4 m, a 100 mm object, a speed of 0.5 m/s, an exposure of 10 ms, 2 pixels to resolve a feature, one pixel as the unit of a footprint; and for the phone only a 4:3 still and a 36 mm frame that its 24 mm is an equivalent of. What no maker publishes on the pages read: an exposure or readout time, a pixel size, a focal length in millimetres for the OAK and the D435f, the D435f's shutter (only the D415's colour table gives one, for the same OV2740), and for the iPhone's main camera a field of view, a width and height, a sensor size and a shutter. Two physics checks (`fact_precision`): the vertical field of view from the horizontal one and the image shape, OAK 54.005 deg against 54, D435f 42.2 deg against 42, both agree. No `compare` block (see the amendment below) | `test_lesson_camera_facts.py` (the new facts and their quotes), `test_lesson_camera.py` (lint, the three renders and their numbers, the sources, the checks, the pages' lists, the order); lint and examples |
| L-14 (built 2026-12-22, no screen) | `lessons/light-and-colour` for `ev3-col`, `nxt-col` and `nxt-light`: what a reflected-light reading is (lamp light that came back, not a distance), ambient against reflected, the best height, the spot, the tilt, the room's light, calibration with a black and a white reference, and colour mode's few named colours against the raw number. **What is sourced:** on `sensors/ev3-col`, from LEGO's EV3 Hardware Developer Kit (pages 24 and 25 of 31) and the EV3 Help pages: the best reading distance (0.5 to 1.5 "LEGO module distance"), the 900 nm peak sensitivity, the 1000 Hz backlight cancelling, the 100 top of the light scale, the 7 colours, the red and blue LEDs, the raw range 0 to 4095, the calibration modes, and two statements about the room's light that disagree; on `sensors/nxt-light`, from the NXT Hardware Developer Kit (archived): the brick's analog rate (333 Hz), its 10-bit converter, the 3 ms sampling of passive sensors, and the LED and transistor labels of the schematic (Red, SFH309-4). `sensors/nxt-col` gains nothing: LEGO's product page is all the documents read give for it. **What is assumed:** the length of a LEGO module (8 mm), two heights (4 and 12 mm), a 10 degree half angle, a 30 degree tilt, and a black, a white and a surface reading (8, 72, 40) with 10 of room light. **The lesson's own idealisations**, labelled as such: the inverse-square fall, the cone, the cosine of the tilt and the straight-line rescale. Two checks: the EV3's 1000 Hz implies a sample every 1 ms (`implication`), and the NXT's 333 Hz gives 3.003 ms against the page's 3 ms (`fact_precision`, agrees). No `compare` block. The ultrasonic lesson beyond `echo-ranging` and touch (switch bounce) stay in L-9 | `test_lesson_light.py`: the facts and their quotes, the three renders, the sources, the checks, the three pages list it; lint and examples |
| L-15 (built 2026-12-22, no screen) | The infrared lesson `ir-proximity` for `ev3-ir`: the proximity reading is the level of a reflected burst of infrared, not a time and not a distance; two parts turned 30 degrees outward; a falling level with distance and with reflectance (the lesson's own model, assumed); colour, material and sunlight; beacon mode as a different thing. Three levels (`basics`, `geometry`, `uncertainty`), after `light-and-colour` in `order.json`. Ten facts were added to `sensors/ev3-ir`, each quoted from LEGO's kit (page 26 of 31) or Help pages: the reflected-level principle, the 900 nm peak, the beacon's amplitude rule, the blind range (about 1 cm), that the value is no specific distance, that light colours reflect better, that the beacon's Proximity is for the beacon only, that its values are no distances, sunlight, and the value 100 for "not detected". What is sourced: those, the 50 ms interval and the 30 degree turn (already on the page), and the speed of light (NIST). What is assumed: the round trip's 2, a 0.5 m distance for the round-trip time, an object at 0.3 m/s, the distances 10 and 30 cm, the reflectances 0.8 and 0.1. One implication, no verdict: the round trip over the blind range (67 ps). What LEGO does not give in any page read: a maximum range in a length (the operator's example of 70 cm is in none of them, so none is typed), a reflectance, a figure for sunlight. No `compare` block. No change to `lesson.py` | `test_lesson_irtouch.py` (the facts and their quotes, the numbers, the render with its sources, the check, the page lists it, the 404 of `compare`); lint, examples |
| L-16 (built 2026-12-22, no screen) | The touch lesson `touch` for `ev3-touch` and `nxt-touch`: a switch, pressed or released; the EV3's Pressed, Released and Bumped; bounce and debounce; how often a program looks; Bumped as a count of presses. Two levels (`basics`, `uncertainty`), after `ir-proximity`. Six facts were added to `sensors/ev3-touch` (the analog read, "continuously", no force or travel, what Bumped is, that Bumped remembers, that a press between two tests is not seen) and one to `sensors/nxt-touch` ("reacts to touch and release"), each quoted from LEGO. What is assumed, all of it of the second level, because LEGO's pages read give no bounce time, no debounce and no sample rate for a touch sensor: a 5 ms bounce, 3 contacts, an 80 ms press, loops of 1 ms and 500 ms, a 10 ms debounce window. The numbers: the edges 1 ms apart, 2 extra counted presses, 5 reads inside a bounce for the fast loop and a 1 % chance for the slow, a press seen 100 % and 16 % of the time, 50 cycles a second at most behind the window. No physics check (no fact computes), no `compare` block. No change to `lesson.py`; no unit was added | `test_lesson_irtouch.py`; lint, examples |
| L-17 (built 2026-12-30, no screen) | `lessons/recognition` for `oak` and `d435`: how a model puts a name to a thing, how many pixels a thing gets with distance, how to know whether it is right (both kinds of mistake, the rule of three, practice and test pictures kept apart, a second look from another place). It gives no model's score: the counts are on the camera's page | `test_lesson_recognition.py`; lint, examples |

## 5. Open questions

PRD-009 asked the operator four; three were answered on 2026-12-21 (the handbook may be reused,
the data before the screens, then the D435f, the lidar and the iPhone), and the notebook's form is
open. One more is the design's:

1. **Who computes a lesson's formulas.** Proposed in section 3.7: the Workshop's server, because it
   alone holds both the catalog and the reader's numbers, and pages compute nothing (ADR-0005).
   Another reading of ADR-0042 decision 6 would put them in the reader, which would then need the
   catalog's facts. Recommendation: the Workshop. Reversing it later costs a move of `lesson.py`.

## 6. Alternatives considered

- **A separate learning app.** Rejected: it would not know the live unit, so "Explain this pixel"
  and the physics checks would need the Workshop's data across a new seam. The operator asked for
  the lessons inside the Workshop.
- **External documents only** (the handbook, the makers' pages). Rejected as the whole answer: they
  type their own numbers, which drift from the unit's, and they cannot link a number to the
  quote on the page. The handbook stays as source material, and a lesson may link the makers'
  pages.
- **Jupyter only.** Rejected as the home: a notebook is a second environment with its own
  dependencies and cannot reach the reader's live frame or the catalog. The notebook export keeps
  the part that is good about it: the learner can change the numbers.
- **Prose with typed-in numbers and a test that compares them.** Rejected: slots make the sentence
  and the data one thing, and a changed fact changes the sentence.
- **Computing in the page.** Rejected: ADR-0005 decision 1 and ADR-0042 decision 6.

## 7. Not covered

- The look and layout of every screen: UXS-003.
- The LEGO sensors' live views. They have no reader channel, so their lessons work from the catalog
  and a typed reading; no "Explain this reading" until a channel exists.
- Latency, and any lesson or check that needs it: the reader does not measure it.
- The iPhone's LiDAR error model: no fact on its page gives it, and it is not stereo.
- Lens distortion in the worked equations, the device's rectification, and multipath in the zone
  sensor: lessons name them and do not compute them.
- The experiment as a session, its place in the Observatory and its use as evidence for a setting:
  after V5b.
- Fitting a simulator's noise from an experiment (stage 5) and proposals (RFC-0042 section 3.7).
- Quizzes, accounts, translation, a learner's progress.

## 8. Not verified

- **What the stereo lesson (L-1, `lessons/stereo-depth/`) takes from the catalog and what it assumes.**
  Nominal and from the OAK page: `B` (term `depth.baseline_m`, 0.075 m), `hfov` (`mono_hfov_deg`, 73
  deg) and `maker_pct` (`depth_error_below_4m_pct`, 2 %). Assumed, each with its `why`: the image
  size (640 by 480 px), the worked distances (1000, 2000, 4000 and 8000 mm), the distance of the maker's
  sentence (4000 mm), the disparity errors (0.125 and 1 px) and the example pixel (400, 200). `W`
  is assumed and not a `stream` input because a `stream` input has no value without a unit; L-3
  replaces it. The principal point is the image centre (`W / 2`, `H / 2`), an assumption of the
  nominal case, and `fx = fy = f` from the mono field of view, although the page says the depth
  image is aligned to the colour camera. No unit's calibration enters; the lesson says so. The
  catalog has the baseline, so no fact was added.
- **The point-cloud count is not a slot.** `W * H` is in `px^2`, which the unit table lacks, so
  the lesson says "every valid pixel" and types no count. The handbook's 307,200 is not used.
- **Nothing in this RFC was run on a real sensor.** No OAK, D435f, lidar or phone was read.
- **The OAK calibration's layout on a device.** The saved fixture is made up. That `cameraData`
  holds `[socket, record]` pairs, that the extrinsics translation is in centimetres, that the pair's
  baseline is the translation between sockets 1 and 2, and which focal length the rectified pair
  uses (the fixture's two cameras differ, 469.1 and 455.4 px, and its rectification matrices are
  not rotations) are read from the fixture and from depthai's names, not from a unit. Step L-3
  starts by reading them on a device.
- **Whether the OAK's aligned depth is in the colour camera's distorted or undistorted view**
  (`libs/sensor/CONTRACT.md` lists it as a `CHECK`); it decides whether `X` and `Y` are exact.
- **That a 1 by 1 `stats.region` set by the Workshop's own connection is returned and does not
  disturb a viewer's region.** Not tried.
- **That the Observatory opens a run keyed `workshop/<bench>/<run>`** (RFC-0042 section 8).
- **What L-2 did not run.** No screen existed then (one does since 2026-12-23), so no page drew a
  lesson or a check. A lesson with
  an input from a unit (`calibration`, `stream`, `live`) is refused by `GET /lessons/{id}` until
  L-3; the stereo lesson has none. The deployed image's `lessons/` is checked by the deploy smoke,
  not run here (Docker is the operator's). A fact's significant figures are read from its value,
  not from its quote, so a fact the maker rounds differently (a "15 mS" that means 15.0) is judged
  by the digits the page stores.
- **Where the sample of section 3.4 differed from what was built:** the constant's key is
  `speed_of_sound_air_20c` (the first draft of this sample named `speed_of_sound_mps`, which does
  not exist); a `constant` input carries no `unit` and takes the constant's own, so the evaluator
  converts 250 cm and 343 m/s as the lesson writes them; and `agree` gained `implication`, because
  the RFC asked for a check that gives no `agrees` and the sample's one rule could not say that.
- **The OAK's 0.162 px figure** is arithmetic on the page's facts and the handbook's 73 degrees and
  640 px, recomputed here with a script, not a statement about the device.
- **The handbook's own figures** other than those recomputed in section 3.3 were not checked.
- **The constants' sources** (read at L-0, 2026-12-22, `lessons/constants.json`): 343 m/s for air at
  20 degrees Celsius is a row of the table "Speeds of Sound" on the NDT Resource Center's physics
  pages (nde-ed.org), a teaching site and not a standards body; HyperPhysics's table gives 344 m/s for
  the same air, so the figure is good to the third digit at most. The speed of light is NIST's CODATA
  value. The temperature dependence is two rows, 20 and 40 degrees; no formula was read.

## Amendment, 2026-12-22: what L-6 showed

- **The OAK's maker percentage is not the D435f's.** The stereo lesson's last uncertainty section
  turns the OAK's "below 4 m: below 2 % absolute depth error" into the disparity error it implies.
  The D435f's datasheet has a different claim (Table 4-15: Z-accuracy +/- 2 % for the D43x at
  2 m or less, at HD resolution, within 80 % of the field of view), which is not that sentence and
  is for another image width than the lesson's 640 px. Putting it in the same inputs would give an
  implication for the wrong resolution. The section is therefore for the OAK only (`sensors` on its
  inputs, an `only` block in the level) and the D435f's claim is not a fact of the page yet.
- **The datasheet's field of view is not an imager's.** For the lesson's 640 by 480 image the page
  carries the "Depth FOV VGA (4:3)" row (75 deg horizontal, specified at 2 m, +/- 3 deg module to
  module), not the imagers' own 90 deg of Table 3-13, which goes with their 1280 px width. The focal
  length that follows (417.0 px) is the lesson's nominal figure and has not been compared with a
  unit's calibrated intrinsics.
- **One lesson, one `hfov`, two fact keys.** The vocabulary term `lens.hfov_deg` belongs to the
  `image` kind (a colour lens), so it could not name both depth fields of view; a fact input's
  `keys` does.

## Amendment, 2026-12-22: what the echo-ranging lesson showed

- **LEGO's two ultrasonic sensors are documented unequally.** The EV3's Hardware Developer Kit
  gives a range, an accuracy, a resolution, a carrier, a burst length, the receive transducer's beam
  angle and an update interval, and the EV3 Help page adds a minimum distance and the maker's words
  on soft, angled and off-axis targets. For the NXT the 2013 product page of item 9846 (already a
  document of `nxt-us`) gives no figure at all. The only LEGO text with figures is its 2009 Overview
  page of the sensor, read from the Wayback Machine: 0 to 255 cm, a precision of plus or minus 3 cm,
  and words on target types and on two sensors in a room. An NXT Hardware Developer Kit was not
  found: LEGO's support-files page archived 2013-10-06 lists only a Building Design Kit, and the
  Wayback Machine's index was offline when more was tried. The NXT therefore has no beam angle, no
  resolution and no minimum range, and the lesson says so with `only` blocks instead of borrowing
  the EV3's.
- **The beam angle is the receive transducer's, and the Kit does not say if it is the full angle.**
  "has a beam angle of approximately 90 degree" is said of the receive transducer. The lesson reads
  it as the full angle across the cone and says so; how the sent sound is spread is not published.
  A narrow post being missed is then reasoning (the share of the receiver's sensitivity angle it
  fills), not a LEGO figure, and the lesson says that it models no echo strength. **Corrected
  2026-12-23, after the scientific review:** the 90 degrees is a sensitivity width at a level the
  Kit does not state, not a sharp edge, so the usable cone is narrower, by an amount nobody
  publishes; the argument from the post's width in wavelengths was removed.
- **The resolution has no unit in the source.** The Kit says the centimeter mode "returns the value
  with a 0.1 resolution"; the fact is in `cm` because that is the mode, and the locator says so.
- **The burst's length does not explain the minimum range.** A burst of 12 pulses at 40 kHz lasts
  0.3 ms, longer than the round trip from the EV3's minimum distance of about 3 cm (175 us), so
  the sensor is not blind for as long as it sends. The lesson states the two numbers as an
  implication and does not guess what sets the minimum (the Kit's own schematic shows separate
  transducers, which is not a statement of LEGO's about it).
- **The temperature effect is conditional on something LEGO does not publish.** Between the
  constants' 20 and 40 degrees the speed of sound differs by 3.5 percent; a sensor that divides by
  the speed at 20 degrees would read 8.5 cm short at 250 cm. Whether either sensor corrects is not
  in the documents read, so the speed the sensor divides by is an `assumed` input with that why.
- **The two-sensor figure is a model, not a LEGO figure.** Two sensors facing each other and firing
  together would each read half the gap; LEGO says only that sensors in one room "may interrupt
  each other's readings". The lesson marks the synchronisation as assumed.
- **No `compare` block.** The comparison route varies a disparity error and reads a depth; the two
  ultrasonic sensors share no formula it could name by role, and the NXT has no beam to compare.
  `GET /lessons/echo-ranging/compare` answers `404 no_comparison`.
- **No unit or level was added.** `us` was already in the unit table; the levels are `basics`,
  `geometry` and `uncertainty`; a `%` result of a ratio (`shift`, `post_share`) converts as the
  table says. The Workshop's own `test_lesson_api.py` had to change because it expected one sensor and
  one check for the lesson.

## Amendment, 2026-12-22: what the time-of-flight zones lesson showed

- **Apple publishes next to nothing about the iPhone's LiDAR.** Its tech-specs page (read
  2026-12-22) lists "LiDAR Scanner" among the sensors and uses it for one camera feature, "Night
  mode portraits enabled by LiDAR Scanner". It gives no range, resolution, field of view, point
  count or accuracy. The only distance Apple states for a LiDAR Scanner is "up to 5 meters away" in
  the press release for the 2020 iPad Pro, a different device; the lesson holds it as an `assumed`
  input that says so. The Apple developer pages for ARKit's `sceneDepth` could not be read here
  (they need a browser), so the depth image's size is not a fact of the page either. The iPhone's
  error is therefore found by measurement, as this RFC always said, and the phone has no footprint,
  no physics check and no comparison until then.
- **The datasheet's two fields of view differ.** (Reworded 2026-12-23: the lesson now says the
  two disagree by about 9 percent, takes the 65 degrees as nearer the equal-angle mapping, a hint
  and not a proof, and says the maker does not publish the zone mapping, so a zone's footprint is
  given as the average with an inner and an outer bound.) The "65 degree diagonal
  square FoV" of the features and the 45 degree "detection volume" of Table 2 are not the same view:
  by pinhole geometry a square view with a 65 degree diagonal is 48.5 degrees per side, and one 45
  degrees each way has a 60.7 degree diagonal. The datasheet's own note says the detection volume
  depends on the environment, the target, the ambient light and the settings, and was measured with
  a white 88 percent target at 1 m in the dark. The lesson uses 45 degrees for the footprint (it is
  the measured one) and states the 65 degree figure's implication, 48.5 degrees per side, as an
  implication without a verdict.
- **The comparison block is stereo-shaped.** `compare` names a disparity error, a disparity read, a
  focal length and a depth, and the route draws a table of error against distance. The footprint of
  a zone at 1 and 3 m is a different quantity, and the phone has no field of view to put in it, so
  the lesson has no `compare` block and `GET /lessons/tof-zones/compare` answers `404
  no_comparison`. A comparison of footprints needs the route to name its formulas by role, which is
  not built.
- **The zones are the `geometry` level.** L-7 added `geometry` to `LEVELS`; the lesson's levels are
  `basics`, `geometry` (a zone's footprint, a grid of distances in space) and `uncertainty` (the
  limits), the same ids as `scanning-lidar`. No id was added by this lesson.
- **The datasheet says SPAD and histogram, not "direct time of flight".** The ranging method is
  written as the maker's words (the receiver is a SPAD array, histograms are used), and the lesson
  says that the pages read do not name direct or indirect time of flight. Pages 1 to 36 of the 45
  were read; the last pages are ordering information and the revision history.
- **No datasheet figure exists for a shiny target or for multipath.** The limits level says so and
  gives none; it uses the maker's ranges for a white (88 percent) and a grey (17 percent) target in
  the dark and in the maker's daylight-equivalent ambient condition, and the maker's accuracy.
- **Units and a unit-less fact.** The picosecond timing the accuracy implies cannot be written in
  microseconds; `ns` and `ps` came into the lesson unit table with L-7 and are shared. A fact with
  no unit (the zone count, `null`) cannot be a lesson input, so `zones_8x8_total` carries the
  unit `1`.

## Amendment, 2026-12-22: what the inertial lesson showed

- **The BNO08X datasheet gives no gyroscope bias or noise.** CEVA's datasheet (Revision 1.17) states
  the ranges (8 g, 2000 degrees a second), the report rates and, in Figure 6-14, accuracy of the
  fused outputs, among them a heading drift of 0.5 degrees a minute for the game rotation vector.
  It gives no zero rate offset, noise density or bias stability for the raw gyroscope, and says
  that the mechanical and electrical details of the raw sensors are in the BMF055 datasheet, a
  different part's (a BMF055 is a separate product, "custom programmable"). The lesson took no
  figure from it. So the drift table of the geometry level uses an assumed bias for all three
  sensors, and the maker's 0.5 degrees a minute only for the fused output, as that.
- **The performance table is simulation.** CEVA writes that Figure 6-14's results "were generated
  by simulation" over models of 210 physical devices, and that in practice the rotation vector is
  typically accurate to 5 degrees. The lesson shows both, and the sensor page says which is which.
- **LEGO states the EV3 gyro's drift in words only.** The Help page says small inaccuracies add up
  and make the angle drift; the Hardware Developer Kit gives "plus/minus 3 degrees within 90
  degrees". Neither gives a drift rate, so the lesson turns the accuracy into a fraction of the
  angle (3.3 percent) and, with the assumed bias, into the time that uses it up (30 s). The kit's
  other claim, 1000 readings a second, is "if the sensor reading changes fast enough", so the
  lesson says "at the most".
- **Apple's page has two phrases and no number for the inertial sensors.** "High dynamic range
  gyro" and "High-g accelerometer" are the whole of it; nothing about fusion, rate, noise or bias
  could be quoted. The phone's drift is found by measurement.
- **No live source of the other two exists in the reader.** `libs/sensor` has an `imu` stream
  (`outpost.Imu`) from the iPhone driver and the fake device; there is no driver for the BNO085 and
  the EV3 gyro comes through the gate and the connector, so "drift from a recorded or live stream"
  can be shown today only for the phone, and for the BNO085 and the EV3 when they are wired.
- **Units.** The datasheet's heading drift is in degrees a minute and its range in g, neither in
  the unit table; `deg/min`, `g` (exactly the standard gravity) and `m/s2` were added, shared with
  every lesson.
- **No `compare` block.** The comparison is stereo-shaped (the same finding as for the zones
  lesson); `GET /lessons/inertial/compare` answers `404 no_comparison`.

## Amendment, 2026-12-22: what the detections lesson showed

- **The model's checksum is the reader's, not a maker's fact.** The sensor page holds only what a
  maker publishes, each fact with its quote. The model's sha256 is the lab's own pin
  (`libs/sensor/CONTRACT.md`, "Detections (V7)"), so the lesson explains why a model is named by its
  checksum and types none; a lesson input that named it would have no quote to carry. Luxonis'
  model page names the model and its 80 classes; it says nothing of the archive's hash.
- **Luxonis publishes an accuracy and a throughput for other input sizes only.** The model page's mAP
  is for 640 by 640 on COCO, from the model's own repository, and its throughput is for the 512 by
  288 variant; the lab pins 512 by 384. The lesson uses neither and gives no accuracy: the
  confidence's calibration waits for a measurement with known answers. The pages read say "score",
  not "probability".
- **The comparison block is stereo-shaped, again.** The lesson has one sensor and no quantity two
  sensors would set side by side, so it has no `compare` block and `GET /lessons/detections/compare`
  answers `404 no_comparison`.
- **The levels are `basics`, `geometry` and `uncertainty`.** No id was added to `LEVELS`. The unit
  `TOPS` was added to the unit table (dimension s^-1, a rate like `Hz`, scale 1e12): a fact quoted in
  TOPS could not otherwise be a lesson input.
- **The vertical field of view agrees to the maker's rounding.** A 4:3 image with a 69 degree
  horizontal field implies 54.5 degrees vertical (pinhole); the maker's page gives 54. The lesson
  states the implication and judges nothing. That the camera keeps the full field at 640 by 480 has
  not been run on a camera.
- **The depth method is the node's default.** The camera's distance for a box is the median of the
  depth readings in a scaled copy of the box (DepthAI's SpatialDetectionNetwork page). The reader's
  contract says the distance is the network's spatial `z`; whether the lab's pipeline leaves the
  scale factor and the method at their defaults is not stated there and not run (`CHECK` in the
  driver), so the lesson states the maker's default only.
- **Colour width is the reader's choice.** Luxonis' OAK-D Lite page gives no colour stream size for
  this pipeline; 640 px is the width the reader asks for, an `assumed` input that a unit's own stream
  replaces at L-3.

## Amendment, 2026-12-22: what the camera-image lesson showed

- **A formula has one expression for every sensor, so the iPhone has its own set.** The OAK and
  the D435f give a field of view and a pixel count; Apple gives a pixel count and a focal length,
  and a field of view follows only from two assumptions (the shape of the still, the frame an
  equivalent focal length is quoted against). `sensors` on an input drops the formulas that build
  on it, but a formula cannot be written twice under one name, so the lesson holds the phone's
  chain as `W_p`, `H_p`, `hfov_p`, `f_p` and a `_p` twin of each formula that needs `f`. A per-sensor
  `expr` (as `keys` is per-sensor for a fact) would remove the twelve twins; not built.
- **Text sources are not per sensor.** `sources` entries of kind `text` are shown on every
  sensor's render, so the phone's render credits Luxonis and RealSense too, and the OAK's credits
  Apple. Only input entries follow `sensors`. The prose before each Sources heading is the sensor's
  own; the test reads that part only.
- **"Size on the sensor" is counted in pixels.** In millimetres it needs the pixel size, and none
  of the three pages read gives one (Luxonis gives a lens size of 1/3.1 inch in its datasheet and
  1/3.06 on the product page, which differ and are not a pixel pitch). A footprint in pixels
  needs only the field of view and the width. The lesson says so.
- **A unit-less count is the only way in for "48MP".** `MP` is not in the lesson unit table, and
  the table was not changed; the page holds `main_camera_pixels` (48 million, unit `1`) beside
  the existing `main_camera_mp`, both from the same quote.
- **The OAK's product page has the field of view and the shutter but not the resolution.** The
  pixel count is in the maker's 5-page datasheet (Dec 2021, linked from the product page), now a
  second document of the page. The datasheet says the colour camera is a "rolling shutter" camera
  in its Features and lists "Electronic shutter" in the table of section 5.1; the product page says
  Rolling. The lesson quotes the Features bullet. The datasheet's date is 2021 and the product
  page's field of view agrees with the datasheet's.
- **The D435f's shutter is not stated.** The D400 datasheet's colour sensor table (Table 3-18)
  is the D415's: OmniVision OV2740, "Rolling Shutter". Table 3-49 names the same OV2740 for the
  D435f's column, but the datasheet states no shutter for the D435f, so the lesson says so and
  gives its slant as "if it is rolling". Its field of view varies about 3 degrees from module to
  module (note 3).
- **A rolling shutter's slant is bounded, not measured.** No page gives a readout time; the
  lesson uses the frame time at the highest listed rate (16.7 ms for the OAK at its full size,
  33.3 ms for the D435f at 1080p) as an upper bound, and says so.
- **The vertical field of view is a physics check that agrees.** The maker's 54 deg (OAK) and
  42 deg (D435f) follow from the 69 deg horizontal and the image shapes, 4208 x 3120 and 1920 x
  1080: 54.005 and 42.2 deg (the detections amendment's 54.5 is for an exact 4:3
  image; the sensor's 4208 x 3120 is a little wider). That also says the OAK's figure is for the
  sensor's full frame, not for a 1080p crop of it. The diagonal (81 and 77 deg) was not made a
  fact: the D435f's computes to 76.5, on the edge of the rounding.
- **Apple's page gives the main camera no field of view and does not say its 24 mm is an
  equivalent.** The only field of view on the page is the Ultra Wide's 120 deg. The lesson holds
  the equivalent frame (36 by 24 mm) and the 4:3 shape as assumptions with their why, and shows no
  check for the phone. (Corrected 2026-12-23: the lesson takes the equivalent focal length by the
  frame's 43.27 mm diagonal, the usual convention, which gives 71.6 degrees and 5547 px, and says
  it is a convention.)
- **The comparison block does not fit.** `compare` names a disparity error and a disparity read;
  the footprint at 1, 2 and 4 m is a different quantity, as for `tof-zones`. `GET
  /lessons/camera-image/compare` answers `404 no_comparison`.
- **Lists that were exact.** Three tests held the Learn list or a sensor page's lessons as an
  exact list (`test_lesson_api.py`, `test_lesson_tof.py`, `test_lesson_compare.py`); they now name
  the new lesson, and the tof test looks at the first four of the order.

## Amendment, 2026-12-22: what the light and colour lesson showed

- **LEGO's two documents disagree on the room's light.** The hardware developer kit says of the EV3
  colour sensor's reflected mode that "The sensor automatically cancels out any backlight"; the EV3
  Help page says the mode "measures the total amount of light entering the sensor. This includes the
  reflection of the red LED, plus any lights in the room." The lesson quotes both and settles
  neither; a unit can: read one surface with the room's lights on and off.
- **The best distance is in a unit LEGO does not define.** "0.5 and 1.5 LEGO module distance" has
  no length in any of the documents read. The page stores the numbers (unit `1`, keys ending
  `_modules`) and the lesson takes 8 mm for a module as an assumed input that says the documents do
  not give it. The unit table was not changed.
- **No spot, no angle, no curve.** LEGO gives no spot size, beam angle or reading against height for
  any of the three sensors, and prints the EV3's angular figure as an image. The lesson shows the
  growth of the spot, the fall with height and the tilt with idealisations of its own
  (a cone of an assumed half angle, the inverse square, the cosine), each labelled as the lesson's
  and not LEGO's. No number is read from a figure.
- **The NXT colour sensor has nothing but its product sentence.** The archived product page is the
  only LEGO text read for it; the NXT Hardware Developer Kit has schematics for the light sensor and
  none for the colour sensor. Its page gained no fact, and its lesson says what the page does not
  give. The NXT light sensor's brick-side figures (333 Hz, a 10-bit converter, sampling every 3 ms)
  belong to the brick's analog input and say so in their locators; its LED and transistor are
  labels of a schematic, quoted as labels.
- **A lesson cannot compute a power of a fact.** The evaluator's `**` takes a written number for the
  exponent, so the number of steps of the NXT's 10-bit converter (2 to the power of 10) cannot be a
  formula over the fact. The lesson says "two to the power of the bits" and gives no number; adding
  a power function to `FUNCS` would let a later lesson state it. Not done: `lesson.py` is unchanged.
- **The raw colour reading is one number.** The EV3 Help page gives the Raw Sensor Value block's range
  (0 to 4095) and says the colour block converts "the raw values" to 0 to 7. It does not say what the
  raw number holds in colour mode, and no document read gives the red, green and blue values apart,
  so the lesson compares 4096 raw values with 8 colour numbers and no more.
- **No new level id, unit or `compare` block.** The lesson uses `basics`, `geometry` and `uncertainty`;
  a distance, a tilt and a calibration are not stereo-shaped, so `GET /lessons/light-and-colour/compare`
  answers `404 no_comparison`.
- **Order.** `light-and-colour` is appended to `lessons/order.json`.

## Amendment, 2026-12-22: what the infrared and touch lessons showed

- **LEGO's pages read give no range for the infrared sensor.** The brief named a stated approximate
  range (70 cm) "if quoted". The kit (section 13, page 26 of 31), the Infrared Sensor block's page and
  the three "Using the Infrared Sensor" pages were read: they give a nearer limit (about 1 cm) and a
  relative scale of 0 to 100, no farthest distance. The lesson says so in its text and types none.
  The kit's schematic (5, infrared seeker) names its lines `IRTX` and `IRRX`; the lesson takes only
  those labels.
- **The proximity value is a level, and the RFC's table only said "reflection".** LEGO's wording is
  "evaluates the reflected level of IR and translates this into a relative distance". The lesson sets
  this against a round-trip time (3.3 ns over 0.5 m) to show why the sensor is not timing the light.
- **The falling level is the lesson's model and not LEGO's.** LEGO gives no reflectance and no curve.
  The lesson uses reflectance over the distance squared for a large flat matt surface, says so in its
  text and in its `sources`, and assumes two reflectances. `lesson.py` allows only a literal power,
  so the model's exponent is not an input.
- **No LEGO page gives a touch sensor's bounce, a debounce or a sample rate.** The kit says only that
  the brick "continuously reads" the pin (page 23 of 31); the kit's schematic shows a switch and two
  resistors and no other part. So all of the touch lesson's numbers of its second level are `assumed`,
  and the lesson says that bounce is a property of mechanical switches in general and not LEGO's text.
- **Bumped is the EV3 software's.** The NXT page read (a Wayback copy of LEGO's product page) has
  "reacts to touch and release" and "can detect single or multiple button presses" and nothing more,
  so the lesson's EV3 block names the three states and the NXT block does not.
- **A text source has no `sensors`.** The `sources` list is shown whole to every sensor of a lesson,
  so the NXT render lists the EV3 Help quotes too; the prose above the list is per sensor (`only:`).
  Left as it is: the list is the lesson's and a text entry names where the lesson's wording comes
  from.
- **The levels are `basics`, `geometry`, `uncertainty` (infrared) and `basics`, `uncertainty` (touch).**
  No id was added to `LEVELS` and no unit to the unit table.
- **L-15 and L-16 are the numbers of these two lessons**: L-13 and L-14 went to the camera-image
  and light-and-colour lessons first.

## Amendment, 2026-12-23: what the lesson screens showed

**Built:** `/learn` (`web/learn.js`, `web/lessons.js`): every lesson in `order.json` order, its own
anchor (`/learn#touch`), its sensors linked, a button per sensor for a lesson over several, its
sections, a numbers table (every input and formula), the physics checks and the credits, all from
`/lessons/{id}`. "How it works" is a tab on the sensor page and on the unit page (a unit with no reader
has the tab row with this one tab), with a link to the lesson on Learn for that sensor. The
palette has Go to Learn and
Open lesson X. Tests: `test_workshop_pages.py` (the drawn lessons against the API at
1440 and 390 px, both themes, the 1440 x 900 fit, the phone audit).

**Reviewed 2026-12-23:** the first build stacked every lesson on the tab (7,477 px for the OAK).
"How it works" is now one lesson at a time behind a chip each (`?tab=how&lesson=ID`), the numbers
table first, the sources a closed fold of one-line credits; the tab was at most 1,103 px tall at
1440 for any lesson then, and the page test held it to two screens (1,800 px). The test's limit is
4,000 px since the operator's decision of 2026-12-23, because the lessons now carry plots beside
their text (`HOW_TALL`). Learn has an index of anchors.

**Shown differently from the lesson files:** each level file ends in a Sources list; the page
draws the credits once for the lesson from `sources`, so a level's own Sources heading is cut. The
Markdown is a small subset (headings, paragraphs, lists, code, bold, italic).

**Not built:** "Explain this pixel", the notebook, experiments and results, the comparison's
chart (the compare route has no screen), a lesson's levels as the three fixed names, a measured
(unit's) number in place of the nominal one (L-3), the sensor-by-sensor mockups of
`docs/wip/WORKSHOP-FROM-THE-LESSONS.md`, "How it works" for a sensor of a private catalog with no
lesson (it has none by design), and a search of the lessons.

## Amendment, 2026-12-23: the lessons made visual

The operator, after seeing the screens: "it is just text. I need formulas to be bigger, maths
styles, and I need some sketches/diagrams to better explain it."

**Built:**

- **KaTeX 0.19.1 is vendored** in `libs/web/vendor/npm/katex@0.19.1/dist/` (the script, the
  stylesheet and the `.woff2` fonts, unmodified, each with its sha256, and
  `LICENSE-katex.txt`; `libs/web/vendor/npm/README.md` says how it was fetched). A new dependency,
  approved by the operator in chat, 2026-12-23. The Workshop serves it through `/lib/` (its
  `vendor/npm` allowlist entry was there); `web/lessons.js` loads the script and the stylesheet
  the first time a lesson is drawn.
- **Formulas are TeX** in the level files: `$...$` inline and `$$...$$` display (it may span
  lines; `\$` is a dollar sign). No formula is left as inline code. A display formula is set at
  about 1.4 times the body text, centred, with room round it; an inline one at 1.1 times. The page
  still computes nothing: a number in a sentence stays a `{{slot}}` outside the maths, filled with
  the API's text, and the lint refuses a slot inside a formula.
- **Symbols.** A name in the numbers table is set in KaTeX from the entry's `tex`, which the API
  adds to every entry of `values`: the lesson's own `tex` key on an input or a formula when it has
  one, else a rule (`uL` as u_L, `Z2` as Z_2, `Z_back` as Z with the subscript back, a word such as
  `hfov` upright). `tex` is notation only.
- **Figures.** A `:::figure figures/<name>.svg` block in a level file, its body the caption (the
  first paragraph) and a `Draws:` paragraph that says which numbers it draws and where they come
  from, closed by `:::`. The SVG is a file in the lesson's folder (`lessons/<id>/figures/`). The
  API answers with `figures: {path: svg text}` beside `levels`; the page draws each SVG inline, so
  it takes its colours from the page (`currentColor`, `var(--token)`) in both themes. A
  `<text data-value="NAME">` in a figure is filled with the API's text of that input or formula:
  a figure types no value and the page computes none.
- **Lint, two checks added to the eight of section 3.3.** Check 9, the maths: every `$` and
  `$$` closes (an inline formula within its paragraph) and no `{{slot}}` is inside one. Check 10,
  the figures: each block names an `.svg` under the lesson's `figures/`, has a caption, the file
  is well-formed XML with a `viewBox`, holds no script, handler, outside address or colour of its
  own, every `data-value` names an input or a formula, no text types a number with a unit, and no
  file in `figures/` is left unnamed. Check 4 reads the captions too.
- **Tests.** `test_lesson_visual.py` (the lint's two checks with a bad lesson each, the figures in
  the answer, the symbols, every formula of every lesson parsed by the vendored KaTeX when `node`
  is installed, the vendored files held to their hashes) and, in `test_workshop_pages.py`,
  `visual_checks`: KaTeX has set the formulas with no error, a display formula is larger than the
  body text, every lesson's figures are drawn with a size at 1440 and 390 px in both themes, the
  figures' values are the API's, no sideways scroll, no console error; for Learn and for the
  OAK's "How it works".

**The figures (one to three a lesson).** `stereo-depth`: the two cameras with the baseline, the
focal length, the depth and the disparity; the error growing as the depth squared; the similar
triangles of the pinhole. `scanning-lidar`: the gap between points growing with the distance, and
the blind circle. `echo-ranging`: the out-and-back path, and the cone of the beam with its widths.
`tof-zones`: a zone's footprint at the two distances. `inertial`, `detections` and `camera-image`,
`light-and-colour`, `ir-proximity` and `touch`: see the lesson's `figures/` and the caption of each.
What each draws to scale is in its `Draws:` paragraph; a figure says "schematic" where it is not.

**Not built or not verified:** the figures are static files, so a proportion in one holds for the
lesson's assumed values and not for a changed one (a figure says so in its `Draws:`); a figure
cannot draw a measured (unit's) number, the L-3 step; the figures were looked at in a browser by
the author at 1440 and 390 px in both themes and not by a second reader; the `.woff` and `.ttf`
fonts KaTeX's stylesheet also names are not vendored (every supported browser takes `.woff2`).

### Addendum, 2026-12-23: charts from the API, and further reading

The operator, on the figures: "one was to explain disparity and its relative change with
distance, etc.", the handbook's plots drawn from the real numbers, and "links to academic
resources at the bottom that cover that."

**Built:**

- **Charts.** `chartdata.py` evaluates a lesson's `charts` (in `lesson.json`: axes, series as
  expressions of `x`, polylines, marks, and the chart's own `params` and `calc`) with the lesson's
  evaluator for the sensor being viewed, and `charts.py` (standard library only) draws the SVG:
  axes, ticks, gridlines, titles with units, a legend, marks with their values, dashed guides, an
  inverted axis, panels in a column or a row, and an oblique 3D projection. The API answers with
  `charts: {name: {svg, data}}`; a level draws one with a `:::chart NAME` block (a caption and a
  `Draws:` paragraph, like a figure). The page inlines the SVG and computes nothing (ADR-0005);
  the colours are the page's tokens. A chart is a plot of the lesson's numbers for that sensor:
  the OAK's use its baseline and focal length, the D435f's its own.
- **Stereo depth** has the handbook's nine plots (the geometry, the half field of view, disparity
  against depth, the tangent, error against depth, the pixel offset, the similar triangles, the
  3D point, a synthetic point cloud) and a chart that was asked for: disparity against depth,
  with under it the disparity a further tenth of a metre costs at each depth and that loss as a
  share of the disparity, marked at 1, 2, 4 and 8 m. Far away a whole tenth of a metre moves the
  disparity by a small fraction of a pixel. The point cloud is synthetic, and says so.
- **The other lessons** have charts of their own numbers: lidar (the gap against the distance, the
  range accuracy against half the spacing between samples, equal at one distance: not two errors,
  as the lesson says since the review of 2026-12-23), echo ranging (the
  time of an echo at two temperatures, the temperature's error), time of flight (a zone's
  footprint, the share of a zone a small object fills), inertial (bias drift, noise), detections
  (box width and the depth error), camera image (what a pixel covers). The schematic figures stay
  where a sketch explains better and say "schematic".
- **Lint, checks 11 and 12.** Check 11: each `:::chart` names a chart of the lesson, each chart is
  used, a chart's name is lower-case letters, digits and hyphens (it is part of an SVG id), an
  `anchor` is `start`, `middle` or `end`, an `r` is a number, and every chart evaluates for every
  sensor whose levels show it. Check 12: each lesson has a
  `further_reading` of 2 to 5 entries, each with authors, title, year, venue, an https link and a
  line on what it covers; no link twice.
- **Further reading.** The API answers with `further_reading`; Learn and "How it works" show it as
  a closed fold "Further reading (N)" after the checks, apart from the Sources fold, which credits
  where the lesson's numbers came from. Each source was fetched on 2026-12-23 and its title or
  text checked against what the entry says it covers; a book is linked to the publisher's, the
  author's or the book's own page. Chapter numbers are not given where the page did not state them.
- **Tests.** `test_charts.py` (ticks, the scale, where a value lands on the canvas, the SVG, every
  chart for every sensor, the stereo chart's values), `test_lesson_visual.py` (the lint's check 12,
  the answer's reading), and in the page tests: the charts of each lesson drawn at 1440 and 390
  px in both themes, no two texts of a figure or a chart overlap and none leaves its drawing (for
  the numbers of each sensor), and the reading fold.

**Dropped, not verified:** Thrun, Burgard and Fox (*Probabilistic Robotics*) and Siegwart,
Nourbakhsh and Scaramuzza (*Introduction to Autonomous Mobile Robots*), because the publisher's
pages refused the fetch (403); Ganssle's guide to debouncing, because its address now leads to the
site's front page; the Analog Devices article on switch bounce, which timed out twice; Benet et al.
on infrared distance sensing, whose page redirects to a paywall that showed no text; Foix et al.
on lock-in time-of-flight cameras (the IEEE page returned no text).

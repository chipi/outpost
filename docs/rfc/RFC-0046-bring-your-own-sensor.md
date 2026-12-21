# RFC-0046: Bring your own sensor: kinds in the core, drivers as plug-ins, models as data

**Status:** Accepted by the operator, 2026-12-17 (proposed 2026-12-16; section 3.2's `detections`
follows ADR-0042 decision 8, as the operator decided on 2026-12-16). Asked by the operator: "anyone
should be able to add any sensor
of a type we support … think of it as bring your own sensor to the Workshop, without the need to
rebuild the solution to support new ones." Choices marked "(the operator)" were decided in that
conversation, including the rule of section 3.3 after the advisor's review the same day. The
registry and the conformance kit of section 3.3 are built and merged (V2, 2026-12-16); "Built" at
the end says which steps.
**Date:** 2026-12-16
**Builds on:** [PRD-007](../prd/PRD-007-workshop.md) (FR2, FR3), [RFC-0042](RFC-0042-the-workshop.md)
(sections 3.5, 3.6), [RFC-0043](RFC-0043-sensor-profiles-and-units.md) (the sensor page, units),
[ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) (the sensor reader and its two protocols),
[ADR-0001](../adr/ADR-0001-ros-aligned-foxglove.md) and
[ADR-0020](../adr/ADR-0020-robots-behind-our-own-interfaces.md) (ROS shapes; nothing of ours
depends on ROS), [RFC-0033](RFC-0033-seams-and-standards.md) (seams).
**Amends:** RFC-0043 section 3.2 (a page names its driver and how it is recognised) and PRD-007 (the
catalog is open; a non-goal narrowed).

## 1. Motivation

The Workshop was designed around the sensors on the operator's desk on 2026-12-09, sixteen of them.
The operator's rule since: "the ones I have are just the ones I have"; sensors come and go, and a
person who is not us should be able to bring a sensor and make it work. Today supporting a sensor
means code in the repository. It should mean code only when the sensor is a new kind of thing.

## 2. What there is

- **Kinds, in three copies:** `runfile.profile.SENSOR_KINDS` (ten: `tof8x8`, `camera`, `range`,
  `colour`, `gyro`, `imu`, `odometry`, `scan2d`, `image`, `depth_image`); the Workshop's copy of
  the same ten (`outpost_workshop.sensorpage`, checked against runfile's as text); and the reader's
  `KINDS` (`outpost_sensor.device`: `depth_image` and `image`, the two its browser face can
  publish). No `touch`, no `detections`.
- **Models (V1, merged):** `sensors/<id>/sensor.json`, an open folder scanned by
  `catalog()`; pages for `oak` and `d435`; every fact with a source and a verbatim quote, and a
  `locator` where a quote is a table row.
- **Drivers (V2, merged):** `outpost_sensor`, drivers registered through the entry-point
  group `outpost_sensor.drivers`, `DRIVER_API = 1`, `outpost-sensor drivers`, a conformance kit for
  a Python driver (`outpost_sensor.conformance`), `libs/sensor/CONTRACT.md`.
- **The robots' plug-ins:** a profile names its plug-ins by `name@version` (its `layers`); the
  generic ones live in `navcore.plugins` (`PLUGINS`), a robot's own in its package, resolved own
  first. No entry-point group exists yet; this RFC introduces that pattern for sensors.

## 3. Proposal

### 3.1 Three layers, and the unit

| Layer | What it is | Who adds one | Rebuild? |
| --- | --- | --- | --- |
| **Kind** | the type of data: its message shape, viewer panel, simulator adapter, standard benches, kind conformance test | the lab, decided by the operator in an accepted RFC or ADR | yes, the only case |
| **Driver** | how a family of devices is read: identity, link, calibration, streams, settings | the repository (in-process) or anyone (a separate program), accepted by its conformance kit | no |
| **Model** | a sensor page: facts with sources, documents, kinds provided, its driver, how it is recognised | anyone, as data, reviewed like code | no |
| **Unit** | one physical sensor: label, serial, where, history, factory calibration | the operator, in the Workshop | no |

A sensor is **supported** when its kinds are in the core and a read path for it exists: an
installed driver, or, for the LEGO sensors, the gate and the connector (ADR-0042 decision 2).

### 3.2 Kinds

The core set is `SENSOR_KINDS` plus two, decided when this RFC is accepted:

- **`touch`:** a pressed state and its changes. Read today only through the gate and the connector
  (the LEGO touch sensors); a row is added to SENSORS-VS-ROS (ROS has no touch message; the
  nearest are `std_msgs/Bool` and `sensor_msgs/Joy`'s buttons, not verified).
- **`detections`:** boxes, classes and confidences in an image's frame, as
  `foxglove.ImageAnnotations` on `/<sensor>/detections` (ADR-0042 decision 8): an outline in the
  image's pixels and a label text "person 0.87 · 1.42 m" (class, confidence, and the distance where
  there is one) for each box. The model is named by its sha256 (AGENTS.md rule 7) in the device's
  declared capabilities, in the channel's metadata and in a recording's header. The kind's
  conformance test refuses a detections stream whose device does not declare the model's checksum,
  or whose messages name another. It is the recorded and viewed stream; `camera.detect` (seam 7)
  stays the navigator's face; the `camera` kind stays the duck's stand-in.

Each kind carries in its definition what makes it work everywhere: its message shape and channel
names (ADR-0042 decision 8), its viewer panel, its simulator adapter (RFC-0042 section 3.6), its
standard benches (RFC-0042 section 3.5), its conformance test, and its maturity (viewable live,
recorded, simulated, benchable). At integration the kinds live in one place, `runfile`, and the
two copies become imports. Until then the Workshop's copy may hold `touch` and `detections`
before runfile does: the Workshop then accepts pages runfile would refuse, said here so it is not a
surprise. "Not a kind" and "a kind the reader cannot publish yet" stay apart: the reader's `KINDS`
is the second.

### 3.3 Drivers are plug-ins, and outside code runs outside (the operator)

- **In-process drivers are the repository's own.** A Python driver registered under
  `outpost_sensor.drivers` by the package `outpost-sensor`, implementing `DRIVER_API` 1 and
  declaring its kinds, checked by `check_boundaries.py` like any of our code, and accepted by the
  conformance kit. The registry loads only those; an entry point from any other distribution is
  listed as refused and never imported; a command loads only the driver it needs.
- **Anything from outside the repository is a separate program** (out-of-process), in any
  language, with its own SDK and dependencies, speaking the reader's two protocols (ADR-0042: the
  control seam, contract 1, and the Foxglove channels). It is a reader in ADR-0042's sense and
  carries its decisions 3, 4 and 7: on a desk the installation names its address; on a robot the
  host service starts it (its pid and sockets in `Running.addresses`, stopped by `terminate()`);
  loopback and a token; the gate's lease rule for settings; never the navigator's face in a
  simulator. It is accepted by a **wire-level conformance kit** (the control methods and the
  channels, checked over the sockets), to build.
- **Generic drivers** cover sensors that already speak a standard, so many need no driver of
  their own: `uvc` (any USB webcam, kind `image`; a V4L2 or OpenCV binding, for the operator's
  approval), `foxglove` (anything already streaming the Foxglove WebSocket protocol), and a **ROS 2
  bridge (the operator)**: an optional separate program, its own project in no `ALLOWED` set, that
  serves a real device's topics from an explicit list in its configuration, never a whole graph,
  never in a simulator (where `outpost_runner`'s simulated face is the only path), and never as a
  navigator input (ADR-0042 decision 9: a reader's records never carry truth). ADR-0001 decision 4
  names "ready-made … sensor drivers" as a reason to reconsider ROS 2; this uses them at the edge and
  keeps ADR-0001 decision 1 and ADR-0020 ("nothing of ours depends on ROS") as they are.

### 3.4 Models: a page names its driver and how it is recognised

RFC-0043 section 3.2's page gains:

- `driver`: the driver id (`realsense`, `oak`, `uvc`, …);
- `match`, one shape for every driver: `model` (an exact string or a pattern) and, optionally,
  `usb: {vid, pid}`. The driver's identity fills it: RealSense reports the product name and puts
  the product id in `hardware_revision` (the D435f: `RealSense D435F`, `0B07`,
  [the cameras' notes](../wip/lego-v1/CAMERAS.md)); depthai reports the EEPROM product name in
  `model` (`OAK-D-LITE-AF`); a UVC device gives its USB vid, pid and product string. The reader's
  `Identity` gains optional `usb_vid` and `usb_pid` (additive, `DRIVER_API` 1).
- a fact's `locator` (the operator; built in V1).

A model whose driver is installed is data only.

### 3.4a Device specifics: declared in a shared vocabulary, never coded per maker (the operator)

The operator, 2026-12-16: the difference between the OAK and the RealSense in the Workshop should
be minimal, only where it is deserved; any camera can have its own specifics, and we anticipate
what they are; "the same approach goes for any sensor". So the Workshop has no page, control or
branch for a maker or a model, for any kind. A driver declares what its device is and can do, in
the vocabulary its kind defines, and the Workshop draws from the declaration: a control appears
only where the device declares the capability behind it, and a bench that needs a capability (IR
interference needs an emitter; a turntable bench needs a gyro) is offered only where it is
declared.

Two parts, both returned by the driver and recorded with every session:

- **Capabilities**, from a fixed vocabulary, with standard names and meanings: the common block
  below for every sensor, plus its kind's own. Adding a term is a change to the kind (section
  3.2); a driver never invents one.
- **Settings**, each typed and self-describing: a name, a type (`bool`, `enum` with its values,
  `range` with its unit, minimum, maximum and step), the current value, what it does in one sentence,
  and where that comes from (a link to the maker's documents). A setting may name the vocabulary
  term it controls (`emitter.power`) or be the maker's own (`depthai.stereo_preset`). The Workshop
  renders either without code, and its learning aids (PRD-007 FR10) read the description and the
  source from here.

A cell below becomes a driver's declaration only when read from the device or the maker's
documents, with its source (section 3.6); "not checked" marks what is not a fact yet. Each kind's
vocabulary is reviewed against its first real device before its first driver lands.

**Common to every sensor**, whatever its kind:

| Area | Terms |
| --- | --- |
| Identity | `identity.maker`, `identity.model`, `identity.serial`, `identity.hardware_revision`, `identity.usb_vid`, `identity.usb_pid` |
| Link and power | `link.kind` (USB 2, USB 3, serial/UART, I2C, SPI, Ethernet/PoE, Bluetooth, through a gate), `link.speed`, `link.port_path`, `power.external` |
| Firmware | `firmware.version`, `firmware.updatable` |
| Time and sync | `time.domain` (device, host, global), `time.latency_ms` (measured, never declared), `sync.hardware` |
| Rate | `rate.modes_hz`, `rate.set` |
| Calibration | `calibration.read`, `calibration.write`, `calibration.slots`, `calibration.self`, `calibration.restore_factory` |
| Mount | `mount.frame` (its axes against REP-103), `mount.optical_frame` where it has one |
| Recording | `record.native` (the maker's format) |

**Depth camera** (`depth_image`), anticipated from the two cameras on 2026-12-15, the makers'
documents, and the depth cameras on the market:

| Area | Terms | The OAK-D Lite | The D435f |
| --- | --- | --- | --- |
| How depth is made | `depth.method`: `passive_stereo`, `active_stereo`, `structured_light`, `itof`, `dtof`; `depth.baseline_m`; `depth.where`: on the device or the host | passive stereo, 75 mm, on the device | active stereo, on the device |
| Light it adds | `emitter.present`, `emitter.kind` (dot projector, flood), `emitter.wavelength_m`, `emitter.on`, `emitter.power` | none | dot projector, 850 nm |
| Range modes | `depth.min_z_m` per mode, `depth.extended_range` (extended disparity, disparity shift), `depth.subpixel`, `depth.confidence` | extended disparity, subpixel, confidence | disparity shift, presets |
| Presets | `depth.preset` with the maker's names | stereo presets | visual presets |
| Filters | `filters.*` (spatial, temporal, hole filling, decimation), each with `where`: device or host | on the device | in the SDK, on the host |
| Other streams | `streams.color`, `streams.infrared`, `streams.mono`; per stream its modes; `color.focus`: fixed or auto; `color.shutter`: global or rolling | colour (autofocus), two mono | colour, two infrared |
| Alignment | `align.depth_to_color`: on the device or the host | on the device | in the SDK |
| Exposure | `exposure.auto`, `exposure.roi`, `exposure.manual_us`, `gain`, `hdr` | yes | yes |
| Motion | `imu.present`, `imu.part`, `imu.rate_hz` | BMI270 on later units, unverified on this one | none |
| On-device compute | `compute.inference` (detections, by model checksum), `compute.encode` (H.264, MJPEG) | both | none |
| Calibration | as the common block | read, write, slots, self | read; on-chip self-calibration (not tried) |
| Time and sync | as the common block | not checked | not checked |
| Firmware | as the common block | bundled with the SDK | separate, updatable |
| Recording | as the common block | depthai's record and replay | `.bag` |

**The other kinds**, anticipated before their first drivers; the lab's units named where it owns
or has ordered one:

| Kind | Areas and terms | The lab's units |
| --- | --- | --- |
| Image (`image`) | `image.modes` (resolution, rate, format), `color.focus`, `color.shutter`, `exposure.*`, `gain`, `white_balance`, `hdr`, `lens.hfov_deg`, `lens.distortion_model`, `compute.encode` | the two cameras' colour; any webcam (`uvc`) |
| 2D lidar (`scan2d`) | `scan.method` (triangulation, time of flight), `scan.rotation_hz` (set or fixed), `scan.angular_step_deg`, `scan.range_min_m`, `scan.range_max_m` per mode, `scan.modes` (the maker's named scan modes), `motor.on`, `motor.speed`, `scan.intensity`, `scan.direction` (clockwise or not), `scan.zero_angle` | RPLIDAR C1 (ordered) |
| Range grid (`tof8x8` today) | `grid.rows`, `grid.cols`, `grid.fov_deg`, `range.max_m` per mode, `range.modes` (short, long), `integration_time_ms`, `sharpener`, `targets_per_zone`, `status_codes` (which mean valid), `emitter.wavelength_m` | the duck's 8x8; an 8x8 for the Pi (coming) |
| Range (`range`) | `range.method` (ultrasonic, infrared, time of flight, laser), `range.min_m`, `range.max_m`, `beam.cone_deg`, `range.resolution_m`, `range.modes` (continuous, single shot, listen only), `range.no_target_value` | NXT and EV3 ultrasonic, EV3 infrared |
| IMU (`imu`) | `imu.axes` (accelerometer, gyro, magnetometer), `imu.ranges` per axis set, `imu.rate_hz`, `fusion.on_device` (orientation computed by the chip), `fusion.modes`, `calibration.status` (per sensor, as the chip reports it), `imu.frame` | BNO085 (ordered) |
| Gyro (`gyro`) | `gyro.axes`, `gyro.range_dps`, `gyro.modes` (rate, angle), `gyro.reset` (zero on demand), `gyro.drift_compensation` | EV3 gyro |
| Colour (`colour`) | `colour.modes` (colour, reflected light, ambient), `colour.classes` (the colour names it reports), `colour.raw_rgb`, `light.on` | NXT light and colour, EV3 colour |
| Touch (`touch`) | `touch.modes` (pressed, bumped count), `touch.debounce_ms` | NXT and EV3 touch |
| Detections (`detections`) | `model.sha256`, `model.name`, `model.classes`, `model.input_px`, `threshold`, `compute.where` (device or host), `depth.per_box` | the OAK, on the camera |
| Odometry (`odometry`) | `odometry.source` (wheels, tracks, visual), `odometry.frame`, `odometry.rate_hz`, `odometry.covariance` | every robot's own |

Sound, an iPhone used as a truth instrument, and kinds the lab does not hold yet get their
vocabulary when a first device is in hand; the rule is the same.

### 3.5 Discovery: plug it in

The Workshop asks every installed driver to list devices (`devices.list`) and compares each with
the catalog and the units file:

| Found | The Workshop offers |
| --- | --- |
| a unit it knows (serial matches) | nothing to add; its link, firmware and calibration are checked (RFC-0042 section 3.4) |
| a new unit of a known model | a unit record filled from the device: identity, serial, firmware, link, modes, the factory calibration and its hash; the operator names the label and where it is |
| a model the catalog lacks, of an installed driver | a draft page: an agent drafts each fact from the maker's documents with a quote and a link, kept or dropped one by one (PRD-007 FR3), proposed like code |
| nothing, though the operator says a sensor is plugged in | the drivers installed and the kinds they read, so the operator sees none reads it and how to bring one; the Workshop does not enumerate USB itself |

Discovery fills a unit record and drafts a page; it never writes a robot profile (AGENTS.md rule 1).

### 3.6 Where a sensor's data comes from

Every value carries its origin: **the maker** (facts: source, quote, locator), **the device** (a
unit's identity, modes and factory calibration, marked as read from the device), and
**measurement** (bench sessions, the only source of settings, RFC-0042 section 3.7).

### 3.7 The catalog of supported sensors

The Workshop's Sensors page is organised by kind: its maturity; the drivers that read it (the
repository's, separate programs, generic; installed or not; SDK present or not, from
`outpost-sensor drivers`); the models with their furthest stage; the units owned. Models, drivers
and units are computed. A kind's maturity is a table in the kind's definition, checked by a test
against what exists (a viewer panel, a `libs/sensorsim` adapter, `sensors/benches/<kind>/`), so it
cannot claim what is not there.

### 3.8 Seams

| Seam | Use | New? |
| --- | --- | --- |
| Driver API (`DRIVER_API` 1) | the repository's in-process drivers | new, registered in RFC-0033 with BYO-1 |
| The reader's control seam and browser face | a separate program's driver speaks both; `libs/sensor/CONTRACT.md` | ADR-0042's, registered in RFC-0033 with BYO-5 |
| The sensor page | gains `driver`, `match`, `locator` | RFC-0043's, extended |

## 4. Steps

| Step | What | Where |
| --- | --- | --- |
| BYO-1 | The registry (the repository's drivers only, loaded lazily), `DRIVER_API` 1, `outpost-sensor drivers`, the Python conformance kit; the RFC-0033 row | `outpost_sensor` (V2) |
| BYO-2 | `driver`, `match` in the page; `usb_vid`, `usb_pid` in `Identity`; the `touch` and `detections` kinds with their schemas and SENSORS-VS-ROS rows; the common and per-kind capability vocabularies and typed settings (section 3.4a) in `DRIVER_API` 1, the oak and realsense drivers declaring theirs | `outpost_workshop` and `outpost_sensor`, `runfile` at integration |
| BYO-3 | Discovery and the four offers of section 3.5 | the Workshop (V4) |
| BYO-4 | The catalog page by kind, with the maturity test | the Workshop (V4) |
| BYO-5 | Separate-program drivers: the wire-level conformance kit, the installation's address, the RFC-0033 row | the reader, the Workshop |
| BYO-6 | The `uvc` and `foxglove` generic drivers (the `uvc` binding for the operator's approval) | `outpost_sensor` |
| BYO-7 | The agent drafting a page from the maker's documents | the Workshop (PRD-007 FR3) |
| BYO-8 | The ROS 2 bridge, a separate program with its explicit topic list | its own project; its dependencies (`rclpy` comes with a ROS 2 installation) for the operator's approval |

## 5. Open questions

1. **Where separate-program drivers are found:** a list in the documentation, or an index the
   Workshop reads.
2. **`tof8x8`:** the duck's sensor, not a general kind. Making it a `depth_image` with a grid shape
   when the Pi's ToF arrives would change the duck's profile and so its profile checksum, the run
   identity (RFC-0043 section 7): a decision with its own before and after.

## 6. Alternatives considered

- **A fixed list of supported sensors in code.** Every new sensor is a release; refused by the
  operator's rule.
- **Any installed package as an in-process driver.** Outside code next to the device and its token,
  unseen by the boundary check; refused by the review, outside code runs outside.
- **ROS 2 as the foundation for sensors.** Against ADR-0001 decision 1 and ADR-0020, and a ROS
  installation for anyone who wants a webcam.
- **One environment with every SDK.** The opposite of bring your own: the lab decides the list.

## 7. Not covered

- The Workshop's own pages (V4) beyond discovery and the catalog.
- Kinds beyond the twelve; sensor rigs and extrinsics; time synchronisation.

## 8. Not verified

- The `oak` and `realsense` drivers have not run on hardware.
- That `match` recognises a model for every driver: shown only for the D435f's product name and id
  and the OAK's product name, read on 2026-12-15.
- That Lichtblick draws the reader's `detections` channel: the fields were read from the schema the
  SDK advertises, and the viewer in `libs/web/viewer` draws it, but Lichtblick was never opened on it.

## Built

Built in part, 2026-12-16 (main at `03c4711a`, and the code pass after it). **Nothing here has run
on a real camera.** The decisions above stand as written; this section says what is built.

| Step | State |
| --- | --- |
| BYO-1 | built: `0b52f472`, `de61673e`. The RFC-0033 row is added with this change |
| BYO-2 | built in `outpost_sensor` and `outpost_workshop`: `driver`, `match`, `usb_vid`, `usb_pid`, the vocabularies and typed settings (`066f570f`), and the `detections` kind (V7 `95101a7b`). The `touch` kind has a vocabulary and is not a reader kind; neither is a kind in `runfile`; the one kind table (section 3.2) is in `libs/sensor`, and the Workshop holds a copy of it, with `touch` and `detections` before `runfile` does, as section 3.2 allows |
| BYO-3 | built: discovery and the four offers (V4b `2a6f181a`); the agent drafts no page. The new-unit offer carries the identity, serial, firmware, link, the modes and the factory calibration with its hash, and accepting it saves the calibration file beside the units file, named by its sha256; the "nothing" offer lists each running reader's installed drivers and the kinds they read |
| BYO-4 | built: the page by kind (V4a `a5e86a9b`), from the kind table, with its maturity checked by a test against what exists (a viewer panel, `libs/sensorsim`, `sensors/benches/<kind>/`), and the drivers that read each kind, installed or not, SDK present or not, from the running readers |
| BYO-5 | not built: the wire-level kit and the installation's address. The reader's two seams are in RFC-0033's register |
| BYO-6 to BYO-8 | not built |

**Sections 3.4a and 3.6, built:** every capability value carries its origin, `device` or a
maker's document with its URL and a verbatim quote (`device.origins`; the reader and the kit
refuse a value with none), and the Workshop shows it. Two values are declared from documents
(the D435f's projector wavelength, the OAK-D-LITE-AF's colour shutter), each with a quote found
in the document as fetched on 2026-12-16. **Not built:** a sensor page's facts are not yet
checked against a driver's declarations, and measurement (bench sessions) as an origin.

**Not verified on a device**, none of it has run on one: the `oak` and `realsense` drivers'
modes, lens, post-processing filters and settings dumps are written from the SDKs' documents and
headers (the RealSense binding was not installed where they were written), and each `CHECK` in
the drivers says what to look at; `libs/sensor/CONTRACT.md` lists them.

**No JSON Schema yet, and no worked example on the docs site.** `sensor.json` and the units file
are validated in Python (`sensorpage.py`, `units.py`); nobody outside the repository has a schema
file to check a page against, and the docs site has no walk-through of adding a sensor, only
[the guide](../guides/bring-your-own-sensor.md), which links the folders' own READMEs and
contracts. Both are tracked as C7 and D14 of
[the review's findings](../wip/WORKSHOP-REVIEW-FINDINGS.md).

## Amendment of 2026-12-18: catalogs, drafts and sharing

**Status: Accepted by the operator, 2026-12-18. Built 2026-12-18: CAT-1, CAT-2, CAT-3 (the
Workshop's side), CAT-4 and CAT-5 (the shared rules, and the robotics lab's part: registrations,
registry, Mission Control's display, the verify run and the nightly). CAT-3's `runfile`
installation keys built 2026-12-21 (integration step a of the Workshop; only the tests and one local
start have run them, and the real readers have not been run against the new file).**
Asked by the operator on 2026-12-18: keep a page for every sensor of the 2026-12-09 research as a
draft and promote it when the hardware is checked; let a new user start from what we have, or add
their own; share some robots and sensors with a small community and keep others private.

### A1. Two places, never mixed

| | The catalogs | The installation |
| --- | --- | --- |
| Holds | sensor pages (`<catalog>/sensors/<id>/sensor.json`) and robots (a robot's folder with its `registration.json`) | units (each physical device, by serial), readers, environments, recordings, presets |
| Is | data a person may share | this person's and this machine's, never shared |
| Lives | a folder: the repository's, a private one, someone else's | the state folder (`units.json`, `installation.json`, `recordings/`, `presets/`) |
| Changes by | a reviewed commit | the Workshop |

A new user who clones the repository has every catalog page the repository holds and an empty
installation: none of the operator's units, readers or recordings.

### A2. Where a file lives decides who sees it

A flag inside a file cannot keep it private: one push publishes it. Sharing is decided by which
catalog a file lives in, and the Workshop reads several, each entry marked with its catalog:

1. **The shared catalog:** this repository's `sensors/` and `robots/`. The repository is public
   (MIT), so everything in it is shared: today the duck, the two LEGO robots and the OAK, D435f
   and iPhone 15 Pro pages.
2. **The private catalog:** one folder per person, set in the installation (A3). Same layout as
   the shared one. It may be a git checkout of a private repository, so its files are kept
   somewhere; the Workshop only reads the folder.
3. **Other catalogs:** someone else's published catalog, added to the installation as a read-only
   source (a folder, for example a clone of their repository).

**Publishing** a page or a robot is moving it from the private catalog to the shared one in one
reviewed commit. **Taking** one from another catalog is copying it into yours, with an `origin`
naming where it came from. The same `id` in two catalogs the Workshop reads is refused with both
named, never silently overridden.

Robots need no new setting: the installation already names each robot's registration file by path
(`robots.<name>.registration`, `runfile.registry`), so a robot in a private catalog is registered
by pointing at it there.

### A3. The private catalog folder: a setting with a default

- **The setting:** the installation's `catalog` key, the private catalog's folder; the Workshop's
  `--catalog DIR` overrides it for one run. Other catalogs: the installation's `catalogs` list.
- **The default,** when the key is unset: a visible folder in the person's documents, as an app's
  folder in "My Documents": `~/Documents/Outpost/catalog` on macOS, the XDG documents folder plus
  `Outpost/catalog` on Linux (`~/Documents` when XDG names none), `%USERPROFILE%\Documents\Outpost\catalog`
  on Windows. The Workshop shows the path in use and creates the default folder, with an empty
  `sensors/` and a short README, the first time it is needed; a folder that is set and missing is
  reported, never created (as the recordings folder, RFC-0042 section 3.5).
- **The operator's choice:** the private catalog is a clone of a private repository (its name and
  creating it are the operator's, not done here).

### A4. A page's status: draft, verified, retired

A page gains `status`:

- **draft:** written from the maker's documents, every fact with its source and quote (the rule of
  RFC-0043 section 3.2 is unchanged). No unit of it has been run.
- **verified:** a unit has passed `outpost-sensor check` and a first session, and the page's facts
  were compared with what the device reports. The page gains `verified: {at, by, check}`, where
  `check` names a file in the page's folder with the check's output **with the unit's serial
  removed** (a shared page names no one's unit).
- **retired:** no longer made or used; kept so old runs still resolve.

The Workshop shows the status beside every model, and a draft is never offered as known to work.
Kind maturity (section 3.7) counts verified pages only.

### A5. The flows

1. **Drafts:** a page per sensor of the 2026-12-09 research, as drafts (this reverses the
   operator's 2026-12-16 decision to drop the sixteen ids): nxt-us, nxt-light, nxt-sound,
   nxt-touch, nxt-col, ev3-us, ev3-gyro, ev3-col, ev3-touch, ev3-ir, oak, d435, iphone, tof, imu,
   lidar. The three pages that exist start as drafts until checked.
2. **Hardware arrives:** plugged in, Discover matches it to its page (driver, `match`), and "new
   unit" writes it to this person's units file (section 3.5, unchanged).
3. **Promote:** run `outpost-sensor check` on the unit and a first session; the Workshop's Promote
   step compares the page's facts with the device's report, marks each fact that agrees, lists each
   that differs for a correction with its evidence, and writes `status: verified` with the check's
   output. Promotion is one commit to the catalog the page lives in.
4. **Another person, a sensor a catalog has:** clone, plug in, Discover matches, add the unit to
   their own units file. A draft they check can come back to the page's catalog as their
   promotion.
5. **Another person, a sensor no catalog has:** Discover says "new model"; the Workshop starts a
   draft page in their private catalog from a template; a driver comes too if none fits
   (section 3.3).
6. **Robots:** statuses for a robot's registration, with the robotics lab: a robot is built from
   library robots and catalog sensors, or registered new as a draft. Their shape is CAT-5's,
   below.

### A6. Not shared, whatever the catalog

Units and their serials, calibration files, recordings, presets, machine addresses and tokens:
the installation's. **Found 2026-12-18:** the Workshop's test fixtures
(`apps/workshop/tests/fixtures/units.json`, `libs/sensor/tests/fixtures/`) hold the operator's real
serials and the OAK's real calibration, in the public repository. They are replaced by made-up
values (a step below).

### A7. Licences (decided by the operator, 2026-12-18)

1. **Pollen's licence.** Pollen's `microduck_rl` (the pinned commit) licenses its code and its
   MuJoCo descriptions (`.xml`) under Apache 2.0 and its 3D meshes (`.stl`) under CC BY-NC-SA 4.0
   (its `LICENSE-MODELS.md`, added 2026-10-09). This repository commits no mesh (`from_mjcf.py`
   generates them on each machine); it commits `robot.urdf`, derived from the Apache 2.0
   description.
   [`robots/duck/NOTICE.md`](https://github.com/chipi/outpost/blob/main/robots/duck/NOTICE.md)
   credits Pollen, names both licences and the changes, and says the generated meshes are CC
   BY-NC-SA 4.0 (credit, no commercial use, share alike), which also applies if the Observatory
   ever serves them publicly.
2. **The catalog's data is CC BY 4.0**
   ([`LICENSE-DATA.md`](https://github.com/chipi/outpost/blob/main/LICENSE-DATA.md)): sensor
   pages and robots' `profile.json`, `registration.json` and `robot.json`; the code stays MIT. The makers'
   quotes in a sensor page stay their authors'; third-party material keeps its own terms.

### A8. Steps

| Step | What | Where |
| --- | --- | --- |
| CAT-1 | The fixtures' real serials and calibration replaced by made-up values | `apps/workshop`, `libs/sensor` tests |
| CAT-2 | `status` and `verified` on a sensor page; the sixteen drafts; the Workshop shows the status; kind maturity counts verified pages | `sensors/`, the Workshop |
| CAT-3 | The installation's `catalog` and `catalogs`, the default folder, several catalogs read with their origin, duplicates refused | the Workshop (built 2026-12-18); `runfile`'s installation keys `catalog` and `catalogs` (built 2026-12-21) |
| CAT-4 | Promote: the comparison of a page's facts with the device's report, the commit (built 2026-12-18: `outpost-sensor check --report`, `term` on a fact, the Workshop's compare and promote; see `apps/workshop/CONTRACT.md`, "Promote"; not run on a real device) | the Workshop, the reader |
| CAT-5 | The statuses for robots (decided 2026-12-18, below) | the shared rules: `runfile.catalogstatus`; the registrations, the registry, Mission Control, the verify run and the nightly: the robotics lab (all built 2026-12-18, below) |

**CAT-2, built (2026-12-18):** `status` is required on every page, and `verified` is required on a
verified page and refused on any other (`sensorpage.validate_sensor`; `load_sensor` also wants the
`check` file in the page's folder). The three pages that existed are drafts, and twelve more were
written as drafts: fifteen of the sixteen ids have a page (`iphone` is `iphone15pro`).
**`nxt-sound` has none:** the kind table has no sound kind and a page must provide a kind in it
(section 3.4a leaves sound's vocabulary until a first device is in hand), so the page waits for a
decision on the table. The Workshop shows the status beside every model (a draft as the `unknown`
badge, never `ok`). Kind maturity is the kind table's own and reads no page, so a draft raises
none; a column that ever counts pages counts the verified ones.

**CAT-3, built (2026-12-18), the Workshop's side:** `--catalog DIR` and the installation file's
`catalog` and `catalogs` (the file was the Workshop's own until 2026-12-21; `--sensors` keeps
meaning the
shared catalog); the default private folder (macOS, Linux by `xdg-user-dir`, `XDG_DOCUMENTS_DIR`,
`~/Documents`, and Windows), made with an empty `sensors/` and a README when the Workshop starts,
never a folder that was set; every model carries `catalog` (`shared`, `private`, `other:<folder>`)
and the Sensors and sensor pages show it; `GET /api/v1/catalogs` and the Sensors page show the path
in use; the same id in two catalogs is refused with both files named; Discover's "new model" steps name
the private catalog. **Built 2026-12-21:** `runfile`'s installation holds `catalog` and `catalogs`,
and the
Workshop reads the lab's one installation file (`apps/workshop/CONTRACT.md`). **Not built:**
publishing and taking a page (A2); robots in
a catalog. Run on Linux only: macOS and Windows paths are tested with the platform named, not run.

**CAT-5, decided by the operator (2026-12-18), agreed with the robotics lab:**

1. A robot's registration has a top-level `status`, `active` or `retired` (retired is about the
   robot, not one environment), and each of its environments has `status`, `draft` or `verified`,
   with `verified` when verified. The registry refuses a registration without them.
2. `verified` is `{at, by, commit, profile_sha256, check}`: what was verified. When the merged
   profile for that environment no longer has that checksum, the status reads "verified, profile
   changed since": still drivable, shown as a warning.
3. A simulator environment is verified by the core path passing all five stages there
   (`make test-core-path ROBOT= ENV= VERIFY=1`). The check file beside the registration is a
   machine-neutral summary written by that run, never by hand: the five stages with their result,
   the commit, the profile checksum, the date and the Observatory run keys. The full log stays in
   the data folder (it holds this machine's paths, ports and pids).
4. `real` is `draft` until the operator drives a goal on the real robot from Mission Control; its
   `verified` is written from that run's Observatory key, with the operator's go. No agent writes
   `verified` for a real environment.
5. A draft is a warning, not a lock: Mission Control shows each environment's status and still
   drives a draft.
6. The rules are one module, `runfile.catalogstatus` (standard library only); the Workshop keeps a
   byte-equal copy for its sensor pages, held equal by a test, since it imports nothing of the
   repository's. A sim robot re-verified nightly keeps its status current while profile values move.

**Built (2026-12-18):** `runfile.catalogstatus` (the sensor page's rules, a robot's and an
environment's, the profile checksum and the stale reading) and the Workshop's copy, which its
sensor pages now use.

**The robotics lab's part, built 2026-12-18 (branch `cat5-status`):**

- **Registrations.** Each `robots/*/registration.json` has `status` and `environments` beside it:
  `environments` is `{<env>: {status, verified?}}`, one entry per environment the registration
  supports and one line each. No registration listed environments before (`sim` is the duck's
  simulator files, `placements` is where its software runs), so none was folded: `nxt-shooterbot`
  and `ev3-base` have `mujoco` and `real`, `duck` has `pollen` and `real`, `ev3-track3r` has `real`
  only (it has no MuJoCo model; a `mujoco` entry joins when it has). `ev3-spike3r` has no
  registration yet. All are `active`.
- **The registry** (`runfile.registry`) refuses a registration without `status` or
  `environments`, an environment without a `status`, a `verified` block on a draft or missing on a
  verified one, and a `check` file that is not beside the registration
  (`RegistrationError`; the module reads as `STATUS` and `ENVIRONMENTS`).
  `registry.environment_states(name, inst)` reads each environment as `draft`, `verified` or
  `stale` against that environment's merged profile (`profile.load_profile` in `sim` for a
  simulator, `real` for `real`) of the profile this machine runs the robot on; the profile is not
  read for a draft. `python -m runfile.registry states <registration.json>...` prints them.
- **The verify run.** `make test-core-path ROBOT= ENV= VERIFY=1` has `test_core_path.py` record
  its five stages (`inputs`, `bring-up`, `placement`, `run`, `down`) and the goal run's
  Observatory key, and, only after the robot's whole suite passed too, `tests/verify_write.py`
  calls `runfile.verifyrun.write`: `verified-<env>.json` beside the registration (the stages with
  PASS, the commit, `profile_sha256`, the date, the run keys; `check_summary` refuses any other
  field, a stage that is not PASS, or a run key that is a path, an address or a port) and the
  environment's `verified` block `{at, by: "make test-core-path VERIFY=1", commit,
  profile_sha256, check}`. `ENV=real` is refused by the Makefile, by `test_core_path.py` and by
  `verifyrun.write`; so are `ARGS` and `SUITE` and a checkout with uncommitted changes besides the
  verify files. A failed stage writes nothing.
- **Mission Control** shows each environment's status in its environments API and on the robot's
  card, a draft or stale one as a warning, and still drives it (`apps/mission-control/CONTRACT.md`).
- **The nightly** (`scripts/nightly/nightly-sim.sh`) runs `VERIFY=1` for each simulated robot and
  reports `NIGHTLY STALE` and a failed target in its output; it runs with `VERIFY_OUT`, so what
  `VERIFY=1` writes goes to `$NIGHTLY_DIR/<date>/verified/`, never into its checkout, and it
  commits nothing ([the guide](../guides/nightly-duck.md)).
- **Where it stands** (see the registrations): `make test-core-path VERIFY=1` passed
  on 2026-12-18 at commit `b6d7fffe` for `nxt-shooterbot` and `ev3-base` on MuJoCo: those two
  `mujoco` environments are **verified**. Every other environment is **draft**: all four `real`
  ones (the operator's, rule 6), `ev3-track3r` (real only, no speed measured), and the duck's
  `pollen` (the operator's duck simulator was up, so it was not run, by the operator's order).
  Nothing is retired. The profile checksum is of the values only, so notes and
  provenance edits do not make these stale

**Not built or not covered:** `real` verified from a goal's Observatory key (point 4 is the
operator's, with a go; no code writes it); the nightly cannot re-verify `real`, so a `real` that
reads stale stays so until the operator drives a goal; the status is read against the profile this
machine runs (a profile store's current version), not the registration's own, so a machine whose
store differs from the verified profile shows stale though the repository's is verified; the
Workshop does not show robots; a retired robot has no behaviour yet beyond the field (nothing is
retired).

## Amendment of 2026-12-20: the iPhone as a sensor

**Status: Accepted by the operator, 2026-12-20, with I3's three channels (ADR-0042's amendment of
that day). Of it IP-1, IP-2a, IP-2c and the IMU and pose panels of IP-2b are built (I4).** Asked by
the operator on 2026-12-20:
the iPhone 15 Pro as a first-class sensor, its cameras, IMU and LiDAR read live like the OAK, so a
phone on a robot is a full sensor package. Decided by the operator the same day: our own iOS app
(the researched apps fall short, below), signed with the operator's Apple developer account, in
this repository under `apps/iphone/`.

### I1. Why our own app

Researched 2026-12-20 (nothing installed or run): Record3D's library streams colour, depth,
confidence, intrinsics and ARKit's pose, but over a USB cable only and with no IMU; Sensor Logger
streams the IMU over Wi-Fi with no live depth and no pose; Arvos and SensorStream stream all three
but are closed-source apps of small authors (Arvos's depth is a 5 Hz point cloud); NeRFCapture has
no IMU and was last changed in 2023. On a robot the phone has no cable, and the streams must share
one clock: only an app of ours gives colour, LiDAR depth and its confidence, the IMU, the pose and
the intrinsics live over Wi-Fi, stamped by one clock, in a format we own.

This adds a role to the one RFC-0039 section 2.5 gives the phone (truth on real runs, the
apartment's scan): those stay, and are read through the same app.

### I2. The parts

- **The app** (`apps/iphone/`, Swift, built in Xcode on the operator's Mac, not in CI): an ARKit
  session with scene depth, and Core Motion; a WebSocket server on the phone (Apple's Network
  framework, no third-party code). It sends: colour as JPEG with the frame's intrinsics; LiDAR
  depth as 16-bit millimetres and its confidence (0 to 2) as 8-bit, at the size ARKit gives
  (256 x 192 by a third-party document; Apple's pages read give none); the IMU (acceleration, turn
  rate, magnetic field, attitude); ARKit's pose (a 4 x 4 transform and its tracking state). Every
  message carries the phone's uptime clock in nanoseconds: ARKit's frames and Core Motion's samples
  share it, so the streams line up on the phone.
- **The wire** (app to reader, version 1): one binary WebSocket message per sample, a 4-byte header
  length, a JSON header (`type`, `seq`, `t_ns`, and the type's fields) and the payload; `hello`
  first (model, platform, OS, app version, wire version). The reader sends JSON to start and stop
  each stream. Written down in `apps/phone/WIRE.md` (built 2026-12-20, IP-1): the wire is
  phone-neutral, so an Android app can speak it later; the iPhone app itself stays at
  `apps/iphone/` when built.
- **The driver** (`outpost_sensor`, `iphone`): connects to the app's address (given; discovery on the
  network is not in this amendment, it would need a new dependency) and hands the reader frames like
  any driver's, `device_ns` being the phone's clock. Built and tested against a phone simulator in
  Python before the app exists.

### I3. The channels: ADR-0042 decision 8, amended (accepted 2026-12-20)

Colour (`/<name>/color`) and depth (`/<name>/depth`, with `/<name>/calibration`) are the channels
decision 8 already names. Three are new, accepted by the operator on 2026-12-20:

1. `/<name>/imu`: the IMU as a protobuf `outpost.Imu` following ROS's Imu (orientation, turn rate,
   acceleration) with the magnetic field beside it, as the stats are `outpost.SensorStats`.
2. `/<name>/pose`: ARKit's pose as `foxglove.PoseInFrame` in the phone's ARKit world frame, with the
   tracking state in the channel's metadata (the `odometry` kind).
3. `/<name>/depth_confidence`: the confidence as `foxglove.RawImage`, `mono8`.

**The pose as a robot sensor, decided by the operator on 2026-12-20.** ARKit's pose is the phone's
own visual-inertial estimate, so a robot carrying the phone may use it as a sensor, on four
conditions: it is recorded with its tracking state; it is never the truth a run is scored against;
in MuJoCo it is simulated from the robot's state with the phone's estimate errors, never passed
through from the simulator's truth (ADR-0022); and it stays out of the navigator's decisions until
it has been measured against an independent reference.

**A fourth channel, accepted by the operator on 2026-12-20 (ADR-0042's second amendment).**
4. `/<name>/phone_status`: the phone's own state (thermal state, battery, charging, the app's CPU,
   each stream's rate and drops, the pose's tracking state) as a protobuf `outpost.PhoneStatus`,
   recorded for the onboard-computer evaluation (RFC-0047 section 9). It is device telemetry, not
   a sensor: no new kind, and no switch of its own, since it follows the streams. Built the same
   day (IP-2a's follow-up, IP-2b's card).

### I4. Steps

| Step | What | Where |
| --- | --- | --- |
| IP-1 | The wire format and a phone simulator in Python | `apps/phone/WIRE.md`, `libs/sensor` tests. **Built (2026-12-20):** WIRE.md, the codec `outpost_sensor/phonewire.py`, the simulator `tests/phone_sim.py` and its connection test, with `websockets` 17.4 added to `libs/sensor` (approved by the operator the same day) |
| IP-2a | The `iphone` driver and the three channels (and, from 2026-12-20, the fourth, `/<name>/phone_status`) (`/<name>/imu`, `/<name>/pose`, `/<name>/depth_confidence`), the kinds' maturity, against the simulator | `libs/sensor`. **Built (2026-12-20):** `outpost_sensor/drivers/iphone.py`, `imuproto.py`, the channels in `stream.py` and the recorder, the kit's checks for `imu` and `odometry`, `outpost-sensor check --device iphone --serial HOST:PORT` against the simulator; `kinds.json` has `imu` and `odometry` with their message built and no viewer panel. The choices the amendment did not make are in `libs/sensor/CONTRACT.md` (a pose is published only while its tracking state is `normal`; no reconnect; no discovery). Not run on a phone |
| IP-2b | The viewer's panels for the three channels | `libs/web/viewer`. **Built for two of the three (2026-12-20):** the IMU panel and the pose panel (`viewer.js`, `libs/web/viewer/CONTRACT.md`, `libs/sensor/tests/test_viewer_imu_pose_page.py` against a stub), and `imu` and `odometry` are live in the kind table. **Not built:** a panel for `/<name>/depth_confidence` (a `mono8` image the viewer lists as not drawn) |
| IP-2c | The Workshop's parity for the phone: Discover through a reader at an address, the unit page with the four panels and the pose's rule, the stale check on the OS version (no calibration), five channels recorded, Promote from `check --device iphone --report` | `apps/workshop`. **Built (2026-12-20):** page-tested (`iphone_checks`) against the phone simulator behind a real reader; `apps/workshop/CONTRACT.md`, "The iPhone at the desk". No form and no scan: the reader's address is the operator's word. No fact of the page has a vocabulary term, so Promote compares nothing. Not run on a phone |
| IP-3 | The app | `apps/iphone/` |
| IP-4 | The first run on the phone: `outpost-sensor check --device iphone`, then Promote of `sensors/iphone15pro` | the operator |
| IP-5 | On a robot: the phone clamped on the EV3 base (RFC-0039 section 2.5), its mount measured into the profile | the operator, the robotics lab |

**Not verified.** No rate for the depth or the IMU from Apple's pages; the app's Wi-Fi throughput
with colour, depth and IMU together; the phone's weight on the EV3 base (about 187 g, not
weighed); the battery's life with ARKit running.

# The sensor reader's contract

**Contract number: 1** (`hello` answers it). **Driver API: 1** (`DRIVER_API`). Status: built in V2
of the Workshop build plan; the two faces are read by V3's viewer and V4's Workshop. **V5a added, and
the contract number stays 1 because every change is additive:** the recorder (`record.*`, `snapshot`,
below), and `serve`'s `--recordings`, `--state` and `--min-free-gb`. **V7 added, also additive:** the
`detections` kind (a stream, two channels, the model named by its checksum; "Detections" below), and
`refused` in `streams.list`. Not built here: TLS and a token
(ADR-0042 decisions 4 and 5, open), a reader started by the host service on a robot, a recording
as a run in the run store (V5b), and the navigator's face (seam 7: `camera.info`, `camera.detect`,
ADR-0042 decision 4): the reader serves none of it, and a `DetectionSet` has no mapping yet to
`camera.detect`'s records (in a simulator the face is `outpost_runner.camera`).

## The loopback rule and ports

Both faces bind `127.0.0.1` and refuse any other host with an error, in the reader's constructors and
on the command line. The remote entrance is designed later. There is no default port: a port is
required, `0` asks the system for a free one, and the chosen port is printed (`serve`) or read from
`Reader.ws_port` and `ControlServer.port`.

## The control seam

JSON-RPC 2.0 over TCP, one JSON object per line ([RFC-0033](../../docs/rfc/RFC-0033-seams-and-standards.md)
section 3.1). Errors follow section 3.2: `-32700` not JSON, `-32600` not a request (or params not an
object), `-32601` no such method, `-32603` the method raised (the message is only "internal error"
and a reference, `error.data.ref`; the exception is in the reader's log under that reference),
`-32602` (standard) a param missing or of the wrong type; `-32000` a refusal the server means to
make, its reason in `error.data.code`:

| `data.code` | When |
| --- | --- |
| `held` | `controller.acquire` while another connection holds the controller |
| `not_controller` | a controller method called without holding the controller |
| `device_error` | the device refused: no such stream, a region on a non-depth stream, the SDK failed |
| `no_such_folder` | `record.start`, `snapshot` or `record.list` with a `--recordings` folder that does not exist (never created) |
| `low_disk` | `record.start` or `snapshot` with less free space than the minimum |
| `already_recording`, `not_recording` | `record.start` while one runs; `record.stop` with none |
| `not_running` | `record.start` or `snapshot` naming a stream that is not running |
| `no_frame` | `snapshot` of a stream that has delivered no frame yet |
| `write_failed` | the recordings folder or the file cannot be written |
| `no_such_recording`, `recording_in_progress` | `record.read` of a name that is not in the folder; of the file being written |

One connection at a time holds the **controller**. It is released by `controller.release` or when its
connection closes. Reads and a connection's own stats region need no controller.

| Method | Params | Result | Controller |
| --- | --- | --- | --- |
| `hello` | none | `{protocol: "outpost-sensor", contract: 1, version}` | no |
| `devices.list` | none | `[{identity, link, name, ws_port}]`: the device this reader owns | no |
| `device.identity` | none | `{maker, model, serial, firmware, hardware_revision, sdk, usb_vid, usb_pid}`; the last two may be `null` | no |
| `device.capabilities` | none | `{term: value}`: what the device is and can do, in the fixed vocabulary (below) | no |
| `device.settings` | none | `[Setting]`: the settings the device offers, each describing itself (below) | no |
| `device.link` | none | `{usb_speed, port_path, through_hub}`; each may be `null` | no |
| `calibration.read` | none | `{calibration, sha256}`: the device's calibration and the sha256 of its canonical JSON (sorted keys, compact) | no |
| `streams.list` | none | `{offered: [{name, kind, width, height, fps, encoding, image}], active: [name], refused: {name: reason}, fault: {reason, time_ns} or null}`: `fault` is set when the pump raised (the device failed to read, a face failed): the reader stops every stream, `active` is empty, and the fault stays until streams are started again (the Workshop shows it as "The reader stopped reading"); also in `record.status` and, while set, in the stats message; `image` is `null` except for a detections stream, where it names the image stream the boxes are in; `refused` holds a running stream whose messages the reader would not publish or record, with why (a detections stream that does not name its model by a sha256), until the streams are started again | no |
| `vocabulary.terms` | `{kinds?: [..]}` (the device's own kinds when absent) | `{term: [{type, meaning, values, unit}]}`: the common block's terms and each kind's, as the vocabulary defines them (a name two kinds define lists each definition). `-32602` for a kind with no vocabulary or a `kinds` that is not a list of names. What a page shows beside a setting that names a term (V6) | no |
| `drivers.list` | none | `[{name, status, detail, api, kinds, hardware}]`, by name: every driver this reader's environment registers (`outpost_sensor.drivers`), usable or not. `status` is `ok`, `sdk missing`, `refused` or `broken`, `detail` says why (empty when ok), `kinds` and `api` are the driver's own, `hardware` is false for the fake. Loads each driver's module to find out, so a driver's SDK is imported in the reader. What the Workshop's Drivers page shows | no |
| `stats.region` | `{stream, x0, y0, x1, y1}` or `{clear: true}` | `{id}`: this connection's id in the stats channel | no |
| `controller.acquire` | none | `{controller: true}`; again by the holder is fine | n/a |
| `controller.release` | none | `{controller: false}` | n/a |
| `streams.start` | `{names: [..]}` | `{active}`: runs exactly these streams, counting from zero (only what is named runs) | yes |
| `streams.stop` | `{names?: [..]}` | `{active}`: stops these, or all when `names` is absent | yes |
| `settings.apply` | `{settings: {name: value}}` | `-32602` naming the setting (`error.data.setting`) and why when a name is not declared or a value is not one of its values, off its step or outside its bounds; otherwise applied to the device, and answers `{settings}`: the settings as the device has them now (the same list as `device.settings`) | yes |
| `record.start` | `{streams: [..], max_s?, decimate_hz?, note?}` | `record.status`'s answer, recording (below) | yes |
| `record.stop` | none | `record.status`'s answer, after the file is finished (the wait is bounded, 5 s: a stuck writer is logged and the answer says `recording: true` still, never a hung call) | yes |
| `snapshot` | `{streams: [..]}` | `{name, bytes, streams, folder}`: the current frame of each stream in a file of its own (below) | yes |
| `record.status` | none | `{recording, folder, folder_set, folder_exists, min_free_bytes, max_s, default_decimate_hz, last, fault, ...}`: what is recording now, and `last`, how the previous one ended | no |
| `record.list` | none | `{folder, recordings: [{name, bytes, kind, created, duration_s, streams, note, serial, reason}]}`, newest first; a file that is not a finished recording is `{name, bytes, error}`; the one being written is `{name, bytes, recording: true, created}` | no |
| `record.read` | `{name, offset?, length}` | `{name, size, offset, length, data}`: up to 4 MiB of one file of the recordings folder, `data` base64; `length: 0` asks the size. Read only, by name only (`[A-Za-z0-9][A-Za-z0-9._-]*.mcap`, no path), and only a regular file of the folder: a symbolic link there is neither read nor listed, whatever it points at | no |

`stats.region` is a view parameter of the connection (ADR-0042 decision 6), not a device setting. The
region is `[x0, x1) x [y0, y1)` in the depth image's pixels, clipped to the image; it is dropped when
the connection closes.

## The browser's face

The Foxglove WebSocket protocol, protobuf for the Foxglove schemas, on the `--ws-port`. Per sensor
`<name>` (from `--name`: lower case letters, digits and hyphens, the Workshop's rule, and never
`belief`, `truth`, `depth`, `map`, `tf` or `miniview`, the run format's channel roots; anything else
is refused with exit code 2):

| Channel | Schema | Content |
| --- | --- | --- |
| `/<name>/<stream>` for each stream the device offers (`depth`, `color`) | `foxglove.RawImage` | `depth`: encoding `16UC1`, millimetres, 0 is no reading. `color`: `rgb8` (compression later). `timestamp` is the **device's clock**; the log time is the host's. `frame_id` is `<name>_<stream>` |
| `/<name>/calibration` | `foxglove.CameraCalibration` | the pinhole intrinsics of the first started depth stream, no distortion terms; published about every 0.5 s while any stream runs (a late subscriber gets one soon). Colour's intrinsics are in `calibration.read`, not on a channel yet |
| `/<name>/stats` | JSON, schema title `outpost.SensorStats` | below |
| `/<name>/detections` (a device with a `detections` stream; its name is the stream's) | JSON, schema title `outpost.Detections` | "Detections" below |
| `/<name>/annotations` (the same) | `foxglove.ImageAnnotations` | the same boxes in the image's pixels, an outline and a label each, for any Foxglove viewer |

`outpost.SensorStats` (the schema is `outpost_sensor.stream.STATS_SCHEMA`, advertised with the
channel), published about every 0.5 s while any stream runs:

```json
{"sensor": "cam", "time_ns": 1797405907000000000,
 "streams": {"depth": {"frames": 36, "drops": 3, "rate_hz": 29.8, "fill": 0.916667},
             "color": {"frames": 39, "drops": 0, "rate_hz": 29.9}},
 "regions": [{"id": 2, "stream": "depth", "x0": 8, "y0": 8, "x1": 24, "y1": 24,
              "pixels": 256, "valid": 0, "fill": 0.0, "mean_mm": null, "std_mm": null}]}
```

- `rate_hz`: frames per second over the last 2 s of host arrival times.
- `drops`: gaps in the device's own frame numbers since the stream started. A restart of the
  running streams (a partial `streams.stop`, or a setting that rebuilds the device's pipeline)
  sets a new baseline: the first frame after it is no drop, whatever number it carries.
- `fill` (depth only): share of nonzero pixels in the last frame. `regions`: one per connection that
  set one, `id` being the id its `stats.region` answered; `fill` is the valid share of the region,
  `mean_mm` and `std_mm` the mean and the population standard deviation (ddof 0) of the valid
  pixels. Everything is computed at the source; a page does not recompute it.

## Recording and snapshots (V5a)

The reader, which owns the device, writes what the desk looks at (RFC-0042 section 3.5, ADR-0042
decisions 8 and 9). The page writes nothing, and `outpost-sensor view` does not record: its proxy
never passes `record.start`, `record.stop`, `snapshot` or any other `record.*`.

**`record.start {streams, max_s?, decimate_hz?, note?}`** (controller only). `streams` are streams
that are running (`not_running` otherwise: only what is running is recorded, and the recording ends
by itself, reason `streams_stopped`, when one of them is stopped). It writes an MCAP file of the
channels of those streams (`/<name>/<stream>`, `foxglove.RawImage`, the same message the browser
face publishes), `/<name>/stats` (every 0.5 s, as published) and `/<name>/calibration` (every 0.5 s
with a depth stream, as published, and once at the start). A recorded detections stream is its two
channels, `/<name>/detections` and `/<name>/annotations`, and the header names the model
(`model.sha256`, `model.name`); each detections message names it too. **Frames are decimated** to
`decimate_hz` a second, default **5**; `decimate_hz: 0` records every frame (the full stream, a lot
of disk). The rate is the average: a frame half a frame-time early still counts. `max_s` is the
duration cap, default and **maximum 300 s** (RFC-0042: five minutes until measured otherwise); a
larger one is `-32602`, not clamped. `note` is up to 500 characters. A recording goes on if the
controller releases or goes: only `record.stop`, the cap, the disk or the reader ends it. Frames
go through a queue to a writer thread, so a slow disk drops recorded frames (`dropped_frames` in
the status) and never slows the live stream.

**Where.** One folder per reader: `--recordings DIR` on `serve`, any folder on any disk (an external
one too). A folder that is set and does not exist is **reported, never created**
(`no_such_folder`, naming the path: an unplugged disk looks like this). Unset, the folder is
`recordings` in the reader's state folder, **created** on the first use: `--state DIR` if given, else
the platform's per-user one, `outpost/` under `$XDG_STATE_HOME` (default `~/.local/state`) on Linux
and under `~/Library/Application Support` on macOS. `serve` prints `recordings: <folder>` as its
last line. Nothing else is written outside it.

**Free space.** `--min-free-gb` (default **2**, GB of 10^9 bytes). It is checked at the start of a
recording and of a snapshot (`low_disk`, nothing written) and **every second while recording**:
below it the recording stops cleanly (the file is finished and readable) and `record.status`'s `last`
says `reason: "low_disk"`.

**Files.** `<sensor name>-<UTC timestamp>.mcap`, e.g. `cam-20261216T101500Z.mcap`; one taken in
the same second is numbered (`-2`); a file is never overwritten. Chunks are **uncompressed**
(`recorder.COMPRESSION`): the viewer's file source reads them in the browser, which has no zstd, and
the standard library has none either; the cost is disk, bounded by the cap and the minimum. Lichtblick
and the `mcap` package read the files. Two metadata records, the MCAP metadata kind:

- `outpost.recording` (written first): `kind` (`record` or `snapshot`), `sensor`, `created_utc`,
  `streams` (JSON list), `decimate_hz` (`"full"` for every frame), `max_s`, `note`,
  `reader.contract`, `reader.version`, `compression`; `unit.maker`, `unit.model`, `unit.serial`,
  `unit.firmware`, `unit.hardware_revision`, `unit.sdk`, `unit.usb_vid`, `unit.usb_pid`;
  `link.usb_speed`, `link.port_path`, `link.through_hub`; `calibration.sha256` and `calibration`
  (JSON); `capabilities` (JSON) and `settings` (JSON, `{name: value}` as in force at the start).
- `outpost.recording.end`: `reason`, `why`, `stopped_utc`, `duration_s`, `frames` (JSON per stream),
  `dropped_frames`, and `error` if the writer failed. `reason` is `stopped` (`record.stop`), `cap`,
  `low_disk`, `streams_stopped`, `write_error`, `reader_closed` or `snapshot`.

**`snapshot {streams}`** (controller only) writes the latest frame of each named stream, the
calibration and the current stats, one message per channel, to a file of its own in the same
folder with the same metadata (`kind: "snapshot"`). It may be taken during a recording.

**`record.read`** is how a page gets a recording without the Workshop or `view` opening the
reader's disk: `outpost-sensor view` (below) and the Workshop turn it into byte-ranged HTTP. A
recording being written is refused (`recording_in_progress`).

**Not run:** a recording from a real camera (the tests use the fake's 64 x 48 frames, so the disk
rate of an 848 x 480 stream, and whether the writer thread keeps up with it, are not measured); a
file opened in Lichtblick or Foxglove (it opens with the `mcap` package, which the page tests use);
a real full or unplugged disk (the minimum is tested with an injected free-space function, the
unplugged folder with a folder that does not exist); a macOS state folder (the path is tested with
a patched platform).

## Drivers: how a camera family is accepted

In-process drivers are this repository's own only. A driver is a `Driver` class that the
`outpost-sensor` distribution registers under the entry-point group `outpost_sensor.drivers` in
`pyproject.toml` (`fake`, `oak` and `realsense` do). The registry loads an entry point only if its
distribution is `outpost-sensor` (`registry.OWN_DISTRIBUTIONS`); any other is listed as `refused`
and is never imported or called, because an installed package would run inside the reader next to
the device and its token, where `check_boundaries.py` cannot see it. `serve --device NAME` loads only
NAME. A driver from outside the repository is an out-of-process driver (below).

```toml
[project.entry-points."outpost_sensor.drivers"]
mycam = "my_package.driver:MyCamDriver"
```

- `Driver` (`outpost_sensor.device`): `api` (must equal `DRIVER_API`, now 1; the registry refuses any
  other with a message), `kinds` (a non-empty subset of `depth_image`, `image`, `detections`), `sdk`
  (the module its device imports, so `outpost-sensor drivers` can say "sdk missing"), `hardware`
  (False for a fake), `detect()` returning unopened `Device`s that each have a `serial`. The class
  module must not import the SDK; `detect()` does.
- `Device`: `open`, `close`, `identity`, `link`, `calibration` returning `(dict, sha256 of its canonical
  JSON)` (`canonical_hash`), `intrinsics(stream)` (or `None`), `streams` (the modes offered: name, kind,
  size, fps, encoding `16UC1` or `rgb8`), `start(names)` (runs exactly those), `stop`, and `read(timeout)`
  returning a `Frame(stream, sequence, device_ns, data, encoding)` or `None`. `sequence` is the device's
  own frame number (gaps are drops); `data` is height x width (`16UC1`, uint16) or
  height x width x 3 (`rgb8`, uint8). A `detections` stream (encoding `json`, with `image`, the
  name of an `image` stream of the device; its size is that image's) returns a `DetectionSet`
  instead of a `Frame`: "Detections" below. `capabilities()` and `settings()`: below.
- **A driver declares only what it reads from the device** (or from what its own pipeline runs, when
  a setting backs it). A constant copied from a datasheet is not a capability: the model's fixed
  facts live in its `sensors/<model>/sensor.json` page, with a quote and a source. A term not read
  is left out; "Capabilities and settings" below says which each driver reads.
- **The kit**: `outpost_sensor.conformance`. A new in-process driver family is accepted when its
  tests subclass `DriverConformance` (or call `check_device`) and pass against a device or a fake
  of it:

  ```python
  from outpost_sensor import conformance

  class TestMine(conformance.DriverConformance):
      driver = MyCamDriver()
      def make_device(self):
          return MyDevice(...)
  ```

  It checks: the driver's api and kinds; identity (maker, model, serial, firmware present; the serial
  equals the device's); the link's types; the calibration `(dict, sha256)` with a hash that matches
  and is stable; streams non-empty with known kinds and encodings; frames from every stream with
  strictly increasing sequence numbers, non-decreasing device timestamps, and the shape, dtype and
  encoding the stream declares; no frame after `stop()`; a restart after `stop()`; the capabilities
  and settings validate against the vocabulary for the driver's kinds; `identity.usb_vid` and
  `usb_pid`, when given, are four hex digits; a declared `identity.serial` is the device's. For a
  detections stream (V7): `compute.inference` is true, `model.sha256` is declared, and **every
  message names its model by a sha256 equal to the declared one** (a message without one, or with
  another, fails the kit; `tests/test_detections.py` runs it against broken fakes).

- **`outpost-sensor check`**: the same kit against a real device, with no reader running:

  ```sh
  uv run outpost-sensor check --device oak [--serial S] [--streams depth,color] [--frames 5] [--timeout 10]
  ```

  It opens the device (the driver's own `detect()`), prints every value it reads (`READ identity`,
  `link`, `calibration`, each `capability` and `setting`, each `stream` mode, and for each stream
  its `first frame` with shape, dtype, encoding and bytes, and its `intrinsics`), and each check as
  `PASS <check>  seen: <raw value>` or `FAIL <check>  seen: <raw value>  because: <the rule>`, then
  `CHECK <driver>: N passed, M failed`. Every check is made (an SDK exception is a `FAIL` of its
  group, not a traceback), so one paste from the operator settles the driver's `CHECK` lines. Exit
  code 0 when all pass, 1 on any `FAIL`, 2 when the driver or device is not there. `check_device`
  is the same checks, raising at the first failure (`conformance.run_device_checks` makes them all).

Drivers in this repository: `fake` (passes the kit in `tests/test_conformance.py`), `oak` (depthai
3.13.0) and `realsense` (pyrealsense2 2.59.2). **The last two have not been run against a camera**;
they are not covered by the kit in CI.

## Capabilities and settings

The rule (RFC-0046 section 3.4a): nothing downstream has code for a maker or a model, for any kind.
A driver declares what its device is and can do in a **fixed vocabulary**, and its **settings** each
describe themselves; the control seam, the Workshop and any bench that needs a capability read the
declaration. `DRIVER_API` stays 1: the additions are not yet released.

**Capabilities.** `Device.capabilities()` returns a dict of term to value. The terms are in
`outpost_sensor.vocabulary`: `COMMON` (identity, link and power, firmware, time and sync, rate,
calibration, mount, recording) for every sensor, and one block per kind (`depth_image`, `image`,
`scan2d`, `tof8x8`, `range`, `imu`, `gyro`, `colour`, `touch`, `detections`, `odometry`).
A term has a name, a type (`bool`, `enum` with its allowed values, `number` with its unit, `text` a
non-empty string, `list`) and a one-sentence meaning. `validate_capabilities(capabilities, kinds)`
refuses a term that is not in the vocabulary (a driver never invents one), a term of a kind the
driver does not
declare, and a value of the wrong type. The reader checks it at open, with the kinds of the device's
streams, and refuses a device whose declaration fails; the conformance kit checks it against the
driver's kinds. A term the device does not know is left out, never guessed: **a driver declares only
what it reads from the device** (or from what its own pipeline runs and a setting backs). A fixed
fact of a model (that depth is passive stereo, that there is a dot projector, an 850 nm
wavelength) is in the model's page in `sensors/<model>/sensor.json`, with its quote and source, and
not in the driver. The `oak` driver reads `emitter.present` (`getIrDrivers`), `color.focus`,
`streams.color` and `streams.mono` (`getConnectedCameraFeatures`), the baseline, the IMU and the link;
`depth.per_box` is declared only once a detection has come with a distance. The `realsense` driver
reads `emitter.present` (the option is supported), `streams.color`, `streams.infrared` and
`imu.present` (the stream types the SDK lists). Time and sync are not checked, so they are left out.
Adding a term is a change to the kind in the vocabulary, reviewed like code.

`touch` and `detections` have vocabularies here. `detections` is in `device.KINDS` since V7 (the
reader publishes and records it); `touch` is not, and neither is in the Workshop's `SENSOR_KINDS`
copy: they become profile kinds at integration, when `runfile` holds the kinds (RFC-0046 section
3.2).

**Settings.** `Device.settings()` returns `Setting`s (`outpost_sensor.device`): `name`, `type`
(`bool`, `enum` or `range`), the current `value`, `what` (one sentence), `source` (a URL to the
maker's document), for an enum its `values`, for a range its `unit`, `minimum`, `maximum` and
`step` (absent: any value in the bounds; present: the value is the minimum plus a whole number of
steps), and optionally `term`, the vocabulary term it controls (`emitter.power`; a maker's own
setting, such as `depthai.stereo_preset`, names none). A setting that is invalid at construction (a
value outside its values, off its step, an empty `what` or `source`) raises `ValueError`;
`validate_settings(settings, kinds)` also refuses a duplicate name and a `term` that is not in the
vocabulary of the driver's kinds or whose type a setting of that type cannot control. The
`fake` driver declares three (`fake.preset`, `fake.noise_mm`, which its depth frames reflect, and
`detections.threshold`, which its boxes do). The `realsense` driver declares the projector's
`realsense.emitter_enabled` and `realsense.laser_power`, read from the device with its own bounds
and set with `set_option`; the `oak` driver declares `detections.threshold` and the stereo node's
five options (`depthai.stereo_preset`, `depthai.extended_disparity`, `depthai.subpixel`,
`depthai.confidence_threshold`, `depthai.median_filter`). What a change costs a running OAK, with
nothing of it run on a camera yet: `detections.threshold` costs nothing on the device (the detector
runs at a floor of 0.05, which is the setting's minimum, and the driver drops the boxes below the
setting on the host before the reader sees them); `depthai.confidence_threshold` and
`depthai.median_filter` are sent to the stereo node's own config input (`StereoDepth.inputConfig`)
with no rebuild, and a device that refuses that input is rebuilt instead; `depthai.stereo_preset`,
`depthai.extended_disparity` and `depthai.subpixel` are hardware modes depthai reads when the
pipeline is built, so a change **rebuilds a running pipeline**: the 8 MB model is reloaded and
re-hashed and every stream restarts. A recording running then sees its streams stop and start (a
gap of the rebuild's length, and the device's sequence numbers may begin again); the reader treats
the first frame after a restart as a new sequence baseline, not a drop (`Device.apply` returns
True when it restarted the streams; `stop_streams` of some streams restarts the kept ones the same
way). A `range` the device reports between its own steps is
declared at the nearest step (the RealSense's `laser_power`). Neither has been run against a
camera; the lines to check are marked `CHECK`. `Device.apply(values)` is what
a driver implements; the default refuses.

`settings.apply` needs the controller and checks its whole argument first: an undeclared name or an
invalid value answers `-32602` with the setting's name in `error.data.setting` and the reason in the
message, and nothing is applied. **A setting applied lasts until its controller releases or its
connection closes**, then every setting that controller changed goes back to the value the device had
when the reader opened it (ADR-0042 decision 7: a desk session's settings end with the session). The
revert is made before another client can acquire the controller. `device.settings` and
`device.capabilities` read the device each time, so they show what was applied (`depth.preset`
follows `fake.preset`). A device that refuses the revert is logged and its names are retried at the
next release.

## Detections (V7)

A device whose camera runs a model declares `compute.inference` and offers a stream of kind
`detections` (PRD-007 FR10, RFC-0046 section 3.2, ADR-0042 decision 13: a detection model is
perception, named by its checksum, AGENTS.md rule 7). Its messages are made by the device, one for
each image of the stream named in `image`, and come out of `Device.read` as a `DetectionSet`
(`stream`, `sequence`, `device_ns`, `image_sequence`, `boxes`, `model_sha256`, `model_name`,
`threshold`). The reader publishes two channels for the stream and records both, like any stream.

`/<name>/detections`, JSON, schema title `outpost.Detections` (`stream.DETECTIONS_SCHEMA`,
advertised with the channel):

```json
{"sensor": "cam", "timestamp_ns": 33333333,
 "image": {"stream": "color", "sequence": 1, "frame_id": "cam_color", "width": 64, "height": 48},
 "boxes": [{"class": "block", "confidence": 0.91, "x": 0.46, "y": 0.1, "w": 0.3, "h": 0.3, "distance_m": 1.0},
           {"class": "disc", "confidence": 0.55, "x": 0.15, "y": 0.2, "w": 0.2, "h": 0.25, "distance_m": null}],
 "model": {"sha256": "982053e0...fa30e28", "name": "fake-detector"}, "threshold": 0.25}
```

- `timestamp_ns` is the image's time on the **device's clock**, as the image's own message carries
  it. `image` says which image the boxes are in: its stream, that stream's frame number, its
  `frame_id` and size.
- A box is in fractions of the image's width and height, the corner at the top left. `distance_m`
  is the depth along the camera's axis where depth is aligned to the image and has a reading in
  the box, else `null` (never zero, never guessed).
- `model.sha256` is the sha256 (64 lower-case hex digits) of the model, and **a message without it
  is refused**: `DetectionSet`s are checked (`device.check_detection_set`) before they are
  published or recorded, and one that fails is dropped and the reason is kept in
  `streams.list`'s `refused` (the stream shows 0 frames). The checksum is the model's archive's,
  as the driver pins it (below). `threshold` is the device's: it dropped boxes below it.
- `/<name>/annotations` is the same boxes as `foxglove.ImageAnnotations` in the image's pixels (an
  outline and a text for each box: class, confidence in percent, distance), for Foxglove and
  Lichtblick. Our viewer draws from `/detections` and does not decode this one. Not checked
  against Foxglove's own panel; the message was built from the SDK's field names.
- One detections stream a sensor (the annotations channel has no stream in its name).

**The threshold** is a typed device setting, `detections.threshold`: `range`, 0 to 1, step 0.05,
unit `fraction`, term `threshold`; the capability `threshold` follows it. It is changed with
`settings.apply` like any setting and reverts when the controller releases. The viewer's own
confidence floor is a view parameter of the page and does not touch it.

**The vocabulary** a detections device declares: `compute.inference`, `model.sha256`,
`model.name`, `model.classes`, `model.input_px` (width, height), `threshold`, `compute.where`,
`depth.per_box`. A term the device does not know is left out: the `oak` driver declares
`model.classes` and `model.input_px` only after it has loaded the model.

**The fake** runs a made-up detector on its colour image: three boxes (`block`, `disc`, `block`,
confidences 0.90 to 0.94, 0.55 and 0.30; the first drifts), the distance of a box the median of
the depth readings in it, `null` for the disc, which is in the depth hole. Its "model" is
`drivers/fake_model.bin`, a committed 234-byte text file that is not a network; its sha256
(`982053e097bb98f8e1db50f5e908bb0bf80cc8b0ef037b2b14c5b4132fa30e28`) is its identity, and
`tests/test_detections.py` fails when the file and that line differ. `FakeDevice(inference=False)`
is a camera that runs no model and offers no detections stream; `model_sha256=None` makes a
broken one.

**The `oak` driver's model** is pinned in `drivers/oak_models.py`, a table of `ModelPin`s that no
SDK import is needed to read. The stream runs one model, `DEFAULT`; it is never "latest", and no
version is tried in its place:

| Field | Value |
| --- | --- |
| name, version | `luxonis/yolov6-nano`, `r2-coco-512x384` |
| platform | `RVC2` (the OAK-D Lite) |
| archive | `YOLOv6_Nano-R2_COCO_512x384.rvc2.tar.xz`, 8,054,568 bytes |
| sha256 | `926124b2f926d644e8ce6fd1ea8f90c30ebfe569bdb17105055718299a426a00` |
| source | the model zoo's page, `https://models.luxonis.com/luxonis/yolov6-nano/aim_RFFiRGVUcFAVE894kxRbRm` (model `aim_RFFiRGVUcFAVE894kxRbRm`, version `aimv_Nzw56UX6nDwXvax7Gz8aox`, instance `aimi_TCShzEJNWQELpSdBADxhtn`), fetched through depthai 3.13.0's `getModelFromZoo`; the URL answered 200, its content was not read |
| classes, input | 80 COCO classes, 512 x 384 (NCHW), read from the archive in a scratch venv; the driver reads them again when it loads it |

**How the pin works.** `start(["detections", ...])` asks the zoo for `<name>:<version>` for the
platform, hashes the file depthai returns, and raises `DeviceError("detections refused: ...")`
with the reason when the sha256 differs from the pin (or the zoo cannot be reached); `streams.start`
answers it as `device_error`, the page shows it, and nothing starts. The model's identity is then
the pin's, in the capabilities (`model.sha256`) and in every message. **Updating** the model is a
reviewed change of that table with the new archive's sha256 (`libs/sensor/README.md`).

**Pinned on 2026-12-16** with depthai 3.13.0 in a scratch venv: `getModelFromZoo(NNModelDescription(
"luxonis/yolov6-nano:r2-coco-512x384", platform="RVC2"), useCached=False)` twice (a fresh folder each
time) and the unversioned `yolov6-nano` once gave the same file hash. That the zoo serves the same
bytes tomorrow is the zoo's promise, which is why the driver hashes every time.

**The OAK's pipeline** (`oak_device.py`, never run on a camera): a `SpatialDetectionNetwork` over the
colour camera and the stereo node, its confidence threshold the setting; the colour stream is
640 x 480 (4:3 like the model's input, so a box, in fractions, lands on the colour image with no crop
of ours; the model-size image the network reads is its own request, made only when the detections
stream starts) and depth is requested at 640 x 400 and aligned to the colour camera (`CAM_A`), whose
intrinsics the depth stream's calibration takes; the output queues hold 4 and never block; `read`
refuses a frame of another size than declared, saying both. A box's distance is the network's
spatial `z` in metres. Checked against depthai 3.13.0's installed
package: the classes and calls exist with these signatures, the archive loads and its classes and
input size read as above, a pin mismatch is refused, and a message shaped like the SDK's becomes a
`DetectionSet`. **Not run:** a pipeline cannot be built without a device ("Pipeline is host only"),
so `build(camera, stereo, archive)`, the queue, whether the boxes' sequence number matches the
colour frame's, whether depth is aligned to the colour camera (the distances), the box fractions'
frame, and the chip's rate with depth, colour and the network together are all marked `CHECK` in
the driver.

## Out-of-process drivers

A driver from outside the repository is a separate program, not a package the reader loads. It owns
its device itself and speaks the same two faces the reader does:

- the control seam above, contract 1 (`hello` answering `{protocol: "outpost-sensor", contract: 1}`,
  the read methods, the controller rule, `streams.start` and `streams.stop`, `stats.region`), on
  `127.0.0.1` with a required port;
- the Foxglove channels as listed above (`/<name>/<stream>`, `/<name>/calibration`, `/<name>/stats`
  with the `outpost.SensorStats` schema), on `127.0.0.1`.

The Workshop treats it like a reader. Its conformance kit is wire-level (a program that connects to
the two ports and checks them); it is to come (RFC-0046 BYO-5) and is not built. Until then the
in-process kit above checks only repository drivers.

## The standalone page: `outpost-sensor view`

```sh
outpost-sensor view --port 0 --ws ws://127.0.0.1:<ws-port> [--control 127.0.0.1:<control-port>]
```

Serves the viewer ([`libs/web/viewer/CONTRACT.md`](../web/viewer/CONTRACT.md)) as a bare page on
`127.0.0.1` and prints `viewer: http://127.0.0.1:<port>/`. `--port` is required (`0` for a free
one) and `--ws` is required: the reader's browser face, which the page's own script opens, so it
must be loopback too. The host (`127.0.0.1`, `localhost`) of `--ws` and `--control` is checked as
the reader's own faces are, and anything else is refused with exit code 2. It records nothing.

The page is dressed as the Workshop's pages are (the shared `tokens.css`, `fonts.css` and `ui.css`,
a top bar with the theme switch, the shared theme key `rl.theme`) and every address in it is
relative to its own (`config.json`, `rpc`, `recordings/<name>`, `lib/...`), so the page also works
behind a proxy that serves it under a path prefix (`/prefix/` forwarded as `/`); the page test runs
it so.

| Path | Serves |
| --- | --- |
| `/` | `libs/web/viewer/standalone.html` |
| `/config.json` | `{ws, control}`: the reader's browser face, and whether a control address was given |
| `/lib/...` | files of `libs/web`, an allowlist only: `tokens.css`, `ui.css`, `fonts/`, `viewer/`, `stage/`, `vendor/three.module.js`, `vendor/three.core.js`, `vendor/controls/`, `vendor/npm/`; of those only the files a page loads (`.js`, `.mjs`, `.css`, `.json`, `.woff2`, `.woff`, `.png`, `.svg`, `.jpg`, `.webp`, and a file named `+esm`, served as JavaScript): the READMEs and licence texts beside them are `404` |
| `POST /rpc` | only with `--control`: one JSON-RPC request object per POST, forwarded as one line to the control seam, its reply line returned |
| `GET /recordings/<name>` | only with `--control` (V5a): a recording of the reader's, `Range: bytes=` answered `206` with `Content-Range` (`-N` for the last N bytes; `416` when it cannot be satisfied), the whole file without one, streamed a piece at a time (a reader that ends early or fails mid-way closes the connection short of its `Content-Length`). A request with no `id` to `/rpc` is `400` (a notification has no reply). Read through the seam's `record.read`, so `view` never opens a file; `<name>` is a recording's name and nothing else (`404` otherwise). `/?recording=<name>` replays one in the viewer's file source |

The proxy is the control seam's client, not the page's. It holds **one** TCP connection to the seam
for the life of `view`, so a `stats.region` a page sets lives as long as `view` does (the seam
drops it when its connection closes); two tabs share that one region. It passes the read methods
(`hello`, `devices.list`, `device.identity`, `device.capabilities`, `device.settings`,
`device.link`, `calibration.read`, `streams.list`) and `stats.region`; any other method (the
controller's, `settings.apply`, and every `record.*` and `snapshot`: the standalone page does not
record, ADR-0042 decision 9) is answered `-32601` and never reaches the seam. A POST or GET
whose `Host` header is not `127.0.0.1:<port>` or `localhost:<port>` is refused `403` (DNS
rebinding). A seam that is down is answered `502` with a JSON-RPC error `-32000`. `view` runs from
a checkout (it finds `libs/web` from its own location) and refuses to start without the viewer's
files.

**The browser face's subprotocol.** The Foxglove SDK's server (foxglove-sdk 0.33.0) accepts only
`foxglove.sdk.v1`; a client that offers only `foxglove.websocket.v1` is refused with `400` ("Missing
expected sec-websocket-protocol header"). The viewer offers both, the SDK's first. Whether a given
Lichtblick or Foxglove version offers `foxglove.sdk.v1` was not checked against any of them.

# The sensor reader's contract

**Contract number: 1** (`hello` answers it). **Driver API: 1** (`DRIVER_API`). Status: built in V2
of the Workshop build plan; the two faces are read by V3's viewer and V4's Workshop. **V5a added, and
the contract number stays 1 because every change is additive:** the recorder (`record.*`, `snapshot`,
below), and `serve`'s `--recordings`, `--state` and `--min-free-gb`. **V7 added, also additive:** the
`detections` kind (a stream on one channel, `foxglove.ImageAnnotations`, the model named by its
checksum; "Detections" below), and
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

## Started by a host service (VIEWER-PLATFORM-PLAN step 3)

**Written 2026-12-17 for step 3. Built: the reader's side, `--address-file` (7095b4e4). The host
service's side (step 3, the robotics lab's) is built (VIEWER-PLATFORM-PLAN step 3, 3c198be0): a
robot whose registration has `"reader": {"device": "fake", "temporary": true}` gets the fake
reader, and no robot has it on (the operator, 2026-12-18: a temporary flag until a profile names a
sensor page with a driver, RFC-0043).** It
follows how the host service already starts `outpost-connect` (`outpost_host/mujoco.py`): the
service runs a program with every value on its command line, writes the pid file itself, judges
readiness by asking the program's own socket, and stops it by its pid file.

- **The command.** `<repo>/libs/sensor/.venv/bin/outpost-sensor serve --device D [--serial S]
  --name N --ws-port 0 --control-port 0 --recordings-port 0 --state DIR --recordings DIR
  --address-file PATH [--start a,b]`. Every value comes from the caller; the reader reads no host
  file, installation or profile. `--name` follows the reader-name rule above `serve --help`
  prints. The command line names `outpost-sensor`, which is what a pid check matches.
- **The pid file and the log** are the service's to write, as `start_daemon` does for its other
  programs: `<entry state>/outpost-sensor-<name>.pid` and `<entry state>/outpost-sensor-<name>.log`.
  The reader writes neither.
- **Loopback only.** The three servers bind `127.0.0.1` and there is no flag to widen it, until
  ADR-0042's open question on the browser's address and TLS is decided (VIEWER-PLATFORM-PLAN
  section 12).
- **No lock.** The reader never takes `outpost-host lock`, and the service passes it no lock claim:
  a real robot's reader takes none.
- **The address file.** Once all three servers listen and the device is open, the reader writes
  `PATH` atomically (a temporary file in the same folder, then a rename) as JSON:
  `{"contract": 1, "name": N, "pid": <its pid>, "ws": "ws://127.0.0.1:P", "control":
  "127.0.0.1:P", "recordings": "http://127.0.0.1:P/", "device": {"maker", "model", "serial"}}`.
  It removes the file when it stops. Its presence is not readiness on its own: a reader killed
  hard leaves it. **Bound:** the file appears within 30 s of the start, or the service treats the
  start as failed. The 30 s is chosen, not measured: opening an OAK or a D435 has not been timed
  (measure it on the first camera run).
- **Readiness** is the control seam answering: `hello` gives contract 1, and `streams.list`
  answers (the device is open). With `--start`, readiness also waits for those streams in
  `streams.list`'s `active`. A service that sees the process exit before then reads its log and
  stops; exit status 2 means a bad argument, a driver that is not installed, or no device. A
  device that cannot be opened exits 1 before any server binds, with one line on stderr naming
  why (`outpost-sensor: cannot start the reader: <error type>: <message>`).
- **Stop** is SIGTERM to the pid the pid file names, once its command line is checked to name
  `outpost-sensor`. With several readers `outpost-sensor serve` is not unique: the token the
  service matches is the `--address-file` PATH, unique per entry, which the command line carries
  verbatim (`--name` is on it too). The reader then reverts a controller's settings, ends a
  recording cleanly
  (the file is closed and valid), closes its three servers and the device, removes the address
  file and exits 0. The service sends SIGKILL after its grace period; a reader killed so leaves
  a recording without its summary (readable to its last chunk) and its address file.
- **Adoption** (a service restarted while its reader runs): the pid file's process is still
  `outpost-sensor`, its address file names the same pid, and its control seam answers `hello`.
  Then the service takes the addresses from the address file. Otherwise it stops the robot's whole
  entry, the reader with the rest, rather than starting the reader alone again: a robot is not
  left running without the reader it was brought up with (agreed with the robotics lab,
  2026-12-18).
- **The recordings folder** in the address file's world: with `--recordings` unset, the default
  folder (`<state>/recordings`) exists by the time the address file is written; a folder that is
  set is only reported, never created.
- **Not in this contract:** an address beyond loopback, TLS and the token (ADR-0042 decisions 4
  and 5, open), and the navigator's face (seam 7, step 4).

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
| `no_such_recording`, `recording_in_progress` | the recordings server (below) asked for a name that is not in the folder, or the file being written (HTTP `404`, `409`) |

One connection at a time holds the **controller**. It is released by `controller.release` or when its
connection closes. Reads and a connection's own stats region need no controller.

| Method | Params | Result | Controller |
| --- | --- | --- | --- |
| `hello` | none | `{protocol: "outpost-sensor", contract: 1, version}` | no |
| `devices.list` | none | `[{identity, link, name, ws_port}]`: the device this reader owns | no |
| `device.identity` | none | `{maker, model, serial, firmware, hardware_revision, sdk, usb_vid, usb_pid}`; the last two may be `null` | no |
| `device.capabilities` | none | `{term: value}`: what the device is and can do, in the fixed vocabulary (below) | no |
| `device.dump` | `{data?: true}` | `{available: false}`, or `{available: true, format, name, media_type, sha256, size}` and, with `data: true`, `data` (the bytes, base64): the maker's own dump of the settings in force ("The maker's own dump" below). A device that makes none, or whose dump fails (logged), is `{available: false}` | no |
| `device.origins` | none | `{term: origin}` for every term of `device.capabilities`: `"device"` (read from the device) or `{url, quote, locator?}` (the maker's document, quoted verbatim): "Capabilities and settings" below | no |
| `device.settings` | none | `[Setting]`: the settings the device offers, each describing itself (below) | no |
| `device.link` | none | `{usb_speed, port_path, through_hub}`; each may be `null` | no |
| `calibration.read` | none | `{calibration, sha256}`: the device's calibration and the sha256 of its canonical JSON (sorted keys, compact) | no |
| `calibration.file` | none | `{name, media_type, sha256, size, data}`: the calibration as a file, its bytes (base64) that canonical JSON, `sha256` the hash of exactly those bytes (`calibration.read`'s): what the Workshop saves beside a new unit's record (RFC-0046 section 3.5). A file, not a stream | no |
| `streams.list` | none | `{offered: [{name, kind, width, height, fps, encoding, image}], available: {name: [mode]}, active: [name], refused: {name: reason}, fault: {reason, time_ns} or null}`: `offered` is the mode each stream has now (the device's default until a start chooses another, then the chosen one) and `available` every mode the driver declares for it, the default first, each `{name, kind, width, height, fps, encoding, image}`; `fault` is set when the pump raised (the device failed to read, a face failed): the reader stops every stream, `active` is empty, and the fault stays until streams are started again (the Workshop shows it as "The reader stopped reading"); also in `record.status` and, while set, in the stats message; `image` is `null` except for a detections stream, where it names the image stream the boxes are in; `refused` holds a running stream whose messages the reader would not publish or record, with why (a detections stream that does not name its model by a sha256), until the streams are started again | no |
| `vocabulary.terms` | `{kinds?: [..]}` (the device's own kinds when absent) | `{term: [{type, meaning, values, unit}]}`: the common block's terms and each kind's, as the vocabulary defines them (a name two kinds define lists each definition). `-32602` for a kind with no vocabulary or a `kinds` that is not a list of names. What a page shows beside a setting that names a term (V6) | no |
| `drivers.list` | none | `[{name, status, detail, api, kinds, hardware}]`, by name: every driver this reader's environment registers (`outpost_sensor.drivers`), usable or not. `status` is `ok`, `sdk missing`, `refused` or `broken`, `detail` says why (empty when ok), `kinds` and `api` are the driver's own, `hardware` is false for the fake. Loads each driver's module to find out, so a driver's SDK is imported in the reader. What the Workshop's Drivers page shows | no |
| `stats.region` | `{stream, x0, y0, x1, y1}` or `{clear: true}` | `{id}`: this connection's id in the stats channel | no |
| `stats.hold` | none | `{held: true, time_ns, stream}`: keeps the first depth stream's numbers, this connection's region and the settings in force as this connection's reference (`device_error` when no depth frame has arrived) | no |
| `stats.release` | none | `{held: false}` | no |
| `stats.compare` | none | `{stream, region, rows, held}`: "Comparing a held reading" below | no |
| `controller.acquire` | none | `{controller: true}`; again by the holder is fine | n/a |
| `controller.release` | none | `{controller: false}` | n/a |
| `streams.start` | `{names: [..], modes?: {stream: {width, height, fps, encoding?}}}` | `{active}`: runs exactly these streams, counting from zero (only what is named runs), each in the mode `modes` names for it, an exact one of its `available` modes, or the device's default. A request that is no available mode, for a stream not named, or for a detections stream (its size is its image's) is `device_error` saying which modes there are; a mode change while a recording runs on the stream is `device_error` too | yes |
| `streams.stop` | `{names?: [..]}` | `{active}`: stops these, or all when `names` is absent | yes |
| `settings.apply` | `{settings: {name: value}}` | `-32602` naming the setting (`error.data.setting`) and why when a name is not declared or a value is not one of its values, off its step or outside its bounds; otherwise applied to the device, and answers `{settings}`: the settings as the device has them now (the same list as `device.settings`) | yes |
| `record.start` | `{streams: [..], max_s?, decimate_hz?, note?}` | `record.status`'s answer, recording (below) | yes |
| `record.stop` | none | `record.status`'s answer, after the file is finished (the wait is bounded, 5 s: a stuck writer is logged and the answer says `recording: true` still, never a hung call) | yes |
| `snapshot` | `{streams: [..]}` | `{name, bytes, streams, folder}`: the current frame of each stream in a file of its own (below) | yes |
| `record.status` | none | `{recording, folder, folder_set, folder_exists, min_free_bytes, max_s, default_decimate_hz, last, fault, ...}`: what is recording now, and `last`, how the previous one ended | no |
| `record.list` | none | `{folder, recordings: [{name, bytes, kind, created, duration_s, streams, note, serial, settings_dump, reason}]}`, newest first; a file that is not a finished recording is `{name, bytes, error}`; the one being written is `{name, bytes, recording: true, created}` | no |

`stats.region` is a view parameter of the connection (ADR-0042 decision 6), not a device setting. The
region is `[x0, x1) x [y0, y1)` in the depth image's pixels, clipped to the image; it is dropped when
the connection closes.

## Comparing a held reading

The numbers a page shows before and after a change are compared **by the reader**, not by the page
(ADR-0005: nothing is recomputed in a page). `stats.hold` keeps, for the calling connection, the
numbers of the first depth stream that has delivered a frame, the connection's region, and the
settings in force; like the region it is a view parameter of the connection, needs no controller, and
is dropped when the connection closes. `stats.compare` answers, for each number of
`outpost_sensor.compare.NUMBERS`, `{key, label, unit, digits, region, live, held, difference,
verdict}`: `held`, `difference` and `verdict` are `null` with no hold; `verdict` is `{status, word}`
with `status` one of the shared status tokens (`ok` better, `warn` worse, `neutral` unchanged, `info`
changed, `unknown` for a number missing on a side or a region that is not the held one's). Beside
the rows: `stream` and `region` (the geometry now, or `null`), and `held`: `null` or `{time_ns,
stream, region, settings, changed}`, `changed` being `[{name, was, now}]` for each setting whose
value is not the held one. A difference within the tolerance is `unchanged`; a number with direction
0 only `changed`.

| `key` | Number | Unit | Decimals | Better | Tolerance | Measured in |
| --- | --- | --- | --- | --- | --- | --- |
| `rate` | Rate | Hz | 1 | higher | 1 | the stream |
| `drops` | Drops, total | frames | 0 | lower | 0 | the stream |
| `fill` | Fill, whole frame | % | 1 | higher | 0.5 | the stream |
| `valid` | Valid share in the region | % | 1 | higher | 0.5 | the region |
| `mean` | Depth in the region, mean | mm | 1 | neither | 0 | the region |
| `spread` | Spread in the region | mm | 2 | lower | 0.1 | the region |

**Every tolerance above is chosen, not measured** (kept for now by the operator, 2026-12-17). No
camera has run: the numbers are a guess at how much a reading moves on its own. How they will be
measured, on the first real camera run: record a still scene of about 60 s with nothing moving,
work out how much each number varies by itself over that minute, and set each tolerance from that
spread. The recording holds the series in its `/<name>/stats` channel (`outpost.SensorStats`: each
stream's `rate_hz`, `drops` and `fill`, and, only when a region was set on a connection while it
recorded, that region's `fill`, `mean_mm` and `std_mm`), so a recording made with a region set is
enough. Reading the series out of a file needs a small script that is not written: the project has
the stats' encoder (`statsproto.py`) and no decoder, and no command that prints them.
`tests/test_compare.py` holds this table to the code. Two tabs of one Workshop share its one
connection to the reader, so they share one region and one hold.

## The maker's own dump

WORKSHOP-FROM-THE-VIEWERS R10, decided by the operator on 2026-12-16: a session keeps the settings
it ran with twice, our name and value list (`settings`, in the header) **and the maker's own dump
with its sha256**. `Device.settings_dump()` is an optional method (additive, `DRIVER_API` 1) returning
a `Dump(data, format, name, media_type)` or `None`; its `sha256` is the hash of the bytes. The reader
returns it through `device.dump`; a recording and a snapshot write it as an MCAP **attachment** named
`name` and put its sha256, format and name in the `outpost.recording` header
(`settings_dump.sha256`, `.format`, `.name`); `record.list` shows `settings_dump: {sha256, format}`
for a recording that has one. A device with none gets no attachment and no key. A dump that raises is
logged and is no dump: it never fails the recording that asked.

| Driver | What the dump is |
| --- | --- |
| `fake` | a small JSON of the made-up settings in force and the modes, sorted and compact (`fake-settings-json`) |
| `realsense` | `rs400_advanced_mode`'s `serialize_json`, the file the RealSense Viewer saves as a preset (`realsense-advanced-mode-json`); none for a device that is not a D400 or whose advanced mode is off: the driver never switches advanced mode on (it resets the camera) |
| `oak` | `Pipeline.serializeToJson(includeAssets=False)` of the running pipeline, sorted and compact (`depthai-pipeline-json`); none while no pipeline runs |

**Unverified on a device:** that `rs.rs400_advanced_mode`, `is_enabled` and `serialize_json` are the
binding's names (the C++ ones are in `rs_advanced_mode.hpp` and `rs_serializable_device.hpp`,
fetched on 2026-12-16; the binding was not installed here), that the OAK pipeline serialises after
`start` and what its JSON holds of the stereo settings, and that either dump is the same bytes for
the same settings (the kit asks for the same bytes twice). Loading a dump back into a device is not
built. The Workshop keeps a dump beside a preset (`apps/workshop/CONTRACT.md`).

## The browser's face

The Foxglove WebSocket protocol, protobuf for the Foxglove schemas, on the `--ws-port`. Per sensor
`<name>` (from `--name`: lower case letters, digits and hyphens, the Workshop's rule, and never
`belief`, `truth`, `depth`, `map`, `tf` or `miniview`, the run format's channel roots; anything else
is refused with exit code 2):

| Channel | Schema | Content |
| --- | --- | --- |
| `/<name>/depth` (a `depth_image` stream) | `foxglove.RawImage` | encoding `16UC1`, millimetres, 0 is no reading (decision 8: raw first). `timestamp` is the **device's clock**; the log time is the host's. `frame_id` is `<name>_<stream>` |
| `/<name>/color` (an `image` stream) | `foxglove.CompressedImage` | `format` `jpeg`, encoded on the host by the reader from the driver's `rgb8` frame (below). `timestamp` and `frame_id` as for depth |
| `/<name>/calibration` | `foxglove.CameraCalibration` | **one message for each image stream** (a `depth_image` or `image` stream) among those running, on the one channel, its `frame_id` the stream's (`<name>_<stream>`, as the image's): the pinhole `K` and `P`, `distortion_model` and `D` as the device reports them (below), and `R`. Published about every 0.5 s while any stream runs (a late subscriber gets them soon) |
| `/<name>/depth_confidence` (a `depth_confidence` stream) | `foxglove.RawImage` | encoding `mono8`: the device's per-pixel confidence for the depth image beside it (the phone's: 0 low, 1 medium, 2 high), the same size and the same device time. `frame_id` is `<name>_depth_confidence`. No calibration message: the lens is the depth's |
| `/<name>/imu` (an `imu` stream) | protobuf, `outpost.Imu` (`Imu.proto`, built from the table in `imuproto.py`; its descriptor is the channel's schema) | ROS's Imu with the magnetic field beside it, "The phone's channels" below |
| `/<name>/pose` (an `odometry` stream) | `foxglove.PoseInFrame` | the device's camera in its own world frame, `frame_id` `<name>_world`; the tracking state is in the channel's metadata, "The phone's channels" below |
| `/<name>/stats` | protobuf, `outpost.SensorStats` (`SensorStats.proto`, built from the table in `statsproto.py`; its descriptor is the channel's schema) | below |
| `/<name>/detections` (a device with a `detections` stream; its name is the stream's) | `foxglove.ImageAnnotations` | the boxes in the colour image's pixels, an outline and a label each; the model's sha256 is in the channel's metadata. "Detections" below |

**The lens in `/<name>/calibration`** is what the driver reads from the device, in `Intrinsics`
(`distortion_model`, `distortion`, `rotation`): `distortion_model` is ROS's name (`plumb_bob`,
`rational_polynomial` or `equidistant`) and `D` the maker's own coefficients in the maker's order;
`R` is the device's rectification rotation (3x3, row-major). What the device does not say is not
invented: no model is `""` and `D` is empty, and `R` is the identity (ROS's value for a camera
with none). The `fake` has its own, not zero. The `oak` driver reads `getDistortionModel` and
`getDistortionCoefficients` of `CAM_A` (Perspective is depthai's 14 coefficients, named
`rational_polynomial`; Fisheye its 4, `equidistant`), for the colour stream and for depth, which
is aligned to `CAM_A`; it reads no `R`, because depthai's rectification rotations belong to the
two mono sockets, which it does not stream. The `realsense` driver reads `rs.intrinsics`'s `model`
and `coeffs`: Brown-Conrady and its modified form are `plumb_bob` (the five in the maker's order),
Kannala-Brandt is `equidistant`; the inverse Brown-Conrady, F-Theta and none are not named.
**Unverified on a device:** that both SDKs answer as written (`oak`: `getDistortionModel`,
`getDistortionCoefficients` exist in depthai 3.13.0, checked in a scratch venv; `realsense`: the
names are from the C header `rs_types.h` and the binding was not installed here), what the D435f's
depth and colour report, that Foxglove draws 14 coefficients under `rational_polynomial` (ROS's
has 8), and whether the OAK's depth aligned to `CAM_A` is in that camera's distorted or
undistorted view. Every one is a `CHECK` in the driver.

**Colour is JPEG, at the reader's choice.** ADR-0042 decision 8 says `/<sensor>/color` is
`foxglove.CompressedImage`; the format and the quality are not decided there. The reader encodes
with Pillow 13.0.0 (a dependency of `libs/sensor` only, approved by the operator on 2026-12-16,
recorded in `docs/wip/WORKSHOP-WAITING-ON-YOU.md` under "Decided by you") as JPEG at **Pillow's
default quality (75)**. That is the reader's current choice, not a decision of the
ADR, and it can change without one. A driver still hands the reader an `rgb8` array (the
`StreamMode`'s encoding stays `rgb8`), except the `iphone` driver, which hands over the
phone's own JPEG (below); the OAK's on-device encoder is not used. The stats message
carries no byte rates, so none follow.

`outpost.SensorStats` is a **protobuf** message (ADR-0042 decision 4), its schema `SensorStats.proto`
generated from the table in `statsproto.py` (a test holds the two equal) and advertised with the
channel as a FileDescriptorSet, like the Foxglove ones; a viewer decodes it with the same reflection.
`streams` is a repeated message on the wire (each with its `name`) and a map below; `fill`, and a
region's `fill`, `mean_mm` and `std_mm`, are optional fields, off the wire when null. It is published
about every 0.5 s while any stream runs, shown here as the reader's dict:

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
channels of those streams (`/<name>/<stream>`, `foxglove.RawImage` for depth and
`foxglove.CompressedImage` for colour, the same message the browser face publishes), `/<name>/stats`
(every 0.5 s, as published) and `/<name>/calibration` (every 0.5 s, a message for each image
stream recorded, as published, and once at the start). A recorded detections stream is its one channel,
`/<name>/detections`, whose MCAP channel metadata and whose recording header name the model
(`model.sha256`, `model.name`). **Frames are decimated** to `decimate_hz` a second, default **5**;
`decimate_hz: 0` records every frame (the full stream, a lot of disk). The rate is the average: a
frame half a frame-time early still counts. `max_s` is the duration cap, default and **maximum 300
s** (RFC-0042: five minutes until measured otherwise); a larger one is `-32602`, not clamped. `note`
is up to 500 characters. A recording goes on if the controller releases or goes: only `record.stop`,
the cap, the disk or the reader ends it. Frames go through a queue to a writer thread, so a slow
disk drops recorded frames (`dropped_frames` in the status) and never slows the live stream.

**When `record.start` answers, the file exists with its `outpost.recording` metadata on disk.** The
answer is `record.status`'s with the file's `path` (absolute) as well as its `name`: the file is in
the recordings folder under its final name, and the MCAP header, the `outpost.recording` metadata
and the settings dump attachment are written and flushed before the answer. A follower may open it
at once. The
schemas and channels of the image and detections streams are not yet there: the MCAP writer
(foxglove's) writes a channel with its first message, and no message is invented to force it, so a
stream's schema appears in the file with its first frame. A header that cannot be written is
refused (`write_failed`); no recording is left running.

**Bounded delay to disk.** While recording, a frame is on disk at most **0.5 s** after the reader
received it (`recorder.FLUSH_S`, by the frame's arrival time on the host), plus the writer thread's
scheduling and the disk's own time (on a stalled disk the queue drops frames, `dropped_frames`). The
writer closes and flushes the current chunk when its oldest message is 0.5 s old, as well as when it
reaches the chunk size, so a reader of the growing file (the runner's merge) sees complete chunks
no more than 0.5 s late. The file is flushed to the operating system (`flush()`, which the MCAP writer
does as it ends a chunk); there is **no `fsync`**: a reader on the same host sees the page cache, and
a power cut loses at most what the disk had not taken, as before. The cost is a chunk per 0.5 s at
most, so a low rate makes small chunks.

**The modes a stream runs in** (R8, R16: resolution, rate and format) are in the recording's header,
`modes` (JSON, `{stream: {name, kind, width, height, fps, encoding, image}}`, the modes that were
started), so a session records what it ran. `streams.start` that would change the mode of a stream
a recording runs on is refused, and the recording keeps one size.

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
  `reader.contract`, `reader.version`, `compression`, `host.os` (the host's platform string);
  `unit.maker`, `unit.model`, `unit.serial`, `unit.firmware`, `unit.hardware_revision`, `unit.sdk`,
  `unit.usb_vid`, `unit.usb_pid`; `link.usb_speed`, `link.port_path`, `link.through_hub`;
  `calibration.sha256` and `calibration` (JSON); `settings_dump.sha256`, `settings_dump.format` and
  `settings_dump.name` when the device made a dump (the file is the recording's attachment of that name);
  `capabilities` (JSON), `capability_origins` (JSON,
  each capability's origin) and `settings` (JSON, `{name: value}` as in force at the start).
- `outpost.recording.end`: `reason`, `why`, `stopped_utc`, `duration_s`, `frames` (JSON per stream),
  `dropped_frames`, and `error` if the writer failed. `reason` is `stopped` (`record.stop`), `cap`,
  `low_disk`, `streams_stopped`, `write_error`, `reader_closed` or `snapshot`.

**`snapshot {streams}`** (controller only) writes the latest frame of each named stream, the
calibration and the current stats, one message per channel, to a file of its own in the same
folder with the same metadata (`kind: "snapshot"`). It may be taken during a recording.

**The recordings server** (ADR-0042 decision 5: no app forwards a stream, a recording is the stream's
bytes). `serve --recordings-port P` (required; `0` is a free one) opens an HTTP server of the reader's
own on loopback, printed as `recordings: http://127.0.0.1:P/`. A page replays a recording by opening
that address; the Workshop and `outpost-sensor view` only tell the page where it is. There is no
`record.read` in the control seam and neither proxy passes one.

- **GET only**, `GET /<name>`, where `<name>` is a recording of the recordings folder
  (`[A-Za-z0-9][A-Za-z0-9._-]*.mcap`, no path). Anything else is `404` and there is no directory
  listing; a symbolic link in the folder is `404` whatever it points at; the file being written is
  `409`. Other methods are `405` (`Allow: GET, OPTIONS`). A `Host` that is not `127.0.0.1:P` or
  `localhost:P` is `403` (DNS rebinding). The bind is loopback only.
- **Byte ranges:** `Range: bytes=a-b`, `a-` and `-N` are answered `206` with `Content-Range`; the
  whole file without one (`200`); `416` with `Content-Range: bytes */size` when it cannot be
  satisfied. `Content-Type: application/octet-stream`, `Accept-Ranges: bytes`. The file is streamed
  a megabyte at a time. The range parser is `net.parse_range`, the one copy.
- **CORS**, because the page is on another origin (the Workshop's or `view`'s port): the request's
  `Origin` is echoed in `Access-Control-Allow-Origin` only when it is a **loopback origin** (http or
  https, a loopback host, any port), with `Vary: Origin` and `Access-Control-Expose-Headers:
  Content-Range, Accept-Ranges, Content-Length`; never `*`. The reader cannot know its pages' ports,
  so the narrowest rule that works is "this machine's own pages"; a page on the web (another origin,
  or a rebound name, which the `Host` check refuses first) gets no header and cannot read a
  recording. The one other method answered is the cross-origin preflight, `OPTIONS` (`204`, `Allow-Methods:
  GET`, `Allow-Headers: Range`) for a loopback origin, `403` otherwise.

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
- `Device`: `open`, `close`, `identity`, `link`, `calibration` returning `(dict, sha256 of its
  canonical JSON)` (`canonical_hash`), `intrinsics(stream)` (or `None`), `streams` (the mode each
  stream has now: name, kind, size, fps, encoding `16UC1` or `rgb8`), `available_modes()` (every mode
  of each stream, the default first; the default is the one stream offers when it lists no more;
  `validate_available_modes`), `start(names, modes=None)` (runs exactly those; `modes`, given only to
  a device that offers a choice, names the mode of each non-detections stream, and `streams()` then
  reports it; a stream not named a mode is in its default),
  `stop`, and `read(timeout)` returning a `Frame(stream, sequence, device_ns, data, encoding)` or
  `None`. `sequence` is the device's own frame number (gaps are drops); `data` is height x width
  (`16UC1`, uint16) or height x width x 3 (`rgb8`, uint8). A `detections` stream (encoding
  `foxglove.ImageAnnotations`, with `image`, the name of an `image` stream of the device; its size
  is that image's) returns a `DetectionSet` instead of a `Frame`: "Detections" below.
  `capabilities()` and `settings()`: below.
- **A value becomes a driver's declaration only when it is read from the device or from the maker's
  documents, with its source** (RFC-0046 sections 3.4a and 3.6), and **every capability value carries
  its origin**: `device` (read from the device, or from what its own pipeline runs when a setting
  backs it), or the maker's document as `{url, quote, locator?}`, the quote copied verbatim from a
  document the author fetched and checked (`MakerFact`; never written from memory, never a datasheet
  figure with no quote). A value with no origin, or a document with no quote or no `https://` URL, is
  refused at open and by the kit. A term not read and not quoted is left out; "Capabilities and
  settings" below says which each driver declares.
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
  `--report FILE` (RFC-0046 amendment A4, A5 step 3; built 2026-12-18, CAT-4) also writes the check
  as a JSON report (`outpost_sensor/report.py`), atomically, its folder having to exist (exit 2
  otherwise): `report_version`, the `date`, the `driver` (name, api, kinds), the `device` (maker,
  model, firmware, hardware revision, sdk, usb ids), the `link`, the `calibration` (its sha256 and
  the names of what the file holds, not its values), the `streams`, every `capabilities` entry with
  its value and `origin`, every `settings` entry, each stream's `first_frames` facts, every check as
  `{name, ok, seen, why}`, and `pass` (every check passed). **The unit's serial is removed:** the
  report says `"serial": "serial removed"`, leaves out the identity's serial and the capability
  `identity.serial`, and replaces the serial's text, in any case, wherever a check's `seen` repeats
  it; the finished text is searched for it once more, and a report that still holds it is not
  written (exit 1). What the printed output shows is untouched: the terminal is the person's own.
  The report is the file a sensor page's `verified.check` names and the Workshop's Promote step
  reads (`apps/workshop/CONTRACT.md`). Built: the fake's report is tested (`tests/test_cli.py`);
  **not run** against a real camera.

**Modes, by driver.** The `fake` has two for depth and for colour (its size and rate, and half of
both), one for detections. The `realsense` driver lists the SDK's video profiles of each stream's type
in the format it publishes (`z16` depth, `rgb8` colour), its own default first; the `oak` driver lists
the sizes the sensors report (`CameraFeatures.configs`: CAM_B's for depth, CAM_A's of the 4:3 shape
for colour) at 30 and 15 where each config's rate range holds them (the SDK lists the range, not the
steps), the defaults first. **Unverified on a device:** that each SDK answers as written (the
calls are the ones the drivers already use for intrinsics, and `CameraSensorConfig`'s `width`,
`height`, `minFps` and `maxFps`, checked in a scratch venv with depthai 3.13.0), that a listed
size runs at each listed rate (`outpost-sensor check` starts each stream in each mode and checks the
frame's shape), that the D435f lists `rgb8` for colour, and that the OAK's depth and detections run
in a mode other than the default. Every one is a `CHECK` in the driver.

Drivers in this repository: `fake` (passes the kit in `tests/test_conformance.py`), `oak` (depthai
3.13.0), `realsense` (pyrealsense2 2.59.2) and `iphone` (the phone wire, below; its kit run is
against the phone simulator in `tests/test_iphone_driver.py`). **`oak` and `realsense` have not been
run against a camera, and `iphone` has not been run against a phone**; they are not covered by the
kit in CI.

## Capabilities and settings

The rule (RFC-0046 section 3.4a): nothing downstream has code for a maker or a model, for any kind.
A driver declares what its device is and can do in a **fixed vocabulary**, and its **settings** each
describe themselves; the control seam, the Workshop and any bench that needs a capability read the
declaration. `DRIVER_API` stays 1: the additions are not yet released.

**Capabilities.** `Device.capabilities()` returns a dict of term to value. The terms are in
`outpost_sensor/vocabulary.json` (data, not code: see "The vocabulary file" below), loaded by
`outpost_sensor.vocabulary`: `COMMON` (identity, link and power, firmware, time and sync, rate,
calibration, mount, recording) for every sensor, and one block per kind (`depth_image`, `image`,
`scan2d`, `tof8x8`, `range`, `imu`, `gyro`, `colour`, `touch`, `detections`, `odometry`).
A term has a name, a type (`bool`, `enum` with its allowed values, `number` with its unit, `text` a
non-empty string, `list`) and a one-sentence meaning. `validate_capabilities(capabilities, kinds)`
refuses a term that is not in the vocabulary (a driver never invents one), a term of a kind the
driver does not
declare, and a value of the wrong type. The reader checks it at open, with the kinds of the device's
streams, and refuses a device whose declaration fails; the conformance kit checks it against the
driver's kinds. A term the device does not know is left out, never guessed: **a value is declared
only when the device says it or the maker's document does, and each says which** (RFC-0046 section
3.6). `Device.capability_origins()` gives the origin of every term `capabilities()` gives, term to
`"device"` or `{url, quote, locator?}`; `with_maker_facts` adds a document's value only where the
device did not say the term itself (the device wins) and marks it. The reader refuses a
declaration whose origins are missing, extra or malformed (`validate_origins`), the conformance
kit checks the same, `device.origins` returns them, a recording's header keeps them
(`capability_origins`), and the Workshop shows each beside its value. A model's other fixed facts
(that depth is passive stereo, a dot projector) stay in the model's page,
`sensors/<model>/sensor.json`, with their quote and source, until a driver quotes them. **From a
document today:** the `realsense` driver declares `emitter.wavelength_m` 8.5e-07 for the D435f
(product id `0B07`) from the D400 datasheet, Table 3-17, "Laser Wavelength 850nm ± 10 nm nominal @
20°C"; the `oak` driver declares `color.shutter` `rolling` for the OAK-D-LITE-AF from Luxonis's
OAK-D Lite page, its sensor table, "IMX214 Type Color DFOV / HFOV / VFOV 81° / 69° / 54° Size
1/3.06 Shutter Type Rolling Focus Auto". Both quotes were found verbatim in the documents as
fetched on 2026-12-16 (the datasheet through `pdftotext`, whitespace collapsed; the page with its
tags removed); no other value is declared from a document, and the `fake` declares none (its
`maker_facts` argument is for tests). The `oak` driver reads `emitter.present` (`getIrDrivers`),
`color.focus`, `streams.color` and `streams.mono` (`getConnectedCameraFeatures`), the baseline,
the IMU and the link; `depth.per_box` is declared only once a detection has come with a distance.
The `realsense` driver reads `emitter.present` (the option is supported), `streams.color`,
`streams.infrared` and `imu.present` (the stream types the SDK lists). Time and sync are not
checked, so they are left out. Adding a term is a change to the kind in the vocabulary, reviewed
like code.

`touch` and `detections` have vocabularies here. `detections` is in `device.KINDS` since V7 (the
reader publishes and records it); `touch` is not. Both are kinds of the kind table below and of the
Workshop's copy of it, which RFC-0046 section 3.2 lets hold them before `runfile` does; they become
profile kinds at integration, when `runfile` holds the kinds.

**The kind table** (RFC-0046 section 3.2, `outpost_sensor/kinds.json`, loaded and checked by
`outpost_sensor.kinds`): one place for what each of the twelve kinds carries. For each kind: its
`meaning` in one line, `in_runfile`, and the parts **message** (the shape and the channel names,
ADR-0042 decision 8), **viewer_panel**, **simulator_adapter**, **benches** and
**conformance_test**, each `{state: "built", what, where, needs}` (a repository file and the text
it must contain) or `{state: "not built", what, why}`, and its **maturity** (`live`, `recorded`,
`simulated`, `benched`, each `{value, why}`). Built today: the message, the viewer panel and the
kit's checks for `depth_image`, `image` and `detections`; everything else says "not built".
`tests/test_kinds.py` checks the table against what exists (a built part's file holds its text; no
`libs/sensorsim` and no bench files exist while those parts say not built; `live` is a message and
a panel built; the reader's kinds are viewable and kit-checked), holds the keys to `runfile`'s
`SENSOR_KINDS` read as text (the ten, and `touch` and `detections` the two it lacks), and holds
the Workshop's copy, `apps/workshop/src/outpost_workshop/kinds.json`, byte-equal.

**Settings.** `Device.settings()` returns `Setting`s (`outpost_sensor.device`): `name`, `type`
(`bool`, `enum` or `range`), the current `value`, `what` (one sentence), `source` (a URL to the
maker's document), for an enum its `values`, for a range its `unit`, `minimum`, `maximum` and
`step` (absent: any value in the bounds; present: the value is the minimum plus a whole number of
steps), and optionally `term`, the vocabulary term it controls (`emitter.power`; a maker's own
setting, such as `depthai.stereo_preset`, names none). A setting that is invalid at construction
(a value outside its values, off its step, an empty `what` or `source`) raises `ValueError`;
`validate_settings(settings, kinds)` also refuses a duplicate name and a `term` that is not in the
vocabulary of the driver's kinds or whose type a setting of that type cannot control. The `fake`
driver declares three (`fake.preset`, `fake.noise_mm`, which its depth frames reflect, and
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

**Post-processing filters are settings, off in a baseline session** (WORKSHOP-FROM-THE-VIEWERS R11:
they change exactly what the benches measure, fill rate and edges). The `realsense` driver runs
librealsense's own host filters on each depth frame in its read path, in the order threshold,
decimation, spatial, temporal, hole filling, and declares `realsense.decimation_magnitude` (a range,
1 is off, the maximum the filter's own), `realsense.spatial_filter`, `realsense.temporal_filter`
(bools), `realsense.hole_filling` (an enum: `off`, `from_left`, `farthest_around`,
`nearest_around`, the modes `rs_processing.hpp` numbers 0 to 2) and `realsense.threshold_filter`
with `realsense.threshold_min_m` and `realsense.threshold_max_m` (the filter's own ranges, in
metres); it declares `filters.spatial`, `filters.temporal`, `filters.hole_filling` and
`filters.decimation` as `host`. The `oak` driver writes the stereo node's own filters
(`StereoDepthConfig.postProcessing`, depthai 3.13.0) over the preset's values at each start and
declares `depthai.spatial_filter`, `depthai.temporal_filter`, `depthai.speckle_filter` (bools),
`depthai.decimation_factor` (1 is off) and `depthai.threshold_min_mm` and `depthai.threshold_max_mm`
(0 and 65535 are off), and `filters.spatial`, `filters.temporal` and `filters.decimation` as
`device`; a change **rebuilds a running pipeline**. The hole-filling filter is "RVC4 only" in the
SDK's own docstring and the OAK-D Lite is an RVC2, so the `oak` driver declares none; its brightness
and adaptive-median filters are not declared either. A decimation divides the depth image's size, so
`streams()` reports the divided size, `intrinsics` the divided lens, and `Device.apply` returns True
(the reader refreshes the modes, the calibration channel and the counters); a factor that does not
divide the depth mode is refused, nothing changed, and a frame of another size than declared is a
`DeviceError` naming both. **Unverified on a device:** that `rs.decimation_filter`,
`rs.spatial_filter`, `rs.temporal_filter`, `rs.hole_filling_filter` and `rs.threshold_filter` are the
binding's names and take `process`, set options by the names `rs_option.h` gives, and give the divided
size the declaration says (the binding was not installed here: names are checked against the C++
headers `rs_processing.hpp` and `rs_option.h` fetched on 2026-12-16); Intel's advice to run spatial
and temporal in the disparity domain (not done); that an RVC2 applies each depthai filter; the
decimation's output size on the OAK. Each is a `CHECK` in the driver.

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
`threshold`), the drivers' in-process shape. The reader publishes the stream as one channel and
records it, like any stream.

`/<name>/detections` is **`foxglove.ImageAnnotations`** (ADR-0042 decision 8), protobuf like the
other Foxglove channels (`stream.image_annotations`):

- a box is a `PointsAnnotation` of type `LINE_LOOP` with its four corners **in the image's pixels**
  (the colour image's: the corner at the top left), and its label a `TextAnnotation` at the box's
  top left with the text `"<class> <confidence> · <distance> m"`, for example `person 0.87 · 1.42 m`.
  The confidence has two places; the distance, in metres to two places, is there only where depth is
  aligned to the image and has a reading in the box, else the text ends after the confidence
  (never zero, never guessed). The i-th point annotation and the i-th text are one box.
- `ImageAnnotations` has no field for a confidence, a distance or an image, so the text carries the
  first two (the viewer's floor reads the confidence back from it and nothing else), and the
  annotation names no image: it is for the sensor's colour image.
- **The model is named by its sha256**, which is the rule that a box is never published without it
  (AGENTS.md rule 7): (a) the device declares `model.sha256` and `model.name` in its capabilities
  (the conformance kit refuses a detections stream whose device does not); (b) the channel's
  **metadata** carries `model.sha256` and `model.name`, in the Foxglove advertisement (foxglove-sdk
  0.33.0 supports channel metadata) and in the MCAP channel record; (c) a recording's header
  carries them (`outpost.recording`). The reader checks each `DetectionSet`
  (`device.check_detection_set`) and that it names the declared model before it is published or
  recorded; one that fails is dropped and the reason is kept in `streams.list`'s `refused` (the
  stream shows 0 frames). The checksum is the model's archive's, as the driver pins it (below).
  `DetectionSet.threshold` is the device's setting and is not in the message.
- One detections stream a sensor.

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

**The vocabulary file.** A driver declares only terms of the fixed vocabulary, and the vocabulary is
a data file, so a program in any language reads it and copies nothing by hand:

- `libs/sensor/src/outpost_sensor/vocabulary.json`, version `vocabulary_version: 1` (as `kinds.json`
  has `kinds_version`); raw: <https://raw.githubusercontent.com/chipi/outpost/main/libs/sensor/src/outpost_sensor/vocabulary.json>.
- `{vocabulary_version, types, common: [term], kinds: {kind: [term]}}`; a term is `{name, type,
  meaning}`, an `enum` also `values` (its allowed values) and a `number` also `unit`.
- Its shape is `vocabulary.schema.json` beside it (JSON Schema draft 2020-12); raw: <https://raw.githubusercontent.com/chipi/outpost/main/libs/sensor/src/outpost_sensor/vocabulary.schema.json>.
  `tests/test_vocabulary.py` checks the file against it with a small structural check of its own
  (no `jsonschema` package is a dependency); a program may validate with any 2020-12 validator.
- `outpost_sensor.vocabulary` only loads the file; a term is added in the file, reviewed like code,
  and a change that is not additive raises the version. The wheel carries both files, as it carries
  `kinds.json`. The seam's `vocabulary.terms` answers the same terms to a client that would rather ask.

The Workshop treats it like a reader. Its conformance kit is wire-level (a program that connects to
the two ports and checks them); it is to come (RFC-0046 BYO-5) and is not built. Until then the
in-process kit above checks only repository drivers.

## The navigator's face (seam 7)

**Written 2026-12-19 (VIEWER-PLATFORM-PLAN step 4, item 2). Built: the face, the mapping and the
contract check; not run on a device.** A reader started with
`--camera-socket PATH --camera-config FILE` (both or neither; a bad config is exit 2, one line on
stderr, before anything is bound) also serves the
navigator's camera socket (`runfile.cameracontract.CAMERA_CONTRACT`, the one the simulated face
answers: `outpost_runner.camera`): newline JSON-RPC 2.0 on a
Unix socket, removed on exit.

- `hello` answers `{name: "outpost-sensor", version: <the package's>, contract: 1}`; `camera.info`
  the config's `hfov_deg`, `range_m` and `period_s`; `camera.detect` `{wall_ns, detections}` from
  the latest `DetectionSet` of the `detections` stream.
- **The mapping** (`outpost_sensor.face.detections_for`): a box is dropped when its class is not in
  `kinds`, its `distance_m` is null, or it is beyond `range_m`. A pinhole camera: the bearing of an
  image column `u` (a fraction of the width from the left) is `atan((0.5 - u) * 2 * tan(hfov / 2))`,
  positive to the left; the elevation of a row `v` is `atan((0.5 - v) * 2 * tan(vfov / 2))`. With
  `d` the box's `distance_m`, its depth along the camera's axis (`Box`), and `b` its centre column's
  bearing, the position in the camera frame is `(d, d * tan b)`, then rotated by the mount's yaw and
  offset by its x and y into the robot's frame (x forward, y left); `range_m` is its length;
  `radius` is half the box's width at that depth, `d * |tan(left edge's bearing) - tan(right
  edge's bearing)| / 2`; `z0` and `z1` are `mount.z_m + d * tan(elevation)` of the box's bottom
  and top edges. A box is beyond the range when its depth is. Nothing is rounded; no lens
  distortion is modelled.
- **The model is named by its checksum**: each detection's `source` is `camera model
  sha256:<model_sha256>` (AGENTS.md rule 7); a set with no checksum gives no detections.
- **`wall_ns` is the host's `time.time_ns()` when the reader received the set** (the current choice,
  2026-12-19), not the image's capture time. The reader keeps no device-clock to wall-clock
  conversion (it publishes `device_ns` as it is), and the navigator does not read `wall_ns` (it
  stamps its own rows), as the simulated face answers the time of the call. A consumer that needs
  capture time needs the OAK's host-synced timestamp in the driver: not built.
- **A set older than `2 * period_s`** by the host's clock at receipt answers an empty list with that
  set's `wall_ns`: the current choice, so a camera that stopped does not keep reporting its last
  objects. Before any set has arrived the answer is an empty list with the time of the call.
- **The config** is a JSON file, every key required, no default anywhere in code, no key it does not
  read: `hfov_deg`, `vfov_deg` (degrees, above 0 and below 180), `range_m`, `period_s` (above 0),
  `mount {x_m, y_m, z_m, yaw_deg}` (the camera on the robot, yaw positive to the left) and `kinds
  {<model class>: <navigator kind>}`. **These are robot values: they belong to the robot's profile
  (AGENTS.md rule 1) and reach this reader through whoever launches it. This reader holds none.
  The file is generated from the robot's profile (`runfile.profile.load_profile(path, variant)`) by
  the launcher, never written by hand: a hand-written file that sets one is a bug.** The only
  hand-written one is the tests' fixture, whose numbers are test values, not a robot's. Whether
  `kinds` joins the profile too (a `camera.kinds` key) is the operator's decision, put to them with
  the launcher.

**Not built.**

- No launcher: whoever starts a reader for a robot with a camera (the robotics lab's host service)
  reads the values from the robot's profile and writes the config. No profile has a camera mount, a
  vertical field of view or a class-to-kind map today.
- The class-to-kind map is the operator's decision per robot.
- The face has been run only over the fake device, with test values
  (`tests/fixtures/face-config-test.json`), never over a real camera, and the simulated face has not
  been run through `check_face`.

## The standalone page: `outpost-sensor view`

```sh
outpost-sensor view --port 0 --ws ws://127.0.0.1:<ws-port> [--control 127.0.0.1:<control-port>] [--recordings http://127.0.0.1:<recordings-port>/]
```

Serves the viewer ([`libs/web/viewer/CONTRACT.md`](../web/viewer/CONTRACT.md)) as a bare page on
`127.0.0.1` and prints `viewer: http://127.0.0.1:<port>/`. `--port` is required (`0` for a free one)
and `--ws` is required: the reader's browser face, which the page's own script opens, so it must be
loopback too. The host (`127.0.0.1`, `localhost`) of `--ws` and `--control` is checked as the
reader's own faces are (`--recordings` likewise: http or https, loopback, a port), and anything else
is refused with exit code 2. It records nothing and forwards no stream and no recording.

The page is dressed as the Workshop's pages are (the shared `tokens.css`, `fonts.css` and `ui.css`,
a top bar with the theme switch, the shared theme key `rl.theme`) and every address in it is
relative to its own (`config.json`, `rpc`, `lib/...`), so the page also works
behind a proxy that serves it under a path prefix (`/prefix/` forwarded as `/`); the page test runs
it so.

| Path | Serves |
| --- | --- |
| `/` | `libs/web/viewer/standalone.html` |
| `/config.json` | `{ws, control, recordings}`: the reader's browser face, whether a control address was given, and the reader's recordings address (`--recordings`) or `null` |
| `/lib/...` | files of `libs/web`, an allowlist only: `tokens.css`, `ui.css`, `fonts/`, `viewer/`, `stage/`, `vendor/three.module.js`, `vendor/three.core.js`, `vendor/controls/`, `vendor/npm/`; of those only the files a page loads (`.js`, `.mjs`, `.css`, `.json`, `.woff2`, `.woff`, `.png`, `.svg`, `.jpg`, `.webp`, and a file named `+esm`, served as JavaScript): the READMEs and licence texts beside them are `404` |
| `POST /rpc` | only with `--control`: one JSON-RPC request object per POST, forwarded as one line to the control seam, its reply line returned |
| `/?recording=<name>` | replays a recording in the viewer's file source, **read from the reader's own recordings address** (`--recordings`) by the page; `view` serves and forwards no recording (`/recordings/...` is `404`). A request with no `id` to `/rpc` is `400` (a notification has no reply) |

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

## The phone wire and the `iphone` driver (RFC-0046 amendment of 2026-12-20)

The wire a phone sends its sensors over, version 1, is written in `apps/phone/WIRE.md`
(phone-neutral: iOS now, Android later). `outpost_sensor/phonewire.py` packs and unpacks a message
and validates a header per type, raising `ValueError` naming the field. `tests/phone_sim.py` is a
phone simulator: a WebSocket server speaking the wire with synthetic data, and
`tests/test_phone_sim.py` reads it through the codec over a real socket. The WebSocket library is
`websockets` 17.4 (BSD-3-Clause), pinned, added to this library only, approved by the operator on
2026-12-20; the reader's own faces still use the Foxglove SDK's server. **Built:** the document, the
codec, the simulator and its test (IP-1), and the `iphone` driver with the three channels (IP-2a,
below). **Not built:** the viewer's panels for the new channels (IP-2b) and the app (IP-3).

### The driver

`outpost-sensor serve|check --device iphone --serial HOST:PORT` reads a phone (or
`tests/phone_sim.py`) at an address: a WebSocket on the local network, plain `ws://`, opened with
`websockets`' sync client. **`list` shows no phone, and says so** (`iphone: lists no device: ...` on
stderr, exit 1): the driver does not look for phones on the network, which RFC-0046's amendment
leaves out (it would need a new dependency). A device's `serial` is its address. It is
`Driver.device_at(serial)` that makes the device from it, additive to driver api 1: a driver whose
`detect` cannot find a device can build the one a `--serial` names, and `registry.find` asks it when
`detect` has none with that serial.

- **The hello is the device's word.** Wire other than 1 is refused naming it (`wire: expected 1, got
  2`). Maker (`Apple` for `ios`), model, OS (the `firmware`, there being no other), the streams
  offered and their sizes and rates come from it; `identity.serial` is the address, the app having
  no serial. A stream the hello does not list is not offered. Every capability is `device` origin:
  `identity.*`, `firmware.version`, `depth.confidence`, `imu.rate_hz`, `odometry.source` (`visual`)
  and `odometry.rate_hz`; nothing else is declared (no `link.kind`, the vocabulary has no wireless
  value; no `time.domain`, the hello does not say). No settings, no dump.
- **Streams.** `color`, `depth`, `depth_confidence`, `imu` and `pose`, of kinds `image`,
  `depth_image`, `depth_confidence`, `imu` and `odometry`. `start(names)` sends `{"start": [...]}`
  for the new ones and `{"stop": [...]}` for those no longer named, and waits up to 5 s for the
  first colour and depth message, which carry the intrinsics; `read` hands out what the phone sent,
  with `device_ns` the header's `t_ns` and `sequence` its `seq`. A message of a stream not started
  is dropped, and so is what arrives before the first `seq` 0 of a stream started again (it is the
  run before's, the wire counts from 0 at a start).
- **Colour is the phone's JPEG, passed through.** `Frame.data` is the JPEG's bytes as a 1-D `uint8`
  array, `encoding` `jpeg` (a `StreamMode` encoding for `image` streams only); `/<name>/color`
  carries them as they came, with no re-encode (the quality above is for `rgb8` frames). Depth is
  `<u2` and confidence `u1`, each height x width.
- **Calibration.** `calibration()` is the wire version and the hello's streams (fixed at the hello);
  the lens is each image message's `fx fy cx cy`, kept as the stream's `intrinsics()`
  (`Device.intrinsics_on_start`: the reader asks again after each start, and `start` has seen them
  by then) and published on `/<name>/calibration` with no distortion model (the wire carries none).
- **A lost connection is a fault, not a crash.** `read` raises `DeviceError: the phone closed the
  connection: ...`; the reader's pump stops the streams and keeps the reason in `streams.list`'s
  `fault` and the stats' `fault`. The driver does not reconnect: a `start` on a closed connection
  says so, and the reader is started again (current choice). A phone's `{"error": ...}` text
  message, or a message that breaks the wire, is a `DeviceError` the same way.

### The phone's channels

`foxglove.RawImage` `mono8` for `/<name>/depth_confidence` and the two below are ADR-0042 decision 8
as amended on 2026-12-20 (the operator accepted them). The recorder writes all of them with the
other streams (a recording is decimated per stream, and `decimate_hz` 0 keeps every sample).

- **`/<name>/imu` is `outpost.Imu`** (`Imu.proto`, generated from `imuproto.py`'s table with
  `statsproto`'s functions, a test holding the two equal; a protobuf package is still not a
  dependency): `header` (`stamp` the device's clock as sec and nsec, `frame_id` `<name>_imu`),
  `orientation` (x y z w), `orientation_covariance`, `angular_velocity` (rad/s),
  `angular_velocity_covariance`, `linear_acceleration` (m/s^2) and `linear_acceleration_covariance`
  (each covariance 9 packed doubles), and `magnetic_field_ut` (microtesla, ROS keeps tesla in
  another message; the unit is in the name). **Absent values.** An orientation the device does not
  give is the zero quaternion with `orientation_covariance[0]` -1, ROS's convention. The phone gives
  no covariances, so they are all zeros ("unknown" in ROS), the orientation's too when it is given.
  A magnetic field the device does not give is off the wire (a message field has presence). Frame:
  the device's own (WIRE.md); the reader does not rotate it into REP-103.
- **`/<name>/pose` is `foxglove.PoseInFrame`** in `<name>_world`, the device's own world frame; the
  position is the transform's translation and the orientation its rotation as a quaternion
  (`stream.rotation_quaternion`). **PoseInFrame has no field for the tracking state, and a channel's
  metadata is fixed when the channel opens,** so the state cannot ride on each message. Current
  choice (the amendment says "in the channel's metadata", and that cannot hold a state that
  changes): the metadata says what the channel holds (`tracking.published` `normal`,
  `tracking.states`, `frame_id`), and **only a pose whose state is `normal` is published or
  recorded**. A `limited` or `not_available` pose is received, counted in the stream's stats, and
  withheld; the reason is `streams.list`'s `refused` for `pose` (`tracking is limited
  (excessive_motion): poses are published only while it is normal`) until a normal one arrives. Open
  for the operator: a state per message needs a field in a message of ours.
- **Not in the run format yet.** `libs/runfile`'s `sensors.STREAMS` does not name `imu`, `pose` or
  `depth_confidence`: a reader's recording holds them, a run the runner merges does not know them
  (the `outpost.Imu` schema is not mirrored in `runfile`, as `SensorStats` is, because nothing there
  reads it yet).
- **The kind table** (`kinds.json`): `imu` and `odometry` have their message and their conformance
  checks built, no viewer panel, so they are not `live`; the `depth_image` row names the confidence
  channel.
- **Not verified.** Everything here is against the simulator: the app does not exist, and no phone
  has been read. The wire's frames and units on iOS are WIRE.md's "not verified on a device",
  ARKit's real rates and sizes, the app's Wi-Fi throughput, and whether a real phone's JPEG, depth
  and confidence sizes agree with its hello.

# The sensor reader's contract

**Contract number: 1** (`hello` answers it). **Driver API: 1** (`DRIVER_API`). Status: built in V2
of the Workshop build plan; the two faces are read by V3's viewer and V4's Workshop. Not built here:
record and snapshot (V5a), TLS and a token (ADR-0042 decisions 4 and 5, open), a reader started by
the host service on a robot.

## The loopback rule and ports

Both faces bind `127.0.0.1` and refuse any other host with an error, in the reader's constructors and
on the command line. The remote entrance is designed later. There is no default port: a port is
required, `0` asks the system for a free one, and the chosen port is printed (`serve`) or read from
`Reader.ws_port` and `ControlServer.port`.

## The control seam

JSON-RPC 2.0 over TCP, one JSON object per line ([RFC-0033](../../docs/rfc/RFC-0033-seams-and-standards.md)
section 3.1). Errors follow section 3.2: `-32700` not JSON, `-32600` not a request (or params not an
object), `-32601` no such method, `-32603` the method raised; `-32602` (standard) a param missing or
of the wrong type; `-32000` a refusal the server means to make, its reason in `error.data.code`:

| `data.code` | When |
| --- | --- |
| `held` | `controller.acquire` while another connection holds the controller |
| `not_controller` | a controller method called without holding the controller |
| `device_error` | the device refused: no such stream, a region on a non-depth stream, the SDK failed |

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
| `streams.list` | none | `{offered: [{name, kind, width, height, fps, encoding}], active: [name]}` | no |
| `stats.region` | `{stream, x0, y0, x1, y1}` or `{clear: true}` | `{id}`: this connection's id in the stats channel | no |
| `controller.acquire` | none | `{controller: true}`; again by the holder is fine | n/a |
| `controller.release` | none | `{controller: false}` | n/a |
| `streams.start` | `{names: [..]}` | `{active}`: runs exactly these streams, counting from zero (only what is named runs) | yes |
| `streams.stop` | `{names?: [..]}` | `{active}`: stops these, or all when `names` is absent | yes |
| `settings.apply` | `{settings: {name: value}}` | `-32602` naming the setting (`error.data.setting`) and why when a name is not declared or a value is not one of its values, off its step or outside its bounds; otherwise applied to the device, and answers `{settings}`: the settings as the device has them now (the same list as `device.settings`) | yes |

`stats.region` is a view parameter of the connection (ADR-0042 decision 6), not a device setting. The
region is `[x0, x1) x [y0, y1)` in the depth image's pixels, clipped to the image; it is dropped when
the connection closes.

## The browser's face

The Foxglove WebSocket protocol, protobuf for the Foxglove schemas, on the `--ws-port`. Per sensor
`<name>` (from `--name`):

| Channel | Schema | Content |
| --- | --- | --- |
| `/<name>/<stream>` for each stream the device offers (`depth`, `color`) | `foxglove.RawImage` | `depth`: encoding `16UC1`, millimetres, 0 is no reading. `color`: `rgb8` (compression later). `timestamp` is the **device's clock**; the log time is the host's. `frame_id` is `<name>_<stream>` |
| `/<name>/calibration` | `foxglove.CameraCalibration` | the pinhole intrinsics of the first started depth stream, no distortion terms; published about every 0.5 s while any stream runs (a late subscriber gets one soon). Colour's intrinsics are in `calibration.read`, not on a channel yet |
| `/<name>/stats` | JSON, schema title `outpost.SensorStats` | below |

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
- `drops`: gaps in the device's own frame numbers since the stream started (a restart counts from zero).
- `fill` (depth only): share of nonzero pixels in the last frame. `regions`: one per connection that
  set one, `id` being the id its `stats.region` answered; `fill` is the valid share of the region,
  `mean_mm` and `std_mm` the mean and the population standard deviation (ddof 0) of the valid
  pixels. Everything is computed at the source; a page does not recompute it.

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
  other with a message), `kinds` (a non-empty subset of `depth_image`, `image`), `sdk` (the module its
  device imports, so `outpost-sensor drivers` can say "sdk missing"), `hardware` (False for a
  fake), `detect()` returning unopened `Device`s that each have a `serial`. The class module must not
  import the SDK; `detect()` does.
- `Device`: `open`, `close`, `identity`, `link`, `calibration` returning `(dict, sha256 of its canonical
  JSON)` (`canonical_hash`), `intrinsics(stream)` (or `None`), `streams` (the modes offered: name, kind,
  size, fps, encoding `16UC1` or `rgb8`), `start(names)` (runs exactly those), `stop`, and `read(timeout)`
  returning a `Frame(stream, sequence, device_ns, data, encoding)` or `None`. `sequence` is the device's
  own frame number (gaps are drops); `data` is height x width (`16UC1`, uint16) or
  height x width x 3 (`rgb8`, uint8).  `capabilities()` and `settings()`: below.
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
  `usb_pid`, when given, are four hex digits; a declared `identity.serial` is the device's.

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
driver's kinds. A term the device does not know is left out, never guessed: the oak and realsense
drivers leave out time and sync (not checked), and what they do not read from the device is the
static fact the RFC's table gives, marked in the code. Adding a term is a change to the kind in the
vocabulary, reviewed like code.

`touch` and `detections` have vocabularies here but are not in `device.KINDS` (what the reader can
publish) and not in the Workshop's `SENSOR_KINDS` copy: they become profile kinds at integration,
when `runfile` holds the kinds (RFC-0046 section 3.2).

**Settings.** `Device.settings()` returns `Setting`s (`outpost_sensor.device`): `name`, `type`
(`bool`, `enum` or `range`), the current `value`, `what` (one sentence), `source` (a URL to the
maker's document), for an enum its `values`, for a range its `unit`, `minimum`, `maximum` and
`step` (absent: any value in the bounds; present: the value is the minimum plus a whole number of
steps), and optionally `term`, the vocabulary term it controls (`emitter.power`; a maker's own
setting, such as `depthai.stereo_preset`, names none). A setting that is invalid at construction (a
value outside its values, off its step, an empty `what` or `source`) raises `ValueError`;
`validate_settings(settings, kinds)` also refuses a duplicate name and a `term` that is not in the
vocabulary of the driver's kinds or whose type a setting of that type cannot control. The
`fake` driver declares two (`fake.preset`, `fake.noise_mm`, which its depth frames reflect). The
`realsense` driver declares the projector's `realsense.emitter_enabled` and
`realsense.laser_power`, read from the device with its own bounds and set with `set_option`; the
`oak` driver declares none (depthai 3 sets the stereo options when the pipeline is built). Neither
has been run against a camera; the lines to check are marked `CHECK`. `Device.apply(values)` is what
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

| Path | Serves |
| --- | --- |
| `/` | `libs/web/viewer/standalone.html` |
| `/config.json` | `{ws, control}`: the reader's browser face, and whether a control address was given |
| `/lib/...` | files of `libs/web`, an allowlist only: `tokens.css`, `ui.css`, `fonts/`, `viewer/`, `stage/`, `vendor/three.module.js`, `vendor/three.core.js`, `vendor/controls/`, `vendor/npm/`. A file named `+esm` is served as JavaScript |
| `POST /rpc` | only with `--control`: one JSON-RPC request object per POST, forwarded as one line to the control seam, its reply line returned |

The proxy is the control seam's client, not the page's. It holds **one** TCP connection to the seam
for the life of `view`, so a `stats.region` a page sets lives as long as `view` does (the seam
drops it when its connection closes); two tabs share that one region. It passes the read methods
(`hello`, `devices.list`, `device.identity`, `device.capabilities`, `device.settings`,
`device.link`, `calibration.read`, `streams.list`) and `stats.region`; any other method (the
controller's and `settings.apply`) is answered `-32601` and never reaches the seam. A POST or GET
whose `Host` header is not `127.0.0.1:<port>` or `localhost:<port>` is refused `403` (DNS
rebinding). A seam that is down is answered `502` with a JSON-RPC error `-32000`. `view` runs from
a checkout (it finds `libs/web` from its own location) and refuses to start without the viewer's
files.

**The browser face's subprotocol.** The Foxglove SDK's server (foxglove-sdk 0.33.0) accepts only
`foxglove.sdk.v1`; a client that offers only `foxglove.websocket.v1` is refused with `400` ("Missing
expected sec-websocket-protocol header"). The viewer offers both, the SDK's first. Whether a given
Lichtblick or Foxglove version offers `foxglove.sdk.v1` was not checked against any of them.

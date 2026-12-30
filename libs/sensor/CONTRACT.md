# The sensor reader's contract

**Contract number: 1** (`hello` answers it). **Driver API: 1** (`DRIVER_API`). Status: built in V2
of the Workshop build plan; the two faces are read by V3's viewer and V4's Workshop. **V5a added, and
the contract number stays 1 because every change is additive:** the recorder (`record.*`, `snapshot`,
below), and `serve`'s `--recordings`, `--state` and `--min-free-gb`. **V7 added, also additive:** the
`detections` kind (a stream on one channel, `foxglove.ImageAnnotations`, the model named by its
checksum; "Detections" below), and
`refused` in `streams.list`. **2026-12-23 added, also additive:** the remote entrance, a token
and allowed hosts for a browser on another machine behind a TLS terminator ("The remote entrance"
below; `serve --allow-host` and `$OUTPOST_SENSOR_TOKEN`). Not built here: TLS (Caddy's, not run), a
reader started by the host service on a robot with the entrance, and a recording
as a run in the run store (V5b: built against the fake device only, "A recording as a run" below).
The navigator's face (seam 7) is built, with test values and the fake device only ("The navigator's
face (seam 7)" below; corrected 2026-12-23: this paragraph said it was not).

## The loopback rule and ports

Both faces bind `127.0.0.1` and refuse any other host with an error, in the reader's constructors and
on the command line. A browser on another machine reaches the two browser-facing ports only through
a TLS terminator on this machine and the remote entrance below; the reader itself stays on loopback.
There is no default port: a port is
required, `0` asks the system for a free one, and the chosen port is printed (`serve`) or read from
`Reader.ws_port` and `ControlServer.port`.

## The remote entrance (ADR-0042's amendment of 2026-12-23)

**Built 2026-12-23 against stand-ins; no TLS, no Caddy, no other machine.** The operator decided
that Caddy terminates TLS on the reader's machine, that there is one shared token in the reader's
environment, and that remote use is view only ([the
amendment](../../docs/adr/ADR-0042-one-sensor-viewer.md), [the
recipe](../../docs/recipes/reader-behind-caddy.md)). The reader's two **browser-facing** ports
(`--ws-port`, the Foxglove WebSocket, and `--recordings-port`) take part; the control seam does not:
it is loopback only and never behind Caddy.

- **Switched on** by `OUTPOST_SENSOR_TOKEN` in the environment (16 to 128 characters of `A-Z a-z 0-9
  . _ ~ -`; never an argument, never printed; a bad one is exit 2 naming the variable) and `serve
  --allow-host HOST` (repeatable: each public host name a browser uses, the reader's and the page's,
  with the port when it is not the scheme's default; loopback names are refused there because they
  are always allowed). **Hosts with no token: exit 2. A token with no host: the reader starts and
  refuses every remote request** (`bad_host`), because the variable may come from whatever started
  it. With neither, nothing changes. The Reader and `RecordingsServer` take
  `entrance=Entrance(token, hosts)`.
- **A request is local** when its `Host` is this reader's own loopback address (`127.0.0.1:PORT`,
  `localhost:PORT`) and it has none of `X-Forwarded-For`, `-Host`, `-Proto`, `-Port`, `Forwarded`,
  `Via`, `X-Real-IP`. A local request needs no token and is answered as before, except that an
  `Origin` it carries must be a loopback page's (403 `bad_origin`; a tool sends none and
  passes). The terminator's
  connection is from 127.0.0.1 too, so the address is not what decides.
- **A request that is not local** needs, in this order: its `Host` in `--allow-host` (403
  `bad_host`); its `Origin`, when it has one, a loopback page's or a host in `--allow-host` (403
  `bad_origin`: the cross-site check a browser's WebSocket needs); the token (401 `unauthorized`).
- **The token travels as the query parameter `token`**, on both ports, because a browser cannot set
  a WebSocket's headers and because the viewer, Lichtblick and Foxglove can be given a URL. The
  reader removes it before its own server sees the request. It is compared in constant time.
- **The WebSocket.** The Foxglove SDK's server has no hook for either check, so with an entrance it
  is on a loopback port of its own and `outpost_sensor.wsgate.WsGate` listens on `--ws-port`: it
  reads the opening request (at most 16 KiB, one 10 s deadline for the whole head; at most 32
  connections wait unjudged, the next is closed at once; a repeated header is a 400), asks the
  entrance, requires `Upgrade: websocket` and `Connection: upgrade` (426), allows nothing pipelined
  behind it (400), and either refuses (400, 401, 403, 405, 426, 431, 502 when the SDK server does
  not answer or does not answer 101; a JSON body) or, on the SDK server's real 101, passes the bytes
  both ways. A plain `GET` with `probe=token` in the query and no `Upgrade` is a page's question
  whether its token is the reader's (a browser cannot read the status of a refused WebSocket): it
  gets a 200 `{"token": "refused" | "accepted"}` with `Access-Control-Allow-Origin` for its own
  Origin, only when the Host and Origin pass (else the usual 403). `Reader.ws_port` is the gate's,
  which is what is printed.
- **The recordings server** (`recordings.py`) applies the same verdict to `GET`, and to a CORS
  preflight (`OPTIONS`) on the Host and Origin alone; it gives CORS to a remote page's own allowed
  origin, and to a refusal for the token alone (so a page can tell a wrong token from a lost
  network), never to a refused Host or Origin.
- **`serve` prints** `remote entrance: ... for hosts: ...` and never the token.

**Not built or not covered:** TLS (Caddy's); the host service starts a reader without the variable
or the flags, so a host-started reader has no entrance; no limit on wrong tokens (a 16-character
token is at least 95 bits when random, and nothing counts attempts); a client that sends the
loopback `Host` and no forwarding header is local, so something on the machine that forwards without
them is not told apart. **Tests:** `tests/test_entrance.py`, `tests/test_copies_agree.py` (the
Workshop's copy of the token rule).

## Started by a host service (VIEWER-PLATFORM-PLAN step 3)

**Written 2026-12-17 for step 3. Built: the reader's side, `--address-file` (7095b4e4). The host
service's side (step 3, the robotics lab's) is built (VIEWER-PLATFORM-PLAN step 3, 3c198be0), and
since 2026-12-22 (integration step d, defaults chosen by the agent, open for the operator to
change; ADR-0042's second amendment of that date) a `real` robot whose profile names a sensor page
with a `driver` gets the reader, with `--device` the page's driver, `--serial` the unit's and
`--gate` the robot's gate; the registration's temporary fake-reader switch is gone, and a reader
that fails to start no longer fails the robot (its row says so).** It
follows how the host service already starts `outpost-connect` (`outpost_host/mujoco.py`): the
service runs a program with every value on its command line, writes the pid file itself, judges
readiness by asking the program's own socket, and stops it by its pid file.

- **The command.**
  `<repo>/libs/sensor/.venv/bin/outpost-sensor serve --device D [--serial S] [--gate ADDRESS]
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
| `lease_held_by_other`, `lease_not_held`, `gate_unreachable` | a controller method on a reader started with `--gate` ("The lease rule on a robot" below): the gate's holder is not the Workshop's client, nobody holds it, or the gate cannot be asked |
| `device_error` | the device refused: no such stream, a region on a non-depth stream, the SDK failed |
| `no_such_folder` | `record.start`, `snapshot` or `record.list` with a `--recordings` folder that does not exist (never created) |
| `low_disk` | `record.start` or `snapshot` with less free space than the minimum |
| `already_recording`, `not_recording` | `record.start` while one runs; `record.stop` with none |
| `not_running` | `record.start` or `snapshot` naming a stream that is not running |
| `no_frame` | `snapshot` of a stream that has delivered no frame yet |
| `write_failed` | the recordings folder or the file cannot be written |
| `no_runs_folder` | `record.start` or `snapshot` with `run` on a reader with no runs folder (no `--installation`, and the machine's own names no `data`); the message says why |
| `run_exists` | `record.start` or `snapshot` with a `run` whose key already has a folder with a run or a writer: the Workshop mints the next key |
| `no_such_recording`, `recording_in_progress` | the recordings server (below) asked for a name that is not in the folder, or the file being written (HTTP `404`, `409`) |

One connection at a time holds the **controller**. It is released by `controller.release` or when its
connection closes. Reads and a connection's own stats region need no controller.

| Method | Params | Result | Controller |
| --- | --- | --- | --- |
| `hello` | none | `{protocol: "outpost-sensor", contract: 1, version}` | no |
| `devices.list` | none | `[{identity, link, name, ws_port, found_by?}]`: the device this reader owns; `found_by` (additive, only when the driver has something to say) is how the driver found it when that is not the device's own word: the `rplidar` driver says its port was named, or that a USB-id filter chose it as a candidate | no |
| `device.identity` | none | `{maker, model, serial, firmware, hardware_revision, sdk, usb_vid, usb_pid}`; the last two may be `null` | no |
| `device.capabilities` | none | `{term: value}`: what the device is and can do, in the fixed vocabulary (below) | no |
| `device.dump` | `{data?: true}` | `{available: false}`, or `{available: true, format, name, media_type, sha256, size}` and, with `data: true`, `data` (the bytes, base64): the maker's own dump of the settings in force ("The maker's own dump" below). A device that makes none, or whose dump fails (logged), is `{available: false}` | no |
| `device.origins` | none | `{term: origin}` for every term of `device.capabilities`: `"device"` (read from the device) or `{url, quote, locator?}` (the maker's document, quoted verbatim): "Capabilities and settings" below | no |
| `device.settings` | none | `[Setting]`: the settings the device offers, each describing itself (below) | no |
| `device.link` | none | `{kind, usb_speed, port_path, through_hub, address}`; each may be `null`. `kind` is the driver's word for what the link is: `usb` (speed, port path, hub), `usb-serial` (the port path only: a serial bridge says no speed), `network` (`address`, HOST:PORT). A page prints what is given and never assumes USB when `kind` is `null` | no |
| `calibration.read` | none | `{calibration, sha256}`: the device's calibration and the sha256 of its canonical JSON (sorted keys, compact); a device with an empty calibration (the phone, the C1) has `sha256` `""`, the reader not passing on the hash of `{}` as if it were a calibration's | no |
| `calibration.file` | none | `{name, media_type, sha256, size, data}`: the calibration as a file, its bytes (base64) that canonical JSON, `sha256` the hash of exactly those bytes (`calibration.read`'s): what the Workshop saves beside a new unit's record (RFC-0046 section 3.5). A file, not a stream | no |
| `streams.list` | none | `{offered: [{name, kind, width, height, fps, encoding, image}], available: {name: [mode]}, active: [name], refused: {name: reason}, fault: {reason, time_ns} or null, telemetry: object or null}`: `offered` is the mode each stream has now (the device's default until a start chooses another, then the chosen one) and `available` every mode the driver declares for it, the default first, each `{name, kind, width, height, fps, encoding, image}`; `fault` is set when the pump raised (the device failed to read, a face failed): the reader stops every stream, `active` is empty, and the fault stays until streams are started again (the Workshop shows it as "The reader stopped reading"); also in `record.status` and, while set, in the stats message; `image` is `null` except for a detections stream, where it names the image stream the boxes are in; `refused` holds a running stream whose messages the reader would not publish or record, with why (a detections stream that does not name its model by a sha256), until the streams are started again; `telemetry` is what the device says about itself that is not a stream (`Device.telemetry`): `null` for every driver but `iphone`, which gives `{"phone_status": {...}}`, its latest `status` message ("The phone's status" below), `null` until one arrives | no |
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
| `record.start` | `{streams: [..], max_s?, decimate_hz?, note?, run?}` | `record.status`'s answer, recording (below) | yes |
| `record.stop` | none | `record.status`'s answer, after the file is finished (the wait is bounded, 5 s: a stuck writer is logged and the answer says `recording: true` still, never a hung call) | yes |
| `snapshot` | `{streams: [..], run?}` | `{name, bytes, streams, folder}`: the current frame of each stream in a file of its own, or, with `run`, a run (below; then also `run` and `compaction`) | yes |
| `record.status` | none | `{recording, folder, folder_set, folder_exists, runs_folder, compacting, min_free_bytes, max_s, default_decimate_hz, last, fault, ...}`: what is recording now, and `last`, how the previous one ended | no |
| `record.list` | none | `{folder, recordings: [{name, bytes, kind, created, duration_s, streams, note, serial, settings_dump, reason}]}`, newest first; a file that is not a finished recording is `{name, bytes, error}`; the one being written is `{name, bytes, recording: true, created}` | no |

`stats.region` is a view parameter of the connection (ADR-0042 decision 6), not a device setting. The
region is `[x0, x1) x [y0, y1)` in the depth image's pixels, clipped to the image; it is dropped when
the connection closes.

## The lease rule on a robot

**The operator's rule, 2026-12-23** (ADR-0042's amendment of that date, which replaces the default
of 2026-12-22): **watching and recording need no lease; a setting does.** `serve --gate ADDRESS`,
`ADDRESS` being `HOST:PORT` (the LEGO gates' and the connector's) or a Unix socket's path (the
duck's gate), makes `settings.apply` ask the robot's gate before it acts
(`outpost_sensor.lease.SETTING_METHODS`). `controller.acquire`, `streams.start`, `record.start`,
`snapshot`, the two stops and `controller.release` ask the gate nothing (they still need the
reader's controller): a stream or a recording changes nothing the robot's navigator reads, and a
goal that takes the gate never traps one.
The reader opens a connection of its own, says `hello {client: "outpost-sensor"}`, asks `gate.who`
(a read: no lease is taken) and checks the protocol number with `robotgate.check_protocol`. The
call goes on only when the answer's `holder` is **`workshop`**, the Workshop's client name,
defined in `outpost_sensor.lease.WORKSHOP_CLIENT` and here, and nowhere else. Otherwise it is
refused, `-32000` with `data.code`:

| `data.code` | The gate said |
| --- | --- |
| `lease_held_by_other` | a holder that is not `workshop` (a goal, Mission Control, a takeover); the message names it |
| `lease_not_held` | nobody holds the robot: the Workshop's session has no lease |
| `gate_unreachable` | nothing: no answer within 3 s in all (one deadline for the whole question, not for each read), an answer that is not `gate.who`, or a newer protocol; an unreachable gate means refuse |

Each setting is checked, not only the first (a lease can end between two calls). Reads,
watching, recording and a connection's own stats region are never refused by the lease.
With no `--gate` the
reader behaves as before (the desk, a stand-in, a test). The host service passes `--gate` for a
real robot's reader (VIEWER-PLATFORM-PLAN step 7). The Workshop does not hold a gate's lease yet, so
a setting on a robot's reader is refused until it does; only `robots/bench-rig` names a sensor page
with a driver today (`ev3-us`, driver `lego`), so its simulated reader is the one the host starts
with `--gate`. A bad `--gate` is exit 2.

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
recorded, that region's `fill`, `mean_mm`, `std_mm` and nearest pixel), so a recording made with a
region set is enough. Reading the series out of a file needs a small script that is not written:
the project has the stats' encoder (`statsproto.py`) and no decoder, and no command that prints them.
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
| `/<name>/phone_status` (a device that offers `status`: the phone) | protobuf, `outpost.PhoneStatus` (`PhoneStatus.proto`, built from the table in `phonestatusproto.py`; its descriptor is the channel's schema) | the phone's own state, "The phone's status" below; not a stream, so not in `streams.list`'s `offered` |
| `/<name>/stats` | protobuf, `outpost.SensorStats` (`SensorStats.proto`, built from the table in `statsproto.py`; its descriptor is the channel's schema) | below |
| `/<name>/detections` (a device with a `detections` stream; its name is the stream's) | `foxglove.ImageAnnotations` | the boxes in the colour image's pixels, an outline and a label each; the model's sha256 is in the channel's metadata. "Detections" below |
| `/<name>/scan` (a `scan2d` stream) | `foxglove.LaserScan` | one message a revolution: 360 beams from `-pi`, REP-103 angles, REP-117 special values in the ranges, the range limits in the channel's metadata. "The RPLIDAR C1" below |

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
`streams` is a repeated message on the wire (each with its `name`) and a map below; `fill`, the
nearest pixel (below), and a region's `fill`, `mean_mm` and `std_mm`, are optional fields, off the
wire when null. It is published about every 0.5 s while any stream runs, shown here as the reader's
dict:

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
- `exposure_us` (optional; `StreamStats` field 9, added 2026-12-23, additive as the nearest fields
  are): the exposure time of the latest frame of a colour stream in microseconds, **where the
  driver reads it from the device**: the fake (a made-up value), the OAK
  (`ImgFrame.getExposureTime()`) and the D435f (the frame's `actual_exposure` metadata). Absent
  where the driver does not know it (the phone, and a frame that carries none): a page says "not
  given", never a zero. The OAK's and the D435f's reads are written from the SDKs' own
  documentation and **not run on a device**. It is the frame's, not the setting's: an
  auto-exposure camera changes it from frame to frame, so a page reads it with the rate.
- `min_mm`, `min_x`, `min_y` (optional; `StreamStats` fields 6, 7 and 8, `Region` fields 12, 13 and
  14, added 2026-12-22, additive: a reader that does not know them skips them and a recording made
  before them decodes without them): the nearest valid depth pixel, in millimetres and the pixel's
  column and row **in the image's own pixels** (a region's too, not relative to the region); the
  first in reading order (rows, then columns) on a tie; a depth stream's frame (the latest the
  reader holds) and a region's area. Absent when no pixel is valid (depth zero is no reading). Never
  present for a colour stream. Cost: it is taken where the region's mean is, in the stats message,
  about every 0.5 s, from the latest frame, and not for each frame: one `>0` pass, one `where` and
  one `argmin` over the frame (measured 0.1 ms on 640 x 400 and 0.34 ms on 1280 x 720, on the
  development machine), that is about 0.2 to 0.7 ms a second at 2 messages a second; a region adds
  the same over its own area. `fill`, which is per frame, is as it was.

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
  `unit.usb_vid`, `unit.usb_pid`; `link.kind`, `link.usb_speed`, `link.port_path`,
  `link.through_hub`, `link.address`;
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

### A recording as a run (RFC-0042's amendment of 2026-12-22, A1, A2, A5)

**`record.start {streams, max_s?, decimate_hz?, run}`** and **`snapshot {streams, run}`**. `run`
is the run record's header as the Workshop gives it, and the reader is that run's **one writer**:
`{key, robot, scene, kind, session}`, with `key` `stand/<bench>/<run>` (lower case letters,
digits, `-` and `_`, as `runfile.keys` has it), `robot` `{"name": "stand"}`, `kind` `"bench"`, a
non-empty `scene` (`unmapped`), and `session` the Workshop's part only: `role` (`explore` for
`record.start`, `snapshot` for `snapshot`; the other is refused), `bench` (text or null), `note`
(up to 500 characters), `units` (a list of `{label, sensor}`) and `preset` (null or `{name,
sha256}`). A missing Workshop key takes its default. The reader refuses, `-32602` saying which, a
header with any other top-level key than the above and `provenance` (the reader gives `uuid`,
`started_at_ns`, `writer` and `parts`), a `session` key that is the reader's own (below) or
unknown, a robot that is not
`stand`, a kind that is not `bench` (a session belongs to kind `bench` only), a key that is not
`robot/scene/run`, and a `note` param beside `run` (the note is `run.session.note`). The run
record is checked by `runfile.validate` before anything is opened, and a refusal leaves nothing on
disk. A key that exists answers `run_exists`.

`provenance` (optional, additive; RFC-0043 section 3.4, integration step e) is the unit's and its
page's: `{sensors: [{id, revision, blob}], units: [{label, sensor, serial, hardware_revision,
firmware, sha256}]}`, the shape the run format's contract gives (`runfile.validate.provenance_error`).
The Workshop gives it because it holds the units file and the catalogs and the reader holds neither;
the reader checks the shape, refuses a bad one `-32602` naming `run.provenance`, and writes it as
given. Without it the run has none.

The reader adds its measured part of `session`: `device` (the identity), `link`, `settings`,
`settings_dump` (`{sha256, format, name}` or null), `modes`, `capabilities`, `capability_origins`,
`calibration_sha256`, `model` (null unless a detections stream is recorded), `reader` (`version`,
`contract`, `host_os`) and `recording` (`decimate_hz`, `max_s`, `streams`): what the plain file
keeps as `outpost.recording` metadata, as values. Its `parts` is one `runfile.sensors.part_entry`
of the same header. The channels are the sensor channels of the run format
(`runfile.sensors.STREAMS`), the bytes the SDK's own `encode()` of the message the browser face
publishes; a stream the run format does not name is refused before the run exists. The maker's
settings dump is a file at `<run>/settings-dump/<name>` (the name's folders dropped), its sha256
in `session.settings_dump`.

**Where.** `<data>/runs/<key>/` of the installation: `serve --installation FILE`, or, with no
flag, this machine's own installation file (`runfile.installation.where`), found when a run is
asked for. A reader that has neither, as the host service's readers have none, records plain files
and answers `record.start` with a `run` by `no_runs_folder`. `record.status` says the folder as
`runs_folder`. The free-space minimum is checked against that disk, at the start and every second.

**The writer.** One thread owns the run's `runfile` Recorder, which is not thread-safe. A
message's time is its arrival time on the host, never before the last written (three threads take
the arrival time before it is queued): each clamp is counted in `end` as `reordered`. The device's
clock stays in the message. The caps are the plain recording's: `max_s` (300 s at most),
`decimate_hz`, the free-space minimum, the queue of 16 frames (`dropped_frames`). The thread has
its own timer, at most every `HEARTBEAT_S / 3`, and an `alive` record when nothing was written for
`HEARTBEAT_S`, so a reader with nothing arriving still grows the file: the Observatory in a
container cannot believe the reader's PID.

**Stop.** `end` has the `verdict` `ended` for every reason the reader ends cleanly, and `reason`,
`why`, `stopped_utc`, `duration_s`, `frames`, `dropped_frames`, `reordered` and, when set, `error`
and `compaction`. `record.stop` answers when `end` is on disk; `record.status` says `compacting:
true` while `run.live.mcap` becomes `run.mcap` (zstd chunks) on the writer's thread, and `last`
holds the result. The compaction holds the live file and its copy together, so it runs only when
the disk has at least the live file's size free; otherwise the run stays a closed `run.live.mcap`
with its `end` and no lock (the Observatory reads it as ended; `observatory compact` finishes it
later) and `end.compaction` and `last.compaction` say why. A write error leaves the run with no
`end` and no lock, for `observatory repair`. A closing reader waits at most 30 s for a compaction
already running.

**A snapshot** with `run` is a run of role `snapshot` (key `stand/<bench>/<unit>-<utc>-snap` by
the Workshop's choice): one record time, one message for each stream, the calibration and the
stats, `end`, compacted before the answer.

**Not run:** a real camera, a USB device or the X3: everything above ran against the fake device.
How long a compaction takes, how large a run is, and what zstd does on depth are not measured.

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
`pyproject.toml` (`fake`, `oak`, `realsense` and `rplidar` do). The registry loads an entry point only
if its distribution is `outpost-sensor` (`registry.OWN_DISTRIBUTIONS`); any other is listed as `refused`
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

**The `lego` driver (ADR-0042's amendment of 2026-12-23, second): the sensors of a LEGO robot,
through its gate.** One device, the robot's gate, at `--serial HOST:PORT` (or a Unix socket's path);
one stream per sensor in the gate's `robot.state` `sensors` (`{port: {kind, value, mode?, label?}}`,
the NXT gate's shape and the EV3 gate's): `range<port>` (an ultrasonic, cm), `proximity<port>` (an
infrared sensor: kind `range`, a level 0 to 100), `colour<port>` and `touch<port>`. The kinds
`range`, `colour` and `touch` are published as `outpost.Reading` (`readingproto.py`: kind, mode,
`valid`, named values with a unit and a text), one `ReadingSample` each, `width` and `height` 0. The
driver asks the gate for `hello` and `robot.state` only, polls at 20 Hz (`POLL_HZ`, the connector's)
and stamps a sample with its receipt: the stream's rate is **as delivered through the gate**. A gate
bound beyond loopback asks for the host service's token in `hello` (ADR-0040 decision 11): the driver
sends `$OUTPOST_HOST_TOKEN` when it is set, as `libs/legoconnect`'s `GateLink` does (the reader
inherits the host service's environment), and never prints it; without it such a gate answers
`robot.state` `unauthorized` and the open says so. One call has one deadline (3 s for the write and
every read of the reply together), so a gate that answers a byte at a time cannot hold it open. The
streams are fixed at `open`. `Device.autostart` (additive, default False) is True for it: the reader
runs every stream at once, since reading a gate needs no controller and the lease rule would refuse
a start where nobody holds the robot. Its serial is the gate's address; the sensors have none.
`telemetry` gives `{gate, ports: {port: {kind, stream}}, left_out}`. Tests:
`tests/test_lego_driver.py`, `tests/test_readingproto.py`, the kit in `TestConforms`. **Not run
against a brick.**

Drivers in this repository: `fake` (passes the kit in `tests/test_conformance.py`), `lego` (above),
`oak` (depthai 3.13.0), `realsense` (pyrealsense2 2.59.2), `iphone` (the phone wire, below; its kit
run is against the phone simulator in `tests/test_iphone_driver.py`) and `rplidar` (pyserial 3.5;
"The RPLIDAR C1" above). **`oak` and `realsense` have not been run against a camera, `iphone` not
against a phone and `rplidar` not against a C1**; `rplidar` passes the kit against a fake on a
pseudo-terminal, the others are not covered by the kit in CI.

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

## The simulated camera (`simcamera`, built 2026-12-30)

A simulated robot's camera as one stream, `color`, read from the image face's socket
(`camera.image`, RFC-0053 4.3), so a page shows it as it shows a real camera. The host service
starts it for a simulated robot whose depth camera is rendered.

- **A picture only while somebody watches.** A render holds the gate, so `read` asks for one only
  while `Device.watched(stream)` says a browser is subscribed or a recording runs, and at most
  twice a second. The reader sets `watched`; any other driver may ignore it.
- **Its row is view only**: it keeps `ws`, by which a navigator that connected would be counted
  (ADR-0022), and names no `control` and no `recordings` address. The referee records
  for a goal through the control address a row names, and that would render for the whole drive.
- It reads the picture and its intrinsics alone. No pose, no truth, nothing sent back (ADR-0022).
- **What watching costs a drive:** nothing measurable (2026-12-30, four drives watched and four not):
  position corrections 1.12 and 1.11 a second, tick gaps 119.5 and 118.8 ms, view age 247 and
  216 ms (95th percentiles). It asks with `max_age_ms`, so it is given the render the navigator's
  view just made: 170 of 171 asks. Without that, corrections fell to 78 %. While no navigator asks
  for views, the watcher's pictures are renders of its own. A watched run needs no mark.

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
- **A box's own position is not published (2026-12-26, RFC-0055 W1b).** The `oak` driver reads
  `spatialCoordinates.z` only, as the box's `distance_m`, and drops x and y. A full position per box
  comes later, on a sibling channel (`foxglove.SceneUpdate`, one entity per box, the label and the
  confidence in metadata), not in this label text, and only after a check on a real OAK of depthai's
  frame and the sign of its y axis (the lab's camera frame has y down). Until then Find in 3D
  compares the model's point with the camera's distance along the axis only.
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
- **The reader publishes the boxes best first, whatever order the device sends; drivers send them
  best first** (2026-12-22). The first box of a message is the best one, so a page that shows "the
  best box" shows the first and chooses nothing (ADR-0005). The reader sorts each set by confidence,
  highest first, before it publishes and records it, and the sort is stable: ties keep the device's
  order. A set is never refused for its order. A recording holds the boxes best first, not in the
  device's order: a recorded order is not the device's (the sort is stable, so ties keep the
  device's order). The `fake` and the `oak` driver sort what they send (the `oak` after its
  threshold, not relying on the detector's own order); the conformance kit reports a device that
  does not as a finding (`stream <name>: boxes not best first`, a fact), not a failure.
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

**The network's input picture, `model_input`** (the operator's answer 10 of 2026-12-23; opt-in, off
until a client switches it on): a device that runs a model offers one more stream, an `image` named
`model_input`, at the model's input size (`model.input_px`: the fake's is three quarters of its
colour image, the OAK's the pinned model's 512 x 384), `rgb8`, published on its own channel
`/<name>/model_input` as a `foxglove.CompressedImage` like the colour image. It is the picture the
network was run on, as the driver sees it: the fake's is its colour image taken to the model's size,
the OAK's is the `passthrough` output of the `SpatialDetectionNetwork` (depthai 3.13.0's own
docstring: "Passthrough message on which the inference was performed"), turned from BGR to RGB.
Asking for it builds the network node, so a session with it runs the network even if `detections`
is off. The existing streams, `depth`, `color` and `detections`, are as they were, with no change
of mode, size or message; a client that does not name `model_input` is not changed by it being
offered. **Not run on a device:** the OAK's `passthrough`, its frame's size and colour order are
marked `CHECK` in the driver and tested only against a stub of the SDK.

## The RPLIDAR C1 (`scan2d`, the `rplidar` driver)

**Built 2026-12-20, not run on a C1 (there is none here).** The driver
(`drivers/rplidar_device.py`, declared by `drivers/rplidar.py`), the `scan2d` kind in
`device.KINDS`, the channel `/<name>/scan`, its recording, the conformance checks, and the
viewer's scan panel (`libs/web/viewer/CONTRACT.md`, "The scan panel"). Every test runs against a
fake C1 on a pseudo-terminal (`tests/fake_c1.py`), which is only as right as the reading of
Slamtec's source that wrote both it and the driver. The Workshop's side is built (`apps/workshop/CONTRACT.md`,
"The RPLIDAR C1 at the desk"). **Not built:** a first run on a real
C1 (the Mac, then the X3, the operator's), the lidar in MuJoCo (the robotics lab's
`libs/sensorsim`), and any use of the scan by a navigator.

### Where each protocol constant comes from

Slamtec's "RPLIDAR Interface Protocol" PDF for the C1
(`download-en.slamtec.com/api/download/rplidar-c1-protocol/1`), its datasheet and its user manual
all answered **403 Forbidden** to every request made for this driver, so none was read. The
constants are Slamtec's own published source, read verbatim on 2026-12-20: `SDK` is
`github.com/Slamtec/rplidar_sdk` at `99478e5fb90de3b4a6db0080acacd373f8b36869` and `ROS` is
`github.com/Slamtec/rplidar_ros`, branch `ros2`. The module's header comments quote the line
beside each constant; this table is the same list.

| What | Value | Slamtec's line |
| --- | --- | --- |
| Baud rate | 460800, 8N1, no flow control | ROS `launch/rplidar_c1_launch.py`: `serial_baudrate = LaunchConfiguration('serial_baudrate', default='460800')`; SDK `sl_lidar_driver.cpp` `_getNativeBaudRate`: `case 4: //C series` `return 460800;`; SDK `net_serial.cpp`: `options.c_cflag &= ~PARENB; //no checkbit`, `&= ~CSTOPB; //1bit stop bit`, `\|= CS8;` |
| Command | `A5` then the command byte; a command with no payload is these two bytes | SDK `sl_lidar_protocol.h`: `#define SL_LIDAR_CMD_SYNC_BYTE 0xA5`; `sl_lidarprotocol_codec.cpp` `estimateLength`: `size_t actualSize = 2; //1-byte's sync byte, 1-byte's cmd byte`, the size and checksum bytes only `if (message->cmd & RPLIDAR_CMDFLAG_HAS_PAYLOAD)` |
| Stop, scan, info, health | `25`, `20`, `50`, `52` | SDK `sl_lidar_cmd.h`: `SL_LIDAR_CMD_STOP 0x25`, `SL_LIDAR_CMD_SCAN 0x20`, `SL_LIDAR_CMD_GET_DEVICE_INFO 0x50`, `SL_LIDAR_CMD_GET_DEVICE_HEALTH 0x52` |
| Response descriptor | 7 bytes: `A5 5A`, a little-endian u32 of the size (30 bits) and the send mode (2 bits), the type | SDK `sl_lidar_protocol.h`: `SL_LIDAR_ANS_SYNC_BYTE1 0xA5`, `SL_LIDAR_ANS_SYNC_BYTE2 0x5A`, `SL_LIDAR_ANS_HEADER_SIZE_MASK 0x3FFFFFFF`, `SL_LIDAR_ANS_HEADER_SUBTYPE_SHIFT (30)`, `SL_LIDAR_ANS_PKTFLAG_LOOP 0x1`, and `sl_lidar_ans_header_t` (`sl_u8 syncByte1; sl_u8 syncByte2; sl_u32 size_q30_subtype; sl_u8 type;`, packed) |
| Answer types | info `04`, health `06`, scan nodes `81` | SDK `sl_lidar_cmd.h`: `SL_LIDAR_ANS_TYPE_DEVINFO 0x4`, `SL_LIDAR_ANS_TYPE_DEVHEALTH 0x6`, `SL_LIDAR_ANS_TYPE_MEASUREMENT 0x81` |
| Device info | 20 bytes: model u8, firmware u16, hardware u8, serial 16 bytes; firmware printed `major.minor` as `>>8` and `&0xFF` (`%d.%02d`) | SDK `sl_lidar_response_device_info_t`; `app/ultra_simple/main.cpp`: `devinfo.firmware_version>>8`, `devinfo.firmware_version & 0xFF`, serial as `%02X` for each of 16 bytes |
| Device health | 3 bytes: status u8 (0 ok, 1 warning, 2 error), error code u16 | SDK `sl_lidar_response_device_health_t`, `SL_LIDAR_STATUS_OK 0x0`, `SL_LIDAR_STATUS_WARNING 0x1`, `SL_LIDAR_STATUS_ERROR 0x2` |
| Scan node | 5 bytes: quality and sync, angle and check bit, distance | SDK `sl_lidar_response_measurement_node_t` (`sl_u8 sync_quality; // syncbit:1;syncbit_inverse:1;quality:6;`, `sl_u16 angle_q6_checkbit; // check_bit:1;angle_q6:15;`, `sl_u16 distance_q2;`); `handler_normalnode.cpp`: byte 0 passes if `(tmp ^ current_data) & 0x1` with `tmp = current_data >> 1`, byte 1 if `current_data & RPLIDAR_RESP_MEASUREMENT_CHECKBIT`; `SL_LIDAR_RESP_MEASUREMENT_QUALITY_SHIFT 2`; `SL_LIDAR_RESP_MEASUREMENT_SYNCBIT (0x1<<0)` |
| Angle, distance | angle = `angle_q6 / 64` degrees; distance = `distance_q2 / 4` mm; 0 is no distance | SDK `sl_lidar_driver.cpp`: `(node.angle_q6_checkbit >> SL_LIDAR_RESP_MEASUREMENT_ANGLE_SHIFT) / 64.f`; ROS `rplidar_node.cpp`: `float read_value = (float)nodes[i].dist_mm_q2 / 4.0f / 1000;` and `if (read_value == 0.0)` then `std::numeric_limits<float>::infinity()` |
| Timeout, settle | 2 s for an answer; 100 ms after a stop | SDK `sl_lidar_driver.h`: `DEFAULT_TIMEOUT = 2000`; `sl_lidar_driver.cpp` `stop()`: `_sendCommandWithoutResponse(SL_LIDAR_CMD_STOP); ... delay(100);` |
| Motor | DTR low is the motor on, for a device with no motor command | SDK `setMotorSpeed`, case `MotorCtrlSupportNone`: `if (!speed) { serialChanel->setDTR(true); } else { serialChanel->setDTR(false); }` |
| USB bridge | vendor `10C4`, product `EA60` | ROS `scripts/rplidar.rules`: `KERNEL=="ttyUSB*", ATTRS{idVendor}=="10c4", ATTRS{idProduct}=="ea60", MODE:="0777", SYMLINK+="rplidar"` |
| Standard mode | the C1 has a mode named `Standard` | ROS `launch/rplidar_c1_launch.py`: `scan_mode = LaunchConfiguration('scan_mode', default='Standard')` |
| Default rate | 10 revolutions a second | ROS `rplidar_node.cpp`: `this->declare_parameter<float>("scan_frequency",10);` and `//default frequent is 10 hz (by motor pwm value)` |

**What those lines do not settle, and the driver therefore does not claim.** (1) That the C1's
`Standard` scan mode answers the plain `scan` command (`20`) with type `81` nodes: the SDK sends
`20` and unpacks `81` for a mode whose answer type is `81`, and the C1's answer type for
`Standard` is read from the device by a configuration command (`84`) that this driver does not
send. If a C1 answers another type, `start` refuses with the descriptor it got (`scan: the
response descriptor says type 0x82 ...`), and the driver needs the capsule formats. (2) Which
model byte is the C1: the SDK names a major id (the high nibble) of 4 "C series" and no line read
gives the C1's byte, so `identity.model` is `RPLIDAR model 0x..` as the device says it, and the
sensor page has no `match`. (3) That the DTR line does anything on a C1 (its motor may run
whenever it is powered). (4) The reset command (`40`, in the SDK's `sl_lidar_cmd.h`): no time to
wait after it is given in the lines read, so `open` sends a stop and reads `info` and `health`,
and no reset. (5) The sample rate: 5000 a second is on the C1's page
(`sensors/lidar/sensor.json`); the 10 revolutions a second is Slamtec's ROS driver's default, not
a datasheet figure.

### The angles, the range limits and the frame

**Direction and zero.** The device's angle goes clockwise, and the driver turns it once into a
REP-103 bearing (x forward, y left, counterclockwise positive): **bearing = pi minus the device's
angle**, the mapping in Slamtec's own ROS driver (`rplidar_node.cpp` `publish_scan`:
`scan_msg->angle_min = M_PI - angle_min;`, `scan_msg->angle_max = M_PI - angle_max;`, with the
data reversed to match). So a node at the device's 90 degrees is at +y, the sensor's left, and the
device's zero is behind x. **Unverified:** Slamtec's datasheet figure for the C1 (its front, its
coordinate system) was not read (403), so this is Slamtec's driver's frame, not a statement of
where the C1's cable or marking is; the first real run places an object at a known side and
settles it. The vocabulary's `scan.direction` and `scan.zero_angle` are not declared: nothing
quotable gives them.

**Range limits.** The reader cannot read the sensor page, so the driver declares
`scan.range_min_m` `[0.05]` and `scan.range_max_m` `[12]` as `MakerFact`s with the page's own
quotes (`a low blind range of only 0.05 meters`, <https://www.slamtec.com/en/C1>; and, for the 12
m, the spec table's distance range, `White：0.05~12m (70% Reflectivity); Black：0.05~6m (10%
Reflectivity)`, <https://www.slamtec.com/en/c1/spec>: the 12 m is for a white target), and
`tests/test_rplidar_driver.py` checks them against `sensors/lidar/sensor.json`, so a change to the
page that is not made in the driver fails. They are in the capabilities with their origins, in a
recording's header, and in the `/<name>/scan` channel's metadata (`scan.range_min_m`,
`scan.range_max_m`, as text), because `foxglove.LaserScan` has no field for them. A scan with no
such metadata is still drawn.

**REP-117 special values** in the published ranges, made in the driver from those limits: a
distance of **0** (no distance: Slamtec's ROS driver sends it as `+inf`; REP-117 calls a reading
with no value invalid, so it is `NaN` here, the coordinator's rule) is `NaN`; a distance above the
maximum is `+inf`; a distance above 0 and under the minimum is `-inf`; the limits themselves are
readings. The intensity is the node's six-bit quality as it came (0 to 63; Slamtec's ROS driver
publishes the same number).

**The grid.** One frame is one revolution: a revolution ends when the next sync node arrives (the
first node of a scan, and every node before the first sync, are dropped). It is binned onto **360
beams, 1 degree each**, beam `i` at bearing `-pi + i * 2 pi / 360` (`start_angle` `-pi`,
`end_angle` `-pi + 359 * 2 pi / 360`); a node goes to the beam it is nearest, of several the one
nearest the beam's bearing wins (a `NaN` only when it is alone), a beam with no node is `NaN` with
intensity 0. About 500 nodes a revolution fill 360 beams. The frame is a float32 array of 2 rows
(ranges in metres, intensities) by 360, `StreamMode("scan", "scan2d", 360, 2, 10,
"foxglove.LaserScan")`: `width` is the beams, `height` the rows, `fps` the nominal 10.

### The rplidar driver

- **`list`** finds the serial ports with the bridge's ids above (`serial.tools.list_ports`; macOS
  `/dev/cu.*`, Linux `/dev/ttyUSB*`). That is Slamtec's udev rule for its RPLIDAR adapter, **not**
  a statement about the C1's own bridge, so a port with those ids is a candidate: what answers
  `get info` is the identity. A C1 whose bridge has other ids is not listed; name it with
  `--serial`.
- **`--serial PATH`** (`serve`, `check`) is a port path beginning `/dev/`. `detect()` lists only
  the candidates, so a C1 whose bridge has other ids, or any port the listing does not hold, is
  named by its path through `Driver.device_at` (the one way a driver names a device by its
  address; `registry.find` asks it when `detect` has none with that serial, and a serial that is
  not a path is refused with `address_help`). Before the device is open its `serial` is the path;
  after `open` it is the device's own serial number (the 16 bytes of `get info`, in hex), the same
  as `identity().serial`. `outpost-sensor list` opens each candidate.
- **`open`** opens the port at 460800 8N1, sends stop, waits 100 ms, clears the input, reads
  `info` and `health` (each descriptor checked for its sync bytes, type, size and send mode; a bad
  one is a `DeviceError` and the port is released), refuses a health status of error with its code
  (a warning is logged and goes on). **`start`** clears the input, sets DTR low (a port that has
  no modem lines, a pseudo-terminal, is not an error), sends `scan` and checks the descriptor
  (type `81`, 5 bytes, a continuous answer). **`stop`** sends stop, waits 100 ms and clears the
  input. **`close`** stops and releases the port; a port that is gone is logged, not raised.
- **Nodes** are read as a byte stream: a node whose first byte has its sync bit equal to its
  inverse, or whose second byte has the check bit clear, or whose angle is a turn or more, is not
  a node, and one byte is skipped (`device.skipped` counts them). There is no checksum on a scan
  node.
- **No settings.** The protocol read documents none that this driver applies; `settings()` is
  empty. The capabilities are the identity, `link.port_path`, `firmware.version` and
  `scan.intensity` (from the device), and `scan.range_min_m`, `scan.range_max_m`, `scan.method`
  (`time_of_flight`, the page's `fusion-type DTOF (Direct Time of Flight) laser scanner`) and
  `scan.modes` (`["Standard"]`, the ROS launch line above) from the documents. `calibration()` is
  `{}`: the protocol read has none, and the calibration hash in a header is the hash of `{}`.
- **Time.** The C1 sends no timestamps. A revolution's `device_ns` is the host's `time.time_ns()`
  when its last node was parsed (the current choice), so it carries the reader's latency and, if
  the reader lags, several revolutions parsed together share nearly one time.
- **A lost lidar** is a `DeviceError` from `read`, which the reader turns into its fault
  (`streams.list`, the stats' `fault`): a port that is gone (`the serial port /dev/... was lost
  while scanning: SerialException: ...`), or a scan that has sent nothing for 2 s (`the lidar on
  /dev/... sent nothing for 2 s while scanning`, Slamtec's response timeout, the current choice).

### The current choices

Not made by any document, so the simplest, and changeable without a decision: the 360-beam,
1-degree grid; the nearest-to-the-beam rule; the nominal 10 revolutions a second in the mode; the
host's clock for `device_ns`; `NaN` for a beam no node reached; DTR low for the motor; no reset; a
2 s silence is a fault; intensity as the raw quality; the sensor's `serial` changing from the path
to the device's number at `open`; the bridge's ids as the candidate filter; `NOMINAL_HZ` and
`BEAMS` in `rplidar_device.py`.

### Tests, and what they do not cover

`tests/test_rplidar_driver.py` (no hardware): the pieces (descriptor, node, the angle
mapping with the 90 degrees on +y, REP-117, the binning), the device against `tests/fake_c1.py`,
what is refused (a bad descriptor, a scan answered with another type, a health error, a port that
does not open, no answer), a lost port and a silent scan, the kit (`DriverConformance`) and
`outpost-sensor check --device rplidar --serial PTY` printing `CHECK rplidar: N passed, 0 failed`,
and a reader publishing and recording the channel. The viewer's page test
(`tests/test_viewer_scan_page.py`) uses a stub that publishes `LaserScan`.

**Not covered.** A real C1: its answer type for `Standard`, its model byte and USB ids, whether
the DTR line or the stop-then-scan sequence works, its timing (the 100 ms and the 2 s are the
SDK's, not measured), the device's zero and direction, the node rate and revolution time, a node's
quality and a distance of 0 on real surfaces, and the 460800 baud on a pyserial port of macOS
(pyserial 3.5 was run on Linux and a pseudo-terminal only). The `list` of a port that really has
the bridge's ids. Windows. A C1 unplugged mid-scan on a real USB bridge (a pseudo-terminal's
hang-up is what the lost-port test uses). Two lidars at once. The express and dense scan modes.
The Workshop's unit page for a scan stream.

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
below). **Built (IP-2b):** the viewer's IMU and pose panels. **Not built:** a viewer panel for
`depth_confidence` and the app (IP-3).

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
- **Calibration.** `calibration()` is empty, as the RPLIDAR's is (changed 2026-12-20 for the
  Workshop: it was the wire version and the hello's streams, which is not a calibration of the
  phone and made the Workshop save a file of it as the unit's factory calibration): a phone has none
  to read. The lens is each image message's `fx fy cx cy`, kept as the stream's `intrinsics()`
  (`Device.intrinsics_on_start`: the reader asks again after each start, and `start` has seen them
  by then) and published on `/<name>/calibration` with no distortion model (the wire carries none).
  The device's `found_by` says it was named by its address, not found: `devices.list` passes it on.
- **A lost connection is a fault, not a crash.** `read` raises `DeviceError: the phone closed the
  connection: ...`; the reader's pump stops the streams and keeps the reason in `streams.list`'s
  `fault` and the stats' `fault`. The driver does not reconnect: a `start` on a closed connection
  says so, and the reader is started again (current choice). A phone's `{"error": ...}` text
  message, or a message that breaks the wire, is a `DeviceError` the same way.

### The phone's status

RFC-0047 step P-0 (2026-12-20), and ADR-0042's second amendment of that day (the fourth channel,
accepted by the operator so the telemetry is recorded for the onboard-computer evaluation, RFC-0047
section 9). The wire's `status` type (`apps/phone/WIRE.md`: thermal state, battery, charging, the
app's CPU %, per-stream rate and drops, the pose's tracking state and reason) is the phone's state,
not a sensor: it is **not a `StreamMode`** and has **no new kind** in `kinds.json` (it is device
telemetry, so the table and its copies are unchanged), and it is a channel.

- The driver reads `status` from the hello's `streams` when the phone lists it, asks for it with
  the first stream a start names and stops it with the last (`stop`, or a start of fewer streams
  that leaves none). A phone that does not list it is not asked, and has no channel.
  `status` is not in `streams.list`'s `offered`, `active` or `available`, and not in the stats
  message: **the operator has no switch for it, it follows the streams.**
- **`/<name>/phone_status` is `outpost.PhoneStatus`** (`PhoneStatus.proto`, generated from
  `phonestatusproto.py`'s table with `statsproto`'s functions, a test holding the two equal; a bool
  is a varint there): `header` (`stamp` the message's `t_ns`, the phone's clock, as sec and nsec,
  `frame_id` `<name>_phone`), `thermal` (`nominal`, `fair`, `serious` or `critical`), `battery`
  (0 to 1) and `charging`, both `optional`, `cpu_pct`, `streams` (a repeated `StreamStatus` of
  `name`, `rate_hz`, `drops`: the wire's object as a list, as the stats' streams are), `tracking`
  and `reason` (`optional`). **Absent values** are off the wire (a message field has presence): a
  phone that says `null` for the battery, the charging state or the reason leaves the field off,
  which a zero would not (an empty battery and a phone not charging are readings).
- The channel is advertised from the reader's start when the device offers `status`, and a message
  goes out on it, and into a recording that is running, each time the driver has taken one off the
  wire (about 1 Hz, while any stream runs, none otherwise). It is never decimated and never
  withheld: the pose's `limited` state is in it (`tracking`, `reason`) although `/<name>/pose`
  withholds the pose. A snapshot holds none (it is the current frame of the named streams). A
  recording that starts between two statuses has none until the next, up to a second.
  `Device.offers_status` and `Device.status_messages()` are the seam: a driver whose device sends
  its own state sets the first and returns the messages it has taken since the last call.
- `streams.list`'s `telemetry` is as before, `{"phone_status": <the header without type and seq>}`,
  the latest message; it is `null` before the first message and after the streams stop.
- **Not covered:** the status's own clock against the reader's (WIRE.md: `t_ns` is not comparable,
  RFC-0047 E3's offset method is open); a snapshot's status; a phone on a real network; the numbers
  of a real phone (the simulator's are constants).

### The phone's channels

`foxglove.RawImage` `mono8` for `/<name>/depth_confidence` and the two below are ADR-0042 decision 8
as amended on 2026-12-20 (the operator accepted them; the fourth channel, `/<name>/phone_status`,
is "The phone's status" above). The recorder writes all of them with the other streams (a
recording is decimated per stream, and `decimate_hz` 0 keeps every sample).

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
- **Not in the run format yet.** `libs/runfile`'s `sensors.STREAMS` does not name `imu`, `pose`,
  `depth_confidence` or `phone_status`: a reader's recording holds them, a run the runner merges
  does not know them (the `outpost.Imu` and `outpost.PhoneStatus` schemas are not mirrored in
  `runfile`, as `SensorStats` is, because nothing there reads them yet).
- **The kind table** (`kinds.json`): `imu` and `odometry` have their message, their conformance
  checks and (IP-2b) their viewer panel built, so they are `live`; the `depth_image` row names the confidence
  channel.
- **Not verified.** Everything here is against the simulator: the app does not exist, and no phone
  has been read. The wire's frames and units on iOS are WIRE.md's "not verified on a device",
  ARKit's real rates and sizes, the app's Wi-Fi throughput, and whether a real phone's JPEG, depth
  and confidence sizes agree with its hello.

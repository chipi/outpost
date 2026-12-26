# The sensor viewer's contract

Status: built (V3 of [WORKSHOP-BUILD-PLAN](../../../docs/wip/WORKSHOP-BUILD-PLAN.md), step 5a of
[VIEWER-PLATFORM-PLAN](../../../docs/wip/VIEWER-PLATFORM-PLAN.md)); the live source, in V5a the
file source (a recording the reader wrote) and the run source (a run read through the Observatory's
seek API: built against a stand-in, because the API is step 5b's and not built yet).
[ADR-0042](../../../docs/adr/ADR-0042-one-sensor-viewer.md) decision 10. ES modules, no build step,
beside `libs/web/stage`. It imports nothing outside `libs/web` (`make test-web` checks it,
`tests/test_viewer_imports.py`).

## The page's side

```js
// mount(element, { source, controls?, views?, overlays?, transport?, chrome?, depthScale?, depthError?, scanView? }): `views` and `overlays` are opt-in and off by default, `transport: false` and `chrome: false` are opt-in too, see "The viewer's extras"; `depthScale` and `depthError` are opt-in and off by default, see "The depth scale" and "The depth error"; `scanView` is opt-in and off by default, see "The scan view"; `setRuler` is opt-in, see "The ruler"; `detectionHistory`, `modelPicture` and `pixelFootprint` are opt-in and off by default, see "The detection history, the model picture and the pixel footprint"
import { mount, live, recorded, run } from './lib/viewer/viewer.js';   // the path is the page's own: relative, never from the origin's root
const viewer = mount(element, { source: live('ws://127.0.0.1:PORT'), controls: { url: 'rpc' } });
const remote = mount(element, { source: live('wss://reader.example.net/', { token }) });   // the remote entrance: a token, no controls (view only)
viewer.destroy();
const replay = mount(element, { source: recorded('http://127.0.0.1:8789/cam-20261216T101500Z.mcap') });   // the reader's own recordings address
const seen = mount(element, { source: run('../api/v1', 'duck/office/20261217-101500', 1500) });   // the Observatory's API, relative to the page; a run key; the playhead in ms
```

- **`source`** (required): `live(url, opts?)`, a Foxglove WebSocket URL; `opts` is `{token}` (or the
  token as a string, the first form, kept), and a token is sent as the `token` query parameter. **The
  token is opt-in, 2026-12-23 ([ADR-0042](../../../docs/adr/ADR-0042-one-sensor-viewer.md)'s
  amendment of that date): with none, the source and the request are exactly what they were.** It is
  for a reader behind a TLS terminator, which refuses a request that is not local without it
  (`libs/sensor/CONTRACT.md`, "The remote entrance"); the page keeps it where it chooses, and the
  Workshop's keeps it in `sessionStorage` only. `recorded(url, opts?)` (V5a) takes the same `{token}`
  and adds it to the recording's address, which the reader's recordings server asks for in the
  same way; the file source below, or
  `run(api, key, playhead?)`, the run source below. The plan's name for the last,
  `recorded(api, runKey, playhead)`, is taken by the built `recorded(url)`, so the run source has
  its own name; `key` is the string `robot/scene/run` and `run` refuses any other at once, before a
  page is built around it.
- **`controls`** (optional, live only; a recorded source has no device to ask): `{url}`, the
  same-origin address of a JSON-RPC proxy to the reader's control seam (`outpost-sensor view`
  serves it at `rpc`, relative to the page). Without it the viewer is **view only**:
  no header from the device, no region, nothing sent anywhere. With it the viewer calls the read
  methods (`device.identity`, `device.link`, `calibration.read`) and `stats.region`; it never takes
  the controller and never starts a stream or applies a setting.
- **What the page may read back (V6)**, from the object `mount` returns: `stats` (the latest
  `outpost.SensorStats` message), `region` (this connection's own region as the reader measured it:
  `{id, stream, x0, y0, x1, y1, pixels, valid, fill, mean_mm, std_mm, min_mm, min_x, min_y}`, or
  `null`), and
  `onStats(fn)`, which calls `fn(message)` after each stats message is drawn and returns a function
  that stops it. The numbers are the reader's; the page does not compute them.
- **`hold()` and `release()` (V6)**: `hold()` copies the depth frame on show and draws the copy in
  a second stage beside the live canvas (labelled Held and Live), with the live colour range and
  theme; it answers `{topic, width, height}`, or `null` when no depth frame has arrived. Holding
  again replaces the held frame. The held frame is **one upload** when held and one more when the
  range or the theme changes (`counters.heldUploads`), never one per live frame; the live frame's
  rules are unchanged (`counters.depthUploads`). `held` is the same description or `null`. Nothing
  is written anywhere: the copy lives in the page.
- **The page's import map** must map three and the vendored decoder:

  ```json
  {"imports": {"three": "./lib/vendor/three.module.js", "three/addons/": "./lib/vendor/", "/npm/": "./lib/vendor/npm/"}}
  ```

  The values are relative to the page (an import map value must begin with `/`, `./` or `../`: a
  bare `lib/...` is refused) so the page can sit under a path prefix; the standalone page and the
  Workshop's unit page have a `<base href>` that leads to the root the `lib/` folder is served from.
  The key `/npm/` stays root-absolute: it is the prefix jsDelivr's bundles import each other by
  ([`libs/web/vendor/npm/README.md`](../vendor/npm/README.md)). The page also loads `tokens.css`
  (both themes, from `data-theme` or the system) and the viewer loads its own `viewer.css`. The
  server must serve a file named `+esm` as JavaScript.

- **Returns** `{counters, debug, stats, player, destroy()}` and the extras' `view`, `setView`, `wipe`,
  `setWipe`, `overlays`, `setOverlay` (below); `player` is the recorded or run source's
  playhead (below) and `null` for a live one. `counters` (`received`, `replaced`, `drawn`,
  `images`, `depthUploads`, `colorUploads`, `cloudGeometries`, `cloudUpdates`, `decodeErrors`,
  `reconnects`) is what the page tests read; `debug` holds the cloud's geometry and renderer for
  them.

## What it draws, and from what

Panels are made from what the source advertises, never from a maker's or a model's name (RFC-0046
section 3.4a). A channel's schema (the `FileDescriptorSet` in its advertisement, decoded with
protobufjs reflection, so no Foxglove message has a decoder written by hand) and an image's
`encoding` decide the panel. A panel is made when its channel's first message arrives, but the
layout is the same every time: depth panels, then colour panels, then the point cloud, then scan
panels, then IMU panels, then pose panels, then the phone's status card, panels of one kind in
the order they came (`test_viewer_page.py` starts the colour stream before the depth to check it).

| Channel | Panel |
| --- | --- |
| `foxglove.RawImage`, `16UC1` | **Depth**: millimetres to the sequential colour ramp (`--ramp-seq-*`) with a near and a far range control; 0 is no reading and is drawn black; the pixel under the pointer is read out |
| `foxglove.CompressedImage` (`jpeg`) | **Colour**: the browser decodes it (`createImageBitmap` on a `Blob` of the bytes) and the page draws it with one `drawImage`; the panel is the image's size. A `RawImage` of another encoding than `16UC1` is listed under "not drawn" |
| `foxglove.CameraCalibration` | not a panel: the channel has a message for each image stream, kept by `frame_id`; the pinhole intrinsics (`K`, scaled to the image's size) of the one whose `frame_id` is the depth panel's image's make the **point cloud**. Distortion is not applied. A message is never replaced by another of the same channel (the file source's seek takes the latest four) |
| JSON, schema `outpost.SensorStats` | **Stats**: per stream rate, frames, drops, fill; a region's validity, mean depth and spread |
| `foxglove.ImageAnnotations` (V7) | not a panel: the **detections overlay** on the sensor's colour panel (below) |
| `foxglove.LaserScan` | **Scan**: the points around the sensor, top down, with a ring scale in metres and a view-range control (below) |
| `outpost.Reading` (protobuf) | **Reading**: a LEGO sensor's kind, mode and named values with units, as sent (ADR-0042's amendment of 2026-12-23); rank 6, before the phone's status. The viewer keeps the last 1200 of each stream: `onReading(fn)` calls `fn(topic, reading)`, `readings(topic)` returns them, each `{t, kind, mode, valid, values: {name: {value, unit, text}}}`, `t` the driver's receipt in seconds |
| `outpost.Imu` (protobuf) | **IMU**: turn rate and acceleration as rolling plots, the current values, the magnetic field and the orientation when given (below) |
| `foxglove.PoseInFrame` | **Pose**: a top-down trail of the position in the device's own world frame, the heading, the tracking metadata (below) |
| `outpost.PhoneStatus` (protobuf) | **Phone**: a card of readouts, no plot: the thermal state, battery, charging, the app's CPU, each stream's rate and drops, the pose's tracking (below) |
| anything else (`CompressedVideo`, `PointCloud` ...) | listed under "not drawn", with the reason; not built yet |

The **header** is drawn only with `controls`: identity (maker, model, serial, firmware, the SDK's
version), the link as the device reports it and the first 12 characters of the calibration's
sha256, the whole hash in its tooltip. The link is printed from `device.link`'s `kind`, never
defaulted to USB: `usb` is "link USB" with the speed and the port path (and ", through a hub"),
`usb-serial` is "link USB serial" with the port path, `network` is "link network" with the
address; a device that names no kind is "link not stated", with whatever fields it did give. A
device whose calibration is empty (an empty hash from the reader) says **"no calibration"** in
place of the hash; a recording's header reads the same fields from `link.kind`, `link.address`
and `calibration.sha256`. Beside it, the link state: connecting, live, or lost with the
retry delay (the connection is retried with a growing delay, 250 ms to 4 s, and subscribes again).

A **region** (with `controls` only): dragged on the depth image, or typed into four number fields
and a "Set region" button (the keyboard's way), sent as `stats.region` for the depth stream (the
channel's last topic segment, the reader's `/<name>/<stream>`). Its numbers come back in the stats
channel, matched by the `id` the call answered; the page computes nothing. "Clear region" sends
`{clear: true}`.

## Detections (V7)

**Shown only when the source advertises a detections channel** (a channel whose schema is
`foxglove.ImageAnnotations`, ADR-0042 decision 8; a recording's channels are its file's): the colour
panel of that sensor then gets one **overlay canvas** over its image and a **confidence floor**
control ("Show confidence from", a range 0 to 1 in steps of 0.05, default 0) with a one-line
summary. A source with no such channel has neither, and `libs/sensor`'s page test checks it. Nothing
here is named for a maker or a model; the summary shows what the channel's **metadata** says: the
model's name and the first 12 characters of its `model.sha256` (the whole one in the summary's
tooltip), or that the source does not name the model. The device's threshold is not in the message:
it is the device's setting, shown on the Workshop's unit page.

- The overlay is a `<canvas>` at the display's size (not the image's, so the labels are crisp),
  `pointer-events: none`, in the colour panel's stage. The boxes are the annotations' points, in the
  image's pixels, scaled to the canvas, drawn as one outline each and one label each: the
  annotation's text, which the reader writes as `person 0.87 · 1.42 m` (class, confidence, and the
  distance in metres when there is one). The annotation names no image, so the overlay is on the
  sensor's colour panel. There is no DOM node for a box.
- **The floor reads the confidence from the label's text** (`^<label> <0..1 number>( · <n> m)?$`) and
  nothing else, because `ImageAnnotations` has no field for it. A label that does not read that
  way is drawn whatever the floor is.
- **One draw per detections message**: the canvas is cleared and drawn once, from the latest
  message (latest wins, as for images), and once more when the floor moves (from the message the
  page has). `counters.detections` counts messages handled, `counters.overlayDraws` draws and
  `counters.overlayBoxes` boxes drawn; `debug.overlay` is `{total, shown, min, sha256, labels}`
  of the last draw. Without a floor change `overlayDraws` equals `detections`. The page test
  checks it with counts of `strokeRect` and `fillText` (one of each per box shown) and of the
  colour panel's DOM nodes (the same before and after), and that no `fillRect` is called.
- **The floor is a view parameter**: it only hides boxes in this page. It sends nothing to the
  reader, takes no controller and does not change the device's threshold, which is the reader's
  typed setting (`detections.threshold`) and is set from the Workshop's unit page.
- A detections message that arrives before the first colour image is drawn when that image
  arrives. A recording's opening shows the boxes of its first frames, and a seek the latest ones.

## The scan panel

A channel whose schema is `foxglove.LaserScan` (ADR-0042 decision 8: `/<sensor>/scan`; the RPLIDAR
C1's, libs/sensor/CONTRACT.md "The RPLIDAR C1") gets a **Scan** panel, rank 3 in the layout
(`RANK`: depth 0, colour 1, point cloud 2, scan 3), made when the channel's first message arrives.
Nothing in it is named for a maker.

- **The frame.** The message's angles are REP-103's: counterclockwise about z, 0 along +x. The
  panel is top down with **x forward up the page and y to the left**: a beam of bearing `a` and
  range `r` is at `(c - r sin a * k, c - r cos a * k)` on a 640 x 640 canvas whose centre `c` is
  the sensor, drawn as a triangle pointing at x. The beams are equally spaced from `start_angle`
  to `end_angle` (the message has no angle step), the i-th at `start_angle + i * (end_angle -
  start_angle) / (n - 1)`.
- **The special values** are REP-117's, counted in the readout and not drawn: `+inf` beyond the
  maximum, `-inf` nearer than the minimum, `NaN` invalid. A finite range beyond the view is
  counted as "past the view". The message has no range limits (Foxglove's has no `range_min` or
  `range_max`): they are the **channel's metadata**, `scan.range_min_m` and `scan.range_max_m` as
  text, which the reader writes from the device's declaration (a recording keeps them in the
  channel). They set the top of the view-range control (the maximum, rounded up; 20 m when the
  channel gives none) and are named in the readout. A channel with no metadata is drawn all the
  same.
- **The ring scale.** Rings are drawn every 0.1, 0.2, 0.5, 1, 2, 5, 10, 20 or 50 m, the largest of
  those that leaves at least three rings in the view, each labelled in metres, with the sensor's x
  and y axes. **View range** is a range control (0.5 m to the maximum, in steps of 0.5 m). The
  first scan with a finite reading sets it to the next half metre out from its farthest reading;
  from then on it is the page's own and no scan moves it. It is a view parameter: it sends nothing
  to the reader.
- **The draw rules** are the live ones: one canvas; the rings and axes are **one stroke**, the
  points **one path of `rect`s and one fill**, the sensor one more fill, for each scan drawn;
  never a `fillRect`, a `strokeRect` or a DOM node per point or ring. Latest wins as for images. A
  theme switch draws the last scan again with the other theme's tokens. `counters.scans` counts
  scan messages handled and `counters.scanDraws` draws; `debug.scan` is `{topic, beams, drawn,
  outside, beyond, near, invalid, view, rings, min, max, start, end}` of the last draw.
  `libs/sensor/tests/test_viewer_scan_page.py` checks each of these in headless Chromium against a
  stub that publishes `LaserScan` (`serve_scan_stub.py`), counting the canvas calls and reading
  pixels: a block on +y is drawn left of the centre and nothing is drawn on the right where the
  reading is `+inf`.
- **A run** reads the scan through the seek API as any drawn stream (`foxglove.LaserScan` is in
  the schemas asked for); `test_viewer_page.py`'s every-stream check has a scan message and finds
  its canvas.

## The IMU panel

A channel whose schema is `outpost.Imu` (ADR-0042 decision 8, amended 2026-12-20: `/<sensor>/imu`,
`libs/sensor/src/outpost_sensor/Imu.proto`; RFC-0046 step IP-2b) gets an **IMU** panel, rank 4
(`RANK`: depth 0, colour 1, point cloud 2, scan 3, imu 4, pose 5), made when the channel's first
message arrives. The message is decoded in the page as `outpost.SensorStats` is: the channel's
schema, protobufjs reflection (`proto.js`), as a plain object with int64 as numbers and a zero as a
zero (`defaults`); no library and no hand-written decoder.

- **Two plots**, each **160 CSS pixels high** and as wide as the panel (the canvas is sized to its
  displayed width times the device pixel ratio, so nothing is scaled and the text stays the page's
  own size; a resize draws it again): **turn rate** (rad/s) and **acceleration** (m/s^2), three
  axes each (x, y, z in the ramp's categorical tokens `--ramp-cat-1` to `-3`, the legend x, y, z in
  those colours in the top right corner, the scale labels and the legend at the viewer's normal
  text size), the last **5 seconds of the device's own clock** (the header's stamp) with the
  newest sample at the right edge. The vertical scale is symmetric about zero, the largest value
  in the window rounded up to 1, 2 or 5 times a power of ten, never below 0.1 rad/s or 1 m/s^2 (current
  choice: so a still phone's noise shows and gravity does not crush the plot of the others), and
  its two ends are labelled with the unit. A stamp that goes back (a seek) starts the plot again.
- **Below the plots**, one line each, with units: turn rate (rad/s), acceleration (m/s^2), the
  **magnetic field** in microtesla, or "not given" when the message has none (the field is off the
  wire then), the **orientation** as roll, pitch and yaw in degrees (ROS's convention, REP-103,
  the device's own frame; the reader does not rotate it), or **"not given"** when
  `orientation_covariance[0]` is -1 (ROS's convention; the quaternion is then ignored), and the
  frame id with the samples in the window.
- **The draw rules**: two canvases, nothing else is drawn; for each IMU message drawn, each plot is
  one stroke for the grid and **one path and one stroke for each of its three series**, never a
  `fillRect` or a DOM node per sample. Latest wins as for images (a message the page is too slow
  for is not drawn: the plot has fewer points, the time axis is the stamps'). A theme switch draws
  the last message again. `counters.imus` counts messages handled and `counters.imuDraws` draws;
  `debug.imu` is `{topic, plot, samples, turn, accel, mag, orientation, scales, frame, window_s}`
  of the last draw (`plot` is `{w, h, top}`: the canvas pixels and the legend's headroom).

## The pose panel

A channel whose schema is `foxglove.PoseInFrame` (`/<sensor>/pose`, the `odometry` kind) gets a
**Pose** panel, rank 5, **made when the channel is advertised** (the one panel that is: a pose
channel may publish nothing for a long time, and the panel must say so). Nothing in it is named for
a maker.

- **The floor plan.** The device's world frame is its own (ARKit's is y up, `apps/phone/WIRE.md`),
  so the top-down view is the **x and z axes** (current choice: the operator's brief said "x, y";
  with y up that would be a side view): x to the right, z down the page, so a camera that looked
  along -z at the session's start looks up the page. A square 640 x 640 canvas fitted to the trail
  and the session's origin (a cross), with a grid of 0.1 to 50 m labelled in metres on its edges,
  the **trail** (the last 2000 positions: one path, one stroke), the **current position** (a dot)
  and the **heading** (an arrow): the camera's viewing direction (its -z axis) on that plane, in
  degrees from -z, clockwise seen from above. The readout gives the position (x, y, z, metres,
  as the message has it), the heading, the frame id and the number of positions. A stamp that goes
  back (a seek) starts the trail again.
- **The tracking state.** `PoseInFrame` has no field for it, and a channel's metadata is fixed
  when it opens, so it cannot say each pose's state. The operator decided on 2026-12-20 (ADR-0042
  amendment): only a pose whose tracking is `normal` is published. The panel shows the channel's
  metadata: `tracking.states` (which states exist) and `tracking.published` (the only one a
  message is published in), and "a pose in any other state is counted and withheld". When no pose
  has arrived, or none for 2 seconds while a live source or a playing recording is running (a
  paused recording has nothing arriving, which is not a loss), the status line says
  **"no pose: tracking not normal or no data"** (coloured as a warning; the last trail stays, since
  it is the last one) and says "pose: tracking normal" otherwise. The page cannot tell a lost track
  from a silent device, so the text says both. The status is polled twice a second.
- **The draw rules**: one canvas; for each pose drawn, one stroke for the grid, one for the trail,
  one for the origin and one for the heading, one fill for the position; no DOM node per position.
  A theme switch draws the last message again. `counters.poses` and `counters.poseDraws`;
  `debug.pose` is `{topic, points, position, heading, frame, half, center, grid, stale, origin, at,
  from, tracking}` of the last draw.

`libs/sensor/tests/test_viewer_imu_pose_page.py` checks both in headless Chromium against a stub
that publishes the reader's own `ImuChannel` and `PoseChannel` (`serve_imu_pose_stub.py`): a turn
rate of (0.5, -0.25, 1.0) rad/s is read from the pixels at the heights it belongs, the values and
units, the orientation and the field given and "not given", the trail moving and the heading
along the direction of travel, "no pose" for a channel that never publishes and one that stops,
both themes, the layout's order, and the draw rules counted. A **run** reads them through the seek
API as any drawn stream (`outpost.Imu` and `foxglove.PoseInFrame` are in the schemas asked for),
and the file source decodes them with the same code; the run format does not name the streams yet
(`runfile.sensors.STREAMS`), so a run holds none today.

## The phone's status card

A channel whose schema is `outpost.PhoneStatus` (`/<sensor>/phone_status`, the fourth channel of
ADR-0042's second amendment of 2026-12-20; the reader's, `libs/sensor/CONTRACT.md` "The phone's
status") gets a **Phone** card, rank 6, after the pose, **made when its first message arrives**. It
is a card of text rows and no plot, the message about once a second:

- `thermal state: <nominal|fair|serious|critical>`; the row's `data-level` is `warn` for `serious`
  and `critical` (the phone is slowing itself down, which the evaluation is after), coloured as
  the pose's stale status is, and `ok` otherwise.
- `battery: <n> %` (the fraction as a whole percentage) and `charging: <yes|no>`; a phone that did
  not give either leaves it off the wire, and the row says **"not given"**, never 0 % or "no" (the
  decoder is the stats' one: no defaults, so an absent field stays absent).
- `app CPU: <n> % of one core` (the app's process, summed over cores, so 200 is two cores busy; it
  says nothing of the GPU or the Neural Engine).
- `streams the phone sends:` and a row for each stream, `<name>: <rate> Hz, <n> dropped`, in the
  order the message has them; a row is made when a status first names its stream and removed when
  a status no longer does.
- `tracking: <state>`, and the reason in parentheses when there is one: the pose's state as the
  phone says it, also while `/<sensor>/pose` withholds the pose; and `frame <frame_id>`.
- **The draw rules**: no canvas; the rows are made once and each message sets their text, so the
  card has the same DOM nodes after any number of messages (a stream's row apart). `counters.phoneStatuses`;
  `debug.phone` is `{topic, thermal, battery, charging, cpu, streams, tracking, reason, frame, time}`
  of the last message, `null` fields where the phone gave none.

`test_viewer_imu_pose_page.py` checks it against the stub's `PhoneStatusChannel` (the `phone` and
`phonebare` flags): the values and units, a phone that gives no battery and no charging state, a
`serious` thermal state marked, a `limited` pose's reason, the rank after the pose, and the DOM
nodes not growing. A **run** reads it through the seek API as any drawn stream (`outpost.PhoneStatus`
is in the schemas asked for), but the run format does not name the stream, so a run holds none.
The Workshop's unit page shows it through the viewer and adds nothing.

## The viewer's extras: `views` and `overlays` (built 2026-12-22)

Two **opt-in options of `mount`, both off unless a page passes them**, for the Workshop's UXS-003
rebuild (the operator, 2026-12-22; the robotics lab agreed on the condition that the Observatory and
Mission Control see no change). A page that passes neither gets the viewer as it was: no tool bar, no
`data-view` on the viewer, every panel shown, no extra draw and no extra observer
(`test_viewer_extras_page.py` checks it, and the Observatory's `test_sensors_pages.py` runs the
default through its own call, `mount(host, {source: run(...)})`).

```js
mount(el, { source, controls, views: true, overlays: true });
mount(el, { source, views: { initial: 'depth' }, overlays: { grid: true, labels: false } });
```

- **`views`** (`true` or `{initial}`): a tool bar with **Colour, Depth, Point cloud, Wipe, Side by
  side**. One of the three image panels shows at a time: the others get `display: none` (a CSS rule
  on `data-view`), so nothing is built or drawn for the switch. Panels of other kinds (scan, IMU,
  pose, phone) and the stats stay. A button is disabled until its panel exists (Wipe and Side by side
  need both a depth and a colour panel; the colour is the depth's sensor's, else the first). Without
  `initial` the view is the first of colour, depth, point cloud that exists; a view the user chose
  stays, and falls back to that order while its panels are missing.
  - **Wipe** and **Side by side** move the two **existing** stages (the colour stage with its
    boxes, the depth canvas with its region box) into one panel at the top. They are the same
    canvases the frames are drawn on, so there is no extra upload, no extra decode, no `fillRect` and
    no new canvas: the switch is layout. Leaving puts each stage back where it was. The colour and
    depth panels stay below with their controls (range, region, confidence floor).
  - **Wipe**: depth lies over colour at the colour's size, cut by `clip-path` at a **divider** that
    is a slider (`role="slider"`, 0 to 100 %, drag it, or ArrowLeft/Right by 5, Home and End);
    colour is on its left, depth on its right; the pointer reaches the depth canvas where it shows,
    so a region is still dragged there. It is a view only: **depth is stretched to the colour's
    frame and the two are not registered** (different sensors, no extrinsics here), so it shows what
    the two pictures look like, not which depth pixel belongs to which colour pixel. The boxes
    belong to the colour image: the depth side covers them.
  - **Side by side**: two columns at one size (the colour image's aspect ratio for both).
  - A stage whose size changes (a view, a resize of the page) draws the boxes and the grid again at
    the new size, from the latest detections message the page has: `overlayDraws` can then be
    larger than `detections`. With `views` or `overlays` off this observer does not exist.
  - **A held depth frame** (`hold()`) stays in the depth panel's own pair, which Wipe and Side by
    side leave behind.
- **`overlays`** (`true` or `{boxes, labels, grid, region, nearest}` for the initial state;
  defaults boxes on,
  labels on, grid off, region on, nearest off): an **Overlays** button with a popover of five checkboxes
  (Escape and a click outside close it). **Each toggles drawing only; nothing is sent to the
  reader.** Boxes: the outline of each box of the detections message (the floor still decides which
  are drawn). Labels: each box's label and its background. Grid: a third-and-third grid, one canvas
  (`vw-gridov`) on the colour stage, one path and one stroke. Region: hides the region's box on the
  depth image; the region is still set at the reader and its stats row stays. Nearest: see "The
  readouts" below.
- **`chrome`** (`true` by default; `false` is the opt-in, for a page that draws its own title,
  identity line and numbers; built 2026-12-22 for the Workshop's unit page). It needs the tool bar
  (`views` or `overlays`) to hold what it moves, so with neither it changes nothing. With
  `chrome: false`:
  - **No device header**: the identity line and the link pill are not drawn, and `device.identity`,
    `device.link` and `calibration.read` are not asked.
  - **No panel titles** (the sections keep their `aria-label`).
  - **The Stats panel is hidden** (`hidden`, still in the box): the readouts are in it for a page to
    place, and so is the region's stats row.
  - **The controls that stood under the frames go into the tool bar**: the depth range (Near, Far)
    and the region form (four corners, Set region, Clear region) into a **Depth controls** popover
    (`vw-fold-btn`, shown once a depth panel exists); the detections' confidence floor and its
    "n of m boxes shown" line into the Overlays popover, under the five switches.
  - The depth image's pixel readout is a chip on the frame.
  - Every control is the same element with the same id and does the same thing. Escape (from the
    tool bar or the viewer) and a click outside close a popover. Dragging a region on the image
    still works.
- **What the object gives back**, always present: `view` (the view showing; `'all'` without `views`),
  `setView(name)` (`colour`, `depth`, `cloud`, `wipe`, `sbs`; false when `views` is off or the name
  is not one), `wipe` and `setWipe(percent)`, `overlays` (the switches, a copy) and
  `setOverlay(name, on)`.
- **Draw rules for all of it**: those below, unchanged; the test counts one `putImageData` for each
  depth upload and one `drawImage` for each colour upload in every view, no `fillRect`, one cloud
  geometry, and no console error.

### The readouts (built 2026-12-22)

With `overlays` on, two rows join the Stats panel, and a third overlay is offered. All three are the
reader's numbers drawn as received: the page computes nothing (ADR-0005, ADR-0042 decision 6). With
`overlays` off none of them exists (no row, no canvas, no draw), whatever the stats carry.

- **Nearest** (`data-readout="nearest"`): `nearest 0.53 m, left`. The metres are the depth stream's
  `min_mm` from the stats message (`StreamStats` field 6, `min_x` 7, `min_y` 8), to two places. The
  word is where the received pixel `min_x` lies across the depth image's width: the first third is
  `left`, the middle `centre`, the last `right`: that is placing a received pixel, not measuring.
  `nearest: no reading` when the reader sent no `min_mm` (no valid pixel in the frame); the word is
  left off until the depth panel exists. The frame's nearest only: the region's `min_mm` (`Region`
  12 to 14) is in the message and this viewer does not show it yet.
- **Best box** (`data-readout="best"`): `best box block 0.94 · 1.00 m`, the first annotation's label
  text of the latest detections message, as received. The reader's rule is that the boxes are
  ordered by confidence, highest first, so the first is the best (libs/sensor CONTRACT.md
  "Detections"); the page picks nothing, and the floor ("Show confidence from") does not change it.
  `best box: none` for a message with no box.
- **The Nearest overlay** (off by default; `setOverlay('nearest', true)`): one canvas (`vw-nearov`)
  on the depth stage, a ring and a cross on pixel `min_x`, `min_y`, drawn again on each stats
  message, a switch or a resize. It is one path and one stroke (no `fillRect`), and it moves with
  the depth stage in Wipe and Side by side. Nothing is sent to the reader. The two readouts show
  whatever the switch says.
- Checked by `test_viewer_extras_page.py` (the readouts equal the stats message of the same instant,
  the mark is at the received pixel, nothing exists with the option off). Not covered: the readouts
  on a real camera's frames (the test runs on the fake's 64 x 48 depth), in a recording or a run
  (the same code, no test mounts them there: an old recording has no `min_mm` and reads `nearest: no
  reading`, by the code, not by a test), and the region's nearest, which the viewer does not draw.

## The depth scale and the depth error: `depthScale` and `depthError` (built 2026-12-23)

Two **opt-in options of `mount`, both `null` by default**, for the Workshop's stereo cameras (the
operator's answers of 2026-12-23, `docs/wip/WORKSHOP-FROM-THE-LESSONS.md`). A page that passes
neither gets the viewer as it was: the same colour loop, the same readout text (`x 40, y 30: 1003
mm`), no legend, no control. `test_viewer_extras_page.py` checks both ways, and the draw rules (one
`putImageData` for each depth upload, no `fillRect`) hold with them on. Both can be given at `mount`
and set or cleared later (`setDepthScale(o | null)`, `setDepthError(o | null)`; the object gives
back `depthScale` and `depthError` as normalised); the Workshop gives them once its API has
answered.

```js
mount(el, { source, views: true, chrome: false,
            depthScale: { mode: 'inverse', near_m: 0.8, far_m: 12 },          // far_m: null for a camera whose maker gives none
            depthError: { dd_px: 0.125, label: 'assumed', models: [{ label: 'nominal', error_at_1m_mm: 3.854 }], onDd: async (dd) => { /* ask again, then setDepthError(...) */ } } });
```

- **`depthScale`** (`{mode: 'inverse', near_m, far_m}`; any other `mode`, or no `near_m` above 0, is
  no scale). The depth colour is **spaced by 1 / distance** between the limits: the ramp's index is
  `255 * (1 - (1/Z - 1/far) / (1/near - 1/far))`, so a near range keeps most of the colours. With
  `far_m` null the colours run from `near_m` outward (`255 * (1 - near / Z)`) and **nothing is
  shaded far away**: the viewer invents no far end. A pixel **nearer than `near_m`, or beyond
  `far_m`, is shaded**, a hatch of the surface and the muted text tokens (4 pixel stripes), in the
  same one pass and one upload; a pixel with no reading stays black. The Near and Far sliders do not
  apply while a scale is set. The held frame and the point cloud use the same scale (the cloud
  clamps; it does not shade).
  - **The pixel readout** of a shaded pixel says `nearer than 0.80 m: shaded, no reading` or `beyond
    12.00 m: shaded, no reading`, with **no number**; of a pixel in range, `1.00 m` (and the error
    lines below when `depthError` is set).
  - **The legend** (`.vw-scale`, on the frame, top left): a bar in the frame's own colours with a
    hatched cap beyond each limit (one cap for a near limit only, with `no far limit` at its end),
    the limits named at its ends and ticks at 0.1, 0.2, 0.5, 1, 2, 4, 8 m ... **placed by 1 /
    distance** (a tick too close to the one before, or to an end label, is left out). It draws what
    the page gave; the page computes none of it.
- **`depthError`** (`{dd_px, label, models: [{label, error_at_1m_mm}], onDd}`; a value without a
  model is no error). The pixel readout gains **one line for each model**: `1.00 m ± 3.9 mm
  nominal`, `1.00 m ± 3.8 mm calibrated`, and a last line `dd 0.125 px assumed`, under the pixel's
  `x, y`. **The coefficient is the page's, from the Workshop's API; the viewer does one multiply for
  each pixel: the error at Z m is `error_at_1m_mm * Z * Z`** (the formula `Z * Z * dd / (f * B)`
  with everything but the square folded into the one number the API computed from the lesson's
  formula). That is a display transform of a value the viewer already receives (the same class as
  the colour index), not a second model: it has no focal length, baseline or disparity error of its
  own. The error is in millimetres, one decimal below 100, none above.
  - **Depth controls gains a number, `Disparity error`** (`.vw-err-ctl`, in px, with the `label`
    beside it: `assumed`). A change calls `onDd(value)`; the page asks its API for the coefficients
    at that `dd` and gives them back with `setDepthError`, so the viewer never computes a
    coefficient. A rejected `onDd` puts the old value back and shows its message.
  - Not covered: nothing in the viewer says what `label` means (the page words it); a model with no
    `error_at_1m_mm` is dropped, not guessed.

- **The pixel readout chip keeps clear of the pointer.** With `chrome: false` the readout is a chip
  on the frame; it goes to the corner farthest from the pointer (`data-corner` `tl`, `tr`, `bl`,
  `br`), so the crosshair never lies on the numbers it points at. Checked by the Workshop's stereo
  page checks (`stereo readout chip`).
- **The point cloud is shaded as the image is hatched.** With `depthScale`, a point of the cloud
  outside the limits is the shade's muted grey (`--text-3`), not a colour from the ramp, so the
  two views say the same thing about a distance with no reading. `debug.cloud.shaded` counts them.
  Checked by the Workshop's stereo page checks (`stereo depth scale`).

## The scan view and the ruler: `scanView` and `setRuler` (built 2026-12-23)

Two **opt-in parts, both off by default**, for the Workshop's lidar and phone units (the operator's
answers 6 and 7 of 2026-12-23, `docs/wip/WORKSHOP-FROM-THE-LESSONS.md`). A page that uses neither
gets the viewer as it was: the scan's rings are labelled in metres alone, there is no inset or bar,
and a click on a colour image does nothing. `test_viewer_scan_page.py` and
`test_viewer_extras_page.py` check both ways, and the draw rules below hold with them on.

### The scan view: `scanView`

`mount(el, { ..., scanView })` and `setScanView(o | null)`; the object gives `scanView` back as
normalised (`null` when nothing is on). The viewer draws what the page gave it, from the Workshop's
API; it knows no step, tangent or accuracy.

```js
viewer.setScanView({ gap_at_1m_mm: 12.57, along_mm: 30, blind_m: 0.05, label: "the maker's 0.72 degree step",
                     rings: true, blind: true, along: true, spacing: true });
```

- **`gap_at_1m_mm`** (above 0): the API's gap between neighbouring points at 1 m. **`rings`** (on
  unless `false`): each ring's label gains the gap at that ring, `2 m · 25 mm`. The gap at a range
  is `gap_at_1m_mm` times the range (the lesson's `2 * d * tan(step / 2)` is linear in `d`): one
  multiply by the ring's own radius, a display transform of a number the page already holds. The
  readout says the gaps are between neighbouring points, and from `label` (what the step is from:
  the page words it).
- **`blind_m`** (above 0): **`blind`** (on unless `false`) draws a dead circle at the centre at the
  blind range's true radius, **3 px at least** so it can be seen, in the error tokens, and an
  **inset** in the canvas's lower left (104 px, small enough that its inner corner is outside the
  outermost ring, so it covers no point of the scan; a 0.25 m view: rings at 0.1 and 0.2 m, the
  circle at its true size, the labels `0.25 m view` and `5 cm`).
- **`along_mm`** and **`gap_at_1m_mm`** with **`along`** and **`spacing`** (each off unless `true`):
  a **bar on each point drawn**, 2 px wide, along the beam (the plan colour: `along_mm`, the range
  accuracy, each side of the point, on the ray) and across it (the obstacle colour: the spacing
  between samples, half the gap at that range each side, perpendicular to the ray: what can hide
  between two points, not an error). True to scale: at a 6 m view 30 mm is 1.4 px, which is why the
  Workshop has zoom panels beside it. A bar for a number the page did not give is not drawn.
- **A part whose number is not a number above 0 is not drawn**; an object with no part to draw is
  `null`.
- **The draw rules**: the rings and axes are still one stroke and the points one path of `rect`s and
  one fill. The bars are **one path each** (`Path2D`, one stroke each: at most two), the dead circle
  one fill and one stroke, the inset a path (a box, rings, the circle: never a `fillRect` or
  `strokeRect`) and two labels; never a node or a `rect` for a bar. `debug.scan` gains `ringLabels`,
  `blind` (`{radius_px, inset, inset_view_m, box}` or `null`), `bars` (the points with bars) and
  `barKinds`.
- Checked by `test_viewer_scan_page.py` (`scan_view_checks`): the labels at 0.5 to 2 m and at 5 m,
  off by its flag, the circle's radius and colour, the inset's box and labels, the 3 px floor, an
  along bar 7 px past a point and a spacing bar 15 px beside it at the right range, the bars one at
  a time, the draw-rule counts, cleared, and a non-number. Not covered: a scan from a real C1 (the
  stub's is a room of two walls), a recording or a run (the same code, no test mounts it there).

### The ruler: `setRuler`

`setRuler({ onPoints(p) })` (a value with no function is no ruler; `setRuler(null)` clears it);
`ruler` gives back `{points: [{x, y}]}` or `null`. For every colour panel, present and to come:

- **Two clicks on the colour image** give the page the two points in the image's **own pixels**
  (fractional, `0` to the width and height) and the image's size, once, at the second click:
  `onPoints({ x1, y1, x2, y2, width, height })`. A **third click starts again** with one point (the
  page is not called). The page does the rest: the viewer computes no span, distance or angle.
- **The overlay** (`.vw-rulerov`) is one SVG in the image's own coordinates (`viewBox` the image's
  size, so a resize needs no redraw): a line between the points and a cross at each (`--data-plan`,
  2 px, non-scaling). The stage says `data-ruler="on"` and shows a crosshair.
- Checked by `test_viewer_extras_page.py` (`ruler_checks`): off by default, the first click one
  point with no call, the second one call with both points and the size, the line and two crosses in
  the image's coordinates, the third click starting again, cleared, and a value with no function.
  Not covered: a touch screen (the click is the browser's), a colour image whose canvas is not the
  stage's size.

## Reads for a page that asks the API about what the viewer holds: `depthGrid()` and `imuHistory` (built 2026-12-23)

Opt-in and off by default; a page that asks for neither sees the viewer as before.

- `depthGrid()` returns the latest depth frame as `{width, height, mm}` (millimetres, row by row) or
  null. A time-of-flight page sends the 64 zones of an 8 x 8 frame to the Workshop's `tof-view`.
- `mount(..., { imuHistory: { seconds } })` keeps that many seconds (and at most 6000 samples) of
  each imu topic's samples, every message the device sent (taken when it arrives, not when a frame
  draws it: a frame draws only the newest message of a channel), with the orientation when the
  message has one and its covariance does not say to ignore it. `imuClock()` is the newest
  sample's time on the device's clock (seconds) or null; `imuSamples(t0, t1)` the samples between
  two times as
  `[t, wx, wy, wz, ax, ay, az (, qx, qy, qz, qw)]`
  (rad/s, m/s2) or null when no history is kept. Nothing is drawn differently and nothing is sent.
- Checked through the Workshop's page tests (`imu_view_checks`, `tof_checks`); the viewer's own stub
  tests do not exercise them (not covered).

## The detection history, the model picture and the pixel footprint (built 2026-12-23)

Three opt-ins, **off by default**: a page that passes none of them sees the viewer as before, and
nothing here is sent to the reader. The Workshop's unit page asks for them on a unit whose sensor
page lists `detections` and, for the footprint, on a colour camera's.

- `mount(..., { detectionHistory: { seconds } })` keeps that many seconds (and at most 3000
  messages) of the detections the face sends, whatever the confidence floor. `detections()` gives
  `{width, height, boxes, history, clock}`: the colour image's size in pixels, the latest message's
  boxes, each `{label, confidence, distance_m, x0, y0, x1, y1}` (the class, the confidence and the
  distance as the label says them, the corners in the image's own pixels; `confidence` null for a
  label that does not read as the reader writes it), and the window as `[t, boxes]` with `t` the
  arrival time in seconds on the page's clock (`clock` is now on that clock). It returns `null`
  when no history is kept. It also has `seen`, true once a detections message has arrived
  (an empty `boxes` is then "none", not "not seen"), and `modelSha256`, the checksum the detections
  channel's metadata names for the model (`model.sha256`), or null when it names none (2026-12-26,
  for the Workshop's Label, which saves it with a frame's device detections). The Workshop's
  `detections-view` counts the flicker from it.
- `depthImage()` (2026-12-26) returns a copy of the latest depth frame,
  `{topic, width, height, u16, device_s}` (`u16` a contiguous `Uint16Array`, the reader's 16UC1:
  millimetres, 0 no reading), or `null` before one has come. `device_s` is the frame's time on the
  device's clock in seconds (null when it has none), and `colourDeviceTime()` the colour picture's,
  so a page can say whether the two were taken together. The Workshop's "Find in 3D" uploads both
  beside the colour picture. Checked by `test_viewer_extras_page.py` (`depth_image_checks`).
- `colourCanvas()` returns the colour image's canvas (the picture the boxes are over; its size is
  the image's) or `null` before one is drawn. The Workshop's "Ask a model" uploads a JPEG of it.
- `mount(..., { modelPicture: true })` draws the network's input picture, the reader's
  `/<name>/model_input` stream (`libs/sensor/CONTRACT.md`), on a canvas of its own off the page:
  `modelPictureCanvas()` returns it (its size is the picture's) or `null` before a frame has come.
  **With the option on it is never a panel**, and a note says it is on the page's own canvas. With
  the option off (the default, as before `modelPicture` existed) the stream is a colour panel like
  any image, with no note and no canvas kept. Either way it is never taken for the sensor's colour
  image: the boxes, the wipe, `detections()`' size and `colourCalibration()` skip a `*/model_input`
  panel, so the boxes stay on the colour image. `counters.modelPictures` counts the frames drawn.
- `mount(..., { pixelFootprint })` and `setPixelFootprint(o)` (`null` clears it; `pixelFootprint`
  reads back `{mm_per_m, fallback_m}` or null) give the colour image a readout on hover:
  `{ mm_per_m, f_text, f_label, fallback_m, fallback_label }`, where `mm_per_m` (above 0) is the
  patch of scene one pixel covers at 1 m, **the API's number**. The viewer multiplies it by the
  depth under the pointer, as the depth error multiplies its coefficient: the pinhole's footprint
  grows in a straight line with the distance, and that one multiply is all the page does. The depth
  is the depth image sampled at the same place in the picture (exact where the depth is aligned to
  the colour camera); a pixel with no depth, or no depth stream, uses `fallback_m` and the line says
  "the distance you set" with `fallback_label`; with no `fallback_m` it says it has no number. The
  last line is `f_text` and `f_label` as the page gave them. The readout is `output.vw-readout`
  with `data-readout="footprint"` on the colour panel (a chip on the frame with `chrome: false`).
  `colourCalibration()` reads the reader's own calibration of the colour stream, `{fx, fy, width,
  height}`, or `null`, which the page sends the API as the device's focal length.
- Checked by `test_viewer_extras_page.py` (`detection_extras_checks`): every default null, the
  model topic no panel and noted, the boxes and the window, the picture's size, the readout over a
  pixel with a depth and over the hole, cleared, and a value that is no number. Not covered: a
  recorded or run source (the history is the live arrival time), a touch screen.

## The draw rules

They are part of the contract: the Observatory's `fillRect` per cell would be about 400 000 calls at
848 x 480 (VIEWER-PLATFORM-PLAN section 4), and the page test counts them.

1. **An image is one upload or one draw per frame**: a depth image is one loop over typed arrays
   into one reused `ImageData`, then one `putImageData`; a colour image is a JPEG the browser
   decodes, then one `drawImage`. Never a draw per pixel or per cell, and no `fillRect` (the overlay's
   label backgrounds are paths, not `fillRect`s). A colour frame that arrives while one is decoding
   replaces the one waiting; decodes never queue.
2. **The point cloud is one `BufferGeometry`**, made once and updated in place: fixed-size position
   and colour buffers (20 000 points), decimated by a stride from the image's size, `setDrawRange`
   for the valid count, `needsUpdate` once per frame. Rendering is on demand
   (`libs/web/stage/redraw.js`), not every frame. three.js is loaded when there is a depth panel
   and a calibration to draw.
3. **Latest wins.** A message only replaces the one waiting for the next animation frame; one the
   page is too slow for is dropped, never queued, and not even decoded. `counters.replaced` counts
   them and the stats panel shows it.

The stage's floor and grid are not drawn in the cloud panel: the cloud is in the camera's own frame
(x right, y down, z forward, drawn y up and looking down -z), which has no floor. The tokens and the
redraw helper are the stage's.

## The file source: `recorded(url)` (V5a)

A recording the reader wrote (an MCAP file: [`libs/sensor/CONTRACT.md`](../../sensor/CONTRACT.md),
"Recording and snapshots"), played into the same panels by the same code. `url` is the address of a
server that answers **HTTP byte ranges** with `206` and `Content-Range` (`Range: bytes=-N` for the
last N bytes included, which the reader asks first for the size): **the reader's own recordings
server** does (`libs/sensor/CONTRACT.md`), on another origin than the page's, so the page reads it
cross-origin (the reader answers CORS for a loopback origin). The Workshop and `outpost-sensor view`
only give the page the address. The source only sends `GET`s: the page writes nothing.

`libs/web/viewer/mcap.js` reads the file with the official **`@mcap/core`** (vendored, MIT; see
[`libs/web/vendor/npm/README.md`](../vendor/npm/README.md)): its indexed reader, over an
`IReadable` made of the byte ranges, takes the **footer, the summary and the metadata** first, then
**one chunk at a time** as the playhead or a seek needs it (four are kept), so a recording of a
gigabyte is never held whole. The page's import map maps `/npm/` as for the decoder. A channel's
schema in the file is the same protobuf `FileDescriptorSet` the live advertisement carries, so the
same decoder and the same panels apply: nothing about a maker is read. **The chunks must be
uncompressed**, as the recorder writes them (the browser has no zstd or lz4): no decompress handler
is given, so a compressed chunk is refused, naming the compression, and the link says so. The
viewer reads the recorder's files, not every MCAP file; Lichtblick reads any.

- **The header** is the file's `outpost.recording` metadata: unit (maker, model, serial, firmware),
  link, the first 12 characters of the calibration hash (the whole one in the tooltip), the
  settings in force when it was made, the rate, and the note.
- **`transport: false`** (a recorded source only) hides the viewer's own Play and slider, for a page
  that keeps its own clock and seeks the viewer to it (the Observatory's run page); the viewer is
  then moved by `player.seek` alone.
- **`chrome: false`** (a live source with `views` or `overlays`) hides the device header, the panel
  titles and the Stats panel and moves the depth and confidence controls into the tool bar's
  popovers, for a page that draws its own; see "The viewer's extras".
- **The transport** is a Play and Pause button, a position slider over the duration (from the first
  to the last message, from the summary) and the position read out. Playback is at the pace the
  messages were logged; **latest wins** applies as live (a message the page is too slow for is
  replaced by the next, and `counters.replaced` counts it). Opening shows the latest frame of each
  channel within 250 ms of the start, paused. A **seek** shows the latest message of each channel
  at or before the position (within 50 ms after it), looking back up to eight chunks, so a seek
  into the middle shows the images, the calibration and the stats; playing from a seek sends the
  messages after it, once. After the end, Play starts again from the start.
- **`player`**: `play()`, `pause()`, `seek(ms)`, `position` and `duration` in ms, `playing`,
  `metadata`, and `opened`, a promise. The link reads `recorded`, `playing`, `ended`, or the reason
  the file could not be read.
- **The draw rules are the live ones, unchanged:** one `putImageData` for each depth image and one
  `drawImage` for each colour image drawn, one cloud geometry updated in place, latest wins. The
  page test counts them on a replay.
- **A region** (`stats.region`) is live only: a recording has no connection to the device.

## The run source: `run(api, key, playhead)` (step 5a's third source)

A run read through the Observatory's **seek API**, one message at a time, played into the same
panels by the same code (`libs/web/viewer/seek.js`). ADR-0042 decision 10 and
VIEWER-PLATFORM-PLAN step 5b item 1.

**Status of the API: agreed with the robotics lab on 2026-12-17 (amended the same day: `X-Index`,
`after_index`, 204 for none, `parts`); built by the Observatory in step
5b (`apps/observatory/CONTRACT.md`), not built yet.** The viewer's side is built and tested
against a stand-in (`libs/sensor/tests/seek_stub.py`, a standard-library server that serves the API
below from MCAP files the test made); that the real server answers the same is step 5b's gate, not
this file's.

`api` is the API's base, **relative to the page** (`api/v1`, `../api/v1`: never from the origin's
root, `scripts/check_web_paths.py`); the viewer adds what follows. `{robot}`, `{scene}` and `{run}`
are the three parts of the run's key, each of `[a-z0-9_-]+`.

```text
GET <api>/runs/{robot}/{scene}/{run}/streams
  -> {"run", "live", "start_ns", "end_ns",
      "streams": [{"topic", "schema_name", "schema_encoding" ("protobuf"|"jsonschema"), "schema_data_b64",
                   "message_encoding", "metadata", "count", "rate_hz"}],
      "parts": [{"program", "device": {"maker", "model", "serial", ...}, "link", "calibration_sha256",
                 "settings_sha256", "rate_hz", ...}]}       // the run record's parts, or []
GET <api>/runs/{robot}/{scene}/{run}/stream?topic=/cam/color&t=NS[&after=1][&after_index=N]
  -> the message at or before NS (of the messages tied at that log time, the FIRST), or with
     after=1 the first with a log time after NS, or with after_index=N the message of index N+1:
     its bytes as recorded, application/octet-stream, headers X-Log-Time-Ns, X-Publish-Time-Ns
     and X-Index; 204 No Content when there is none
```

- **`X-Index` is the message's position in its topic, 0-based, ordered by log time and then file
  order** (the base and the order are the viewer's and the stand-in's assumption; the robotics lab
  confirms them in step 5b). `after_index=N` is the message of index `N+1`, whatever its time;
  `t` is still sent (the last message's time) and checked.
- **Errors:** 204 for "none" (at or before and after alike, `after_index` past the end), 404 only
  for an unknown run, 400 for a bad topic or `t`. A 204 writes nothing in the browser's console,
  which the page test relies on: it fails on any console error.
- **`parts`** are the run record's parts as `runfile`'s `truthcopy` writes them (step 2):
  `program`, `device` (`maker`, `model`, `serial`, `firmware`, `hardware_revision`, `sdk`, each
  present only when known), `link` (the USB speed), `calibration_sha256`, `settings_sha256`,
  `rate_hz`, and also `version`, `host`, `sensor`, `recording`, `streams`. The stand-in builds them
  from a recording's `outpost.recording` metadata in that shape (`seek_stub.part_entry`, read as
  text from `runfile`, not imported). The viewer reads only `device`, `link` and
  `calibration_sha256`.

- **The topic is in the query, never the path** (a proxy decodes `%2F`). `t` is an absolute run log
  time in nanoseconds in `[start_ns, end_ns]`, written in decimal digits. **An epoch nanosecond is
  beyond 2^53**, so the viewer reads `start_ns` and `end_ns` as digits (whether the server wrote
  them as numbers or strings) and keeps every time as a `BigInt`; a `t` is never rounded
  (`test_viewer_page.py` asks at `t = start_ns` and compares the stub's log to the digit).
- **A message's time is `X-Log-Time-Ns` and its position `X-Index`**, which the page needs to step
  on; an answer without either is an error. A page on another origin than the API needs
  `Access-Control-Expose-Headers: X-Log-Time-Ns, X-Publish-Time-Ns, X-Index`. `X-Publish-Time-Ns`
  is not read. `count` and `rate_hz` are carried in the channel and not drawn.
- **A stream is decoded by the schema the API advertises** (`schema_data_b64` is the Schema record's
  bytes), by protobufjs reflection exactly as the live source's, in `proto.js`. The viewer has no
  zstd, no lz4, no MCAP reader on this path and sends no `Range` header: **C2's viewer side is that
  a run is read through the seek API, never as zstd in the page**; the API sends a message's bytes
  as the Schema record describes them.
- **Which streams are asked for:** those the page draws (schemas `foxglove.RawImage`,
  `foxglove.CompressedImage`, `foxglove.CameraCalibration`, `foxglove.ImageAnnotations`,
  `foxglove.LaserScan`, `outpost.Imu`, `foxglove.PoseInFrame`, `outpost.SensorStats`). A stream of
  any other schema (`CompressedVideo`,
  `PointCloud` ...) is **never asked for**: it is listed under "Channels not drawn" at once, from
  the advertisement, with its schema (`/cam/video: foxglove.CompressedVideo is not drawn yet`). A
  `RawImage` of another encoding than `16UC1` is asked for one message and listed with the
  encoding (`/cam/infra1: image encoding mono8 is not drawn`).
- **Opening** at the playhead (default 0, in ms from `start_ns`, the run's start, which can be
  before the first sensor message: the slider spans `start_ns` to `end_ns`), paused: each drawn
  stream is asked for its message at or before it; where there is none, for the first after it,
  shown when within 250 ms (50 ms for a later seek). **When no drawn stream has a message at or
  before the playhead or within 250 ms after it, opening moves the playhead to the earliest first
  message of the drawn streams**, and applies the same rule there: each stream shows its message at
  or before the moved playhead, or else its first within 250 ms after it (ties read whole),
  so the page opens on the first sensor frame, not blank. A later seek does not: it shows blank
  where there is nothing. So a run opens with its images, boxes and stats, as a recording does.
- **A seek** asks each drawn stream, in parallel, for the message at or before the playhead's `t`
  (the first of those tied at that log time), then reads the rest of the tie: `after_index` is the
  index of the answer before, until an answer has another log time or is a 204. So the
  calibration channel, which holds a message for each image stream at one log time (the reader's
  recorder writes them at one tick), is read whole, and any other stream is asked once more to
  learn that it has no tie. The answer that ended the walk is that stream's next message and is
  kept for Play, not shown. A seek shows what came back, oldest first (ties in index order), and
  goes on from the newest of each stream.
- **Play** steps each stream from the last message it handed over with `after_index` = its `X-Index`
  (and `t` = its log time), or with `after=1` from the position when the seek found none, at the
  pace the messages were logged (the playhead is the page's clock). A stream's next message is
  asked for once the last one was handed over and handed over when the playhead reaches it,
  **at most one of a stream for each animation frame**: the source never runs ahead of what the
  page draws, and a message the page is too slow for is replaced by the next (**latest wins**,
  `counters.replaced`).
  A 204 is that stream's end. When every stream has ended and the playhead is at the
  end, the link says `ended`; Play then starts again from the start. **Pause and seek** drop the
  answers still in flight (they are not aborted: an aborted request is a failed request) and ask
  again from where the playhead is.
- **A live run** has `"live": true` in `/streams`, and `end_ns` is the latest record on disk: **the
  viewer never assumes a fixed end.** It reads `/streams` again every second while `live`, and
  at once (at most every 250 ms) when the playhead reaches the end it knows; a longer end extends
  the duration and the slider, and wakes the streams that had met a 204. At the end of what is
  written the playhead stays where it is and the link stays `playing`; `ended` is said only after
  an answer with `live: false` and every stream's 204. New streams that appear are added.
  `X-Index` stays valid in a live run while each stream's `count` only grows (the runner writes in
  log-time order; the robotics lab, 2026-12-17). **Not built:** a `count` that changes other than
  by growing is not detected, so the viewer would not drop its cursors then. A `t` outside
  [`start_ns`, `end_ns`] is no error: before a stream's first message it answers 204, after its last
  message, that message (the Observatory, `620cc92d`); `start_ns` and `end_ns` span the whole run.
- **The header** is the run's key, its stream count and, for a live run, "still being written";
  and, for each of the run's `parts`, the unit (`device` maker and model, serial), the link and the
  calibration hash (its first twelve characters, the whole in the tooltip), as a recording's header
  shows them. A run with no parts shows the first three only. A detections channel's `metadata`
  names the model, as in a recording.
- **The draw rules are the live ones, unchanged:** one `putImageData` for each depth image, one
  `drawImage` for each colour image, one overlay draw for each detections message, one cloud
  geometry updated in place, latest wins; the stats are the run's own `outpost.SensorStats` messages,
  shown as recorded, nothing recomputed in the page. A region is live only.
- **What the API carries, checked:** every calibration of a tick is reachable (the page test counts
  the file's calibrations and the answers, by index, on a seek, on Play and on a run read through),
  and the point cloud draws from the depth stream's own calibration, which the page picks by
  `frame_id` among them. Before the amendment, two messages of one topic at one log time could not
  both be reached (`at or before t` answered one, `after=1` skipped the rest) and the page asked
  the calibration channel up to four times as a workaround; that is gone.

## The channels it reads

The reader's browser face (`libs/sensor/CONTRACT.md`): `/<name>/<stream>`, `/<name>/calibration`,
`/<name>/stats`, for a camera that runs a model `/<name>/detections`, and for a 2D lidar
`/<name>/scan`, and for a phone `/<name>/imu`, `/<name>/pose` and `/<name>/phone_status`. The
client is Foxglove's own
(`@foxglove/ws-protocol` 0.8.0, vendored in
`libs/web/vendor/npm`); `foxglove.js` opens its socket with the subprotocols `foxglove.sdk.v1` and
`foxglove.websocket.v1` (the SDK's server accepts the first only, see `libs/sensor/CONTRACT.md`;
the client checks none) and adds the reconnect, which the client does not have.

**A refused token is not retried (2026-12-24).** A browser shows a WebSocket whose opening the
reader refused with 401 as a failed connection (code 1006, no status), the same as a dropped
network, and a retry with the same token can never succeed. So when a `token` was given and the
socket closed **before it ever opened**, `foxglove.js` asks the reader's gate once
(`GET <url as http>?token=...&probe=token`, `libs/sensor/src/outpost_sensor/wsgate.py`): the gate
answers a 200 a page may read, `{"token": "refused" | "accepted"}`, with CORS for the page's own
allowed Origin (a bad Host or Origin is a 403 as ever, with no CORS header). On `refused` the client
calls `onState('refused')`, stops for good (no `closed` state, no timer) and the page's link line
says "the token was refused" once; it connects again only when the caller mounts a new source with
another token. Any other answer, or none (the reader is down), and every close of a socket that
**had opened**, go on with the doubling reconnect unchanged, with no probe. The probe is a 200, so
it adds no console error beyond the one the browser logs for the refused WebSocket itself.

## Not covered

The extras on a real camera's frames (the page test runs on the fake's 64 x 48 colour and depth: Wipe's
stretch of a 848 x 480 depth over a 1920 x 1080 colour is not looked at), in a recording or a run
(the options are the same code, no test mounts them on those sources), on a phone's width, with
two cameras on one page, and with `hold()`; the Overlays popover's focus order by a screen reader.

The scan panel on a real lidar's scans (the page test runs on a stub's 360 beams: the look at 500
or 3000 beams, a scan at 10 Hz from a real C1, and a view range past the ring labels' room are not
checked); a scan read from a recording by the file source (the run source's every-stream check
reads one through the seek API; the file source's chunks are decoded by the same code but no test
replays a scan file); a scan whose beams are not equally spaced or whose angles are not REP-103's
(drawn as the message says, not checked); two scan channels of one sensor.

The IMU and pose panels on a real phone's data (the page test runs on a stub's constant turn rate
and a circle at 1 m radius, 50 IMU samples and 10 poses a second: the look at 100 Hz, at a real
phone's noise and over a walk of tens of metres is not checked); a pose whose orientation is
straight down or up (the heading is then "-" and no arrow is drawn: built, not run); a
recording or a run holding the two channels (the file source's and the run source's decode path
is the live one's, and the run format does not name the streams yet: no test replays an IMU or a
pose file); the `depth_confidence` channel, which has no panel (a `mono8` image is listed under
"not drawn", IP-2b's third channel is open); the IMU's covariances (all zeros from the phone, not
shown); two IMU or two pose channels of one sensor; a pose's stale limit (2 s) against a phone's
real pose rate.

The Phone card on a real phone's statuses (the page test runs on a stub's constant values, twice a
second: the look of a status that stops, which the card does not call stale, and of a thermal
state that changes over an hour is not checked); a recording holding `phone_status` played by the
file source (the decode is the live one's, no test replays a file).

The detections overlay on a real camera's boxes (the page test runs on the fake's three boxes at
64 x 48: the labels' look at 512 x 384 and with 20 boxes is not checked, nor overlapping labels); a
detections stream whose image is a depth stream (the overlay is for colour panels); more than one
detections stream a sensor.

A recording compressed with zstd or lz4 (refused, with the reason); the run source against the
Observatory's own server (the page test runs on a stand-in; step 5b's gate is the first time the
two meet); a run whose streams are far longer than the test's three seconds (the pace of a stream
above the page's animation frame rate is not caught up: the source hands over one message of a
stream for each frame, so it would fall behind); a stream that appears in a live run after the
first read, Play from the end of a finished run, the stats' `fault` (built, none run); compressed
images and video; the OAK's and the D435f's real frames (the page test runs on the fake device's
64 x 48 frames, so the timing of an 848 x 480 stream is not measured here); a theme other than dark
and light; a phone's width; the point cloud's look (its pixels are
checked to be drawn, not that they are right).

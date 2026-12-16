# The sensor viewer's contract

Status: built (V3 of [WORKSHOP-BUILD-PLAN](../../../docs/wip/WORKSHOP-BUILD-PLAN.md), step 5a of
[VIEWER-PLATFORM-PLAN](../../../docs/wip/VIEWER-PLATFORM-PLAN.md)); the live source, and in V5a the
file source (a recording the reader wrote).
[ADR-0042](../../../docs/adr/ADR-0042-one-sensor-viewer.md) decision 10. ES modules, no build step,
beside `libs/web/stage`. It imports nothing outside `libs/web` (`make test-web` checks it,
`tests/test_viewer_imports.py`).

## The page's side

```js
import { mount, live, recorded } from './lib/viewer/viewer.js';   // the path is the page's own: relative, never from the origin's root
const viewer = mount(element, { source: live('ws://127.0.0.1:PORT', token), controls: { url: 'rpc' } });
viewer.destroy();
const replay = mount(element, { source: recorded('http://127.0.0.1:8789/cam-20261216T101500Z.mcap') });   // the reader's own recordings address
```

- **`source`** (required): `live(url, token?)`, a Foxglove WebSocket URL (a token is sent as the
  `token` query parameter), or `recorded(url)` (V5a), the file source below. A recorded source from
  a run key and a playhead through the Observatory is not built (V5b).
- **`controls`** (optional, live only; a recorded source has no device to ask): `{url}`, the
  same-origin address of a JSON-RPC proxy to the reader's control seam (`outpost-sensor view`
  serves it at `rpc`, relative to the page). Without it the viewer is **view only**:
  no header from the device, no region, nothing sent anywhere. With it the viewer calls the read
  methods (`device.identity`, `device.link`, `calibration.read`) and `stats.region`; it never takes
  the controller and never starts a stream or applies a setting.
- **What the page may read back (V6)**, from the object `mount` returns: `stats` (the latest
  `outpost.SensorStats` message), `region` (this connection's own region as the reader measured it:
  `{id, stream, x0, y0, x1, y1, pixels, valid, fill, mean_mm, std_mm}`, or `null`), and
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

- **Returns** `{counters, debug, stats, player, destroy()}`; `player` is the recorded source's
  playhead (below) and `null` for a live one. `counters` (`received`, `replaced`, `drawn`,
  `images`, `depthUploads`, `colorUploads`, `cloudGeometries`, `cloudUpdates`, `decodeErrors`,
  `reconnects`) is what the page tests read; `debug` holds the cloud's geometry and renderer for
  them.

## What it draws, and from what

Panels are made from what the source advertises, never from a maker's or a model's name (RFC-0046
section 3.4a). A channel's schema (the `FileDescriptorSet` in its advertisement, decoded with
protobufjs reflection, so no Foxglove message has a decoder written by hand) and an image's
`encoding` decide the panel. A panel is made when its channel's first message arrives, but the
layout is the same every time: depth panels, then colour panels, then the point cloud, panels of
one kind in the order they came (`test_viewer_page.py` starts the colour stream before the depth
to check it).

| Channel | Panel |
| --- | --- |
| `foxglove.RawImage`, `16UC1` | **Depth**: millimetres to the sequential colour ramp (`--ramp-seq-*`) with a near and a far range control; 0 is no reading and is drawn black; the pixel under the pointer is read out |
| `foxglove.CompressedImage` (`jpeg`) | **Colour**: the browser decodes it (`createImageBitmap` on a `Blob` of the bytes) and the page draws it with one `drawImage`; the panel is the image's size. A `RawImage` of another encoding than `16UC1` is listed under "not drawn" |
| `foxglove.CameraCalibration` | not a panel: the channel has a message for each image stream, kept by `frame_id`; the pinhole intrinsics (`K`, scaled to the image's size) of the one whose `frame_id` is the depth panel's image's make the **point cloud**. Distortion is not applied. A message is never replaced by another of the same channel (the file source's seek takes the latest four) |
| JSON, schema `outpost.SensorStats` | **Stats**: per stream rate, frames, drops, fill; a region's validity, mean depth and spread |
| `foxglove.ImageAnnotations` (V7) | not a panel: the **detections overlay** on the sensor's colour panel (below) |
| anything else (`CompressedVideo`, `PointCloud`, `LaserScan` ...) | listed under "not drawn", with the reason; not built yet |

The **header** is drawn only with `controls`: identity (maker, model, serial, firmware, the SDK's
version), the link (USB speed, port path, hub) and the first 12 characters of the calibration's
sha256, the whole hash in its tooltip. Beside it, the link state: connecting, live, or lost with the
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

## The channels it reads

The reader's browser face (`libs/sensor/CONTRACT.md`): `/<name>/<stream>`, `/<name>/calibration`,
`/<name>/stats`, and for a camera that runs a model `/<name>/detections`. The client is Foxglove's
own (`@foxglove/ws-protocol` 0.8.0, vendored in `libs/web/vendor/npm`); `foxglove.js` opens its
socket with the subprotocols `foxglove.sdk.v1` and `foxglove.websocket.v1` (the SDK's server accepts
the first only, see `libs/sensor/CONTRACT.md`; the client checks none) and adds the reconnect, which
the client does not have.

## Not covered

The detections overlay on a real camera's boxes (the page test runs on the fake's three boxes at
64 x 48: the labels' look at 512 x 384 and with 20 boxes is not checked, nor overlapping labels); a
detections stream whose image is a depth stream (the overlay is for colour panels); more than one
detections stream a sensor.

A recording compressed with zstd or lz4 (refused, with the reason); a recording of a run in the
Observatory's store (V5b); compressed images and video; the OAK's and the D435f's real frames (the page
test runs on the fake device's 64 x 48 frames, so the timing of an 848 x 480 stream is not measured
here); a theme other than dark and light; a phone's width; the point cloud's look (its pixels are
checked to be drawn, not that they are right).

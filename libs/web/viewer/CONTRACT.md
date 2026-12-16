# The sensor viewer's contract

Status: built (V3 of [WORKSHOP-BUILD-PLAN](../../../docs/wip/WORKSHOP-BUILD-PLAN.md), step 5a of
[VIEWER-PLATFORM-PLAN](../../../docs/wip/VIEWER-PLATFORM-PLAN.md)); the live source only.
[ADR-0042](../../../docs/adr/ADR-0042-one-sensor-viewer.md) decision 10. ES modules, no build step,
beside `libs/web/stage`. It imports nothing outside `libs/web` (`make test-web` checks it,
`tests/test_viewer_imports.py`).

## The page's side

```js
import { mount, live } from '/lib/viewer/viewer.js';
const viewer = mount(element, { source: live('ws://127.0.0.1:PORT', token), controls: { url: '/rpc' } });
viewer.destroy();
```

- **`source`** (required): `live(url, token?)`, a Foxglove WebSocket URL. A token is sent as the
  `token` query parameter. The recorded source (a run key and a playhead through the Observatory)
  is not built.
- **`controls`** (optional): `{url}`, the same-origin address of a JSON-RPC proxy to the reader's
  control seam (`outpost-sensor view` serves it at `/rpc`). Without it the viewer is **view only**:
  no header from the device, no region, nothing sent anywhere. With it the viewer calls the read
  methods (`device.identity`, `device.link`, `calibration.read`) and `stats.region`; it never takes
  the controller and never starts a stream or applies a setting.
- **The page's import map** must map three and the vendored decoder:

  ```json
  {"imports": {"three": "/lib/vendor/three.module.js", "three/addons/": "/lib/vendor/", "/npm/": "/lib/vendor/npm/"}}
  ```

  `/npm/` is the prefix jsDelivr's bundles import each other by
  ([`libs/web/vendor/npm/README.md`](../vendor/npm/README.md)). The page also loads `tokens.css`
  (both themes, from `data-theme` or the system) and the viewer loads its own `viewer.css`. The
  server must serve a file named `+esm` as JavaScript.

- **Returns** `{counters, debug, stats, destroy()}`. `counters` (`received`, `replaced`, `drawn`,
  `images`, `depthUploads`, `colorUploads`, `cloudGeometries`, `cloudUpdates`, `decodeErrors`,
  `reconnects`) is what the page tests read; `debug` holds the cloud's geometry and renderer for
  them.

## What it draws, and from what

Panels are made from what the source advertises, never from a maker's or a model's name (RFC-0046
section 3.4a). A channel's schema (the `FileDescriptorSet` in its advertisement, decoded with
protobufjs reflection, so no Foxglove message has a decoder written by hand) and an image's
`encoding` decide the panel.

| Channel | Panel |
| --- | --- |
| `foxglove.RawImage`, `16UC1` | **Depth**: millimetres to the sequential colour ramp (`--ramp-seq-*`) with a near and a far range control; 0 is no reading and is left clear; the pixel under the pointer is read out |
| `foxglove.RawImage`, `rgb8`, `bgr8`, `rgba8`, `mono8` | **Colour** |
| `foxglove.CameraCalibration` | not a panel: its pinhole intrinsics (`K`, scaled to the image's size) make the **point cloud** from the depth panel (the first depth channel) |
| JSON, schema `outpost.SensorStats` | **Stats**: per stream rate, frames, drops, fill; a region's validity, mean depth and spread |
| anything else (`foxglove.CompressedImage`, `CompressedVideo`, `PointCloud`, `LaserScan` ...) | listed under "not drawn", with the reason; not built yet |

The **header** is drawn only with `controls`: identity (maker, model, serial, firmware), the link
(USB speed, port path, hub) and the first 12 characters of the calibration's sha256, the whole hash
in its tooltip. Beside it, the link state: connecting, live, or lost with the retry delay (the
connection is retried with a growing delay, 250 ms to 4 s, and subscribes again).

A **region** (with `controls` only): dragged on the depth image, or typed into four number fields
and a "Set region" button (the keyboard's way), sent as `stats.region` for the depth stream (the
channel's last topic segment, the reader's `/<name>/<stream>`). Its numbers come back in the stats
channel, matched by the `id` the call answered; the page computes nothing. "Clear region" sends
`{clear: true}`.

## The draw rules

They are part of the contract: the Observatory's `fillRect` per cell would be about 400 000 calls at
848 x 480 (VIEWER-PLATFORM-PLAN section 4), and the page test counts them.

1. **An image is one upload per frame**: one loop over typed arrays into one reused `ImageData`,
   then one `putImageData`. Never a draw per pixel or per cell, and no `fillRect`.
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

## The channels it reads

The reader's browser face (`libs/sensor/CONTRACT.md`): `/<name>/<stream>`, `/<name>/calibration`,
`/<name>/stats`. The client offers the subprotocols `foxglove.sdk.v1` and `foxglove.websocket.v1`;
the SDK's server accepts the first only (see `libs/sensor/CONTRACT.md`).

## Not covered

A recorded source; compressed images and video; the OAK's and the D435f's real frames (the page
test runs on the fake device's 64 x 48 frames, so the timing of an 848 x 480 stream is not measured
here); a theme other than dark and light; a phone's width; the point cloud's look (its pixels are
checked to be drawn, not that they are right).

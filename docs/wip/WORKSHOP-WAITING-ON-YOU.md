# The Workshop: what is waiting on the operator

**What this is:** the running list of what the Workshop's build needs from the operator, kept by
the session building it ([the build plan](WORKSHOP-BUILD-PLAN.md)) while the operator travels.
Newest state first; an item leaves the list when it is answered. Last updated 2026-12-16.

## Where the build is

| Step | State |
| --- | --- |
| V1, the open sensor catalog | on main (`de61673e`); CI green |
| V2, the sensor reader | on main (`de61673e`); CI green; the OAK and RealSense drivers not run on a camera |
| BYO-2, the capability vocabulary and typed settings | on main (`066f570f`); its own CI run was cancelled by later pushes; proven by the first green run on a later commit |
| V3, the viewer component and the standalone page | on main (`87ab13fc`, its import-check regression fixed in `984a8f74`); page test passes locally; drawn from a fake 64x48 camera only |
| V4a, the Workshop app, read only (Inventory, Sensors by kind, sensor page, Drivers) | on main (`7e5a8275`); main's CI green on it (attempt 2: the first failed installing Chromium, a 403 from Microsoft's package repository) |
| V4b, the live unit page, generated controls, presets, the stale check, Plug it in | on main (`2a6f181a`); its CI running when this was written |
| V5a, local recordings | being built |
| V6, V7 (learning aids, detection) | next |

Each step is gated locally (`make ci-fast`, or the targets that cover it) and pushed to main with
no pull request (the operator, 2026-12-16).

## Needs you at the laptop

1. **The OAK through our own reader, on the Mac.** The first time the `oak` driver touches a
   camera; its `CHECK` lines (firmware field, hub guess, frame shapes, baseline units, IMU query,
   filter names) need what the camera says. With the OAK on the hub, its own cable:

   ```sh
   cd ~/robotics-lab && git checkout main && git pull
   cd libs/sensor && uv sync --extra oak
   uv run outpost-sensor drivers
   uv run outpost-sensor list
   uv run outpost-sensor serve --device oak --name oak1 --ws-port 8765 --control-port 8766 --start depth,color
   ```

   Then, in a second terminal, our own viewer page:

   ```sh
   cd ~/robotics-lab/libs/sensor
   uv run outpost-sensor view --port 8080 --ws ws://127.0.0.1:8765 --control 127.0.0.1:8766
   ```

   and open <http://127.0.0.1:8080> in the browser: depth, colour, the point cloud, the stats and
   the device header. Paste the output of `drivers` and `list`, of `serve` and `view` if they fail,
   and a screenshot of the page. Ctrl-C stops each.

   **Then the Workshop itself** (V4b), with the same reader still running, in place of `view`:

   ```sh
   mkdir -p ~/workshop-state && cp ~/robotics-lab/apps/workshop/tests/fixtures/units.json ~/workshop-state/units.json
   cd ~/robotics-lab/apps/workshop && uv sync --frozen
   uv run outpost-workshop serve --port 8090 --units ~/workshop-state/units.json --state ~/workshop-state --reader oak1=127.0.0.1:8766/8765
   ```

   and open <http://127.0.0.1:8090>: Inventory (your two cameras), Sensors by kind, Discover (the
   OAK found as your unit `OAK-1`), and `OAK-1`'s page: live view, settings generated from what the
   camera declares, presets, and the stale check. Expect the stale check to say the calibration
   changed whatever the camera holds: the sample units file keeps the hash of the saved calibration
   file, and the reader hashes the calibration in its own canonical form, so the two never match. A
   unit added through Discover keeps the reader's hash and is checked properly; the sample file is to
   be regenerated from the reader's hash (a known gap, fixed in the build).

   A Foxglove-compatible viewer also works on `ws://localhost:8765`, but our server speaks only
   the subprotocol `foxglove.sdk.v1`, so a client offering only `foxglove.websocket.v1` is refused
   (not checked against Lichtblick).
2. **The D435f, when the X3 is reachable again.** Its Python binding has no Mac build, so its first
   run is on the X3: plug it into the X3 and say so; the commands are the same with
   `--extra realsense` and `--device realsense`.

## Decisions, none blocking

0. **Your recordings folders**, when convenient: the folder on your external disk for sensor
   recordings on the Mac and on the X3, to set in each machine's configuration (RFC-0042 section
   3.5, "Where sensor streams are written"). Until then recordings go to the default folder in the
   machine's state folder.

1. **Intel's USB vendor id on the D435f's page.** Its `match` has the product id `0B07` and no
   vendor id, because `8086` is written nowhere in the repository. Add it (with a source), or leave
   it out.
2. **RFC-0046** (bring your own sensor) is Proposed. To be put for acceptance once BYO-2 has run
   against a real camera.
3. **The remote entrance** (ADR-0042, open): when a page and a camera are on different machines,
   pages reach readers through one encrypting entrance: Caddy (automatic certificates, a new
   dependency) or a small forwarder of our own. Not needed while everything runs on one machine.
4. **The mockup's Viewer board**: show a "declared by this camera" panel (capabilities and
   settings from the declaration) in place of OAK-flavoured settings. Optional.

## Decided while you were away (veto if you disagree)

- **The page's protobuf decoder** (V3, 2026-12-16): protobufjs's single-file build cannot read the
  schema the reader advertises (`fromDescriptor` lives in a separate CommonJS file). Taken instead:
  protobufjs 7.5.4's own prebuilt ES-module build from jsDelivr, vendored unchanged under
  `libs/web/vendor/npm/` with its licence and sha256s, loaded through an import map. No decoder code
  of ours. The alternatives were a small converter of our own, wrapping the CommonJS file, or the
  protocol's JSON encoding (a third more bytes for images).

## Answered (kept for the record)

- 2026-12-16: the viewer first; the Workshop in parallel with B2, D and E, integrated later; the
  Mac first while travelling, the operator running the commands; no pull requests; merge to main
  when the gate passes; all dependencies of the build plan approved; in-process drivers the
  repository's own, outside drivers as separate programs; device specifics declared in a
  vocabulary for every kind.

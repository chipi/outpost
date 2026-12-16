# The Workshop: what is waiting on the operator

**What this is:** the running list of what the Workshop's build needs from the operator, kept by
the session building it ([the build plan](WORKSHOP-BUILD-PLAN.md)) while the operator travels.
Newest state first; an item leaves the list when it is answered. Last updated 2026-12-16.

## Where the build is

| Step | State |
| --- | --- |
| V1, the open sensor catalog | on main (`de61673e`); CI green |
| V2, the sensor reader | on main (`de61673e`); CI green; the OAK and RealSense drivers not run on a camera |
| BYO-2, the capability vocabulary and typed settings | on main (`066f570f`); its CI running when this was written |
| V3, the viewer component and the standalone page | being built on `workshop-mvp` |
| V4 to V7 (the Workshop app, local recordings, learning aids, detection) | next, in that order |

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

   Paste the output of `drivers` and `list`, and of `serve` if it fails. To see it: a
   Foxglove-compatible viewer on `ws://localhost:8765` (Lichtblick for the Mac, or Foxglove's web
   app); once V3 is on main, `outpost-sensor view` replaces that (its commands will be added here).
2. **The D435f, when the X3 is reachable again.** Its Python binding has no Mac build, so its first
   run is on the X3: plug it into the X3 and say so; the commands are the same with
   `--extra realsense` and `--device realsense`.

## Decisions, none blocking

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

## Answered (kept for the record)

- 2026-12-16: the viewer first; the Workshop in parallel with B2, D and E, integrated later; the
  Mac first while travelling, the operator running the commands; no pull requests; merge to main
  when the gate passes; all dependencies of the build plan approved; in-process drivers the
  repository's own, outside drivers as separate programs; device specifics declared in a
  vocabulary for every kind.

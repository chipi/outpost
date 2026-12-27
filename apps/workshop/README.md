# apps/workshop

The Workshop ([RFC-0042](../../docs/rfc/RFC-0042-the-workshop.md),
[PRD-007](../../docs/prd/PRD-007-workshop.md)). Built so far (V1, V4a, V4b and V5a of the [build
plan](../../docs/wip/WORKSHOP-BUILD-PLAN.md)): the schemas, and an app with an API
([`CONTRACT.md`](CONTRACT.md)) and pages: Projects, My devices, Sensors (by kind), a sensor page, Drivers,
Find devices ("plug it in"), and a unit's page with the live viewer, controls drawn from the reader's
declaration, presets and the stale check; and Record, Snapshot, the unit's runs read through the
Observatory and opened there (V5b; V5a had a list of the reader's recordings and a replay beside the
live view). Its only writes are the units file (a unit the operator accepts),
presets in its state folder, and a draft page made verified (Promote: the page's `status` and
`verified` and the check file beside it, in the page's own catalog folder; you commit it): a
recording is a run the reader writes under the data folder, with the header the Workshop builds.

`outpost_workshop` imports `runfile` (since 2026-12-21, to read the lab's one installation file) and
nothing else of the repository's, and not `runfile`'s truth modules. It depends on `runfile` by
path, which brings `mcap`, `protobuf` and the Foxglove schemas: it is no longer standard library only.

## Deployed

Since 2026-12-21 the deploy starts it by default beside the Observatory and Mission Control
(`scripts/deploy.py`, [the deploy notes](../../docs/wip/DEPLOY.md); the Observatory forwards
`/workshop/` to it): `apps/workshop/Dockerfile` and `apps/workshop/compose.yml`, on the host's
network because it serves loopback only, with the installation's folders mounted at the same paths
and the private catalog passed as `--catalog`. `make test-workshop-image` builds the image and
checks it. **Run:** the stack with the Workshop was deployed to `svc-1` on 2026-12-23 and 2026-12-24
(`DEPLOY PASS`, the handovers of those days); no real reader has run behind it.

## Run it

On the Mac (or any machine with a checkout), with the repository's sensor pages and a units file:

```sh
cd apps/workshop && uv sync --frozen
uv run outpost-workshop serve --port 8765 --units tests/fixtures/units.json --state ~/workshop-state
```

The sample units file is `tests/fixtures/units.json` (the D435f and the OAK-D Lite on the desk); a
real one is the Workshop's, per machine: the installation's `units`, else
`<data>/state/workshop/units.json` (RFC-0043 section 3.3).
Open <http://127.0.0.1:8765/>. `--port 0` picks a free port and prints it. It listens on loopback
only and has no default port. `--units` and `--state` are optional since 2026-12-21: without them
the units file is the installation's `units`, else `<data>/state/workshop/units.json` (made empty
when the Workshop starts if it is missing; a units file you name that is missing is refused), and
presets are kept in `--state DIR`, default `<data>/state/workshop`, as `presets/<sha256>.json`.
`--sensors DIR` names the **shared** catalog's folder of pages (default:
the repository's `sensors/`); your own pages live in the private catalog (below). Accepting a unit
in Find devices rewrites the `--units` file, so
give a copy of the fixture, not the checked-in one, if
you try that.

**With a camera, on the Mac: two commands.** The reader owns the camera; the Workshop talks to it.

```sh
# 1. the reader (libs/sensor): the browser face on 8788, the control seam on 8787, streams on at once
cd libs/sensor && uv sync --frozen
uv run outpost-sensor serve --device oak --name desk --ws-port 8788 --control-port 8787 --recordings-port 8789 --start depth,color --installation ~/workshop-state/installation.json
# 2. the Workshop, told the reader's ports by the lab's installation file
cd apps/workshop && uv run outpost-workshop serve --port 8765 --installation ~/workshop-state/installation.json   # {"installation": 1, "observatory": "http://127.0.0.1:8070", "readers": {"desk": {"control": 8787, "ws": 8788, "recordings": 8789}}}
```

Without `--installation` the Workshop reads `$OUTPOST_INSTALLATION`, else
`~/.config/outpost/installation.json`, like every other program; no file there means no readers. A
Workshop file from before integration (no `"installation": 1`) is refused with that line to add.
Only the tests and one local start have run this against the new file; the real readers have not
been run against it on the operator's machines.

(`--device fake` gives a camera that needs no hardware: serial `FAKE0001`, model `FakeCam`.) Open
Find devices to have the camera offered: a new unit of a model the catalog knows is added with a label
and a place; a unit already in the inventory opens at `/units/<label>`, where the viewer, the streams,
the settings and the presets are. The page opens the reader's WebSocket (`ws://127.0.0.1:8788`)
itself; the Workshop forwards no stream, only the control requests, and it holds the reader's
controller, so a setting you change lasts until you press "Release and revert settings" or stop the
Workshop. **Recording (V5a).** On a unit's page, Record keeps the streams that are switched on, at
5 a second by default (or 10, 2, 1 or every frame), for at most 5 minutes, with the note you type;
Snapshot keeps one frame of each. Each is a **run** (RFC-0042's amendment of 2026-12-22): the
Workshop builds the run's header (key `stand/unmapped/<unit>-<UTC time>`, the unit, its sensor, the
note and the preset you applied) and the **reader** writes the run under the installation's data
folder, `<data>/runs`. Start the reader with that installation file; a recording is refused with
the reason when it has none:

```sh
uv run outpost-sensor serve --device oak --name desk --ws-port 8788 --control-port 8787 --recordings-port 8789 --start depth,color --installation ~/workshop-state/installation.json
```

A recording stops cleanly if the disk has less than 2 GB free (`--min-free-gb`). The unit page lists
"This unit's runs" (recordings, then snapshots), asked of the Observatory named by `observatory` in
the installation file (so the Workshop never opens the data folder), and **Open in the Observatory**
shows a run there. Plain files the reader recorded before are listed apart as older recordings,
with a **Replay** that plays one in a second viewer from the reader's own recordings address.

Without a reader, the Sensors page says "unknown" for the live column and why, a unit's
page says no reader has it, and Drivers says no reader is configured. Not run on a real camera.

## Catalogs: shared, private, other

Where a page lives decides who sees it ([RFC-0046](../../docs/rfc/RFC-0046-bring-your-own-sensor.md)
amendment A2). The Workshop reads three kinds of catalog and marks every model with its catalog
(`shared`, `private`, `other:<folder>`) on the Sensors and sensor pages:

- **shared:** the repository's `sensors/` (`--sensors`). Public.
- **private:** one folder, yours. Set it with `catalog` in the lab's installation file (`--installation`)
  or `--catalog DIR` for one run. Unset, it is `~/Documents/Outpost/catalog` on macOS, the XDG documents
  folder plus `Outpost/catalog` on Linux (`xdg-user-dir DOCUMENTS`, else `XDG_DOCUMENTS_DIR`, else
  `~/Documents`) and `%USERPROFILE%\Documents\Outpost\catalog` on Windows. The Sensors page shows the
  path in use (`GET /api/v1/catalogs`). The Workshop makes the **default** folder when it starts (an
  empty `sensors/` and a README); a folder you **set** that is missing is shown as an error and never
  made. Find devices' "new model" steps name this folder: a page you write there is read at once.
- **other:** the installation's `catalogs`, a list of folders (a clone of someone's published
  catalog), read-only.

```json
{"installation": 1, "catalog": "~/work/my-sensor-pages", "catalogs": ["~/clones/their-catalog"], "readers": {}}
```

A private or other catalog keeps its pages at `<folder>/sensors/<id>/sensor.json`. The same `id` in
two catalogs is refused with both files named; neither is listed. `catalog` and `catalogs` are keys
of
`runfile`'s installation file (built 2026-12-21). Keeping the private catalog as a private git repository:
[`sensors/README.md`](../../sensors/README.md).

## What is in it

- `sensorpage`: `load_sensor`, `validate_sensor`, and `catalog(root)`, which reads
  `sensors/*/sensor.json` and refuses a page whose folder name differs from its id.
- `units`: `load_units`, `validate_units` for the per-machine units file
  ([RFC-0043](../../docs/rfc/RFC-0043-sensor-profiles-and-units.md) section 3.3); pass the catalog's
  ids and a unit naming a sensor with no page is refused. A unit may carry `factory_calibration`
  (`file`, `sha256`, `read_at`). `sha256` is the reader's hash of the calibration it reads
  (canonical JSON of what `calibration.read` returns), or `null` with a `sha256_reason` when the
  reader has not read it yet; the stale check then says `not_recorded`, not stale.
- `api`, `server`, `cli`, `seam`: the app. The API lists a bad page or a bad unit with its reason
  instead of refusing the whole folder or file. `web/`: the pages, ES modules with no build step, on
  `libs/web`'s tokens and kit (ADR-0021), both themes, a phone width.

RFC-0043 is Proposed, so the schemas live here and import nothing from `libs/runfile`; at
integration they move there and the kind table (`kinds.json`, a copy of `libs/sensor`'s) and
`SENSOR_KINDS` are imported instead of copied, the installation file's `units` key replaces
`--units`, and the app is mounted at `/workshop/` behind the Observatory's origin.

## Tests

- `make test-workshop`: the schemas and the app's API, its loopback and no-default-port rules and
  its errors, over a temporary sensors folder and units file, with a fake reader on the control
  seam (and its recordings, served by byte range).
- `make test-workshop-pages`: the pages in headless Chromium, both themes and 390 px, against a
  reader over the fake device (the Observatory's Playwright; in `ci`, run by the CI pages job,
  and not in `ci-fast`), including a recording of 3 s, its listing, its replay and the files read
  with the `mcap` package, the RPLIDAR C1 (below) behind a real reader over the fake C1, and the
  iPhone (below) behind a real reader over the phone simulator.

## The RPLIDAR C1

The C1 is at the same level as the depth cameras, by the same code: Find devices offers it (and says
how the driver found it: the USB ids are a candidate filter, not an identity), its unit page draws
the scan, says it declares no settings (so no preset), says a scan has nothing to hold, records and
snapshots it, and keeps the stale check to the firmware (the C1 has no calibration); its sensor
page is compared and promoted from `outpost-sensor check --device rplidar --serial PORT --report
FILE`. What differs from a camera and why is the table in
[`CONTRACT.md`](CONTRACT.md) ("The RPLIDAR C1 at the desk"). Built against the fake C1; the first
real run, on the Mac and then the X3, is the operator's.

## The iPhone

The iPhone 15 Pro is at the same level, by the same code. A phone has no USB to look at, so the
Workshop learns it from a reader the operator starts at its address, `outpost-sensor serve
--device iphone --serial HOST:PORT`, named in the installation file like any reader; Find devices
offers it and says the address was named, not found. Its unit page draws colour, depth, the IMU
and the pose (the pose panel states that only `normal` tracking is published), says it declares
no settings (so no preset), keeps Hold and the numbers (it has a depth stream), records the five
channels, and keeps the stale check to the OS version (the phone has no calibration); its sensor
page is compared and promoted from `outpost-sensor check --device iphone --serial HOST:PORT
--report FILE`, with no fact naming a term, so nothing is compared. The table is in
[`CONTRACT.md`](CONTRACT.md) ("The iPhone at the desk"). Built against the phone simulator; no
app and no phone exist yet.

Not run or covered: a real camera, the Mac, a reader on another machine.

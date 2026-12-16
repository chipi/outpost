# apps/workshop

The Workshop ([RFC-0042](../../docs/rfc/RFC-0042-the-workshop.md),
[PRD-007](../../docs/prd/PRD-007-workshop.md)). Built so far (V1 and V4a of the [build
plan](../../docs/wip/WORKSHOP-BUILD-PLAN.md)): the schemas, and a read-only app with an API
([`CONTRACT.md`](CONTRACT.md)) and four pages: Inventory, Sensors (by kind), a sensor page, Drivers;
a unit's page shows its record and says its live view comes in V4b.

Standard library only; `outpost_workshop` imports nothing of the repository's.

## Run it

On the Mac (or any machine with a checkout), with the repository's sensor pages and a units file:

```sh
cd apps/workshop && uv sync --frozen
uv run outpost-workshop serve --port 8765 --units tests/fixtures/units.json
```

The sample units file is `tests/fixtures/units.json` (the D435f and the OAK-D Lite on the desk); a
real one is the Workshop's, per machine, in the installation's state folder (RFC-0043 section 3.3).
Open <http://127.0.0.1:8765/>. `--port 0` picks a free port and prints it. It listens on loopback
only and has no default port. `--sensors DIR` names another folder of pages (default: the
repository's `sensors/`).

To see a camera's kinds as live, start a sensor reader (`outpost-sensor serve`, `libs/sensor`) and
give its control seam: `--reader desk=127.0.0.1:<control-port>` (several, comma separated). Without
one, the Sensors page says "unknown" for the live column and why, and Drivers says no reader is
configured.

## What is in it

- `sensorpage`: `load_sensor`, `validate_sensor`, and `catalog(root)`, which reads
  `sensors/*/sensor.json` and refuses a page whose folder name differs from its id.
- `units`: `load_units`, `validate_units` for the per-machine units file
  ([RFC-0043](../../docs/rfc/RFC-0043-sensor-profiles-and-units.md) section 3.3); pass the catalog's
  ids and a unit naming a sensor with no page is refused. A unit may carry `factory_calibration`
  (`file`, `sha256`, `read_at`).
- `api`, `server`, `cli`, `seam`: the app. The API lists a bad page or a bad unit with its reason
  instead of refusing the whole folder or file. `web/`: the pages, ES modules with no build step, on
  `libs/web`'s tokens and kit (ADR-0021), both themes, a phone width.

RFC-0043 is Proposed, so the schemas live here and import nothing from `libs/runfile`; at
integration they move there and `SENSOR_KINDS` is imported instead of copied, the installation
file's `units` key replaces `--units`, and the app is mounted at `/workshop/` behind the
Observatory's origin.

## Tests

- `make test-workshop`: the schemas and the app's API, its loopback and no-default-port rules and
  its errors, over a temporary sensors folder and units file, with a fake reader on the control
  seam.
- `make test-workshop-pages`: the pages in headless Chromium, both themes and 390 px, against a
  reader over the fake device (the Observatory's Playwright; in neither `ci-fast` nor `ci` yet).

Not run or covered: a real camera, the Mac, a reader on another machine.

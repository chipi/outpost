# apps/workshop

The Workshop ([RFC-0042](../../docs/rfc/RFC-0042-the-workshop.md)). What exists now is the
schemas only, in `outpost_workshop`, standard library only:

- `sensorpage`: `load_sensor`, `validate_sensor`, and `catalog(root)`, which reads
  `sensors/*/sensor.json` and refuses a page whose folder name differs from its id.
- `units`: `load_units`, `validate_units` for the per-machine units file
  ([RFC-0043](../../docs/rfc/RFC-0043-sensor-profiles-and-units.md) section 3.3); pass the
  catalog's ids and a unit naming a sensor with no page is refused. A unit may carry
  `factory_calibration` (`file`, `sha256`, `read_at`).

RFC-0043 is Proposed, so the schemas live here and import nothing from `libs/runfile`; at
integration they move there and `SENSOR_KINDS` is imported instead of copied.
`tests/fixtures/units.json` is an example; the real units file is in the Workshop's state folder.

The app itself (the process, its API, the viewer) comes in V4.

Tests: `uv run --frozen python -m unittest discover -s tests -v`.

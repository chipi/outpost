# The Workshop's contract

**Contract number: 1** (the `X-Workshop-Contract` header on every answer). Status: built in step V4a
of the [Workshop build plan](../../docs/wip/WORKSHOP-BUILD-PLAN.md). This is seam 21 of
[RFC-0042](../../docs/rfc/RFC-0042-the-workshop.md) section 3.3, read-only. **Not built:** the
Workshop's MCP server, any write (units are not added, proposals are not made), the unit's live page
with the viewer and the controls, discovery (RFC-0046 section 3.5), the confirmation of a unit by
serial, calibration and firmware checks (all V4b), and the `/workshop/` mount behind the
Observatory's origin and the installation file's `units` key (integration).

## The process

```sh
outpost-workshop serve --port P --units PATH [--sensors DIR] [--reader NAME=HOST:PORT,...] [--host 127.0.0.1]
```

- Standard library only; it imports nothing of the repository's. It runs from a checkout: it finds
  `libs/web` and the default `sensors/` from its own location.
- **Loopback only.** `--host` takes a loopback address and refuses any other with exit code 2; the
  readers it is told about are loopback too. **No default port:** `--port` is required, `0` asks the
  system for a free one, and the chosen one is printed as `workshop: http://127.0.0.1:<port>/`.
- `--units` is the units file (RFC-0043 section 3.3). The installation file's `units` key replaces
  the flag at integration, when `runfile` holds the schema. `--sensors` is the sensor pages' folder
  (default: the repository's `sensors/`).
- Everything is read at the request: a page added to the folder or a unit added to the file shows
  without a restart. Nothing is stored or cached.
- A `Host` header that is not this server's own address is refused `403` (DNS rebinding).

## The API, `/api/v1`

Only `GET`; any other method is `405`. JSON, UTF-8.

| Route | Answer |
| --- | --- |
| `/sensors` | `{sensors: [{id, name, maker, kinds, driver, match, stage, revision, facts}], problems: [{folder, reason}]}`. `stage` is `{n, name, of}`: the furthest of RFC-0042's eight onboarding stages, **computed, never stored**; `1` "listed" for every valid page today, the rest needing sessions that do not exist. A folder that is not a valid page is in `problems`, with the reason, and does not hide the others. `sensors/benches` is not a model |
| `/sensors/{id}` | `{sensor, stage, kinds, units}`: `sensor` is the page as validated (RFC-0043 section 3.2, with RFC-0046's `driver` and `match`), `units` the labels of that model's units. `404` for an id without a valid page (the reason, when its page is refused) |
| `/units?q=&kind=&maker=&where=&status=` | `{units, total, facets}`. A unit: `{label, sensor, sensor_name, maker, kinds, where_kind, where, since, status, badge, serial, firmware, problems}`. `q` words must all appear in the label, sensor, maker, serial or place; the facets filter on `kind`, `maker`, `where_kind` and the unit's `status`. `facets` counts all the units, by `kind`, `maker`, `where` and `status`. `badge` is the shared status vocabulary's word for it (`libs/web/status.js`) |
| `/units/{label}` | `{unit, record, history, calibration}`: the row above, the record as the file holds it, the history with `where` as words, the calibration entries with their evidence counts |
| `/kinds?owned=1` | `{kinds: [{kind, maturity, models, units}], owned_only, problems}`: every kind of the vocabulary (`outpost_workshop.sensorpage.SENSOR_KINDS`), or with `owned=1` only those with a unit |
| `/drivers` | `{configured, note, readers, installed}` |
| anything else under `/api/v1` | `404` |

**A unit is never dropped.** A unit that names a sensor with no page, or that fails the units
schema, is listed with `problems` (the reasons, each naming the unit) and `badge: "alert"`; the
others are unaffected. A units file that cannot be read at all is `500 units_unreadable`.

**Maturity** (`/kinds`): four columns, each `{value, why}`, `value` `true`, `false` or `null`
(unknown), `why` always said:

| Column | Computed from |
| --- | --- |
| `live` | `true` when a configured reader's `streams.list` offers a stream of the kind. Otherwise `null`: the Workshop does not import `outpost_sensor`, and the kinds an installed driver declares are in its class, so a kind no reader offers is **unknown**, not false. `why` says which reader, or that none is configured, or that none answered |
| `recorded` | `false`: nothing records a stream yet (V5a) |
| `simulated` | `false`: no `libs/sensorsim` adapter exists (RFC-0042 section 3.6) |
| `benched` | `true` when `<sensors>/benches/<kind>/` holds a `*.json` bench file |

**Readers** (`/drivers`, and `live`): for each `--reader NAME=HOST:PORT` the Workshop opens a short
connection to the reader's control seam
([`libs/sensor/CONTRACT.md`](../../libs/sensor/CONTRACT.md)), asks `hello`, `devices.list` and
`streams.list`, and closes it; it never takes the controller. A reader that does not answer is
listed `reachable: false` with the reason. `installed` is the entry points of the `outpost-sensor`
distribution read with `importlib.metadata` (names only), or why there are none. With no reader,
`configured` is `false` and `note` says so.

### Errors

Every error is `{"error": {"code", "message"}}`:

| Status | `code` | When |
| --- | --- | --- |
| 403 | `bad_host` | the `Host` header is not this server's |
| 404 | `not_found` | no such API route, sensor, unit or file |
| 405 | `method_not_allowed` | not `GET` |
| 500 | `units_unreadable` | the units file is missing, not JSON, or not an object |
| 500 | `internal` | a fault of the Workshop's; the message carries a log id |

## The pages

| Path | Page |
| --- | --- |
| `/` | Inventory: the units, searched and faceted by `/units` |
| `/sensors` | Sensors: the catalog by kind, from `/kinds`; "Kinds I own" asks `?owned=1` |
| `/sensors/{id}` | a sensor page: driver and match, the facts (value, unit, quote, source, locator), documents, settings, units |
| `/drivers` | Drivers: the readers and what they say |
| `/units/{label}` | a unit's record; it says the live view comes in V4b and draws no viewer |
| `/web/{file}` | the pages' own files |
| `/lib/...` | `libs/web`, by allowlist: `tokens.css`, `ui.css`, `fonts/`, `status.js`, `brand.js`, `motion.js` |

The pages use root-absolute paths (`/api/v1`, `/web`, `/lib`); the `/workshop/` mount behind the
origin comes at integration. They draw what the API returns and compute nothing (ADR-0005).

## Hooks for V4b

The unit's page has its `Live view` section and a unit's reader is not yet named by the units file;
V4b adds the reader to the unit, the controller methods and discovery on this same API, as new
routes and fields (additive: contract 1 stays).

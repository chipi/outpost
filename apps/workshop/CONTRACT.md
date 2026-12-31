# The Workshop's contract

**Contract number: 1** (the `X-Workshop-Contract` header on every answer). Status: built in steps
V4a, V4b, V5a and V6 of the [Workshop build plan](../../docs/wip/WORKSHOP-BUILD-PLAN.md). This is
seam 21 of [RFC-0042](../../docs/rfc/RFC-0042-the-workshop.md) section 3.3. V4a was read-only;
**V4b added, and the number stays 1 because every change is additive:** the routes
`/units/{label}/live`, `/discover`, `/presets` and the three POSTs below, the `--state` flag and
the readers' `ws` and `recordings` ports in `--installation`. **Integration step (a), built
2026-12-21, is additive too, and the number stays 1:** `--units`, `--state` and `--installation`
are optional, and the installation file is the lab's one (`runfile.installation`, below). **The
Inventory step (2026-12-22) is additive too, and the number stays 1:** `/units` takes `sort`,
`dir`, `limit`, `offset` and `sensor` and answers `matched`, `facets_matching`, `kind_words`, a
`live` word per unit and `checked_at`; a sensor's `pictures` are served by
`/sensors/{id}/pictures/{name}`; the kind table gives each kind a `short` word and an `icon`. **The
Sensors step (2026-12-22) is additive too, and the number stays 1:** `/sensors` takes `q`, `kind`,
`status`, `catalog`, `sort`, `dir`, `limit` and `offset` as `/units` does, and answers each model's
`units`, `total`, `matched`, `facets`, `facets_matching`, `kind_words`, `page` and `pages`. **The
mockup gaps (2026-12-22) are additive too, and the number stays 1:** `/units` takes `live` (the
readers' last check, never asked in the request) and counts it in `facets` and `facets_matching`;
`/sensors` takes `maker` and counts it; a sensor's answer has `counts` and `kind_words`; each kind
of `/kinds` has `short`, `icon` and `counts`. The Workshop writes three things and nothing else:
the units file (a unit the operator accepts), presets in its state folder, and, when a person
promotes a draft page (CAT-4, "Promote" below), that page's `status` and `verified` and the check
file beside it, in the page's own catalog folder; it never writes a robot profile or any other part
of a sensor page. **V5a adds no write of its own:** Record and Snapshot are the reader's (since V5b
it writes a run under the data folder, with the header the Workshop builds; before, a file in its
own recordings folder), the Workshop passes the calls; the reader serves its older plain files
itself (ADR-0042 decision 5), and the Workshop only gives the page the address. The unit's runs are
read through the Observatory's API. **Training projects (2026-12-27, RFC-0059 step P1) are additive
too, and the number stays 1:** the routes under `/projects`, two pages, and "Training projects"
below; the Workshop gains one more thing it writes, a project's event file in its state folder.
**The MCP server (2026-12-23) is built, read only** ("The MCP
server" below). **Not built:** proposals, a drafted catalog page (discovery shows the steps and
calls no agent), and the confirmation of a unit by serial beyond the matching `live` and `discover`
do. The `/workshop/` mount behind the Observatory's origin is built (2026-12-21: the Observatory
forwards it and checks Host and Origin, `apps/observatory/CONTRACT.md`). **Starting the Workshop in
a deploy is built (2026-12-21) and has run:** `scripts/deploy.py` lays it over the
repository's compose files as the third container, with the Observatory's `OBSERVATORY_WORKSHOP`
and `OBSERVATORY_HOSTS`; the stack with the Workshop was deployed to `svc-1` on 2026-12-23 and
2026-12-24 (`DEPLOY PASS`, [the handovers](../../docs/wip/HANDOVER-2026-12-23.md)); that container
has never run a real reader (below).

## How it is deployed

The operator, 2026-12-21: "We should by default start all 3 apps" (RFC-0042 and ADR-0038 amended).
`scripts/deploy.py up --commit <sha>` ([the deploy notes](../../docs/wip/DEPLOY.md)) starts it
beside the Observatory and Mission Control, from `apps/workshop/Dockerfile` (image
`workshop:<sha12>`; `libs/runfile`, `libs/web` and the repository's `sensors/` sit beside the app as
in a checkout, which is where the Workshop finds them), on the host's network as `outpost-workshop
serve --port 8075 --catalog <the private catalog>`, as the deploying user's UID and GID. It serves
loopback only and answers only a loopback `Host`, so it cannot sit behind a published port:
`apps/workshop/compose.yml` is on the host's network too. Its mounts are the installation's, at the
same paths: the installation file (read only), the state folder (`layout.workshop`), the folder of a
`units` file outside it, the private catalog (the installation's `catalog`, else the Workshop's own
default folder, worked out by the deploy on the host), each of `catalogs` (read only) and, when the
installation has a `gateway`, its `key_file` (that file alone, read only, never its folder; the
deploy refuses a file that is missing, not mode 0600 or stricter, or not the deploying user's, a dry
run too); no
recordings folder and no data folder (it reads runs through the Observatory, and, with no data
folder, it offers no Label: W1c's datasets live there; a data folder is one with a `runs/`
folder in it, see the Label route below). It has no health
route: its container's health check is `GET /api/v1/catalogs`,
which reads the catalogs' files and asks no reader. It ends cleanly on SIGTERM. The Observatory
forwards `/workshop/` and answers it only to its own Host names (the deploy's `--host-name`). **Not
run:** a real reader behind it; the unit tests and `make test-deploy` use stand-ins, and the
deploys of 2026-12-23 and 2026-12-24 passed their smoke with the Workshop's pages in it.

## The process

```sh
outpost-workshop serve --port P [--units PATH] [--state DIR] [--sensors DIR] [--lessons DIR] [--catalog DIR] [--installation PATH] [--host 127.0.0.1]
```

- It imports `runfile` (since 2026-12-21: it reads the lab's installation file through
  `runfile.installation` and the layout through `runfile.layout`) and nothing else of the
  repository's; `make check-boundaries` refuses `runfile.truthcopy`, `runfile.scenefile` and
  `runfile.scenemap`. `apps/workshop` depends on `runfile` by path, which brings `mcap`, `protobuf`
  and the Foxglove schemas: it is no longer standard library only. It runs from a checkout: it
  finds `libs/web` and the default `sensors/` from its own location.
- **Loopback only.** `--host` takes a loopback address and refuses any other with exit code 2; the
  readers it is told about are loopback too. **No default port:** `--port` is required, `0` asks the
  system for a free one, and the chosen one is printed as `workshop: http://127.0.0.1:<port>/`.
- `--units` is the units file (RFC-0043 section 3.3). Optional since 2026-12-21: without it the
  units file is the installation file's `units` key, else `<data>/state/workshop/units.json`
  (`runfile.layout.units`). A default units file that is missing is made empty when the Workshop
  starts (`units: made an empty units file PATH`); a units file that is **named** (`--units` or the
  installation's `units`) and missing is refused. `--sensors` is the **shared** catalog's
  sensor pages folder (default: the repository's `sensors/`); it keeps that name and meaning, and the
  other catalogs are named by the installation (below). `--lessons` is the lessons folder (RFC-0049;
  default: the repository's `lessons/`); a folder that is not one is refused with exit code 2. The
  lesson routes and a sensor's `lessons` and `checks` read it at the request (below).
- **Catalogs** (RFC-0046 amendment A2 and A3, CAT-3). The Workshop reads the shared catalog
  (`--sensors`), the private catalog (one folder) and other catalogs (a list of folders). The two
  last are keys of the **lab's installation file** (`--installation`, below; built into `runfile.installation`
  2026-12-21, RFC-0046 A8): `catalog`, the private folder, and `catalogs`, a list of other folders
  (`~` is the home, a relative path is relative to the file's folder). `--catalog DIR` overrides
  `catalog` for one run.
  A private or other catalog keeps its models at `<folder>/sensors/<id>/sensor.json`, as the
  repository does.
  - **The default private folder** (no `--catalog`, no `catalog`): macOS `~/Documents/Outpost/catalog`;
    Linux the documents folder plus `Outpost/catalog`, the folder being what `xdg-user-dir DOCUMENTS`
    prints if that tool is installed (and does not answer the home folder), else the
    `XDG_DOCUMENTS_DIR` environment variable, else `~/Documents`; Windows
    `%USERPROFILE%\Documents\Outpost\catalog`.
  - **The Workshop creates the default folder, and only the default,** when it starts, with an empty
    `sensors/` and a `README.md` saying what it is (a private catalog, possibly a git checkout of a
    private repository, nothing in it shared), and prints `catalog: made the private catalog PATH`.
    A folder that was **set** (`--catalog`, `catalog`, an entry of `catalogs`) and is missing, or is
    there with no `sensors/` folder, is never created: it is a visible error (`problems` of
    `/sensors`, `/kinds` and `/catalogs`, and the Sensors page).
- `--state` is the Workshop's state folder, created on the first write. Optional since 2026-12-21:
  the default is `<data>/state/workshop` (`runfile.layout.workshop`). It holds `presets/<sha256>.json`.
  The units file stays where `--units`, the installation's `units` or the layout says.
- `--installation PATH`: the lab's one installation file, which names the readers (ADR-0042 decision
  3:
  addresses come from the installation, not a flag). Optional since 2026-12-21: without it the
  Workshop reads `$OUTPOST_INSTALLATION`, else `~/.config/outpost/installation.json`, like every other
  program; no file there means no readers, and a **named** file that is missing is an error. The file
  is `runfile.installation`'s, JSON, `{"installation": 1, "readers": {NAME: {"host"?, "control", "ws"?,
  "recordings"?, "ws_public"?, "recordings_public"?}}, "observatory"?: URL, "units"?: FILE,
  "catalog"?: DIR,
  "catalogs"?: [DIR]}`;
  `runfile` checks
  its shape. A Workshop file from before integration (no `"installation": 1`) is refused with the
  line to add. `control` is the reader's control seam, which the Workshop asks and
  controls; `ws` its browser face (the Foxglove WebSocket) and `recordings` the port its own
  recordings server listens on (`outpost-sensor serve --recordings-port`), which **the page opens
  itself** (`ws://HOST:WS`, `http://HOST:RECORDINGS/`; ADR-0042 decision 5: no app forwards
  streams, and the Workshop forwards no recording). Without `ws` and `recordings` the page has no
  stream and no replay for that reader. `host` defaults to `127.0.0.1`; `runfile` refuses a name
  twice, a port out of
  range or an unknown key, and the Workshop refuses a reader host that is not loopback.
  The flag `--reader` is **removed** and refused with a message that names this file.
- `URL` (the file's `observatory`) is the Observatory the unit page reads a unit's runs from
  (`/units/{label}/runs`, below): in the deploy `http://127.0.0.1:8070`, which the Workshop's
  container reaches on the host's network. Unset, the route says no Observatory is named.
- The file has **no top-level `recordings` key** (removed 2026-12-22, RFC-0042's amendment A6): a
  sensor recording is a run, written under the data folder's `runs`. A file that still has it is
  refused by every app with the line to delete, and `readers.<name>.recordings` (a port) stays. The
  Workshop no longer compares a recordings folder with each reader's own: `live`'s `reader` has no
  `recordings_folder`.
- Everything is read at the request: a page added to the folder or a unit added to the file shows
  without a restart. Nothing is cached.
- A `Host` header that is not this server's own address is refused `403` (DNS rebinding).

## The API, `/api/v1`

`GET` reads; the `POST`s below are the only writes (and the reader proxy); any other method is
`405`. A refusal sent before the body is read (`405`, `403 bad_host`, `403 bad_origin`) closes the
connection. JSON, UTF-8. A `POST` must be `application/json` (`415` otherwise, which also keeps a
cross-origin page from sending one without a preflight), its `Origin` when present must be the
Workshop's own (`403 bad_origin`), and its body is at most 1 MiB (`413`).

| Route | Answer |
| --- | --- |
| `/catalogs` | `{catalogs: [{catalog, path, sensors, default, error, models}], problems}`: each catalog read (`shared`, `private`, `other:<folder>`), its folder, its sensors folder, whether it is the default private folder, why it cannot be read (`error`, else `null`) and how many models it gives. This is where the private catalog's path in use is shown, on the Sensors page too |
| `/sensors?q=&kind=&status=&catalog=&maker=&sort=&dir=&limit=&offset=` | `{sensors: [{catalog, id, name, maker, kinds, driver, match, stage, revision, facts, status, badge, pictures, units}], problems: [{folder, reason, catalog}], total, matched, limit, offset, page, pages, facets, facets_matching, kind_words}`. `picture_ground` (additive 2026-12-27, on `/units` rows too) is how the first picture is set: `cut`, `paper` or `dark` (the page's `pictures[].ground`, `cut` when it names none), null with no picture. **Order, filter and paging (additive, as `/units`):** `q` words must all appear in the id, name, maker, driver, catalog or a kind's id or short word; `kind`, `status` (`verified`, `draft`, `retired`), `catalog` (`shared`, `private` or `other:<folder>`) and `maker` filter (`facets` and `facets_matching` count each, `maker` since 2026-12-22). `sort` is `name`, `maker`, `kind` (by the short word), `status` (verified, draft, retired), `catalog`, `units`, `driver` or `stage`; `dir` is `asc` (default) or `desc`; a model with no value (no driver) is last either way, equal ones in the id's order; `400 bad_request` for another. With neither `limit` nor `offset` the answer holds every model, in the folders' order unless `sort` is given (as before); with either, `limit` is 20, 50 or 100 (default 20) and `offset` a whole number, `400` for another, and `limit` is `null` when not paged. `units` is the units of the units file that name the model, `null` when the file cannot be read (the list does not fail with it). `matched`, `page`, `pages`, `facets` (by `kind`, `status` and `catalog`, all the models), `facets_matching` (each facet with every OTHER filter applied, every value listed with 0 where none would match) and `kind_words` (`{kind: {short, icon}}`) are as `/units`'s. `pictures` is the URLs of the page's pictures (below), `[]` with none. `catalog` is the catalog the page was read from. `stage` is `{n, name, of}`: the furthest of RFC-0042's eight onboarding stages, **computed, never stored**; `1` "listed" for every valid page today, the rest needing sessions that do not exist. A folder that is not a valid page is in `problems`, with the reason, and does not hide the others. `sensors/benches` is not a model |
| `/sensors/{id}` | `{catalog, counts, kind_words, sensor, stage, kinds, status, badge, pictures, picture_ground, units, lessons, checks}`: `picture_ground` (additive 2026-12-28) is the ground its first picture stands on, as `/sensors` gives it; `counts` (additive 2026-12-22) is `{facts, facts_checkable, documents, settings, settings_set}`, what the page's folds say (a fact that names a `term` is one the device can be checked on; a setting with a value is set), `kind_words` the `{short, icon}` of each of its kinds; `sensor` is the page as validated (RFC-0043 section 3.2, with RFC-0046's `driver` and `match`), `units` the labels of that model's units. `lessons` (RFC-0049, additive 2026-12-22) are the lessons that cover the sensor, `[{id, title, levels: [{id, title}]}]`, its "How it works" (`[]` with none, or with no lessons folder); `checks` are the physics checks of its facts ("Lessons", below). `404` for an id without a valid page (the reason, when its page is refused) |
| `/lessons` (RFC-0049 L-2) | `{lessons: [{id, title, levels: [{id, title}], sensors: [{id, name, href}]}], problems: [{lesson, reason}]}`: every lesson of the lessons folder in the order of `lessons/order.json` (`{"order": [id, ...]}`; a lesson it does not name follows, by id; an order that cannot be read is in `problems`), each sensor it covers with the page's name and its route `href` relative to the Workshop's root (`sensors/oak`; `name` and `href` are `null` for a sensor with no page). A lesson that cannot be read is in `problems` and hides no other. `503 no_lessons_folder` when the Workshop was started with none (a library use) |
| `/lessons/{id}?sensor=ID` (RFC-0049 L-2) | the lesson rendered with **nominal values** ("Lessons", below). `sensor` is one the lesson covers (default: the first), `400` for another. `404` for an unknown lesson, `422 lesson_unresolved` when a fact, a constant or a slot the lesson names is missing (the reason), or when an input needs a unit's calibration, stream or reading (step L-3), `503` as above |
| `/lessons/{id}/compare?sensors=a,b&z=1,2,4&dd=PX&d=PX` (RFC-0049 L-6) | the lesson's formulas for several sensors side by side ("Lessons", below). `sensors` is a comma-separated list of ids the lesson covers, each once (default: all of them); `z` the distances in metres (default `1,2,4`, up to 12); `dd` the disparity error and `d` the disparity to turn into a depth, in pixels (default: the lesson's own assumed values). `400 bad_request` for any other value, `404 no_comparison` for a lesson with no `compare` block (`echo-ranging`, `tof-zones`, `inertial`), `404 not_found`, `422 lesson_unresolved`, `503` as above. A GET route only |
| `/units?q=&kind=&maker=&where=&status=&live=&sensor=&sort=&dir=&limit=&offset=` | `{units, total, matched, limit, offset, page, pages, facets, facets_matching, kind_words, checked_at, checked_age_s}`. A unit: `{label, sensor, sensor_name, sensor_status, sensor_badge, maker, kinds, where_kind, where, since, status, badge, serial, firmware, problems, live, checked_at, pictures}`. `q` words must all appear in the label, sensor, maker, serial or place; `kind`, `maker`, `where` (the unit's `where_kind`), `status`, `live` (`live`, `stale`, `no_reader` or `offline`: the readers' last check, so none before the first) and `sensor` (a sensor page's id) filter; `status=problem` keeps the units that have a problem. `facets.live` and `facets_matching.live` count the units of each Live word (additive 2026-12-22: the header's "N stale · N without a reader", a sensor page's "N · N stale"). **Order and paging (additive):** `sort` is `label`, `sensor`, `maker`, `kind` (by the short word), `where`, `since`, `status` (ok, unsure, broken, problem) or `live` (live, stale, no_reader, offline, not checked); `dir` is `asc` (default) or `desc`; a unit with no value is last either way, equal ones in the label's order; `400 bad_request` for another. With neither `limit` nor `offset` the answer holds every unit, in the file's order unless `sort` is given (as before); with either, `limit` is 20, 50 or 100 (default 20) and `offset` a whole number, `400` for another; `limit` is `null` when not paged. `matched` is the units the filters keep, before the page; `total` all of them; `page` (from 1) and `pages` (at least 1) are the API's count. `facets` count all the units, by `kind`, `maker`, `where` and `status`. `facets_matching` counts each facet with every OTHER filter applied (so a chip shows what choosing it gives), lists every value of `facets` with 0 where none would match, and its `status` also has `problem` (a unit with a problem counts under `problem` and under its own status). `kind_words` is `{kind: {short, icon}}` for every kind of the kind table (below), what a list draws for a kind id. `badge` is the shared status vocabulary's word for it (`libs/web/status.js`). `pictures` is the URLs of the unit's sensor page pictures, relative to the Workshop's root, `[]` with none. **`live`** is the readers' last background check ("The Live column", below) |
| `/robots/{name}/picture` | the picture of a robot this machine's installation registers (its registration's `IMAGE`), looked up by name and never joined to a path: `404 not_found` for any other. A project's row gives it as `picture` (null when there is none), with `goal_measure`, the measure its goal names. GET only (additive 2026-12-27) |
| `/sensors/{id}/pictures/{name}` | the picture file, with its image type (`image/png`, `image/jpeg` or `image/webp`). `name` must be one plain file name that the page lists in `pictures[].file`, and the file must be in the page's folder (a link out of it is not followed): `404 not_found` for any other, a path, or a page with no such picture. GET only |
| `/units/{label}` | `{unit, record, history, calibration}`: the row above, the record as the file holds it, the history with `where` as words, the calibration entries with their evidence counts |
| `/kinds?owned=1` | `{kinds: [{kind, short, icon, counts: {models, verified, units}, meaning, in_runfile, maturity, offered_now, parts, drivers, drivers_why, models, units}], owned_only, problems}`, `drivers` being the drivers that read the kind (RFC-0046 section 3.7): `[{name, status, detail, hardware, readers: [{reader, status, detail}]}]` from each running reader's `drivers.list` (`status` `ok` is installed with its SDK present; `sdk missing`, `refused`, `broken` as the reader says), plus any driver a model page of the kind names that no running reader lists (`not installed`, or `unknown` when no reader answered, with `drivers_why`); the separate-program and generic drivers (RFC-0046 BYO-5, BYO-6) are not built, so none is listed: every kind of the kind table (`outpost_workshop.sensorpage.KIND_TABLE`, "The kinds and their maturity" below), or with `owned=1` only those with a unit |
| `/drivers` | `{configured, note, summary, kind_words, readers}`: `summary` is `{readers, answered, not_answering, devices}` (additive 2026-12-22: the page says them and counts nothing; `devices` is the devices the readers that answered list), `kind_words` is `/units`'s (`{kind: {short, icon}}`: the chips of a reader's offers and a driver's kinds), each reader as probed (below) with `drivers`, the reader's own list from its `drivers.list` (`[{name, status, detail, api, kinds, hardware}]`), or `null` and `drivers_why` (the reader is down, or an older reader has no `drivers.list`). The Workshop reads nothing of its own environment: the drivers are the reader's |
| `/units/{label}/lego-view` (2026-12-23) | `GET`: `{view, sensor, title, facts, marks, poll}` for a unit whose page names the `lego` driver on a range, colour or touch stream (`view`: `echo`, `proximity`, `light`, `touch`); `facts` are the page's facts and the lesson's values, **each `{value, mark, unit?, why?}`** with `mark` one of `source`, `assumed`, `example`, `measured`, `derived`, `not_measured`. `POST` `{window: [{t, valid, <distance\|proximity\|reflected\|pressed>}], ...options}` (at most 5000 rows; options `temperature_c`, `speed_m_s`, `height_a_mm`, `height_b_mm`, `room_light_shift`, `loop_ms`, `debounce_ms`, and the kept readings `height_a`, `height_b`, `lights_on`, `lights_off`, `black`, `white`, `surface`, `black_again`, each `{value, spread}`) gives the view's numbers, marked: `legoview.py` is the only place they are worked out. `404 no_view` for a unit without a LEGO view, `400` for a bad body. **A unit with no serial is found live by its `where {robot, port}`**: the reader named for the robot whose gate device has a stream of the page's kind on that port; `/live`'s `reader` then also has `stream` and `matched_by: "port"`, and `stale` is `null` |
| `/units/{label}/live` (V4b) | `{label, reader, why, state, stale}`. `state` is `live`, `stale`, `offline` (no answering reader has the unit and one did not answer), `unplugged` (every reader answered and one has no device at all) or `no_reader` (none has it, no reader is configured, or the unit has no serial): the Live column's words (below) and `unplugged`, for the unit page to draw. `reader` is the configured reader whose `devices.list` has a device with this unit's serial: `{name, ws, rpc, recordings, ws_public, recordings_public, device}` (`ws_public` and `recordings_public`, additive 2026-12-23, are the installation's public `wss://` and `https://` bases of the reader, `null` with none: ADR-0042's amendment of that date; `ws` the browser face, `rpc` the proxy below and `recordings` the route above without the file name (V5a), both **relative to the Workshop's root**, `api/v1/readers/...`, so they resolve under any mount; `device` the reader's `devices.list` entry); otherwise `null` and `why` says so (no reader configured, the unit has no serial, or the serials the readers have). `stale` is the check below, or `null` with no reader |
| `/units/{label}/depth-error?width=PX&dd=PX` (2026-12-23) | the depth view's numbers of a stereo unit, from the stereo lesson's own formula (`lessonview` and `lesson.py`, nothing typed in `depthview.py`). `width` (required, a whole number of pixels from 1 to 16384) is the depth stream's width; `dd` (optional, above 0, at most 64) the disparity error in pixels, the lesson's assumed 0.125 by default. `{available, unit, sensor, lesson, width_px, formula, dd, models, calibration, range, bench}`. `dd` is `{value, unit, label: "assumed", why}`. `models` is **nominal** (`f` from the page's field-of-view fact and `width`, `B` from the page's baseline fact) and, **when the unit's calibration was read, calibrated** (`f` scaled to `width` and `B` from the unit's saved factory calibration at the paths the lesson's `depth_view` names), each `{label, f_px, B_m, error_at_1m_mm, examples: [{z_m, error_mm}] (1, 2, 4 m), evidence?}`; `f_px` and `B_m` carry their label and evidence as the lesson's values do. **`error_at_1m_mm` is the per-pixel error model: the error at Z m is that times Z squared** (`Z * Z * dd / (f * B)`). `calibration` is `{state, why, sha256}`: `read`, `not_read` (the record names no file), or `not_usable` (the file is not beside the units file, has no hash to check against, does not hash to the record's `sha256`, is not JSON, or does not hold the paths; the file name is one plain name in the units file's folder). A calibration is never used unchecked. `range` is `{near_m, far_m, near, far}`: the maker's useful range from the page's facts as the lesson's `depth_view` names them (the OAK's `stereo_ideal_range_m`, 0.8 and 12 m; the D435f's `min_z_640x480_m`, 0.175 m, **and `far_m` and `far` null: the page gives no far limit and none is borrowed**), each limit with its fact's key, quote and source. `bench` is `{role: "bench", distances_m, maker, rows}`: `maker` is `{pct, below_m, text, implied_dd_px, evidence, assumed, note}` for a page that states an accuracy (the OAK's "below 2 % below 4 m"; the implied disparity error is the lesson's, an implication and not a test) and null for one that does not (the D435f); each row `{z_m, models: {nominal, calibrated?}, maker_mm, measured_mm}` with `measured_mm` null: no bench session carries a measured number yet. `{available: false, unit, sensor, why}` (a 200) for a unit of a sensor the lesson has no `depth_view` for, or when the Workshop has no lessons folder, so a page can ask every unit; `400` for a bad `width` or `dd`, `404` for an unknown unit, `422 lesson_unresolved` for a fact the model needs that the page lacks |
| `/units/{label}/scan-view?rate_hz=HZ&points=N` (2026-12-23) | the scan view's numbers of a lidar unit, from the scanning-lidar lesson's own formulas over the page's facts (`scanview.py`, `lessonview`, `lesson.py`). `rate_hz` (optional, above 0, at most 100) is the scan stream's rate from the reader's stats; `points` (optional, a whole number from 1 to 100000) the points of a scan **when the reader gives them**. `{available, unit, sensor, lesson, step, gap_at_1m_mm, blind, range_max, range_black, along, crossing, zoom, spin}`. `step` is `{deg, text, source: "maker"\|"measured", label: "source"\|"measured", why, fact?, points?}`: **the maker's `angular_resolution_deg` unless `points` is given, then 360 degrees over it, and the answer says which** (the reader's scan is binned to 360 beams and its stats carry no point count, so today it is the maker's). **`gap_at_1m_mm` is the gap between neighbouring points at 1 m on a wall facing the sensor: the gap at d metres is that times d, and half of it is how far a feature can lie from the nearer sample (a feature narrower than the gap can hide between two points), not an error** (`2 * d * tan(step / 2)`; off the normal the gap is wider, the lesson's geometry level; the maker gives no bearing error, so the across-beam position error is not given and is not shown). `blind`, `range_max`, `range_black` and `along` are the page's facts (`blind_range_m`, `range_max_m`, `range_black_m`, `range_accuracy_mm`) as `{m or mm, label: "source", key, quote, source, read_at, locator?, page}`; `range_max` is for a white target and `range_black` for a black one, each with `target`. `crossing` is `{m, label: "derived", why}` (a calculation from the step, never `source` or `measured`): where half the spacing between samples equals the maker's range accuracy (4.77 m at the maker's step; beyond it half the spacing is larger than the ±30 mm). `zoom` is three `{id: near\|crossing\|max, d_m, along_mm, half_gap_mm, gap_mm, larger: accuracy\|spacing\|equal}` at 1 m, the crossing and the maximum range (white target). `spin` is `{maker, measured, points_per_turn, step_at_rate, gap_ratio, level, verdict, why}`: `maker` the page's 8 to 12 Hz and typical 10 Hz with the lesson's points (500, 625, 417) and steps (0.72, 0.576, 0.864 degrees), labelled source; `measured` `{rate_hz, label: "measured"}` or null; the points a turn and the step at that rate labelled **assumed** (the maker's sample rate is assumed to hold); `level` is `not_measured`, `same` (rounds to the typical rate at 0.1 Hz), **`note` (inside the maker's 8 to 12 Hz but not the typical: a note, never a warning, the operator's answer 6)** or `warning` (outside it). `{available: false, unit, sensor, why}` (a 200) for a unit the lesson does not cover; `400` for a bad `rate_hz` or `points`, `404` for an unknown unit, `422 lesson_unresolved` for a fact the lesson needs that the page lacks |
| `/units/{label}/tof-view?zones=D0,...,D63&row=N&aspect=W/H` (2026-12-23) | the zone view's numbers of a time-of-flight unit, from the tof-zones lesson's own formulas over the page's facts (`tofview.py`). `zones` (optional) is the 64 distances in mm of the latest frame, row by row, 0 for none; `row` (0 to 7) the row to draw (the nearest zone's by default); `aspect` (0.05 to 20, 16 / 9 by default) the camera image's width over its height. `{available, unit, sensor, lesson, grid, footprint, object, range_now, now, row, camera}`. `grid` is `{per_side, zones, step_deg, fov_deg, orientation}`; **`footprint.per_m_mm` is the lesson's `foot1` for 1 m, the AVERAGE over the zones along a side (`average: true`; every zone's patch if the view is rectilinear). The maker does not publish how the zones map to angle: if they are equal in angle the innermost zone's patch (`inner_per_m_mm`, `foot1_inner`, `tan(step)`, 98.5 mm; the 8-wide grid has no zone centred on the axis) is narrower and the outermost zone's (`edge_per_m_mm`, `foot1_edge`, 110.9 mm) wider, and `footprint.mapping` is `{given: false, label: "assumed", rectilinear: {per_m_mm}, equal_angle: {centre_per_m_mm, edge_per_m_mm}}`, the two bounds; a zone's patch at d metres is each of them times d**, with `examples` at 1, 3 and 4 m (`mm` the average: 103.6, 310.7, 414.2; `inner_mm`, `edge_mm`); `footprint.fov_check` is `{implied_deg, gap_deg, wider_pct, assumes: "rectilinear", diag_rectilinear_deg, diag_equal_angle_deg, nearer_to_makers_diagonal, label: "derived", why}`: the maker's 65 degree diagonal implies, for a rectilinear view, 48.5 degrees a side, 3.5 more than the 45 the footprints use, so they are good to about 9 % at most if the view is rectilinear (`implied_deg`, `gap_deg` and `wider_pct` all assume it); the 65 degrees is nearer the equal-angle diagonal (63.6) than the rectilinear one (60.7); each zone of `row` has its `width_mm` under the equal-angle assumption, from its two edge angles, and `width_rect_mm` under the rectilinear one, both ASSUMED (`row.width_label`, `row.mapping: "equal_angle"` the one drawn; `row.d_label: "measured"` is the distance's); `object` the assumed 50 mm object and the fraction of a zone it fills at 1 m (0.233, labelled assumed); `range_now.maker` the three ranges of the page (white 4000, grey 2450, white at 5 klux 1550 mm, each `source` with its fact, quote and source) with what ambient light and a grey target keep, and **`zone_status: {state: "not_given", why}`: the reader gives a distance for each zone and no status**; `now` is `{nearest_mm, farthest_mm, valid, zones, label: "measured"}` of the zones sent (null without them; all zones invalid is null distances, not 0); `row` is `{index, chosen: nearest\|asked, zones: [{i, zone, valid, d_mm, centre_mm, width_mm, width_rect_mm}], label: "assumed", d_label, width_label, mapping}`, the top view's geometry. `camera` is `{state}`: `not_recorded` (the unit has no `camera` field), `unknown_unit`, `no_field_of_view` (the camera's page has no `colour_hfov_deg`) or `ok` with `{unit, fov_deg, mount, aspect, orientation, note, quads: [{zone, d_mm, pts: [[u, v] x 4] \| null, outside}]}`: each zone's four corners in the camera image (0 to 1 each way) from a pinhole camera of that field of view looking the way the sensor does, offset by the mount recorded on the unit, **labelled with the mount's own source (measured or assumed)**. `{available: false, unit, sensor, why}` (a 200) for another sensor; `400` for a bad `zones`, `row` or `aspect`, `404` for an unknown unit |
| `/units/{label}/imu-view` (GET `?bias_dps=`, and POST `{samples, bias_dps?}`, 2026-12-23) | the inertial view's numbers of a unit, from the inertial lesson's own formulas over the page's facts (`imuview.py`). A GET gives the assumed bias (0.1 deg/s, **assumed**, changeable, at most 100) with the lesson's errors at 10, 60 and 600 s, the maker's fused figures where the page has them (the BNO085's 3.5 and 5 degrees and 0.5 degrees a minute, with the times the raw integration reaches them: 35, 50 and 420 s, **derived**), the EV3 gyro's 3 degrees within 90 and the time the assumed bias uses it up (30 s), and `panels`: for each of drift, bias, gravity, noise_bias, fusion and saturation `{state: no_data, needs}`, **every one of a BNO085 ("a BNO085 driver in libs/sensor: none exists") and an EV3 gyro ("the gyro's rate through the LEGO connector into the reader: the reader has no gyro driver") saying what it needs**. The POST computes only and keeps nothing: `samples` is 2 to 6000 rows `[t, wx, wy, wz, ax, ay, az (, qx, qy, qz, qw)]` (seconds, rad/s, m/s2) of the window the operator marked as still, time rising; **for a window that is not still, `drift`, `bias`, `noise_bias` and `gravity` are `{state: "not_still", why}` with no number**; it adds `window`, `still` (**the API judges the window first**: the length of the three axes' mean rates and the largest spread against two limits of 1 deg/s, **assumed**; `is_still`, `turned_dps`, `verdict` such as "not still: the unit turned at 28.6 deg/s during the window"), `drift` (each axis's integrated angle, at most 200 points, with the assumed line), `bias` (each axis's mean and spread, **measured**, and the headline axis's error after 1 and 10 minutes and noise walk, **derived** from the window's bias and spread: `headline.labels` and `headline.whys` say which; **`noise_measurable` false and no walk when the spread is zero: "noise not measurable: zero spread (a simulated source?)"**), `noise_bias` (when the bias outdoes the noise: `sigma^2 * period / bias^2`, null for a zero spread), `gravity` (the mean length of the acceleration against 9.80665, ok within 5 % **assumed**, a warning beyond it), `saturation` (the page's range, **null for the phone: Apple states none**, and the samples at it) and `fusion` (the angle turned by the orientation beside the gyro's rate added up, and the gap; `no_data` without an orientation). `{available: false, why}` (a 200) for a unit of another sensor; `400` for a bad window or bias, `413` beyond the body limit |
| `/units/{label}/detections-view` (GET, and POST `{width?, height?, fx?, threshold?, object_m?, boxes?, history?, model_px?, dw_px?}`, 2026-12-23) | the detections view's numbers of an OAK unit, from the detections lesson's own formulas over the page's facts (`detectionsview.py`). A GET gives the lesson's figures: `f` (the nominal focal length from the maker's 69 degree field of view at the image's width, **derived**; the lesson's 640 px, **assumed**, until the page sends the stream's), `maker` (the 2 % below 4 m, **source**), `dw` (a box edge off by 2 px, **assumed**), `near_margin` (0.1, **assumed**), `examples` (232.8, 116.4 and 58.2 px at 1, 2 and 4 m for 0.5 m) and `crossing` (where the size's error and the depth's are equal, 2.33 m). The POST computes only and keeps nothing: `width` the colour stream's width in pixels (**measured**), `fx` the device's own focal length (**measured**, with the nominal one beside it), `threshold` the camera's setting, `object_m` the operator's width in metres for each class (**assumed**: typed, not measured), `boxes` (at most 200, `{label, confidence, distance_m \| null, x0, y0, x1, y1}` in the image's pixels), `history` (at most 3000 messages `[t, [{label, confidence}]]`, oldest first) and `model_px` (the model's input size, which makes the picture's scale **measured**, else the lesson's assumed 512 over the width). It adds, for each box: `expected` (`f * S / Z`, **derived**, `no_width` or `no_depth` with a reason), `by_size` (`Z = f * S / width` with the error `Z^2 * dw / (f * S)`, **derived**), `by_depth` (the box's distance with the maker's 2 %, **source**, and `beyond_claim` past 4 m, where the maker states none), `margin` (confidence minus threshold, **derived**, `near` below 0.1; `not_given` with no threshold) and `model_width_px`; `curves` (the expected width against depth, 0.5 to 6 m, for each width typed) and `flicker` (**derived**: between two messages a class with more boxes has appeared and one with fewer has vanished; a box has no identity; `not_measured` under two messages). `{available: false, why}` (a 200) for another sensor; `400` naming the field for a bad request, `404` for an unknown unit `height` (the colour image's whole height in pixels, optional) is what the model-shape note rests on: with none, the note says the 4:3 claim rests on the model's aspect alone. |
| `/units/{label}/camera-view?width=PX&fx=PX&exposure_us=US&speed_mps=V&distance_m=Z` (2026-12-23) | the colour image view's numbers of the OAK's, the D435f's and the iPhone's camera, from the camera-image lesson's own formulas (`cameraview.py`). `width` (required) is the colour stream's width; `fx` the device's own focal length at that width (**measured**, with `f.nominal` beside it: from the maker's field of view, **derived**, or for the phone the lesson's two assumptions, **assumed**); `footprint.mm_per_m` is the patch one pixel covers at 1 m (**derived**): **at Z m it is that times Z, the one multiply the viewer does for the pixel under the pointer**; `footprint.at` is the footprint at `distance_m` (**assumed**: typed) and `fallback` the lesson's 2 m (**assumed**) used where there is no depth; `exposure` is `given` (**measured**) with `exposure_us` or `not_given` with why; `speed` is the lesson's 0.5 m/s or `speed_mps` (**assumed**); `blur` is speed times exposure over the footprint (**derived**, at an assumed distance) or `not_given`. `{available: false, why}` (a 200) for another sensor; `400` naming the field |
| `/units/{label}/model/...` (2026-12-25, RFC-0055 W1a) | **Only on a machine whose installation file has a `gateway` block and whose key file passes the mode check; on any other, every one of these is the `404 not_found` an unknown path gets, and the unit's answer has no `model_tools`. On the machine they run on only: a request that came through the Observatory's mount (any `X-Forwarded-Host`, whatever its value, or an `X-Workshop-Token`: the mount sets the first on everything it forwards, and a browser at 127.0.0.1 through a tunnel would otherwise look local) is `403 remote_model_calls_off`, and such a unit answer has no `model_tools.spend`.** `GET /units/{label}` gains `model_tools` for a unit with a colour stream (kind `image`): `contract_version` 1, `tools` (`compare`, and `find3d` for a unit with a depth stream), `timeout_s`, `models` (alias, segments, default, note), `camera_detector`, `score` (false), `frame_upload_limit_bytes` and `spend`. `spend` is what LiteLLM last reported for the key in this process: the key's, not the unit's (global). `POST /units/{label}/model/frames` (`201`; this route's body limit is 4 MiB, every other route's 1 MiB) holds the frame **the page uploads**: `encoding` (jpeg), `width` and `height` (the JPEG's own), `data` (base64), `captured_at_ns` and `camera_boxes`, the boxes the page drew over that picture as label, confidence, distance_m and x0 y0 x1 y1 in the picture's pixels, or null when it has seen none (held as not seen: no agreement is computed, never an empty list; an empty list means the detector saw nothing). The origin is the server's, never the body's: it is `real` for a real device, and a fake or simulated reader's frame is `422 not_a_real_frame`, unless the installation's `gateway.allow_test_frames` is true, when it is `sim` (no people tick is needed, and it is never `real`). At most 8 are held, each 15 minutes; the answer is `frame` (id, sha256, width, height, captured_at_ns, held_at_ns, origin), `expires_at_ns` and `camera` (detector, boxes); `409 no_live_view`, `400`. `POST /units/{label}/model/ask` takes `frame`, `segment` (`vision.point` or `vision.detect`), `labels` (1 to 50, each at most 200 characters, `*` only alone), `model`, `mode` (`live` or `replay`) and `people_checked`, and answers the gateway's answer or no-answer as it is plus `call_id`, `recorded`, `warning`, `cost_usd`, `spend`, `what_was_sent`, `original` (on a replay, the live call's numbers) and `compare` (matched, only_camera, only_model and rows, each match with `same_label`: IoU 0.5 for a box, a point inside a box for a point, the labels never decide; null for a unit with no detector, boxes not seen, or a no-answer). A frame longer than 2048 px on its longest side is `refused` by the gateway with nothing sent (the registry's limit here, proposed and unmeasured; the library's own default is 1024). If the call was made but its record could not be written, the answer carries `recorded` false and a `warning`. Errors: `409 people_not_confirmed` (a `real` frame without the tick: nothing sent, nothing recorded), `404 no_such_frame`, `422 unknown_model`, `503 key_unreadable`, `400`. `GET /units/{label}/model/calls?frame=ID` lists the calls on a held frame and `GET /units/{label}/model/calls/{id}` is one call record, a line of the calls file in the state folder (`calls/calls.jsonl`, mode 0600: no key, no picture; a half-written last line is repaired at the next append, with a newline written first, and is never read as a call). The key is read for each live call and never answered. With the installation's `gateway.stand_in` true (2026-12-28), `model_tools.stand_in` and each call's `stand_in` are true, the page says that a stand-in answers and no AI model, and its answers are replayed for a stand-in only. |
| `POST /units/{label}/model/find3d` (2026-12-26, RFC-0055 W1b) | **Find in 3D**: the model's point for one object, the depth under it, a position in the camera's frame, and each value's source. Same gates as every `model/` route (absent when not configured; `403 remote_model_calls_off` through the mount; loopback only; the people rule; the call is recorded, replays included). **Offered** (`model_tools.tools` has `find3d`) only for a unit with a colour stream and a depth stream (kinds `image` and `depth_image`); another unit's route is `404 not_found`. **The upload gains `depth`** on `POST .../frames`: `{encoding: "16UC1", width, height, data (base64, little-endian), scale_m_per_unit?}` (default 0.001: a reader's 16UC1 is millimetres, 0 is no reading; sides 1 to 4096, `data` exactly `width x height x 2` bytes, else `400`). The page copies the viewer's latest depth frame (`viewer.depthImage()`) beside the colour picture; the frame's answer has `frame.depth` (`{width, height, scale_m_per_unit}` or null), `depth.device_ns` and the body's `color_device_ns` (each frame's time on the device's clock, which the viewer gives), and a depth of at most 1280 x 800 pixels (`DEPTH_MAX_PIXELS`; more is `400`). **Body:** `{frame, label (one object: no comma, not an asterisk), model?, mode? (live or replay), people_checked}`. The server asks `vision.point` for that label through the gateway as `ask` does, and uses the first point. **Refused before any model is asked** (nothing sent, nothing recorded): `409 no_depth` (the frame was held without depth); `422 depth_not_aligned` when the depth's size differs from the colour's (both named; the server never scales an index) **or the unit's reader does not say its depth is aligned to colour** (`device.capabilities` has no `align.depth_to_color` of `device` or `host`); `422 intrinsics_unknown` when the reader's `calibration.read` has no `color` entry of the colour size (`fx, fy, cx, cy`); `409 frames_not_paired` (the two device times differ by more than one frame interval of the slower stream, from `streams.list`'s rates, else 100 ms, plus 1 ms; or are not sent); `502 reader_unreachable`; `409 no_live_view`. After the call, a point off the picture is `422 point_outside_frame` (recorded, never clamped). `model_tools.find3d` is `{available, code, why}` for a unit that offers it, from the same rule applied to the reader's offered sizes, alignment and intrinsics, so the page says why before Ask. Then the answer is `ask`'s (also `200` for a gateway no-answer, with `find3d: null`) with `compare: null` and `find3d`: `{state: "nothing"}` when the model gives no point, else `{state: "found" or "hole", item, intrinsics: {fx, fy, cx, cy, width, height, source}, depth: {width, height, scale_m_per_unit, col, row, patch (5 lists of 5 booleans: which pixels were valid), valid, needed (13), median_m (null in a hole)}, position: {x_m, y_m, z_m} or null, distance_m or null, camera, provenance}`. **The depth** is the median (the mean of the two middle values when the count is even) of the valid pixels (above 0, inside the image) of the 5 x 5 patch centred on the pixel that holds the point (`floor`), read at the colour pixel's own index; fewer than 13 valid is `hole` with no depth and no position. **The position** is the pinhole at the model's own (sub-pixel) point: `x = (u - cx) z / fx`, `y = (v - cy) z / fy`, `z` the median depth, x right, y down, z forward in metres; `distance_m` its length; distortion is ignored. **`camera`** is null, or the smallest camera box that holds the point: `{label, confidence, box, distance_m, position (null when the detector gives only a distance), camera_distance_m, difference_cm: {x, y, z, distance}}`, each difference the model-and-depth value minus the camera's, in centimetres, null where the camera gave none (a distance-only box is compared on z, against its distance along the axis). **`provenance`** names each value's source as a list of `model`, `device`, `derived`. **What each reader gives today (read from the drivers, none run on a device):** the `fake` driver: depth and colour the same size, `align.depth_to_color: "device"`, `calibration["color"]` an Intrinsics; the `oak` driver: depth 640 x 400 and colour 640 x 480 (`DEPTH_SIZE`, `COLOR_SIZE`), `setDepthAlign(CAM_A)` requested and marked `CHECK`, no `align.depth_to_color` declared (a test holds that), `calibration` is depthai's EEPROM JSON with no `color` entry (its per-stream intrinsics are published only on the browser face, as CameraCalibration); **so on the OAK as built Find in 3D answers `422 depth_not_aligned` (sizes differ, and alignment is not declared) and, were those cleared, `422 intrinsics_unknown`**; the `realsense` (D435f) driver: `calibration["color"]` is an Intrinsics, no `align.depth_to_color` declared, depth not aligned to colour unless the driver is changed: `422 depth_not_aligned`. Not verified on any real device. |
| `/units/{label}/model/labels`, `datasets`, `datasets/{name}`, `datasets/{name}/freeze`, `datasets/{name}/export` (2026-12-26, RFC-0056 W1c) | **Label**: a person's decisions on a held frame, kept as a dataset. Same gates as every `model/` route (absent when not configured; `403 remote_model_calls_off` through the mount), **and offered (`model_tools.tools` has `label`; else `404 not_found`) only when the installation names a `data` folder this process can write in and that has a `runs/` folder in it (`Datasets.usable`).** `runs/` is what a deploy makes and every recording lands in; the deployed container mounts only `<data>/state/workshop`, so Docker makes `<data>` and `<data>/state` as bare parents of that mount, which a container running as root can write in, and which have no `runs/`. Folder permissions alone would turn Label on there and lose the datasets at the next recreate. A fresh data folder with no run yet offers no Label until `runs/` is made (`mkdir <data>/runs`). The Workshop says so on stderr at start (one line, only for a gateway and a writable data folder). Limit: a catalog or units folder the installation puts under `<data>/runs` and the deploy mounts would give a container a `runs/` and so a Label; nothing here does that. **Where:** `<data>/datasets/<name>/` (`runfile.layout.data`): `draft.json`, `rev-<N>.json` and `frames/<sha256>.jpg` (the uploaded bytes, never re-encoded); folders 0700, files 0600. **The deployed container mounts no data folder yet, so it offers no Label; the datasets mount is a separate deploy step.** A dataset's name is 1 to 64 lower-case letters, digits, dots, underscores or hyphens, starting with a letter or digit (upper case is `400`, so two names never share a folder on a case-insensitive volume); a class is printable text (no newline or tab). A dataset folder that is a symbolic link is not followed (`500 dataset_damaged`), and so is an unreadable `draft.json` or `rev-N.json`; `GET datasets` lists a damaged dataset as `{name, damaged: true, error}` and the others as usual; a revision is created exclusively (`409 revision_exists` if the file is there). `POST labels` (`201`) takes `{frame (a held frame), dataset, people_checked, boxes: [{class, x0, y0, x1, y1, state (accepted or rejected), proposer (person or model:<alias>), edited, call? ({request_sha256, started_at_ns}, required for a model)}]}`; the tick is sent again here (open question 3 of RFC-0056, built that way) and a missing or false one is `409 people_not_confirmed`, a test frame too. Boxes are in the stored frame's pixels, inside it. The answer is `{dataset, frame (the entry), replaced, draft: {frames, accepted, rejected, classes}}`. The entry is RFC-0056 section 1's: `{sha256, unit, stream: "color", width, height, encoding, color_order (rgb), captured_at_ns, people_checked: {by, at}, recording: null, split: null, device_detections, boxes, rejected}`; `device_detections` is what the page uploaded as the camera's boxes (`{model_sha256, threshold: null, boxes}`; `model_sha256` from the upload's `camera_model_sha256`, which the page reads from the viewer's `detections().modelSha256`, else null) or null when the boxes were not seen. An accepted box has `confirmed_by` and `confirmed_at`; a rejected one (a model's proposal only) `rejected_by` and `rejected_at`, and is a recorded negative, never a label. Saving a frame again replaces its entry. Errors: `400 bad_request`, `404 no_such_frame`, `409 people_not_confirmed`, `409 blind_set` (a `heldout/` dataset; **an ask with `dataset: "heldout/..."` is refused the same, before anything is sent**: no held-out set can be made here), `422 nothing_accepted` (no accepted box; a frame with none is not saved). `GET datasets` lists `{datasets: [{name, units, draft: counts, revisions: [{rev, sha256, frames, accepted, rejected}]}]}`; `GET datasets/{name}` adds the draft's frames (`404 no_such_dataset`). `POST datasets/{name}/freeze` (`201`) writes the next `rev-<N>.json`: the canonical JSON (`outpost_modelgate.canonical_json`, RFC-0052 section 4) of `{dataset, rev, frames}`, so `sha256(file)` is the revision's identity; a revision is never edited, and a draft frozen again unchanged is another number; `409 empty_draft`. `GET datasets/{name}/export?rev=N&format=coco` (or `yolo`) is a zip (`application/zip`) of a frozen revision (not the draft): the pictures, `annotations.json` or `labels/*.txt` with `classes.txt`, and a README; only accepted boxes, class ids in order of first appearance, and the README says how many rejected boxes were left out; the same revision is the same bytes. `400 bad_request`, `404 no_such_dataset`, `404 no_such_revision`, `500 dataset_damaged`. Not built: Score, a held-out set's creation, a recording or split, a save of a frame with no object. |
| `/sensors/{id}` adds `carried` (2026-12-29) | for a one-distance sensor (a page of kind `range`), else null: `{maker: [{key, angle_deg, quote, source}], robots: [{robot, entry, sim, real}]}`. `maker` is the page's facts that are a width (a beam or a field of view), never an angle a part is turned by. `robots` are the registered robots whose profile names this page (`sensors.<id>.sensor`), read at the request; `sim` and `real` are `{angle_deg, from, why}` or null. A robot whose profile names no page is not listed and not guessed |
| `/sensors/{id}/recognition` (2026-12-29) | what a model recognised in this camera's pictures, and how big a thing looks to it: `{sensor, tested, seen}`, from the newest set in `sensors/benches/recognition/`. `tested` is null unless the set was made with this sensor's view: `{date, where, models, not_there, things: [{id, name, asked, found, picture, looks: [{away_m, wide_px, found}], missed: [{model, picture, away_m, wide_px}]}]}`; `where` is `simulator` for a set of drawn things. `seen` is null for a page without the fact `colour_hfov_deg`: `{angle_deg, source, width_px, distances_m, things: [{id, name, wide_m, tall_m, picture, narrowest_px, always, wide_px}]}`, `wide_px` one a distance, by the pinhole from the page's own angle. `/recognition/{picture}` serves a picture the newest set names, `404` for any other |
| `/sensors/{id}/width` | the newest bench session that measured how wide the sensor senses (a run's `session.measures` is `width`), one for the simulated sensor (`<id>-sim`) and one for each unit of the model: `{sensor, sessions: [{key, unit, href, path, at_ns, robot, mode, bench, target_is, width, notes}], why}`. Read through the Observatory, a unit's 20 newest runs; `width` is as the run says it, `{distance_m, side, last_seen_deg, first_lost_deg, gaps}`, and never made into one angle. `why` when no Observatory is named; 502 `observatory_unreachable` when it does not answer; 404 for no such page |
| `/sensors/{id}/measured?unit=LABEL` (2026-12-23) | what was measured on units of this model, **kept apart from the maker's facts**: `{sensor, wanted, facts}`. `wanted` is what is worth measuring on a model whose page states nothing of it (`measured.WANTED`, in code: today the iPhone's seven: `lidar_range_m`, `lidar_error_mm`, `lidar_depth_size_px`, `lidar_depth_rate_hz`, `lidar_depth_valid_pct`, `main_camera_hfov_deg`, `main_camera_pixel_angle_mrad`), each `{key, title, unit, how: stream\|ruler\|bench, maker, maker_says, measured, label: "measured"\|"not measured", count}` with `measured` the newest fact or null. `facts` is every fact kept, oldest first, each `{key, value, unit, unit_label, device: {serial, firmware}, conditions, how, date, label: "measured"}`. A model with nothing to measure has both empty; `unit` limits `facts` to one unit; `404` for an unknown sensor. The file is `<state>/measured/<sensor id>.json` (`{measured_version: 1, sensor, facts}`, written atomically); a sensor page is never opened for writing **Entries of the file that are not facts (no key, no `unit_label`, not an object) are skipped and listed in `skipped: [{index, why}]`, never a 500; the rate and the valid pixels carry `basis: "as delivered by the reader"` and `basis_why` (counted by the reader, not the sensor's own).** |
| `POST /units/{label}/measured` (2026-12-23) | keeps facts as measured facts of this unit: `{from: "stream", width, height, rate_hz, valid_pct, conditions?}` (the depth stream's own numbers, as the reader's stats gave the page: `lidar_depth_size_px`, `lidar_depth_rate_hz`, `lidar_depth_valid_pct`) or `{from: "ruler", ruler_mm, distance_mm, x1, y1, x2, y2, width, height, conditions?}` (the camera ruler's result, **recomputed here**: `main_camera_hfov_deg`, `main_camera_pixel_angle_mrad`). `201 {unit, kept}`, each with the UTC date and the device's serial and firmware. `400` for a bad number or `from`, `404` unknown unit, `422 nothing_to_measure` for a model with nothing to keep, `503 no_state_folder` without `--state`. The page's numbers are taken as given: the Workshop cannot tell a stream's numbers from typed ones, which is why each fact says how it was found **A body that is not an object is a 400; a model's file takes at most 1000 entries, and a keep that would pass it is a 400 `too_many_facts` that keeps nothing.** |
| `/units/{label}/measure` (2026-12-23) | the phone's bench and smallest-object plan: `{available, unit, sensor, bench: {role: "bench", distances_m: [0.5, 1, 2, 3, 4], conditions: [{id, target, light}] (matte or dark target, indoors or daylight), rows: [{distance_m, cells}], label: "not measured"}, smallest: {label: "assumed", why, rows: [{object_mm: 100, 50, 25, at_1m_px, at_2m_px, gone_at_m}]}}`, **every result null: the bench that makes a session and its result format are not built** (RFC-0049 step L-4). `{available: false, why}` (a 200) for a unit whose page names nothing to measure |
| `/units/{label}/camera-ruler?ruler_mm&distance_mm&x1&y1&x2&y2&width&height` (2026-12-23) | the main camera's field of view and pixel footprint from a ruler of known width at a taped distance and the **two points marked on a real image** (in its own pixels, with its `width` and `height`): a flat target square to a pinhole camera, the camera-image lesson's `scene = 2 * d * tan(hfov / 2)` turned round. `{available, unit, sensor, span_px (the distance between the points), scene_mm: {width, height}, footprint_mm (one pixel at the taped distance), pixel_angle_mrad, focal_px, hfov_deg, vfov_deg, image_px, label: "measured", inputs: {ruler_mm, distance_mm, span_px}}`, each input labelled measured. Writes nothing (the POST above keeps it). `400` for a number out of range, the same two points or a point outside the image; `{available: false, why}` for a unit with no main camera to measure |
| `/units/{label}/runs?role=` (V5b) | `{label, role, observatory, runs, why}`: the unit's runs, read from the Observatory's API (`GET <observatory>/api/v1/runs?robot=stand&unit=<label>&role=<role>`, RFC-0042's amendment of 2026-12-22, A4), never from a folder. `role` is `explore` (the default, a recording), `snapshot` or `bench` (a session of the depth bench against the maker; none exists yet, so the list is empty), `400` for another. `runs` are the Observatory's list items as it gives them (`key`, `status`, `started_at_ns`, `length_s`, `unit`, `serial`, `role` ...) each with `href`, the Observatory's page for the run (`<observatory>/web/three/#scene=unmapped&run=<key>&view=top`) or `null`, and `path`, the same relative to the Observatory's root (the page links to it on its own origin when served under the Observatory's `/workshop/` mount, where the installation's URL, loopback on the X3, is not the browser's). With no `observatory` in the installation file: `200`, `observatory` `null`, `runs` empty and `why` says "no Observatory named" and where to name it. `404` for an unknown unit, `502 observatory_unreachable` when the Observatory does not answer a list of runs |
| `/discover` (V4b) | `{offers, counts, readers, checked_at, readers_answered, readers_total}` (the last three additive 2026-12-22: when the readers were asked, UTC, and how many answered of how many are configured; Discover says "Looked at HH:MM:SS, N of M readers answered"; each offer that has a `found_by` also has `found_by_kind`, one word of it: `usb` for a candidate by its USB ids, `named` for a port or address the operator named, `other` for wording the Workshop does not know; a device with no `found_by` has neither): RFC-0046 section 3.5's four offers, below, and (additive 2026-12-22) `counts`, `{devices, known_unit, new_unit, new_model, stale, nothing}`: how many offers of each kind, `devices` the three that name a device, `stale` the known units whose record differs, `nothing` 1 when no device was seen. Discover's groups and its summary say these numbers. An offer's `sensor` has its page's `pictures`, `picture_ground` and `kinds` (the last two additive 2026-12-27), as `/sensors` has them. Writes nothing |
| `/presets?sensor=ID` (V4b) | `{presets: [{sha256, sensor, settings, note, maker_dump}], problems: [{file, reason}]}`; `problems` holds a file whose bytes do not hash to its name, that is not a preset, or whose maker's dump is missing or does not hash to its name. `503 no_state_folder` when started without `--state` (a library use only: the command requires it) |
| `POST /units` (V4b) | body `{label, unit, reader?}`; `201` with the `/units/{label}` answer; with `reader`, the factory calibration is saved beside the units file (below). The Workshop's write to the units file, below |
| `POST /units/{label}/record` | body `{}`. "Re-record from the device": the live reader's firmware and calibration hash replace the record's `firmware` and `factory_calibration.sha256`, and a history entry `{at: today, where, by}` keeps the old values (`by` says "operator: re-recorded from the device (firmware a -> b; calibration x -> y ...)"). `200` with the `/units/{label}` answer and `recorded: [{name, was, now}]`; `409 no_reader` (no reader has the unit: the reason), `409 nothing_differs`, `404`, `400` for a body that is not `{}`. The units file only, atomically; never a profile or a sensor page |
| `POST /presets` (V4b) | body `{sensor, settings: {name: value}, note?, reader?}`; with `reader` the Workshop asks that reader for the maker's own dump of the settings in force (`device.dump`, a read) and keeps it beside the preset (below); `502 reader_unreachable` or `reader_error` when it cannot, or the bytes do not hash to the sha256 the reader named, and nothing is kept; `201` and the preset (`maker_dump` is `{sha256, format, name, media_type}` or `null`), or `200` when the same bytes are already saved. `422 invalid_preset` (no settings, a value that is not a bool, number or word, a sensor with no page, a note over 200 characters), `400` for any other field |
| `POST /sensors/{id}/compare` (CAT-4) | body `{report}`, `report` the absolute path, on the Workshop's machine, of a file `outpost-sensor check --report` wrote. Reads the page and the report and writes nothing: `{sensor, catalog, report: {path, date, device, driver, pass}, rows, counts, differences, would_write: {folder, check, page}}`. A row is `{fact, term, unit, page, device, status}` (and `tolerance` for a number), `status` being `agree`, `differ`, `not_reported` or `not_checkable` (below). Refusals are those of promote |
| `POST /sensors/{id}/promote` (CAT-4) | body `{report, by, accept_differences?}`: the person's act of making a draft page verified (below). `200 {promoted, sensor, catalog, verified, written, next, page}` where `next` is `commit this change in <catalog folder>`; `400 bad_request` (no `by`), `403 read_only_catalog`, `409 not_a_draft`, `409 differences` (a fact differs and `accept_differences` was not `true`), `409 check_exists`, `422` `bad_report`, `report_failed`, `wrong_device`, `layout`, `invalid_page`, `404` |
| `POST /readers/{name}/rpc` (V4b) | one JSON-RPC 2.0 request object (as `outpost-sensor view`'s `/rpc`), answered with the reader's reply object. `404` for a reader not configured, `502 reader_unreachable` when it cannot be reached |
| anything else under `/api/v1` | `404` |

**Lessons** (RFC-0049 L-2 and L-6, built 2026-12-22; the screens built 2026-12-23:
the Learn page at `/learn`, and "How it works" on the sensor and unit pages, below). Pages
draw and compute nothing: every number below is the server's (ADR-0005). `/lessons/{id}` answers `{lesson:
{id, title, sensors}, sensor, levels, figures, charts, further_reading, values, sources, checks}`:

- `levels`: `[{id, title, markdown, parts}]`. `markdown` is the level file with every `{{slot}}`
  replaced by the slot's `text` (a number in four significant figures and its unit, `432.5 px`);
  `{{sources}}` becomes the Markdown list of `sources`. `parts` is the same text cut at the slots,
  `[{text}]` and `[{slot, text}]`, so a page can link each number.
- `figures` (additive 2026-12-23): `{path: svg text}`, the SVG file of every `:::figure PATH` block
  the levels name (the lesson's `figures/` folder; a path outside it is a `422 lesson_unresolved`).
  A level's `markdown` keeps the block; the page draws the SVG inline and fills each
  `data-value="NAME"` element with the text of `values[NAME]`.
- `charts` (additive 2026-12-23): `{name: {svg, data}}` for each `:::chart NAME` block the levels
  name, drawn server-side for this sensor's numbers (`chartdata.py` evaluates the lesson's
  `charts` with its evaluator, `charts.py` draws; `data` is what was drawn). The page inlines `svg`.
  Lint check 11 refuses a chart name outside `[a-z0-9-]+` (it is part of an SVG id), a mark's `anchor`
  that is not `start`, `middle` or `end`, and a dot's `r` that is not a number; `charts.py` quotes and
  escapes each of them in the attribute anyway.
- `further_reading` (additive 2026-12-23): `[{authors, title, year, venue, url, covers}]`, 2 to 5,
  each an https link to a source checked to cover the lesson's topic; Learn and "How it works" draw
  it as a closed fold after the checks.
- `values`: `{name: entry}` for every input and formula. An entry is `{name, kind (input|formula),
  value, unit, text, label, evidence, href, inputs, tex}` (`tex`, additive 2026-12-23: the TeX the
  numbers table sets the name in, the lesson's own `tex` key or a rule). `label` is
  `nominal` (a fact of the sensor page), `constant`, `assumed` or `derived`. `evidence` is the
  handle: for a fact `{kind: "fact",
  sensor, key, value, unit, quote, source, read_at, locator?, page, document}` (`document` is the
  title of the page's document at `source`), for a constant `{kind: "constant", key, source, quote,
  read_at, locator?, conditions?}`, for an assumed value `{kind: "assumed", why}`, for a formula
  `{kind: "derived", expr, from}`. `href` links the number to where it came from: the sensor page
  (relative route) for a fact, the constant's source URL, `null` for an assumed value and a
  formula. A formula's `inputs` is `[{name, label}]`, the entries of `values` it was computed from.
- `sources`: the lesson's `sources` list in its own order, each an `{kind: "input", ...entry}` or
  `{kind: "text", text}` (the credit of the wording).
- `checks`: the physics checks of the chosen sensor's facts, the same as on `/sensors/{id}`.

A lesson covers several sensors (`sensors`, RFC-0049 L-6). Three optional keys of `lesson.json`
let one lesson read them differently: a fact input's `keys` (`{sensor id: fact key}`) names
another fact for a sensor whose page keys it otherwise (`hfov`: the OAK's `mono_hfov_deg`, the
D435f's `depth_hfov_vga_deg`); an input's `sensors` makes it apply to those sensors only (the
OAK's maker percentage), and a formula that builds on it is left out for the others; a level file
may hold a block `<!-- only: oak -->` ... `<!-- end -->` shown for the named sensors.
`/lessons/{id}?sensor=ID` answers the lesson as that sensor sees it: no entry, source or paragraph
for what is not its own.

`/lessons/{id}/compare` answers `{lesson, z, assumed, sensors, note}`. `z` is the distances as
`{value, unit: "mm"}`. `assumed` is `{name: {value, unit, text, why}}` for each assumed number every
drawn sensor uses at the same value (the image width, the disparity error, the disparity read), so
the difference between the sensors comes from what their pages say. `sensors` is, in the order asked,
for each sensor `{id, sensor, name, href, focal_px, rows, depth_at_disparity, facts, assumed}`:
`focal_px` the focal length in pixels, `rows` one `{z, disparity, error, error_pct}` for each
distance (`disparity` the disparity of a point at `z`, `error` the depth error that disparity error
`dd` makes, `error_pct` its share of `z`), `depth_at_disparity` `{disparity, depth}`, `facts` the
page's own figures the numbers used, `assumed` the assumed ones. Every number is an entry as in
`values` (`{name, value, unit, text, label, evidence, href}`, `label` `nominal` for a fact and
`assumed` for an assumed one) except `error_pct`, a plain number. A sensor whose page lacks an
input is `{id, sensor, name, href, missing}` (`missing` the fact terms or keys, or `the sensor's
page`) and is not drawn. The lesson says which of its inputs and formulas the comparison sets and
reads in its `compare` block (`distance`, `disparity_error`, `reading`, `focal`, `disparity`,
`error`, `depth`). A page draws it and computes nothing.

A **physics check** (RFC-0049 section 3.4) is a lesson's `checks` entry computed from the sensor
page's facts and the constants, shown beside the fact it names: `{lesson, fact, fact_value,
fact_unit, computed, unit, working, rule, inputs, verdict}`. `working` is the expression with its
numbers (`2 * range_max / c = 2 * 250 cm / 343 m/s = 14.58 ms`). With the rule `fact_precision` the
computed value is converted to the fact's unit and rounded to the fact's own significant figures
(`compared`; a whole number's trailing zeros are not counted, so 250 has two) and the verdict is
`agrees` when it equals the fact, `disagrees` otherwise. With the rule `implication` the verdict is
`implies` and a `note` says it tests nothing: the OAK's "below 2 %" gives a disparity error of
0.1622 px, which the lesson states and does not judge. A `disagrees` is shown with its working and
is never applied: the page's fact stands until a person changes it by the catalog's reviewed path.
A check that cannot be computed is `{lesson, fact, verdict: "not_computed", error}`, never dropped.

**A unit is never dropped.** A unit that names a sensor with no page, or that fails the units
schema, is listed with `problems` (the reasons, each naming the unit) and `badge: "alert"`; the
others are unaffected. A units file that cannot be read at all is `500 units_unreadable`.

**A page's status** (RFC-0046 amendment A4, built 2026-12-18) is `draft`, `verified` or `retired`,
required on every page. `status` and `badge` name it in every answer that names a model: `/sensors`,
`/sensors/{id}`, each `models` entry of `/kinds`, a unit's `sensor_status` and `sensor_badge` in
`/units` (`null` for a unit whose page is gone) and the `sensor` of a `new_unit` offer. `badge` is
the shared status vocabulary's word (`libs/web/status.js`): `verified` is `ok`, `retired` is
`neutral`, and **`draft` is `unknown`, never `ok`**: a model nobody has run through `outpost-sensor
check` is never shown as known to work. A `verified` page carries `verified: {at, by, check}`, and
`check` is a file in the page's folder (the check's output with the unit's serial removed); a page
whose `check` file is missing is refused and listed in `problems`, not shown as verified. The page
draws the status beside the model on Sensors by kind, the sensor page, Inventory and Discover.

**Promote** (RFC-0046 amendments A4 and A5 step 3, CAT-4, built 2026-12-18). A draft page's facts
are compared with what a unit reported, and on the person's confirmation the page is marked
verified. The device is read by `outpost-sensor check --device D --report FILE` (the reader's side:
`libs/sensor/CONTRACT.md`), never by the Workshop; the Workshop reads the report file.

- **A fact names its term:** an optional `term` on a fact is a term of the vocabulary's common block
  or of a kind the page provides (`outpost_workshop/vocabulary.json`, a copy of `libs/sensor`'s that
  `libs/sensor/tests/test_kinds.py` keeps byte-equal); the fact's value must be of the term's type and
  a number in the term's unit (the comparison never converts a unit). An optional `tolerance` (above
  0, in the fact's unit, a number fact with a term) is how far the device's value may be and still
  agree. `term` was added to the facts of the repository's pages only where a term clearly is the
  fact (a baseline, an emitter, an IMU part, a gyro range, on-device fusion); no fact's value or quote
  changed. A fact with no term is `not_checkable`: the device cannot say. **A number may name a
  term that is a list with a value for each mode** (`scan.range_max_m`, `scan.range_min_m`): the
  fact then stands for every mode (the current choice, made for the lidar, whose page says 12 m and
  whose driver says `[12]`), and the comparison is `agree` only when each of the device's modes
  agrees within the tolerance, so a device whose modes differ is a `differ`. The lidar page names
  these two terms on `range_max_m` and `blind_range_m`; `ranging_method` (`DTOF`) names none,
  because the vocabulary's `scan.method` says `time_of_flight` and the words differ.
- **The comparison:** `agree`; `differ` (both values shown); `not_reported` (its term is not among
  the report's capabilities); `not_checkable`. Booleans, strings and lists compare exactly; **numbers
  agree within a relative tolerance of 2 % of the fact's value unless the fact gives `tolerance`**
  (an absolute value in its unit). The 2 % is a chosen default, not measured on any device.
- **What may be promoted:** a page whose `status` is `draft`, in the shared or the private
  catalog; a page of `other:<folder>` is `403 read_only_catalog` (take a copy into your catalog
  and promote that).
  The report must have `pass: true` (a report with any FAIL cannot promote, `422 report_failed`),
  must not keep a serial (`serial` is "serial removed"), and its device must be the page's: when the
  page names a `driver` the report's driver is that one, and when it has a `match` the report's device
  matches it (`422 wrong_device`); a page with neither is not checked that way. The LEGO pages name
  `lego` since 2026-12-23, so the report they take is `outpost-sensor check --device lego`'s.
- **What it writes,** in the page's own catalog folder (`<catalog>/sensors/<id>/`), under the
  Workshop's write lock and atomically each: first the report, byte for byte, as `check-<date>.json`
  (`<date>` the report's; an existing file of that name with other bytes is `409 check_exists` and is
  never overwritten), then `sensor.json` with its one `"status": "draft"` line replaced by
  `"status": "verified"` and a `"verified": {at, by, check}` line (`at` the report's date, `by`
  the name the person typed, `check` the file's name); every other byte of the page is the
  file's own. A page
  whose text has no single top-level `"status": "draft",` line is `422 layout`, never rewritten whole.
  The result is validated with the page rules before it is written. **The Workshop runs no git:** it
  says `commit this change in <catalog folder>`.
- **Differences (the current choice):** a fact is never changed by promoting. When a fact `differ`s,
  promote is `409 differences` until the person sends `accept_differences: true`; the promoted page
  then lists them in `verified.differences` (`[{fact, term, page, device}]`) and the sensor page shows
  them beside the verified mark. The choice is the simplest that keeps the person in control: the
  comparison is shown first, the person decides whether a datasheet figure that the device contradicts
  is a reason to wait or a known, recorded difference, and either way the evidence stays on the page.
  The alternative (refuse while any differ) would make a page unpromotable on a rounded datasheet
  figure and push people to edit the maker's quote.
- **Which report (the current choice):** the person gives the report's path, on the Workshop's
  machine. The Workshop does not look for the newest report of a unit's model in its state folder:
  a report holds no serial, so it cannot be tied to one unit, and "the newest" is a guess.
- **The page** (`/sensors/{id}`) shows a Promote panel on a draft page of the shared or private
  catalog (a sentence saying why not on one of `other:`): the report path, Compare, the table (fact,
  term, what the page says, what the device says, the result with its glyph and word), a "promoted by"
  name, a tick for recording differences, and Promote to verified; then where to commit.
  Not run on a real device: the tests promote a temporary catalog's page with the fake's report.

**The kinds and their maturity** (`/kinds`) come from **the kind table**: `outpost_workshop/kinds.json`,
a copy of `libs/sensor/src/outpost_sensor/kinds.json` (RFC-0046 section 3.2) that
`libs/sensor/tests/test_kinds.py` keeps byte-equal, since this app imports nothing of the
repository's. The kinds of the table are the kinds a sensor page may provide
(`sensorpage.SENSOR_KINDS`): the ten of `runfile.profile.SENSOR_KINDS` and `touch` and
`detections`, which RFC-0046 section 3.2 lets this copy hold before `runfile` does, so a page of
those two is accepted here and `runfile` would refuse it (`in_runfile` says which). For each kind
the API gives `meaning` (one line) and `parts`: its **message shape and channels**, **viewer
panel**, **simulator adapter**, **standard benches** and **conformance test**, each `{state:
"built", what, where, needs}` or `{state: "not built", what, why}`, and `maturity`: four columns,
each `{value, why}` with `value` `true` or `false`. The repository's test checks every claim
against what exists (a built part is a file holding the text it needs; `libs/sensorsim` and
`sensors/benches/<kind>/` are absent while their parts are not built; `live` is a message and a
panel both built), so a kind cannot claim what is not there. The Workshop computes none of it, and
a folder of bench files in a `--sensors` folder does not change it. What a running reader offers
at this moment is a line of its own, `offered_now` (`value` `true` with the reader, or `null`:
unknown, not false, and `why` says which reader or that none is configured or answered).
**Each kind also has a `short` word and an `icon`** (additive, 2026-12-22): the word a list shows
in place of the id (`depth` for `depth_image`, `lidar` for `scan2d`, `tof` for `tof8x8`) and the
`d` of one SVG path drawn in a 16 px box, stroked in the text colour. `/units` gives both as
`kind_words`; the id stays the tooltip.

**A page's status does not move a kind's maturity:** the four columns are the kind table's, set by
what the repository carries for the kind (a message, a viewer panel, an adapter, bench files), and
no column reads a page, so a draft raises none; a column that ever counts pages counts the
`verified` ones (RFC-0046 amendment A4).

| Column | The table says |
| --- | --- |
| `live` | `true` for a kind whose message the reader publishes and a viewer panel draws: `depth_image`, `image`, `detections`, `scan2d`; `false` for the others |
| `recorded` | `false` for every kind: a reader records a unit's streams (V5b) as a run of the stand, a `bench` run with a `session`, listed on the unit's page, but a recording is not yet a session of a bench (fitting, RFC-0042 section 3.5) |
| `simulated` | `false`: no `libs/sensorsim` adapter exists (RFC-0042 section 3.6) |
| `benched` | `false`: no `sensors/benches/<kind>/` holds a bench file |

**Readers** (`/drivers`, `live`, `/discover`): for each reader of the installation file's `readers`
the
Workshop opens a short connection to the reader's control seam
([`libs/sensor/CONTRACT.md`](../../libs/sensor/CONTRACT.md)), asks `hello`, `devices.list` and
`streams.list` (and `calibration.read` for the hash), and closes it; these reads never take the
controller. A reader that does not answer is listed `reachable: false` with the reason. `/drivers`
also asks each reachable reader `drivers.list` (a read), for the drivers *that reader's*
environment registers. With no reader, `configured` is `false` and `note` says the drivers are the
reader's and a reader must be started to see them.

**The reader proxy** (`POST /readers/{name}/rpc`). A browser cannot open raw TCP, so the page sends
control requests here, and the Workshop forwards them over **one connection per reader that holds
the controller for the Workshop**: it takes the controller (`controller.acquire`) before the first
`streams.start`, `streams.stop` or `settings.apply`, and keeps it. It passes the reads (`hello`,
`devices.list`, `device.identity`, `device.capabilities`, `device.origins`, `device.settings`,
`device.link`, `calibration.read`, `streams.list`, and (V6) `vocabulary.terms`, `drivers.list`),
`stats.region`, `stats.hold`, `stats.release` and `stats.compare` (a region and a hold live as
long as that connection, so tabs share one), `record.status` and `record.list` (reads),
`streams.start`, `streams.stop`,
`settings.apply`, `record.start`, `record.stop`, `snapshot` and `controller.release`;
**`record.start` and `snapshot` open a run (V5b, RFC-0042's amendment of 2026-12-22):** the page's
request names the `unit` (its label; required, `400` without it, `404` for an unknown one),
optionally the `preset` it applied (a saved preset's sha256; `422` for one that is not saved) and
the `note`, and the Workshop builds the run header and gives it to the reader as `run` (the reader
is the run's one writer, `libs/sensor/CONTRACT.md`, "A recording as a run"): key
`stand/unmapped/<the label in lower case, other characters a hyphen>-<UTC start>` (`-snap`
appended for a snapshot), robot `{name: stand}`, scene `unmapped`, kind `bench`, and the
Workshop's part of `session`: `role` (`explore`, or `snapshot`), `bench` null, `note`, `units`
`[{label, sensor}]` and `preset` (`{name, sha256}`, the preset's note or its first twelve hash
characters as the name, or null). A page that sends a `run` is refused `400`; `unit` and `preset`
never reach the reader. **Before it hands the reader a `run`, the Workshop asks the Observatory it names
(the installation's `observatory`) for `GET /api/v1/health` and needs `alive` in `record_kinds`**: an
Observatory older than the heartbeat counts each `alive` record as a rejected one. Without it the
request is refused and the reader is not asked: `409 observatory_older` (no `alive`, or no
`record_kinds` at all), `409 no_observatory` (none named), `502 observatory_unreachable` (no answer,
or an answer that is not a health). Asked at each request, after the request's own `400`/`404`/`422`.
The Workshop imports no module that opens the run store
(`scripts/check_boundaries.py`). A `record.start` or `snapshot` with no `run` (a plain file in the
reader's own folder) is no longer passed; `record.list` still is, for plain files made before.
`record.read`
no longer exists (the reader serves its recordings itself), and there is no recordings route here
(`/api/v1/readers/{name}/recordings/...` is `404`); `live`'s `reader.recordings` is the reader's
recordings address, `http://HOST:RECORDINGS/` or `null`; any other method, `controller.acquire` by name
included, is answered `-32601` and never sent. A reader
whose controller another client holds answers `held` and the page sees it. Settings the Workshop
applied **revert when it releases (`controller.release`), when its connection closes (the Workshop
stops, or a reader restarts) or when the reader goes**: ADR-0042 decision 7, a desk session's
settings last until it ends. A connection gone stale is replaced once, and the controller taken
again.

**Stale** (`/units/{label}/live`, and a known unit in `/discover`): `{stale, reasons, checks}`. The
unit record's `firmware` and `factory_calibration.sha256` against the device's identity firmware and
the hash `calibration.read` answers; each check is `{name, recorded, device, state}`, `state`
`same`, `differs`, `not_recorded` (the record has no value) or `not_read` (the device gave none).
Only `differs` makes the unit stale, and `reasons` says it in words (RFC-0042 section 3.4). **A stale
unit is still live**: nothing refuses a session or blocks the view.

**Discovery** (`/discover`): for each device each reachable reader lists, one offer, by its
`identity.serial` against the units file and its `identity.model` (and `usb_vid`, `usb_pid` when
both sides give them) against each catalog page's `match` (an exact string or a `*` `?` pattern,
without regard to case):

| `offer` | When | Carries |
| --- | --- | --- |
| `known_unit` | a unit has this serial | `unit` (the label), `sensor` (`{id, name, pictures}` of its page, `name` `null` with none; additive 2026-12-22), `stale`, `device`, `reader`, and `found_by` when the reader's `devices.list` gives it |
| `new_unit` | no unit, and a page's `match` fits | `sensor: {id, name, status, badge, pictures}` (`pictures` the page's picture URLs, additive 2026-12-22), `found_by` (when the reader says how the driver found the device), `draft` (the unit record filled from the device: `sensor`, `serial`, `hardware_revision`, `firmware`, `since`, `status: "ok"`, `factory_calibration` with the hash `calibration.read` gave and a `file` that says no file was saved until the unit is accepted (**absent for a device with no calibration**, below), and `notes` with the maker, SDK, `found_by`, link and port and **the modes** each stream offers, from the reader's `streams.list` `available`: the unit schema has no field for the link or the modes, so they are notes), `needs: ["label", "where"]` |
| `new_model` | no page fits | `catalog` (the private catalog's folder), `steps` (adding the page by hand, in the private catalog: the first names its `sensors/` folder), `links` (`[{label, url}]`: `sensors/README.md` and a page to copy, `sensors/oak/sensor.json`, on GitHub, and RFC-0043 section 3.2 on the docs site), `agent: false`: **in V4b nothing drafts the page and no agent is called** |
| `nothing` | no reader lists a device (none configured, none answers, or none owns one) | `readers`, `drivers` (for each reader, `{reader, drivers, why}`: the drivers it has installed and the kinds they read, from its `drivers.list`, or why it gave none) and `how` to bring one: the Workshop does not look at USB itself |

Discovery never writes a profile or a page, and writes the units file only when the operator accepts
a `new_unit` with `POST /units`.

**A device with no calibration** (the RPLIDAR C1: its protocol read has none, so the reader's
`calibration.read` answers an empty `calibration`, whose sha256 is that of `{}`). The Workshop does
not take that hash for a calibration: `new_unit`'s draft has no `factory_calibration`, accepting it
saves no calibration file (a `reader` posted with a record that has none is not asked for one), and
**the stale check's calibration is `none`** (the record holds no hash and the device has no
calibration), which never makes a unit stale. What is compared is the **firmware**, as for every
unit. A record that holds a hash against a device that now has none stays `not_read`, as before.
The unit page says it in words ("none: this device has no calibration"). Re-record writes the
firmware only.

**How it was found** (`found_by`, additive in `devices.list`, `libs/sensor/CONTRACT.md`): a driver may
say how it found the device when that is not the device's own word. The `rplidar` driver says its
port was named, or that its USB-serial bridge's ids (`10C4:EA60`, Slamtec's udev rule for its
RPLIDAR adapter) made it a candidate and that **the ids are a filter, not an identity**: what it is
is what it answered to `get info`. Discover shows it on the offer (`#found-by`) and in the draft's
notes. The Workshop does not look at USB: the reader's driver does, so a C1 is offered when a
reader that has it is configured (`outpost-sensor serve --device rplidar [--serial PORT]`).

**Accepting a unit** (`POST /units`, `{label, unit, reader?}`): the `draft` with `where`
(`"on_order"`, `{desk}`, `{shelf}` or `{robot, port}`) added by the operator. **With `reader` (the
offer's), the factory calibration is saved** (RFC-0046 section 3.5): the Workshop asks that reader
for its calibration file (`calibration.file`, a read: the calibration as sorted-key compact JSON,
whose sha256 is the hash `calibration.read` gives), checks that the bytes hash to the name the
reader gave and to the hash the record carries (`409 calibration_changed` when the device's
calibration is no longer the offer's; `502 reader_unreachable` or `reader_error` otherwise;
nothing is written), writes `<units folder>/<sha256>.json` beside the units file (once,
atomically, before the record that names it) and sets the record's `factory_calibration.file` to
that name. Without `reader` the record is written as it was posted and says no file was saved. The
Workshop appends a history entry `{at: today, where, by: "operator"}`, checks the unit with the
units schema (`units.validate_units`) against the catalog, refuses a label or a serial the file
already has (`409 duplicate_label`, `409 duplicate_serial`) and an invalid record (`422
invalid_unit`, the validator's words), then replaces the units file **atomically**: a temporary
file in the same folder, `fsync`, rename, so a reader of the file sees the old one or the new. The
file is rewritten with its units' content as it was (JSON, two-space indent: the file's own
formatting is normalised); a unit that was invalid stays as it was. The write is under a lock, so
two accepts at once both land. The new file has the old one's mode, and a units file that is a
symlink is written through to its target (the link stays a link).

**Presets** (`/presets`): the current settings of one model saved as
`<state>/presets/<sha256>.json`, named by the sha256 of the file's bytes (canonical JSON: sorted
keys, compact: `{preset_version: 1, sensor, settings, note?}`), so the same settings are one file.
**The maker's own dump** (R10, decided by the operator on 2026-12-16): a preset saved with a
`reader` holds our name and value list and refers to the maker's own dump of the settings that
device ran with (`maker_dump: {sha256, format, name, media_type}`, in the preset's bytes, so its
hash covers the reference); the dump's bytes are `<state>/presets/dumps/<sha256>.json` (`.bin` for
another media type), written once, never overwritten, and checked against their name when the
presets are listed. The Workshop asks the reader for the bytes itself (a read) and never takes them
from the page. A device with no dump gives a preset with `maker_dump: null`. **Applying a preset
applies our name and value list only**: loading the maker's dump back into a device is not built.
The unit page shows the hash of the dump in force under the Controls, beside each saved preset, and
beside each recording that has one.

A preset is applied by the page as a `settings.apply` of its values, which the reader checks against
the device's declaration; **a preset is never written into a profile or a sensor page** (AGENTS.md
rule 1: the profile is the only source of a robot value, and the Workshop never writes one).

### The Live column (`/units`)

`outpost-workshop serve` starts one background thread that, every 5 seconds, asks every reader of
the installation what `/drivers` and `/discover` ask (`hello`, `devices.list`, `streams.list`) and
each reader's `calibration.read`, and keeps the answer with its time. `/units` reads that answer
and never waits for a reader (a Workshop built by a test has no thread). A unit's `live` is:

| `live` | Meaning |
| --- | --- |
| `live` | a reader that answered has a device with the unit's serial now |
| `stale` | the same, and the unit record's firmware or factory calibration differs from the device (the stale check, below) |
| `offline` | no answering reader has the serial, and a reader did not answer, so the device may be behind it |
| `no_reader` | no reader has the serial (or the unit has none, or no reader is configured) |
| `null` | the readers have not been checked yet (the first check is made as the server starts) |

`checked_at` is the time of the check (UTC, `...Z`) and `checked_age_s` the seconds since, both
`null` before the first check and with no reader configured; each unit row carries `checked_at`
too. The thread is a daemon that takes no controller of a reader, and it stops with the server, on
Ctrl-C and on SIGTERM.

### Errors

Every error is `{"error": {"code", "message"}}`:

| Status | `code` | When |
| --- | --- | --- |
| 400 | `bad_request` | a POST body that is not JSON, or not the shape the route wants |
| 403 | `bad_host` | the `Host` header is not this server's |
| 403 | `bad_origin` | a POST whose `Origin` is not this server's |
| 404 | `not_found` | no such API route, sensor, unit, reader or file |
| 405 | `method_not_allowed` | a method the route does not take |
| 409 | `duplicate_label`, `duplicate_serial`, `calibration_changed` | `POST /units` for a label or a serial the file has, or whose calibration is no longer the device's |
| 409 | `observatory_older`, `no_observatory` | `record.start` or `snapshot` while the Observatory's health lacks `alive` among its `record_kinds`, or none is named |
| 502 | `observatory_unreachable` | `record.start` or `snapshot`: the Observatory did not answer its health (also the unit's runs) |
| 403 | `read_only_catalog` | promote or compare for a page of someone else's catalog (`other:`) |
| 409 | `not_a_draft`, `differences`, `check_exists` | promote: the page is not a draft; a fact differs and `accept_differences` is not `true`; the check file is there with other bytes |
| 422 | `bad_report`, `report_failed`, `wrong_device`, `layout`, `invalid_page` | promote or compare: the report is not a report (or keeps a serial), did not pass, is of another device; the page's text cannot be edited in place |
| 409 | `no_reader`, `nothing_differs` | `POST /units/{label}/record`: no reader has the unit; the device says what the record does |
| 413 | `too_large` | a POST body over 1 MiB |
| 415 | `unsupported_media_type` | a POST that is not `application/json` |
| 422 | `invalid_unit`, `invalid_preset` | the record or the preset fails its checks; the message is the validator's |
| 502 | `reader_unreachable` | the reader proxy could not reach the reader |
| 503 | `no_state_folder` | presets without `--state` |
| 500 | `units_unreadable` | the units file is missing, not JSON, or not an object |
| 500 | `internal` | a fault of the Workshop's; the message carries a log id |

## The pages

Every page has the same shell (UXS-003, built 2026-12-22): the top bar (the app switcher, the
crumbs `<section ▾> / <thing>` where the section menu lists Projects, My devices, Sensors,
Drivers, Find devices and Learn (the names since 2026-12-27; My devices was Inventory and Find devices
was Discover, and the paths, the API and the verb ids keep the old words) and
the thing is a unit's label or a sensor's name, pills with the number first, the
Commands button with its `Ctrl K` before the theme icon, the theme as an icon) and the provenance
footer, which says Live, Derived and Not shown for that page. The density is compact on a desk and
regular under 720 px. A page computes nothing for either: the pills carry the API's numbers.

**Learn and "How it works"** (RFC-0049 step 6, built 2026-12-23; `web/learn.js`, `web/lessons.js`).
`/learn` lists `GET /lessons` in its order as tiles or rows (2026-12-27): each lesson's name (its
title up to the colon), a line, its kind and a drawing of its idea (`web/lesson-covers.js`; a
lesson with no cover there shows its title's words and its kind's icon), with search and kind
chips (`?q=`, `?kind=`). One opens by its anchor, the lesson's id (`/learn#touch`), and is then
the only one shown: its drawing, its sections as numbered steps, the sensors that work that way
linked by the API's `href`, a button for each sensor of a lesson over several (`?sensor=ID` picks
the first shown), its sections one at a time, and the numbers table, checks and credits of `GET
/lessons/{id}?sensor=ID`. An anchor of no lesson says so over the list. The level text is drawn
from `parts`; the closing Sources list of each level is left out and the credits are drawn once,
from `sources`. A sensor page has a "How it works" fold (`?tab=how&lesson=ID`), and a device page
one of the same name, for `lessons` of `/sensors/{id}`, one lesson at a time behind a chip each (the
first open); none when the list is empty. A lesson's numbers table comes before its prose; its
sources are a closed fold "Sources (N)", each one line, the quote in a fold of its own.
The page computes nothing. **Maths and figures** (RFC-0049 amendment of 2026-12-23): the level
text is Markdown with TeX between `$...$` (inline) and `$$...$$` (display), typeset by the vendored
KaTeX (`/lib/vendor/npm/katex@0.19.1/dist/`, loaded the first time a lesson is drawn; the TeX
stays as text where the script is missing), a display formula at about 1.4 times the body text; a
`:::figure figures/NAME.svg` block (caption, then a `Draws:` paragraph, then `:::`) is drawn as a
`figure.les-figure` holding the inline SVG (`role="img"`, named by the caption) and its
`figcaption`; the numbers table's names are set in KaTeX from `values[name].tex`. A figure fits the
column (readable at 390 px) and takes its colours from the page. The palette adds `Go to Learn` and
`Open lesson <title>` (asked from `/lessons` at each opening).

**The Commands palette** (`web/commands.js`, with `libs/web/palette`, `lazy.js`, `confirm.js` and
`sheet.js` under `/lib/`): `common.js` wires the bar's button and Ctrl/Cmd+K with `lazyOpen`, so
the first paint asks for no palette module and the module, its styles and `commands.js` load the
first time it is asked for. A Ctrl K typed in a field opens nothing. Each opening asks the API for
`units` and `sensors` (a failed answer leaves that list out). The verbs, each listed only while it
can be used: `go.inventory`, `go.sensors`, `go.discover`, `go.drivers`; `open.unit.<label>` and
`open.sensor.<id>` from those lists; `theme.toggle`; on a unit page `stream.<name>` (a switch),
`rec.start`, `rec.stop`, `unit.snapshot`, `unit.fit`, `tab.<key>` (each closed fold) and
`unit.rerecord` (danger `confirm`: the palette asks for a second Enter); on Find
devices `discover.rescan`. A verb presses the page's own control, so it takes the page's own path and
words; the palette computes and writes nothing. There is no verb for Learn or Kinds: neither is a
route.

**First run** (built 2026-12-22): an installation with no unit shows, on My devices, a
"Get started" panel, above the tools, with three numbered steps whose marks are the API's: a reader
is named when `/drivers` says `configured`, a device is seen when the same answer's
`summary.devices` is above 0 (no `/discover` call: that asks each reader again and fetches each
device's calibration, on every load of My devices), a unit is added when `/units` has one (so the
panel, shown only while the list is empty, never shows it done). The first step not done is the
current one, highlighted, and each step has its link on the right ("Drivers", "Find
devices", "Find devices"). The first step shows the reader's start command with placeholders
(`outpost-sensor serve --device DRIVER --name NAME --control-port P --ws-port P --recordings-port
P --installation FILE`), the `readers` entry that names it and a link to the command-line guide on
the docs site (the Workshop serves no docs). Drivers, Sensors and Find devices have their own empty
states: Drivers the same command, Sensors the private catalog's folder and where a page goes,
Find devices the reader's reasons and how to start one. No step counts are shown that the API does not
give.

| Path | Page |
| --- | --- |
| `/` | My devices: the units, searched, faceted, sorted and paged by `/units`, as picture tiles (the view the page opens in) or as a list; the choice is kept in the browser (`libs/web/parts`, `viewSwitch`). A tile is one link to the unit: the sensor page's first picture on the ground of `picture_ground` (a drawn icon where there is none), one state in words (a problem of the record first, then the connection), the label, the sensor's name and its kinds. The list has sortable headers, a 28 px thumbnail, the connection and the condition as a dot and a word, a problem's sentence as the tooltip, and 20 rows in a 1440 x 900 screen with no scroll. Above both: the search, the kind chips with the counts a click gives, and "More filters" (connection, condition, maker, place, order), which opens by itself when the address uses one of them; on a phone the kind chips are behind it too. The view's filters, order and page are in the address. An unchanged answer of the page's 5 s refresh redraws nothing, and a changed one keeps the focus |
| `/sensors` | Sensors, in two tabs with their counts. **Sensors:** the models as picture tiles (the view it opens in) or as a list, the choice kept. A tile is one link to the model's page: its photo, or its kind's icon drawn large where it has none, the name, the maker with how many are yours, and its kinds; Verified or Retired is said on the tile, and the foot says how many are drafts. Above: the search, the kind chips with the counts a click gives, and "More filters" (status, maker, catalog, order, and "Catalog folders": each catalog's folder, the private folder's sentence and why a catalog cannot be read, from `/catalogs`), which opens by itself when the address uses one of them. **What each kind can do,** from `/kinds`: one table, a row for each kind that has a sensor (its plain word with the icon, its sensors and how many are verified, how many are yours, the four lights, the drivers) that a chevron opens into the kind's card (its one-line `meaning`, why each light is what it is, what it carries, the drivers, the models, the units); one line names the kinds with none; what holds for every kind is behind the "?"; "Show the kinds with no sensor yet too" and "Kinds I own" (`?owned=1`) are at its right |
| `/sensors/{id}` | a sensor page (UXS-003, rebuilt 2026-12-28): its name, maker, status badge and what the status says in a few words, and one main button (your device, your devices, or Find devices). Then two pictures side by side: the maker's, with its kinds and credit, and what the sensor sees from above, drawn from its facts by `sensor-view.js` (a model whose facts do not say has its first lesson's picture; one with neither has the maker's alone). Then a tile for each lesson. Everything else is a fold, closed until asked for, each saying what it holds with the API's count: what the maker says ("N facts · N the device can be checked on", each fact opening on its quote and source), How it works, what was measured, your devices, the driver, the settings, the documents, on a draft "Mark it as working" (Promote, above), and About this page (the whole status sentence, Id, Kinds, Driver, Stage, Revision, Match, Units, Maker, Catalog, Documents). `?tab=KEY` names the fold opened last (`facts`, `how`, `measured`, `units`, `driver`, `settings`, `documents`, `promote`, `about`), and an address with one opens and lands on it |
| `/drivers` | Drivers (UXS-003): a tile or a row for each driver the answering readers have (Ready, or Needs software and what is missing), with the picture of a sensor whose page names it, search and kind chips (`?q=`, `?kind=`) and the Grid or List switch; one opens as `?driver=NAME`: ready or what to install, its status on each reader in the reader's words, and the sensors it reads. Under them the readers: a summary line from `summary`, the readers as a list (name, address, reachable or not as a dot and a word, the reason of one that does not answer) and the chosen reader's detail beside it (its offers as chips with the kinds' icons and short words from `kind_words`, its devices, its own drivers with each status as a dot and a word and each driver's kinds as chips, then protocol, contract and version as three label and value rows and the offers' kind ids), kept in the address as `?reader=`; stacked under 1100 px, and on a phone the list (scrolling inside itself) over the detail with the chosen row highlighted and the tables as stacked lists. With no reader: the note, the reader's start command with placeholders and the installation entry that names it |
| `/discover` | Find devices (UXS-003): how many devices were found and, in a line, how many are new, yours, changed or unknown (the API's `counts`), a "Looked at HH:MM:SS, N of M readers answered" line (from `checked_at`, `readers_answered`, `readers_total`) linking to Drivers and Look again; then up to four groups (New, Yours, Unknown model, Nothing seen), each with its count, a row for each device with its model's picture where the sensor page has one, its name, why it is there, a tag from `found_by_kind` (USB, named; the reader's sentence on hover) and its state as a glyph and a word, and the Add form (with Cancel), the details and the steps by hand opening under the row; a new unit is given a label and a place and added to the inventory, and moves to Yours. A unit changed since it was recorded has a Re-record button beside "Open LABEL", the same `POST /units/{label}/record` as the unit page, and the row says what was recorded. Under the devices, folded: "Something missing?" (the drivers that need software, from `/drivers`) and "Who looked" (each reader, its address and what it saw). Not built: a search, "Start a draft page", place suggestions and a next-free label |
| `/units/{label}` | the device page (UXS-003, rebuilt 2026-12-28): the live picture large, what is asked for most beside it, everything else a line that opens in its place. **Top:** the label, the model (a link), the status badges (`#unit-chips`), the kinds, and **Snapshot**, **Record** and, while a recording runs, **Stop** (with the elapsed time against the 300 s cap, the rate and the frames of each stream, and why it ended after); with no reader, **Find devices**. **The picture's card:** the live mark (or the state's word) on its corner, the viewer (`libs/web/viewer`, which opens the reader's browser face itself; mounted with `views`, `overlays` and `chrome: false`, so it draws no identity line, titles or Stats), a toolbar under the frame with the viewer's own switch (Colour, Depth, Point cloud, Wipe, Side by side), Overlays and Depth controls (moved into the `data-slot="view-modes"` slot) and Fit to screen, and a caption (a sentence from the received values: the best box's label and distance; with no box the nearest; with neither the streams running; under it the stats line). The frame has the stream's own aspect ratio (`--frame-ar`, from `streams.list`) and takes the card's width or the height the screen leaves, whichever binds; at 1440 x 900 the card is whole in the first screen and stays in sight while what stands beside it is scrolled. **Beside it:** what the sensor sees (its picture and its kinds' words), then folds: **Streams** (the reader's streams as switches with their modes), **Settings** (each setting's sentence with its source and, on demand, its full words, the id in the tooltip; Save as preset and Release), **Numbers now** (the latest stats numbers and the sensor's own view; its closed line says one stream's rate and its dropped count since start) and **Checks** (against the record, and the calibration; first and open when the record differs, with the reasons and Re-record from the device). **Under both:** **Recordings and runs** (the frames a second a recording keeps, the Observatory's recordings and snapshots of the unit, the older plain files, Replay), **Presets**, **Learning the camera** (the sensor, the lidar; the reader's numbers, Hold, a note), **Measure** (a phone), **What happened** (Moments: the unit's recordings and snapshots from `/units/{label}/runs`, its re-records from its history, and this page session's own events marked "this session"; or Lanes: Rate and Fill over the last 60 s, drawn from the stats numbers received since the page opened, a dot where the dropped count rose), **How it works** and **About this device** (model, serial, firmware, link, reader with its address in the tooltip, place, since, catalog, driver and SDK, only what the record, the reader and the sensor page give; the calibration entries; the History). Every fold is closed on arrival (except Checks when the record differs), has an address (`?tab=KEY`, opened by it) and closes on Escape. With no reader the picture is the model's, with the reason (`why`, `state`: reader offline, unit unplugged, no reader), and there are no controls and no lanes; What happened still lists what is stored. On a phone it is one column: the name and its buttons, the picture, what stood beside it, the rest. |
| `/web/{file}` | the pages' own files |
| `/lib/...` | `libs/web`, by allowlist: `tokens.css`, `ui.css`, `fonts/`, `status.js`, `brand.js`, `provenance.js`, `motion.js`, `lazy.js`, `sheet.js`, `confirm.js`, `confirm.css`, `palette/`, and for the viewer `viewer/`, `stage/`, `vendor/three.module.js`, `vendor/three.core.js`, `vendor/controls/`, `vendor/npm/`; of those only the files a page loads (`.js`, `.mjs`, `.css`, `.json`, `.woff2`, `.woff`, `.png`, `.svg`, `.jpg`, `.webp`, and a file named `+esm`, served as JavaScript): the READMEs and licence texts beside them are `404` |

**The controls are drawn from the reader's declaration, with no code for a maker or a model**
(RFC-0046 section 3.4a): a setting of type `bool` is a switch, `enum` a select of its `values`,
`range` a slider with its `unit`, `minimum`, `maximum` and `step`; the streams are a switch for
each of `streams.list`'s `offered`, and a select of the stream's `available` modes (resolution,
rate, format) when it has more than one: choosing one restarts a running stream in it, and a mode
picked for a stream that is off is used when it is switched on (R8, R16); the device's
capabilities are listed as the reader gives them, each with its origin (`device.origins`, RFC-0046
section 3.6): "from the device", or the maker's document as a link with its quote one click away.
The page test counts the controls against `device.settings` and checks the pages' code for a
maker's name.

**Each setting explains itself (V6).** Its short line is its `what` sentence (the stylesheet cuts
it to one line) and a link to its `source`; **More** opens the full sentence, the vocabulary term it
controls with that term's meaning (from the reader's `vocabulary.terms`, never written into the
page; a setting with no `term` says it is not in the vocabulary), its values or bounds and unit,
and the source URL. A stream switch has no `what` or `source` in the declaration, so it shows only
its mode.

**Detection (V7, PRD-007 FR10)**, among the controls and **only when the device declares
`compute.inference`** (a device that does not has no section, no threshold control and no
detections switch; the page test runs a second reader over a fake without a model). It shows, from
`device.capabilities` and `device.settings` alone: the **model's name**, its **sha256 shortened to
12 characters** (the whole one in the tooltip and under "Full sha256"), its **classes** (the count,
and the list on demand), its input size, where it runs and whether each box carries a distance;
and **the threshold, the device's own setting** (the one whose vocabulary `term` is `threshold`),
drawn as any range setting is (its sentence, its source, More) and drawn here, not in the settings
list. A device that does not name its model by a checksum says so. The detections stream is a
switch like the others; a stream the reader refuses shows the reader's reason beside its switch.
The viewer draws the boxes over the colour image with its own confidence floor, which only hides
boxes in the page ([`libs/web/viewer/CONTRACT.md`](../../libs/web/viewer/CONTRACT.md)). The pages'
code names no maker or model; the model is the device's data.

**Learning the camera (V6)**, under Controls: the page draws what the reader measured and
compares nothing (ADR-0042 decision 6, ADR-0005). The reader keeps the held reading and answers the
difference and the verdict (`stats.hold`, `stats.release`, `stats.compare`;
[`libs/sensor/CONTRACT.md`](../../libs/sensor/CONTRACT.md), "Comparing a held reading").

- **The numbers table**: one row for each number in the reader's `stats.compare` answer (rate,
  drops, fill, and the valid share, mean depth and spread of this connection's region, set by
  `stats.region`: dragged on the depth image or typed under it, in the viewer), with its label,
  unit and decimals from the answer, updated with each stats message.
- **Hold** keeps a copy of the depth frame on show in the page, and asks the reader to keep the
  numbers and the settings in force (`stats.hold`). The held frame is drawn beside the live one (one
  upload when held, and one more when the colour range or the theme changes; never per live frame).
  The table then shows held, live, the difference and the verdict, as the reader answered them, and
  the settings that changed since are the reader's `held.changed`. **Release hold** clears all of
  it. Nothing is written.
- **The verdict** and its tolerances are the reader's table (`outpost_sensor.compare.NUMBERS`, in
  `libs/sensor/CONTRACT.md`); the page has no table and no direction of its own. Status tokens only,
  as the reader answers them.
- **The note** is attached to the next recording started on the page (`record.start`'s `note`; the
  one note field of the page). With no recording it stays with the held comparison, in the page,
  until it closes; the page says so.

**Every address in the pages is relative**, so the Workshop works at `/` and mounted under
`/workshop/` (behind a proxy that strips the prefix): the pages' own `<base href>` is the Workshop's
root (`./` on `/`, `/sensors`, `/drivers`, `/discover`; `../` on `/units/{label}` and
`/sensors/{id}`), so a link, a stylesheet, a script, an import map entry and an API call
(`api/v1/...`) are written without a leading slash and resolve against it; a module's own imports
(`../lib/brand.js`) are relative to the module. One exception stays: the vendored bundles import each
other by `/npm/...`, so the import map keys `/npm/` and maps it to `./lib/vendor/npm/`.
`scripts/check_web_paths.py` (run by `make lint`) checks every page and module for a root-absolute
address, `tests/test_page_bases.py` the bases, and the page test opens every page, a live view and
a replay behind a prefix-stripping proxy and asserts no request leaves `/workshop/`. A path with a
trailing slash (`/sensors/`) is not a page. They draw what the API returns and compute nothing (ADR-0005).

**A unit's page opened away from the reader's machine** (built 2026-12-21; **changed 2026-12-23**,
ADR-0042's amendment of that date): the reader's browser face (`ws`) and recordings server are
opened by the page itself (ADR-0042 decision 5), so a loopback address there is the viewer's own
machine from a page whose `location.hostname` is not loopback. Such a page is **view only**
(the operator's decision: control stays on loopback). It makes no POST: no settings, no stream
switches, no recording, snapshot, preset or re-record (each of those is a POST, which the Workshop
refuses from another machine without the token, below), and no replay. It lists the unit's runs (a read
of the Observatory), and:

- **With the reader's public base** (`ws_public` in the installation, `reader.ws_public` in
  `/units/{label}/live`): it asks for the reader's token in a field of its own (`#remote-token`, a
  password field: never `prompt()`), keeps it in `sessionStorage` only (in a `try`: where storage is
  refused it lives as long as the page does), mounts the viewer with `live(ws_public, {token})` and
  **no `controls`**, and says in a plain sentence (`#remote-view-only`) that it is view only.
  "Use another token" forgets it. A wrong token is refused by the reader and draws nothing.
- **With none**: it mounts no viewer and shows one notice (`#remote-gap`) naming the address it was
  opened at and the reader's, and where to name a public one.

The page test (`remote_checks`) opens the real Observatory and Workshop pair at `127.0.0.1` (viewer
and controls), and at a mapped `lab.test` through a stand-in forward that does **no TLS** (real TLS
is not tested): the token asked for, a wrong one refused, the right one drawing view only with no POST,
no public base, and the POST checks below.

**A POST from another machine** (2026-12-23, the operator's decision): a POST that reaches the
Workshop through the Observatory's `/workshop/` mount from a Host that is not loopback needs the
reader's token, in the header `X-Workshop-Token`. The Observatory's own request is always from
loopback, so it passes the Host the browser used as `X-Forwarded-Host` (it replaces any the client
sent) and the page's token header; the Workshop decides (`server.py`). No `X-Forwarded-Host`, or a
loopback one: answered as before. Another: `401 unauthorized` without the right token, and
`403 remote_posts_off` when the Workshop has no `OUTPOST_SENSOR_TOKEN` (the same variable as the
reader's: 16 to 128 characters; an invalid one is exit 2). A refusal is sent before the body is read
and closes the connection. A GET is not asked for a token. `/units/{label}/live`'s `reader` also gives
`ws_public` and `recordings_public`, each `null` when the installation names none; `ws` and `recordings`
are what they were.

**Several catalogs** (RFC-0046 A2, built 2026-12-18, CAT-3). Every model the Workshop lists carries
`catalog`: `shared`, `private` or `other:<folder>`: in `/sensors`, `/sensors/{id}`, each `models`
entry of `/kinds` and the `sensor` of a `new_unit` offer. The same page `id` in two catalogs is
**refused with both files named**, in `problems` (the sensors, kinds and catalogs answers and the
Sensors page); neither page is listed and a unit naming the id has no page until one is renamed or
removed: no catalog overrides another. Without `catalogs` passed to `api.Workshop` only the shared
one is read, so a test or a caller that names none touches no one's documents folder.

### The depth view of a stereo unit (built 2026-12-23, not run on a camera)

The unit page of a unit whose sensor the stereo lesson has a `depth_view` for (`oak` and `d435`; the
lesson's `lesson.json` names, for each, the facts of the maker's useful range and, where the saved
calibration can give them, the paths of its focal length, image width and baseline) asks
`/units/{label}/depth-error` with the depth stream's width and gives the viewer what comes back. The
operator's answers of 2026-12-23 (`docs/wip/WORKSHOP-FROM-THE-LESSONS.md`, answers 1 to 5 and 13)
decide what it shows; a sensor's views are about that sensor only, so there is no curve of one
camera against the other.

- **The error band on hover (P1).** The viewer's depth readout chip reads `1.00 m ± 3.9 mm nominal`,
  and, when the unit's calibration was read, `1.00 m ± 3.8 mm calibrated`, then `dd 0.125 px
  assumed`. The disparity error is a number in Depth controls, changeable: the page asks the API
  again with it and gives the viewer the new coefficients.
- **Is the per-pixel multiply "computing" under ADR-0005? Decided: no, as a display transform; the
  model and every coefficient are the API's.** The viewer receives each model's `error_at_1m_mm` as
  a display parameter, the way it receives the near and far of its colour scale, and multiplies it
  by the square of the pixel's depth: one multiply for a value the viewer already holds, with no
  focal length, baseline or disparity error of its own. A round trip to the API for each pixel of
  each frame is not a design, and a table of errors at sampled distances would be the same multiply
  in a lookup. What would be computing is the page deriving `f` from a field of view, `B` from a
  calibration or `dd` into a coefficient; none does. A test compares the hover with the API's own
  number.
- **The colour scale (P2).** Clipped to the maker's useful range from the page's facts, spaced by 1
  / distance (`depthScale` of the viewer, off by default), a pixel nearer or farther shaded with no
  number. The OAK has both limits; the D435f only a near limit, and the viewer draws no far end for
  it.
- **The bench against the maker (P4)**, in Learning the camera: the error at 1, 2 and 4 m from the
  model (nominal, and calibrated when read), the maker's line where the page has one (the OAK's 2 %
  of the distance below 4 m, a source, with what it implies marked as an implication), and a
  measured column of `not measured`. It reads the unit's bench sessions
  (`/units/{label}/runs?role=bench`, kind `bench`); none exist, so it is the empty state, which says
  how a session is made. When one does exist it is listed with its link, and the cells stay `not
  measured`: the bench's result format is not built (RFC-0049 step L-4), so no number is read from a
  session.
- **Marking.** `nominal`, `calibrated`, `assumed`, `source` and `not measured` are drawn where the
  values are. No `example` value is drawn: the page has none.
- **The calibration's layout is a fixture's.** The paths for the OAK are those of the depthai
  calibration file as `libs/sensor/tests/fixtures/oakd-lite-calibration.json` has it (a made-up file
  of the real shape: socket 1's `intrinsicMatrix` and `width`, `extrinsics.translation.x` in
  centimetres). Reading an OAK's calibration on a device has not been done, so the calibrated line
  is tested on that fixture only. The D435f's saved calibration is a text dump with no hash, so it
  has no calibrated line.
- Not built: the OAK-against-D435f curves (the operator said no), the bench that makes a session,
  and a measured number from a session.
- Checked by `tests/test_depth_error.py` (the numbers: the lesson's formula, the width, `dd`, the
  calibration and the ways it is refused, the range, the bench rows) and
  `tests/test_workshop_pages.py` `stereo_view_checks` (the page: the hover text for each model, the
  clipping and the legend, the D435f's near limit only, the disparity error, the bench's empty state
  and a listed session, the one-screen rule at 1440 x 900, no sideways scroll at 390 px).

### The scan view of a lidar unit (built 2026-12-23, not run on a C1)

The unit page of a unit whose sensor the scanning-lidar lesson covers asks
`/units/{label}/scan-view` with the spin rate the reader measured (the scan stream's `rate_hz` in
the stats, to 0.1 Hz, asked again when it changes) and gives the viewer what comes back (the
viewer's `scanView`, off by default, libs/web/viewer/CONTRACT.md "The scan view"). The operator's
answer 6 of 2026-12-23 decides what it shows; every value is marked source, measured, assumed or not
measured (answer 13).

- **Rings labelled with the point spacing (P1).** Each ring's label gains the gap there, `2 m · 25
  mm`: the API's `gap_at_1m_mm` times the ring's radius (a display multiply of a coefficient the API
  computed, as the stereo view's `error_at_1m_mm` is). The step is the maker's, **labelled so**;
  with a measured point count it would be 360 degrees over it, labelled measured. The reader's scan
  is binned to 360 beams and its stats give no point count, so the page does not send one today: the
  route takes it for a reader that does.
- **The blind range (P2).** A dead circle at the blind range's true radius (3 px at least) and an
  inset at a 0.25 m view in the scan's lower left, so a 5 cm circle can be seen.
- **Range-accuracy bars, spacing bars and the zoom panels (P3).** Bars on each point, along the
  beam (the maker's plus or minus 30 mm range accuracy) and across it (the spacing between samples,
  half each side: what can hide, not an error), each by its own switch, under Numbers now's "Scan
  view" with the three other switches and the step's and blind range's sources. In "Learning the
  lidar" (the device page's Learning fold, renamed for a scan unit): three zoom panels at 1 m, where
  half the spacing equals the accuracy (4.77 m, from the API) and at the maximum range (12 m, white
  target), each a 200 by 130 mm view at one pixel to a millimetre with the points, the range
  accuracy, half the spacing and which is larger, and a chart of the two against distance. The
  maker gives the range accuracy only: it gives no bearing error, so the across-beam position error
  is not given, and the spacing is labelled as what can hide.
- **The spin rate beside the maker's (P4).** Under Numbers now: the reader's measured rate (marked
  measured) beside the maker's 8 to 12 Hz and typical 10 Hz (marked source); the points a turn and
  the angular step at that rate (marked **assumed**: the maker's sample rate is assumed to hold),
  beside the maker's. **A rate inside 8 to 12 Hz that is not the typical one is a note (an accent
  bar, no warning class or word); outside it is a warning.** With the scan stream off the rows say
  not measured and the maker's figures stay.
- Layout: the switches, the spin panel and the stream's numbers are in Numbers now; the scan panel
  is sized to the frame's height (a stylesheet rule for the scan's rank). An open fold takes no
  room from the frame.
- Checked by `tests/test_scan_view.py` (the numbers: the step and its source, the gap, the blind
  range, the crossing, the zooms, the spin levels, the bad requests) and
  `tests/test_workshop_pages.py` `lidar_view_checks` (the page against a real reader over the fake
  C1: the ring labels equal the API's, the switches, the zoom texts, the spin verdict for the
  measured rate and, by a route, for 11.2, 7.4 and 12 Hz, the stream off, the one-screen rule at
  1440 x 900, no sideways scroll at 390 px).
- Not built: a measured point count (the reader gives none), a click on a point to zoom to it (the
  three distances are fixed), the examples of the mockup's drawn room (the page draws the live scan
  only). Not run on a C1: the reader is over the fake C1 (10 revolutions a second, a room of two
  walls).

### The zone view of a time-of-flight unit and the camera beside it (built 2026-12-23, run on the fake sensor only)

The unit page of a unit with a time-of-flight sensor (the kind `tof8x8`) asks
`/units/{label}/tof-view` with the zones of the latest depth frame (the viewer's `depthGrid()`, an
opt-in read; about once a second) and draws what comes back (the operator's answer 8 of 2026-12-23).
The reader's stream is a depth image of 8 x 8 zones in millimetres: there is no per-zone status in
it.

- **Zones with their footprint (P1).** Under Numbers now, a top view of one row (the nearest zone's
  by default): each zone a rect at its measured distance, as wide as its own footprint there (edge
  zones wider); a zone with no distance is a cross at the top. Marked measured. In "Learning the
  sensor": the average footprint at 1, 3 and 4 m with the innermost and the outermost zone's
  (derived), the disagreement of the maker's two fields of view, and the fraction of a zone an
  assumed 50 mm object fills.
- **The camera beside it (P2).** A new optional field of the unit record, `camera`: `{unit, mount:
  {offset_mm: [x, y, z], yaw_deg, pitch_deg}, source: measured\|assumed, recorded, note?}`
  (units.py; the unit page shows it, and it is written by editing the units file: there is no form
  for it yet). The page mounts a second viewer on that unit's reader, shows its colour picture only
  and lays the API's zone quads over it, a dashed one for a zone the camera does not see. The mount
  is labelled with its own source: **an assumed mount says the camera is taken as aligned**. Without
  the field, a reader for the camera, or a field of view on its page, the panel says what is
  missing, marked not measured. The zone order is **assumed** (zone 0 at the top left as seen from
  the sensor).
- **The range now (P3).** One axis in millimetres with a tick every 1000, the maker's three ranges
  marked on it (their numbers on one line above), the nearest-to-farthest span of the zones now as a
  band on it, and a label that says which is which. Under it the maker's three ranges as a table
  (target, light, range, source: white 4000, grey 2450, white at 5 klux 1550 mm) and what ambient
  light and a grey target keep. The farthest zone now is not the range of this room, and the page
  says so. **Per-zone status is not given by the reader**: the row says "not given", marked not
  measured.
- A depth-only device has no view switch (nothing to switch between): the switch is for a unit with
  a colour stream.
- Checked by `tests/test_tof_view.py` (the numbers, the camera field, the bad requests),
  `libs/sensor/tests/test_fake_tof.py` (the fake VL53L8CX: 8 x 8, 15 Hz, a wall, an object, one zone
  with no distance) and `tests/test_workshop_pages.py` `tof_checks` (a real reader over the fake and
  a second one for the camera: the rects equal the API's row for the zones the page sent, the range
  marks, the grid's polygons, the states by a route, the one-screen rule and 390 px).
- Not built: the camera's real lens and distortion (a pinhole of the page's field of view), a form
  to record the camera and its mount, the real VL53L8CX driver (the reader has none, so no real
  sensor has been read), per-zone target status. Not run on a ToF sensor.

### The inertial view (built 2026-12-23, run on the phone simulator only)

The unit page of a unit whose sensor the inertial lesson covers has "Held still" under Numbers now
(`/units/{label}/imu-view`, the operator's answer 9). The viewer keeps a minute of the unit's imu
samples when asked (`imuHistory`, off by default, at most 6000 samples); the operator presses Start
and End (or "Use the last 10 s") while the unit is held still, and the page POSTs exactly those
samples. **The Workshop cannot tell that the unit was still**: the window is the operator's, and the
page says so. The API judges the window first: a unit that turned (the mean rate above 1 deg/s,
**assumed**) or was shaken (a spread above it) is "not still: the unit turned at X deg/s during the
window", and **no bias, drift, noise or gravity number is given**; a spread of exactly zero is
"noise not measurable: zero spread (a simulated source?)", with no noise and no "outdoes after"
number. The phone simulator turns at 0.5 rad/s with no noise, so it shows both. For a still window
the page draws the drift of each axis's integrated angle against the assumed bias, the bias and
noise and the angle error they imply after 1 and 10 minutes, when the bias outdoes the noise, the
gravity check, the largest rate (against the range when the page has one) and the unit's orientation
beside the raw integration of its gyro, each marked measured, source or assumed. Under Numbers now a
value is a label on the left and its value on the right with its chip after it (as The Moment pane
has them), never a chip inside a sentence. A panel with nothing to compute from says "no data: needs
..." and is marked not measured: **before a window, each panel of the phone; always, each panel of
the BNO085 (no driver) and of the EV3 gyro (its rate does not reach the reader), which shows the
maker's figures and the reset budget instead**. Learning the sensor holds the assumed bias with its
errors, the BNO085's fused figures and the EV3's budget.

- Checked by `tests/test_imu_view.py` and `tests/test_workshop_pages.py` `imu_view_checks` (a real
  reader over the phone simulator: the page against the API's own answer for the samples it posted)
  and `tof_checks` (the no-reader units).
- Not built: fitting noise and bias over several window lengths (the noise-against-bias figure is
  from one window), a drawn saturation band on the plot, the reset button and the time since a reset
  of the EV3 gyro (no rate in the reader), the BNO085's fused outputs, a window longer than 6000
  samples. Not run on a phone: the simulator's gyro turns at 0.5 rad/s, so its "still" window shows
  a large bias, which the page reports as measured.

### The detections view and the camera view (built 2026-12-23, run on the fake camera only)

An OAK unit's page has "Boxes now" under Numbers now (the operator's answer 10), and a colour
camera's (the OAK's, the D435f's, the iPhone's main camera) "Pixels and blur" (answer 11). Both ask
the API for every number; the page draws what it answered, each value marked source, measured,
derived, assumed or not measured, in label and value rows with the chip after the value. The
viewer's opt-ins are `detectionHistory` and `modelPicture` (the boxes and ten seconds of messages,
and the network's input picture, `model_input`) and `pixelFootprint` (viewer CONTRACT).

- **Labels** (one set for every view of the unit page, the LEGO sensors' too): every value carries
  one of **source** (a maker's document), **device** (what the device reports of itself: the
  model's name, checksum, threshold and input size, a stream's declared size), **measured** (taken
  here from the stream or the gate), **derived** (worked out from the others), **assumed** (typed
  or chosen, not measured), **example** (an illustrative value from a lesson, never a reading) or
  **not measured**. A value worked out from an assumed one, such as the footprint at a distance
  the operator set, is **derived**, and the page says from what.
- **Boxes now:** the model's name, **checksum** (twelve characters, the whole one on hover), the
  camera's threshold and the model's input size, all read from the reader and marked **device**;
  the operator types the width of an object of each class (**assumed**, kept for the page only);
  each box then has its drawn width beside the width it should have at its depth, two distances
  with their errors (by size, derived; by depth, the maker's 2 % below 4 m, source), its margin
  over the threshold (a box within 0.1 is flagged near) and its width in the model's picture; the
  chart is box width against depth with a curve for each width typed; flicker counts a class
  appearing and vanishing over the window; the network's picture is the `model_input` stream, with
  the boxes drawn over it, **off until the stream is switched on**. The depth region the camera
  took each distance from is not published, so it is not drawn.
- **Pixels and blur:** hovering the colour image reads the patch one pixel covers at the depth under
  the pointer (measured, the depth sampled at the same place in the picture) or, where there is no
  depth, at a distance the operator sets (**assumed**, 2 m to begin with); the focal length is the
  device's own calibration (measured) with the nominal one beside it. The blur is the speed (an
  assumed 0.5 m/s, changeable) times the frame's exposure time (`exposure_us` in the reader's stats:
  the fake gives it; the OAK's and the D435f's are read from their SDKs' frames and **have not been
  run on a device**) over what a pixel covers; with no exposure the row says "not given".
- **Not run on a device:** the OAK's `passthrough` for the model's picture and both drivers'
  exposure reads. The depth is taken as aligned to the colour camera only on the OAK (the driver
  asks for it; not checked).
- Checked by `tests/test_detections_view.py`, `tests/test_camera_view.py` and
  `tests/test_workshop_pages.py` `detections_camera_checks` (a fake camera behind a real reader,
  the page's own request re-asked of the API).
- Not built, by the operator's answer: the comparison of two cameras' images. Not built: the
  slant test of a rolling shutter, the recording mode that lowers the camera's threshold, the
  right-or-wrong calls panel, a change of model flagged between two runs, a width remembered between
  visits, and a drawn depth region.

### The measurement views of the iPhone (built 2026-12-23, not run on a phone)

The operator's answer 7 of 2026-12-23 (the bench, the smallest object, what the stream gives now,
the Measured tab, the camera ruler) and answer 13 (marking). **Measured facts live apart from the
maker's**: `<state>/measured/<sensor id>.json`, model-scoped, each fact naming its unit, the
device's serial and firmware, its date, its conditions and how it was found. A sensor page is never
written, and `tests/test_measured.py` compares its bytes before and after a keep.

- **What the stream gives now (P3)**, first under Numbers now: the depth image's size (from
  `streams.list`), the stream's rate and the valid pixels (the reader's stats), each marked
  measured; the range and the field of view, not measured until kept. **Keep as measured facts**
  posts the three stream numbers with the typed conditions; the row then shows what was kept, with
  its date.
- **The Measure tab** (added when the API says the unit has things to measure; before Runs): **the
  LiDAR bench (P1)**: tape distances (0.5 to 4 m) by target (light or dark, matte) and light
  (indoors or daylight), every cell not measured, with the bench sessions read from the Observatory
  as the stereo bench does (`role=bench`: none exist, so the empty state says how a session is made
  and that the bench is not built); **the smallest object (P2)**: widths to try (100, 50, 25 mm,
  marked assumed), every result not measured; **the camera ruler (P5)**: the operator types the
  ruler's width and the taped distance, shows the colour view and **clicks the ruler's two ends on
  the frame** (the viewer's `setRuler`); the API computes the field of view, the pixel footprint and
  the pixel angle from those points (`camera-ruler`), each marked measured, and "Keep as measured
  facts" stores the field of view and the pixel angle. The page computes none of it.
- **The sensor page's measured facts (P4)**: the model's wanted facts (seven for the iPhone), each
  with its value, unit, date and conditions or **not measured**, what the maker says (the page
  states none, marked source) and how it is found; the fold says a measured fact is never mixed
  into the maker's, which stay as they are. A model with nothing to measure has no such fold.
- Checked by `tests/test_measured.py` (the lists, the keeps, the refusals, the ruler's arithmetic
  against the lesson's forward formula, the plan) and `tests/test_workshop_pages.py`
  `phone_view_checks` (the stream's numbers against the canvas, a keep and what it wrote, the bench
  and smallest-object cells, the ruler by two real clicks against the API's own answer, a keep of
  it, the sensor tab's rows after and before, the one-screen rule at 1440 x 900, no sideways scroll
  at 390 px).
- Not built: **the bench that makes a session and its result format** (so no cell of the bench or
  the smallest object can hold a number: RFC-0049 step L-4), a measured range or error, and a
  measured fact from a recording. Not covered: a real phone (the reader is over the phone simulator,
  whose colour image is 64 by 48 pixels, so the ruler's click precision is coarse); a stream fact is
  trusted as the page sent it (the Workshop cannot read the reader's stats itself).

## The RPLIDAR C1 at the desk (built 2026-12-20, not run on a C1)

The C1 (`sensors/lidar`, the `rplidar` driver, a `scan2d` stream) is offered, accepted, drawn,
recorded and promoted at the level of the depth cameras, by the same code: nothing in the pages or
the API names it. What differs from a depth camera, and why:

| What the Workshop does | A depth camera | The C1 |
| --- | --- | --- |
| Discover offers a plugged-in device (`new_unit`, `known_unit`) | by the page's `match` | the same; the page's `match` is `RPLIDAR model 0x4?` (Slamtec's SDK names a model's high nibble 4 the C series; no line read gives the C1's own byte, so the pattern waits for a unit). The offer says how the device was found (`found_by`): the USB ids `10C4:EA60` are a candidate filter, not an identity |
| The units file, Inventory | the unit's serial, firmware and factory calibration (a hash and a file) | the serial is the lidar's own (the 16 bytes of `get info`, in hex), the firmware as `major.minor`; **no calibration is recorded**: the protocol read has none |
| The unit page's live viewer | depth and colour panels | the scan panel (`libs/web/viewer`, "The scan panel") |
| Controls: streams, settings generated from the device | switches, a mode select, a control for each setting | the one switch (`scan`); **the settings say there are none** ("This device declares no settings...") because the driver declares none: the protocol read documents no setting of the C1's that it applies |
| Presets | saved from the settings in force, applied again | **hidden, and refused by the API**: a preset of no settings is `422 invalid_preset` ("settings must be a non-empty object"), the page shows no Save button and says the device has no presets |
| The stale check | firmware and the factory calibration's hash | the firmware; the calibration is `none` (no calibration to compare: a hash of nothing is not a check), said in words on the page |
| Learning the camera (Hold, the numbers, a region) | the reader's numbers beside a held depth frame | **not applicable**: Hold and the numbers work on a depth frame and a region of it, and a scan has neither; the page says so and keeps the note field (a note is attached to the next recording). The reader still counts the scan's rate and drops in its stats message |
| Record, Snapshot, Recordings, Replay | the reader's own | the same: the scan is recorded as `foxglove.LaserScan` with the range limits in the channel's metadata |
| The maker's dump | the OAK's pipeline, the D435's advanced-mode JSON | none: the C1 gives no dump, the page says so |
| The sensor page and Promote | `outpost-sensor check --report` then Compare and Promote | the same: `check --device rplidar --serial PORT --report FILE`; `range_max_m` and `blind_range_m` name `scan.range_max_m` and `scan.range_min_m` and agree with the device, the other facts name no term |
| The kinds table | `live` true | `scan2d`'s `live` is true (the message and the panel); the other columns are false |

**Current choices** (the documents do not make them): the `match` pattern above; the page keeps no
`usb` match (the ids are the adapter's); the empty calibration is "none" and not a hash; a preset
of no settings is refused, not made; Learning is "not applicable", not a scan's own statistics; a
number fact may name a per-mode list term (Promote, above).

The page test (`test_workshop_pages.py`, `lidar_checks`) runs the fake C1 on a pseudo-terminal
behind a real `outpost-sensor serve --device rplidar` and a Workshop, and drives Discover, the unit
page (the scan panel, the no-settings message, recording and a snapshot, the stale check and
Re-record) and Promote in a temporary catalog.

## The iPhone at the desk (built 2026-12-20, not run on a phone)

The iPhone 15 Pro (`sensors/iphone15pro`, the `iphone` driver, five streams over the phone wire)
is offered, accepted, drawn, recorded and promoted at the level of the depth cameras and the C1, by
the same code: nothing in the pages or the API names it. A phone has no USB to look at, so the one
real difference is how the Workshop learns it exists. What differs from a depth camera and why:

| What the Workshop does | A depth camera | The iPhone |
| --- | --- | --- |
| How the Workshop learns the device | a reader started by the operator over the plugged-in device; Discover asks each reader (`devices.list`) | the same: a reader started by the operator with `outpost-sensor serve --device iphone --serial HOST:PORT` and named in the installation file's `readers`, as every reader is. **No form and no network scan**: the address is the operator's word, given once on the reader's command line; the driver has no discovery (RFC-0046's amendment leaves it out; it would need a dependency). The offer says so (`found_by`: "named by the address it was started with ...") |
| Discover offers a new unit | by the page's `match` | the same; the page's `match` is `iPhone16,1*` (the iPhone 15 Pro's model identifier, with the simulator's " (sim)" suffix let through; the app, not built, sends what it sends: a model the pattern misses is a "model the catalog lacks") |
| The unit's serial | the camera's serial | **the phone's address `HOST:PORT`** (the app has no serial, WIRE.md): a phone whose address changes (DHCP) is a new device to the Workshop, offered as a new unit and not matched to the old record; the operator edits the unit's serial or gives the phone a fixed address (current choice) |
| Firmware, calibration | the camera's firmware and its factory calibration (a hash and a file) | the firmware is the **OS version** (`18.2`); the app and wire version are in the draft's notes (`ios app NAME, phone wire 1`), not compared; **no calibration is recorded** (the driver's calibration is empty since 2026-12-20: the lens is each image message's own intrinsics), so the stale check says `none` as the C1's does |
| The unit page's live viewer | depth and colour panels | colour, depth, **IMU** and **pose** panels (`libs/web/viewer`); the **depth confidence** has no panel and the viewer lists it under "Channels not drawn" (IP-2b not built) |
| The pose's rule | n.a. | visible in the pose panel from the channel's own metadata: "tracking states: normal, limited, not_available; only normal poses are published, a pose in any other state is counted and withheld"; a phone whose tracking is never normal draws no pose and the panel says "no pose: tracking not normal or no data". The pose's four conditions (RFC-0046 I3: recorded with its tracking state, never the truth a run is scored against, simulated not passed through in MuJoCo, out of the navigator's decisions until measured) are not the Workshop's to enforce and it takes no part in them: it draws and records the channel |
| Controls: streams, settings generated from the device | switches, a mode select, a control for each setting | five switches (one per stream; the phone offers one mode each); **the settings say there are none** (the driver declares none) |
| Presets | saved from the settings in force | **hidden, and refused by the API** (`422 invalid_preset`), the page says the device has no presets: the C1's rule |
| Learning the camera (Hold, the numbers, a region) | the reader's numbers beside a held depth frame | **applies**: the phone has a depth stream, so Hold, the numbers table and a region are the cameras' own, over the phone's 16-bit millimetre depth |
| Record, Snapshot, Recordings, Replay | the reader's own | the same: a recording holds the colour, depth, depth confidence, IMU and pose channels (`foxglove.CompressedImage`, `foxglove.RawImage` twice, `outpost.Imu`, `foxglove.PoseInFrame`) beside the calibration and stats |
| The maker's dump | the OAK's pipeline, the D435's advanced-mode JSON | none: the page says so |
| The sensor page and Promote | `outpost-sensor check --report` then Compare and Promote | the same: `check --device iphone --serial HOST:PORT --report FILE` against the phone or the simulator; **no fact of the page has a `term`**, so Compare gives every fact `not_checkable` and Promote records only that the check passed (below) |
| The kinds table | `live` true | `imu` and `odometry` are live (the viewer's panels); `depth_confidence` is not (no panel) |

**Current choices** (the documents do not make them): the `match` pattern above; the address as the
phone's serial; no form to add a phone (the reader and the installation file are the way, as for
every reader); no `term` on any fact of `sensors/iphone15pro`: the page's facts are Apple's
product-page claims (`lidar_scanner`, `main_camera_mp`, `main_camera_focal_length_mm`,
`main_camera_pixels`, `ultra_wide_fov_deg`, `video_4k_fps`, `gyro`, `accelerometer`, `barometer`,
`usb_gbps`) and the vocabulary has no term that names one
clearly (`imu.axes` is a list of the sensors a chip has, `depth.confidence` says the device gives a
confidence and the page has no fact of that), so none was added and Promote's verdict for the phone
is "the check passed, nothing compared"; the app and wire version recorded in the notes and not in the
stale check; the empty calibration, changed in the driver for this; the limited-tracking phone
is shown by a second reader in the page test, not by a control on the page.

The page test (`test_workshop_pages.py`, `iphone_checks`) runs the phone simulator
(`libs/sensor/tests/serve_phone_sim.py`) behind a real `outpost-sensor serve --device iphone` and a
Workshop, and drives Discover (the offer, how it was found, accepting, the known unit), the unit page
(five switches, no settings, no presets, Hold, the four panels with the pose's rule, the Phone card
after the pose (the status is no switch) and the depth confidence under "not drawn"), a recording
read with the `mcap` package (the five channels and `/phone/phone_status`), the stale
check and Re-record, Promote in a temporary catalog, and a second phone whose tracking is `limited`.

## Training projects (RFC-0059 steps P1, P2b and P3a, built 2026-12-27 and 2026-12-28)

A project is the record of why a training was run: the problem, the goal, the baseline, the test
sets,
every attempt with its one change and its counts, and how it ended. The Workshop checks a job and
keeps which request it became ("Launching" below). Its server starts nothing, calls neither Mission
Control nor a trainer, gives no go, and holds no token of theirs; its page calls Mission Control.

**Where.** `<state>/projects/<id>/events.jsonl` (`<state>` is `--state`, `layout.workshop`), made by
`apps/workshop/src/outpost_workshop/projects.py`. Without `--state`, every route is
`503 no_state_folder`.

**The id** is a slug of the title (ASCII, at most 40 characters) and the UTC date,
`get-the-duck-2026-12-27`, with `-2`,
`-3` after it when taken; it must match `[a-z0-9]+(-[a-z0-9]+)*-YYYY-MM-DD(-N)?` (at most 80
characters) before any path is
built, and a name that does not is `404 not_found`. A folder that is a symlink out of the projects
folder is not a project.

**The event format** (version 1): one JSON object a line, keys sorted, `\n` after each.
`{n, prev, time, client, kind, ...}`: `n` counts from 1; `prev` is the sha256 of the previous line's
bytes without its newline (`null` for the first); `time` is UTC; `client` is the caller's
`X-Client`. The first event is
`create` and carries `format: 1`. The project is the fold of its events (`projects.apply`), by the
same code on a write and
on a read.

| `kind` | Fields | Rule |
| --- | --- | --- |
| `create` | `format`, `title`, `problem`, `project_kind` (`policy` or `vision`), `robot`, `environment` (both required for a policy), `baseline {used, model_sha256?, commit, note?}`, `goal`, `sets` | the baseline carries the commit it was scored at |
| `edit_goal` | any of `problem`, `baseline`, `goal`, `sets` | only before the lock; a set that has counts stays |
| `lock_goal` | `goal_sha256` | the sha256 of the goal's canonical JSON (sorted keys, compact, UTF-8); once |
| `amend_goal` | `reason`, `goal` and/or `sets`, new text | only after the lock; the event keeps nothing but the new text, the fold keeps old and new together (`amendments`) |
| `add_attempt` | `id` (`a1`, `a2`, ...), `label`, `parent` (an attempt or `null` for the baseline), `change`, `expected` | the id is the next number |
| `attach_ref` | `target` (`project` or an attempt), `ref` | |
| `record_outcome` | `attempt`, `state` (`done`, `failed`, `stopped`), `reason` | a reason is required for `failed` and `stopped`; the latest event wins, the others stay in the file |
| `record_scores` | `target` (`baseline` or an attempt), `set`, `passes`, `scenes`, `runs_per_scene`, `contacts`, `commit`, `source` (a reference) | `passes` is at most `scenes * runs_per_scene`; the set must be one of the project's |
| `launch` | `attempt`, `request_id`, `job_id`, `trainer`, `trainer_kind`, `goal_sha256`, `changed` (the parts that differ from the parent's job, or `null`) | the attempt is still planned; the goal is the one in force; a project takes the same job once; the first one locks the goal (`lock.launch` names the attempt); `changed` is against the parent's job as the page gave it |
| `draft_conclusion` | `outcome`, `winner?`, `reason`, `learned` | a proposal, replaced by the next; changes nothing else |
| `conclude` | `outcome` (`winner`, `none_good_enough`, `stopped`), `winner`, `reason`, `learned` | a winner names an existing attempt recorded as `done`, and only with the outcome `winner`; after it every write is `409 concluded` |

The goal is `{measure, direction (higher|lower), limits [text], decision_rule {runs_per_scene 1..20
(3), alpha (0.05), candidates_per_set 1..10 (1), text?, good_enough? {at_most_fewer, drives}}}`.
`good_enough` (RFC-0059 section 4.2a, 2026-12-31) makes the goal ask whether an attempt is about as
good as what is used today, not whether it is better: at most `at_most_fewer` passes fewer over at
least `drives` drives a side. It is left out of a goal that does not ask it, and an older Workshop
shows a project that has it as a broken chain.
A set is `{name, role, scenes?, note?}` with one role of `select_on`, `choose_on`, `must_hold`,
`decide_on`.

**References** are typed and name a thing, never copy it: `{type, id}` with `type` one of `request`,
`job`, `training_run`,
`model` (the id is its sha256), `evaluation`, `lab_run`; or `{type: "external", label, repository,
commit, record_id}`, shown as text
and marked "outside the lab". Nothing else is accepted in a reference.

**The chain.** A read replays the file. A line that is not JSON, whose `n` or `prev` is not what it
should be, or that breaks a rule is
a **broken chain**: the answer holds the project as far as it was sound and `chain: {ok: false,
error: {event, message}}`; every write is
`409 chain_broken`; nothing is repaired. A last line with no newline after it (a write cut short,
never answered) is not a break: a read
leaves it out (`chain.torn_tail` is its length), and the next write cuts it off first. A write takes
an exclusive `flock` on `<id>/.lock`, so
two threads and two processes queue, re-reads and re-checks the file, and appends one line in one
write, flushed. *Not covered:* the chain
cannot tell that the last line was changed (nothing after it holds its hash); `chain.head` is the
hash to keep elsewhere.

**A create** is made whole in a folder whose name is no project's id (`.new-…`) and then renamed,
so a crash leaves no half-made project; a `.new-…` folder left by a killed process is never read and
may be deleted. **The list** reads every project's file on each request: at the limits (500 projects
of 2 MiB) it is slow, and nothing is cached.

**Routes** (`GET` read, `POST` write; an answer is the project as `GET /projects/{id}` gives it):

| Route | Answer |
| --- | --- |
| `GET /projects` | `{projects: [{id, title, kind, robot, environment, status, created_at, updated_at, attempts, locked, amended, outcome, chain}], problems: [{id, reason}], limits, roles, ref_types}`, newest first; `problems` holds a folder with no events. `score_drives: true` (2026-12-31): a score may carry each drive, asked by `outpost-runner project scores` before it sends them |
| `GET /projects/{id}` | `{id, title, problem, kind, robot, environment, baseline, baseline_scores, baseline_refs, refs, goal, goal_sha256, goal_state (open, locked, amended), lock {at, by, goal_sha256}, amendments, sets [{name, role, role_text, scenes, note}], attempts [{id, label, parent, change, expected, outcome {state, reason, at, by}, refs, launches [{request_id, job_id, trainer, trainer_kind, goal_sha256, changed, at, by}], scores [{set, passes, scenes, runs_per_scene, contacts, commit, source, comparable, at, by}]}], draft, conclusion, decisions [{set, attempt, verdict (better, worse, not_shown, null: no verdict, words say why), words, p, level, up, down, level_scenes}], status (open, concluded), events, chain {ok, events, head, torn_tail, error}, ref_types}`; `comparable` is false for a count at a commit other than the baseline's (a prefix of 7 or more digits matches) |
| `POST /projects` | a `create` body `{title, problem, kind, robot?, environment?, baseline, goal, sets?}`; `201` |
| `POST /projects/{id}/attempts` | `{label?, parent?, change, expected}`; `201` |
| `POST /projects/{id}/refs` | `{target, ref}` |
| `POST /projects/{id}/outcome` | `{attempt, state, reason?}` |
| `POST /projects/{id}/scores` | `{target, set, passes, scenes, runs_per_scene, contacts, commit, source, by_scene?}`; `by_scene` is `[{scene, passes, contacts, drives?}]`, one for each scene, and must add up to the totals (`400`); without it the answer has `by_scene: null`. `drives` (2026-12-31), for every scene or for none, is `[{run, passed, ended, contacts, path?}]`, each drive of the scene: its key in the Observatory, whether it counted, the runner's code for how it ended (`runfile.ending`; an unknown one is kept), touches, and where it went, 2 to 40 points `[x, y]` in metres **in the frame of the set's `rooms` drawing**: whoever sends it brings it there. They add up to the scene's counts. A score sent again that is the same in everything but the drives it lacked (commit by prefix, source equal) gets them and stays one score, with its first date; any other is a new one |
| `GET /projects/{id}/drives?set=&scene=` (2026-12-31) | `{set, scene, runs: {<run>: {path, href} or null}, why}`: the Observatory's page of each drive behind one scene's counts, `null` for one this Observatory does not have; no Observatory named: `runs` is empty and `why` says so |
| `POST /projects/{id}/rooms` | `{set, title?, rooms: [{id, family?, start, goal, boxes: [[name, x, y, half_x, half_y, yaw]]}]}`, metres and radians: the shapes of a set's scenes, to draw them. The newest is kept as `rooms[set]`; it is a drawing and no score reads it. `title` is the set's name in plain words, shown with `set` and given back on `sets[]`; left out, the one there stays |
| `POST /projects/{id}/practice` | a vision project's: `{things: [{name, from: test or corrected, taken_for?, object?}]}`, at most 100, the whole list each time; kept as `practice {things, at, by}`. Names only: a test's own pictures are never practised on. `object` is `site/thing` in Mission Control. `409 not_vision` for a robot policy |
| `POST /projects/{id}/goal` | `{problem?, baseline?, goal?, sets?}`; `409 goal_locked` after the lock |
| `POST /projects/{id}/goal/lock` | `{confirm: true}` |
| `POST /projects/{id}/goal/amend` | `{reason, goal?, sets?, confirm: true}`; `409 goal_not_locked` before the lock |
| `POST /projects/{id}/launch/check` | `{attempt, job, parent_job?}`; writes nothing; the answer is under "Launching" |
| `POST /projects/{id}/launch` | `{attempt, job, parent_job?, request_id, goal_sha256, confirm: true}` |
| `POST /projects/{id}/draft` | `{outcome, winner?, reason, learned}` |
| `POST /projects/{id}/conclude` | `{outcome, winner?, reason, learned, confirm: true}` |

**Who writes.** The gates are the Workshop's own and unchanged (Host, Origin, `application/json`,
the reader's token for a POST from
another machine). A project write needs one `X-Client` header, 1 to 40 characters of
`[A-Za-z0-9._-]` (`400 client_required`); the page sends `operator`, an agent its own name. It is a
record, not a proof, and is stored in each event. Lock, amend, conclude and launch need
`"confirm": true` in the body
(`428 confirmation_required`). The Observatory's `/workshop/` mount passes `X-Client` on
(`WORKSHOP_FORWARD`).

**Limits** (`limits` in the list's answer): 500 projects; 1000 events and 2 MiB of file a project;
64 KiB an event; 200 attempts;
12 sets; 200 rooms a set and 80 boxes a room; 50 references on the project and on each
attempt; 20 launches an attempt; 400 counts; 20 limits in a goal; title
120 characters, problem 4000, a text
2000, a reason 1000, a line 200. A text over its size is `400 too_long`, a count over its limit `409
limit` (or `400 too_many` for a goal's limits and sets), an event over its size `413 too_large`.
Text has no control character (a new line only where a field is a paragraph).

**Errors** beyond the usual: `404 no_such_attempt`, `422 no_such_set`, `409 set_in_use`, `409
winner_did_not_finish`, `409 unknown_format`,
`409 bad_history`, and for a launch `422 job_refused` (the lab's own words), `409 attempt_ended`,
`409 goal_changed`, `409 already_launched`, `409 installation_unreadable`.

**Launching** (RFC-0059 section 6, step P3a). The page does it in four steps:

1. `launch/check` holds the job to `learning.job`, the lab's own rules, and to the installation's
   `trainers`. It answers `{job, job_id, trainer, unchecked, differences [{part, word, was, now,
   learns}], changes, goal_sha256, locks_goal, note}`. `differences` is against `parent_job` (`null`
   without one); `changes` counts those that can change what is learned. More than one is warned of,
   not refused.
2. The page itself records the job with Mission Control: `POST training-requests {job, note}` on
   this origin (`/control/`), with Mission Control's ordinary token when the browser has one. The
   note holds ids and the goal's hash, no text a person typed.
3. `launch` keeps the request's number. The Workshop checks the job again and works out its id
   itself. The number is the page's word, never checked by the Workshop: the page shows a request
   whose job id is another as unknown.
4. The browser opens Mission Control's approval screen, which shows the job Mission Control stored.
   The approval token is asked for there and never here.

If the page stops between 2 and 3, Mission Control has a request the project does not name. The same
job checked and launched again finds that request, since Mission Control keeps one a job.

On a trainer of kind `manual` the page stays, and offers the job file to hand to the machine's
owner. The state shown is Mission Control's, read when the page is opened or looked at again.
`GET /trainers` answers `{trainers: [{name, kind, accelerator, memory_gb, max_runtime}]}`, never a
host, a user, a key file or an owner. The page works only behind the Observatory, where Mission
Control has the same origin; on the Workshop's own address it says so.

**The pages' policy.** Every `.html` answer has a `Content-Security-Policy`: scripts are this app's
files and the page file's own inline ones by hash, so markup in a project's text runs nothing. The
unit page alone also has `'unsafe-eval'` (its message decoder needs it). *Not covered:* a script of
another app on the same origin; an open approval screen shares its origin with every app.

**An older Workshop** does not know `launch` and shows such a project as a broken chain. It repairs
and writes nothing.

**The pages** `/projects` (the projects as picture tiles or a list, searched and filtered by kind and
status in the page with the choice in the address, and the form that makes one behind
"New project") and `/projects/{id}` (in front the test rooms of one set from above, coloured by how
one of them did in each, one room large, and a strip of what is used today and every attempt;
`?set=&who=&cmp=&room=&why=` keep what is chosen;
the goal, the attempts, what was learned and the rest are
folds, with a form for every write)
draw the API's answer. The page works out one thing: which rooms differ between two of them,
where one drive apart is shown as maybe luck. A
project with a `decide_on` set also shows "Is it better?", the API's `decisions`: `[{set, attempt,
verdict (better, worse, not_shown, or null), words, p, level, up, down, level_scenes}]`, RFC-0059
section 4.2's rule (`runfile.decision`) on the passes of each scene, against what is used today. The
With `good_enough` in the goal the verdict is `good_enough`, `not_good_enough` or null, `p` and the
scene counts are null, and three fields are added: `fewer` (negative when the attempt passed more),
`at_most_fewer`, and `broken`, the limits not kept in words: more touches or falls than today's,
or a pass lost, a touch or a fall on a `must_hold` set (falls only when the scores list their drives,
and the words say when they do not). A `must_hold` set counts with each side's first score at the
deciding score's own commit, else its first. There is no verdict until every `must_hold` set is
scored for both. The page shows the words under "Is it good enough?". In both, the
first `candidates_per_set` attempts read on the set, each by its first score; no verdict when the
goal was not locked before or was changed after, or when the commit, the scenes or the number of runs
differ. For an attempt the same answer stands in front (2026-12-31), with both sides' counts and the
ending most of its failed drives share. A score with `drives` also shows the failed ones counted by
how they ended, each drive's path in the room drawings, and one room's drives with a link to each.
A score without `by_scene` shows its totals only; what a person typed is written with
`textContent`. Both
work at 390 px, in both themes, and
behind the `/workshop/` mount. **Not built (P3b):** the approval is not carried to the machine. After
the go a person types one command on it. An agent reads projects through the MCP server below and
cannot change them there.

## Worlds (RFC-0063, built 2026-12-28 and 2026-12-29)

A world is a simulated place a person made: a short list of building steps, and the world file built
from them. The Workshop keeps worlds and makes them from words. It brings no robot up in one: Mission
Control reads a world through the Observatory's `/workshop/` and sends its content to the robot's
host service, and each run keeps its own copy for the replay.

**Where.** `<state>/worlds/<id>/events.jsonl`, one line an event, appended and never rewritten, and
`<state>/worlds/<id>/<n>.json`, the world file of version `n` as it was built then
(`libs/worlds/src/worlds/store.py`). Requests in words are `<state>/world-asks/<id>.json`. Without
`--state`, every route is `503 no_state_folder`.

**Versions.** Every change makes a new version, going back to an old one included. Nothing is deleted:
a world is put `away`. A change names the version it was made on (`base`); when another came in
between it is `409 world_stale`. A world file that no longer matches its id, or a history that cannot
be read, is `500 world_broken`, and nothing repairs it. At most 500 worlds, 500 versions a world and
500 steps a version (`409 world_too_many`).

All under `/api/v1/worlds`. `robot` is four numbers of a robot's profile in metres,
`height,lethal,inflate,cell`: the Workshop does not know the robot, so who asks gives them, and the
answer then has `facts`, the check of what that robot can do there.

| Route | Answer |
| --- | --- |
| `GET /worlds[?robot=]` | `{worlds, problems}`, the last changed first, without versions and steps. A check not done within 2 s is `checking: true` in place of `facts`; it goes on, so asking again gets it. A world that cannot be read is a line in `problems` |
| `GET /worlds/{id}[?version=&robot=]` | the world with its `versions`, and the `description`, `size_m` and `scene` (the world file) of the version `shown` |
| `GET /worlds/{id}/plan.svg[?version=]` | the floor plan, from straight above; `{id}` may be `example:NAME` |
| `GET /worlds/things` | the things tested with a camera, by the builder's name for each: `{where, models, things: [{thing, name, picture, colours, asked, found, wide_m, tall_m}]}` |
| `GET /worlds/scenes/{scene id}` | the version that has this world file: `{world, version, newest, name, site, scene}` |
| `GET /worlds/examples`, `GET /worlds/examples/{id}` | the examples, each `{id, name, kind, line, turn}` in the order the page shows them (`line`: what is under its name; `turn`: degrees round it for its picture); one of them built, with nothing saved |
| `POST /worlds` | exactly one of `description`, `example` or `copy {world, version?}`, with `name?` (an example or a copy) and `said?`: 201, the new world |
| `POST /worlds/{id}/steps` | `{base, steps, said?}`: all the steps or none (`422 bad_step` says which and why): 201 |
| `POST /worlds/{id}/back` | `{base, to}`: a new version that is what version `to` was: 201 |
| `POST /worlds/{id}/name`, `POST /worlds/{id}/away` | `{name}`; `{away: true or false}`: 200, no new version |

**Asking in words.** A model answers with building steps; a program builds them and checks each one.
What was made is saved only when the request ends `done`: a new world, or the next version of the one
it was about.

| Route | Answer |
| --- | --- |
| `POST /worlds/asks` | `{text, world?, base?, robot?, detail?, style?}`: 202, the request, which goes on by itself. `text` is at most 4000 characters; `detail` is `plain`, `furnished` or `rich`, and with it a new world is designed before it is built; `style` is at most 500 characters |
| `GET /worlds/asks[?world=]` | the last 50, with the `model` (or `why_none`), its `tools`, `budget` and `detail` choices |
| `GET /worlds/asks/{id}` | everything said, built and refused so far; `over: true` once it has ended, `problem` when it could not be saved, `cost_usd` always `null` (the cost is not read yet) |
| `GET /worlds/asks/{id}/scene` | the world as the request has it now; `404 nothing_built` before the first step |
| `POST /worlds/asks/{id}/reply` | `{answer}` to a question it asked |
| `POST /worlds/asks/{id}/stop` | ends it; nothing is saved |

The model is named in a `planner.json` (`base_url`, `model`, `token_file`, `timeout_s`): `--designer`,
else `<state>/designer.json`. With neither, `POST /worlds/asks` is `503 no_model` and worlds start from
an example. Three requests run at once (`429 too_many`), one a world (`409 busy`). A question nobody
answers for an hour ends the request, and so does stopping the Workshop. The page is `/worlds`, one
world `/worlds/{id}`. The MCP server reads no worlds.

## Not covered

The lesson screens (the sensor page's "How it works" and the stacked Learn list: they wait for
UXS-003, RFC-0049 section 3.4, and the comparison's drawing), and every lesson input that needs a
unit (`calibration`, `stream`, `live`: step L-3; a lesson with one is refused `422` by
`/lessons/{id}`). No lesson route or physics check has been run against a real sensor. The
D435f's facts are read from the maker's datasheet and have not been compared with a unit.

The Detection section on a real camera: the oak driver's model, its pin and its pipeline have not
run on hardware (`libs/sensor/CONTRACT.md`, "Detections"), so what the section shows for it (the
name, the checksum, the classes read after the model loads) is the declaration the tests check
with the SDK stubbed. A detection threshold that reloads the pipeline on a real camera (the page
sets it; the driver restarts its streams). The numbers table and Hold on a real camera (the page
tests use the fake, whose fill is constant and whose spread follows its noise setting); a held
frame of a colour stream (only depth is held); a held comparison across a reload (it is gone with
the page, by design); two tabs with different regions (the Workshop's one connection to a reader
holds one region); a verdict's tolerances (the reader's table; chosen, not measured on a camera). A
real camera: the
realsense driver's projector settings and the oak driver's detection threshold are untested on
hardware, so no live page has been seen on a real device. The Mac. A reader on another machine
(loopback only). Two browsers controlling at once (one Workshop holds the controller; a second
client gets `held`). A page for a model the catalog lacks (no agent). The viewer under several
tabs sharing one region. Record and Replay on a real camera and at a real frame size (the page
tests use the fake's 64 x 48 frames, so the disk and the time a 848 x 480 stream costs are not
measured); a recording opened in Lichtblick (the files open with the `mcap` package, which is not
Lichtblick); a full disk (the minimum is tested with an injected free-space function); a recorded
session in the run store (V5b).

Several catalogs: the installation keys `catalog` and `catalogs` are `runfile.installation`'s since
2026-12-21 (integration step a); only the tests and one local start of the Workshop have used them:
the
real readers have not been run against the new file on the operator's machines. Publishing a page
(moving it from
the private catalog to the shared one) and taking one from another catalog with an `origin` (A2) are
not built; Promote has not been run against a real device's report or on a page of the shared catalog
in a real checkout (the tests use temporary catalogs and the fake's report), and a page with no driver
cannot be checked against the report's device; a robot in a catalog (A2, CAT-5) is not read; the
default folder is built from the
platform and environment by tests with the platform named, and was run only on this Linux machine
(not macOS or Windows).

The RPLIDAR C1 at the desk: no C1 has been run, so Discover's candidate path (USB ids found by
`detect()` on a real port) is tested only with the ports listing stubbed
(`libs/sensor/tests/test_rplidar_driver.py`), and the page tests drive the fake C1's named-port
path; the `match` pattern `RPLIDAR model 0x4?` has not met a real model byte; the C1's firmware
string and serial are the fake's made-up data; a scan's own statistics under Learning, a region on a
scan and a scan in Replay beside the live one are not built or not driven (the replay is the
viewer's, and the page test records and lists a scan but does not replay it); Promote has not been
run against a real C1's report.

The iPhone at the desk: no phone and no app exist (IP-3 is not built), so everything is the phone
simulator's synthetic data, at 64 x 48 colour and 32 x 24 depth; a real phone's sizes, rates and
frames are not seen. A phone whose address changed (a new unit is offered; the old record is not
updated), and two phones at once (one reader each; the page test runs one), are not driven. Promote
compares nothing for the phone (no `term` on its facts) and has not been run against a real phone's
report. A depth confidence panel is not built. The `match` pattern `iPhone16,1*` has not met what the
app sends (the app is not built); the model identifier of the 15 Pro is not in a document of this
repository (only the wire's examples and the simulator use it). The pose's four conditions are not
the Workshop's and are not checked here.

## The MCP server

**Built 2026-12-23, the operator's decision (RFC-0042's amendment of that date): read only, no
write tools.** `outpost-workshop mcp --url URL` (or `OUTPOST_WORKSHOP_URL`; **no default address**:
without either the command exits 2) serves MCP over stdio and is a client of a running
`outpost-workshop serve`, through `apps/workshop/src/outpost_workshop/mcp_server.py`, as the
Observatory's is. It depends on `mcp>=2.3.0`, imported only by this command.

- **The allow-list.** `Api.call` makes GET requests only, and only to `ALLOWED`: `/units`,
  `/units/{label}`, `/sensors`, `/sensors/{id}`, `/lessons`, `/lessons/{id}`, `/projects` and
  `/projects/{id}`. Anything else (a POST, a route that asks a reader such as `/units/{label}/live`,
  `/discover`, `/drivers`, `/presets`, `/kinds`, `/catalogs`, a picture, a lesson's compare, or a
  path with `..`) raises `Refused` before any request is made.
- **Tools.** `get_inventory` (`/units`; `q`, `kind`, `maker`, `where`, `status`, `live`, `sensor`,
  `sort`, `dir`, `limit`, `offset`), `get_unit(label)`, `list_sensors` (`/sensors`; `q`, `kind`,
  `status`, `catalog`, `maker`, `sort`, `dir`, `limit`, `offset`), `get_sensor(id)`, `list_lessons`,
  `get_lesson(id, sensor?)`, `list_projects` and `get_project(id)` (2026-12-27). Each answers the
  route's JSON as the pages read it (the Inventory, Sensors and sensor pages read the first four;
  the Learn page and "How it works" read the lessons, as the API's own pages do). An API error comes
  back as a tool error with its status and message; a Workshop that does not answer is
  `unreachable`.
- **Not tools:** a unit's live state and runs, discovery, drivers, kinds, catalogs and presets.
- **Tests:** `apps/workshop/tests/test_mcp.py`, in the process and over stdio, a spy upstream that
  sees only GETs on listed routes, and the refusals of a POST and of every unlisted path.

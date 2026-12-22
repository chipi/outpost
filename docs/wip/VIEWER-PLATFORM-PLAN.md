# The viewer platform: the refactor of what exists that ADR-0042 and the Workshop need

**Status:** Plan, 2026-12-16, not built. Written on `main` at `5bf0a66c`. Every `file:line` below was
read on that commit unless it says another. Nothing here changes behaviour until a step is built;
each step is a change of its own, with its tests written first (AGENTS.md, `repro-first`).

**Note, 2026-12-16: the new code is built, this plan's steps are not.** The Workshop MVP built the
reader as `libs/sensor` (`outpost_sensor`), the viewer component as `libs/web/viewer` and the app
as `apps/workshop`, on main at `03c4711a` ([the build plan](WORKSHOP-BUILD-PLAN.md), "Where each
step stands"); of the steps below only step 1 is (2026-12-17, its "As built" note). Where the
build differs from what the steps assume, a
dated "as built, differs" note says so. **The notes do not change the plan's decisions:** whether
the plan follows the build or the build follows the plan is decision C3 of
[the review's findings](WORKSHOP-REVIEW-FINDINGS.md), pending the operator.

This is the platform half of [ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) (Accepted
2026-12-16). The other half, the new code (the sensor reader, the viewer component, the Workshop
app), is `WORKSHOP-BUILD-PLAN.md` (a draft in the same folder, another session's). The steps here are
numbered as that plan cites them (its "Interlocks" section): step 1 is the run format, steps 3 and 4
the host service and the navigator's face, step 5 the Observatory, step 6 Mission Control.

Sources: [PRD-007](../prd/PRD-007-workshop.md) FR10 and FR11,
[RFC-0042](../rfc/RFC-0042-the-workshop.md) sections 3.3, 3.5 and 3.8,
[ADR-0022](../adr/ADR-0022-the-truth-rule.md), [ADR-0040](../adr/ADR-0040-the-core-path.md)
decisions 4, 7, 8, 10, 11 and amendments 2 to 5, [MACRO-PLAN](MACRO-PLAN.md),
[OPEN-ITEMS](OPEN-ITEMS.md) sections 2, 4a and 5, and
[WORKSHOP-FROM-THE-VIEWERS](WORKSHOP-FROM-THE-VIEWERS.md) ("ADR-0042 reviews").

## 1. The order, and what each step waits on

Two kinds of wait are kept apart. **Hard** is a thing the step cannot be built or tested without.
**Queue** is the operator's rule that one phase is active (MACRO-PLAN section 3): Gate C is not
closed (OPEN-ITEMS section 2: the operator's one goal per robot, by hand, is "not done yet"), B2 is
next, then D and E, and MACRO-PLAN puts "the Workshop and sensor calibration" after phase E (phase
F). `WORKSHOP-BUILD-PLAN.md` proposes pulling the viewer ahead of the Workshop's simulator benches;
that is the operator's decision about the Workshop, and it does not release these steps from the
queue. **Until the operator releases them, none of the code below starts.** The plan is written so
that each step can begin the day it is released.

Carry-out order: 1, 5a, 2, 3, 4, 5b, 6. Step 7 is not a stage: its rows are added by the step that
creates the unit they name.

| Step | What | Hard wait | Queue wait | Can move a robot's behaviour (rule 5) |
| --- | --- | --- | --- | --- |
| 1 | The viewer messages in the run format (`libs/runfile`) | nothing: the schemas are already locked | Gate C closed (the writer and reader on every run's path) | No. Old runs decode identically |
| 5a | `libs/web/viewer`, new files only, with its own page tests | step 1's fixtures; a protobuf decoder approved (or the JSON encoding chosen) | none technical; after Gate C if it touches an existing page | No |
| 2 | The runner's merge: a second follower in `TruthCopy`; the ADR-0022 amendment | step 1; **Gate C closed** (it validates `TruthCopy` as built) | B2 (same runner files renamed) | The record, not the robot: with no reader the official run must be unchanged |
| 3 | The host service starts the reader; adoption; addresses | B2 (same host files renamed); a stub reader program for tests | Gate C closed | Yes: an extra process on the robot's machine; compared on and off |
| 4 | The simulated reader's face is seam 7, host-side | step 3 | B2 | Yes: the navigator's camera path changes process |
| 5b | The Observatory draws and inspects through the component | 5a; step 1 | Gate C closed | No |
| 6 | Mission Control gives the reader's address and loads the viewer lazily | steps 3 and 5a; the fix on branch `mc-unreadable-robot` landed | B2 (`MC_*` and the page-test target renamed) | No |
| 7 | `scripts/check_boundaries.py` rows, a JS rule, `check_test_stacks.py` | none | rides with 1, 3, 5a | No |

### Who does what (agreed 2026-12-17, released by the operator)

The operator released the steps on 2026-12-17 and closed Gate C as it stands (the hand-driven goal
per robot is not a wait for this work), in both sessions. The robotics lab session and the Computer
vision session agreed the order and the split below.

**Order.** Steps 1, 2, 5a, 5b and 6 move no robot's behaviour; steps 3 and 4 do, and phase D's
two reference passes are phase E's "before", so 3 and 4 come after them:

1. Now, in parallel: step 1 (`libs/runfile`) and the rest of step 5a with C2's viewer side.
2. Step 2 (the runner's merge, a second follower, the ADR-0022 amendment's text for the operator).
3. Phase D's reference passes, on a quiet machine with the duck's simulator down.
4. Steps 3 and 4, each with its own before and after on the LEGO goal set and the duck's
   challenges. Step 4 waits for `libs/navcore`'s open fix (`fix/ev3-no-room`).
5. Step 5b after steps 1 and 5a; step 6 after steps 3 and 5a. Step 7's rows ride with each.

**Who.**

| Area | Session | Steps |
| --- | --- | --- |
| `libs/runfile`, `libs/runner`, the host service, the Observatory, Mission Control, the boundary rows | robotics lab | 1, 2, 3, 4, 5b (with the seek path C2 needs), 6, 7 |
| `libs/sensor` (the reader program, its command line, readiness and address file), `libs/web/viewer`, `apps/workshop` | Computer vision | 5a, C2's viewer side, the reader's side of step 3 and of step 4's face if it lives in `libs/sensor` |

**The first interface:** the reader's start contract, written in
[`libs/sensor/CONTRACT.md`](https://github.com/chipi/outpost/blob/main/libs/sensor/CONTRACT.md),
"Started by a host service", before step 3 is built. Each session runs the other's gates that its
change touches (the robotics lab runs `test-evaluation` on steps 1 and 2).

**Stale since this plan was written** (the robotics lab, 2026-12-17): section 2's name table (now
`outpost-runner referee`, `outpost-gate`, `outpost-connect`; the `sim-*` targets are
`test-core-path`); step 6's wait on `mc-unreadable-robot` (landed, `8d56d67f`); `runfile.scratch`
exists (`d178515d`), and `libs/runner`'s `privatehost.py` starts a private host service per arm,
which step 3's tests can reuse; the core path's stack takes its robot down on exit (`c870c892`);
the deploy mounts the Pollen sockets folder whether or not the robot is up (`8a70e6a4`); every web
path is relative (`1af8548b`). Section 12's questions stay the operator's.

## 2. Names before and after B2

B2 renames commands, targets and variables ([MACRO-PLAN](MACRO-PLAN.md), "Phase B2"). Its plan is
`docs/wip/B2-PLAN.md`, on `main`. B2 landed as `921c4c43`. This plan was written before it and
writes the name that existed then, then the B2 name from that plan in parentheses where a step
uses it. Whoever builds a step now uses the right column.

| Today | After B2 (landed, 921c4c43) |
| --- | --- |
| `lab-nav-server`, `lab-challenge` | `outpost-runner referee`, `outpost-runner challenge` |
| `lego-connect` | `outpost-connect --robot R` |
| `make test-simhost-nxt`, `test-lego-connector` | `make test-host`, `test-connect` |
| `make test-control-page`, `test-control` | `make test-mission-control-pages`, `test-mission-control` |
| `make sim-duck`, `sim-nxt`, `sim-ev3` | `make test-core-path ROBOT=...` (the scenario suite runs after the core path) |
| `make test-viewer` (an alias of `test-observatory`, `Makefile:634-637`) | retired (ADR-0041 decision 12) |
| `MC_*` variables | `MISSION_CONTROL_*` |
| unchanged | `test-libs`, `test-web`, `test-observatory`, `test-observatory-pages`, `test-run-compat`, `test-runner-sim`, `sim-core-goals`, `test-core-path`, `check-boundaries`, `docs-validate`, `ci-fast` |

The reader's own names, `outpost_sensor` and `outpost-sensor serve|view`, are ADR-0042 decision 3's.
The reader was built as `libs/sensor`, not `libs/sensorread`, the directory the brief for this plan
named; every `libs/sensorread` in this plan now reads `libs/sensor` (2026-12-16). ADR-0041 was not
checked for the folder.

## 3. Step 1: the viewer messages in the run format

Today (built):

- Five Foxglove schemas are known: `FOXGLOVE = ("PoseInFrame", "FrameTransform", "Grid",
  "PointCloud", "RawImage")` (`libs/runfile/src/runfile/schemas.py:9`). A schema is stored as a
  protobuf descriptor set (`schemas.py:80-103`) from `foxglove-schemas-protobuf`, locked at 0.4.0
  (`libs/runfile/pyproject.toml`, `uv.lock`). That package already holds `CameraCalibration`,
  `CompressedImage`, `CompressedVideo`, `ImageAnnotations` and `LaserScan` (read in
  `libs/runfile/.venv`, `site-packages/foxglove_schemas_protobuf/`): no dependency is needed for
  the five. The published JSON schemas are copied in `libs/runfile/src/runfile/schemas/` as the
  reference the tests check against (`schemas.py:1-3`); the five new ones need copies, from the
  same source (MIT, `LICENSE-foxglove-schemas.txt` is already there).
- The channel list is fixed: `wire.CHANNELS` (`wire.py:21-42`), `wire.PROTO` (`:49-50`, which
  topics are protobuf). The writer looks a topic up in it (`mcapio._channel`,
  `libs/runfile/src/runfile/mcapio.py:268-274`, a `KeyError` for any other). The reader's
  `Assembler.feed` ends in `raise ValueError(f"unknown topic ...")` (`wire.py:493`), which
  `Follower` records as an error string (`mcapio.py:436-439`), and `TruthCopy.pump` turns any error
  into a failed copy (`truthcopy.py:172-174`). So a part that carries `/d435/depth` would fail the
  official run today.
- One per-run channel already exists beside the table: the robot's `/<robot>/signals`, registered
  from the run record (`mcapio.py:117-120`, `wire.signal_set`). It is the precedent for a channel
  that is not in `CHANNELS`.
- `validate.check` refuses a record kind it does not know (`validate.py:217-226`). The Observatory's
  `Store` keeps every raw depth frame as a dict in memory (`libs/runfile/src/runfile/store.py:144-146`).
- The duck's depth is two things (the table below, ADR-0042 decision 8):
  `/depth/raw` is an 8 x 8 `foxglove.RawImage`, `16UC1`, frame `tof`, written with `/depth/status`
  (`mono8`) and `/miniview/depth_frame` as one record (`wire.py:255-262`, `:285-288`, read back at
  `:380-410`; `apps/observatory/CONTRACT.md:107-116`; statuses 5 and 9 are "valid"). `/depth` is a
  `foxglove.PointCloud` of the navigator's derived points, packed `<fffB`, frame `map`, written
  inside a tick (`wire.py:209`, `:284-285`).
- The final file is zstd-chunked with message indexes (`mcapio.py:291`, `compact`); the live file
  is not (`mcapio.py:112`). `compact` already remaps schema and channel ids between files
  (`mcapio.py:296-312`).

Change (decided by ADR-0042 decisions 8 and 9; the shapes below are proposed):

1. **The five schemas**, added to `FOXGLOVE`, with their JSON copies and a round-trip test per
   schema against the copy, as the existing five are tested.
2. **`/<sensor>/stats`, our own schema**: a `miniview.*` JSON schema in `schemas.MINIVIEW`
   (`schemas.py:44-66`), encoded as JSON like our other kinds. ADR-0042 decision 6 fixes the content
   (fill rate, drops and rate per stream, depth and its spread at a point or region, the region as
   a view parameter); the field names are the step's.
3. **The per-sensor channel rule.** A topic `/<sensor>/<stream>` with `<stream>` in a table in
   `runfile` (`depth` RawImage, `color` CompressedImage, `video` CompressedVideo, `infra1` and
   `infra2` RawImage, `calibration` CameraCalibration, `points` PointCloud, `detections`
   ImageAnnotations, `scan` LaserScan, `stats` ours) is a sensor channel. `<sensor>` is one path
   segment, an id from RFC-0043, and the roots the run format already owns (`belief`, `truth`,
   `depth`, `map`, `tf`, `miniview`) are reserved so a sensor can never shadow `/depth/raw`.
   The table lives in `runfile` because `runfile` imports nothing (`check_boundaries.py:79`) and
   both the reader that writes and the Observatory that reads must import it.

   **As built (2026-12-16; the build plan's V2 to V7):** the reader's channels are `/<name>/depth`
   (`foxglove.RawImage`, `16UC1`), `/<name>/color` (`foxglove.CompressedImage`, JPEG, encoded by the
   reader at Pillow's default quality), `/<name>/calibration` (`foxglove.CameraCalibration`,
   republished about every 0.5 s while a stream runs), `/<name>/detections`
   (`foxglove.ImageAnnotations`, the model's sha256 in the channel's metadata) and `/<name>/stats`
   (protobuf, `outpost.SensorStats`, as decision 4 says; `525f5b18`). The table above is what
   ADR-0042 decision 8 decided and the code does it. Item 2's `miniview.*` JSON was not built: the
   stats are the reader's protobuf, and step 1 holds `runfile.sensorstats` equal to it. Three merged
   departures (detections as our JSON `outpost.Detections` with a second `/annotations` channel,
   colour as `RawImage`, stats as JSON) were found on 2026-12-16 and changed to the decided shape.
   `/video`, `/infra1`, `/infra2`, `/points` and `/scan` are not built. The reserved roots of item
   3 are refused by `serve --name`. C3 is decided (the operator, 2026-12-17): the decisions, as
   built here.
4. **A record kind `sensor`**, passed through, not assembled: `{topic, schema, ns, data}` for the
   copy (`keep_raw=True`, which is how `TruthCopy` builds its `Follower`, `truthcopy.py:94`), and a
   small `{topic, ns, bytes}` entry for every other reader. `validate.CHECKS` gains it;
   `Store` must not append its payload (`store.py:144-146` would hold 848 x 480 x 2 bytes, about
   0.8 MB, for every frame, in the server's memory). The Observatory finds a frame by seeking
   in the finished file (step 5b), never through `Store`.
5. **Pass-through writes the bytes unchanged.** `wire._pb` overwrites the message's `timestamp`
   with the log time (`wire.py:55-56`); a sensor message must keep its own device clock in its own
   fields (ADR-0042 decision 9: "a sensor's own clock is a field, never the log time"), so sensor
   channels are written as given and register the schema the part carries, not
   `schemas.schema_for`.
6. **The old duck channels are read through a table in `runfile`, not rewritten** (ADR-0034
   decision 4: a recorded run is never rewritten):

   | Old channel | Read as | Read today at |
   | --- | --- | --- |
   | `/depth/raw` with `/depth/status` and `/miniview/depth_frame` | sensor `tof`, stream `depth`: 8 x 8, 16UC1 mm, statuses in the sidecar | `wire.py:380-410`, `store.py:144`, `query.py:39-47`, `server.py:741-748`, `web/shell/shell.js:392-402`, `exploredepth.js:20,69` |
   | `/depth` | the navigator's derived points in frame `map`, **not** a sensor cloud | `wire.py:209`, `web/three/build.js:404-416` |

   The second row corrects ADR-0042's table (section 8): `/depth` is not the sensor's points.
   The viewer must know the frame, or it draws the navigator's belief as if it were the device.
7. **The run record says what it merged** (the "recorded source", ADR-0042 decision 9): an optional
   `parts` list on the run record (additive, ADR-0034 decision 3), one entry per source program:
   program and version, host, device identity and link, calibration checksum, settings checksum,
   and the rate written. `schemas.MINIVIEW["run"]` has an open `source` object today
   (`schemas.py:47`); `parts` is a separate key so no old reader changes.

   **As built, differs (2026-12-16):** the recorder writes two MCAP metadata records, not a `parts`
   entry: `outpost.recording` (kind, sensor, streams, decimation, `reader.*`, `unit.*`, `link.*`,
   `calibration.sha256` and the calibration, the capabilities, the settings in force) and
   `outpost.recording.end` (reason, duration, frames, dropped frames), listed in
   `libs/sensor/CONTRACT.md`, "Recording and snapshots". `parts` is to be derived from them at
   integration; the settings are recorded as values, not as a checksum.
8. **Compression stays open**, as the ADR leaves it: raw first. The chunk compression of
   `compact` (`mcapio.py:291`) is already lossless; a lossless image format is the build plan's
   measurement, not decided here.

Touches:

`libs/runfile/src/runfile/{schemas.py, wire.py, mcapio.py, validate.py, store.py}`, five new JSON
copies in `schemas/`, a new `runfile` module for the channel table and the old-channel table,
`apps/observatory/CONTRACT.md` (the messages table, lines 69-116), `docs/adr/ADR-0007`'s channel
list is history and stays.

Gate:

- `make test-libs` with a new `runfile/tests/test_viewer_messages.py` added to `LIBS_TESTS`
  (`Makefile:95`): a round trip per schema; a part with a sensor channel copies; an unknown
  channel outside the rule still fails; the old channels still decode.
- `make test-observatory` (`test_mcapio.py`, `test_depth_frames.py`).
- `make test-run-compat`, with a fixture that carries the new channels (ADR-0042 decision 12: "the
  compatibility test gains the new channels"). Lichtblick's own checks stay behind
  `COMPAT_LICHTBLICK=1` (`test_run_compat.py` docstring).
- `make check-boundaries`, `make ci-fast`.
- Rule 5: not a navigator change. The proof that the writer is untouched is that every fixture
  run under `apps/observatory/tests/fixtures/realruns/` decodes to the same records before and
  after, and the duck's `make sim-duck` run (post-B2: `test-core-path ROBOT=duck ENV=pollen`)
  writes the same channels.

Risk:

Medium. `wire.py` and `mcapio.py` are on every run's path (the duck's writer, the NXT's recorder,
the runner's copy, the Observatory's reader). The change is additive, but the `Assembler` is a
state machine (`INSIDE`, `wire.py:287-288`): a new kind must not be taken for a part of a tick.

**As built, step 1 (2026-12-17, branch `viewer-step1`, `libs/runfile` and its tests only).**

- **Schemas.** `FOXGLOVE` holds the five (`CompressedImage`, `CompressedVideo`, `CameraCalibration`,
  `ImageAnnotations`, `LaserScan`), their published JSON schemas copied beside the others from
  foxglove-sdk's `schemas/jsonschema` (every property of each is a field of the 0.4.0 protobuf).
  No dependency: `RawImage` (decision 8's `/depth`, `16UC1`) was already there. `outpost.SensorStats`
  is `runfile.sensorstats`: a copy of `libs/sensor`'s table, and a test loads
  `outpost_sensor/statsproto.py` by path and holds the descriptor set (byte for byte), the `.proto`
  text, the table and the bytes `encode` makes equal to it. It is protobuf, not a `miniview.*` JSON
  schema, as the build made it (the "as built" note under item 3); item 2's JSON is not built.
- **The rule.** `runfile.sensors`: `STREAMS` (stream to schema), `RESERVED`, `channel(topic)`,
  `topic(sensor, stream)`. `wire.CHANNELS` is untouched, so a topic outside both still fails
  (`mcapio._channel` raises `KeyError`, `Assembler.feed` raises `unknown topic`).
- **The `sensor` kind** (item 4): written by `Recorder.add(t, "sensor", {topic, schema, data,
  metadata?})` as the bytes given, on a channel that registers the schema the part carries (item
  5); read as `{topic, ns, bytes}` and, with `keep_raw`, `{topic, schema, metadata, ns, bytes,
  data}` (`Follower` now keeps each sensor channel's schema and metadata). `validate.CHECKS` has
  it; `Store` keeps no payload. It is written at `started_at_ns + t` like every record: `ns` is the
  source file's log time, kept so the merge (step 2) can map it, and not used to place the record
  in a copy. A sensor message inside an open tick drops the tick, as any foreign topic does.
- **The old channels** (item 6): `runfile.sensors.OLD_CHANNELS`, `/depth/raw` as sensor `tof`,
  stream `depth`; its two sidecars; `/depth` as the navigator's, frame `map`. Nothing about how the
  duck's channels are written or read moved.
- **`parts`** (item 7): `new_run(..., parts=[...])` and a `validate` check; not in the
  `miniview.run` JSON schema, so a run without `parts` is written byte for byte as before. Deriving
  `parts` from the reader's `outpost.recording` metadata is the integration's.
- **Not built:** `miniview.run`'s schema does not list `parts`; Lichtblick was not run
  (`COMPAT_LICHTBLICK=1` needs Docker); no real reader's file was read, only messages built in the
  tests with the protobuf classes; compression stays open (item 8).
- **Gate, run:** `tests/test_viewer_messages.py` and `tests/test_old_runs_identical.py` (in
  `LIBS_TESTS`); `test_run_compat.py` gained a run with every sensor channel (Rerun's `mcap check`,
  `convert`, `rrd verify`, and the Observatory's `Store`). The old-runs test holds digests, taken on
  the code before the change, of the three duck runs and the NXT run in the Observatory's fixtures,
  explore9 imported, and a run written here with every record kind a run had: the file's schemas,
  channels and messages, the records read with and without `keep_raw`, and the built summary.

## 4. Step 5a: the viewer component

(This is the new code's step V3 in `WORKSHOP-BUILD-PLAN.md`; the platform's share is what follows.)

Today (built):

- `libs/web` holds the shared pieces: the design tokens, three.js vendored
  (`libs/web/vendor/`), the 3D stage (`libs/web/stage/{stage,camera,redraw,trail}.js`), the
  command palette's lazy opener (`libs/web/lazy.js:12`), the robot body. It has no project file;
  its tests are standard-library scripts (`make test-web`, `Makefile:111-114`).
- The depth drawing the Observatory has is in **three** places, not one, and ADR-0042's "apps/
  observatory/web/three/" names only the first:
  1. the navigator's derived depth points, as `THREE.Points` per kind and stretch of ticks
     (`apps/observatory/web/three/build.js:323-330, 356, 404-416, 759-770`), from `GET .../frames`;
  2. the raw depth frame as a 2D canvas, one `fillRect` per cell
     (`apps/observatory/web/shell/shell.js:511-519`), from `GET .../sensor?t=` as JSON arrays
     (`server.py:741-748`);
  3. the inspector's tables over the same frame (`shell.js:385-450`, `exploredepth.js`).
  For the duck's 8 x 8 frame the loop in (2) is 64 draws. At the D435f's 848 x 480 it would be
  407,040, twenty-one times the 19,200 `fillRect` calls that starved CI's compositor on
  2026-12-16 (OPEN-ITEMS section 4a, `459af395`: 8 to 15 frames a second, `test_nxt_page` timed
  out; after the fix the draw makes 5 calls and the test counts them).

Change:

- `libs/web/viewer/` (new files, additive) with `CONTRACT.md` (ADR-0042 decision 10): a page gives
  it an element, a source and whether controls are on. Sources: `live(wssUrl, token)` and
  `recorded(api, runKey, playhead)`.
- **The draw rules are part of the contract**, because the flake is the proof they are needed: an
  image is one texture upload (`ImageData` or a `DataTexture`), never a draw per pixel or per cell;
  a point cloud is one buffer updated in place, never a draw per point; a frame the page is too
  slow for is dropped (latest wins), never queued. A page test counts `fillRect` and
  `putImageData` calls per frame as `test_nxt_page` does.
- Start from fixtures of the new channels (step 1), not from the Observatory's drawing: the
  Observatory's code reads a JSON frame of 64 cells, the component reads protobuf bytes of 400 000
  pixels, and the two share nothing but the colour scale. This answers the interlock the build plan
  left open ("which comes first, and whether V3 starts from the Observatory's code"): the component
  is written first, on its own tests; step 5b then replaces the Observatory's drawing, which is not
  moved.
- Decoding is the open dependency (section 10): a vendored protobuf decoder, or the Foxglove
  protocol's JSON encoding. The ADR's Negative consequences name the first; the second costs about
  a third more bytes on the wire for image data (base64) and splits "Lichtblick shows what the
  record holds" in two encodings.

Gate:

A new target, outside `test-control-page` and outside `test-observatory-pages` at first (the
robotics lab session's rule, 2026-12-16; ADR-0042 decision 10), run in headless Chromium with the
Observatory's Playwright (`Makefile:209-214`). Name it `test-viewer-pages`; today's `test-viewer`
is a live alias (`Makefile:634-637`) until B2 retires it, so the new name must not be `test-viewer`.
It joins `ci` only after it has been green on CI for several pushes. `make test-web` gains a
stdlib test that `libs/web/viewer` imports nothing outside `libs/web` (step 7).

Risk:

Low for existing code (new files). Medium for the new page tests: they will run in the same
4-vCPU runners that flaked; the draw rules above are what keeps them off the compositor.

## 5. Step 2: the runner's merge, and the ADR-0022 amendment

Today (built):

- `TruthCopy` follows one source: one `Follower` (`libs/runfile/src/runfile/truthcopy.py:94`)
  on the payload's run, copies each record into the official `Recorder` (`:141-171`), and pairs a
  tick with the nearest truth sample by the tick's `raw.wall_ns` (`:177-198`, `MAX_GAP_NS` 0.1 s).
  `next_source` chains payloads one after another (`:113-125`): the next source's records are
  placed `last_t + 1.0` s after the last (`:124`).
- So the official run's time is **not** wall-clock after the first goal of a multi-goal run: each
  source's records are shifted by their own `offset`. A record's log time is `base_ns + t`
  (`wire.py:189`), and `t` is seconds since the run's own `started_at_ns`. ADR-0042 decision 9 says
  "merges the parts by wall-clock log time"; the merge has to map each part record's wall time
  through the window and offset of the source that contains it.
- The runner holds records ahead of the copy: `add_ahead` and `_flush_ahead`
  (`truthcopy.py:209-219`) exist because "a record written ahead of a tick still to be copied would
  make that tick go back, and the reader drops it". That is the mechanism a sensor record needs.
- The copy runs every 0.2 s (`COPY_S`, `libs/runner/src/outpost_runner/remote.py:32`), in a pump
  thread (`:345-355`). A payload's run is under `run_out/payload-data`, not the Observatory's data
  folder (`remote.py:285`). The referee has one `TruthCopy` per goal
  (`libs/runner/src/outpost_runner/navapi.py:108-109`, finished at `:216-218`); a batch course has
  one for the whole run (`remote.py:288-291`). The payload gets `--depth` (the host's `depth`
  socket) and `--camera` (`remote.py:301-304`).
- The navigator already records every `camera.detect` answer it used, as a `sighting` record
  (`libs/navcore/src/navcore/navigator.py:1738-1748`), which `TruthCopy` copies like any record.
  ADR-0042 decision 9 ("a goal run keeps every `camera.detect` answer the navigator used, at the
  rate it used it") is therefore built for the duck's simulated camera. What is new is only the
  frames, which the navigator never sees.

Change (the direction is ADR-0042 decision 9; the amendment is written when Gate C closes):

1. **A second follower, per part**: `TruthCopy.add_part(dir)` adds a `Follower` on the reader's
   part. Its `sensor` records are held in a time-ordered buffer and released by the same
   `_flush_ahead` rule when the payload's copy passes them.
2. **A window per source, a cut at the goal's boundaries.** Each payload source has a wall window
   from its run record's `started_at_ns` to the runner's `finish`/`truth_ended`. A part record is
   kept only if its wall time is inside a window, and is placed at that source's `offset`. Between
   windows (the one-second gap, a placement) nothing is copied. This is "cut at the runner's goal
   boundaries".
3. **The sensor's own clock stays a field** (step 1, item 5): the copy never rewrites a message's
   `timestamp`.
4. **Channel and schema ids are the official writer's.** The copy registers a part's schema once,
   from the part's own `Schema` record, and gives each topic the official channel id; a part's ids
   are never reused. `compact` already does this between two files (`mcapio.py:296-312`).
5. **No truth on a reader record.** `_pair` runs only for `kind == "tick"` (`truthcopy.py:168-169`);
   a `sensor` kind never reaches it. A part with a topic outside the sensor rule (a pose, a tick)
   is refused, so a reader cannot write a truth-looking channel into the official run.
6. **Decimation lives in the reader.** It is the only program that knows its frames. The part holds
   what the reader's recording policy kept (a few frames a second; the full stream only on request,
   with a duration cap, ADR-0042 decision 9); the runner copies the part and writes the rate into
   the run's `conditions` and `parts` entry. How a goal asks for the full stream is a contract
   change in Mission Control's goal and the navigator API, not decided here (section 12).
7. **With no part the copy is what it is today**, byte for byte. This is the test that matters
   most: the merge is behind "a part exists".
8. **The ADR-0022 amendment**, written after Gate C closes, replaces decision 3's text. The text
   to use is the brief's: "each source program writes its own part; the runner is the official
   run's one writer, merges by log time, and adds truth to the payload's ticks only". The "Amendment
   in preparation" block at the top of `ADR-0022-the-truth-rule.md` becomes "Amended", with its
   date. Also updated: `libs/runner/CONTRACT.md`, the "Built" line of ADR-0022, and
   `docs/architecture.md` where it says the runner copies the payload's run.

Touches:

`libs/runfile/src/runfile/truthcopy.py`, `libs/runner/src/outpost_runner/{remote.py, navapi.py}`
(where a part's directory is handed to the copy), `libs/runner/CONTRACT.md`, ADR-0022.

Gate:

- Tests written first, red: `libs/runfile/tests/test_truthcopy.py` (in `LIBS_TESTS`, `Makefile:95`)
  gains: two sources and a part merge in order; the cut; the offset across `next_source`; ids
  remapped; no truth on a sensor record; a part that names a truth channel is refused; **no part:
  identical output to today's**.
- `make test-runner-sim`, `make test-core-path` for the three robots, `make sim-core-goals`
  (post-B2: the same names).
- Rule 5, for the record and not the robot: the duck's challenges 1 and 4 on the five seeds Gate C
  used (CORE-PATH-PLAN, "Gate C: the runs (2026-12-15)"), and the LEGO goal set, with no reader:
  the `truth_copy` statistics (`ticks`, `paired`, `unpaired`, `after_truth`, `max_gap_ms`,
  `truthcopy.py:238-240`) and the record counts equal before and after.

Waits:

Hard: step 1, and **Gate C closed** (the robotics lab session: Gate C validates `TruthCopy` as
built; changing it first moves what the operator's by-hand goals are being judged on). Soft: B2,
which renames flags in the runner's files.

Risk:

High, and the highest of the plan: this is the official run's one writer for every goal run. A
misordered record is dropped by the reader (`truthcopy.py:211`), silently losing a tick. The
mitigation is item 7 and the red-first tests.

**As built, step 2 (2026-12-17, branch `viewer-step2`).** What differs from the list above:

- **The part is the reader's file, not a run folder.** `TruthCopy.add_part(recording)` takes the
  MCAP file `libs/sensor` writes (`mcapio.PartFollower`: the live reader on one file, so it follows
  a recording being written and reads a finished one). Item 1's "`add_part(dir)`" and a part "in the
  run format" do not exist: the reader's file has no run record.
- **The windows** are as item 2: `started_at_ns` to the source's last record, placement
  `started_at_ns + t` plus the source's offset (item 2's "its offset"). One addition: a calibration
  logged before a window is carried to its start, because the viewer needs it and it is a state.
- **The lag.** Not in the plan, needed: a reader's file reaches the disk in chunks, so a live copy
  would find every frame already behind the tick it follows. With a part the payload's records are
  copied `part_lag_s` (1 s) behind the wall clock; a record that still comes late is counted
  (`parts.late`) and not written. 1 s is chosen, not measured; it needs the reader's recorder to
  flush by time (libs/sensor's to say; its recorder uses the SDK's chunk size).
- **`parts`** is built from the recording's `outpost.recording` metadata when the run record is
  written (item 7's "as built" note), so a recording must have begun before the payload's run
  record; the rate is in the `parts` entry and not in the run's `conditions` (the run has no
  `conditions`; a goal's are the goal's).
- **Not built:** nothing hands `add_part` a recording (`navapi.py` and `remote.py` are as they were:
  step 3 has the reader's address, and its recording's path with it); the full-stream request
  (item 6, section 12); the `late` and `outside` counts are not shown by any page.
- **Gate, run:** `libs/runfile/tests/test_part_merge.py` (in `LIBS_TESTS`) holds the digests of
  today's copy, taken on the code before the change, for one goal, an evaluation, two payloads and
  a live copy, and the merge's own cases; `libs/runner/tests/test_part_fake_reader.py` (in
  `test-runner-sim`) merges a recording made by `libs/sensor`'s fake device run as a program.

## 6. Step 3: the host service starts the reader

Today (built):

- The service keeps a `Slot` per robot (`libs/simhost/src/outpost_host/service.py:97-108`);
  `Running.addresses` holds `gate`, `truth` and `sockets` (`:87-93`), and `environments()` gives a
  row only those keys (`:243`).
- The `mujoco` kind starts `lego-connect` after the gate (`libs/simhost/src/outpost_host/mujoco.py:
  219-272`, `reset` at `:312-344`), writes `lego-connect.pid` (`:261`) and stops it first
  (`stop`, `:154-161`). The program is stopped by `terminate(pid_file, name)`
  (`simulator.py:125-147`): SIGTERM, a wait, SIGKILL, only if the command line still names the
  program. The exit test is `_gone` (`simulator.py:110-122`), fixed 2026-12-15: every thread must
  have exited, because a stop that returned with a thread alive left a port held
  (OPEN-ITEMS section 4a).
- The referee is started the same way, by `start_daemon` (`drivers.py:51-58`: its own session, a
  log, a pid file, the lock claim not passed on), with its program found by path
  (`drivers.py:395`) and its secret by environment, never by argument (`:403`).
- Adoption (ADR-0040 amendment 4): `host.json` (`drivers.py:67-76`, mode 0600, the simulator
  host's description and the truth token) and `up.json` (`service.py:54, 389-399`: environment,
  referee, scene, profile version, no secret). `Service.adopt` (`service.py:501-543`) finds an
  entry by those files, asks the driver for `restore(job)` and `programs(job, running)` (a list of
  pid file and program name, `drivers.py:204-207`), and adopts it only if every program is still
  alive (`_alive`, `:491-499`); otherwise it stops what is left.
- The machine's simulator lock is taken by `up`, `place` and `down` through `_sim_lock`
  (`service.py:424-429`) unless the driver says `starts_simulator = False`
  (`drivers.py:429`).
- **The `real` driver starts nothing**: `Real.up` returns `Running({"gate": gate})`, `down` is
  `pass` (`drivers.py:424-446`). It has **no `restore` and no `programs`**, and `adopt` skips a
  driver with no `restore` (`service.py:514`).
- Ports are free ports (`drivers.py:37, 165`). The service's own default, `127.0.0.1:8050`
  (`service.py:49`, `cli.py:41`), is the service's address and nothing else's; on 2026-12-15 three
  tests fell back to it and reached the operator's service (OPEN-ITEMS section 4a: `84cb4feb`,
  `6a42925e`).
- An entry's `host` is the URL of the host service on the machine the entry runs on
  (`libs/runfile/src/runfile/installation.py:97`, validated at `:249-250`).

Change:

1. **The reader is a program the service starts**, with `start_daemon`, program
   `outpost-sensor`, pid file `outpost-sensor.pid`, found by path like the referee. Its command
   line names `outpost-sensor`, so `terminate` and `_alive` match it.
2. **Its addresses join the row**: `Running.addresses["sensors"]`, per sensor `{socket, stream}`
   (the seam 7 socket in the entry's state folder, and a `host:port` for the Foxglove protocol,
   both free ports), and `environments()` passes `sensors` through (`service.py:243`).
3. **Adoption**: `programs()` lists the reader's pid file for any driver that started one;
   `restore()` rebuilds its addresses from the records (`up.json` gains a `sensors` field; it
   holds no secret). For `Real`, which has neither today, `restore` and `programs` are new:
   without them a restarted service neither adopts nor stops a real robot's reader, which leaves
   the USB device held, the exact case ADR-0042 decision 3 says adoption prevents.
4. **No simulator lock for a real robot's reader.** `Real` keeps `starts_simulator = False`, so the
   reader started by its `up` is outside the lock (`service.py:425-429`); a simulated entry's reader
   starts inside the `up` that already holds it. `Real.down` stops the reader.
5. **A reader that fails does not fail the robot.** Any exception in `driver.up` fails the whole
   `up` today (`service.py:454-462`). The reader's start is a step after the robot's, and its
   failure becomes `sensors.<name> = {state: "failed", reason}` in the row (ADR-0042 decision 5:
   "never stops Mission Control"; "the robot listed with the reason"). The ADR does not say this
   in terms of the service; it is this plan's reading.
6. **No default port.** `outpost-sensor serve` requires `--bind` and refuses to start without it
   (the B2 plan's rule for gates, section 1 item 9). Beyond loopback it refuses without its token,
   in an `OUTPOST_*` variable that `NOT_INHERITED` also lists (`remote.py:149`), as the gate and
   referee refuse without `OUTPOST_HOST_TOKEN` (ADR-0040 amendment 4). Its tests take free ports and
   run once in a private network namespace with a logging decoy on `127.0.0.1:8050`, as the NXT core
   path did on 2026-12-15 (OPEN-ITEMS section 4a).

   **As built, differs (2026-12-16):** `outpost-sensor serve` requires `--ws-port` and
   `--control-port` (`0` is a free one), binds `127.0.0.1` only and refuses any other host; it has
   no `--bind` and no token, and `NOT_INHERITED` is unchanged. Its reader kinds are `depth_image`,
   `image` and `detections`; `touch` has a vocabulary and is not a reader kind, and neither is a
   kind in `runfile`. The Workshop's `--units` and `--state` are flags and its readers are named in
   a file (`--installation`, built 2026-12-16; `--reader` is gone); at integration they become
   installation entries (`units`, the existing `state`, and an entry per reader: items 2 and 9).
   Decision C3.
7. **One reader per entry, on the entry's `host`.** A robot with a camera on one machine and its
   simulator or connector on another cannot be described by one `host`; this plan does not widen
   that.
8. **Settings on a robot are the profile's** (AGENTS.md rule 1; ADR-0042 decision 7). The first
   robot reader therefore waits on RFC-0043's `driver` settings reaching the profile, or starts
   with the maker's defaults and no setting at all; a constant in the host or the reader would be a
   rule 1 bug.
9. **The installation's keys `units` and `recordings`** (RFC-0043 section 3.3, RFC-0042 section
   3.5). Both are built today as flags (`outpost-workshop serve --units`, `outpost-sensor serve
   --recordings`, defaulting to `<state>/recordings`). No step of this plan added installation keys
   before 2026-12-16; this one is the first to touch `libs/runfile/src/runfile/installation.py`
   (the reader's entry, item 2), so they ride with it, added to `KEYS` additively. `units` is the
   units file's path and replaces `--units`; `recordings` is the one per-machine folder every
   program that writes sensor streams uses, and the reader's flag stays as an override. The
   placement in this step was confirmed by the operator, 2026-12-16.

Touches:

`libs/simhost/src/outpost_host/{service.py, drivers.py, mujoco.py, simulator.py}` (the last only to
reuse `terminate`), `libs/simhost/README.md`, `libs/simhost/tests/` (`test_service`, `test_simhost`),
the installation reference and `KEYS` (`libs/runfile/src/runfile/installation.py`, item 9),
ADR-0040 gets an
amendment 6 (the `real` driver starts one program; the row gains `sensors`).

Gate:

- `make test-simhost-nxt` (post-B2: `test-host`) and `make test-libs`: a stub reader (standard
  library, no device) that is started, adopted after a SIGKILL of the service with real processes
  (as W5's `47bdc1db`), stopped with no thread left, refused without `--bind`; a failing reader
  leaves the robot up with the reason; a `Real` entry with a reader is adopted and stopped.
- `make test-core-path ROBOT=...` for the three robots with no reader configured: `/environments`
  unchanged.
- By hand, the operator's: the D435f on the X3 under the service, and then a restart of the service
  (hardware is the operator's, AGENTS.md rule 6; nothing is moved).
- Rule 5: yes. The reader is an extra process, with USB and CPU, on the robot's machine; on
  2026-12-15 depth and colour together through a hub dropped frames. The comparison is the same
  runs with the stub reader off and on (`sim-core-goals`, the duck's challenges on the Gate C
  seeds): outcomes and the real-time factor. `test_service` and two navigator tests already vary
  under load (OPEN-ITEMS section 4a, the 2026-12-15 pre-push runs), so the comparison is read
  against that spread.

Waits:

B2 (the same files are renamed: `drivers.py`, `service.py`, `mujoco.py`, `cli.py`; the pid file names
`lego-connect.pid` and `lab-nav-server.pid` and `REFEREE_PROGRAM` at `service.py:55` change);
Gate C closed; a stub program (no approval); RFC-0043's `driver` settings for item 8.

Risk:

Medium to high. Orphans and a held USB device are the failure the design exists to prevent; the
adoption code has had W5's hardening and the Fable review of phase C. The stop path is the one
that broke on 2026-12-15 (`_gone`), so it is tested with real processes, not mocks.

**As built, step 3 (2026-12-18, branch `viewer-step3`): TEMPORARY, the fake reader only.** The
operator decided on 2026-12-18 for option (b): no real camera is on a robot, so the host service
starts only libs/sensor's **fake** reader, behind a switch in the robot's `registration.json`
(`"reader": {"device": "fake", "temporary": true}`, optional `"start": ["depth", "color"]`;
`runfile.registry`, read as `READER`). **The switch is TEMPORARY.** It is a registration switch for
a stand-in, not a robot value (AGENTS.md rule 1), it is off when omitted, and no robot of the
repository sets it (a test says so). It is replaced by option (a): a robot gets a reader when its
profile's `sensors.<id>` names a sensor page with a `driver` (RFC-0043, once accepted and a real
camera goes on a robot); then the key is removed from `REG_KEYS`, `_flag` in
`libs/simhost/src/outpost_host/reader.py` reads the profile, and item 8 above is met.

What differs from the list above:

- **One new module, `outpost_host/reader.py`, not the drivers.** The service holds a `reader`
  beside its `referee` (`Service(..., reader=Reader())`, wired in `outpost-host serve`); `_do_up`
  starts it after the driver's `up` and before the referee, `_cleanup` stops it before the driver's
  `down`. It is a program (`libs/sensor/.venv/bin/outpost-sensor serve`, the contract's command),
  never an import; `check-boundaries` is unchanged. Items 3 (`restore` and `programs` for `Real`),
  4 (`Real`'s reader) and the `Real` rows of the gate are **not built**: a `real` entry starts no
  fake reader.
- **Item 5 is decided: a reader that fails to start fails the robot's `up`, as built (the
  operator, 2026-12-18; the reader's start contract, libs/sensor/CONTRACT.md, says the same).** The
  `up` fails at once, with its own stderr line (`exited 1: outpost-sensor: cannot start the reader:
  ...`), or at the 30 s bound with the end of its log; the robot's driver is taken down with it.
  Item 5 is closed.
- **The row.** `sensors: {<robot>: {<name>: {name, ws, control, recordings, recordings_dir,
  device: {maker, model, serial}, contract}}}` in `/environments`
  and in `/status`, present only while a reader runs (a robot with no switch has the answers it had,
  byte for byte; a test compares them). The reader's name is the robot's (one reader per robot, the
  flag's limit; the shape holds several); `device` and `contract` are its address file's. Keyed by
  name since 2026-12-18, agreed with the viewer's owner. `recordings_dir` is the
  folder its recordings go to (`<entry>/reader/recordings`, made by the reader at its first
  recording), for step 2's `add_part`; `ws` is what step 6's row calls `stream`, not a browser
  address (finding 6 stands).
- **Adoption** is by the pid file, the address file and a `hello`, and an entry whose reader is no
  longer that reader is stopped whole (the contract says the service starts the reader again;
  this does not). `up.json` gains `reader` only when one runs.
- **Gate, run:** `libs/simhost/tests/test_reader.py` (in `make test-host`) and the switch's cases
  in `libs/runfile/tests/test_registration.py` (in `LIBS_TESTS`). Rule 5, on the NXT on MuJoCo,
  with the switch off and on in a scratch registration (depth and colour started), `make
  sim-core-goals` (a refused free-box goal and a scene-mode goal to `reached`), alternating, five
  runs each, on a machine with load average 9 to 20 (the operator's three robots up beside it):
  all ten runs passed every check and reached; the goal run's `length_s` was 10.3 to 13.2 s off
  (mean 12.0) and 10.4 to 13.0 s on (mean 12.1), truth samples 207 to 266 off and 209 to 264 on, so
  the difference is inside each arm's spread. The reader used 2.2 to 3.0 CPU seconds in 18 to 20 s
  of the run (about 11 to 16 % of one core; the reader was printed for the last three "on" runs
  only); on `down` its process and address file were gone. Not
  measured: the real-time factor (the goal set does not print it), the duck.
- **Not built, step 3's remaining items:** the reader's recording handed to the runner
  (`add_part` has no caller: `remote.py` and `navapi.py` are as they were), a reader on `real`
  entries and `Real`'s `restore` and `programs`, a reader that fails without failing the robot,
  the installation's `units` and `recordings` keys (item 9), ADR-0040 amendment 6, and the
  duck's own comparison (Pollen was not run).

**As built, integration step d (2026-12-22, defaults chosen by the agent, open for the operator to
change; [ADR-0042's second amendment of that date](../adr/ADR-0042-one-sensor-viewer.md)).** What
differs from the list and the as-built text above:

- **The temporary `reader` switch and the fake reader it started are gone.** A `real` entry gets
  the reader when its robot's merged profile has a sensor that names a sensor page
  (`sensors.<id>.sensor`, `SENSOR_COMMON`) whose page has a `driver`; the device is the driver, the
  serial the unit's (`runfile.sensorreaders`: the catalogs, then the units file's `where {robot,
  port}`). A simulated entry never gets one. A registration that still says `reader` is refused,
  saying where it went. The simulated camera's face (step 4) reads the same lookup in the `sim`
  variant (`outpost_host.reader.names_a_driver`).
- **Item 5 is changed:** a reader that fails does not fail the robot. The robot is up and the row
  says `{state: "failed", reason}`; the failure is kept in `up.json` and adopted as it was. This
  replaces the operator's 2026-12-18 answer, which was about the fake stand-in; one branch in
  `outpost_host.reader.Reader.start` restores it.
- **Item 3 differs from the plan's reading of the code:** `Real` already had `restore` (it calls its
  own `up`) and `programs` (an empty list); what blocked a real robot's reader from being adopted
  was `Service.adopt`'s `programs` test, which a reader-only entry fails. The service now counts
  the reader (and the face) as the entry's programs; `Real` itself is unchanged.
- **One reader per robot is what is built.** A profile that names two sensors with a driver gets a
  failed row saying so; none is picked by guess. The plan's amendment number was 6; amendments 6
  and 7 of ADR-0040 exist, so the `real` driver's reader is its amendment 8.
- **The lease rule** is libs/sensor's (`serve --gate`, its `CONTRACT.md`); the Workshop's client
  name is `workshop`, defined once in `outpost_sensor.lease`. Nothing in the repository says it to a
  gate yet.
- **Rule 5, 2026-12-22:** `make test-core-path` passed (EXIT=0) for `nxt-shooterbot` and
  `ev3-base` on MuJoCo and `duck` on Pollen (Pollen's checkouts from `/work/pollen`, at the
  pins). The host service's `/environments` row of each, written by `corepath.Stack` to
  `$CORE_PATH_ROW_OUT` after bring-up, is identical to the row of the same tree before the
  change (ports and the scratch folder masked; the "before" runs used `ARGS="--only wall"` or
  `stop`, the "after" runs the full suites). No robot of the repository names a sensor page, so
  this shows the change moves nothing for them; it does not show a robot with a reader.
  Not done: the D435f on the X3 under the service, then a restart of the service, which is the
  operator's (AGENTS.md rule 6); the goal comparison with the stub reader on and off (no real
  robot has a reader).

**As built, integration step e (2026-12-22, defaults chosen by the agent, open for the operator to
change; [RFC-0043's second amendment of that date](../rfc/RFC-0043-sensor-profiles-and-units.md)).**
Two things from RFC-0043 section 3.4 and step 3, both additive and neither moving a robot:

- **The CI check of profiles against pages** (`scripts/check_profile_pages.py`, in `make lint`): a
  sensor that names a page holds each `settings.navigator` value equal to the page's or gives
  `page_why.<field>`; `page_why` and not `why`, because a block's `why` is the profile's own text
  for a block with `measured`. The repository passes with nothing to compare: no profile names a
  page, and the LEGO profiles are not edited (d7).
- **The provenance block in a run header** (`runfile.provenance`; the run format's contract has the
  shape): the referee writes it into a goal run's official record, the Workshop into a recording's
  header; no page named, no block; the run format stays 2. Nothing in the navigator changes or
  sees it.
- **Not built:** a page of the Observatory that shows it (a follow-up: the run view returns it and
  the viewer's run header could list the pages and units); the batch courses' runs; a real robot.

## 7. Step 4: the navigator's face

Today (built):

- Seam 7: `CAMERA_CONTRACT = 1` (`libs/runfile/src/runfile/navcontract.py:29`), `hello`,
  `camera.info` (`hfov_deg`, `range_m`, `period_s`) and `camera.detect`
  (`{wall_ns, detections}`), newline JSON-RPC on a Unix socket (`libs/runner/src/outpost_runner/
  camera.py:1-12, 42-53`). The client is `navcore.camera.CameraClient`
  (`libs/navcore/src/navcore/camera.py:14-26`); its docstring says "on a real duck it would be the
  camera's detector".
- The simulated camera is a thread of **the referee's process**: `CameraServer(host, camera).start()`
  when the host kind has a camera socket (`navapi.py:305-306`), or a batch course's `Remote(camera=)`
  (`remote.py:252, 304`). It reads the truth with `outpost_host.truth_reader(host)`
  (`camera.py:55-60`, reconnecting once when a reset restarts the body server) and its model's
  numbers are the profile's `sensors.camera` (`camera.py:35`): rule 1 holds.
- Only the duck's host has a camera socket (`kinds.py:41`, `("tof8x8", "camera")`); the `mujoco`
  kind's `socket_of` answers `robot` and `depth` only (`mujoco.py:164-166`). The LEGO robots have
  no camera face today.
- The referee counts the navigator's connections to the truth address and to its own port
  (`_count_route`, `navapi.py:146-152`; `routes` at `:150`, since `1db17a8d`); the navigator's
  environment drops `OUTPOST_INSTALLATION`, `OUTPOST_TRUTH_TOKEN`, `OUTPOST_HOST_TOKEN`
  (`NOT_INHERITED`, `remote.py:149`).
- The duck's body server takes no token (ADR-0040 amendment 3: Pollen's code); for the duck the
  rule is the connection count. The LEGO truth port answers only with `OUTPOST_TRUTH_TOKEN`, held by
  the referee, or by one caller per `up` (`POST /truth-token`, amendment 5).

Change:

1. **The simulated face is started by the host service as a program**, not as a thread of the
   referee: a new entry point of `outpost_runner` that reads the entry's `host_json` from the
   service (as the referee does, amendment 3) and serves seam 7 on the socket the service names in
   `addresses["sensors"]` (step 3). Its name is B2's to give (`outpost-runner` has no such
   subcommand in the B2 plan). It stays in the runner's package, because it imports `outpost_host`
   for the truth and `outpost_sensor` may not (step 7). The host service starts it by path, as it
   starts the referee, so it imports neither.
2. **The real face is `outpost_sensor`'s** `camera.detect`, from an on-device model named by its
   checksum (ADR-0042 decisions 4 and 13). One **contract test**, in `runfile`'s tests against
   `CAMERA_CONTRACT`, runs against both faces: `hello`'s contract, the keys of `camera.info`, the
   shape of `camera.detect`. This is the "no second path" check.

   **Not built (2026-12-16), and not a rename.** The reader answers no `CAMERA_CONTRACT`: it has no
   `hello` of seam 7, no `camera.info` and no `camera.detect`. What it holds is a `DetectionSet`:
   boxes in fractions of an image (`x`, `y`, `w`, `h`), a class, a confidence, a `distance_m` that
   may be `null`, the model's `sha256` and the device's `threshold`. `camera.detect` answers
   `{wall_ns, detections}`, a detection being `{kind, x, y, radius, z0, z1, range_m, confidence,
   source}` relative to the robot. The step therefore needs a **mapping**: from a box and its
   distance to a robot-relative position and radius (which needs the camera's field of view and
   mount, from the profile, AGENTS.md rule 1), from a class to a `kind`, from the device's clock
   to `wall_ns`, and a place for `model.sha256` (rule 7); and `camera.info`'s `hfov_deg`,
   `range_m` and `period_s` from the profile. `libs/sensor/CONTRACT.md` does not list the face as
   not built; the code pass adds it.
3. **The truth token**: where a face needs one (LEGO, none today) it takes it from its environment
   at launch, as the referee does (`drivers.py:403`). This makes the token's holders the referee and
   the face, which amendment 5's "one reader per `up`" does not say; amendment 6 (step 3's) says it.
4. **Counting.** `_count_route` gains the reader's stream port as a route in a simulator, expected 0:
   the navigator reaches a sensor only through its camera socket. `NOT_INHERITED` gains the reader's
   token variable.
5. **A place must not strand the face**: the face reconnects to the truth as `CameraServer._truth`
   does today; a test places the robot with the face running.

Touches:

`libs/runner/src/outpost_runner/{camera.py, navapi.py, remote.py}`, `libs/simhost/src/outpost_host/
drivers.py` (what starts it), `libs/navcore/src/navcore/camera.py` (docstring only), the runner's
`CONTRACT.md`, ADR-0040 amendment 6.

Gate:

`make test-runner-sim`, `make test-libs` (the contract test), `make test-core-path ROBOT=duck
ENV=pollen`, `make sim-duck` (post-B2: `test-core-path ROBOT=duck`). **Rule 5: yes.** The navigator's
camera path changes process; the comparison is the duck's challenges 1 and 4 on the five Gate C
seeds, before and after: outcomes, the `sighting` records per run, and `truth_connections max 0`.

Waits and risk:

Step 3; B2 (the flag and program names). Medium: the camera's `period_s` timing is what the
navigator's relocalisation reads; a slower hop changes when it looks.

**As built, step 4 (2026-12-19, branch `viewer-step4`): the face as the host service's program, behind
the reader's temporary switch. Built and unit-tested; the duck's before and after is PENDING.**

- **The switch is the one the operator decided (step 3's, `reader` in the registration, off for
  every robot of the repository); step 4 adds none.** A robot with no reader has no face of the
  service's: the referee (`NavRunner`) and `outpost-runner explore` serve the camera from a thread
  as they always did, byte for byte (the tests below pin the navigator's command line, the counted
  addresses and the service's rows and files). A robot with the switch on whose host has a camera
  socket and a truth (the duck's; the LEGO kinds have no camera socket, so no face) has it served by
  `outpost-runner face --robot R --host-service URL`, a new subcommand (`outpost_runner/face.py`)
  that builds the same `CameraServer` on the same socket from the same host description and profile
  numbers. Item 1 above is built as written, with this difference: the face reads its host from the
  service's row, as the referee does, and takes no `addresses["sensors"]` socket, the host's own
  camera socket being the face's.
- **Where.** `libs/simhost/src/outpost_host/face.py` (`Face`: start before the referee and after the
  reader, wait for seam 7's `hello`, stop, adopt; a face that fails fails the `up` with its line),
  `service.py` (`Slot.face`, the row's `face: {socket}`, `up.json`'s `face` only when one runs,
  adoption, cleanup, `Service(face=)`), `cli.py`; in the runner `face.py`, `main.py`,
  `hostsession.face_of` and `reader_routes`, `NavRunner(face=, reader_routes=)`, `explore_run.py`.
  Not started for a `real` entry, for an entry whose referee reads no truth
  (`referee: {truth: false}`: a camera made from the truth would give the navigator what a real robot
  could not), or for a host with no truth.
- **Counting (item 4).** With a reader the referee counts the navigator's connections to the
  reader's three addresses beside the truth's and its own port, into the same
  `truth_connections` (expected 0). With none the addresses are the ones counted before. **Not
  built:** `NOT_INHERITED` gains no token variable (the fake reader has none, and loopback needs
  none: item 4's last sentence waits for the real reader's token) and item 3 (a truth token for the
  face): no face needs one.
- **Not built, and what it needs from the Computer vision session.** Item 2, the real face: the
  mapping from `outpost_sensor`'s `DetectionSet` to `camera.detect` (a box and its distance to a
  robot-relative position and radius, from the camera's field of view and mount in the profile; a
  class to a `kind`; the device's clock to `wall_ns`; `model.sha256`; `camera.info` from the profile),
  and the one contract test over both faces, which needs the second face. Nothing in `libs/sensor`,
  `libs/web/viewer` or `apps/workshop` was changed or is needed for the simulated face. Item 5
  (a place must not strand the face) is tested: the service keeps the face across a `place`
  (`test_face.py`), and the program reads the truth again after the body server restarts on its
  port (`test_face_program.py`; the duck's `place` keeps the port). The face does not read a new
  host description after a place (the referee's thread did not either); a driver that changed the
  truth port on a place would strand it, the duck's does not.
- **Tests, written first.** `libs/simhost/tests/test_face.py` (`make test-host`),
  `libs/runner/tests/test_navapi_face.py` (`LIBS_TESTS`), `robots/duck/tests/test_face_program.py`
  (`make test-robot ROBOT=duck`). Red on the base `412768fc`: `test_face.py` stops at
  `ModuleNotFoundError: outpost_host.face`; `test_navapi_face.py`: 5 FAIL and an
  `AttributeError` (`NavRunner(face=)` and `hostsession.face_of` do not exist); the program test
  has no subcommand to run (`outpost-runner face` is not in the base's `COMMANDS`). Their
  no-reader cases pass on the base (the navigator's command line with no face, the counted addresses,
  the rows, files and `up.json` of every robot with no switch compared with a service that has no
  face) and keep passing: those are the equality, with no simulator.
- **The evidence that a robot with no reader is unchanged is the tests above, not a run.** No
  simulator ran for this step, and the reader switch is on for no robot of the repository.
- **The duck's evaluation, run 2026-12-20** (the operator's go; main `07e19616`'s evaluation, three
  arms, `duck-ch1` and `duck-ch4`, seeds 1 to 10): before `412768fc`
  (`20261220-172205-viewer-step-4-rfc0044-step7`) ch1 10 of 10, ch4 9 of 10; after with the switch
  off `a2ef9ee0` (`20261220-174052-viewer-step-4-viewer-step4`) 10 of 10 and 10 of 10; after with the
  switch on, `61510d47` on branch `step4-on` (`20261220-180424-viewer-step-4-step4-on-again`) 10 of
  10 and 10 of 10. Both after arms within band of the before arm; the one differing seed is ch4
  seed 1 (before: `stopped_by_guardrail`, the state stream silent 3.3 s). `payload_truth_connections`
  `max` 0 in all 60 runs. **Not shown by the run:** the face's and the reader's own logs (the
  private host's scratch was not kept, no `--keep`): that they ran rests on the service's contract
  (an `up` fails when either does not start and answer), and every `up` of the "on" arm succeeded;
  the `sighting` records were not found in `ticks.jsonl` and were not read; the "on" arm's first
  try failed every `up` for a checkout with no `libs/sensor` venv. Load peaks 6.2, 13.6 and 9.2.
- **Was PENDING, the evaluation (rule 5), not run:** the operator's duck simulator is theirs and
  the machine was loaded. It needs Pollen's simulator, the operator's duck down, the 1-minute load
  under 8, about an hour a pass, and `OUTPOST_POLLEN_DIR`. Three arms, each a clean checkout
  (`evaluation run` refuses a dirty tree), after `make sync-libs sync-gate sync-robots` and the
  ignored mesh folders copied in:

  ```sh
  # A, the before: the base this step was written on
  git worktree add /work/robotics-lab/step4-before 412768fc
  # B, the after with the switch off: this branch's head, the registration untouched
  git worktree add /work/robotics-lab/step4-off viewer-step4
  # C, the after with the switch on: B plus one commit that adds to robots/duck/registration.json
  #   "reader": {"device": "fake", "temporary": true}
  git worktree add -b step4-on /work/robotics-lab/step4-on viewer-step4   # then edit, commit
  # each arm, one after another (the machine's simulator lock makes them wait):
  for arm in step4-before step4-off step4-on; do
    OUTPOST_POLLEN_DIR=/work/pollen outpost-host lock -- outpost-runner evaluation run profile-check \
      --arm /work/robotics-lab/$arm --label "viewer step 4 $arm" --only duck-ch1,duck-ch4
  done
  outpost-runner evaluation compare A_ID B_ID     # off against the base: expected identical outcomes
  outpost-runner evaluation compare A_ID C_ID     # on against the base: the face as a program
  make test-core-path ROBOT=duck ENV=pollen       # from the "on" checkout: the five stages, the duck's suite
  ```

  Items: `duck-ch1` and `duck-ch4`, seeds 1 to 10 (band 2). Read: outcomes within the band; the
  `sighting` records per run (the navigator's own record of each `camera.detect` answer: their
  count and times, since the face's hop is a process longer and `period_s` is what the navigator's
  relocalisation reads); `truth_connections` `max` 0 on every run (`runner.json`); the face's
  `face.log` in the entry's folder has no error. "On" also starts the fake reader (one switch): a
  difference cannot be told from the reader's CPU, which step 3 measured on the NXT at 11 to 16 % of
  a core. Not measured and not claimed: the real-time factor with the face on.

**As built, item 2 (2026-12-19, branch `fix-adr0042`).** The real face and the contract check are
built; the check has run over the real face only.

- `runfile.cameracontract` (standard library only) holds `CAMERA_CONTRACT`, `INFO_KEYS`,
  `DETECTION_KEYS` and `check_face(call)`, which lists what a face's `hello`, `camera.info` and
  `camera.detect` get wrong (empty: it conforms); `navcontract.CAMERA_CONTRACT` is imported from it.
  `libs/sensor` keeps a byte-equal copy, held by `test_cameracontract_copy.py`.
- `outpost_sensor/face.py` is the real face, started by `outpost-sensor serve --camera-socket
  --camera-config`. Its values (field of view, range, period, mount, class to kind) are in a config
  file with every key required and no default; they are the profile's (rule 1), and no profile has
  them yet. `wall_ns` is the host's time when the reader received the set, and a set older than
  twice the period answers nothing (`libs/sensor/CONTRACT.md`, "The navigator's face").
- The tests use test values (`libs/sensor/tests/fixtures/face-config-test.json`), not a robot's. The
  end-to-end test runs `serve --device fake` with detections and `check_face` over its socket.
- **Not done:** the simulated face is not yet run through `check_face` (the robotics lab's, in their
  tests); no launcher passes a profile's values to a reader; nothing ran on a real camera.

## 8. Step 5b and step 6: the Observatory and Mission Control

### Step 5b: the Observatory draws and inspects through the component

**Built (2026-12-22), the first part: a run's sensor channels in the run page.** A **Sensors** button
in the view's header opens a pane over the stage that mounts the one sensor viewer
(`libs/web/viewer`) with the run source (`run('../../api/v1', key, playhead)`), reading the run
through `/streams` and `/stream` (`apps/observatory/web/shell/sensors.js`). The button shows only
when `/streams` lists a channel; a run without one fetches none of the viewer. A bench run (a
Workshop recording, RFC-0042's amendment A1) opens on the pane, because it has nothing else to
draw. The page's time is the clock: each change of it seeks the viewer (at most every 120 ms),
log time `started_at_ns + t` against the file's `start_ns`. With it: a bench run's span is its
sensor records' (`Store`, so it is not 0 s long), `/presence` of a run with no ticks answers 200
and empty (it was 409), and the Observatory serves a vendored `+esm` bundle as JavaScript.
Test: `tests/test_sensors_pages.py` (the stand fixture, finished and live; a robot run without
channels). **Not built:** items 2 to 5 below (the raw-frame view, the inspector's recorded source
line, deleting the replaced drawing); the sensor channels in the Layers tree; the viewer's own Play
and slider stay beside the page's transport (`mount` has no option to leave them out), and the
viewer's Play runs on its own clock.

**Today (built):** section 4 above, and `Store.raw` (`store.py:144-146`) feeding `/sensor?t=`
(`server.py:12, 741-748`; `query.sensor_at`, `query.py:39-47`). The page tests are
`OBSERVATORY_PAGE_TESTS` (`Makefile:163`), 38 files. Those that mention depth or the eye (a
`grep` on 2026-12-16) are `test_anomaly`, `test_body`, `test_body_truth`, `test_clearance`,
`test_decision_values`, `test_evaluated`, `test_event_lanes`, `test_explore`, `test_eye`,
`test_footprint_marker`, `test_found`, `test_label_declutter`, `test_look_3d`, `test_look_lanes`,
`test_look_signals`, `test_look_verbs`, `test_nxt`, `test_phone_top`, `test_problems`,
`test_replay`, `test_semantic`, plus `test_live_page.py` and `test_ui.py`; `test_eye_pages.py`
(411 lines) is the one about the depth view itself.

**Change:**

1. **A seek path, not `Store`.** `GET .../runs/{key}/streams` lists a run's sensor channels with
   schema, count and rate (from the file's channel and message indexes, `mcapio.py:291`), and
   `GET .../streams/{topic}?t=` returns the message at or before `t` as bytes. A finished run is
   read by index; a run still being written shows its latest frame (the live file has no index,
   `mcapio.py:112`). The recorded `stats` are served as recorded; nothing is recomputed in a page
   (ADR-0042 decision 6, ADR-0005).
2. **The raw-frame view first** (`shell.js:511-519`, the least coupled): the component replaces the
   canvas loop and the inspector's frame table. The old channels go through step 1's table, so the
   page never sees `/depth/raw`.
3. **The derived points stay where they are.** `build.js`'s points are the navigator's belief in
   frame `map`, per tick, with a pick that returns the tick (`userData.pick`, `build.js:416`) and
   draw order set against the stage (`depthTest = false`, `renderOrder`); they are not a sensor's
   cloud. Moving them into the component would carry the picking and the stage's draw order into
   a library with them. The component takes a sensor's own `points` stream; the Observatory keeps
   its derived-point layer. This narrows what the build plan says ("the Observatory's
   depth drawing moves into it"); it is a recommendation, for the operator to confirm.
4. **The recorded source line**: the inspector reads the run's `parts` (step 1, item 7) and shows
   program, device, link, calibration and rate, so a replayed frame says what produced it.
5. **A replaced drawing is deleted in the same step**, so there are never two (AGENTS.md: no
   second way).

**Gate:** all 38 of `make test-observatory-pages`, run with the component and without; the viewer's
own `test-viewer-pages` (step 5a); `make test-observatory`; `make test-run-compat`; `make ci-fast`.
**Rule 5: no** (no navigator is involved). **Waits:** 5a and step 1; Gate C closed, because the
operator's by-hand goals end in the Observatory's page (OPEN-ITEMS section 2).
**Risk:** the page tests read pixels back from the three canvas (`app.js:550-554`), so a material
or draw-order change in the points layer shows; the plan above leaves that layer alone.

### Step 6: Mission Control

**Today (built):**

- `Environments.listing` gives a row per environment
  (`apps/mission-control/src/mission_control/environments.py:165-187`: `environment, host, state,
  up, chosen, real, bring_up, reason?, progress?, elsewhere?, scene?, spawn?`), documented at
  `apps/mission-control/CONTRACT.md:43`; `addresses` returns the service's row as is (`:190-212`).
- Its `host` is the installation's service URL (`installation.py:97`), the address Mission Control
  itself calls. It is not an address a browser can use: the addresses in a service's row are what
  the service sees (loopback free ports, `drivers.py:165`).
- A robot Mission Control cannot read stops Mission Control: `robot_configs` raises `ConfigError`
  (`environments.py:257`), and on 2026-12-16 the container restarted nine times (OPEN-ITEMS section
  4a, "a crash loop it found"). The fix is **in progress, uncommitted**, in the worktree of branch
  `mc-unreadable-robot` (edits to `environments.py`, `robots.py`, `CONTRACT.md`, `Makefile`,
  `scripts/deploy.py`, `docs/wip/DEPLOY.md`, and a new `tests/test_unreadable_robot.py`); the
  branch has no commit past `ea319fe2`. This plan builds on it and does not touch those files
  before it lands.
- The page already loads its modules when they are needed: `import()` of the body, the layout, the
  readiness and the evidence modules (`mission_control/web/app.js:61, 741, 748, 844, 853, 873`), and
  `libs/web/lazy.js:12` for the palette, with a page test that counts requests at first paint
  (`lazy.js:3-4`).
- Mission Control's page is also reached through the Observatory at `/control/`
  (`server.py:35-37, 665-697`), forwarded as it is; `test_one_origin_page` checks "neither page
  logs an error or fails a request". The Observatory's own pages carry `connect-src 'self'`
  (`server.py:93-95`); the forwarded Mission Control page carries no policy of its own (no
  `Content-Security-Policy` in `apps/mission-control/src`).

**Change:**

1. **The row gains `sensors`**, per sensor `{name, state, reason?, stream?}`. `stream` is what the
   page connects to: **not derivable by the service** (a loopback port) when the browser is on
   another machine and the path is `wss://` through `tailscale serve`. It has to come from the
   installation (the operator names the public base of a reader), or the reader. ADR-0042 decision
   5 says Mission Control gives it "as it gives `host`"; `host` is configuration, so the same is
   needed here (section 12).
2. **A missing or unreachable reader leaves the robot listed with the reason**, the same listing
   path the `mc-unreadable-robot` fix gives an unreadable robot: the row says why, nothing raises.
3. **The viewer loads when its panel is opened**, with three.js, by `import()` as the modules above
   (ADR-0021 decision 3). A page test counts requests at first paint and asserts no viewer or
   three.js file is among them, and none to a reader's address.
4. **No frames through Mission Control**: the page connects to the reader directly (ADR-0042
   decision 5); the viewer never shares a path with STOP (ADR-0038 rule 1). The viewer is view
   only there; it sends no control call.
5. **The viewer's page tests are `test-viewer-pages`, not `test-control-page`**, whose 21 tests had
   the `fillRect`-per-cell flake fixed in `459af395`; one Mission Control page test with a stub
   reader joins `test-control-page` only after the viewer's own target has been green on CI.
   The stub reader is started by `tests/corepath.py` through the host service, as every stack is
   (step 7).

**Gate:** `make test-control` (post-B2 `test-mission-control`), `make test-control-page` (post-B2
`test-mission-control-pages`), `make test-viewer-pages`, `make check-boundaries`, the contract
(`apps/mission-control/CONTRACT.md`) updated in the same change. **Rule 5: no.**
**Waits:** step 3 (the row), step 5a (the component), the `mc-unreadable-robot` fix landed; B2
(`MC_*` and the page target are renamed). **Risk:** medium; `test-control-page` has a flake
history, and the deployed container reads the installation at start (OPEN-ITEMS section 4a).

**As built, step 6 (2026-12-18, branch `viewer-step6`).** It departs from the change list above
as follows (the requirements are the viewer's owner's):

- **The API is `GET /robots/{id}/readers`**, not a `sensors` key on the environment row:
  `{environment, readers: [{name, ws, device, contract}]}` from the host service's `/status`
  (step 3's shape), only while the chosen environment is up or placing. It gives no `control`,
  no `recordings` and no recordings folder (view only: the control seam is the Workshop's or a
  person's, and a goal run must not change a camera's settings). `ws` is the address as the
  service gives it, not a public base: item 1's `stream` question (section 12) stays open, so the
  card is for a page on loopback only and says "The camera's view is available on this machine
  only." elsewhere.
- **A Camera card on the robot page's Overview**, closed; opening it `import()`s
  `libs/web/viewer/viewer.js` and mounts `live(ws)` with no `controls` (view only). A contract
  other than 1 is said and nothing is drawn. No reader, no card, the page as it was. Change item 2
  (a failed reader leaves the robot listed with the reason) is not built here: a reader that
  fails fails the robot's `up` (item 5 of step 3), which the environment row already says.
- **Tests:** `tests/test_readers_api.py` (`make test-mission-control`) and
  `tests/test_camera_page.py` (`make test-mission-control-pages`, with a stand-in for the
  reader's WebSocket, no reader started). They are Mission Control's own page tests, not
  `test-viewer-pages`; no stub reader through `corepath.py` yet (step 7). The page's import map
  gained `"/npm/"`, and `/lib/.../+esm` is served as JavaScript.
- **Not built:** the viewer against a real reader's frames inside Mission Control (the test
  gives the socket no frames; the viewer's own page tests cover drawing), the remote entrance,
  a reader that appears or changes while the environment stays up (the card reads the readers
  when the environment comes up).

## 9. Step 7: boundaries and test hygiene

Each row is added by the step that creates the unit, so every step is checked from its first commit.

| Row | Where | Why |
| --- | --- | --- |
| `"outpost_sensor": "outpost_sensor"` in `MODULES`; `"outpost_sensor": {"runfile", "robotgate"}` in `ALLOWED` | `scripts/check_boundaries.py:52-102` | ADR-0042 decision 11; `robotgate` for `gate.who` (`libs/gate/src/robotgate/__init__.py:201`) |
| `outpost_sensor` in `FORBIDDEN_MODULES`: `runfile.installation`, `runfile.registry`, `runfile.scenefile`, `runfile.scenemap`, `runfile.truthcopy`, `runfile.catalog`, `runfile.index`, `runfile.store` | same file, `FORBIDDEN_MODULES` | the ADR says the allowed sets "keep the truth out of the reader", but `runfile` is a whole unit and holds the truth log and the scene; `navcore` gets the same list for the same reason |
| `navcore` `{runfile, worldmodel, robotgate}`, `outpost_host` `{runfile}`, `mission_control` `{robotgate, runfile, missions}`, `outpost_runner` `{runfile, robotgate, worldmodel, outpost_host}`: **unchanged** | `check_boundaries.py:86, 90-93` | none may import `outpost_sensor`: the host starts it by path, the runner reads a part through `runfile` only, the navigator meets a sensor only on seam 7 |
| `libs/web/viewer` imports nothing outside `libs/web` | a new stdlib test in `libs/web/tests/`, run by `make test-web` | `check_boundaries.py` reads Python imports only (it has text rules for the removed duck aliases, `:33`, `:164`, and nothing for JS); `libs/web` has no project file |
| `outpost_sensor` in `STACK_MODULES`, `outpost-sensor` in `PROGRAM` | `scripts/check_test_stacks.py:24, 30` | a Mission Control test starts a reader only through `corepath.py`, as it starts every other stack |

`scripts/test_check_boundaries.py` and `scripts/test_check_test_stacks.py` gain a case per row.

## 10. Dependencies that need the operator's approval

Nothing is installed by this plan. Locked today: `foxglove-schemas-protobuf` 0.4.0, `protobuf`,
`mcap` (in `libs/runfile`, the duck, the NXT, Mission Control and the Observatory venvs);
`numpy` only in the duck, NXT and MuJoCo venvs. Not locked in any `uv.lock` in the repo:
`foxglove-sdk`, `foxglove-websocket`, `pyrealsense2`, `depthai`, `opencv-python`, `websockets`,
Pillow (it is an optional extra of `runfile`, `maps`, approved for Mission Control's floor plan
only, `libs/runfile/pyproject.toml`). I did not query PyPI, so no version below is checked.

| Dependency | Lands in | Step | Why |
| --- | --- | --- | --- |
| A Foxglove WebSocket server for Python (the maker's `foxglove-sdk` or the older `foxglove-websocket`; the builder picks and names a version) | `libs/sensor`'s venv only | V2 (new code); step 3 starts it | the browser face (ADR-0042 decision 4) |
| A protobuf decoder for the page, vendored (for example `protobufjs`'s one-file build), **or** the protocol's JSON encoding, which needs none | `libs/web/vendor/` | 5a | decode the messages in the browser (decision 10: vendored, no build step) |
| `pyrealsense2` (Linux wheel) | `libs/sensor`'s venv | V2 | the D435f (decision 2) |
| `depthai` (3.13.0 seen on 2026-12-15, per the build plan) | `libs/sensor`'s venv | V2 | the OAK-D Lite |
| An image encoder, only if the D435f's colour is compressed on the host (ADR-0042 consequences): the SDK's own, Pillow, or OpenCV | `libs/sensor`'s venv | V2 | `/<sensor>/color` as `CompressedImage`. Pillow 13.0.0 (the version Mission Control locks), approved by the operator on 2026-12-16 (WORKSHOP-WAITING-ON-YOU.md, "Decided by you"), built |
| `numpy`, if the reader computes stats and points itself (fill rate and spread over 848 x 480 at 30 Hz is not practical in pure Python) | `libs/sensor`'s venv | V2 | decision 6; not checked whether `depthai` or `pyrealsense2` already require it |

The platform steps themselves need no new dependency: step 1 uses what `runfile` locks, steps 2 to 4
and 6 are standard library, and the Observatory's Playwright runs the new page tests.

## 11. Where ADR-0042 and the code disagree

Found while reading the code for this plan. Each is a correction to make in the ADR (or a decision
for the operator), not something this plan papers over.

1. **Decision 8's table.** `/depth` is the navigator's derived points in frame `map`, written
   inside a tick (`wire.py:209, 284-285`), not "the duck's points" as a device would give them.
   `/depth/raw` is a record of three messages, not one channel (`wire.py:287-288`).
2. **Context, and decision 5's recorded source.** The Observatory's raw depth frame is a 2D canvas
   fed by JSON arrays (`shell.js:511-519`, `server.py:741-748`), held whole in the server's memory
   (`store.py:144-146`); `web/three/` draws only the derived points. A 24 MB/s stream cannot take
   that path. Decision 5's "recorded: through the Observatory's API" needs the seek path of step 5b.
3. **Decision 4, "host-side, under the truth token".** The simulated camera runs in the referee's
   process (`navapi.py:305-306`), reads the duck's body server, which takes no token (ADR-0040
   amendment 3), and the LEGO kinds have no camera socket (`mujoco.py:164-166`). The token applies
   to nothing that exists; it would apply to a LEGO face, which makes a second holder of the token
   against amendment 5's "one reader per `up`".
4. **Decisions 4 and 11 together.** The simulated face reads the truth, so it cannot be
   `outpost_sensor` (which may not import `outpost_host`); it stays `outpost_runner`'s, started by
   the host service as a program. The ADR reads as if one reader program has both faces.
5. **Decision 3, adoption.** `Real` has no `restore` or `programs`, and `Service.adopt` skips such a
   driver (`service.py:514`): as built, a restarted service would orphan a real robot's reader.
   ADR-0040 amendment 3 also says the `real` driver starts nothing; decision 3 changes that and
   needs an amendment 6.
6. **Decision 5, "as it gives `host`".** `host` is configuration (`installation.py:97`); a service's
   addresses are loopback ports (`drivers.py:165`). A browser address cannot be derived from them.
7. **Decision 9, "merges by wall-clock log time".** The official run's time is not wall-clock after
   the first goal of a multi-goal run (`truthcopy.py:124`); the merge maps wall time through each
   source's window and offset.
8. **Decision 9, "keeps every `camera.detect` answer".** Built already, as the navigator's
   `sighting` record (`navigator.py:1738-1748`); the ADR does not mention it.
9. **Decision 11, "keeps the truth out of the reader".** The allowed set `{runfile, robotgate}` does
   not: `runfile` holds `truthcopy` and `scenefile`. A `FORBIDDEN_MODULES` entry (step 7) does.
   Decision 11's first clause, about `libs/web/viewer`, has no checker (`check_boundaries.py` reads
   Python only).
10. **Decision 10, the test name.** `make test-viewer` exists as an alias of `test-observatory`
    (`Makefile:634-637`) until B2 retires it.

## 12. Open points for the operator

- **Release.** Whether the viewer is pulled ahead of phases B2, D and E (section 1), or waits.
- **Where the browser's address comes from** (finding 6) and the TLS path (ADR-0042: open): the
  operator's installation names a public `wss://` base per reader, or the reader carries TLS.
- **The component and the Observatory's derived points** (step 5b, item 3): keep the layer, or move
  it.
- **How a goal asks for the full stream** (step 2, item 6): a goal option in Mission Control's API
  and the navigator contract, or only a desk and Workshop feature at first.
- **RFC-0043's `driver` settings** before a robot reader (step 3, item 8).
- **ADR-0040 amendment 6** (the `real` driver's first program, `sensors` in the row, the token's two
  holders) and the **ADR-0022 amendment** (step 2), both after Gate C.

## Not covered

- Nothing was run. Every claim is from reading the code at `5bf0a66c`; no gate, test or command
  listed under "Gate" was executed, and no timing, rate or size was measured (the 0.8 MB and
  407,040 figures are arithmetic on 848 x 480 x 16 bit).
- The new code (the reader's drivers, the viewer's controls, the Workshop app, benches): the
  build plan's.
- The duck's own migration to per-sensor channels ("the duck's channels move when it gets a
  reader", ADR-0042 decision 8): later, with its own before and after.
- Compression of depth, the TLS path, and the Mac reader: open in the ADR.
- Estimates of effort: not made.
- The `Real` driver on a real robot, any real-robot run and any calibration: the operator's
  (AGENTS.md rule 6).
- ADR-0041's folder for the reader (`libs/sensor`) and PyPI's current versions: not checked.

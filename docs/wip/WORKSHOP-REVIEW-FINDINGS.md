# The Workshop MVP review: every finding and where it stands

Three reviews of main at `8e2f2051` (2026-12-16): R1 design against the code and the rules,
R2 the code, its security and its tests, R3 the product and the integration. Every finding of
the three is listed here, notes included. A finding is closed only with evidence (a commit and
the test that proves it), or by the operator's "won't fix", recorded with the date.

Groups, in the operator's order (2026-12-16): A and B, then C4, then D and E; C1 to C3 are
discussed after that. Status: `open`, `in A/B pass`, `fixed <commit>`, `won't fix (operator,
date)`, `decided (operator, date)`.

## A. Before the first OAK run

- A1 (R2-1, R3-1): the pump thread dies silently and the page looks live. `fixed c82f386f`
- A2 (R2-2): `record.stop` can block forever and keep the controller held. `fixed cc83945e`
- A3 (R3-2): `outpost-sensor check` prints what the device says, to settle the CHECK lines.
  `fixed 9f50d546`
- A4 (R3-3, R3-11, R2-14): stale with no way out: "Re-record from the device"; the stale line
  in its own row with what to do; `atomic_write` keeps the file's mode and a symlink's target.
  `fixed eac7502c`
- A5 (R3-4): the OAK declares one setting; capabilities promise more. `fixed 23800780`
- A6 (R2-10, R1-14): OAK first frames: depth size, intrinsics socket, detections' false drops,
  blocking queues; the colour size tied to the model. `fixed 23800780, ab5683be`
- A7 (R2-9): RealSense laser power off its step stops the reader. `fixed 42965364`
- A8 (R1-13, R3-16): a driver declares only what it reads; a model's fixed facts are its page's.
  `fixed 23800780`

## B. Code defects

- B1 (R2-3): the reader leaks its Foxglove face when init fails. `fixed 15df1a1b`
- B2 (R2-4, R2-5): `view`'s proxy: a notification hangs; a zero-byte piece loops; a Range-less
  GET is held whole in memory (the Workshop's route too). `fixed e9b796ea, 5f0a5047`
- B3 (R2-6): the Workshop's refusals leave a keep-alive connection out of step. `fixed fea4bec3`
- B4 (R2-7): tests poll without a deadline. `fixed 873d1c14`
- B5 (R2-8, R1-2 part, R3-23 part): the page tests are in no CI gate; fixed sleeps in them.
  `fixed 03c4711a`
- B6 (R3-6): `--name` takes names the Workshop refuses and the integration reserves.
  `fixed 269e1fe9`
- B7 (R2-18): on shutdown a controller's settings may not be reverted. `fixed eed1508d`
- B8 (R2-13 part): `allow_reuse_address` set on the shared class. `fixed 873d1c14`
- B9 (R2-11): every threshold change rebuilds the OAK pipeline and reloads the model; a recording
  sees the streams restart. `fixed 470a7522`: the threshold
  applied on the host over a device floor of 0.05; stereo confidence and median through the node's
  config input; preset, extended disparity and subpixel still rebuild (`libs/sensor/CONTRACT.md`).
- B10 (R2-12): after a partial stop, a device whose counter continues shows one false gap.
  `fixed fe1c9947`
- B11 (R2-13 part): `parse_range`, `require_loopback`, `require_port` copied in three places
  (by design: the Workshop imports nothing). `fixed 8913eec1`: each copy names the others; a
  test runs them over the same inputs.
- B12 (R2-15): a `-32603` error returns `repr(exc)`; `/lib/vendor/npm` serves README and LICENSE
  files; a sensor page's `url` is checked only as text; `record.read` follows symlinks inside
  the recordings folder. `fixed f118b999 dcb3c157 d9829deb a279e2ac`
- B13 (R2-16): `foxglove.js` hand-builds the Foxglove WebSocket client where
  `@foxglove/ws-protocol` exists; the tests hand-build WebSocket framing and a varint decoder.
  `fixed 8b9b992c` (operator's go, 2026-12-16): `@foxglove/ws-protocol` 0.8.0 vendored.
- B14 (R2-17): the OAK-1 fixture's hash is checked only on the X3 (the file is in
  `/home/marko/cameras`). `fixed faec3671` (operator's go, 2026-12-16): a committed fixture.

## C. Decisions for the operator

- C1 (R1-6): a recording's bytes go base64 over the control seam and through the Workshop.
  `decided (operator, 2026-12-17)`: as ADR-0042 decision 5 says, no app forwards a stream; the
  reader serves its own recordings and the page reads them from it (`6bc646d1`).
- C2 (R1-7, R3-21): the viewer reads uncompressed files only; the run store is zstd. `open`
  (operator, 2026-12-17): until integration, VIEWER-PLATFORM-PLAN step 5b, whose plan is the
  Observatory's seek API.
- C3 (R1-4, R3-22): the channel table changed in V7 (`detections`, `annotations`, raw colour;
  `outpost.SensorStats` against the plan's `miniview.*`; the recording's metadata records).
  `decided (operator, 2026-12-17)`: as ADR-0042 decisions 4 and 8 say: `/color` is
  `CompressedImage`, `/detections` is `ImageAnnotations`, the stats are protobuf (`70b580db`,
  `bb1d9c76`, `525f5b18`).
- C4 (R3-20): every path relative. `decided (operator, 2026-12-16)`: every path relative;
  the robotics lab session does the other apps and `libs/web` outside the viewer
  Built: `c43266cd`, `840ec441`; `scripts/check_web_paths.py` covers both folders.
- C5 (R1-12): `mcap`, `@mcap/core`, `@foxglove/crc`, `heap-js`, `numpy` taken without a veto
  line. `decided (operator, 2026-12-16)`: approved
- C6 (R1-15): the page decides better or worse with tolerances of its own.
  `decided (operator, 2026-12-17)`: kept for now, marked chosen, not measured, set from a
  still-scene recording on the first real camera run (`7ee14a10`). **Seen 2026-12-17:** the
  spread's 0.1 mm tolerance sits inside the fake's 2 mm noise wobble, so the page can say "worse"
  on noise alone with no setting changed (a page test read it so on CI, `0ace4928`). Until the
  measurement, a verdict is a guess; another way, not decided: tie each tolerance to the number's
  own standard error over the last seconds instead of a constant.
- C7 (R3-18): a program in another language must copy the vocabulary from Python; the minimum
  method set per page feature is not listed. `decided (operator, 2026-12-17)`: the vocabulary is
  a data file, `libs/sensor/src/outpost_sensor/vocabulary.json`, with `vocabulary.schema.json`
  (`aa5ffeef`). The minimum method set per page feature is still not listed.
- C8 (R1-8, R3-19): `detections` is built while RFC-0046 is Proposed; the Workshop's kinds and
  the OAK page cannot name it. `decided (operator, 2026-12-17)`: RFC-0046 accepted; the twelve kinds
  with `detections` are in the kind table (`051a03cd`).

## D. Documents

All of D is `fixed 368e8f8c` unless a note says more. The documents say what is built and what is
not; none of this changes code. Nothing has run on a real camera, and Lichtblick was never opened
against the reader or a recording; every "Built" line says so.

- D1 (R1-1): ADR-0042, RFC-0042, RFC-0043, PRD-007 say nothing is built; RFC-0046 says "not
  merged"; the build plan says "nothing built". `fixed 368e8f8c`: a "Built" line or section in each
  (and in WORKSHOP-PLAN and WORKSHOP-FROM-THE-VIEWERS, which said the same).
- D2 (R1-2): the waiting list says "on main" for rows whose "done when" is not met.
  `fixed 368e8f8c`: the build plan has a per-step table (code merged, gated, done when met: none
  yet); the waiting list says "merged, not done" and why, puts `outpost-sensor check --device oak`
  before `serve`, names the stale result and "Re-record from the device", the OAK's stereo
  settings, `uv sync --frozen --extra oak`, `--state` and `--recordings`; "Decided by you" records
  C5, C4 and the A4 note.
- D3 (R1-3): seam 7 (the navigator's face) is not built and not in any not-built list; the plan's
  step 4 needs a mapping from `DetectionSet`. `fixed 368e8f8c` for the documents (ADR-0042's Built
  line, the platform plan's step 4 item 2, RFC-0033's note under the register). **Needs the code
  pass:** `libs/sensor/CONTRACT.md` must list the face as not built (`CAMERA_CONTRACT`,
  `camera.info`, `camera.detect`). The mapping is more than a rename: box fractions and
  `distance_m` become a robot-relative `x, y, radius, z0, z1, range_m`, which needs the camera's
  field of view and mount from the profile.
  Code side `fixed 81b50b5b` (`libs/sensor/CONTRACT.md`).
- D4 (R1-5): ADR-0042 decision 11 against the boundary table; no FORBIDDEN_MODULES row; no
  `check_test_stacks` row. `fixed 368e8f8c`: ADR-0042 "Built", departure 11 (it was Correction
  11). Checked: `scripts/check_boundaries.py` gives `outpost_sensor` and `outpost_workshop` an
  empty set; `make check-boundaries` PASS on 2026-12-16.
- D5 (R1-9): RFC-0043: no JSON Schema; the unit record's `desk` and `factory_calibration`.
  `fixed 368e8f8c`: section 3.3 gains both as built, section 3.6 says the MVP validates in Python
  and the schema files are integration's (or C7 and D14).
- D6 (R1-10): RFC-0033's register has no rows for the new seams. `fixed 368e8f8c`: rows 19 to 24
  (sensor page, unit record, Workshop API, the reader's control seam, its browser face, the driver
  API), built; seam 7's sensor face not built. 19 to 21 are the numbers RFC-0042 and RFC-0043
  named; 22 to 24 are new.
- D7 (R1-11): the command guide and `architecture.md` do not know the new programs.
  `fixed 368e8f8c`: section 8 of the command guide and four Make targets; `architecture.md` says
  what is built.
- D8 (R1-16): FR10 and RFC-0042 items not built and not listed. `fixed 368e8f8c`: not-built lists
  under PRD-007 FR10 and in RFC-0042 section 3.8.
- D9 (R1-17): recordings: a per-reader flag, not a per-machine setting; no installation keys in
  the plan. `fixed 368e8f8c`: RFC-0042 section 3.5 says as built; the platform plan's step 3 gains
  item 9 (`units`, `recordings`). The plan had no step that adds installation keys; step 3 is the
  first to touch `installation.py`, confirmed by the operator, 2026-12-16.
- D10 (R1-18): the unit fixture's `stereo_baseline_m` under `calibration` with no evidence.
  **Needs the code pass** (`apps/workshop/tests/fixtures/units.json`, both units: the D435f's
  0.0500882 and the OAK's 0.07473, each `evidence: []`). The document side: none.
  Code side `fixed 74f68aee`.
- D11 (R1-20): "renders headless for bench reports" not built and not listed.
  `fixed 368e8f8c`: ADR-0042's Built line.
- D12 (R1, the integration list): VIEWER-PLATFORM-PLAN names `libs/sensorread`, the old channel
  table, the reader's flags, kinds, installation keys. `fixed 368e8f8c`: `libs/sensor` throughout;
  dated "as built, differs" notes on the channels, the recorder's metadata, the reader's flags and
  kinds and the Workshop's flags. The plan's decisions are not changed; C3 is decided (above).
- D13 (R3-5): the waiting list's `uv sync` without `--frozen`; the reader without `--state`
  writes to the internal disk. `fixed 368e8f8c` in the waiting list (covered by D2); the default
  itself is unchanged.
- D14 (R3-17): no JSON Schema for `sensor.json` and the units file; no worked example in the
  docs site. `fixed 368e8f8c` as a statement (RFC-0046, RFC-0043 3.6) and a short guide,
  `docs/guides/bring-your-own-sensor.md`, wired into the nav. The schema files and a worked example
  are not built: C7.
- D15 (R1-19, R2-15 part): rules 1, 2, 3 and 7 checked with no breach. `fixed 368e8f8c`: recorded
  in ADR-0042's Built line. Nothing writes a profile or sets a robot value; no truth path; both
  packages import nothing of the repository (`make check-boundaries` PASS, 2026-12-16); the OAK
  model is pinned by sha256.

**For the code pass, found while writing D** (not in the review's lists): `libs/sensor/README.md`
says the viewer page's test is "not in `ci-fast` or `ci` yet", and since `03c4711a` it is in `ci`.

## E. Pages

- E1 (R3-8): "all wheres", "all statuss". `fixed 840ec441`
- E2 (R3-9): two headings called "Record" on the unit page. `fixed 840ec441`
- E3 (R3-7): the Sensors page shows eight empty kinds with the same boilerplate; kinds have no
  one-line meaning. `fixed 840ec441`
- E4 (R3-12): the Drivers page always says `outpost-sensor` is not installed.
  `fixed b4492dbb 840ec441`
- E5 (R3-14): the standalone viewer page has no top bar, its own styles and toggle. `fixed c43266cd`
- E6 (R3-10): the unit page's order: Hold far from the settings. `fixed 840ec441`
- E7 (R3-13): Discover's new-model steps link nothing. `fixed 840ec441`
- E8 (R3-15): the numbers table at 390 px is six five-row cards. `fixed 840ec441`

## Found while fixing

- F1: the viewer laid out its panels in the order their first messages arrived, so depth and
  colour swapped between sessions; it also made two page checks flaky (a panel order check, and a
  held-frame check whose `.vw-range input` could be the detections slider). `fixed 8b0da4db`: a
  fixed order (depth, colour, the cloud); `order_checks` starts the colour stream first and fails
  the old viewer every time.
- F2: page-test flakes found once the page tests ran in CI and under load, each fixed at its
  cause: a check that counted the controls before they were drawn (`026aaa13`, forced red first);
  a route answering while its context closed (`026aaa13`); two reads of counters that a queued
  draw ran between, and replay counts that assumed no frame is replaced (`6d1a4107`).

## Decided by the operator, 2026-12-16

- B9's floor: the OAK's device threshold is 0.05; the setting filters boxes on the host above it.
- B12c: a sensor page's document url and fact source are `https://` only.
- E4: the drivers listed are the reader's (`drivers.list`), not the Workshop's environment.
- E5: the standalone viewer's top bar is static markup (`brand.js` knows the three apps only).
- D6: RFC-0033 seams 22 to 24 (the reader's control seam, its browser face, the driver API).
- D9: the installation keys `units` and `recordings` belong to VIEWER-PLATFORM-PLAN step 3.
- B13 and B14: go (above).

Still open: C2, until integration (step 5b).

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
  sees the streams restart. `open` (document it, or filter the threshold on the host)
- B10 (R2-12): after a partial stop, a device whose counter continues shows one false gap.
  `open`
- B11 (R2-13 part): `parse_range`, `require_loopback`, `require_port` copied in three places
  (by design: the Workshop imports nothing). `open` (one shared copy at integration, or say so)
- B12 (R2-15): a `-32603` error returns `repr(exc)`; `/lib/vendor/npm` serves README and LICENSE
  files; a sensor page's `url` is checked only as text; `record.read` follows symlinks inside
  the recordings folder. `open`
- B13 (R2-16): `foxglove.js` hand-builds the Foxglove WebSocket client where
  `@foxglove/ws-protocol` exists; the tests hand-build WebSocket framing and a varint decoder.
  `open` (operator: a new vendored library needs a go)
- B14 (R2-17): the OAK-1 fixture's hash is checked only on the X3 (the file is in
  `/home/marko/cameras`). `open`

## C. Decisions for the operator

- C1 (R1-6): a recording's bytes go base64 over the control seam and through the Workshop.
  `open`: discussed after D and E
- C2 (R1-7, R3-21): the viewer reads uncompressed files only; the run store is zstd. `open`:
  discussed after D and E
- C3 (R1-4, R3-22): the channel table changed in V7 (`detections`, `annotations`, raw colour;
  `outpost.SensorStats` against the plan's `miniview.*`; the recording's metadata records).
  `open`: discussed after D and E
- C4 (R3-20): every path relative. `decided (operator, 2026-12-16)`: every path relative;
  the robotics lab session does the other apps and `libs/web` outside the viewer
- C5 (R1-12): `mcap`, `@mcap/core`, `@foxglove/crc`, `heap-js`, `numpy` taken without a veto
  line. `decided (operator, 2026-12-16)`: approved
- C6 (R1-15): the page decides better or worse with tolerances of its own. `open`
- C7 (R3-18): a program in another language must copy the vocabulary from Python; the minimum
  method set per page feature is not listed. `open`
- C8 (R1-8, R3-19): `detections` is built while RFC-0046 is Proposed; the Workshop's kinds and
  the OAK page cannot name it. `open`

## D. Documents

- D1 (R1-1): ADR-0042, RFC-0042, RFC-0043, PRD-007 say nothing is built; RFC-0046 says "not
  merged"; the build plan says "nothing built". `open`
- D2 (R1-2): the waiting list says "on main" for rows whose "done when" is not met. `open`
- D3 (R1-3): seam 7 (the navigator's face) is not built and not in any not-built list; the
  plan's step 4 needs a mapping from `DetectionSet`. `open`
- D4 (R1-5): ADR-0042 decision 11 against the boundary table; no FORBIDDEN_MODULES row; no
  `check_test_stacks` row. `open`
- D5 (R1-9): RFC-0043: no JSON Schema; the unit record's `desk` and `factory_calibration`.
  `open`
- D6 (R1-10): RFC-0033's register has no rows for the new seams. `open`
- D7 (R1-11): the command guide and `architecture.md` do not know the new programs. `open`
- D8 (R1-16): FR10 and RFC-0042 items not built and not listed (the driver's log, fields of
  view, infra and point channels, named presets, the installation's `units` key, the index,
  MCP). `open`
- D9 (R1-17): recordings: a per-reader flag, not a per-machine setting; no installation keys in
  the plan. `open`
- D10 (R1-18): the unit fixture's `stereo_baseline_m` under `calibration` with no evidence.
  `open`
- D11 (R1-20): "renders headless for bench reports" not built and not listed. `open`
- D12 (R1, the integration list): VIEWER-PLATFORM-PLAN names `libs/sensorread`, the old channel
  table, the reader's flags, kinds, installation keys. `open`
- D13 (R3-5): the waiting list's `uv sync` without `--frozen`; the reader without `--state`
  writes to the internal disk. `open`
- D14 (R3-17): no JSON Schema for `sensor.json` and the units file; no worked example in the
  docs site. `open`
- D15 (R1-19, R2-15 part): rules 1, 2, 3 and 7 checked with no breach: record it. `open`

## E. Pages

- E1 (R3-8): "all wheres", "all statuss". `open`
- E2 (R3-9): two headings called "Record" on the unit page. `open`
- E3 (R3-7): the Sensors page shows eight empty kinds with the same boilerplate; kinds have no
  one-line meaning. `open`
- E4 (R3-12): the Drivers page always says `outpost-sensor` is not installed. `open`
- E5 (R3-14): the standalone viewer page has no top bar, its own styles and toggle. `open`
- E6 (R3-10): the unit page's order: Hold far from the settings. `open`
- E7 (R3-13): Discover's new-model steps link nothing. `open`
- E8 (R3-15): the numbers table at 390 px is six five-row cards. `open`

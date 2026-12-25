# RFC-0055: The Workshop's model tools

**Status:** Proposed, 2026-12-25. Nothing in it is built: the Workshop's server imports nothing of
`libs/modelgate`.
**Date:** 2026-12-25
**From:** the operator, 2026-12-25 (the computer vision session's chat): approved the W1 mockup,
round 2 ([version 2](https://claude.ai/artifact/XyPeksa4Aga5J26b7NCsnZ)) and every
recommendation in its notes. [PRD-007](../prd/PRD-007-workshop.md) FR12 records the decisions; this
RFC is their server side.
**Builds on:** [RFC-0052](RFC-0052-the-model-gateway.md) (the calls, the record, the key file, the
people rule), [ADR-0044](../adr/ADR-0044-one-model-gateway-segmented-by-capability.md) (the
gateway and its egress review), [ADR-0005](../adr/ADR-0005-miniview-api-live-from-the-start.md) (one
API; the page draws, the server computes),
[RFC-0042](RFC-0042-the-workshop.md) (the Workshop, its benches),
[RFC-0053](RFC-0053-the-model-gateway-runner-and-host-side.md) (the host side), and RFC-0054
(proposed, on another branch; a detector of the lab's own, its dataset and its detections bench).

## Summary

On a camera unit's page, a Workshop machine that has a gateway configured shows one "Ask a model"
button. It opens a drawer with four tools on a held copy of one real frame: Compare (W1a), Find in
3D (W1b), Label (W1c) and Score (W1d). A machine without the configuration shows nothing, and no
route answers. Every number is computed on the server; the page draws. This RFC gives the
configuration, the routes, the records, the dataset's format, what leaves the machine, and the
order to build in.

## What the operator decides

- **Decided 2026-12-25 (PRD-007 FR12):** the four tools, optional as above, rejected boxes kept as
  negatives, a separate budget cap for Score runs, real frames only for now.
- **Decided 2026-12-25 by the computer vision session, with the independent review of W1a's
  build** (the operator has not been asked, and can overrule): the nine choices of the section
  "Decided in the build of W1a" below. They replace the proposals this RFC first made on the
  configuration, the origin of a frame, the records and the size limit.
- **Recommended here, for the operator to accept:**
  - a second LiteLLM key for Score runs (section 7);
  - the dataset's place and format (section 6);
  - the build order (section 9).
- **Still for the operator:** the confirmation of every decided choice above, and everything in
  section 10 that is not marked decided.

## Terms used in this RFC

- **Held frame:** one frame the server keeps, with its depth and the camera's own boxes at that
  moment, so that the four tools work on one thing that does not move.
- **Camera's boxes, the device's boxes:** what the OAK's on-chip detector found, as the reader
  publishes them (`Box`: label, confidence, fractions of the image, `distance_m`).
- **Call record:** RFC-0052 section 2's record of one call to a model.
- **Registry file:** the file that lists the models the Workshop may ask (an alias, its provider id,
  its base URL, its segments). The library takes a `Registry` object; no file format for it exists
  yet.
- **Draft, revision:** a dataset's working copy, and a frozen state of it with its own sha256
  (section 6).

## 1. The visibility signal

**Configured means the lab's installation file has a `gateway` block (decided by the computer
vision session).** No environment variable carries any of it.

```json
{"gateway": {"base_url": "https://litellm.lab.example", "key_file": "/abs/path/to/key",
             "aliases": {"robot-er2": "yx1000", "robot-vlm": "pixels"},
             "allow_test_frames": false}}
```

- **`base_url`** is the LiteLLM route (the library accepts only https, or http to a loopback,
  private or lab-network host). **`key_file`** is the absolute path of the key file. **`aliases`**
  maps each model alias the Workshop may ask to its coordinate convention (`coords` in the
  library's `ModelEntry`: `pixels`, `xy1000` or `yx1000`). **`allow_test_frames`** is section 2.1's
  switch for a fake or simulated reader. `runfile.installation` checks the block's shape like the
  rest of the file.
- **Rolling it out.** `runfile.installation` refuses an unknown key, so a file with a `gateway`
  block breaks every image that has not been rebuilt with the new `runfile`. Every image that reads
  the installation file is rebuilt before any file gains the block.
- **Checked once, when the Workshop starts, and the key is not read.** The server checks that the
  block is valid and that `key_file` is absolute and names a regular file, mode 0600, owned by the
  server's user: the rules of `keyfile.read_key_file`, applied with `os.stat`. FR12.1 says the key
  is read only when a call is made, so the check does not open it.
- **Not configured: nothing exists.**
  - No `gateway` block: the feature is absent.
  - A block that is invalid, or a key file that fails the check: the feature is absent too, and
    the server prints one line at start,
    `modelgate: not offered: <why>`, so that a typo is not silent. The server still starts.
  - Absent means no route of section 2 is registered: each answers the `404 not_found` any unknown
    path gets, which is a test.
  - Absent also means no field in any answer, no script and no style for the drawer in the page.
    The page shows today's unit page.
- **How the page learns it.** `GET /api/v1/units/{label}` (today `{unit, record, history,
  calibration}`) gains one key, `model_tools`, present only when the machine is configured and the
  unit has a colour stream:

```json
{"model_tools": {"contract_version": 1, "tools": ["compare", "find3d", "label", "score"],
                 "models": [{"alias": "robot-er2", "segments": ["vision.point", "vision.detect"],
                             "default": true},
                            {"alias": "robot-vlm", "segments": ["vision.detect"], "default": false}],
                 "camera_detector": true, "score": true}}
```

  `camera_detector` is false for the D435f. `score` is true only when a Score cap is set (section
  7; where that cap is written is open question 2). The page keeps no other signal: the drawer's
  open state is its own, per viewer
  (`localStorage`, as the mockup does). The change is additive and the Workshop's contract number
  stays 1.

## 2. The routes

All under `/api/v1/units/{label}/model/`, JSON in and out, and all absent when not configured. A
body is limited to 1 MiB today (`MAX_BODY` in `server.py`); the hold route needs more (section 2.1).

| Route | Tool | What it does |
| --- | --- | --- |
| `POST frames` | all | hold a frame |
| `POST ask` | W1a, W1c | one call to the gateway on a held frame |
| `GET calls?frame=ID` | all | the calls on a held frame, failed ones too |
| `GET calls/{request_sha256}` | all | one call record, as written |
| `POST find3d` | W1b | the depth read and the projection |
| `POST labels`, `GET datasets`, `GET datasets/{name}`, `POST datasets/{name}/freeze`, `GET datasets/{name}/export` | W1c | the dataset |
| `POST score/plan`, `POST score/run`, `GET score/runs/{id}` | W1d | a score, estimated first |

### 2.1 Hold a frame (`POST frames`)

The Workshop's server never sees a frame today: the viewer reads the reader's browser face
directly, and the page's "Hold" keeps the frame in the page (CONTRACT, "Learning the camera"). The
model tools need the frame on the server, so the page uploads it.

- **Body:** `{stream: "color", encoding: "jpeg" | "png", width, height, data (base64),
  captured_at_ns, depth?: {encoding: "16UC1", width, height, data, scale_m_per_unit?},
  camera_boxes?: [{label, confidence, x, y, w, h, distance_m}]}`.
  **Decided (the computer vision session):** the page uploads the frame and the camera's boxes it
  is showing, in one POST with a body, limit 4 MiB. When the page has no boxes for that frame,
  `camera.boxes` is `null`, which means "not seen", and `compare` is `null`: an empty list would
  say the camera saw nothing.
- **`201`:** `{frame: {id, sha256, width, height, captured_at_ns, origin}, expires_at_ns}`.
- **The server sets `origin`**, never the body. **Decided (the review):** a frame from a fake or
  simulated reader is refused `422 not_a_real_frame`, unless the installation's
  `gateway.allow_test_frames` is true, and then its origin is stamped `"sim"`, never `"real"`, so a
  test frame never passes for a real one and needs no people tick (RFC-0052). **Still open
  (question 6):** how the server tells a real device from a fake or simulated one; the reader's
  identity names its driver, and no check of that was read.
- **Held in memory**, at most 8 per Workshop and 15 minutes each (both proposed, unmeasured); an
  expired or unknown id is `404 no_such_frame`. Nothing is written until Label saves.
- **Size.** A 640 x 480 JPEG and a 640 x 400 16-bit depth image are about 60 KB and 512 KB, 760 KB
  in base64: over 1 MiB with the colour. The route takes 4 MiB (decided), a per-route limit and no
  change for the others.
- **The page encodes the picture it already shows** (a canvas to JPEG). That is a copy, not a
  computation of a measured value; open question 7 asks whether the reader should serve the frame
  instead, which would keep the page from encoding anything.
- **The people confirmation** is not in this body. It comes with the first `ask` (below) and is
  stored on the held frame with its time.

### 2.2 Ask (`POST ask`)

- **Body:** `{frame, segment: "vision.point" | "vision.detect", labels: [string] | ["*"], model?,
  mode: "live" | "replay", max_items?, people_checked}`.
  - `labels` is the question box split on commas, lower-cased and trimmed; `["*"]` is "all objects"
    and the only label when given (RFC-0052 section 1); more than 50 labels is `400`.
  - `people_checked: true` is the operator's tick, with the page sending the time it was ticked. The
    server stores both on the held frame and passes `people_checked` into the gateway's frame. A
    real frame without it is `refused` by the gateway (belt), and the server refuses the route with
    `409 people_not_confirmed` first (braces), so that no call record is written for a request the
    page should not have made.
- **What the server does:** builds the RFC-0052 frame from the held one (`id` from the hold, `origin`
  `real`), reads the key file with `keyfile.read_key_file`, calls `Gateway.call(request, key=key,
  meta=meta)`, writes the call record (section 3), and answers.
  - The key is read per call and dropped. The helper takes a path (`read_key_file(path)`); it has no
    `var` argument, so the server reads the variable and passes the path.
  - The call runs on a worker with the gateway's own timeout (vision, 20 s); the HTTP request waits
    for it.
- **Answer:** the gateway's answer or no-answer as it is, and beside it:
  - `call_id`: the call's `request_sha256` with `started_at_ns`;
  - `what_was_sent`: segment, labels, model, frame id, origin, `people_checked`, the image's size in
    bytes (the line the mockup shows before the Ask);
  - `compare` (a `vision.detect` or `vision.point` answer on a frame held with camera boxes):
    `{matched, only_camera, only_model}`, each a list of the items, computed here. **Decided (the
    review):** a greedy match in the model's own order. A model box matches the camera box with the
    best IoU at 0.5 or more; a model point matches the smallest camera box that contains it. Each
    camera box is matched at most once. Each match carries `same_label` (whether the two labels are
    equal), reported, not required: a match across labels is still a match. The camera's boxes are
    fractions of the frame; the server converts them to the frame's pixels once. With
    `camera.boxes` `null` (section 2.1), `compare` is `null`;
  - `spend`: `{key_spend_usd, key_max_budget_usd}` (section 7); it is left out of a response that
    came through the Observatory's forwarding (section 5);
  - `original`, on a replay: the numbers of the live call this answer was recorded from (latency,
    tokens, `cost_usd`, `started_at_ns`), read from the Workshop's calls file by `request_sha256`,
    so that the page can label them "the original call's". The replay's own record keeps its own
    near-zero latency.
- **Ask again and Ask live again.** The page's first Ask sends `mode: "live"`. "Ask again" on an
  answer sends `mode: "replay"`: the gateway answers from the cache and makes no call. "Ask live
  again" on a replayed answer sends `mode: "live"`: a new call, a new record, and the cache keeps
  the earlier answer of the same key (RFC-0052: the earliest). A replay with no cached answer is
  the gateway's `cache_miss`, and the page says there is nothing to replay.
- **Replay (decided).** A replay is answered from the **earliest live answer with the same request
  key** (`request_sha256`) in the calls file, and needs a held frame to ask with: a frame is held
  15 minutes, at most 8 in memory, so a replay after that finds no frame (`404 no_such_frame`)
  and the page offers a live ask. The server hands the gateway a `SealedCache` built from those
  records; the library's cache does not grow, so it is rebuilt after a new live answer. Its
  identity is not shown as a model (RFC-0052 section 4).
- **The no-answer ladder** is the gateway's seven reasons, returned unchanged with `detail`; the
  page decides the tone. No overlay is drawn from a no-answer, and the server never returns an
  earlier answer in its place.
- **Errors:** `400` for a bad field, `404 no_such_frame`, `409 people_not_confirmed`, `422
  unknown_model` (an alias not in `model_tools`), `503 key_unreadable` when the key file no longer
  passes the checks (the message never holds the key).

### 2.3 Find in 3D (`POST find3d`)

ADR-0005: the page computes nothing, and FR12.1 repeats it. The server does the whole of this.

- **Body:** `{frame, item: {label, x, y}}`: the model's point, in the held frame's pixels (a box
  uses its centre; open question 5 asks about the median depth inside a box).
- **The depth read.** The held depth image, the patch of 5 x 5 pixels centred on the point, the
  valid pixels (a value above 0), and their **median**. Fewer than 13 valid of the 25 (proposed,
  unmeasured) is a **hole**: the answer is `{state: "hole", valid: n, patch: {...}}` with no depth
  and no position, and the page draws the patch hatched. No number is invented.
- **The projection.** With the median depth `z` in metres and the colour stream's intrinsics `fx,
  fy, cx, cy` (pixels): `X = (u - cx) z / fx`, `Y = (v - cy) z / fy`, `Z = z`: x right, y down, z
  forward, in the camera's frame. The distance is `sqrt(X² + Y² + Z²)`. The answer also carries the
  intrinsics used, each marked **device**, and the depth value's own source.
  - **Where the intrinsics come from.** The mockup said "the profile's intrinsics". A camera unit
    has no robot profile: the numbers are the reader's, the device's own calibration, which the
    reader publishes per stream (`libs/sensor` `reader.py`; the OAK's `intrinsics` is the
    calibration handler's `getCameraIntrinsics` at the stream's size). The server reads them from
    the reader at the request. Which reader method it asks (`streams.list` or `calibration.read`)
    is not checked; open question 3.
  - **Distortion is ignored.** The driver also publishes the coefficients; a pinhole projection of
    a point away from the centre is off by an amount this RFC has not measured.
- **Alignment is required, and may not hold.** The depth is read at the colour pixel's index only
  when it is aligned to the colour camera and the same size. The OAK driver asks for alignment
  (`setDepthAlign(CAM_A)`) and marks it `CHECK`, and its depth is 640 x 400 where its colour is
  640 x 480 (`libs/sensor/src/outpost_sensor/drivers/oak_device.py`, `DEPTH_SIZE`, `COLOR_SIZE`).
  Until a real unit shows what the aligned depth covers, the server refuses a held frame whose
  depth and colour sizes differ: `422 depth_not_aligned`, with both sizes. It does not scale an
  index. On the OAK as built, Find in 3D therefore answers this refusal until open question 4 is
  answered.
- **The device's own position for the matching box.** The page gets the camera box that W1a matched
  and its `distance_m`. The reader's detections carry a distance only: the driver reads
  `spatialCoordinates.z` and drops x and y (`oak_device.py`, `_detection_set`), so the "device" row
  is a distance, along the axis, not a position, and the table says so. The comparison with the
  model's point is the server's: the difference of the distance along the axis, in centimetres,
  against `Z`, not against the range.

### 2.4 The labels and the dataset

See section 6 for the format. `POST labels` takes the held frame's id and the boxes a person
decided: `{frame, dataset, boxes: [{class, x0, y0, x1, y1, state: "accepted" | "rejected",
proposer, edited, call?}]}`. The server refuses with `422 nothing_accepted` when no box is accepted,
`409 people_not_confirmed` when the frame's tick is missing, and writes (section 6). `GET datasets`
and `GET datasets/{name}` give the counts the tab shows ("12 frames, 31 boxes, 4 labels"), computed
here. `POST datasets/{name}/freeze` makes a revision; `GET datasets/{name}/export?rev=&format=coco|yolo`
answers a zip.

### 2.5 Score

See section 7.

## 3. The records

- **Every call is recorded, the failed ones too** (FR12.3): a live call, a replay, a `refused`, a
  `cache_miss`. Each record is the RFC-0052 call record as `Gateway.call` returns it. No key, no
  header and no frame bytes are in it (`request.frame` has the size only); the record's `image_sha256`
  ties it to a held or saved frame.
- **Where (decided).** `<state>/calls/calls.jsonl`, with `<state>` the Workshop's state folder
  (`runfile.layout.workshop`): the file mode 0600, the folder 0700. The part file of PRD-007
  FR12.3 is this.
- **Format (decided): JSON lines, one line per call,** holding the unit, the frame (id and
  sha256), what was asked (segment, labels, alias, mode) and the gateway's call record as
  `Gateway.call` returned it. **Why not MCAP now:** the calls drawer reads a record at the request,
  and an MCAP file that is still open cannot be read until it is finished. A conversion to the
  `outpost.ModelCall` stream (RFC-0052 section 2.1, as `modelgate serve`'s ledger writes it)
  comes later, so that one reader serves both; it is not part of W1a.
  - **A partial last line is repaired when the file is opened:** a line cut short by a crash is
    dropped, and the complete lines before it are kept.
  - **A failed append after a paid call does not hide the answer.** The route returns the
    gateway's answer with `recorded: false`, and the page says the call was not recorded. The call
    was paid for either way, and the key's own cap still counts it.
  - The Workshop imports nothing of `outpost_modelgate_serve`, so there is no writer to copy or
    move for this format; the question of a shared MCAP writer (open question 8) waits for the
    conversion.
  - The calls drawer and the cache read the file at the request, as the Workshop reads everything
    at the request (CONTRACT: "Nothing is cached").
- **A record is not a run.** RFC-0052 section 2.1 merges a call record into an official run only for
  a recorded goal; a Workshop call belongs to no goal and goes into no run.
- **The page reads, never writes.** The drawer opens a record through `GET calls/{request_sha256}`.

## 4. Egress

**New for the Workshop.** Today its server answers a loopback `Host` only and calls the loopback
readers and the Observatory (CONTRACT, "The process"). With these routes it makes outbound HTTPS to
the gateway's base URL, and it holds a key. ADR-0044 names this as "a second [trust boundary] in the
Workshop's server", and RFC-0052's "Review needed" asks the computer vision session to accept it
before B3. This RFC does not accept it for them; it states what changes.

- **What leaves the machine:** one image per call (the held colour frame, within the model's limit:
  **decided**, a longest side of 2048 px for the Workshop's models, set per model in the registry
  (`max_side_px`), where the library's default is 1,024 px; 4 MB by default; `refused` over it,
  never resized), the labels, the segment and the alias. Not
  the depth image, the unit's label, the serial, the installation or the camera's boxes.
- **To where:** the gateway block's `base_url`, which the library accepts only if https, or http to
  a loopback, private or lab-network host (`registry.check_base_url`). The homelab's LiteLLM is the
  route (RFC-0052 Q12a); LiteLLM's route to Google is behind it.
- **The people rule applies, as RFC-0052 section 10 states it:** a frame showing people is never sent
  to a cloud model; for now the operator ticks "No people in this frame" before a real or recorded
  frame is sent, and there is no automatic person detection. The tick's wording is the operator's
  (RFC-0052; the mockup's); the server checks that it was given, twice (section 2.2). A held frame
  with people the operator will not tick is simply not asked.
- **The frame saved by Label is a second use of the same photograph** and goes to disk, not out.
  The tick covers it (PRD-007 FR12): one confirmation per held frame. RFC-0054 (proposed) section
  3.3 asks the larger question, whether a frame with people may be in a training set; until the
  operator answers it, the answer here is the same as that RFC's default: no frame is saved without
  the tick.
- **Not sent, and not stored in a record:** the key. The key is read per call, passed as an
  argument, and the library's redaction keeps it out of the record and the error text.
- **A navigator and a robot are not involved.** No result of these tools reaches a navigator, a
  profile or a run (FR12). The truth rule (ADR-0022) is not touched: the Workshop is not a navigator.

## 5. Who may call

The routes spend money and send images, and the Workshop is reachable through the Observatory's
`/workshop/` mount from other machines, where today a POST needs `X-Workshop-Token`. **Decided (the
computer vision session):** every route of section 2, `GET model/calls` and `GET model/calls/{id}`
included, answers a loopback caller only and otherwise `403 remote_model_calls_off`, token or not.
A person at another machine uses the Workshop to look, not to spend or to read what was asked. The
spend line is not shown in a response that was forwarded from a remote caller either.

## 6. The dataset

**Aligned with RFC-0054 (proposed) sections 3.1 to 3.3, and an addition to them.** Its names are
that RFC's guesses, kept so the two do not drift.

- **Where (a recommendation, not decided).** The Workshop machine's data folder (`runfile.layout.data`),
  in `datasets/<name>/`, and, separately, `heldout/<name>/`, as RFC-0054 section 3.2 places them. The
  frames are pictures of a real room and stay on that machine. The deployed Workshop container mounts
  no data folder today (CONTRACT, "How it is deployed"); the deploy would gain a read-write mount of
  these two folders, and nothing else.
- **A draft and its revisions.**
  - `datasets/<name>/draft.json` is the working list Label appends to; it has no identity, and the
    tab's counts are its counts.
  - `POST datasets/{name}/freeze` writes `datasets/<name>/rev-<N>.json`, the manifest below, and its
    **identity is the sha256 of that document's canonical form**, RFC-0052 section 4's rule (UTF-8,
    keys sorted, no whitespace, integers without a fraction). The name, the revision number and that
    sha256 are the dataset's identity (RFC-0045; RFC-0054 3.2). A revision is never edited; a fix is
    a new revision.
  - Frames are `datasets/<name>/frames/<sha256>.jpg`, the bytes the page uploaded, never re-encoded
    by the server.
- **A frame's entry:** `{sha256, unit, stream: "color", width, height, encoding, color_order,
  captured_at_ns, people_checked: {by: "operator", at}, recording: null, split: null,
  device_detections: {model_sha256, threshold, boxes} | null, boxes: [...], rejected: [...]}`.
  - `stream` is recorded because the labels' pixel space is that stream's (RFC-0054 3.2).
  - `recording` and `split` are empty: a held frame belongs to no recording, and RFC-0054 splits by
    recording. Open question 10.
  - `device_detections` holds what the camera's chip found on this frame, with the model's checksum
    (AGENTS.md rule 7), so that Score can rate the chip without a device.
- **A box (accepted)** carries RFC-0054 3.1's provenance, its names unchanged: `{class, x0, y0, x1,
  y1 (px of the stream), proposer, confirmed_by, confirmed_at, edited}`. `proposer` is
  `model:<alias>` with `call: {request_sha256, started_at_ns}`, which points at the call record and
  does not copy it, or `person` ("drawn by hand"); `edited` is true when a person moved a proposed
  box. A model box has no confidence.
- **A rejected box is kept as a recorded negative (the operator, 2026-12-25).** It sits in the same
  frame's `rejected` list with the same fields and `rejected_by`, `rejected_at` in place of the
  confirmation. **This is an addition to RFC-0054 3.1 and 3.2**, which name accepted boxes only; it
  gives a later score the model's false positives on real frames. A negative never counts as "no
  object here": the manifest says "a person rejected this proposal", which is not "there is nothing
  of this class".
- **Only accepted boxes are labels.** Export writes accepted boxes only: COCO (`images`,
  `annotations`, `categories`, from the manifest's class list, IDs in manifest order) and YOLO (one
  `.txt` per image, normalised `class cx cy w h`, and a `classes.txt`). Neither format has a place for
  a negative, so the export drops them and says so in its README.
- **A frame with no accepted box** cannot be saved (the Save button is disabled until one is
  accepted). RFC-0054 3.2 wants at least 20 % frames with no object in the held-out set; this
  needs "no objects in this frame" as a person's act. Open question 11.
- **Held-out.** A held-out set is labelled blind: the person never sees a proposal on it. The
  Label tab's `ask` is therefore unavailable while the target dataset is a `heldout/` one, the
  route refuses it (`409 blind_set`), and this RFC builds no way to create one: RFC-0054 L2's
  draw-only tool does. The folder and the rule are named here so the two do not meet by accident.
- **What the sets are for.** Training a better detector for the OAK's chip, elsewhere (RFC-0054);
  nothing here trains.

## 7. Score

- **What it is.** A table of detectors scored on a dataset's frames, from the manifest: for each,
  recall and precision at IoU 0.5, the centre error, the median latency, the cost per frame, where
  it runs and which loop it could serve. The server computes all of it. The rows:
  - the **OAK's chip**, from each frame's `device_detections`: no call, no cost;
  - each **cloud model** in `model_tools.models`, from a call per frame (a replay when the cache
    holds one);
  - the **D435f's local detector**: "not built", always shown, never faked.
- **Class mapping.** The dataset's class list is the question's `labels`; a label the model gives
  that is not in it counts as a false positive of no class (RFC-0054 3.1). The table states this.
- **Run the score: the plan first.**
  - `POST score/plan` `{dataset, rev | "draft", detectors}` answers `{plan_id, frames, calls, replays,
    est_cost_usd, basis, cap_usd, spent_usd, over_cap}` and calls nothing. `calls` is the frames
    with no cached answer, times the cloud detectors; `est_cost_usd` is `calls` times the median
    `cost_usd` of earlier calls of that alias in the calls file, and `basis` says so.
  - **No earlier cost is no estimate.** ER 2 may report no cost (`cost_usd` null; RFC-0052). The
    plan then says "cost not known" and a run needs `max_calls`; the page shows the number of calls
    and no dollars.
  - `POST score/run` `{plan_id}` runs that plan, no other. It refuses `409 over_cap` when the
    estimate would pass the cap, and stops between calls when the spend passes it.
  - `GET score/runs/{id}` gives progress and, at the end, the table. A run's calls are recorded as
    any call (section 3), with the mode and a note that they belong to a score run.
- **A separate budget cap.** The score cap is in the registry file (`score_cap_usd`, no default: no
  cap, no Score) and counts only score runs' calls, summed from the calls file.
  - **Recommended: a second LiteLLM virtual key for score runs,** a `score_key_file` in the
    gateway block (a name not decided),
    so that LiteLLM enforces the cap and the Workshop's sum is a check. RFC-0052 section 5 has one
    key per segment; this is an amendment of it and the operator's (open question 12).
  - Without a second key the cap is the Workshop's bookkeeping alone, and the key's own cap still
    stops everything at $5.
- **The spend line (decided).** The gateway's `meta` carries `key_spend_usd` and
  `key_max_budget_usd` from the last reply's LiteLLM headers (`x-litellm-key-spend`,
  `x-litellm-key-max-budget`). The server holds them **in process memory**, `null` before the first
  call, and they are **global across units**: one key, one spend. A restart forgets them. The
  mockup's "$0.41 of $5.00 used in the last 30 days" has a window the headers do not give, so the
  page shows what the last reply said, with its time, and "not known yet" before any call. A
  LiteLLM route that answers the key's spend on request is open question 13.
- **Relation to the benches.**
  - RFC-0042 section 3.5 names a `detections` kind and RFC-0054 section 3.6 proposes the amendment
    that builds it: a new file shape, a `recorded` mode, a frozen held-out set, a pre-registered rule
    (ADR-0028 decision 5), the table an Observatory run. **Neither is built, and this Score is not
    that bench.** It is the Workshop's own table for the operator to look at, and it writes no run.
  - It uses the same measures, so that the two agree: IoU 0.5, recall and precision per class, the
    class mapping above.
  - A score on a **draft** says "not a bench: frames can still change, the rule was not written
    first". A score on a **frozen revision** says which revision (name, number, sha256) and, if the
    held-out set of RFC-0054 exists, whether it is one. No score here promotes anything.
  - The scorer's code: the bench's lives in `libs/runner`, which the Workshop may not import
    (`outpost_workshop` is `{runfile}`). Two copies would drift; open question 14.
  - Latency and cost per frame are the live calls' own; a number from a replay is the original
    call's, labelled (PRD-007 FR12).
- **The table's figures are examples until a run makes them.** The page says so, as the mockup does.

## 8. What changes elsewhere

- **`CONTRACT.md`:** the routes (additive; the number stays 1), `model_tools` in the unit's answer,
  the provenance label **model** and the changed label list, as PRD-007 says, and the calls and
  datasets folders in "The Workshop writes ... and nothing else".
- **`libs/web/provenance.js`** gains the **model** label.
- **`scripts/check_boundaries.py`:** `ALLOWED["outpost_workshop"]` gains `outpost_modelgate` (RFC-0052
  section 7, not yet in the code), and the package's `pyproject.toml` a path entry for the library.
- **The reader's driver, only if open question 4 is answered "yes":** to keep the detector's x and y.
  That is `libs/sensor`, not this RFC.
- **The deploy:** a read-only mount of the key file (the installation file is mounted already),
  and a read-write mount of
  `datasets/` and `heldout/` and the state folder's `calls/`, if the Workshop container runs the
  tools; the Workshop's compose file is the operator's to change.

## Decided in the build of W1a

W1a was built on the branch `w1-build` and reviewed; these choices came out of it. They are
decided by the computer vision session, with the review's findings, not by the operator.

1. **Configuration:** a `gateway` block in the installation file (section 1); no environment
   variables.
2. **The frame route:** the page uploads the frame and the camera's boxes (section 2.1); no boxes
   means `camera.boxes` and `compare` are `null`.
3. **Loopback only,** every model route, `GET` included (section 5).
4. **Origin:** `not_a_real_frame` unless `allow_test_frames`, then `"sim"` (section 2.1).
5. **Records:** JSON lines in `<state>/calls/calls.jsonl` (section 3).
6. **Size limit:** 2048 px longest side, per model, refused (section 4).
7. **Agreement:** the greedy matching with `same_label` (section 2.2).
8. **Replay:** from the earliest live answer of the same key, with a held frame (section 2.2).
9. **Spend:** the last reply's headers, in memory, global (section 7).

## 9. What is built in which order

Each step ends with its tests and a run on the fake reader; none is run on a real OAK before the
operator's go. RFC-0052's contract 1 freezes when the first experiment (B2) and the Workshop's first
use (W1) have both run against it; **W1a is that first use.**

1. **W1a, first.**
   - Configuration, the check at start, the absent state and its test (every route `404`, no field),
     the registry file's loader (the library has none).
   - `frames` (colour only), `ask`, the calls file, `calls`, the cache rebuild, the people checks,
     `compare`, `model_tools`.
   - The page: the button, the drawer, the held frame, the two layers, the pill, the calls drawer,
     the spend line. The Compare tab only.
   - The tests: a fake gateway behind a local server proves a call, a replay (the network blocked),
     each of the seven reasons, a `refused` for a missing tick, the key never in a record or a log.
2. **W1b, Find in 3D.** The depth in `frames`, `find3d`, the refusal when the sizes differ. It waits
   for the answers to questions 3 and 4, or ships on the D435f, whose alignment is also unread.
3. **W1c, Label.** `labels`, the dataset's draft, freeze and export, the rejected negatives.
   Tests: a relabel changes a revision's sha256, a rejected box is not exported and is not a label,
   `blind_set` refuses an ask.
4. **W1d, Score.** The plan, the run, the cap; the OAK's chip row first (it needs no key). It waits
   for W1c and for open questions 12 and 14.

## 10. Open questions

1. **Decided: where the gateway's settings are** (the computer vision session): the installation
   file's `gateway` block, section 1. Nothing open except that the operator has not confirmed it.
2. **Where does `score_cap_usd` go?** The `gateway` block has no registry file; the library's
   `Registry` is built from the block's aliases. Per-model `max_side_px` and the Score cap are not
   in the block's four keys as decided. Both need a place (the block, or a registry file).
3. **Which reader method gives the intrinsics,** and are they the stream's size or the sensor's?
   Not read.
4. **Is the OAK's depth aligned to colour, and what does it cover?** The driver asks for the
   alignment and marks it `CHECK`; its depth is 640 x 400 and its colour 640 x 480. Until a real
   unit answers, Find in 3D refuses the OAK (section 2.3). The D435f's was not read.
5. **Is the model's point the right place to read depth,** or a box's centre, or the median inside a
   model box (the mockup's own question 2)? A point is what ER 2 gives for "the red cube".
6. **Partly answered. How does the server know a frame is real?** Decided: a fake or simulated
   frame is refused `not_a_real_frame` unless `allow_test_frames` (section 2.1). Open: what the
   server reads to tell them apart. The reader's identity says which driver runs, and the fake and
   the phone simulator are drivers too. Not checked.
7. **Should the page upload the frame, or the reader serve it?** An upload makes the page encode a
   picture; a reader method keeps the page from handling pixels but changes `libs/sensor`.
8. **The MCAP conversion's writer** (later; W1a writes JSON lines): copy `Ledger`'s few lines into
   the Workshop, or move it to a place both may import? Moving it changes the boundary table.
9. **Decided (section 5): loopback only.** Open: the operator's confirmation.
10. **Which recording does a held frame belong to?** RFC-0054 splits by recording. A held frame has
    none; a Snapshot (CONTRACT: a run of role `snapshot`) might give one.
11. **"No objects in this frame" as a saved negative frame:** wanted for RFC-0054's 20 %?
12. **A second key for Score** (section 7), against the Workshop's own bookkeeping alone.
13. **Can LiteLLM answer the key's spend on request** (a key-info route), so the spend line has a
    window? Not read.
14. **Where does the shared scorer live,** so the Workshop's Score and RFC-0054's bench compute one
    way?
15. **Whether a frame with people may be saved to a dataset** is RFC-0054's question 2; until it is
    answered, no frame is saved without the tick.

## 11. Not verified

Read on 2026-12-25 and written without running anything of the Workshop or a gateway:

- **W1a's code on `w1-build` was not read for this revision;** the decided choices are the
  coordinator's message of 2026-12-25, not checked against that code. No other route here is built.
- **No test was written for any route here.** The sizes (8 held frames, 15 minutes, 4 MiB,
  13 of 25 valid pixels) are proposals, unmeasured.
- **The OAK's detection message.** From `oak_device.py` and `device.py`: `Box.distance_m` only;
  x and y are dropped in the driver. Not run on a device; the driver's own comments mark the units
  and the depth's alignment `CHECK`.
- **The D435f's driver** was not read for alignment, size or intrinsics.
- **`libs/modelgate`** was read (`gateway.py`, `keyfile.py`, `cache.py`, `registry.py`), and not run
  here. That `SealedCache` can be rebuilt per replay, and that LiteLLM returns `x-litellm-key-spend`
  on every reply, are from the code's own comments and not seen on a live key.
- **ER 2's cost** may be null; no call was made.
- **RFC-0054** was read on the `arm-plan` branch (proposed, not on `main`); its field names are its
  own guesses and may change.
- **The mockup** was read as source and notes; no browser run was repeated.
- **Not covered:** the page's design (the mockup's), the planning and language segments, a model in
  a robot's loop (ADR-0028 decision 6), and any automatic person detection.

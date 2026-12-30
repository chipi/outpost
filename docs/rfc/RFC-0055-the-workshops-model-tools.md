# RFC-0055: The Workshop's model tools

**Status:** Accepted by the operator, 2026-12-26, with all nine choices of section 7 as written.
**W1a (Compare) is built and on `main` (`2f7a1b5a`; reviewed at `450aa460`), with its test of
`POST frames` through the Observatory's mount, refused 403.** W1b (Find in 3D) is built and on `main`
(`62954282`; section 4), on fakes only. W1c (Label) and W1d (Score) moved to
[RFC-0056](RFC-0056-the-workshops-dataset-and-score.md): W1c is built and on `main` (`3a817b96`),
W1d is not built.
**Date:** 2026-12-25
**From:** the operator, 2026-12-25: approved the W1 mockup, round 2
([version 2](https://claude.ai/artifact/XyPeksa4Aga5J26b7NCsnZ)) and every recommendation in its
notes. [PRD-007](../prd/PRD-007-workshop.md) FR12 records what was decided.
**Builds on:** [RFC-0052](RFC-0052-the-model-gateway.md) (the calls, the call record, the key, the
people rule), [ADR-0044](../adr/ADR-0044-one-model-gateway-segmented-by-capability.md) (the gateway
and its egress review), [ADR-0005](../adr/ADR-0005-miniview-api-live-from-the-start.md) (one API:
the page draws, the server computes), [RFC-0042](RFC-0042-the-workshop.md) (the Workshop) and
[RFC-0053](RFC-0053-the-model-gateway-runner-and-host-side.md) (the host side).
**Amends:** RFC-0052 section 3, for the Workshop only (section 8 below).

## Summary

On a camera unit's page, a Workshop machine that has a gateway configured shows one "Ask a model"
button in the live view's toolbar. It opens a drawer that works on a held copy of one real frame.
W1a, Compare, shows what a cloud model finds beside what the camera's own detector found. W1b, Find
in 3D, reads the depth under the model's point and gives a position in metres. A machine without the
configuration shows nothing, and no route answers. Every number is computed on the server, and the
page draws.

This RFC describes W1a as it is built on `w1-build` and W1b as it is designed. Where the code and
the earlier design differ, it describes the code and says what differed.

## Terms used in this RFC

- **IoU:** intersection over union, the overlap of two boxes: the area they share divided by the
  area they cover together. 1 is the same box, 0 is no overlap.
- **OAK:** the OAK-D Lite camera. It runs a small object detector on its own chip.
- **D435f:** the Intel RealSense D435f depth camera. It has no detector of its own.
- **ER 2:** Gemini Robotics-ER 2, the cloud vision model the first calls go to.
- **LiteLLM:** the lab's proxy that holds the provider keys, caps each virtual key's spend and
  reports it in reply headers.
- **SealedCache:** the gateway library's read-only store of earlier answers, which a replay reads.
- **Camera's boxes:** what the OAK's own detector found on a frame, as the page showed them. One
  name for them throughout.
- **Held frame:** one frame the server keeps in memory, with the camera's boxes shown over it, so
  that the tools work on one picture that does not move.
- **Call record:** RFC-0052 section 2's record of one call to a model.
- **Registry:** the gateway library's `Registry` object, which lists the models it may ask. It is
  built in code from the `gateway` block (section 1). There is no registry file.
- **B2:** the arm plan's first experiment, a command that asks ER 2 about rendered frames.
- **B3:** the arm plan's step that gives the Workshop its route to the gateway. W1a is that step.

## What the operator decides

**Already theirs (2026-12-25).**

- The four tools W1a to W1d, optional: no gateway settings, no feature, not even a disabled button.
- One "Ask a model" button in the live view's toolbar. A drawer, closed by default and remembered
  per viewer; docked on the right of the live view on a desktop, a full-screen panel at 1,099 px and
  below. The live view and the camera's boxes are never changed.
- Real frames only for now, and the people tick before a frame is sent (RFC-0052 section 10).
- "Ask live again" on a replayed answer; a replay shows the original call's numbers, labelled; the
  aliases `robot-er2` and `robot-vlm`; the key's spend shown; several labels separated by commas;
  a calls drawer; the model's layer dashed, in the `--data-seen` colour.

**Accepted by the operator, 2026-12-26.** The nine choices of section 7, as written.

**Asked of them now.** For this RFC, the open questions of section 10. What is asked about W1c and
W1d (the dataset's location and the build order) is in RFC-0056.

## 1. The gateway block and the visibility signal

**Configured means the lab's installation file has a `gateway` block, and its key file passes a
mode check.** No environment variable carries any of it. This is built (`runfile.installation`, and
`modelask.ModelDesk.from_installation` in `apps/workshop`).

| Key | JSON type | Required | Meaning |
| --- | --- | --- | --- |
| `base_url` | string | yes | The LiteLLM proxy's OpenAI-compatible base. `runfile` checks only that it starts with `http://` or `https://`. The gateway library then accepts https, or http to a loopback, private or lab-network host. |
| `key_file` | string | yes | The absolute path (a leading `~` is allowed) of a mode-0600 file in env format that holds `LITELLM_API_KEY`. The key itself is never in the installation file. |
| `aliases` | object, non-empty | yes | `{model alias: coordinate convention}`. The convention is `"pixels"`, `"xy1000"` or `"yx1000"`: how that model states a point or a box. Example: `{"robot-er2": "yx1000", "robot-vlm": "xy1000"}`. |
| `allow_test_frames` | boolean | no, default `false` | A fake reader's frame may be held and sent as origin `sim` (section 2.1). |
| `stand_in` | boolean | no, default `false` | What answers at `base_url` is a test's fake: a perception run made with it is labelled `stand-in`, never `live` (2026-12-26). |
| `free` | list of aliases | no, default none | The models that cost nothing. LiteLLM sends no price for a model priced 0, and a reply with no price otherwise counts as 0.01 USD against a goal's spending limit. A goal's time still limits its pictures, and a goal with no time is refused on a free model (2026-12-30). |

`runfile` refuses any other key in the block, and checks its shape only. The Workshop checks the
base and the file. **What the Workshop needs and the block does not have** (proposed, not built;
the operator has not been asked about any of these names):

- The segments a model serves. As built, every alias is registered for both `vision.point` and
  `vision.detect`.
- Which alias is the default. As built, the first alias in the file.
- The image's longest side per model. As built, 2048 px for every model, a constant in `modelask.py`
  (`LONGEST_SIDE_PX`, marked there "proposed, unmeasured").
- The timeout. As built, 60 seconds for every model (`VISION_TIMEOUT_S`). The library's 20 seconds
  was set for a faster model.
- A Score cap and a Score key: none. Score shares the vision key (RFC-0056).

An alias's value is a string today, so a per-model setting needs an object form (open question 2).
The `gateway` block was accepted (decision 1). Its four key names were not listed in the nine and
are not separately confirmed (open question 1).

- **Rolling it out.** `runfile.installation` refuses an unknown key. Every program that reads the
  installation file (the Workshop, Mission Control, the host service) must be built with this
  `runfile` before any file gains `gateway`. An older one will not start.
- **Checked once, at the Workshop's start, and the key is not opened.** The Workshop checks with
  `os.stat` that `key_file` is absolute and is a regular file, mode 0600, owned by the server's user.
  FR12.1 says the key is read only when a call is made.
- **Not configured: nothing exists.**
  - With no `gateway` block, the feature is absent.
  - With a block whose key file fails the check, or that the library refuses, the feature is absent
    too, and the server prints `modelgate: not offered: <why>` once at start. It still starts.
  - Every route of section 2 then answers the `404 not_found` that an unknown path gets, and the
    unit's answer has no `model_tools`. A test holds both.
- **How the page learns it.** `GET /api/v1/units/{label}` gains one key, `model_tools`, only when the
  machine is configured and the unit has a colour stream (kind `image`). As built:

| Field | Type | Meaning |
| --- | --- | --- |
| `contract_version` | integer | 1 |
| `tools` | array of strings | `["compare"]` today |
| `timeout_s` | integer, seconds | 60 |
| `models` | array | one `{alias, segments, default, note}` per alias; `note` says how the model answers |
| `camera_detector` | boolean | true when the unit's sensor page provides detections (the OAK); false for the D435f |
| `score` | boolean | false until W1d is built |
| `frame_upload_limit_bytes` | integer | 4194304 |
| `spend` | object or null | `{key_spend_usd, key_max_budget_usd}` as the last reply reported it (decision 9) |

The drawer's open state is the page's own, per viewer (`localStorage`). The change is additive and
the Workshop's contract number stays 1.

## 2. The routes

All routes are under `/api/v1/units/{label}/model/`. The Status column gives the success code and
every error code the W1a code can return for that route. Every JSON error has the shape
`{error: {code, message}}`.

| Route | Tool | Status |
| --- | --- | --- |
| `POST frames` | W1a | 201. 400 `bad_request`; 403 `remote_model_calls_off`, `bad_origin`; 404 `not_found`; 409 `no_live_view`; 413 `too_large`; 415 `unsupported_media_type`; 422 `not_a_real_frame` |
| `POST ask` | W1a | 200, **also when the gateway gives a no-answer**. 400 `bad_request`; 403 `remote_model_calls_off`, `bad_origin`; 404 `not_found`, `no_such_frame`; 409 `people_not_confirmed`; 413 `too_large`; 415 `unsupported_media_type`; 422 `unknown_model`; 503 `key_unreadable` |
| `GET calls?frame=ID` | W1a | 200, with an empty list for an unknown or missing frame; the code returns no 400. 403 `remote_model_calls_off`; 404 `not_found` |
| `GET calls/{id}` | W1a | 200. 403 `remote_model_calls_off`; 404 `not_found`, `no_such_call` |
| `POST find3d` | W1b | 200, also on a gateway no-answer. 400 `bad_request`; 403 `remote_model_calls_off`, `bad_origin`; 404 `not_found`, `no_such_frame`; 409 `people_not_confirmed`, `no_depth`, `frames_not_paired`, `no_live_view`; 413 `too_large`; 415 `unsupported_media_type`; 422 `unknown_model`, `depth_not_aligned`, `intrinsics_unknown`, `point_outside_frame`; 502 `reader_unreachable`; 503 `key_unreadable` |

`not_found` is the answer for a Workshop that is not configured, for an unknown unit, and for a
unit with no colour stream. `bad_origin` is the Workshop's existing check that a POST's `Origin` is
its own.

**A gateway no-answer is HTTP 200.** The body is the gateway's no-answer, with `status:
"no_answer"` and one of RFC-0052's seven `reason`s: `timeout`, `over_budget`, `parse_failure`,
`cache_miss`, `refused`, `unavailable`, `goal_ended`. The route's own errors above are failures of
the request, before or around the call. The page reads `status`, not the HTTP code, to tell an
answer from a no-answer.

**Units.** Every box in this RFC is in **pixels of the held picture**, origin at the top-left, with
`x0, y0` the top-left corner and `x1, y1` the bottom-right corner. A point is `x, y` in the same
pixels. Nothing is a fraction. The reader publishes the camera's boxes as fractions of the image;
the page converts them to pixels before it uploads them.

### 2.1 Hold a frame (`POST frames`)

The Workshop's server does not otherwise see a frame: the viewer reads the reader's browser face
directly. So the page uploads the picture it is showing and the camera's boxes it is showing over
it. The pair that the person saw is the pair held. The body limit for this route is 4 MiB. Every
other route keeps 1 MiB.

| Field | JSON type | Unit | Required | Meaning |
| --- | --- | --- | --- | --- |
| `encoding` | string | none | yes | `"jpeg"` only; a PNG is refused |
| `width`, `height` | integer | pixels | yes | must equal the JPEG's own size |
| `data` | string | base64 | yes | the JPEG |
| `captured_at_ns` | integer | nanoseconds, wall clock | yes | 0 or more |
| `camera_boxes` | array or `null` | see below | no | `null` or absent means "not seen" |

A camera box is `{label (string), confidence (number or null), distance_m (number or null,
metres), x0, y0, x1, y1 (numbers, pixels)}`. At most 200 are taken. If the unit's sensor page does
not provide detections, the boxes are ignored and held as `null`.

**`201` answer:** `{frame: {id, sha256, width, height, captured_at_ns, held_at_ns, origin},
expires_at_ns, camera: {detector, boxes}}`. `id` is a string, `sha256` the hex of the JPEG's bytes,
`origin` is `"real"` or `"sim"`, and the times are nanoseconds. `camera.detector` says whether the
unit has a detector. `camera.boxes` is `null` or a list of `{label, confidence, distance_m, box:
{x0, y0, x1, y1}}`.

- **`camera.boxes` is `null` when the page has no boxes for that frame, and then `compare` is
  `null`.** An empty list means the detector saw nothing, which is a different statement.
- **The server sets `origin`, never the body.** The reader that has the unit says what device it is.
  A fake reader's frame is refused `422 not_a_real_frame`, unless the installation sets
  `gateway.allow_test_frames`. Then its origin is `"sim"`, never `"real"`, and it needs no people
  tick (RFC-0052).
- **As built, only the fake driver is recognised** (`is_fake_device`: the identity names the maker
  `Fake`, or an SDK starting with `fake`). Another stand-in, such as a phone simulator, is not
  recognised and would count as real (open question 4).
- **Held in memory:** at most 8 frames in the Workshop, each for 15 minutes (`HELD_MAX`,
  `HELD_TTL_S`, both proposed and unmeasured). An expired or unknown id is `404 no_such_frame` on the
  ask. Nothing is written to disk.
- **Size.** A 640 x 480 JPEG is typically about 60 KB; that figure is not measured. A 640 x 400
  depth image of 16-bit values is 512,000 bytes, about 683 KB in base64. The two together are about
  763 KB, under 1 MiB. The 4 MiB limit also has room for a 1080p JPEG, which the 2048 px limit
  allows.
- **The page encodes the picture it shows** (a canvas to JPEG). That is a copy, not a computed fact.
  Open question 5 asks whether the reader should serve the frame instead.
- **Depth is not uploaded in W1a.** The built body has no depth field, and an extra field is
  ignored. W1b adds it (section 4).

### 2.2 Ask (`POST ask`)

| Field | JSON type | Unit | Required | Meaning |
| --- | --- | --- | --- | --- |
| `frame` | string | none | yes | a held frame's id |
| `segment` | string | none | yes | `"vision.point"` or `"vision.detect"` |
| `labels` | array of strings | none | yes | 1 to 50 non-empty strings of at most 200 characters each; `["*"]` means "all objects" and must be alone |
| `mode` | string | none | no, default `"live"` | `"live"` or `"replay"` |
| `people_checked` | boolean | none | yes | the operator's tick; required even for a `"sim"` frame |
| `model` | string | none | no | an alias of the `gateway` block; the first alias if absent |

The limits of 50 labels and 200 characters are in the W1a code (`MAX_LABELS`,
`MAX_LABEL_CHARS`). They are proposed and have no other source. The page splits the question box
on commas. `max_items` is not sent, so the gateway's default applies.

**What the server does, in order.**

1. It checks the body (400), the alias (422) and the held frame (404).
2. A real frame without `people_checked: true` is `409 people_not_confirmed`, and nothing is sent.
   The tick belongs to the ask. It is not stored with the held frame. A replay of a real frame needs
   it too.
3. A live ask reads the key file with `read_key_file(path, var="LITELLM_API_KEY")` and drops the key
   after the call. A key file that no longer passes is `503 key_unreadable`, and its message never
   holds the key. A replay reads no key.
4. It builds the RFC-0052 frame from the held one (its id, its origin and, for a real frame,
   `people_checked: true`), calls `Gateway.call`, writes the call record (section 5), and answers.

**Answer (200):** the gateway's answer or no-answer as it is, and beside it:

| Field | Type | Meaning |
| --- | --- | --- |
| `call_id` | string | `<request_sha256>-<started_at_ns>`. A live call and its later replay have the same `request_sha256` and different `started_at_ns`, so their ids differ. |
| `recorded` | boolean | false when the record could not be written |
| `warning` | string or null | why, when `recorded` is false |
| `cost_usd` | number or null | the call's cost as LiteLLM reported it; null when it did not |
| `spend` | object or null | `{key_spend_usd, key_max_budget_usd}` from the last reply; null before any call |
| `original` | object or null | on a replay that answered: `{latency_ms, tokens_in, tokens_out, cost_usd, started_at_ns}` of the live call it was recorded from |
| `compare` | object or null | section 3; null for a no-answer, a unit with no detector, or `camera.boxes` null |
| `what_was_sent` | object | `{segment, labels, model, frame, origin, people_checked, image_bytes}` |

- **A failed append after a paid call does not lose the answer.** The route returns it with
  `recorded: false` and a `warning`. The call was made and paid for either way.
- **Ask again and Ask live again.** The page's first ask is `mode: "live"`. "Ask again" on an answer
  sends `"replay"`: the gateway answers from earlier records and makes no call. "Ask live again"
  on a replayed answer sends `"live"`: a new call and a new record. A replay with nothing to
  replay is the gateway's `cache_miss`, and the page says so.
- **Replay (decision 8).** A replay is answered from the earliest live answer with the same request
  key in `calls.jsonl`. It needs a held frame to ask with. A frame is held for 15 minutes at most, so
  a replay after that finds no frame (`404 no_such_frame`). The key is the gateway's
  `request_sha256`: the same picture, question and model, whenever and wherever asked.
- **The timeout is 60 seconds,** and the HTTP request waits for the call.
- **The no-answer ladder** is RFC-0052's seven reasons, returned unchanged with `detail`. The page
  decides the tone. No overlay is drawn from a no-answer, and the server never returns an earlier
  answer in its place.

### 2.3 The calls

`GET calls?frame=ID` answers `{frame, calls: [{id, at_ns, model, asked: {segment, labels}, mode,
status, reason, latency_ms, n_items, cost_usd}]}`: every call on the held frame, failed and
replayed ones too. `mode` is `"live"` or `"replay"`, so the list tells a call from its replay.

`GET calls/{id}` takes a `call_id` and answers `{id, unit, frame_id, asked, record}`, the call
record as written. An earlier design keyed it by `request_sha256` alone. That could not tell a live
call from its replay, and it was wrong.

## 3. Compare (W1a): agreement with the camera's boxes

The server computes it, as a greedy match in the model's own order (decision 7).

- A model box takes the unused camera box it overlaps most, at IoU 0.5 or more (inclusive).
- A model point takes the smallest unused camera box that contains it.
- Each camera box is taken at most once.
- Each match carries `same_label`: whether the two labels are equal after trimming and lower-casing.
  It is reported and never required. A match across labels is still a match.

`compare` is `{matched: [{item, camera, same_label}], only_camera: [camera box], only_model: [item],
rows: [{item, camera, same_label}]}`. `rows` has one entry per model item, in the model's order,
with `camera` null when unmatched. An `item` is the gateway's: a `label`, then `x, y` or a `box` in
pixels. A `camera` is `{label, confidence, distance_m, box}` as in section 2.1. On the D435f, which
has no detector, `compare` is `null` and the page says the camera has none of its own.

## 4. Find in 3D (W1b)

**Built (2026-12-26, branch `w1b-build`, not merged; tested on fakes, never on a real device).** Where
the code differs from the design below:

- **The body of `POST find3d` is `{frame, label, model?, mode?, people_checked}`, not an `item`.** The
  route asks `vision.point` for the one label itself, so the people rule, the record and the replay
  of section 5 apply to it, and uses the model's first point. `label` is one object (no comma, not
  an asterisk).
- **The reader's own statement of alignment is `device.capabilities`' `align.depth_to_color`** (`device`
  or `host`; the vocabulary term already existed). Without it the route is `422 depth_not_aligned`
  though the sizes agree. No driver declares it but the fake: the OAK's is a test-held absence (it
  asks for alignment and has not run), the D435f's is unread. **So today Find in 3D works on the fake
  only, and refuses the OAK (sizes 640 x 400 and 640 x 480, and alignment not declared) and the D435f
  (alignment not declared).**
- **The intrinsics are `calibration.read`'s `calibration.color`** (`width, height, fx, fy, cx, cy`),
  which the fake and the realsense driver publish and the OAK does not (its `calibration` is depthai's
  EEPROM JSON; its per-stream intrinsics are only on the browser face). Absent, or for another size
  than the held picture: `422 intrinsics_unknown`. Open question 3 is answered by this, and the OAK
  half of it is a gap.
- **The OAK driver is unchanged: a box has a distance, not a position.** It reads
  `spatialCoordinates.z` only. A full position per box comes later, on a sibling channel
  (`foxglove.SceneUpdate`, one entity per box, the label and the confidence in metadata), after a
  check on a real OAK of depthai's frame and the sign of its y axis. Carrying coordinates in the
  label text was tried and removed. Open question 8 is answered: not yet.
- **A patch of depth comes back as a list of 25 booleans** (which pixels were valid) so the page draws
  the 5 x 5 without computing. The point is read at pixel `floor(x), floor(y)`; the projection uses
  the point's own sub-pixel `u, v`. A pixel outside the image counts as not valid.
- **The camera's row** is the smallest camera box that holds the point, with its distance and the
  difference in centimetres between the model's z and that distance (z only). A camera box with no
  distance is "not compared", never a zero.
- **"Median" is the median of the valid pixels, the mean of the two middle values when their
  count is even.**
- **The depth and the colour frame must be of the same moment.** The page sends both frames' device
  capture times; the server refuses `409 frames_not_paired` when they differ by more than one frame
  interval (the slower stream's, from the reader's `streams.list` rates, else 100 ms; the answer says
  which) plus 1 ms for timestamp rounding, or when either time is missing.
- **The refusal is told before Ask.** `model_tools.find3d` is `{available, code, why}` from the
  reader's own statements when the unit is read (offered sizes, alignment, intrinsics); the tab shows
  `why` and disables Ask. The route refuses on the same rule as a second check.
- **A model point outside the picture** (the gateway allows 1000 on the 0 to 1000 scale, which is
  one past the last pixel) is `422 point_outside_frame` after the call, which is recorded; no pixel
  is clamped.
- **Size limits.** A depth image has at most `DEPTH_MAX_PIXELS` (1280 x 800) pixels; the frames
  route's 4 MiB holds it with the JPEG, and a larger body is `413 too_large`, which the page says
  in plain words.
- Tests: `apps/workshop/tests/test_find3d.py`, `test_workshop_pages.py` (`find3d_checks`),
  `test_viewer_extras_page.py`.

Not built: a measured value for the 13-of-25 rule, lens distortion, the OAK end to end.

The design as first written:

ADR-0005: the page computes nothing. The server does the whole of this.

- **Depth is uploaded with the frame.** `POST frames` gains `depth: {encoding: "16UC1", width,
  height, data (base64), scale_m_per_unit?}`. The route's limit already has room (section 2.1).
- **Body of `POST find3d`:** `{frame (string), item: {label, x, y}}`, the model's point in pixels. A
  box uses its centre. Open question 6 asks about the median depth inside a box.
- **The depth read.** The server takes the 5 x 5 patch of pixels centred on the point, keeps the
  valid pixels (those above 0), and takes their **median**. Fewer than 13 of the 25 valid (proposed,
  unmeasured) is a hole: the answer is `{state: "hole", valid, patch}`, with no depth and no
  position. No number is invented.
- **The projection.** With the median depth `z` in metres and the colour stream's intrinsics `fx, fy,
  cx, cy` (pixels): `X = (u - cx) z / fx`, `Y = (v - cy) z / fy`, `Z = z`. The axes are x right, y
  down and z forward, in the camera's frame. The distance is `sqrt(X² + Y² + Z²)`.
- **Where the intrinsics come from.** A camera unit has no robot profile. The numbers are the
  camera's own calibration, which its reader publishes per stream. The OAK's are the calibration
  handler's `getCameraIntrinsics` at the stream's size. The server reads them from the reader at the
  request. Which reader method it asks is not checked (open question 3). Distortion is ignored, and
  the error this causes away from the centre is not measured.
- **Alignment is required, and may not hold.** The depth is read at the colour pixel's index only if
  it is aligned to the colour camera and has the same size. The OAK driver asks for alignment
  (`setDepthAlign(CAM_A)`) and marks it `CHECK`: it has not run on a device. Its depth is 640 x 400
  and its colour 640 x 480 (`DEPTH_SIZE`, `COLOR_SIZE` in `oak_device.py`).
  - Until a real unit shows what the aligned depth covers, the server refuses a held frame whose
    depth and colour sizes differ: `422 depth_not_aligned`, with both sizes. It never scales an
    index.
  - On the OAK as built, Find in 3D therefore answers that refusal until open question 7 is answered.
- **The camera's own position for the matched box.** The reader's detections carry a distance only.
  The driver reads `spatialCoordinates.z` and drops x and y (`oak_device.py`, `_detection_set`), so
  the "device" row is a distance along the axis, not a position. The comparison with the model's
  point is the difference along the axis, in centimetres, against `Z`, not against the distance.

## 5. The records

- **Every call is recorded, failed ones too** (FR12.3): a live call, a replay, a `refused`, a
  `cache_miss`. No key, no header and no picture is in a record. `request.frame` holds the size only,
  and `image_sha256` ties a record to a held frame.
- **Where (built).** `<state>/calls/calls.jsonl`, with `<state>` the Workshop's state folder
  (`runfile.layout.workshop`). The file is mode 0600 and the folder 0700.
- **Format (built, decision 5): JSON lines, one line per call.** A line is `{id, unit, frame_id,
  at_ns, asked: {segment, labels}, record}`, `record` being the gateway's call record as
  `Gateway.call` returned it.
  - **Why JSON lines, not MCAP.** The calls drawer reads a record at the request, and an MCAP file
    that is still open cannot be read until it is finished. A conversion to the `outpost.ModelCall`
    stream comes later (RFC-0052 section 2.1, as `modelgate serve`'s ledger writes it). It is not
    part of W1a.
  - **A line cut short by a crash** is ended with a newline before the next append. A line that does
    not parse is skipped when the file is read. As built, the repair happens at the next append, not
    when the file is opened.
  - The file is read whole at each request. Nothing is cached.
- **A record is not a run.** RFC-0052 section 2.1 merges a call record into an official run only for
  a recorded goal. A Workshop call belongs to no goal and goes into no run.

## 6. Egress, and who may call

**Egress is new for the Workshop.** Today its server answers a loopback `Host` only and calls the
loopback readers and the Observatory. With these routes it makes outbound calls to `gateway.base_url`
and holds a key. ADR-0044 names this as a second trust boundary, in the Workshop's server.
RFC-0052's "Review needed" asks that it be accepted before B3. This RFC states what changes. It does
not accept it.

- **What leaves the machine:** one image per call (the held colour frame), the labels, the segment
  and the alias. Not the depth image, the unit's label, the serial, the installation or the camera's
  boxes.
- **The image limit (decision 6):** a longest side of 2048 px for the Workshop's models. A larger
  image is `refused` by the gateway and never resized. RFC-0052's default of 1,024 px would refuse
  a camera's 1080p colour frame. As built it is one constant for every model, not a per-model
  setting. 4 MB is the library's default byte limit.
- **The people rule** is RFC-0052 section 10, the operator's rule of 2026-12-25. A frame showing
  people is never sent. For now the operator ticks "No people in this frame" before a real frame is
  sent, and there is no automatic person detection. The server checks the tick (section 2.2), and
  the gateway checks `people_checked` again.
- **The key** is read per live call and passed as an argument. The library's redaction keeps it out
  of every record and every error text.
- **No navigator or robot is involved.** No result of these tools reaches a navigator, a profile or
  a run (FR12). ADR-0022 is not touched: the Workshop is not a navigator.

**Not through the Observatory's mount (decision 3).** Every model route, `GET` included, answers a
request that reached the Workshop directly, and refuses one that came through the Observatory's
`/workshop/` mount with `403 remote_model_calls_off`, token or not.

- **How the server tells.** In `server.py`, `Handler._remote()` is true when the request carries an
  `X-Forwarded-Host` header, whatever its value, or an `X-Workshop-Token` header. A request with
  neither is local. The check covers any path under `/api/v1/units/<label>/model/`, whatever the
  method.
- **Why the value is not read.** The Observatory's mount sets `X-Forwarded-Host` to the browser's
  `Host` on everything it forwards (`apps/observatory/src/observatory/server.py`, `_forward`). A
  browser at `127.0.0.1:8070`, local or at the end of a tunnel, would send a loopback value and look
  local if the value were read. So a browser that comes through the mount is refused, on this
  machine too. The Workshop's token header marks a request as coming from outside as well.
- **What a direct request is.** The Workshop binds a loopback address only, so a request with neither
  header came from this machine: a script, or a page served from the Workshop's own port. The
  Observatory's `/workshop/` pages therefore do not offer the tool; the Workshop's own port does.
- **The spend line** is dropped from a unit's answer for any request that `_remote()` marks, because
  what the key has spent is the machine's own.
- **Tests, at `450aa460`.**
  - `apps/workshop/tests/test_model_ask.py` sends the exact headers the mount sends. It expects 403
    for `X-Forwarded-Host: 127.0.0.1:8070`, for `X-Forwarded-Host: localhost` and for an
    `X-Workshop-Token` alone, on all four routes. It expects 200 with neither header. It also expects
    no `spend` in the unit's answer for a remote host and for `127.0.0.1:8070`.
  - `apps/workshop/tests/test_workshop_pages.py` (`ask_model_checks`) starts a real `observatory
    serve` with `OBSERVATORY_WORKSHOP` set to the Workshop and sends plain HTTP requests to it from
    `127.0.0.1` (`urllib`, not a browser). `GET calls?frame=x`, `GET calls/x` and `POST ask` with
    `{}` through the mount are each `403 remote_model_calls_off`, and the unit's answer through the
    mount has no `spend`. The same `GET calls` on the Workshop's own port answers.
  - **Not covered by either:** `POST frames` is not sent through the mount, and no browser is driven
    through it.

## 7. The nine choices of the W1a code

These nine are what the W1a code does. They were accepted by the operator, 2026-12-26, as written.

1. **The gateway settings are a `gateway` block in the installation file.** You configure the
   Workshop in the lab's one file. An image built before this change refuses a file that has the
   block until it is rebuilt.
2. **The page uploads the frame and the camera's boxes.** The answer is compared with the very boxes
   you saw. No boxes means "not seen", never "none found".
3. **The model routes answer a direct request only, never one through the Observatory's mount.**
   The tool works on the Workshop's own port. Someone viewing the Workshop through the Observatory,
   on this machine or another, sees the page without the tool and cannot spend money or read what
   was asked.
4. **A frame from a fake reader is refused unless the installation allows test frames.** A demo
   frame never passes as a real one. With the switch on, it is marked simulated.
5. **Calls are kept as JSON lines in `<state>/calls/calls.jsonl`.** The calls drawer can read them
   at once. MCAP waits.
6. **A picture may be 2048 px on its longest side.** A 1080p camera frame is accepted. A larger one
   is refused and never shrunk.
7. **Agreement is a greedy match,** at IoU 0.5 for boxes and point-in-smallest-box for points, each
   camera box used once, with `same_label` shown. Its count can differ from a best-overall
   assignment.
8. **A replay comes from the earliest live answer to the same question,** and needs the frame still
   held (15 minutes). After that, ask live again.
9. **The key's spend is the last reply's,** held in memory, the same for every unit, null before
   the first call. A restart forgets it.

Also in the code, and not in the nine: the 60 s timeout, the 50-label and 200-character
limits, at most 8 held frames for 15 minutes, and at most 200 camera boxes. All are constants in
`modelask.py`, proposed and unmeasured.

The spend is `{key_spend_usd, key_max_budget_usd}`. The page's line says "as LiteLLM last reported
it". The answer carries no time for it, though PRD-007 asks for one. Adding the time is proposed and
not built.

## 8. What changes elsewhere

- **This RFC amends RFC-0052 section 3, for the Workshop only.** RFC-0052 names the key file's path
  in an environment variable, `OUTPOST_MODELGATE_KEY_FILE_<SEGMENT>`. **For the Workshop, the key
  file's path is `gateway.key_file` in the installation file, and no environment variable carries
  it.** The Workshop reads it with `read_key_file(path, var="LITELLM_API_KEY")`. The file is in env
  format, and `var` names the line to read. The other callers (the experiment's command,
  the proxy) are unchanged. **The perception process** also takes its gateway from the
  installation's `gateway` block (2026-12-26, RFC-0053 3.3): the host service reads the block and
  gives the process `base_url`, the alias the robot's profile names (`sensors.perception.model`,
  2026-12-26: not the first alias) and `key_file` as `OUTPOST_MODELGATE_KEY_FILE_VISION`, a path.
- **One key per segment holds.** The Workshop holds one key file, for the vision segment. Score
  runs use the same key (RFC-0056 section 4), so there is no exception to RFC-0052's rule.
- **`CONTRACT.md`** (built on the branch): the routes, `model_tools`, the 403 for a remote caller.
  Still to change: the provenance label **model** and the changed label list (PRD-007).
- **`libs/web/provenance.js`** gains the **model** label. Not built.
- **`scripts/check_boundaries.py`:** `ALLOWED["outpost_workshop"]` gains `outpost_modelgate`.
  Built on the branch.
- **Deploy order (the operator's step).** Every image that reads the installation file (Mission
  Control, the Observatory, the Workshop) is rebuilt and deployed, and the host services are
  restarted on the new `runfile`, before any installation file gains `gateway`. An older program
  refuses the unknown key and will not start.
- **The deploy:** the container needs a read-only mount of the key file and a read-write state
  folder for `calls/`. The Workshop's compose file is the operator's to change.

## 9. What is built in which order

Each step ends with its tests and a run on the fake reader. None is run on a real OAK before the
operator's go.

1. **W1a, built on `w1-build`, not merged.**
   - The `gateway` block and the check at start; the absent state and its test (every route `404`,
     no field).
   - `frames`, `ask` and `calls`; the calls file; the people checks; Compare; `model_tools`.
   - The drawer, the held frame, the two layers, the calls drawer and the spend line.
   - Tests in `apps/workshop/tests/test_model_ask.py` and `test_workshop_pages.py`. They were not
     run for this RFC.
   - Open before it merges: no test sends `POST frames` through the mount (section 6). RFC-0052's
     contract 1 also freezes only when B2 and this first use have both run against it.
2. **W1b, Find in 3D (built on `w1b-build`, section 4).** The depth in `frames`, `find3d`, and the
   refusal when the sizes differ. It
   waits for open questions 3 and 7, or ships first on the D435f, whose alignment is also unread.
3. **W1c and W1d** are RFC-0056's.

## 10. Open questions

1. **The gateway block's inner key names.** `base_url`, `key_file`, `aliases` and
   `allow_test_frames` are in the W1a code. The block itself was accepted (decision 1); these four
   names were not listed in the nine.
2. **How a model gets its own settings.** An alias's value is a string, so a per-model longest side,
   timeout or segment list needs an object form. Not built, and the operator has not been asked.
3. **Which reader method gives the intrinsics,** and are they the stream's size or the sensor's?
   Not read.
4. **How does the server tell a real device from every stand-in?** As built, only the fake driver is
   recognised. The reader's identity names its driver, and a phone simulator is also a driver. Not
   checked.
5. **Should the page upload the frame, or should the reader serve it?** An upload makes the page
   encode a picture. A reader method keeps the page from handling pixels but changes `libs/sensor`.
6. **Is the model's point the right place to read depth,** or a box's centre, or the median depth
   inside a model box (the mockup's own question 2)? A point is what ER 2 gives for "the red cube".
7. **Is the OAK's depth aligned to colour, and what does it cover?** Its depth is 640 x 400 and its
   colour 640 x 480. Until a real unit answers, Find in 3D refuses the OAK. The D435f's was not read.
8. **Does the OAK's detection need x and y?** The driver drops them (section 4). Keeping them is a
   change in `libs/sensor`.

## 11. Not verified

Read on 2026-12-25. Nothing here was run.

- **W1a was read from `w1-build` at `450aa460`:** `modelask.py`, `api.py`, `server.py`, `cli.py`,
  `askmodel.js`, `runfile`'s `installation.py`, `CONTRACT.md`'s model row, and the tests named in
  section 6 and by name in `test_model_ask.py`. No test was run, and the page was not opened.
- **The docstring of `modelask.py`** says open question 4 is "answered in part", and the code
  recognises the fake driver only. Section 2.1 says the same.
- **The OAK's detection message** is from `oak_device.py` and `device.py`: a distance only. The driver
  marks the units and the depth alignment `CHECK` and has not run on a device.
- **The D435f's driver** was not read for alignment, size or intrinsics.
- **LiteLLM's spend headers** and `SealedCache` are from the library's code, not seen on a live key.
- **The Observatory's forwarding** was read in `apps/observatory/src/observatory/server.py`
  (`_forward` and its caller), and the page test that goes through it, at `450aa460`. Neither was run.
- **The mockup** was read as source and notes. The 1,099 px breakpoint is the mockup's, and the
  drawer's stylesheet uses `max-width: 1099.98px`.
- **Not covered:** W1c and W1d (RFC-0056), the page's design (the mockup's), the planning and
  language segments, a model in a robot's loop (ADR-0028 decision 6), and any automatic person
  detection.

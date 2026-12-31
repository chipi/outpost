# RFC-0052: The model gateway

**Status:** Accepted by the operator, 2026-12-25 (in the computer vision session's chat), with
ADR-0044, RFC-0053 and the ADR-0028 amendment. Built in part: `libs/modelgate` (the library),
`libs/modelgate-serve` and the `outpost.ModelCall` schema are on `main`. Which of the RFC's other parts
are built was not checked at this revision. The Workshop's first use is RFC-0055 (W1a, on the
unmerged branch `w1-build`).
**Date:** 2026-12-25
**From:** the operator, 2026-12-25: "a generic gateway and then segments per capability inside",
with Gemini Robotics-ER 2 the first model in it. Their answers in [the arm
plan](../wip/ARM-PLAN.md) ("Decided"):

- Q11 (may a cloud model be used, and what data may leave the lab?): yes; simulator frames, and
  recorded real frames and run text on Google's paid tier only. Amended the same day: every key
  is a paid-tier key, there is no free key.
- Q12a (what route does the gateway use?): the homelab's LiteLLM, plus a native adapter for ER 2.
- Q12b (what happens to Mission Control's existing LLM planner?): it moves onto the gateway; no
  exemption.
- Q13b (budget, key handling, where call records are written?): $5 per segment key, minted by the
  operator; the key in a file whose path alone is in the environment; the calling process writes
  each call's record.

**Builds on:** [ADR-0044](../adr/ADR-0044-one-model-gateway-segmented-by-capability.md) (the
decision this RFC carries out), [ADR-0022](../adr/ADR-0022-the-truth-rule.md) (the truth rule and
its amendment of 2026-12-17), [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) (a model is
its checksum; simulator only), [ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) (the camera
socket and the sensor channels), [the gateway's draft pages](../wip/ARM-MODELGATE.md).

This RFC gives the gateway's contracts. Sections 1 to 3 are the three interfaces other sessions
code against; they are written first and change only by a new `contract_version`. Sections 4 on
are the rest.

## What the operator decides

- **Accepted 2026-12-25:** this RFC, ADR-0044, RFC-0053 and the ADR-0028 amendment.
- **Decided 2026-12-25, for the operator to confirm in the RFC's acceptance:**
  - **Who reads a key.** Each caller reads only its own segment's key file: the perception
    process, the Workshop's server, the experiment's command and the proxy. No navigator gets a
    key; no key is in the repository or in an environment variable (the environment carries only
    the path). This supersedes Q13b's "read only by the perception process".
  - **The key.** One paid-tier key per segment, for every frame, simulated or real. There is no
    free-tier key, so no input is used to improve Google's products. The cap is $5 per key to
    start; the operator mints it.
  - **The people rule.** A frame showing people is never sent to a cloud model. For now the
    Workshop asks the operator to confirm "no people in this frame" before a real frame is sent;
    there is no automatic person detection. A real frame sent without that confirmation is
    `refused`.
- **Poses or joint angles** from the planning segment (Q13c; recommended: tool poses), and whether
  the planning request carries the camera model (section 12, question 5).
- **The names** `OUTPOST_MODELGATE_KEY_FILE_<SEGMENT>` and the sensor name `perception`, which are
  proposals (sections 2.1 and 3).

## Terms used in this RFC

- **Perception process:** a program of the host service (the part of the lab that starts a
  simulator and a robot's programs) that sits between a camera and a model. A navigator asks it
  as it would ask a sensor, over a socket; it holds the model's key and is the only way a
  navigator reaches a model.
- **Proxy:** `modelgate serve`, an HTTP server in `libs/modelgate` that Mission Control calls
  instead of a provider; a compose service beside Mission Control (section 12).
- **H1:** the arm plan's step that hands the runner a sensor-style recording to merge into a run.
- **B1 to B5:** the arm plan's gateway steps: B1 the library, B2 the first experiment's commands,
  B3 the Workshop's route, B4 the perception process, B5 the planning segment.
- **Track C:** the navigator v2 plan's track that uses Gemini for the LEGO robots.
- **OAK:** the OAK-D Lite camera, which runs a detector on the device.
- **TruthCopy:** the runner's class that writes the official run and merges a sensor
  recording into it (`libs/runfile/src/runfile/truthcopy.py`).
- **`PART_LAG_S`:** 1 s, how long the merge holds the payload's records so that a recording that
  reaches it late still lands in time order (`truthcopy.py`).
- **`reader_routes`:** the host service's setting that gives the referee the sockets of the
  robot's sensor programs.
- **Referee:** the runner's program that gives a navigator its goal and judges the run
  (`outpost-runner referee`).

## 1. Request and answer, per segment call

Every call is one JSON object in and one out. Both carry `contract_version`, one integer, 1 here.
**Nothing has been built or shipped against `contract_version` 1, so `goal_ended` and
`language.goals`, added after RFC-0053 cited these interfaces, stay in 1. Contract 1 is frozen when
the first experiment's table (B2) and the Workshop's first use (W1) have both run against it; any
addition after that moves it to 2** (the advisor's review of the build plan, 2026-12-25: no consumer
has run against it yet). A reader refuses any value but the one it was built for. Any change to a
frozen field, a reason or a closed list takes a new value, additive or not, so adding a reason is a
new `contract_version`; the contract has no minor number. Segments and what this RFC freezes:

| Segment | Frozen here | Provisional, fields not defined here |
| --- | --- | --- |
| `vision` | `vision.point`, `vision.detect` | `vision.describe`; `vision.segment`, for a model that has it |
| `planning` | `planning.propose` | none |
| `language` | none: deferred (section 8) | `language.goals`: text in, goal specs out, for Mission Control's `LlmPlanner`, with its own key and budget (section 12); the rest of the segment |

A provisional call has no frozen request or answer: its fields are written when a consumer needs
it, and a caller must not code against them until then. A provisional call is outside the
`contract_version` rule until it is frozen.

Conventions that hold for every segment:

- **Pixel coordinates.** The origin is the frame's top-left corner, `x` to the right, `y`
  downward, in the frame's own width and height; floats are allowed. A model's adapter converts
  its own convention and keeps the raw answer in the call record. For Gemini Robotics-ER 2 a point
  is `[y, x]` normalised to 0 to 1000 (Google's robotics overview, read 2026-12-25, as quoted in
  [the experiment page](../wip/ARM-GEMINI-EXPERIMENT.md) section 1); that becomes pixels.
- **Encoding and size.** JPEG or PNG. The registry sets a longest side and a byte limit per
  model; the default is 1,024 px and 4 MB (proposed, unmeasured; to be checked against each
  model's page). An image over the limit is a `refused` answer, never a silent resize.
- **Labels.** Free lowercase text from the model, matched by the caller against the labels it
  asked for; an unknown label is kept as given.
- **Confidence** is optional and `null` when the model gives none. ER 2 gives none: the
  experiment page says so, and that was not rechecked against Google's page.

**Frame**, a field of every vision and planning request:

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `id` | string | yes | none | the camera server (a counter and the sensor's name) |
| `width`, `height` | integer | yes | px | the camera server |
| `encoding` | `"jpeg"` or `"png"` | yes | none | the camera server |
| `data` | string, base64 | yes | none | the camera server |
| `captured_at_ns` | integer | yes | ns, wall clock | the camera server |
| `origin` | `"sim"`, `"recorded"` or `"real"` | yes | none | the camera server |
| `people_checked` | boolean | required `true` when `origin` is `"recorded"` or `"real"`; absent for `"sim"` | none | the Workshop, from the operator's confirmation "no people in this frame" |

`captured_at_ns` is echoed in the answer, so a late answer pairs with the state at capture and
not with the state when it arrived. A frame of origin `recorded` or `real` shows the real world:
it is sent only when `people_checked` is `true`, and otherwise the call is `refused` with the
reason in `detail` (the people rule, section 10). A simulated frame needs no confirmation.
ADR-0028 decision 6 refuses a remote model in a real run, so `real` is for recorded real frames
in a simulator-side evaluation, never for a robot's loop.

**`vision.point` and `vision.detect` request:**

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `contract_version` | integer | yes | none | the caller |
| `segment` | `"vision.point"` or `"vision.detect"` | yes | none | the caller |
| `frame` | frame | yes | none | the caller |
| `query.labels` | list of strings, at least one, or `["*"]` | yes | none | the goal or the profile, never the scene |
| `query.max_items` | integer, 1 to 50 | no (default 10, proposed) | count | the caller |
| `model` | string, a registry alias | no (default: the segment's default in the registry) | none | the caller |
| `mode` | `"live"` or `"replay"` | no (default `"live"`) | none | the caller |

**Who picks.** The caller picks `model` and `mode`; the registry supplies the default model. A
replay evaluation sets `mode` to `"replay"`; a live caller leaves it.

**`["*"]` means every object the model sees.** It must be the only label. The adapter sends no
label list: its prompt asks for every distinct object it can see, and the labels in the answer are
whatever the model gives. With one or more named labels the prompt asks for those only.

**Vision answer** (`status` is `"answer"`):

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `contract_version`, `segment`, `status` | integer, string, string | yes | none | the gateway |
| `frame_id` | string | yes | none | echoed from the request |
| `captured_at_ns` | integer | yes | ns, wall clock | echoed from the request's frame |
| `model` | string, the registry alias | yes | none | the gateway |
| `items[].label` | string | yes | none | the model |
| `items[].x`, `items[].y` (point) | number | yes | px | the model, converted by its adapter |
| `items[].box.x0`, `y0`, `x1`, `y1` (detect) | number | yes | px | the model, converted |
| `items[].confidence` | number 0 to 1, or `null` | no | none | the model |
| `call` | the call summary of section 2 | yes | none | the gateway |

An empty `items` list is a normal answer: the model looked and found nothing. It is not a
`no_answer` (section 1.1).

`vision.describe` (provisional) would answer `{"text": "..."}` in place of `items`.

```json
{"contract_version": 1, "segment": "vision.point", "model": "er2", "mode": "live",
 "frame": {"id": "cam0-000123", "width": 640, "height": 480, "encoding": "jpeg",
           "data": "<base64>", "captured_at_ns": 1798199998000000000, "origin": "sim"},
 "query": {"labels": ["cube"], "max_items": 10}}
{"contract_version": 1, "status": "answer", "segment": "vision.point", "frame_id": "cam0-000123",
 "captured_at_ns": 1798199998000000000, "model": "er2",
 "items": [{"label": "cube", "x": 412.5, "y": 233.0, "confidence": null}],
 "call": {"contract_version": 1, "mode": "live", "status": "answer", "reason": null,
          "request_sha256": "<hex>", "image_sha256": "<hex>", "latency_ms": 1840,
          "tokens_in": 1500, "tokens_out": 300, "started_at_ns": 1798200000000000000}}
```

Every example in this RFC is complete against its tables, except that `"<base64>"` and `"<hex>"`
stand for long values.

**`planning.propose` request:**

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `contract_version`, `segment` | integer, `"planning.propose"` | yes | none | the caller |
| `frame` | frame | yes | none | the caller |
| `task.verb` | string, `"pick_place"` | yes | none | the goal |
| `task.target.label`, `task.destination.label` | string | yes | none | the goal |
| `constraints.pose_frame` | `"base"` only | yes | none | the profile |
| `constraints.surface_z_m` | number | yes | m, in the base frame | the goal |
| `constraints.camera` | `fx`, `fy`, `cx`, `cy` (px), `width`, `height` (px) and `mount`: a pose `x`, `y`, `z`, `qw`, `qx`, `qy`, `qz` of the camera in the base frame (m) | yes | see the fields | the profile |
| `constraints.max_steps` | integer | no (default 8, proposed, unmeasured) | count | the caller |
| `model`, `mode` | as in the vision request | no | none | the caller |

Two properties of the request:

- **`pose_frame` is `base` only.** `world` is the scene's frame in a simulator, and a pose in it
  would carry the scene to the model. A goal that needs the world frame supplies the base's pose
  to the arm side, which converts after the model has answered.
- **Metric poses need the camera model.** One RGB frame gives no metric position by itself. The
  request carries the camera's intrinsics and mount, from the profile, so a pose is possible. The
  alternative is to reduce the answer to pixel waypoints plus the goal's surface height, with the
  arm side back-projecting. **Recommended: the camera model in the request**, because the model
  then returns poses the arm side checks directly; the choice is open question 5. `surface_z_m`
  comes from the goal and is never read from the scene file: a test (the perception unit's) fills
  the request from a goal whose scene file holds another height, and fails if that height appears.

**Planning answer** (`status` is `"answer"`): it carries `contract_version`, `segment`, `status`,
`frame_id`, `captured_at_ns`, `model` and `call` as in the vision answer, and no `items`; in their
place:

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `proposal.checked` | boolean, always `false` from the gateway | yes | none | the gateway |
| `proposal.pose_frame` | `"base"` | yes | none | echoed from the request |
| `proposal.steps[].verb` | `"move_to"`, `"grip_open"` or `"grip_close"` (closed list) | yes | none | the model |
| `proposal.steps[].pose` | `x`, `y`, `z` and a unit quaternion `qw`, `qx`, `qy`, `qz` | for `move_to` | m | the model |

A proposal is tool poses, not joint angles. This is the arm plan's recommendation for Q13c (what
should the planning segment return?), which the operator has not yet answered: inverse kinematics
stays the arm navigator's, which
solves each pose and refuses an unreachable one; the model needs no robot model; and the reach map
and keep-out checks apply to poses. The arm side sets `checked` true only after those checks.

The arm plan's own example of this answer omits `frame_id`, `captured_at_ns` and `call`; this
RFC adds them so a planning answer pairs with its frame and its call as a vision answer does.

```json
{"contract_version": 1, "status": "answer", "segment": "planning.propose",
 "frame_id": "cam0-000123", "captured_at_ns": 1798199998000000000, "model": "er2",
 "proposal": {"checked": false, "pose_frame": "base", "steps": [
   {"verb": "move_to", "pose": {"x": 0.21, "y": 0.05, "z": 0.12, "qw": 1, "qx": 0, "qy": 0, "qz": 0}},
   {"verb": "grip_close"},
   {"verb": "move_to", "pose": {"x": 0.10, "y": -0.15, "z": 0.12, "qw": 1, "qx": 0, "qy": 0, "qz": 0}},
   {"verb": "grip_open"}]},
 "call": {"contract_version": 1, "mode": "live", "status": "answer", "reason": null,
        "request_sha256": "<hex>", "image_sha256": "<hex>", "latency_ms": 1840,
        "tokens_in": 1500, "tokens_out": 300, "started_at_ns": 1798200000000000000}}
```

### 1.1 No answer, and `refused`

A failure is a state, never an exception in a control loop. Every failure is one answer with
`status` `"no_answer"` and one `reason` from a closed list of seven:

| Reason | Meaning |
| --- | --- |
| `timeout` | the model did not answer within the segment's timeout |
| `over_budget` | the segment's key is at its cap (section 5) |
| `parse_failure` | the model answered and the adapter could not read it into the typed answer |
| `cache_miss` | replay mode, and the cache holds no answer for this key (section 4) |
| `refused` | the gateway declined the request before sending it, and `detail` says why |
| `unavailable` | the transport or the provider failed, and `detail` carries the status |
| `goal_ended` | the call was still in flight when the goal's recording stopped (`record.stop`); it is written as this no-answer (the operator's answer to RFC-0053's Q27, 2026-12-25, recorded by the robotics lab session) |

`refused` covers an image over the model's limit and a frame of origin `recorded` or `real`
without `people_checked: true` (the people rule, section 10), in each case named in `detail`.
`unavailable` covers a refused connection, a DNS failure, an HTTP 401, 403, 404, 429 or 5xx, a
deprecated model alias, and a refusal by the provider; the HTTP status or the provider's reason is
in `detail`. Adding a reason is a new `contract_version`.

**What a caller does with it.** Any `no_answer` means "no information": the model did not say the
scene is empty, and the caller must not read it as an empty answer. An answer whose `items` list
is empty is a normal answer, and does say the model found nothing.

**A no-answer** (`status` is `"no_answer"`):

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `contract_version` | integer | yes | none | the gateway |
| `segment` | string | yes | none | echoed from the request |
| `status` | `"no_answer"` | yes | none | the gateway |
| `reason` | one of the seven above | yes | none | the gateway |
| `detail` | string, a sentence | yes | none | the gateway |
| `frame_id` | string, or `null` for a call with no frame | yes | none | echoed from the request |
| `captured_at_ns` | integer, or `null` for a call with no frame | yes | ns, wall clock | echoed |
| `call` | the call summary of section 2 | yes | none | the gateway |

```json
{"contract_version": 1, "status": "no_answer", "segment": "vision.point", "reason": "refused",
 "detail": "frame cam0-000125 is 2048 px on its longest side; the limit for er2 is 1024 px",
 "frame_id": "cam0-000125", "captured_at_ns": 1798200001000000000,
 "call": {"contract_version": 1, "mode": "live", "status": "no_answer", "reason": "refused",
          "request_sha256": "<hex>", "image_sha256": "<hex>", "latency_ms": 2,
          "tokens_in": null, "tokens_out": null, "started_at_ns": 1798200001500000000}}
```

Another `no_answer` has the same shape with another `reason` and `detail`: for example `timeout`
with "no answer from er2 in 20 s", or `unavailable` with "HTTP 429 from the provider".

## 2. The call record

One call is one record. It has two forms, so that the answer and the record do not nest:

- **The call summary** is the `call` object inside every answer and no-answer.
- **The call record** is what the calling process writes: the summary plus what is needed to
  recompute the cache key and to read the call again. It holds the raw response and the parsed
  answer; the answer inside it has no `call`.

**Call summary:**

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `contract_version` | integer | yes | none | the gateway |
| `mode` | `"live"` or `"replay"` | yes | none | the gateway |
| `status` | `"answer"` or `"no_answer"` | yes | none | the gateway |
| `reason` | `null` for an answer, else one of the seven reasons of section 1.1 | yes | none | the gateway |
| `request_sha256` | hex string | yes | none | the gateway |
| `image_sha256` | hex string or `null` (a text-only call) | yes | none | the gateway |
| `latency_ms` | integer | yes | ms | the gateway |
| `tokens_in`, `tokens_out` | integer or `null` | yes | tokens | the provider |
| `started_at_ns` | integer | yes | ns, wall clock | the gateway |

**Call record** (the summary, and):

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `segment`, `model` | string, string (the registry alias) | yes | none | the gateway |
| `provider_model_id` | string | yes | none | the registry |
| `settings` | object (temperature, thinking level, token limit) | yes | none | the registry |
| `prompt_template_version`, `parser_version` | string, string | yes | none | the adapter |
| `request` | the request's `query`, or `task` and `constraints`, and `frame: {width, height}` (no `frame.data`), so the key recomputes from the record | yes | per field | the caller |
| `response_raw` | string: the provider's whole response; empty on a no-answer except `parse_failure`, where it is what failed to parse; capped (below) | yes | none | the provider |
| `cost_usd`, `served_model` | number or `null`, string or `null` (proposed 2026-12-25, after the library's build: LiteLLM returns the call's cost and the provider's model name) | yes | US dollars, none | the provider, through LiteLLM |
| `answer` | the answer without `call`, or `null` | yes | none | the adapter's parser |
| `response_truncated` | boolean | yes | none | the gateway |

No key and no header is ever recorded. **`response_raw` is capped** at a size set in the registry
(proposed 64 KiB, unmeasured); a longer response is cut and `response_truncated` is true. The
calling process writes the record; the library writes nothing and
imports nothing of the lab (section 7).

### 2.1 How a record reaches an official run

A call record is not a sensor sample, and a run takes one only as a part: a recording the runner
merges with `TruthCopy.add_part` (built; the merge is described in `libs/runner/CONTRACT.md`,
"A reader's recording in the official run"). Nothing yet hands the runner a recording (step H1 of
the arm plan builds that), so recording calls into a run waits for H1. The merge's rules, read in
`libs/runfile/src/runfile/sensors.py`, `schemas.py` and `truthcopy.py` on 2026-12-25, fix the
mapping:

| Rule of the merge | What the call record does |
| --- | --- |
| A sensor channel is a topic `/<sensor>/<stream>` with `<stream>` in `runfile.sensors.STREAMS`; any other topic in a part is refused (`ValueError`), never skipped | a new stream `calls`, schema `outpost.ModelCall`, is added to `STREAMS` |
| `<sensor>` is lower-case letters, digits and hyphens, and not a reserved root | the sensor name is the perception process's: `perception`; the topic is `/perception/calls` |
| A recording is `kind: record` with `outpost.recording` metadata naming `sensor` and `reader.version`; one sensor is merged once per run | the perception process writes that metadata, one recording per goal (the operator's answer to RFC-0053's Q21 and Q22, 2026-12-25, recorded by the robotics lab session) |
| A record is placed at its source's window start plus its log time (`_part_head`, `t = (ns - start)/1e9 + offset`); one outside every window is cut and counted `outside` | **the record's log time is its completion time**, `started_at_ns + latency_ms * 1e6` |
| The payload's records are held `PART_LAG_S` (1 s) behind the wall clock; a part record whose time is before the run's last time is dropped and counted `late` | a completion-time record is never behind the copy |
| A record is a message of the `sensor` kind, never passed through `_pair` | the call record carries no truth, pose or tick |

**Which time places the record.** The MCAP log time of the message, which is the completion time.
`started_at_ns` stays a field of the record and does not place it. A call of 20 to 45 s logged at
its start would be 20 to 45 s older than the run's last time when the file reaches the runner,
and the merge would drop it as `late` (`truthcopy.py`, the check near line 261, with
`PART_LAG_S` at line 35). **A test is required**: a fake call that takes 3 s, logged and merged,
is in the official run at its completion time and is not counted `late`.

**Required changes to the merge's code** (the first four are the computer vision session's, with
the robotics lab session's review of the schema; the fifth is H1, the lab's):

1. `runfile.sensors.part_entry` writes `program: "outpost-sensor"` for every part. It reads
   `program` from the recording's metadata instead (`reader.program`), keeping `outpost-sensor`
   as the default for a file that names none. The writer supplies `reader.version`.
   `validate._parts` requires a non-empty `program` and `version` and nothing else, so it needs
   no change.
2. `schemas.schema_for` gains an `outpost.ModelCall` branch (beside `outpost.Imu`), with the
   message's own `Header` and `Timestamp` descriptors and a test holding the descriptor set, the
   `.proto` text and the table equal, as `imumsg.py` and `sensorstats.py` do.
3. `STREAMS` gains `calls`, and the Workshop's and the sensor reader's `CONTRACT.md` stream lists
   gain it.
4. **The recording's writer.** The `outpost.recording` metadata is written by `outpost_sensor`'s
   recorder (`recorder.py`, `writer.write_metadata`), which the perception process may not
   import. **Decided: the perception process writes the metadata itself, with the same MCAP
   `mcap` package's writer, with `runfile.schemas` for the schema** (the operator's answer to
   RFC-0053's Q22, 2026-12-25, recorded by the robotics lab session: the perception process writes
   its own metadata). `runfile.mcapio`'s `Recorder` writes run folders and has no writer for a plain
   followed recording, so it is not used for this. The metadata is written as `outpost_sensor`'s
   recorder writes it (`libs/sensor/src/outpost_sensor/recorder.py`, `writer.write_metadata
   ("outpost.recording", ...)` near lines 274 and 594), naming the keys `part_entry` reads.
   **Two tests are required:** one holds those keys equal to the recorder's; one has
   `runfile.mcapio.PartFollower` read a half-written perception file (no footer yet) and return
   the records written so far.
5. **One recording per goal** (the operator's answer to RFC-0053's Q21, 2026-12-25, recorded by the
   robotics lab session): H1 hands each goal its own file.
6. **The Observatory.** It reads the merged record unchanged (`sensors.channel` on the run's
   topics), but its panels group by sensor, so `perception` shows as a sensor with no frames. It
   filters the `calls` stream or decodes it. This is the robotics lab session's review, not read
   in the Observatory's code by this RFC (open question 2).

### 2.2 The proxy's ledger

The proxy of section 12 (`modelgate serve`, in `libs/modelgate`) keeps an append-only
ledger of its calls in a folder on a mounted volume (the compose service's state, so a restart
keeps it), and a ledger is not a run part. It uses the same
`outpost.ModelCall` schema as the run part, so one reader serves both. **Format, recommended: MCAP
with the `calls` stream and `outpost.recording`-style metadata**, the same file shape as a part.
The reasons from the code:

- `runfile.mcapio` has a follower for exactly this shape (`PartFollower`, a plain MCAP recording
  "followed while the reader writes it"), which tolerates a file with no footer yet
  (`_scan_end`, `_complete_end`), so a ledger being written can be read.
- The Observatory recognises a sensor channel by `sensors.channel(topic)`; a `calls` stream in
  the ledger is read by the same table.

Append-only is by file: one MCAP file per start of the proxy, in a folder, each with its own
metadata, never a file reopened for writing. **Decided by the operator, 2026-12-25: MCAP, and the
proxy is its own unit.** MCAP and the `outpost.ModelCall` schema come from `runfile` (`mcap` is a
`runfile` dependency, not the standard library), while the gateway library imports nothing of the
lab. So the proxy is a separate unit, `outpost_modelgate_serve`, with its own `MODULES` row,
`ALLOWED` `{runfile, outpost_modelgate}` and the truth modules forbidden, as `outpost_sensor`'s
row does; the robotics lab session reviews the row. The Observatory opens runs and
merged parts today, not a standalone recording, so opening a ledger there is not built.

**The proxy's exposure.** It is a compose service beside Mission Control (RFC-0053's Q25), and
Mission Control's container is on a bridge network, so the proxy cannot be on loopback. Proposed:

- it listens on the compose network only, with no published port;
- a shared token between Mission Control and the proxy, so another container on the network
  cannot spend the key (proposed, not decided);
- the key file is a mounted secret and must be mode 0600, owned by the container's uid
  (`MISSION_CONTROL_UID` in `apps/mission-control/compose.yml`, default 1000); **unverified**, since
  the proxy's own container and its uid are not built;
- the ledger is on a mounted volume.

**The proxy's wire interface** (proposed 2026-12-25, for the robotics lab session's review;
Mission Control's side is built against it, RFC-0053 part 5). It is OpenAI's chat/completions, so
`LlmPlanner` (`libs/missions/src/missions/planner.py`) changes only its `base_url`, its model name
and where its bearer value comes from:

| | |
| --- | --- |
| Routes | `POST /v1/chat/completions` and `GET /healthz`; every other path is 404 |
| Port | 4010 on the compose network (proposed); no published port |
| Authorization | `Authorization: Bearer <shared token>`, the token read from `planner.json`'s `token_file`. A missing or wrong token is 401 with no call and no ledger record. The token is not a model key and never reaches a provider |
| Request | the body `LlmPlanner` sends today; `model` names the registry alias of the `language.goals` entry. A body over 1 MiB is 413; a `model` that is not that alias is 400 `refused`, never forwarded, so a raw provider model id cannot bypass the registry |
| Timeout and retries | the proxy's provider timeout is shorter than Mission Control's `timeout_s`, so the proxy's 504 arrives first and Mission Control never gives up on a call the proxy still bills; the proxy does not retry, and neither does Mission Control |
| Answer | 200 with the provider's body unchanged |
| Headers on every reply but 401 | `X-Outpost-Request-Sha256` (section 2.3's audit hash), `X-Outpost-Prompt-Sha256` (the system message's hash, the same value as RFC-0053's `prompt_sha256`), `X-Outpost-Call-Status` (`answer` or `no_answer`) |
| A no-answer | an OpenAI-style error body, `{"error": {"type": <reason>, "message": <detail, redacted>}}`, with the status by reason: `refused` 400, `over_budget` 429, `timeout` 504, `unavailable` 502. `parse_failure`, `cache_miss` and `goal_ended` do not occur: the proxy parses nothing, never replays, and has no goal |
| `GET /healthz` | 200 `{"status": "ok", "version": <the proxy's version>}`, no authorization, no ledger record |
| Ledger | one record per call that passed authorization, answer or not (section 2.2) |

`LlmPlanner` already turns any HTTP error into `PlanError("planner_failed", …)`, so a no-answer
needs no change on its side beyond reading the headers on a 200.

### 2.3 The planner's passthrough call (proposed, for the robotics lab session's review)

Stage 1 of `LlmPlanner`'s move (RFC-0053 part 5) is a raw OpenAI chat passthrough through the
proxy. A passthrough call has no typed request, answer, prompt template or parser, so the record
and the hash are defined here and are not the typed forms of sections 1 and 4.

- **The record** is an `outpost.ModelCall` with `segment` `"language.goals"` (the dotted name,
  as in sections 1 and 2; there is no separate `call` field), `parser_version` `"passthrough"`,
  `answer` `null`, and `response_raw` holding the provider's raw response, capped as in section 2
  (`response_truncated` as there). The parse is Mission Control's (`planner.py`), not the
  gateway's.
- **The prompt is named by its hash.** `prompt_template_version` is `"sha256:"` followed by the
  SHA-256 of the system message as sent; the proxy computes it from `messages[0]` and refuses a
  call whose first message is not a system message. It is the same value as RFC-0053's
  `prompt_sha256`. A test holds it equal to the hash of
  `LlmPlanner`'s `SYSTEM` text.
- **The record's `request`** is `{messages, settings}` as forwarded, so the hash below can be
  recomputed from the record.
- **`settings`** is every field of the forwarded request body except `model` and `messages`
  (Mission Control sends `temperature` 0 in the body today).
- **`request_sha256`** is section 4's canonical document with `query` (or `task`) replaced by
  `messages`, and `image_sha256` `null`: over `contract_version`, `segment`, the model alias (as
  in section 4), `provider_model_id`, `prompt_template_version`, `settings`, `messages` and
  `image_sha256`. It is an audit key, not a replay key: Mission Control's own JSON key order sits
  inside the messages, so the same plan asked twice may hash differently. **A passthrough call is
  never replayed and never evaluated.**
- **The key and budget** are the `language` segment's own, never `planning`'s (RFC-0053's Q26).
- **The hash is returned in a response header** and Mission Control stores it with the goal (the
  lab's side, RFC-0053 part 5).
- **The ledger holds site text.** The user message carries the site's areas and objects
  (`planner.py`, `Context.to_json`), so the ledger holds site layout text. The ledger's volume is
  readable only by the proxy's uid, and it is sent nowhere.
- **The ledger's metadata.** A ledger file is a plain recording that `PartFollower` follows, so
  its `outpost.recording` metadata names a sensor that `sensors.valid_name` accepts: `modelgate`
  (not `perception`, which is another program), `reader.program` `"modelgate"`,
  `reader.version` the proxy's version, and the proxy's start time. One file per start of the
  proxy, against one part per goal for the perception process (section 2.1).
- **Provider text is redacted before it is recorded.** A provider's or LiteLLM's error body can
  echo a masked key (`Incorrect API key provided: sk-...abcd`). Before `detail` or `response_raw`
  is written, the gateway removes the key's value, its last four characters, any
  `Bearer <token>` and any `sk-` token. A canary test uses a fake provider whose 401 echoes the
  key, and checks that no record or ledger holds any of them. This applies to every segment, not
  only the passthrough.

## 3. The key-file convention

*For the Workshop, [RFC-0055](RFC-0055-the-workshops-model-tools.md) section 8 amends this: the key
file's path is `gateway.key_file` in the installation file, and no environment variable carries it.*

A key never appears in a repository, in a call record, in a navigator's environment or in the
value of an environment variable. The environment holds a path:

- **One key per segment**, minted by the operator through LiteLLM as a virtual key (section 5).
  The variable for a segment is `OUTPOST_MODELGATE_KEY_FILE_<SEGMENT>` with the segment in upper
  case: `OUTPOST_MODELGATE_KEY_FILE_VISION`, `OUTPOST_MODELGATE_KEY_FILE_PLANNING`. Its value is an
  absolute path. The names are proposed; none exists in the code. Every key is a paid-tier key,
  for every frame; there is no free-tier key and no second key for real frames (section 10).
- **The file** holds the key and a trailing newline, nothing else. It sits outside every
  repository and outside the lab's `data` folder, readable by the user the reading process runs
  as and by no one else (mode 0600); the reader refuses a file that is group- or world-readable.
- **Who reads it (decided 2026-12-25).** Each caller reads only its own segment's key file, when
  it calls: the perception process, the Workshop's server, the experiment's command (B2), and
  the proxy of section 12. No caller is a navigator. The gateway's call path takes the key as an
  argument and never reads the environment or a file itself. The library also ships a small
  helper module (`keyfile`) that a caller uses to read its key file with the mode check above; the
  call path does not import it, and a test holds that.
- **A navigator's environment.** No gateway name reaches a navigator. The names do not end in
  `_KEY` or `_TOKEN` (`OUTPOST_MODELGATE_KEY_FILE_VISION` ends in `_VISION`), so the pattern
  guard does not catch them. The guard is
  [RFC-0053](RFC-0053-the-model-gateway-runner-and-host-side.md): `navigator_env` drops
  `OUTPOST_MODELGATE_*` and any name matching KEY, TOKEN, SECRET or PASSW, through an allowlist,
  and the perception process gets its own allowlisted environment. This is built for navigators:
  `remote.navigator_env` calls `runfile.childenv.inherit`, an allowlist (RFC-0053 part 2; it
  replaced the four-name denylist `NOT_INHERITED`). The perception process's own environment is
  not built.
  The canary test asks that every navigator's environment lacks the gateway's names and any name
  matching those patterns.
- **Limit.** This stops an accident: a key in a log, a dump or a child process's inherited
  environment. It does not stop code run by the same user, which can read the file or
  `/proc/<pid>/environ`.

## 4. The cache, sealed caches and replay

- **The cache key**, `request_sha256`, is the SHA-256 of one canonical JSON document: UTF-8,
  object keys sorted, no whitespace, numbers normalised (an integer value written without a
  fraction or exponent, other numbers in their shortest round-trip form). The document holds:
  `contract_version`, `segment`, the model alias, `provider_model_id`, `prompt_template_version`,
  `settings`, the request's `query` (or `task` and `constraints`), `image_sha256`, and the frame's
  declared `width` and `height`, which a model's 0 to 1000 coordinates are converted with (added
  2026-12-25 after the library's code review: without them, one image declared at two sizes shared
  an answer in the wrong pixel space).
  - **Excluded:** `frame.id`, `frame.captured_at_ns`, `frame.people_checked` and `mode`: the
    same pixels asked the same way are the same call, whenever and wherever they were captured.
  - **`image_sha256`** is over the decoded image bytes, not the base64 text, and is `null` for a
    text-only call.
  - **The parser version** is not in the key: it lives in the sealed bundle (below), so a parser
    change changes the bundle's hash, not the keys inside it.
  - **Recomputable.** The call record carries `request`, `parser_version`, `provider_model_id`,
    `prompt_template_version` and `settings`, so the key can be recomputed from the record.
- **Replay** answers from the cache and makes no call. The summary's `mode` is `replay`. A key the
  cache does not hold is
  `no_answer` with reason `cache_miss`. A test with the network blocked shows a replay makes no
  call.
- **A sealed cache is an artefact.** The recordings, the prompt template and the parser version
  are one bundle, named by its SHA-256 (ADR-0028 decision 2's rule, applied to a remote model).
  `remote@<sha8>` is the bundle's first eight hash characters; the profile's `models` block holds
  the full hash, so `_check_models` has it up front. Loading refuses a mismatch. A live call is
  recorded and shown, and is never named as a model.
- **Importing a bundle** is proposed as `outpost-runner model import` taking a bundle. Today that
  command takes an `.onnx` named by its checksum and a sidecar (`libs/runner/src/outpost_runner/
  model.py`); the bundle form does not exist.
- **Replay-only evaluation, for frozen-frame sets.** Only a replay run is evaluated or promoted.
  Replay covers only unchanged navigator behaviour: if the navigator asks something else, the
  cache misses and the replay says nothing about it. A cache keyed on an image hash also misses
  in a real-time simulator, because the next frame never repeats. So replay meets ADR-0028
  decision 2 only for sets of frozen frames. A closed-loop run is recorded live and never
  promoted, until a lockstep simulator exists (the navigator v2 plan's B3).
- **The profile changes in four places** (`libs/runfile/src/runfile/profile.py`): the `PLUGIN`
  pattern (`name@version` only, so `remote@<sha8>` fails it); the `learned@` exemption, which is
  for `local_controller` alone; `_check_models`, which ties a name to its hash for `learned@`
  only; and the real-variant refusal, which names `LEARNED`. A `perception` interface in
  `INTERFACES` carries the name. These changes belong to the joint ADR-0028 amendment
  ([the draft](../adr/ADR-0028-the-learning-lifecycle.md#amendment-of-2026-12-25-remote-models)).

## 5. Budgets

- **One LiteLLM virtual key per segment**, minted by the operator, with a cap of $5 to start,
  raised on request. The caps are the operator's answer to Q13b (budget, key handling and where
  call records are written).
- A key at its cap makes the gateway answer `no_answer` with `over_budget`. The cap is enforced by
  LiteLLM, not by the library; the library reports what LiteLLM refuses.
- **Defaults, all proposed and unmeasured** (check them on the first ten frames): timeout per
  segment, vision 20 s and planning 45 s; image limit 1,024 px and 4 MB; `max_items` 10;
  `max_steps` 8; `response_raw` cap 64 KiB. The language segment has no timeout until it has a
  schema. The arm plan's success test asks for a cost of at most $0.01 per frame, which is also
  proposed.

## 6. Routes, the perception process and the keys

- **Routes (Q12a: what route?).** LiteLLM is the default transport: OpenAI-compatible HTTP, an
  image as a data
  URL. A small native adapter reaches Gemini Robotics-ER 2, which is documented on Google's own
  endpoint and on no OpenAI-compatible route found. **The native adapter is untested.** Without a
  tested route, ER 2 cannot be tried.
- **Registry.** A registry says which model is registered to which segment, through a thin
  adapter: prompt template, output parser, coordinate convention.
- **The perception process** (package `outpost_perception`, `apps/perception`) is a program of the
  host service's, like `outpost-runner face`:
  - It starts before the referee, as a sibling of the navigator and not its child, because
    `truth_connections` counts one process id. It serves the camera socket the host service gives
    the referee in `reader_routes`. **Two sockets, not one** (RFC-0053's Q13, answered): the
    navigator's perception socket, given to the navigator as `--perception <socket>`, which carries
    the detections only; and a perception-only image socket, held by this process alone, which
    carries the image method. RFC-0053 specifies both protocols.
  - Its frames come from a new image method of the camera contract (section 9), which the
    navigator's camera socket does not have. It never imports `outpost_runner` or `outpost_host`,
    never reads the truth, and its environment is its own allowlist (section 3).
  - **Isolating the image method** is specified in
    [RFC-0053](RFC-0053-the-model-gateway-runner-and-host-side.md) (parts 3 and 4):
    a separate socket for the perception process only; a test that the navigator's
    camera socket answers no image method; and the connection count running on the perception
    process's pid too.
  - Its prompts and constraints come from the goal and the profile, never the scene file: a
    keep-out zone read from the scene would leak the truth to the model and the navigator.
  - From the navigator it is a sensor on a socket. Its network egress is a new trust boundary,
    which ADR-0044 reviews.
- **The keys' guard.** A navigator's environment is an allowlist, `runfile.childenv.inherit`
  (RFC-0053 part 2), which replaced the four-name denylist `NOT_INHERITED`; a denylist missed the
  next variable. The guard is the key file of section 3, the allowlist
  environments of
  [RFC-0053](RFC-0053-the-model-gateway-runner-and-host-side.md), and the canary test of section 3.
- **Planning has no seam yet.** Seam 7 carries detections only, so the planning segment needs its
  own method and contract.
- **Simulator only.** ADR-0028 decision 6 refuses a remote model on a real robot, so a goal that
  needs one cannot pass the simulator rehearsal ADR-0027 decision 5 asks of a real run. Remote
  models are the simulator's, and never the last word (decision 4): a point or a proposal passes
  the arm side's checks first.

## 7. The boundary rows

`scripts/check_boundaries.py` skips a module that no `MODULES` entry names, so the first change is
an entry for each new unit. Once mapped, a unit is default-deny (`ALLOWED` is a whitelist), so
`FORBIDDEN_MODULES` rows for the navigators are redundant.

| Table | Row | Value |
| --- | --- | --- |
| `MODULES` | `outpost_modelgate`, the perception package, `armcore`, the arm navigator's server package | one entry each, so they are checked |
| `ALLOWED` | `outpost_modelgate` | empty: the calling process writes the record (Q13b), so the library imports nothing of the lab |
| `ALLOWED` | `outpost_workshop` | gains `outpost_modelgate` (now `{runfile}`) |
| `ALLOWED` | the perception unit | `runfile` and `outpost_modelgate`; `outpost_sensor`'s `{runfile, robotgate}` is the precedent |
| `FORBIDDEN_MODULES` | the perception unit | `runfile.truthcopy`, `runfile.scenefile`, `runfile.scenemap`, as `outpost_sensor` |
| `ALLOWED` | the Observatory's server | only if the language segment is built |
| `ALLOWED` | the command of the experiment (B2) | `outpost_modelgate` |
| `ALLOWED` | `mission_control` | unchanged: it reaches the proxy over HTTP (section 12) |

Not listed, so forbidden: `navcore`, `duck_nav`, `armcore`, `outpost_host`, Mission Control and
the runner. Each consumer's `pyproject.toml` gains a path entry for the library. The experiment's
scoring is a runner command, because `outpost_runner` may not import the gateway: a command in
`libs/modelgate` calls the model and writes the results file; a runner command scores it.

Mission Control imports only `robotgate`, `runfile` and `missions` (AGENTS.md rule 3), so it
does not import the gateway: it reaches the proxy over HTTP (section 12).

## 8. The language segment, and what is out

The language segment is deferred to its own RFC and has no schema here. The Observatory's debrief
(RFC-0050) is rule-based and is not replaced. A model paragraph, if ever added, is shown beside
the rule-based claims, labelled as model text with its call record. It sends run text (a site and
its layout) as well as frames, so section 10 covers text.

Out of this RFC: streaming (Gemini Robotics-ER 2's Live API); any model in a real robot's loop
before the safety review (ADR-0028 decision 6).

## 9. Amendments this RFC carries

1. **ADR-0028**: one joint amendment with the robotics lab session, which also serves the
   navigator v2 plan's Track C: the identity of a remote model (section 4) and the profile's four
   places. Drafted separately: [the draft](../adr/ADR-0028-the-learning-lifecycle.md#amendment-of-2026-12-25-remote-models).
2. **ADR-0042 decision 4: the camera contract moves to 2** (the operator's answer to RFC-0053's Q14,
   2026-12-25, recorded by the robotics lab session): every
   camera client and server moves together. Today `runfile.cameracontract.CAMERA_CONTRACT` is 1:
   `hello`, `camera.info`, `camera.detect`, with a result of exactly the keys `kind, x, y, radius,
   z0, z1, range_m, confidence, source`. The image method is a change of that contract, with
   its own schema, and whatever version RFC-0053's review settles. It returns an image and its
   depth, with the frame id and the intrinsics, to the perception process only: in a simulator
   a rendered
   image from the truth side, on a real robot from the sensor reader. The detection result gains
   pixel coordinates and the frame id; the arm navigator back-projects them with the profile's
   camera mount and the goal's surface height. The navigator never receives an image. This is not
   the navigator's contract (1.12 in `libs/runner/CONTRACT.md`; the draft page says 1.13). The
   method is served on a socket for the perception process only (section 6).
3. **ADR-0042 decision 8: the channels.** A `calls` stream and its schema (section 2.1).
4. **Not an amendment of ADR-0022.** The perception process is a sensor the navigator asks; the
   truth is untouched (see "Review needed").

## 10. What may leave the lab

- **Every key is a paid-tier key** (decided 2026-12-25): one per segment, for simulated and real
  frames alike. Google's paid tier does not use inputs to improve its products. There is no
  free-tier key.
- **Simulator frames** (rendered, origin `sim`), **recorded real frames and run text** are
  allowed (Q11), under the keys above.
- **The people rule (the operator's, decided 2026-12-25).** A frame showing people is never sent
  to a cloud model. Google's terms ask that the models be run away from identifiable persons; the
  rule is the operator's, and goes further than that reading. For now, the Workshop asks the
  operator to confirm "no people in this frame" before a frame of origin `recorded` or `real` is
  sent, and sets `people_checked` to `true`. There is no automatic person detection yet; for a robot's
  camera one is decided (ADR-0028, amendment of 2026-12-31) and not built. A frame of
  those origins without it is `refused`, and `detail` names this rule.

## 11. Ownership

**Agreed with the robotics lab session, 2026-12-25.**

| Session | Owns |
| --- | --- |
| Computer vision | this RFC and ADR-0044; `libs/modelgate` (the library and `modelgate serve`) and its tests; the Workshop consumer; the `check_boundaries.py` rows; the `runfile.sensors` call-record stream and the `outpost.ModelCall` schema |
| Robotics lab | step H1 (handing the runner a recording); the perception process as a host-service program; the key environment, the allowlist environments and the canary test; Mission Control's use of the proxy and `planner.json`; the camera contract's image and depth method (rendered on the truth side) and its isolation; the Track C consumers |

Each caller reads its own segment's key file (section 3): the perception process, the Workshop's
server, the experiment's command and the proxy.

The reviews each side owes the other before anything is pushed are listed under "Review needed"
at the end.

## 12. Open questions

1. **How Mission Control's `LlmPlanner` reaches the gateway.** From the robotics lab session's
   [RFC-0053](RFC-0053-the-model-gateway-runner-and-host-side.md),
   whose questions the operator answered on 2026-12-25:
   - a `modelgate serve` proxy, in `libs/modelgate` (ours), speaking OpenAI
     chat/completions, as a compose service beside Mission Control, not on loopback (Q25); Mission
     Control's use of it is the lab's;
   - the proxy holds the key, enforces the cap through LiteLLM, and keeps an append-only ledger
     in its state folder (section 2.2); it is not a run part;
   - `planner.json` becomes `{base_url, model, timeout_s, token_file}`, with `base_url`
     `http://<service>:4010/v1` (`LlmPlanner` appends `/chat/completions`) (`token_file` the path of
     the shared proxy token, proposed in section 2.2) with no model key, and a test refuses a file
     that holds one;
   - `ALLOWED["mission_control"]` stays unchanged;
   - the `request_sha256` comes back in a response header and is stored with the goal;
   - the typed call is `language.goals`, with its own key and budget (Q26), provisional (section 1);
   - `modelgate serve` runs as a compose service beside Mission Control (Q25); its network
     exposure is in section 2.2.
2. **The part-merge and the viewers** (section 2.1): how the
   Observatory's sensor panels treat `perception`; opening a ledger in the Observatory.
3. **Detecting a person in a frame** automatically, to replace the operator's confirmation
   (section 10). Not planned.
4. **The bundle form of `model import`** (section 4).
5. **Planning: the camera model or pixel waypoints** (section 1). Recommended: the camera model.
6. **The camera contract's version.** Answered: it moves to 2 (RFC-0053's Q14, section 9). One
   integer, refused by any reader built for another value
   (`libs/runfile/src/runfile/cameracontract.py`), so the copy in `outpost_sensor`, every face and
   every client move in one change. Asked again on 2026-12-25, after the image method moved to
   its own socket and the existing calls stopped changing, the operator answered in the computer
   vision session's chat: bump to 2 anyway, so the version marks the change.

## 13. Not verified

- **The ER 2 route.** Nothing in this RFC was run against Gemini Robotics-ER 2. The native
  adapter is untested, and no OpenAI-compatible route was found.
- **The live LiteLLM model list.** Which models the homelab's LiteLLM serves today was not read
  for this RFC.
- **Timeouts and limits.** The timeouts, the image limit, `max_items` and the $5 cap are proposed
  values, unmeasured.
- **Google's terms.** The statement that the paid tier does not use inputs to improve products is
  read from the arm plan and the experiment page, not rechecked against Google's text.
- **Not read in code:** the Observatory's panels (the robotics lab session's review says they
  group by sensor); RFC-0053, read for its answers and not for its code.
- **Not built:** every item in this RFC. The code claims about the part merge, the navigator's environment,
  `CAMERA_CONTRACT` and the profile were read in the code on 2026-12-25 and not run.

## Review needed

- **The robotics lab session** reviews, before anything is pushed: the `MODULES` and `ALLOWED`
  rows of section 7 and the call-record schema of section 2, because H1 merges the record.
- **The computer vision session** reviews, before anything is pushed, the camera contract's image
  method (section 9 item 2), because the Workshop reads cameras.
- **The computer vision session** accepts, before B3, that the Workshop's server gains network
  egress and a key; its contract says nothing about either today.
- **The robotics lab session** (the Observatory's owner) accepts the same before any
  language-segment RFC.
- **A reviewer** is asked whether this RFC's reading is right that the perception process is a
  sensor the navigator asks and leaves ADR-0022 (the truth rule) unamended.

# RFC-0052: The model gateway

**Status:** Proposed, 2026-12-25. Nothing in this RFC is built: `libs/modelgate` does not exist.
**Date:** 2026-12-25
**From:** the operator, 2026-12-25: "a generic gateway and then segments per capability inside",
with Gemini Robotics-ER 2 the first model in it; answers Q11, Q12a, Q12b and Q13b of
[the arm plan](../wip/ARM-PLAN.md) (its "Decided" section).
**Builds on:** [ADR-0044](../adr/ADR-0044-one-model-gateway-segmented-by-capability.md) (the
decision this RFC carries out), [ADR-0022](../adr/ADR-0022-the-truth-rule.md) (the truth rule and
its amendment of 2026-12-17), [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) (a model is
its checksum; simulator only), [ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) (the camera
socket and the sensor channels), [the gateway's draft pages](../wip/ARM-MODELGATE.md).

This RFC gives the gateway's contracts. Sections 1 to 3 are the three interfaces other sessions
code against; they are written first and change only by a new `contract_version`. Sections 4 on
are the rest.

## 1. Request and answer, per segment call

Every call is one JSON object in and one out. Both carry `contract_version`, an integer, 1 here;
a reader refuses another major version, as the navigator contract does. Segments: `vision`
(`vision.point`, `vision.detect`, `vision.describe`, and `vision.segment` for a model that has
it), `planning` (`planning.propose`), and `language` (deferred, section 8).

Conventions that hold for every segment:

- **Pixel coordinates.** The origin is the frame's top-left corner, `x` to the right, `y`
  downward, in the frame's own width and height; floats are allowed. A model's adapter converts
  its own convention (Gemini Robotics-ER's `[y, x]` in 0 to 1000 becomes pixels) and keeps the raw
  answer in the call record.
- **Encoding and size.** JPEG or PNG. The registry sets a longest side and a byte limit per
  model; the default is 1,024 px and 4 MB, to be checked against each model's page. An image over
  the limit is a `refused` answer, never a silent resize.
- **Labels.** Free lowercase text from the model, matched by the caller against the labels it
  asked for; an unknown label is kept as given.
- **Confidence** is optional and `null` when the model gives none (Gemini-ER gives none).

**Frame**, a field of every vision and planning request:

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `id` | string | yes | none | the camera server (a counter and the sensor's name) |
| `width`, `height` | integer | yes | px | the camera server |
| `encoding` | `"jpeg"` or `"png"` | yes | none | the camera server |
| `data` | string, base64 | yes | none | the camera server |

**`vision.point` and `vision.detect` request:**

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `contract_version` | integer | yes | none | the caller |
| `segment` | `"vision.point"` or `"vision.detect"` | yes | none | the caller |
| `frame` | frame | yes | none | the caller |
| `query.labels` | list of strings, at least one | yes | none | the goal or the profile, never the scene |
| `query.max_items` | integer, 1 to 50 | no (default 10) | count | the caller |

**Vision answer** (`status` is `"answer"`):

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `contract_version`, `segment`, `status` | integer, string, string | yes | none | the gateway |
| `frame_id` | string | yes | none | echoed from the request |
| `model` | string, the registry alias | yes | none | the gateway |
| `items[].label` | string | yes | none | the model |
| `items[].x`, `items[].y` (point) | number | yes | px | the model, converted by its adapter |
| `items[].box.x0`, `y0`, `x1`, `y1` (detect) | number | yes | px | the model, converted |
| `items[].confidence` | number 0 to 1, or `null` | no | none | the model |
| `call` | the call record of section 2, without `response_raw` | yes | none | the gateway |

`vision.describe` answers `{"text": "..."}` in place of `items`.

```json
{"contract_version": 1, "segment": "vision.point", "frame": {"id": "cam0-000123", "width": 640,
  "height": 480, "encoding": "jpeg", "data": "<base64>"},
 "query": {"labels": ["cube"], "max_items": 10}}
{"contract_version": 1, "status": "answer", "segment": "vision.point", "frame_id": "cam0-000123",
 "model": "er2", "items": [{"label": "cube", "x": 412.5, "y": 233.0, "confidence": null}],
 "call": {"request_sha256": "<hex>", "latency_ms": 1840, "tokens_in": 1500, "tokens_out": 300}}
```

The `call` object above is abbreviated; the answer carries every field of section 2 but
`response_raw`.

**`planning.propose` request:**

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `contract_version`, `segment` | integer, `"planning.propose"` | yes | none | the caller |
| `frame` | frame | yes | none | the caller |
| `task.verb` | string, `"pick_place"` | yes | none | the goal |
| `task.target.label`, `task.destination.label` | string | yes | none | the goal |
| `constraints.pose_frame` | `"base"` or `"world"` | yes | none | the profile |
| `constraints.surface_z_m` | number | yes | m | the goal |
| `constraints.max_steps` | integer | no (default 8) | count | the caller |

**Planning answer** (`status` is `"answer"`): the common fields of the vision answer, and:

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `proposal.checked` | boolean, always `false` from the gateway | yes | none | the gateway |
| `proposal.pose_frame` | `"base"` or `"world"` | yes | none | echoed from the request |
| `proposal.steps[].verb` | `"move_to"`, `"grip_open"` or `"grip_close"` (closed list) | yes | none | the model |
| `proposal.steps[].pose` | `x`, `y`, `z` and a unit quaternion `qw`, `qx`, `qy`, `qz` | for `move_to` | m | the model |

A proposal is tool poses, not joint angles: inverse kinematics stays the arm navigator's, which
solves each pose and refuses an unreachable one; the model needs no robot model; and the reach map
and keep-out checks apply to poses. The arm side sets `checked` true only after those checks.

```json
{"contract_version": 1, "status": "answer", "segment": "planning.propose", "model": "er2",
 "proposal": {"checked": false, "pose_frame": "base", "steps": [
   {"verb": "move_to", "pose": {"x": 0.21, "y": 0.05, "z": 0.12, "qw": 1, "qx": 0, "qy": 0, "qz": 0}},
   {"verb": "grip_close"},
   {"verb": "move_to", "pose": {"x": 0.10, "y": -0.15, "z": 0.12, "qw": 1, "qx": 0, "qy": 0, "qz": 0}},
   {"verb": "grip_open"}]}}
```

### 1.1 No answer, and `refused`

A failure is a state, never an exception in a control loop. Every failure is one answer with
`status` `"no_answer"` and one `reason` from a closed list of five:

| Reason | Meaning |
| --- | --- |
| `timeout` | the model did not answer within the segment's timeout |
| `over_budget` | the segment's key is at its cap (section 5) |
| `parse_failure` | the model answered and the adapter could not read it into the typed answer |
| `cache_miss` | replay mode, and the cache holds no answer for this key (section 4) |
| `refused` | the gateway declined the request before sending it: for example an image over the model's limit |

```json
{"contract_version": 1, "status": "no_answer", "segment": "vision.point", "reason": "timeout",
 "detail": "no answer from er2 in 20 s"}
{"contract_version": 1, "status": "no_answer", "segment": "vision.point", "reason": "refused",
 "detail": "frame cam0-000125 is 2048 px on its longest side; the limit for er2 is 1024 px"}
```

A no-answer carries the same `call` object as an answer; its `response_raw` is empty when no
response arrived. Adding a reason is a new `contract_version`.

## 2. The call record

One call is one line of JSON in the calling process's part file. The record has a `contract_version`
of its own, 1 here.

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `contract_version` | integer | yes | none | the gateway |
| `segment`, `model` | string, string (the registry alias) | yes | none | the gateway |
| `mode` | `"live"` or `"replay"` | yes | none | the gateway |
| `settings` | object (temperature, thinking level, token limit) | yes | none | the registry |
| `prompt_template_version` | string | yes | none | the adapter |
| `request_sha256`, `image_sha256` | hex strings | yes | none | the gateway |
| `response_raw` | string, empty on no answer | yes | none | the provider |
| `answer` | object or `null` | yes | none | the adapter's parser |
| `status`, `reason` | string, string or `null` | yes | none | the gateway |
| `latency_ms` | integer | yes | ms | the gateway |
| `tokens_in`, `tokens_out` | integer or `null` | yes | tokens | the provider |
| `started_at_ns` | integer | yes | ns, wall clock | the gateway |

No key and no header is ever recorded. The calling process writes the record; the library writes
nothing and imports nothing of the lab (section 7).

### 2.1 How a record reaches an official run

A call record is not a sensor sample, and a run takes one only as a part: a recording the runner
merges with `TruthCopy.add_part` (built; the merge is described in `libs/runner/CONTRACT.md`,
"A reader's recording in the official run"). Nothing yet hands the runner a recording (step H1 of
the arm plan builds that), so recording calls into a run waits for H1. The part-merge rules, read
in `libs/runfile/src/runfile/sensors.py` and `truthcopy.py`, fix the mapping:

| Rule of the merge | What the call record does |
| --- | --- |
| A sensor channel is a topic `/<sensor>/<stream>` with `<stream>` in `runfile.sensors.STREAMS`; any other topic in a part is refused (`ValueError`), never skipped | a new stream `calls`, schema `outpost.ModelCall`, is added to `STREAMS` |
| `<sensor>` is lower-case letters, digits and hyphens, and not a reserved root (`belief`, `truth`, `depth`, `map`, `tf`, `miniview`) | the sensor name is the perception process's: `perception`; the topic is `/perception/calls` |
| A recording is `kind: record` with `outpost.recording` metadata naming `sensor` and `reader.version`; one sensor is merged once per run | the perception process writes that metadata and one recording per run |
| An `outpost.*` schema is a protobuf message the sensor's code owns, copied into `runfile` and held equal by a test (`runfile/sensorstats.py` is the precedent) | `ModelCall` is a `.proto` in the perception package, copied into `runfile` with the same equality test; `response_raw` is a `string` field, `tokens_in` and `tokens_out` optional |
| A record is placed at its source's `started_at_ns` plus its time `t`; a record outside every source's window is cut and counted (`outside`) | the record's log time is the call's `started_at_ns`, in wall-clock nanoseconds |
| A record is a message of the `sensor` kind, never passed through `_pair`: no truth, no pose, no tick | the call record carries none of those |

Two things the merge does not yet fit, and this RFC's steps must settle with the robotics lab
session, who own the runner and H1:

- `runfile.sensors.part_entry` writes `program: "outpost-sensor"` into the run record's `parts`
  for every recording. A perception process is not `outpost-sensor`; the entry needs the
  recording's own program name, or the field misdescribes the part.
- A viewer lists a `/<sensor>/<stream>` as a sensor. `/perception/calls` is not a sensor; the
  Workshop and the Observatory must show it as calls, or ignore it. This is an amendment of
  ADR-0042 decision 8's table (the channels), listed in section 9.

## 3. The key-file convention

A key never appears in a repository, in a model's request record, in a navigator's environment or
in an environment variable's value. The environment holds a path:

- **One key per segment**, minted by the operator through LiteLLM as a virtual key (section 5).
  The variable for a segment is `OUTPOST_MODELGATE_KEY_FILE_<SEGMENT>` with the segment in upper
  case: `OUTPOST_MODELGATE_KEY_FILE_VISION`, `OUTPOST_MODELGATE_KEY_FILE_PLANNING`. Its value is an
  absolute path. The names are proposed; none exists in the code.
- **The file** holds the key and a trailing newline, nothing else. It sits outside every
  repository and outside the lab's `data` folder. It is readable by the user the perception
  process runs as and by no one else (mode 0600); the reader refuses a file that is group- or
  world-readable.
- **Who reads it.** Only the perception process, and only when it makes a call. The gateway
  library takes the key as an argument and never reads the environment or a file itself.
- **A name that ends in `_KEY` or `_TOKEN` is never a gateway name**, so the canary test (section
  6) can ask that no navigator's environment holds any such name.
- **Limit.** This stops an accident: a key in a log, a dump or a child process's inherited
  environment. It does not stop code run by the same user, which can read the file or
  `/proc/<pid>/environ`.

<!-- the remaining sections follow -->

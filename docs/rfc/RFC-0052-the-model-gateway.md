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

A proposal is tool poses, not joint angles (the arm plan's recommendation for Q13c, which the
operator has not yet answered): inverse kinematics stays the arm navigator's, which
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

## 4. The cache, sealed caches and replay

- **The cache key** is the hash of the segment, the model alias, the prompt-template version, the
  settings and the image's bytes (`image_sha256`). It is `request_sha256` of the call record.
- **Replay** answers from the cache and makes no call. A key the cache does not hold is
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
  ([the draft](../wip/ADR-0028-AMENDMENT-REMOTE-MODELS.md)).

## 5. Budgets

- **One LiteLLM virtual key per segment**, minted by the operator, with a cap of $5 to start,
  raised on request. The caps are the operator's answer to Q13b.
- A key at its cap makes the gateway answer `no_answer` with `over_budget`. The cap is enforced by
  LiteLLM, not by the library; the library reports what LiteLLM refuses.
- **Defaults, all proposed and unmeasured** (check them on the first ten frames): timeout per
  segment, vision 20 s, planning 45 s, language 30 s; image limit 1,024 px and 4 MB; `max_items`
  10.

## 6. Routes, the perception process and the keys

- **Routes (Q12a).** LiteLLM is the default transport: OpenAI-compatible HTTP, an image as a data
  URL. A small native adapter reaches Gemini Robotics-ER 2, which is documented on Google's own
  endpoint and on no OpenAI-compatible route found. **The native adapter is untested.** Without a
  tested route, ER 2 cannot be tried.
- **Registry.** A registry says which model is registered to which segment, through a thin
  adapter: prompt template, output parser, coordinate convention.
- **The perception process** (package `outpost_perception`, `apps/perception`) is a program of the
  host service's, like `outpost-runner face`:
  - It starts before the referee, as a sibling of the navigator and not its child, because
    `truth_connections` counts one process id. It serves the camera socket the host service gives
    the referee in `reader_routes`.
  - Its frames come from a new image method of the camera contract (section 9). It never imports
    `outpost_runner` or `outpost_host`, never reads the truth, and its environment drops the
    truth token.
  - Its prompts and constraints come from the goal and the profile, never the scene file: a
    keep-out zone read from the scene would leak the truth to the model and the navigator.
  - From the navigator it is a sensor on a socket. Its network egress is a new trust boundary,
    which ADR-0044 reviews.
- **The keys' guard.** `NOT_INHERITED` in `outpost_runner.remote` is a denylist of four names
  (`OUTPOST_INSTALLATION`, `OUTPOST_TRUTH_TOKEN`, `OUTPOST_HOST_TOKEN`, `OUTPOST_SENSOR_TOKEN`);
  a denylist misses the next variable. The guard is the key file of section 3, plus a canary test
  that every navigator's environment lacks the gateway's names and any name matching `*_KEY` or
  `*_TOKEN`.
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
| `ALLOWED` | `outpost_modelgate` | empty: the caller writes the record (Q13b), so the library imports nothing of the lab |
| `ALLOWED` | `outpost_workshop` | gains `outpost_modelgate` (now `{runfile}`) |
| `ALLOWED` | the perception unit | `runfile` and `outpost_modelgate`; `outpost_sensor`'s `{runfile, robotgate}` is the precedent |
| `FORBIDDEN_MODULES` | the perception unit | `runfile.truthcopy`, `runfile.scenefile`, `runfile.scenemap`, as `outpost_sensor` |
| `ALLOWED` | the Observatory's server | only if the language segment is built |
| `ALLOWED` | the command of the experiment (B2) | `outpost_modelgate` |

Not listed, so forbidden: `navcore`, `duck_nav`, `armcore`, `outpost_host`, Mission Control and
the runner. Each consumer's `pyproject.toml` gains a path entry for the library. The experiment's
scoring is a runner command, because `outpost_runner` may not import the gateway: a command in
`libs/modelgate` calls the model and writes the results file; a runner command scores it.

Mission Control imports only `robotgate`, `runfile` and `missions` (AGENTS.md rule 3), so it
cannot import the gateway: see open question 1.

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
   places. Drafted separately: [the draft](../wip/ADR-0028-AMENDMENT-REMOTE-MODELS.md).
2. **ADR-0042 decision 4: the camera contract.** `runfile.cameracontract.CAMERA_CONTRACT` is 1:
   `hello`, `camera.info`, `camera.detect`, with a result of exactly the keys `kind, x, y, radius,
   z0, z1, range_m, confidence, source`. The image method is a change of that contract, with a
   version bump to 2 and its own schema. It returns an image and its depth, with the frame id and
   the intrinsics, to the perception process only: in a simulator a rendered image from the truth
   side, on a real robot from the sensor reader. The detection result gains pixel coordinates
   and the frame id; the arm navigator back-projects them with the profile's camera mount and the
   goal's surface height. The navigator never receives an image. This is not the navigator's
   contract 1.13.
3. **ADR-0042 decision 8: the channels.** A `calls` stream and its schema (section 2.1).
4. **Not an amendment of ADR-0022.** The perception process is a sensor the navigator asks; the
   truth is untouched. The reviewer is asked whether that reading is right.

## 10. What may leave the lab

- **Simulator frames** (rendered): allowed, on the free or the paid tier.
- **Recorded real frames and run text** (the operator's decision of 2026-12-25): allowed on
  Google's paid tier only, where inputs are not used to improve products. The free tier is never
  used for real frames.
- **No frames with people in them: proposed, for the operator to confirm.** Google's terms ask
  that the models be run away from identifiable persons. The arm plan's "Decided" section records
  that real frames with people in them are not sent; this RFC takes that as a proposed rule from
  Google's terms, not as a decision of the operator's, and asks him to confirm it. How a frame is
  known to hold a person is not specified here: see open question 3.

## 11. Ownership

**Agreed with the robotics lab session, 2026-12-25.**

| Session | Owns |
| --- | --- |
| Computer vision | this RFC and ADR-0044; `libs/modelgate` and its tests; the Workshop consumer; the `check_boundaries.py` rows; the `runfile.sensors` call-record stream |
| Robotics lab | step H1 (handing the runner a recording); the perception process as a host-service program; the key environment and the canary test; the `LlmPlanner` move; `CAMERA_CONTRACT` 2's image and depth method (rendered on the truth side); the Track C consumers |

**Reviews before any push, both ways.** The `MODULES` and `ALLOWED` rows and the call-record
schema go to the robotics lab session first, because H1 merges the record. `CAMERA_CONTRACT` 2
comes to the computer vision session first, because the Workshop reads cameras. The Workshop's
server (B3) puts network egress and a key into a server whose contract says nothing about either:
the computer vision session accepts that before B3. The Observatory's owner, the robotics lab
session, accepts it before any language-segment RFC.

## 12. Open questions

1. **How Mission Control's `LlmPlanner` reaches the gateway**, since Mission Control may not
   import `outpost_modelgate`: by a process or by HTTP (for example a `base_url` pointing at a
   recording proxy). Then who writes the call record of a planner call, and into which run, is
   undecided. `planner.json` loses its key either way (it has `api_key_env` and `api_key_file`
   today).
2. **The part-merge fit** of section 2.1: the `program` field, and how a viewer treats
   `/perception/calls`.
3. **Detecting a person in a frame** before it leaves, if the proposed rule of section 10 is
   confirmed.
4. **The bundle form of `model import`** (section 4).

## 13. Not verified

- **The ER 2 route.** Nothing in this RFC was run against Gemini Robotics-ER 2. The native
  adapter is untested, and no OpenAI-compatible route was found.
- **The live LiteLLM model list.** Which models the homelab's LiteLLM serves today was not read
  for this RFC.
- **Timeouts and limits.** The timeouts, the image limit, `max_items` and the $5 cap are proposed
  values, unmeasured.
- **Google's terms.** The person rule of section 10 is read from the arm plan, not from Google's
  text.
- **Not built:** every item in this RFC. The code claims about the part merge, `NOT_INHERITED`,
  `CAMERA_CONTRACT` and the profile were read in the code on 2026-12-25 and not run.

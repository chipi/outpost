# The model gateway: contracts for an RFC

Status: **proposed, not decided.** The draft contracts of Track B of [the arm plan](ARM-PLAN.md),
written so that an RFC can lift them. Nothing is built. The operator's direction of 2026-12-25 was
"a generic gateway and then segments per capability inside", with Gemini Robotics-ER 2 the first
model in it. Terms are in the plan's glossary. Facts about Google's model and the homelab's LiteLLM
are on [the experiment page](ARM-GEMINI-EXPERIMENT.md). Each section below is one decision point of
the RFC, so a review can change one without touching the rest.

## 1. The library, its boundaries and its consumers

- **Library:** `libs/modelgate`, package `outpost_modelgate`, standard library only. It is the lab's
  route to a model over a network. It is **not yet the only caller**: Mission Control's
  `LlmPlanner` (`libs/missions`, `planner.py`) is an OpenAI-compatible client with its key from
  `planner.json` (a key, `api_key_env` or `api_key_file`), wired into Mission Control. It records
  nothing and has no budget. **Recommendation: migrate it.** Mission Control then reaches the
  gateway by a process or by HTTP (for example a `base_url` pointing at a recording proxy), and
  `planner.json` loses its key. The alternative is to exempt it in the ADR, with a reason.
- **Parts:** a transport (OpenAI-compatible HTTP to LiteLLM by default, an image as a data URL; a
  native adapter for a model LiteLLM does not serve), a registry (which model is registered to
  which segment, with its thin adapter), the segments of 2, a recorder and cache, and limits.
- **Import table (`scripts/check_boundaries.py`).** `check()` skips a module that no `MODULES` entry
  names, so the first change is a `MODULES` entry for `outpost_modelgate`, for the perception
  process's package, for `armcore` and for the arm navigator's server package. Once mapped, a
  unit is default-deny (`ALLOWED` is a whitelist), so extra `FORBIDDEN_MODULES` rows for the
  navigators are redundant; the rows needed are the allowed ones:
  `ALLOWED["outpost_modelgate"]` (empty if the caller writes the record, `{"runfile"}` with
  `truthcopy`, `scenefile` and `scenemap` forbidden if the library does: the plan's Q13b), and the
  consumers: `outpost_workshop`, the perception unit, the Observatory's server (the language
  segment, if built) and the command of B2. `outpost_sensor`, the nearest precedent, is
  `{runfile, robotgate}`, not empty. Not listed, so forbidden: `navcore`, `duck_nav`, `armcore`,
  `outpost_host`, Mission Control, the runner. Each consumer's `pyproject.toml` gains a path entry
  for the library.
- **B2 is two commands.** A command in `libs/modelgate` calls the model and writes the results file;
  a runner command scores it, because `outpost_runner` may not import the gateway.
- **The perception process** (package `outpost_perception`, `apps/perception`) is a program of the
  host service's, like `outpost-runner face`:
  - It starts before the referee, as a **sibling** of the navigator, not its child, because
    `truth_connections` counts one process id; it serves the camera socket, which the host service
    gives the referee in `reader_routes`, and the connection count runs on its pid too.
  - Its frames come from a new **image method** on the camera server's side: in a simulator a
    rendered image with its depth, from the truth side; on a real robot, from the sensor reader.
  - It never imports `outpost_runner` or `outpost_host` and never reads the truth. Its environment
    drops the truth token.
  - Its prompts and constraints come from the goal and the profile, **never the scene file**: a
    keep-out zone read from the scene would leak truth to the model and the navigator.
  - A navigator reaches a model only through it: from the navigator it is a sensor on a socket, like
    the OAK. Its network egress is a new trust boundary, the first thing the gateway's ADR reviews.
  - **Consequence.** ADR-0028 decision 6 refuses a remote model on a real robot, so a goal that
    needs one cannot pass the simulator rehearsal ADR-0027 decision 5 asks of a real run. Remote
    models are the simulator's. **Planning proposals (B5) have no seam yet**: seam 7 carries
    detections only, so B5 needs its own method and contract.
- **Egress and keys elsewhere.** B3 (the Workshop's server) and the language segment (the
  Observatory's server) put network egress and a key into two servers whose contracts say nothing
  about either. The Workshop's owner is the computer vision session; the Observatory's is the
  robotics lab session. Both must accept it: the Workshop before B3, the Observatory before the
  language segment's RFC.

## 2. Request and response, per segment call

Every call is one JSON object in and one out, and both carry `contract_version` (an integer, 1
here; a reader refuses another major version, as the navigator contract does). Conventions that
hold for every segment:

- **Pixel coordinates.** The origin is the frame's top-left corner, `x` to the right, `y` downward,
  in the frame's own width and height, floats allowed. A model adapter converts its own convention
  (Gemini Robotics-ER's `[y, x]` in 0 to 1000 becomes pixels) and keeps the raw answer.
- **Encoding and size.** JPEG or PNG. The registry sets, per model, a longest side and a byte limit;
  the default is 1,024 px and 4 MB, to be checked against each model's page. An image over the
  limit is a `refused` answer, not a silent resize.
- **Labels.** Free lowercase text from the model, matched by the caller against the labels it
  asked for; an unknown label is kept as given.
- **Confidence** is optional and `null` when the model gives none (Gemini-ER gives none).

**Frame** (a field of every vision and planning request):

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
| `call` | the call record of 3, without the raw response | yes | none | the gateway |

`vision.describe` answers `{"text": "..."}` in place of `items`; `vision.segment` is offered only
for
a model that has it.

```json
{"contract_version": 1, "segment": "vision.point", "frame": {"id": "cam0-000123", "width": 640,
  "height": 480, "encoding": "jpeg", "data": "<base64>"},
 "query": {"labels": ["cube"], "max_items": 10}}
{"contract_version": 1, "status": "answer", "segment": "vision.point", "frame_id": "cam0-000123",
 "model": "er2", "items": [{"label": "cube", "x": 412.5, "y": 233.0, "confidence": null}],
 "call": {"request_sha256": "<hex>", "latency_ms": 1840, "tokens_in": 1500, "tokens_out": 300}}
```

**`planning.propose` request:** `contract_version`, `segment` `"planning.propose"` and `frame` as
above;
`task.verb` (string, `"pick_place"`, required, from the goal); `task.target.label` and
`task.destination.label` (strings, from the goal); `constraints.pose_frame` (`"base"` or `"world"`,
required, from the profile); `constraints.surface_z_m` (number, metres, from the goal);
`constraints.max_steps` (integer, default 8). **Answer:** `proposal.checked` (boolean, always false
from the gateway), `proposal.pose_frame`, and `proposal.steps[]`, each `{verb, pose?}`. The verbs
are a closed list: `move_to` (with `pose`), `grip_open`, `grip_close`. A `pose` is `x`, `y`, `z` in
metres and a unit quaternion `qw`, `qx`, `qy`, `qz`, in `pose_frame`. **Recommendation (the plan's
Q13c): a proposal is tool poses, not joint angles**, because IK stays the navigator's (it solves
each
pose and refuses an unreachable one), the model needs no robot model, and the reach map and keep-out
checks apply to poses. The arm side sets `checked` true only after those checks.

```json
{"contract_version": 1, "status": "answer", "segment": "planning.propose", "model": "er2",
 "proposal": {"checked": false, "pose_frame": "base", "steps": [
   {"verb": "move_to", "pose": {"x": 0.21, "y": 0.05, "z": 0.12, "qw": 1, "qx": 0, "qy": 0, "qz": 0}},
   {"verb": "grip_close"},
   {"verb": "move_to", "pose": {"x": 0.10, "y": -0.15, "z": 0.12, "qw": 1, "qx": 0, "qy": 0, "qz": 0}},
   {"verb": "grip_open"}]}}
```

**The language segment is deferred** to a later RFC (recommended): it has no schema here. The
Observatory's debrief (RFC-0050) is rule-based and is not replaced; a model paragraph, if ever
added, is shown beside the rule-based claims, labelled as model text with its call record. It sends
run text (the site, its layout) as well as frames, so the plan's Q11 covers text.

## 3. No answer, defaults, the call record, recording and replay

**A failure is a state, never an exception in a control loop.** The reasons are a closed list:
`timeout`, `over_budget`, `parse_failure`, `cache_miss`, `refused`.

```json
{"contract_version": 1, "status": "no_answer", "segment": "vision.point", "reason": "timeout",
 "detail": "no answer from er2 in 20 s"}
{"contract_version": 1, "status": "no_answer", "segment": "vision.point", "reason": "refused",
 "detail": "frame cam0-000125 is 2048 px on its longest side; the limit for er2 is 1024 px"}
```

**Numeric defaults, all proposed and unmeasured** (check on the first ten frames): timeout per
segment, vision 20 s, planning 45 s, language 30 s; image limit 1,024 px and 4 MB; `max_items` 10;
budget cap per segment key $5 (the plan's Q13b), raised on request. A key at its cap answers
`over_budget`.

**The call record** (one line of JSON in the calling process's part file):

| Field | Type | Required | Unit | Source |
| --- | --- | --- | --- | --- |
| `contract_version` | integer | yes | none | the gateway |
| `segment`, `model` | string, string (alias) | yes | none | the gateway |
| `mode` | `"live"` or `"replay"` | yes | none | the gateway |
| `settings` | object (temperature, thinking level, token limit) | yes | none | the registry |
| `prompt_template_version` | string | yes | none | the adapter |
| `request_sha256`, `image_sha256` | hex strings | yes | none | the gateway |
| `response_raw` | string | yes (empty on no answer) | none | the provider |
| `answer` | object or `null` | yes | none | the adapter's parser |
| `status`, `reason` | string, string or `null` | yes | none | the gateway |
| `latency_ms` | integer | yes | ms | the gateway |
| `tokens_in`, `tokens_out` | integer or `null` | yes | tokens | the provider |
| `started_at_ns` | integer | yes | ns, wall clock | the gateway |

No key or header is recorded. **A call record is not a sensor sample**: putting it in a run needs a
topic and a schema in `runfile.sensors`, an amendment of ADR-0042 (listed in 4). It reaches the
official run as a part, merged by `TruthCopy.add_part` (ADR-0022's amendment of 2026-12-17,
accepted), **which nothing yet hands a recording**: the plan's step H1 builds that, and recording
calls into a run waits for it.

- **The cache key** covers the segment, the model alias, the prompt-template version, the settings
  and the image's bytes (its hash).
- **Replay** answers from the cache and makes no call; a miss is `no_answer: cache_miss`.
  **Limits of replay.** It covers only unchanged navigator behaviour: if the navigator asks
  something else, the cache misses and the replay says nothing about it. And a cache keyed on an
  image hash **misses in a real-time simulator** (the next frame never repeats), so replay meets
  ADR-0028 decision 2 only for **frozen-frame sets**. A closed-loop run is recorded live and never
  promoted, until a lockstep simulator exists (the navigator v2 plan's B3).

## 4. Identity, keys, and the amendments the RFC carries

1. **Identity (ADR-0028 decision 2).** Decision 2 names a model by the SHA-256 of its exported
   files, and loading refuses a mismatch. For a remote model the artefact is the **whole sealed
   cache**: the recordings plus the prompt template and parser version, as one hashed bundle
   imported like an `.onnx` with `outpost-runner model import`, the load refusing a mismatch.
   `remote@<sha8>` is the bundle's first eight hash characters, and the profile's `models` block
   holds the full hash, so `_check_models` has the hash up front. Only a replay run is evaluated or
   promoted; a live call is recorded and shown, never named as a model.
2. **`runfile.profile` changes in four places:** the `PLUGIN` pattern (`name@version` only, so
   `remote@<sha8>` fails it), the `learned@` exemption (for `local_controller` alone),
   `_check_models` (which ties a name to its hash for `learned@` only) and the real-variant refusal
   (which names `LEARNED`). A `perception` interface in `INTERFACES` carries the name.
3. **Simulator only** (ADR-0028 decision 6); **never the last word** (decision 4): a point or a
   proposal passes the arm side's checks first.
4. **Camera contract (not the navigator's 1.13).** `runfile.cameracontract` has `CAMERA_CONTRACT =
   1`: `hello`, `camera.info`, `camera.detect`, with a result of exactly the keys `kind, x, y,
   radius, z0, z1, range_m, confidence, source`. The image method is a change of that contract with
   its own version bump (to 2) and schema, and an amendment of ADR-0042 decision 4. It returns
   an image and its depth, with the frame id and intrinsics, to the perception process only; the
   detection result gains pixel coordinates and the frame id, and the arm navigator back-projects
   them with the profile's camera mount and the goal's surface height. The navigator never
   receives an image.
5. **ADR-0042 amendment** for the call record's topic and schema (3).
6. **Keys.** `NOT_INHERITED` in `outpost_runner.remote` was a denylist of four names (replaced by
   the allowlist `runfile.childenv.inherit`, RFC-0053 part 2, after this page was written); a denylist
   misses the next variable. **Recommendation:** the key lives in a file whose path alone is in the
   environment, read only by the perception process (or an allowlist environment for it), plus a
   canary test that every navigator's environment lacks the gateway's names and any name matching
   `*_KEY` or `*_TOKEN`. This stops accidents, not code run by the same user, which can read
   `/proc/<pid>/environ`. `planner.json`'s `api_key_env` is a second route to a key and is closed
   by moving the planner (1).
7. **A new ADR, "One model gateway, segmented by capability".** Points: one library is the lab's
   route to a model (with the planner moved or exempted); capabilities are segments with
   model-neutral typed contracts; every call is recorded and replay is the only evaluable mode;
   keys and budgets are LiteLLM virtual keys, one per segment, minted by the operator, never in a
   repository or a navigator's environment; the import table says who may import it; a navigator
   reaches a model only through a perception process; every failure is one of five reasons.
8. **Not an amendment of ADR-0022.** The perception process is a sensor the navigator asks; the
   truth is untouched. The reviewer is asked whether that reading is right. One joint ADR-0028
   amendment serves this plan and the navigator v2 plan's Track C.

## 5. Non-goals

- No streaming: Gemini Robotics-ER 2's streaming endpoint (a Live API) is out of this RFC.
- No model in a real robot's loop before the safety review (ADR-0028 decision 6).
- No segment for the language case until its own RFC.

# Gemini-ER pointing: the facts and the first experiment

Status: **proposed, not decided.** The facts about the first model of Track B of [the arm
plan](ARM-PLAN.md) and the protocol of its first experiment, through the vision segment of the
model gateway ([the contracts](ARM-MODELGATE.md)). Terms are in the plan's glossary. Tier T1 ran on
2026-12-25 (section 5); T2 and T3 have not, and need the operator's answers to the plan's Q11 to
Q13 first.

## 1. What the first model is (re-read 2026-12-25)

Read on 2026-12-25 from [Google's robotics
overview](https://aistudio.google.com/docs/robotics-overview):

- The model is in preview. Its ids are `gemini-robotics-er-2-preview` (built on Gemini 3.5 Flash)
  and `gemini-robotics-er-2-streaming-preview` (for the Live API). ER 1.6 was deprecated on
  2026-08-31.
- It points at objects, tracks them in video, detects with boxes, plans trajectories, runs code on
  an image and orchestrates tools. A point comes back as JSON `{"point": [y, x], "label": ...}`
  normalised to 0 to 1000.
- Prices per million tokens: free on the free tier, where the page says inputs are used to improve
  Google's products; on the paid tier $1.00 in and $5.00 out through 2026-12-31, then $2.00 and
  $10.00; batch half of those; the page says the paid tier's inputs are not used that way.
- The privacy notice says the models may collect data from identifiable persons and asks that they
  be operated in areas without them where practicable. The page leaves robot safety to the user.
- **Its documented call is Google's `interactions` endpoint** (`/v1beta/interactions`). The page
  does not mention an OpenAI-compatible route.

## 2. What was checked about the route (2026-12-25)

- **Google's OpenAI-compatible endpoint** (`/v1beta/openai/`, read at
  [ai.google.dev/gemini-api/docs/openai](https://ai.google.dev/gemini-api/docs/openai)): its
  examples use other Gemini models and it does not list the robotics-ER models. Whether ER 2 is
  served there, and whether its point and box output survives, is **unverified**. Testing it
  needs a Gemini key, which the plan does not ask for.
- **OpenRouter's public model list:** 490 models, none named robotics or ER 2.
- **The homelab's LiteLLM gateway**, read-only from `agentic-ai-homelab` at commit `84bd6609`
  (`docs/recipes/agent-access.md`, section 9, and `infra/litellm/config.yaml`). It serves an
  OpenAI-compatible API on the mini and hands out per-project virtual keys with a model list and a
  budget, which the operator mints (the `mint-credential` skill). The robot already has one, the
  key `robotics-brain` (models `robot-vlm`, `robot-planner`, `robot-vlm-gemma`; $10 per 30 days;
  proven with an image; a copy on the X3), from RFC-0004. The config's aliases are Qwen3-VL-30B-A3B
  and Gemma 4 through OpenRouter, a `vision` and a `vision-cloud` alias and the vision bake-off's
  aliases (including Gemini 4 models through OpenRouter). **No alias serves a Gemini Robotics-ER
  model.** The live `/v1/models` needs a key, so the live list is not read.
- **So** ER 2 joins the gateway one of two ways: LiteLLM is taught a route to it (its Gemini
  provider, or a pass-through to `interactions`; neither tested), or the gateway library carries a
  small native adapter for it behind the same segment contract. The plan recommends the adapter,
  with LiteLLM carrying the other models; this is untested.

## 3. Cost, keys and privacy

Cost of the experiment, as arithmetic on assumed token counts that are **not measured**: 200 frames
at about 1,500 input tokens and 300 output tokens is 0.3 M in and 0.06 M out, about $0.6 at the
paid prices above and about $1.2 from 2027-01-01. Check it on the first ten frames. The budget is
the cap on the segment's LiteLLM key; a key at its cap answers `over_budget`. Only rendered frames
of the simulator go on the free tier. Real frames of the operator's home go only on the paid tier,
if at all (the plan's Q11). The keys are the operator's to create and are handled under the global
rules: a mode-600 file, an environment variable to the one process, never a browser, a run, a log or
a commit.

## 3a. What a live probe showed (2026-12-25)

Four calls to the homelab's LiteLLM (version 1.96.2) with the existing `robotics-brain` key, from
throwaway scripts that were not committed; total cost about $0.00007:

- **The key's models:** `/models` lists `robot-vlm`, `robot-planner` and `robot-vlm-gemma` only.
- **A bad key:** 401, type `token_not_found_in_db`. The body echoes the key's last four characters
  (`sk-...1234`) and its hash, so the gateway's redaction must remove both.
- **A model the key may not use:** 403, type `key_model_access_denied`.
- **An image call** to `robot-vlm` (`openrouter/qwen/qwen3-vl-30b-a3b-instruct`), a 640x480 PNG as
  a data URL in `image_url`: 200 in 1.29 s; 356 prompt and 24 completion tokens; `usage.cost`
  6.78e-05, also in the `x-litellm-response-cost` header, with the key's spend and cap in
  `x-litellm-key-spend` and `x-litellm-key-max-budget`.
- **Coordinates are per model.** Asked for a pixel box of a red square at [213, 160, 320, 240],
  Qwen3-VL answered [308, 320, 488, 480]. That is not pixels, and it fits 0 to 1000 normalised
  [x0, y0, x1, y1] coordinates: the true box there is [333, 333, 500, 500], and the answer converts
  to about [197, 154, 312, 230] pixels, within 16 px of the truth. One call; not a measure of
  accuracy. ER 2 is documented as 0 to 1000 in [y, x] order.
  The coordinate convention therefore belongs to each model's adapter entry, with the prompt and
  the parser.
- **A key over its budget** (a throwaway key the homelab session minted with a $0.000001 cap, one
  call): HTTP **429**, type `budget_exceeded`, message `Budget has been exceeded! Key=<alias>
  (sk-...<last4>) Current cost: …, Max budget: …`. So `over_budget` is read from the type, before
  the status: a 429 is otherwise `unavailable`. The message echoes the key's alias and last four.
- **ER 2 through LiteLLM** (the homelab session, 2026-12-25): the alias `robot-er2` is
  `gemini/gemini-robotics-er-2-preview` on the operator's paid-tier key, through LiteLLM's Gemini
  provider (generateContent). Google answers 200 for the model with that key, and an image call
  went through LiteLLM to Google, which answered 402 RESOURCE_EXHAUSTED ("prepayment credits are
  depleted"); LiteLLM returns that to the caller as **HTTP 500** (`APIConnectionError`), which the
  gateway reads as `unavailable`. So the route works and **no native adapter is needed**; the
  budget stays LiteLLM's. A successful answer, and so ER 2's point format through this route, is
  not yet seen: the Google project needs credits. The lab's key is `robotics-vision` (`robot-vlm`
  and `robot-er2`, $5 per 30 days).
- **ER 2's first answers** (2026-12-25, after the operator added credits; two calls with the
  `robotics-vision` key, the same 640x480 red square at [213, 160, 320, 240] px):
  - a point request in Google's documented form: `[{"point": [416, 416], "label": "red square"}]`
    in 2.95 s (1,115 tokens in, 152 out). The square's centre is [417, 416] in normalised [y, x],
    so the point is off by one unit;
  - a box request: `[{"box_2d": [333, 332, 500, 500], "label": "red square"}]` in 1.65 s (1,107 in,
    233 out): [ymin, xmin, ymax, xmax] normalised 0 to 1000, against the true [333, 333, 500,
    500];
  - both answers came inside a Markdown `json` code fence, which the library's parser strips;
  - the response-cost header was not among the headers read on these replies (not checked further).
  Two calls on one synthetic image: the format is confirmed, not ER 2's accuracy.
- **So no native ER 2 adapter is built:** LiteLLM's Gemini provider serves ER 2, and the budget
  stays LiteLLM's.

## 4. The experiment

**Question.** Does ER 2's pointing find the objects that the OAK's detections and the iPhone's
frames show, and how well, at what cost and how steadily? With a second model registered to the
same segment (the gateway's `robot-vlm`, Qwen3-VL), is ER 2 better than an open model?

**Calls.** The experiment calls the vision segment's `point` and `detect`, never a provider. Every
call is recorded, and the results are reported from a **replay** of the recorded calls, so that
they can be repeated offline.

**Ground truth is the problem.** The OAK's detections are another model's output, not truth, and
the OAK's driver has not run on real hardware (the computer vision handover of 2026-12-24: only the
fake device and a stub of the SDK). So there are three tiers, and only the first two have truth:

| Tier | Frames | Truth | Needs |
| --- | --- | --- | --- |
| T1 | MuJoCo renders with cubes at known poses, projected to pixels | exact | no hardware; the arm's camera, or earlier a plain render |
| T2 | Recorded OAK and iPhone colour frames, boxes labelled by hand (about 50 frames) | the labels | the devices plugged in and recorded: the operator's |
| T3 | The same frames, the model against the OAK's own boxes | none: agreement only | T2's frames and a real OAK stream |

**T1 is a script that assembles its own stack.** That is acceptable only because it never yields an
evaluated run: its results are a table here, not a run of the lab, and a plain render is not the
core path. Once the arm's camera exists, T1 runs on it.

Measures: a point inside the labelled box (rate), centre error in pixels, label agreement, five
repeats of one frame (spread: determinism), latency, and cost per frame.

**Where it runs.** First (step B2) as a command that reads recorded frames and writes a results
file, with the gateway's key in its environment, run by the operator. Then (B3) the Workshop's
server calls the gateway and the detections view shows the answer as an overlay labelled with its
source and model: the browser never calls a provider, holds no key and computes nothing. That is
network egress and a key for the Workshop, which are new for that app: the gateway's ADR reviews
them. A bench of kind `detections` with a `labels` truth source scores it, an RFC-0042 amendment (a
bench's `truth.source` today is `sim`, `tape`, `iphone`, `marker` or `calibration`). The view's
`boxes` carry a `confidence` (`apps/workshop/CONTRACT.md`) that ER 2 does not give; the view must
take a box with none, or the comparison lives beside it.

**Phase 2, in plain words.** On 2026-12-24 the operator chose a Workshop on each machine that has
sensors (the computer vision handover's "Phase 2, option (a)"). The real arm plugs into the X3,
so the X3's Workshop is where recorded frames and the arm meet.

**Done when:** the table of T1 results exists for ER 2 and for Qwen3-VL, and a replay of the
recorded calls makes no call (a test with the network blocked).

## 5. T1 results (2026-12-25)

Built: `libs/mujoco`'s `outpost_mujoco.render` (an offscreen pinhole-camera render with the
projection, tested against a known box) and `scripts/experiments/b2_vision.py` (three steps:
`render`, `call`, `score`; tested by `scripts/experiments/test_b2_vision.py`). It is a script that
assembles its own stack, as section 4 allows for T1: its output is this table, not a run of the lab.

### What was run

- **Frames.** 200 renders at 640x480, vertical fov 50 degrees, MuJoCo 3.10.0 offscreen (EGL,
  software), of a floor and 1 to 4 objects (518 in all: 41 frames with 1, 52 with 2, 55 with 3, 52
  with 4). Each object is a red, blue, green or yellow cube (one side) or box (three sides, the
  longest at least 1.3 times the shortest), every side 25 to 60 mm, at a random position within 10
  cm of the origin and a random yaw, the footprints not touching. A colour occurs once per frame.
  The camera looks at a point within 2 cm of the origin from 0.40 to 0.65 m, at 35 to 75 degrees of
  elevation, any azimuth. Lighting is varied per frame: the headlight's ambient (0.12 to 0.45) and
  diffuse (0.15 to 0.55), one directional light with shadows (diffuse 0.25 to 0.9, elevation 30 to
  85 degrees, any azimuth, a slight tint), and one of six floor colours (light grey, mid grey, dark
  blue-grey, beige, dark brown, white).
- **Seeds.** Frame `i` is `numpy.random.default_rng([20261225, i, attempt])`; a scene is redrawn (a
  new attempt) only when no object in it is at least half visible. Every frame used attempt 0. The
  point target is drawn from the visible objects with the generator `[20261225, i, 0, 1]`.
- **Truth.** Each object's 8 corners projected with the camera's intrinsics; the truth box is the
  bounding box of the projected corners, clipped to the frame; the visible centre is the centroid of
  the object's pixels in a segmentation render. An object is skipped when its visible pixels are
  under half of the area of its projected silhouette: 2 of the 518, in frames 86 (visible fraction
  0.38) and 128 (0.30); both stay in the truth file as skipped, are not asked for, and a detection
  that matches one is neither a hit nor a false positive.
- **Calls.** Through `libs/modelgate`'s `Gateway` only. `vision.point` once per frame for one named
  visible object (the query label "the red cube" or "the blue box": a cube has equal sides, any
  other is "box"); `vision.detect` with labels `["*"]` on every 4th frame (50 frames); both models,
  `robot-er2` (coordinates `yx1000`) and `robot-vlm` (Qwen3-VL, `xy1000`), registered for the run
  with the LiteLLM base from the key file, no settings (the model's own defaults, so ER 2's thinking
  is at its default), a 60 s timeout. `origin` is `sim`. Five more `vision.point` calls on frame 0
  for each model gave the repeats. The prompts are the adapter's (`openai-compat-2`), one per model
  and segment; the replay key holds their hashes.
- **Cost guard.** After 10 frames: $0.0487, so $0.97 for 200 frames against a $1.50 limit: it went
  on. No `over_budget`; the $2.00 cap was not near. **Total spend $0.7562** (ER 2 $0.7299, Qwen3-VL
  $0.0262), 510 calls, 777 s, summed from the records' `cost_usd`. The key's own spend header read
  only $0.0001 higher than at the start after 10 frames and $0.7371 at the end, so it lags the
  calls; the records' sum is the figure used.
- **Sealed cache.** 490 requests (500 answered calls, 10 repeats of one request), identity
  `550a27d5476d2d68cd213bf6ea202d8afe2e5c1fad12a0a1e21ff32a3b93ab48`. The scoring step loads it and
  replays every request in replay mode. `test_b2_vision.py` runs the scorer with every connection
  refused and counts 0 attempts, and shows the block is real (a live call under it is refused).
- **Where the files are.** Committed in `datasets/b2-vision-t1/` (its README)
  (frames, truth, every call record, the sealed cache, `results.json`, a manifest of sha256), 5 MB;
  `score --out datasets/b2-vision-t1` rebuilds the table offline.

### Results

| | `robot-er2` (Gemini Robotics-ER 2 preview) | `robot-vlm` (Qwen3-VL 30B-A3B) |
| --- | --- | --- |
| `vision.point` calls, answered | 200, 199 | 200, 199 |
| point inside the truth box, of all 200 calls | 160 (80.0 %) | 199 (99.5 %) |
| point given at all (a non-empty answer) | 160 | 199 |
| point inside the box, of the points given | 160 of 160 | 199 of 199 |
| empty answer (`[]`: "I see none") | 39 (cubes 23 of 123, boxes 16 of 77) | 0 |
| centre error, px, median / p90 (against the visible centre) | 1.1 / 2.8 | 3.2 / 5.7 |
| `vision.detect` calls, answered | 50, 50 | 50, 42 |
| detect recall at IoU 0.5 (126 visible objects; no answer counts as missed) | 124 (98.4 %) | 115 (91.3 %); 98.3 % on the 42 answered |
| detect precision at IoU 0.5 | 100.0 % (125 boxes) | 98.3 % (117 boxes, answered frames) |
| label names the colour (matched boxes) | 11.3 % | 0.0 % |
| label names a cube, block or box | 100.0 % | 96.5 % |
| repeats on frame 0 (6 calls): answers; spread of the point | 5; sd 0.4 px in x, 0.2 px in y, widest pair 1.4 px; 3 distinct | 6; sd 0.6 px in x, 1.5 px in y, widest pair 4.4 px; 6 distinct |
| latency, ms, median / p90, point | 2196 / 3227 | 1740 / 3157 |
| latency, ms, median / p90, detect | 2246 / 4058 | 4564 / 7243 |
| cost per frame, USD (its point call, and its detect call on every 4th) | 0.00359 | 0.00013 |
| no-answer reasons (live calls, 510 in all) | `parse_failure` 1 | `parse_failure` 9 |

The repeats' spread is read from the live records of that one request (replay returns the first
answer for a key and cannot show a spread); everything else is from the replay. Latency and cost are
the live calls' (replay does not carry them).

### What it shows, and what it does not

- Pointing, once the model answered with a point: both were always inside the box (ER 2 160 of 160,
  Qwen3-VL 199 of 199), with ER 2's points closer to the visible centre (median 1.1 px against 3.2
  px). Neither number says which is "better" on its own: the difference between them is that ER 2
  declined to point in 39 of 200 calls (20 %), Qwen3-VL in none. The empty answers show no link in
  this data to the colour (8 to 11 of each colour), the number of objects (7 to 14 of each count),
  the shape (20 % of cubes, 21 % of boxes) or the box's area (median 3829 px2 for the empty ones,
  3500 px2 for the others). Why is unknown.
- Detection of the objects in the frame: both found 98 % of the visible objects when they answered.
  Qwen3-VL gave no answer on 8 of 50 detect calls, and one of 200 point calls, and ER 2 on one point
  call: in all ten the reply was JSON the adapter refuses (`parse_failure`): a single bare object
  instead of a list (7 times), objects separated by a comma with no brackets (once), a list inside
  `{"objects": ...}` (once, ER 2), a bare object for a point (once). The readable answer is in each
  record's `response_raw`. The gateway's parser was
  then made tolerant of those three shapes (`openai-compat-3`, with these ten texts as its tests, which
  now read all ten: 8 bare objects, 1 comma-separated list, 1 wrapper). The recorded results are
  the run's, read by `openai-compat-2`; they were not changed.
- Labels: asked for "every distinct object", with the prompt saying `<lowercase name>`, the models
  named the kind of object (cube, block) and not the colour. This measures the prompt, not the
  models' eyes: colour was never asked for.
- Latency: point calls take about 2 s for both; ER 2's detect calls take as long as its point calls,
  Qwen3-VL's about 2.6 times as long.

### Not covered

- Real frames: T2 (the OAK's and the iPhone's recorded frames, hand-labelled) and T3 (agreement with
  the OAK's own boxes) have not run.
- The arm's camera, a wrist camera, a depth channel, motion blur, sensor noise, JPEG compression
  (the frames are lossless PNG), a real table texture, glare, anything but four saturated colours on
  a plain floor, objects over 60 mm or under 25 mm, a cluttered scene, a named object that is not in
  the frame (no negative queries), two objects of one colour, a query that names a position or an
  attribute ("the left one").
- A second prompt for either model, ER 2's `thinking` settings other than the default, Qwen3-VL's
  temperature, the Gemini native route, `robot-vlm-gemma` and the other models on the key. The
  points were asked for in 0 to 1000 normalised coordinates, as section 3a found; pixel coordinates
  were not compared.
- More than one run: 200 frames and 6 repeats on one frame say little about run-to-run drift or the
  preview model changing.
- Confidence intervals: with 200 calls, ER 2's 80.0 % and Qwen3-VL's 99.5 % are far apart, but the
  98.4 % and 98.3 % recalls (126 objects) are not distinguishable.
- Costs are LiteLLM's reported `usage.cost`, present on every call (none missing); Google's own invoice
  was not read.

### Caveats

- Synthetic cubes are not the operator's home: a plain floor, four saturated colours, one object
  size range, a camera 0.4 to 0.65 m away. A result here does not predict one on the OAK's or the
  iPhone's frames.
- One prompt per model, the adapter's: a different wording could move the empty answers, the label
  colours and the parse failures.
- ER 2 ran at its default thinking settings through LiteLLM's Gemini provider, so its cost and
  latency are of that setting.
- The 60 s timeout was chosen for ER 2's thinking; no call timed out. The slowest call was a
  Qwen3-VL point call at 21.1 s (the next slowest, 8.9 s); ER 2's slowest took 5.7 s.
- The point target is named "box" for any object that is not a cube, which a model could read as
  "the box" in a bigger sense; ER 2's empty answers were not higher for boxes, so it does not
  explain them.

### Commands

```text
make build-robot ROBOT=lego                                      # the meshes (not needed by T1 itself; the library's tests use them)
libs/simhost/.venv/bin/outpost-host lock -- libs/mujoco/.venv/bin/python scripts/experiments/b2_vision.py render --out $TMPDIR/b2-vision-t1
libs/mujoco/.venv/bin/python scripts/experiments/b2_vision.py call  --out $TMPDIR/b2-vision-t1 --env-file ~/robotics-lab/vision-litellm.env
libs/mujoco/.venv/bin/python scripts/experiments/b2_vision.py score --out $TMPDIR/b2-vision-t1
```

The key file holds three variables; the script reads two of them with
`outpost_modelgate.keyfile.read_key_file(path, var=...)`, which checks the mode, the owner and
links and never prints a value.

A rescore with the tolerant parser is a separate, later run: it needs the ten replies read again
from `calls.jsonl`, not a new call, and its table is a new section, not an edit of this one.

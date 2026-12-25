# Gemini-ER pointing: the facts and the first experiment

Status: **proposed, not decided.** The facts about the first model of Track B of [the arm
plan](ARM-PLAN.md) and the protocol of its first experiment, through the vision segment of the
model gateway ([the contracts](ARM-MODELGATE.md)). Terms are in the plan's glossary. Nothing here
has run. The experiment needs the operator's answers to the plan's Q11 to Q13 first.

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
  Two calls on one synthetic image: the format is confirmed, not ER 2's accuracy. (no Google key
  exists in the homelab's
  LiteLLM; LiteLLM's model map lists `gemini/gemini-robotics-er-2-preview`, which is not proof
  that the model answers there).
- **So the native ER 2 adapter waits** for that call: if LiteLLM's Gemini provider serves ER 2,
  no native adapter is built, and the budget stays LiteLLM's.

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

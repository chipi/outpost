# The vision segment's first experiment: Gemini-ER pointing

Status: **proposed, not decided.** The protocol for the first experiment of Track B in [the arm
plan](ARM-PLAN.md) (section 3): the model gateway's vision segment, with Gemini Robotics-ER 2 as
the first model registered to it. It needs the operator's Q11a, Q11b, Q11c, Q11f, Q12a and Q12b
first. Written 2026-12-25; nothing here has run. The Gemini facts were re-read from Google's
robotics overview on 2026-12-25; the route to the model is unverified (the plan's 3.2).

**Question.** Does ER 2's pointing find the objects that the OAK's detections and the iPhone's
frames show, and how well, at what cost and how steadily? And, with a second model registered to
the same segment (the gateway's `robot-vlm`, Qwen3-VL), is ER 2 better than an open model?

**Calls.** The experiment calls the vision segment's `point` (and `detect`), never a provider. The
adapter turns ER 2's `[y, x]` in 0 to 1000 into pixel coordinates of the frame and keeps the raw
answer. Every call is recorded; the experiment's results are reported from a **replay** of the
recorded calls, so that they can be repeated offline (the plan's 3.5).

**Ground truth is the problem.** The OAK's detections are another model's output, not truth, and
the OAK's driver has not run on real hardware (the computer vision handover of 2026-12-24: only the
fake device and a stub of the SDK). So the experiment has three tiers, and only the first two have
ground truth:

| Tier | Frames | Truth | Needs |
| --- | --- | --- | --- |
| T1 | MuJoCo renders with cubes at known poses, projected to pixels | exact | no hardware; A9's camera, or earlier a plain render |
| T2 | Recorded OAK and iPhone colour frames, boxes labelled by hand (about 50 frames) | the labels | the devices plugged in and recorded: the operator's, and Phase 2 (below) |
| T3 | The same frames, the model against the OAK's own boxes | none: agreement only | T2's frames and a real OAK stream |

**T1 is a script that assembles its own stack.** That is acceptable only because it never yields an
evaluated run: its results are a table in this experiment, not a run of the lab, and a plain render
is not the core path. Once A9's camera exists, T1 runs on it.

Measures: a point inside the labelled box (rate), centre error in pixels, label agreement, five
repeats of one frame (spread: determinism), latency, and cost per frame. A test holds the `[y, x]`
conversion to pixels.

**Where it runs.** First (B2) as a command that reads recorded frames and writes a results file,
with the gateway's key in its environment, run by the operator. Then (B3) the Workshop's server
calls the gateway and its detections view **shows** the answer as an overlay labelled with its
source and model: the browser never calls a provider, holds no key and computes nothing. That is
network egress and a key for the Workshop, which are new for that app: the gateway's ADR reviews
them. A bench of kind `detections` with a `labels` truth source scores it, an RFC-0042 amendment (a
bench's `truth.source` today is `sim`, `tape`, `iphone`, `marker` or `calibration`). The view's
`boxes` carry a `confidence` (`apps/workshop/CONTRACT.md`) that ER 2 does not give; the view must
take a box with none, or the comparison lives beside it.

**Phase 2, in plain words.** On 2026-12-24 the operator chose a Workshop on each machine that has
sensors (the computer vision handover's "Phase 2, option (a)"). The real arm plugs into the X3,
so the X3's Workshop is where recorded frames and the arm meet.

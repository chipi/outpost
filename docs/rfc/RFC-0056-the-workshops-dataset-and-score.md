# RFC-0056: The Workshop's dataset and Score

**Status:** Accepted by the operator, 2026-12-26, with two answers: the datasets live in the
Workshop machine's data folder (section 1), and the build order is Label (W1c) before Score (W1d)
(section 6). W1c (Label) is built (2026-12-26, branch `w1c-label`, not yet on `main`); W1d
(Score) is not. It is the server side of the Workshop's tools W1c (Label) and W1d
(Score); W1a and W1b are
[RFC-0055](RFC-0055-the-workshops-model-tools.md).
**Date:** 2026-12-25
**From:** the operator, 2026-12-25: approved the W1 mockup, round 2
([version 2](https://claude.ai/artifact/XyPeksa4Aga5J26b7NCsnZ)) and every recommendation in its
notes. [PRD-007](../prd/PRD-007-workshop.md) FR12 records what was decided.
**Builds on:** [RFC-0055](RFC-0055-the-workshops-model-tools.md) (the held frame, the ask, the calls
file, the people rule), [RFC-0052](RFC-0052-the-model-gateway.md) (the call record, the key, the
budget), [ADR-0044](../adr/ADR-0044-one-model-gateway-segmented-by-capability.md),
[RFC-0042](RFC-0042-the-workshop.md) (the Workshop's benches), and RFC-0054 (proposed, on another
branch, not linked here: a detector of the lab's own, its dataset and its detections bench).

## Summary

W1c turns a person's decisions on a held frame into labelled frames kept on the Workshop machine:
accepted boxes with their provenance, and rejected boxes kept as recorded negatives. A dataset is a
draft that a person freezes into a numbered revision with its own sha256, and exports as COCO or
YOLO. W1d scores detectors on those frames in one table, with a cost estimate before any call and a
budget cap of its own.

## Terms used in this RFC

- **IoU:** intersection over union, the overlap of two boxes: the area they share divided by the
  area they cover together. 1 is the same box, 0 is no overlap.
- **OAK:** the OAK-D Lite camera. It runs a small object detector on its own chip.
- **D435f:** the Intel RealSense D435f depth camera. It has no detector of its own.
- **ER 2:** Gemini Robotics-ER 2, the cloud vision model the first calls go to.
- **LiteLLM:** the lab's proxy that holds the provider keys and caps each virtual key's spend.
- **SealedCache:** the gateway library's read-only store of earlier answers, which a replay reads.
- **COCO, YOLO:** two common file formats for labelled images. COCO is one JSON file; YOLO is one
  text file per image with normalised boxes. Also the name of a dataset of 80 everyday classes (COCO)
  that the OAK's pinned detector was trained on.
- **Camera's boxes:** what the OAK's own detector found on a frame, as the page showed them. One
  name for them throughout.
- **Held frame, call record, people tick:** as in RFC-0055.
- **Draft, revision:** a dataset's working copy, and a frozen state of it with its own sha256.
- **B2:** the arm plan's first experiment, a command that asks ER 2 about rendered frames.

## What this RFC takes from RFC-0054

RFC-0054 (proposed) is on the branch `arm-plan` only. It is not on `main`, so nothing here links to
it and a reader of this RFC cannot open it. Everything this RFC relies on is stated here in full. If
RFC-0054 changes, the statements below are what this RFC means, and they would need updating.

- **A box's provenance fields** (RFC-0054 section 3.1, its own guesses): `class`, `proposer`
  (`model:<alias>` with the call record's id, or `person`), `confirmed_by`, `confirmed_at` and
  `edited` (true when a person changed a proposed box). A box points at the gateway's call record
  and does not copy it. A model's box has no confidence.
- **A dataset's identity** (RFC-0054 section 3.2, after RFC-0045): a name, a revision and a sha256.
  A held-out set is its own frozen artefact, never edited, and a training set names the held-out hash
  it excludes. One unit per dataset. The manifest records which stream each frame came from, because
  the labels' pixels are that stream's.
- **The 20 % rule** (section 3.2): a held-out set has at least 20 % negative frames, meaning frames
  with no object of any class, so that a false-positive rate can be measured. The same section
  requires at least 60 instances per class, at least 5 recordings with varied light and placement,
  and a split by recording, not by frame.
- **Blind labelling** (section 3.2): the person labelling a held-out frame never sees a proposal on
  it. The held-out set is made by a draw-only tool.
- **The people rule for a training set** (section 3.3 and its question 2): whether a frame with
  people may be in a local training set, and whether real frames may go to the DGX (the lab's GPU
  machine) at all, is the operator's to answer. The proposed default is that such a frame is excluded
  until they say otherwise.
- **The detections bench** (section 3.6, an amendment of RFC-0042 section 3.5): a new file shape, a
  `recorded` mode that scores frames already recorded, and a different score (recall, precision and
  the false-positive rate per class at a stated IoU, with the counts). It scores the candidate, the
  pinned COCO model as a baseline that is zero by construction, and the vision models from recorded
  calls. The IoU, the thresholds and the pass rule are fixed before the results are read
  (ADR-0028 decision 5).

## What the operator decides

**Already theirs (2026-12-25).**

- The four tools, optional, with Label and Score as tools 3 and 4 (PRD-007 FR12).
- Rejected boxes are kept as recorded negatives.
- Score shows the number of calls and the cost before it runs.
- **Score shares the vision key (2026-12-26).** There is no second key and no second cap. A scoring
  batch counts against the same $5 as Ask. This replaces the separate Score cap decided on
  2026-12-25, and removes the exception to RFC-0052's "one key per segment".
- The D435f's "local detector: not built" row is shown.

**Accepted, 2026-12-26.**

1. **The dataset's place** (section 1): `datasets/` and `heldout/` in the Workshop machine's data
   folder, as RFC-0054 (proposed) places them.
2. **The build order** (section 6): Label first, then Score.

**Asked of them now.** Nothing new. The open questions of section 7 are open.

## 1. The dataset

**Aligned with RFC-0054 (proposed) sections 3.1 to 3.3, and an addition to them.** The field names
below are that RFC's guesses, kept so the two do not drift.

- **Where (accepted by the operator, 2026-12-26).** The Workshop machine's data folder
  (`runfile.layout.data`), in `datasets/<name>/`, and, separately, `heldout/<name>/`. The frames are
  pictures of a real room and stay on that machine. The deployed Workshop container mounts no data
  folder today (CONTRACT, "How it is deployed"). The deploy would gain a read-write mount of these two
  folders and nothing else.
- **A draft and its revisions.**
  - `datasets/<name>/draft.json` is the working list that Label appends to. It has no identity, and
    the tab's counts are its counts.
  - `POST datasets/{name}/freeze` writes `datasets/<name>/rev-<N>.json`, the manifest below. Its
    identity is the sha256 of the document's canonical form, the rule of RFC-0052 section 4 (UTF-8,
    keys sorted, no whitespace, integers written without a fraction).
  - The name, the revision number and that sha256 are the dataset's identity (RFC-0045; RFC-0054
    section 3.2). A revision is never edited. A fix is a new revision.
  - Frames are `datasets/<name>/frames/<sha256>.jpg`: the bytes the page uploaded, never re-encoded.
- **A frame's entry** is `{sha256, unit, stream: "color", width, height, encoding, color_order,
  captured_at_ns, people_checked: {by: "operator", at}, recording: null, split: null,
  device_detections: {model_sha256, threshold, boxes} | null, boxes: [...], rejected: [...]}`.
  - `stream` is recorded because the labels' pixel space is that stream's (RFC-0054 section 3.2).
  - `recording` and `split` are empty. A held frame belongs to no recording, and RFC-0054 splits by
    recording (open question 1).
  - `device_detections` holds what the camera's chip found on this frame, with the model's checksum
    (AGENTS.md rule 7), so that Score can rate the chip without a device.
  - Every box is in the pixels of the stored frame: `x0, y0` the top-left corner and `x1, y1` the
    bottom-right, as in RFC-0055 section 2.
- **An accepted box** carries RFC-0054's provenance with its names unchanged: `{class, x0, y0, x1, y1,
  proposer, confirmed_by, confirmed_at, edited}`.
  - `proposer` is `model:<alias>` with `call: {request_sha256, started_at_ns}`, or `person` (drawn
    by hand). The call points at the call record and does not copy it.
  - `edited` is true when a person moved a proposed box. A model's box has no confidence.
- **A rejected box is kept as a recorded negative (the operator, 2026-12-25).** It sits in the same
  frame's `rejected` list with the same fields, and `rejected_by` and `rejected_at` in place of the
  confirmation.
  - This is an addition to RFC-0054 sections 3.1 and 3.2, which name accepted boxes only.
  - It gives a later score the model's false positives on real frames.
  - A negative never means "no object here". It means a person rejected this proposal.
- **Only accepted boxes are labels.** Export writes accepted boxes only, as COCO (`images`,
  `annotations`, `categories`, ids in manifest order) or YOLO (one `.txt` per image with `class cx cy
  w h`, normalised, and a `classes.txt`). Neither format has a place for a negative, so export drops
  them and says so in its README.
- **A frame with no accepted box** cannot be saved. RFC-0054 section 3.2 wants at least 20 % frames
  with no object in the held-out set, which needs "no objects in this frame" as a person's act
  (open question 2).
- **Held-out sets are labelled blind.** The person never sees a proposal on a frame of a held-out
  set. The ask route therefore refuses a `heldout/` target (`409 blind_set`). This RFC builds no way
  to create a held-out set: RFC-0054's draw-only tool does. The folder and the rule are named here so
  that the two do not meet by accident.
- **What the sets are for.** Training a better detector for the OAK's chip, elsewhere (RFC-0054).
  Nothing here trains.

## 2. The routes (proposed)

All under `/api/v1/units/{label}/model/`, and all absent when the machine is not configured
(RFC-0055 section 1). All answer a direct request only, never one through the Observatory's
mount (RFC-0055 section 6).

| Route | Success | Errors |
| --- | --- | --- |
| `POST labels` | 201 | 400 `bad_request`, 404 `no_such_frame`, 409 `people_not_confirmed`, 422 `nothing_accepted` |
| `GET datasets` | 200 | none beyond the common ones |
| `GET datasets/{name}` | 200 | 404 `no_such_dataset` |
| `POST datasets/{name}/freeze` | 201 | 404 `no_such_dataset`, 409 `empty_draft` |
| `GET datasets/{name}/export?rev=&format=coco\|yolo` | 200, a zip | 400 `bad_request`, 404 `no_such_dataset` |
| `POST score/plan` | 200 | 400, 404 |
| `POST score/run` | 202 | 404 `no_such_plan`, 409 `over_budget` |
| `GET score/runs/{id}` | 200 | 404 `no_such_run` |

The common errors are RFC-0055's: 403 `remote_model_calls_off`, 404 `not_found`, 413, 415. The
fields of each body are written when the tool is built; they are not frozen here.

`POST labels` takes `{frame (string, a held frame's id), dataset (string), boxes: [{class (string),
x0, y0, x1, y1 (numbers, pixels of the held frame), state ("accepted" or "rejected"), proposer
(string), edited (boolean), call? ({request_sha256, started_at_ns})}]}`. It refuses a frame whose
people tick was not given with the ask.

The people tick, in RFC-0055's code, is the ask's and is not stored with the held frame. W1c
therefore needs it sent again with `POST labels`, or stored with the frame. That is open question 3.

## 3. Score (W1d)

- **What it is.** A table of detectors scored on a dataset's frames. The columns are recall and
  precision at IoU 0.5, the centre error, the median latency, the cost per frame, where it runs and
  which loop it could serve. The server computes all of it. The rows are:
  - the OAK's chip, from each frame's `device_detections`: no call and no cost;
  - each cloud model in `model_tools.models`, from one call per frame (a replay when the calls file
    holds an answer);
  - the D435f's local detector: "not built", always shown, never faked.
- **Class mapping.** The dataset's class list is the question's `labels`. A label that the model
  gives and that is not in the list counts as a false positive of no class (RFC-0054 section 3.1).
  The table states this.
- **Run the score: the plan first.**
  - `POST score/plan` takes `{dataset, rev | "draft", detectors}` and answers `{plan_id, frames,
    calls, replays, est_cost_usd, basis, budget_usd, spent_usd, over_budget}`. It calls nothing.
  - `calls` is the frames with no recorded answer, times the cloud detectors. `est_cost_usd` is
    `calls` times the median `cost_usd` of earlier calls of that alias, and `basis` says so.
  - With no earlier cost there is no estimate. ER 2 may report no cost (`cost_usd` null;
    RFC-0052). The plan then says "cost not known", the page shows the number of calls and no dollars,
    and a run needs a `max_calls`.
  - `budget_usd` and `spent_usd` are the shared key's `key_max_budget_usd` and `key_spend_usd` from
    the last reply (RFC-0055 section 1). Both are null before the first call, and the plan then says
    "budget not known".
  - `POST score/run` takes `{plan_id}` and runs that plan and no other. It refuses `409 over_budget`
    when the estimate would pass what is left of the budget. It stops between calls when a call
    answers `over_budget` (RFC-0052).
  - `GET score/runs/{id}` gives the progress and, at the end, the table. A run's calls are written
    to the calls file like any call, marked as belonging to a score run.
- **No budget of its own.** A score run's calls are Ask's calls on the same key, and LiteLLM's
  cap on that key ($5 to start) stops them all. A large batch can use the budget that Ask needs.
  The plan's cost estimate, shown before the run, is how a person sees that first.
- **The spend line** is RFC-0055's: what the last reply's LiteLLM headers said, held in memory.
- **Relation to the benches.**
  - RFC-0042 section 3.5 names a `detections` kind. RFC-0054 section 3.6 proposes the amendment that
    builds it: a new file shape, a `recorded` mode, a frozen held-out set, a rule written first
    (ADR-0028 decision 5), and a table that is an Observatory run.
  - Neither is built, and this Score is not that bench. It is the Workshop's own table for the
    operator to look at, and it writes no run.
  - It uses the same measures so that the two agree: IoU 0.5, recall and precision per class, and the
    class mapping above.
  - A score on a draft says "not a bench: frames can still change, the rule was not written first".
    A score on a frozen revision says which one (name, number, sha256). No score here promotes
    anything.
  - The bench's scorer lives in `libs/runner`, which the Workshop may not import. Two copies would
    drift (open question 4).
  - A replayed number is the original call's, labelled (PRD-007 FR12).
- **The table's figures are examples until a run makes them.** The page says so.

## 4. Score uses the vision key

RFC-0052 section 5 gives one LiteLLM key per segment. The Workshop's calls all use the one vision key
named by `gateway.key_file` (RFC-0055 section 1), and Score runs use it too. The operator decided on
2026-12-26 that there is no second key and no second cap. The rule of one key per segment holds, and
RFC-0052 section 5 needs no amendment.

## 5. Egress and the people rule

Score and Label add no outbound call that RFC-0055 section 6 (egress) does not already describe,
except that a score run sends one image per frame per cloud model, in a batch. The people tick
covers a frame saved by Label (PRD-007 FR12): one confirmation per held frame. RFC-0054 section
3.3 asks whether a frame with people may be in a training set at all. Until the operator answers
it, no frame is saved without the tick.

## 6. What is built in which order

W1c is built (2026-12-26); W1d is not. The order, accepted by the operator on 2026-12-26:

1. **W1c, Label:** `labels`, the draft, freeze and export, the rejected negatives. Tests: a
   relabel changes a revision's sha256; a rejected box is not exported and is not a label;
   `blind_set` refuses an ask.
2. **W1d, Score:** the plan, the run and the cap. The OAK chip row first, because it needs no key. It
   waits for W1c and for open question 4.

W1c needs RFC-0055's W1a on `main` first.

## 7. Open questions

1. **Which recording does a held frame belong to?** RFC-0054 splits by recording. A held frame has
   none. A Snapshot (CONTRACT: a run of role `snapshot`) might give one.
2. **"No objects in this frame" as a saved negative frame:** wanted for RFC-0054's 20 %?
3. **Where the people tick is kept for a saved frame:** sent again with `POST labels`, or stored
   with the held frame (RFC-0055 does not store it).
   **Built: sent again with `POST labels` (2026-12-26), the operator may change it.** A missing or
   false tick is `409 people_not_confirmed`, a test frame too. RFC-0055's held frame is unchanged.
4. **Where does the shared scorer live,** so that the Workshop's Score and RFC-0054's bench compute
   one way?
5. **Can LiteLLM answer the key's spend on request?** The spend line has no window otherwise.
   Not read.
6. **Whether a frame with people may be saved to a dataset** is RFC-0054's question 2. Until it is
   answered, no frame is saved without the tick.

## 8. Not verified

Read on 2026-12-25, written without running anything of the Workshop or a gateway.

- No route here is built and no test exists. Every size and limit is a proposal.
- RFC-0054 was read on the `arm-plan` branch (proposed, not on `main`). Its field names are its own
  guesses and may change.
- `SealedCache` and the LiteLLM spend headers are from the library's code, not seen on a live key.
- ER 2's cost may be null; no call was made.
- Not covered: the page's design (the mockup's), the planning and language segments, a model in a
  robot's loop (ADR-0028 decision 6), and any automatic person detection.

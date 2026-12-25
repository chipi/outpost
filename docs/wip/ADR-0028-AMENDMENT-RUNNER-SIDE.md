# ADR-0028 amendment for remote models: the runner's side

**Status:** Draft, Proposed, 2026-12-25. Not accepted, and not in
[ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md). **Not decided.**

This is the robotics lab session's section of the joint amendment of ADR-0028 for remote models.
The computer vision session owns the amendment's document
([`ADR-0028-AMENDMENT-REMOTE-MODELS.md`](ADR-0028-AMENDMENT-REMOTE-MODELS.md)); it left a
runner-side section open, and this page is that section, for them to fold in. The gateway side (the
sealed cache, `remote@<sha8>`, the profile's four places) is theirs and
is not repeated. The design that these points serve is
[RFC-0053](../rfc/RFC-0053-the-model-gateway-runner-and-host-side.md) part 6; the gateway's
rules are [RFC-0052](../rfc/RFC-0052-the-model-gateway.md) section 4.

## What the runner has to do that ADR-0028 does not yet say

ADR-0028 decision 2 names a model by the SHA-256 of its files, decision 4 makes a learned model
never the last word, and decision 6 keeps a learned controller in the simulator. A remote model
needs four runner rules.

### 1. A remote model is evaluated only from a sealed cache, in a frozen-frame set

- An evaluation arm that names a remote model names `remote@<sha8>`, the first eight hash
  characters of a sealed cache. The evaluation records the cache's full hash in its **`arm.json`**
  (the file RFC-0045 section 4.2 names: the commit, the build identity's parts, the profiles'
  checksums), as a new entry beside them, and `outpost-runner evaluation compare` lists it among the
  differences between two arms.
- **Who serves the recorded frames.** A frozen-frame set has no simulator, so no face serves its
  frames. The evaluation serves them from the dataset over a **replay image socket** with the
  perception process's image method (RFC-0053 part 4), each frame's `origin` `recorded`. A frame
  of origin `recorded` is sent to a model **only when `people_checked` is true**
  (RFC-0052 section 1), so the dataset records the operator's confirmation for each frame when it
  is frozen. This is not designed here.
- The runner **refuses an arm that would call the model live**: an evaluation that names no sealed
  cache, or a cache that misses (`no_answer: cache_miss`, RFC-0052 section 4), is a refusal, never
  a run with a gap. A cache miss during an evaluation fails the item and is counted; it is not
  retried live.
- Replay covers only unchanged navigator behaviour. If a navigator asks a question the cache does
  not hold, the replay says nothing about the change, and the runner says so rather than passing
  it.
- The dataset's items are **frozen-frame sets** (a recorded sequence of frames, the same frames
  every time). A cache keyed on an image hash misses in a real-time simulator, so a closed-loop
  evaluation is not a frozen-frame set and is not allowed to name `remote@`.
- `outpost-runner model import` takes an `.onnx` and its sidecar today
  (`libs/runner/src/outpost_runner/model.py`). The bundle form (RFC-0052 section 4, open question
  4) is the gateway's format and the runner's command: **waits for the gateway's bundle layout**.

### 2. A closed-loop run with a remote model is recorded live and never promoted

- A goal run in a simulator that calls a model live is a real run of the lab: it lands in the
  Observatory with its call record as a part (RFC-0053 part 1), and it carries a **run label**
  `model_run: live` (not a model name: a live model has no checksum, ADR-0028 decision 2).
- It is **never evaluated and never promoted** (decision 5's promotion is the operator's, and a
  live arm has no checksum to promote). The Observatory shows it, labelled as model text and
  calls, never as a passing arm.
- This holds until a lockstep simulator exists (the navigator v2 plan's step B3), where a frame
  repeats and a cache can hit.

### 3. Where `remote@` appears in a run's identity

- The run's build identity today names the brain, the local controller, the walker, the
  simulator and the depth preset (`libs/runfile/src/runfile/build.py:3` and `:86`: `brain@`,
  `ctrl@`, `walker@`, `sim@`, `tof@`; no model part).
- **Proposed:** a part `remote@<sha8>` for a replay run, which is a model name, and for a live run
  **no model part at all** but the run label of 2 (`model_run: live`), so `remote@live` is never a
  name. Both are written **only when a remote model is declared**, so every existing run's
  identity is unchanged byte for byte (the same rule as the hand-off's: with no remote model, the
  run is as it was). The profile
  loader's four changes (the gateway side's list) carry the name from the profile to this field.
- Not decided: whether this is a new part of the identity string or a field beside it. A new part
  changes the string's shape for readers that parse it; the Observatory's and the evaluation's
  readers of `id` are not checked for this draft.

### 4. Decision 6's consequence for the simulator rehearsal

- ADR-0028 decision 6 refuses a real profile that names a remote model, so **a real run of a goal
  never uses one**. ADR-0027 decision 5 asks that a real run follow a passing simulator run of
  the same goal.
- Mission Control's rehearsal matches a simulator run by the goal's content, the robot's kind, the
  site, an expected ending and age (`apps/mission-control/src/mission_control/core.py:944-966`,
  `_rehearsal`); it does not look at which navigator or model ran. **A simulator run that used a
  remote model would therefore count as the rehearsal of a real run that cannot use it.** That
  misleads: the real run's navigator is another arm.
- **Proposed:** a twin's simulator run rehearses a real run only if the twin's `sim` profile
  names no remote model. `_rehearsal` checks it from the robot's capabilities, so no new column in
  `goal_runs` is needed. A goal that needs a remote model is refused on a real robot, with the
  reason (decision 6), before the rehearsal is asked about.
- **Not verified:** that the capabilities `_rehearsal` can reach name the twin's remote model; the
  capabilities' keys are `profile.py:157` and a perception key is not among them today.

## What this section does not decide

- The wording that goes into ADR-0028, and the operator's acceptance.
- The bundle's layout, the call record and the profile's schema changes: the gateway side's.
- Whether a lockstep simulator is built.
- Whether the replay evaluation's pass criterion differs from a learned controller's (the
  evaluation's band and `compare`'s rules are RFC-0045's and RFC-0051's, unchanged here).

## Not verified

Every file and line cited was read on `main` on 2026-12-25; no code was run, and nothing here is
built.

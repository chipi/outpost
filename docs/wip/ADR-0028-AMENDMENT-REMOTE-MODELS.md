# Draft: an amendment of ADR-0028 for remote models

The runner section below was written by the robotics lab session for
[RFC-0053](../rfc/RFC-0053-the-model-gateway-runner-and-host-side.md) part 6 and is folded in here;
its separate page is deleted.

**Status:** Draft: both sides written; for the operator's acceptance. 2026-12-25. Not accepted, and
not yet in
[ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md). This repository records an amendment as a
dated note at the top of the ADR or under the part it changes (`docs/adr/README.md`; ADR-0022's
amendment of 2026-12-17 is a section of the ADR). When the operator accepts this draft, its text
goes into ADR-0028 as "Amended 2026-12-NN" under decisions 2 and 6, and this page is deleted.

**Authors:** the computer vision session (the gateway side) and the robotics lab session (the
runner side). Each wrote its own part; neither wrote the other's. The runner section is the
robotics lab
session's, folded in from the file named above.

**For:** [ADR-0044](../adr/ADR-0044-one-model-gateway-segmented-by-capability.md) and
[RFC-0052](../rfc/RFC-0052-the-model-gateway.md), which name this amendment and do not write it.
One amendment serves the arm plan's Track B and the navigator v2 plan's Track C.

## Why

ADR-0028 was written for a learned local controller: files on disk, a checksum, a promotion by the
operator. A remote model (a cloud model reached through the model gateway) has no files. Its
answer changes with the provider, and it is called over a network, from a process that holds a key.
Decisions 2 and 6 need a sentence for it.

## The gateway side (the computer vision session)

**To decision 2 (a model is its files and checksums).** For a remote model the artefact is the
whole **sealed cache**: the recorded calls, the prompt template and the parser version, as one
bundle named by its SHA-256. `remote@<sha8>` is the bundle's first eight hash characters, and the
profile's `models` block holds the full hash. Loading refuses a mismatch. A live call is recorded
and shown and is never named as a model.

**The profile changes in four places**, listed in
[RFC-0052](../rfc/RFC-0052-the-model-gateway.md) section 4 (the `PLUGIN` pattern, the `learned@`
exemption, `_check_models` and the real-variant refusal), with a `perception` interface carrying
the name.

**Decision 4 stands.** A remote model never has the last word: a point or a proposal passes the
arm side's checks first.

## The runner side (the robotics lab session)

The design these points serve is [RFC-0053](../rfc/RFC-0053-the-model-gateway-runner-and-host-side.md)
part 6; the gateway's rules are [RFC-0052](../rfc/RFC-0052-the-model-gateway.md) section 4.

### What the runner has to do that ADR-0028 does not yet say

ADR-0028 decision 2 names a model by the SHA-256 of its files, decision 4 makes a learned model
never the last word, and decision 6 keeps a learned controller in the simulator. A remote model
needs four runner rules.

#### 1. A remote model is evaluated only from a sealed cache, in a frozen-frame set

- An evaluation arm that names a remote model names `remote@<sha8>`, the first eight hash
  characters of a sealed cache. The evaluation records the cache's full hash in its `arm.json`, as
  it records a learned model's checksum, and `outpost-runner evaluation compare` lists it among the
  differences between two arms.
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

#### 2. A closed-loop run with a remote model is recorded live and never promoted

- A goal run in a simulator that calls a model live is a real run of the lab: it lands in the
  Observatory with its call record as a part (RFC-0053 part 1), and its build carries the label
  `build.remote: live`.
- It is **never evaluated and never promoted** (decision 5's promotion is the operator's, and a
  live arm has no checksum to promote). The Observatory shows it, labelled as model text and
  calls, never as a passing arm.
- This holds until a lockstep simulator exists (the navigator v2 plan's step B3), where a frame
  repeats and a cache can hit.

#### 3. Where `remote@` appears in a run's identity

- The run's build identity today names the brain, the local controller, the walker, the
  simulator and the depth preset (`libs/runfile/src/runfile/build.py:3` and `:86`: `brain@`,
  `ctrl@`, `walker@`, `sim@`, `tof@`; no model part).
- **Proposed:** a replay run's identity gets a part `remote@<sha8>`, written **only when a remote
  model is declared**, so every existing run's identity is unchanged byte for byte (the same
  rule as the hand-off's: with no remote model, the run is as it was). The profile loader's four
  changes (the gateway side's list) carry the name from the profile to this field.
- **A live run is a label, never a model name.** The gateway side says a live call is never named
  as a model, so there is no `remote@live`. A live run carries the run label `build.remote: live`,
  written only when a live remote call was made. **Changed from the runner side's draft; for the
  robotics lab session to confirm.**
- Not decided: whether this is a new part of the identity string or a field beside it. A new part
  changes the string's shape for readers that parse it; the Observatory's and the evaluation's
  readers of `id` are not checked for this draft.

#### 4. Decision 6's consequence for the simulator rehearsal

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

### What this section does not decide

- The wording that goes into ADR-0028, and the operator's acceptance.
- The bundle's layout, the call record and the profile's schema changes: the gateway side's.
- Whether a lockstep simulator is built.
- Whether the replay evaluation's pass criterion differs from a learned controller's (the
  evaluation's band and `compare`'s rules are RFC-0045's and RFC-0051's, unchanged here).

### Not verified

Every file and line cited was read on `main` on 2026-12-25; no code was run, and nothing here is
built.

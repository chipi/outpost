# ADR-0028 — The learning lifecycle: the method moves between robots, a model is its checksums, the operator promotes

**Status:** Accepted by the operator: learning in the lab on 2026-11-26
([RFC-0031](../rfc/RFC-0031-learning-in-the-lab.md), all eight questions as recommended), the
local-control layer and model identity on 2026-11-26 ([RFC-0025 §3.7](../rfc/RFC-0025-mvp1-to-mvp2.md),
revision R3), the declaration and the method on 2026-11-30 (RFC-0025 §3.12, revision L1, advisor's
second review pending). Written as an ADR on 2026-11-30. **Amended 2026-12-25** for remote models
(decisions 2 and 6; [the amendment](#amendment-of-2026-12-25-remote-models), accepted by the
operator). **Amended 2026-12-31** for the names of things in real pictures (decision 6;
[the amendment](#amendment-of-2026-12-31-naming-things-in-real-pictures), accepted by the
operator). **Decision 8 rewritten in place on 2026-12-26** (trainers, RFC-0057, accepted by the
operator); it formerly read "Nothing in the platform touches the DGX."
**Date:** 2026-11-30
**Scope:** architecture: how a learned plugin is made, evaluated, identified and adopted.

## Context

The duck's first learned local controllers were trained on a GPU box in the public
[microduck-nav](https://github.com/chipi/microduck-nav), evaluated in the lab against the rules, and
checkpoints that looked good in training did worse in the lab. A model is trained on one body and
one sensor. The DGX is the homelab's, shared with production.

## Decision

1. **What moves between robots is the method, not the model.** For a learned local controller:
   train in simulation on the robot's own body and sensor, test it in its training scenes with the
   recipe-bar harness, evaluator it in the lab against the rules with the evaluation harness, then plug
   it into the layer ([ADR-0023](ADR-0023-the-layer-model.md)).
2. **A model is its files and checksums.** It is named by the SHA-256 of its exported files,
   never "the newest run" and never a raw checkpoint; loading refuses a mismatch; the first eight
   characters are part of the run's build identity (`learned@<sha8>`).
3. **A learned plugin declares its robot and layer**; a mismatch is refused. A model without the
   declaration loads when its sidecar supplies it.
4. **A learned controller never has the last word.** The rules sit behind it and the navigator's
   guards after it; a failing model brakes and the failure is an anomaly.
5. **Promotion is the operator's**, as a Mission Control record by a named identity, by a
   pre-registered rule on frozen scenario sets (beat the rules on the harder set, no regression and
   no collision on the safety set). An agent may propose a promotion, never make one.
6. **Simulator only until a safety review.** A real profile naming a learned controller is refused
   at save, until the real-robot safety review and the operator lift it.
7. **Learning extends the two surfaces** ([ADR-0025](ADR-0025-three-surfaces.md)): a request
   ledger and promotion in Mission Control, artefacts imported as files and a Learning view in the
   Observatory. No third app, no adopted model registry.
8. **A trainer is its owner's.** The platform sends jobs only to a trainer entry its owner granted,
   and reaches a machine no other way: it never installs on, configures or operates one. The owner
   prepares the machine; for the DGX that is the homelab, which runs the GPU swaps on the
   operator's per-run go in its own session, and nothing in the lab triggers a swap. A job names a
   commit, a task, arguments and a window that ends before the nightly
   ([RFC-0057](../rfc/RFC-0057-where-training-runs-trainers-as-plug-ins.md)).

## Consequences

- Rules against learned on the duck is a comparison of two systems that differ in one layer.
- A model record carries its body (robot kind, walker, observation layout, policy step, lateral
  limit), so a promotion to a robot whose body disagrees is refused before a goal start.
- The same approval shape extends to any artefact a robot runs (RFC-0032 §3.5).

## Alternatives considered

- **A third app (a Lab Bench), MLflow or a registry:** deferred or rejected; a second copy of a
  model's record "disagrees with the first the day someone forgets to update it" (RFC-0031 §5).
- **Training as a goal kind, or in the goal-run table:** rejected; Mission Control can neither
  start, stop nor observe the trainer.
- **Automatic promotion by metric:** rejected; it "hands a robot's limits to a metric".
- **Moving a trained model to another robot:** rejected by decision 1.

## Amendment of 2026-12-25: remote models

**Accepted by the operator on 2026-12-25**, in the computer vision session's chat, together with
[ADR-0044](ADR-0044-one-model-gateway-segmented-by-capability.md),
[RFC-0052](../rfc/RFC-0052-the-model-gateway.md) and
[RFC-0053](../rfc/RFC-0053-the-model-gateway-runner-and-host-side.md). It amends decisions 2 and
6 for a remote model (a cloud model reached through the model gateway). Written jointly: the
gateway side by the computer vision session, the runner side by the robotics lab session. Nothing
in it is built.

### Why

ADR-0028 was written for a learned local controller: files on disk, a checksum, a promotion by the
operator. A remote model (a cloud model reached through the model gateway) has no files. Its
answer changes with the provider, and it is called over a network, from a process that holds a key.
Decisions 2 and 6 need a sentence for it.

### The gateway side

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

### The runner side

The design these points serve is [RFC-0053](../rfc/RFC-0053-the-model-gateway-runner-and-host-side.md)
part 6; the gateway's rules are [RFC-0052](../rfc/RFC-0052-the-model-gateway.md) section 4.

#### What the runner has to do that ADR-0028 does not yet say

ADR-0028 decision 2 names a model by the SHA-256 of its files, decision 4 makes a learned model
never the last word, and decision 6 keeps a learned controller in the simulator. A remote model
needs four runner rules.

##### 1. A remote model is evaluated only from a sealed cache, in a frozen-frame set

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

##### 2. A closed-loop run with a remote model is recorded live and never promoted

- A goal run in a simulator that calls a model live is a real run of the lab: it lands in the
  Observatory with its call record as a part (RFC-0053 part 1), and its build carries the label
  `build.remote: live`.
- It is **never evaluated and never promoted** (decision 5's promotion is the operator's, and a
  live arm has no checksum to promote). The Observatory shows it, labelled as model text and
  calls, never as a passing arm.
- This holds until a lockstep simulator exists (the navigator v2 plan's step B3), where a frame
  repeats and a cache can hit.

##### 3. Where `remote@` appears in a run's identity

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

##### 4. Decision 6's consequence for the simulator rehearsal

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

#### What this section does not decide

- The wording that goes into ADR-0028, and the operator's acceptance.
- The bundle's layout, the call record and the profile's schema changes: the gateway side's.
- Whether a lockstep simulator is built.
- Whether the replay evaluation's pass criterion differs from a learned controller's (the
  evaluation's band and `compare`'s rules are RFC-0045's and RFC-0051's, unchanged here).

#### Not verified

Every file and line cited was read on `main` on 2026-12-25; no code was run, and nothing here is
built.

## Amendment of 2026-12-31: naming things in real pictures

**Accepted by the operator on 2026-12-31**, in the computer vision session's chat: "an online vision
model may name things in pictures from your real camera, but never in pictures where a person is
detected". It amends decision 6 and section 4 of the amendment of 2026-12-25, for this one use.
**Nothing of it is built:** the code still refuses every real picture, and does so until the
person check below has passed its test.

1. **Allowed:** a remote model says what is in a picture of a real camera, also while a goal runs.
2. **Never with a person.** A detector on the lab's own machines or on the camera looks at each
   picture first. One in which it finds a person is not sent. With no detector, or no answer from
   it, nothing is sent. A detector can miss a person, so it is tested on pictures with people, seen
   low and in part, before the first real picture goes out. The operator sees that result first.
3. **It drives nothing.** The model gives a name and a box. The place is measured by the robot's own
   sensors, and the way, the stops and the guards are the robot's own. A name blocks no way.
4. **Everything else of decision 6 stands:** a learned controller is the simulator's, and a remote
   model proposes no movement and no waypoint on a real robot.
5. **A picture a person sends from the Workshop** keeps its own rule, the person's confirmation
   (RFC-0052 section 10).

Before a real run counts as rehearsed, the simulator's run must have used the same naming model:
otherwise it is another robot that was rehearsed.

## Built

Partly: model checksums and `learned@<sha8>`, the braking, the recipe-bar harness
(microduck-nav), the evaluation harness (robotics-evals), the challenge refusal of a real learned
controller. Built with RFC-0033 gap 2 (2026-12-02): the robot-and-layer check (a model declares
both, in its metadata or a `duck-model declare` sidecar); the profile naming the one model a run
may load (`models.local_controller.sha256`), loading refusing any other file; and the refusal of
a learned controller in a real profile, which `validate_profile` makes and a store save runs
(`test_model_check.py` tests `validate_profile`, not the save itself). Not built: the failure as
an anomaly (`anomaly.py` has no kind for it), `libs/learning`, the request ledger, the promotion
record, the Learning view.

The duck's first application of this method, its steps and its gates (those in force and G1 to G6
to build) are in [the learning arc's plan](../wip/LEARNING-ARC-PLAN.md) (2026-12-01).

## Inventory

RFC-0031-1 to -13; RFC-0025-11, -12, -13, -40; RFC-0032-6, -7, -9; RFC-0033-9 ([the inventory](INVENTORY.md)).

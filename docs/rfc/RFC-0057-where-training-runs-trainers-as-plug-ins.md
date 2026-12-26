# RFC-0057: Where training runs: trainers as plug-ins

**Status:** Proposed. Nothing in it is built, and nothing in it is accepted by the operator. The
questions of section 8 are the operator's to answer.
**Date:** 2026-12-26
**From:** the operator, 2026-12-26, in the computer vision session's chat (paraphrased): this is an
open project, and other people may have no GPU, or other hardware, local or on the network, borrowed,
hired or rented. Do not hard-code the NVIDIA DGX; modularise, so that people plug in what they have
to run training. This holds for the robots' policy training (the duck's learned controllers), not
only for the planned training of the OAK's detector from Workshop labels. The question to answer:
where do we do our trainings, and how can we plug in different kinds of hardware?
**Builds on:** [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) (the learning lifecycle),
[PRD-005](../prd/PRD-005-training-and-evaluation.md) (training and evaluation),
[RFC-0031](RFC-0031-learning-in-the-lab.md) (learning in the lab),
[RFC-0056](RFC-0056-the-workshops-dataset-and-score.md) (datasets, revisions and their hashes),
[ADR-0027](../adr/ADR-0027-simulator-first.md), [RFC-0021](RFC-0021-sim-host-and-payload.md) and
[RFC-0028](RFC-0028-host-kind-contract.md) (a simulator is a host kind: the pattern this RFC copies),
and RFC-0054 (proposed, on the branch `arm-plan`, not linked: a detector of the lab's own).

## Summary

Today the lab trains in exactly one place, the homelab's DGX, and the only way to ask is a skill
that prepares a request for the operator's homelab session. This RFC proposes that training is a
**job** of one shape, run by a **trainer** the installation names, and that the lab, not the trainer,
checks what comes back. A trainer is a plug-in: a local machine, a machine you reach over SSH, a rented
cloud GPU, a bundle you carry to Colab by hand, or the operator's DGX as one entry among the others.
The lab owns the job, the result and the judgement. The trainer's owner owns the hardware. Nothing
here changes what a model is, who promotes it or where it may run.

## Terms used in this RFC

- **Trainer:** a place that can run a training job, described by one entry in the installation file.
- **Adapter:** the code that talks to one kind of trainer: it submits, polls, reads logs, cancels
  and fetches.
- **Job:** one request to train: a recipe, its inputs and its requirements, as a bundle.
- **Recipe:** the training code's commit, its entry point, its environment (a container image or a
  lock file) and its arguments.
- **Result:** the model files plus a record, as a bundle.
- **Bundle:** a folder or archive with a manifest that lists every file and its SHA-256.
- **Policy:** a learned controller, such as the duck's local controller (ADR-0028).
- **Detector:** an object detector, such as the one planned for the OAK camera's chip (RFC-0054).
- **Recipe-bar harness, scene test:** the microduck-nav check of a policy in its own training
  scenes. The code keeps the name `bar`.
- **Score:** the Workshop's tool that scores a detector on a held-out dataset (RFC-0056).
- **The DGX:** the homelab's GPU machine (an NVIDIA GB10, aarch64). Shared with production services.
- **Homelab:** the operator's own infrastructure repository and session. It runs the DGX.
- **Window:** the time span a job must finish in.

## What the operator decides

**Already theirs (2026-12-26).** The ask quoted above: the platform must not assume the DGX, other
people's hardware must be pluggable, and policies as well as detectors are in scope.

**Still theirs.** Everything in section 8, and the acceptance of the wording changes in section 6.
No existing document is edited by this RFC.

## 1. Why this is needed

- **One place, by name.** ADR-0028 decision 8 says "Nothing in the platform touches the DGX", and
  PRD-005 FR2 repeats it for the DGX by name. That rule protects the homelab. It was written as if
  the DGX were the only trainer, so a contributor with a laptop, a rented GPU or no GPU has no
  supported path, and the rule cannot be read as one about trainers in general.
- **A second need has appeared.** RFC-0054 plans to train a detector from the Workshop's labels,
  first on a workstation and then on the DGX. Its training path would be written a second time,
  beside the policy's, unless the shape is shared.
- **The method does not depend on the machine.** ADR-0028 decisions 1 and 2 say what moves between
  robots is the method, and that a model is its files and checksums. Neither mentions where the
  training ran. The check that matters is the lab's evaluation, which runs wherever the model was made.

## 2. A job: one shape for every kind

A job is a bundle with three parts.

**The recipe.**

- the training code's repository and **full commit**, never a branch or a working tree (the DGX
  skill already refuses a dirty or unpushed commit; this makes that the rule for every trainer);
- the **entry point**, such as a task name or a script;
- the **environment**: a container image by digest, or a lock file. A lock that cannot be satisfied
  on the trainer's architecture is a refusal, not a surprise (the DGX needs aarch64 wheels, which the
  skill's preflight checks today);
- the **arguments**, including how often a checkpoint is saved. A trainer that saves nothing when
  stopped loses a timed run, so a checkpoint interval is a required argument of the recipe, not a
  habit.

**The inputs.**

- For a policy: the robot's **body and sensor from its profile** (project rule 1: a value reaches
  the code only through the profile), the **simulator pinned by the recipe**, and the **training
  scenes**. The job carries the profile's body and sensor values as read, with their hash. A trainer
  never reads a robot's profile from a place of its own.
- For a detector: a **frozen dataset revision named by its SHA-256** (RFC-0056), and the held-out
  hash it excludes. The trainer refuses a dataset whose hash differs from the one named. The
  held-out set itself is not sent: a trainer has no use for it, and a model that never saw it
  cannot be accused of having trained on it.

**The requirements.**

- accelerator: `cuda`, or none (CPU);
- memory, and local disk if the recipe needs a lot;
- **expected duration** and the **checkpoint interval**;
- a **cost cap**, for a trainer that bills;
- the **window**: a time the job must end before. It is the job's deadline. Times a trainer keeps
  clear (the DGX's nightly) belong to the trainer's entry, not to the job (section 3).

**Why one shape.** A policy and a detector differ in their inputs and in what the lab evaluates
them with. They do not differ in what a trainer has to know: some code at a commit, in an
environment, with arguments and data, for at most so long. A shape that fits both is a shape that
fits a third kind later.

## 3. A trainer: a plug-in entry in the installation file

The installation file is the machine's file and already holds machine-specific entries. Its
`environments` list names, per robot and environment, the host service that brings a simulator up
(ADR-0040 amendment 2; `libs/runfile/src/runfile/installation.py`). This RFC proposes the same
pattern for
training: a **`trainers`** list, one entry per trainer, each declaring what it can do.

```json
"trainers": [
  {"name": "this-laptop", "kind": "local", "accelerator": "none", "memory_gb": 16},
  {"name": "friend-colab", "kind": "manual", "accelerator": "cuda", "memory_gb": 16,
   "max_runtime": "12h"},
  {"name": "dgx", "kind": "homelab", "accelerator": "cuda", "memory_gb": 100, "arch": "aarch64",
   "keep_clear": ["23:45Z-03:00Z"], "ends_before": "23:20Z"},
  {"name": "cloud-a100", "kind": "rented", "accelerator": "cuda", "memory_gb": 80,
   "max_cost_usd": 20, "key_file": "~/.config/outpost/cloud.env"}
]
```

This is a sketch of the shape. The key names are proposals, and the validation (unknown keys refused,
one entry per name, as `environments` does) is part of the build.

**Capabilities are declared, and the lab refuses first.** Before anything starts, the lab compares the
job's requirements to the entry's declaration and refuses a request the trainer cannot meet, naming
the reason ("`this-laptop` has no `cuda`; the job needs it"). A trainer's declaration is the owner's
word: the lab cannot prove it, and a run that exceeds it fails at the trainer, not silently.

**Who owns the hardware.** Always the entry's owner. The platform never installs on, configures,
logs in to by its own initiative, or manages a machine it does not own. An entry is the owner's
statement of "you may send jobs here, in this way". What a trainer does with a job is the owner's
business and the owner's liability.

**The kinds.**

| Kind | Where it runs | What the lab does | Who owns it |
| --- | --- | --- | --- |
| `local` | this machine, native or in a container | starts the process, reads its output | the person running the lab |
| `ssh` | a machine you own or borrow | sends the bundle, starts the job over SSH, polls, fetches | the machine's owner, who gave the access |
| `rented` | a cloud GPU | through one generic adapter: upload, start, poll, fetch, enforce the cap and the window | the person who rents it; the provider supplies the hardware |
| `manual` | anywhere: Colab, a friend's PC | exports a bundle and waits; you carry it; the lab imports the result | whoever runs it |
| `homelab` | the operator's DGX | sends a request to the homelab session and waits (ADR-0028 decision 8's spirit) | the operator's homelab |

`manual` is the zero-hardware path: the lab needs only the bundle's export and the result's import,
and the bundle's checksums decide whether what comes back is what was asked for. It is also the
first test of the shape, because every other kind is `manual` with the carrying automated.

**Adapters.** An adapter implements five operations and nothing else:

| Operation | Does |
| --- | --- |
| `submit(job)` | sends the bundle, starts it, returns a handle; may refuse |
| `status(handle)` | one of `queued`, `running`, `ended`, `failed`, `cancelled`, `expired` (past the window) |
| `logs(handle, since)` | the output so far |
| `cancel(handle)` | stops the job; a trainer that can, stops after a checkpoint is saved |
| `fetch(handle)` | returns the result bundle |

An adapter does not decide capabilities (the entry declares them), does not judge a result (the lab
does), and does not touch the lab's data folder. A `manual` adapter's five operations are done by a
person: `submit` exports, `fetch` imports.

**Secrets.** A trainer's credential is a **key file named by its absolute path**, mode 0600, never
the key in the installation file, in a bundle or in a log. This is how the model gateway's
`key_file` works today (`installation.py`). A bundle carries no secret, because it leaves the
machine.

**Where the window lives.** A trainer that has hours it cannot give (the DGX's nightly, which the
skill's `window` line encodes as "23:45Z to 03:00Z stays clear" and "prod is back by 23:20Z") says
so in its entry. The job says only when it must end. The lab refuses a job whose duration cannot fit
between the two.

## 4. A result: one shape, and the lab judges it

A result is a bundle with two parts.

**Model files named by SHA-256** (ADR-0028 decision 2). Never "the newest run" and never a raw
checkpoint as the model.

**A record**, as provenance:

- the **body and sensor** the job carried (the profile hash and what it named);
- the **dataset or scene identity**: for a detector the dataset revision and held-out hash, for a
  policy the training scenes and the simulator pin;
- the **recipe** as submitted, and the **trainer kind and name**;
- the **hardware that ran it**, as the trainer reports it: accelerator, driver, library versions,
  the start and end time;
- optionally, the training log's hash and the training curves.

**The lab imports and evaluates for itself.**

- A policy is evaluated with the recipe-bar harness in its training scenes, then the lab's
  evaluation against the rules on frozen scenario sets (PRD-005 FR3, FR4).
- A detector is scored on the held-out set, with Score (RFC-0056).

**A trainer never promotes, and is never trusted for its own metrics.** Promotion is the operator's
(ADR-0028 decision 5), as a Mission Control record. Curves the trainer reports are shown as the
trainer's own words, labelled so; the lab's result is the evidence. A trainer that is someone else's
cannot be asked to be honest about its own numbers, and does not need to be.

**Import checks.** The import refuses a bundle whose files do not match the manifest's hashes, whose
record names a different job, body or dataset than the one asked, or whose model declares a robot
and layer the job did not name (ADR-0028 decision 3). It never executes anything from the bundle.

**The checksum names the files, it does not make them reproducible.** Two runs of the same recipe on
different hardware give different models. The record says which hardware produced which, and the
evaluation decides whether it is good.

## 5. Conversion for the target

A step that converts a model for where it runs is **a step of the recipe**: a detector to the format
of the OAK's chip, a policy to ONNX. It is not a separate kind of job. A conversion that needs
only a
CPU can run on a CPU trainer, so the training and the conversion can run on different trainers by
being two jobs, the second taking the first's result as its input. The converted file is a model
with its own SHA-256; its record names the model it was converted from.

## 6. Changes to existing documents

None of these is applied by this RFC. They are the wording the operator accepts or changes.

- **ADR-0028 decision 8**, now "Nothing in the platform touches the DGX. The homelab runs the swaps;
  the platform sends a commit, a task, arguments and a window that ends before the nightly, and
  waits." Proposed: "**A trainer is its owner's; the platform sends requests.** The platform sends
  a job and waits, and never installs on, configures or operates a machine it does not own. The
  operator's DGX is one trainer, the `homelab` kind: no code in the platform logs in to it, runs
  docker there, runs the swap script, edits the stack's `.env` or touches the production socket."
  Decision 8 stays true of the DGX. It stops reading as if the DGX were the only trainer.
- **PRD-005 FR2**, now "The DGX boundary", FR2.1 to FR2.3. Proposed: "**The trainer boundary.**" FR2.1
  becomes the paragraph above. FR2.2 (artefacts come back and are imported as files into a
  `training/` folder) becomes the result bundle's import. FR2.3 (the adapter is a later, separate
  piece) becomes this RFC's adapter, still not built.
- **RFC-0054**, which trains "on the DGX" in its training section, would say "on a trainer", with the
  DGX named as the first one the operator is likely to use, and its dataset-transfer question (how a
  dataset reaches the DGX) becomes this RFC's bundle.
- **The `dgx-training-run` skill** becomes **the guide to the `homelab` entry**: its preflight
  stays as the homelab entry's checks, and its generic lines (a clean pushed commit, an environment
  that fits the architecture, a save interval, a window) become checks of the recipe that every
  trainer runs.
- **RFC-0031 section 7.5** ("Nothing touches the DGX directly") reads through the same lens.

## 7. What does not change

- **A model is its files and checksums** (ADR-0028 decision 2), and `learned@<sha8>` is the run's
  build identity.
- **The operator promotes** (decision 5): by Mission Control record, by a pre-registered rule on
  frozen scenario sets. An agent may propose, never promote.
- **Simulator only until the safety review** (decision 6): a real profile naming a learned
  controller is refused at save. A rented or manual trainer changes nothing about it.
- **The truth rule** (ADR-0022): the navigator sees only what a real robot gives it. A policy is
  trained on a robot's body and sensor, not on simulator truth the robot would not have.
- **The profile is the only source of a robot value** (project rule 1). A trainer receives the
  profile's values in the job, and has no flag or file of its own that sets one.
- **Robot hardware is the operator's** (project rule 6). A trainer never moves a real robot.
- **A learned controller never has the last word** (decision 4).

## 8. Open questions for the operator

1. **Which adapters first?** *Recommendation:* `local` and `manual` first, then the `homelab` entry
   (the DGX's flow, which exists as a skill and a hand-carried request), then `rented`. `local` and
   `manual` need no account and no money, and they test the job and result shape that every other
   kind uses. `ssh` follows `rented` or falls out of the `local` adapter with a transport.
2. **Does a request ledger live in Mission Control?** ADR-0028 decision 7 says a request ledger and
   promotion live there, and its alternatives reject training as a goal kind because Mission Control
   cannot start, stop or observe the trainer. A trainer adapter can.
   *Recommendation:* yes, Mission Control
   keeps the ledger (job, trainer, state, result hash) and never runs an adapter in the same process
   as a goal; an adapter is a separate process the ledger asks, like a host service.
3. **What is the bundle's format?** *Recommendation:* a plain folder (and the same folder as a
   `.tar`) with a `manifest.json` listing each file's path and SHA-256 and a `job.json` or
   `result.json`. No new format, no container-image registry in the bundle. It can be unpacked and
   read by a person, which `manual` needs.
4. **How is a rented trainer's cost capped and read?** The adapter can stop a job at the cap, but
   what the provider bills is the provider's number. *Recommendation:* the adapter enforces a cap on
   *time times the entry's declared rate*, ends the job when it is reached, and records the cost as
   an **estimate**, labelled so. Where a provider offers its own spend limit, the entry sets it too:
   two caps, one in the lab and one at the provider. The lab never shows the estimate as a bill.
5. **May results from another person's trainer be imported at all, and with what provenance?**
   *Recommendation:* yes, because the lab evaluates them itself and an imported model is only ever as
   good as its evaluation. Provenance is the record's trainer name and kind, the hardware as
   reported, and a field `trainer_owner` that is the entry's owner (`self`, or a name). A model from
   a trainer that is not `self` is labelled in Mission Control and cannot be promoted without an extra
   confirmation, because the files are code-like inputs to a robot that moves. Promotion still
   needs the operator and the simulator-only rule.
6. **May a dataset with people in it leave the machine for a trainer that is not the operator's?**
   This is RFC-0054's question 2 on the people rule, widened: a `rented` or a borrowed trainer is
   another party's hardware. *Recommendation:* a dataset that RFC-0054's rule excludes stays out of
   every job, and a dataset the operator allows locally is allowed only to trainers of kind `local`
   and `homelab` until the operator names more.
7. **Where does the training code live?** RFC-0054 asks for a new training repository for the
   detector, and the policies' code is microduck-nav. *Recommendation:* each stays in its own repository,
   and a recipe names it by commit. This RFC does not move code.

## 9. What is built today, and what is decided

Built (rule 4: kept apart from the proposal).

- The DGX trains policies: the `dgx-training-run` skill, its `preflight.py` and the homelab session's
  recipe, with microduck-nav as the code (PRD-005 FR3.2: 27 recipe-bar arms ran on the DGX on
  2026-11-30).
- Model checksums, `learned@<sha8>`, the robot-and-layer check and the refusal of a real learned
  controller (ADR-0028 "Built").
- The `environments` entries and the gateway's `key_file`, the two patterns this RFC copies.

Decided: ADR-0028 and PRD-005 as they stand. Nothing in this RFC is decided.

Not built, in this RFC: the `trainers` entry and its validation, the job and result bundles, any
adapter (`local`, `ssh`, `rented`, `manual`, `homelab`), the import command, the ledger, the
refusal of an unmeetable request. ADR-0028 "Built" already lists the ledger, the promotion record
and the Learning view as not built. PRD-005 FR2.3 says the adapter is later.

## 10. Not verified

Written on 2026-12-26 from the documents and code named here, without running anything.

- No part of this is built or tested. The `trainers` keys, the status names, the bundle layout and
  the five operations are proposals.
- I read RFC-0054 on the `arm-plan` branch (proposed, not on `main`); its text may change and the
  statements here about it would then need updating.
- Whether the homelab will offer a machine interface for the `homelab` entry is not known;
  PRD-005 FR2.3 makes that a condition for an adapter. Until it does, the entry works as the skill
  does: a request carried by a person.
- I did not check any rented provider's API, so "upload, start, poll, fetch" is a guess at what a
  generic adapter can rely on. I did not check that a cost cap can be read from any provider.
- I did not check that Mission Control can host a ledger without a new dependency, or what the
  Observatory's `training/` import has to change for a trainer's record.
- The DGX's figures in the example (memory, `aarch64`, the keep-clear hours) are from the skill and
  its notes and were not re-read on the machine. Colab and cloud examples are illustrative.
- Not covered: the training code and recipes themselves, a federated or multi-trainer run, a
  trainer that is scheduled by a queue with other users, the evaluation's design (RFC-0051, RFC-0045
  are unchanged), and any change to the people rule beyond question 6.

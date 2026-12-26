# RFC-0057: Where training runs: trainers as plug-ins

**Status:** Proposed. Nothing in it is built, and nothing in it is accepted by the operator. The
choices in "What the operator decides" are the operator's to answer.
**Date:** 2026-12-26, revision 2
**From:** the operator, 2026-12-26, in the computer vision session's chat (paraphrased): this is an
open project, and other people may have no GPU, or other hardware, local or on the network, borrowed,
hired or rented. Do not hard-code the NVIDIA DGX; modularise, so that people plug in what they have
to run training. This holds for the robots' policy training (the duck's learned controllers), not
only for the planned training of the OAK's detector from Workshop labels. The question to answer:
where do we do our trainings, and how can we plug in different kinds of hardware? In the same chat
the operator asked what the control surface would be ("maybe some config in some of the UIs we
have") and told the computer vision session to own the revision.
**Builds on:** [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) (the learning lifecycle, with
its 2026-12-25 amendment), [PRD-005](../prd/PRD-005-training-and-evaluation.md) (training and
evaluation), [RFC-0031](RFC-0031-learning-in-the-lab.md) (learning in the lab),
[RFC-0044](RFC-0044-simulator-and-real-values.md) (section 4.3, the model record),
[RFC-0056](RFC-0056-the-workshops-dataset-and-score.md) (datasets, revisions and their hashes; its
Label tool, W1c, is built: `apps/workshop/CONTRACT.md`),
[ADR-0027](../adr/ADR-0027-simulator-first.md), [RFC-0021](RFC-0021-sim-host-and-payload.md) and
[RFC-0028](RFC-0028-host-kind-contract.md) (a simulator is a host kind: the pattern this RFC copies),
and RFC-0054 (proposed, on the branch `arm-plan`, not linked: a detector of the lab's own).

## Changes in revision 2

Two reviews of revision 1 are taken in full: the **advisor's** (15 findings) and the **robotics lab
session's reviewer** (the policy side: PRD-005 FR1.2 to FR1.7, the learning arc's gates, the duck's
pins and egress). The operator's direction on the control surface is section 3a. What changed:

- The build order follows RFC-0031 section 10.2 (Accepted) instead of competing with it (section 6).
- A result enters through the built `outpost-runner model import` and the built model record, not a
  second record (section 4).
- The states keep `stopped_with_checkpoint` and add `interrupted`, resume and partial results
  (section 3).
- Trust, egress and the import's allow-list derive from a required `owner` (sections 3 and 4).
- `rented` is an `ssh` entry rented by hand, not a provider adapter (appendix A).
- Three facts of revision 1 are corrected: the DGX example's memory figure, the "27 arms" claim
  (an evaluation, not training) and the `homelab` entry (sections 2, 3, 9 and appendix A).
- The old open question 2 (does Mission Control keep the ledger) was already decided; it is replaced
  by the trainer-service boundary (section 3a).

## Summary

Today the lab trains in exactly one place, the homelab's DGX, and the only way to ask is a skill
that prepares a request for the operator's homelab session. This RFC proposes that training is a
**job** of one shape, run by a **trainer** the installation names, and that the lab, not the trainer,
checks what comes back. A trainer is a plug-in: a local machine, a machine you reach over SSH
(including one you rent by hand), a bundle you carry to Colab by hand, or the operator's DGX as one
entry among the others. The lab owns the job, the result and the judgement. The trainer's owner owns
the hardware. A **trainer service**, `outpost-train serve`, holds the adapters and the credentials;
Mission Control is the only place a job is requested and approved. Nothing here changes what a
model is, who promotes it or where it may run, and it does not change the order of the learning arc.

## Terms used in this RFC

- **Trainer:** a place that can run a training job, described by one entry in the installation file.
- **Adapter:** the code that talks to one kind of trainer: it submits, polls, reads logs, cancels
  and fetches.
- **Trainer service:** a machine-local process, `outpost-train serve`, that holds the adapters and
  key files and answers over HTTP. It copies the host service (`outpost-host serve`) that brings
  a simulator up.
- **Job:** one request to train: a recipe, its inputs, its requirements and its gates, as a bundle.
- **Recipe:** the training code's commit, its entry point, its environment (a container image or a
  lock file) and an argument template.
- **Result:** the model files plus a record, as a bundle.
- **Bundle:** a folder with a `manifest.json` that lists every file and its SHA-256. Its identity is
  the SHA-256 of that manifest.
- **Owner:** who owns the trainer's hardware: `self` (the person running the lab), `homelab`, or a
  name. A required key of every entry.
- **Ledger:** Mission Control's table of requests with their states (RFC-0031 section 6.1).
- **Policy:** a learned controller, such as the duck's local controller (ADR-0028).
- **Detector:** an object detector, such as the one planned for the OAK camera's chip (RFC-0054).
- **Recipe-bar harness, scene test:** the microduck-nav check of a policy in its own training
  scenes. The code keeps the name `bar`.
- **Score:** the Workshop's tool that scores a detector on a held-out dataset (RFC-0056).
- **The DGX:** the homelab's GPU machine (an NVIDIA GB10, aarch64). Shared with production services.
- **Homelab:** the operator's own infrastructure repository and session. It runs the DGX.
- **Window:** the time span a job must finish in, with its setup and teardown.
- **Walker:** Pollen's locomotion policy (`velstand.onnx`) that the duck's learned controller steers.
- **Profile:** a robot's file of values (project rule 1: a robot value reaches code only through it).

## What the operator decides

**Already theirs (2026-12-26).** The ask quoted above: the platform must not assume the DGX, other
people's hardware must be pluggable, policies as well as detectors are in scope, and the control
surface is config in the UIs we have (section 3a). No existing document is edited by this RFC;
section 7 is wording to accept or change.

**Still theirs, each with a recommendation.**

1. **Re-order RFC-0031 section 10.2, or not?** That list (Accepted) puts the manual record first,
   then `libs/learning` and the import command, then the Observatory's training-run page and model
   page, then the ledger form, and "later" a trainer adapter. Revision 1 of this RFC put adapters
   first. *Recommendation: do not re-order.* Section 6 follows 10.2; `manual` is its step 2, and
   `local` is the first real adapter, after step 5.
2. **Is `rented` an `ssh` entry for a machine you rent by hand?** You hire a GPU box yourself, get a
   host and a key, and the lab treats it as any `ssh` trainer, with a declared hourly rate. The
   alternative is a provider adapter (a new dependency and an API nobody here has read).
   *Recommendation: yes, the `ssh` entry; a provider adapter is a later RFC.*
3. **Is `owner` a required key, and does trust follow it?** An entry names its owner; egress and
   import trust derive from the owner, not the kind. *Recommendation: yes.* A dataset leaves the
   machine only to owners `self` and `homelab` until you name more. A result from any other owner is
   labelled and needs an extra confirmation to promote (section 4).
4. **Is the trainer service a separate process that Mission Control asks?** The alternative is
   Mission Control importing adapters, which project rule 3 forbids (it imports only `robotgate`,
   `runfile` and `missions`). *Recommendation: yes, `outpost-train serve`, section 3a.*
5. **Does a non-local submit need your go naming trainer, commit, cap and window?**
   *Recommendation: yes*, given by you in Mission Control or in your own words in the acting session,
   and never relayed by an agent (PRD-005 FR1.6).
6. **Must a billed trainer wait for the smoke gate (G1)?** G1 is the learning arc's smoke job, not
   built. *Recommendation: yes.* This RFC does not change the arc's order; an adapter that exists
   does not start a run the arc has not asked for.
7. **Where does a trainer's provenance go?** In a file beside the model record, not as new fields in
   the record, whose check refuses unknown keys. *Recommendation: a separate file* (section 4).
8. **Do the ADR-0028 and PRD-005 wording changes of section 7 go in as dated, appended amendments?**
   *Recommendation: yes,* as ADR-0028's 2026-12-25 amendment did, never a rewrite of decision 8.
9. **Is evaluation a job kind?** The `bar-batch` evaluations ran on the DGX but are evaluations, not
   training. *Recommendation: not now.* An evaluation batch needs the simulator lock and
   `robotics-evals` (RFC-0031 Q3, decided C); it may become a kind when the runner has an API for it.
10. **May results from another person's trainer be imported at all?** *Recommendation: yes*, because
    the lab evaluates them itself; the owner label and the extra confirmation of question 3 apply.
11. **Where does the training code live?** *Recommendation:* each project stays in its own
    repository, and a recipe names it by commit. This RFC moves no code.

## 1. Why this is needed

- **One place, by name.** ADR-0028 decision 8 says "Nothing in the platform touches the DGX", and
  PRD-005 FR2.1 repeats it by name. That rule protects the homelab and stays absolute for the DGX. It
  was written as if the DGX were the only trainer, so a contributor with a laptop, a rented GPU or no
  GPU has no supported path.
- **A second need has appeared.** RFC-0054 plans to train a detector from the Workshop's labels,
  first on a workstation and then on the DGX. Its training path would be written a second time,
  beside the policy's, unless the shape is shared.
- **The method does not depend on the machine.** ADR-0028 decisions 1 and 2 say what moves between
  robots is the method, and that a model is its files and checksums. Neither mentions where the
  training ran. The check that matters is the lab's evaluation.

## 2. A job: one shape for every kind

A job is a bundle: `job.json` plus any input files. It builds on PRD-005 FR1.2's train spec (project
and full commit, task, environments, trainer arguments, maximum runtime, pool manifest hash, walker
SHA-256, GPU-hours ceiling) and adds the environment, the requirements and the gates.

**The recipe.**

- the repository and **full commit**, never a branch or a working tree (the DGX skill's preflight
  already refuses a dirty or unpushed commit; this makes it the rule for every trainer);
- the **entry point**, such as a task name or a script;
- the **environment**: an upstream container image **by digest**, or a lock file installed with
  `uv sync --frozen` from a hashed lock. The lab never ships an image it built. A lock that cannot be
  satisfied on the trainer's architecture is a refusal, not a surprise (the DGX needs aarch64 wheels,
  which the skill's preflight checks today);
- an **argument template** that maps the job's named fields to the recipe's flags (below).

**Named fields the lab validates.** `job.json` carries fields the lab checks, not free text:

| Field | Rule |
| --- | --- |
| `checkpoint_interval` | required; a trainer that saves nothing on a stop loses a timed run |
| `seed` | required (PRD-005 FR1.7 records it for every run) |
| `max_runtime` | one number and one unit (`210m`): GNU `timeout` refuses `3h30m`, which failed a swap on 2026-11-14 |
| `out_dir` | where the trainer writes; the only folder fetch reads |
| `resume_from` | optional: a prior result's checkpoint, by SHA-256 (below) |

The flag spellings differ between projects (`--agent.save-interval` in the skill's preflight,
`--agent.save_interval` in the homelab's recipe, which the preflight normalises). The recipe's
**argument template** says which flag each field becomes, so one job works for a recipe that spells
it either way.

**The job's identity.** The job id is the SHA-256 of the canonical `job.json`
(`outpost_modelgate.canonical_json`, the form RFC-0056 uses to name a dataset revision). A second
submit of the same id is **idempotent**: it returns the first handle. The handle is persisted in the
ledger, so Mission Control restarting loses nothing.

**Resume.** `resume_from` names a checkpoint of an earlier result by SHA-256 (the homelab's recipe
resumes with `--agent.resume True --agent.load-checkpoint`). A resume from a result whose owner is
not `self` or `homelab` is refused: a `.pt` is a pickle (section 4).

**The inputs.**

- For a policy: the robot's body and sensor **from its profile**, and the walker, the simulator and
  the training scenes. See "Rule 1" below for what the job must carry.
- For a detector: a **frozen dataset revision named by its SHA-256** (RFC-0056) and the held-out
  hash it excludes. The trainer refuses a dataset whose hash differs from the one named. The
  held-out set itself is **not sent**: the job did not carry it, and the training set refuses a frame
  whose sha256 is in the held-out set (RFC-0054 section 3.2).

**Pinning a duck policy run:** seven pins, in appendix B.

**Two simulators.** The simulator a trainer uses is whatever the environment lock pins, and the
result's record names the **lock's hash**. The lab's own `sim@` (the evaluation's simulator) is the
evaluation's and is never written by a trainer. `robots/duck/sim/pollen-pins.json` pins Pollen's
checkouts for the duck simulator host (`outpost-host setup`), not for training; its
`microduck_rl` commit happens to equal the training lock's `mjlab-microduck` rev today.

**The requirements.**

- accelerator: `cuda`, or none (CPU);
- memory, as two declarations the lab compares. The **recipe** declares the memory its arguments
  need (measured for the homelab's first run: 5.1 GB of GPU memory at 4096 environments, task
  `Mjlab-Velocity-Flat-MicroDuck`, in `robotics-training.md`; no measurement of the nav task was
  found); the **entry** declares what it has. The lab refuses when the first exceeds the second;
- **expected duration**, the **checkpoint interval**, the **window** (a time the job must end before)
  and a **cost cap**, for a trainer that bills (section 3);
- local disk, if the recipe needs a lot.

**Egress** is bounded by the entry's owner (question 3); a duck job's contents are in
appendix B.

**Gates.** The job carries a `gates` list: checks that must have passed before it is submitted, such
as the learning arc's smoke gate G1 (section 6). The ledger shows them in the go.

**Why one shape.** A policy and a detector differ in their inputs and in what the lab evaluates
them with. They do not differ in what a trainer has to know: some code at a commit, in an
environment, with arguments and data, for at most so long.

### Rule 1: the profile is the only source of a robot value

Today the recipes hold their own copies of profile values: microduck-nav's `guards.py` (the reflex
and cliff constants), `env_cfg.py` line 79 (`lateral_limit` 0.12) and `pool.py` line 27
(`OVERHEAD_Z` 0.30, a copy of the duck's `footprint.overhead_clear_m`). Every model record written so
far has `trained_on: {profile_checksum: null, values: {}}` (RFC-0044 section 4.3). That is a gap in
project rule 1, found, not fixed here.

The **target**: the job carries the profile's hash and the values the recipe reads. The import writes
them to `trained_on`, and `trained_on_report` flags drift. A recipe that reads its values from the
job is a change in the training repository, not in this one.

A second gap of the same kind: the walker's SHA-256 (`WALKER_SHA`) lives in the skill's
`preflight.py`, not in the duck's profile or registration. The walker enters a job as an **input
artefact by SHA-256**, and the sha should move to the profile; both found, not fixed.

## 3. A trainer: a plug-in entry in the installation file

The installation file is the machine's file and already holds machine-specific entries. Its
`environments` list names, per robot and environment, the host service that brings a simulator up
(ADR-0040 amendment 2; `libs/runfile/src/runfile/installation.py`). This RFC proposes the same
pattern for training: a **`trainers`** list, one entry per trainer.

```json
"trainers": [
  {"name": "this-laptop", "kind": "local", "owner": "self", "accelerator": "none", "memory_gb": 16},
  {"name": "friend-colab", "kind": "manual", "owner": "a-friend", "accelerator": "cuda",
   "memory_gb": 16, "max_runtime": "12h"},
  {"name": "dgx", "kind": "homelab", "owner": "homelab", "accelerator": "cuda", "memory_gb": 64,
   "arch": "aarch64", "keep_clear": ["23:45Z-03:00Z"], "ends_before": "23:20Z",
   "setup_min": 2, "teardown_min": 8},
  {"name": "rented-a100", "kind": "ssh", "owner": "self", "rented": true, "rate_usd_per_h": 1.8,
   "accelerator": "cuda", "memory_gb": 80, "host": "gpu.example.net", "user": "ubuntu",
   "key_file": "/home/you/.config/outpost/rented-a100.key"}
]
```

This is a sketch. The key names are proposals; unknown keys refused and one entry per name (as
`environments` does) are part of the build. The DGX's `memory_gb` is the container's cap
(`ROBOTICS_MEM_LIMIT` 64g in the homelab's recipe), not the 121 GiB pool the GB10 shares between CPU
and GPU. Hosts and rates in the example are illustrative.

**Capabilities are declared on the owner's word, statically.** Before anything starts, the lab
compares the job's requirements to the entry's declaration and refuses a request the trainer cannot
meet, naming the reason ("`this-laptop` has no `cuda`; the job needs it"). The lab cannot prove a
declaration; a run that exceeds it fails at the trainer. This differs from an `environments` entry:
there the **host service reports at run time** what is up, and Mission Control asks it. A `trainers`
entry says what the owner promises, and only the trainer service's checks (section 3a) say whether
it is reachable now.

**Who owns the hardware.** Always the entry's owner. The platform never installs on, configures,
logs in to by its own initiative, or manages a machine it does not own. An entry is the owner's
statement of "you may send jobs here, in this way".

**The kinds** (the per-kind detail is in appendix A):

| Kind | Where it runs | Reachable and state come from |
| --- | --- | --- |
| `local` | this machine | the process itself |
| `ssh` | a machine you own, borrow, or rent by hand | a connection with the entry's key file |
| `manual` | anywhere: Colab, a friend's PC | you: states are entered, not observed |
| `homelab` | the operator's DGX | the homelab's own messages: states are entered, not observed |

**Adapters.** An adapter implements five operations and nothing else: `submit(job)`, `status(handle)`,
`logs(handle, since)`, `cancel(handle)` and `fetch(handle)`. An adapter does not decide capabilities,
does not judge a result and does not touch the lab's data folder. `logs()` returns the trainer's
standard output **unredacted**, so a recipe must not print its environment. `manual` and `homelab`
have no `logs()` and no `fetch()`: a person copies the files back, by hand.

**States.** The ledger's vocabulary is RFC-0031 section 6.1's (proposed there, not fixed):
`requested`, `window_given`, `up`, `running`, then one terminal state:

- `done`: the job finished by itself;
- `stopped_with_checkpoint`: it ended by timeout or by a stop and **kept a checkpoint** (RFC-0031 Q7;
  PRD-005 FR1.3). A timed DGX run always ends by timeout with a usable last checkpoint; **that is
  not a failure**;
- `interrupted`: the trainer lost the machine (preemption is normal on a rented box); a partial result
  may exist;
- `failed`: it ended with an error;
- `cancelled` and `expired`: used **only when nothing was kept**.

`fetch` works in **every** terminal state, and the result's record says which state produced it. A
result that arrives after the window is importable and labelled **late**. `expired` is enforced only
where the adapter can enforce it.

**Cancel is per kind.** rsl_rl does not save on a stop, so a cancel is **best effort**, and the
`running` job loses what it had not yet saved. For `homelab` there is no stop at all: PRD-005 FR1.5
holds, and the homelab's `timeout` is the bound. STOP and STOP ALL do not reach any trainer
(RFC-0031 section 7.4).

**Secrets.** A trainer's credential is a **key file named by its absolute path**, never the key in
the installation file, in a bundle, in a log or in `args`. `outpost_modelgate.keyfile.read_key_file`
refuses a relative path, a symbolic link, a file that is not regular, one with any group or other
permission bit (`mode & 0o077`), one not owned by the running user, one over 4096 bytes, and a
non-ASCII one. It reads **one key**: a single line, or one variable of an env-format file. An ssh
private key is several lines, so the lab does not read it; it hands the file's path to `ssh -i`, after
the same checks on the path (a function to add to the trainer service, not built). A recipe's own
credential (a W&B key, a registry token) never enters a bundle or its arguments.

**The window.** A trainer that has hours it cannot give says so in its entry (`keep_clear`,
`ends_before`, `setup_min`, `teardown_min`); the job says only when it must end. The lab refuses a job
unless `start + max_runtime + setup_min + teardown_min <= ends_before` (PRD-005 FR1.4: `start +
max_runtime + swap_back` must not pass 23:20Z; `preflight.py` uses 2 and 8 minutes, margins on a
measured 1 minute in and 6 minutes 18 seconds back). An entry may say `ends_before` includes them
instead.

## 3a. The control surface

The operator asked what the control surface is, "maybe some config in some of the UIs we have". Each
piece goes where its kind of work already lives.

**Config: the installation file.** `trainers` entries are machine-specific, like `environments`, and
a key file by path (section 3). The installation file stays the one place a person edits.

**The Workshop: shows and checks, never submits.** The Workshop's Inventory lists trainers as hardware
beside its units: capabilities, owner and the last check. It is read-and-check only.

- For `homelab`, "reachable" comes only from what the homelab publishes, or reads **"not checked:
  hand-carried"**. PRD-005 FR2.1: no platform code logs in to the DGX; the global rules forbid
  requesting new logins or ports.
- For `ssh`, the check is a connection with a credential the owner grants **per entry**, the same
  key file the job would use.

**Mission Control: the only place a job is requested and approved.** It holds the ledger (ADR-0028
decision 7; PRD-005 FR1; RFC-0031 sections 6.1 and 6.2). The per-submit go is the operator's own
action in Mission Control's UI, or their word in the acting session; never an agent relaying it. The
go names the **trainer, the commit, the cap and the window**, and shows the USD estimate and the
GPU-hours ceiling side by side (appendix A).

- For `homelab`, Mission Control is a **ledger only**: `window_given`, `up`, `running`, `done` and
  `stopped_with_checkpoint` are entered by the operator, not observed.

**The trainer service: `outpost-train serve`.** A machine-local process like `outpost-host serve`. It
holds the adapters and the key files and answers submit, status, logs, cancel and fetch over HTTP.
Mission Control asks it, the way it asks the host service for `up`. Therefore:

- Mission Control never imports an adapter (rule 3: it imports only `robotgate`, `runfile` and
  `missions`), and its container gains no ssh keys, no cloud credentials and no egress;
- tests drive the same API without Mission Control, as RFC-0045's passes do;
- the service is the one place an adapter's code, a key file and the network meet.

**Results: fetch, import, read.** `fetch` lands files in the trainer service's own folder.
`outpost-runner model import` (built; `libs/runner/src/outpost_runner/model.py`) writes
`<sha>.onnx` and its record into the models folder, on the operator's confirm (a confirm the command
does not have today: it copies on command). The Observatory only **reads** (the Learning view,
provenance and evaluation). PRD-005 FR2.2's `training/` folder (curves, params) stays separate from
the model import.

## 4. A result: one shape, and the lab judges it

A result is a bundle. Its identity is the SHA-256 of its `manifest.json`.

**Why a bundle, and which.** ADR-0028's 2026-12-25 amendment names a remote model by a **sealed
bundle named by its SHA-256**, and says `outpost-runner model import` "waits for the gateway's bundle
layout" (RFC-0052 section 4 and its open question 4: not decided). This RFC uses **the same shape**:
a folder, a manifest of paths and hashes, and a name that is the manifest's hash. When RFC-0052 fixes
its layout, the two must agree before either is built; if they cannot, this RFC's bundle takes the
different name `result` and says why.

**The model record: model import, extended.** A policy's record is the one already built:
`libs/runfile/src/runfile/modelrecord.py` (`FIELDS`; `check` refuses a missing or an unknown key)
and `outpost-runner model import`, which writes `<sha256>.onnx` and `<sha256>.onnx.json` into the
installation's `models` folder (RFC-0044 section 4.3). This RFC adds no second record. It proposes:

- **`trained_on` is filled from the job**: `profile_checksum` and the `values` the recipe read
  (section 2, "Rule 1"), so `trained_on_report` can flag drift. Today it is empty for every record;
- **`policy_step_s` and `lateral_limit` are required outputs** of a policy result. `import` already
  refuses a sidecar without them;
- **a trainer's provenance goes in its own file** beside the record, because `modelrecord.check`
  refuses unknown keys: `<sha256>.onnx.train.json`, naming the trainer's name, kind, **owner**, the
  hardware it reported, the recipe as submitted, the lock's hash, the state that produced the result
  and whether it was late. *Choice made here:* a separate file, not new fields in `modelrecord`
  (question 7), so the record the navigator reads does not change.

**What a result carries, by kind.**

| Kind | Required | Optional |
| --- | --- | --- |
| Policy | the ONNX and its sidecar (`task`, `obs_layout`, `policy_step_s`, `lateral_limit`); tfevents, or the curves extracted to JSON at import (PRD-005 FR7.2) | the checkpoint, by hash |
| Detector | the converted model; the held-out score file | the training log |

`logs()` carries the mid-run look (the learning arc's G3: stop at about 100 iterations when the policy
collapses into standing). For `manual` there is none, so G3 is the carrier's job.

**The lab imports and evaluates for itself.**

- A policy is evaluated with the recipe-bar harness in its training scenes, then the lab's evaluation
  against the rules on frozen scenario sets (PRD-005 FR3, FR4).
- A detector is scored on the held-out set, with Score (RFC-0056).
- A trainer never promotes, and is never trusted for its own metrics. Promotion is the operator's
  (ADR-0028 decision 5). Curves the trainer reports are shown as the trainer's own words.

**Import checks.**

- The manifest's hashes must match the files; the record must name the job, body or dataset that was
  asked for; the model must declare the robot and layer the job named (ADR-0028 decision 3).
- **Allow-list per kind:** `.onnx` and its sidecar, the RVC2 archive, tfevents, JSON and text. A
  **`.pt` (a pickle) is stored by its hash and never opened on the lab's machine.** The lab does not
  rely on torch's `weights_only` default: that was not checked.
- **ONNX:** after the hash check, refuse external data and custom operators. **A `.tar`** is extracted
  by safe-extract rules (no absolute paths, no `..`, no links out of the folder, a size limit).
- **Trust follows the owner.** A result from an owner other than `self` (and `homelab`, question 3)
  is labelled in Mission Control and needs an extra confirmation to promote. That includes
  `outpost-runner profile candidate --model <sha>`, which today needs only a sha: it would read the
  provenance file and ask.
- The import never executes anything from the bundle.

**Truth.** The policy's **inputs** are what the robot has: `obs_parity.py` in microduck-nav holds the
deployed copy to the same vector. The **reward and the terminations** may use the training
simulator's truth; they are not inputs.

**The checksum names the files, it does not make them reproducible.** Two runs of the same recipe on
different hardware give different models. The record says which hardware produced which.

**The training run page.** The Observatory's training-run page (PRD-005 FR7.2) reads the `training/`
folder (curves, params) and the model page reads the record and the provenance file. It writes
nothing.

## 5. Conversion for the target

A step that converts a model for where it runs (a detector to the OAK chip's format, a policy to
ONNX) is **a step of the recipe**, not a separate kind of job. A conversion that needs only a CPU can
run on a CPU trainer: two jobs, the second taking the first's result as its input by SHA-256. The
converted file is a model with its own SHA-256; its record names the model it came from.

## 6. Build order, and what an adapter does not change

**The order is RFC-0031 section 10.2's** (Accepted) and PRD-005 OQ1 and FR2.3, which already decide
it. In that order:

1. The manual record of the runs, by hand (step 1).
2. **`manual` is step 2:** `libs/learning` and the import command on M1's folder. Its `fetch` is
   FR2.2's import (PRD-005 success criterion 6); its `submit` is `preflight.py`'s request block
   written as `job.json`.
3. The Observatory's training-run page, the model page, and Mission Control's ledger form (steps 3
   to 5).
4. **Only then an adapter. `local` is the first real adapter.** A local CPU policy run is a **smoke
   of the shape** (RFC-0031 section 6.2, the C7 check: 8 environments, 50 iterations), not training.
5. `ssh` (and a rented box as an `ssh` entry), then the trainer service's other kinds.

**FR2.3 keeps its condition for `homelab`:** no adapter "before the homelab offers a machine
interface". Until then the `homelab` entry is `kind: manual, owner: homelab`, with `preflight.py` as
that entry's validation.

**Gates and the arc.** The learning arc has been paused since 2026-12-01, and pre-registration comes
before any counted run (`docs/wip/LEARNING-ARC-PLAN.md`). The arc's smoke gate **G1** (a short job in
the same window; training starts only on SMOKE PASS) is **not built**. **Any billed trainer requires
G1 first**, and a job's `gates` list names it. An adapter does not change the arc's order: a
trainer that exists does not start a step the arc has not asked for.

**FR1.6.** The operator gives each window. Any non-local submit needs a go naming the trainer, commit,
cap and window; the USD cap is a bound the operator saw, not a bill.

## 7. Changes to existing documents

None of these is applied by this RFC. They are text for the operator to accept, each as a **dated,
appended amendment**, never a rewrite of an accepted decision.

- **ADR-0028**, an amendment "of 2026-12-26: trainers", appended after the 2026-12-25 one.
  Decision 8 is **not edited**. The amendment says: "Decision 8 is about the operator's DGX and
  holds as written. A trainer other than the DGX is its owner's: the platform sends a job through
  the trainer service and never installs on, configures or operates a machine it does not own. A
  login the owner granted to an `ssh` entry, with a key file the owner made for it, is not 'the
  platform logging in to the DGX': FR2.1 stays absolute for the DGX, whose entry is `homelab` and
  has no key file."
- **PRD-005 FR2** keeps FR2.1 as written and gains, as text: FR2.4 (a trainer other than the DGX; the
  owner-granted login above); FR2.2's import follows section 4; **FR2.3 keeps its condition**
  ("not built before the homelab offers a machine interface") for `homelab`. FR1.2's train spec gains
  the job's named fields and `gates`.
- **RFC-0054** trains "on the DGX" in its training section; it would say "on a trainer", and its
  dataset-transfer question (how a dataset reaches the DGX) becomes this RFC's bundle.
- **The `dgx-training-run` skill** becomes **the guide to the `homelab` entry**: its preflight stays
  as that entry's validation, and its generic lines (a clean pushed commit, an environment that fits
  the architecture, a save interval, a window) become checks of the recipe that every trainer runs.
- **RFC-0031 section 7.5** ("Nothing touches the DGX directly") reads through the same lens.
- **ADR-0028 decision 6** (a real profile naming a learned controller is refused at save): ADR-0028
  "Built" already notes that `test_model_check.py` tests `validate_profile`, not the save itself. This
  RFC mentions it and does not fix it.

## 8. What does not change

- **A model is its files and checksums** (ADR-0028 decision 2), and `learned@<sha8>` is the build
  identity.
- **The operator promotes** (decision 5), by Mission Control record, by a pre-registered rule on
  frozen scenario sets. An agent may propose, never promote.
- **Simulator only until the safety review** (decision 6). A rented or manual trainer changes
  nothing about it.
- **The truth rule** (ADR-0022): the navigator sees only what a real robot gives it. See section 4,
  "Truth".
- **The profile is the only source of a robot value** (project rule 1). Section 2 states the gap and
  the target.
- **Robot hardware is the operator's** (project rule 6). A trainer never moves a real robot.
- **A learned controller never has the last word** (decision 4).

## 9. What is built today, and what is decided

**Built** (rule 4: kept apart from the proposal).

- The DGX trains policies: the `dgx-training-run` skill, its `preflight.py` and the homelab's
  recipe, with microduck-nav as the code.
- The recipe-bar harness's `bar-batch` ran **27 arms on the DGX on 2026-11-30**: that is an
  **evaluation** (PRD-005 FR3.2), not training. Revision 1 listed it as training; this revision
  corrects that.
- The model record and its import: `libs/runfile/src/runfile/modelrecord.py` and
  `outpost-runner model import` (an `.onnx` named by its checksum, plus a sidecar), with
  `trained_on_report`.
- Model checksums, `learned@<sha8>`, the robot-and-layer check and the refusal of a real learned
  controller (ADR-0028 "Built").
- The `environments` entries, the host service and Mission Control asking it, and the gateway's
  `key_file` with `outpost_modelgate.keyfile`: the patterns this RFC copies.
- RFC-0056's Label tool (W1c), built 2026-12-26: a dataset revision is the SHA-256 of a canonical
  file (`apps/workshop/CONTRACT.md`).

**Decided:** ADR-0028 (with its amendment of 2026-12-25), PRD-005, and RFC-0031's Q2, Q6 and Q7.
RFC-0031's Q2 (the ledger lives in Mission Control, a derived record, no registry) is decided, and it
is **not** an open question of this RFC. Nothing in this RFC is decided.

**Not built, in this RFC:** the `trainers` entry and its validation, the job and result bundles, the
trainer service, any adapter, the provenance file and `trained_on`'s fill, the `owner` checks, the
ledger and its form, the Workshop's check, the allow-list and safe extraction. ADR-0028 "Built"
already lists the ledger, the promotion record and the Learning view as not built.

## 10. Not verified

Written on 2026-12-26 from the documents and code named here, without running anything.

- No part of this is built or tested. The `trainers` keys, the state names, the bundle layout, the
  provenance file and the five operations are proposals.
- RFC-0054 was read on the branch `arm-plan` (proposed, not on `main`); its text may change.
- Whether the homelab will offer a machine interface is not known (PRD-005 FR2.3 makes it a
  condition). I did not read the homelab's `prepare.sh` or its compose file; the homelab's recipe
  names the pinned commit in `prepare.sh`.
- I did not check any rented provider, a cost cap read from any provider, or that an `ssh` check with
  a per-entry key is acceptable to the machine's owner.
- I did not check torch's `weights_only` default, or what ONNX tooling can refuse external data and
  custom operators without loading the model.
- I did not check that Mission Control can host the ledger and its form without a new dependency, or
  that the Workshop's Inventory can list a non-sensor row.
- The DGX figures (cap, `aarch64`, the keep-clear hours, swap minutes) come from the skill and the
  recipe and were not re-read on the machine. Colab, rented and friend entries are illustrative.
- Not covered: the training code and recipes themselves, a federated or multi-trainer run, a queue
  shared with other users, the evaluation's design (RFC-0051 and RFC-0045 are unchanged), and any
  change to the people rule beyond question 3.

## Appendix A. Per-kind detail

### A.1 What each kind does

| Operation | `local` | `ssh` | `manual` | `homelab` |
| --- | --- | --- | --- | --- |
| `submit` | starts a process or container | copies the bundle, starts the job over ssh | exports the bundle (`job.json` written for you) | `preflight.py`'s request block, relayed by the operator |
| `status` | the process | polls over ssh | entered by hand | entered by hand |
| `logs` | the process's output | tails over ssh | none | none (`docker logs robotics-train` is the homelab's) |
| `cancel` | best effort | best effort | none | none; the homelab's `timeout` |
| `fetch` | reads `out_dir` | copies `out_dir` back | you carry it; the import is `fetch` | by hand, from `/opt/robotics/<project>/logs/rsl_rl/...` |
| Egress | none | to the host | by hand | to the DGX, by the operator |

### A.2 `rented`: an `ssh` entry, hired by hand

A rented machine is an `ssh` entry with `rented: true` and `rate_usd_per_h`. The lab does not use a
provider's API, because that is a new dependency and a guessed interface. **Cost is an estimate:**
time multiplied by the declared rate, labelled, never a bill. FR1.2's **GPU-hours ceiling** and the
USD cap are two bounds on one run; the go shows both, and the job ends at the first reached. A
provider's own spend limit, where one exists, is set by the owner too. A provider adapter is a later
RFC.

### A.3 `homelab`: what the homelab fixes, and what we send

| What the homelab fixes (we never change it) | What we send (the request) |
| --- | --- |
| the commit pinned in `prepare.sh` for a project | the project and the full commit |
| the container image, by digest (`uv` on python 3.12) | the task, `--env.scene.num-envs`, the trainer arguments, the max runtime |
| the DGX's swaps and its window checks | a window that ends before the nightly (FR1.4) |
| artefacts under `/opt/robotics/<project>/logs/rsl_rl/...`, fetched by hand | nothing on the DGX; the result is copied back by hand |
| hardware knowledge only from `docker logs robotics-train` | no login, no docker, no `.env` edit |

The homelab has no `logs()` and no `fetch()`. "A window that ends before the nightly" (FR1.4) stays:
the nightly runs from 00:00Z and the homelab keeps 23:45Z to 03:00Z clear; the operator's deadline is
23:20Z (the homelab's recipe says 23:30Z; the earlier time holds).

### A.4 Job kinds

A policy job and a detector job are the two kinds. An **evaluation batch** (`bar-batch`, the lab's
`challenge-batch`) is not a kind of training and is not added: it needs the simulator lock and the
evaluation project (question 9).

### A.5 Import allow-list, by kind

| Result | Stored and opened | Stored by hash, never opened on the lab's machine |
| --- | --- | --- |
| Policy | `.onnx` and its sidecar, tfevents, JSON, text | `.pt` (a pickle) |
| Detector | the converted model, an RVC2 archive (safe extraction), the score JSON, text | any checkpoint |

## Appendix B. A duck policy job

**Pins.** A run is reproducible only as far as these are recorded in the job
(values read on 2026-12-26 from `/work/microduck-nav`; no run was made):

| Pin | Value now |
| --- | --- |
| the microduck-nav commit | the full SHA of the commit pushed for the run |
| `mjlab-microduck`'s rev in `pyproject.toml` | `0daab160d3fb1c2cbaba16a4a19052f36709dd9e` |
| the lock, by its SHA-256 | `uv.lock`: mjlab 1.3.0, mujoco 3.10.0, mujoco-warp 3.8.1, rsl-rl-lib 5.0.1, torch 2.9.1 (the lock holds three torch entries; `2.9.1+cu129` is the one the DGX needs) |
| the walker, by SHA-256 | `velstand.onnx`, `ce894d30...63e0a` (as an input artefact, below) |
| the pool manifest | `ours-v1`, sha256 `b34cc964f8b0b41009fbd55ae2cc5f993513a0b70cd734e7798909bbc5f07d52` |
| `cfg.seed` | the job's `seed` |

**Egress.** What leaves the machine is bounded by the entry's owner (question 3). A job for the duck
sends the pool (30,000 items, 29,722,953 bytes, git-ignored in microduck-nav; its manifest excludes
the `avoidance-v1`, `avoidance-v2` and `avoidance-val` datasets), Pollen's walker and the profile's
values. The trainer needs GitHub and the package indexes. mjlab defaults to W&B and stops without a
key, so a recipe sets `--agent.logger tensorboard`. The learning arc's sealed set (challenges 29 to
31, seeds 401 to 408) is not in the pool's manifest; whether a job may carry it is for the arc's
rules, and I did not find it stated for the pool.

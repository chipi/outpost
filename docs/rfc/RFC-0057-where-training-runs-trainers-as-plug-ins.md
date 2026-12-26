# RFC-0057: Where training runs: trainers as plug-ins

**Status:** Proposed. Nothing in it is built, and the operator has accepted none of it. The choices
in "What the operator decides" are the operator's to answer.
**Date:** 2026-12-26, revision 3
**From:** the operator, 2026-12-26, in the computer vision session's chat: do not hard-code the
NVIDIA DGX; modularise, so that people plug in the hardware they have, local or on the network,
borrowed, hired or rented, for the robots' policies and for the OAK detector.
**Builds on:**

- [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md): the learning lifecycle, with its
  2026-12-25 amendment.
- [PRD-005](../prd/PRD-005-training-and-evaluation.md): training and evaluation. "FR n.m" in this
  RFC is one of its numbered requirements.
- [RFC-0031](RFC-0031-learning-in-the-lab.md): learning in the lab (the ledger, the build order).
- [RFC-0044](RFC-0044-simulator-and-real-values.md), section 4.3: the model record.
- [RFC-0056](RFC-0056-the-workshops-dataset-and-score.md): datasets, their hashes, and Score.
- [ADR-0027](../adr/ADR-0027-simulator-first.md),
  [RFC-0021](RFC-0021-sim-host-and-payload.md) and
  [RFC-0028](RFC-0028-host-kind-contract.md): a simulator is a host kind, the pattern this RFC
  copies.
- RFC-0054, the detector of the lab's own: proposed and not yet on main, so not linked.

## Summary

You describe each place that can train in one `trainers` entry of the installation file. The lab
sends a job to a trainer, judges what comes back, and never trusts the trainer's word.

```json
"trainers": [
  {"name": "this-laptop", "kind": "local", "owner": "self", "accelerator": "none", "memory_gb": 16},
  {"name": "rented-a100", "kind": "ssh", "owner": "<provider name>", "send_datasets": true,
   "rate_usd_per_h": 1.8, "accelerator": "cuda", "memory_gb": 80, "host": "gpu.example.net",
   "user": "ubuntu", "key_file": "/home/you/.config/outpost/rented-a100.key",
   "known_hosts": "/home/you/.config/outpost/rented-a100.hosts"},
  {"name": "friend-colab", "kind": "manual", "owner": "a-friend", "accelerator": "cuda",
   "memory_gb": 16, "max_runtime": "12h"},
  {"name": "dgx", "kind": "manual", "owner": "homelab", "accelerator": "cuda", "memory_gb": 64,
   "arch": "aarch64", "keep_clear": ["23:45Z-03:00Z"], "ends_before": "23:20Z",
   "setup_min": 2, "teardown_min": 8}
]
```

- **`local`** runs the job on this machine, in its own process and venv. It is the first adapter.
- **`ssh`** reaches a machine you own, borrow or rent. A rented GPU has no provider SDK: it is
  another machine, rented by hand (decided, 2026-12-26).
- **`manual`** is anywhere you carry a bundle by hand, such as Colab. You enter its states.
- **The DGX** is the homelab's machine, a `manual` entry owned by `homelab`: the homelab runs its
  swaps, and no platform code logs in to it (ADR-0028 decision 8).

The lab **refuses**:

1. to send a dataset to an owner you have not named for it (`send_datasets`);
2. to open a pickle (`.pt`);
3. to trust a result's own metrics: it evaluates every model itself.

The lab **will not**:

1. install on, configure or operate a machine it does not own;
2. promote a model: the operator does (ADR-0028 decision 5);
3. start a non-local run without the operator's own go, naming trainer, commit, cap and window.

ADR-0028 decisions 2 to 6 and project rules 1, 2 and 6 are unchanged.

## Terms

- **Trainer:** a place that can run a training job, described by one `trainers` entry.
- **Adapter:** the code for one kind of trainer, with five operations (section 4).
- **Trainer service:** `outpost-train serve`, a machine-local process that holds the adapters and
  the key files and answers over HTTP. It copies the host service, `outpost-host serve`, that
  brings a simulator up.
- **Job:** one request to train, a bundle holding a recipe, inputs, requirements and gates.
- **Result:** the model files and a record, as a bundle.
- **Bundle:** a folder whose `manifest.json` lists every file with its SHA-256. The bundle's
  identity is the SHA-256 of that manifest.
- **Owner:** who holds the trainer's hardware and disks: `self`, `homelab`, or a name. Required.
- **Ledger:** Mission Control's table of training requests and their states (RFC-0031 6.1).
- **Window:** the span a job, with its setup and teardown, must finish in.
- **Homelab, DGX:** the operator's infrastructure repository and session, and its GPU machine
  (an NVIDIA GB10, aarch64) that it shares with production services.

## What the operator decides

**Decided (2026-12-26).** The platform does not assume the DGX; other people's hardware is
pluggable; policies and detectors are both in scope; the control surface is config in the UIs the
lab has. A rented GPU is an `ssh` entry, rented by hand; there is no provider adapter and no SDK.

**Still open, each with a recommendation.**

1. **Keep RFC-0031 section 10.2's order, and narrow FR2.3 to the homelab entry?**
   *Recommendation: yes.* FR2.3 holds the adapter back until the homelab offers a machine
   interface. Read your ask of 2026-12-26 as lifting that for `local` and `ssh`, and RFC-0031's
   Q6 (adapter "after MVP 2") with it; the homelab entry keeps the condition. Confirm both.
   Why: [section 6](#6-build-order-and-gates).
2. **Is the owner of a rented box the provider, with trust following the owner?**
   *Recommendation: yes.* You hold the box for an hour, but the provider holds its disks and
   image, so a dataset goes there only by `send_datasets: true` on that entry, and its results
   carry the provider's name and need an extra confirmation. Why: [section 3](#owner).
3. **Does every non-local run need a go from you, never relayed by an agent?**
   *Recommendation: yes.* The go names trainer, commit, cap and window, and the trainer service
   refuses a submit without a token minted from it (PRD-005 FR1.6).
   Why: [section 4](#4-the-control-surface).
4. **Must a billed trainer wait for the learning arc's smoke gate (G1)?** G1 is the arc's short
   smoke job, not built. *Recommendation: yes.* Why: [section 6](#6-build-order-and-gates).
5. **Do the wording changes of section 7 go in as dated, appended amendments?**
   *Recommendation: yes,* as ADR-0028's 2026-12-25 amendment did, never a rewrite of decision 8.
   Why: [section 7](#7-changes-to-existing-documents).
6. **Who imports a result: your CLI with `--confirm`, or a runner endpoint Mission Control
   calls?** *Recommendation: the CLI,* `outpost-runner model import --confirm`, run by you. The
   confirm becomes a ledger row (who, when, SHA-256). Why: [section 5](#import).

## 1. Why this is needed

ADR-0028 decision 8 says "Nothing in the platform touches the DGX", and FR2.1 repeats it. That
protects the homelab and stays absolute for the DGX. It was written as if the DGX were the only
trainer, so a contributor with a laptop, a rented GPU or no GPU has no supported path. A second
need has appeared: RFC-0054 plans to train a detector from the Workshop's labels, and its path
would be written twice unless the shape is shared. The method does not depend on the machine
(ADR-0028 decisions 1 and 2: a model is its files and checksums), so the lab's evaluation is the
check that matters, not where training ran.

## 2. A job: one shape for every kind

A job is a bundle: `job.json` plus input files. It builds on FR1.2's train spec and adds the
environment, requirements and gates. A policy and a detector differ in inputs and evaluation, not
in what a trainer needs: code at a commit, in an environment, with arguments and data.

### The recipe and its named fields

The recipe names:

- the repository and **full commit**, never a branch or a working tree;
- the **entry point**, such as a task name or a script;
- the **environment**: an upstream image **by digest**, or a lock file installed with
  `uv sync --frozen`. The lab never ships an image it built. A lock that cannot be satisfied on the
  trainer's architecture is a refusal;
- an **argument template** mapping the fields below to the recipe's flags, since projects spell
  them differently (`--agent.save-interval`, `--agent.save_interval`).

| Field | Rule |
| --- | --- |
| `checkpoint_interval` | required: a trainer that saves nothing on a stop loses a timed run |
| `seed` | required (FR1.7 records it for every run) |
| `max_runtime` | one number, one unit (`210m`): GNU `timeout` refuses `3h30m`, which failed a swap on 2026-11-14 |
| `out_dir` | where the trainer writes; the only folder `fetch` reads |
| `attempt` | the retry count, from 1 |
| `resume_from` | optional: a prior result's checkpoint, by SHA-256 |

### Identity, retries and resume

The **job id** is the SHA-256 of the canonical `job.json` (`outpost_modelgate.canonical_json`,
`libs/modelgate/src/outpost_modelgate/canon.py:26`, the form RFC-0056 uses). `job.json` names the
trainer entry and carries `attempt`. So the same content on two trainers is two jobs, and a retry
is a new job. A second submit of one id returns the first handle (idempotent). The trainer service
keeps `<state>/train/<job id>/` and re-reads it on restart. A local process that vanished is
`interrupted`.

`resume_from` names a checkpoint by SHA-256. A checkpoint from an owner other than `self` or
`homelab` resumes on that entry only. A `.pt` is a pickle: no lab process opens one. Only a trainer
does, and a `local` trainer does it in its own process and venv.

### Inputs, requirements and egress

- **A policy job** carries the robot's profile values (see "Rule 1" below), the walker (Pollen's
  locomotion policy, `velstand.onnx`, as an input by SHA-256), the simulator and the training
  scenes. Appendix B lists the duck's pins.
- **A detector job** carries a frozen dataset revision named by its SHA-256 (RFC-0056). The trainer
  refuses a dataset whose hash differs. The held-out set is never sent.
- **Requirements** are an accelerator (`cuda` or none), memory, a **window** (a time the job must
  end before) and a cost cap for a billed trainer. The recipe declares the memory its arguments
  need and the entry declares what it has; the lab refuses when the first exceeds the second.
  The one measurement known is 5.1 GB of GPU memory for the duck's first task at 4096
  environments (`robotics-training.md`); none exists for the nav task.
- **Egress** is bounded by the entry's owner. A dataset or a duck pool goes only to `self` and
  `homelab`, or to an entry that sets `send_datasets: true`. A duck job sends its pool (30,000
  items, git-ignored in microduck-nav), the walker and the profile's values. The trainer needs
  GitHub and the package indexes. The learning arc's sealed set is never in a job.
- **Gates** are checks that must have passed before submit, such as G1 (section 6). The go lists
  them.

### Rule 1: the profile is the only source of a robot value

Two gaps in project rule 1 are found here and not fixed:

- Recipes hold copies of profile values (microduck-nav's `guards.py` constants, `env_cfg.py`'s
  `lateral_limit`, `pool.py`'s `OVERHEAD_Z`), and every model record has
  `trained_on: {profile_checksum: null, values: {}}` (RFC-0044 section 4.3). `modelrecord.for_model`
  also writes module constants into every record: `LIMITS`, `SLEW`, `FLOOR_VALIDITY_M` and
  `DEFAULT_POSE` (`libs/runfile/src/runfile/modelrecord.py:28-30`; the function is at line 48).
- The walker's SHA-256 lives in the DGX skill's `preflight.py` (`WALKER_SHA`), not in the duck's
  profile or registration.

The target: the job carries the profile's hash and the values the recipe reads; import writes them
to `trained_on`, where `trained_on_report` flags drift. Reading them from the job is a change in
the training repository.

## 3. A trainer: an entry in the installation file

The installation file already holds `environments` entries, one per robot and environment, that
name the host service which brings a simulator up (ADR-0040 amendment 2;
`libs/runfile/src/runfile/installation.py`). `trainers` is the same pattern. Its keys are
proposals: unknown keys refused, one entry per name, and two new installation keys,
`trainers` and `train_service` (neither is in `KEYS` today, `installation.py:82`). The DGX's
`memory_gb` is the container's cap (`ROBOTICS_MEM_LIMIT` 64g), not the 121 GiB pool the GB10
shares between CPU and GPU.

`train_service` is `"http://127.0.0.1:<port>"`, one per machine. The service listens on loopback
by default.

| Kind | Where it runs | State and reachability come from |
| --- | --- | --- |
| `local` | this machine | the process itself |
| `ssh` | a machine you own, borrow or rent by hand | an ssh connection with the entry's key |
| `manual` | anywhere you carry a bundle | you: states are entered, not observed |

The DGX is `kind: manual, owner: homelab`. The `homelab` owner adds the DGX skill's `preflight.py`
as validation and the window checks. A `homelab` kind exists only once the homelab offers a machine
interface (FR2.3), and that interface is never ssh to the DGX (FR2.1).

### Owner

The owner holds the hardware and, for a rented box, the disks. The platform never installs on,
configures or manages a machine it does not own; an entry is the owner's statement of "you may
send jobs here, in this way".

- A rented box's owner is the provider, never `self`. You hold the box for an hour; the provider
  holds its disks and its image.
- Egress is per entry: `send_datasets: true`.
- Its results carry the provider's name and need the extra confirmation (section 5).
- A resume from its checkpoint runs on that entry only.
- Cost is an estimate, time times `rate_usd_per_h`, labelled, never a bill. FR1.2's GPU-hours
  ceiling and the USD cap bound one run, and the job ends at the first reached.

### Capabilities, secrets and the window

**Capabilities are the owner's word.** The lab refuses a job the entry cannot meet ("`this-laptop`
has no `cuda`"). It cannot prove a declaration, and a run that exceeds it fails at the trainer.
Only the trainer service's `check` says whether an entry is reachable now.

**Secrets.** A credential is a key file named by its absolute path, never the key in the
installation file, a bundle, a log or `args`. `outpost_modelgate.keyfile.read_key_file`
(`keyfile.py:13`) refuses a relative path, a symbolic link, a non-regular file, any group or other
permission bit (`:27`), a file not owned by the running user, one over 4096 bytes, and non-ASCII
content. It reads one key, so it cannot read a multi-line ssh private key. The service hands the
file's path to `ssh -i` after the same checks on the path (not built), and runs them on the
`known_hosts` file too.

An `ssh` entry pins its host key. Each connection uses the entry's `known_hosts` by absolute path,
`StrictHostKeyChecking=yes`, `-o IdentitiesOnly=yes`, no agent forwarding and `BatchMode=yes`.
`logs()` returns standard output **unredacted**, so a recipe must not print its environment. On the
DGX, Alloy ships container logs to the homelab's VictoriaLogs, so a printed environment would leak
into shared logs.

**The window.** An entry that has hours it cannot give says so: `keep_clear`, `ends_before`,
`setup_min`, `teardown_min`. The job says only when it must end. The lab refuses a job unless the
start is outside every `keep_clear` span (for the DGX, `start >= 03:00Z`) and `start +
max_runtime + setup_min + teardown_min <= ends_before` (FR1.4). The skill's `preflight.py`
(`check_window`) checks the 03:00Z start and the end today, with 2 and 8 minutes, margins on
measured swaps of 1 minute in and 6 minutes 18 seconds back. The homelab's nightly jobs run from
00:00Z. The operator's deadline is 23:20Z; the recipe says back by 23:30Z. Deadline plus the 8
minute teardown ends at 23:28Z, so the earlier deadline holds.

## 4. The control surface

Each piece goes where its kind of work already lives.

**The installation file** holds the `trainers` entries, as it holds `environments`.

**Mission Control** is the only place a job is requested and approved. It holds the ledger
(ADR-0028 decision 7; RFC-0031 sections 6.1 and 6.2). The go is your own action in its UI, or
your word in the acting session; an agent never relays it. The go names trainer, commit, cap and
window, and shows the USD estimate and the GPU-hours ceiling side by side.

**The approval token.** The trainer service accepts `submit` only with a token bound to the
trainer, commit, cap and window. Mission Control mints it on your action. A local process or agent
without a token is refused. The host service's token is optional
(`libs/simhost/src/outpost_host/client.py:7`); this is the stricter form. How the service verifies
a token (a key file under section 3's checks) is open for the build.

**The trainer service**, `outpost-train serve`, is a service with a CLI, like `outpost-host
serve`. It has no page, so it is not a third app (ADR-0028 decision 7). Five adapter operations
sit behind it, plus a sixth service operation, `check(entry)`. Therefore:

- Mission Control never imports an adapter (it imports only `robotgate`, `runfile` and
  `missions`, `scripts/check_boundaries.py:98`), and its container gains no ssh keys and no egress;
- the package is `libs/trainhost` (module `outpost_train`), a unit of its own in
  `check_boundaries.py` that may import `runfile` and `outpost_modelgate` and is imported by no
  one;
- a Mission Control test that starts the service is refused only once `outpost-train` and its
  module are added to `check_test_stacks.py` (`PROGRAM`, line 30; `STACK_MODULES`, line 24):
  they list four programs today, and none is the trainer service;
- tests drive the service's API without Mission Control, as RFC-0045's passes do.

**The Workshop** shows and checks, never submits. Its Inventory lists each trainer with its
capabilities, owner and last check. It asks the trainer service for a check: the service connects
with the entry's key and answers `reachable`, `unreachable` or `not checked`. The Workshop never
holds a key file. For `manual` entries, and for the DGX, the answer is always `not checked:
hand-carried`; the homelab has promised no reachable signal.

For a `manual` entry Mission Control is a ledger only: the operator enters each state, because
nothing observes the trainer.

### States

The vocabulary is RFC-0031 section 6.1's (proposed there, not fixed) plus `interrupted` and
`expired`:

`requested` → `window_given` (the go; immediate for `local`) → `up` → `running` → one terminal
state:

- `done`: it finished by itself;
- `stopped_with_checkpoint`: it ended by timeout or a stop and kept a checkpoint (RFC-0031 Q7;
  FR1.3). A timed DGX run always ends this way; **that is not a failure**;
- `interrupted`: the trainer lost the machine (normal on a rented box); a partial result may exist;
- `failed`: it ended with an error;
- `cancelled`: from any state before `running`'s first save;
- `expired`: the window passed before `running`.

`fetch` works in every terminal state, and the result's record says which state produced it. A
result that arrives after the window is importable and labelled **late**.

**Cancel is per kind.** rsl_rl, the duck project's training library, saves nothing on a stop, so
a cancel of a running job is best effort and loses what it had not saved. A `manual` entry has no
cancel and the DGX no stop at all: FR1.5 holds, and the homelab's `timeout` is the bound. STOP and
STOP ALL reach no trainer (RFC-0031 section 7.4).

## 5. A result: one shape, and the lab judges it

A result is a bundle, named by its manifest's SHA-256. ADR-0028's 2026-12-25 amendment names a
remote model by a sealed bundle and says `outpost-runner model import` "waits for the gateway's
bundle layout" (RFC-0052 section 4, open question 4). This RFC uses the same shape. When RFC-0052
fixes its layout the two must agree before either is built; if not, this bundle takes the name
`result`.

### What a result carries

| Kind | Required | Optional | Stored, never opened |
| --- | --- | --- | --- |
| Policy | the ONNX and its sidecar (`task`, `obs_layout`, `policy_step_s`, `lateral_limit`); curves as JSON | the checkpoint, by hash | `.pt` (a pickle) |
| Detector | the converted model and its sidecar (classes, input size) | the trainer's own metrics, labelled the trainer's words; the log | any checkpoint |

- **A policy's curves** reach the lab as JSON. The lab's import reads no tfevents: that would be a
  new dependency (tensorboard). The recipe exports the JSON, or the extraction runs in the recipe's
  own venv (RFC-0031 section 6.2).
- **A detector's held-out score** is never carried. Score writes it at import (RFC-0056).
- **The model's name.** The trainer service renames `model_N.onnx` to `<sha256>.onnx` at fetch,
  because `import_model` refuses any other name (`libs/runner/src/outpost_runner/model.py:39-41`).
- **The record is the built one:** `modelrecord.py` (`check` refuses a missing or unknown key) and
  `outpost-runner model import`. `trained_on` is filled from the job (section 2), and
  `policy_step_s` and `lateral_limit` are required outputs.
- **A trainer's provenance** goes in `<sha256>.onnx.train.json` beside the record, because
  `modelrecord.check` refuses unknown keys: trainer name, kind, owner, the recipe as submitted,
  the lock's hash, the producing state and whether it was late. "Hardware it reported" is read
  from the log copied back, for `manual` entries. Only the runner (`profile candidate`) and the
  Observatory's model page read this file.

### Import

You run `outpost-runner model import --confirm`. It checks and copies; the confirm is posted to
Mission Control, which appends a ledger row (who, when, SHA-256). The alternative is a runner
endpoint Mission Control calls (question 6). Mission Control cannot import `outpost_runner` and
cannot read the models folder (`check_boundaries.py:98`, `FORBIDDEN_MODULES` at `:137-149`), so it
labels a foreign result from its own row: the job named the trainer and the entry names the owner.

- The manifest's hashes must match the files; the record must name the job asked for; the model
  must declare the robot and layer the job named (ADR-0028 decision 3).
- The allow-list is `.onnx` and its sidecar, an RVC2 archive, JSON and text. A `.tar` is
  extracted under safe-extract rules (no absolute paths, no `..`, no links out, a size limit).
- For ONNX, import refuses external data and custom operators. That refusal is not built, and no
  tooling that does it without loading the model has been checked.
- **Trust follows the owner.** A result from an owner other than `self` or `homelab` is labelled
  and needs an extra confirmation to promote, including `outpost-runner profile candidate --model
  <sha>`, which today needs only a SHA-256.

### The lab judges

- A policy is evaluated with the recipe-bar harness (microduck-nav's check of a policy in its own
  training scenes) and then against the rules on frozen scenario sets (FR3, FR4).
- A detector is scored on the held-out set with Score.
- A trainer never promotes and its metrics are shown as its own words. The checksum names the
  files; it does not make runs reproducible, so the record says which hardware produced which.
- The policy's inputs are what the robot has (ADR-0022): microduck-nav's `obs_parity.py` holds the
  deployed copy to the same vector. Reward and terminations may use the simulator's truth.
- Converting a model for its target (a detector to the OAK chip's format, a policy to ONNX) is a
  step of the recipe, not a kind of job. A CPU-only conversion may run on a CPU trainer as a second
  job taking the first's result by SHA-256; the converted file has its own record.

## 6. Build order and gates

The order is RFC-0031 section 10.2's (Accepted) with one addition:

1. The manual record of the runs, by hand.
2. `libs/learning` and the import command; the `manual` entry's `fetch` is FR2.2's import.
3. The Observatory's training-run and model pages.
4. Mission Control's request form and `training_requests` ledger (steps 3 to 5 of 10.2).
5. **The trainer service**, `libs/trainhost`, with `check` and the approval token.
6. `local`, the first adapter, then `ssh`.

**FR2.3 narrowed.** FR2.3 says no adapter before "the homelab offers a machine interface".
RFC-0031 Q6 put the adapter after MVP 2. The change is a dated, appended one: the condition
applies to a `homelab` kind alone, so `local` and `ssh` do not wait on it (question 1). The homelab
plans and promises no machine interface; until it does, the DGX is a `manual` entry and
`preflight.py` is its validation.

**Gates.** The learning arc's smoke gate G1 (a short job in the same window; training starts only
on SMOKE PASS) is not built. A billed trainer requires it, and a job's `gates` list names it. An
adapter does not change the arc's order: a trainer that exists does not start a step the arc has
not asked for. The arc's mid-run check (G3, stop near 100 iterations if the policy has collapsed
into standing) is the carrier's job on a `manual` entry, which has no `logs()`.

## 7. Changes to existing documents

None is applied by this RFC. Each is text for the operator to accept, as a dated, appended
amendment, never a rewrite of an accepted decision.

- **ADR-0028**, an amendment "of 2026-12-26: trainers", after the 2026-12-25 one. Decision 8 is
  not edited. It says: "Decision 8 is about the operator's DGX and holds as written. The homelab
  runs the swaps. A trainer other than the DGX is its owner's: the platform sends a job through
  the trainer service and never installs on, configures or operates a machine it does not own. A
  login the owner granted to an `ssh` entry, with a key file made for it, is not 'the platform
  logging in to the DGX': FR2.1 stays absolute for the DGX, which is a `manual` entry with no key
  file."
- **PRD-005** keeps FR2.1; gains FR2.4 (a trainer other than the DGX; the owner-granted login);
  FR2.2's import follows section 5; FR2.3 is narrowed as in section 6; FR1.2's train spec gains
  the named fields and `gates`.
- **RFC-0054** would say "on a trainer", and its dataset-transfer question becomes this bundle.
- **The `dgx-training-run` skill** becomes the guide to the `owner: homelab` entry; its generic
  checks become checks of every recipe. RFC-0031 section 7.5 reads through the same lens.

## 8. Not verified, and not covered

Written on 2026-12-26 from the documents and code named here, without running anything. The code
claims with file and line were read in the files.

- Nothing here is built or tested: the `trainers` keys, state names, bundle layout, provenance
  file, token and the six service operations are proposals. Mission Control has no endpoint to
  record an import confirm yet.
- The homelab's review (2026-12-26) supplied the DGX facts here and in Appendix A.2; they were
  not re-read on the machine. Only `microduck_rl` has a commit pinned in `prepare.sh`
  (`0daab160`, 2026-11-13). `microduck-nav` has none: `prepare.sh microduck-nav <REF>` refuses
  without a REF, so the commit sent is the one checked out. The homelab runs `prepare.sh` as ops,
  and runs a job only on the operator's per-run go, given in the homelab's own session; its DGX
  access is read-only otherwise.
  `gpu-mode-swap.sh` has no clock check and refuses a project with no checkout (exit 3), so
  `preflight.py` and your go check the window.
- The mapping from `cfg.seed` to the training entry's seed is asserted, not verified.
- `--agent.load-checkpoint` takes a DGX path, so the SHA-256 to path mapping for a resume on the
  DGX is done by hand.
- Not checked: any rented provider, an ssh check per entry being acceptable to a machine's owner,
  torch's `weights_only` default, that Mission Control can host the ledger without a new
  dependency, or that the Workshop's Inventory can list a non-sensor row.
- Not covered: the training code and recipes, a federated or multi-trainer run, a shared queue,
  evaluation batches (they need the simulator lock and the evaluation project; not a job kind),
  the evaluation's design (RFC-0051, RFC-0045), and where a dataset lands on the DGX (only
  `/opt/robotics/cache/assets/` exists, and the homelab provides no path: open).

**Revision 3, 2026-12-26.** Rewritten for length and clarity. Design changes: the owner of a
rented box, the approval token, the import actor, the Workshop's check, the detector result, the
DGX as `manual` with `owner: homelab`, and FR2.3 narrowed.

## Appendix A. Per-kind detail

### A.1 What each kind does

| Operation | `local` | `ssh` | `manual` |
| --- | --- | --- | --- |
| `submit` | starts a process or container | copies the bundle, starts the job over ssh | writes `job.json` and exports the bundle |
| `status` | the process | polls over ssh | entered by hand |
| `logs` | the process's output | tails over ssh | none |
| `cancel` | best effort | best effort | none |
| `fetch` | reads `out_dir` | copies `out_dir` back | you carry it; the import is the fetch |
| Egress | none | to the host | by hand |

### A.2 The DGX entry: what the homelab fixes, and what the lab sends

The homelab fixes: the commit pinned in `prepare.sh` for `microduck_rl`; the container image
(`ghcr.io/astral-sh/uv` `python3.12-bookworm`, by digest `sha256:85d4cb1a...`); the swaps; a
memory limit of 64g (memory swap the same, shm 8g) in a 121 GiB pool; and the names of the
variables the request's values go into (`ROBOTICS_TASK`, `ROBOTICS_NUM_ENVS`,
`ROBOTICS_TRAIN_ARGS`, `ROBOTICS_MAX_RUNTIME`), which its stack reads from its `.env`. It
documents only `/opt/robotics/<project>/logs/`; the `rsl_rl/...` layout below it is the training
library's. Hardware knowledge comes from `docker logs robotics-train`.

The lab's request is relayed to the homelab, and the operator gives the per-run go in the
homelab's own session; a go relayed by an agent is not that go. The request carries: the project,
the full commit,
the task, `--env.scene.num-envs`, the trainer arguments, the maximum runtime in one-unit form
(`210m`), and a window. For a `microduck-nav` job it adds `MICRODUCK_WALKER_ONNX` (on the DGX at
`/opt/robotics/cache/assets/walker-seed-v10/velstand.onnx`) and `ROBOTICS_TRAIN_ENTRY`. It sends
no login, no docker command and no `.env` edit. The result is copied back by hand.

Setup is outside the swap and `max_runtime`: `uv sync --frozen` runs before `timeout`. A fresh venv
(a new project or a changed lock) is about 2 GB of CUDA wheels, 1 minute 45 seconds for 142
packages; Warp's first compile, about 1 minute, is inside the runtime. A first sync after a lock
change needs about 3 extra minutes, so `preflight.py` should ask whether the lock changed
(proposed, not built).

## Appendix B. A duck policy job's pins

A run is reproducible only as far as these are recorded in the job (read on 2026-12-26 from the
microduck-nav checkout at the repository's current pins; no run was made):

| Pin | Value now |
| --- | --- |
| the microduck-nav commit | the full SHA of the commit pushed for the run |
| `mjlab-microduck`'s rev in `pyproject.toml` | `0daab160d3fb1c2cbaba16a4a19052f36709dd9e` |
| the lock, by its SHA-256 | `uv.lock`: mjlab 1.3.0, mujoco 3.10.0, mujoco-warp 3.8.1, rsl-rl-lib 5.0.1, torch 2.9.1 (three torch entries; `2.9.1+cu129` is the one the DGX needs) |
| the walker, by SHA-256 | `velstand.onnx`, `ce894d30...63e0a` |
| the pool manifest | `ours-v1`, sha256 `b34cc964f8b0b41009fbd55ae2cc5f993513a0b70cd734e7798909bbc5f07d52` |
| `cfg.seed` | the job's `seed` |

The pool is 30,000 items, 29,722,953 bytes; its manifest excludes the `avoidance-v1`,
`avoidance-v2` and `avoidance-val` datasets. mjlab (the duck's training framework) defaults to
W&B and stops without a key, so a recipe sets `--agent.logger tensorboard`. The simulator a
trainer uses is whatever the lock pins, and the result names the lock's hash. The lab's own
evaluation simulator is never written by a trainer; `robots/duck/sim/pollen-pins.json` pins
Pollen's checkouts for the duck simulator host, not for training.

# How we train

One way for every training in the lab: vision models, robot policies and what comes after them. The
rule is [ADR-0045](../adr/ADR-0045-training-runs-contained.md); the job, the trainers and the result
are [RFC-0057](../rfc/RFC-0057-where-training-runs-trainers-as-plug-ins.md).

**Status, 2026-12-27: proven on this computer with one tiny job,** from the request in Mission
Control to the run in the Observatory. No vision model, robot policy or DGX run has used it yet. The
last section says what has been run.

## The rule

**Training code runs as a user made only for training, in a sandbox closed by default.** It gets
this and nothing else:

| It needs | Access |
| --- | --- |
| The system's programs and its own Python folder | read |
| The job's inputs | read |
| The job's own code, results, home and temporary folder | write |
| The network | only while the code and packages are fetched, never while it trains |

It cannot see your home, your other projects, other jobs, Docker, or the services on the machine.
If the sandbox is missing or fails its test, the job is refused. Nothing turns it off.

**Do not start training code another way:** not from your own login, a notebook on this machine, a
script or an agent's shell. If a recipe cannot run inside the rule, that is a gap to raise, not a
reason to go around it. A test in a recipe's own repository that runs a few iterations is not a
training job, and what it makes is never imported.

## The steps, the same everywhere

1. **Describe the job.** The recipe's repository and full commit, its inputs by checksum, its
   arguments, its limits and the trainer it is for.
2. **Approve it.** Record it in Mission Control, read what it will run, and give the go.
3. **Fetch, then train.** The code comes in with the network on. Training starts with it off.
4. **Fetch the result.** The model, its record and its curves.
5. **Import it.** First a check that writes nothing, then with `--confirm` and your import key.
6. **Look at it.** The run and its curves are in the Observatory. Importing promotes nothing: a
   model is evaluated by the lab's own checks before it is used.

The finished model is an ONNX file, whatever kind of training made it.

## Which machine

| Machine | How a job gets there | Who keeps the rule |
| --- | --- | --- |
| This computer (Linux) | the trainer service, a `local` entry: [set it up](train-as-another-user.md) | the lab: it tests the sandbox and refuses the job if it does not hold |
| The DGX | a request to the homelab, which starts the run on the operator's go | the homelab, in its own containers |
| Any machine you reach over ssh | not built (RFC-0057 step 6) | the lab, once it is built |
| A Colab, a friend's machine, a cluster someone else runs | you carry the job there and the result back: [by hand](train-by-hand.md) | **whoever starts it.** The lab cannot enforce it there and checks only the result |
| A Mac, as a `local` trainer | refused: no sandbox for it yet | |

A machine is an entry in your installation file. Nothing in a recipe names a machine or a make of
graphics card, so a recipe runs wherever its requirements are met.

## What a recipe must do

- **Take everything it reads as a job input,** or have it in the entry's Python folder. It downloads
  nothing while it trains.
- **Write only inside the job:** results in `out_dir`, caches and logs under its `HOME` or the
  temporary folder.
- **Send nothing out.** Turn off any logger that does; for the robot recipes, use
  `--agent.logger tensorboard`.
- **Write its curves as `[step, value]` pairs** in `curves.json`: `{"loss": [[1, 0.9], [2, 0.7]]}`.
  The Observatory draws no other shape.
- **Save checkpoints on a schedule,** and save one when it is told to stop.
- **Need no other rights.** A new kind of access is an amendment to ADR-0045, not a setting.

The tiny example in `libs/trainhost/example` follows all of this.

## What this does not protect against

- **Code nobody read.** The sandbox shares the machine's kernel. Approve only recipes someone has
  read; code from strangers needs a virtual machine or a computer of its own.
- **A job that uses too much.** Nothing limits CPU, memory or disk; only the run time is bounded.
- **Git in a job's folder.** Never run git as yourself inside a job's checkout: a recipe can leave a
  setting there that runs a program as you.

## Not possible yet

- **A graphics card on a `local` trainer.** Small jobs run on the CPU. Large robot training runs on
  the DGX.
- Sending a job over ssh.

## What has been run

| Part | State, 2026-12-27 |
| --- | --- |
| The training user on this machine | made, and tried: it cannot open the operator's home or keys |
| The sandbox | built; a program that tried 46 ways out, as the real training user, got out by none |
| A whole job, from Mission Control to the Observatory | run once, the tiny example on the CPU, in a folder of its own. The operator approved it in chat and an agent did the steps; the steps by hand are **not tried** |
| A robot recipe in the sandbox | **not run**; its needs are known from reading its code |
| The DGX under the rule | changed by the homelab, **not proven**: no run has used it |

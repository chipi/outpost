# ADR-0045 — Training code runs contained: a user of its own, in a sandbox closed by default

**Status:** Accepted, 2026-12-27, by the operator, as the standard for every training the lab runs:
vision models, robot policies and what comes after them. **Built for the `local` trainer** the same
day, and one tiny example job has gone through it from start to end (see "Built").
**Date:** 2026-12-27
**Context documents:** [RFC-0057](../rfc/RFC-0057-where-training-runs-trainers-as-plug-ins.md),
[ADR-0028](ADR-0028-the-learning-lifecycle.md),
[the set-up guide](../guides/train-as-another-user.md)

## Context

A training job runs code from a repository. RFC-0057 lets anyone plug in the machine they have, so
that code runs on people's own computers, beside their keys and their other work.

RFC-0057 step 5 runs it as a separate user, `outpost-train`. On 2026-12-27 that user was made on a
real machine and tried. It could not open the operator's home folder, the import key or the model
gateway's key. It could read every file that is open to all users, the operator's other projects
among them, and nothing kept it off the network or away from services on the same machine.

The operator's order: the user must not have access to things it should not have; be specific about
what it needs, and make that work.

## Decision

1. **Closed by default.** Training code reaches what this list names and nothing else:

   | What | Access |
   | --- | --- |
   | the system's programs and libraries | read |
   | the trainer entry's own Python folder | read |
   | this job's inputs | read |
   | this job's checkout, home and private temporary folder | write |
   | the network | only in the checkout step, which runs git and no recipe code |

2. **Two layers.** The code runs as a user made for nothing else, and inside
   [bubblewrap](https://github.com/containers/bubblewrap). If something gets out of the sandbox, it
   is still a user that cannot open the operator's home.
3. **Refused, not weakened.** A trainer that has no sandbox, or whose sandbox fails its test, is
   unreachable and takes no job. No installation key, option or variable turns it off.
4. **One way for every training.** Vision and robot recipes use the same path. What a recipe needs
   beyond the list becomes a job input or part of the entry's Python folder. A new kind of access is
   an amendment to this ADR, not a setting.
5. **It holds where the lab starts the job:** the `local` trainer now, and the `ssh` trainer when it
   is built. A `manual` trainer (a notebook, a friend's machine, a cluster its owner runs) starts
   the job itself: the lab cannot enforce this there, and checks only the result it imports.
6. **A machine someone else looks after is theirs.** They start the runs there, on the operator's go
   for each run. This list is the standard for those runs too, and the machine's owner keeps it: this
   repository cannot enforce it there. (Reworded 2026-12-27, the operator: a machine is a resource,
   not part of the platform. It named the DGX, which is one such machine.)

## Consequences

- A recipe that downloads data or sends telemetry while it trains does not work. Its data comes in
  as an input.
- A recipe names writable places inside the job for its logs and caches, and turns off any logger
  that sends data out. For the robot recipes in `microduck-nav`, the robotics lab lists the walker
  model and the obstacle pool as inputs, a folder for Warp's compiled kernels, and the TensorBoard
  logger in place of Weights & Biases (read from its code, not run in the sandbox).
- **A GPU is one more thing to let in.** It is not designed here, and training on a local GPU waits
  for it.
- bubblewrap is Linux only. A `local` trainer on macOS is refused until it has a sandbox of its own.
- The sandbox shares the machine's kernel, so it is for recipes a person has read and approved. Code
  from strangers needs a virtual machine or a computer of its own.
- It does not limit CPU, memory or disk.

## Alternatives considered

- **Only a separate user.** Tried first; it leaves every world-readable file and the network open.
- **Closing the permissions of everything else on the machine.** It must be right for every file,
  now and later, and does nothing about the network.
- **A container engine (Docker).** The right to start containers is close to root on the machine, and
  it is one more thing everyone who plugs in a computer must install.
- **A virtual machine.** Stronger, but heavier, and a GPU is harder to use in one.

## Built

2026-12-27, for the `local` trainer (`libs/trainhost`): the user, its folders and the `sudo` rule,
made on a real machine; the sandbox (`sandbox.py`), tested when a job is sent and again before each
start. A program that tried 46 ways out, run as the real user, got out by none. The example job ran
from the request to the import (job `6ee4c9e169eb`, commit 5a742880). The exact list of
what a recipe reaches is in `libs/trainhost/CONTRACT.md`, "Contained".

Not built: a GPU in the sandbox, the `ssh` trainer, a filter on system calls (seccomp), limits on
CPU, memory and disk.

On the DGX, 2026-12-27, reported by the homelab (`agentic-ai-homelab` f3f98824): downloads run first
in a container of their own; training then has no network, read-only code and packages, its own
results and cache, no extra rights and a user made only for it. **Changed, not proven:** no run has
used it, so whether CUDA starts under those limits is unknown.

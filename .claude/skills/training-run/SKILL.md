---
name: training-run
description: Prepare a training run of a robot policy (microduck_rl or microduck-nav) for a machine someone else looks after, and check it afterwards - a local preflight (repo clean and pushed, the torch build the machine needs, the walker's sha256, --agent.save-interval in the args, a runtime inside the machine's hours), the request to send its owner, and the check of curves, replay and the checkpoint's ONNX shape. Use when asked to "train the controller", "start the M1 run", "request a GPU window", "is the training run done / any good", "check the checkpoint". Do not use to start training code on this machine (docs/guides/how-we-train.md), to log in to a training machine or change it - its owner does that - or for simulator jobs (sim-run).
metadata:
  permissions:
    read: ["/work/microduck-nav", "references/machines/", "~/.cache/duck-sim/policies/current", "a run's logs/ folder copied locally"]
    write: []
    execute: [scripts/preflight.py, scripts/checkpoint_report.py, "git ls-remote origin"]
---

# training-run

## Which way a training goes

A machine is a resource, not part of the lab. Any of them can be swapped or removed, and
`docs/guides/how-we-train.md` says how a job reaches each kind:

| Machine | Way |
| --- | --- |
| This computer | the trainer service, a `local` entry (`docs/guides/train-as-another-user.md`), not this skill |
| One someone looks after (a shared GPU server) | this skill: preflight, a request to its owner, the check afterwards |
| A laptop, a Colab, a rented box | `outpost-learn job make`, then `outpost-runner model import --bundle` (`docs/guides/train-by-hand.md`) |

What is true of one machine only (its owner, torch build, hours, measured times) is in
`references/machines/<name>.json` and `<name>.md`. Another machine is another file there. This page
and the scripts name none.

## The rule every training follows

ADR-0045: contained, closed by default, no network while it trains. So a request must not need a
download at train time, a logger that sends data out, or a write outside the job's own folders.
Never ask an owner to loosen it to get a run through: raise it with the operator.

## Preflight (local, read only)

```bash
.claude/skills/training-run/scripts/preflight.py /work/microduck-nav --machine <name> --task <task> --num-envs 4096 --max-runtime 30m \
  --args="--agent.max-iterations 200 --agent.save-interval 50 --agent.logger tensorboard" [--start 2026-11-27T04:00Z]
```

`--machine` is a file in `references/machines/`, or `none` for a machine that has none: the lock and
the window are then reported as not checked. It ends `TRAINING-PREFLIGHT READY` with the request
block, or `NOT READY` and what to fix.

| Line | Why it matters |
| --- | --- |
| `repo clean`, `pushed` | the machine trains a commit, not a working tree; an unpushed commit cannot be checked out there |
| `lock` | a lock without a wheel for the machine's graphics card and processor gives it a CPU torch |
| `walker` | the task refuses to start without Pollen's walker (policies v10, sha256 `ce894d30...63e0a`); the copy on the machine is its owner's to check |
| `args` | `--agent.save-interval N`: rsl_rl saves nothing on a stop, so a timed run keeps only `model_0` without it. `--agent.logger tensorboard`: mjlab's default W&B needs the network |
| `runtime` | one number and one unit (`210m`); GNU `timeout` refuses `3h30m` |
| `window` | the run, with the machine's swaps, fits the hours its owner keeps for training |

The preflight is evidence, not approval: the operator gives the window, and the owner checks that
the machine is free.

## Send

The request names the project and the full commit sha, the entry (`train`), the task,
`--env.scene.num-envs`, the trainer args and the max runtime. Send it to the machine's owner in
those words and wait for its "up" before anything else.

## Check afterwards: three signals that must agree

1. **Curves**, from the run's `logs/rsl_rl/<name>/<timestamp>/` copied back:
   `Episode_Reward/progress` rises and `Episode_Termination/obstacle_collision`
   falls (`checkpoint_report.py`, run with `/work/microduck-nav/.venv/bin/python`). Under 8 points
   the script says INCONCLUSIVE.
2. **Replay**: `uv run python -m microduck_nav.replay <logs>/model_N.pt --num-envs 16 --steps 600`;
   M1 is met when at least 80 % of the
   replay environments stop before the wall (exit 0). It plays the ONNX beside the checkpoint, the
   file that deploys.
3. **The ONNX**: `(1, 1343) -> (1, 3)` with the normaliser inside (`checkpoint_report.py` checks it).

A curve alone is not proof; a replay of a policy from a run that kept one checkpoint (no save
interval) says little. Training rollouts are
stochastic and the replay is deterministic, so a policy can look worse in training than in replay.

## Never

- Log in to a training machine, start or stop anything on it, or change its settings.
- Ask for a run outside the machine's hours, or in a window the operator has not given.
- Send args without `--agent.save-interval` and `--agent.logger tensorboard`, or a runtime like `3h30m`.
- Train a dirty or unpushed commit; claim "it learned" from the curves without the replay.
- Name a machine in a recipe, a project or a rule.

## Not covered

How a machine is switched over and its load (its owner's), the cost of the window, W&B, resuming
(`--agent.resume True`), the GPU run of M2/M3, and the iteration time of the nav task on any
graphics card (unmeasured).

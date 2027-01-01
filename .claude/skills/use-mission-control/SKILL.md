---
name: use-mission-control
description: Operate a robot the way the operator does, through Mission Control - see whether it is ready, choose where it runs, give it a goal or a sentence, follow the run, stop it, calibrate it - over its page or its HTTP API. Use when asked to "send the robot", "give it a goal", "run a mission", "try it in Mission Control", "calibrate the robot", "stop it", when checking that a feature works for a person and not only in a test, or before assembling a robot's stack in a script. Do not use to run a scored batch (challenge-batch) or to read a finished drive (use-observatory).
metadata:
  permissions:
    read: ["apps/mission-control", "<installation file>"]
    write: ["<scratch state folder>"]
    execute: ["mission-control serve", "curl on loopback"]
---

# use-mission-control

Goals go to a robot through Mission Control or, in a test, straight to the same `outpost-runner
referee`. A script that puts a robot, a navigator and a map together itself is a second way to
run: a gap to raise, not a shortcut.

## A scratch one

```bash
make sync-mission-control                                         # once
echo '{"installation": 1, "state": "<scratch>/state", "data": "<scratch>/data",
  "index": "<scratch>/index.sqlite"}' \
  > <scratch>/installation.json;  export OUTPOST_INSTALLATION=<scratch>/installation.json
make run-mission-control MISSION_CONTROL_PORT=18460 \
  MISSION_CONTROL_STATE=<scratch>/mc                              # in the background
C=http://127.0.0.1:18460/api/v1;  curl -s $C/health
```

Without `OUTPOST_INSTALLATION` it reads the operator's own file and lists their robots: `health`
must say `robots: 1`. This has the fake robot `fake-1` only: enough for the page, goals, tasks and
STOP; it has no profile, so no calibration. For a simulated robot, set `OUTPOST_INSTALLATION` to a
scratch installation with the robot, its `environments` entry and a host service, and do
`sim-run`'s preflight first (one simulator job at a time). The whole chain in one command, without
a page: `make test-core-path ROBOT=<robot> ENV=<environment>`.

## The calls

| To | Call |
| --- | --- |
| see the robots, one robot | `GET /robots`, `GET /robots/{id}`: `online`, `driven_by`, `offline_reason` |
| bring a simulated robot up | choose its environment and world on the page, or `outpost-host up` |
| give a goal once | `POST /goal-runs` `{"goal": {"name": "try", "kind": "point", "params": {"x": 0.5, "y": 0}}, "robots": ["fake-1"]}` |
| ask in words | `POST /tasks/read` shows how it is read; `POST /tasks` plans; `POST /tasks/{id}/start` drives |
| follow it | `GET /goal-runs/{id}`: `state`, `reason`, `progress`, `decisions` |
| stop | `POST /robots/{id}/stop`, `POST /stop` for all: always taken |
| calibrate | `GET`/`POST /robots/{id}/calibration`, then `/keep`: the procedure's own steps, never numbers typed in |

Goal kinds and every field: `apps/mission-control/CONTRACT.md`, "Goals". An agent without a shell
uses `mission-control mcp --url URL`, which leaves out what only the operator may do.

## Judge it

- `201` and `running` are not a result. Read the run until it ends: `reached`, or the `reason` it
  gives.
- `as_expected` compares with the goal's `expect`; `run_key` is the drive in the Observatory. Open
  it there (`use-observatory`) before saying how it went.
- A refusal (`robot_offline`, `robot_busy`, `cannot_place`) names its cause. Fix the cause.
- A feature for a person is done when it works on the page: photograph the page and look at it.

## Ask first

- A real robot: every goal, drive and calibration, with the operator there.
- A deployed Mission Control (the operator's, on any machine): reading is fine; goals, settings
  and profile versions are theirs.
- A task that uses a paid model: `/tasks/read` says `model: true` when one would be asked.
- Another client drives the robot (`driven_by`): leave it. STOP is the exception.

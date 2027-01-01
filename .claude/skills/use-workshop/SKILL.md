---
name: use-workshop
description: Use the Workshop for what is known and measured about sensors, units, worlds, training projects and comparisons, and keep that work there - sensor facts with their sources, lessons, measuring benches, the worlds builder, and a project that holds a goal, its attempts and their scores. Use when asked about a sensor's range, width or noise, "what does this camera really see", "measure the sensor", "make a world", "start a training project", "which attempt is better", "the workbench", or before typing a sensor number from memory or keeping a comparison in a private notes file. Do not use to start a training (training-run) or to operate a robot (use-mission-control).
metadata:
  permissions:
    read: ["apps/workshop", "sensors", "lessons"]
    write: ["<scratch state folder>"]
    execute: ["outpost-workshop serve", "curl on loopback"]
---

# use-workshop

The Workshop ("the workbench") is the lab's place for sensors, worlds and training projects. It
knows what a sensor's maker says, what was measured, and how far the two are apart.

## A scratch one

```bash
cd apps/workshop && uv sync --frozen                              # once
uv run --frozen outpost-workshop serve --port 18461 --units tests/fixtures/units.json \
  --state <scratch>/ws --catalog <scratch>/catalog                # in the background
W=http://127.0.0.1:18461/api/v1;  curl -s $W/sensors
```

Give `--state` and `--catalog`: without them it uses the operator's own folders. A scratch one has
invented units and no projects; the operator's are on their deployed Workshop, which you may read.

## What is where

| Question | Call | Page |
| --- | --- | --- |
| what a sensor can do, and how sure that is | `GET /sensors/{id}`: each fact with its source and state | Sensors |
| how it works, in steps | `GET /lessons/{id}` | Learn |
| how two sensors, or the sheet and a measurement, differ | `GET /sensors/{id}/measured`, `/width`; its `compared` facts | the sensor's page |
| how well a model names things | `GET /sensors/{id}/recognition` | the sensor's page |
| what a unit on the desk sends now | `GET /units/{label}/live` | the unit's page |
| a world, and what a robot can reach in it | `GET /worlds` | Worlds |
| a training's goal, attempts, scores, where drives ended | `GET /projects/{id}`, `/drives` | Projects |

An agent without a shell uses `outpost-workshop mcp --url URL` (read only).

## Use it in the work

- **A sensor number comes from here or from the robot's profile, with its source.** A fact marked
  as the maker's is not a measurement; say which it is.
- **A profile value and the sensor's page disagree:** report it. Neither is changed to fit the
  other.
- **Comparing attempts** belongs in a project: the goal and the rule for deciding are written
  first, and the scores are recorded with the commit they came from. The rule is not changed after
  the scores are in.
- **A new room to try something in** is made in Worlds, which checks that the robot can reach it.
- **Something it cannot show** is a gap in the Workshop: say so.

## Ask first

Writing into the operator's Workshop (units, presets, projects, worlds, a promoted sensor page),
anything that asks a paid model, a recording from a real sensor, and every launch of a training.

## Not covered

How a robot did on a drive (`use-observatory`), calibrating a robot (`use-mission-control`), and
trainings themselves (`training-run`).

---
name: run-analysis
description: Analyse finished runs with the Observatory, after every run, batch or before/after comparison and before reporting a result. One script indexes the runs in a scratch Observatory, counts passes and contacts per group and scene, names the settings that differ between the groups (which two sides really differ in), asks the Observatory's anomalies and tightest point for each failed or touching run, and for the duck follows each touched obstacle through seen, kept, planned round. Use when a run or a batch has just finished, when asked "what happened", "why did it hit that", "why did it fail", "why are these runs worse than yesterday's", "use the Observatory", or before saying a change did or did not cause something. Do not use to start a simulator (sim-run) or to score a frozen dataset (challenge-batch).
metadata:
  permissions:
    read: ["<run folders>", "<data folder>/runs", "<data folder>/scenes"]
    write: ["<--out folder>"]
    execute: [scripts/analyse_runs.py]
---

# run-analysis

Run it after every pass, before you say what it shows. When a pass is not as wanted (a failure, a
contact, a fall, a refusal, a stall, fewer passes than before), do this first: no fix, no rerun and
no next pass until each such run has a cause from its recording, or is named as unexplained. It
reads the recordings and writes only under `--out`; the operator's data folder, index and
installation are not touched.

## Run

```bash
S=.claude/skills/run-analysis/scripts/analyse_runs.py
python3 $S <runs> --out <scratch>                                  # one group
python3 $S <lab>/runs/before <lab>/runs/after --out <scratch> --pictures
python3 $S <yesterday's runs> <today's runs> --out <scratch>       # different from before? start here
```

- Each argument is a group: one run's folder or any folder above several. `--data` names the data
  folder with their `run.mcap` when it is not beside the runs. `--all` looks into clean passes too.
- A challenge's run is read from its `result.json`; a goal from Mission Control or the task bench
  from its `runner.json`. A goal counts as passed when its answer was right by the truth.
- It needs `make sync-observatory`, and `make sync-robots` for the duck's chain. About 40 s for 80
  runs, a few seconds more for each picture.
- It ends `RUN-ANALYSIS DONE` (exit 0) or `PARTIAL` (1: the report names what it could not read).

## Read the report, in this order

1. **Outcome.** Counts per scene. `no verdict` is not a failure and not a pass: rerun it. "No
   contact check" means contacts were not measured.
2. **Settings that differ.** Before calling two groups the same code or blaming chance, read this.
   More than one difference: the comparison can't say which one did it.
3. **What the duck knew.** The verdict says which step failed, so which part to look at:

   | Verdict | Look at |
   | --- | --- |
   | never seen | the sensor's view and zone size: an obstacle this sensor can miss |
   | seen only as low, not kept | the low band (`low_margin_m`, `low_reach`) |
   | seen only beyond the memory's reach | `sensors.tof8x8.layer_m`, and when it left the 45 degree view |
   | seen near only during a look | what a standing look stores (`stand-memory`) |
   | seen near, not kept | the memory: what dropped or moved the point |
   | known, touched anyway | the plan and the following: the run's `plan`, `reflex_stop`, `tight_pivot` rows |

4. **The runs looked at.** The Observatory's anomalies in time order, the tightest point, and whether
   the path error was following or localisation. Open the picture for at least one run of each kind.

Then go deeper on one run. The report's scratch works with every Observatory command:

```bash
export OUTPOST_INSTALLATION=<--out>/observatory-0/installation.json
O=apps/observatory/.venv/bin/observatory
$O events <key>;  $O state <key> --at 42.5;  $O sensor <key> --at 27.6;  $O film <key> --at 42.5 -o f.png
```

## Before you report

- Every run that was not as wanted is in the report, with its cause and the evidence, or with "not
  explained" and what was checked. Group the ones with the same cause.
- Say what was seen in how many of how many runs; with few runs, give the test's p and say that
  chance is not excluded.
- A verdict is evidence for one run, not a cause for all of them. Look in
  `docs/wip/LEARNING-ARC-FINDINGS.md` for the same obstacle or scene: it may be known already.
- A comparison is judged by the rule written before it ran, not by what this finds.
- Zero everywhere is a sign of a broken reading. Check it on an obstacle the robot did see.
- When the Observatory could not show something you needed, say so to the operator: that is a gap in
  the Observatory (AGENTS.md rule 5), not a reason to keep a private script.

## Not covered

- The chain is the duck's (its 8x8 sensor) in a simulator, for boxes of the scene's file, and for the
  first obstacle touched. LEGO runs get the outcome, the settings and the Observatory's part.
- It uses this checkout's sensor thresholds; the mount and the reach come from the run.
- Live runs, real robots, camera (AI vision) answers, and the choice of a fix.

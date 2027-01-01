---
name: use-observatory
description: Open a drive in the Observatory and read it, before forming any idea of what went wrong and before writing a script of your own. One script serves a data folder on a free port, lists its runs, prints a run's events, anomalies and tightest point, and photographs the page at chosen moments. Use after every simulated or real drive, when asked "look in the Observatory", "what happened in that drive", "why did it get stuck", "show me the run", "compare the two drives", when a map looks wrong or twisted, or before reporting any result of a drive. Do not use to count a batch or a before/after (run-analysis, which builds on the same Observatory) or to start a simulator (sim-run).
metadata:
  permissions:
    read: ["<data folder>/runs", "<data folder>/scenes"]
    write: ["<--out folder>"]
    execute: [scripts/look.py]
---

# use-observatory

The Observatory draws everything a drive recorded on one timeline: what was really there, what the
robot saw, what it remembered, where it thought it was, what it decided. Look there first. A
private script answers only the question you already had.

## Look

```bash
L=.claude/skills/use-observatory/scripts/look.py          # needs `make sync-observatory` once
python3 $L DATA                                           # the runs in a data folder
python3 $L DATA RUN --at 71.5,300,540 --out OUT           # events, anomalies, tightest point, a picture per moment
python3 $L DATA RUN --at 480 --view eye --out OUT         # also: three, 3d, chase
```

- DATA is the folder that **holds** `runs/`. It is only read; the index goes in `--out`.
- The script ends its server. `--keep` leaves it up for a person, two hours unless you give
  another number, and prints its address and process id.
- Read the pictures with the Read tool. A picture nobody looked at is not evidence.

## Where a drive's recording is

| Who made the drive | The recording to open |
| --- | --- |
| Mission Control, or a test through the robot's `outpost-runner referee` | `<installation's data>/runs`: has the true position |
| the navigator alone (its own run folder, `payload-data`) | has **no** true position: no error, no clearance |
| `outpost-runner` batches, the duck's run folders | `run-analysis` indexes them for you |

A test that makes a scratch stack deletes its data folder at the end: copy `data/runs` and
`data/scenes` out first. "true position: NOT recorded" means you opened the wrong one of the two,
or that the robot was a real one. The page can fail to open such a run (a page error about
`map_to_world`): read its events instead, and say that the picture was not seen.

## What to look at, in this order

1. **The end of the drive, from above.** Do the remembered obstacles and the map lie on the true
   walls? A twist or a shift is one fault for everything else; find when it began by stepping
   `--at` back.
2. **The same view at the first refusal, alarm or stop**, and just before it.
3. **Belief against truth** at those moments (the Moment panel): position and direction error.
4. **The tightest point.** Clearance is from the robot's middle. Under its radius is a possible
   touch: check the contact, do not call it either way from this number.
5. **What it decided**, and the rule and numbers it gave (`events`).

Then say which layer is wrong: what it saw, what it remembered, where it thought it was, the plan,
or the following. A wrong memory and a wrong position look alike in numbers and quite different in
the picture.

## Ask it more

```bash
export OBSERVATORY_DATA=DATA OBSERVATORY_INDEX=OUT/index.sqlite
export OUTPOST_INSTALLATION=/nonexistent/x.json
O=apps/observatory/.venv/bin/observatory
$O events RUN --kinds refused,reflex_stop;  $O state RUN --at 42.5
$O sensor RUN --at 42.5;  $O clearance RUN
```

`$O --help` lists the rest. An agent without a shell has the same reads over `observatory mcp
--url URL`.

## Before you report

- Name the run, the moments looked at, and what the picture showed. Put old beside new when
  something changed.
- One drive shows what happened once. Say so.
- What the Observatory could not show is a gap in the Observatory: tell the operator, and fix it
  there.
- A private script is for a question these views cannot answer. Say which.

## Not covered

The operator's own data folder and installation (reading them is fine, importing is a write that
needs their go), video export, a run still being written, and the raw gyro and what the connector
learned (not recorded).

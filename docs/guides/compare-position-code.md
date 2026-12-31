# Compare two versions of the position code

Use this when you changed how a robot works out where it is, and want to know whether it now knows
better, before you spend hours driving. You record a few drives once. Then both versions of the code
play the same recordings, in seconds.

It answers one question: **how far off was the believed position, with the old code and with the
new?** It does not say whether the robot would arrive, touch something or fall: with other positions
it would have driven another way. A change that can move a robot is still compared by driving
afterwards.

Built for the camera robot (`ev3-base-oak`) and the duck. The design and its limits:
[RFC-0067](../rfc/RFC-0067-playback-a-recorded-drive-through-todays-navigator.md).

## The quick way: the recordings the lab keeps

On the workstation there are twenty: ten long drives of the camera robot and ten of the duck. In
the old checkout, then in the new one:

```bash
scripts/playback_set.py --robot ev3-base-oak --set finer-map --as old --data DATA
scripts/playback_set.py --robot ev3-base-oak --set finer-map --as new --data DATA
```

It checks each file against `datasets/playback-recordings.json` first, and needs no installation
file. Then go to [step 4](#4-read-the-answer). Record your own drives, as below, when these do not
show what you changed.

## Before you start

- Two checkouts of the lab: one with the old code, one with the new. Commit both, so the page can
  name them.
- An installation file for each, whose `robots` entry names that checkout's own `registration.json`.
  Playback refuses to keep an answer when the robot comes from another checkout: both sides could
  be the same code.
- The same `data` folder in both files.
- A machine that runs the simulator ([Set up a machine](set-up-a-machine.md)), for the recordings
  only.

## 1. Record the drives

A drive must be recorded when it is made; an older run cannot be played. For the duck, on a
challenge:

```bash
libs/simhost/.venv/bin/outpost-host lock -- \
  outpost-runner challenge 4 --seed 3 --inputs --data DATA --out OUT
```

For goals sent to a robot's referee, put `"referee": {"inputs": true}` in its environment entry. Each
navigator then writes `inputs-<n>.jsonl` in its own folder.

Choose drives that are hard for the position: long ones, with turns and several rooms. On short, easy
drives two versions look alike whatever you changed. Never use a sealed set's rooms.

## 2. Check that a recording can be trusted

Play it with the code that drove it:

```bash
outpost-runner playback RUN --position --robot ev3-base-oak
```

`apart` compares the played positions with the drive's own. With the same code they are the same:
`answered_otherwise` is 0 and `m.max` is 0 or almost 0. If they are not, leave the recording out.

## 3. Play each drive with both versions

In the old checkout, then in the new one, for every drive:

```bash
outpost-runner playback RUN --position --robot ev3-base-oak --set finer-map --as old
outpost-runner playback RUN --position --robot ev3-base-oak --set finer-map --as new
```

`RUN` is the run's folder or its inputs file. When the true positions are not beside it, name them
with `--truth FILE`. The record that names the run (`runner.json` or `result.json`) must be beside
one of the two.

## 4. Read the answer

Open `/drives` in the Observatory and pick the set. Each drive says better, worse or about the same,
by the usual distance from the true position in whole centimetres. The map and the chart show where
in the drive the two versions differ.

- **Most drives better, none clearly worse:** worth driving for real, before and after.
- **Mixed:** look at the drives that got worse before anything else.
- **About the same everywhere:** the change does not help the position on these drives.

A difference of a centimetre or two is not a reason to choose a version.

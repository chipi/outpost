# A robot that corrects its turning while it drives (design, 2027-01-01)

**Status:** tested offline on 2027-01-01, failed its rule, not built. The learning itself works;
it is not what the depth camera's map lacks. See "Result" below.

## Why

A turning calibration leaves an error: up to 0.12 in 100 of a right turn with a poor picture
(`TURN-CALIBRATION.md`). On five recorded drives, mapped again offline from the depth camera alone,
the largest position error was:

| `gyro_cw_short` | trial-5 | trial-6 | drive-1 | drive-2 | drive-3 |
| --- | --- | --- | --- | --- | --- |
| 0.02 | 20 cm | 39 cm | 24 cm | 23 cm | 58 cm |
| 0.0238 | 16 cm | 15 cm | 14 cm | 11 cm | 26 cm |
| 0.025 | 12 cm | 18 cm | 9 cm | 10 cm | 20 cm |
| 0.0262 | 13 cm | 16 cm | 7 cm | 11 cm | 21 cm |

The limit is 20 cm. The longest drive passes only with a value nearer than a real robot would have.

## What a recognised place tells

When the map maker recognises a place, it lays today's view on an older one. That gives how far the
robot really turned between the two visits, from what it saw, whatever the odometry counted. The
crate knows this already (the loop's edge); its `recognised` event does not say it. The event gets
two more fields: the time of the older view, and the turn between the two.

For each stretch between two visits:

`seen turn - counted turn = share x right turn + small constant drift x seconds + noise`

- **share** is what the calibration left of the right turns.
- **drift** is what the stands leave of the gyro's drift in time. The connector learns the drift at
  every stand and takes it off; what is left differs from stand to stand. So most of it is noise
  that grows with the seconds between the visits, and only a small part is the same all drive long.
- The turns are counted **raw**, before any share is applied. A change in the middle of a stretch
  would bend the count that began before it.

## Telling the two apart

One recognised place cannot: a longer time and more right turns explain the same difference. What
separates them is that they do not grow together. A stretch with many left turns has time and few
right turns; a pivot to the right has many right turns and little time.

- Both are estimated together (least squares with a starting belief), and the estimate carries its
  own uncertainty and how far the two are mixed up.
- **Two places recognised one after the other are not two proofs.** They mostly look back over the
  same stretch. Only stretches that do not overlap are used; where two overlap, the later one counts
  from where the earlier one ended.
- The starting belief is the calibration: share 0, with the calibration's own error. Constant drift
  0, and the noise from what the stands leave, measured and not guessed (below).
- **It does not know enough** while the share's uncertainty is above half of the starting one, or
  while the estimate is within two of its uncertainties of 0. Then nothing changes.
- Two visits less than one full turn or 20 s apart are not used: they say less than their noise.

## Not learning something wrong

- A recognised place counts only when the map maker accepted it (two agreeing matches in a row, as
  today) and its difference fits the estimate. One that does not fit is recorded and left out;
  three in a row that agree with each other are let in.
- One change moves the share by at most 0.0005, and never further than 0.006 from the calibrated
  value.
- Each change is a record in the run: the old and the new value, the places it came from, the
  uncertainty. "Not enough known" is recorded too, once, with why.
- It lives for one drive. It never writes the profile. A drive that ends far from the calibrated
  value says so, and that a new calibration is due.

## Where it works

In the localisation that draws its own map (`own_map@1`), between the odometry and the two that use
it, the belief and the map maker, so that both turn by the same count. Not in the connector: that
one runs on for other clients, and its value is the profile's. The map maker stays replaceable
(RFC-0069): one that does not say the turn between two visits teaches nothing, and the drive goes
on as today.

It is on when the profile has `localisation.learn_turns`; no profile has it. The duck's
localisation is another plugin and does not change.

## Order, and what must hold

1. **Offline.** The event's new fields, then the estimate over the five recorded drives.
   **Judged:** from 0.0238 and from 0.0262, the error a calibration leaves, every drive ends under
   20 cm by the recognised places alone; from 0.025 none gets worse by more than 2 cm; a drive with
   too few recognised places comes out as "changed nothing", with the numbers it has today.
   **Reported only:** from 0.02 the share must move the right way. It cannot arrive: at most 0.0005
   a change, and drive-2 recognised one or two places. The simulator's own numbers are used to judge
   and never to estimate.
2. **Wrong recognitions.** The same drives with one place in ten given a wrong turn, 5 to 20
   degrees off. The share must stay within 0.001 of what it was without them.
3. **In the drive**, behind the profile's setting, with one drive that is not counted.
4. **The proof is new drives.** Five drives are few and we have looked at them often. The three
   counted drives keep their rule (`RULE.md`).

If step 1 fails, the depth camera alone does not hold 20 cm on long drives with a calibration a real
robot can have, and we say so.

## Open

- What the stands leave of the drift. The five drives' recordings do not hold the raw gyro angle nor
  the drift that the connector learned, so the robot's own readings cannot say it yet. By the
  simulator's truth, which may size the noise and never enters the estimate: over 37 stretches of
  45 s between two stands, 0.12 degrees on average and 0.14 of spread, one of 0.48 (drive-2 left
  out: it mostly stood). That is little beside what 0.5 in 100 leaves of a drive's right turns, 15
  to 50 degrees. To be measured from the robot's own readings with one long run of standing and
  turning.
- Whether left turns need a share of their own on a real gyro. In the simulator they do not.
- The first recognised places come 60 to 120 s into a drive. Until then only the calibration helps.

## Result (offline, 2027-01-01)

Step 1 failed. Largest position error, depth camera alone, with the learning on:

| Start | trial-5 | trial-6 | drive-1 | drive-2 | drive-3 | Share at the end |
| --- | --- | --- | --- | --- | --- | --- |
| 0.0238 | 16 cm | 15 cm | 14 cm | 11 cm | **26 cm** | 0.0238 to 0.0253 |
| 0.025 | 12 cm | 18 cm | 10 cm | 10 cm | **20.5 cm** | 0.025, no change |
| 0.0262 | 13 cm | 17 cm | 7 cm | 11 cm | **22 cm** | 0.0252 to 0.0262 |

- **The share is found.** From 0.0238 it came to 0.0253 in two drives, and with too few recognised
  places it changed nothing. From 0.02 it moved up in four drives of five; the fifth changed
  nothing.
- **Wrong places did no harm** (step 2): the final share was the same to four digits in all ten.
- **It does not help where it must.** drive-3 goes over 20 cm with the right share too. There, and
  in the other worst cases looked at, the peak starts with one recognised place that turns the
  heading 1.5 to 3 degrees the wrong way; the next one puts it right.

Two looks at that, on the same drives, each with four values of the turn noise that the map maker is
told and three shares, 60 maps a row. They are five drives with small changes, not 60 drives.

| Noise added to a recognised place's turn | Over 20 cm | Middle value | Worst |
| --- | --- | --- | --- |
| none, as today | 7 of 60 | 13.6 cm | 37 cm |
| 1.5 degrees | 7 of 60 | 13.7 cm | 28 cm |
| 3 degrees | 5 of 60 | 14.1 cm | 30 cm |

Neither is a fix, and no value is taken from here. In the earlier recalculation the lidar stayed at
17 cm or less on the same five drives, at 0.0238, 0.025 and 0.0262.

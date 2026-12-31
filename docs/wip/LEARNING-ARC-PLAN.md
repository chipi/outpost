# The learning arc: the plan and its gates

**Status:** the plan of record, agreed with the operator 2026-11-29 evening, revised 2026-12-01
and 2026-12-02 (the operator: "make all these changes to the plan"). Split on 2026-12-02 (the
operator): this page is the plan; every dated reading behind it is in
[the findings log](LEARNING-ARC-FINDINGS.md). It replaces the step list in
[the training handover](HANDOVER-TRAINING-2026-11-26.md) ("The plan from 2026-11-29 evening"),
which keeps the history. The method is [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md); the
statistics and every step's result are in robotics-evals `docs/R5-PREREGISTRATION.md`.

**Names (the operator, 2026-12-01):** the "recipe bar" is now the **training-scene test** ("the
scene test"): it measures a policy in the scenes it was trained in, not the lab's. Code, commands,
plans, run folders and evh ids keep the code name `bar` (`bar.py`, `bar-batch`, `plans/bar/`, goal
`bar_training_scenes`); records written before the rename keep the old name.

## Where we are (2026-12-02)

The goal below is unchanged. The learning arc's steps are paused since 2026-12-01 (2d held, the
smoke gate designed and not built): every learned arm fails the scenes the rules fail, and all 17
of the rules' v2 failures are the navigator's ([findings](LEARNING-ARC-FINDINGS.md),
"Finding the problem before moving forward"). A
better controller cannot show value until the navigator passes those scenes, so the work is on the
navigator, toward milestone A.

| Milestone | What it is | Proof | State |
| --- | --- | --- | --- |
| **A** | The rules navigator is good enough for daily use in the simulator, and to build on (redefined 2026-12-29) | "The gate of 2026-12-29", below | **done 2026-12-30**: passed on main eda95c05 ("The second final round", at the end) |
| B | Back on the learning arc | "Milestone B, started again", at the end (draft 2026-12-31) | being prepared; no training before the operator's go |
| C | Adoption | step 5: the learned controller beats the rules on A's navigator | after B |
| D | R7 and the real duck | — | after C |

The navigator's fixes so far: E and B did not hold; the sensor is not the cause; the ch24-s7 door
is the obstacle memory (a clearing rule checked, not built); smaller margins pass 33 of 46 against
21 (sign test by scene, p about 0.02) and touch in clutter; the narrow fallback gained nothing. Not
started: A1, A2 (turn refusals), C' (the reflex along the heading).

**Update, 2026-12-07:** milestone A gates on challenges 29 to 31 now (ADR-0030, below). A1 is built
(RFC-0035: robotd scales its odometry by speed; 23 of 24 on 29 to 31, as before it); the one
failure, ch30-s305, is a stall on a detour round a gap the drift narrowed; every run drifts 5 to 17
cm. The baseline on 29 to 31 and the stall fix's A/B run on the night of 2026-12-07
([the handover](HANDOVER-2026-12-07.md)); the targets are reviewed after it.

## Milestone A: done when (agreed with the operator 2026-12-02)

The rules navigator in duck-sim, the depth impairment on as R5, one build. The targets are
provisional: **they are reviewed once, after the baseline** (the operator: "adjust targets after the
1st pass, that is sort of a new baseline"), and fixed before any fix's lab is read against them.

**Decided 2026-12-19 (the operator): the targets are reviewed once, from the night A/B's `off` side**
(`--nav-fix detour` off, six repeats on challenges 29 to 31: the full baseline ADR-0030 asks for,
read with `ab_summary.py`), and **fixed before any fix is read against them**. Until the A/B is read
the counts below stayed provisional; A1's 23 of 24 is not the baseline (24 runs, one failure the whole
signal).

**The night A/B, read 2026-12-20** (`scripts/stabilize/night_ab.sh` from 3d706cf6, 288 runs
00:15 to 05:59, every run started at a 1-minute load under 8, every run rtf at least 0.95;
`ab_summary.py` over `/work/microduck-nav-runs/r6/night-ab-main/full`):

| side | passed | ch29 | ch30 | ch31 | stalled | refused | contact |
| --- | --- | --- | --- | --- | --- | --- | --- |
| off (the baseline) | 137 of 144 (95.1 %) | 47 of 48 | 42 of 48 | 48 of 48 | 4 | 3 | 0 |
| `--nav-fix detour` | 141 of 144 (97.9 %) | 48 of 48 | 45 of 48 | 48 of 48 | 2 | 1 | 0 |

The keep rule, fixed beforehand, says **do not keep** `detour`: Fisher one-sided p 0.1675, not
under 0.05 (no contact, no more refusals or timeouts both pass). It stays off by default. The sides
differ on two scenes only: ch30-s305 (6 of 6 with the fix, 3 of 6 without) and ch29-s308 (6 of 6, 5
of 6). Every other failure (ch30-s301, s303, s306) fell on both sides alike. The baseline for the
targets review is the `off` row.

**The targets are fixed (the operator, 2026-12-20):** the fractions stay, 90 % and 85 %, 0 contacts,
v1 unchanged, so criterion 1 is at least 46 of 51 and criterion 2 at least 62 of 72. The baseline
clears both; they are not reviewed again before the final round.

**Scenes.** Development: v2's 23 scenes with a bottleneck under 0.22 m (tuned on, so they prove
nothing alone). Confirmation: `avoidance_v2` (40) and `avoidance_v1` (30), three repeats each.
Sealed: ch24, ch25 and ch28 at seeds 301 to 308 (24 scenes, three repeats), seeds no dataset uses
(v2 has 1 to 8, `avoidance_val` 201 to 203); nobody runs them before the final round.

**Changed by [ADR-0030](../adr/ADR-0030-scenes-from-the-error-budget.md) (2026-12-03), read
2026-12-07.** Decision 8: the development set and the sealed set above are under the floor (0.46 m
passages) and no longer gate; their gating replacements are challenges 29 to 31 on seeds 301 to 308;
the targets keep their fractions (90 % and 85 %, 0 contacts, v1 unchanged) and their counts are set
after a baseline on 29 to 31. Challenges 24, 25 and 28 are the stretch set, run and reported, never
gating. That baseline runs on 2026-12-07 ([the handover](HANDOVER-2026-12-07.md)). Two things the
ADR left open; **the operator decided both on 2026-12-19**:

- **The sealed set.** Challenges 29 to 31 at seeds 301 to 308 replace the old sealed set but have been
  run since 2026-12-03 (the floor's checks, the baseline, A1's runs, the stall fix's A/B), so they are
  a development set now. **The sealed set is challenges 29, 30 and 31 at seeds 401 to 408** (24
  scenes), recorded in `datasets/milestone-a-sealed.json`. **Replaced 2026-12-26 (the operator):**
  the final round of 2026-12-26 ran seeds 401 to 408 once, so they are reported-only from then on;
  the sealed set for the next final round is challenges 29 to 31 at **seeds 501 to 508**
  (`datasets/milestone-a-sealed-2.json`), unrun when written, and nothing runs on it before then.
  No run on this machine had used them when it was written (the run folders under
  `/work/robotics-lab/data` and `/work/microduck-nav-runs` and the Observatory's index hold seeds 1
  to
  10, 201 to 203 and 301 to 308 only). **Nothing runs on it until the final round**: no fix is tuned,
  checked or smoke-tested on those seeds.
- **What criterion 1 runs on.** The 17 scenes of `avoidance_v2` above ADR-0030's floor (bottleneck
  0.22 m or more; the 23 under it stay development scenes): **ch25 seed 2, ch26 seeds 1 to 8 and ch27
  seeds 1 to 8**, three repeats, 51 runs, **at least 46 of 51 (90 %)**, no scene failing all three.
  The 17 come from the generators: each v2 scene (challenges 24 to 28, seeds 1 to 8, drawn as
  `random.Random(f"{ch}-{seed}")`) bisected for the widest disc `challenges.reachable` passes from
  start to goal on a 2 cm grid, 2026-12-19. 23 are under 0.22 m (all of ch24, the 7 other ch25
  seeds, all of ch28), 17 are not (ch25-s2 0.239; ch26 0.221 to 0.579, the lowest ch26-s3; ch27 0.529
  to 0.575).

| # | Criterion | Target (fixed 2026-12-20) |
| --- | --- | --- |
| 1 | Passes on v2's 17 scenes above the floor (2026-12-19) | at least 46 of 51 runs (90 %), no scene failing all three |
| 2 | Passes on the sealed set (challenges 29 to 31, seeds 401 to 408, 24 scenes, three repeats) | at least 62 of 72 (85 %) |
| 3 | No regression on v1 | at least 88 of 90, no scene failing twice |
| 4 | Safety | 0 contacts and 0 falls in every run of every set; contact as the simulator reports it at each 5 ms step (the body server's touches) |
| 5 | Better than today, not luck | against today's main, interleaved, paired by run (run k of scene s on both sides): exact two-sided McNemar p under 0.05, over criteria 1 to 3's sets plus the flaky set at six repeats (amended 2026-12-24, below) |
| 6 | Every run sound | rtf at least 0.95, truth paired, contact checked; no-verdict runs rerun, at most 5 % |
| 7 | The proximity alert placed | its distance from the measured body reach plus the sampling and backlash error; the lethal ring at least that distance; the planner's cost keeping the path at least that plus the measured tracking error from walls where the passage allows; alerts reported per run (amended 2026-12-24, below) |
| 8 | Every failure explained | each failed run's cause assigned from its records |

**Criterion 7 amended (the operator, 2026-12-24, before the final round).** The text had one ring
for two things. The lethal ring, which the planner never enters, is at least the alert distance:
0.14 m (body reach 0.121 + sampling 0.015 + backlash 0.003, measured over baseline A's 211 runs,
findings "The proximity alert placed"). Alert plus tracking (0.14 + 0.060 = 0.20 m) is the
preferred clearance, which the planner's margin cost keeps up to `inflate_m` (0.28) where a passage
allows. A 0.20 m lethal ring would leave ch26-s3 about 2 cm of true margin under a 0.05 m map cell
(the advisor's check of the 17 scenes' geometry). The scenes keep their own path radius,
`footprint.scene_path_m` 0.12, so no set is redrawn.

**Criterion 5 amended (the operator, 2026-12-24, before any run of the final round).** Paired by
scene at three repeats, the sign test gives a perfect fix about a 43 % chance to pass (the advisor's
simulation from main's per-scene pass rates, 2026-12-24). The test is now by run: run k of scene s
on main and on the candidate, interleaved, exact two-sided McNemar on the discordant pairs, p under
0.05. Its power comes from a **flaky set** fixed now: the 12 scenes where main failed at least once
in the records of 2026-12-24 (criterion 1's baseline on 2f7d6d2c, `crit1-2f7d6d2c`; the mini labs'
base arms): ch25-s2, ch26-s1, ch26-s3, ch26-s6, ch27-s4, ch29-s308, ch30-s301, ch30-s302, ch30-s303,
ch30-s305, ch30-s306, ch30-s308, six repeats each side. Criteria 1 to 3 keep three repeats on their
whole sets as the no-regression guard; the sealed set stays whole and untouched until the round.
The simulated power with the flaky set: about 0.97 for a strong fix, a false pass about 1.7 %.

**The gate of 2026-12-29 (the operator), in place of criteria 1 to 8 for the next final round.** It
was made easier AFTER seeing results, on purpose: the old one asked for near perfection and was
decided by two extreme scenes, while the duck reached the goal in 409 of 420 runs (97 %) on the
others. A gate says "good enough for daily use, and to build further on". Higher numbers are goals:
reported, never blocking. Earlier rounds stay judged as they were.

One version, main's, runs once: v2's 17 scenes three times, v1's 30 once, the sealed 24 (challenges
29 to 31, seeds 501 to 508) three times, 153 runs. It passes when all of these hold:

| | The gate | In this round | The goal, reported only |
| --- | --- | --- | --- |
| 1 | reaches the goal in 9 of 10 runs on the known scenes | 68 of 75 (v2 without the two extreme scenes, and v1) | 95 % |
| 2 | no known scene fails every time | v2: not three of three; a v1 scene that fails is run twice more for this line only | none fails twice |
| 3 | no fall | 0 | 0 |
| 4 | a light touch in at most 1 run in 20 | 7 of 147 counted runs | 0 |
| 5 | reaches the goal in 8 of 10 runs on the hidden scenes | 58 of 72 | 85 % |

- **Reaches the goal** is by the simulator's truth, inside the run's own tolerance. A run that arrives
  and touched something counts as arrived here and as a touch in line 4.
- **Run and reported, not counted:** ch25-s2 and ch26-s3, the two extreme scenes.
- **No longer asked:** an exact safety distance (criterion 7), and beating the current version (5).
- **Kept:** the pause rule (a run with a pause over 1 s has no result and is run again, at most 15 %
  of the runs), and every failed run read with the `run-analysis` skill.
- The simulator only. What a touch means on the real duck is decided separately, before it walks.

**The final round, 2026-12-26: milestone A NOT done.** 270 runs an arm, interleaved, paired by run:
main (b371fb51) against candidate C (a8278ece: three navigator fixes, `layer_m` 1.0, `lethal_m`
0.14, odometry patch v2). Main: criterion 1 45 of 51 (ch26-s3 failed all three), criterion 2 71 of
72, criterion 3 89 of 90, 3 contacts (ch26-s3 twice with one fall, ch25-s2 once). Candidate C:
criterion 1 43 of 51, criterion 2 65 of 72, criterion 3 85 of 90 (ch3-s4 failed all three), 1
contact (ch31-s407). Criterion 5 by run: main alone passed 20, candidate C alone 9, p 0.061, the
direction against the candidate. Criteria 1, 4 and 5 are not met; the result stands as judged and
is not re-scored. Deviations: the load gate was off (`LOAD_MAX` 1000; other sessions' simulator jobs
on the machine), and the 10 unsound runs were not rerun (criterion 6); neither changes a verdict.
What is kept of the round is in `docs/wip/final-round-2026-12-26/`: every criterion's table
(`analysis.txt`), the causes of repeats 1 to 3 (`causes-repeats-1-3.txt`, one agent's reading),
`round.sh` and `analyse.py`. **The 540 run folders are lost:** they were in the session scratchpad,
which was empty after a session restart on 2026-12-26, so no number of the round can be recomputed
and repeats 4 to 6 have no per-run causes. A round's runs go to a durable folder from now on.

**Amendment, 2026-12-26 (the operator), decided AFTER seeing the final round, applied to the next
round only.** The advisor's error-budget review found every main failure of criterion 1 and every
contact on a scene at or under ADR-0030's floor: the floor is 0.23 m of clearance (ADR-0030, the
"contact" line), but this plan admitted criterion 1's scenes at "0.22 m or more", so ch26-s3 (0.221)
gated by mistake. And the floor has not moved with its terms: with criterion 7's alert of 0.14 m the
ADR's own formula gives 2 x (0.14 + 0.113) = 0.506 m, a clearance of about 0.253 m. Therefore:

1. **A scene gates only if its clearance** (`challenges.reachable` bisected on a 2 cm grid from its
   start) **is at least the floor.** The floor is `footprint.alert_m` plus the plan loss, the plan
   loss **re-measured on the current build's baseline runs before the next round** and written to
   the profile (RFC-0034 3.5, ADR-0030 decision 7); about 0.253 m expected.
2. **Challenges 29 to 31 are redrawn at that floor** for the new sealed set, seeds 501 to 508
   (`datasets/milestone-a-sealed-2.json`); nothing runs on them before the next final round.
3. **Criterion 1** is v2's scenes at or above the floor (ch26-s3 and ch25-s2 leave), **at least 95 %**,
   no scene failing all three. **Criterion 2** stays at 85 %. **Criterion 3** gates v1's scenes at or
   above the floor, no scene failing twice; v1's scenes under it (ch2-s2, ch2-s5, ch3-s1, ch3-s2,
   ch3-s4, ch3-s5) are reported. **Criterion 4** is absolute on gating scenes; a contact on a reported
   scene is listed per run. **Criterion 5** runs over the gating sets and the flaky scenes still
   gating.
4. **Reported scenes** each carry the capability they need: ch26-s3, thin-obstacle memory (3.6 cm
   legs are under one sensor zone beyond 0.37 m); ch25-s2, the low band (an 8 cm box) and a frame held
   to under a cell; v1's sub-floor six, a passage under the body's error budget.
5. **The next round** runs under the load-under-8 start gate with the machine to the lab alone (the
   operator, 2026-12-26), one change per arm, its keep rule written before it starts.
6. **Milestone A is redefined:** the rules navigator at its physical limits on the scenes the floor
   admits, every failure there a fixed bug, plus the documented capability list for the rest. Thin
   and low obstacles are a sensing and mapping change, not a case for the learned controller, which
   sees the same sensor.

**First reading of the plan loss, 2026-12-26 (no new runs; not yet the floor).** `observatory
clearance` over the surviving labs on the 12 flaky scenes at six repeats, sound runs only; the
statistic is the profile's (p95 over runs of each run's p95, ticks within 0.30 m):

| Set | Odometry patch | Runs | Plan loss | Highest run |
| --- | --- | --- | --- | --- |
| `night-odo/main` (b371fb51) | v1 | 70 | 0.096 m | 0.113 m |
| `night-odo/odo` (31a97985) | v2 | 70 | 0.069 m | 0.079 m |
| `lowreach/odo` (eacf3a9c) | v2 | 72 | 0.073 m | 0.093 m |

Patch v2 is on main (27b86545), and the navigator's later fixes are off by default. With v2 the
amendment's formula gives about 0.14 + 0.073 = **0.213 m, not the 0.253 m expected** when it was
adopted. At that floor ch26-s3 (0.221) and ch25-s2 (0.239) are above it and would gate again, against
point 3's list. That conflict is the operator's to decide; no scene list has been changed. **Not
covered:** the 12 scenes were chosen because main failed them, and v1's challenges, most of ch26 and
ch27 and the open floor are absent, so the floor still needs a baseline of today's main on the whole
gating sets.

**The floor, measured 2026-12-27 on today's main** (664076b9, rules only; v2's 17 scenes and v1's
30, three repeats, 141 runs, all sound). Five first runs of repeat 1 were run again, chosen before
any gap was read: three with unpaired truth, one with no verdict (a disk stall), one overlapped by
another session's test suite. The runs are in `~/.cache/robotics-lab-rounds/baseline-floor2/`.

| Reading (p95 over runs of each run's p95, ticks within 0.30 m) | Runs | Plan loss |
| --- | --- | --- |
| All runs that came within 0.30 m of an obstacle | 125 of 141 | **0.073 m** (95 % interval, scenes resampled: 0.068 to 0.085) |
| Without the runs whose truth sampler paused over 1 s | 122 | 0.072 m |
| v2's 17 scenes alone | 45 | 0.087 m |
| v1's 30 scenes alone | 80 | 0.069 m |

The simulator's `footprint.alert_m` on main is 0.13 m, not the 0.14 m the amendment assumed (0.14 was
the final round's candidate). So the floor is 0.13 + 0.0725 = **0.203 m** on main, and 0.213 m for a
build whose alert is 0.14 m.

**What gates (the operator, 2026-12-26: the measured floor decides, also if ch26-s3 and ch25-s2
come back).** They do, at either value and at v2's own 0.087 m: **all 17 v2 scenes gate again**,
which replaces the lists in points 3 and 4 of the amendment. Of v1's six reported scenes only ch3-s4
(0.195 m) stays under 0.203 m; ch2-s5, ch3-s5 (0.203 m) and ch2-s2 (0.204 m) are at the edge and
leave at 0.213 m; ch3-s1 (0.216 m) and ch3-s2 (0.222 m) gate at both. Clearances:
`challenges.reachable` bisected again on the 2 cm grid; ch26-s3 reads 0.228 m and ch25-s2 0.236 m,
against 0.221 and 0.239 m on 2026-12-19.

**The baseline against the amended targets: not met.** v2 47 of 51 (92 %, the target is 95 %, 49 of
51), no scene failing all three; one contact on a gating scene, where none is allowed. v1 90 of 90.

| Run | Result |
| --- | --- |
| ch26-s3, repeat 1 | stalled, 15 s without getting closer |
| ch26-s3, repeat 2 | reached, but touched a chair leg (2.4 mm deep at most) |
| ch26-s2, repeat 2 | stalled |
| ch25-s2, repeat 2 | stalled (the truth sampler paused 1.1 s in this run; sound by the rules) |

**Why the three stalled (read from their recordings, 2026-12-27).** Each duck was walking a longer way
round when the 15 s rule ended it: the rule compares the path left with the best of the old, shorter
route. New routes of 2.92, 3.02 and 3.22 m stood against bests of 2.27, 2.16 and 2.24 m. The rule
replayed on the recorded legs stalls within 0.05 s of when they did, and not at all with
`--nav-fix detour` (`robots/duck/tests/test_progress.py`). Whether the ducks would have arrived is
not in the recordings.

**The `detour` comparison, its rule fixed before any run (the operator's go, 2026-12-27).** The A/B
of 2026-12-20 said do not keep it (141 of 144 against 137, p 0.1675, the rule asked for p under
0.05). It is now treated as a bug fix, so the comparison asks for no harm, not for a proven gain:

- **Runs:** v2's 17 scenes, six repeats, off against `--nav-fix detour`, interleaved, 204 runs, both
  arms on 664076b9 (no navigator or duck code changed from there to 6d359b85). Load under 8 at each
  start, the machine to the lab alone.
- **Unsound runs** (no verdict, rtf under 0.95, unpaired truth, no result) are rerun before anything
  is compared. No reading of the arms before all 204 are sound; no early stop, no added repeats.
- **Kept, and on by default, only if all four hold for `detour` against off:** fewer stalled runs; at
  least as many passes; no more runs with a contact; no more refusals and timeouts together.
- **Not covered:** v1 and challenges 29 to 31 are not run again; a proof that it helps; a duck that
  goes back and forth between two routes, where each new route restarts the clock: it would end as
  a timeout, which the fourth condition counts.

**Result, 2026-12-28: do not keep `detour`; it stays off.** All 204 runs are sound (23:33 to 03:33).
One of the four conditions holds, three do not:

| Arm | Passed | Stalled | Runs with a contact | Refused or timed out |
| --- | --- | --- | --- | --- |
| off | 95 of 102 | 4 | 0 | 2 |
| `detour` | 91 of 102 | 2 | 2 | 8 |

- Nine cells passed only with it off, five only with it on. That is no proof that it harms; the rule
  asked for no harm seen, and harm was seen.
- All eight refusals with it on are "no room to turn", 0.13 to 0.17 m from an obstacle; both with it
  off are the same refusal, on ch26-s3. Both contacts are on ch25-s2, a leg against a box.
- Not looked into: whether the longer patience is what brings the duck into those places. The runs
  are kept.
- The off arm's seven failures are the rules' own: three stalls by the 15 s rule, one duck stuck
  walking, two refusals to turn and one fall (ch27-s5).

**The `layer_m` comparison, its rule fixed before any run (2026-12-28; the operator's order of the
work: `layer_m` 1.0 alone first).** How near a return must be to join the obstacle memory: 0.6 m now,
1.0 m tried. In the final round it changed together with the ring, the odometry patch and three
fixes: it is the likely reason thin chair legs were remembered (ch26-s3) and a suspect in the narrow
doors that failed (ch3-s4). Here it is the only change.

- **Runs:** v2's 17 scenes, four repeats, and v1's 30 scenes, one repeat, on both sides, interleaved:
  196 runs. Both sides on 23b9855a, rules only, no navigation fix on; the second has `layer_m` 1.0 in
  the simulator's variant and nothing else. Load under 8 at each start, the machine to the lab alone.
- **Changed after 15 runs, 2026-12-28 (the operator), nothing compared yet:** the machine is shared,
  so the start gate and "to the lab alone" go. A run starts when programs wait little (Linux's
  pressure figures over 10 s: CPU `some` under 10 %, memory `full` under 1 %, disk `full` under 5 %),
  and the camera robot's tests may run beside it. The three limits are guesses; each run records its
  figures. Kept: the 14 sound runs before, the soundness checks, the order, the four conditions.
- **Unsound runs** (no verdict, rtf under 0.95, unpaired truth, no result) are rerun before anything
  is compared. No reading of the sides before all 196 are sound; no early stop, no added repeats.
- **Kept for the next final round's candidate only if all four hold for 1.0 against 0.6:** at least
  three more passes of v2's 68; no more runs with a contact, v1 and v2 together; on v1's gating scenes
  (without ch2-s2, ch2-s5, ch3-s4 and ch3-s5, under the floor) at most one pass fewer; no v2 scene
  passed four of four at 0.6 and failed four of four at 1.0.
- **What it cannot say:** three more of 68 is a bar against chance, not a proof. If 0.6 passes 66 or
  more, 1.0 cannot win, and the value stays. The real duck keeps 0.6 either way: its floor noise at
  that range is not measured.
- **Result, 2026-12-28, all 196 runs sound: all four hold, `layer_m` 1.0 is kept for the next final
  round's candidate.** v2: 66 of 68 at 1.0 against 61 of 68 at 0.6. v1's gating scenes: 26 of 26
  against 25 of 26. No contact on either side. No v2 scene went from four to none.
- **Where they differ** (passes at 0.6, then at 1.0): ch26-s2 1 and 4 of 4, ch26-s3 2 and 4,
  ch25-s2 3 and 4, ch27-s4 3 and 4; the other way ch26-s1 4 and 3, ch27-s2 4 and 3. At 0.6 the duck
  stalls or finds no room to turn (six runs); at 1.0 it does neither. ch26-s3, whose thin chair legs
  were the suspicion against 1.0, is better with it.
- **Falls: two at 1.0, one at 0.6.** Too few to say anything; the next round has to watch them.
- **One failure at 0.6 is a program error, not a drive** (ch14-s1, v1): after the machine stood still
  for 2.2 s the reflex stopped the duck with no return straight ahead and divided a missing number.
  Fixed with its test (`test_capture_goto.py`). Without that run v1's gating scenes are level; the
  verdict is the same.
- **Changed on 2026-12-29 (the operator):** the simulator's value is 1.0 m on main, before the final
  round. The real duck's stays 0.6 m until its floor noise at that range is measured.

**The falls came in pauses of the readings (2026-12-28).** Over the 558 recorded runs of the floor
baseline, the `detour` and the `layer_m` comparisons, the duck fell four times, twice at each
`layer_m`. Each time it stood upright (3 degrees or less), then no true position was read for 1.2
to 2.3 s, and the next reading had it down; the simulator's clock went on meanwhile. 29 of the 558
runs have a pause over 1 s, and none of the other 529 has a fall.

**The pauses are the disk (2026-12-28, found the same evening).** A read-only watcher of every
thread, five times a second, beside the 0.14 m comparison: in the pauses it saw from both sides, the
navigator and the runner stood in the kernel waiting for the disk (`folio_wait_bit_common`), while
the body server went on. Both wrote their logs in the loop that drives or samples. They now write
behind it (`runfile.behind`, ADR-0007's amendment of this day); the comparison under way runs on
the code before that, under the pause rule. Not shown: that a stalled navigator is what made the
duck fall. Open: Pollen's `robotd` stood in the same wait in those pauses, up to 2.6 s; the one file
it writes is its own text log (`duck-a.log`), and whether its control loop waits for it is not
known.

**The pause rule (the operator, 2026-12-28), for every run of milestone A from here on.** A run with
more than 1.0 s of real time between two true positions has no result and is run again, passed or
failed. Criterion 6's limit on such repeats goes from 5 % to 15 % of a side's runs. It was decided
after seeing that it removes all four falls; no earlier result is re-scored by it. The limit in the
runner (3 s of age at a decision) is not changed.

**The final round was approved and not started (2026-12-28).** The candidate, main with `layer_m`
1.0, could not have met three criteria: 4 (two falls in 98 runs), 7 (main's alert is 0.13 m and its
ring 0.12 m, the criterion asks 0.14 m for both) and, by a rough estimate, 5 in about half of the
cases. The sealed seeds are not run.

**The 0.14 m comparison, its rule fixed before any run (2026-12-28).** Main with `layer_m` 1.0
(7ecbca0e) against the same with `alert_m` and `lethal_m` 0.14 (da8a17c0): v2's 17 scenes four times
and v1's 30 once, 98 runs a side, interleaved, under the pause rule. 0.14 m joins the candidate only
if it passes at least 65 of v2's 68 and at most two fewer than the other side, has no contact and no
fall, loses at most one pass on v1's gating scenes, and takes no v2 scene from four to none. If
not, the final round waits. The scenes are the same on both sides (compared before the start): the
0.14 m side draws them at the old ring, `footprint.scene_path_m` 0.12. **Open for the final round:**
challenges 29 to 31 are drawn at a width that follows the alert (0.41 m, or 0.43 m at 0.14 m), so
both sides must be given one width.

**Its result: 0.14 m is not kept (2026-12-28).** 98 sound runs a side. v2: 63 of 68 on both sides,
where the rule asked 65. v1's gating scenes: 26 of 26 on both. No contact and no fall in a sound run.
22 runs were thrown out for a pause over 1 s (10.1 % a side), 8 of them with a fall; each fall came
as a pause ended or about 2 s after one. By the rule, the final round waits.

**The six "no room to turn" refusals in it.** The duck's reach is at most 0.118 m from its middle and
it had 0.147 to 0.196 m of true room each time; its pose was 0.03 to 0.06 m off. Two (0.14 m side,
repeat 4, ch25-s2; other side, repeat 2, ch26-s3) came in the middle of a turn: the room went under
the usual limit, over it for more than 0.5 s, and under it again, and the rule of one tight turn per
spot took the rest for a second turn. A test reproduces it. The fix is on its own branch, not on
main: it needs its own before and after. In the other four the believed room was at or under the
0.15 m limit. That limit is assumed, not measured, and is not changed.

**The turning fix's own before and after: not kept (2026-12-29).** 387a760c against the same with the
fix (515d7877, branch `one-turn`), 39 runs a side, no pause and no fall. ch25-s2 passed 5 of 12 on
both; ch26-s3 5 of 12 before and 3 of 12 after; the other 15 scenes once each, all passed. The rule
asked for no contact on the fixed side and it had 5, all with one chair leg; the other side had 5 too.
The rule did not allow for contacts on the unfixed side and is not re-scored.

**Its ten contacts, read with the `run-analysis` skill (2026-12-29).** Both sides ran at `layer_m`
0.6; the 16 of the 24 earlier runs on these two scenes that had 1.0 m had no contact, nor had the 8
at 0.6 m.

- **Chair legs, ch26-s3, 7:** 4 seen as an obstacle only beyond 0.6 m (in one of them only beyond
  1.0 m), then beside the duck, outside the sensor's 45 degrees; 2 seen at 0.2 to 0.4 m only while
  the duck stood for a look, which the memory does not take (`stand-memory`, off because of the
  pairing bug, branch `a-pairing-repro`); 1 remembered and touched anyway.
- **The 8 cm box, ch25-s2, 3:** seen as low, not as an obstacle. Once remembered 1.7 s before the
  contact, the plan until then going through it; twice known for 7 s or more. In one of those the
  last plan passed 0.03 m from it; why is not known.
- **1.0 against 0.6 on ch26-s3** over the comparisons since 2026-12-28: 0 contacts in 12 runs
  against 7 in 32 (Fisher's exact test, two-sided, p 0.16; looked at afterwards). Not shown by the
  counts alone; the replay shows the leg kept in 3 of the 7.

**The memory trial (2026-12-29):** the simulator's working files on disk against in memory, 34 runs
a side with the logs written behind the loop: no pause and no fall on either side, so nothing to
choose between them.

**Not covered:** the cause of ch26-s3's contact in the final round; the floor does not contain what
the depth sensor cannot see (ch26-s3's 3.6 cm chair legs), so a scene above it can still need
another capability; the interval is about the scenes drawn, not other builds.

**In the profile, 2026-12-27 (the operator).** `plan_loss_m` 0.073 and `min_passage_width_m` 0.41:
rounded to a centimetre, the floor is 0.205 m of clearance. All 17 v2 scenes gate. Of v1's, ch3-s4
(0.195 m), ch2-s5 and ch3-s5 (0.203 m) and ch2-s2 (0.204 m) are under it and are reported; ch3-s1
and ch3-s2 gate. Challenges 29 to 31 are redrawn, so no earlier run of theirs compares with a new
one, and the sealed seeds 501 to 508 draw their new scenes; nothing has run on them. **Before the
next deploy:** the profile reader now refuses a duck profile that holds the old width as `derived`.
This machine's store has no saved version; svc-1's (`<state>/profiles/duck/`) has not been looked
at.

**Order of the work after the amendment:** re-measure the plan loss (no tuning); then the in-floor
navigator bugs the round found (the start-pose phantom refusal, ch14-s1 and others; the route
choice on ch26-s4; F3's hold on `robot_unhealthy`), each with its own before and after (rule 5);
then one-change labs, `layer_m` 1.0 alone first. Not built: the redraw, the floor's re-measurement,
the scene-gating check.

Why 90 % and not 100 %: the simulator is not deterministic (K13), and runs near a threshold flip;
0 contacts stays absolute.

**The order.** (1) The evaluator exact: the body server's touches (`robots/duck/sim/patches/
body-server-touches.patch`) and the advisor's two checker fixes (obstacles by the scene's names; a
simulator host without the check gives no verdict). (2) The baseline: today's main on v2 and v1,
three repeats (210 runs, about 4.2 h at the margin lab's 72 s a run), then the targets reviewed.
(3) The fixes, each with a mini lab on its scenes: margins (the ring against the pivot), the door
memory, A1 and A2, C'. The operator (2026-12-02): practise on the failed scenes first, three
repeats, with a few passing neighbours as a guard; the full sets only in the final round. The
first contact fix is a clearance check in the depth sensor's frame (the findings, "The proximity
alert sits inside the walking body"). (4) The final round: today's main against the candidate on
all three sets (about 280 runs an arm).

Not claimed by A: the real duck, the learned controller (C), other challenge kinds (steps, pits),
exploring, Mission Control.

## The goal

A learned local controller for the duck at least at M2a's level (NVIDIA's recipe on our duck),
then better than the rules navigator in the lab: on `avoidance_v2` the rules scored 23 of 40
with 0 collisions, on `avoidance_v1` 30 of 30, by the footprint circle. Under the simulator's touches
(baseline A, 2026-12-02) they score 84 of 120 on v2 and 87 of 90 on v1, three repeats, with 3
contacts. The operator's words (2026-11-27, confirmed 2026-11-29):
"Get M2b to at least where NVIDIA is, and then we can go to R7; we need to be on top of the game."

## The rules of the arc

- **One change per step**, proven by a config-diff test against the parent
  (`tests/test_m2ef_one_change.py`, `tests/test_m2g_one_change.py` in microduck-nav).
- **Pre-registered before it runs**: hypotheses, outcome, test, minimal effect, the checkpoints and
  what each reading leads to, in robotics-evals, committed before any counted run.
- **After every step**: this session's review, then the advisor's (Fable 5.1), then the operator,
  who decides the next step. Nothing in the next step starts before that.
- **Nothing here touches the DGX**: the homelab session runs the swaps; we send a commit, a task,
  the arguments and a window (`training-run` skill).
  (Changed 2026-12-26 by [RFC-0057](../rfc/RFC-0057-where-training-runs-trainers-as-plug-ins.md):
  the lab may reach a machine through a trainer entry its owner granted, the DGX included, once the
  homelab creates that login; the homelab still runs the swaps, on the operator's per-run go in its
  session.)

## The steps

| # | Step | What it settles | Status (2026-12-01) |
| --- | --- | --- | --- |
| 1 | Evaluate M2e (10 Hz with lateral) | the 2x2 of rate and lateral: training at 10 Hz is what costs | done (section 12) |
| 2 | The training-scene test (code name `bar`): policies in their training scenes, against zero + guards | step 2's table; the stand control; the GPU's noise | done (section 13) |
| 2b | **Longer training episodes**: M2g = M2e trained on 60 s episodes | whether the arrivals after 20 s are why training rarely arrives | done (section 14): H1 not shown, M2g 376 against M2e 418 (net -42, in M2e's favour); M2g still rising at 399, more iterations not taken (the operator, 2026-12-01) |
| 2b+ | **The drift trace**, beside 2b's M2g evaluation: a stand arm records each environment's random draws (`draws`) | open item 2 | done, descriptive (section 14): an association with the base's centre-of-mass draw; the causal test not built |
| G1 | **Build the smoke gate** (below) | catches a broken task before a 2.5 h run | before the next training (2d's change, if it is a training change) |
| G2a | **The desk calibration check** (below): the scene test's ranking of rules, M2a, M2e and M2f against the lab's, from results we have | whether the scene test's ordering resembles the lab's before we lean on it again (open item 3, risk 1) | done 2026-12-01, before 2c's pre-registration: **the scene test and the lab disagree on M2e against M2f** (open item 3) |
| 2c | **The floored request**: the request held at the walker's 0.2 m/s near the goal, on M2e (the line 2b leaves best) | the stalls 0.2 to 0.5 m from the goal | **set aside** (the operator, 2026-12-01: M2a and 2d): its target, the stalls 0.2 to 0.5 m out, is 15 scenes on M2a, at the noise floor |
| 2d | **Commands under the walker's floor**: diagnose (does the request fall under it, or does the residual pull it under?), then one change (an action floor in the residual, or the reward's balance) | open item 1, the dominant failure | **next, on M2a, in two parts** (the operator, 2026-12-01): first the floor at deployment only (a lab round, no training, with S5a in one round: robotics-evals section 15), then the training change (the reward, or the floor inside training's action, chosen in its own pre-registration) if the floor at deployment shows the stalls cost goals; the rules navigator never commands under the floor, so this is the learned controller's problem only. **Section 15 held 2026-12-01** (the advisor: not ready; the floor latches and needs rebuilding at the walker only); the focus moved to "no room to turn" (below, after S2) |
| 3 | Measure the `tof` site's pitch while walking, in both simulators | whether the sensor tilt has any content | open, about an hour, any time |
| 4 | A 50 Hz inner loop with lateral in the navigator | only if step 2 showed a large deployment gap | **not needed**: step 2 found none (C2a, C2b, C4 nulls) |
| 5 | **The adoption gate**, for the best line only: `avoidance_v2` and `avoidance_v1`, three repeats, with the **calibration check** (below) | adoption; open item 3 | after 2d |
| 6 | NVIDIA's own Isaac Lab code on the DGX (a new dependency, the operator's go) | whether our port matches their code | last |

## The parallel track: sideways, the navigator's gap (the operator, 2026-12-01)

**The gap.** Training's walker takes three commands: forward, sideways, turn. The duck's navigator
sends two. `Twist` (`robots/duck/src/duck_lab/nav/follow.py:19`) has only `vx` and `vyaw`;
`duck_walk.py:45` sends `robot.move` with `"vy": 0.0`; the learned plugin computes the policy's
sideways command, limited to 0.12 m/s, and drops it (`learned.py`, `Twist(cmd[0], cmd[2])`). So no
navigator, rules or learned, has ever moved the duck sideways. Pollen's walker was trained to
(`microduck_rl` `microduck_velocity_env_cfg.py:649`: `lin_vel_y` from -0.3 to 0.3 m/s; whether our
`velstand.onnx` comes from that configuration is not checked). The lab's 2x2 says training with
sideways makes a better policy even when deployment drops it (M2a 21 of 40 on v2, M2f 14); whether
using it at run time helps is untested. The track runs beside the learning arc and needs no DGX.

| # | Step | What it settles | Cost |
| --- | --- | --- | --- |
| S1 | **Done 2026-12-01 (below).** **Probe: does the walker sidestep in duck-sim?** `robot.move` with `vy` at 0.05 to 0.3 m/s, both ways, a few seconds each; odometry against the simulator's truth (as `sim/probes/backward.py` and `odom_vs_truth.py` do), under `sim-lock` | whether the runtime honours `vy` and how well the walker tracks it; the usable range | under an hour |
| S2 | **Done 2026-12-01 (below).** **What the duck sees sideways**: the ToF's field of view, the map and the guards against a sideways step | whether a sidestep moves into space nothing checks (a safety question for S4) | desk, an hour |
| S3 | **Close the gap in the plumbing**: `Twist` gains `vy` (default 0), `duck_walk` sends it, the learned plugin passes its sideways command; nothing moves sideways until a profile turns it on; tests | the command reaches the walker | small code change, robotics-lab |
| S4 | **An RFC: how the rules navigator uses sideways** (for example slipping past an obstacle's edge instead of pivoting), with S1's range and S2's answer | the design, before any rules change | an RFC, the advisor, the operator |
| S5a | **Lab round: M2a with its sideways passed through** against `m2a_b` (v2, v1), pre-registered | whether the learned policy's own sideways helps at run time; needs S1 and S3 only | about 3 h of simulator |
| S5b | **Lab round: the rules with sideways** against `rules_v1` (v2, v1), pre-registered | whether the rules navigator gains from it; after S4 | about 3 h of simulator |
| S6 | **The real duck sidesteps**: a short walk test on the real robot | whether the real walker tracks `vy` as the simulator's does | the operator's call (safety) |

Order: S1 and S2 first (S1 can show the runtime ignores `vy`, which would change S3); then S3; S5a
before S4 because it needs no design. S5a's arm is a deployment change, not training, so it does not
touch the learning arc's one-change rule; if it helps, every learned line is read again with it.

The track's reads (S1, S2, "No room to turn, read" and what followed) are in
[the findings log](LEARNING-ARC-FINDINGS.md#the-sideways-track-the-reads).

## The gates

### In force

| Gate | Where | What it checks |
| --- | --- | --- |
| Pre-registration | robotics-evals, before any counted run | the design is fixed before the data |
| Review chain | after every step | this session, the advisor, the operator |
| DGX preflight | `.claude/skills/training-run/scripts/preflight.py` | clean and pushed commit, the cu129 lock, the task, the walker's hash, the save interval, the runtime, the window |
| Training accepted | `checkpoint_report.py`, the replay | exit 0; the ONNX `(1, 1343) -> (1, 3)` with the normaliser; curves, replay and ONNX agree |
| Harness read | section 13 and 14's checks | the stand floor (reached 0, stand-still at least 95 %), one scene hash, `dirty: false`, the checkpoints' hashes |
| Lab run sound | `sim-run` skill | the simulator lock, real-time factor at least 0.95, truth paired, no sudo prompt |
| Adoption | step 5 | v2 and v1, three repeats, collision limit 0, Holm |
| Records | robotics-evals `make validate` | V1 to V30 |
| Code and docs | tests, `make docs-validate`, CI | a failing test before a fix; the docs build |
| Promotion | Mission Control (PRD-005 FR6) | only the operator's token; an agent proposes, never promotes |
| Simulator first | ADR-0027, ADR-0028 decision 6 | a real profile naming a learned controller is refused until the safety review |

### To build (each with its step)

| Gate | Built at | What it checks |
| --- | --- | --- |
| **G1 Smoke gate** | before 2c's training | a few minutes on the DGX (a short training run, then a replay of its checkpoint) before a 2.5 h run; the thresholds from the measured noise (section 13: a count moves about 12 at 2048 environments, the stand floor about 2 %) |
| **G2a Desk calibration** | before 2c's readings | the scene test's ranking of the four arms with lab results (rules, M2a, M2e, M2f) against the lab's, per lab dataset, from existing results (no DGX); four arms can warn, not certify: a disagreement lowers what 2c's bar reading may claim and can bring step 5 forward |
| **G2 Calibration** | step 5 | the harness ranks arms whose lab results exist (rules, M2a, M2e, M2f) as the lab ranked them; until then the harness screens only |
| **G3 Mid-training check** | from 2c's training | the curves at about 100 iterations; stop when the policy collapses into standing (M2a's late checkpoints did), with the operator's word |
| **G4 Replication, sealed** | from 2c | a second evaluation seed before a harness finding drives a training decision (offered for 2b, not taken); its dataset is created sealed in evh (seed 1) and nobody reads it while lines are compared; opened once to confirm the line chosen for step 5 (one DGX plan, 15 to 40 min) |
| **G5 Rules regression** | step 5 | the rules navigator's own v2 and v1 results unchanged on the same build before an adoption (the R5b deployment fix moved the navigator side) |
| **G6 Real-robot gate** | before any real run of a learned controller | what it must pass on the real duck, and who says go; written with the safety review (ADR-0028 decision 6), not before |

The G1 design draft is in [the findings log](LEARNING-ARC-FINDINGS.md) ("G1, the smoke gate").

## Ideas for later (not planned)

- **A small language or vision-language-action model instead of the trained MLP** (the operator,
  2026-12-01). Such models exist (from memory, not checked today: RT-2, OpenVLA, Octo, pi0,
  Hugging Face's SmolVLA at about half a billion parameters, NVIDIA's GR00T); they learn from
  demonstrations and cameras and run at a few Hz, where our controller is an MLP of 1343 inputs and
  3 outputs at 10 Hz on an 8x8 depth sensor. The nearer fit is a language model as the planner
  above the local controller (where to go, how to recover), not as the controller itself. To be
  weighed when the learning arc ends. Written up in [IDEAS.md](IDEAS.md), "Training a language or
  vision-language-action model for the duck".
- **An AI as the navigator's decision layer, through MCP, for MVP v2** (the operator, 2026-12-01:
  "an idea for later, a big detour"). An MCP server over the navigator API (`labrunner/navapi.py`, RFC-0021/0022,
  what Mission Control drives) so any AI chooses the next step every few seconds (back out, another
  approach, try the tight turn) while the code keeps the 10 Hz loop. Uses: a third lab arm beside
  the rules and the learned controller; a driver that validates scenes without the operator's
  hands. Open before any design: whether the API exposes skills (turn, creep, back up) or only whole
  goals; the truth is withheld from the navigator by design (`navapi.py`), so an oracle with the
  true pose would be a probe, never a lab result; the cost per run; the MCP SDK is a new dependency
  (the operator's go). An oracle driver (truth geometry and pose, the widest path, the same walker)
  is the deterministic form of the same check.

## Not covered

The order after 2d depends on the readings; the costs are estimates (a training run about 2.5 h on
the DGX, a harness plan 15 to 40 min, a lab round about 3 h). G1 to G6 are named, not designed;
each gets its design when its step comes. The real-robot gate (G6) has no date.

## The 1.0 m memory's verification, and the stalls read (2026-12-29)

**The verification failed once, then passed.** The first `make test-core-path ROBOT=duck
ENV=pollen VERIFY=1` at 1.0 m failed the no-go case: stalled after 0.155 m, where the test wants
0.25 m (16 earlier passes walked 0.66 to 1.96 m). Its recording was deleted by the test, so its
cause is not proven. By a rule written first, the case ran 6 times at 0.6 m and 6 times at 1.0 m:
12 of 12 passed, none short. The full verification was then run once more and passed.

**What those 12 recordings show.** The two ways round are about equally long. While it turns, the
duck sees new obstacles, plans again and may change sides before its first step: in 4 of 6 runs at
1.0 m and 1 of 6 at 0.6 m (too few to tell apart). The 15 s rule compares with the first, shorter
route, so 11 of 12 ended `stalled` while the real way was 3 to 4 m long.

**The 30 unwanted runs of the turning fix's comparison (78 runs):**

| What ended it | Runs | Cause |
| --- | --- | --- |
| stalled while walking | 11 | the way closed, a longer route, the 15 s rule still on the old one |
| stalled standing | 3 | the same reflex stop 3 to 4 times: see below |
| contact | 10 | chair legs 7, the low box 3 (one of the 10 also stalled) |
| refused, "no room to turn" | 6 | tight spots: 0.15 to 0.21 m of true room, believed 0.14 to 0.17 |

**The standing stalls.** The obstacle is in the memory and the route clears it, bending about 14
degrees away. The turn after a reflex stop ends within `pivot_done_deg` (15), so it ended at once
and the duck walked on into the same stop. A failing test and a fix are on the branch
`face-the-route`, not on main: it needs its own before and after.

## The final round of the gate of 2026-12-29: not passed (judged 2026-12-30)

One version, main at 6d960c1d; 153 runs with a result, 16 repeated (23 allowed). The judge's output,
as the rule was written before the first run:

| Line | Asked | Came out | |
| --- | --- | --- | --- |
| known scenes arrive | 68 of 75 | 73 of 75 | passed |
| no known scene fails every time | none | none | passed |
| no fall | 0 of 147 | 2 | **failed** |
| a light touch | at most 7 of 147 | 0 | passed |
| hidden scenes arrive | 58 of 72 | 66 of 72 | passed |

ch25-s2 and ch26-s3, reported and not counted, arrived in 2 of 3 each.

**The two falls** (ch26-s4 rep 1, ch31-s503 rep 1). In both the duck's own control program
(`robotd`) had stopped: its health said "control loop stalled for 5677 ms" within 0.7 s of the first
fall, and "stalled for 2658 ms" as the second run began, with the trunk already at 0.059 m. The
simulator itself did not pause, so the pause rule does not void them, and they count. Three more
runs with a fall (ch30-s507, s508, ch31-s504) were void by that rule and were repeated without
one. Why the control program stops is told below. The score stands and is not re-read; whether
such a stop voids a run in a later round is the operator's to decide, before that round.

**The control program's stops: a cause suspected since 2026-12-28 and left unfixed.** Our own
programs were taken off the disk's path that day; `robotd`, Pollen's, was not, and was noted as
open. It writes its text log from the loop that balances the duck, with nothing in between
(`tracing_subscriber` straight to stderr, which goes to a file), so a write the disk holds up
holds up the loop. The memory trial of 2026-12-29 ended without an answer (34 runs a side, no stop
on either), the folder was left on the disk "unless pauses return", and this round was run that
way. They returned: all seven stops over 1 s came between 20:44 and 22:58, while programs waited
for the disk 5 to 46 % of the time; none later, when it was mostly quiet. The recordings
of the control thread from 2026-12-28 (`ring-ab`) show what it waited in: disk writes, up to 8.2 s,
with no page read in any wait of 0.2 s or more.

**Shown on purpose, 2026-12-30** (`loghold/`). The duck stood in the simulator with a pipe in the
place of `robotd`'s log. While the pipe was read, its control loop ran in all 120 samples of 0.1 s;
with the pipe full and unread it stood still in 43 of 50 and then 80 of 80, waiting in the write;
read again, it ran in all 60. The line it stops at is an ordinary one, written whenever the walking
commands pause.

**The change** (branch `logs-in-memory`): the host service keeps the text logs of every program it
starts, for every robot and simulator, in memory (`libs/simhost/README.md`, "The disk stays out of a
run"). Each run's own files still go to the disk, written behind the program. A round of the 17
known scenes with the log in memory is under way (`duck-next/SMALL-RULE.md`).

**Not covered:** the eight other failed runs (four stalls, three "no room to turn", one time-out),
not read one by one here; a real duck; a real floor.

## The second final round of the gate of 2026-12-29: passed (2026-12-30)

**Milestone A is done.** One version, main at eda95c05, the same gate and the same judge as the round
before; 153 runs with a result, none repeated.

| Line | Asked | Came out | |
| --- | --- | --- | --- |
| known scenes arrive | 68 of 75 | 73 of 75 | passed |
| no known scene fails every time | none | none | passed |
| no fall | 0 of 147 | 0 | passed |
| a light touch | at most 7 of 147 | 0 | passed |
| hidden scenes arrive | 58 of 72 | 70 of 72 | passed |

Reported, not counted: ch25-s2 arrived in 2 of 3, ch26-s3 in 1 of 3.

**The hidden scenes were not new this time.** They had run once before, in the round judged earlier
the same day (66 of 72). No fix was tuned on them between the two rounds: the changes were the logs
in memory and the recorder's hand-over. The next gate that needs unseen scenes needs a new set.

**The round itself was sound.** The longest pause in the true positions was 0.07 s, the simulator
kept real time in every run, and the freeze watcher saw no stop of the control program over its
limit. The round before had seven stops over 1 s. The logs were in memory this time; how busy the
disk was during this round was not compared with that evening, so the round alone does not prove
the cause. The test with the held log does (above).

**The seven runs that did not arrive.** None fell or touched anything; the duck gave up by its own
rules. Read with `run-analysis` and from the runs' own events:

| Run | Ended | What the run shows |
| --- | --- | --- |
| ch26-s2 rep 1 | no room to turn | 0.13 m from a chair leg at the closest; its position was moved by the map 4 times |
| ch26-s2 rep 3 | 15 s without getting closer | position moved 6 times in 41 s |
| ch30-s501 rep 2 | 15 s without getting closer | position moved 4 times in 68 s |
| ch29-s505 rep 3 | no room to turn, 16 s in | **an obstacle that is not there:** the map had one 0.15 m ahead, the depth sensor saw floor there, the true nearest thing was 0.68 m away; the duck had hardly moved |
| ch25-s2 rep 2 | no room to turn | position moved twice |
| ch26-s3 rep 1 | 15 s without getting closer | position moved 17 times in 86 s |
| ch26-s3 rep 3 | walking without moving | position moved 4 times in 43 s |

**Not covered:** whether the moved positions cause the failures (runs that arrive were not counted for
comparison); where ch29-s505's false obstacle came from; a real duck; a real floor.

## Milestone B, started again (draft 2, 2026-12-31, after the advisor's review; for the operator)

The operator said to prepare B on 2026-12-31. No training runs before a go for that run. The advisor
(Fable) reviewed draft 1 the same night; what it changed is said below.

**What changed since B was written (2026-12-01).** Then the rules arrived in 23 of 40 runs of
`avoidance_v2` and the best learned model, M2a (`model_200`, sha256 `d56ca913...`), in 21. Since then
the navigator around both was repaired, and only the rules were driven on it. In the two final
rounds the rules' failures were the navigator's own refusals and stalls ("no room to turn", "15 s
without getting closer"), and in those states the learned model is mostly not asked: a turn on the
spot and a stand pass it by (`learned.py`).

**So a learned driver of this kind can probably not win by arriving more often** (the advisor, and
this session agrees from the same records). What it could be better at: the time to the goal, fewer
stops and new plans, more distance to things, and a worse sensor.

| Step | What | What it decides | Needs |
| --- | --- | --- | --- |
| B0 | **Drive M2a as it is, against the rules, on today's navigator** (below) | whether M2a still drives, how near the rules it is, and at what it is better, if anything | the simulator, about 4 hours; no training |
| B1 | **Read every failure of B0** with the `run-analysis` skill, and whether the model was driving just before it | the one thing to train, or that no local controller reaches these failures | reading |
| B2 | **One change to the training**, its reason and pass line written before | what the training is for | the operator's yes to the change |
| B3 | **The checks before it:** the CPU tests with the step's task, then a watched first few minutes (the advisor's review of G1) | that hours are not lost to a broken setup | this computer |
| B4 | **One training run** | the new model | the operator's go for that run, and the machine's owner |
| B5 | **The new model against the rules and M2a**, B0's rooms again | B done, or back to B1 | the simulator |

**B0's rooms and counts.** Sides interleaved, same rooms, same sensor noise, one version of the code:

- v2's 17 rooms at or above the floor (ch25-s2, ch26 and ch27 seeds 1 to 8), three times a side.
- v1's 30, once a side: what works must still work.
- The 23 rooms under the floor (challenges 24 and 28, and the rest of 25), once a side: **reported,
  never counted** (ADR-0030 decisions 4 and 6). Draft 1 had put B0 mainly there; that was wrong.
- Not the hidden rooms (29 to 31, seeds 501 to 508): they are the navigator's (RFC-0059 section 4.1).

**B0's result (2026-12-31, 208 drives, none unsound; the rule was written before any drive).** Both
sides on one version of the code (31abec1e); the old model is M2a `model_200` with the navigator's
own turns on the spot (`pivot` on), `lateral` and `floor` off.

| Rooms | | Rules | Old model |
| --- | --- | --- | --- |
| The 17 that count, three times | arrived | 47 of 51 | 45 of 51 |
| | failed by a touch or a fall | 2 | 1 |
| | stops for an obstacle, new plans | 13, 313 | 7, 368 |
| v1's 30, once | arrived | 30 of 30 | 28 of 30 |
| The 23 under the floor, once (reported only) | arrived | 10 of 23 | 9 of 23 |

- **"Near the rules"** by the rule (at most 3 fewer of 51).
- **Not faster.** Where both arrived the model took 1.0 s longer (median of 43 pairs; faster in 4
  rooms, slower in 12, p 0.077), and 2.1 s longer in v1's rooms (28 pairs, 8 faster, 20 slower,
  p 0.036; v1's time was not a named test).
- **Its 6 failures in the rooms that count:** four "15 s without getting closer", one "no room to
  turn", one touch. The rules' 4: two of the first, two touches.
- **Its 2 failures in v1's rooms (ch1-s4, ch4-s5)** are step 2d's: after a look it asked for about
  0.1 m/s from standing, and the duck marched on the spot until the stuck rule ended the drive. Over
  the 81 drives 10 % of its walking ticks ask for less than 0.2 m/s, the rules' none. It caused
  2 of 8 failures: a candidate for B2, still not the plan.

**B1, the failures read (2026-12-31).** Of the model's 8 failures, one kind is the model's own:

- **The four "15 s without getting closer" are not the driver's.** The duck walked 2.6 to 3.4 m in
  its last 25 s and ended 0.2 to 1.3 m from where it began them: the route changed under it. Two
  drives of the rules ended the same way (2.3 and 3.1 m walked). That is the navigator's; `detour`
  was compared for it and is not kept (below).
- **The two that marched on the spot are the driver's.** The navigator asked for 0.30 m/s from
  standing, the model made it 0.05 to 0.11, and the duck does not walk under 0.2. Such stretches
  of 0.5 s or longer add up to 122 s, in 61 of all 104 drives of the model, and to none in the
  rules' drives. Most dips under 0.2 are a single tick and do no harm.
- The touch and the "no room to turn" are one drive each: too few to train for.

**The lift of slow speeds, driven (2026-12-31, 188 drives, none unsound; the rule was written before
any drive): kept for learned drivers.** The old model M2a with its option `floor` off and on: a
forward speed it asks for between 0 and 0.2 m/s goes to the legs as 0.2. The 17 rooms and v1's 30,
twice a side.

| | Off | On |
| --- | --- | --- |
| Seconds spent asking for a speed the duck cannot walk | 72, in 50 of 94 drives | 0 |
| Arrived, all 94 | 92 | 93 |
| Arrived in the 17 rooms, 34 | 32 | 33 |
| Arrived in v1's rooms, 60 | 60 | 60 |
| Touches or falls | 0 | 0 |
| Stops for an obstacle | 5 | 8 |

- **A gain in arrivals is not shown.** No drive marched on the spot to its end on either side, the
  two rooms the fault was found in included: it is rarer than B0's 2 in 30 made it look.
- **The three that did not arrive are not the driver's:** two "no room to turn" (ch26-s3, ch25-s2)
  and one "15 s without getting closer" on a changed route (ch26-s3), as in B0.
- The time to the goal: 0.5 s longer in the middle of 91 pairs, not a test.
- **What follows for the training:** the same lift inside it, so that the model learns with the
  speeds the legs really get. Not to be expected from it: more arrivals. In the known rooms no kind
  of failure is left that is the driver's own.

**The next training, prepared (2026-12-31; nothing has been trained, the operator's go is asked).**

- **What:** M2h, task `Mjlab-Nav-Lift-MicroDuck` (microduck-nav, branch `lift-slow-speeds`,
  `385149a`): M2a's task with the lift inside, one change, found by a comparison of the two whole
  configurations (`docs/M2H.md` there). 69 of that project's tests pass; the recipe's smoke gate
  passes on this computer's processor. Its scenes are the training's own random ones, not a pool of
  ours, so no room of the final test can be in it.
- **How long:** M2a's 1,500 rounds took 1 h 59 min on the DGX (2026-11-26), and its best model came
  at round 200; its last one never moved. So 400 rounds, a model kept every 50: about 32 min by the
  same speed. Two runs that differ only in the seed (42, 1), since one training can be lucky: about
  65 min, and about 7 min to switch the machine over and back.
- **How the model is picked, written before the training:** from each run the saved models at the
  start and the end of its calmest 100 rounds (the fewest collisions in training; a tie goes to the
  later) and its last one. Each drives the 33 practice rooms of `avoidance_val` once with `floor` on.
  The most arrivals wins; then the fewest touches and falls; then the later model. M2a with `floor`
  on drives the same rooms beside them.
- **Then:** the 17 rooms and v1's 30 again (B5), and only then the 34 new rooms, once.
- **What is not promised:** more arrivals than M2a.

**So the candidate for B2 is the slow speed, and it is tested without training first.** The option
`floor` lifts a forward speed between 0 and 0.2 to 0.2 on its way to the legs. November's review
held it back because it latched: the model went on from the lifted speed and could never slow to a
stop. That is reproduced by a test and mended (87f94189). The old model with and without it, 188
drives, is queued behind the `detour` comparison; the rule was written before any drive. If it
does its work and harms nothing, the next training has the same lift inside it, as its one change.

**`detour` in the rooms where that ending is common, 2026-12-31: not kept, and closed.** 76 drives a
side, all 152 sound, the rule written before any drive
(`~/.cache/robotics-lab-rounds/detour-hard/RULE.md`). Two of its conditions fail:

| | arrived | 15 s without getting closer | no room to turn | held by the safety stop |
| --- | --- | --- | --- | --- |
| off | 64 of 76 | 6 | 6 (one after a touch) | 0 |
| `detour` | 59 of 76 | 4 (at most 3 asked) | 12 | 1 |

It is the second comparison with this outcome: on 2026-12-28 "no room to turn" went from 2 to 8. The
duck that is given more time mostly ends it beside a box or a chair, with no room to turn, so the
longer patience does not lead to the goal. Whether it causes the extra refusals is not shown. The
table of 2026-12-28 already said so and was not weighed when this one was queued. It is not run
again. The camera robot keeps `detour`: it may back out, and the duck cannot walk backwards.

"No room to turn" is then the duck's most common ending in these rooms, 18 of the 29 drives that
failed. What is known of it, and what is not: a sidestep of 5 cm would have made room in 20 of 21
such places in November, by the truth; the walker does sidestep from standing at 0.3 m/s; nothing
in the navigator uses it. Before it is built, the saved drives must say what comes after the step
([the findings](LEARNING-ARC-FINDINGS.md), "and then what"). It is not part of B.

**Where the time goes (read after B0, no test).** The rules' 47 arrivals in the rooms that count took
50.9 s on average: 10.3 s before the first plan, 12.2 s stopped to look at floor not seen yet (3.7
looks a drive), about 26 s walking. The local driver, learned or rules, decides only the walking. All
172 looks found plain floor; that does not make them useless, since these rooms were not checked for
drops here and a look is what keeps the duck off one. So:

- "time to the goal" is a weak place for a learned driver to win: about half of it is not its own. If
  it is the measure before C, count the walking seconds.
- The larger gain in time is the navigator's: looking while walking, or a look started earlier. That
  is a change of the rules, with its own comparison, and needs rooms with drops in it.

**B runs through the Workshop's training project (the operator asked, 2026-12-31; RFC-0059).** One
project holds B: why, the goal, the room sets, every training with its one change, its job, its
scores and how it ended. B3's description, B4's job and B5's scores go there, not into this file.
Tried the same day in a scratch Workshop, nothing trained: the project took B0's 208 drives as its
first scores (the 162 that count, room by room), M2a as attempt 1 by its sha256, and "Launch"
checked an example job of the duck's recipe and named the one setting that differs from its
parent's. What is missing:

- **Which machine trains.** The installation names none. A `local` one has no graphics card; the
  shared GPU machine is `manual`: the page records the request, and its owner starts it. That machine
  has not yet run a training under ADR-0045's rule.
- **The recipe for contained training** is on microduck-nav's branch `contained-recipe`, not its main.
- **The whole way is untried for the duck inside a project,** from Launch to the import. The duck's
  one contained training (5 rounds on the CPU, 2026-12-27) was started by hand.
- **"About as good as the rules"** is not a verdict the lab's rule gives ("not shown" is never
  "equal", section 4.2). B's own rule stays as a sentence in the goal, read from the counts.

Both projects are in the operator's Workshop since 2026-12-31, on the operator's yes: "The duck
drives with a trained driver" (B, with B0's drives as its first scores) and "The duck past obstacles"
(November's seven trainings, 20 of 20 score rows equal to their records).

**What the training projects lack, found by using them (the operator asked for this list; it grows
with every training).** Computer vision's session owns the pages.

| # | Missing | Why it matters | State |
| --- | --- | --- | --- |
| 1 | Why a drive failed, counted by kind ("15 s without getting closer", "marched on the spot") | it is what the next change is chosen from; today it is in this file only | built, 2026-12-31: `runfile.ending` and the page's "Why it did not get there" |
| 2 | From a room on the page to its drives in the Observatory | a red room says that, not why | built, 2026-12-31: each room draws its drives' paths and opens each in the Observatory. 142 of B0's 162 are there; the other 20 are of ch14 and ch15, whose rooms exist there with other contents |
| 3 | A second measure beside goals reached (time, walking time) | by goals reached there is hardly anything left to win (B0) | open |
| 4 | A command that enters a comparison's results in a project | B0's were entered by a script of its own, which can go wrong unseen | built: `outpost-runner project scores` |
| 5 | "About as good as" as a verdict | B's goal is that; the page can say better, worse or not shown | open |
| 6 | Two trainings' settings side by side after the fact | the check before a start shows the one change; afterwards the page has words only | to check |

**The training pages are judged with every training (the operator, 2026-12-31).** "I need to make sure
that those platform capabilities work well with our own examples." So after each step of B (before
the launch, at the launch, after the scores, at the conclusion) the decision is first read from the
page alone, then from the records, and every difference goes on the list above. Four questions: is
the result shown right; does the page say how it is judged; does it say what to do next; would a
person who was not there decide the same.

**First reading, 2026-12-31, with B0's drives on the operator's own page.** The counts, the reasons
and the paths are right against the records. What it does not do yet:

| # | Seen | Why it matters |
| --- | --- | --- |
| 7 | No answer at the top: it says 47 and 45 of 51, not whether 45 is good enough by the goal's own rule, which is written lower on the same page | the first question is left to the reader |
| 8 | The easy rooms have the role "must keep working", and M2a lost two of 30 there. That is seen only after choosing that set by hand | a broken limit is hidden behind a good main count |
| 9 | "Used today did better" is said of a room for one drive's difference: 2 against 1 and 3 against 2 of three, 1 against 0 of one | chance reads as a finding; the decision rule itself would say "not shown". Built 2026-12-31: from two drives apart; one apart "may be luck" |
| 10 | In a comparison a room where both arrive once in three is green with a tick, "the same" | the hardest room looks solved. Built 2026-12-31: a tick only where both always got there |
| 11 | Nothing says what to try next, though the reasons are counted beside it | that is what they are counted for: which are the driver's own, and which the rules have too |
| 12 | Sets are called `duck-b-main` and `duck-avoidance-hold` | a person needs "harder rooms" and "easy rooms". Built 2026-12-31: `project scores --set-title`; the names are to be sent |
| 13 | B's main set has the role that "proves nothing", while B is concluded on it | ours to put right before the goal is locked: B needs a set that decides, and the page a verdict of the kind "not worse by more than N" (5 above). Built 2026-12-31 (RFC-0059 4.2a); B's goal and its set were entered and the goal locked on 2026-12-31, before any training |
| 14 | The verdict read today's first count of the easy rooms, whatever version it was driven on, so easy rooms driven again beside the final test gave "not played alike" | the final test would have had no verdict. Built 2026-12-31: each side's first count on the final test's own version |
| 15 | The 34 new rooms cannot be looked at before somebody has driven in them, and the table of test sets shows no plain names | a person who locks a goal wants to see what it is judged on |

**B is done when** a newly trained model, in 34 new rooms, arrives at most 6 times fewer than the
rules in 102 drives, touches or falls no more often than they do, keeps v1's rooms, is no worse than
M2a, and it is known at what it is better than the rules, if anything. Beating the rules is C. (The
operator, 2026-12-31, before any training: it was 3 of 51 on the 17 rooms November's trainings were
ranked on, and let a clearly worse driver through one time in four; RFC-0059 4.2a.)

The 34 rooms are `datasets/duck-avoidance-decide.json`, drawn by a rule before any training: the
first seeds from 601 that are wide enough for the duck, in the mix of the 17. Nothing has driven in
them. The two of "many boxes" are close to the duck's limit (0.207 and 0.220 m of clearance against
0.205), so both drivers may fail there; that is the rule's draw and is not changed.

**For the operator, before C (not needed for B):** ADR-0028 decision 5 says a learned driver is adopted
when it "beats the rules on the harder set". By arrivals there is hardly anything left to beat inside
the rooms that count. The advisor's proposal, which this session supports: it arrives about as often
as the rules, with no more touches or falls, and is clearly better at one thing named before the
test, the time to the goal first.

**Kept from the old plan:** a residual on the follower's command is still what is trained; it is built
and tested, and M2a was close to the rules. **Not taken over as it was:** step 2d (a floor under the
learned forward speed) explained 1 of M2a's 19 failures. It is one candidate for B2, not the plan.
The scene test ranks models differently from the lab: it may stop a model, never choose one.

**Not checked:** the training code and its machine today; whether time to the goal differs at all
between the two (B0 shows it).

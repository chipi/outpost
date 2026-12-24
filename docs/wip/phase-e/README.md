# Phase E step 2: the LEGO prior map's cell, 0.05 m against 0.025 m

**Status:** measured 2026-12-23/24, decided not to change: `localisation.grid_res_m` stays 0.05 m in
the NXT's and the EV3's profiles. The advisor's review agreed. What would fix challenge 24 is a rule
(RFC-0040), not a value, and is the operator's decision (section 4).

## 1. What ran

Two clean worktrees of main at 63cb3d71: the base arm unchanged, the cell arm with one commit
(d15846e8, `grid_res_m` 0.025 in the two LEGO profiles, nothing else). Each arm had its own host
service and scratch installation. For each robot and challenge the base batch ran, then the cell
batch: `outpost-runner challenge N --robot R --runs 10 --seed 1`, seeds 1 to 10. Each batch
started at a 1-minute load under 8 (the X3 is shared; the first try, at load 23 to 29, was thrown
away). The scenes, the jitter and the gaps are identical on both arms.

## 2. The result

| Robot, challenge | 0.05 m | 0.025 m | Pairs gained : lost |
| --- | --- | --- | --- |
| NXT 24 | 0 of 10 | 0 of 10 | 0 : 0 |
| NXT 25 | 4 of 10 | 3 of 10 | 2 : 3 |
| NXT 28 | 4 of 10 | 5 of 10 | 3 : 2 |
| EV3 24 | 0 of 10 | 0 of 10 | 0 : 0 |
| EV3 25 | 3 of 10 | 4 of 10 | 2 : 1 |
| EV3 28 | 5 of 10 | 3 of 10 | 0 : 2 |
| All | 16 of 60 | 15 of 60 | 7 : 8, exact paired test p = 1.0 |

- **No net effect.** With 15 pairs that flip, only a 12 : 3 split would be a result.
- **Failure kinds moved:** stalls 1 on the base arm, 9 on the cell arm (detours after
  `replan_new_obstacle`, with fresh state in most); contacts 3 against 0 (p = 0.25, not a result).
- **Two deterministic losses:** EV3 28 seeds 7 and 8 (doorways of 0.453 and 0.435 m) are refused at
  the start on the 0.025 m grid and planned through on the 0.05 m one.
- **Not sound in part:** challenge 25 ran with the navigator deciding on state older than 1 s in 9
  base runs and 3 cell runs (the LEGO profiles set no lag limit, so none was set aside). Challenges
  24 and 28 are clean (lag at most 0.53 s). The base arm always ran first.

## 3. What decides it: the wall rule, not the cell

The planner alone, on each run's own scene with the runner's conversion (`scenemap.to_grid`,
`CostGrid.from_map_grid`, `plan`), reproduces all 59 start refusals of both arms
([`replan.py`](replan.py), no simulator, about 3 minutes; its rings are copied from the two profiles,
so it is an analysis, not a check). At other cells the seeds with a way, of 10:

| | 0.05 | 0.04 | 0.03 | 0.025 | 0.02 | 0.0125 |
| --- | --- | --- | --- | --- | --- | --- |
| EV3 28 | 6 | 0 | 7 | 4 | 9 | 10 |
| NXT 24 | 0 | 6 | 0 | 0 | 3 | 8 |
| EV3 24 | 0 | 0 | 0 | 0 | 5 | 0 |
| NXT 28 | 5 | 8 | 8 | 8 | 10 | 10 |

Not monotone: where a door's jambs fall against the cell edges decides it, seed by seed. The
scene's grid marks every cell a wall touches (`scenemap._mark`) and the lethal ring is measured from
the marked cell's edge (`grid._grow`), so a door reads up to two cells narrower than it is. A cell
value chosen from these runs would fit the seeds' jamb positions, not the robots.

Phase E step 1 ("challenge 24's impossible seeds") was dropped for the same reason: with today's
profiles every challenge 24 doorway clears two lethal rings (by 0.5 to 4.7 cm on the NXT, 0.1 to
2.9 cm on the EV3); it is the map, not the scene, that closes it.

## 4. For the operator: the rule

Options, each an RFC-0040 amendment and a navigator behaviour change (rule 5: compared before and
after):

1. **The prior map's walls reach the planner as exact points** (recommended).
   `CostGrid.from_map_grid(explained_by=...)` already drops a whole-cell wall that a point
   describes, and `with_points` measures the ring to the point: the door keeps its true width at
   any cell.
2. **A centre rule:** a cell is a wall when its centre is inside one, not when the wall touches it.
   Simpler; still off by up to half a cell each side.
3. **Keep the rule,** and accept challenge 24 as the LEGO robots' stated failure
   (`dataset.LEGO_FAILS["24"]` says so today).

If option 1 or 2 is taken, the next measurement is `replan.py` over 30 seeds first (no simulator),
then one batch per arm with the arms alternated per seed, the load sampled per run, 20 seeds or
more, and a lag limit in the profile or a stated set-aside at 1 s.

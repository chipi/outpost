# Before MVP 2: what is left to close, in the operator's order

**Status:** Plan, 2026-12-19, written against `origin/main` at `a2ef9ee0`. Every "Built" and "Left"
line was checked against the code and the documents as they are today, not as the older plans say;
what could not be checked is in "Not covered". This document builds nothing.

**The operator's decision (2026-12-19):** "We don't want to go into MVP 2 yet. Close everything
first: MVP 1, A to F, the learning arc (A to F was a detour that paused it), then LEGO v1 to
consolidate all the LEGO robots and make everything fully compatible. Finish everything before
MVP 2." The order is **A to F, then the learning arc, then LEGO v1**; MVP 1's leftovers fit where
their dependencies allow (section 5). [MACRO-PLAN](MACRO-PLAN.md) holds phases A to F and points
here for what comes after phase F.

**Update, 2026-12-19:** the operator answered a decision survey. The rows it decided say "decided
2026-12-19" and what it decided; sections 1, 3 and 4 and their left and blocked counts are recounted
(a row's count is by what it waits on: the operator, another repository or the real duck is
"blocked"; an earlier row, "by order"; nothing, "ready"). Section 2's rows (the A to F decisions) are
not recounted here.

Sizes: S under a day, M a few days, L a week or more (guesses). "Blocked": waiting on the operator,
another repository or the real duck, not on the agent.

## 1. MVP 1

**Done when.** No definition is written beyond the wrap-up list in
[PHASE5-NEXT-PLAN](PHASE5-NEXT-PLAN.md): "5 the close-out; 6 the NXT at the brick (D1, D9, D10);
7 the staging cut-over". **Proposed:** the close-out list below is struck and D1, D9 and D10 pass
at the NXT with the operator. The staging cut-over was withdrawn 2026-12-20: the stack moves to the
operator's new hardware later, outside MVP 1.

**Built (6; the last added 2026-12-20).**

| Item | Evidence |
| --- | --- |
| Steps 3, 4, 4.5, 4.9: MCP, look-and-feel, one platform | HANDOVER "The order"; RFC-0024 accepted |
| The NXT driven from Mission Control in a simulator, recorded (now MuJoCo) | NXT-MVP1 D2 to D8; ADR-0039 |
| The stack deployed on the X3 from main | OPEN-ITEMS 4a; `scripts/deploy.py`; X3 at `45230892` |
| README front page, provisional guides with screenshots | `e6efed51`, `961f2386`, `efb703f0` |
| The name decided (outpost) and applied to code, commands, folders | ADR-0041; B2 `921c4c43` |
| `docs/architecture.md` rewritten and dated; the decision inventory, ADR-0027's kinds, RFC numbers; a true HANDOVER.md | `docs/architecture.md` (2026-12-20), `docs/wip/HANDOVER.md` |

**Left (3; blocked 3).** The name is decided and waits on the operator's own steps; the
cut-over is withdrawn (2026-12-20).

| Item | Needs | Size | Blockers |
| --- | --- | --- | --- |
| The rename's later steps ([RENAME-OUTPOST](RENAME-OUTPOST.md) 3 to 6; steps 1 and 2, the repository and the site, done 2026-12-20): the running names, the telemetry and dashboard, the compose project, the machines' folders | the agent, then the operator | S | the operator's order and go |
| D1: the five `hw_*` scripts, K15, K16, sprocket and track width, the 15 cm stop | operator | M | at the brick |
| D9, D10: a real and a simulated run; Bluetooth and the link-drop stop | operator | M | D1 |

**Stale claims.**

- ~~HANDOVER.md: pick-up point 2026-11-24; "X3 = staging"; "the real duck in one to two months" (now
  one to two weeks); `ROBOTICS_LAB_SIM_LOCK`; the worktree `mission-control`.~~ Rewritten 2026-12-20.
- STAGING-CUTOVER.md names a `staging` engine; `scripts/deploy.py` took `--context prod` and
  PROD-ON-X3.md planned a prod engine. **Settled 2026-12-19: staging**; `deploy.py`'s docstring,
  PROD-ON-X3.md, DEPLOY.md, PARKED-FOR-OPERATOR.md and the layout guide's commands now say so. (The
  code takes any context name; `--context prod` in `test_deploy.py` is a name, not the engine.)

## 2. A to F (first)

**Done when.** Per phase in [MACRO-PLAN](MACRO-PLAN.md). Gate E: "every bypass in RFC-0044's table
is closed, each with its before and after recorded"; the allow-list's own rule (RFC-0044-PLAN
step 7): RFC-0044 closes "when no entry is `tracked`". Phase F has no gate ("unscheduled").
**Proposed for F:** each consolidation passes `outpost-runner evaluation compare` before and after,
and the file-location question is decided.

**Built (11).**

| Phase | State | Evidence |
| --- | --- | --- |
| A | ADR-0040, ADR-0041, RFC-0045, RFC-0044 accepted | tracker; `7b70b14b` |
| B1, B2 | done; B2 switched over | gate B1 2026-12-11; `921c4c43` |
| C | machine gate passed 2026-12-15; by-hand goals skipped 2026-12-17 | `b9f295aa`; `e1f9bbe3` |
| D minimum | dataset, tag, private host, `evaluation run`/`compare`, two reference passes | `78cb29b3`, `6309ac75` |
| E step 0 | reference passes: 17 of 17 items within band | RFC-0044 "Step 0 as built" |
| E steps 1 to 5 | inventory, provenance v4, calibration records, LEGO paths, duck `sim.json` | `5808ab9b`, `96cfe803`, `84600c57`, `1783430d`, `4d837de5` |
| E step 6a | `models` key, model record, `model import`, `--models` | `0b3af543`, `dbaca0bd`, `fdfd3d1a` |
| E step 7 | the guard in `make lint`; `tracked_max` 19, 19 entries counted | `412768fc` |
| Viewer steps 1 to 4, 5a, 6 | step 3 temporary; step 4's duck before and after pending | `a2ef9ee0`; plan notes |
| CAT-5 | NXT, EV3 base (mujoco) and duck (pollen) verified | `941ef5da`, `a3847b01` |
| `duck-ch1`, `ch5` read again with the lag guard (2026-12-20, main `43e90eb7`, load peak 6.2) | ch1 10 of 10, ch5 9 of 10, both within band of reference 2; no run past the lag limit (largest state age 0.062 s) | evaluation `20261220-165038-lag-guard-reread` |

**Left (10 rows; blocked 5).** The first row is the 10 `tracked` entries left in
`scripts/profile_sources.allow.json` (the other nine were decided 2026-12-19 and closed by
`5085b562`: the fake a test double, P10's four read from the reporting robot's profile,
`STATE_STALE_S` renamed `GATE_STREAM_RECONNECT_S`, the format's two defaults removed).

| Item | Needs | Size | Blockers |
| --- | --- | --- | --- |
| Step 6b: 10 entries (`--depth-impairment` x6, `--local-controller` x3, `--model-rate`) | code: `profile candidate` (its choices are open: RFC-0044-PLAN, 6b as built), flags removed; a pass (`--profile-version` is built) | L | repos: robotics-evals, microduck-nav must name stored versions |
| D: `evaluation mcp`, `--json`, the Observatory's tag filter | code | M | none |
| D: `make test-evaluation` on the duck and EV3 (the NXT's run with `--profile-version` is in RFC-0044-PLAN, 6b as built; `--profile-version` is built through referee and course) | a run | M | none (feeds 6b) |
| Viewer: step 4's duck before and after; 5b's rest; step 7's rows | a run; code | M | the operator's duck simulator down for an hour |
| Gate C's goal per robot by hand | operator | S | skipped, "waiting for the viewer integration" |
| F1, F2, F3: nxt-web's gate on `robotgate`; one scene model; one run writer | code, before and after | L each | after E |
| F4: where the lab keeps its files: built, this machine migrated 2026-12-20; left: the nightly's units (the guide's step 10) and main deployed after the operator's checkout and host service run main | operator | S | a go |
| The real duck on the core path: the host service's `real` driver takes the duck's gate (`robotd` is not in `GATE_PROGRAMS`; `connections` cannot name its Unix socket), and the referee drives a real robot with no simulator row | code | M | after F4 lands; before the duck arrives (DUCK-BRINGUP.md N1, N2) |
| F5: sensor and real-robot calibration | operator's hardware | L | not before 2026-12-21; the real duck |
| The duck's bring-up checklist; the learned controllers' safety review (ADR-0028 decision 6) | drafts on main (DUCK-BRINGUP.md, LEARNED-REAL-SAFETY-REVIEW.md); the operator's decisions D1 to D10 and L1 to L12 | M | the operator |

**Stale claims.**

- MACRO-PLAN header and tracker: "Phase D is next"; D's "Next: viewer's step 3, then E"; E's "step 1
  built; the operator reviews the inventory before step 2" (steps 2 to 5, 6a, 7 are on main); the C
  row's "no profile holds a battery limit" (`0daa7c81`).
- RFC-0044-PLAN header: steps 2, 6a and 7 "on their branches" (all on `origin/main`); step 5's "the
  duck's pollen verification waits for a window" (verified, `a3847b01`).
- OPEN-ITEMS: "E (RFC-0044's values): not started"; its date line (`b0401c43`, 2026-12-17).
- VIEWER-PLATFORM-PLAN header ("not built") and section 1 ("Gate C is not closed"): Gate C is
  closed, the integration was released 2026-12-17, steps 2, 3, 4 and 6 are built.

## 3. The learning arc (second)

**Done when.** The goal: "a learned local controller for the duck at least at M2a's level, then
better than the rules navigator in the lab" (LEARNING-ARC-PLAN); the operator: "Get M2b to at least
where NVIDIA is, and then we can go to R7". Milestone A's definition is written ("Milestone A: done
when": eight criteria, 90 % and 85 % targets, 0 contacts), changed by ADR-0030 decision 8 to
challenges 29 to 31 with counts "set after a baseline". B to D have a one-line proof each.
**Proposed:** closed for MVP 2 when A's criteria are met, step 5 gives an adopt or reject verdict,
and G6 (the real-robot gate) is written; R7 itself needs the real duck.

**Built (8).**

| Item | Evidence |
| --- | --- |
| M1, M2a to M2g trained and read; steps 1, 2, 2b, 2b+, G2a done; 2c set aside | plan, steps table |
| Sideways S1, S2; S3 (`Twist.vy`, `duck_walk` sends it) is in the code | `navcore/follow.py:22`; `duck_walk.py:51` |
| Milestone A: exact evaluator, baseline A (171 of 210, 3 contacts), ADR-0029, ADR-0030 | findings |
| A1: robotd scales odometry by speed; 23 of 24 on challenges 29 to 31 | RFC-0035 sections 9, 13 |
| A model is its checksum: `models` key, record, `model import` | `0b3af543`, `fdfd3d1a` |
| Milestone A's sealed set (challenges 29 to 31, seeds 401 to 408) and criterion 1's 17 scenes, decided 2026-12-19 | `datasets/milestone-a-sealed.json`; LEARNING-ARC-PLAN "Milestone A: done when" |
| A `real` profile naming a learned controller is refused | ADR-0028 decision 6 |

**Left (12; blocked 6, by order 5, ready 1).**

| Item | Needs | Size | Blockers |
| --- | --- | --- | --- |
| The night A/B of `--nav-fix detour` on challenges 29 to 31 (288 runs, about 6 h): **decided 2026-12-19: start it tonight** (the operator's go; the script's port is another session's) | a run, the lock | M | none: ready |
| ch30-s305 drift and the memory's points 4 to 10 cm into a gap | a run, code | M | the A/B |
| Milestone A's targets' counts, set once from the night A/B's `off` side and fixed before any fix is read (**decided 2026-12-19**; the sealed set and criterion 1's 17 scenes are decided and written, see Built) | the agent, reading `ab_summary.py` | S | the night A/B |
| A's fixes (A2, C', door memory, margins), then the final round (about 280 runs an arm) | code, runs | L | the targets |
| A's criteria 5 to 7 read (paired sign test, rtf 0.95, alert placement) | runs | M | the final round |
| RFC-0035 step 7 (odometry patch upstream); the Pollen message: **decided 2026-12-19: wait, and send with the other Pollen items after the real duck has run, with real data** | operator | S | the real duck |
| B: step 2d (walker's floor, then the training change); G1 smoke gate built | code in microduck-nav; the DGX | L | repo; the homelab session |
| G3 to G6 designed and built | docs, code | L | the DGX; G6 needs the duck |
| C: step 5 adoption gate (v2 and v1, three repeats), G2, G5 | runs | L | B |
| 6b: robotics-evals and microduck-nav name stored versions (the same work as section 2's 6b) | repos | M | before the flags go |
| D: R7 and the safety review on the real duck | operator | L | the real duck |
| S4 (RFC: the rules using sideways), S5a/b, S6 (the real duck sidesteps) | RFC, runs | L | S6 needs the duck |

**Stale claims.**

- LEARNING-ARC-PLAN "Where we are (2026-12-02)": milestone A "now" on baseline A; the scenes changed
  (ADR-0030) and A1 is built. Its S3 row ("`Twist` has only `vx` and `vyaw`") is false: `Twist.vy`
  exists. `labrunner/navapi.py` and `duck_lab/nav/follow.py` are now
  `libs/runner/src/outpost_runner/navapi.py` and `libs/navcore/src/navcore/follow.py`.
- HANDOVER-2026-12-07: the night run "starts when the operator says"; no `night-ab` folder is in
  `/work/microduck-nav-runs/r6` and RFC-0035 has no section 14, yet K39 cites "measured overnight".
- README Status "Next: why later checkpoints stand still" (the plan moved to the navigator);
  RFC-0031 "Nothing here is built yet" and its `lab-challenge`, `labrunner` names.

## 4. LEGO v1 (third)

**Done when (confirmed by the operator 2026-12-20; the operator: "consolidate all the LEGO
robots and make everything fully compatible"):** every LEGO robot in the library has a
registration with a MuJoCo entry verified by `make test-core-path VERIFY=1`, a goal run through
Mission Control, the course and a dataset pass; one set of sensor kinds (RFC-0039, accepted
2026-12-19 after a trim); the
real entries measured by the operator; LEGO-V1.md says what is built, in today's names.

**Built (9).**

| Item | Evidence |
| --- | --- |
| NXT and EV3 base in MuJoCo; one adapter, truth port, gate component | RFC-0037 steps 1 to 4; W2; ADR-0039 |
| RFC-0038, steps 0 to 11: the NXT and the EV3 to a goal | RFC-0038 status "Built" |
| Both verified in mujoco; challenges 1 to 20 run on both | `941ef5da`, `12847c99`; OPEN-ITEMS W6, W7 |
| Profiles: battery, geometry, stops held equal | `0daa7c81`, `1783430d`, `475a64da` |
| Door-gap goal items and a pass on both | `0ede33df`; phase `d2` |
| The real NXT and EV3 as `real` entries; the Track3r registered, its adapter refused for want of a speed | AGENTS.md known gaps |
| Decided 2026-12-19 and written: RFC-0039 accepted after a trim; `footprint.overhead_clear_m` set equal to `height_m` in both profiles (748 course scenes hash the same before and after); the course for LEGO is 1 to 20 and 24 to 31; the Spike3r parked; the arm deferred; the "at the robot" checklist | LEGO-V1.md "Decisions of 2026-12-19"; RFC-0039; both `profile.json` |
| The Track3r in MuJoCo: its model from the URDF, a `mujoco` entry verified 2026-12-20 by `make test-core-path VERIFY=1` on assumed sim values in `variants.sim` (the real variant has none) | AGENTS.md known gaps; `robots/ev3-track3r/verified-mujoco.json` |
| LEGO-V1.md rewritten in today's names (2026-12-20), with a proposed "done when" and what is built per robot | `docs/wip/LEGO-V1.md` |

**Left (5; blocked 3, by order 2, ready 0).** Three of the earlier ten left the list on 2026-12-19:
the Spike3r (parked), the NXT arm (deferred) and `overhead_clear_m` with challenges 21 to 23
(decided, written).

| Item | Needs | Size | Blockers |
| --- | --- | --- | --- |
| RFC-0039 sensor kits: **Accepted 2026-12-19** after a trim (steps 3 and 4 and the Workshop's overlaps cut), nothing built (the lidar first, then the 8x8, IMU, iPhone as truth) | code | L | the Workshop track (`libs/sensorsim`) |
| Four parked sensor questions, decided 2026-12-19: the sound kind waits until the sensor is in hand; the colour part, ultrasonic range and IR range are the operator's measurements at the robots (checklist in LEGO-V1.md and WORKSHOP-WAITING-ON-YOU.md) | operator | S | at the sensors |
| RFC-0037 step 6, level 2: masses, motor model, brake, measured on the built robots | operator | L | weighing |
| Real work: calibration, a goal per robot, the brick's deadman, EV3 gyro sign, D1, the Track3r's speed | operator | L | not before 2026-12-21 |
| The LEGO half of F1 and F2 (one gate rules implementation, one scene model) | section 2 | L | after E |

**Stale claims.**

- LEGO-V1.md: robot files (`robots.nxt-mujoco/`, `robots.ev3-mujoco/`), host kinds
  `nxt-mujoco-sim`, `ev3-mujoco-sim`, `nxt-kinematic-sim`, `nxt_lab`, `simhost` (all replaced by
  registrations' environments, `libs/mujoco` and `outpost_host`: ADR-0039, B1, C); "Mission Control
  has no navigator for the LEGO robots yet" (RFC-0038 is built).
- RFC-0037 steps 3, 4 (`--engine kinematic`, a dropped comparison); RFC-0038, RFC-0039 and
  NXT-MVP1 carry the old names (NXT-MVP1 Part 1 also says "no registration or profile").

## 5. The order across all four

1. **A to F:** the five E decisions (section 6: 1 to 4, 6), then the entries they close; phase D's
   rest; step 6b (its repo work is also the learning arc's); Gate E (the guard with
   no `tracked`, a pass before and after); then F4, F1 to F3, each compared.
2. **The learning arc:** the night A/B, the targets, the fixes, the final round, then B and C.
3. **LEGO v1:** the doc rewrite first (free; the Track3r is in MuJoCo, verified); the rest after F1
   and F2.

**In parallel without breaking the order:**

- The Workshop and the cameras (the Computer vision session): new code only; no edit to
  `libs/runfile`, the runner, the host service, the Observatory or Mission Control. The viewer's
  remaining steps here (5b, 7, step 4's before and after) ride beside E.
- MVP 1's docs (architecture, hygiene, HANDOVER); the learning arc's desk work (S4's RFC, the `tof`
  pitch, G1's design). Its simulator runs wait for a quiet machine, never beside a pass.
- Real-robot work, the operator from 2026-12-21: D1, D9, D10 (MVP 1), the LEGO robots' calibration
  and the Track3r's speed (LEGO v1). It does not wait for E. Real variants are the operator's to
  write (AGENTS.md rule 6).
- The real duck, in one to two weeks: its checklist and the safety review are prepared first; its
  bring-up is F5 and then R7. Nothing in section 2's E needs it.
- **Not in parallel:** simulator runs of different sections (one lock; the duck fails under load);
  step 6b and a retrained model (both change which model runs).

## 6. The operator's open decisions

| # | Decision | Section |
| --- | --- | --- |
| 1 | The fake robot: a profile, or a declared double (2 entries). **Decided 2026-12-19:** a test double (`5085b562`) | 2 |
| 2 | P10: which robot's profile sites, the Observatory and the scene read (4 entries). **Decided 2026-12-19:** the reporting or running robot's (`5085b562`) | 2 |
| 3 | Is `STATE_STALE_S` the profile's. **Decided 2026-12-19:** no, a separate timer, renamed `GATE_STREAM_RECONNECT_S` (`5085b562`) | 2 |
| 4 | The format's two defaults when `control` is omitted. **Decided 2026-12-19:** none; a profile names both (`5085b562`) | 2 |
| 5 | F4: decided 2026-12-19 (the operator accepted the layout's eight recommendations); built; this machine migrated 2026-12-20 (the operator's ask). Open: the nightly's units; main deployed after the checkout and host service run main | 2 |
| 6 | Release step 6b and the other repos' work | 2, 3 |
| 7 | The duck simulator down for about an hour (viewer step 4's before and after). **Given 2026-12-20**, run that day | 2 |
| 8 | Milestone A: review the targets, a sealed set, criterion 1's scenes; start the night A/B. **Decided 2026-12-19:** targets reviewed once from the night A/B's `off` side; the sealed set is challenges 29 to 31 at seeds 401 to 408; criterion 1 runs on the 17 v2 scenes above the floor (46 of 51); the A/B starts tonight | 3 |
| 9 | Send the odometry patch upstream; the Pollen message. **Decided 2026-12-19:** wait, and send with the other Pollen items after the real duck has run | 3 |
| 10 | The repo's and the site's name; the cut-over's engine and window. **Decided 2026-12-19:** rename the repo and the site to outpost; cut over to `staging` (the window is still the operator's). **Withdrawn 2026-12-20:** no staging cut-over; the stack moves to the operator's new hardware later | 1 |
| 11 | Accept RFC-0039; keep or retire the Spike3r; the NXT arm's build and parts. **Decided 2026-12-19:** RFC-0039 accepted after a trim; the Spike3r parked, outside LEGO v1; the arm deferred until the two robots are calibrated | 4 |
| 12 | The four parked sensor questions; `overhead_clear_m`. **Decided 2026-12-19:** sound waits for the sensor; colour part, ultrasonic range and IR range are measured at the robots; `overhead_clear_m` equals `height_m`, assumed; challenges 21 to 23 are out of the LEGO course until the lidar map | 4 |
| 13 | The days at the robots (from 2026-12-21); the duck's checklist and safety review | 1 to 4 |

## 7. Planned for MVP 2, not before

Items the operator has placed in MVP 2. None is started before MVP 2; each says when it starts.

| Item | When | What it is | Before it starts |
| --- | --- | --- | --- |
| NVIDIA Newton beside MuJoCo, for training (the operator, 2026-12-20) | when MVP 2 starts on the physics engines | Newton (Warp-based GPU physics, which can run MuJoCo's solver as MuJoCo Warp) for faster batched RL on the DGX (ADR-0028's learning arc). **Not a MuJoCo replacement:** ADR-0039 stands for the LEGO robots, and the lab's own runs stay on MuJoCo and Pollen's simulator. A policy trained on Newton is a model like any other: named by its checksum, imported (`model import`) and evaluated here in MuJoCo through the same passes (RFC-0045) against the rules it would replace (ADR-0028). The design question is the gap between the training engine and the evaluating one, and how it is measured. | The DGX is a DGX Spark (GB10, aarch64, unified memory: the homelab, 2026-12-20). Warp's README handles DGX Spark (aarch64 wheels; usd-exchange in place of usd-core), and a third-party report ran Newton on a Spark through Isaac Lab 3.0 beta (dev.classmethod.jp, "go2 simulation newton"), while NVIDIA's forum reports GPU PhysX failing on a Spark in Isaac Sim 5.1; none of it run by us: a first smoke run of Newton on the Spark is the first step; the homelab's go for the DGX (ADR-0028 decision 8: the platform never touches it); NVIDIA's `newton-usage` skill installed only with the operator's go. `physical-ai-physics-selection` ("evaluate Newton first") is read as a comparison, not a default. |

## Not covered

- I ran nothing but the docs build and lint. Built and left come from reading code, documents and
  the allow-list (19 `tracked`, counted by grep), not from runs.
- Not visible to me: robotics-evals, microduck-nav, the homelab, the DGX, the Mac mini, the X3's
  engine, the Computer vision session's branches. That the night A/B never ran rests on a missing
  folder; it may live elsewhere.
- Not read in full: OPEN-ITEMS beyond its open items, WORKSHOP-BUILD-PLAN, the findings log before
  2026-12-02, RFC-0039's body, `docs/architecture.md` against the code (its date unchecked), the
  X3's cut-over state, whether README's screenshots postdate step 4.5, and whether the EV3 has a
  hand-driven recorder (LEGO-V1 says none; the adapter has a recording field). Sizes are guesses.

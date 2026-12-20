# Handover: the pick-up point, 2026-12-20

**Written 2026-12-20 against `origin/main` at `94c5af55`**, from the documents and `git log`, not
from memory. A fresh session reads this first, then [AGENTS.md](https://github.com/chipi/outpost/blob/main/AGENTS.md),
then [the architecture](../architecture.md) and [BEFORE-MVP2](BEFORE-MVP2.md), the plan of record.
It replaces the handover of 2026-11-24 to 2026-11-26 (the look-and-feel build's units and lessons,
the X3 build hold, "step 5 waiting"); that text is in git (`git show 165a6fe5:docs/wip/HANDOVER.md`).
Older pick-up points that still hold for their subject:
[the learning arc, 2026-11-26](HANDOVER-TRAINING-2026-11-26.md),
[the night A/B, 2026-12-07](HANDOVER-2026-12-07.md) (the night ran and is read, below) and
[2026-12-11](HANDOVER-2026-12-11.md).

**What I did not check:** the machines. The state of the operator's services, the X3, the Mac mini
and the nightly below is what OPEN-ITEMS, PARKED-FOR-OPERATOR and the guides say, with their dates;
I ran nothing but the docs gates.

## What is on main

The repository is `chipi/outpost` (renamed on GitHub 2026-12-20; the old URL redirects) and the
site `chipi.github.io/outpost`.

- **The core path (ADR-0040, phases C1 to C6, W2 to W10).** `outpost-host serve` brings a robot up
  in an environment, places it and takes it down; the referee (`outpost-runner referee`) gives the
  navigator its goal; Mission Control lists a robot's environments and asks for `up`; every run
  lands in the Observatory. `make test-core-path ROBOT=<robot> ENV=<env>` passes all five stages
  for `nxt-shooterbot` and `ev3-base` on `mujoco` and `duck` on `pollen`; their registrations carry
  a `verified` block of 2026-12-19 (CAT-5).
- **`real` on the core path, on stand-ins (ADR-0040 amendment 6, 2026-12-19).** The host service's
  `real` driver takes the duck's Unix-socket gate and starts a referee for a `real` entry. Nothing
  has run on a real robot.
- **The naming (ADR-0041, B2).** Packages, commands, variables and folders are outpost.
  [RENAME-OUTPOST](RENAME-OUTPOST.md) steps 1 and 2 (repository, site, links) are done.
- **RFC-0044 (one value until a measurement separates them).** Steps 0 to 5, 6a and 7 are built;
  phase E's decisions of 2026-12-19 took the guard's `tracked` entries from 19 to 10, all step
  6b's (`scripts/profile_sources.allow.json`, `tracked_max` 10). RFC-0044 is not closed.
- **Phase D's minimum (RFC-0045).** The dataset, the tag, `outpost-runner evaluation run` and
  `compare`, and two reference passes.
- **The layout (ADR-0043).** Steps 1 to 7 are on main: `runfile.layout`, `scripts/folders.py`, the
  Makefile, the compose files, `deploy.py` and the nightly's units read their folders from the
  installation. The migration is not done (below).
- **The viewer and the Workshop.** Viewer steps 1 to 4, 5a and 6 (step 3 temporary), the sensor
  reader (`libs/sensor`), the Workshop app, RFC-0046 (accepted 2026-12-17).
- **The learning arc.** The night A/B ran (288 runs, 2026-12-20 00:15 to 05:59): `--nav-fix
  detour` 141 of 144 against 137 of 144, Fisher p 0.1675, **not kept**; the targets are fixed
  by the operator (90 % and 85 %, 0 contacts: criterion 1 at least 46 of 51, criterion 2 at least
  62 of 72) and are not reviewed again before the final round
  ([LEARNING-ARC-PLAN](LEARNING-ARC-PLAN.md)).
- **LEGO v1's decisions of 2026-12-19.** RFC-0039 accepted after a trim; the Spike3r parked; the
  arm deferred; `overhead_clear_m` equals `height_m`; the LEGO course is challenges 1 to 20 and 24
  to 31 ([LEGO-V1](LEGO-V1.md)).
- **Drafts for the operator.** [DUCK-BRINGUP](DUCK-BRINGUP.md) (N1 and N2, the core path's two
  real-duck gaps, are built) and [LEARNED-REAL-SAFETY-REVIEW](LEARNED-REAL-SAFETY-REVIEW.md).
- **This docs row (MVP 1's last "ready" item).** `docs/architecture.md` rewritten and dated; this
  file; the decision inventory's tail; ADR-0027's kinds; RFC numbers.
- **The lag guard (`94c5af55`, 2026-12-20).** A challenge run whose navigator decided on a state
  older than the profile's `anomalies.state_stale_s` has `no_verdict: lag`; every tick row says
  `state_age_s`. A goal given to the referee has no lag verdict, and no run of real load has met
  the guard.

## What runs

- **The operator's host service**, `outpost-host serve` on `127.0.0.1:8050`, as a systemd user
  unit (`outpost-host.service`, installed 2026-12-15, OPEN-ITEMS W10), with the operator's
  installation. It runs from `/work/robotics-lab/main`, which is not necessarily at the head
  of main; the running names it uses are in [RENAME-OUTPOST](RENAME-OUTPOST.md) section 2. Tests
  and stacks must never reach it: a test stack's service takes a free port (84cb4feb).
- **The deployed stack on the X3.** The Observatory (`127.0.0.1:8070`) and Mission Control
  (`127.0.0.1:8060`), compose project `robotics-lab`, deployed with `scripts/deploy.py`. OPEN-ITEMS
  says the X3 runs `45230892` (2026-12-17). It is on the shared engine until the cut-over to the
  `staging` engine ([STAGING-CUTOVER](STAGING-CUTOVER.md), the operator's runbook). Tokens are off
  and `tailscale serve` is not set up (PARKED-FOR-OPERATOR, 2026-11-24; not rechecked).
- **The nightly.** `outpost-nightly.timer` (02:30 and up to 10 minutes after), installed
  2026-12-15: `make test-core-path ... VERIFY=1` for `nxt-shooterbot` and `ev3-base` on MuJoCo and
  `duck` on Pollen's simulator, with its output under `$NIGHTLY_DIR/<date>/verified`; it never
  writes into the checkout ([the guide](../guides/nightly-duck.md)). The LEGO pair also run in
  GitHub CI (job `sim-lego`).
- **The simulator lock.** One simulator job at a time per machine: `outpost-host lock --
  COMMAND`. The simulated duck fails under the machine's load while the simulator keeps real time
  (below), so a duck run waits for a quiet machine.

## The plan

[BEFORE-MVP2](BEFORE-MVP2.md) (2026-12-19) holds it and the operator's order: **A to F, then the
learning arc, then LEGO v1**, with MVP 1's leftovers where their dependencies allow; no MVP 2
before all of it. Read its rows against this file: since it was written, the night A/B ran, the
targets were fixed, the rename's steps 1 and 2 were done and phase E's decisions closed (its
section 6, items 1 to 4).

1. **A to F.** Phase E: step 6b (10 entries: `--profile-version`, a candidate command, the six
   flags removed, one pass before and after), which needs robotics-evals and microduck-nav to
   name stored versions; the Mac mini's store to version 4
   (`scripts/convert_profiles_v4.py`, the operator's go given 2026-12-18; the agent runs it, the
   dry run first); Gate E. Phase D's rest (`evaluation mcp`, `--json`, the Observatory's tag
   filter, `make test-evaluation` on the duck and the EV3). The viewer's remaining steps (5b, 7,
   step 4's duck before and after). Then F: F4 (the layout, built; the migration is the
   operator's), F1 to F3 (nxt-web's gate on `robotgate`, one scene model, one run writer), each
   compared before and after. The real duck on the core path is built on stand-ins; the real run
   is the operator's.
2. **The learning arc.** ch30-s305 drift and the door memory; A's fixes (A2, C', door memory,
   margins) and the final round of about 280 runs an arm; criteria 5 to 7 read; then B (step 2d in
   microduck-nav) and C (the adoption gate). R7 needs the real duck.
3. **LEGO v1.** The Track3r's MuJoCo environment and the LEGO-V1.md rewrite first (both free); the
   rest after F1 and F2.

In parallel without breaking the order: the Workshop and the cameras (new code only); the learning
arc's desk work; the operator's real-robot days from 2026-12-21. Not in parallel: simulator runs
of different sections, and step 6b with a retrained model.

## What waits on the operator

| Item | What | Where it is written |
| --- | --- | --- |
| The layout migration | Run [the guide](../guides/migrate-the-layout.md) on this machine, then the Mac mini (after its store is at version 4 and main is deployed there). Until then this machine's `data/index` does not exist and a command that needs a folder names it | ADR-0043 steps 8 and 9 |
| The rename's later steps | The free names, then the gate's name in two releases (Mission Control takes both names first), the telemetry names and dashboard (how the history reads is the operator's choice), the compose project at the cut-over, the machines' folders, then the lock file | RENAME-OUTPOST steps 3 to 6 |
| The cut-over to the `staging` engine | The X3's maintenance window, then the runbook | STAGING-CUTOVER |
| Measurements at the robots, from 2026-12-21 | The NXT's D1 (the five `hw_*` scripts, K15, K16, sprocket and track width, the 15 cm stop), D9, D10; the LEGO robots' calibration; the Track3r's speed; the colour part, ultrasonic range and IR range; the brick's deadman and the EV3 gyro sign. Real profile variants and `verified` are the operator's to write | BEFORE-MVP2 sections 1, 4; LEGO-V1 |
| The real duck, in one to two weeks | Its bring-up checklist (D1 to D10) and the learned controllers' safety review (L1 to L12); the first goal, the calibration (F5) and R7 follow. The Pollen message and the odometry patch wait until the duck has run | DUCK-BRINGUP; LEARNED-REAL-SAFETY-REVIEW; BEFORE-MVP2 section 3 |
| The load-limit decision | The evaluation's load limit of 8 stays until the operator drops it; the lag guard (on main since 2026-12-20) is the measure that would replace it, and no run of real load has met it | OPEN-ITEMS, "the simulated duck fails under the machine's load" |
| Release step 6b | Say when robotics-evals and microduck-nav may name stored versions | RFC-0044-PLAN |
| The duck simulator down for about an hour | Viewer step 4's before and after | BEFORE-MVP2 section 6, item 7 |
| Standing items of November | Tokens on, `tailscale serve`, the first `observatory archive --apply`, backups | PARKED-FOR-OPERATOR |

## Known gaps

- **Nothing has run on a real robot.** The real NXT and EV3 are `real` entries on `nxt-shooterbot`
  and `ev3-track3r`; the duck's is built on stand-ins; the Track3r's profile declares no speed, so
  Mission Control refuses its adapter. No profile holds a measured real value.
- **The simulated duck fails under load** at a real-time factor of 1.0 (`duck-ch1` 4 of 10 at load
  15.1 against 10 of 10 at 3.9). Cause not found; the lag guard gives such a run no verdict, and
  the load limit stays.
- **The duck cannot be placed** away from its dock (`cannot_place`; Pollen's simulator).
- **The duck's body server takes no truth token** (Pollen's code): for the duck the connection
  count is the whole truth rule.
- **`sim_deployed.py`** (the deployed container drives the duck) is written, its mounts are
  tested, and it has not run: Docker is the operator's.
- **Two simulators up at once** is built (a slot per robot) and no run has had two up.
- **The Mac mini's profile store is at version 3**; main reads 4 only, so main is not deployed there.
- **The repository's remaining old names** (RENAME-OUTPOST section 2): `robotics-lab-sim.lock`,
  `robotics-lab-gate`, the telemetry names, the compose project.
- **Documents that still say otherwise** (BEFORE-MVP2 lists them, "Stale claims"): the MACRO-PLAN
  header and tracker (19 open bypasses, now 10), VIEWER-PLATFORM-PLAN's header, LEARNING-ARC-PLAN's
  "Where we are", LEGO-V1's names and NXT-MVP1's, RFC-0037 steps 3 and 4, OPEN-ITEMS' date line,
  PARKED-FOR-OPERATOR ("one to two months"), and `lab-*` names in the REAL-DUCK documents
  (DUCK-BRINGUP has the table). The strict docs build does not find them.
- **The lab map** (`docs/assets/lab-map.svg`) still shows the Burger and Gazebo as plans and
  predates the host service.

Everything open is in [OPEN-ITEMS](OPEN-ITEMS.md) and, for the operator, [PARKED-FOR-OPERATOR](PARKED-FOR-OPERATOR.md).

## Other sessions

- **Recce** (the photogrammetry project, `github.com/chipi/recce`): nothing is owed to it.
- **The homelab agent** built the staging engine; the maintenance window is in its NEXT_STEPS.
- **The Computer vision session** works on the Workshop and the cameras: new code only, no edit to
  `libs/runfile`, the runner, the host service, the Observatory or Mission Control.
- **robotics-evals and microduck-nav** (the learning arc's repositories) are not visible from here.

The rules that bind every session are in the operator's `AGENTS.md` and this repository's; nothing
here adds to them. Pushes follow the `ship` skill; the docs gates are `make docs-validate` and
`make lint`.

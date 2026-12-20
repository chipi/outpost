# RFC-0045: Datasets, arms and passes: the same test runs before and after a change

**Status:** Accepted, revision 2, 2026-12-11, by the operator. Rewritten on the core path
([ADR-0040](../adr/ADR-0040-the-core-path.md), Accepted) and the new names
([ADR-0041](../adr/ADR-0041-one-ecosystem-one-naming.md), Accepted). Revision 1 (4949d29b) had the
runner assemble the LEGO robots' stacks itself; the operator rejected that as a workaround for a bug
in the core path (section 8). Nothing is built.
**Date:** 2026-12-11
**Builds on:** [ADR-0040](../adr/ADR-0040-the-core-path.md) (bring-up, placement, the host service),
[RFC-0008](RFC-0008-challenge-course.md) (the challenge course),
[RFC-0042](RFC-0042-the-workshop.md) (the Workshop's proposals).
**Used by:** [RFC-0044](RFC-0044-simulator-and-real-values.md) (its reference pass, step 0).
**Names:** this RFC is built in phase D of [the macro plan](../wip/MACRO-PLAN.md), after the
commands are renamed (phase B2), so it uses ADR-0041's names (`outpost-runner`, `outpost-host`).
Today's equivalents are in section 3.

## 1. Problem

A change to a robot's values (RFC-0044's build, a Workshop sensor finding, a model retune) is
judged by running the same scenarios before and after and comparing. Today that is done by hand
each time (EV3-NOPATH.md, baseline A):

- the scenarios, robots and counts are chosen anew;
- the runs are not marked as belonging together;
- the next comparison cannot repeat the last one.

What is needed is a small evaluation harness for this one use: a fixed set of scenarios, played by a
system under test, recorded with what it was, and compared by hand before any comparison tool is
built.

## 2. Terms

- **Dataset:** a fixed list of scenarios for one or more robots, in a file in the repo.
- **Item:** one scenario of a dataset. It is either a robot in an environment with a challenge and
  its seeds, or a robot in an environment with a scene, a start, a goal and a number of repeats.
- **Arm:** the system under test: everything that can change a run's behaviour, recorded (4.2).
- **Pass:** one arm playing every item of a dataset once.
- **Comparison:** two passes of the same dataset, item by item. By hand first (4.7).
- **On the core path** (ADR-0040 decision 1). A pass brings robots up, places them and runs them
  the way an operator does. It never assembles a robot's stack, writes a host file or resets a
  simulator itself. Where the core path cannot do what a pass needs, the core path is fixed (the
  operator, 2026-12-11).
  - A goal item is given to the robot's referee over its navigator API, the API Mission Control
    uses for an operator's goal, with no Mission Control in between (the operator, 2026-12-11).
    Agents can then run passes without Mission Control.
  - A challenge item is the runner's challenge course, which brings its robot up and places it
    through the host service, as ADR-0040 decision 6 requires.

## 3. What there is (main, 2026-12-11)

- **Duck challenges** are generated in code (`labrunner/challenges.py:733`) and run by
  `lab-challenge <id> --runs N --seed S` (`labrunner/challenge.py:198`, to be `outpost-runner
  challenge`).
  - It writes `result.json` per run (`:149`) and a summary (`:251-279`).
  - It keeps the simulator-health rows apart: real-time factor too low, no verdict (`:181-184`,
    `:243`).
  - `lab-scenarios` writes a scenario in canonical form (`scenarios.py:83-115`, `item`, `text_of`).
  - The data folder keeps one `scene.json` per challenge and seed and rewrites it on every run
    (`challenge.py:66-68`); a run's own `scene.xml` is a copy (`:72`).
- **The referee's navigator API.** The referee (`lab-nav-server`, to be `outpost-runner referee`)
  takes `goal.start` with an optional `start_pose`, and answers `goal.status` and `runner.status`
  (`libs/runner/src/labrunner/navapi.py:332-410`). Mission Control is one client of it; a run's
  `goal_run {id, name}` rides the record end to end (`runfile/validate.py:47-50`). The duck's goal
  path works through Mission Control today (`tests/sim_duck.py`).
- **What the core path lacks today.** These are ADR-0040's gaps, fixed in phase C before this RFC
  is built:
  - nothing brings a simulated LEGO robot up for an operator;
  - a goal's `start_pose` is only the navigator's belief, not where the simulated robot is put.
- **LEGO runs are not repeatable.** Repeats measure spread:
  - the simulated world advances by the wall clock (`apps/nxt-web/src/nxt_lab/robot.py:446`,
    `mj_world.py:159-166`);
  - the navigator runs over sockets in real time;
  - the fake sensors draw unseeded random numbers (`robot.py:387-389`);
  - the NXT test misses about one run in ten (`test_nxt_navigator_sim.py:18-19`).

  With ADR-0040, each placed goal is a clean run on a fresh simulator (decision 3), which removes
  the drift left over from the run before. It does not remove the wall-clock spread.
- **Identity.** The build identity (`runfile/build.py:82-100`: `brain@<commit>+ctrl+walker+sim+tof`)
  counts tracked changes only (`:39`). A run records the evaluator's and the navigator's profiles
  separately (`labrunner/navapi.py:206`). The runner reads only the profile store's current version
  (`runfile/registry.py:126-152`, `labrunner/robots.py:96-114`).
- **Tagging.** A run's `goal_run {id, name}` already rides the record end to end
  (`runfile/validate.py:47-50`), and challenge runs take extra run fields (`labrunner/remote.py:271`).
  The Observatory index has no tag column (`runfile/index.py:48-49`) and no compare route
  (`observatory/mcp_server.py:164-173`).
- **MCP.** Mission Control and the Observatory each serve MCP over stdio with `mcp>=2.3.0`
  (`apps/*/pyproject.toml`). The operator approved the same for the runner (2026-12-11).

## 4. Proposal

### 4.1 The dataset file

`datasets/<name>.json` at the repo root, beside `scenes/` and `robots/`, reviewed like code:

```json
{"dataset": "profile-check", "rev": 1,
 "about": "The robots' simulated behaviour, for comparing before and after a profile change",
 "items": [
   {"id": "duck-ch1", "robot": "duck", "env": "pollen", "challenge": 1,
    "seeds": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]},
   {"id": "nxt-door", "robot": "nxt-shooterbot", "env": "mujoco", "scene": "apartment",
    "map": {"file": "maps/apartment-nxt.json", "source": "scene", "anchor": [0, 0, 0]},
    "start": [-0.4, 2.3, 0.0], "goal": [1.0, 2.0], "repeats": 6, "timeout_s": 120},
   {"id": "ev3-door", "robot": "ev3-base", "env": "mujoco", "scene": "apartment",
    "map": {"file": "maps/apartment-ev3.json", "source": "scene", "anchor": [0, 0, 0]},
    "start": [-0.4, 2.3, 0.0], "goal": [1.0, 2.0], "repeats": 6, "timeout_s": 120}],
 "measures": ["outcome", "final_error_m", "duration_s", "stops", "contacts"]}
```

- There are two item kinds: a challenge with seeds, and a goal with repeats. More only when a
  dataset needs one.
- `env` is the environment, a simulator's name (ADR-0041 decision 8). The loader refuses `real`.
- `map` is how the navigator gets its map for a goal item. Mission Control's site is not there to
  supply it, so it is part of the item:
  - `"none"`: the navigator explores;
  - `"scene"`: scene mode, the map taken from the scene;
  - `{file, source, anchor}`: a prior map kept in the repo beside the dataset (`datasets/maps/`).
    The referee reads it by path, so the first dataset runs on the referee's machine. Its sha256
    is recorded in the arm and the frozen scenes.
- `timeout_s` bounds each goal repeat (4.3).
- `rev` changes whenever an item changes, and passes of different revs are not compared.
- The loader refuses:
  - an unknown key, robot, environment, challenge or scene;
  - an environment the robot's `robot.json` does not support;
  - a start or goal outside its scene;
  - a goal item whose start is not the simulator's spawn pose, when its simulator cannot place
    (the duck, ADR-0040 decision 3). Such a goal's repeats also get no fresh simulator, so they
    are not clean runs. The first dataset has no duck goal item.

### 4.2 The arm

Written before the first item, as `arm.json`. It records:

- the commit, with a refusal of any change in the working tree, tracked or untracked (the build
  identity counts tracked changes only);
- the build identity's parts (ctrl, walker, sim, tof);
- per robot, the evaluator's and the navigator's profile: path, store version, checksum;
- the sha256 of the installation entry used for each robot and environment, each `scene.json`, and
  each robot's `robot.xml`;
- the environments:
  - each venv matches its project's lock (`uv sync --check` or its equivalent);
  - the MuJoCo version;
  - Pollen's checkout heads and the patches applied (`robots/duck/sim/patches`);
  - the output of the `outpost-host check` command (ADR-0041), which checks the machine, not the
    service;
- the load average at the start and end of the pass.

A pass runs from the checkout that is the arm, after the `sync-*` targets. A before arm is a git
worktree at the earlier commit, synced the same way, with the ignored mesh folders copied in (as in
EV3-NOPATH.md).

**An arm that differs only in a profile** runs on a stored profile version:

- The pass passes `profile_version` with each bring-up. The host service hands it to the referee
  (`--profile-version N` reads `<store>/<robot>/N.json`), and the challenge course passes it the
  same way.
- The store's `current` is left as it is, so a pass never changes what other runs on the machine
  use.
- The referee has no such option today; it is step 2.

### 4.3 Running a pass

`outpost-runner evaluation run <dataset> --label <words>`.

- **The robots are brought up through the host service.** For each item's robot and environment,
  the pass asks the host service for `up {robot, environment, scene, profile_version}` and waits
  until it is up. The scene and the profile version are fields that ADR-0040 decision 11
  gained with amendment 1 (accepted). Robots are brought up one at a time, under the host service's
  lock, so one simulator is up at a time (decision 5). The pass asks for `down` when it moves to
  another robot.
- **Goal items go straight to the referee** (the operator, 2026-12-11), at the address the host
  service's `environments` gives for the robot. For each repeat:
  1. `runner.place {start_pose}` with the item's start. The referee asks the host service to
     restart the simulator there: a clean run on a fresh simulator (ADR-0040 decision 3). The pass
     polls `runner.status` until the placement is `placed`, or the pass records `failed` with its
     reason.
  2. `goal.start` with the goal the pass composes. Without Mission Control, the pass does what it
     would do (`apps/mission-control/src/mission_control/core.py:638-662`), and sends:
     - `kind: go_to` and `params` (the item's goal point);
     - `budget` (the item's `timeout_s`);
     - `conditions {done_when: arrived, guardrails: []}`. Guardrails are empty, as in the
       navigator tests; the robot's own guardrails apply in the navigator from its profile;
     - `seed {objects: [], areas: []}`;
     - the item's `map` (4.1) as `map` or `map_mode`;
     - `start_pose`;
     - `goal_run {id, name}`, where `id` is an integer unique on the machine (a nanosecond
       timestamp, as the record requires, `runfile/validate.py:47-50`) and `name` is the pass's
       tag (4.5).

     The referee passes `goal_run` through unchanged (`libs/runner/src/labrunner/navapi.py:366`).
  3. Poll `goal.status` until the run ends, or until `timeout_s`, which sends `goal.cancel`. Read
     the end, its anomalies and the run's key **before** placing the next repeat: placing restarts
     the navigator, and the end is kept only until the next `goal.start` (`libs/runner/CONTRACT.md:78`).
  4. Read the measures (`final_error_m`, `duration_s`, `stops`, `contacts`) from the run's record
     by its key, through `runfile`, as the challenge course reads its own.

  This is the same API, and the same placement, that Mission Control uses for an operator's goal.
  The pass never names a simulator, writes a host file or resets anything itself. Beyond loopback,
  it carries the host service's token, as the referee requires (ADR-0040 decision 11).
- **Challenge items** go through the runner's challenge course, one run per seed. Today the course
  builds each seed's world and resets the simulator on it (`labrunner/challenge.py:64-74`), and
  for the duck it moves the scene, not the robot (`challenges.py:760-775`). Under ADR-0040
  decision 6 it must not reset the simulator itself. So, with amendment 1:
  - the course asks the host service for `up {robot, environment, scene, referee: false}`. The
    course is its own referee: it samples the truth, judges and writes the run, and starts its
    own navigator. A second referee would put two navigators on one gate;
  - per seed, it asks for `place {robot, scene, start?}`, where the scene is the seed's world sent
    by content. For the duck the scene is moved and there is no start;
  - it reads the truth at the address that `environments` gives, using the host library's readers
    (the library keeps the lock and the readers, ADR-0040 decision 11), with no host file.
- **Simulator-health rows** (real-time factor too low, no verdict) are kept apart and listed. For
  goal items they come from the `rtf_low` anomaly in `goal.status` (`navapi.py:22-25`); for
  challenge items, from the course's clock check (`challenge.py:181-184`).
  `outpost-runner evaluation run --resume <evaluation id>` replays only the items with no verdict.
- **A host service that refuses** (it does not offer the environment, or its lock is held) refuses
  the pass with the reason, before any run starts.

### 4.4 Frozen scenes

Each pass writes the scenes it played into its folder:

- challenge scenarios in `lab-scenarios`' canonical form (`scenarios.item`, `text_of`);
- the sha256 of each goal item's `scene.json`, its map file and the robot's `robot.xml`.

The data folder's `scene.json` is rewritten by every run, so these copies are the record of what was
played. A comparison checks the two passes played the same scenes and says which differ.

### 4.5 Tags

No change to the run format or the index for now.

- Goal items carry the tag in the `goal_run.name` the pass sends with `goal.start`.
- Challenge items carry it in the challenge course's run fields.
- The tag is `evaluation:<evaluation id>/<item id>/<seed or repeat>`.
- The pass record lists every run key.

The Observatory's pass column, filter and pass page come later (section 6).

### 4.6 The pass record

**Renamed (the operator, 2026-12-18):** a pass is an **evaluation**: `outpost-runner evaluation
 run|compare`, `evaluation.json`, the tag `evaluation:<evaluation id>/<item>/<seed>`, `make
 test-evaluation`; the record lives under the installation's `data`, at
 `<data>/evaluations/<evaluation id>/`, with no key of its own and no `--out`. Records written
 before it (`pass.json`, tags `pass:`) are read by `evaluation compare` as they are. The text below
 keeps the old words.

The pass record is `<data>/evaluations/<evaluation id>/`, holding:

- `evaluation.json`: the dataset, rev, label, arm, start and end, and each item's run keys, verdicts
  and measures;
- `arm.json` (4.2);
- `scenes/` (4.4).

The evaluation id is a timestamp followed by the commit's first 8 characters.

### 4.7 Comparing by hand

`outpost-runner evaluation compare <pass A> <pass B>` writes one Markdown table per robot. It shows:

- per item, each pass's outcomes and measures side by side;
- the rates per item and per robot;
- the simulator-health rows;
- the scenes check;
- the arms' differences.

Nothing more. Rows that differ are then opened in the Observatory run by run. Whatever the hand
comparison needed and could not get is added to EV3-NOPATH.md's "What comparing two runs needed",
the input for the comparison feature later.

With six or ten runs, a rate shows only a large change, and the table says so on every rate.

### 4.8 The client interface

One command group, `outpost-runner pass`, with every subcommand taking `--json` (machine-readable
output on stdout, messages on stderr). The exit codes are documented: 0 done, 1 refused with a
reason, 2 usage, 3 the host service's lock is held.

| Subcommand | Does |
| --- | --- |
| `datasets` | lists the datasets with rev and item counts |
| `check <dataset>` | validates a dataset (4.1) without running it |
| `run <dataset> --label L [--profile-version R=N ...]` | runs a pass (4.3) |
| `run --resume <evaluation id>` | replays items with no verdict |
| `status [<evaluation id>]` | a running pass's progress, or the last pass |
| `passes [--dataset D]` | lists passes with label, arm commit and verdict counts |
| `show <evaluation id>` | a pass record |
| `compare <pass A> <pass B>` | the comparison (4.7) |

It is documented in `docs/guides/command-line.md`, in a section "Test runs: datasets and passes",
with the `profile-check` dataset as the worked example. The JSON shapes are in
`libs/runner/EVALUATIONS.md`.

### 4.9 MCP

`outpost-runner evaluation mcp` serves the same subcommands as MCP tools over stdio, as Mission Control
and the Observatory do: `list_datasets`, `check_dataset`, `start_pass`, `pass_status`,
`list_passes`, `show_pass`, `compare_passes`.

- Each tool calls the same function as its subcommand, so the CLI and MCP cannot drift.
- `start_pass` starts the pass detached and returns its id at once. It refuses what the CLI
  refuses.
- It uses `mcp`, pinned as in Mission Control and the Observatory (approved by the operator,
  2026-12-11).

### 4.10 The first dataset: `profile-check`

- The duck on `pollen`: challenges 1 to 5, seeds 1 to 10 (50 runs).
- The NXT and EV3 on `mujoco`: the prior-map goal through the door gap and the scene-mode goal, six
  repeats each (24 runs).
- The Track3r and Spike3r have no simulator and are not in it.

RFC-0044 uses it for the reference pass before its step 1, and the same dataset after its step 7.
For steps that change no simulated number, RFC-0044's resolved-values check is the gate, and the
pass is a smoke test and an Observatory exercise. After that, any change that can move a robot's
behaviour uses it: a Workshop proposal (RFC-0042 section 3.7), a model retune, a new learned policy.

## 5. Steps

All of these are built after phase C (the core path) and phase B2 (the commands) of the macro plan.

| Step | Changes | Validation |
| --- | --- | --- |
| 1 | The dataset format, its loader and validator (`outpost_runner`, which knows the challenges); `datasets/profile-check.json` | Unit tests: a valid file loads. Refused: an unknown key, robot, environment, challenge or scene; `real`; an environment the robot does not support; a start or goal outside its scene; a duck goal off its dock |
| 2 | The referee's and the challenge course's `--profile-version N`, passed through the host service's `up` (needs ADR-0040 amendment 1, built in phase C3) | A test: a run given version N records N's checksum as both profiles; the store's `current` is unchanged after it; a missing version is refused |
| 3 | `evaluation run`, `status`, `show`, `passes`, `compare`; the arm, the pass record, the frozen scenes, the tags | A two-item dataset (one duck seed, one NXT goal) end to end through the host service and the referee, with Mission Control not running. Both runs are tagged and the record is complete, and a pass compared with itself shows no difference. Refused: a dirty tree, a held lock, `real`. `--resume` replays only the missing item |
| 4 | The reference pass: `profile-check` on main, labelled as RFC-0044's reference | Every item recorded or listed as a simulator-health row; the scenes check passes against itself |
| 5 | `--json` on every subcommand, the guide section and `EVALUATIONS.md`; `evaluation mcp` | Each subcommand's JSON checked against `EVALUATIONS.md`'s shapes; the MCP tools tested in-process as the Observatory's are; `start_pass` refuses a held lock; `make docs-validate` |

Steps 4 and 5 are independent: the reference pass can run before the interface is documented. Each
step passes `make ci-fast` and `make check-boundaries`. The pass calls the host service and the
referee over their APIs; it does not import the host library to bring anything up.

## 6. Not in this RFC

- Mission Control. Passes do not need it: they reach the referee directly. A pass is the runner's
  record, and its runs are seen in the Observatory.
- The Observatory's pass column, filter and pass page, and its serving of pass records (and so its
  MCP reading them). These come after the reference pass, designed from what the hand comparison
  needed.
- Comparison tools beyond the Markdown table.
- Statistics beyond the rates: intervals, and the run counts a small change would need.
- Real-robot passes.
- The external evaluation harness. A pass's challenge runs can be exported to it with
  `lab-scenarios` and `evh import-run`, as today.

## 7. Open questions

1. **The pass's length.** Each placed goal restarts the simulator and the navigator: 15 to 60 s,
   read from timeouts, not measured (ADR-0040 open question 1). That is 24 LEGO goals at up to a
   minute each before they run. It will be measured in phase C.
2. What the host service gives as the build identity's `sim@` part for the `mujoco` simulator: not
   read.

## 8. History

- **Revision 1** (4949d29b, 2026-12-11), after the advisor's review: the runner owned the LEGO goal
  items and assembled their stacks itself (a host file per start, `simhost.reset`, its own
  `lab-nav-server`), as Mission Control's tests do. The operator rejected this: a LEGO robot that
  cannot be driven through Mission Control is a bug in the core path, to be fixed there, not worked
  around. That led to ADR-0040 and ADR-0041.
- **Revision 2** (this): on the core path and the new names.
  - Bring-up and placement go through the host service, and goal items straight to the referee's
    navigator API, without Mission Control. The operator decided this on 2026-12-11, so that agents
    can run passes; drafted first through Mission Control.
  - The environment is part of every item.
  - Profile arms pass through the host service's `up`.
  - The `mcp` dependency is approved.
- **Carried over from revision 1's review:**
  - F2 (LEGO runs are not repeatable);
  - F4 (tags in `goal_run.name`, the index later);
  - F5 (the arm's identity);
  - F6 (frozen scenes);
  - F7 (a pass runs from the arm's checkout);
  - F8 (the order of steps);
  - RFC-0044 review A4 (a profile arm by `--profile-version`, not by changing `current`).
- **Revision 2's review** (the advisor, 2026-12-11), applied:
  - a scene, a profile version and `referee: false` for the host service (ADR-0040 amendment 1);
  - the map per goal item;
  - the goal the pass composes;
  - the truth address for the challenge course;
  - health rows and measures for goal items;
  - the end read before the next placement;
  - the spawn pose in place of the dock.
- **Superseded:** F1. The runner no longer assembles anything: the host service brings robots up
  and places them. F3 (Mission Control out) still holds.

## Amendment 1 (2026-12-16): the minimum phase D

The operator, 2026-12-16, after the planner's reassessment of phase D against main at c53cf227
and what phase E's step 0 (the reference pass) needs. Sections 1 to 8 stand; this amendment
narrows what is built first and records four decisions. Where it differs from section 4 or 5,
the amendment is the plan for this build.

**Built already** (checked against the code on 2026-12-16):

- The duck's challenge course with `result.json`, a summary and the `no_verdict` rows
  (`libs/runner/src/outpost_runner/challenge.py`); the LEGO robots run it by scene content (W6).
- Bring-up and placement through the host service (`hostsession.py`), no host file.
- Every run records its `build`, `evaluator_profile` and `evaluator_scene` checksum
  (`remote.py`).

**Missing** (the minimum phase D builds these): the dataset file and its loader; a tag hook on
the course (`one()` passed no `run=` to `Remote`, so no run carried a `goal_run`); `evaluation run`;
`evaluation compare`.

**Found while reassessing:** the host service runs its own checkout's code (`REPO` in
`libs/simhost/src/outpost_host/drivers.py` is taken from the module's own path), so an arm in a
worktree needs its own host service. Decision 2 follows from that.

**The four decisions:**

1. The first dataset's LEGO items are challenge items (challenges 1 and 4, then 2, 3 and 5)
   through the existing course. Door-gap goal items come second.
2. A pass runs on a private host service per arm, started by `evaluation run` from the arm's checkout
   on a free port, with its own installation file and scratch folder. The operator's service on
   127.0.0.1:8050 is never used, and `evaluation run` takes the arm's robots down before it stops the
   service.
3. "Shown together" is, for now, `evaluation.json` listing its runs, each with its tag. An additive
   Observatory tag column and a `?tag=` filter come after the first reference pass.
4. "The same outcomes twice" means within a band stated beforehand for each item (the difference
   in the passed count of its seeds), not exact equality. Seeds with a thin margin are named in
   the dataset (the NXT's challenge 4 seeds 4 and 5 pass by about 7 mm), the load is recorded at
   the start and at each item, and a pass is refused above the load limit, as the nightly is.

**What the minimum builds, in order:** the dataset file, loader and validator, with
`datasets/profile-check.json` (1); the tag hook (2); the private host service (3);
`outpost-runner evaluation run` (4); `outpost-runner evaluation compare` (5).

**What stays with the course:** a pass runs each challenge item as `outpost-runner challenge` in
a child process of the runner that runs the pass, with `OUTPOST_INSTALLATION` set to the private
installation. The course and the evaluator are therefore the same code on both arms; the arm is
the host service, the registrations (the navigator's command, the profile, the models) and the
simulators it names. `evaluation.json` records both checkouts.

**Deferred, not built:** `--profile-version` through the referee and the course; `evaluation mcp`;
`--json` and `EVALUATIONS.md`; `--resume`; an Observatory pass page; frozen-scene copies; `pass check`,
`status` and `list`; goal items (the LEGO door-gap items, step 3 of section 5); and the two
reference passes (a quiet machine is needed for them).

**As built (2026-12-16, branch `phase-d`):** `outpost_runner.dataset` and
`datasets/profile-check.json` (the duck's challenges 1 to 5 over seeds 1 to 10; the NXT and the
EV3 on challenges 1 and 4 over seeds 1 to 6; the bands are provisional, stated before the first
reference pass); `challenge --tag`; `outpost_runner.privatehost` (with the scratch folder logic
moved from the Mission Control tests to `runfile.scratch`); `evaluation run`; `evaluation compare`;
`make test-evaluation`. The shapes are in `libs/runner/CONTRACT.md` and the commands in
`docs/guides/command-line.md`. Differences from the plan above:

- `evaluation run` must run under `outpost-host lock`. (It refused above a 1-minute load of 8
  until 2026-12-20; the operator dropped the limit, see the passes' paragraph below.)
- The first live pass found that `challenge --tag` was not handed to each run (a test of `one()`
  alone did not see it); `main()` is now tested too.
- Not run: the duck's items on Pollen's simulator (the operator's duck was up; nothing of Pollen
  was started), so `evaluation run` for a duck item, `outpost-host check` as the pass records it, and
  `make test-evaluation ROBOT=duck` are tested only on fixtures. The EV3 was not run either.
- What remained of phase D's minimum: the LEGO door-gap goal items (Amendment 2), and the two
  reference passes on a quiet machine (done 2026-12-18, below).

**Superseded 2026-12-20 (the operator): the load limit is gone.** `evaluation run` starts at any
load, waits for none and sets no seed aside for it; the load is still recorded (start, each item,
each run's peak) and the lag guard (`no_verdict` `lag`, `libs/runner/CONTRACT.md`) decides whether a
run has a verdict. `--load-max` and `--load-wait-s` are refused. What follows is how it was built
before.

**Reference passes, as built (2026-12-18, `6309ac75`):** decision 4's load rule was first a check
at the start of a pass. The 2026-12-17 attempt showed that was not enough: its pass B passed that
check and then ran at a load up to 27. `evaluation run` now checks the load per seed
(`libs/runner/src/outpost_runner/evaluation_load.py`):

- Before each seed it waits up to `--load-wait-s` (600) for the 1-minute load to fall under the
  limit, else the seed is `no_verdict` with reason `load`.
- It samples `/proc/loadavg` every second while the seed runs and records `load_peak` per seed and
  per item. A seed whose peak reached the limit (8) is `no_verdict` `load`; the verdict it had is
  kept as `verdict_under_load`, for reading.
- `evaluation compare` shows each item's load peak, names the seeds set aside, and checks the band over
  the seeds both passes have a verdict for.
- The grouping is coarse: a course item's seeds share one bring-up, so one peak sets aside the
  whole item (a goal item's repeats are each their own seed). A's `duck-ch1` was set aside this
  way, all ten seeds, and rerun alone.
- `evaluation compare` exits 0 when the seeds it could compare are within band, even with seeds set
  aside; the set-aside section has to be read.

The reference passes are done: two passes and the `duck-ch1` rerun, all 17 items within band. The
ids, the result and the seeds that differ are in
[RFC-0044](RFC-0044-simulator-and-real-values.md) "Step 0, the reference pass: as built".

## Amendment 2 (2026-12-16): the LEGO goal items

The operator's task for phase D's next step, after Amendment 1's decision 1 (challenge items
first, door-gap goal items second).

**What a goal item is.** One robot in MuJoCo, one goal from a placed start, `repeats` times, on a
map: the NXT and the EV3 through the apartment's door gap, the prior-map goal of
`libs/runner/tests/test_nxt_navigator_sim.py` and `test_ev3_navigator_sim.py` (the robot at
(-0.4, 2.3) facing north, the goal at (1.0, 2.0), 150 s), six repeats per arm as
[RFC-0044-PLAN](../wip/RFC-0044-PLAN.md) "Before and after runs" says. The shapes are in
`libs/runner/CONTRACT.md`.

**How the goal is given.** Through the robot's referee over the API Mission Control uses, never
 Mission Control's code: `runner.place`, `runner.status` until `placed`, `goal.start`, `goal.status`
 to an end, `runner.truth`. The `goal.start` body was composed inline in Mission Control's
 `core.py`; it is now `runfile.goalspec.start_spec`, called by Mission Control and by the pass
 (`runfile` is imported by both; the boundary table needs no change). The two are one function, so a
 field Mission Control adds reaches the pass with it. What a pass leaves out of the body is what it
 does not have: a site's seed (no objects or areas) and a robot file's or a site's guardrails. The
 goal's `done_when` is the point goal's default (`POINT_DONE_WHEN`, pinned to
 `missions.goals.DEFAULT_DONE_WHEN` by `apps/mission-control/tests/test_goals.py`) with the item's
 `within_s`. A placed start, `goal_run.name` `evaluation:<evaluation id>/<item>/<n>` and a prior map
 (the scene converted for the robot's cell and height by the runner's own converter, handed as a
 `floor_plan`) complete it.

**What the verdict is.** `pass` is reached by the simulator's truth within the profile's
`evaluator.reached_m`, not the navigator's belief; a `refused` repeat (the placement, the referee
or the navigator said no) is an outcome of its own, with its reason, since the goal at (1.0, 2.6)
is refused "no path on the map" on both robots (CORE-PATH-PLAN, Gate C). The band is on the
passed count, as for challenge items.

**Also in this step.** Challenges 2, 3 and 5 for the NXT and the EV3, seeds 1 to 6, band 1: they
passed seeds 1 and 2 on both robots (CORE-PATH-PLAN, "W7 as built"); seeds 3 to 6 have not run.
The NXT's challenge 6 seed 2 (refused, no path on the map) and challenge 21 stay out, as before.
`datasets/profile-check.json` is rev 2.

**Not covered.** A goal item for the duck (refused `cannot_place`); the real robots; a goal with a
site's seed or guardrails; the two reference passes, which need a quiet machine and the
operator's duck down.

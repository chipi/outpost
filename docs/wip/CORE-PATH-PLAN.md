# The core path: the plan to make it true and keep it written down

**Status:** Built, 2026-12-16. Workstreams C1 to C6 and W1 to W10 are built (the sections "as built"
below), the advisor's review of phase C is applied, and the machine's part of Gate C passed on
2026-12-15 ("Gate C: the runs"); the operator's goal per robot by hand is open. B2 renamed the
commands on 2026-12-16 (921c4c43, [B2-PLAN](B2-PLAN.md)): this document's sections keep the names of
their day (`lab-nav-server` is `outpost-runner referee`, `nxt-web` and `lab-gate` are
`outpost-gate`, `lego-connect` is `outpost-connect`, `sim-*` targets are `test-core-path` and its
suites; B2-PLAN's table has the full mapping). Open leftovers are in [OPEN-ITEMS](OPEN-ITEMS.md).

## Why

The operator's model of the lab (AGENTS.md, "The core model"): a library of robots, each with its
profile; one or more simulators; Mission Control drives missions with a selected robot in a
selected simulator, or on the real robot; every run lands in the Observatory. Sessions keep
designing around it (the runner driving the LEGO robots itself, values reaching code around the
profile). Two surveys and a review on 2026-12-11 found why: the path was never finished end to
end, never written down as the rule, and nothing told a new session either.

## What was found

**The seam exists; it stops short.** Mission Control gives a goal, with an optional `start_pose`,
to the robot's `lab-nav-server` over the navigator API (`apps/mission-control/src/mission_control/core.py:380`,
`apps/mission-control/CONTRACT.md:134`). `lab-nav-server` is the runner's and may import `simhost`
(`scripts/check_boundaries.py:89`; `libs/runner/src/labrunner/navapi.py:47`), but it never calls
`simhost.reset`: it takes the start pose as the navigator's belief and leaves the simulated robot
where it is. RFC-0021 (`:67-70`) has the runner reset the host per goal; `lab-challenge` does,
`lab-nav-server` does not. `simhost.reset` takes the start only from the host file
(`libs/simhost/src/simhost/nxt.py:138`, `:213`).

**Nothing brings a simulated robot up for an operator.**

- NXT: only `apps/mission-control/tests/test_nxt_navigator_sim.py` gives it a goal, after writing its
  own installation and host files, resetting the simulator, starting `lab-nav-server` and building
  Mission Control in process (`:137-175`; one leg goes through the HTTP API, `:322-354`).
- EV3: `test_ev3_navigator_sim.py` drives the navigator client directly, no Mission Control (`:167`).
- `make sim-nxt` and `make sim-ev3` drive by hand, no navigator, no goal (`Makefile:419-425`).
- The duck: its goal path through Mission Control works (`apps/mission-control/tests/sim_duck.py`,
  `make sim-duck`, with the real navigator behind `lab-nav-server`); its bring-up is a manual
  sequence.
- `simhost`'s CLI is `show`, `init`, `reset`, `down` (`libs/simhost/src/simhost/cli.py:23-34`); `init`
  writes the duck's host file only.

**One simulated robot per machine.** The installation is per robot (`robots.<name>.navigator`,
`libs/runfile/src/runfile/installation.py:8`, `:133`) and `lab-nav-server` takes one `--robot`, but
the host file is one per machine (`ROBOTICS_LAB_HOST`, `libs/simhost/src/simhost/host.py:62-63`).

**The tests' bypass is allowed by the boundary check.** `TESTS_EXTRA["mission_control"]`
(`scripts/check_boundaries.py:103`) lets Mission Control's tests import `simhost`, `labrunner` and
`duck_lab`; that is how the stack-assembling tests came to exist.

**A truth-rule hole.** The EV3's `sim.truth` is served on the gate's port
(`libs/simhost/src/simhost/ev3.py:4`, `:53`), the port the navigator's connector uses, so
`lab-nav-server`'s count of truth connections cannot see a navigator reading it.

**The documentation has no linchpin.**

- No repo `AGENTS.md` or `CLAUDE.md` before this change; the invariants were scattered.
- `docs/architecture.md` describes two paths into a run (the runner's courses; Mission Control
  through `lab-nav-server`) without ruling on them; says "the operator starts `lab-gate` and
  `lab-nav-server`" (`:249`) and nothing on who starts the simulator; is undated; its "Not yet
  generic" says no navigator has driven the NXT or EV3 (`:314`), stale since RFC-0038 step 10
  (Built 2026-12-10); it omits RFC-0040 to 0045.
- `docs/adr/INVENTORY.md` stops at RFC-0040. ADR-0027 still lists the removed `nxt-kinematic-sim`
  (`:37-39`). RFC numbers 0026, 0027 and 0029 are missing, unexplained in `docs/rfc/README.md`.
- `docs/index.md:25` and `docs/wip/README.md:15` send a new session to `HANDOVER.md` (last changed
  2026-12-08); the 2026-12-11 handover is linked from nowhere.

## What ADR-0040 decides

Each earlier decision, what it protected, and what replaces it. Recommendations from the advisor's
review; the operator decides.

1. **Placement is the runner's, through the navigator API.** A goal with a `start_pose` given to a
   `lab-nav-server` whose host has a truth makes it reset the simulator at that pose (RFC-0028's
   `reset` grows a `start`). A kind that cannot place says so and the goal is refused
   (`cannot_place`), never run from the default start. Mission Control imports nothing new; the
   navigator still gets only the goal (ADR-0022); RFC-0021's "the runner resets per goal" becomes
   true for Mission Control's goals. Cost: a LEGO reset restarts the gate, so links drop and
   reconnect (as `apps/mission-control/tests/sim_nxt.py:162-164` already handles); the ADR accepts
   that or asks the kinds for a placement without a restart.
   Rejected: a separate simulator service (it duplicates `lab-nav-server`); Mission Control
   starting `simhost` (Mission Control would name hosts and kinds, against ADR-0027 decision 1); a
   simulator-only method on the robot's gate (against ADR-0027 decision 2, and it widens the
   truth-rule hole above).
2. **Two choices, a robot then an environment** (the operator, 2026-12-11), with one installation
   entry per robot and environment underneath (a robot file binds both today, `robots.py:668-684`).
   RFC-0036's placed start stays the real robot's meaning; in a simulator, decision 1 puts the robot
   there, and a placed goal is a clean run on a fresh simulator (the operator, 2026-12-11).
3. **One bring-up command per robot and environment**, the runner's: it reads the installation and that
   robot's host file and brings the simulator, the gate or connector and `lab-nav-server` up on the
   installation's addresses, and down again. It replaces "the operator starts `lab-gate` and
   `lab-nav-server`" (`architecture.md:249`).
4. **A host file per robot:** `robots.<name>.host` in the installation, so several simulated robots
   run on one machine. `ROBOTICS_LAB_HOST` stays as the default for one.
5. **The runner's batch courses stay** as the evaluator's path to the same navigator (a batch needs
   no operator app), but use the same bring-up and placement functions, not their own.
6. **The tests use the standard path.** `TESTS_EXTRA["mission_control"]` narrows to `runfile` and
   `observatory` once the LEGO and duck tests run through bring-up, Mission Control's API and the
   Observatory's API.
7. **No simulator-only method on a robot's gate port.** The EV3's `sim.truth` moves off it.
8. **What stays:** the truth rule; Mission Control never imports `simhost` or the runner.

## The workstreams, in order

### A. The agent entry point (done)

`AGENTS.md` (the core model as ground truth, the invariants with their checks, the known gaps,
where to look) and `CLAUDE.md` (imports it). Modelled on the homelab, flotilla, podcast and orrery
repos. **Validation:** `make docs-lint`.

### C1. The failing test, now

Revised 2026-12-11 for ADR-0040 decision 11 and amendment 1 (the host service) and ADR-0041's
names.

One test, `apps/mission-control/tests/test_core_path.py`, run by `make test-core-path ROBOT=<robot>
ENV=<environment>` under the simulator lock. It is parameterised by robot and environment: the NXT
on `mujoco`, the EV3 on `mujoco`, the duck on `pollen`. It is shaped like an operator's session,
each stage its own check:

1. **Inputs:**
   - What the test starts: a scratch installation that names the robot and the host service's
     address; the host service (`outpost-host serve`); Mission Control (`mission-control serve`);
     the Observatory (`observatory serve`). These are the processes an operator starts.
   - The test never starts a gate, a connector, a referee or a simulator, and never writes a host
     file.
   - It speaks only HTTP: the host service's API, Mission Control's API, the Observatory's API.
   - A check that the test module imports none of `outpost_host`, `outpost_runner`,
     `outpost_connect` or `duck`.
2. **Bring-up:** Mission Control lists the robot's environments from the host service. Asking for
   the environment brings it up (`POST /up`), and Mission Control reports it up.
3. **Placement:** a goal given through Mission Control's API with a `start_pose` that differs from
   the environment's spawn pose. The simulator's truth pose equals the goal's start before the
   robot moves.
   - The NXT: spawn `(0, 2.3, π/2)`, goal `start_pose` `(-0.4, 2.3, π/2)`, the first truth within
     0.05 m of `(-0.4, 2.3)`. Today it is 0.40 m off.
   - The duck: a `start_pose` away from the spawn pose is refused `cannot_place`. Today the run is
     `running`.
4. **The run:** listed by the Observatory's API, with a verdict.
5. **Down:** `POST /down`; the host service's `status` says the robot is down, and the lock is free.

The host service's HTTP API (decision 11 and amendment 1), on port 8050, loopback by default:

| Method | Path | Body | Answer |
| --- | --- | --- | --- |
| GET | `/environments` | | each robot and environment, whether up; an up one's addresses |
| POST | `/up` | `{robot, environment, scene?, profile_version?, referee?}` | at once, `{state: starting}`; poll `/status` |
| POST | `/down` | `{robot, force?}` | at once |
| POST | `/place` | `{robot, start?, scene?, force?}` | at once; poll `/status` |
| GET | `/status` | | per robot: `down`, `starting`, `up`, `placing`, `failed` with its reason; who holds the lock |

Committed failing. It fails first because there is no host service.

### B. ADR-0040 and `architecture.md` as the technical authority

- ADR-0040 as above; the advisor reviews it against the code, the operator accepts it.
- `docs/architecture.md` becomes the one map: a header with its date and "current as of" commit;
  a section "The core path" with an owner table (bring-up, selection, placement, the run to the
  Observatory; the ADR or RFC behind each row); a "Known gaps" list that AGENTS.md links instead of
  repeating; `:249` and `:308-331` brought up to date.
- **Validation:** `make docs-validate`.

### C2. The fix, all three robots

First the LEGO robots made one approach (ADR-0040 decision 10): one LEGO-on-MuJoCo host kind with
the gate program and model as parameters, one truth port off the gate for both, one Mission Control
adapter for a LEGO gate. Validated by the existing NXT and EV3 tests unchanged in outcome, before
the tests themselves move.

Then, in the macro plan's order:

- C3: the host service, with the lock in the library;
- C4: placement in the referee, through the host service;
- C5: Mission Control's environments from the host services;
- C6: the tests on the core path.

The installation absorbs the host file. The stack-assembling tests (`test_nxt_navigator_sim.py`,
`test_ev3_navigator_sim.py`, `sim_duck.py`'s own assembly) are replaced by C1's path or moved to
the runner's tests; `TESTS_EXTRA["mission_control"]` narrowed. The runner's courses switched to
the same bring-up and placement.

- **Validation:** C1 passes for the three entries; `make check-boundaries` with the narrowed table;
  `make test-control test-simhost-nxt test-lego-connector test-duck`; for each entry one goal
  given by hand from Mission Control's page and its run opened in the Observatory;
  `lab-challenge` on a few seeds before and after, same outcomes.

### E. Documentation, alongside

- `docs/index.md:25` and `docs/wip/README.md:15` point to the newest handover; `HANDOVER.md` marked
  as history.
- `docs/adr/INVENTORY.md` brought up to RFC-0045.
- ADR-0027's kind list marked against ADR-0039.
- The missing RFC numbers explained in `docs/rfc/README.md`.
- **Validation:** `make docs-validate`.

### F. Then RFC-0045 and RFC-0044

RFC-0045 (test runs) rewritten on the core path: every item a mission given to Mission Control for
a robot and environment, with its start placed by decision 1; `lab-pass` a client of Mission
Control's API and the bring-up command. Its uncommitted edits are superseded. Then RFC-0044's
reference pass.

## What the operator decides

- ADR-0040, after the advisor's review; decision 2 (the selection unit) in particular.

## Not covered

- The real robots on the core path (bring-up on the brick, placement by hand): named in ADR-0040,
  not built here.
- Whether Pollen's simulator can place the duck away from its dock: not checked; decision 1 refuses
  a goal it cannot place.
- A status-word sweep over every RFC: dropped; it prevents no drift.

## C3 as built (2026-12-12)

The host service is `libs/simhost` (`outpost-host serve`, `libs/simhost/README.md`); the lock is
`outpost_host.lock`; the installation has `environments` and `simulators`.

Where the old host file's values come from (the advisor, Fable 5.1, reviewed these):

- **State folder:** per entry, `<installation.state>/host/<robot>-<environment>/`; an installation
  with no `state` refuses `up`.
- **Ports:** free ones picked at `up`, reported by `/environments`. The duck's body server port is
  passed to duck-sim as `DUCK_SIM_PORT`, its folder as `DUCK_SIM_STATE` (the script reads both), so
  two entries do not collide.
- **Project paths:** the repository `outpost_host` sits in (an editable install; otherwise `up`
  fails naming the path it computed).
- **Gate program:** `backend` in the robot's `robot.json`, refused if not `nxt-web` or `ev3-gate`.
  No new key in `registration.json`.
- **Connector geometry:** measured by the running simulator; a connector block may leave it out.
  Its profile is `registry.profile_file` or the stored `profile_version`; no robot file.
- **Machine settings:** the installation key `simulators`, one object per simulator name:
  `{"pollen": {"microduck", "microduck_rl", "cargo_bin"?}}`. `runfile.installation` checks the
  shape only; the pollen driver checks the keys at `up`. Rejected: an environment variable, and
  reading the old host file. This key is beyond amendment 2's list of entry keys (it is a
  top-level key, not an entry's); the operator should confirm it.
- **Referee:** still reads a host file; the service writes the kind's, generated, into the entry's
  folder and passes it (`--host`, `--robot-socket`). C4 removes this.
- **HELD:** read, never set; the library strips it from the daemons it starts.

Left: the gate, truth and referee are loopback only (no token for them); the pollen driver is not
run; `outpost-host up` and `down` as command-line clients; the referee's scene id for a scene sent
by content; adopting processes left by a service that died.

## C4 as built (2026-12-12)

Placement is the referee's `runner.place`, asked of the host service (`libs/runner/CONTRACT.md`,
`apps/mission-control/CONTRACT.md`).

Interface choices the ADR left open:

- **Order:** the referee asks the host service first and stops its navigator after the `202`, so a
  refusal (`cannot_place`) stops nothing and the restart and the navigator's stop overlap.
- **`placement`:** `{state, pose, truth_pose, reason, code}`; `reason` is `<code>: <why>`, so a
  run's reason starts with `cannot_place`. Null until the first `runner.place`.
- **While placing:** every other method answers `{error: {code: "placing"}}` as a result, the way
  `goal.start` already answers a refusal; `runner.status` and `runner.place` answer.
- **Hand-over:** `lab-nav-server --host-service URL`, given by `outpost-host serve` (with
  `OUTPOST_HOST_TOKEN` when set). A referee without it fails a placement `no_host_service`.
- **Mission Control:** only a navigator that has `place` (the client of a referee) queues a run
  with a start pose; the fake's own navigator sets the robot down as before. The run's
  `placement` is a column (store version 7). A simulated robot whose navigator places never sets
  its dock from its own pose: from a placed start, once placed.
- **Fixed on the way:** `runner.status`'s `last_goal.state` was null while a goal ran, so the host
  service's `goal_running` refusal could not fire; it reads `running` now.

Left: the referee still reads the generated host file (its truth address is not taken from
`/environments`: a `place` keeps the ports, so it stays true); the duck refuses any start, its
dock's included; the stack-assembling tests keep a stand-in host service (C6); the page does not
show `queued` or `placement` (C5).

## C5 as built (2026-12-12)

Mission Control's environments (`apps/mission-control/CONTRACT.md`, "Environments").

Interface choices the ADR left open:

- **The robot's id is its registered name.** A robot that has `environments` entries gets no robot
  file: `environments.robot_configs` makes its configuration (id and `robot` the registered name,
  the adapter from `backend` in its `robot.json`: `nxt-web` and `ev3-gate` are `lego`, `robotd` the
  duck's). A robot file that points at the same robot is refused at start. A robot with no entries
  keeps its file, so the fake (the deployed stack's `robots.example`), the real duck and the real
  bricks are as before.
- **The choice of environment is Mission Control's, in memory:** `POST /robots/{id}/environment
  {environment, up?}` chooses and, unless `up` is false, asks the host service for `/up`; answered
  `202` at once. The page's chooser sends `up: false`, and Bring up sends `up: true`. The chosen is
  the one a host service has up, else the first entry, until chosen; it is not kept across a restart.
- **Addresses are the host service's, read at use** (kept 1 s): the gate (`gate`) and the navigator
  (`referee`) of the chosen environment while it is `up` or `placing` (the service says `up: false`
  while it restarts the simulator; Mission Control keeps the addresses it saw). The adapters take a
  function where they took an address (`NavigatorClient`, `RemoteGate`); an environment that is not
  up is an offline robot whose reason says so. The service's `truth` address is not used.
- **The profile's variant follows the choice** (a simulator `sim`, `real` real), and a `real`
  entry's runs stay refused (no `allow_real_runs` without a robot file). Nothing real is run.
- **Rule 1:** an adapter block that names `full_speed_mps` or `full_turn_rps` for a robot that has a
  profile is refused (the speeds are the profile's `locomotion`). `robots.ev3-mujoco`,
  `robots.nxt-registered` and the robot-file path of the registered NXT and EV3 in simulators are
  gone; `robots.nxt`, `robots.ev3` (files that hold the robot itself, no profile) keep theirs.
- **The duck's driver** takes a start equal to the entry's `spawn` (the dock, within the EV3's
  3 mm and 1 mrad) as a restart at the dock, and refuses another `cannot_place`.
- **The stack-assembling tests** (`test_nxt_navigator_sim.py`, `test_floor_plan_sim.py`,
  `test_ev3_*`, `sim_nxt.py`, `sim_ev3.py`, the page tests) build their pointer robot file in code
  (`tests/common.py: pointer`) and keep their own installation's `connections` and `navigator`;
  C6 replaces them with the core path.
- **`tests/test_core_path.py`:** the goal's `start_pose` is `{x, y, yaw}`, as Mission Control's API
  takes it (a list is a 422 there), not C1's list.

Left: the duck is not run through the host service here; `robots.sim/duck-sim.json` stays for
`tests/sim_deployed.py` and `test_robotfile.py` (a duck behind the installation's `robots.duck.gate`
and `.navigator`, no entries); a `down` from Mission Control; the choice kept across a restart; the
stack-assembling tests (C6).

## C6 as built (2026-12-12)

The tests are on the core path; the runner's batch courses go through the host service.

- **The duck, run for real.** `make test-core-path ROBOT=duck ENV=pollen` passes all five stages
  through Pollen's driver. The scratch installation names `simulators.pollen` (read, never
  written, from the operator's host file) and an entry with no scene and the dock `[0, 0, 0]` as
  its spawn. Stage 3 is decision 3 as amended: a start 0.5 m from the dock is refused
  `cannot_place`; the same goal from the dock is placed (a restart) and runs to a verdict. The C1
  test said only the refusal; the goal from the dock is added. The duck's `place` kept a new
  truth port at every restart, and duck-sim stops what its pid file names only for the port it
  is told: each restart left a simulator running (twelve found after the first runs, stopped by
  pid). A `place` keeps the port now.
- **`tests/corepath.py`** is the shared module (`Stack`: the three programs over a scratch
  installation, bring-up through Mission Control, `place`, the truth at the address
  `/environments` gives, the referee's socket). `test_core_path`, `sim_duck`, `sim_nxt`,
  `sim_ev3`, `sim_core_goals`, `sim_savemap` and `test_floor_plan_sim` use it and import none of
  `outpost_host`, `outpost_runner`, `outpost_connect`, `duck`, `nxt_lab`.
- **Moved to the runner:** `test_nxt_navigator_sim.py` and `test_ev3_navigator_sim.py` are
  `libs/runner/tests/` now (`make test-runner-sim`, in `ci-fast`): the referee and the navigator
  on MuJoCo, judged by the truth, with no Mission Control. What went through Mission Control's
  API in them is `tests/sim_core_goals.py` (`make sim-core-goals ROBOT= ENV=`, not in CI).
- **The boundary:** `TESTS_EXTRA["mission_control"]` is `{runfile, observatory}`;
  `apps/mission-control/pyproject.toml` lost `outpost-runner`, `outpost-host` and `worldmodel`
  (the lock too). The adapter tests that held the runner's gate proxy in-process
  (`test_adapter_contract`, `test_duck_adapter`, `test_duck_real`) start `lab-gate` as a program
  (`common.GateProcess`); two cross-checks against `lab-link` in `test_duck_real` became literals,
  and the runner's `test_link.py` holds the same three forwards.
- **`sim_deployed.py` and `robots.sim/duck-sim.json` stay.** The deployed container reaches the duck's
  gate by a folder `scripts/deploy.py` mounts (the installation's `robots.duck.gate`); the host
  service's gate socket is in its own state folder, which is not mounted: the deployment is a gap
  of the core path, and a duck robot file with no `environments` entry is still the way a
  deployment names one. `sim_deployed.py` now starts `lab-gate` and `lab-nav-server` as programs
  (no import) and was not run: Docker is the operator's. `test_robotfile.py` and the duck's
  `test_profile.py` read the file.
- **The courses.** `lab-challenge`, `lab-evaluate`, `lab-go` and `lab-explore` have
  `--host-service` and `--environment` and no `--host`: `outpost_runner.hostsession` brings the
  robot up (`up {robot, environment, scene, referee: false}`), restarts it per seed
  (`place {robot, scene}`), and reads the simulator host from `/environments` (`host_json`, parsed
  by `outpost_host.parse`). The Pollen driver takes a scene with its `floors` (the challenge
  scenes send them, `outpost_runner.scene.scene_content`), or a stored scene without them: it
  makes them from the bounds less each drop (`drivers._floors_of`, 3e1c2223; the apartment gives
  Pollen's own four slabs). The duck's `pollen` entry names the apartment since 2026-12-21: brought
  up through the host service, the duck stood at its dock (trunk 0.116 m, tilt 2 degrees, read from
  the body server's truth). The referee reads its host
  from `/environments` too (`lab-nav-server --host-service`, no `--host`), and again after a
  placement. The generated host file is not written.
- **Interface choices:** `/environments` carries `host_json` for an entry whose simulator is up,
  from before the referee answers (`up: false` until it does); a goal placed through the referee
  is the only way to a clean start (`sim_duck`'s `need_clean` is "give the next goal a start at
  the dock").

### Gate C: the challenge courses before and after

`lab-challenge 1` and `lab-challenge 4`, seeds 1 to 5, `--depth-impairment` as in the batch
skill, on the duck, at `0bdac141` (a detached worktree, own syncs) and at this tree. The NXT and
the EV3 cannot run the challenge course at either commit (no depth camera), so the comparison is
the duck's.

| Seed | Ch 1 before: error m / clearance m | Ch 1 after | Ch 4 before | Ch 4 after |
| --- | --- | --- | --- | --- |
| 1 | reached 0.106 / 0.286 | reached 0.082 / 0.273 | reached 0.109 / 0.220 | reached 0.143 / 0.281 |
| 2 | reached 0.146 / 0.268 | reached 0.099 / 0.249 | reached 0.120 / 0.209 | reached 0.107 / 0.200 |
| 3 | reached 0.143 / 0.292 | reached 0.087 / 0.319 | reached 0.132 / 0.251 | reached 0.125 / 0.157 |
| 4 | reached 0.095 / 0.232 | reached 0.123 / 0.260 | reached 0.120 / 0.227 | reached 0.088 / 0.300 |
| 5 | reached 0.085 / 0.256 | reached 0.120 / 0.277 | reached 0.138 / 0.167 | reached 0.154 / 0.218 |

Both sides 5 of 5 passed on both courses (4.4 and 5.5 min before; 4.3 and 5.2 min after). Every
error is within 0.16 m, the reached radius. The differences between the sides (up to 0.05 m in
error and clearance) are the duck's gait and Pollen's physics, which are not repeatable between
two starts of the simulator: the seed fixes the scene, not the walk. What the comparison needed
and the Observatory could not show: a run's wall-clock load (the control loop's rate), which
decides the unhealthy-robot guardrail on a loaded machine.

### Gate C: the LEGO goal set before and after (2026-12-13)

The same five goals for `nxt-shooterbot` and `ev3-base` on MuJoCo in the apartment (scene
mode, `done_when.within_s` 150), at `0bdac141` (a detached worktree, its own syncs and meshes)
and at this tree. At `0bdac141` there was no host service: each goal had its own host file and
`simhost` reset at the goal's start, `lab-nav-server` started by hand, and `goal.start` sent to
it through the duck's client (the stack of that commit's own `test_*_navigator_sim.py`). At this
tree the host service brings the robot up and Mission Control's `POST /goal-runs` carries the
goal, the referee places the robot first. Each cell: the simulator's truth at the end
against the goal in m, then the span of the referee's truth log in s (it includes the robot
standing still before it moves).

| Goal | NXT before | NXT after | EV3 before | EV3 after |
| --- | --- | --- | --- | --- |
| G1 (0, 2.3) to (1.0, 2.3) | 0.048 / 12.7 | 0.067 / 12.1 | 0.089 / 9.7 | 0.083 / 7.5 |
| G2 (-0.4, 2.3) to (1.0, 2.0) | 0.114 / 11.3 | 0.083 / 10.7 | 0.024 / 8.1 | 0.082 / 11.7 |
| G3 (0, 2.3) to (1.0, 2.6) | 1.044 / 0.4 | 1.044 / 0.4 | 1.044 / 0.4 | 1.044 / 0.4 |
| G4 (-0.4, 2.3) to (1.0, 2.3) | 0.084 / 11.5 | 0.091 / 11.3 | 0.045 / 13.3 | 0.027 / 10.7 |
| G5 (0, 2.3) to (0.9, 2.0) | 0.080 / 9.7 | 0.084 / 9.3 | 0.034 / 8.7 | 0.026 / 8.7 |

Outcomes are the same on both sides for both robots: four goals reached, and the goal at (1.0,
2.6) refused by the navigator with "no path on the map" in 0.4 s each time, so it is a
fixed refusal, not a regression. Final errors are within 0.115 m before and after (the
profiles' reached radius is larger); times differ by up to 4 s on the same goal between two
starts of the simulator, in both directions (NXT G1 12.7 against 12.1 s, EV3 G2 8.1 against
11.7 s, EV3 G4 13.3 against 10.7 s). One run per cell: no spread is known, so a difference of a
few seconds is not read as a change. Not compared: the duck's goal path (the challenge table
above), the LEGO courses (no depth camera), a loaded machine.

### The takeover list (hardening, after C6)

C6 had the host service start every gate with an empty takeover list and rewrote the takeover
scenarios to expect the refusal: Mission Control's `POST /robots/{r}/lock/takeover` from
`operator-laptop` was refused 403, a regression of what the operator's laptop could do. Decision:
the list is the installation's, per `environments` entry (`"takeover": ["operator-laptop"]`),
like the scene and the spawn: who may take a robot over is this machine's policy, not the
robot's, so the profile's `control.takeover` stays empty. The host service writes `takeover.txt`
in the entry's folder at `up` and gives it to the gate: nxt-web `--takeover-names`, the EV3's
`ev3_sim.py --takeover` per name, the duck's `lab-gate --takeover-names`. Mission Control adds
the entries' names to the robot's own list, so `POST /tokens` still refuses a token for a name
that may take a lock. `sim_duck` and `sim_nxt` check again that the takeover interrupts the run,
the robot stood still and the operator holds it (`corepath.TAKEOVER` is the test installation's
list).

### What C6 dropped, restored in the hardening pass, and what is not

C6 dropped these; the hardening pass restored each on the core path, or says why it cannot be.

- `sim_duck --no-truth` and `--rtf-low`: restored. The installation entry has `referee`
  (`{"truth": false, "rtf_low": 1.5}`): the host service starts `lab-nav-server` with
  `--no-truth` (the same duck host with no truth port, `navapi.blind`) and `--rtf-low`. Machine
  policy, like `takeover`: an operator on a slow machine sets `rtf_low`, a rehearsal of the
  real robot's blind path sets `truth: false`. The test brings the stack up with the entry
  (`Stack(entry={"referee": ...})`) and runs the old scenarios (`notruth`: the calibration with
  the tape, the unenforced guardrails, the robot's own drop check; `rtflow`).
- The gate's jsonl log check: restored. The host service starts `lab-gate` with `--log
  <entry folder>/gate.jsonl`; `sim_duck` reads it at the end ("the other-doors watch fired
  nothing").
- The in-process event bus check: it reads `/events/recent` over HTTP, which is what a client
  sees (the `--profile` alarm-feed check does).
- The simfirst stand-ins: the rule is not testable live through the core path, for this reason.
  The stand-in was a robot file `duck-standin` (`robot: duck`, the fake adapter with
  `allow_real_runs`) beside the simulated duck. A robot that has installation entries must have
  no robot file (`environments.robot_configs`: "a robot file points at a robot that has
  entries", ADR-0040 decision 4), and `allow_real_runs` is the robot file's key, so
  `real_run_refusal` ends any run on target `real` before the rehearsal is looked at. The rule
  (refused before a rehearsal, allowed after, refused again when the goal is edited, the
  simulated robot cannot rehearse itself) stays in `tests/test_sim_first.py`, in `make
  test-control`, with the fake robot. The live parts that remain are in `sim_duck`'s `clock`
  scenario: the flagged goal runs in the simulator and ends as expected, with its clock, and
  the duck's own run on target `real` is refused.
- `sim_nxt`: restored "the Observatory serves this test's data folder" (its health names the
  folder, and the session's run is a directory of it) and the engine name in the link detail
  (Mission Control's `GET /robots/{id}/facts`: `simulated`, engine `mujoco`, `link_detail`
  "mujoco simulator, world apartment").
- `test_floor_plan_sim`: the runner's truth guard cannot be imported (a test of Mission Control
  imports only `runfile` and `observatory`), so its two rules are computed from the scene and the
  profile in the test: no point of the truth's track within the footprint radius of a box the
  robot could touch, and none within the drop margin of the stairs. The "navigator is up",
  "simulator stands at the start" and "Mission Control sees the NXT online" checks are the
  bring-up's and the placement stage's now.
- `lab-challenge` at `0bdac141` passes neither state folder nor port to duck-sim, so the baseline
  run stopped the operator's own duck simulator on port 7801 (its `body_server` and daemons; the
  `mapd` that survived is not mine). The baseline script sets `DUCK_SIM_STATE` and
  `DUCK_SIM_PORT` after that. Two more were found by the way: the machine was loaded (load
  average 12 to 31 from other work) and the duck's `robotd` control loop fell under its health
  floor in three of the five `sim_duck` runs, which breaks a guardrail (`robot_unhealthy`, the
  state stream silent) in whichever scenario was running: each scenario that failed so passes
  alone.

### Hardening: the speed scenario, and what is still open (2026-12-13)

`sim_duck`'s speed scenario failed in the baseline and in one full run at load 1.5 to 2. From the
runs' logs, three separate causes, each seen:

- **The duck's stand-up heading.** A goal's start pose is the operator's word: the navigator is
  told yaw 0 and frames its map by it, while Pollen's restart leaves the duck facing 0.02 to
  0.29 rad off the dock's yaw (placements seen: 0.019, 0.063, 0.074, 0.218, 0.287). The goal
  (1.5, 0.5) then lands up to 0.4 m from its place: the failing full run's capped run stood at
  0.218 rad and was refused `no path on the map`. The scenario now restarts through the host
  service until the duck stands within 0.05 rad (`stand_up_straight`). That was a test patch for a
  core-path bug (ADR-0040 decision 3: with a placement the start pose is the truth at the start),
  and is gone: the duck's host driver (`outpost_host.drivers.Pollen._stand_up`) reads the truth
  after each restart and restarts again, up to `STAND_TRIES` (12 since W7, 6 before) times, until
  it reads within `STAND_TOL` of the entry's spawn (0.10 m, 0.10 m, 0.05 rad; the stand-up always
  leaves x about 0.05 m ahead), else the up or placement fails saying the pose it read. Every duck
  scenario and every placed goal gets the invariant. Unit-tested with a fake truth in
  `test_service.py`.
- **A marginal doorway.** With the yaw straight, one run was refused `no room to turn` at
  (0.71, 0.47): room 0.146 m against the navigator's 0.15 m floor, in the 0.5 m gap beside the
  cabinet that goal crosses. The scenario's goal is now up the corridor, (0, 1.5).
- **A cap equal to the caution pace.** The cap 0.2 m/s is the caution pace; it slows a run only
  where the navigator would cruise at 0.3. One run walked at caution throughout: peaks 0.110 and
  0.109 m/s, both reached. The scenario reads each tick's `requested.vx` and walks the uncapped
  run again (up to 3 times) if it never asked for more than the cap, and checks that no tick of
  the capped run was sent more than the cap.

After: 7 of 7 runs of the scenario alone and one full `make sim-duck` (84 PASS, EXIT 0, load
3.5). Not covered: the full run's first failing check was reproduced only as the stand-up yaw
and the room margin above; no run was done above load 8 (the control loop's 45 Hz floor is
untouched).

Diagnosed, 2026-12-13:

- **`sim_nxt`'s `link_lost` and `RemoteDisconnected`.** Reproduced on demand: with 28 busy loops of
  ours added (load 34 on 32 cores) one `sim-nxt --keep` run failed the same two ways (the wall
  check's "worst alarm" was `link_lost`; the takeover check lost a request). Mission Control calls
  the robot online while its last answer is under `online_after_s` old: 2.0 s for the NXT
  (`max(2.0, 3 / state_hz)`, `state_hz` 2), 4 missed polls; the alarm is raised on the change
  from online to offline. The processes' logs keep no timestamps, so which process stalled is
  not shown; the bound is a liveness rule, not a robot value, and is right for a robot that
  answers; I left it. With the machine at 3 to 5 the scenario passed 15 of 15 times; the two
  failures at load 8 to 12 coincided with other users' browsers and builds on the machine.
- **`sim_duck`'s "every tick paired".** The runner pairs a tick with the truth sample nearest it,
  at most 0.1 s away (`truthcopy.MAX_GAP_NS`: 2 cm at 0.2 m/s), sampled at 20 Hz. In 17 duck
  runs the largest gap was 24.8 to 25.3 ms in 16 and 49 ms in one; the failing run had 92 ms
  seen and 2 of 297 ticks past 100 ms, at load 7.9. So the sampler thread of the referee stalled
  more than 100 ms twice; its reads were not timed, so whether it was the machine or the
  referee's own threads is not shown. The threshold is physical and is unchanged.

Final gates, on 0e7ba818 (run in one go, 2026-12-13 08:47 to 10:26): `make ci` EXIT 0 (332 PASS);
`make test-control-page` 3 times EXIT 0 (20 PASS each); `sim-nxt` 53, `sim-ev3` 33,
`sim-savemap` 29, `sim-duck` full 84 PASS (all EXIT 0; sim-duck started at load 7.96 and ended
at 8.13, other users' load rose in between); `test-core-path` nxt-shooterbot/mujoco 16,
ev3-base/mujoco 16, duck/pollen 18; `sim-core-goals` both LEGO robots 20 each; `test-deploy`,
`check-boundaries`, `docs-validate` EXIT 0.

## C2's consolidations 2 and 6 as built (2026-12-13, W2)

The gate programs' one server and the MuJoCo world as a library: b0987c0a (the world), 3e18d417
(the gate server), 32eeb5c1 (`nxt_lab` gone). C2 (decision 10) built the host kind and left these
two, with `nxt_lab` neither split nor renamed.

**The MuJoCo world is `libs/mujoco` (`outpost_mujoco`), not part of the host library.**
`outpost_host` is standard library only and starts the simulator as a process in another venv
(`project`'s); `MjWorld` imports `mujoco` and `numpy` at import time, so putting it there would make
every user of the host service install the physics. The boundary table gives the new unit `runfile`
only (the scene reader); MuJoCo is the library's optional extra, so a Pi on a real robot imports
`WorldParams` without it. nxt-web `--sim` and `ev3_sim_mujoco.py` import it, and the EV3's simulator
still runs in nxt-web's venv (its `mujoco` extra now forwards to the library's), so the host's
`project` entries are unchanged. Its four tests moved with it to `make test-mujoco` (in `ci-fast`).

**The gate server is `libs/gateserver` (`outpost_gate`).** One module, `core.py`: the lease (the
lock of nxt-web, which the EV3's gate had re-written), `hello` and the `gate.*` methods, the
JSON-RPC newline protocol and its error table, the socket server and its connection handler. It
imports only the standard library and takes no part in robotgate's rules, which stay the clients'
(phase F's consolidation 5).

| Piece | `outpost_gate.core` | nxt-web (`outpost_brick.gate`, `web`) | EV3 gate (`ev3_gate.py`) |
| --- | --- | --- | --- |
| Lease, takeover list, STOP latch, a connection's end | `Lease` | one `Lease`; the page's `/api/lock` uses the same one | one `Lease`, sharing the gate's mutex with the motors |
| `hello`, `gate.*` | `hello`, `gate_method` | calls them, logs the lock events | calls them |
| Newline protocol, error table, server | `answer`, `Handler`, `Server` | `Server`, then `attach(Gate)` | `Server(host, port, gate)` |
| Takeover names | `names.load_names` (not on the brick) | `--takeover-names` file | `--takeover` flags |
| `robot.*` methods | none | `Gate` over the Controller | `Gate` |
| Deadman and range stop | none | the brick's `robotd` (0.5 s) and the Controller's watchdog (0.6 s) | the gate's own watchdog: 0.6 s, 15 cm |
| Truth, page, recorder | none | `--truth-port`, the page, the recorder | `ev3_sim.py`'s truth port |

**The brick keeps no copy of its own: it carries a vendored one.** From the code: the shared part
needed only `collections`, `json`, `os`, `socketserver`, `threading` and `time`; what stood in its
way was the lock's `secrets`, its `Path | None` annotation and f-strings, all rewritten, so
`core.py` is Python 3.5 clean and `test_py35_syntax.py` holds it to that. The brick runs one file
and has no pip, so the library cannot be imported there. `ev3_gate.py` therefore carries `core.py`,
from its first `import` to the end, between `# BEGIN outpost_gate.core` and `# END
outpost_gate.core`. `apps/ev3-gate/vendor_gate.py` writes the block; `tests/test_vendored_gate.py`
fails if the block and the library's file differ by one byte, or if the library imports anything of
the lab's. A copy that a deploy step generated was rejected: nothing deploys the file today (it is
copied by hand), so a generating step is one an operator could skip, while the file with its copy
inside is what is copied. The EV3 mutants (`make test-ev3-mutants`) were re-anchored to the new
text, none rewritten to expect other behaviour, and two were added (the lease that never expires;
the copy that drifts): 27 mutants, all killed.

**`nxt_lab` is `outpost_brick`, in `apps/nxt-web`.** The operator's choice was open between
`robots/nxt-shooterbot/` and a robot-neutral package of the app. The host's `project` entries (the
installation, the operator's file) name `apps/nxt-web` and the host validates that path
(`host.py:249`), so moving the app would move the operator's venv; the package therefore stays and
carries no robot's name or "lab". The distribution is `nxt-web`.

**Left by name, for B2 (commands and variables):** the `nxt-web` command and folder, the Docker
image tag `nxt-lab-nbc` (`scripts/nxc.sh`) and `NXT_LAB_DATA`. The two profiles' "measured" texts
said `nxt_lab.world` (they fed the checksum; W8 corrected them with a new profile version, 0daa7c81),
and `libs/runfile`'s NXT adapter reads `nxt_lab.run` from the metadata of runs already recorded
(history, not changed).

**Validation, on 32eeb5c1 (2026-12-13), all EXIT 0:** `make ci` 336 PASS (334 before: one more
for `test_lease.py`, one for `test_vendored_gate.py`; the four MuJoCo tests moved, none added);
`make test-ev3-mutants` 27 mutants, all killed; `sim-nxt` 53; `sim-ev3` 33; `test-core-path`
nxt-shooterbot/mujoco 17 and ev3-base/mujoco 17; `sim-core-goals` 20 for each; `check-boundaries`;
`docs-validate`. A grep for `nxt_lab` finds only these documents' history, recorded runs, the NXT
adapter's read of their metadata and the two profiles' texts.

Two runs failed once and passed on every rerun, both in the classes OPEN-ITEMS section 4 lists, and
neither traced: `test-core-path` nxt-shooterbot/mujoco, right after `make ci`'s Docker work (load 6),
failed stage 5 (`/down` refused, 409 `goal_running`, the run listed `live` in the Observatory); it
passed 3 of 3 afterwards at load 5 to 6. `test-control-page` failed `test_page_review` ("Response
has been disposed") once, after the same run's other 79 checks; it passed 3 of 3 afterwards at load
7 to 9. The first I could not explain: the state folder was removed with the run, and the logs keep
no timestamps (W7 is where that goes).

## W3 as built (2026-12-13)

The host file and the old variables are gone from the repository: edf22b68 (the sim-run skill,
`host-setup`, `host-check`, the machine's steps), 788d0400 (the host file's parser, the clients, the
lock), 8e0e90bd (`outpost_brick`). The operator's go was given 2026-12-13; this machine's
installation and `host.json` are not touched by it: `docs/wip/W3-MACHINE-STEPS.md` is what the
coordinator applies.

**Where the host file's jobs went.**

| The host file's job | Now |
| --- | --- |
| The duck's simulator and its sockets for a tool | `outpost_host.running(robot)`: the host the service says is up (`/environments`, `host_json`); `HostError` says no service answered or nothing is up |
| The referee's host | `lab-nav-server --host-service URL` (the service that started it, else the installation's entry, else `127.0.0.1:8050`); `--host` is gone |
| `lab-gate`'s default sockets | the same `running()`; `--host-service` names the service |
| A test that wrote a host file | the runner's NXT and EV3 simulator tests and `test_no_navigator` stand a host service in (`libs/runner/tests/hostservice.py`: `GET /environments` with the description's `host_json`, `/status`, `/place`); a test of a fake kind parses a description it holds |
| `outpost-host init/show/reset/down` | `outpost-host up\|down\|place\|status\|environments` call the service; there is no command that starts a simulator without it |
| `scripts/sim-lock` | `outpost-host lock [--timeout S] [--path] -- COMMAND` (below) |
| `scripts/host-setup`, `host-check`, the preflight | read `simulators.pollen` and the duck's `environments` entry from the installation; `host-setup` prints the JSON to add and never writes the installation |

`outpost_host.parse(dict, source)` stays: it is how a description is read, and the service's rows
carry one. What went is the file: `load`, `where`, `ENV`, `DEFAULT`.

**The lock.** `scripts/sim-lock` is retired, and `outpost-host lock -- COMMAND` replaces it as the
tiny wrapper (the one the brief allowed), because Make's recipes and a person's command need a
shell-level wrapper; it is `lock.run`, the library's own `_flock`, then `exec`, so the command's
status and signals are its own and the holder in the file is its pid (the check in `test-core-path`
stage 5 prints it). Make's `SIM_LOCK` is `libs/simhost/.venv/bin/outpost-host lock`, so the targets
that use it need `libs-sync` (added to their prerequisites). The variables are `OUTPOST_SIM_LOCK`,
`OUTPOST_SIM_LOCK_HELD` and `OUTPOST_SIM_LOCK_TIMEOUT`; the file keeps its name and default,
`${XDG_RUNTIME_DIR:-/tmp}/robotics-lab-sim.lock`, so a holder under the old name and one under the
new would contend for one file, but a job already running under the old `HELD` name would not be
recognised and would deadlock its own children: none was running (`preflight.py`: lock free, 21:46,
before the change; no `sim-lock` process in `ps`). The wrapper's own self-test moved with it,
`libs/simhost/tests/test_lock_command.py` (in `make test-libs`; `make test-sim-lock` is gone).

**The brick.** `robots/nxt-shooterbot` is now a uv project like `robots/duck`: `src/outpost_brick`,
`tests`, `pyproject.toml` (distribution `nxt-web`, command `nxt-web`), `uv.lock`; `make nxt-sync`
syncs it. `apps/nxt-web` keeps what is not Python: the NXC programs and their toolchain, the
Dockerfile (it now copies the project from the robot's folder), the udev rule, and the brick's
setup file and recordings, because `config.py`'s default data folder stays `apps/nxt-web` (the
operator's `config.json` and `runs/` are there). The host kind's `project` is the robot's folder;
the EV3's gate program is `apps/ev3-gate/ev3_sim.py`, found under the repo, no longer beside the
project. Make has `NXT_DIR` (the Python project) and `NXT_APP_DIR` (the app's assets).

**Not done, and why.**

- `sim_deployed.py` brings the duck up through a host service of its own now, but it still starts
  the gate and `lab-nav-server` itself (the deploy does not mount the service's gate folder): W4.
  It was not run: it deploys a Docker stack, and Docker is the operator's.
- The Docker targets of `make ci` (`test-integration`, `test-observatory-image`,
  `test-control-image`, `nxt-programs`) were not run, for the same reason; the NXT image's
  Dockerfile changed paths, and nothing here built it.
- The duck's probes (`robots/duck/sim/probes`, `trim_probe.py`, `reset_sim.py`) call
  `outpost_host.running()` where they called `load()`: they need the duck up through the service
  (`outpost-host up duck pollen`) and reset or stop the simulator the service holds. They were not
  run (a probe moves the duck; none is a gate).
- `host-check` on this machine's Pollen checkouts reports two FAILs that are not W3's: microduck
  carries the odometry patch's files, which its allowed-changes list does not name, and the body
  server's touches patch is older than the version it asks for (its check text names v2, the setup
  script applies v4).
- `apps/nxt-web/.venv` still exists; its editable install points at the moved source, so it is
  dead. Not removed.

**Validation, on 8e0e90bd (2026-12-13), all EXIT 0 unless said:** `make ci-fast` and, of `make ci`,
the page, floor-plan, run-compat and docs targets (332 `^PASS` lines; the four Docker targets were
not run, so the 336 of W2 is not comparable); `sim-nxt` 53; `sim-ev3` 33; `sim-savemap` 29;
`sim-duck` 84; `test-core-path` nxt-shooterbot 17, ev3-base 17, duck 19; `sim-core-goals` 20 for
each LEGO robot; `check-boundaries`; `docs-validate`; the sim-run preflight READY against a scratch
installation holding the machine steps' two blocks.

`sim-duck` failed twice before it passed, neither time in code W3 touched (the duck driver's diff is
a renamed constant and a path). Run 1: the duck did not stand within 0.05 rad of its dock in six
restarts (the truth read yaw 0.075; `STAND_TOL` documents yaw 0.02 to 0.29 rad). Run 2: 82 of 83
PASS, one tick of 299 unpaired, max gap 62.9 ms (the load-stall class of OPEN-ITEMS section 4, W7;
load 4 to 6). Run 3 passed. Not traced further.

## W4 as built (2026-12-14)

Nothing in Mission Control's tests assembles its own stack, and `scripts/check_test_stacks.py` (in
`make check-boundaries`) fails the day one does.

- **`sim_deployed.py` is on the core path.** One installation file, as an operator's machine has:
  the duck registered, its profile store, an `environments` entry for `pollen` whose host is an
  `outpost-host serve` of the test's own (`corepath.start_host_service`). The service brings the
  duck up; the deployed Mission Control reads the same file (the container is handed it) and
  asks the service where the gate and the referee are. `scripts/deploy.py` reads the installation's
  `environments`: for each entry whose service says the robot is up and gives a gate socket, it
  mounts that socket (the socket alone, as for a gate in a folder with the robot's own socket), and
  says so when the service does not answer, the robot is not up or the socket is not there. A
  `host:port` gate (the LEGO robots) needs no mount, the container being on the host's network. The
  robot is `duck`, not `duck-sim`. `scripts/test_deploy.py` holds the mounts (a stub service).
  **Written, and its Docker part not run:** the first deploy needs the duck up (a socket cannot be
  mounted before it exists), and a restart of the gate (a `place`) needs `docker restart` of Mission
  Control, as any gate in a shared folder does (said in the deploy's notes).
- **`robots.sim/duck-sim.json` is gone.** `test_robotfile.py` tests the pointer file of a robot with
  no entries on a file of its own; the duck's `test_profile.py` lost the check that read the shipped
  file.
- **The adapter tests keep stand-in gates, in one file.** `test_duck_adapter`, `test_duck_real`
  and `test_adapter_contract` (the duck) start `lab-gate` in front of a stub robotd;
  `test_adapter_contract`, `test_nxt_adapter` and `test_nxt_page` (the real variant) start
  `nxt-web --fake`; `test_adapter_contract` and `test_ev3_adapter` start `ev3_gate.py --fake`;
  `test_ev3_page` runs the EV3's gate in process on a stand-in for the MuJoCo hardware. They test
  Mission Control's adapter against a gate that can be made to misbehave (a robot that does not
  answer, a takeover, a lease), which a robot brought up by the host service cannot be, and they
  need Mission Control's code, so they cannot be the runner's tests. They start these programs in
  `tests/standin.py` only; the check allows that file and `tests/corepath.py` and no other.
  Whether they should become in-process stub gates, which loses the real gate programs under the
  adapter, is the operator's to say.
- **`test_nxt_page`'s sim variant is the core path** (`corepath.Stack`, nxt-shooterbot in mujoco);
  `test-control-page` runs that test under `outpost-host lock`. In it the goal the page sends now
  runs on the real navigator, where before no navigator answered. `Stack` starts its programs
  without the test's `PYTHONPATH` and refuses a temp folder whose socket paths pass 107 bytes (the
  connector died at start with a traceback that did not say so).

**Validation, on f779733c, all EXIT 0 unless said:** `make ci-fast` (250 `^PASS` lines, as before);
`test-control-page`; `sim-nxt` 53; `sim-ev3` 33; `test-core-path` nxt-shooterbot 17, ev3-base 17,
duck all stages; `sim-savemap`; `sim-duck` 84; `check-boundaries` (the new check fails a planted
`lab-nav-server` start and passes the tree); `docs-validate`. Not run: the Docker part of
`sim_deployed.py`, and the Docker targets of `make ci`.

`sim-duck` failed twice before it passed, neither time in code W4 touched (`sim_duck.py`, the
duck's driver and the host service are unchanged). Run 1: after the cancel scenario the STOP
scenario's truth read found no truth address (the host service was placing the simulator, so its
row was not `up`). Run 2 (load about 6): robotd reported a 14.4 Hz control loop, under its 45 Hz
floor, and the guardrail stopped the no-go-area run. Run 3 (load 3.8 at the start) passed. Neither
was traced further (OPEN-ITEMS W7 holds the duck's reliability items).

## W5 as built (2026-12-14)

Reach and robustness of the host service (OPEN-ITEMS W5). What changes a decision is in ADR-0040
amendment 4, proposed, for the operator.

- **The token beyond loopback.** `outpost_gate.Server` and `lab-nav-server` do not start bound
  beyond loopback without `OUTPOST_HOST_TOKEN`. The gate asks `hello {token}` (STOP stays open), the
  referee `params.token` in each request; neither passes it on. Mission Control's LEGO wire and
  referee client, lego-connect's gate link and the service's goal-running ask send it when set. The
  EV3's gate carries a copy of the server (`vendor_gate.py`), written again.
- **Adoption.** `Service.adopt`, called by `outpost-host serve` before it answers, reads each
  entry's `host.json` (the driver's, mode 0600, written before the programs start) and `up.json`
  (the service's) and the pid files: an entry that was up with all its programs still what their
  pid files name is adopted, anything else is stopped. Shown on the NXT (SIGKILL of the service by
  its pid, a second service: "adopted nxt-shooterbot in mujoco: 3 programs still running", then
  `down` ends all three). The duck's programs are named from the record (lab-gate, mapd, the body
  server, robotd); adopting a duck was not run.
- **Scene by content:** `scenefile.content_id`; the referee started for an `up` with a scene by
  content reads it from `--scene-root`, and `runner.place` names it the same way.
- **Progress:** `Job.report`, `/status` `progress`, the referee's wait per step
  (`PLACE_STALL_S` = 480 s), Mission Control's row, brief and card. The page reads a robot that has
  environments every 3 s.
- **Mission Control:** `POST /robots/{id}/environment/down`, a Take down button, the chosen
  environment in the store (schema 8).
- **The truth token** is not in `/environments`; the referee answers `runner.truth`, which the
  core-path tests read the LEGO truth by.
- **`real` entries** take no simulator lock (`starts_simulator = False`).
- **The stage-5 race** (OPEN-ITEMS W5, `/down` 409 `goal_running` after the run ended): a
  mechanism that gives that symptom, found by reading, then forced. The goal's watch finds the
  end by polling (0.2 s, and its copy after), while Mission Control reads the end at once through
  the referee's `goal.status`, so `last_goal` still said `running` and the service refused. The
  interleaving is a test (`test_navapi_place.py`: the navigator says `reached`, the watch has not
  run; `last_goal` was `running`), the fix finishes the watch before that answer, and finish is
  one at a time. That the original failure was this one is inferred from its symptom: there is no
  timestamp of it. `test-core-path` (NXT) passed 3 of 3 runs after the fix.
- **A reader during a placement:** the row had the addresses already; it says `restarting` now,
  Mission Control takes them from the row, and the core-path truth reader waits and names the
  service's state. The sim_duck STOP failure itself was **not reproduced**: a failed place (a duck
  that did not stand) leaves an entry with no addresses, which would read the same, and is
  OPEN-ITEMS W7's.

## W6 as built (2026-12-14)

The challenge course for the NXT and the EV3 (OPEN-ITEMS W6). What changes a decision is in
ADR-0040 amendment 5, proposed, for the operator.

**Why they could not run it.** `lab-challenge 1` for `nxt-shooterbot`, on the tree at `c6a33e19`
and a scratch installation (own state folder, own port, under `outpost-host lock`), failed one
step at a time; each was cleared before the next showed. The text is what the run printed.

1. *No navigator for a course.* The registrations name no `payload`: `robots.navigator_command`
   refuses ("has no navigator API (its registration names no payload)"), and
   `test_no_navigator.py` pinned it ("it takes no course"). This one the test showed, not a run:
   the later steps were reached with the registration already changed.
2. *Scene framing.* The entry's `spawn` is the apartment's (0, 2.3), where a challenge's scene,
   framed with the robot at its origin, has a wall: nxt-web exited with "the start pose (0.0, 2.3)
   is inside a box or outside the bounds".
3. *No world file.* `outpost_host.world` for the `mujoco` kind refused a scene built in memory:
   "'ch1-s1' has no file".
4. *The profile.* The evaluator reads `footprint.overhead_clear_m`; the NXT's and the EV3's
   profiles name none (`AttributeError: overhead_clear_m`). Their `footprint.radius_m` and
   `lethal_m` are not in the way: a seed's corridor, 0.7 to 0.9 m, is wider than the NXT's
   0.14 m ring twice over, and its path is found.
5. *The scene file.* A challenge's scene names no `rooms`, which `scenefile.from_dict` requires
   for the conversion to the robot's map ("no rooms").
6. *The gate program's truth.* nxt-web's and the EV3's truth port answered a pose and no height,
   and the reader gave 0: the evaluator ended every run as "fall at 0.004 s: trunk 0.000 m above
   its floor, below 0.02 m".
7. *The lease.* A LEGO robot's socket is its gate's: "the lease ended: no_lease", the navigator
   having been started with no client name.

Not observed, because step 2 to 7 came first: the truth port's `401` without its token, which
amendment 4 made the course's problem (amendment 5's route). The Gate C text above ("no depth
camera") was not a cause: a LEGO robot's range sensor is on the `depth` socket the course passes.

**What changed.** The truth route (`POST /truth-token`, `Session._claim`); a scene by content
carries its `start`; `outpost_host.world` for a scene with no file is the host's own file; the
evaluator's overhead limit is the profile's, else the robot's `footprint.height_m` (**for the
operator**: the profiles' decision); the map conversion reads the scene as `{rooms: []}` plus its
own; the truth port serves `z`; the registrations name `navcore.generic_payload`, which is the
course's navigator for a robot with no live map, given the seed's scene as its prior map
(`scene_map_args`, the referee's `map_mode: scene` conversion) and the pose it stands at on it,
and which refuses to start without one (`lab-go` on the NXT: refused, exit 3, the reason in
`payload.log`, not run blind on the free box; `lab-explore` and `lab-eval` start the same payload
with no map, so the same refusal, not run); the navigator takes the lease as `lab-challenge`.

Tests: `test_service.py` (the route; 126 checks in all), `test_adopt.py`,
`test_hostsession_token.py`, `test_remote_contract.py` (the navigator's environment and arguments
with the token held), `test_course_scene_map.py`, `test_generic_payload.py`, `test_simhost.py` (a
truth with no `z` is an error), `test_mj_world.py` (the height), `test_registration.py` and
`test_no_navigator.py` (the expectation that the NXT takes no course, which this item removes).

**Gate C for the LEGO robots: the course on five seeds.** `lab-challenge 1` and `lab-challenge 4`,
seeds 1 to 5, `nxt-shooterbot` and `ev3-base` on MuJoCo, at `2c61bc83` (a clean tree), each batch
its own host service and state folder. Each cell is the end by truth, the distance to the goal in
m, then the least clearance to a wall in m (as the duck's table above).

| Seed | NXT ch 1 | NXT ch 4 | EV3 ch 1 | EV3 ch 4 |
| --- | --- | --- | --- | --- |
| 1 | reached 0.071 / 0.304 | reached 0.132 / 0.299 | reached 0.141 / 0.304 | reached 0.018 / 0.263 |
| 2 | reached 0.128 / 0.337 | reached 0.080 / 0.292 | reached 0.050 / 0.339 | reached 0.057 / 0.273 |
| 3 | reached 0.081 / 0.343 | reached 0.079 / 0.264 | reached 0.045 / 0.340 | reached 0.032 / 0.306 |
| 4 | reached 0.081 / 0.328 | reached 0.241 / 0.374 | reached 0.004 / 0.328 | reached 0.046 / 0.280 |
| 5 | reached 0.100 / 0.317 | reached 0.293 / 0.332 | reached 0.036 / 0.317 | reached 0.026 / 0.248 |

20 of 20 passed (0.7 to 1.1 min a batch of five, the simulator restarted per seed). The
profiles' `evaluator.reached_m` is 0.30 for both robots. Each run's navigator held 0 connections
to the truth port (`payload_truth_connections.max`, 4 to 7 checks a run), and the truth copy had
no unpaired tick. That count of 0 is weak evidence for the LEGO robots: 4 to 7 checks a run, one
`/proc` read each, taken about every 2 s, so a connection held for less than that would not show.
The guard is the truth port's `401` without its token and the test that the navigator's process
has no token in its environment or arguments (ADR-0040 amendment 3), not this count. The two
largest errors, the NXT's on challenge 4 seeds 4 and 5 (0.241 m and
0.293 m, 7 mm inside the radius), are among the longest detours (a box across the way, 2 to 3 m
to go): the NXT navigator test's note (`test_nxt_navigator_sim.py`) and the profile's
`evaluator.measured` (0.07 to 0.26 m in 60 runs) name the cause, the dead-reckoned heading of a
skid-steer drifting with every turn of a longer detour; it was not measured again here. The same
seeds, run before the commit on the working tree, ended at: NXT ch 1 seed 1 0.126, ch 4 seed 4
0.191, seed 5 0.203. So the simulator does not repeat a seed to better than about 0.1 m, and a
pass at 0.293 m is a pass by 7 mm that another start of the same seed could miss.

**The duck's course, unchanged.** Challenges 1 and 4, seeds 1 and 2, `--depth-impairment 1`,
the duck on Pollen's simulator (`/work/pollen`, the pins' commits), the scratch installation as
above, load 6.6 at the start of the first batch and 6.1 of the second (it reached 9.9 during the
first): challenge 1 (the working tree before it was committed as `2c61bc83`; they differ only in
`navcore/generic_payload.py`, which the duck does not run) seed 1 reached 0.089 / 0.278, seed 2
reached 0.163 / 0.275; challenge 4 at `2c61bc83` seed 1 reached 0.104 / 0.305, seed 2 reached
0.098 / 0.193. The duck's table above (after, W5's tree) has 0.082 / 0.273, 0.099 / 0.249,
0.143 / 0.281 and 0.107 / 0.200: both seeds of both courses pass, within the 0.25 m reached
radius, and the differences are the duck's gait, as that table says. Compared against that
table, not run again at `c6a33e19`.

**Before.** None for this course: at `0bdac141` the registrations of both robots are what they
are at `c6a33e19` (no `payload`: `git show 0bdac141:robots/nxt-shooterbot/registration.json`),
`remote.py` calls `robots.navigator_command("PAYLOAD")` the same way, and the evaluator reads
`footprint.overhead_clear_m` the same way (`git show`), so it stops at the first of the steps
above; and there was no host service to bring a LEGO robot up for it. It was not run there (a
worktree with its own syncs and meshes would have shown the same first line). The comparison
that stands is the LEGO goal set above (the same five goals, 0bdac141 against this tree: the
same four reached and the same refusal), which this course does not replace.

**Not covered.** Challenges 21 (goals in turn) to 31 on the LEGO robots: 22 and 23 explore,
which the payload refuses (no live map), 21 was not run, 24 to 31 draw with the profile's
`lethal_m` since 2026-12-14. Challenges 2, 3 and 5 to 20 were not run on the LEGO robots:
only 1 and 4, the duck's Gate C pair. A real LEGO robot: nothing here moves one. The duck on
`c6a33e19` for a same-session before and after. The `lab-explore` and `lab-eval` refusals.
`make ci-fast` counted 470 `^PASS` lines (every line is a test file), not the 255 the W5 entry
gives, so that count is not the same measure; the new files are three of them.

## W7 as built (2026-12-14)

The tests we were not happy with (OPEN-ITEMS W7). What each item found, with the numbers; what
is not closed says so. Commits are in OPEN-ITEMS, struck with their shas.

**The runner's commands and the LEGO course.** `lab-go`, `lab-explore` and `lab-eval` refuse a robot
with no live map (the LEGO robots) before the host service is asked for anything, naming the robot
and `lab-challenge` as its course (`robots.require_apartment`); a navigator named by `--payload` is
not refused (`test_third_kind` stands one in). `lab-challenge` refuses, before bringing the robot
up: 22 and 23 with no live map, 29 to 31 with no `error_budget.terms.min_passage_width_m` in the
profile, `--depth-impairment` on a one-beam sensor (`range1d@1`). Challenges 24 to 31 draw with the
running robot's profile (`challenges.path_r_m`, `overhead_m`), not the duck's constants. Since
2026-12-14 (the operator) `path_r_m` is the profile's `lethal_m`, the clearance the navigator plans
with, for every robot (it was `radius_m` plus 2 cm). The duck's draws of 24 to 31, seeds 1 to 30,
changed once: sha256 33a057a7... before, c72c9e7cdf9d... after. Tested in
`libs/runner/tests/test_lego_commands.py` and the duck's `test_challenge.py`.

The LEGO robots on the challenges, two seeds each (seeds 1 and 2, no depth impairment: the LEGO
sensor has none), at load 1 to 16 (the machine's), every row its own host
service and state folder:

| Challenges | NXT | EV3 | Why a row fails or does not apply |
| --- | --- | --- | --- |
| 2, 3, 5, 7, 10 to 20 | 2 of 2 each | 2 of 2 each | |
| 8, 9, 12 | 2 of 2 | 2 of 2 | right is to refuse: refused at once, the drop 0.7 to 1.0 m away |
| 6 | 1 of 2 | 2 of 2 | NXT seed 2: refused, no path on the map, in a corridor 0.481 m wide |
| 21 | 0 of 2 | 0 of 2 | said reached 0.31 to 0.47 m from a goal (over 0.30 m), the dead-reckoned belief; NXT seed 2: refused, no path |
| 22, 23 | refused | refused | explore: no live map |
| 24 | 0 of 2 | 0 of 2 | refused, no path on the map: gap 0.27 to 0.33 m against a lethal ring of 0.14 (NXT) and 0.15 m (EV3) per side |
| 25 | 0 of 2 | 1 of 2 | stalled / no path on the map in a lattice of 0.40 to 0.48 m gaps |
| 26, 27 | 2 of 2 | 2 of 2 | |
| 28 | 1 of 2 | 1 of 2 | seed 1: refused, no path on the map |
| 29 to 31 | refused | refused | the profile names no minimum passage width (a profile value: the operator's) |

The table is from the draw at `radius_m` plus 2 cm (0.12 and 0.13 m). The operator's decision
(2026-12-14) moved the draw to `lethal_m` (0.14 and 0.15 m). The LEGO robots on 24, 25 and 28 on
the new draw, two seeds each, at load about 40 (other projects' runners): NXT 0, 0 and 1 of 2, EV3
0, 1 and 1 of 2, the same counts as before, with the same failures (refused, no path on the map;
one NXT stall on 25). So the draw's radius was not the cause of those failures; the cause is not
traced. The duck on 24 to 28, seeds 1 and 2, `--depth-impairment 1`, the old draw (the commit
before, in a worktree) against the new, load 1 to 16 for the new, 6 to 11 for the old: new 1, 1,
2, 2, 2 of 2; old 1, 0, 1, 2, 0 of 2 (an earlier old run, cut short by a full disk, had 24 at 0
and 25 at 1 of 2). Two seeds do not separate the two draws: the same old draw gave 0 and 1 of 2
on 24 in two runs, and 1 and 0 on 25. The duck's stricter ring (0.12 m against 0.103 m) is the
only change; no duck run shows it hurt or helped. Challenge 6 seed 2 and 21 are
the dead-reckoned LEGO navigator's own limits, not traced further. Challenges 8, 9 and 12 pass by
refusing at once; this run does not separate the map's refusal from a sensed one.

The NXT's challenge 4 over repeated starts (seeds 4 and 5, five starts each, the radius 0.30 m
unchanged): seed 4 ended 0.212, 0.128, 0.115, 0.106 and 0.083 m from the goal, seed 5 0.163, 0.191,
0.187, 0.067 and 0.094 m; 10 of 10 reached; least clearance 0.27 to 0.36 m. The W6 runs (0.241 and
0.293 m) are the upper tail of a spread of about 0.07 to 0.29 m: the largest of six starts of each
seed (W6's and these five) is 0.24 and 0.29 m, so a start can still fall outside 0.30 m; none did
in these ten.

**The load stalls.** Instruments: `Sampler.timing()` (reads, the largest read, reads over 0.1 s,
the largest gap between samples, gaps over, the callback's largest) in each run's `runner.json`
as `sampler`, a read or gap over 0.1 s said on stderr with its wall-clock time; lab-nav-server's
lines timestamped; `runfile.lag` (a sleeper that overshoots by 0.25 s says its process was not
scheduled) started in lab-nav-server, nxt-web and Mission Control's serve. Reproduction (own busy
loops, captured pids, killed after): `make sim-nxt` with 28 loops (load 34 on 32 cores), with 60
(load 43): the lag watch said nothing in either (no process went 0.25 s unscheduled), and the
sampler's reads were not in play (sim-nxt has no referee). The one failure at load 34 was ours:
`LegoGate.who()`, Mission Control's 2 Hz poll, ended nxt-web's recording in the few statements
between the gate's answer to a takeover and the new connection saying it holds, so a takeover
made a second run ("the takeover was one session after another", two runs 2 s apart). Fixed with a
test that holds the window open (red before, green after). `link_lost` and `RemoteDisconnected`
were not reproduced with CPU load alone, and the duck's unpaired ticks were not looked for (the
duck was not run at load); the two earlier failures coincided with other users' browsers and
builds, which loops of ours do not reproduce. The page tests: `test_page_objects` and
`test_page_review` at 50 and 100 busy loops (load 35 to 108) passed 6 of 6; the 8 s boot timeout
and the `browser.close()` error were not reproduced, and the thresholds are unchanged. Not
settled: whether those were memory or I/O pressure of other users' work. The lag watch and the
timed sampler stay, so the next one is laid at a process.

**The duck's stand-up.** Measured on 32 restarts of Pollen's simulator (own state folder, load 2
to 9, the truth read at 0, 2, 4, 8 and 12 s after the restart returns). The yaw does not settle
late: over 12 s it moved 0.01 to 0.03 rad. The first reading is the stand-up's own, 0.017 to 0.327
rad, clustered (0.045 five times, 0.076 six times, 0.088 three times). 17 of 32 stood within
`STAND_TOL`'s 0.05 rad (53 %), so six tries failed one up in about 100, and a `sim-duck` run
places the duck about 15 times. `STAND_TRIES` is 12: one up in about 10 000. The tolerance stays
(0.05 rad moves a goal 1.6 m away by 8 cm); the wait before the reading was not the cause (read
from `scripts/duck-sim`: `robot.enable`, six seconds, then its own upright check, which tests
trunk height and gravity, not yaw). The cleaner fix, framing the goal's map by the pose the duck
stood at and not the dock's, is a change to ADR-0040 decision 3, not made.

**The speed scenario's retry.** Gone (9001d7f3). `sim-duck` on b2fc8ca4 failed once (uncapped
0.118 m/s against capped 0.108, the check wants under 0.9) and passed once. The navigator's
record shows why: `navcore.pace` gives caution for a narrow way, a drop beside it, or floor the
map has not seen within 0.4 m, and on a fresh map the duck walks at caution until the map has
grown, 14 to 23 s into a run; the failing run had one pace event (caution, 10.1 s) and asked 0.2
m/s at most. A longer goal did not help (2.5 m: 1 of 6 never cruised). The scenario now walks a
priming run up the corridor (no placement between these goals, so the map is kept), the uncapped
run back down, the same walk up again, and the capped run down: 5 of 5 runs alone, uncapped
0.146 to 0.164 m/s, capped 0.106 to 0.110.

**The doorway.** Closed 2026-12-14: measured, the floor is right (end of this paragraph).
By the layout (`apartment_layout.json`, boxes under 0.3 m, the
distance from a point to the nearest outline) the corridor at x = 0 has 0.44 to 0.45 m of room, and
the doorway at x = 0.71 has 0.22 m at its middle (y = 0.4), 0.198 m at y = 0.47 and 0.146 m at
y = 0.57. The run's 0.146 m was read by the navigator at (0.71, 0.47), where the layout says 0.198:
the navigator's room comes from its map (cells, inflated), and the two were not reconciled. The
planner's path hugs the inflated edge, so a goal through the doorway reads near the 0.15 m floor
whatever the middle's margin; the floor and the tight-pivot rule (room 0.10 m, once per spot) were
not shown wrong. The goals (1.5, 0.5) are in `sim_duck.py` (point, placed, cancel and others) and
`test_core_path.py`.

Measured after (six runs of the point and the placed goal, `sim-duck --only point,placed` three
times, each 30 PASS and 0 FAIL, kept under `~/.cache/w7-keep/door-N.dir`): the navigator's own
`room_m` (a signal in each run's MCAP) bottomed at 0.16, 0.167, 0.14, 0.184, 0.133 and 0.138 m, at
truth (0.56 to 0.68, 0.35 to 0.47). Three runs went under the 0.15 m floor, for 10, 12 and 9
samples; in none was the duck turning, no run was refused and none took a tight pivot. The floor
(`pivot_obstacle_m`) is the room to turn on the spot; walking through needs `lethal_m` 0.12 m,
and the pace rule slowed there (`slow_clearance_m` 0.25 m). The gap lies on the only way to the
goal, so a goal moved clear of it would stop testing the doorway. The floor is unchanged.

**Failing first.** Each on the commit before its fix, in a git worktree:

- The SIGKILL escalation (`ef66f7c0`): the commit's `test_service.py` against `ef66f7c0^`: the
  stub that ignores SIGTERM was still running 5 s after `stop_daemon` (`TimeoutExpired` at
  `p1.wait(timeout=5)`), 62 checks passed first; on HEAD 126 PASS. The stub it left was ended by its
  captured pid.
- The truth token (`2c61bc83`): its `test_hostsession_token.py` against `2c61bc83^`: 3 FAIL and
  `AttributeError: 'Session' object has no attribute 'truth_token'`; its `test_service.py`: 12
  FAIL (`no route POST /truth-token`, 404).
- The page race (`dc2199a5`): a late page now boots 4 s late (`pageboot.slow_boot`). The old test
  with that delay: `test_robot_page` fails "Overview, opened after an alarm" (`wait_for_function`
  timeout 8000 ms), `test_body_page` exits 1 on the same timeout; HEAD passes both (83 and 93
  PASS). The NXT page's poke and reads (`18a40035`): a 5 ms state-event storm in the page; on
  `c011b912` (the commit before it, with the storm added) 4 FAIL, the tile reads `+0.00 rad` in
  `[sim]` and `[real]`; on the branch 133 PASS. The NXT page's 409 retry (`dc2199a5`'s first half):
  not red on any commit, the product did not change; `test_api.py` now pins the 409 the wait
  depends on (a mutant without the busy guard fails it).

**`allow_real_runs`.** An installation entry key, `allow_real_runs` (true or false, default
false), read for the environment chosen for the robot; tested in `test_installation.py` and
`test_environments.py`. **The operator accepted (2026-12-14) `test_sim_first.py` and this key as
the coverage; the item is closed.** `sim_duck`'s live sim-first check is not back: the old one used
a second robot file as the real duck beside the simulated one, and a robot that has entries has
none; a `real` entry with a stand-in gate would be a test assembling its own stack, which the core
path forbids. The rule stays in `test_sim_first.py`.

**Simulator targets.** `ci.yml` job `sim-lego` (`sim-nxt`, `sim-ev3`, `test-core-path` for both LEGO
robots, the LDraw meshes cached, a SKIP fails it) has not run on a GitHub runner; the targets ran
here. `scripts/nightly/` holds the duck's nightly run (script with a load guard that ends 75,
systemd user service and timer) and `docs/guides/nightly-duck.md` its install steps; nothing is
installed or enabled (W10). `OUTPOST_POLLEN_DIR=/work/pollen` is set in the unit: the tests look
for Pollen in `~/pollen` otherwise.

**`host-check`.** Its two red lines were its own: it asked for touches op v2 while setup applies and
the checkout carries v4 (now read from the patch file), and its allowed list had `duck-sim` only
(robotd's odometry patch changes three more files). The walking-policy line is a third, on the
operator's state folder, not touched.

**The sampler at rest.** Two full `sim-duck` runs at load 0.4 (about 40 goal runs, `runner.json`
`sampler`): the largest read 1.4 to 9.3 ms, the largest gap between samples 0.050 to 0.059 s (the
period is 0.050), none over 0.1 s. A stall now stands out from that.

**Check.** The code of 9001d7f3 (the later commits are documents):

| Target | Result |
| --- | --- |
| `make ci-fast` (b2fc8ca4) | EXIT 0, 261 `^PASS` lines, 0 SKIP |
| `make test-control-page` x3 (b2fc8ca4) | EXIT 0 each, 21 PASS |
| `sim-nxt`, `sim-ev3`, `sim-savemap` (b2fc8ca4) | EXIT 0: 53, 33, 29 PASS |
| `test-core-path` (b2fc8ca4; the duck's again on 9001d7f3) | EXIT 0: nxt 17, ev3 17, duck 19 and 19 |
| `sim-core-goals` x2 each, both LEGO robots (b2fc8ca4) | EXIT 0: 20 PASS each |
| LEGO course, challenges 1 and 4, seeds 1 to 5 (9001d7f3) | NXT 10 of 10, EV3 10 of 10 |
| `check-boundaries`, `docs-validate` | EXIT 0 |
| `sim-duck` on b2fc8ca4 | run 1 EXIT 2 (the speed check, 0.118 against 0.108: fixed in 9001d7f3), run 2 EXIT 0, 84 PASS |
| `sim-duck` on 9001d7f3, four runs | **two EXIT 0 (86 PASS, load 0.4 and 0.5), two EXIT 2** |

The two `sim-duck` runs that failed on 9001d7f3 were not traced (their folders were not kept).
Later, on 9eb73af1 with a folder kept for every run (`~/.cache/w7-keep/full-N.dir`), at load
under 8 at the start: runs 1 to 3 clean (86 PASS; load 0.7 to 1 at the start), run 4 failed (61
PASS, 10 FAIL; load 7.8 at the start, 11.6 at the end). Run 4: the truth sampler's read of the
body server (`touches`) took 6506 and 6329 ms (`read_max_s` 6.5; 0.003 to 0.012 in the clean
runs) after gaps of 1.7, 4.2 and 6.5 s, and the referee's 3 s guardrail ended the explore (849
cells, 11 objects) with "the state stream has been silent for 3.4 s": the guardrail was right
and the stall is the simulator's body server, not ours. Then `go_to_object` was stopped by
robotd's 44.4 Hz against the 45 Hz floor (`read_max_s` 0.38, a 1.1 s gap) and the priming walk
was refused ('no room to turn', 0.08 m) from where an earlier failure left the duck. The 55-cell
explorer end did not recur. Not measured: the load at the stall (the loop reads it only at the
start), so the other projects' runners are the order of the evidence, not shown. Thresholds
unchanged, no retry.

The final gate on 1cd1763f (every row EXIT 0 unless said): `make ci-fast` 261 PASS;
`test-control-page` three times 21 PASS; `sim-nxt` 53; `sim-ev3` 33; `sim-savemap` 29; `sim-duck`
run 1 86 PASS, **run 2 EXIT 2 (83 PASS, 3 FAIL: the inventory ended "the robot was trapped")**;
the LEGO course (challenges 1 and 4, seeds 1 to 5) NXT and EV3 EXIT 0; `test-core-path` NXT 17,
EV3 17, duck 19; `sim-core-goals` twice per LEGO robot 20 PASS each; `check-boundaries` and
`docs-validate` EXIT 0. Two more full `sim-duck` runs, folders kept: one clean, one failed
only "the Flat holds what is confirmed", from the navigator forgetting `red_cylinder_1` in the
inventory run after 8 looks from 1.1 to 1.6 m without a sighting (see OPEN-ITEMS). The duck's
full run is not reliable: not closed.
Not run: the Docker targets of `make ci` (the engines are the operator's), `sim_deployed.py`, the
`sim-lego` job on a runner.

**Final gate on e6cd94f3 (2026-12-15).** `make ci-fast` 261 PASS; `test-control-page` three times 21
PASS; `sim-nxt` 53; `sim-ev3` 33; `sim-savemap` 29; the LEGO course NXT and EV3 EXIT 0;
`test-core-path` NXT 17, EV3 17, duck 19; `sim-core-goals` twice per LEGO robot 20 PASS;
`check-boundaries` and `docs-validate` EXIT 0; `sim-duck` three runs: 86 PASS, then 83 PASS (3
FAIL) and 84 PASS (2 FAIL), the failures stalls of the simulator's robotd and state stream while
other jobs held the machine (OPEN-ITEMS, W7, "the final gate on e6cd94f3"). The tight-pivot fix
for the trapped inventory is in this HEAD. Not run: the Docker targets of `make ci`,
`sim_deployed.py`, the `sim-lego` job on a runner.

## Gate C: the runs (2026-12-15)

The machine's part of Gate C, run 2026-12-15 20:31 to 2026-12-16 00:41 on the main checkout
(HEAD `1670be98`, then `7af8fbe7` from 21:07 and `968ae03f` from 21:33: after `1670be98` only a
test and docs), while the operator used the machine: the host service on 8050 (their installation,
the duck, the NXT and the EV3), the deployed Mission Control and the Observatory. Every command
named its own installation (`OUTPOST_INSTALLATION`, a missing file for the gates; the stacks write
their own) and its own host service on a free port; the duck's baseline had its own host file,
`DUCK_SIM_STATE` and `DUCK_SIM_PORT`. Logs: `~/.cache/gate-c/` (not in the repository).

**The operator's `/status`, before and after each of the 31 runs below** (62 reads): the same every
time, `{"robots": {"duck": {"state": "down"}, "nxt-shooterbot": {"state": "up", "environment":
"mujoco"}, "ev3-base": {"state": "down"}}, ...}`. Its `lock` was `{"held": false, "holder": ""}` in
61 reads and held by this session's own `outpost-host lock` (`duck_side.sh after`) in one. No
state of the operator's changed during a run of this session. `~/.cache/duck-sim` (the old
default state of the duck's simulator) was not written (last change 2026-12-12).

| Target | EXIT | Counts | Load (start to end) |
| --- | --- | --- | --- |
| `make ci-fast`, first | 2 | `test-unit`: `test_recorder_sim` FAIL ("ticks, one epoch, and it comes before the first tick [(15, 1)]") | 21.6 to 20.9 |
| `make test-unit` alone | 0 | 10 PASS | 20.9 |
| `make ci-fast`, second | 2 | 198 PASS, 6 FAIL in `test-duck` (see "Found": the operator's installation) | 17.0 to 27.4 |
| `make ci-fast`, with `OUTPOST_INSTALLATION` a missing file | 2 | 327 PASS, `test_mcp` FAIL (`run_done`, line 88) | 25.4 to 29.4 |
| `make test-control` alone; `make test-runner-sim` | 0; 0 | 41 PASS; 2 PASS | 27.0 to 28.3; 28.3 to 19.6 |
| **`make ci-fast`, final** | **0** | **264 PASS, `ci-fast PASS`** | 22.7 to 8.1 |
| `make check-boundaries` | 0 | `check-boundaries PASS` | 19.6 to 18.4 |
| `make docs-validate` | 0 | `docs validate OK` | 18.4 to 17.7 |
| `make test-control-page`, three runs | 2, 2, **0** | `test_body_duck_page` FAIL twice (screenshot timeout) at load 17.7 to 29.0 and 27.1 to 25.2; 21 PASS at 8.1 to 15.5 | see the row |
| `make sim-nxt` | 0 | 53 PASS, 0 FAIL | 22.8 to 15.4 |
| `make sim-ev3` | 0 | 33 PASS, 0 FAIL | 15.4 to 12.3 |
| `make sim-core-goals` `nxt-shooterbot` / `ev3-base` (mujoco) | 0 / 0 | 20 PASS / 20 PASS | 11.8 to 11.4 / 11.4 to 12.6 |
| `make test-core-path` `nxt-shooterbot` (mujoco) | 0 | 17 PASS, 0 FAIL | 12.1 to 10.9 |
| `make test-core-path` `ev3-base` (mujoco) | 0 | 17 PASS, 0 FAIL | 10.9 to 20.6 |
| `make test-core-path` `duck` (pollen) | 0 | 19 PASS, 0 FAIL | 8.0 to 6.6 |
| `make sim-savemap` (duck) | 0 | 29 PASS, 0 FAIL | 6.6 to 16.9 |
| `make sim-duck`, first | 0 | 86 PASS, 0 FAIL (17 min) | 7.6 to 14.9 |
| `make sim-duck`, second | 0 | 86 PASS, 0 FAIL (16 min) | 7.9 to 7.2 |
| LEGO goal set, before, NXT and EV3 (below) | 0, 0 | 5 goals each | 17.6 to 13.0; 12.6 to 9.6 |
| LEGO goal set, after, NXT and EV3 (below) | 0, 0 | 5 goals each | 25.6 to 26.1; 26.1 to 24.0 |
| duck course, after (below) | 0 | 10 of 10 reached | 7.2 to 39.5 |
| duck course, before (below) | 0 | 10 of 10 reached | 7.8 to 24.4 |

The duck's targets each started at a load under 8 (an until-loop on `/proc/loadavg`); the load
rose during them from other users of the machine, which the table shows. The duck course's
`result.json` have `clock.rtf` 1.0 and `truth_copy.unpaired` 0 on both sides (20 of 20). The LEGO
runs ran at any load, recorded above.

**Found.**

1. *`make test-duck` reads the operator's installation.* Six files of `robots/duck/tests`
   (`test_challenge`, `test_world_model`, `test_guardrails`, `test_goals`, `test_camera_server`,
   `test_scene_layout`) failed with `which robot? give --robot (registered: duck, ev3-base,
   nxt-shooterbot)` (`libs/runner/src/outpost_runner/robots.py:52`): `robots.get()` takes the only
   registered robot as the default, and `registry.names()` reads `~/.config/outpost/installation.json`
   when `OUTPOST_INSTALLATION` is unset. The operator's installation names three registrations
   since 2026-12-15 20:04 (file mtime), so these six pass in CI and on a machine with no
   installation, and fail on this one. With `OUTPOST_INSTALLATION` set to a missing file they pass.
   It reads the file and writes nothing; no service was reached. Not fixed here: the duck tests
   should name their own installation, as `corepath.Stack` does.
2. *`test_recorder_sim`* (`robots/nxt-shooterbot/tests`, the "ticks, one epoch" check) failed once
   at load 21 and passed in the rerun of `make test-unit` and in the final `make ci-fast`. Not
   diagnosed past that: one failure, not repeated.
3. *`test_mcp`* (`apps/mission-control/tests/test_mcp.py:252`, `run_done` got a string where a run was
   expected) failed once at load 25 to 29 and passed in `make test-control` alone and in the final
   `make ci-fast`. Not diagnosed past that.
4. *`test_body_duck_page.py:296`* (`page.screenshot`, "Timeout 15000ms exceeded") failed twice at
   load 17.7 to 29.0 and 27.1 to 25.2 and passed at 8.1 to 15.5: the same load dependence
   OPEN-ITEMS section 4 records.
5. *`make test-unit` and its logs.* The Makefile writes `/tmp/robotics-lab-test_*.log` (`Makefile:223`
   to `234` and after), against the rule that temp files go under the session scratchpad. Not
   changed here.
6. *The unix-socket path length.* Stacks that make a working folder under a long `TMPDIR` fail with
   `AF_UNIX path too long` (a navigator socket; `lego-connect` at `0bdac141`). `corepath.Stack` uses
   `/dev/shm` and is unaffected; the baseline drivers below used `TMPDIR=/dev/shm/gatec`.

### The LEGO goal set, before and after, again

The same five goals as above, `nxt-shooterbot` and `ev3-base` on MuJoCo in the apartment, scene
mode, `done_when.within_s` 150, one run per cell. Before is `0bdac141`, a detached worktree of its
own (own syncs, the ignored meshes copied from the main checkout), the stack of that commit's own
`test_nxt_navigator_sim.py` and `test_ev3_navigator_sim.py` with their scene-mode block run for each
of the five goals (a host file per goal, `simhost` reset at its start, `lab-nav-server` by hand,
the duck's client); after is `corepath.Stack` at this tree, `POST /goal-runs` with a start pose and
`map_mode: scene`, the referee placing the robot. Each cell: the simulator's truth at the end
against the goal in m, then the span of the truth log in s. The drivers are not in the repository
(`~/.cache/gate-c/goalset_*.py`).

| Goal | NXT before | NXT after | EV3 before | EV3 after |
| --- | --- | --- | --- | --- |
| G1 (0, 2.3) to (1.0, 2.3) | 0.052 / 12.3 | 0.138 / 11.0 | 0.127 / 9.9 | 0.055 / 9.3 |
| G2 (-0.4, 2.3) to (1.0, 2.0) | 0.123 / 7.1 | 0.158 / 11.3 | 0.014 / 8.1 | 0.166 / 19.5 |
| G3 (0, 2.3) to (1.0, 2.6) | refused / 0.4 | refused / 0.4 | refused / 0.4 | refused / 0.4 |
| G4 (-0.4, 2.3) to (1.0, 2.3) | 0.123 / 10.5 | 0.077 / 10.9 | 0.053 / 13.7 | 0.084 / 14.4 |
| G5 (0, 2.3) to (0.9, 2.0) | 0.101 / 7.5 | 0.135 / 8.5 | 0.066 / 6.9 | 0.077 / 8.0 |

The outcomes are the same on both sides for both robots: four reached and G3 refused "no path on
the map" in 0.4 s (a fixed refusal; the cell's 1.044 m is the distance from where the robot stood).
Every reached goal ends within 0.17 m of the goal (the profiles' `reached_m` is 0.30). Times differ
by up to 11 s on the same goal (EV3 G2: 8.1 s before, 19.5 s after, the after side at load 26;
NXT G2: 7.1 s before, 11.3 s after), in both directions elsewhere; with one run per cell and the
loads above (13 to 17 before, 24 to 26 after) no difference is read as a change. A run repeated at a
low load would tell whether the EV3 G2 time is load or the path: not done.

### The duck's course, before and after, again

`lab-challenge 1` and `lab-challenge 4`, `--runs 5 --seed 1 --depth-impairment 1` (seeds 1 to 5),
the duck on Pollen's simulator (`/work/pollen`, the pins' commits), under `outpost-host lock`. Before
is `0bdac141` (a worktree of its own, `make duck-sync`), the host file of that commit pointing at its
own state folder and port, `DUCK_SIM_STATE` and `DUCK_SIM_PORT` set (that commit's `lab-challenge`
passes neither, and stopped the operator's own simulator once); after is this tree against its own
host service. Each cell: error m / least clearance m.

| Seed | Ch 1 before | Ch 1 after | Ch 4 before | Ch 4 after |
| --- | --- | --- | --- | --- |
| 1 | reached 0.045 / 0.272 | reached 0.097 / 0.257 | reached 0.099 / 0.259 | reached 0.114 / 0.247 |
| 2 | reached 0.120 / 0.264 | reached 0.139 / 0.261 | reached 0.148 / 0.233 | reached 0.106 / 0.227 |
| 3 | reached 0.140 / 0.323 | reached 0.147 / 0.318 | reached 0.146 / 0.208 | reached 0.104 / 0.178 |
| 4 | reached 0.113 / 0.288 | reached 0.107 / 0.308 | reached 0.115 / 0.335 | reached 0.103 / 0.211 |
| 5 | reached 0.126 / 0.256 | reached 0.131 / 0.269 | reached 0.112 / 0.251 | reached 0.141 / 0.259 |

20 of 20 passed, no failed invariant. Batch times 4.5 and 5.2 min before, 5.3 and 6.1 min after (the
after side at load 28 to 40, the before at 7 to 24). Errors are within 0.15 m on both sides and
clearances within 0.18 to 0.34 m; the smallest, 0.178 m (ch 4 seed 3 after), is under the smallest
before (0.208 m) and inside the range the 2026-12-13 table had (0.157 m, ch 4 seed 3). The
differences are the duck's gait and Pollen's physics, as that table says; one run per cell.

**Not covered.** The operator's goal per robot from Mission Control's page (OPEN-ITEMS section 2).
The Docker targets of `make ci`, `sim_deployed.py`. Challenges other than 1 and 4. The LEGO robots'
course (it runs, OPEN-ITEMS W6; not repeated here). A real robot. A repeat of any cell. The first
two `make ci-fast` runs stopped at their first failing target, so what came after it ran only in
the third and the final run. `make ci-fast` ran with the working tree's uncommitted docs (not
mine); no code was uncommitted.

## CAT-5: `VERIFY=1` as built (2026-12-18)

`make test-core-path ROBOT= ENV= VERIFY=1` is this plan's core path made a status
([RFC-0046](../rfc/RFC-0046-bring-your-own-sensor.md), "CAT-5, decided by the operator"). The five
stages are `test_core_path.py`'s, named `inputs`, `bring-up`, `placement`, `run`, `down`; the
test writes their results and the goal run's Observatory key (`--stages-out`) only when all pass,
and `tests/verify_write.py` turns that into `robots/<robot>/verified-<env>.json` and the
registration's `verified` block after the robot's whole suite (`sim_nxt.py`, `sim_ev3.py`,
`sim_duck.py`) passed as well. It is for simulators; `ENV=real` is refused at three places. Run
under the sim lock on 2026-12-18: `nxt-shooterbot mujoco` and `ev3-base mujoco`, both `EXIT=0`,
at commit `b6d7fffe`; the duck on Pollen was not run (the operator's simulator was up).
**Not covered:** the duck's `pollen` and every `real` stay draft; the verify run does not repeat
the challenge course or the goal sets; a profile change that does not touch a value is not seen.

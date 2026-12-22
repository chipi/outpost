# ADR-0040 — The core path: a robot in an environment is brought up, placed and driven through Mission Control, and every run lands in the Observatory

**Status:** Accepted, 2026-12-11, by the operator, after two reviews by the advisor (Fable 5.1).
An architecture ADR. Nothing is built.
**Date:** 2026-12-11
**Context documents:** the repo root's `AGENTS.md` (the core model),
[the plan](../wip/CORE-PATH-PLAN.md) (the surveys and the review behind this),
[RFC-0021](../rfc/RFC-0021-sim-host-and-payload.md) (the simulator host and the payload),
[RFC-0028](../rfc/RFC-0028-host-kind-contract.md) (the host kind contract),
[RFC-0036](../rfc/RFC-0036-multi-robot.md) (more than one robot in Mission Control),
[ADR-0022](ADR-0022-the-truth-rule.md) (the truth rule),
[ADR-0027](ADR-0027-simulator-first.md) (simulator first)

## Context

The operator's model of the lab: a library of robots, each with its profile; one or more
simulators; Mission Control drives missions with a selected robot in a selected simulator, or on the
real robot; every run lands in the Observatory. The path exists in pieces and stops short:

- Mission Control gives a goal, with an optional `start_pose`, to the robot's `lab-nav-server` over
  the navigator API. `lab-nav-server` (the runner's) may import `simhost` but never resets the
  simulator: the start pose becomes the navigator's belief while the simulated robot stays at the
  host file's `start` (`libs/runner/src/labrunner/navapi.py:332-388`;
  `libs/simhost/src/simhost/nxt.py:138`, `:213`).
- Nothing brings a simulated robot up for an operator. The NXT's and EV3's goals run only in tests
  that assemble the stack (`apps/mission-control/tests/test_nxt_navigator_sim.py:137-175`); the
  duck's goal path works (`apps/mission-control/tests/sim_duck.py`) but its bring-up is manual;
  `docs/architecture.md:249` has the operator start `lab-gate` and `lab-nav-server` by hand.
- The host file is one per machine (`libs/simhost/src/simhost/host.py:62-63`).
- Mission Control's tests may import `simhost`, `labrunner` and `duck_lab`
  (`scripts/check_boundaries.py:103`), which is how the stack-assembling tests came to exist.
- The EV3's `sim.truth` is served on the gate's port (`libs/simhost/src/simhost/ev3.py:4`, `:53`),
  which the navigator's connector uses: `lab-nav-server`'s count of truth connections cannot see a
  navigator reading it.

Sessions kept designing around these gaps (a runner driving the LEGO robots itself) because no
document named the path as the rule.

## Decision

1. **The core path is the one way a robot runs.** A robot in an environment is brought up (2),
   Mission Control gives it a mission (or the runner's pass gives it a goal over the same navigator
   API, RFC-0045; the operator, 2026-12-11), the robot's `lab-nav-server` places it (3) and runs the
   navigator, and the run lands in the Observatory. Operators, tests, test runs (RFC-0045), the
   Workshop's benches and agents use it. A gap in it is fixed in it.
2. **One bring-up command per robot and environment** (amended by 11: the host service's `up`
   and `down`, under the library's lock), the runner's: `lab-up <robot> --env <environment>` and
   `lab-down <robot>` (`libs/runner`, whose boundary allows `simhost`, and whose entry points both
   programs it starts are). It runs under `scripts/sim-lock` and starts, in order:
   - **NXT, EV3:** `simhost.reset` (nxt-web or the EV3 gate, then `lego-connect`), then
     `lab-nav-server` on `robots.<robot>.navigator`. No `lab-gate`: the brick's gate is the robot's
     (`libs/simhost/src/simhost/kinds.py:48-52`).
   - **Duck:** `simhost.reset` (the simulator, mapd), `lab-gate` on `robots.<robot>.gate`, then
     `lab-nav-server`.

   The gate's address has one source, the installation (`robots.<robot>.connections`); `lab-up`
   refuses a host file whose gate address differs (today it is written in both,
   `libs/simhost/src/simhost/host.py:21-22`, `:42`; `libs/runfile/src/runfile/installation.py:12-14`).
   `simhost` keeps the simulator's pid files; `lab-up` keeps its own two (`lab-gate`,
   `lab-nav-server`) under the installation's state folder; `lab-down` stops those and calls
   `simhost.down`. Mission Control itself is started as today.
3. **Placement is the runner's, through the navigator API, and asynchronous.** No call on the core
   path blocks longer than Mission Control's call timeout (`CALL_TIMEOUT_S`, 5 s,
   `apps/mission-control/src/mission_control/duck.py:36`); a reset takes 15 to 60 s
   (`libs/simhost/src/simhost/nxt.py:27`, `ev3.py:25`) and a navigator start up to 60 s
   (`libs/runner/src/labrunner/navapi.py:70`). So:
   - `lab-nav-server` gains `runner.place {start_pose}`, answered at once, and a
     `placement {state: placing | placed | failed | by_hand, pose, reason}` in `runner.status`.
   - Placing stops the navigator process, resets the simulator at the pose
     (`simhost.reset(host, scene=None, start=None)`), starts the navigator again and checks its
     `hello`. While it places, the navigator API's methods answer `{error: placing}`, not "the
     navigator API died". (`NavRunner` gains `_start_navigator` and `_stop_navigator`; the goal's
     watch, its truth sampler and the camera server are per goal or reconnect, `navapi.py:110`,
     `:121`, `:371`.)
   - Mission Control's client places, polls `runner.status`, then sends `goal.start` from its step
     loop while the run is `queued` (the row is inserted `queued`, `core.py:659-662`); `goal.start`
     keeps its shape.
   - A kind that can place takes `start`: both LEGO kinds restart at a pose already, today only the
     host file's (`nxt.py:138`, `:204-216`; `ev3.py:98`, `:104-110`), so the kind places a copy of the
     host with the given start. **The duck's simulator cannot place:** its body server fixes the
     trunk at the duck's spawn pose and has no placement operation
     (`pollen/microduck_rl/src/mjlab_microduck/sim/body_server.py:300-303`, `:489-514`). A duck goal
     with a `start_pose` other than the dock's is refused `cannot_place`; a duck reset would also
     restart `lab-gate`, whose one upstream connection it ends (`labrunner/gate.py:12`).
   - **A placed goal is a clean run** (the operator, 2026-12-11): a fresh simulator process at the
     start, no physics, contact or drift state left from the run before. A goal with no
     `start_pose` continues where the robot stands (several goals in a row); the choice is per
     mission, not a setting.
   - A host with no truth (a real robot) answers `placement: {state: "by_hand"}`: `start_pose` keeps
     RFC-0036's meaning, the operator placed it there. Mission Control never knows the kind.
   - With placement, `start_pose` equals the truth at the start: the navigator learns no more than
     the operator's word tells it on a real robot.
   - **The frame:** `start_pose` is in the site frame (`apps/mission-control/src/mission_control/goals.py:87-95`);
     for a simulated entry the site frame is the scene's, by the identity anchor the runner already
     assumes (`libs/runner/src/labrunner/scenemode.py:15`, `navapi.py:329`). The reset takes the pose
     as scene coordinates. Invariant: a simulated entry's dock is set from a placed start, never from
     the robot's own pose (`core.py:684-686` allows `robot_pose`), or its site frame parts from the
     scene's.
4. **Two choices: a robot, then an environment** (the operator, 2026-12-11; amended by 11:
   Mission Control asks the host service for an `up`, it does not only offer what is up). Mission
   Control's page and API choose a robot from the library, then one of its environments: a
   simulator its registration supports (MuJoCo for the LEGO robots, Pollen's for the duck, later
   others) or `real`. Underneath, the installation keeps one entry per robot and environment, with
   its host file and addresses; today's robot files, whose adapter type binds the environment
   (`apps/mission-control/src/mission_control/robots.py:668-684`), become those entries. Mission
   Control shows which environments are up (brought up by `lab-up`) and offers only those; it never
   starts one itself (9).
5. **A host file per robot** (amended by 11: an installation entry per robot and environment,
   and the lock in the library): `robots.<robot>.host` in the installation, read by `lab-up`, the
   runner's courses and `lab-nav-server`; `ROBOTICS_LAB_HOST` stays the default for a machine with
   one. Several robot entries are configured on one machine; **one simulator is up at a time** while
   `scripts/sim-lock` is one lock per machine (`scripts/sim-lock:1-8`). Two ducks cannot share a
   machine yet in any case: `simhost` passes the simulator no state folder or port of its own
   (`libs/simhost/src/simhost/simulator.py:45-50`, against `scripts/duck-sim:41`, `:43`).
6. **The runner's batch courses stay** (`lab-challenge` and the others: a batch needs no operator
   app), on the same bring-up and placement, not their own resets (amended by 11: through the
   host service's `up` and `place`).
7. **Tests use the core path** (amended by 11: through the host service, not `lab-up`). Mission
   Control's tests reach a simulated robot through `lab-up`,
   Mission Control's HTTP API and the Observatory's API; `TESTS_EXTRA["mission_control"]` narrows to
   `{runfile, observatory}` once they do. The runner's own tests keep `simhost`. Kept so by
   `scripts/check_test_stacks.py` (in `make check-boundaries`): a Mission Control test starts no
   gate, referee, connector or simulator itself; the one exception is `tests/standin.py`, the
   gates on stand-in hardware an adapter's protocol test needs (a robot that does not answer),
   which a robot brought up by the host service cannot be.
8. **No simulator-only method in a robot's gate program** (ADR-0027 decision 2). The EV3 gate
   carries `sim.truth` and `sim.geometry` (`apps/ev3-gate/ev3_gate.py:24`, `:60`); both move to a
   port of their own, as the NXT's truth is on nxt-web's HTTP port, not its gate. The navigator
   cannot read them today (`lego-connect` relays only the gate's own methods,
   `libs/legoconnect/src/legoconnect/connector.py:30`, and a direct connection would be counted by
   `truth_connections`, `libs/runner/src/labrunner/remote.py:155-160`); the EV3's navigator test
   gains that count, which it does not check today.
9. **What stays:** the truth rule (ADR-0022: the navigator gets only the goal and the robot's
   sockets); Mission Control never imports `simhost` or `labrunner` (`scripts/check_boundaries.py:91`);
   a simulator is a host kind (ADR-0027).
10. **The LEGO robots share one approach; only the gate program differs** (the operator,
    2026-12-11). Each simulator keeps its robot's real gate program, with MuJoCo in place of the
    brick, so the simulation runs the same lease, deadman and stop rules the robot does: the NXT's
    gate is nxt-web on the PC (the NXT brick cannot run it), the EV3's is `ev3_gate.py` on the
    brick (ev3dev runs it). Already shared: the MuJoCo world (`nxt_lab.mj_world.MjWorld`, which
    `apps/ev3-gate/ev3_sim_mujoco.py:26` imports), `lego-connect`, the gate protocol, the navigator.
    Made one:
    - **one host kind**, LEGO on MuJoCo, with the gate program and the robot's model as parameters,
      in place of `nxt-mujoco-sim` and `ev3-mujoco-sim` (`libs/simhost/src/simhost/nxt.py`, `ev3.py`:
      the same restart, wait for the start pose, then `lego-connect`);
    - **one truth port** of the same shape for both, off the gate (with 8), in place of nxt-web's
      HTTP truth and the EV3 gate's `sim.truth`;
    - **one Mission Control adapter** for a LEGO gate, configured by what the gate reports, in place
      of `nxt.py` and `ev3.py` (`ev3.py` is already the NXT adapter on another socket);
      nxt-web's own page and recording stay the NXT's, because they are the real NXT's;
    - **one test**, run per robot and environment (7).

    A third LEGO robot (the Track3r, the Spike3r) is then a profile, a model and a choice of gate
    program, not new code.
11. **The host service: one per machine, and Mission Control asks it** (the operator,
    2026-12-11). This amends 2, 4 and 5 and reverses the first alternative below.
    - **What it is:** `simhost` becomes a service (`outpost-host serve`, ADR-0041), not a new
      component. It already starts the simulators and the gate programs, keeps their pid files and
      knows the robot's sockets.
    - **Its API:**
      - `environments`: robots and their environments on this machine, which are up, and for each
        up entry the gate's and the referee's addresses as the caller can reach them;
      - `up {robot, environment}`: answered at once, then polled;
      - `down {robot}`;
      - `status`: up, starting, failed and why, and who holds the lock;
      - `place {robot, start}`: restart the simulator at a start pose. It does not restart the
        referee that asked for it. For the LEGO robots the simulator runs inside the gate's
        process, so the gate and the connector restart with it.
    - **`down` and `place` refuse while the robot's referee has a goal running,** unless `force` is
      given.
    - **Reach and authentication** (the operator, 2026-12-11):
      - The host service binds loopback by default, as the referee and the EV3 gate do today
        (`libs/runner/src/labrunner/navapi.py:480`, `apps/ev3-gate/ev3_gate.py:11-12`), because they
        have no login.
      - When it is bound beyond loopback, so that Mission Control on another machine can reach
        it, `up`, `down` and `place` need a shared token (`OUTPOST_HOST_TOKEN`).
      - `environments` and `status` stay open, as Mission Control's STOP is.
      - The gate and the referee it starts follow the same rule.
    - **Mission Control's list of host services** is in the installation (`runfile.installation`,
      inside Mission Control's import boundary).
    - **The lock stays in the library:** `outpost_host` takes the per-machine lock in its reset and
      down, and the service is one holder of it. So the runner's tests, which call the library
      (7), stay serialised against the service. Only the wrapper `scripts/sim-lock` is retired.
    - **It starts the gate program and the referee as programs, not imports,** so it does not
      depend on the runner. It reads the installation, which adds `runfile` to its import table.
    - **What it replaces in 2:** `lab-up` and `lab-down` become the host service's `up` and `down`.
      The command line calls the same service.
    - **What it replaces in 4:** Mission Control lists the environments from its configured host
      services and asks for an `up` when the chosen one is not up. It still never names a
      simulator: it calls a URL, as it calls the referee and the Observatory.
    - **What it replaces in 5:** the host file per robot becomes the installation's entry per robot
      and environment (ADR-0041 decision 9).
    - **Placement (3) is split:** the referee still owns `runner.place` and its placement state.
      Placing, it asks the host service to restart the simulator at the start, instead of calling
      `simhost.reset` itself.
    - **Why the alternative is now chosen:** it was rejected as "a second process that duplicates
      `lab-nav-server`". It does not: the referee sits in front of one navigator for one run; the
      host service owns a machine's simulators and processes, which nothing owned (the gap this ADR
      exists for). It also lets the simulator sit on another machine.
    - **Real robots:** the host service on the machine beside a real robot brings up its gate
      program (nxt-web against the brick) and the referee. Placement answers `by_hand` (3).

### Amendment 1 (accepted by the operator, 2026-12-11)

The advisor's review of RFC-0045 found that decision 11's API cannot carry a test run or the
runner's challenge course without a host file:

- the scene is a flag fixed when the referee starts (`libs/runner/src/labrunner/navapi.py:490`);
- the course builds each seed's world and resets on it (`libs/runner/src/labrunner/challenge.py:64-74`);
- the course reads the truth from a host file (`challenge.py:81-82`, `:99`).

The proposed API changes:

- `up {robot, environment, scene?, profile_version?, referee?}`:
  - `scene` is sent by content, as the canonical scene JSON, and the service writes the world file;
  - `profile_version` selects a stored profile version, not a value (rule 1);
  - `referee: false` brings up the simulator, the gate and the connector without a referee, for
    the challenge course, which is its own referee (6). This avoids two navigators on one gate.
- `place {robot, start?, scene?}`: a simulator that cannot place (the duck) takes a scene with no
  start, as the course's re-framed scene (`libs/runner/src/labrunner/challenges.py:760-775`).
- `environments` also gives each up entry's truth address. The course reads the truth there with
  the library's readers.

### Amendment 2 (accepted by the operator, 2026-12-12)

The advisor's review at the first check-in (c7edf8d3) found that C2 built two parts of decision 10
differently from what it says, and that C1's test fixed three choices this ADR leaves open.

**Decision 10, built as written (no change to the decision):**

- **The NXT's truth port is read-only.** C2 left the NXT's truth on nxt-web's HTTP port, which
  also serves `/api/drive`, `/api/fire` and `/api/lock` (`apps/nxt-web/src/nxt_lab/web.py:44`).
  `truth_connections` counts a navigator's connection to it, so the truth rule holds, but the
  port is not "one truth port of the same shape". nxt-web `--sim` serves `/api/sim/truth` and
  `/api/sim/geometry` on a port of its own, as `apps/ev3-gate/ev3_sim.py` does.
- **The adapter is configured by what the gate reports.** C2 reads `gate_program` from the robot
  file (`apps/mission-control/src/mission_control/lego.py:315-318`), and C5 removes robot files.
  The adapter takes the program from the gate's `hello` name (`nxt-web`, `ev3-gate`).
- **The wait for the start pose is the gate program's, not one for both.** C2 gave the NXT the
  EV3's 60 s and 3 mm, where it had 15 s and 1 mm (`libs/simhost/src/outpost_host/mujoco.py:26-27`).
  Each gate program keeps its own, and the NXT's facts no longer list a gyro.

**Changes to the decision:**

1. **The installation entry per robot and environment** (decision 11, ADR-0041 decision 9). C1
   writes an installation with no such entry, but expects the host service to know the scene, the
   spawn pose and the gate. The entry is:

   ```json
   {"robot": "nxt-shooterbot", "environment": "mujoco", "host": "http://127.0.0.1:8050",
    "scene": "scenes/apartment/scene.json", "spawn": [0, 2.3, 1.5708]}
   ```

   (Amendment 7, 2026-12-21: the entry no longer names `scene` or `spawn`; the world is chosen at
   bring-up and the start is the world's.)

   The host service reads the entries for its own machine. Mission Control reads `host` to know
   whom to ask. The gate program is in the robot's `robot.json`, not here: it is what the robot
   is, not where it runs.
2. **A refused placement is a run state, not an HTTP error.** C1 expects the duck's
   `cannot_place` as a 4xx on `POST /goal-runs`. Under decision 3, placing happens after the run is
   inserted `queued`, so the refusal arrives as the run turning `refused` with reason
   `cannot_place`. One shape for every placement failure; Mission Control never needs to know the
   kind.
3. **The placement is recorded in the run.** C1 reads the first truth after the run leaves
   `queued`, by when the robot may have moved (6 cm at 0.3 m/s in one 0.2 s poll). The referee's
   `placement` gains `truth_pose`: the simulator's truth read once the restart has settled and
   before `goal.start`. The referee may read the truth; `truth_connections` counts only the
   navigator's connections. Mission Control copies `placement` into the goal run. C1 checks
   `placement.truth_pose` against the start within 0.05 m.

**Not in this amendment, recorded in the macro plan's tracker:**

- the robot file's speeds that override the profile (`apps/mission-control/robots.ev3-mujoco/ev3-mj-1.json`,
  `lego.py:333-334`; rule 1), and the EV3's gate address that cannot come from the installation
  (`lego.py:64`): both go with the robot files in C5;
- the gate programs as one component and the MuJoCo world as a library (consolidations 2 and 6),
  which the macro plan put in C2 and C2 did not do.

### Amendment 3 (accepted by the operator, 2026-12-13)

What phase C built that the decisions above do not say, and two decisions the operator took
after the advisor's review of phase C.

**Built, recorded here:**

- **The installation's top-level `simulators` key** holds a machine's own settings per
  simulator (`simulators.pollen`: `microduck`, `microduck_rl`, `cargo_bin`), which are no
  robot's and no entry's (`libs/runfile/src/runfile/installation.py`).
- **Entry keys `takeover` and `referee`.** `takeover` is the client names that may take the
  control lock in that environment; `referee` is `{"truth": false, "rtf_low": number}`, the
  referee's `--no-truth` and `--rtf-low`.
- **`/environments` gives the host's own description** (`host_json`) for an entry that is
  starting or up, so the referee reads its simulator host from the service and no host file.
- **Several robots up at once.** Decision 5's "one simulator is up at a time" is superseded:
  the service keeps a slot per robot, each entry has its own state folder, and ports are free
  ones. The machine lock still serialises each bring-up, placement and take-down.

**Decided 2026-12-13, built the same day:**

- **The truth port answers only with a token** (ADR-0022). The host service makes a token per
  `up` and gives it to nxt-web's and the EV3 simulator's truth server in the environment
  variable `OUTPOST_TRUTH_TOKEN` (never an argument), and to the referee the same way. A truth
  request without `Authorization: Bearer <token>` is `401`. The navigator's process is started
  without the variable (nor the host service's own token), and a test checks it. `/environments`
  shows `truth_token` only to a caller that gave the service's token or, when the service has
  none (loopback only), to a loopback caller: it cannot tell the navigator from another local
  caller, so the navigator is protected by not being given the service's URL.
  A `place` keeps the token (the referee holds it for the life of the `up`).
- **The duck's body server cannot take a token.** It is Pollen's code (`mjlab_microduck`
  `body_server.py`, a TCP line server with no authentication), and Pollen's repository is not
  patched. For the duck the navigator's connection stays counted (`truth_connections`; it is a
  persistent connection), and that is the limit of the rule for it.
- **With `referee.truth: false` (`--no-truth`) the connections to the truth address the host had
  are still counted**, by the goal's watch, though nothing reads the truth.
- **The start pose the navigator is told is the measured truth.** A goal whose `start_pose` is
  the pose the referee placed the robot at is given to the navigator with the truth the referee
  read once the placement settled, for every kind. The duck's driver keeps `STAND_TOL` as its
  bound for "stood at the dock" (the truth read 0.054 m and 0.044 rad off the dock in the
  `make test-core-path` run).
- **`real` entries.** The host service has a `real` driver: nothing is started and nothing is
  moved; the gate is the address `robots.<robot>.connections` names (`nxt-gate`, `ev3-gate`),
  there is no referee and no placement. The real NXT is an entry on `nxt-shooterbot` and the
  real EV3 on `ev3-track3r` (registered 2026-12-13, its `robot.json` backend `ev3-gate`); no
  robot file sets a speed or a battery value. The Track3r's profile declares no speed, so its
  adapter is refused until one is measured (RFC-0044, phase E).

### Amendment 4 (accepted by the operator, 2026-12-14)

What the host service's hardening pass (OPEN-ITEMS W5) built that changes a decision above or
the text of amendment 3. Each is built and tested; the operator decides whether it stands.

- **The gate and the referee follow decision 11's rule** (changes decision 11, "the gate and the
  referee it starts follow the same rule", which was not built). Bound beyond loopback, the gate
  programs' server (`outpost_gate`, so nxt-web and the EV3's gate) and `lab-nav-server` refuse to
  start without `OUTPOST_HOST_TOKEN`. The gate asks for the token in `hello {token}` and refuses
  every method but `robot.stop` until it has it (STOP only makes the robot safer, so it stays
  open, as Mission Control's does); the referee asks `params.token` in every request, because a
  caller opens one connection per call. Loopback stays open. The clients send it when the variable
  is set. **Consequence to decide:** the real EV3's gate, started on the brick with
  `--host 0.0.0.0`, no longer starts without `OUTPOST_HOST_TOKEN` in its environment, and
  Mission Control must have the same one.
- **The truth token is never in `/environments`** (supersedes amendment 3's "shows `truth_token`
  only to a caller that gave the service's token or, when the service has none, to a loopback
  caller"). The referee gets it at launch, by environment; a caller that must read a LEGO robot's
  truth asks the referee, `runner.truth`. **Open:** the challenge course brings the simulator up
  with `referee: false` (decision 6) and reads the truth itself; for the LEGO robots it has no
  way to the token now. W6 needs one: the course reading the truth through a referee of its own,
  or a token the service gives to the one caller that started that `up`. Not decided here.
- **The service keeps a record on disk** so a restarted service can adopt what it left:
  `host.json` (the host's description and the truth token, mode 0600, in the entry's folder) and
  `up.json` (environment, referee address). **To decide:** the truth token is now in a file in
  the state folder, readable by its owner as the referee's own environment is.
- **A scene sent by content is named by a checksum of its canonical JSON** (`scene-` and 16 hex
  digits), by the referee for `up` and for `place`, not by the id the sender gave it.
- **Placement is waited for by progress, not by one bound** (changes the wait in decision 3): the
  service's `/status` has `progress {phase, try, of, step}`, and the referee gives a placement up
  when no new step has come for one restart's bound and a minute (480 s), not after 2640 s in all.
- **A `real` entry takes no simulator lock** (it starts no simulator).
- **`/environments` marks a restart:** a placing row keeps its addresses and says
  `restarting: true` beside `up: false`.
- **Mission Control** takes an environment down (`POST /robots/{id}/environment/down`) and keeps
  the environment the operator chose in its store (schema 8): amends C5's "in memory, not kept
  across a restart".

### Amendment 5 (accepted by the operator, 2026-12-14)

What the challenge course needed to run the LEGO robots (OPEN-ITEMS W6), and the open point of
amendment 4. Each is built and tested; the operator decides whether it stands.

- **The truth token has one reader per `up`: resolves amendment 4's open point.** An `up` with
  `referee: false` has no referee of ours; its caller, the batch course, is its own referee and
  reads the truth itself. It asks `POST /truth-token {robot}`, authorised as `up`, `down` and
  `place` are (the service's `OUTPOST_HOST_TOKEN` when it has one, open on loopback otherwise).
  The service answers `200 {truth_token}` once per `up` and remembers one bit, `truth_claimed`:
  kept by `place` (the token is kept too), forgotten by `down` and a new `up`, set on an entry the
  service adopted (a restarted service never gives it out). Refused: `409 claimed`, `409
  has_referee` (that caller asks the referee, `runner.truth`), `409 not_up`, `404 no_token` (the
  duck's body server and a real robot's host take none). `/environments` and `host_json` stay
  free of it. A course that finds the token claimed by another caller is refused `claimed` and
  names `outpost-host down` as the way out: it never takes a robot down under a holder that may be
  running (Fable review of phase C, 2026-12-15; before it, the course took it down and up again).
- **How the course keeps it from the navigator.** It asks before it starts any navigator, holds
  the token in the memory of its own process (the sampler's host), and never in an environment
  variable, an argument, a file or a run's records; a test checks the navigator's environment and
  arguments with the token held. A navigator that asked the service later would find it claimed.
- **What this does not stop** (as amendment 3 says of the navigator in general): a process of the
  same user that reads the course's memory, or `host.json` (mode 0600), or asks the service
  before the course does when the service has no `OUTPOST_HOST_TOKEN`. The rule against the
  navigator stays the connection count (`payload_truth_connections`), the environment test and
  not being given the service's URL. Alternatives rejected: the course reading `host.json` (it
  would open the installation's state folder again, which amendment 1 closed, and bind itself to
  a private file's format) and a referee of the course's own (a JSON-RPC hop under a sampler that
  needs the raw rate, against decision 6).
- **A scene sent by content says where the robot starts.** A `start: [x, y, yaw]` in the scene
  (the challenge frame's origin facing +x, `outpost_runner.scene.START`) is the pose the host
  service stands a LEGO robot at, in `up` and in `place`; a request's own `start` wins, then the
  entry's `spawn`. Before this the course's scenes were framed for a robot that starts at the
  entry's spawn, the apartment's (0, 2.3), which is inside a wall of a challenge's world.
- **The course has a navigator for the LEGO robots.** Their registrations name a `payload`,
  `navcore.generic_payload` (the core's navigator as the course's payload, the navigator API's
  counterpart). A robot whose localisation draws no map is handed the seed's scene as its map
  (`map_mode: scene`'s own conversion, `scenemode.hand_over`) and the pose it stands at on it,
  the way the referee does for a goal; the course reads the scene, the navigator is given a
  file. The robot's socket being its gate's, the navigator takes the lease under the name
  `lab-challenge`.
- **The LEGO truth port answers the chassis's height** (`z`, beside `pose`), from both gate
  programs, so the evaluator's fall check (`evaluator.fall_z_m`) reads a height and not the 0 the
  reader used before (which made every run a fall).
- **To decide (profiles are the operator's):** the evaluator ignores an obstacle whose underside
  is above `footprint.overhead_clear_m`; the NXT's and the EV3's profiles name none, so the
  course uses `footprint.height_m` (0.12 and 0.115 m), the robot's own height, for them, as the
  evaluator already takes `alert_m` as `radius_m` where it is absent. **Not changed:** the seed
  draws of challenges 24 to 31 test a path with the duck's footprint and overhead constants
  (`challenges.PATH_R_M`, `OVERHEAD_M`); a seed's draw is frozen (datasets name it), so the
  LEGO robots run challenges 1 to 23 as built, and 24 to 31 wait for that decision.

### Amendment 6 (accepted by the operator, 2026-12-19)

What closing the real duck's two core-path gaps (DUCK-BRINGUP N1, N2) built, and the operator's
answer to the contradiction it found between amendment 3 ("nothing is started") and decision 11
(the service brings up the gate and the referee).

- **The service starts the referee on `real`** (changes amendment 3's "there is no referee"). A
  `real` entry's `up` gives a host of kind `real`, which holds the gate and the navigator's
  sockets the installation names and no truth; the referee runs the navigator against it with no
  placement (`by_hand`), `runner.truth` refused (`no_truth`) and no evaluator truth. A run's
  record says `real`. The referee refuses a `real` host when the installation names the `sim`
  variant for the robot.
- **The operator starts the robot's own programs, for now.** On `real` the service starts
  nothing in front of the robot: the real LEGO robots' connector (`outpost-connect`) and the
  duck's gate run by hand before `up`, and `robots.<robot>.connections` names their sockets (the
  duck's Unix-socket gate, `duck-gate`, and each robot's `-robot`, `-depth` and the duck's `-map`
  sockets). The duck's `robotd` is a gate program on `real` only. Whether the service starts the
  connector is decided after a real robot has run (operator, 2026-12-19).
- **Built and tested on stand-ins only** (`libs/simhost/tests/test_real.py`,
  `libs/runner/tests/test_navapi_real.py`, `apps/mission-control/tests/test_real_core_path.py`);
  no real robot has run on it.

### Amendment 7 (accepted by the operator, 2026-12-21): the world is chosen at bring-up

[RFC-0048](../rfc/RFC-0048-one-map-and-the-world-at-bring-up.md) (the operator: "why would robot
bring a scene in the installation file? That completely makes no sense"). Changes decision 11 and
amendment 2's entry:

- **An installation entry names no world and no start.** The entry is `{robot, environment,
  host}`, with `takeover`, `referee` and `allow_real_runs` as before; `scene` and `spawn` are
  refused, saying where they went (`runfile.installation`, `WORLD_KEYS`).
- **Every simulated `up` names its world** (`up {robot, environment, scene, ...}`; a `real` one
  none): by id (`scenes/<id>/scene.json`, as Mission Control's card sends it), by content (the
  runner's courses and an evaluation's arm) or as a file. With none the service refuses
  409 `no_scene`; the referee's `apartment` default is gone.
- **Where a robot starts is its world's** (`starts` in the scene format, RFC-0048 point 2): the
  start of an `up` is `starts[robot]`, else `starts.default`, else a content scene's single
  `start`. The duck's dock is its world's start for it, which must be Pollen's dock, the scene's
  origin (refused `bad_scene` otherwise). A restarted service reads a robot's start from its up
  record.
- **Built and run** (2026-12-21): this machine's installation lost its entries' `scene` and
  `spawn` (the operator's go), the host service restarted on the new code, and the deployed
  Mission Control brought the duck, the NXT and the EV3 up in the apartment, each at its start.

### Amendment 8 (a default chosen by the agent, 2026-12-22, open for the operator to change; built against stand-ins): `real` starts one program, the sensor reader

The plan's number for this was "amendment 6"; amendments 6 and 7 exist, so it is 8. The operator did
not decide this: it is the session default of integration step d
([ADR-0042's amendment of 2026-12-22 (second)](ADR-0042-one-sensor-viewer.md)), the plan's own
recommendation. It changes amendment 6's "On `real` the service starts nothing in front of the robot"
for one program.

- **`real` starts the sensor reader, and only it, when the robot's profile names a sensor page whose
  page has a `driver`.** The connector and the robot's gate stay the operator's, by hand. The reader
  is `outpost-sensor serve` as a program (`start_daemon`, pid file `outpost-sensor-<robot>.pid`),
  given `--device` (the page's driver), `--serial` (the unit's), `--gate` (the robot's gate address)
  and free ports (`0`); its addresses join the entry's row as `sensors`.
- **`Real` gets `restore` and `programs`.** `Service.adopt` skipped a driver with no
  `restore`, and a
  restart would orphan the reader and leave the USB device held. The reader is adopted by its pid
  file and address file as the simulated entries' is (`outpost_host.reader`); `down` stops it by
  `terminate`, which waits until every thread of the process is gone.
- **No simulator lock.** `Real` keeps `starts_simulator = False`: the reader is outside the machine's
  simulator lock. A simulated entry never starts a real reader.
- **A reader that fails does not fail the robot.** The reader's start is a step after the robot's;
  its failure is `sensors.<name> = {state: "failed", reason}` in the row and the robot stays up.

Built 2026-12-22 (integration step d5 and d6): `libs/simhost/tests/test_real.py` (the real driver
with a stub reader program: up, row, adoption by the reader alone, down, a failing reader, a
missing unit) and Mission Control's `tests/test_real_core_path.py` (libs/sensor's fake reader on a
fake brick). `Real` itself is unchanged: it already had `restore` and `programs` (empty); the
service's `adopt` now counts the reader as the entry's program. Not run: any real camera or robot.

## Consequences

### Positive

- An operator, a test and a test run drive a simulated robot the same way, so a test that passes
  proves the operator's path.
- RFC-0021's "the runner resets the host per goal" holds for Mission Control's goals too.
- Several robot entries on one machine, brought up one at a time.

### Negative

- A placed goal restarts the simulator and the navigator: 15 to 60 s before the run leaves
  `queued`. The gate's link and the navigator's lease drop with it; Mission Control's adapters
  reconnect (`apps/mission-control/src/mission_control/nxt.py:345-352`, `duck.py:272-280`).
- The duck cannot be placed: its goals start at the dock until Pollen's body server can place the
  trunk (a patch to Pollen's simulator, its own decision). Re-framing the scene so the start is its
  origin (RFC-0028 open question 3, `challenges.py`) was not chosen: it moves the site frame.
- The NXT's and EV3's navigator tests and `sim_duck.py` are rewritten on the host service (11).

### Neutral

- The real robots: the host service beside a real robot brings up its gate program (where the gate
  is not on the robot itself) and the referee (11); placement is the operator's hand. Built when a
  real robot runs.
- Another simulator (Gazebo, for one) is one more host kind: bring-up, reset at a start, down, its
  truth on its own port, the robot's sockets. Gazebo can set a pose without a restart, so its kind
  may place faster. Its connector (Gazebo's topics to the gate and depth sockets, as `lego-connect`
  does for the bricks) is the work; Mission Control, `lab-nav-server`, the navigator and the
  Observatory do not change.

## Alternatives considered

- **A simulator service with its own API that Mission Control calls:** first rejected as a second
  process duplicating `lab-nav-server`; chosen on 2026-12-11 as the host service (11), which
  owns a machine's processes, not a run.
- **Mission Control starting `simhost` as a separate process:** Mission Control would name hosts and
  kinds, against ADR-0027 decision 1 ("Mission Control the same for every kind").
- **A simulator-only placement method on the robot's gate:** against ADR-0027 decision 2, and it
  widens the truth-rule hole the EV3's `sim.truth` already is.
- **One combined choice, a robot entry ("the NXT in MuJoCo"):** simpler, as robot files are today;
  the operator prefers a robot and an environment chosen apart, and the entries stay underneath.

## Open for the operator

Decided by the operator on 2026-12-11: two choices, robot then environment (4); a placed goal
restarts the simulator, a clean run (3); the duck's goals start at its dock until Pollen's simulator
can place it (3).

Also decided on 2026-12-11:

- the LEGO robots on one approach (10);
- Mission Control asks a host service per machine for environments and bring-up (11);
- the host service is local-only by default, and needs a token for `up`, `down` and `place` when
  reachable from the network (11). The tailnet as the only protection, and same-machine-only, were
  not chosen.

Still open:

1. The restart's real cost: 15 to 60 s is read from the code's timeouts, not measured.

The names in decisions 1 to 10 are today's (`lab-nav-server`, `lab-up`, `simhost`); ADR-0041 maps
them to the new ones. "A simulator is a host kind" (9, ADR-0027) is, in ADR-0041's words, "a
simulator is an adapter of the host".

## Not checked

Whether nxt-web and the EV3 gate can serve a second port as written in 8; the NXT's dead reckoning
after a placement; Mission Control's step loop for a `queued` run that has not called the
navigator yet. Nothing was run.

# How the platform fits together

**Date: 2026-12-23. Checked against main at `d829751c`** (the tree of `ba07b88f`, the last deploy, plus
two documentation commits). Each claim was read in the code or in the document named beside it. The
earlier version (dated 2026-12-20, checked against `94c5af55`) is replaced; what it got wrong is
listed in [What changed since 2026-12-20](#what-changed-since-2026-12-20).

Built and decided are kept apart. A line says **Built** (on main, with a test) or **Decided, not
built** (an accepted or proposed document, no code). "Run" means run on the real thing: most of the
real-robot path is built on stand-ins and has not run.

The goal (the operator, 2026-11-19): **a robot platform where we can load any robot.** A robot
brings what it is; a simulator brings what it provides; the navigator is the part under test; the
runner evaluates it; every run is recorded one way and read one way; the operator drives it all
from one place. This page is the map: the pieces, what each knows, how a goal and a run flow
through them, and where each one lives. The decisions behind it are in the RFCs and ADRs it links;
the platform-wide ones are the [architecture ADRs](adr/README.md#architecture), and every RFC
decision is a row of [the decision inventory](adr/INVENTORY.md).

## The core model

The operator's model (2026-12-11, [`AGENTS.md`](https://github.com/chipi/outpost/blob/main/AGENTS.md)),
which every design is checked against:

1. **A library of robots.** A registered robot is `robots/<robot>/` with a `registration.json`, a
   `robot.json`, a `profile.json`, its plugins, models and meshes. Registered today (the five
   `registration.json` files): `duck`, `nxt-shooterbot`, `ev3-base`, `ev3-track3r` and `bench-rig`
   (a rig with no drive that holds one sensor still, for the Workshop's benches).
   `ev3-spike3r` has a profile and no registration (parked, [LEGO-V1](wip/LEGO-V1.md)).
2. **One or more simulators**, each a host kind (ADR-0027): MuJoCo for the LEGO robots (ADR-0039)
   and Pollen's simulator for the duck. Gazebo is planned, not built.
3. **Mission Control drives missions** with a selected robot in a selected environment: a simulator
   its registration supports, or `real`.
4. **Every run lands in the Observatory**, with what produced it.

Test runs, challenges, before and after comparisons and the Workshop's benches use the same
bring-up, placement and navigator path ([ADR-0040](adr/ADR-0040-the-core-path.md)). A path that
works only in a test, a script or a runner that assembles its own stack is a gap in the core path,
fixed there. One bench is the stated exception: the rig has no navigator, no goal and no scenario
suite, so `make test-core-path ROBOT=bench-rig` is refused (`Makefile`) and `make test-bench-rig`
runs its session instead.

## The map

![The lab map: the operator and Mission Control decide; the runner evaluates; the navigator drives
through the gate to a robot; each robot runs in a simulator (a host kind) that gives the truth; runs
are recorded and watched; the learning arc trains a local controller](assets/lab-map.svg)

Colour is a component's role: blue is what the operator uses (Mission Control, the Observatory),
green the platform's own code, red a robot, purple a simulator (a host kind), amber the operator's
own projects, grey where we plan; a dashed box is designed or planned, not run. The figure predates
the host service and the Workshop, and still shows the Burger and Gazebo as plans (the Burger was
replaced by [two modernised LEGO robots](wip/MVP2-TWO-LEGO-ROBOTS.md)). Read the sections below for
the path a goal takes today. The design choices behind the figure, one line each:

| Decision | In one line |
| --- | --- |
| [ADR-0022](adr/ADR-0022-the-truth-rule.md) | The navigator sees only what a real robot gives it; the truth is the runner's |
| [ADR-0023](adr/ADR-0023-the-layer-model.md) | A robot fills fixed layers with its own named, versioned plugins |
| [ADR-0035](adr/ADR-0035-a-robot-is-a-type-of-robot.md) | One navigator for every robot: plugins by capability, the map is the core's, a location is a site |
| [ADR-0020](adr/ADR-0020-robots-behind-our-own-interfaces.md) | Robots sit behind our own interfaces; robotd and ROS 2 are peer robot types |
| [ADR-0024](adr/ADR-0024-who-can-stop-or-act.md) | One gate per robot, STOP always works, irreversible acts are the operator's |
| [ADR-0038](adr/ADR-0038-apps-on-one-platform.md) | Apps on one platform: one writer per kind of state, a small STOP path, viewers never command |
| [ADR-0026](adr/ADR-0026-goals-are-the-unit-of-operation.md) | Goals are the unit of operation; an LLM never moves a robot |
| [ADR-0027](adr/ADR-0027-simulator-first.md) | A simulator is a host kind; the platform keeps wall time; real runs rehearse first |
| [ADR-0028](adr/ADR-0028-the-learning-lifecycle.md) | The method moves between robots, a model is its checksums, the operator promotes |
| [ADR-0029](adr/ADR-0029-contact-and-proximity.md) | Contact is the simulator's collision; the footprint circle is a proximity alert |
| [ADR-0007](adr/ADR-0007-run-file-format-2.md) | Every run is recorded one way (format 2, MCAP) |
| [ADR-0036](adr/ADR-0036-one-register-of-seams.md) | Every seam has an owner, a version, a shape and a test; one error table on every socket |
| [ADR-0039](adr/ADR-0039-lego-simulated-in-mujoco-only.md) | The LEGO robots are simulated in MuJoCo only |
| [ADR-0040](adr/ADR-0040-the-core-path.md) | The core path: a host service brings a robot up in an environment; the referee places and runs it |
| [ADR-0041](adr/ADR-0041-one-ecosystem-one-naming.md) | One name (outpost), components by role, no robot names in commands |
| [ADR-0042](adr/ADR-0042-one-sensor-viewer.md) | One sensor viewer; the reader's remote entrance is view only (amendment of 2026-12-23) |
| [ADR-0043](adr/ADR-0043-where-the-lab-keeps-its-files.md) | One root, `data`, with fixed names under it |

Where the work stands: [BEFORE-MVP2](wip/BEFORE-MVP2.md) is the plan and
[the newest handover](wip/HANDOVER-2026-12-23.md) the pick-up point.

## The rule everything follows

**The navigator sees only what a real robot would give it.** In a simulator the truth (where the
robot really is) is known, and it is tempting to use it; but a navigator that reads it is not being
tested, and a real robot has none. So the truth is the runner's alone: for evaluating, for the
safety guardrails a real robot would report itself, and for the recording. The navigator gets the
robot's connections (its sensors, its motors, its map) and a goal (a prior map too, when one is
handed over: ADR-0022's amendment of 2026-12-08).

**Built: three checks keep it** (`AGENTS.md` rule 2):

1. **The import table**, `scripts/check_boundaries.py`: `navcore` may import only `runfile`,
   `worldmodel` and `robotgate`, never `outpost_host`, the runner or a robot.
2. **`FORBIDDEN_MODULES`**, in the same script. The navigator's units (`navcore`, `duck_nav`) may
   not import `runfile.installation`, `runfile.registry`, `runfile.catalog.default_data`,
   `runfile.index.default_index`, `runfile.provenance` or `runfile.sensorreaders`; `navcore` also not
   `runfile.scenefile` or `runfile.scenemap`. It gets everything as arguments.
3. **The referee's count of connections to the truth.** `outpost-runner referee` looks every 2 s at
   the navigator process's TCP connections to the truth's port and the referee's own port
   (`truth_connections`, `libs/runner/src/outpost_runner/remote.py`; its report is `runner.status`,
   described in `navapi.py`). A batch course counts the same and records it as
   `payload_truth_connections` (`libs/runner/src/outpost_runner/challenge.py`).

A fourth, from the core path ([ADR-0040](adr/ADR-0040-the-core-path.md) amendments 3 to 5): **the
truth port of the LEGO robots answers only with a token.** The host service makes one per `up` and
gives it to the truth server and the referee by environment variable, never to the navigator
(the navigator's environment is an allowlist, `libs/runfile/src/runfile/childenv.py`,
since 2026-12-25, RFC-0053 part 2: none of `OUTPOST_INSTALLATION`, `OUTPOST_HOST_TOKEN` or
`OUTPOST_SENSOR_TOKEN` is on it, and a secret pattern in a name outranks the list). A batch
course asks for the truth token once per `up` (`POST /truth-token`, `hostsession.py`). The
simulated duck's body server is Pollen's code and takes no token: for the duck the count of
connections is the whole rule. A
simulator-only method on a robot's gate port would be a hole in the third check (the EV3's
`sim.truth` was one; it has a port of its own).

**Not covered by the checks:** a process of the same user that reads the course's memory or the
mode-0600 `host.json`, and any caller that asks an unprotected host service before the course does
(ADR-0040 amendment 5, "What this does not stop").

## Naming

**Built** (ADR-0041): the system is **outpost**. Packages are `outpost_*` (`outpost_host`,
`outpost_runner`, `outpost_connect`, `outpost_gate`, `outpost_mujoco`, `outpost_brick`,
`outpost_sensor`, `outpost_workshop`; `runfile`, `robotgate`, `navcore`, `missions` and `worldmodel`
keep theirs). One command per component with a verb: `outpost-runner referee`, `outpost-host
serve`, `outpost-gate`, `outpost-connect`, `outpost-sensor`, `outpost-workshop`, `mission-control`,
`observatory`. Variables are `OUTPOST_*`. A robot is always a value (`--robot`, `ROBOT=`), never
part of a command. A simulator is named by program: `pollen`, `mujoco`; an environment is a
simulator's name or `real`. The host kinds in code are `pollen-duck-sim`, `mujoco` and `real`
(`KINDS` in `libs/simhost/src/outpost_host/kinds.py`).

The repository is `chipi/outpost` and the site `chipi.github.io/outpost` (renamed 2026-12-20).
**Decided, not done** ([RENAME-OUTPOST](wip/RENAME-OUTPOST.md) steps 3 to 6): the names running
programs match on (the simulator lock's file `robotics-lab-sim.lock`, the gate's name
`robotics-lab-gate`, the telemetry names and dashboard, the compose project), then the machines'
folders. Old runs keep the simulator names they were written with (`pollen-duck-sim`); nothing
converts them.

## The library of robots, the profile and its versions

**Built.** A robot is a folder under `robots/` with three files:

- `registration.json`: its name, `status`, its environments (each `draft` or `verified`, a
  `verified` block holding the commit, the profile's checksum and the check file:
  [RFC-0046](rfc/RFC-0046-bring-your-own-sensor.md) CAT-5), its `payload` and `navigator_api`
  commands, its operator tools. Today the duck is verified in `pollen`; the NXT, the EV3 base and
  the Track3r in `mujoco`; every `real` entry and the bench rig's two are `draft`.
- `robot.json`: who it is and how it runs (its `backend`, which gate program: `nxt-web`,
  `ev3-gate` or `robotd`).
- `profile.json`: every value of the robot ([RFC-0020](rfc/RFC-0020-robot-profiles-and-plugins.md)).

**The profile is the only source of a robot value** (`AGENTS.md` rule 1,
[RFC-0044](rfc/RFC-0044-simulator-and-real-values.md), Accepted 2026-12-18). It has a base and
`variants.sim` and `variants.real`; `runfile.profile.load_profile(path, variant)` merges them, and a
number that differs between variants must carry `measured` and `why`. Today every real value is the
simulator's until a real measurement separates them. `profile_version` (4 in all six profiles) is the
format's version, read alone ([ADR-0034](adr/ADR-0034-one-version-of-each-file-format.md)); it is not
the stored version below.

**A robot with no drive** is declared, not inferred: `body.drive` is `"none"`
(`runfile.profile`; `locomotion` is no longer required). A world built for it has no wheels,
motors or tachos (`libs/mujoco`), the simulated brick refuses `robot.move`, the host service
starts no connector for it, and Mission Control keeps its adapter up but refuses a goal
(`no_drive`, 409) and disables the goal controls. The bench rig is the one such robot.

**Stored versions.** Each machine keeps every version a robot's profile has had
(`runfile.profilestore`): `<state>/profiles/<robot>/1.json, 2.json, ...` and `current`, written by
Mission Control (an operator's change is a new version, used from the next run) and read by the
runner. A version's identity across machines is its checksum. The referee evaluates by the version it
reads at each `goal.start`. **Since 2026-12-22 every official run keeps a copy of the profile it was
judged by** (`evaluator_profile_copy`: checksum, variant, profile), written by the referee and never
given to the navigator, so the Observatory, which cannot read the profile store, judges a run by the
values that judged it ([RFC-0050](rfc/RFC-0050-the-run-debrief.md) section 4.2).

**RFC-0044's build.** Steps 0 to 5, 6a, 6b and 7 are on main (the guard is
`scripts/check_profile_sources.py` against `scripts/profile_sources.allow.json`, `tracked_max` 0).
RFC-0044 is not closed; see [OPEN-ITEMS](wip/OPEN-ITEMS.md).

## The layers

Every autonomous robot answers the same questions, so the platform's core is a fixed set of
**layers**, and each robot fills each layer with its own **plugins**
([RFC-0025 section 3.12](rfc/RFC-0025-mvp1-to-mvp2.md), [ADR-0023](adr/ADR-0023-the-layer-model.md)).
A plugin is named and versioned (`tof8x8@1`, `mapd@1`, `rules@1`, `learned@<sha8>`); its **provider**
is `ours` or `robot`.

| Layer | Its question | Duck | NXT, EV3 base |
| --- | --- | --- | --- |
| Sensing | What do the sensors report now? | `tof8x8@1`; `duck-head@1` (looking) | `range1d@1`; `looking@none` |
| Localisation and mapping | Where am I, what is around? | `mapd@1` | `dead_reckoning@1`, no map |
| Planning and behaviour | Which goal, which route, what when stuck? | ours | ours |
| Local control | What to do in the next second? | `rules@1`, or `learned@<sha8>` | `rules@1` |
| Safety (cross-cutting) | Must it stop now? | an ordered list in the profile | the same |
| Locomotion | How is the motion produced? | `duck-walk@1` over Pollen's walker | `diffdrive@1` |

**Decided, not built:** the layers as a profile block called `layers`. Today the block is called
`plugins` and names five entries (`locomotion`, `range_sensing`, `localisation`, `looking`,
`local_controller`, as in `robots/duck/profile.json`); the validator requires `plugins`. RFC-0025's
step 2 renames the block and migrates every stored profile in one step. The MVP 2 robots in the
earlier table (a Burger) are replaced by [two modernised LEGO robots](wip/MVP2-TWO-LEGO-ROBOTS.md),
decided and not built.

What moves between robots is the method, not the plugin: a learned local controller is trained on
the robot's own body and sensor, evaluated in the lab against the rules, and a model declares its
robot and layer and is named by its checksum, never a path
([ADR-0028](adr/ADR-0028-the-learning-lifecycle.md)). **Built:** a `real` profile that names a
learned controller is refused.

## Simulators, the host service and environments

**A simulator is a host kind** ([ADR-0027](adr/ADR-0027-simulator-first.md),
[RFC-0028](rfc/RFC-0028-host-kind-contract.md)): everything that knows a simulator (reset, the
robot's connections, a truth reader, a world writer, a contact source) sits behind its kind in
`libs/simhost` (package `outpost_host`). Built kinds: `pollen-duck-sim` (Pollen's simulator and body
server, the duck; environment `pollen`), `mujoco` (our MuJoCo world of the LEGO robots and the bench
rig, the gate program a parameter; environment `mujoco`) and `real` (no simulator, no truth;
environment `real`). Gazebo is one more kind, decided and not built.

**Built: the host service** (`outpost-host serve`, ADR-0040 decision 11), one per machine, on
`127.0.0.1:8050` by default (`DEFAULT_BIND`, `libs/simhost/src/outpost_host/service.py`). It owns a
machine's simulators and gate programs; Mission Control asks it, the runner asks it, a person asks
it with `outpost-host up|down|place|status|environments`.

- **API:** `GET /environments` (robots and their environments, which are up, an up one's gate,
  referee and truth addresses), `GET /status`, `POST /up {robot, environment, scene?,
  profile_version?, referee?}`, `/down`, `/place {robot, start?, scene?}` and `/truth-token`. `up`
  answers at once and is polled; `down` and `place` refuse while the referee has a goal running,
  unless forced.
- **Reach:** loopback by default with no token; bound beyond loopback it needs `OUTPOST_HOST_TOKEN`
  for `up`, `down` and `place`, and so do the gate programs' server and the referee (amendment 4).
  `environments` and `status` stay open, as STOP is.
- **One entry per robot and environment** in the installation file (`environments`: robot,
  environment, `host`, `takeover`, `referee`, `allow_real_runs`; no world and no start: the world is
  chosen at bring-up and the start is the scene's `starts`, amendment 7,
  [RFC-0048](rfc/RFC-0048-one-map-and-the-world-at-bring-up.md)). Several robots may be up at once,
  each with a state folder and free ports of its own (amendment 3); the machine's simulator lock
  serialises each bring-up, placement and take-down, not the robots' lives. No goal has run on two
  simulated robots at the same time.
- **Placement is the referee's, through the host service** (`runner.place`): a placed goal is a
  clean run, a restart of the simulator at the start pose. The duck's simulator cannot place the
  trunk: a goal away from the dock is refused `cannot_place`. A host with no truth answers
  `by_hand`. Since 2026-12-23 a goal placed by a start pose waits for the navigator's first state,
  as one with a prior map does (`navcore`).
- **A scene is sent by content** and named by a checksum (`scene-` and 16 hex digits,
  `runfile.scenefile`); a scene may say where the robot starts.
- **The service keeps a record on disk** (`host.json`, `up.json`) so a restarted service adopts what
  it left.

**Built on stand-ins, never run on a robot: the referee on `real`** (amendment 6). The host service
gives a `real` entry a host of kind `real` (`Real`, `drivers.py`) holding the sockets the installation
names and starts the referee, which runs the navigator with placement `by_hand`, no truth,
`runner.truth` refused (`no_truth`) and a run record that says `real`. **Amendment 8 (2026-12-22,
a default the agent chose, open for the operator to change; built on stand-ins):** `real` also
starts the sensor reader, and only it, when the robot's profile names a sensor page whose page has a
driver; a reader that fails does not take the robot down. The real LEGO robots' connector and the
duck's gate still run by hand before `up`. Tests: `libs/simhost/tests/test_real.py`,
`libs/runner/tests/test_navapi_real.py`, `apps/mission-control/tests/test_real_core_path.py`.

## The pieces

| Piece | Its job | Knows | Never knows | Where | Its contract |
| --- | --- | --- | --- | --- | --- |
| **Robot profile and its plugins** | What a robot is: its size, speeds, sensors, error budget; which plugin fills each layer | The robot | Any machine, any run | `robots/<robot>/profile.json`; the duck's plugins in `robots/duck/src/duck/plugins/`, the capability plugins any robot names in `libs/navcore/src/navcore/plugins/` | [RFC-0020](rfc/RFC-0020-robot-profiles-and-plugins.md), [RFC-0038](rfc/RFC-0038-navigator-for-any-robot.md) |
| **Host service and host kinds** | A machine's simulators and gate programs: bring up, place, take down; the truth, the scenes; the sensor reader of a `real` entry | The machine and its simulators | Any navigator | `libs/simhost` (`outpost_host`) | [ADR-0040](adr/ADR-0040-the-core-path.md) decision 11, [RFC-0028](rfc/RFC-0028-host-kind-contract.md) |
| **Navigator** (the payload) | The brain: localise, plan, walk to a goal, explore | The robot's sockets and profile | The truth, the installation, the scene | `libs/navcore` (the robot-neutral core), `libs/legoconnect` (`outpost_connect`, the LEGO robots' robot side), the duck's `duck.nav`, `duck.payload` | the navigator contract, version 1.12 (`runfile.navcontract`; [the runner's contract](https://github.com/chipi/outpost/blob/main/libs/runner/CONTRACT.md)) |
| **Runner** | The evaluator: starts the navigator, gives it goals, reads the truth, judges (contact, the proximity alert), stops it when a guardrail breaks, writes the official run | The host service, the truth, the course's rules | How the navigator thinks | `libs/runner` (`outpost_runner`): `referee`, `challenge`, `evaluation run` and `compare`, `bench run`, `eval`, `explore`, `go`, `scenarios`, `model`, `link`, `measure` and others (`docs/guides/command-line.md`) | [libs/runner/CONTRACT.md](https://github.com/chipi/outpost/blob/main/libs/runner/CONTRACT.md), [RFC-0021](rfc/RFC-0021-sim-host-and-payload.md), [RFC-0045](rfc/RFC-0045-datasets-arms-and-passes.md) |
| **Gate** | The one lock in front of a robot: one driver at a time, a STOP that always works, takeover by name | Who holds the robot | What they do with it | `libs/gate` (`robotgate`, the rules, a client's side), `libs/gateserver` (`outpost_gate`, the gate programs' one server, standard library only) | [RFC-0017](rfc/RFC-0017-robot-access.md) |
| **Robot programs** | The LEGO robots' gate programs and MuJoCo world | The brick, the world | The navigator | `robots/nxt-shooterbot/src/outpost_brick` (the NXT's), `apps/ev3-gate` (the EV3's), `libs/mujoco` (`outpost_mujoco`, the world) | [ADR-0039](adr/ADR-0039-lego-simulated-in-mujoco-only.md), [RFC-0037](rfc/RFC-0037-lego-in-mujoco.md) |
| **Run format** | Every run recorded one way (format 2, MCAP, plus a JSON record) | Runs | Robots, hosts | `libs/runfile` | [ADR-0007](adr/ADR-0007-run-file-format-2.md) |
| **Observatory** | Reads runs: the run view, the watch page, the debrief; the API, MCP, live and replay | Runs | Robots, hosts | `apps/observatory` | [the Observatory's contract](https://github.com/chipi/outpost/blob/main/apps/observatory/CONTRACT.md) |
| **World model** | Objects, the semantic map, sites and their areas | Places and things | Robots | `libs/worldmodel` | [RFC-0016](rfc/RFC-0016-objects-and-semantic-map.md) |
| **Mission Control** | The operator's control panel: robots, environments, sites, goals, live status, STOP | Robots through their adapters, host services by URL | How a navigator works, the truth | `apps/mission-control`; the goal schemas and planner are `libs/missions` | [Mission Control's contract](https://github.com/chipi/outpost/blob/main/apps/mission-control/CONTRACT.md), [RFC-0014](rfc/RFC-0014-mission-control.md), [RFC-0030](rfc/RFC-0030-missions.md) |
| **Workshop and sensor reader** | Sensors on a desk: units, sensor pages, lessons, benches, a live unit page | Sensors | Robots, the truth, the lab's runs (it reads them through the Observatory) | `apps/workshop` (`outpost_workshop`), `libs/sensor` (`outpost_sensor`), `libs/web` | [the Workshop's contract](https://github.com/chipi/outpost/blob/main/apps/workshop/CONTRACT.md), [ADR-0042](adr/ADR-0042-one-sensor-viewer.md), [RFC-0042](rfc/RFC-0042-the-workshop.md) |

### Package boundaries

Which package may import which is checked on every `make lint` by `make check-boundaries`
(`scripts/check_boundaries.py`, [RFC-0018 section 10](rfc/RFC-0018-lab-projects-and-seams.md)). The
`ALLOWED` table in the script today:

| Unit | May import (besides itself) |
| --- | --- |
| `runfile`, `robotgate`, `missions`, `worldmodel`, `outpost_gate` | nothing of the lab |
| `navcore` | `runfile`, `worldmodel`, `robotgate` |
| `outpost_connect` | `runfile`, `robotgate` |
| `outpost_mujoco` | `runfile` |
| `outpost_host` | `runfile` (never the runner or a robot) |
| `outpost_runner` | `runfile`, `robotgate`, `worldmodel`, `outpost_host` (it finds a robot by name, never imports one) |
| `observatory` | `runfile` |
| `mission_control` | `robotgate`, `runfile`, `missions`; its tests also `observatory` |
| `outpost_brick` | `runfile`, `robotgate`, `outpost_mujoco`, `outpost_gate` |
| `outpost_sensor` | `runfile`, `robotgate` (the lease check's protocol number) |
| `outpost_workshop` | `runfile` (the installation file, since 2026-12-21) |
| the duck's navigator (`duck.nav`, `duck.payload`, `duck.plugins`, `duck.profile`) | `runfile`, `robotgate`, `worldmodel`, `navcore` |
| the duck's other code | also `outpost_host`, `outpost_runner` |

On top of the table, `FORBIDDEN_MODULES` names what an allowed unit may still not import:

- Mission Control: `runfile.catalog`, `index`, `mcapio`, `store`, `truthcopy`, `signals`. It reads
  runs through the Observatory's API.
- The Workshop: the same store modules (`catalog`, `index`, `mcapio`, `store`) and the truth's
  (`truthcopy`, `scenefile`, `scenemap`).
- The sensor reader: `truthcopy`, `scenefile`, `scenemap`.
- The navigator's units: the installation, the registry, the provenance writer and the reader
  selection (see the rule above).

Also: a host kind's fields (`truth_port`, `scene_dir`, `sockets`, `microduck_rl`, `scenarios`) may be
read only inside `outpost_host`; the paths RFC-0038 step 8 and ADR-0039 removed fail anywhere in
text. `scripts/check_test_stacks.py` (in the same target) fails a Mission Control test that starts a
gate, a referee, a connector or a simulator itself: its tests reach a simulated robot only through
the host service. `EXCEPTIONS` and `BASELINE` are both empty. The check reads imports, not
behaviour: it does not see a module named in a string or a `sys.path` trick.

### Who owns what, and where each part shows itself

- **Mission Control** owns the robots, their leases, the sites, the goals and mission planning. It
  operates: it hands a navigator a goal and shows what happens. It does not navigate.
- **The navigator** owns navigation. It has **no UI of its own, by design**: it is the part under
  test, a headless process that must run the same in a simulator and on a real robot, and
  everything it does crosses its contract and the run it writes.
- **The Observatory** owns reading runs: the plan, the obstacle memory, belief against the truth,
  its decisions over time, and the debrief.
- **The Workshop** owns sensors. It never drives a robot and never holds the truth.

| Where | What of the navigator | When |
| --- | --- | --- |
| Mission Control, the goal panel and goal runs | its decisions as it drives, the plan, the map; Cancel | live |
| The Observatory, the run view and the watch page | the plan, memory, belief and truth, decisions, the scene | afterwards, or live while written |
| The Observatory, the debrief | the run in sentences, each with its evidence | afterwards (a finished run) |
| Mission Control, Settings | its numbers: the robot profile's terms, versioned | before a run |

In one line: **Mission Control operates it, the Observatory shows what it did and says it in
sentences, and the Workshop makes sure what it senses is true.** The three apps are served behind one
origin: the Observatory forwards `/control/` to Mission Control and `/workshop/` to the Workshop
(`apps/observatory/src/observatory/server.py`).

## The Observatory

**Built.** `observatory serve` reads the lab's data folder and serves, standard library only:

- **The API** (`/api/v1`, version 2): scenes, runs, a run's frames, state at a time, events,
  clearance, the tightest point, the found anomalies, the sensor channels and their messages,
  the debrief, live runs as Server-Sent Events. `observatory mcp` is a read-only MCP client of the
  same API (`mcp_server.py`; it has `run_debrief`).
- **The pages:** the run view (the lanes, the Decided tab, the analysis's findings,
  the sensor channels under Senses), the watch page (a run live while written) and
  the debrief page.
- **The index** is the Observatory's own, `<data>/index/index.sqlite`, outside the run files.

### The debrief (RFC-0050, built 2026-12-23)

The debrief tells one finished run, of any robot, in about ten sentences. No model writes them. Each
sentence comes from a **rule**: code with an id, a version, its words, the inputs it needs and where
its thresholds come from (`RULES` in `apps/observatory/src/observatory/debrief.py`). Eight rules are
built: `found_object`, `goals_reached`, `rooms_entered`, `hazard_margin`, `refused_legs`,
`analysis_clean`, `belief_drift` and `stood_still`.

- A rule with a threshold reads it from the profile the run was judged by (the run's own copy,
  above) and gives a verdict only when that profile is the recorded one. A rule with no profile key
  states a fact, listed apart from what held and what was weak.
- The debrief is the evaluator's, like the analysis: it may read the truth and the scene file, and it
  never reaches the navigator. A run with no truth (a real robot's) skips the rules that need it
  and says so in "Not shown".
- A claim that rests on a scene file the run did not record, or one that changed, is marked
  `scene-unrecorded` and drawn dashed.
- `GET /api/v1/runs/{robot}/{scene}/{run}/debrief` answers `{headline, held, weak, facts, try,
  ready, how, track}`, and 409 while the run is live. The page is `/debrief/<robot>/<scene>/<run>`
  (`apps/observatory/web/debrief/`). The answer is kept in memory (the last 32 runs asked), not in
  the index.
- **Try next run** is at most three suggestions with fixed words, each tied to a weak claim or a
  missing input. **Ready for** says whether the run can serve a before-and-after comparison and a
  map to keep.
- Bench runs are out of scope: they have no goals and no truth.

### Evaluations and before and after

**Built** ([RFC-0045](rfc/RFC-0045-datasets-arms-and-passes.md)): a dataset, an evaluation (one arm
playing every item) and `outpost-runner evaluation run` and `compare`. `compare` pairs two
evaluations of the same dataset item by item and seed and prints a Markdown table of counts and
medians. Evaluations live under the data folder's `evaluations`. **Decided, not built:** a page in
the Observatory that compares two evaluations claim by claim
([RFC-0051](rfc/RFC-0051-before-and-after.md), Proposed 2026-12-23, four questions open for the
operator). Today the opening of a differing run is by hand, run by run.

## The Workshop and sensors

**Built**, new code beside the core path (`apps/workshop`, `libs/sensor`, `libs/web`):

- **The sensor reader** (`outpost-sensor`, `libs/sensor`): one program owns a device and serves it
  as the Foxglove WebSocket and a JSON-RPC control seam; it can write a recording as a run.
- **The Workshop app** (`outpost-workshop`, port 8075 in the deploy): Inventory, Sensors (models and
  kinds), sensor pages with their facts, Discover, Drivers, Learn (the lessons) with "How it works"
  on the sensor and unit pages, a live unit page, and a Commands palette. A read-only MCP server
  (`outpost-workshop mcp`, 2026-12-23) answers inventory, units, sensors and lessons by GET only.
- **A run's provenance:** the run header can carry which sensor pages and which units stood behind
  it (`runfile.provenance`, written by the referee and by a Workshop recording's writer, never by
  the navigator).
- **A range bench**, one slice of [RFC-0042](rfc/RFC-0042-the-workshop.md)'s benches:
  `outpost-runner bench run` on the bench rig writes a session as a run of kind `bench`
  (`make test-bench-rig`).
- **The remote entrance** ([ADR-0042](adr/ADR-0042-one-sensor-viewer.md), amendment of 2026-12-23):
  Caddy ends TLS, one shared token (`OUTPOST_SENSOR_TOKEN`) guards the reader's two ports, and a
  page opened away from the reader's machine is view only. Built against stand-ins: no TLS, no Caddy
  and no second machine ran.

**Decided, not built:** the Workshop taking the gate's lease under its own name, so that a real
robot's reader controls work (the lease rule, ADR-0042 amendment of 2026-12-22 (second), a default
the agent chose; today every controller call on a real robot is refused `lease_not_held`);
proposals and a drafted catalog page; benches beyond the range bench; a reader on a robot.
**No camera, lidar or phone has run in it:** the tests use fake devices.

## Where the lab keeps its files

**Built** ([ADR-0043](adr/ADR-0043-where-the-lab-keeps-its-files.md)): `runfile.layout` has one
function per folder and every program asks it. The root is the installation's `data`; under it, at
fixed names, `runs`, `scenes`, `evaluations`, `models`, `index`, `nightly` and `state` (the host
service's folder and the profile store: `<state>/host`, `<state>/profiles`; the Observatory's,
Mission Control's, the Workshop's and the deploy's folders are under it too). A key the installation
names wins. Scratch, the simulator lock and Pollen's caches never default into `data`.
`scripts/folders.py` gives the Makefile, the nightly and the viewers their paths. A default folder
that is not there, beside the old one that is, is refused in one line (`layout.Unmigrated`).

## How a goal flows

### Mission Control

The operator chooses a robot, then one of its environments. Mission Control asks that entry's host
service (`environments`), asks for an `up` when it is not up, and gives goals to the robot's referee
at the address the service reports. STOP never goes through the navigator: Mission Control sends it
to the gate.

```mermaid
sequenceDiagram
  participant MC as Mission Control
  participant HS as Host service (outpost-host serve)
  participant R as Referee (outpost-runner referee)
  participant N as Navigator API
  participant G as Gate
  participant S as Simulator (truth)
  MC->>HS: environments; up {robot, environment}
  HS->>S: start the simulator and the gate program
  HS->>R: start the referee (gate, truth and sockets named)
  HS-->>MC: gate and referee addresses
  MC->>R: runner.place {start_pose} (the run is queued)
  R->>HS: place: restart the simulator at the pose
  MC->>R: goal.start {kind, params, guardrails, site's objects and areas}
  R->>N: goal.start (passed through)
  N->>G: take the lease
  N-->>R: run_key
  R-->>MC: run_key (the Observatory's Watch link)
  loop while it runs
    MC->>R: goal.status (passed through)
    N->>G: move
    R->>S: read the truth
    alt a truth guardrail breaks (contact, fall, drop clearance, inside a no-go area)
      R->>N: goal.break {name, detail}
      N->>G: stop, give the lease back
    end
  end
  N-->>R: reached, done, stopped_by_guardrail, ...
  R->>R: the official run finished (the truth put in)
```

The guardrails that need no truth stay the navigator's: the speed cap, the no-go area in its planner,
the time limit, stuck. The referee also reads the simulator's clock: a real-time factor under
`--rtf-low` is the anomaly `rtf_low` and the run has no verdict.

### A run, from the goal to the debrief

1. The referee writes the **official run** into the data folder: the navigator's record with the truth
   put in, the profile copy it was judged by, its provenance block when the profile names sensor
   pages, and the scene's checksum.
2. The Observatory indexes it and serves it live while it is written (the watch page) and afterwards
   (the run view).
3. When the run is finished, the debrief reads the run, its truth, the scene file and the judging
   profile, and applies the rules.
4. An evaluation is many such runs; `evaluation compare` counts them; RFC-0051's page is not built.

### A batch course: a challenge, an evaluation, an exploration

`outpost-runner challenge`, `evaluation run`, `eval`, `explore` and `go` take `--robot`. **Built:**
`challenge` and `evaluation run` bring the robot up and place it through the host service with no host
file (`referee: false`, the course is its own referee and asks the service for the truth token); a
scene goes by content. `outpost-runner challenge` runs the NXT and the EV3 as well as the duck. The
LEGO course is decided as challenges 1 to 20 and 24 to 31; 21 to 23 wait for a live map. Which
challenges pass is in [OPEN-ITEMS](wip/OPEN-ITEMS.md) (W6, W7), not here.

```mermaid
sequenceDiagram
  participant R as Runner
  participant HS as Host service
  participant S as Simulator (truth)
  participant N as Navigator (payload)
  participant O as Official run
  R->>HS: up {robot, env, scene, referee: false}; truth-token
  HS->>S: start at the scene
  R->>N: start (robot, depth, map, camera sockets)
  R->>N: localise; start {point | explore}
  loop while it runs
    N->>S: move, read the depth and the map, ask the camera
    R->>S: read the truth (20 Hz): pose, height, touches
    R->>R: evaluator: invariants, guard, the proximity alert
    R->>O: copy the navigator's run, the truth put in
  end
  R->>N: stop
  R->>R: contact; the verdict
  R->>O: the run finished
```

### Contact, the proximity alert and "no verdict"

[ADR-0029](adr/ADR-0029-contact-and-proximity.md) separates **contact** (the body touching an
obstacle: the simulator's touches, else MuJoCo's collision on the recorded pose; it fails the run)
from the **proximity alert** (a ring round the trunk, `footprint.alert_m`; recorded, fails nothing).
**Built in `outpost-runner challenge`;** `eval`, `explore` and Mission Control's live `contact`
guardrail (`outpost_runner.guard`) still use the footprint circle.

A run gets `pass: null` and a `no_verdict` reason rather than a guess when it cannot be judged:
`rtf_low` (the simulator ran under real time), `contact_unchecked` (no contact source), `load` (an
evaluation seed set aside at a machine load over its limit, 8 by default) and `lag`.

**The lag guard (`no_verdict: lag`), built.** The simulated duck fails under the machine's load while
the simulator keeps real time, so `rtf_low` does not show that the navigator kept up. Every
navigator tick row says `state_age_s`, the longest the state stream was silent since the last row
(`navcore.navigator`); a challenge run reads the largest into `result.json` `lag`
(`challenge.lag_of`) and, over the profile's `anomalies.state_stale_s` (the duck's 3 s), has
`pass: null` and `no_verdict: lag: ...` (`challenge.lagged`). **Not covered by it:** a goal given to
the referee (Mission Control's runs) has no lag verdict; a lag under the limit is recorded and not
judged; the cause of the stall is not found.

### The real robot

**Built on stand-ins, never run** (amendment 6, above). A real robot has no truth; the guardrails
that need one are the robot's own, and the run says `real`. Real variants and `verified` are the
operator's to write (`AGENTS.md` rule 6); no real profile value has been measured. **Decided, not
built:** the real LEGO robots' calibration, the duck's bring-up
([DUCK-BRINGUP](wip/DUCK-BRINGUP.md)) and the learned controllers' safety review
([LEARNED-REAL-SAFETY-REVIEW](wip/LEARNED-REAL-SAFETY-REVIEW.md)). The Track3r's profile declares no
speed in its real variant, so Mission Control refuses its real adapter until one is measured.

## The seams (where something else can be plugged in)

| Seam | What can change behind it | Defined in |
| --- | --- | --- |
| A layer's plugin, with provider `ours` or `robot` | another robot, or another plugin on the same robot | [RFC-0020](rfc/RFC-0020-robot-profiles-and-plugins.md), [RFC-0025 section 3.12](rfc/RFC-0025-mvp1-to-mvp2.md) |
| A host kind (world, reset, connections, truth reader, contact source) | another simulator: Gazebo is planned | [RFC-0028](rfc/RFC-0028-host-kind-contract.md) |
| The host service's API | another machine; a simulator on another host | [ADR-0040](adr/ADR-0040-the-core-path.md) decision 11 |
| The installation's `environments` entry | where a robot runs in an environment | `runfile.installation` |
| The payload contract (`hello`, `localise`, `goal.*`, `stop`) | another navigator: `robots/duck/payloads/straight.py` is a second one | `runfile.navcontract` |
| The navigator API | another robot's navigator, behind the referee | [Mission Control's contract](https://github.com/chipi/outpost/blob/main/apps/mission-control/CONTRACT.md) |
| Mission Control's adapters (`fake`, `duck-sim`, `duck-real`, `lego`) | another robot in the control panel; the NXT and the EV3 are one `lego` adapter, told apart by the gate's `hello` | [RFC-0014](rfc/RFC-0014-mission-control.md) |
| The gate's protocol | another robot's lock | [RFC-0017](rfc/RFC-0017-robot-access.md) |
| The run format | another recorder; the Observatory reads only the format | [ADR-0007](adr/ADR-0007-run-file-format-2.md) |
| The camera socket and the sensor reader's faces | a real camera's detector | [ADR-0042](adr/ADR-0042-one-sensor-viewer.md), `runfile.cameracontract` |
| A debrief rule | another sentence, with its own id and version | [RFC-0050](rfc/RFC-0050-the-run-debrief.md) |

## Not yet generic

- **Four robots have run on the core path in simulators** (the duck, the NXT, the EV3 base and the
  Track3r, each verified in its registration). The navigator is the same core
  ([RFC-0038](rfc/RFC-0038-navigator-for-any-robot.md)); the LEGO robots' plugin sets are small. The
  Spike3r is parked. No real robot has run on the core path.
- **Two simulators exist** (Pollen's and MuJoCo); the host kind rule is tested again when Gazebo is
  the third ([ADR-0031](adr/ADR-0031-generalise-at-three-cases.md): an abstraction is built at three
  cases).
- **The duck's operator tools and the apartment stay the duck's** (`observatory record`, `rerun`,
  `replay`, `picture` and `world` with `--robot duck`, which run the tools its registration names).
- **The debrief's rules are for runs with goals.** Other kinds of robot (a drone, an arm) are named
  in RFC-0050 section 3.6 and not designed.
- **Open consolidations (phase F):** nxt-web's gate on `robotgate`, one scene model, one run writer;
  [BEFORE-MVP2](wip/BEFORE-MVP2.md) section 2.

## What changed since 2026-12-20

The earlier version of this page said, and the code now says otherwise or said otherwise then:

| Earlier claim | What the code shows |
| --- | --- |
| "The Track3r has only a `real` entry (no MuJoCo environment yet)" | `robots/ev3-track3r/registration.json` has a verified `mujoco` entry (2026-12-20); the page's own core model already listed it |
| Four registered robots; `profile_version` 4 "in all five profiles" | Five registrations and six profiles: `robots/bench-rig` is new (2026-12-22) |
| "Not built: benches and sessions" for the Workshop | `libs/runner/src/outpost_runner/bench.py` and `bench_run.py` write a range bench session as a run; `make test-bench-rig` |
| `real` "starts nothing in front of the robot" | ADR-0040 amendment 8: `real` starts the sensor reader (`libs/simhost/src/outpost_host/reader.py`, `drivers.Real`) |
| `truth_connections` lives in `navapi.py` | The function is `remote.py` line 124; `navapi.py` documents the report |
| The package boundary table | `outpost_sensor` now also imports `robotgate`; the Workshop and the sensor reader have longer `FORBIDDEN_MODULES` lists; the navigator's units may not import `runfile.provenance` or `runfile.sensorreaders` |
| The Workshop owns sensors, "not built: ... a reader on a robot" and no word on remote use, MCP or lessons | Lessons, the Commands palette, a read-only MCP server and a view-only remote entrance are built; the lease rule is not |
| The robot's profile has a locomotion | A robot may have none (`body.drive` `"none"`) |
| No debrief | The debrief is built (RFC-0050, D-0 to D-3) |

## Not covered

This page was written from the code and documents, not from a running stack. Not rechecked: the
state of the operator's machines, the nightly's timer and the host service's unit, the contents of
`docs/assets/lab-map.svg` beyond the caption above, what Mission Control reports of the layers, the
claims in the ADRs' amendments 3 to 5 line by line, and the Workshop's and the sensor reader's
behaviour on real devices (nothing has run on one).

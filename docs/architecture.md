# How the platform fits together

**Date: 2026-12-26. Checked against main at `4fea131f`.** Each claim was read in the code or in the
document named beside it. The earlier version (dated 2026-12-23, checked against `d829751c`) is
replaced; what it got wrong, and what is new, is listed in
[What changed since 2026-12-23](#what-changed-since-2026-12-23). The models, the slow loop and
training are mapped in [Models and training](#models-and-training-since-2026-12-24).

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
   `robot.json`, a `profile.json`, its plugins, models and meshes. Registered today (the six
   `registration.json` files): `duck`, `nxt-shooterbot`, `ev3-base`, `ev3-base-oak`, `ev3-track3r`
   and `bench-rig`. `ev3-base-oak` is the EV3 base with a kit, a simulated OAK-D Lite depth camera
   and a payload, registered apart from `ev3-base` (its `mujoco` entry is `draft`); `bench-rig` is
   a rig with no drive that holds one sensor still, for the Workshop's benches.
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
replaced by [two modernised LEGO robots](wip/MVP2-TWO-LEGO-ROBOTS.md)). It also predates the model
gateway: [Figure 1](#the-overall-map) maps that. Read the sections below for the path a goal takes
today. The design choices behind the figure, one line each:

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
| [ADR-0028](adr/ADR-0028-the-learning-lifecycle.md) | The method moves between robots, a model is its checksums, the operator promotes; a remote model is the simulator's (amendment of 2026-12-25); a trainer is its owner's |
| [ADR-0029](adr/ADR-0029-contact-and-proximity.md) | Contact is the simulator's collision; the footprint circle is a proximity alert |
| [ADR-0007](adr/ADR-0007-run-file-format-2.md) | Every run is recorded one way (format 2, MCAP) |
| [ADR-0036](adr/ADR-0036-one-register-of-seams.md) | Every seam has an owner, a version, a shape and a test; one error table on every socket |
| [ADR-0039](adr/ADR-0039-lego-simulated-in-mujoco-only.md) | The LEGO robots are simulated in MuJoCo only |
| [ADR-0040](adr/ADR-0040-the-core-path.md) | The core path: a host service brings a robot up in an environment; the referee places and runs it |
| [ADR-0041](adr/ADR-0041-one-ecosystem-one-naming.md) | One name (outpost), components by role, no robot names in commands |
| [ADR-0042](adr/ADR-0042-one-sensor-viewer.md) | One sensor viewer; the reader's remote entrance is view only (amendment of 2026-12-23) |
| [ADR-0043](adr/ADR-0043-where-the-lab-keeps-its-files.md) | One root, `data`, with fixed names under it |
| [ADR-0044](adr/ADR-0044-one-model-gateway-segmented-by-capability.md) | One model gateway, segmented by capability; a navigator reaches a model only through a perception process; a remote model is the simulator's |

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

A fifth, since 2026-12-26 (RFC-0053 3.3): **for a robot with a perception process the referee also
counts the process's own connections to the truth's address and to the referee's port**
(`perception_connections` in `runner.json`, expected 0), and the process starts with a replaced
environment (`runfile.childenv.perception_env`) that holds one key-file path and no installation,
token or truth variable. The process is a sibling of the navigator, never its child, so the
navigator's count does not see its connections.

**Not covered by the checks:** a process of the same user that reads the course's memory or the
mode-0600 `host.json`, and any caller that asks an unprotected host service before the course does
(ADR-0040 amendment 5, "What this does not stop").

## Naming

**Built** (ADR-0041): the system is **outpost**. Packages are `outpost_*` (`outpost_host`,
`outpost_runner`, `outpost_connect`, `outpost_gate`, `outpost_mujoco`, `outpost_brick`,
`outpost_sensor`, `outpost_workshop`, `outpost_modelgate`, `outpost_modelgate_serve`,
`outpost_perception`; `runfile`, `robotgate`, `navcore`, `missions`, `worldmodel` and `learning`
keep theirs). One command per component with a verb: `outpost-runner referee`, `outpost-host
serve`, `outpost-gate`, `outpost-connect`, `outpost-sensor`, `outpost-workshop`,
`outpost-perception`, `outpost-learn`, `mission-control`, `observatory`; the model proxy's command
is `modelgate serve`. Variables are `OUTPOST_*`. A robot is always a value (`--robot`, `ROBOT=`),
never part of a command. A simulator is named by program: `pollen`, `mujoco`; an environment is a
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
runner. The runner's `outpost-runner profile candidate` also writes: a candidate version that
names a learned model, with a sidecar, and `current` left where it is. A version's identity across
machines is its checksum. The referee evaluates by the version it reads at each `goal.start`.
**Since 2026-12-22 every official run keeps a copy of the profile it was judged by**
(`evaluator_profile_copy`: checksum, variant, profile), written by the referee and never given to
the navigator, so the Observatory, which cannot read the profile store, judges a run by the values
that judged it ([RFC-0050](rfc/RFC-0050-the-run-debrief.md) section 4.2).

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
| Localisation and mapping | Where am I, what is around? | `mapd@1` | `dead_reckoning@1`, no map; `map_fix@1` for `ev3-base-oak` in the simulator: put right on the known map by its depth camera |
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
learned controller is refused. A cloud model is another thing: it has no files and no checksum,
and it is the simulator's; see [Models and training](#models-and-training-since-2026-12-24).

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
| **Mission Control** | The operator's control panel: robots, environments, sites, goals (the planner asks a model through the proxy), live status, STOP | Robots through their adapters, host services by URL | How a navigator works, the truth | `apps/mission-control`; the goal schemas and planner are `libs/missions` | [Mission Control's contract](https://github.com/chipi/outpost/blob/main/apps/mission-control/CONTRACT.md), [RFC-0014](rfc/RFC-0014-mission-control.md), [RFC-0030](rfc/RFC-0030-missions.md) |
| **Workshop and sensor reader** | Sensors on a desk: units, sensor pages, lessons, benches, a live unit page, and the model tools (Compare, Find in 3D, Label) | Sensors | Robots, the truth, the lab's runs (it reads them through the Observatory) | `apps/workshop` (`outpost_workshop`), `libs/sensor` (`outpost_sensor`), `libs/web` | [the Workshop's contract](https://github.com/chipi/outpost/blob/main/apps/workshop/CONTRACT.md), [ADR-0042](adr/ADR-0042-one-sensor-viewer.md), [RFC-0042](rfc/RFC-0042-the-workshop.md) |
| **Model gateway and proxy** | The lab's one route to a cloud model: typed segments, a call record, sealed caches, redaction; the proxy gives Mission Control's planner the same route over HTTP | A request, a key file's path, a model's answer | The robot, the truth, the scene | `libs/modelgate` (`outpost_modelgate`, standard library only), `libs/modelgate-serve` (`modelgate serve`) | [RFC-0052](rfc/RFC-0052-the-model-gateway.md), [ADR-0044](adr/ADR-0044-one-model-gateway-segmented-by-capability.md), [the proxy's contract](https://github.com/chipi/outpost/blob/main/libs/modelgate-serve/CONTRACT.md) |
| **Perception process and image face** | Ask a vision model what a simulated camera sees and record the answer as detections; render the camera's image | A frame, the profile's vocabulary, the gateway block | The truth, the scene, the navigator's map | `apps/perception` (`outpost_perception`); the face is `outpost-runner image-face` in `libs/runner` | [RFC-0053](rfc/RFC-0053-the-model-gateway-runner-and-host-side.md), [the runner's contract](https://github.com/chipi/outpost/blob/main/libs/runner/CONTRACT.md) |
| **Learning** | Training jobs and results: the job, the bundle, the checks, the import into `training/` and `models/` | Bundles, the installation's `trainers` | Any trainer's internals; it opens no pickle | `libs/learning` (`learning`, `outpost-learn`); the import is `outpost-runner model import --bundle` | [the learning contract](https://github.com/chipi/outpost/blob/main/libs/learning/CONTRACT.md), [RFC-0057](rfc/RFC-0057-where-training-runs-trainers-as-plug-ins.md) |

### Package boundaries

Which package may import which is checked on every `make lint` by `make check-boundaries`
(`scripts/check_boundaries.py`, [RFC-0018 section 10](rfc/RFC-0018-lab-projects-and-seams.md)). The
`ALLOWED` table in the script today:

| Unit | May import (besides itself) |
| --- | --- |
| `runfile`, `robotgate`, `missions`, `worldmodel`, `outpost_gate`, `outpost_modelgate` | nothing of the lab |
| `navcore` | `runfile`, `worldmodel`, `robotgate` |
| `outpost_connect` | `runfile`, `robotgate` |
| `outpost_mujoco` | `runfile` |
| `outpost_host` | `runfile` (never the runner or a robot) |
| `outpost_runner` | `runfile`, `robotgate`, `worldmodel`, `outpost_host`, `learning` (it finds a robot by name, never imports one; `learning` is the import's, since 2026-12-26) |
| `observatory` | `runfile` |
| `mission_control` | `robotgate`, `runfile`, `missions`; its tests also `observatory` |
| `outpost_brick` | `runfile`, `robotgate`, `outpost_mujoco`, `outpost_gate` |
| `outpost_sensor` | `runfile`, `robotgate` (the lease check's protocol number) |
| `outpost_workshop` | `runfile` (the installation file, since 2026-12-21), `outpost_modelgate` (the model tools), `learning` (a job's rules, since 2026-12-28) |
| `outpost_modelgate_serve`, `outpost_perception`, `learning` | `runfile`, `outpost_modelgate` |
| the duck's navigator (`duck.nav`, `duck.payload`, `duck.plugins`, `duck.profile`) | `runfile`, `robotgate`, `worldmodel`, `navcore` |
| the duck's other code | also `outpost_host`, `outpost_runner` |

On top of the table, `FORBIDDEN_MODULES` names what an allowed unit may still not import:

- Mission Control: `runfile.catalog`, `index`, `mcapio`, `store`, `truthcopy`, `signals`. It reads
  runs through the Observatory's API.
- The Workshop: the same store modules (`catalog`, `index`, `mcapio`, `store`) and the truth's
  (`truthcopy`, `scenefile`, `scenemap`); and `learning.approval` and `learning.importer`: it
  checks a job, and gives no go and imports nothing.
- The sensor reader: `truthcopy`, `scenefile`, `scenemap`.
- The navigator's units: the installation, the registry, the provenance writer and the reader
  selection (see the rule above).
- The model proxy and the perception process: `truthcopy`, `scenefile`, `scenemap`. `learning`: the
  same and the run stores (`catalog`, `index`, `mcapio`, `store`), because a result is not a run.
- A mapped unit with no row for `outpost_modelgate` may not import it: not a navigator,
  `outpost_host`, Mission Control or the runner (the runner reaches it only through `learning`).
  Mission Control gains `learning` with its training ledger (the operator's go, 2026-12-26; on
  `main` since `4fea131f`).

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
- **The Workshop** owns sensors and the model tools that ask about their frames. It never drives a
  robot and never holds the truth.
- **The perception process** owns asking a model for a navigator. It holds the vision key, writes
  its answers to a part of the run, and, until the navigator's side is built, reaches nobody else.
- **The import** owns `models/` and `training/`: nothing else writes them.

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
- **The Training pages** (RFC-0057 step 3): `GET /api/v1/training[/<job id>]` and `/training`
  list the results an import left under `<data>/training` and show one with its curves. They are
  read only; the trainer's own metrics are labelled as its words, and a damaged folder is shown as
  damaged.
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
- **The Workshop app** (`outpost-workshop`, port 8075 in the deploy): Projects, My devices, Sensors
  (models and kinds), sensor pages with their facts, Drivers, Find devices, Learn (the lessons)
  with "How it works" on the sensor and unit pages, a live unit page, and a Commands palette. A
  read-only MCP server (`outpost-workshop mcp`, 2026-12-23) answers inventory, units, sensors and
  lessons by GET only.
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

- **The model tools** (W1a Compare, W1b Find in 3D, W1c Label with datasets, freeze and COCO or
  YOLO export): on a machine whose installation has a `gateway` block, a camera unit's page can ask
  a cloud model about a held frame. See [Models and training](#models-and-training-since-2026-12-24).

**Decided, not built:** the Workshop taking the gate's lease under its own name, so that a real
robot's reader controls work (the lease rule, ADR-0042 amendment of 2026-12-22 (second), a default
the agent chose; today every controller call on a real robot is refused `lease_not_held`);
proposals and a drafted catalog page; benches beyond the range bench; a reader on a robot; Score
(W1d).
**No camera, lidar or phone has run in it:** the tests use fake devices.

## Models and training (since 2026-12-24)

This section maps the parts the lab gained since 2026-12-24: a gateway to cloud models, the
Workshop's model tools, the slow loop, Mission Control's planner on the gateway, and training. It
is for a reader who needs to know which part holds which key, file or store, what is built, and who
owns it. It has an overall map (Figure 1) and one flow for each use case (Figures 2 to 7). Each
figure is followed by what is built, what is planned and who owns it.

Terms, used the same way throughout:

- **Model gateway:** the one route the lab uses to ask a cloud model. It is the library
  `outpost_modelgate` (`libs/modelgate`) plus the proxy `modelgate serve`
  (`libs/modelgate-serve`).
- **LiteLLM:** the homelab's proxy that holds the provider keys, mints a virtual key for each
  segment and caps its spend.
- **Segment:** one capability with a typed request and answer: `vision.point`, `vision.detect` and
  `planning.propose` are frozen; `vision.describe`, `vision.segment` and `language.goals` are
  provisional (`libs/modelgate/src/outpost_modelgate/contract.py`). A call that gets no answer
  returns `no_answer` with one of seven reasons, never an exception.
- **Call record:** one call's request, answer, tokens and cost. It holds no key.
- **Sealed cache:** call records keyed by the request's hash, sealed under one SHA-256. A replay
  answers only from one.
- **Slow loop:** a simulated robot's camera frame goes to a vision model, and the answer comes back
  as detections, a few seconds later. It runs beside the navigator, not in it.
- **Bundle:** a folder whose `manifest.json` lists every file with its SHA-256. A job is a bundle
  the lab sends; a result is one a trainer returns.
- **Trainer:** a place that can train, described by one `trainers` entry of the installation file:
  `local`, `ssh` or `manual`.

**Owners.** Three parties own parts of this section, and the figures say which:

- **The computer vision session** owns the gateway library, the proxy, the Workshop's model tools
  and the call-record schema ([RFC-0052](rfc/RFC-0052-the-model-gateway.md) section 11).
- **The robotics lab session** (this repository) owns the perception process, the image face, the
  host service's part in them, the key environment and Mission Control's use of the proxy
  (RFC-0052 section 11), and the referee's check (RFC-0053 3.8.6).
- **The homelab** (the operator's infrastructure repository, a session of its own) owns LiteLLM,
  the DGX, the DGX's login and the GPU swaps.

[RFC-0057](rfc/RFC-0057-where-training-runs-trainers-as-plug-ins.md) assigns no owner to its build
steps. The steps built so far (`libs/learning`, the import, the Observatory's Training pages,
Mission Control's ledger and, in step 5, the trainer service with the approval token and the `local`
adapter) are in this repository's history; the `ssh` adapter, the Workshop's trainer view and the
Observatory's Learning view are planned, and who builds them is not decided.

### The overall map

Figure 1 shows every part that is new and every store it touches. An arrow is the direction the
data moves. A thick arrow is a call over a network with a key.

```mermaid
flowchart TB
  subgraph HOME["Homelab (its own session)"]
    LL["LiteLLM and the cloud model<br/>segment keys and budgets"]
  end
  subgraph SIDE["Simulator side (robotics lab)"]
    HS["Host service<br/>outpost-host serve"]
    subgraph UP["Started for one robot: ev3-base-oak"]
      SIM["MuJoCo world and gate<br/>holds the truth"]
      FACE["Image face<br/>serves camera.image"]
      PERC["Perception process<br/>holds the vision key"]
      REF["Referee<br/>perception_check"]
      NAV["Navigator<br/>no key, no model, no truth"]
    end
  end
  subgraph APPS["The three apps"]
    WS["Workshop<br/>Compare, Find in 3D, Label"]
    MC["Mission Control<br/>planner, training ledger"]
    OBS["Observatory<br/>runs, Training pages"]
  end
  PROXY["modelgate serve<br/>not in compose yet"]
  LEARN["libs/learning<br/>outpost-learn, model import"]
  MAN["A trainer you carry<br/>the bundle to"]
  TS["Trainer service<br/>outpost-train serve"]
  TRN["Trainers: local built;<br/>ssh and the DGX planned,<br/>the DGX has no login yet"]:::planned
  subgraph STORES["Stores"]
    RUNS[("data/runs<br/>official runs, with parts")]
    MODELS[("data/models")]
    TRAINING[("data/training")]
    DATASETS[("data/datasets<br/>the Workshop's")]
    CALLS[("Workshop calls file<br/>replay source")]
    LEDGER[("proxy ledger<br/>MCAP")]
  end
  HS -->|starts| UP
  FACE -->|render, truth token| SIM
  PERC -->|image socket| FACE
  REF -->|reads the truth| SIM
  REF -->|goal| NAV
  NAV -->|gate| SIM
  REF -->|record.start, record.stop| PERC
  REF -->|official run and its part| RUNS
  PERC ==>|vision calls, key file, simulator frames only| LL
  WS ==>|vision calls, key file, people tick| LL
  WS --> CALLS
  WS --> DATASETS
  MC -->|planner chat, shared token| PROXY
  PROXY ==>|segment key| LL
  PROXY --> LEDGER
  MC -->|worlds, a robot's newest runs, through the API| OBS
  RUNS --> OBS
  TRAINING --> OBS
  LEARN --> TRAINING
  LEARN --> MODELS
  MODELS -->|learned@sha8, by checksum| NAV
  LEARN <-->|job and result bundles| MAN
  MC -.->|request, go, token| TS
  WS -.->|trainer check| TS
  TS -.->|submit, fetch, ssh| TRN
  TS -.->|result bundle, token-gated import| LEARN
  DATASETS -.->|frozen revision, detector job| LEARN
  classDef planned stroke-dasharray:6 4,stroke-width:2px
```

Legend: a solid box or line is built (on `main` at `4fea131f`, with a test); a dashed one is
planned. A cylinder is a store. The trainer service and its `local` adapter are built (RFC-0057 step
5); the `ssh` trainers and the DGX are planned,
and so is the navigator's side of the slow loop (stage (a): no arrow is drawn for it). The line
from Mission Control to the proxy carries a shared token. Mission Control's training ledger
(RFC-0057 step 4) is built and reaches no trainer.

**Single points of failure.** One `gateway` block and one vision key serve both the desk (the
Workshop) and the simulator (the perception process). LiteLLM is the only route for three callers.
The image face is a hard dependency of a robot's `up` (decided, RFC-0053 4.4).

**The boundaries the figure shows.**

1. **The navigator never sees a model, a key or the truth** (ADR-0022). Today no model answer
   reaches it at all: the referee passes it no `--perception` and no `--camera`
   (`libs/runner/CONTRACT.md`). Its environment is an allowlist (`runfile.childenv`), no navigator
   unit may import `outpost_modelgate` (`scripts/check_boundaries.py` allows it to four units),
   and the referee counts the perception process's own connections to the truth and to the
   referee, `perception_connections`, beside the navigator's `truth_connections`. Both are
   expected to be 0.
2. **The image face sits on the truth side; the perception process does not.** The face reads the
   gate's `GET /api/sim/render` with the truth token and hands out an image, a depth map and the
   camera's intrinsics. The perception process gets those over a Unix socket, holds no truth
   token and may not import the scene or truth modules (`FORBIDDEN_MODULES`).
3. **Mission Control reaches a model only through the proxy,** over HTTP with a shared token. It
   imports no gateway code and never opens the data folder: it reads training receipts through the
   Observatory's API: worlds, a robot's newest runs, and the import receipts its training ledger
   checks a confirm against.
4. **A remote model is the simulator's** ([ADR-0028](adr/ADR-0028-the-learning-lifecycle.md),
   amendment of 2026-12-25). Three things keep it there today: a `real` profile variant that names
   a perception sensor is refused (`runfile.profile`); the host service starts a perception
   process only for a simulated entry; and the perception process refuses a frame whose origin is
   not `sim` (`apps/perception/src/outpost_perception/ask.py:91`). The gateway's own refusal of a
   non-`sim` frame without `people_checked` (`gateway.py:161`) is the people rule (ADR-0044
   decision 10), not this guard: with the tick, a real frame passes the gateway. The Workshop's
   `allow_test_frames` setting is the one switch that sends a frame with no tick, as `sim`
   (`modelask.py`). **Not built:** Mission Control's refusal of a real
   goal for a robot that declares a perception interface, and its rehearsal rule
   ([RFC-0053](rfc/RFC-0053-the-model-gateway-runner-and-host-side.md) 3.1).
5. **The Workshop does send real frames,** with the people tick, and drives nothing: its answer is
   shown beside the camera's own boxes. Its model routes answer only on the machine they run on,
   and a request through the Observatory's mount is refused `403 remote_model_calls_off`.
6. **A trainer's word is never trusted.** The import checks every hash, opens no `.pt` (a
   pickle), and both import forms write only with the installation's `import_key_file`: the
   bundle import (with a receipt in `training/`) and `outpost-runner model import <SHA256>.onnx`
   (`libs/runner/src/outpost_runner/model.py`, with a receipt `<sha>.onnx.receipt.json` in
   `models/`; no `training/` folder). Mission Control cannot import the runner or read the models
   folder. The key guards against an accident and against other users of the machine, not against
   a process running as the operator: the CLI's `--key-file` defaults to the installation's own key
   file, which that process can read. A bundle import's receipt says `models_written: false` until
   the model is in `models/`.

**Who writes and reads each store.**

| Store | Where | Writer | Readers | State |
| --- | --- | --- | --- | --- |
| Official runs | `<data>/runs` | the referee, with the perception part merged in | the Observatory | Built |
| Models | `<data>/models` | two forms of one key-gated import, each with a receipt: the bundle (`training/<job id>` and `.onnx.train.json`) and `model import <SHA256>.onnx` (`.onnx.receipt.json`) | the runner hands the folder to a navigator (`--models`) | Built |
| Training receipts | `<data>/training/<job id>` | the bundle import, and nothing else | the Observatory, read only | Built |
| Datasets | `<data>/datasets/<name>` of the Workshop machine | the Workshop (Label) | the Workshop (export) | Built; the deployed container mounts no data folder, so it offers no Label |
| Workshop calls file | `<workshop state>/calls/calls.jsonl` | the Workshop | the Workshop (listing, replay) | Built |
| Proxy ledger | `ledger_dir`, one MCAP file for each start | `modelgate serve` | nothing reads it yet | Code built; no compose service |
| Sealed cache | a library class; where it is kept is open (RFC-0052 section 4) | the caller | the gateway's replay | Library only |
| Key files | the installation's `gateway.key_file`, the proxy's `key_file` and `token_file`, `import_key_file`, `approval_key_file`, each trainer's key | the operator | the one program that needs it, mode 0600 | Built, except the trainer keys |
| Profile store | `<state>/profiles` | Mission Control (a version), `outpost-runner profile candidate` (a candidate) | the runner, Mission Control | Built |
| Mission Control's ledger | its own store, schema 14 | Mission Control | Mission Control | Built (`4fea131f`); not deployed |
| Trainer service state | `<state>/train/<job id>` | the trainer service | the trainer service | Built (step 5), not deployed |

### Use case 1: Compare and Find in 3D in the Workshop

A person opens a camera unit's page, ticks "no people in this frame" and asks a model for the
objects in a held frame. Figure 2 follows the frame from the page to the answer and the record.

```mermaid
sequenceDiagram
  participant P as Page (loopback only)
  participant W as Workshop server
  participant R as Sensor reader
  participant G as outpost_modelgate (in the Workshop process)
  participant L as LiteLLM (homelab)
  participant C as calls.jsonl (Workshop state)
  P->>W: POST model/frames {JPEG, the camera's boxes, depth for Find in 3D}
  W-->>P: frame id, sha256, origin (set by the server), held 15 min
  P->>W: POST model/ask {frame, segment, labels, mode, people_checked}
  alt a real frame without the tick
    W-->>P: 409 people_not_confirmed (nothing sent, nothing recorded)
  else live
    W->>G: call (the key is read from key_file for each call)
    G->>L: chat/completions with the segment's virtual key
    L-->>G: answer, tokens, cost
    G-->>W: answer or no_answer, and the call record
    W->>C: append the record (no key, no picture)
    W-->>P: answer, compare with the camera's boxes (IoU 0.5), spend
  else replay
    W->>C: the earliest live answer of the same request hash
    W-->>P: that answer, marked a replay, with the live call's numbers
  end
  P->>W: POST model/find3d {frame, label}
  W->>R: calibration.read, streams.list (intrinsics, alignment, pairing)
  W->>G: vision.point for the label, recorded as above
  W->>W: median of the valid pixels of a 5 x 5 depth patch, pinhole position
  W-->>P: found, hole or nothing, a position in metres, the camera box's difference
```

**Figure 2: Compare and Find in 3D.** **Built** on `main` (W1a, W1b; `apps/workshop`,
[RFC-0055](rfc/RFC-0055-the-workshops-model-tools.md)), tested against fakes: no real model and no
real camera has run it. A machine with no `gateway` block shows no button and answers 404. Find in
3D answers `422 depth_not_aligned` on the OAK and the D435f as the drivers are today, because
neither says its depth is aligned to colour. The server computes every number; the page draws.
**Planned:** Score (W1d, [RFC-0056](rfc/RFC-0056-the-workshops-dataset-and-score.md)), which
scores detectors on frozen frames with a cost estimate first. **Owner:** the computer vision
session for the Workshop and the gateway library; the homelab for LiteLLM and the key's budget.

### Use case 2: Label, dataset, freeze, export, and on to training

A person turns a model's proposals into labelled frames. Figure 3 follows a frame into a dataset
and out as COCO or YOLO files; the part after the export is planned.

```mermaid
sequenceDiagram
  participant P as Page (Label tab)
  participant W as Workshop server
  participant D as data/datasets/NAME
  participant T as A trainer
  P->>W: POST model/labels {frame, dataset, boxes, people_checked}
  Note over W: a person accepts or rejects each box a model proposed. A rejected box is kept as a negative.
  W->>D: draft.json and frames/SHA256.jpg (the bytes as uploaded)
  P->>W: POST datasets/NAME/freeze
  W->>D: rev-N.json (canonical JSON, its sha256 is the revision's identity)
  P->>W: GET datasets/NAME/export?rev=N&format=coco or yolo
  W-->>P: a zip of the accepted boxes (the README counts the rejected ones)
  rect rgba(128, 128, 128, 0.2)
    Note over W,T: Planned, not built
    W->>T: a detector job names the frozen revision by sha256 (refused as not_built today)
    T-->>W: a detector result, converted for the OAK
    W->>W: Score writes the held-out score at import
  end
```

**Figure 3: Label to dataset, freeze and export.** **Built** on `main` (W1c): labels, drafts,
numbered frozen revisions, and the COCO and YOLO zip of a frozen revision. A held-out set cannot be
made here, and an ask against one is refused `409 blind_set`. The people tick is sent again with the
labels. **Planned:** the detector job and its result (`libs/learning` refuses both as `not_built`),
Score, and a held-out set's creation. The same revision is the same bytes, so a job can name it by
hash. **Owner:** the computer vision session for the Workshop; the training half is RFC-0057's.

### Use case 3: the slow loop in the simulator

A simulated robot with a depth camera asks a vision model what it sees while it drives to a goal,
and the referee judges the answers against the simulator's truth. The navigator does not take part
yet. Figure 4 shows one goal.

```mermaid
sequenceDiagram
  participant HS as Host service
  participant S as MuJoCo world and gate (truth)
  participant F as Image face
  participant P as Perception process
  participant L as LiteLLM (homelab)
  participant R as Referee
  participant N as Navigator
  participant O as Official run
  HS->>S: up ev3-base-oak (its profile asks for a depth camera)
  HS->>F: start image-face, wait for hello and one camera.image
  HS->>P: start outpost-perception (the profile's perception block: segment, period_s, vocabulary. Also the image socket, the gateway block, the key file path)
  HS->>R: start the referee
  R->>P: record.start (the goal's time and what it may spend)
  R->>N: goal.start (a point goal, no --perception)
  Note over R,P: the asks began at record.start, before goal.start, and run until record.stop
  loop every period_s, one ask in flight, at most goal time / period_s and none over the goal's money
    P->>F: camera.image
    F->>S: GET sim/render (truth token, one instant)
    S-->>F: PNG and depth
    F-->>P: frame (origin sim), depth, intrinsics
    P->>L: vision.point or vision.detect, labels from the profile's vocabulary
    L-->>P: points or boxes, or no_answer
    P->>P: pixel, depth and mount become a robot-frame detection
    P->>P: write the call and the answer to its part file
  end
  Note over R,S: the truth log starts at goal.start, after record.start, so a first frame can come before it
  R->>P: record.stop (a call in flight is written goal_ended)
  R->>O: merge the part
  opt a recorded call reached a model
    R->>O: write build.remote live
  end
  R->>R: perception_check: place each detection with the truth pose at the capture, match it to the objects of the scene JSON (the process never reads them)
  rect rgba(128, 128, 128, 0.2)
    Note over P,N: Planned, stage (a), not built
    P-->>N: the perception seam, --perception, PERCEPTION_CONTRACT 2
    N->>N: detections into the semantic map, go_to_object
  end
```

**Figure 4: the slow loop.** **Built** (stage (c) of RFC-0053, on `main`): the image face and the
`camera.image` socket (`CAMERA_CONTRACT` 2); the perception process (`apps/perception`: the image
client, the ask loop, the conversion of a pixel to a detection); the host service starting both;
the recording of the process as a second controller; `perception_connections`; and the referee's
`perception_check`, which sets no threshold and changes no verdict. The check's truth is the truth
pose at the capture and the `objects` list of the scene JSON (`navapi.py:327`): the referee reads
both, the process never does. `build.remote: live` is written only when a recorded call reached a
model (`navapi.py:291`). A goal's calls end with its time, over `period_s`, or with its
money, `budget.usd` (`ask.py`). The referee passes the navigator no `--perception`, and no
`--camera` on a LEGO host (the duck's host has a camera socket and gets one). Two goals ran live
on 2026-12-26 with 5 paid calls in all, in `scenes/apartment-objects`
([SLOW-LOOP-C9](wip/SLOW-LOOP-C9.md)); nothing else has run against a real model. A failed face
fails the robot's `up`; a failed perception process leaves the robot up and every goal refused; a
machine with no `gateway` block, or a profile whose `model` the block lacks, has an off row: no
process, and goals that do not need perception run. The process asks the alias the robot's profile
names. A detection is ranged by depth
when the frame has one, else by the ground plane (`convert.py:92-101`); in the second
live goal two of four detections were ranged by depth and two by the ground plane. The truth log
starts at `goal.start`, after `record.start`, so a first frame was captured 107 ms before it; the
referee now reads the standing robot's truth before the recording starts and after it, as the log's
first samples. **Decided, not
built:** stage (a), where the navigator takes `--perception`, keeps the detections in a semantic
map and accepts `go_to_object`. The detections live in the run's part and in `runner.json` only;
no navigator reads them. **Owner:** the robotics lab session for the face, the process, the host
service and the referee; the computer vision session for the library and the call-record schema;
the homelab for LiteLLM.

### Use case 4: Mission Control's planner through the proxy

Mission Control asks a model for goals only when its phrase matcher finds none. Figure 5 shows the
call.

```mermaid
sequenceDiagram
  participant O as Operator
  participant M as Mission Control
  participant X as modelgate serve
  participant L as LiteLLM (homelab)
  participant G as Ledger (MCAP file)
  O->>M: POST /plan with a sentence the phrase matcher cannot read
  M->>M: the phrase matcher finds nothing, planner.json names the proxy
  M->>X: POST /v1/chat/completions, Bearer token, model alias
  X->>X: check the bearer token (401, no record), the size and fields (400), hash the request, check the alias
  X->>L: the same body, the provider's model id, the segment's key
  L-->>X: the provider's reply
  X->>G: one record: hashes, tokens, cost, no key
  X-->>M: 200, the reply unchanged, X-Outpost-Request-Sha256, X-Outpost-Prompt-Sha256
  M->>M: validate each goal, drop what is unknown
  M-->>O: proposed goals, read back in words, with their hashes
  O->>M: POST /goal-runs (only now does anything run)
  M->>M: the run's row keeps request_sha256 and prompt_sha256
```

**Figure 5: the planner through the proxy.** **Built:** the planner's call, `planner.json` (a base
URL ending in `/v1`, an alias, a timeout and a `token_file`; a key in it is refused), the proxy's
wire table, its redaction and its ledger, and the two hashes stored in `goal_runs`. A no-answer is
`502 planner_failed` with the proxy's reason. The planner reads the token once, at start, and the
plan's hashes are kept in memory until `/goal-runs` (`core.py:94`), so a restart between loses
them. The deployed Mission Control has no `planner.json` and no token mount, so only the phrase
matcher plans there. A model never moves a robot: its goals are validated
like any goal and the operator starts them (ADR-0026). **Planned:** the proxy's compose service,
container and deploy; today it runs by hand or as `make modelgate-standin` against a fake LiteLLM,
and no reader consumes the ledger. **Owner:** the computer vision session for the proxy and the ledger;
the robotics lab session for Mission Control's side; the homelab for LiteLLM.

### Use case 5: training by hand, built

You describe a place to train in the installation file, make a job, carry it, train there, carry
the result back and import it. Figure 6 follows one result to its promotion.

```mermaid
sequenceDiagram
  participant O as Operator
  participant L as outpost-learn
  participant T as Trainer (any machine, by hand)
  participant I as outpost-runner model import
  participant S as data/training and data/models
  participant B as Observatory
  participant E as outpost-runner evaluation run
  participant M as Mission Control Settings
  O->>L: job make --spec (held to the trainers entry and its window)
  L-->>O: a job bundle and its job id (sha256 of job.json)
  O->>T: carry the bundle, train (the lab never touches the machine)
  T-->>O: onnx named by its sha256, sidecar, result.json, curves.json, job.json
  O->>L: result make (checks, writes manifest.json)
  O->>I: --bundle DIR (a check, nothing written)
  O->>I: --bundle DIR --confirm (the import_key_file gates the write)
  I->>S: training/JOBID/ first, then models/ (model, record, .train.json)
  B->>S: read training/ only: the list, curves, the trainer's words labelled as its own
  O->>E: profile candidate --model SHA, then evaluation run --profile-version N
  E-->>O: the candidate against the rules, on frozen scenarios
  O->>M: use the candidate version (the operator promotes, ADR-0028 decision 5)
```

**Figure 6: training by hand.** **Built:** `libs/learning` (`job.json`, bundles, the result check
and the import), `outpost-learn`, `outpost-runner model import --bundle`, the installation keys
`trainers`, `train_service` and `import_key_file`, and the Observatory's `/training` pages, read
only. The import never replaces a model's record and the same bundle again prints the same
receipt. A real profile that names a learned controller is refused. **Planned:** the model page
and the Observatory's Learning view; Mission Control's promotion record (ADR-0028 decision 5:
today the operator's act is the version change in Settings); refusing ONNX external data by
reading the model (only a file named like one is refused today); and `trained_on`, which stays
empty, so the profile's drift report cannot flag the model. The guide is [Train somewhere else and
bring the result home](guides/train-by-hand.md). **Owner:** RFC-0057 assigns none; it is built in
this repository. The trainer is whoever owns the machine you carry the bundle to.

### Use case 6: training through the trainer service, `local` built

Mission Control records a job, you give the go in its page, and the trainer service runs it on a
trainer and assembles the result for you to import. Figure 7 shows the whole path. **Built (step 5):**
the job, the ledger, the go and its token, the service and its `local` adapter, the result bundle,
the import route and the Observatory page it ends in. **Not built:** the `ssh` adapter and the
DGX, and Mission Control calling the service (you carry the token to it).

```mermaid
sequenceDiagram
  participant O as Operator
  participant M as Mission Control (ledger)
  participant S as Trainer service (outpost-train serve)
  participant A as Adapter: local or ssh
  participant T as Trainer (this machine, a rented box, the DGX)
  participant I as Import route (HTTP, token-gated)
  participant B as Observatory
  O->>M: request a job (job.json, the trainer entry)
  M->>M: state requested
  O->>M: the go (Approve the start: trainer, commit, caps, window in front of you)
  M->>M: state window_given, a ledger event with the nonce, mint the approval token (HMAC, one use)
  M-->>O: the token, shown once, never stored
  O->>S: submit with the token (Mission Control never reaches the service)
  S->>S: refuse without a valid token for this job and action, a passed window and the smoke gate
  S->>A: submit (local built; ssh planned)
  Note over O,T: for the DGX the homelab prepares the machine and swaps the GPU, on the operator's per-run go in its own session
  A->>T: copy the bundle, run the smoke entry, then the training entry
  T-->>A: SMOKE PASS, then the output
  S-->>M: status and logs (running, then a terminal state)
  O->>S: fetch, with a token for fetch (the service assembles the bundle in its job folder)
  S->>S: model_N.onnx renamed to SHA256.onnx, result.json, held to check_result
  O->>I: outpost-runner model import --bundle DIR --confirm (your import key; the service never imports)
  I->>I: verify every hash, write training/ and models/
  O->>M: confirm the import; M checks the receipt through the Observatory's API, appends the ledger row
  B-->>O: the run and its curves
  O->>O: evaluate, then promote (as in Figure 6)
```

**Figure 7: training through the trainer service.** Per
[RFC-0057](rfc/RFC-0057-where-training-runs-trainers-as-plug-ins.md) (Accepted 2026-12-26).
**Built, not yet deployed:** the trainer service `outpost-train serve` (`libs/trainhost`: `/trainers`,
`/check`, `/submit`, jobs, logs, cancel and fetch), the approval token (`libs/learning`'s
`approval`: HMAC-SHA256 over the job, trainer, commit, caps, window, action, a nonce and an expiry,
made with `approval_key_file`, one use), the `local` adapter (a checkout at the commit, a clean
environment, run as another user made for it through `sudo -n -u`, the smoke gate, `max_runtime`,
restart recovery) and Mission
Control's ledger with its go (`POST /training-requests/{id}/approve` and a button on the Training
panel). Any process that can read `approval_key_file` can make a token, and a `local` recipe is another
user's process inside bubblewrap, closed by default (no network, a named list of folders; CPU,
memory and disk are not limited). **Planned:** the `ssh` adapter, the
Workshop's trainer check and the Observatory's Learning view. A `manual` entry has no adapter: you
enter each state in Mission Control. The service never promotes, never
installs on a machine and never triggers a GPU swap. STOP and STOP ALL reach no trainer.
**The DGX** is an ordinary `ssh` entry that cannot be reached: it has no key and no login. The
homelab creates the login and decides what it may do, on the operator's go in its own session; until
then the DGX is used by hand, as in Figure 6. RFC-0057 does not say where the import route is
hosted. **Owner:** RFC-0057 assigns none for the ledger, the service and the adapters; the
machine's owner decides what a login may do, and the homelab owns the DGX.

## Where the lab keeps its files

**Built** ([ADR-0043](adr/ADR-0043-where-the-lab-keeps-its-files.md)): `runfile.layout` has one
function per folder and every program asks it. The root is the installation's `data`; under it, at
fixed names, `runs`, `scenes`, `evaluations`, `models`, `index`, `nightly`, `training` (one folder
for each imported result, named by its job id; no installation key moves it) and `state` (the host
service's folder and the profile store: `<state>/host`, `<state>/profiles`; the Observatory's,
Mission Control's, the Workshop's and the deploy's folders are under it too). A key the
installation names wins. The Workshop's datasets are at `<data>/datasets`,
`runfile.layout.datasets`. The model proxy's ledger folder, each key file and the Workshop's calls
file (`<workshop state>/calls/calls.jsonl`) are named by their own settings. Scratch, the
simulator lock and Pollen's caches never default into `data`. `scripts/folders.py` gives the
Makefile, the nightly and the viewers their paths. A default folder that is not there, beside the
old one that is, is refused in one line (`layout.Unmigrated`).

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
  MC->>HS: environments, then up {robot, environment}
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
  R->>HS: up {robot, env, scene, referee: false}, then truth-token
  HS->>S: start at the scene
  R->>N: start (robot, depth, map, camera sockets)
  R->>N: localise, then start {point | explore}
  loop while it runs
    N->>S: move, read the depth and the map, ask the camera
    R->>S: read the truth (20 Hz): pose, height, touches
    R->>R: evaluator: invariants, guard, the proximity alert
    R->>O: copy the navigator's run, the truth put in
  end
  R->>N: stop
  R->>R: contact and the verdict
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
| A model segment and its adapter | another model behind LiteLLM, or another route; no native adapter for Gemini Robotics-ER 2 is built | [RFC-0052](rfc/RFC-0052-the-model-gateway.md) |
| The proxy's wire (`POST /v1/chat/completions`, the `X-Outpost-*` headers) | a second caller of the gateway over HTTP | [the proxy's contract](https://github.com/chipi/outpost/blob/main/libs/modelgate-serve/CONTRACT.md) |
| The camera's image socket (`camera.image`, `CAMERA_CONTRACT` 2) | another renderer, or a real camera's image | [RFC-0053](rfc/RFC-0053-the-model-gateway-runner-and-host-side.md) 4.3 |
| The perception seam (`PERCEPTION_CONTRACT` 2) | the navigator's side of a model's detections; `outpost_perception.seam` serves it, and takes from the navigator only whether the robot drives or stands to look | RFC-0053 3.2 |
| A trainer entry (`local`, `ssh`, `manual`) | any machine you can train on; only `manual` works today | [RFC-0057](rfc/RFC-0057-where-training-runs-trainers-as-plug-ins.md) |
| The result bundle and the import route | another trainer's output, checked and named by its hashes | [the learning contract](https://github.com/chipi/outpost/blob/main/libs/learning/CONTRACT.md) |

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
- **Remote models are one robot deep.** One augmented robot (`ev3-base-oak`, its `mujoco` entry
  `draft`) has a perception process, and two live goals have run. The route is OpenAI-compatible
  only. The navigator takes no detection (stage (a) is decided, not built), and Mission Control
  has no refusal of a real goal for a robot with a perception interface.
- **Training is the manual path, or `local`.** A policy result imports; a detector job and result
  are refused `not_built`; the trainer service and its `local` adapter exist (step 5), the `ssh`
  adapter and the DGX entry do not.
- **Open consolidations (phase F):** nxt-web's gate on `robotgate`, one scene model, one run writer;
  [BEFORE-MVP2](wip/BEFORE-MVP2.md) section 2.

## What changed since 2026-12-23

New since the version of 2026-12-23: the model gateway and its proxy, the Workshop's model tools,
the image face and the perception process, Mission Control's planner on the proxy, and training
by hand. Their map is [Models and training](#models-and-training-since-2026-12-24). What the earlier
version got wrong, or no longer holds:

| The version of 2026-12-23 | What the code shows |
| --- | --- |
| Five registrations, "six profiles" | Six registrations and seven profiles: `robots/ev3-base-oak` is new (2026-12-26); `ev3-spike3r` still has no registration |
| The package table ends at `outpost_workshop` and the navigator's units | `outpost_modelgate`, `outpost_modelgate_serve`, `outpost_perception` and `learning` are units; the Workshop may import `outpost_modelgate` and the runner `learning` (`scripts/check_boundaries.py`) |
| Three checks and a token keep the truth rule | A fifth, `perception_connections`, counts the perception process's own connections to the truth and to the referee |
| The profile store is written by Mission Control and read by the runner | `outpost-runner profile candidate` also writes a candidate version (`profilestore.save_candidate`) |
| The fixed folders under `data` stop at `nightly` and `state` | `training` and `datasets` are fixed names (`layout.training`, `layout.datasets`) |
| No word of the Workshop's model tools | W1a, W1b and W1c are on `main`; Score (W1d) is not built |
| No image socket | An image socket (`camera.image`) exists for a robot whose profile declares a depth camera with `source: "image"`; `CAMERA_CONTRACT` is 2 |
| No word of a remote model | A remote model is another thing, the simulator's; only a local ONNX has an import and a place in `models/` |

## What changed since 2026-12-20

The version of 2026-12-20 said the following, and the code said otherwise, or says otherwise now:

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

For [Models and training](#models-and-training-since-2026-12-24): no model, proxy, LiteLLM route,
trainer or DGX was run for this page. The only live model calls are the two goals of 2026-12-26 (5
paid calls, read from [SLOW-LOOP-C9](wip/SLOW-LOOP-C9.md), not repeated). Mission Control's training
ledger was read from its code at `4fea131f` and its review. Not rechecked: the figures'
rendering in a browser, ADR-0028's and ADR-0044's own "Built" lines (they disagree with the code,
which this page follows), and what the homelab's LiteLLM and DGX are today.

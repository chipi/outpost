# How the platform fits together

**Dated 2026-12-20, checked against `origin/main` at `94c5af55`.** Each claim below was read in the
code or in the document named beside it, not carried over from the earlier version of this page
(undated; its newest entry was 2026-12-17, and it still named the host file and nxt-web
adapters). Built and
decided are kept apart: a line says "Built" (on main, with its test) or "Decided, not built" (an
accepted document, no code). "Run" means a run on the real thing; most of the real-robot path is
built on stand-ins and has not run.

The goal (the operator, 2026-11-19): **a robot platform where we can load any robot.** A robot
brings what it is; a simulator brings what it provides; the navigator is the part under test; the
runner evaluates it; every run is recorded one way and viewed one way; the operator drives it all
from one place. This page is the map: the pieces, what each knows, how a goal flows through them,
and where each one lives. The decisions behind it are in the RFCs and ADRs it links; the
platform-wide ones are the [architecture ADRs](adr/README.md#architecture), and every RFC decision
is a row of [the decision inventory](adr/INVENTORY.md).

## The core model

The operator's model (2026-12-11, `AGENTS.md`), which every design is checked against:

1. **A library of robots.** A registered robot is `robots/<robot>/` with a `registration.json`,
   a `robot.json`, a `profile.json`, its plugins, models and meshes. Registered today: `duck`,
   `nxt-shooterbot`, `ev3-base`, `ev3-track3r`; `ev3-spike3r` has a profile and no registration
   (parked, [LEGO-V1](wip/LEGO-V1.md)).
2. **One or more simulators**, each a host kind (ADR-0027): MuJoCo for the LEGO robots
   (ADR-0039), Pollen's simulator for the duck; more later (Gazebo is planned, not built).
3. **Mission Control drives missions** with a selected robot in a selected environment: a
   simulator its registration supports, or `real`.
4. **Every run lands in the Observatory**, with what produced it.

Test runs, challenges, before and after comparisons and the Workshop's benches use the same
bring-up, placement and navigator path ([ADR-0040](adr/ADR-0040-the-core-path.md)). A path that
works only in a test, a script or a runner that assembles its own stack is a gap in the core path,
fixed there.

## The map

![The lab map: the operator and Mission Control decide; the runner evaluates; the navigator drives
through the gate to a robot; each robot runs in a simulator (a host kind) that gives the truth; runs
are recorded and watched; the learning arc trains a local controller](assets/lab-map.svg)

Colour is a component's role: blue is what the operator uses (Mission Control, the Observatory),
green the platform's own code, red a robot, purple a simulator (a host kind), amber the operator's
own projects, grey where we plan; a dashed box is designed or planned, not run. A green label on an
edge names its seam ([The seams](#the-seams-where-something-else-can-be-plugged-in)). The map
predates the host service and shows the Burger and Gazebo as plans; read the sections below for
the path a goal takes today. The design choices behind it, one line each:

| Decision | In one line |
| --- | --- |
| [ADR-0022](adr/ADR-0022-the-truth-rule.md) | The navigator sees only what a real robot gives it; the truth is the runner's |
| [ADR-0023](adr/ADR-0023-the-layer-model.md) | A robot fills fixed layers with its own named, versioned plugins |
| [ADR-0035](adr/ADR-0035-a-robot-is-a-type-of-robot.md) | One navigator for every robot: plugins by capability, the map is the core's, a location is a site |
| [ADR-0020](adr/ADR-0020-robots-behind-our-own-interfaces.md) | Robots sit behind our own interfaces; robotd and ROS 2 are peer robot types |
| [ADR-0024](adr/ADR-0024-who-can-stop-or-act.md) | One gate per robot, STOP always works, irreversible acts are the operator's |
| [ADR-0038](adr/ADR-0038-apps-on-one-platform.md) | Apps on one platform: one writer per kind of state, a small STOP path, viewers never command (supersedes ADR-0025) |
| [ADR-0026](adr/ADR-0026-goals-are-the-unit-of-operation.md) | Goals are the unit of operation; an LLM never moves a robot |
| [ADR-0027](adr/ADR-0027-simulator-first.md) | A simulator is a host kind; the platform keeps wall time; real runs rehearse first |
| [ADR-0028](adr/ADR-0028-the-learning-lifecycle.md) | The method moves between robots, a model is its checksums, the operator promotes |
| [ADR-0029](adr/ADR-0029-contact-and-proximity.md) | Contact is the simulator's collision; the footprint circle is a proximity alert |
| [ADR-0007](adr/ADR-0007-run-file-format-2.md) | Every run is recorded one way (format 2, MCAP) |
| [ADR-0036](adr/ADR-0036-one-register-of-seams.md) | Every seam has an owner, a version, a shape and a test; one error table on every socket |
| [ADR-0039](adr/ADR-0039-lego-simulated-in-mujoco-only.md) | The LEGO robots are simulated in MuJoCo only |
| [ADR-0040](adr/ADR-0040-the-core-path.md) | The core path: a host service brings a robot up in an environment; the referee places and runs it |
| [ADR-0041](adr/ADR-0041-one-ecosystem-one-naming.md) | One name (outpost), components by role, no robot names in commands |
| [ADR-0043](adr/ADR-0043-where-the-lab-keeps-its-files.md) | One root, `data`, with fixed names under it |

Where the work stands: [BEFORE-MVP2](wip/BEFORE-MVP2.md) is the plan (A to F, the learning arc,
LEGO v1, in that order) and [the handover](wip/HANDOVER.md) the pick-up point.

## The rule everything follows

**The navigator sees only what a real robot would give it.** In a simulator the truth (where the
robot really is) is known, and it is tempting to use it; but a navigator that reads it is not being
tested, a real robot has none, and in an arena it would be cheating. So the truth is the runner's
alone: for evaluating, for the safety guardrails a real robot would report itself, and for the
recording. The navigator gets the robot's connections (its sensors, its motors, its map) and a goal
(a prior map too, when one is handed over: ADR-0022's amendment of 2026-12-08).

**Built: three checks keep it** (`AGENTS.md` rule 2):

1. **The import table.** `scripts/check_boundaries.py`: `navcore` may import only `runfile`,
   `worldmodel` and `robotgate`, never `outpost_host`, the runner or a robot.
2. **`FORBIDDEN_MODULES`.** The navigator's units may not import `runfile.installation`,
   `runfile.registry`, `runfile.scenefile` or `runfile.scenemap`: it gets everything as arguments.
3. **The referee's count of connections to the truth.** `outpost-runner referee` looks every 2 s
   at the navigator process's TCP connections to the truth's port and the referee's own port
   (`truth_connections`, `libs/runner/src/outpost_runner/navapi.py`); a batch course counts the
   same (`payload_truth_connections`).

A fourth, from the core path ([ADR-0040](adr/ADR-0040-the-core-path.md) amendments 3 to 5): **the
truth port of the LEGO robots answers only with a token.** The host service makes one per `up`,
gives it to the truth server and the referee by environment variable, never to the navigator, and
never shows it in `/environments`. A batch course asks for it once per `up`
(`POST /truth-token`) and refuses to take a robot whose token another caller holds. The
simulated duck's body server is Pollen's code and takes no token: for the duck the count of
connections is the whole rule. A simulator-only method on a robot's gate port would be a hole in
the third check (the EV3's `sim.truth` was one; it has a port of its own).

**Not covered by the checks:** a process of the same user that reads the course's memory or the
mode-0600 `host.json`, and any caller that asks an unprotected host service before the course does
(ADR-0040 amendment 5, "What this does not stop").

## Naming

**Built** (ADR-0041, B2 `921c4c43`): the system is **outpost**. Packages are `outpost_*`
(`outpost_host`, `outpost_runner`, `outpost_connect`, `outpost_gate`, `outpost_mujoco`,
`outpost_brick`, `outpost_sensor`, `outpost_workshop`; `runfile`, `robotgate`, `navcore`,
`missions` and `worldmodel` keep theirs), one command per component with a verb
(`outpost-runner referee`, `outpost-host serve`, `outpost-gate`, `outpost-connect`,
`outpost-sensor`, `outpost-workshop`, `mission-control`, `observatory`), `OUTPOST_*` variables, the
folders `~/.config/outpost` and `~/.local/state/outpost`. A robot is always a value (`--robot`,
`ROBOT=`), never part of a command. A simulator is named by program: `pollen`, `mujoco`; an
environment is a simulator's name or `real`. The host kinds in code are `pollen-duck-sim`,
`mujoco` and `real` (`libs/simhost/src/outpost_host/kinds.py`).

**Amendment 1 (2026-12-19):** the repository and the docs site are renamed outpost. The GitHub
repository became `chipi/outpost` on 2026-12-20 (the old repository URL redirects; the old site
address does not) and the site is `chipi.github.io/outpost`. **Decided, not done**
([RENAME-OUTPOST](wip/RENAME-OUTPOST.md) steps 3 to 6): the names running programs match on (the
simulator lock's file `robotics-lab-sim.lock`, the gate's name `robotics-lab-gate`, the telemetry
names and the dashboard, the compose project), then the machines' folders. Old runs keep the
simulator names they were written with (`pollen-duck-sim`); nothing converts them.

## The library of robots, the profile and its versions

**Built.** A robot is a folder under `robots/` with three files:

- `registration.json`: its name, `status`, its environments (each `draft`, `verified` or, by
  checksum, `stale`: [RFC-0046](rfc/RFC-0046-bring-your-own-sensor.md) CAT-5; the nightly writes
  the `verified` blocks), its `payload` and `navigator_api` commands, its operator tools. The duck
  names `pollen` and `real`; the NXT and the EV3 base `mujoco` and `real`.
- `robot.json`: who it is and how it runs (its `backend`, which gate program: `nxt-web`,
  `ev3-gate` or `robotd`).
- `profile.json`: every value of the robot ([RFC-0020](rfc/RFC-0020-robot-profiles-and-plugins.md)).

**The profile is the only source of a robot value** (`AGENTS.md` rule 1,
[RFC-0044](rfc/RFC-0044-simulator-and-real-values.md), Accepted 2026-12-18). It has a base and
`variants.sim` and `variants.real`; `runfile.profile.load_profile(path, variant)` merges them and a
number that differs between variants must carry `measured` and `why`. Today every real value is
the simulator's until a real measurement separates them (the duck's `variants.real` is `{}`).
`profile_version` in the file (4 in all five profiles) is the format's version, read alone
([ADR-0034](adr/ADR-0034-one-version-of-each-file-format.md)); it is not the stored version below.

**Stored versions.** Each machine keeps every version a robot's profile has had
(`runfile.profilestore`): `<state>/profiles/<robot>/1.json, 2.json, ...` and `current`, written by
Mission Control (an operator's change is a new version, used from the next run) and read by the
runner. A version's identity across machines is its checksum. The referee evaluates by the version
it reads at each `goal.start`, the one the navigator reads. The host service's `up` takes a
`profile_version` for the connector only; the referee, the batch course and `evaluation run` take
none yet.

**RFC-0044's build, 2026-12-20.** Built on main: steps 0 to 5 (reference passes, inventory,
provenance, LEGO paths, the duck's `sim.json` gone), 6a (the `models` key, the model record,
`outpost-runner model import`) and 7 (the guard in `make lint`, `scripts/check_profile_sources.py`
against `scripts/profile_sources.allow.json`). Phase E's decisions of 2026-12-19 closed 9 of the
guard's 19 `tracked` entries; step 6b (built 2026-12-20) removes the
learned-controller flags and lists `--depth-impairment` as a per-run seed, leaving **0**
(`tracked_max` 0; the duck's before-and-after pass within band). RFC-0044 is not closed.
Its own status line said steps 1 to 7 were not built; that was the document's error and is corrected.

The lab runs on this machine and the X3, not on the Mac mini (the operator, 2026-12-20): no store
is at format 3.

## The layers

Every autonomous robot answers the same questions, so the platform's core is a fixed set of
**layers**, and each robot fills each layer with its own **plugins**
([RFC-0025 §3.12](rfc/RFC-0025-mvp1-to-mvp2.md), [ADR-0023](adr/ADR-0023-the-layer-model.md)). A
plugin is named and versioned (`tof8x8@1`, `mapd@1`, `rules@1`, `learned@<sha8>`); its **provider**
is `ours` or `robot`.

| Layer | Its question | Duck | NXT, EV3 base | Burger (MVP 2, planned) |
| --- | --- | --- | --- | --- |
| Sensing | What do the sensors report now? | `tof8x8@1`; `duck-head@1` (looking) | `range1d@1`; `looking@none` | 2D scan; later RGB-D |
| Localisation and mapping | Where am I, what is around? | `mapd@1` | `dead_reckoning@1`, no map | SLAM Toolbox, provider `robot` |
| Planning and behaviour | Which goal, which route, what when stuck? | ours | ours | ours; provider `robot` under the contract join |
| Local control | What to do in the next second? | `rules@1`, or `learned@<sha8>` | `rules@1` | `rules@1`; possibly Nav2's controller |
| Safety (cross-cutting) | Must it stop now? | an ordered list in the profile | the same | the same |
| Locomotion | How is the motion produced? | `duck-walk@1` over Pollen's walker | `diffdrive@1` | differential drive |

**Decided, not built:** the layers as a profile block called `layers`. Today the block is called
`plugins` and names five entries (`locomotion`, `range_sensing`, `localisation`, `looking`,
`local_controller`; the Spike3r's and the Track3r's name two); the validator requires
`plugins`. RFC-0025's step 2 renames the block and migrates every stored profile in one step;
steps 3, 5b, 7 and 8 add the decider, the layers in `hello`, Mission Control's layer view, the
Burger's `robot` providers and the Observatory's per-layer shares. I did not recheck what Mission
Control and `hello` report about layers today.

What moves between robots is the method, not the plugin: a learned local controller is trained on
the robot's own body and sensor, evaluated in the lab against the rules, and a model declares its
robot and layer and is named by its checksum, never a path ([ADR-0028](adr/ADR-0028-the-learning-lifecycle.md)).
**Built:** a `real` profile that names a learned controller is refused.

## Simulators, the host service and environments

**A simulator is a host kind** ([ADR-0027](adr/ADR-0027-simulator-first.md),
[RFC-0028](rfc/RFC-0028-host-kind-contract.md)): everything that knows a simulator (reset, the
robot's connections, a truth reader, a world writer, a contact source) sits behind its kind in
`libs/simhost` (package `outpost_host`). Built kinds: `pollen-duck-sim` (Pollen's simulator and
body server, the duck; environment `pollen`), `mujoco` (our MuJoCo world of the LEGO robots, the
gate program a parameter; environment `mujoco`) and `real` (no simulator, no truth; environment
`real`). Gazebo is one more kind, decided and not built.

**Built: the host service** (`outpost-host serve`, ADR-0040 decision 11), one per machine, on
`127.0.0.1:8050` by default. It owns a machine's simulators and gate programs; Mission Control asks
it, the runner asks it, a person asks it with `outpost-host up|down|place|status|environments`.

- **API:** `GET /environments` (robots and their environments, which are up, an up one's gate,
  referee and truth addresses), `GET /status` (down, starting, up, placing, failed and why, and who
  holds the lock), `POST /up {robot, environment, scene?, profile_version?, referee?}`, `/down`,
  `/place {robot, start?, scene?}`, `/truth-token`. `up` answers at once and is polled; `down` and
  `place` refuse while the referee has a goal running unless forced.
- **Reach:** loopback by default with no token; bound beyond loopback it needs
  `OUTPOST_HOST_TOKEN` for `up`, `down` and `place`, and so do the gate programs' server and the
  referee (amendment 4). `environments` and `status` stay open, as STOP is.
- **One entry per robot and environment** in the installation file (`environments`: robot,
  environment, `host`, `takeover`, `referee`, `allow_real_runs`; no world and no start: the world
  is chosen at bring-up and the start is its `starts`, amendment 7, RFC-0048), which replaced
  the host file and the robots' files. Several robots may be up at once, each with a state folder
  and free ports of its own (amendment 3); the machine's simulator lock serialises each
  bring-up, placement and take-down, not the robots' lives. No run with two simulators up at once
  has been seen.
- **Placement is the referee's, through the host service** (`runner.place`): a placed goal is a
  clean run, a restart of the simulator at the start pose; the simulator is waited for by progress,
  not one bound. The duck's simulator cannot place the trunk: a goal away from the dock is refused
  `cannot_place`. A host with no truth answers `by_hand`.
- **A scene is sent by content** and named by a checksum (`scene-` and 16 hex digits); a scene may
  say where the robot starts.
- **The service keeps a record on disk** (`host.json`, `up.json`) so a restarted service adopts what
  it left.

**Built on stand-ins, never run on a robot: the referee on `real`** (amendment 6, 2026-12-19). The
host service gives a `real` entry a host of kind `real` holding the sockets the installation names
(`robots.<robot>.connections`: `nxt-gate`, `ev3-gate`, the duck's `duck-gate`, `duck-robot`,
`duck-depth`, `duck-map`) and starts the referee, which runs the navigator with placement
`by_hand`, no truth, `runner.truth` refused (`no_truth`) and a run record that says `real`. It
starts nothing in front of the robot: the real LEGO robots' connector and the duck's gate run by
hand before `up`. **Undecided:** whether the service starts the connector waits until a
real robot has run (the operator, 2026-12-19). Tests: `libs/simhost/tests/test_real.py`,
`libs/runner/tests/test_navapi_real.py`, `apps/mission-control/tests/test_real_core_path.py`.
`make test-core-path ROBOT=<robot> ENV=<env>` passes all five stages for the NXT and EV3 base on
`mujoco` and the duck on `pollen` (their `verified` blocks, 2026-12-19).

## The pieces

| Piece | Its job | Knows | Never knows | Where | Its contract |
| --- | --- | --- | --- | --- | --- |
| **Robot profile and its plugins** | What a robot is: its size, speeds, sensors, error budget; which plugin fills each layer | The robot | Any machine, any run | `robots/<robot>/profile.json`; the duck's plugins in `robots/duck/src/duck/plugins/`, the capability plugins any robot names (`diffdrive@1` and the rest) in `libs/navcore/src/navcore/plugins/` | [RFC-0020](rfc/RFC-0020-robot-profiles-and-plugins.md), [RFC-0038](rfc/RFC-0038-navigator-for-any-robot.md) |
| **Host service and host kinds** | A machine's simulators and gate programs: bring up, place, take down; the truth, the scenes | The machine and its simulators | Any navigator | `libs/simhost` (`outpost_host`) | [ADR-0040](adr/ADR-0040-the-core-path.md) decision 11, [RFC-0028](rfc/RFC-0028-host-kind-contract.md) |
| **Navigator** (the payload) | The brain: localise, plan, walk to a goal, explore | The robot's sockets and profile | The truth, the installation, the scene | `libs/navcore` (the robot-neutral core, RFC-0038; `navcore.generic_payload` and `navcore.generic` serve the LEGO robots), `libs/legoconnect` (`outpost_connect`, the LEGO robots' robot side), the duck's `duck.nav`, `duck.payload`, `duck.nav.server` | the payload contract and the navigator API (`runfile.navcontract`, version 1.12; [Mission Control's contract](https://github.com/chipi/outpost/blob/main/apps/mission-control/CONTRACT.md)) |
| **Runner** | The evaluator: starts the navigator, gives it goals, reads the truth, judges (contact, the proximity alert), stops it when a guardrail breaks, writes the official run | The host service, the truth, the course's rules | How the navigator thinks | `libs/runner` (`outpost_runner`): `outpost-runner referee`, `challenge`, `evaluation run` and `compare`, `eval`, `explore`, `go`, `scenarios`, `model`, `face`, `link`, `measure`, `rooms`, `score-sheet` | [libs/runner/CONTRACT.md](https://github.com/chipi/outpost/blob/main/libs/runner/CONTRACT.md), [RFC-0021](rfc/RFC-0021-sim-host-and-payload.md), [RFC-0045](rfc/RFC-0045-datasets-arms-and-passes.md) |
| **Gate** | The one lock in front of a robot: one driver at a time, a STOP that always works, takeover by name | Who holds the robot | What they do with it | `libs/gate` (`robotgate`, the rules, a client's side), `libs/gateserver` (`outpost_gate`, the gate programs' one server, standard library only), `outpost-gate` in the runner (the duck's proxy) | [RFC-0017](rfc/RFC-0017-robot-access.md) |
| **Robot programs** | The LEGO robots' gate programs and MuJoCo world | The brick, the world | The navigator | `robots/nxt-shooterbot/src/outpost_brick` (the NXT's), `apps/ev3-gate` (the EV3's), `libs/mujoco` (`outpost_mujoco`, the world) | [ADR-0039](adr/ADR-0039-lego-simulated-in-mujoco-only.md), [RFC-0037](rfc/RFC-0037-lego-in-mujoco.md) |
| **Run format and the Observatory** | Every run recorded one way (format 2, MCAP); the viewer and its API, live and replay | Runs | Robots, hosts | `libs/runfile`, `apps/observatory` | [ADR-0007](adr/ADR-0007-run-file-format-2.md), [the Observatory's contract](https://github.com/chipi/outpost/blob/main/apps/observatory/CONTRACT.md) |
| **World model** | Objects, the semantic map, sites and their areas | Places and things | Robots | `libs/worldmodel` | [RFC-0016](rfc/RFC-0016-objects-and-semantic-map.md) |
| **Mission Control** | The operator's control panel: robots, environments, sites, goals, live status, STOP | Robots through their adapters, host services by URL | How a navigator works, the truth | `apps/mission-control`; the goal schemas and planner are `libs/missions` | [RFC-0014](rfc/RFC-0014-mission-control.md), [RFC-0030](rfc/RFC-0030-missions.md) |
| **Workshop and sensor reader** | Sensors on a desk: units, sensor pages, a live unit page | Sensors | Robots, the lab | `apps/workshop` (`outpost_workshop`), `libs/sensor` (`outpost_sensor`), `libs/web/viewer` | [ADR-0042](adr/ADR-0042-one-sensor-viewer.md), [RFC-0042](rfc/RFC-0042-the-workshop.md), [RFC-0046](rfc/RFC-0046-bring-your-own-sensor.md) |

### Package boundaries

Which package may import which is checked on every `make lint` by `make check-boundaries`
(`scripts/check_boundaries.py`, [RFC-0018 §10](rfc/RFC-0018-lab-projects-and-seams.md)). The table
in the script today:

| Unit | May import (besides itself) |
| --- | --- |
| `runfile`, `robotgate`, `missions`, `worldmodel`, `outpost_gate`, `outpost_sensor` | nothing of the lab |
| `outpost_workshop` | `runfile` (its installation file, since 2026-12-21), never `runfile.truthcopy`, `runfile.scenefile` or `runfile.scenemap` |
| `navcore` | `runfile`, `worldmodel`, `robotgate` |
| `outpost_connect` | `runfile`, `robotgate` |
| `outpost_mujoco` | `runfile` |
| `outpost_host` | `runfile` (never the runner or a robot) |
| `outpost_runner` | `runfile`, `robotgate`, `worldmodel`, `outpost_host` (it finds a robot by name, never imports one) |
| `observatory` | `runfile` |
| `mission_control` | `robotgate`, `runfile`, `missions`; its tests also `observatory` |
| `outpost_brick` | `runfile`, `robotgate`, `outpost_mujoco`, `outpost_gate` |
| the duck's navigator (`duck.nav`, `duck.payload`, `duck.plugins`, `duck.profile`) | `runfile`, `robotgate`, `worldmodel`, `navcore` |
| the duck's other code | also `outpost_host`, `outpost_runner` |

On top of the table: Mission Control may not import the modules that open the data folder or the
index (`runfile.catalog`, `index`, `mcapio`, `store`, `truthcopy`, `signals`): it reads runs through
the Observatory's API. The sensor reader may not import the truth's modules. A host kind's fields
(`truth_port`, `scene_dir`, `sockets`) may be read only inside `outpost_host`. The paths RFC-0038
step 8 and ADR-0039 removed fail anywhere in text. `scripts/check_test_stacks.py` (in the same
target) fails a Mission Control test that starts a gate, a referee, a connector or a simulator
itself; Mission Control's tests reach a simulated robot only through the host service.
`EXCEPTIONS` and `BASELINE` are both empty. The check reads imports, not behaviour: it does not
see a module named in a string or a `sys.path` trick.

### Who owns what, and where each part shows itself

The operator's question of 2026-12-09, "the navigator has no UI of its own: how do we think about
that?", answered so it is not asked again.

- **Mission Control** owns the robots, their leases, the sites, the goals and mission planning. It
  operates: it hands a navigator a goal and shows what happens. It does not navigate.
- **The navigator** owns navigation. It has **no UI of its own, by design**: it is the part under
  test, a headless process that must run the same in a simulator and on a real robot, and
  everything it does crosses its contract and the run it writes. A screen of its own would be a
  second way out of it, round the seam.
- **The Observatory** owns reading runs: the plan, the obstacle memory, belief against the truth,
  its decisions over time.
- **The Workshop** ([the plan](wip/WORKSHOP-PLAN.md)) owns sensors. It never drives a robot.
  **Built (2026-12-16, in part):** the sensor reader (one program owns a camera and serves it as
  the Foxglove WebSocket and a JSON-RPC control seam), the viewer component and the Workshop app
  (Inventory, Sensors by kind, sensor pages, Drivers, a live unit page). It is new code beside the
  core path and nothing has run on a real camera. **Not built:** benches and sessions, the
  simulator adapters, proposals, a reader on a robot.

| Where | What of the navigator | When |
| --- | --- | --- |
| Mission Control, the Goal panel and goal runs | its decisions as it drives, the plan, the map; Cancel | live |
| The Observatory | the plan, memory, belief and truth, decisions, the scene | afterwards |
| Mission Control, Settings | its numbers: the robot profile's terms, versioned | before a run |

In one line: **Mission Control operates it, the Observatory shows what it did, and the Workshop
makes sure what it senses is true.** **Decided 2026-12-09, not built:** a place to test the
navigator on purpose in a browser (a challenge bench), after the Workshop and before MVP 2. Today
that is the command line (`outpost-runner challenge`, `evaluation run` and `compare`).

## Where the lab keeps its files

**Built** ([ADR-0043](adr/ADR-0043-where-the-lab-keeps-its-files.md), steps 1 to 7, on main):
`runfile.layout` has one function per folder and every program asks it. The root is the
installation's `data`; under it, at fixed names, `runs`, `scenes`, `evaluations`, `models`, `index`
(`index/index.sqlite`), `nightly` and `state` (default `<data>/state`, the host service's folder
and the profile store: `<state>/host`, `<state>/profiles`; the checkout's programs use
`<data>/state/observatory`, `control` and `deploy`). A key the installation names wins. Scratch,
the simulator lock and Pollen's caches never default into `data`. `scripts/folders.py` gives the
Makefile, the nightly and `viewers.sh` their paths. A default folder that is not there, beside the
old one that is, is refused in one line (`layout.Unmigrated`).

**The migration of this machine is done** (ADR-0043 step 8, 2026-12-20, with
[the guide](guides/migrate-the-layout.md); the lab does not run on the Mac mini). The index is
`/work/robotics-lab/data/index/index.sqlite` (2380 runs before and after), Mission Control's
state `data/state/control`, the deploy's `data/state/deploy`, the nightly's output `data/nightly`;
`/work/robotics-lab/state` is gone. The nightly's units write `data/nightly`. Main (13382805) is
deployed, after the operator's checkout was pulled to main and the host service restarted on it
(a first deploy of main was rolled back while the checkout was older: OPEN-ITEMS).

## How a goal flows

### Mission Control

The operator chooses a robot, then one of its environments. Mission Control asks that entry's host
service (`environments`), asks for an `up` when it is not up, and gives goals to the robot's
referee at the address the service reports. STOP never goes through the navigator: Mission Control
sends it to the gate.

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

The guardrails that need no truth stay the navigator's: the speed cap, the no-go area in its
planner, the time limit, stuck. The referee also reads the simulator's clock: a real-time factor
under `--rtf-low` is the anomaly `rtf_low` and the run has no verdict.

### A batch course: a challenge, an evaluation, an exploration

`outpost-runner challenge`, `evaluation run`, `eval`, `explore` and `go` take `--robot`. **Built:**
`challenge` and `evaluation run` bring the robot up and place it through the host service with no
host file (`referee: false`, the course is its own referee and asks the service for the truth
token); a scene goes by content. `outpost-runner challenge` runs the NXT and the EV3 as well as the
duck; challenges 1 to 20 pass on both LEGO robots except NXT 6 seed 2, a load flake (OPEN-ITEMS
W6, W7). The LEGO course is decided as 1 to 20 and 24 to 31; 21 to 23 wait for a live map.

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
obstacle: the simulator's touches, our patch to Pollen's body server, else MuJoCo's collision on
the recorded pose; it fails the run) from the **proximity alert** (a ring round the trunk,
`footprint.alert_m`; recorded, fails nothing). **Built in `outpost-runner challenge`;** `eval`,
`explore` and Mission Control's live `contact` guardrail (`outpost_runner.guard`) still use the
footprint circle.

A run gets `pass: null` and a `no_verdict` reason rather than a guess when it cannot be judged:
`rtf_low` (the simulator ran under real time), `contact_unchecked` (no contact source), `load`
(an evaluation seed set aside at a machine load over its limit, 8 by default).

**The lag guard (`no_verdict: lag`), built (`94c5af55`, on main 2026-12-20).** The simulated duck
fails under the machine's load while the simulator keeps real time (OPEN-ITEMS: `duck-ch1` passed
4 of 10 at a load peak of 15.1, every failure `stopped_by_guardrail` at a real-time factor of 1.0),
so `rtf_low` does not show that the navigator kept up. Every navigator tick row now says
`state_age_s`, the longest the state stream was silent since the last row
(`navcore.navigator`); a challenge run reads the largest into `result.json` `lag`
(`outpost_runner.challenge.lag_of`) and, over the profile's `anomalies.state_stale_s` (the duck's
3 s), has `pass: null` and `no_verdict: lag: ...` (`challenge.lagged`), which an evaluation reads
like `rtf_low` ([the runner's contract](https://github.com/chipi/outpost/blob/main/libs/runner/CONTRACT.md)).
The evaluation's load limit is unchanged. **Not covered by it:** a goal given to the referee
(Mission Control's runs) has no lag verdict; a lag under the limit is recorded and not judged; no
run of real load has met it yet. The cause is not found: the recorded reading is that the
navigator's input stops, not the simulator's clock.

### The real robot

**Built on stand-ins, never run** (amendment 6, above): the host service and the referee on `real`.
A real robot has no truth; the guardrails that need one are the robot's own, and the run says
`real`. Real variants and `verified` are the operator's to write (`AGENTS.md` rule 6); no real
profile value has been measured. **Decided, not built:** the real LEGO robots' calibration, the
duck's bring-up ([DUCK-BRINGUP](wip/DUCK-BRINGUP.md)) and the learned controllers' safety review
([LEARNED-REAL-SAFETY-REVIEW](wip/LEARNED-REAL-SAFETY-REVIEW.md)). The Track3r's profile declares
no speed, so Mission Control refuses its adapter until one is measured.

## The seams (where something else can be plugged in)

| Seam | What can change behind it | Defined in |
| --- | --- | --- |
| A layer's plugin, with provider `ours` or `robot` | another robot, or another plugin on the same robot (a learned local controller against `rules@1`) | [RFC-0020](rfc/RFC-0020-robot-profiles-and-plugins.md), [RFC-0025 §3.12](rfc/RFC-0025-mvp1-to-mvp2.md) |
| A host kind (world, reset, connections, truth reader, contact source) | another simulator: Gazebo is planned | [RFC-0028](rfc/RFC-0028-host-kind-contract.md) |
| The host service's API (`environments`, `up`, `down`, `place`, `status`, `truth-token`) | another machine; a simulator on another host | [ADR-0040](adr/ADR-0040-the-core-path.md) decision 11 |
| The installation's `environments` entry | where a robot runs in an environment | `runfile.installation` |
| The payload contract (`hello`, `localise`, `goal.*`, `stop`) | another navigator: `robots/duck/payloads/straight.py` is a second one | `runfile.navcontract` |
| The navigator API | another robot's navigator, behind the referee | [Mission Control's contract](https://github.com/chipi/outpost/blob/main/apps/mission-control/CONTRACT.md) |
| Mission Control's adapters (`fake`, `duck-sim`, `duck-real`, `lego`) | another robot in the control panel; the NXT and the EV3 are one `lego` adapter, told apart by the gate's `hello` | [RFC-0014](rfc/RFC-0014-mission-control.md) |
| The gate's protocol | another robot's lock | [RFC-0017](rfc/RFC-0017-robot-access.md) |
| The run format | another recorder; the Observatory reads only the format | [ADR-0007](adr/ADR-0007-run-file-format-2.md) |
| The camera socket and the sensor reader's faces | a real camera's detector | [ADR-0042](adr/ADR-0042-one-sensor-viewer.md), `runfile.cameracontract` |

## Not yet generic

- **Three robots have run on the core path in simulators** (the duck, the NXT, the EV3 base).
  The navigator is the same core (RFC-0038 built, every step); the LEGO robots' plugin sets are
  small. The Track3r has only a `real` entry (no MuJoCo environment yet); the Spike3r is parked.
  No real robot has run on the core path.
- **Two simulators exist** (Pollen's and MuJoCo); the host kind rule is tested again when Gazebo
  is the third. [ADR-0031](adr/ADR-0031-generalise-at-three-cases.md): an abstraction is built at
  three cases.
- **The runner reads its robot's numbers once, when it starts**
  ([RFC-0022](rfc/RFC-0022-platform-layout-and-names.md)); with several robots up at once the
  referee is one per robot and the batch course takes one `--robot`.
- **The duck's operator tools and the apartment stay the duck's** (`observatory record`, `rerun`,
  `replay`, `picture` and `world` with `--robot duck`, which run the tools its registration names).
- **Open consolidations (phase F):** nxt-web's gate on `robotgate`, one scene model, one run writer;
  [BEFORE-MVP2](wip/BEFORE-MVP2.md) section 2.

## Not covered

I did not run the stack. I did not recheck what Mission Control reports of the layers today, the
Mac mini's and the X3's state, the nightly's timer and the host service on this machine
(`outpost-host.service`, `outpost-nightly.timer`: installed 2026-12-15 per OPEN-ITEMS W10), the
`lab-map.svg` figure beyond the labels corrected here, or the code behind ADR-0040's amendments 3
to 5 line by line (their tests exist; I read the code for kinds, boundaries, layout, adapters,
commands and the profile store).

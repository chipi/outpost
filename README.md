# robotics-lab

A simulator-first lab for robot autonomy. Any robot sits behind one interface; **Mission Control**
runs its missions, the **Observatory** records and replays every run, a challenge course evaluates its
navigation on frozen scenarios against the simulator's truth, and learned controllers are trained
and evaluated against the rules they would replace. The real robot comes last, after the simulator.

[![The Observatory replaying a run: the duck's body in 3D, what it believed against what was true,
and the timeline of every stream](docs/assets/screenshots/observatory-3d-dark-1440.png)](docs/index.md)

Docs site: **<https://chipi.github.io/outpost/>**

## What is in it

- **Operate:** Mission Control (`apps/mission-control`) holds robots, readiness, sites and areas,
  goals, and a STOP that always works, behind one API; each robot plugs in through an adapter.
- **Record and watch:** the Observatory (`apps/observatory`, once called miniview) keeps every run
  as an MCAP file, live and replayed, with the robot's belief against the truth, its map, its plan
  and its alarms.
- **Test:** a challenge course (28 numbered challenges,
  [RFC-0008](docs/rfc/RFC-0008-challenge-course.md)) scores a navigator by the simulator's truth,
  one difficulty at a time, and frozen scenario sets compare one navigator with another.
- **Learn:** learned local controllers, trained on a GPU box in the public
  [chipi/microduck-nav](https://github.com/chipi/microduck-nav) and evaluated against the rules on
  those sets ([the guide](docs/training/index.md)).
- **Robots:** each fills the same six layers (sensing, localisation and mapping, planning and
  behaviour, local control, safety, locomotion) with its own plugins, named in its profile
  ([the architecture](docs/architecture.md#the-layers); approved 2026-11-30, built by RFC-0025
  step 2 and after), simulator first; which ones are wired
  today is in [Projects](#projects).

| Observatory: every run | Mission Control: the robot page |
| --- | --- |
| ![The Observatory's run list](docs/assets/screenshots/observatory-runs-dark-1440.png) | ![Mission Control's robot page: readiness, alarms, parts](docs/assets/screenshots/control-robot-dark-1440.png) |

The screenshots come from a fixture run and the fake robot (`make screenshots`); no simulator and no
robot were running.

## Quick start

You need [uv](https://docs.astral.sh/uv/) and `make`. Docker is needed only for the `*-up` targets.
The Makefile's folders come from your installation file (`~/.config/outpost/installation.json`,
key `data`: every folder sits under it, [ADR-0043](docs/adr/ADR-0043-where-the-lab-keeps-its-files.md)),
or name your own as below.

```bash
make help                 # every target, one line each
make ci-fast              # lint and every project's unit tests: no simulator, no robot
make docs-serve           # this documentation at http://127.0.0.1:8765

# Mission Control with the fake robot, no Docker: http://127.0.0.1:8060/
make run-mission-control MISSION_CONTROL_STATE=$HOME/.local/state/outpost/control

# The Observatory on a folder of runs (in Docker): http://127.0.0.1:8070/
make up-observatory OBSERVATORY_DATA=$HOME/robotics-lab/data \
  OBSERVATORY_INDEX_DIR=$HOME/robotics-lab/index

# The NXT web UI with a simulated brick (no robot): http://127.0.0.1:8000/
make run-gate FAKE=1

make screenshots          # retake the pictures above
```

The Observatory has no runs until something records one: a run opens from a folder in format 2
([the contract](apps/observatory/CONTRACT.md)). The fixture run the screenshots use is built in
`scripts/look_shots.py`.
**The simulated duck** needs Pollen's simulator on the machine, which is not in this repository: set
the machine up with `outpost-host setup`, check it with `outpost-host check`, and name the checkouts
in the installation's `simulators.pollen` (the host service, `outpost-host serve`, brings the duck
up from it; [RFC-0021](docs/rfc/RFC-0021-sim-host-and-payload.md)). Then
`outpost-runner challenge`, `outpost-runner explore`, `outpost-runner go` and
`make test-core-path ROBOT=duck ENV=pollen` run on it. They reset the simulator and
are not part of CI.

## How it fits together

**The rule:** the navigator sees only what a real robot would give it (its sensors, its motors, its
map). The simulator's truth (where the robot really is) is the runner's alone: for evaluating, for the
safety guardrails, for the recording. Every path keeps it so: a challenge, an exploration, a goal
from Mission Control (RFC-0021 step 6, checked while each run goes).

```mermaid
flowchart LR
  OP(("Operator")) --> MC["Mission Control<br/>robots, sites, goals, STOP"]
  OP --> OBS["Observatory<br/>every run, live and replay"]
  MC -- "goals" --> RUN["Runner<br/>evaluator, truth guardrails,<br/>official run"]
  RUN -- "goals, cancel" --> NAV["Navigator<br/>(payload process)"]
  PROFILE["Robot profile<br/>layers and plugins"] --> NAV
  NAV -- "move" --> GATE["Gate<br/>one driver"] --> SIM
  NAV -- "depth, map, camera" --> SIM["Host: the simulator<br/>robot's sockets"]
  RUN -. "truth" .-> TRUTH[("Truth")]
  SIM --- TRUTH
  RUN -- "run + truth" --> OBS
  MC -- "STOP" --> GATE
```

| Piece | Knows | Never knows |
| --- | --- | --- |
| Robot profile and its layers' plugins ([RFC-0020](docs/rfc/RFC-0020-robot-profiles-and-plugins.md), [RFC-0025 §3.12](docs/rfc/RFC-0025-mvp1-to-mvp2.md)) | the robot | any machine, any run |
| Host, a simulator kind ([RFC-0021](docs/rfc/RFC-0021-sim-host-and-payload.md), `libs/simhost`) | the machine and its simulator | any navigator |
| Navigator, the payload | the robot's sockets and profile | the truth, the host file |
| Runner | the host, the truth, the course's rules | how the navigator thinks |
| Gate ([RFC-0017](docs/rfc/RFC-0017-robot-access.md)) | who holds the robot | what they do with it |
| Run format and Observatory | runs | robots, hosts |
| Mission Control ([RFC-0014](docs/rfc/RFC-0014-mission-control.md)) | robots, through their adapters | the truth, how a navigator works |

The whole map, with how a goal flows on each path and where every seam is:
[How the platform fits together](docs/architecture.md). The runner is a library of its own
(`libs/runner`, `outpost-runner` commands) that finds a robot by name and never imports it:
[RFC-0022](docs/rfc/RFC-0022-platform-layout-and-names.md).

## Projects

Three kinds of folder (RFC-0018). Every project is its own uv project with its own `.venv` and
`uv.lock`; the libraries are path sources.

| Path | What |
| --- | --- |
| [apps/observatory/](apps/observatory/) | The Observatory (once called miniview): runs as MCAP, an API with live runs, the workbench pages (`make up-observatory`; [CONTRACT.md](apps/observatory/CONTRACT.md)) |
| [apps/mission-control/](apps/mission-control/) | Mission Control (RFC-0014): robots, goals, sites and areas behind one API; adapters for a fake robot, the simulated duck (behind `outpost-gate` and `outpost-runner referee`) and the NXT (`make test-mission-control`, `make run-mission-control`, `make test-core-path ROBOT=duck ENV=pollen`; [CONTRACT.md](apps/mission-control/CONTRACT.md)) |
| [apps/nxt-web/](apps/nxt-web/) | The NXT 2.0 brick's NXC programs, its toolchain and Docker image, its setup and recordings; the Python (`outpost_brick`, the web UI and gate) is in [robots/nxt-shooterbot/](robots/nxt-shooterbot/) |
| [libs/simhost/](libs/simhost/) | The simulator host (RFC-0021) and the host service (`outpost-host serve`, `up`, `down`, `place`, `status`, `environments`, `lock`), the reset, the truth sampler; standard library only. A machine is set up for it by `outpost-host setup` and checked by `outpost-host check` |
| [libs/runner/](libs/runner/) | The runner (RFC-0021, RFC-0022), `outpost_runner`: starts a robot's navigator as a payload, evaluates it by the truth, writes the official run; the course and its evaluator, the scores, the simulated camera, the gate proxy; `outpost-runner challenge`, `outpost-runner eval`, `outpost-runner explore`, `outpost-runner go`, `outpost-runner referee`, `outpost-gate`, `outpost-runner scenarios` (scenario sets for the eval repository: `export`, and `mine`, which turns failed runs into scenarios) (`--robot duck`; the old `duck-*` names work for one release) |
| [libs/runfile/](libs/runfile/) | The run format: schemas, writer and reader, keys, the truth copy, the importers of a robot's log, the catalog |
| [libs/gate/](libs/gate/) | The robot gate (RFC-0017), `robotgate`: one driver per robot |
| [libs/gateserver/](libs/gateserver/) | The gate programs' one server (ADR-0041), `outpost_gate`: the lease, the JSON-RPC newline protocol and the socket server of nxt-web and the EV3's gate; standard library only, Python 3.5 clean (the brick's file carries a copy) |
| [libs/mujoco/](libs/mujoco/) | The LEGO robots' MuJoCo world (RFC-0037), `outpost_mujoco`: `WorldParams`, the scene as MJCF, `MjWorld`; both simulator wrappers import it |
| [libs/harness/](libs/harness/) | The harness (RFC-0064), `harness`: a request worked through step by step by a planner that may only name tools it was given; the model proxy's client; standard library only |
| [libs/missions/](libs/missions/) | Mission planning (RFC-0030), `missions`: the goal schemas, the guardrail vocabulary and its merge, the planner; data in, data out, no robot; standard library only |
| [libs/navcore/](libs/navcore/) | The navigator's robot-neutral core (RFC-0038), `navcore`: path following, the cost grid and planner, frames, pace, the stuck and sweep checks, exploration, the goal record, and the capability plugins any robot may name (`navcore.plugins`, RFC-0038 D8: `diffdrive@1`, `range1d@1`, `dead_reckoning@1`, `looking@none`, `rules@1`; `make test-robot ROBOT=nxt-shooterbot`); imports the run format only, never a robot. Being carved out of `duck.nav` step by step |
| [libs/legoconnect/](libs/legoconnect/) | The LEGO connector (RFC-0038 section 3.4), `outpost_connect`, `outpost-connect`: in front of one LEGO gate (the NXT's nxt-web first), it serves the navigator's robot protocol on a Unix socket (`robot.subscribe`, `robot.move {vx, vyaw}`, the gate's lease, a state with `t_ns` and `odom` from the tachos and the gate's own stops) and, with `--depth-socket`, the navigator's depth socket (`range.stream`: the ultrasonic as `{t_ns, range_m, seq}` frames); imports the run format and the gate only |
| [libs/worldmodel/](libs/worldmodel/) | Objects, the semantic map and sites, which know no robot |
| [libs/web/](libs/web/) | The web library both apps share (RFC-0024): the design tokens and fonts, the three.js stage, the palette, layouts, time, evidence links; plain ES modules, served at `/lib/` (`make test-web`) |
| [libs/worlds/](libs/worlds/) | The world builder (RFC-0063), `worlds`, `outpost-world`: a short list of building steps to a world file, a floor plan, and what a robot can reach in it on the navigator's own map; ten example worlds, from a child's room to a football stadium |
| [scenes/](scenes/) | The scenes, one folder each with a `scene.json` (bounds, rooms, hazards, boxes), versioned here and read by `libs/runfile` (the scene file, PHASE5-NEXT-PLAN item 2); `scenes/apartment` |
| [dashboards/](dashboards/) | The Grafana dashboard for the telemetry (`outpost-live.json`; `make grafana-dry`, `make grafana-import`; [TELEMETRY](docs/wip/TELEMETRY.md)) |
| [robots/duck/](robots/duck/) | Pollen's Microduck: its profile and plugins, its navigator (a payload), its simulator scenes and probes, its tools (`observatory record`, `rerun`, `replay`, `picture` and `world` with `--robot duck` ...); registered for the runner as `duck` |
| [robots/](robots/) | Each robot's description and meshes (RFC-0011): the duck, the EV3s, the NXT Shooterbot |

Which package may import which is checked by `scripts/check_boundaries.py` (run by `make lint`);
the table is in [RFC-0018 §10](docs/rfc/RFC-0018-lab-projects-and-seams.md).

Beside this repository:

| Repository | What |
| --- | --- |
| [chipi/microduck-nav](https://github.com/chipi/microduck-nav) (public) | NVIDIA's obstacle-avoidance task ported to mjlab against Pollen's walker: the training code, its tasks and its tests. This repository's navigator loads what it trains as a plugin of the local-control layer (`robots/duck/src/duck/plugins/learned.py`) |
| A private eval repository | The datasets of frozen scenarios (exported by `outpost-runner scenarios`), the evaluation runs and their pre-registered comparison, built on eval-harness |

## Status

- **MVP 1: built.** The platform, both apps and their shared web library, the simulated duck behind
  Mission Control, the NXT's simulator behind it too, a staging stack deployed on the lab's server
  (the fake robot only), and telemetry into the lab's dashboards. The look-and-feel review closed
  on 2026-11-26. What is left of it: this close-out (docs, name and branding), the NXT at the
  brick, and the staging cut-over to a real robot, which wait on hardware and a maintenance
  window ([the handover](docs/wip/HANDOVER.md)).
- **The learning arc, paused, before MVP 2.** The duck's learned local controller: a first training
  run (M1) passed, two longer ones (M2a, M2b) are trained, and our rules are the baseline on the
  frozen sets (30 of 30 on `avoidance_v1`, 23 of 40 on the harder `avoidance_v2`, no collisions).
  The first learned controllers do not beat that baseline yet (20 and 9 of 40 on `avoidance_v2`).
  Its training steps wait on milestone A, the navigator through the hard scenes without contact
  ([the plan](docs/wip/LEARNING-ARC-PLAN.md),
  [RFC-0031](docs/rfc/RFC-0031-learning-in-the-lab.md)), and by the operator's order of
  2026-12-19 it resumes after phases A to F. The real duck arrives in one to two weeks.
- **Before MVP 2, in the operator's order (2026-12-19):** phases A to F, then the learning arc,
  then LEGO v1, with MVP 1's leftovers where their dependencies allow
  ([the plan](docs/wip/BEFORE-MVP2.md)).
- **MVP 2: next, not started.** A TurtleBot3 Burger on ROS 2 Jazzy and Gazebo Harmonic. A one-day
  spike ran the simulator headless and mapped a room with SLAM Toolbox
  ([the spike](docs/wip/MVP2-SPIKE.md)); the design is
  [RFC-0025](docs/rfc/RFC-0025-mvp1-to-mvp2.md).

## Checks and CI

The same make targets run on the workstation and in CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)),
so a red job reproduces locally with the target it names. CI runs `ci-fast` as its parts, side by side
(`make ci-fast-libraries`, `ci-fast-gates`, `ci-fast-navigators`, `ci-fast-processes`):

| Target | What |
| --- | --- |
| `make ci-fast` | lint (compile, workflows, package boundaries), then `test-deploy`, `test-libs`, `test-web` and every project's unit tests: `test-gate` (nxt), `test-robot ROBOT=duck`, `test-observatory`, `test-mission-control` |
| `make test-libs` | each library's own tests, each in its own environment (`libs/runfile`, `simhost`, `gate`, `missions`, `runner`) |
| `make test-web` | the shared web library: one token file, one three.js (standard library only) |
| `make test-deploy` | `scripts/deploy.py`'s self-test: a named commit's files, the overlay, the record and the rollback (no Docker) |
| `make test-mission-control-pages` | Mission Control's page in headless Chromium at phone and desktop width, light and dark |
| `make test-observatory-pages` | the Observatory's page in headless Chromium (`OBSERVATORY_CHROMIUM`, else Playwright's) |
| `make test-integration` | the NXT web UI image (built from the repo root) answers with a simulated brick and records an Observatory run |
| `make test-observatory-image` | the Observatory's image runs with the data mounted read only and its index on its own volume, serves a run, and cannot write the data |
| `make test-run-compat` | a run opens fully in Rerun (`mcap check`, `mcap convert`), in the Observatory, and in Lichtblick (its image, headless) when `COMPAT_LICHTBLICK=1`; guards ADR-0007's compatibility |
| `make perf-observatory` | not in CI: replays a real run at 20 Hz through the writer with the page open and prints latency, bytes per page and lock hold time |
| `make build-brick-programs` | every NXC program compiles for the brick |
| `make ci` | all of the above and the docs (`docs-lint`, `docs-build`) |

`make viewer-up`, `make viewer-down` and `make test-viewer` still work until the commands are
renamed (ADR-0041); the `miniview` command and the `MINIVIEW_*` variables are gone.

## Docs

The docs site is **<https://chipi.github.io/outpost/>**, built from [`docs/`](docs/index.md)
with MkDocs Material; `make docs-serve` reads it locally and `make docs-validate` (Markdown lint and
the strict build) runs before every push.

- [User guides](docs/guides/index.md): Mission Control, the Observatory, the NXT web app, the
  command line.
- [How the platform fits together](docs/architecture.md), the map.
- [The handover](docs/wip/HANDOVER.md), the living status, and
  [the phase 5 plan](docs/wip/PHASE5-NEXT-PLAN.md).
- [Training the controller](docs/training/index.md), a guide to the learned controller from first
  principles.
- [Proposals (RFC)](docs/rfc/README.md), [decisions (ADR)](docs/adr/README.md),
  [in progress](docs/wip/README.md) and [history](docs/history/README.md).

## Licence

The code is [MIT](LICENSE). The catalog's data (sensor pages, robots' profiles and registrations) is
CC BY 4.0: see [LICENSE-DATA.md](LICENSE-DATA.md), which also lists the third-party material under
its own terms: the Microduck's model from Pollen Robotics ([robots/duck/NOTICE.md](robots/duck/NOTICE.md)),
the LDraw models, Foxglove's schemas (`libs/runfile/src/runfile/schemas/LICENSE-foxglove-schemas.txt`)
and the vendored browser libraries (`libs/web/vendor/npm/`).

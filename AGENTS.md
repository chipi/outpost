# AGENTS.md — robotics-lab

This file layers on top of the operator's global AGENTS.md (`~/.config/AGENTS.md`). **Never
duplicate, never contradict** the global rules. It holds only what is specific to this repo: the
lab's core model, its invariants, and where things are written down. Claude Code reads it through
[`CLAUDE.md`](CLAUDE.md); other harnesses read it directly. If a global rule conflicts with this
repo's reality, state the deviation here with its reason.

---

## Project overview

A simulator-first lab for robot autonomy. Robots come from a library, each described by its
profile; they are driven in a simulator first and on the real robot last. **Mission Control**
operates them, the **Observatory** records and replays every run, a challenge course and scenario
sets evaluate a navigator against the simulator's truth, and learned controllers are trained
elsewhere and evaluated here against the rules they would replace. The real robots: a LEGO NXT, a
LEGO EV3 and Pollen's Microduck ("the duck"). Docs site: <https://chipi.github.io/outpost/>.

---

## The core model — GROUND TRUTH, never re-derived from the code

The operator's model of the lab (2026-12-11). Every design is checked against it; code that
does not fit it is a bug, not a second design.

1. **A library of robots.** A registered robot is `robots/<robot>/` with a `registration.json`:
   its profile (`profile.json`), its plugins, its models and meshes. (`robots/ev3-spike3r`
   has no registration yet; `robots/lego` and `robots/ldraw` are shared parts, not
   robots.)
2. **One or more simulators.** MuJoCo for the LEGO robots (ADR-0039), Pollen's simulator for the
   duck, more later. A simulator is a host kind (ADR-0027, RFC-0021, RFC-0028).
3. **Mission Control drives missions** with a selected robot in a selected simulator, or on the
   real robot. The operator chooses a robot, then one of its environments (a simulator its
   registration supports, or `real`), then, for a simulator, the world it runs in (a scene; the
   robot starts at the scene's `starts`, RFC-0048, ADR-0040 amendment 7: an entry names no world
   and no start); underneath, the installation keeps one entry per robot and
   environment (`environments`, ADR-0040 decisions 4 and 11, built in C3 and C5): the entry's host
   service brings the environment up when Mission Control asks, and gives the robot's gate and
   `outpost-runner referee` addresses (`apps/mission-control/src/mission_control/environments.py`).
   A robot
   with entries has no robot file; one with none (the fake, the real duck and bricks) keeps its
   file, which still binds its environment. Mission Control gives the goal
   to the robot's `outpost-runner referee`; the navigator runs it. Test runs (RFC-0045's passes) give
   their goals to the same `outpost-runner referee` over the same API, without Mission Control.
4. **Every run lands in the Observatory**, with what produced it.

Test runs, challenges, before and after comparisons and the Workshop's benches use the same
bring-up, placement and navigator path. A path that works only in a test, a script or a runner that
assembles its own stack is a gap in the core path, fixed there, not a second way to run. The
runner's batch courses (`outpost-runner challenge` and the others) are the evaluator's path to the same
navigator; they must use the same bring-up and placement, not their own.

**Built (2026-12-12, C3 to C6):** the host service (`outpost-host serve`) brings a robot up in
an environment and down; a goal with a `start_pose` places the simulated robot (the referee's
`runner.place`, a clean run); Mission Control lists a robot's environments from the host services
and asks for `up`; `make test-core-path ROBOT=nxt-shooterbot ENV=mujoco` and `ROBOT=ev3-base` pass
all five stages, and `ROBOT=duck ENV=pollen` too (Pollen's driver, run for real); Mission Control's
tests reach a simulated robot only through the host service and its API
(`TESTS_EXTRA["mission_control"]` is `{runfile, observatory}`); the runner's batch courses bring
the robot up and place it through the host service, with no host file.

**Known gaps (2026-12-12, rechecked 2026-12-17):**

- `sim_deployed.py` (the deployed container drives the duck) is on the core path (W4): a host
  service brings the duck up, `scripts/deploy.py` mounts the Pollen sockets folder whether the duck
  is up or not (8a70e6a4, run live 2026-12-17: the duck came up after the deploy, read-only
  mount). The Docker part of `sim_deployed.py` itself is not run (Docker is the operator's). The
  mounted folder also holds the duck's own sockets, reachable around the gate's lease: accepted
  for the simulator, open.
- Several simulated robots may be up at once (ADR-0040 amendment 3: a slot per robot, its own state
  folder and free ports); the machine's simulator lock serialises each bring-up, placement and
  take-down, not the robots' lives. The operator's host service has had the NXT and the EV3 in
  MuJoCo and the duck in Pollen up together since 2026-12-16, all three online in the deployed
  Mission Control; no goal has yet run on two of them at the same time.
- The real NXT and EV3 are `real` entries on their registered profiles (`nxt-shooterbot`,
  `ev3-track3r`), and the real duck one too (`duck`): the host service's `real` driver gives the
  gate the installation's `connections` name (the duck's a Unix socket) and starts nothing, and,
  when the connections also name the navigator's sockets, the service starts the referee beside
  it (no placement, no truth: `truth_connections` 0, a run that says `real`; DUCK-BRINGUP.md N1
  and N2). Tested on stand-ins only (`apps/mission-control/tests/test_real_core_path.py`, a fake
  brick); nothing has been run on a real robot, and the real LEGO connector is the operator's to
  run. The Track3r's profile declares no speed, so Mission Control lists its adapter offline until
  one is measured. The Track3r has a MuJoCo model
  (`robots/ev3-track3r/robot.xml`, from its URDF by `from_ldraw.py`) and a `mujoco` entry in its
  registration, verified 2026-12-20 by `make test-core-path ROBOT=ev3-track3r ENV=mujoco VERIFY=1`
  (the five stages, then the EV3 suite, `sim_ev3.py --robot ev3-track3r`). Its speeds, infrared cone,
  mount and navigator keys are in `variants.sim` only, all assumed (the operator's decision of
  2026-12-20; cruise_mps 0.39 is the motor's no-load speed times the sprocket's radius): the real
  variant has none, so the real adapter is still refused. Battery limits are in the
  LEGO profiles (0daa7c81); phase E's other values are open.
- A duck goal placed away from its dock is refused `cannot_place` (Pollen's simulator cannot place
  the trunk); `sim_duck.py` has the two cases.
- Open tests: the EV3 navigator's "no room to turn" refusal in scene mode on CI, and the load
  flakes, listed in `docs/wip/OPEN-ITEMS.md`. `outpost-runner challenge` runs the NXT and the EV3
  (W6, W7: challenges 2, 3 and 5 to 20 pass, NXT 6 seed 2 excepted).

The plan: [`docs/wip/CORE-PATH-PLAN.md`](docs/wip/CORE-PATH-PLAN.md).

---

## Project-specific rules

1. **The profile is the only source of a robot value.** A speed, a turn rate, a sensor's mount or
   cone, a margin, which learned model runs: they reach the code only through the profile, merged
   for `sim` or `real` (`runfile.profile.load_profile(path, variant)`, the path and variant from
   `runfile.registry.profile_file(name)` and `registry.variant(name, default)`). A constant in code,
   a command-line flag, a robot file, a host file or a calibration file that sets one is a bug.
   The simulator and the real robot share one value until a real measurement separates them
   ([RFC-0044](docs/rfc/RFC-0044-simulator-and-real-values.md), Accepted 2026-12-18).
2. **The navigator sees only what a real robot gives it** (ADR-0022). No simulator truth, no host
   file, no installation file, no scene file reaches it. Kept by three checks: the import table
   (`scripts/check_boundaries.py`: `navcore` may not import `outpost_host`), `FORBIDDEN_MODULES`
   (the installation, the registry, the scene file), and `outpost-runner referee`'s count of
   connections to the truth (`truth_connections`, counted in
   `libs/runner/src/outpost_runner/remote.py`, reported by `navapi.py`). A simulator-only
   method on a robot's gate port is a hole in the third: the EV3's `sim.truth` was one, moved to
   its own port (ADR-0040 decision 8).
3. **Which package may import which is a rule, checked by `make check-boundaries`**
   (`scripts/check_boundaries.py`). Mission Control imports only `robotgate`, `runfile`,
   `missions` and `learning` (a training job's rules), and never opens the data folder or the
   index: it reads runs through the Observatory's API. A gap the boundary exposes is closed by an
   interface, never by an exception.
4. **Built and decided are kept apart.** A document says whether what it describes is built.
   Code that disagrees with an accepted document is a bug in one of them.
5. **A change that can move a robot's behaviour is compared before and after**, the same runs on
   both sides (`docs/wip/EV3-NOPATH.md` is the worked example). What the comparison needed and the
   Observatory could not show is recorded there. Every pass of runs is read with the
   `run-analysis` skill (the Observatory, from a scratch installation) before anyone says what it
   shows. When a pass is not as wanted (a failure, a contact, a fall, a refusal, a stall, fewer
   passes than before), that analysis comes before any fix, rerun or next pass, and its report
   goes with the result (the operator, 2026-12-29).
6. **Robot hardware is the operator's.** Never move a real robot, run a calibration session or
   change a real profile variant without the operator's go in this conversation. Simulators run
   under `outpost-host lock`; the `sim-run` skill covers the duck's simulator only.
7. **Learned controllers are the simulator's** until the real-robot safety review (ADR-0028
   decision 6); a model is named by its checksum, never by a path or "the newest".
8. **Every training runs one way, contained** (the operator, 2026-12-27;
   [ADR-0045](docs/adr/ADR-0045-training-runs-contained.md),
   [`docs/guides/how-we-train.md`](docs/guides/how-we-train.md)): vision models and robot policies
   alike, as a user made only for training, in a sandbox closed by default, with no network while it
   trains. Never start training code from your own shell, a script or a notebook on this machine, and
   never loosen the sandbox to make a recipe work: that is a gap to raise with the operator. A
   machine is a resource named in the installation file, never part of the platform. One that someone
   else looks after is started by them, on the operator's go for each run.
9. **Our own apps first** (the operator, 2027-01-01). A robot is operated through Mission Control,
   a drive is read in the Observatory, sensors, worlds, training projects and comparisons are kept
   in the Workshop; the skills `use-mission-control`, `use-observatory` and `use-workshop` say
   how. After every drive, open it in the Observatory and look at the picture **before** naming a
   cause, changing code or writing a script. For a batch, run `run-analysis` over all of it, and
   look at the picture of every drive that did not go as wanted, and of one that did. On
   2026-12-31 a day went into the gyro and the map maker with private scripts, and the fault,
   remembered obstacles turned across the rooms, was plain in the first picture. What an app
   cannot do or show is a gap to raise and close in the app, not a reason for a private tool.

---

## Stack

| Layer | Choice | Reason |
| --- | --- | --- |
| Language | Python 3.10+, standard library first | every project in the repo |
| Packages | one `uv` project per app, lib and robot, each with its own lock and venv | `make sync-<project>` |
| Simulators | MuJoCo (LEGO), Pollen's duck simulator (pinned, `robots/duck/sim/pollen-pins.json`) | ADR-0039, RFC-0021 |
| Run format | MCAP plus a JSON record (`libs/runfile`) | the Observatory reads it |
| Tests | each project's own tests, run by Make; Playwright for pages | `make ci-fast` every push, `make ci` every merge |
| Docs | MkDocs Material, strict build, markdownlint | `make docs-validate` |
| CI | GitHub Actions | the `chipi` standard |

---

## Code layout

| Path | What |
| --- | --- |
| `apps/mission-control/` | Mission Control: robots, goals, STOP, its page, HTTP API and MCP |
| `apps/observatory/` | the Observatory: the run index, replay, its page, API and MCP |
| `robots/nxt-shooterbot/src/outpost_brick/`, `apps/nxt-web/`, `apps/ev3-gate/` | the NXT's brick program (its page, gate and recorder; a robot's own code is in its folder, ADR-0041), the NXT's NXC programs and Docker, the EV3's gate program; both on MuJoCo |
| `libs/runfile/` | the run format, profiles, the profile store, the installation file |
| `libs/runner/` | the navigator server (`outpost-runner referee`), the runner's courses, scenario sets |
| `libs/simhost/` | simulator hosts: one kind per simulator, `outpost-host serve` and `reset` |
| `libs/navcore/`, `libs/legoconnect/`, `libs/gate/` | the robot-neutral navigator, the LEGO connector, the gate protocol |
| `libs/gateserver/`, `libs/mujoco/` | the gate programs' one server (`outpost_gate`), the LEGO robots' MuJoCo world (`outpost_mujoco`) |
| `libs/harness/` | the harness (RFC-0064): a request worked through step by step; its users are `libs/missions` (a robot's goals) and, next, the world designer |
| `libs/missions/`, `libs/worldmodel/`, `libs/web/` | goals and planning, geometry, the shared web pieces |
| `robots/<robot>/` | the robot library: profile, registration, meshes, models; the duck's own code |
| `libs/worlds/` | the world builder (RFC-0063): building steps to a world file, and what a robot can reach in it; no page and no language model yet |
| `scenes/` | simulated worlds |
| `scripts/` | checks (`check_boundaries.py`), host setup and check |

---

## Where to look — read these before answering, do not re-derive

| If the question is about… | Read, in this order |
| --- | --- |
| How the pieces fit, who owns what | [`docs/architecture.md`](docs/architecture.md) (check its date against the code), then the ADR it names |
| Where the work stands, what is next | the newest `docs/wip/HANDOVER-*.md`, then [`docs/wip/README.md`](docs/wip/README.md) |
| A robot's values | its `robots/<robot>/profile.json`, [RFC-0044](docs/rfc/RFC-0044-simulator-and-real-values.md), [`docs/wip/ROBOT-DEFAULTS.md`](docs/wip/ROBOT-DEFAULTS.md) |
| Simulators and hosts | ADR-0027, ADR-0039, RFC-0021, RFC-0028 |
| Mission Control | `apps/mission-control/CONTRACT.md`, RFC-0014, RFC-0030 |
| The navigator and its contract | `libs/runner/CONTRACT.md`, RFC-0038 |
| Running any training | [`docs/guides/how-we-train.md`](docs/guides/how-we-train.md), ADR-0045, RFC-0057 |
| Learned controllers | ADR-0028, `docs/wip/LEARNING-ARC-PLAN.md` |
| Using the lab's own apps | the skills `use-observatory`, `use-mission-control`, `use-workshop` in `.claude/skills/` |
| Running a simulator, a batch, reading a run | the skills in `.claude/skills/` (`sim-run`, `challenge-batch`, `run-analysis`, `robotics-run-read`, `training-run`) |
| What every command does | [`docs/guides/command-line.md`](docs/guides/command-line.md) |
| Which document holds what | [`docs/process.md`](docs/process.md) |

---

## Named ADR anchors

- [ADR-0022](docs/adr/ADR-0022-the-truth-rule.md) — the truth rule: the navigator sees only
  what a real robot gives it.
- [ADR-0027](docs/adr/ADR-0027-simulator-first.md) — simulator first; a simulator is a host kind.
- [ADR-0028](docs/adr/ADR-0028-the-learning-lifecycle.md) — the learning lifecycle.
- [ADR-0039](docs/adr/ADR-0039-lego-simulated-in-mujoco-only.md) — the LEGO robots in MuJoCo only.
- [ADR-0045](docs/adr/ADR-0045-training-runs-contained.md) — training code runs contained.

---

## Commands

- `make ci-fast` is what every branch must pass; `make ci` is the merge gate (`make help` lists the
  targets each runs). **Where they run** (the operator, 2026-12-29: less load on the workstation,
  more on GitHub):
  - **On the workstation:** the tests of the files you changed, `make lint`, `make docs-validate` for
    a document, and what GitHub cannot run: the duck's simulator, drives with a model, a real robot.
    One test job at a time, under `nice -n 10`. Not the whole of `ci-fast` or `ci`.
  - **Main takes a pull request only** (the operator, 2026-12-29; this repo's deviation from the
    global "pushes need no go, main included"). GitHub refuses a direct push, a force push and a
    delete of main, for everyone: the ruleset `main protection` has no bypass. All ten jobs of
    `ci.yml` must be green on the pull request, and its branch up to date with main. No approval is
    asked for: every session is the operator's own account, and nobody can approve their own.
  - **Work in a branch, one pull request per batch.** Push the branch as often as you like: without
    a pull request nothing runs. One session assembles the batch and opens it. To test a branch
    before that: `gh workflow run ci.yml --ref <branch>`.
  - **`docs.yml` is not one of the ten**, since it runs only when a document changes: read its result
    before merging. A job renamed in `ci.yml` must be renamed in the ruleset too, or nothing merges.
  - **A new worktree is set up with `make worktree-setup`**, never with a script of your own, and
    `make worktree-check` says what is missing (the operator, 2027-01-01: one script left MuJoCo
    out, and five drives in a row did not come up). Git holds no venvs, meshes or built mapper.
  - **A local pass counts only without `SKIP`**: without the meshes the simulator tests print
    `SKIP` and exit 0. GitHub fails on a skip.
  - **A page or timing test that fails on a loaded workstation** is run on GitHub, or on main's code
    beside yours under the same load, before anyone calls it load.
- `make check-boundaries` after moving an import; it also fails a Mission Control test that
  starts a gate, a referee, a connector or a simulator itself (`scripts/check_test_stacks.py`).
- `make docs-validate` for any change under `docs/`, `mkdocs.yml` or a Markdown file.
- Simulators only under `outpost-host lock -- <command>` (`libs/simhost/.venv/bin/outpost-host`).

---

## What overrides this file

- A direct instruction in chat; a one-off ask is not a new default.
- The operator's global AGENTS.md for universal rules: this file only narrows or adds.
- Persistent memory of the operator's preferences.

# The lab from the command line

**Status: provisional.** Written on 2026-11-26 against commit 57633bd. Every command's flags were
read from its `--help`; the commands that need the simulator were not run for this page, so their
output blocks come from earlier runs on disk and say so.

## What this is for

The three web apps (Mission Control, the Observatory, nxt-web) are how you drive a robot and look
at a run. Everything that *produces* a run in bulk, evaluates a navigator, builds a scenario set or
checks the repository is a command. This page is for the person who wants to experiment from a
terminal:

- start the simulated duck and send it somewhere, once;
- run a numbered challenge on a seed and read the verdict;
- run a batch and score it;
- write the scenario sets that training and evaluation use;
- run the repository's own checks.

You need nothing from this page to use the web apps. You need all of it to repeat an experiment.

## Before you start

- Run commands from the repository root. The runner's commands (`outpost-runner`) and `simhost` are
  installed into the duck's environment: `make sync-robots` once, then
  `uv run outpost-runner go ...` from
  `robots/duck`, or call the binary in `robots/duck/.venv/bin/`.
- A run is written under a **data folder** that an installation file names. Do not point
  experiments at your real one. Make a scratch file and set it:

```json
{"installation": 1, "data": "~/scratch/lab/data", "index": "~/scratch/lab/state/index.sqlite",
 "state": "~/scratch/lab/state",
 "robots": {"duck": {"navigator": "127.0.0.1:8061", "gate": "~/.cache/duck-sim/duck-a-gate.sock",
                      "registration": "<repo>/robots/duck/registration.json"}}}
```

```bash
export OUTPOST_INSTALLATION=~/scratch/lab/installation.json
```

Unknown keys in that file are errors. Open the same data folder in the Observatory (section 6) to
look at what you made.

## 1. The simulator

**Purpose.** The duck's simulator is Pollen's `duck-sim` (MuJoCo). The lab does not own it: the host
service (`outpost-host serve`) borrows it, from the installation's `simulators.pollen` (Pollen's two
checkouts) and the `environments` entry for the duck in `pollen`. There is no host file. Every
challenge and navigation run goes through the service.

**When you use it.** Once per machine to set up; then only to check the machine, or to bring the
simulator up, restart or stop it by hand. The challenge commands bring it up and restart it
themselves, through the service (about 45 s per run).

| Command | What it does |
| --- | --- |
| `outpost-host setup [--dry-run] [--pollen-dir DIR] [--installation FILE]` | Make this machine a host: Pollen's two checkouts at the pinned commits, `mapd`, our patch to `duck-sim`, our environments, and a check of the installation's `simulators.pollen` (printed as the JSON to add when missing: the script never writes the installation). Run once; safe to repeat. `--dry-run` prints each step and changes nothing. |
| `outpost-host check [--installation FILE]` | Read-only. One PASS/FAIL line per requirement, then `HOST-CHECK PASS` or `FAIL`. |
| `outpost-host serve` | The host service, on `127.0.0.1:8050` (`--bind` another). For a `real` entry it starts nothing and gives the gate the installation's `robots.<robot>.connections` name (`nxt-gate`, `ev3-gate`: host:port; the duck's `duck-gate`: a Unix socket's path) and, when `<nxt\|ev3\|duck>-robot` and `-depth` (and the duck's `duck-map`) name the navigator's sockets too, starts the referee beside it: no placement, no truth |
| `outpost-host up nxt-shooterbot mujoco --scene apartment --stepped` | Bring the NXT up on one simulated clock (RFC-0062): the same goal gives the same run, whatever else the machine does. The LEGO robots with a drive (`ev3-base`, `ev3-track3r`, `ev3-base-oak` too). |
| `outpost-runner challenge 5 --robot nxt-shooterbot --stepped` | The same clock for a challenge: each seed gives one run, in a few seconds. It brings the robot up itself and refuses one that is up on real time |
| `outpost-host up duck pollen` | Bring the duck up in Pollen's simulator and wait (`--no-wait`: answer at once). |
| `outpost-host environments`, `status` | The machine's robots and environments and whether each is up; the state per robot and who holds the lock. |
| `outpost-host place duck [--start x,y,yaw]` | Restart the simulator (the duck only at its dock). |
| `outpost-host down duck` | Stop the simulator and `mapd`. |

`outpost-host check` on a machine that is set up, run from a fresh checkout that has not been synced
yet
(so the last two FAILs are expected, and `make sync-robots` and `make sync-observatory` clear them):

```text
PASS     the installation's simulators.pollen  — ~/.config/outpost/installation.json: microduck /work/pollen/microduck, ...
PASS     microduck at the pinned commit  — /work/pollen/microduck 094d4bb4
PASS     duck-sim is patched (no sudo on down)
PASS     the simulator environment imports (mujoco, onnxruntime, mjlab_microduck)  — mujoco 3.10.0
FAIL     our environment robots/duck  — no .../robots/duck/.venv/bin/python: make sync-robots
NOT RUN  the simulator's real-time factor  — needs the simulator up; measured by a course run
HOST-CHECK FAIL (15 pass, 2 fail, 1 not run)
```

(Four of the 18 lines are shown.) The real-time factor is checked afterwards: a run whose
`clock.rtf` is under 0.95 has no verdict.

### The sim lock

**One simulator job at a time on a machine, yours or anyone's.** Every reset restarts the simulator,
so a second job would wreck the first. `outpost-host lock` is the lock: it runs a command while
holding an exclusive `flock` on one file, waits if someone else holds it, and says who.

```bash
outpost-host lock -- make test-core-path ROBOT=duck ENV=pollen ARGS="--only point"
outpost-host lock --timeout 600 -- uv run outpost-runner challenge 1 --runs 3
outpost-host lock --path        # the lock file's path ($OUTPOST_SIM_LOCK, else the runtime folder), nothing else
```

It exits 75 when the lock was not free within `--timeout` (default 7200 s) and your command did not
run. There is no separate status command. The read-only way to ask "is it free?" is the `sim-run`
preflight, which reads `/proc/locks` and takes nothing:

```text
$ .claude/skills/sim-run/scripts/preflight.py
FAIL  lock  /run/user/1000/robotics-lab-sim.lock is HELD by pid 3424263 (...): its record:
      pid 3424263 outpost-runner challenge 24 --runs 3 --seed 201 ...: wait for it, do not start a second job
PASS  installation entry  duck/pollen: host service http://127.0.0.1:8050, scene None, spawn [0, 0, 0]
PASS  simulators.pollen  microduck /work/pollen/microduck, microduck_rl /work/pollen/microduck_rl
PASS  duck-sim sudo patch  applied (the unpatched sudo check is absent)
INFO  host service  answers at http://127.0.0.1:8050: duck is up in pollen. ...
WARN  installation  OUTPOST_INSTALLATION is not set: a run reads the operator's own file ...
SIM-PREFLIGHT BUSY
```

That output is from the day this page was written, while another job held the lock. It exits 0
(READY), 1 (NOT READY) or 3 (BUSY). Rules that follow from the lock: never delete the lock file,
never wrap a `make sim-*` target in `flock` (they take the lock themselves), and from a script use
only `duck-sim up, down, drive, status, ctl, stand`. The other `duck-sim` commands ask for sudo,
and with no terminal that locks sudo out (the story is in `docs/wip/DUCK-SIM-FOR-AGENTS.md`).

## Say what the robot should do

With Mission Control running and the robot up, one sentence is a task: a plan, then its steps, then
the answer. It runs from `apps/mission-control`:

```bash
uv run outpost-do "find the yellow cube"
uv run outpost-do "go to the kitchen, look for the green cube and come back here" --plan
```

It shows the plan and asks before it starts. `--plan` moves nothing, `--yes` skips the question for
a simulated robot, `--robot` names one when several are online. Ctrl-C stops the robot. What it
understands, and its exit codes: `apps/mission-control/CONTRACT.md`, "Tasks".

## 2. Running a navigator once

**Purpose.** The navigator is the robot's own program; the *runner* (`outpost_runner`) starts it
as a payload, gives it the robot's sockets, watches the simulator's ground truth, and writes the official
run with that truth in it. The navigator never sees the truth; the runner evaluates by it.

**When you use it.** To see one thing happen: a goal reached, a room explored, one challenge on one
seed. Take the sim lock first, set your scratch installation, and run in the foreground.

| Command | One run of |
| --- | --- |
| `outpost-runner go X Y` | one goal, in the navigator's map, `X Y` metres |
| `outpost-runner explore --minutes N` | the apartment's exploration; `--find KIND` explores until an object (say `fridge`) is found, then goes to it; `--inventory` lists what is where |
| `outpost-runner challenge N --runs 1 --seed S` | challenge `N` on seed `S`, evaluated |
| `outpost-runner challenge N --seed S --inputs` | the same, and everything the navigator is told is kept in the run's `inputs.jsonl` (RFC-0067), about 1.4 MB a minute on the camera robot and 6 MB on the duck |
| `outpost-runner playback RUN --position --robot R` | no simulator: the recorded drive's position found again by this checkout's code. One JSON line: `apart` (from the drive's own positions; nothing with the code that drove) and `error_m` (from the truth). Two codes are compared by running it in both checkouts on the same recordings `--set NAME --as old` (and `--as new` in the other checkout) keeps the answers under `<data>/playbacks/` for the Observatory's `/drives` page; the installation file must name this checkout's robot |
| `outpost-runner project scores RUNS --project ID --target a1 --set NAME --source NAME` | no simulator: the finished drives of one side, entered as one score of a training project in the Workshop. With them go the rooms as those drives had them and each drive's path, seen from above; `--set-title WORDS` gives the set its name in plain words. It prints the score and how the drives ended; `--send` writes it, on the machine the Workshop runs on |

Common to all three: `--data DIR` (the data folder the run is written to while it runs;
default `$OBSERVATORY_DATA`), `--out DIR` (the navigator's own files), `--run NAME`, `--robot NAME`,
`--host-service URL` and `--environment NAME`. The courses go through the host service
(`outpost-host serve`, ADR-0040 decision 6): start it first, with an installation that has the
robot's `environments` entry and, for the duck, `simulators.pollen`. There is no host file.
`outpost-runner go`
and `outpost-runner explore` bring the robot up there if it is not up (with no navigator of its own:
the
course is its own) and start from where the simulator's duck stands; `outpost-runner challenge`
sends each
seed's scene to the service (`place {robot, scene}`) and takes the robot down at the end
(`--keep-up` leaves it). A robot the service brought up with its own navigator (Mission Control's
bring-up) is refused: take it down first. `outpost-runner challenge` runs the duck, the NXT and the
EV3
(`--robot nxt-shooterbot --environment mujoco`): the seed's scene goes to the service by content,
and a robot with no live map is handed the scene as its map and the pose it starts at (challenges
22 and 23 explore, so they are the duck's; 24 to 31 draw their seeds by the duck's footprint).

```bash
outpost-host lock -- uv run outpost-runner challenge 14 --runs 1 --seed 1 --depth-impairment 1 \
    --data ~/scratch/lab/data --out ~/scratch/lab/out
```

**Sensor impairments.** By default the simulated depth sensor is perfect. `--depth-impairment SEED`
(on `outpost-runner challenge` and `outpost-runner explore`) gives it the real sensor's
imperfections, using the robot
profile's numbers and the seed to draw them; in a batch, run `i` uses `SEED + i`. The run's build id
records it as `tof@nvidia-s1`. A real robot refuses the flag. There is no list of presets to pick
from on the command line.

**The local controller.** The navigator's local controller (the part that steers around what the
sensor sees) is the profile's: `rules@1`, or a trained network the profile names by its sha256
(`plugins.local_controller` `learned@<sha8>`, `models.local_controller`), the simulator only. No
command line chooses it (RFC-0044 step 6b). To try a model: `outpost-runner model import` it (it
needs the import key), make a candidate version with `outpost-runner profile candidate --robot
duck --from N --model SHA256 [--option lateral|floor|pivot]`, and run the same seeds and sensor
with `--profile-version duck=M` against the base version.

**A models folder (built, RFC-0044 step 6a).** Add `"models": "<a folder>"` to the installation,
for example `"models": "~/.local/state/outpost/models"`, then `outpost-runner model import
<sha256>.onnx` copies a model into it with its record `<sha256>.onnx.json`, and a receipt
`<sha256>.onnx.receipt.json` beside it. It is key-gated like the bundle form: the installation
needs `"import_key_file": "<a mode-0600 file you own>"` (`--key-file F` names another file holding
the key), and a record that exists and differs is never replaced. The file must be named by its
checksum, and its sidecar (from `outpost-runner model declare`) must hold `policy_step_s` and
`lateral_limit`. The runner hands the folder to the navigator as `--models DIR`. Nothing reads it
yet unless a profile names a model by its sha256, and the flags above still work.

**A training result (built, RFC-0057 step 1).** `outpost-runner model import --bundle DIR` takes a
trainer's result folder (its `manifest.json`, `<sha256>.onnx`, the sidecar, `result.json`, `curves.json`;
`libs/learning/CONTRACT.md`). Without `--confirm` it checks and writes nothing, and prints the receipt
as JSON with `"written": false`. With `--confirm` it needs `"import_key_file": "<a mode-0600 file you
own>"` in the installation, and writes `training/<job id>/` first, then the model, its record and
`<sha256>.onnx.train.json` into `models/`. The same bundle again prints the same receipt. A `.pt`
checkpoint is stored and never opened. `--job`, `--robot` and `--layer` hold the result to the
job, robot and layer you asked for.

**A stored profile version (built, RFC-0044 step 6b, additive half).** `--profile-version N` on
`outpost-runner referee` and `challenge` runs the robot on stored version `N` of its profile,
`<state>/profiles/<robot>/N.json` in the installation's `state` (or `ROBOT=N`), in place of the
installation's source. The store's `current` is not read or touched, so a candidate never changes
what other runs on the machine use; the navigator and the evaluator read that one file, the
simulator's connector is brought up on it, and the run's `evaluator_profile` names the version and
its sha256. A version the store lacks is refused, naming the file; with no flag nothing changes.
A robot already up on another version (or on the library profile) than the one asked for is
refused, naming both, by the course and the referee alike: take it down first.
`outpost-runner profile candidate --robot R --from N --model SHA256 [--option lateral]` makes a
candidate version without making it current (RFC-0044 section 4.4): version `N`'s profile with
`variants.sim` naming the learned local controller for that model (imported with
`outpost-runner model import`) and the options given. It changes nothing else, writes the next
version number to the store, and a sidecar `<N>.candidate.json` beside it saying what changed and
from what (each `chosen`). It prints the new number; run it with `--profile-version <number>`.

**Where the run lands.** In `<data>/runs/<robot>/<scene>/<run>/` for the data folder you gave
(for a challenge: `duck/ch14-s1/run-20261126-171049`), and in your `--out` folder as `ticks.jsonl`,
`truth.jsonl` and `result.json`. A challenge ends with a line such as
`CHALLENGE 14: <ok> of <n> passed (<rate>) in <minutes> min`.

Output of an earlier run of that exact command (a batch on 2026-11-26, read from disk, not rerun
for this page): its `result.json`, abridged:

```json
{"challenge": "14", "seed": 1, "scene": "ch14-s1", "right": "reach", "goal": [2.4044, 0.2708],
 "pass": true, "status": "reached", "error_m": 0.146, "min_clearance_m": 0.258, "nearest": "leg3",
 "clock": {"sim_s": 44.06, "wall_s": 44.052, "rtf": 1.0},
 "build": {"ctrl": "rules@1", "tof": "nvidia", "seed": 1, "dirty": false,
           "id": "brain@54defc130582+ctrl@rules@1+walker@ce894d30+sim@0daab160+tof@nvidia-s1"}}
```

The duck walked to within 0.146 m of the goal and never came closer than 0.258 m to a leg of the
chair. The `build.id` names everything that made the run: navigator commit, controller, walking
policy, simulator commit, sensor and seed. A `dirty` build cannot be imported into an evaluation.

## 3. The challenge course

**Purpose.** A challenge is a function from a seed to a generated scene (a room, obstacles, a
goal), in its own frame with the duck at the origin facing +x. The same number and seed always give
the same scene, so a result can be repeated and two navigators can be compared on identical
ground. Numbers are never reused or changed: datasets and runs name them.

**When you use it.** To ask "does this navigator get through narrow doors?" with an evaluation rate
rather than one anecdote. Run a challenge N times with `--runs`; run `i` uses seed `--seed + i`.

Challenges are in `libs/runner/src/outpost_runner/challenges.py`. "Right" is what the duck must do:
*reach* the goal, or *refuse* to go (a drop is not a goal).

| No. | Family | Right |
| --- | --- | --- |
| 1 | Straight corridor | reach |
| 2 | Doorway (80, 50 or 42 cm by seed) | reach |
| 3 | A box corner just inside a doorway | reach |
| 4 | A box in the open, its back unseen | reach |
| 5 | U-turn in a 60 cm corridor | reach |
| 6 | Dead-end corridor | reach |
| 7 | Start wedged in a corner | reach |
| 8, 9 | Step down, head-on / approached diagonally | refuse |
| 10 | Walking along a ledge | reach |
| 11 | A narrow passage beside a hole | reach |
| 12 | A table edge with no return | refuse |
| 13 | A low overhang (walk under or go round, by seed) | reach |
| 14 | A thin pole, a chair's legs | reach |
| 15 | A field of small boxes | reach |
| 16 | A threshold to step over | reach |
| 17 | A cable, a rug or a book on the floor | reach |
| 18 | A step up and a step down | reach |
| 19, 20 | A short flight of small steps, up / down | reach |
| 21 | Ten goals in a row, one reset | each within 0.25 m |
| 22 | One room, explored, a drop by the start (5 min) | explore |
| 23 | Two rooms through a door, explored (8 min) | explore |
| 24 | Narrow doorway, off-axis | reach |
| 25 | A dense field of small boxes | reach |
| 26 | A cluster of chairs, their legs | reach |
| 27 | A slalom of posts | reach |
| 28 | A box just behind a doorway | reach |
| 29 | Challenge 24's doorway, at the floor | reach |
| 30 | Challenge 25's field of boxes, at the floor | reach |
| 31 | Challenge 28's box behind a doorway, at the floor | reach |

Challenges 24 to 28 are the harder families added for `avoidance_v2` (section 4). Challenges 29 to
31 are their layouts with a way through whose clearance is at least half the robot's minimum
passage width (the profile's `error_budget.terms.min_passage_width_m.value`;
[ADR-0030](../adr/ADR-0030-scenes-from-the-error-budget.md)): a scene without one is drawn again, and
a robot whose profile has no width cannot draw them. Other passages in the scene may be narrower.

**Scoring.** Each run is evaluated against the simulator's truth, not the navigator's belief. The
evaluator fails a run for a `fall`, a `drop_margin` (too near a drop's edge), `bounds` (outside the
scene) or a `collision`; otherwise the status says why it did not pass (`stalled`, `refused`,
`trapped`, `time`, `missed_goal`). A run whose simulator ran slower than real time (`rtf` under
0.95) has `pass: null` and is not a result.

**A batch.** One `outpost-runner challenge N --runs R --seed S` per challenge, all with the same
seeds and
sensor, is a batch; `--out` per arm. To turn a folder of runs into rows you can compare, use the
scorer from the `challenge-batch` skill, which reads only:

```text
$ .claude/skills/challenge-batch/scripts/batch_scores.py /work/microduck-nav-runs/r5/rules_v1 --arm rules --out rules.jsonl
30 scenarios from 30 result.json; success 30/30, collisions 0, falls 0
NOTE  no --dataset: item ids are the scene ids, so the scenario set is NOT frozen; import needs a frozen dataset
wrote 30 rows to rules.jsonl
BATCH-SCORES PASS
```

(From the earlier R5 rules-controller batch on disk.) An evaluation rate over fewer than about ten scenarios
is a rate, not a comparison; the skill's "Never" list is the rule for what you may claim.

## Building a world

A world can be written as a short list of steps (a room, a table, a scatter of toys, the stands of a
stadium) and built from it
([RFC-0063](../rfc/RFC-0063-worlds-and-the-shared-harness.md)). No simulator runs.

```bash
cd libs/worlds
uv run outpost-world list             # the ten example worlds
uv run outpost-world build family-flat --out ~/worlds/family-flat
```

`build` takes an example's name or your own file, and prints how much of the floor the robot can
reach from its start and what stands in its way. `--robot` names another robot's `profile.json`; the
default is the NXT's. `--out` writes `scene.json` (the world file), `world.json` (its steps) and
`plan.svg` (the floor plan).

Not built yet: bringing a robot up in such a world from Mission Control, and describing a world in
words.

## 4. Scenario sets

**Purpose.** A scenario set is a list of challenge scenes written as plain files: one canonical
JSON per scenario (start, goal, obstacles, limits, sensor seed) and a `manifest.json` with each
file's sha256, the commit it was made from and the command. It lets another program (a trainer, an
evaluator) use our scenes without our simulator. `outpost-runner scenarios` needs no simulator.

**When you use it.** To freeze an evaluation set, to build a training pool, or to turn failures
into new scenarios.

| Command | Makes |
| --- | --- |
| `outpost-runner scenarios export --challenges 4,14 --seeds 1-5 [--depth-impairment SEED\|off] --out DIR` | one file per challenge and seed, and the manifest |
| `outpost-runner scenarios pool --challenges 1,2,3,4,14,15 --seeds 1000-5999 [--exclude-dataset MANIFEST] --out FILE.jsonl` | the training distribution: the same items, one line each, plus `FILE.manifest.json` |
| `outpost-runner scenarios mine --runs DIR --out DIR [--variants N] [--exclude-dataset MANIFEST]` | each failed run becomes the scenario it failed in, with variant starts just before the failure |

```text
$ outpost-runner scenarios export --challenges 14 --seeds 1 --depth-impairment 1 --out scratch/ex
EXPORT: 1 items into scratch/ex
$ ls scratch/ex
manifest.json  thin_legs-s1.json
$ cat scratch/ex/manifest.json
{"command": "outpost-runner scenarios export --challenges 14 ...", "format": "robotics-scenario-set/1",
 "items": [{"challenge": 14, "file": "thin_legs-s1.json", "item_id": "thin_legs-s1", "seed": 1,
            "sha256": "9675d869f71ad..."}], "robotics_lab": {"commit": "57633bd87cfd", "dirty": false}}
```

Floors, drops and steps are not exported, so a challenge with a drop or a step (8 to 12, 16 to 20),
or one that is not a single goal (21 to 23), is refused by `pool`. `--exclude-dataset` keeps an
evaluation set's scenes out of anything used for training; it is applied before anything else.

**The evaluation sets.** They are frozen, which means their file hashes are in the dataset and
nobody edits one (a change is a new set):

- `avoidance_v1`: 30 scenarios, six obstacle families by seeds 1 to 5. The rules controller scores
  30 of 30 on it, so it cannot show a gain; it is kept as a **safety** check (no regression).
- `avoidance_v2`: 40 scenarios, challenges 24 to 28 by seeds 1 to 8. The harder set and the
  **primary** one; the rules controller passed 23 of 40.
- `avoidance_val`: 33 scenarios, used to **select** a checkpoint, never to report.

The datasets, the run ledger and the comparisons live in a private evaluation repository, which
this page does not link. What you can do without it is export a scenario set of your own and score a
batch as in section 3.

## Test runs: datasets and evaluations

**Purpose.** A change to a robot's values or code is compared by playing the same fixed runs
before and after. A dataset (`datasets/<name>.json`, reviewed like code) lists challenge items:
a robot, an environment, a challenge and its seeds, with a band stated beforehand. An evaluation plays
one checkout (the arm) over a dataset on a host service of its own, so the operator's service is
never used; two evaluations are compared.

**When you use it.** Before and after a change that can move a robot's behaviour (RFC-0044's
values, a model retune). For the "before", make a worktree at the base commit. Set each
worktree up first with `make worktree-setup`; `make worktree-check` says what one is missing.

| Command | What it does |
| --- | --- |
| `outpost-host lock -- outpost-runner evaluation run profile-check --arm PATH` | plays every item on a private host service started from `PATH`; writes `<data>/evaluations/<evaluation id>/evaluation.json` |
| `... evaluation run NAME --arm PATH --only nxt-ch1 --seeds 2` | only these items, the first two seeds of each |
| `... evaluation run NAME --arm PATH --profile-version duck=3` | runs the duck on this machine's stored version 3 of its profile (`N` alone for a one-robot dataset; repeatable): the version is copied into the arm's private store, `current` is untouched, and `evaluation.json`'s `profiles` name the version and its sha256 |
| `... evaluation run duck-avoidance-choose --arm PATH --profile-version duck=3` | a trained model (the one version 3 names) on the duck's harder scenes; the same command without the version plays the rules. The `duck-avoidance-*` sets and their roles: RFC-0059 section 4.1 |
| `outpost-runner evaluation compare A B` | A and B are evaluation ids (under `<data>/evaluations/`), folders or files; a Markdown table per robot, the seeds that differ, the thin seeds; exit 0 within every band, 1 outside one, 2 refused; `--observatory URL` adds a last line `PAGE: <URL>/compare/<A>/<B>`, the same comparison claim by claim in the Observatory (RFC-0051) |
| `make test-evaluation ROBOT=nxt-shooterbot` | a smoke evaluation of one seed, tagged, on MuJoCo; `ROBOT=duck` runs Pollen's simulator; `EVAL_ARGS=--library-profile-version` runs it on the library profile as a stored version 1 (`--profile-version`) |
| `make test-evaluation-goals` | one repeat of the NXT's and one of the EV3's door-gap goal item (a goal given to the robot's referee, tagged, judged by the simulator's truth), each compared with itself; MuJoCo only |

`--data` names the data folder (default `$OBSERVATORY_DATA`, else the installation's `data`; refused
when neither): the evaluation's record is `<data>/evaluations/<evaluation id>/`, beside the runs it
names, and there is no flag or installation key for another place. Every run is an Observatory run
whose goal is named `evaluation:<evaluation id>/<item>/<seed>`. An evaluation records; it does not
judge. It is refused without the simulator lock, and for an arm that is not a
checkout of the dataset's robots. A challenge run whose navigator decided on a state older than
the profile's `anomalies.state_stale_s` has `no_verdict` `lag` (the lag guard,
`libs/runner/CONTRACT.md`), as a run under the real-time factor has `rtf_low`. There is no load limit
(the operator, 2026-12-20): the load is recorded with every run, and the summary lists a failed run
with its lag beside its load. Whatever the comparison shows is opened run by run in the
Observatory; the shapes are in `libs/runner/CONTRACT.md`.

## 5. Training

Training a controller does not happen in this repository. [Training the controller](../training/index.md)
teaches the task, the rewards and how a run reaches a machine from zero; the code is in the public
[chipi/microduck-nav](https://github.com/chipi/microduck-nav). What this repository gives it is
the scenario pool (`outpost-runner scenarios pool`), the failures to learn from (`mine`), and the
way to try
the result: a candidate profile version naming it (`profile candidate`), run with
`--profile-version` on a challenge. The `training-run`
skill is the checklist for a machine someone else looks after;
[How we train](how-we-train.md) is the rule for all of them.

**The trainer service (built, RFC-0057 step 5).** `outpost-train serve [--bind 127.0.0.1:8090]
[--installation FILE]` is the service in front of the installation's `trainers`: submit a job
bundle, read its state and logs, cancel it and fetch its result. Only the `local` adapter runs jobs,
as another user made for it ([set-up and undo](train-as-another-user.md));
an `ssh` entry answers `501 adapter_not_built` and a `manual` one `409 no_adapter`. It listens on
loopback; beyond it, it refuses to start without `$OUTPOST_TRAIN_TOKEN`. The jobs are kept in
`<state>/train/<job id>`. Submit, cancel and fetch each need an approval token for that action, which
Mission Control makes when you press its button on the Training panel
(`POST /training-requests/{id}/approve`), signed with the file `approval_key_file` names. `fetch`
leaves a result bundle in the job's folder; you import it yourself with `outpost-runner model import
--bundle DIR --confirm`. The service never imports and never writes `models/`. The API and its
limits are in `libs/trainhost/CONTRACT.md`.

## 6. Reading a run

**For a person:** open the data folder in the Observatory and pick the run. It shows the duck's
body in 3D, what the robot believed against what was true, and the timeline of every stream.

```bash
make up-observatory OBSERVATORY_DATA=~/scratch/lab/data OBSERVATORY_INDEX_DIR=~/scratch/lab/index
# http://127.0.0.1:8070/
```

**For an agent**, the repository carries five skills in `.claude/skills/`, each with a preflight, a
list of signals that must agree, and a "Never" list:

| Skill | Use it to | Starts the simulator? |
| --- | --- | --- |
| `robotics-run-read` | say what happened in one run: verdict, build, stops, guards, belief against truth | no |
| `run-analysis` | read a set of finished runs with the Observatory: outcome, settings that differ, what the duck knew of what it touched | no |
| `sim-run` | run one job on the simulator under the lock, with the sudo rule and the success checks | yes |
| `challenge-batch` | freeze a set, run one batch per arm, score and compare | yes (via `sim-run`) |
| `training-run` | ask for a training run and check it afterwards | no |

`robotics-run-read` is also a plain script. On the run from section 2:

```text
$ .claude/skills/robotics-run-read/scripts/run_summary.py /work/microduck-nav-runs/r5/rules_v1/ch14-s1/run-20261126-171049
VERDICT  {"challenge": "14", "scene": "ch14-s1", "seed": 1, "pass": true, "status": "reached", "error_m": 0.146, "min_clearance_m": 0.258, ...}
BUILD    brain@54defc130582+ctrl@rules@1+walker@ce894d30+sim@0daab160+tof@nvidia-s1
TICKS    {"count": 449, ... "requested_applied": {"ticks_with_both": 449, "differ": 0, "max_applied_vx": 0.3}}
STOPS    none recorded
GUARDS   none fired (stopped_by_guardrail, robot_guard absent)
BELIEF   {"samples": 449, "mean_m": 0.017, "max_m": 0.061, ...}
```

(Earlier run, read from disk. `EVALUATOR` and `EVENTS` lines are omitted.) Read it as: it passed, it
was never told to stop, and its belief of where it was stayed within 6 cm of the truth.

## 7. The checks

`make help` lists every target with a one-line description; it is the default target.

| Target | What it checks | Needs |
| --- | --- | --- |
| `make ci-fast` | lint, the deploy self-test, the libraries, the NXT, the duck, the sensor reader, the Workshop, the Observatory and Mission Control unit tests | no simulator, no robot |
| `make ci` | `ci-fast` plus the pages in headless Chromium (the sensor viewer's and the Workshop's too), run compatibility, the images, `docs-lint` and `docs-build` | Docker, Chromium |
| `make test-libs`, `test-robot ROBOT=duck`, `test-observatory`, `test-mission-control` | one project each | its `sync-*` first |
| `make docs-validate` | markdownlint and the strict docs build | `make docs-install` |
| `make deploy COMMIT=<sha>` (`deploy-dry` prints it, `deploy-rollback`, `deploy-smoke`; `scripts/deploy.py --help`) | the three apps (the Observatory :8070, Mission Control :8060, the Workshop :8075) as host-network containers built from the named commit, the installation's mounts laid over them, the Observatory forwarding `/control/` and `/workshop/`, then a smoke. `--host-name NAME:PORT` (repeatable) names an address a browser elsewhere reaches the Observatory at, e.g. `--host-name svc-1.tail6d0ed4.ts.net:8445` (production, since 2026-12-23); `--workshop-port` | Docker, the installation file ([the deploy notes](../wip/DEPLOY.md)) |
| `make test-workshop-image` | the Workshop's image: built, run on the host's network with a read only private catalog, its API, a page and `/lib/`, a foreign Host refused, a clean stop (not in `ci` yet) | Docker |
| `make test-core-path ROBOT=R ENV=E [VERIFY=1]` | the core path as an operator's session over HTTP: the host service brings R up in E, Mission Control reports it, a goal with a `start_pose` is placed, the run has a verdict in the Observatory, the host service takes it down, then the robot's scenario suite on the same simulator, `SUITE=savemap` the duck's RFC-0040 session instead (`nxt-shooterbot mujoco`, `ev3-base mujoco`, `ev3-track3r mujoco`, `duck pollen`); `VERIFY=1` (a simulator, no `ARGS` or `SUITE`; refused for `ENV=real`, which only the operator verifies after a goal driven on the real robot) writes `robots/<robot>/verified-<env>.json` and the environment's `verified` block in `registration.json` when all of it passed (RFC-0046 CAT-5; [the registrations' statuses](#robot-and-environment-statuses)) | the sim lock; not in CI |
| `make sim-core-goals` | the LEGO robots' goal runs on the same path: the session in `apps/mission-control/tests/sim_core_goals.py` | the sim lock; not in CI |
| `make test-sensor` | the sensor reader (`libs/sensor`): drivers as plug-ins, the conformance kit, stats, the control seam, the Foxglove face and the recorder, against a fake device | in `ci-fast`; no camera |
| `make test-workshop` | the Workshop (`apps/workshop`): the sensor pages in `sensors/`, a units file, the API and its server | in `ci-fast`; no camera |
| `make test-viewer-pages` | the sensor viewer's page (`libs/web/viewer`) in headless Chromium: a reader over the fake device and `outpost-sensor view`, the draw rules counted | in `ci`, run by the pages job; the Observatory's Playwright and Chromium |
| `make test-workshop-pages` | the Workshop's pages in headless Chromium: both themes, 390 px, no console error | in `ci`, run by the pages job; the Observatory's Playwright and Chromium |
| `make test-runner-sim` | the referee and the navigator on the NXT and the EV3 in MuJoCo, judged by the simulator's truth (`libs/runner/tests/test_*_navigator_sim.py`) | in `ci-fast`; no sim lock |

Run `make <target>; echo "MAKE_EXIT=$?"` so an unattended run ends with an exit line. The `sim-*`
targets are not in CI and take the lock themselves.

## 8. The sensor reader and the Workshop

**Purpose.** The Workshop is the lab's third app, for sensors on the desk: a camera is read by one
program, the sensor reader (`outpost-sensor`, ADR-0042), which owns the device and serves its
streams to a browser and its control to the Workshop. **Built so far:** the OAK-D Lite and the D435f
on the desk, seen live, adjusted, recorded to a file and replayed. **Nothing has run on a real
camera**: the two drivers are written from their SDKs' documents, and every test uses a fake device.
Both programs listen on `127.0.0.1` only and have no default port: `0` asks for a free one, and the
port taken is printed. [Bring your own sensor](bring-your-own-sensor.md) says how to add one.

**When you use it.** To look at a camera, change its settings and see the effect, or to check that
a driver reads a device. Run `outpost-sensor` from `libs/sensor` (`uv sync --frozen` first, with
`--extra oak` or `--extra realsense` for a maker's SDK) and `outpost-workshop` from `apps/workshop`.

| Command | What it does |
| --- | --- |
| `outpost-sensor drivers` | The registered drivers, their API and kinds, and whether each one's SDK imports. |
| `outpost-sensor list [--fake] [--device NAME]` | The devices plugged in: identity, link, calibration hash. `--fake` lists the fake driver's device instead of the hardware's; `--device` only this driver. Exit 1 when none is found. |
| `outpost-sensor check --device NAME [--serial S] [--streams depth,color] [--frames 5] [--timeout 10]` | Open the real device with no reader running and run the driver conformance kit: every value read is printed, each check is PASS or FAIL with the value it saw. `--frames` is how many frames to read from each stream (default 5), `--timeout` the seconds to wait for them (default 10). Exit 0 when all pass, 1 on any FAIL, 2 when the driver or device is not there. |
| `outpost-sensor serve --device NAME --name NAME --ws-port P --control-port P --recordings-port P [--installation FILE] [--allow-host HOST ...] [--serial S] [--start depth,color] [--recordings DIR] [--state DIR] [--min-free-gb 2] [--address-file PATH]` | Own a device: the browser face (the Foxglove WebSocket, `--ws-port`) the control seam (`--control-port`) and the reader's own recordings server (`--recordings-port`, GET only, byte ranges, printed as `recordings: http://127.0.0.1:P/`; `0` is a free port for each). `--name` gives the channels `/<name>/...`: lower case letters, digits and hyphens, and not `belief`, `truth`, `depth`, `map`, `tf` or `miniview`. `--start` starts those streams at once. `--installation` is the installation file whose data folder a recording that comes with a run header (the Workshop's Record and Snapshot) is written under, as a run in `<data>/runs`; without it the machine's own installation file is used. `--recordings` is the folder plain-file recordings (a `record.start` with no run header, the host service's readers) are written to, on any disk; it must exist and is never created. Unset, recordings go to `<state>/recordings`, and `--state` is the reader's state folder (default `~/.local/state/outpost`, or `~/Library/Application Support/outpost` on macOS). A recording is refused, or stops cleanly, when the recordings disk has less than `--min-free-gb` free. `--address-file` is for a host service that starts the reader with port `0`: once the three servers listen, the device is open and the `--start` streams run, the reader writes PATH atomically as JSON (`contract`, `name`, `pid`, `ws`, `control`, `recordings`, `device`), and removes it on a clean stop (SIGTERM or SIGINT); its folder must exist (exit 2 if not). A device that will not open exits 1 with one line on stderr. With `$OUTPOST_SENSOR_TOKEN` set and `--allow-host` naming the public hosts (the reader's and the page's), the browser face and the recordings server answer a request that is not local, a TLS terminator's, only with an allowed Host and Origin and the token as the query parameter `token`; the control seam stays on loopback (ADR-0042's amendment of 2026-12-23; [the recipe](../recipes/reader-behind-caddy.md)). Built against stand-ins: no TLS, no Caddy. |
| `outpost-sensor view --port P --ws ws://127.0.0.1:PORT [--control 127.0.0.1:PORT] [--recordings http://127.0.0.1:PORT/]` | The standalone viewer page on loopback; prints its URL. `--control` shows the device and lets the page set a stats region; `--recordings` is the reader's recordings address, which the page opens itself to replay a recording (`?recording=NAME`): `view` forwards no recording; without `--control` the page is view only. It records nothing. It runs from a checkout. |
| `outpost-workshop serve --port P [--units PATH] [--state DIR] [--sensors DIR] [--catalog DIR] [--installation PATH] [--host 127.0.0.1]` | The Workshop's pages and API on loopback. `--units` is the units file (default the installation's `units`, else `<data>/state/workshop/units.json`, made empty at start when missing; a named file that is missing is refused), `--state` the folder presets are kept in (`presets/<sha256>.json`; default `<data>/state/workshop`), `--sensors` the shared catalog's sensor pages folder (default the repository's `sensors/`), `--catalog` the private catalog's folder for this run (over the installation's `catalog`; unset, the default folder in your documents, made when the Workshop starts; a folder that is set and missing is reported, never made). The installation's `catalogs` is a list of other catalogs' folders, read-only. `--installation` is the lab's installation file (default `$OUTPOST_INSTALLATION`, else `~/.config/outpost/installation.json`; no file there means no readers; a named file that is missing is an error; a file of the Workshop's from before integration, with no `"installation": 1`, is refused). Its `observatory` (a URL) is where the unit page reads a unit's runs from (`GET /api/v1/units/{label}/runs`); Record and Snapshot make runs the reader writes under the data folder. Its `readers` (`{NAME: {"control": P, "ws": P, "recordings": P}}`) name the control seam, and the browser face and the recordings server the page opens itself; all loopback. There is no top-level `recordings` key any more: a file that still has one is refused, with the line to delete (a reader's own `recordings` port stays). `--reader` is removed. Accepting a unit in Discover rewrites the units file, so give it a copy. Built 2026-12-21; the real readers have not been run against the new file. |
| `outpost-workshop mcp --url URL` | The Workshop's read-only MCP server over stdio (inventory, units, sensors, lessons; no write tools), a client of a running `serve`. The address is `--url` or `OUTPOST_WORKSHOP_URL`; there is no default. Built 2026-12-23; no agent has used it against a real Workshop. Needs a running Workshop and the `mcp` package. |

```bash
cd libs/sensor
uv run outpost-sensor serve --device fake --name cam --ws-port 8765 --control-port 8766 --recordings-port 8767 --start depth,color
uv run outpost-sensor view --port 8080 --ws ws://127.0.0.1:8765 --control 127.0.0.1:8766 --recordings http://127.0.0.1:8767/
```

The first shows the fake device's streams; the second serves the page at `http://127.0.0.1:8080/`.
The reader's contract is `libs/sensor/CONTRACT.md` and the Workshop's `apps/workshop/CONTRACT.md`.
The targets that test them are in section 7.

## Robot and environment statuses

Every `robots/<robot>/registration.json` has a `status` (`active` or `retired`) and, for each
environment the robot supports (a simulator's name, and `real`), an entry in `environments`:
`{"status": "draft"}`, or `{"status": "verified", "verified": {at, by, commit, profile_sha256,
check}}`. The registry refuses a registration without them. Mission Control shows each
environment's status; a draft is a warning, never a lock (RFC-0046, CAT-5).

```bash
# a simulator environment is verified by the core path passing all five stages and the robot's suite
make test-core-path ROBOT=nxt-shooterbot ENV=mujoco VERIFY=1
# what the registry reads now: <robot> <environment> draft|verified|stale
libs/runfile/.venv/bin/python -m runfile.registry states robots/*/registration.json
```

`VERIFY=1` leaves `robots/<robot>/verified-<env>.json` beside the registration: the five stage
names with PASS, the commit, the merged profile's checksum, the date and the Observatory run
keys, and nothing of the machine (the full log stays in the data folder). It also sets that
environment's `verified` block. Nothing is committed: review the two files and commit them.
`VERIFY_OUT=/some/folder` (an absolute path) puts them in `<folder>/<robot>/` instead (the summary
and a copy of the registration), leaving the checkout untouched; the nightly uses it. A
failed stage writes nothing. It refuses `ENV=real` (the operator verifies `real`, after a goal
driven on the real robot), `ARGS` and `SUITE` (a subset verifies nothing), and a checkout with
uncommitted changes besides the verify files (the commit would not be what ran).

A verified environment reads **stale**, "verified, profile changed since", when its merged profile's
values no longer have the recorded checksum (a note, a provenance or the format's version do not
count). The nightly (`scripts/nightly/nightly-sim.sh`) re-runs `VERIFY=1` for each simulated robot;
see [the nightly](nightly-duck.md).

### Benches

A bench file is run in a simulator and written as a run (RFC-0042's amendment of 2026-12-22). The
simulator lock is the operator's to take for a run of your own; `make test-bench-rig` takes it.

| Command | What it does |
| --- | --- |
| `outpost-host lock -- outpost-runner bench run sensors/benches/range/ev3-us-distance.json` | brings `bench-rig` up in MuJoCo through the host service, places it at each distance, reads the ultrasonic through its gate, scores the session and writes it as a run `bench-rig/bench-range-wall/<run>` under the data folder, then takes the robot down |
| `... bench run FILE --host-service URL --data DIR --run NAME` | the service to ask (default: the installation's entry, else `http://127.0.0.1:8050`), the data folder (default `$OBSERVATORY_DATA`), and the run's name (default the bench's id and the UTC start) |
| `make test-bench-rig` | the same on a private host service, with checks (about 14 s): not in `ci`, under the simulator lock. `make test-core-path ROBOT=bench-rig` is refused: the rig has no navigator |

The command prints each step's truth and mean error, a note on the simulated sensor's 1 cm
rounding against the rule, and the score (lower is better). The sim truth has error 0: a session
tests the simulated sensor against its page, not a real sensor.

## What this page does not cover

The NXT and the LEGO robots; the real duck and any hardware (the cameras in section 8 included:
their flags are read from the programs' argument parsers, not from a run on a camera);
Mission Control's and the Observatory's
own use; `outpost-gate`, `outpost-runner referee`, `outpost-runner face` (the simulated camera's
face, started by the host service for a robot with a reader), `outpost-runner image-face` (the
simulated depth camera's `camera.image`, started by the host service for a robot with a kit,
`robots/ev3-base-oak`), the `outpost-runner measure` tools
and the duck's
own tools (`observatory record|rerun|replay|picture|world --robot duck`); the
`evh` import and comparison flow (it needs the private evaluation repository); and
the fault-injection test flags of `outpost-runner explore`. The simulator-dependent output blocks
here were
not produced by this page's author running them.

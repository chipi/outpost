# The navigator contract

**Version 1.18.** What a navigator answers to its runner and to Mission Control: the duck's payload
(`duck.payload`, the courses' navigator) and its navigator API (`duck.nav.server`, Mission
Control's, behind `outpost-runner referee`) both keep it, and another robot's navigator can. The
names are in
code once, in `runfile.navcontract`; the contract test (`robots/duck/tests/test_contract.py`) runs
the same checks against both.

Newline-framed JSON-RPC 2.0, one request per line, on a unix socket (or TCP for the navigator
API: open on loopback; bound beyond it, `outpost-runner referee` needs `OUTPOST_HOST_TOKEN` to start
and
refuses a request without `params.token` as `unauthorized`, ADR-0040 decision 11; the runner and
the navigator behind it never see the token). The navigator never reads the simulator's truth or
this machine's installation file: it is given the robot's sockets (the camera's only when its
runner has a truth), a folder for its own run, its profile version (`--profile`, always) and its
profile variant (`--variant`).

**A navigator ends with its starter.** The referee and the runner start the navigator in a session
of its own and put their pid in its environment as `OUTPOST_EXIT_WITH_PARENT`; the navigator's
server (`navcore.server.serve`, `navcore.payload.serve`: `runfile.parentwatch`) looks once a second
whether that pid is still its parent, and when it is not asks the process to end (SIGTERM) and
ends it after 5 s if it is still there. So a referee the host service SIGKILLed after its
SIGTERM grace, mid-`close()`, leaves no navigator. A navigator run by hand is not told and is not
watched; a third-party navigator that keeps the contract should call the same hook.

## Methods

Every navigator answers the goal methods:

| Method | Answer |
| --- | --- |
| `hello {client?}` | `{name, version, contract, kinds, camera, senses}`: `contract` is this file's version; `kinds` the goal kinds it takes; `camera` whether it was given one; `senses {drops}` (1.11) what its robot's plugin set senses |
| `goal.start {kind, params, budget, conditions, start_pose?, map?, ...}` | `{run_key, ...}` at once, or `{error: {code, message}}` when it will not start one |
| `goal.status` | `{state, reason, result, broken, ...}` |
| `goal.cancel {reason?}` | `{ok}`: the navigator stops the robot, the goal ends `cancelled` |
| `goal.break {name, detail}` | `{ok}`: a guardrail its runner checks by the truth broke; the goal ends `stopped_by_guardrail` |

Then each kind of navigator answers its own, and nothing else (an unknown method is a JSON-RPC
error):

- **The payload** (one process per course run, its navigator kept from one goal to the next):
  `localise` -> `{pose}` (its pose in its own map: a fix, else a survey), `stop` -> `{ok}` (its run
  is closed, the process ends). `goal.status` adds `pose`.
  The NXT's and the EV3's payload is `navcore.generic_payload` (their registrations' `payload`):
  point goals only, on a prior map the course hands it as options (`--map-file`, `--map-sha256`,
  `--map-source`, `--start-pose x,y,yaw`: the seed's scene converted for the robot, and the pose
  it stands at on it), the lease taken under a client name (`--client`). It refuses the duck's
  options it has no use for (`--camera`, `--nav-fix`, `--recover-refusals`, a learned controller).
- **The navigator API** (one navigator per goal run): `goal.anomaly {kind, summary, values?}` (1.6,
  below), `map` (mapd's grid; in true metres with `units: "site"`, 1.8), `site_pose` (1.8), and
  while a goal runs `state`, `objects`, `inventory` (RFC-0016). `goal.start` takes `seed`,
  `goal_run` and `scene`,
  and answers `profile {checksum, version, source}`; `goal.status` adds `progress`, `decisions`,
  `anomalies` (1.1) and
  `objects` (`apps/mission-control/CONTRACT.md`). Its runner adds `runner.status` and, on a host
  with a truth (additive, no contract version: the runner's own, not a navigator's), `scene.map`
  -> the scene as the occupancy grid a `map_mode: scene` goal would be handed (`kind`,
  `resolution_m`, `origin`, `width`, `height`, `data`, `frame: "site"`, `scene`, `scene_sha256`,
  `band_m`), from the same file; `scene_map_needs_truth` on a host with none. It answers
  `calibration.list`, `calibration.start`, `calibration.status` and `calibration.cancel` (1.3,
  below); the payload does not.

## The runner's placement: `runner.place` and `runner.status`

The referee's own two methods (ADR-0040 decision 3, amendment 2 change 3). They are additive and
carry no contract version: they are the runner's, not a navigator's, and the navigator never sees
them.

| Method | Answer |
| --- | --- |
| `runner.place {start_pose?, scene?}` | at once, the `placement` (below); or `{error: {code, message}}`: `bad_place` (neither a `start_pose` nor a `scene`, or one that is not what it says), `bad_scene` (the scene cannot be read), `placing` (one is in progress), `goal_running` (a goal runs: cancel it first) |
| `runner.status` | `{navigator_pid, truth_connections {checks, max}, goals, last_goal, placement}`: `placement` is null until the first `runner.place`; `last_goal.state` is `running` while the goal's watch has not seen it end (what the host service reads to refuse a `place` or a `down`); a `goal.status` that reads the goal ended finishes the watch before it answers, so a reader that has seen the end never finds `running` here |
| `runner.truth` | `{pose: [x, y, yaw]}`: the simulator's truth now, read by the referee, which alone holds the truth port's token (ADR-0022: the host service gives it to no caller, not even through `/environments`); `{error: {code: "no_truth"}}` on a host with no truth, `placing` while the simulator is restarted, `truth_unreadable` when the read fails. The navigator is not behind it; the count of its connections to the truth is not touched |
| `runner.picture {sha256}` | `{sha256, png}`: the small picture of a thing that a sighting's `evidence.picture` names, base64, or `png: null` when it is not held any more. The referee asks the camera process for it, which holds the last 200; no picture is taken and no model asked. The navigator gets the checksum and never the picture (ADR-0022) |
| `runner.look {names?}` | what the camera sees by name, for a person who watches the live picture: `{status, model, boxes: [{label, confidence, distance_m, at?, x0, y0, x1, y1}], captured_at_ns, width, height}`, the pixels those of the picture taken at `captured_at_ns`, `at` the thing's [x ahead, y left] of the robot in metres where the depth picture has one. `status` is `answer`, `starting` (asked, nothing yet), `unavailable` with a `reason`, or `off` when nothing answers a person who watches (no camera process, or a stepped run). Beside them, whatever the status but `off`, `standing: {captured_at_ns, width, height, boxes: [{x0, y0, x1, y1, distance_m, at, wide_m, high_m}]}`: what is small and stands on the floor, from the distance picture alone, unnamed and new at every call, no model asked; absent without a distance picture. It is asked for `names` and the profile's lookalikes; the profile's own coloured things only when `names` has them. The model is the one the robot's goals ask (`sensors.<id>.model` of the profile), and so is the question. While a goal asks, the answer is the goal's own latest one and nothing more is asked (`unavailable`, `goal_asking`, until it has one). With no goal the call answers at once with the latest and has the camera process ask again: only when the view is another than the one answered for, at most once every 5 s, one ask at a time, and while the day's money lasts (the installation's `gateway.look_usd_per_day`; after it `unavailable`, `day_spent`, with `limit_usd`). With no call there is no ask. The referee answers it itself: nothing of it reaches the navigator, a goal, a recording or a score. |

`start_pose` is `{x, y, yaw}` in the site frame, which for a simulated robot is the scene's. A
goal with no `start_pose` never calls it: that goal continues where the robot stands.

`placement` is `{state, pose, truth_pose, reason, code}`; `pose` is the start asked, `reason` and
`code` are null unless the state is `failed`. While `placing` it also carries `progress`, the host
service's (`phase`, `step`, `try`, `of`): the one thing in it that moves, which Mission Control
reads to tell a long placement from a stalled one:

| `state` | Meaning |
| --- | --- |
| `placing` | the navigator is stopped while the host service restarts the simulator at the pose; every navigator-API method answers `{error: {code: "placing"}}` meanwhile, never "the navigator API died". `runner.status` and `runner.place` are the runner's own and answer |
| `placed` | the simulator stands at the pose and the navigator is started again, its `hello` checked. `truth_pose` is `[x, y, yaw]`: the simulator's truth read once, by the referee, before any goal. The navigator learns no more than the operator's word, as on a real robot |
| `failed` | `code` is the host service's (`cannot_place`: the simulator takes no start but its dock's, the duck's; `goal_running`, `busy`, `not_up`, `unreachable`, `place_failed`) or the runner's (`no_host_service`: the referee was not started with `--host-service`). `reason` is `<code>: <why>`. A refusal stops nothing; a placement that failed after the navigator was stopped starts it again (the `reason` says so, or why it could not) |
| `by_hand` | a host with no truth (a real robot): nothing is restarted or read, `start_pose` keeps RFC-0036's meaning, the operator placed the robot there. `truth_pose` is null |

A placed goal is a clean run: a fresh simulator process at the start. Placing asks the host
service (`--host-service URL`, which `outpost-host serve` gives the referee it starts) for `POST
/place {robot, start, scene?}` and polls its `/status` until the robot is `up` again; the host
service answers the duck's `/place` of a start other than its dock's with `422 cannot_place`, which
becomes the `failed` placement. The wait follows the service's `progress` (its `/status` row:
phase, try n of m, a `step` that moves with each report): the referee gives up (`place_timeout`)
only when no new step has come for `PLACE_STALL_S` (one restart's bound and a minute), not after one
bound for the whole.
A `scene`, a path or the scene's JSON, is passed to the host service as it is, and once placed the
runner's own scene (the truth guard's drops, the evaluator's record, the label of the runs) is that
one. A scene sent by content is named by a checksum of its canonical JSON
(`runfile.scenefile.content_id`, `scene-` and 16 hex digits of its sha256), not by the id the sender
gave it: the same content is the same scene, and the run's `evaluator_scene` and its key carry that
id. A referee started by the host service with a scene by content reads it from `--scene-root`.
`truth_connections` counts only the navigator's process (its new pid after a placement); the
referee's one read of the truth is not counted.

**A real robot's referee (DUCK-BRINGUP.md N2).** The host service starts the referee for a `real`
entry too, when the installation names the sockets the navigator is given
(`libs/simhost/README.md`, "`real` entries"). Its host is of the kind `real`: the gate, `robot`,
`depth` and, when the profile names a map source, `map` sockets and nothing else; no truth port,
no camera, no simulator checkout. The referee runs the navigator on them with the profile's `real`
variant (an installation that names another variant for the robot refuses the start), places
nothing (`by_hand`), samples no truth and runs no truth guardrail (`not_enforced` lists them),
answers `runner.truth` `no_truth`, and counts the navigator's connections to its own port only:
`truth_connections` is `{checks, max: 0}`. The run's record says what it is:
`evaluator_truth.available` false, no simulator, and a build `sim@real`. A goal's end on `real` is
the navigator's own (`reached`, `failed`, `timeout`...), with no truth to judge it by (ADR-0022: a
real robot has no truth-based verdict).
The referee reads its simulator host from the host service too, not from a host file: started with
`--host-service URL` and no `--host`, it asks `GET /environments` for its robot's row and parses the
row's `host_json` (`outpost_runner.navapi.referee_host`), and asks again after a placement, which may
take other ports (the duck's). `--host FILE` stays for a referee started by hand.

The batch courses (`outpost-runner challenge`, `outpost-runner eval`, `outpost-runner go`,
`outpost-runner explore`) are clients of the same
service (`outpost_runner.hostsession`): `up {robot, environment, scene, referee: false}` (a course is
its own referee, so the service starts no navigator), `place {robot, scene}` per seed, the host
from `/environments`, `down`. They have `--host-service` and `--environment` and no host file.

A side that reads `hello` refuses a navigator whose `contract` has another major version than its
own, saying both (`runfile.navcontract.check_hello`); a minor version adds and never changes.

**The schema.** The params and the result of every method, payload and navigator API, are JSON
Schema 2020-12 in `libs/runfile/src/runfile/schemas/navigator-api-1.18.json`: one document, a `$defs`
entry `<method>.params` and `<method>.result` for each. It is written by `runfile.navschema` from the
names in `runfile.navcontract`; after a change to either, `make navigator-schema` rewrites it (a new
contract version renames it). `make test-libs` fails while the file differs from what the module
writes, and the contract test validates both duck navigators' requests and replies against it. A
result's object is open (a minor version adds fields); a field this file does not name is typed only
where both navigators agree, and never required.

## Datasets and evaluations (RFC-0045, Amendments 1 and 2)

The runner's test runs: a **dataset** is a file of challenge and goal items, an **evaluation** is
one arm played over one dataset, and `evaluation compare` sets two evaluations side by side. None of
it is a navigator method; it is the runner's own, over the course in `challenge.py`.

**The dataset file** (`datasets/<name>.json`, read by `outpost_runner.dataset.load`):

```json
{"dataset": "profile-check", "rev": 1, "about": "...", "items": [
  {"id": "nxt-ch4", "robot": "nxt-shooterbot", "env": "mujoco", "challenge": 4,
   "seeds": [1, 2, 3, 4, 5, 6], "band": 1, "thin": [4, 5]}]}
```

`band` is required: the difference in the passed count between two evaluations of the item that still
counts as the same outcome, stated beforehand. `thin` names seeds that pass by a small margin. A
file with an unknown key, robot, environment (`real` included) or challenge is refused, all
problems at once, each naming its item. Refused on the LEGO robots: challenges 22 and 23 (a live
map), 29 to 31 (no minimum passage width in the profile) and 21, 24, 25 and 28 (they fail for
stated reasons, OPEN-ITEMS W7).

**Several runs per scene** (RFC-0059 sections 4.2 and 7), two optional keys of a challenge item:

- `runs_per_seed` (1 to 20): each seed is played that many times. A repeat varies nothing but the
  simulator itself. A run whose simulator was too slow to judge (`no_verdict` `rtf_low`) is played
  again, at most twice. A run that passed, failed, lagged or left no result never is: a lag can be
  the arm's own doing.
- `depth_impairment` (`true`, the duck only): the simulated depth sensor's noise is on, and each
  scene's noise has the scene's own seed, the same in every repeat and in both evaluations.

**`sensor_noise`** (since 2026-12-28) is what a run was really given, in the official run's record
and in the evaluation's `runs[]`: `{applied, seed, source}`. `source` is `option` (the command's
`--depth-impairment`), `profile` (the profile version's own setting) or null when `applied` is
false. The run's copy of the profile is what the profile says, so it can say off for a run that had
the noise on. The field is null when the profile could not be read: not known, never off. An older
run has no field and is read from the end of its `build` (`tof@<preset or off>-s<seed>`); there an
"off" can also mean that the profile could not be read, because the build never said so. Two
evaluations whose paired runs differ in it are not alike: no band applies, and the decision rule
gives no verdict. The rule gives none either when a judged run says neither.

An item with neither key is played by the same commands and gives the same record as before they
existed. The duck's avoidance sets are `datasets/duck-avoidance-select`, `-choose` and `-hold`; the
one that decides is not made yet (RFC-0059 section 4.1).

**A goal item** (Amendment 2) is one goal from a placed start, `repeats` times, for a robot in
MuJoCo; its seeds are 1 to `repeats` and it has no `challenge` or `seeds`:

```json
{"id": "nxt-gap", "robot": "nxt-shooterbot", "env": "mujoco", "start": [-0.4, 2.3, 1.5708],
 "goal": {"x": 1.0, "y": 2.0, "within_s": 150}, "map": "prior", "repeats": 6, "band": 1}
```

`map` is required: `prior` (the scene made a floor plan for this robot's cell and height, handed
as `{path, sha256, source: "floor_plan", anchor}`, the shape of a stored map of a site) or
`scene` (the runner's `map_mode: scene`). A goal item for the duck is refused `cannot_place`, one
with `start`, `goal`, `map` or `repeats` and also a `challenge` or `seeds` is refused, as is any
other `map`, a `start` that is not `[x, y, yaw]` and a `goal` that is not `{x, y, within_s}`.

**`outpost-runner evaluation run`** starts a host service of its own from the arm's checkout, on a
 free loopback port, over an installation written for the evaluation (`outpost_runner.privatehost`;
 the operator's service on 127.0.0.1:8050 is never used), and plays each item as `outpost-runner
 challenge N --runs R --seed S --tag evaluation:<evaluation id>/<item>` in a child process with
 `OUTPOST_INSTALLATION` set to that installation. The course and the evaluator are this checkout's;
 the arm is the host service, the registrations (navigator, profile, models) and the simulators.
 Leaving the evaluation takes every robot down through the service, then stops it by the pid
 captured at its start. It refuses (2) without the simulator lock held, and `--load-max` and
 `--load-wait-s`, which are gone (below). It never refuses for load.

**The load is recorded, not limited** (`outpost_runner.evaluation_load`; the operator's decision of
2026-12-20, which replaced RFC-0045 Amendment 1 item 4's limit). An evaluation starts at any load,
waits for none and sets no seed aside for it: the lag guard below decides whether a run has a
verdict. The load stays in the record: `load.start`, each item's `load_start`, `load_end` and
`load_peak`, and each run's `load_peak` (read from `/proc/loadavg` every second while the seed runs;
a course item's seeds that share a bring-up share a peak). `--load-max` and `--load-wait-s` are refused
(exit 2) with a message naming the decision. The summary lists each failed or no-verdict run with its
`lag_s` against `lag_limit_s` and its load peak: a failure whose lag is high but under the limit is
the signal that the limit is too loose. Records before the decision still have `load.limit`,
`no_verdict` `load` and `verdict_under_load`; `evaluation compare` reads both.

**The lag guard** (`outpost_runner.challenge.lagged`; OPEN-ITEMS, the simulated duck under load). The
real-time factor does not show that the navigator kept up: under load the simulator keeps its time
while the navigator's input stops (`duck-ch1` at a load peak of 15.1: 4 of 10 passed, all six
failures `stopped_by_guardrail` at an `rtf` of 1.0). So a navigator writes, on every tick row,
`state_age_s`: the longest the state stream was silent since the previous tick row, the silence
still going on included, on its own clock (`navcore`, `Navigator._record`; recorded only, nothing
reads it back while driving). The challenge reads the largest from the navigator's `ticks.jsonl` when
the course ends (`lag_of`; the runner's copy of the run is behind it), and `result.json` has `lag
{state_age_max_s, at_t, ticks, limit_s}` (`at_t` is the `t` of that tick, `ticks` the ticks that
said an age; `lag` is null for a navigator that writes none). A run whose `state_age_max_s` is over
`limit_s` has `pass` null and `no_verdict` `lag: the state was <s> s old at a decision, past
<limit> s`, the failures it had kept beside, as a run under the real-time factor has `rtf_low`;
an evaluation reads it so (`verdict` `no_verdict`, `runs[].lag_s`). `limit_s` is the robot's own `anomalies.state_stale_s`
(the duck's 3 s), the age at which its navigator treats the stream as dead and stops the goal: it is
a number of the robot's own rates, so it is the profile's, not the evaluation's; a profile with no
`anomalies` block has no limit and its runs keep their verdicts. There is no load limit. Not
covered: a goal given to the referee (`navapi`) has no lag verdict, and a lag under the limit is
recorded and not judged.

**The tag.** `challenge --tag T` gives each run's record `goal_run {id, name: "T/<seed>"}`, the
field a goal of Mission Control has. An evaluation's runs are `evaluation:<evaluation id>/<item>/<seed>`.

**`evaluation.json`** (`<data>/evaluations/<evaluation id>/evaluation.json`, rewritten after each
 item; `evaluation` is 1; the data folder is `--data`, else `$OBSERVATORY_DATA`, else the
 installation's `data`, and refused when none: the record lies beside the runs it names, and no key
 or flag says otherwise). Before 2026-12-18 the record was `pass.json` (`pass` is 1, tags
 `pass:<id>/...`) in a folder the operator named; `evaluation compare` still reads one:

| Key | Holds |
| --- | --- |
| `id`, `label`, `state` | the evaluation id (`YYYYMMDD-HHMMSS[-label]`), `running`, `complete` or `interrupted` |
| `dataset` | `name`, `rev`, `sha256` of the file, `path` |
| `selection` | `only` (item ids) and `seeds` (first N), when the evaluation was cut |
| `load` | the 1-minute load at `start` (older records also `limit` and `wait_s`); each item has `load_start`, `load_end` and `load_peak` (the highest of its seeds' peaks and its start and end) |
| `arm` | `commit`, `branch`, `dirty` (untracked files count) and `changed`; `runner`, this checkout's; `profiles` by robot (`checksum`, `version`, `path`, and `models` {layer: sha256} when the profile names a learned model); `check`, `outpost-host check` when a duck item runs; `host_service`, the private URL |
| `items[]` | `id`, `robot`, `env`, `challenge`, `seeds`, `band`, `thin`, `tag`, `counts`, and `runs[]`; `runs_per_seed` and `depth_impairment` when the dataset says them |
| `runs[]` | `seed`, `tag`, `run` (the Observatory key), `verdict` (`pass`, `fail`, `no_verdict`, `missing`), `final_error_m`, `failed`, `no_verdict` (the reason; `lag: ...` for the lag guard, `load` in older records), `lag_s`, `lag_limit_s`, `build`, `sensor_noise`, `load_peak`, `load_wait_s` (when it waited), `verdict_under_load` (only when set aside for a peak), `reason` (a seed never run for load); with `runs_per_seed` also `repeat` (from 1; the tag is then `.../<item>/r<repeat>/<seed>`) and `redone` (the runs this one replaced, each a row of its own) |

**`outpost-runner evaluation compare A B`** (each an evaluation id, found under
 `<data>/evaluations/`, or a folder or file as a path) prints Markdown: per robot a table with each
 item's counts, median and largest final error, band and whether the difference in the passed counts
 is within it, and each item's load peak in A and B; then the seeds set aside for load (named, with
 their peak and tag), the seeds whose verdict differs, with the tags, and the thin seeds in both
 evaluations. A seed set aside for load in either evaluation cannot be compared: the band is checked
 over the seeds both evaluations have a verdict for, and the row says which were left out (an item
 with none left is "cannot be compared", outside). Exit 0 when every item is within its band, 1 when
 one is outside it (or the seeds or the runs per seed or the noise differ), 2 when refused (not an evaluation,
 or two datasets). The pairing and the band are `runfile.evaluation_pairs`, which the Observatory's
 comparison page reads too (RFC-0051): with `--observatory URL` a last line `PAGE: <URL>/compare/<A
 id>/<B id>` names that page; the Markdown and the exit status are the same either way.

**A goal item is played through the referee**, not a child course
 (`outpost_runner.evaluation_goal`). The robot is brought up on the private service with its
 referee, as Mission Control brings it up; for each repeat the evaluation calls `hello`,
 `runner.place {start_pose}`, `runner.status` until the placement is `placed`, `goal.start`,
 `goal.status` until an end, `runner.status` (the run's `no_verdict`) and `runner.truth` (the
 simulator's pose, which only the referee reads); then the robot is taken down. The `goal.start`
 body is `runfile.goalspec.start_spec`, the builder Mission Control's goal runs call, with `goal_run
 {id, name: "evaluation:<evaluation id>/<item>/<n>"}`, no site seed and no guardrails (an evaluation
 has no robot file or site). A row of `runs[]` has `seed` (the repeat), `tag`, `run` (the referee's
 run key), `state` (the end), `reason`, `final_error_m` (the truth's distance to the goal),
 `reached_m` (the profile's `evaluator.reached_m`), and a `verdict`:

| Verdict | When |
| --- | --- |
| `pass` | the end is `reached` or `done` and the truth is within `reached_m` of the goal |
| `fail` | any other end, a belief of reached with the truth farther away, or a goal over its time limit plus 120 s (cancelled, state `unfinished`) |
| `refused` | the placement failed (`cannot_place`...), or the referee or the navigator refused the goal (`free_box_blind_hazard`, `no path on the map`...); `reason` says which |
| `no_verdict` | the referee found the run's clock too slow to judge (`rtf_low`), or its truth sampler stopped on the way (`truth_lost`) |
| `missing` | the robot did not come up, or the repeat did not run |

A goal item's record in `items[]` adds `kind: "goal"`, `start`, `goal` and `map`, and its `counts`
adds `refused`. `evaluation compare` shows the refused counts of both evaluations and, under the
robot's table, what the goal is; a repeat that was refused in one evaluation and reached in the
other is in the list of seeds that differ, with both tags.

Repeats are paired by their number, never by place, and the counts are over all of them. The top
lines name the learned model on each side by its sha256, or say the record names none. A record that
lacks a repeat, or has one twice, is refused.

A private evaluation's installation names the machine's `models` folder when that is kept outside
the data folder, so a profile's model is found there.

Not built yet: MCP in the runner itself (the Observatory's MCP tools
`list_evaluations` and `compare_evaluations` read the same pairing, RFC-0051), `--json`,
`--resume`, a tag column in the Observatory.

## `outpost-runner model import`: the one guarded way into `models/` (RFC-0057 section 5)

Both forms are key-gated by the installation's `import_key_file`; `--key-file F` names the file
holding the key presented (default: that same file), and an installation with none is refused,
non-zero, for the single-file form and for `--bundle --confirm` alike. The default is the
installation's own key file, so any process running as the operator's user can import: the key
guards against an accident and against other users of the machine, not against a process running
as the operator (RFC-0057 section 5). `import <SHA256>.onnx`
writes `<sha>.onnx`, `<sha>.onnx.json` and `<sha>.onnx.receipt.json` (`receipt`, `kind:
"single_file"`, `model_sha256`, `imported_at`, `caller`) in the installation's models folder, and
never replaces a record that exists and differs. `--bundle` writes `training/<job id>/` and
`<sha>.onnx.train.json` as well. `model.import_model(model, folder)` is the writer both call; it
checks no key, so a caller outside the CLI must not call it on its own. It writes the model and
its record each to a hidden `.<name>.<pid>.<id>.partial` in the same folder, syncs it, then renames
it, so nothing that lists `models/` for `<sha>.onnx` sees a half file; a failure removes the partial.
`--bundle` stages under `<data>/training` and rewrites the receipt with `models_written: true` once
the model is in place (`libs/learning/CONTRACT.md`).

## A goal

`{kind, params, budget {minutes, usd?}, conditions {done_when {within_s}, guardrails}}`:

- `point`: `params {x, y}`, in the navigator's map (the payload's) or the site's frame (the
  navigator API's); its time limit is `conditions.done_when.within_s`. From 1.9,
  `conditions.clearance_m` is the goal's own lethal ring, in place of the robot profile's
  `footprint.lethal_m` for this goal only: how close a plan may pass an obstacle's centre line. It must
  be above the footprint's radius and at most its `inflate_m`, or the goal ends `refused`. The duck's
  navigator records it as a `clearance` event, with `source` `goal` or `profile`. A navigator older
  than 1.9 ignores it, so a sender checks `hello`'s `contract` first.
- `explore`: `budget.minutes`; `params` are the navigator's own options (the duck's payload:
  `objects`, `find`, `site`, `object_costs`, `relocalise`; its navigator API: `area`).
- The navigator API's other kinds (`go_to_object`, `go_to_area`, `inventory`) are in
  `apps/mission-control/CONTRACT.md`.

One goal at a time: a `goal.start` while one runs answers `{error: {code: "busy"}}`.

## A goal's states

`idle` before the first goal, `running`, then one end, which is kept until the next `goal.start`.
`reason` says why for every end that is not a success.

| End | Meaning |
| --- | --- |
| `reached` | a goal with a place (`point`, `go_to_area`, `go_to_object`) ended there, by the navigator's belief (its runner evaluates it by the truth) |
| `done` | a goal without a place (`explore`, `inventory`) ended as it should: nothing left to explore, or its budget spent |
| `refused` | the navigator would not start or go on, and says why: no path on the map, no room to turn, no pose, no such area |
| `not_found` | what the goal looks for was not found |
| `timeout` | the goal's time limit was spent before it was reached |
| `stalled` | the robot stopped getting closer by its own map (the path it plans from its belief), or walked without moving |
| `stopped_by_guardrail` | a guardrail broke: the navigator's own, or its runner's (`goal.break`); `broken` is `{name, detail}` |
| `cancelled` | `goal.cancel`, or a STOP |
| `interrupted` | the robot was taken from the navigator: a takeover, the lease ended, the robot stopped answering |
| `failed` | anything else: an error, the robot trapped, an object found but not got to |

`reached` and `done` are the successes. A side that reads `goal.status` takes a state the contract
does not have as the navigator's failure, saying which (`runfile.navcontract.check_state`).

A stop asked from outside is named in the navigator's own run as well: its stop event, and the run's
verdict when the stop ends the run, is `stopped_by_guardrail` or `cancelled` (the duck's
`Navigator.stop_goal`).

The runner's official run of a goal ends with the state it saw (`GoalWatch.finish`: `reached`,
`refused`, `failed`, and the rest of the table above), not with the navigator's own `ended`, which
the navigator writes whatever its goal came to. A run closed before the goal had an end state keeps
the navigator's word.

A goal with a place ends when the robot has stopped, not when it is told to stop (operator,
2026-12-03): the navigator holds zero commands until its own odometry is still, at most a cap, and
only then reports the end, so the runner's truth and verdict are of the robot at rest. The duck's
`Navigator.come_to_rest`: still is under 2 mm and 1 degree over 0.2 s, the cap 2 s; its `rest`
event has `held_s`, `still` and `odom_moved_m`. A robot with no odometry ends at once.

## The provenance of a goal run (RFC-0043 section 3.4, integration step e)

When a sensor of the robot's merged profile names a sensor page (`sensors.<id>.sensor`), the referee
adds `provenance` to the official run's record, beside `evaluator_profile` and `build`
(`navapi.provenance_field`, from `runfile.provenance`): the pages from the repository's `sensors/`
and the installation's `catalog` and `catalogs`, the units from the installation's `units` by their
`where {robot, port}`. The run format's contract has the shape. With no page named the record has
no `provenance`. A units file that cannot be read, or code that fails here, is said in the block
(`error`) and the goal starts. The navigator is not given it, nor the installation or the units
file (ADR-0022; the navigator's environment drops `OUTPOST_INSTALLATION`). Not written: the batch
courses' runs (`outpost-runner challenge` and the others), which write their official run through
`remote.py`, not the referee.

## A bench session (`outpost-runner bench run`, RFC-0042's amendment of 2026-12-22)

`outpost-runner bench run FILE [--host-service URL] [--environment E] [--data DIR] [--run NAME]`
runs a bench file (`sensors/benches/<kind>/<id>.json`, read by `outpost_runner.bench`) in a
simulator and writes the session as a run of kind `bench`, key `<robot>/<bench scene id>/<run>`.
It is a course on the core path: the bench's `robot` is brought up through the host service
(`hostsession.Session`, the bench's scene by content, no referee), placed for each step from the
scene's wall and the robot's profile mount, and read through its gate with no lease
(`robot.state.range_m`, `null` for no echo, after one gate tick). The truth is the Sampler's pose
with the wall and the mount. The robot is taken down if the command brought it up. A rule tighter
than the truth's error, a robot not registered here, a step beyond the profile's sensor range or a
robot that moves while it is read is refused, in a sentence, exit 2. The shape of the file, the
score and the run are in the RFC's amendment (B2 to B4); `report.json` beside `run.mcap` holds the
steps, the score and `notes` (the simulated sensor's rounding against the rule). The navigator is
not involved: the rig has none.

## A reader's recording in the official run (VIEWER-PLATFORM-PLAN step 2)

**Built, 2026-12-17: the merge (`TruthCopy.add_part`). Built, 2026-12-25 (RFC-0053 part 1, H1): the
referee's hand-off of a reader's recording to it, and the batch courses' (`challenge`, `eval`,
`explore`, `go`), below, with the host service starting the reader's streams from the profile and
the recording's rate a profile key. Not built: `bench run`'s (a bench has no reader attached
yet). With no recording the official run is what it was, byte for byte (`test_part_merge.py` in
libs/runfile holds the digests, taken before the change). ADR-0022's amendment that this follows
was accepted on 2026-12-17.**

A reader (`libs/sensor`) writes its own MCAP recording, in wall-clock time; the runner stays the
official run's one writer and merges it. This is not a navigator method and the navigator sees
none of it: the recording is a file only `TruthCopy` opens, the payload is given nothing new,
and the runner's count of connections to the truth is not touched.

- **The window.** Each payload source (a goal's run, or one of an evaluation's payloads) has a
  window, from its run record's `started_at_ns` to the wall time of its last record. A reader's
  record is kept only inside a window and is placed at that source's `started_at_ns + t` plus
  its offset in the official run (`next_source` shifts a later source by `last_t + 1.0`), never
  at the record's own ns. Before the first window, between two and after the last, the records
  are cut and counted (`outside`). A calibration, a state, not a series: the latest one logged
  before a window is carried to its start.
- **Between ticks.** A sensor record is written whole, in time order with the runner's own
  records (`add_ahead`); a tick is written whole by `Recorder.add`, so none holds one. It never
  passes `_pair`: no truth, no pose, no tick part. The bytes and the schema the reader wrote are
  kept.
- **Only sensor channels.** A message on a topic outside `runfile.sensors` (a pose, a tick, a
  reserved root such as `/depth/raw`), a recording that is not `kind: record` and a file with no
  `outpost.recording` metadata are refused (`ValueError` from `pump`), never skipped.
- **The lag.** A reader's file is read as it grows, and a chunk reaches the file late. So with a
  recording the payload's records are copied `part_lag_s` (1 s, chosen not measured) behind the
  wall clock; the official run, live, is that late. A reader's record that still comes after the
  copy has passed its time is counted (`late`) and not written. With no recording nothing is
  held.
- **The run record** gains `parts` (`validate._parts`): per recording its program and version,
  host, `sensor`, `recording` (the file's name), device, link, `calibration_sha256`,
  `settings_sha256`, `rate_hz` (the reader's decimation; absent for the full stream) and
  `streams`, read from the recording's `outpost.recording` metadata when the run record is
  written, so a recording must have begun by then. The end record's `truth_copy` gains `parts:
  {merged, outside, late}` only then.
- **Test.** `libs/runner/tests/test_part_fake_reader.py` runs the reader's fake device as a
  program (its own venv, its control seam over a socket) and merges what it records.

### The hand-off: the referee and the batch courses record the reader (RFC-0053 part 1, H1)

**Built, 2026-12-25.** The host service already starts the reader and gives each reader's
`control` address in its `/environments` row (`sensors`); the referee reads it where it reads
`face` and `reader_routes` (`served_by_service`, `hostsession.reader_control`), and the host
service changes nothing.

- **Who records.** The referee (`outpost_runner.partrecord.PartRecording`), as the reader's
  controller over the control seam (`controller.acquire`, `streams.list`, `record.start`,
  `record.stop`: a line of JSON each way, standard library only, nothing of `outpost_sensor`).
  Its connection is the controller. The navigator is given nothing new and its connections to the
  control seam are still counted (`reader_routes`); the referee's own connection is another pid, so
  it is not counted (`test_part_hand_off.py` holds both).
- **When.** At `goal.start`, before the navigator is asked, so the window covers the goal's first
  record. It records **the streams the reader is running** (`streams.list`'s `active`) and starts
  none: the host service starts the reader with `--start` from the profile's `record_streams`
  (RFC-0053 Q1), and the recording's rate is the profile's `record_hz` (Q4; sent as `decimate_hz`;
  none is sent when the profile names none, and the run's `parts.rate_hz` says what the reader
  used). The file goes to
  `TruthCopy.add_part` before the first pump, so the run record names it (`parts`).
- **The end.** `GoalWatch.finish` stops the recording and releases the controller
  (`controller.release`, answered before the connection closes, so a goal that starts at once is not
  refused; 2026-12-30) before the copy's last pump,
  and finishes the copy with `part_until_ns`, the stop's wall time: the copy's last
  window is extended to it (RFC-0053 Q29, `TruthCopy.finish`), so a record written at the stop is
  merged and not cut as `outside`. Only the last window is extended; a gap between two windows is
  cut as before, and so is a record after the stop.
- **The 300 s cap.** The reader ends a recording at 300 s (`recorder.MAX_S`, the computer vision
  session's); a longer goal loses the records after it. `runner.json` says `part.capped_at_s`, and
  a course prints it (RFC-0053 Q3: accepted).
- **No stream running.** No recording, the controller released, no `parts`, and `runner.json`
  says `part: {none: "no stream was running"}`.
- **Refused, never skipped.** A reader whose controller another client holds (`held`), one that
  cannot record, or that does not answer: the goal is refused `{error: {code: "reader_refused"}}`
  and nothing starts (a course is refused `reader_refused`, as the session's own refusals are). A
  recording the merge refuses mid-run (a non-sensor topic, a snapshot, no metadata) cancels the
  goal, is said, and is `part_refused` in `runner.json`; the run is then not compacted.
- **With no reader** (every robot of the repository today) nothing here runs: no connection, no
  new field in `runner.json`, the official run as it was.
- **The batch courses** (`outpost_runner.partrecord.begin(session)`, in `challenge.one`, `eval`,
  `explore` and `go`): **one recording per shared copy.** The course takes the controller before it
  builds its first `Remote`, which gives the file to the copy it builds (`Remote(part=)`, only when
  `copy` is None); a course whose runs share a copy (`eval`) hands the same recording to each
  `Remote`, and the one that finishes the copy (`close(finish=True)`) stops it before the copy's last
  pump. The copy's windows, one per goal, place the records.
- **The trailing slash.** The row's `recordings` address is `http://127.0.0.1:PORT/`;
  `hostsession.reader_routes` skipped it until 2026-12-25, so a navigator's connection to the
  recordings port was not counted (ADR-0022). It is counted now (`test_part_hand_off.py`).
- **Not covered.** `bench run` (`bench.write_run` writes with `mcapio.Recorder`, which has no part
  merge; RFC-0053 1.3a). A program that is not a reader (the perception process, RFC-0053 part 3)
  would answer the same `record.start` and `record.stop` on its control address; not built. Two
  readers on one robot: `reader_control` gives none.
- **Tests.** `libs/runner/tests/test_part_hand_off.py` (the real host service starts libs/sensor's
  fake reader as a stand-in robot driver; a goal run and a course run end with the reader's topics in
  the official run and in its `parts`; a non-sensor topic and a held controller are refused; a robot
  with no reader is as it was) and `libs/runfile/tests/test_part_tail.py` (the window extension).

### The perception process: a second controller, a second count, a check (RFC-0053 3.3, 3.8.6)

**Built, 2026-12-26 (stage (c), steps c6 and c7; run live on 2026-12-26, two goals,
`docs/wip/SLOW-LOOP-C9.md` section 7).** For a robot whose host-service
row has a `perception` key (the host service starts `outpost-perception` for a robot whose sim
profile has a `perception` sensor; `ev3-base-oak` has one), the referee:

- **records it as a second controller** over the control address of that row (`PartRecording(...,
  what="perception process")`, the same seam as the reader's): a goal's `record.start`, with what the
  goal looks for as `names`, begins its
  asks, its end stops them and writes the call in flight as `goal_ended` (Q27); its file is a second
  part of the official run (`parts`, sensor `perception`). `runner.json` has `perception_part`.
  A row that says `failed`, a seam another client holds, or one that is gone refuses the goal
  `reader_refused`, and the first controller is given back;
- **counts**: the navigator's connections to the process's control address with the truth's
  (expected 0), and, as a second count, the process's own connections to the truth's address and to
  the referee's port (`runner.json` `perception_connections`, expected 0). The Unix sockets are not
  counted;
  - **`runner.json` is in two places** with the same text: the referee's state folder, and the
  run's own folder in the data folder beside `run.mcap` (written when the goal is over; not for a
  run that could not be copied). The second is the one the Observatory reads. - **checks after the
  goal** (`outpost_runner.perceptioncheck`, `runner.json` `perception_check`): each detection
  placed in the world with the TRUTH pose at the capture, matched to the nearest scene object of
  its kind; matches with their error and the object's `object_radius_m`, false detections, missed
  objects in the camera's field, the counters, `remote`. A match is within `match_limit_m` (0.25,
  since 2026-12-27) of its object; further off is a false detection with the `nearest` one and
  `nearest_m`. A run without the field had no limit. `false_detections` is the total; `false_why`
  splits it, and each false detection says its `why`: `poor_position` (an unmatched object of its
  kind is on the line of sight, within `match_limit_m` beside it: the name is right, the distance
  is not), `wrong_object` (another object is at that place, or on that line; `is` names it) or
  `unexplained`. No other threshold (Q43), and it changes no verdict. The scene's objects are the
  `objects` list of the scene JSON, the only truth source (agreed with the computer vision
  session, 2026-12-26): each `{id, kind, label, colour (RGBA), pose {x, y, yaw}, size_m [x, y,
  z]}`; the referee reads them and the perception process never does; the world builder adds each
  as a geom `obj/<id>` and nothing reads identity from MJCF names. With none the check says
  `no_objects`.
- **`goal_check`** (`outpost_runner.goalcheck`, only for a `go_to_object` with `via: "perception"`):
  by the truth at the goal's end, the object of the kind asked that the robot stands nearest to
  (`target`: distance to its centre and its side, bearing), the `nearest` object of any kind, how far
  the navigator's own answer was from an object of the kind (`object_error_m`) and what really
  stands nearest to it (`claimed_nearest`), its error about itself (`stand_error_m`), and when an
  object of the kind was first in the camera's field (`in_view_after_s`, occlusion not modelled).
  A goal limited to a room has `area` {id, name, of_kind}: how many of the kind stand in that room
  (null when the site has no outline for it), so a "not found" can be judged.
  Its states: `checked`, `none_of_kind`, `no_objects`, `no_truth`, `error`. No threshold, no verdict
  (RFC-0058 D7). Test: `test_goal_check.py`.

A row that says `off` (the installation has no `gateway` block, or the profile's perception `model`
is not one of its aliases: no process runs) is not a failure: goals that do not need perception run
with no recording, and the run record and `runner.json` carry `perception: {state: "off", reason}`;
a goal that needs it is refused `perception_off` (`hostsession.needs_perception`: a `go_to_object`
with `via: "perception"`).
It passes the navigator no `--perception` and no `--camera`. **Not covered:** the batch courses
(`partrecord.begin`) do not record the perception process; two readers' controllers are not both
held for a course. Test: `libs/runner/tests/test_perception_hand_off.py` (the real
`outpost-perception` on a stand-in image socket and the gateway's fake provider) and
`test_perception_check.py` (known errors).

## The simulated camera's face (VIEWER-PLATFORM-PLAN step 4)

**Built, 2026-12-19; its switch changed 2026-12-22 (integration step d, a default chosen by the
agent, ADR-0042's second amendment of that date). For a robot whose profile, in the `sim` variant,
names a sensor page that has a driver, and for no robot of the repository today (the
registration's temporary `reader` switch is gone): with none nothing here changes.**
Seam 7 (`hello`, `camera.info`,
`camera.detect`, `CAMERA_CONTRACT` 1) is served by `outpost_runner.camera.CameraServer`. For a robot
with no such sensor it is a thread of the referee's process (or of a batch course), as it always
was. For a
robot whose profile names one and whose host has a camera socket and a truth (the duck's),
the host service starts it as `outpost-runner face --robot R --host-service URL` (a program of the
service's, before the referee) on the same socket, with the same class and the same profile numbers;
the row's `face: {socket}` tells the referee (`--camera` is then the face's socket and the referee
serves and stops nothing) and `outpost-runner explore` (which then starts no thread). The navigator
is handed `--camera <socket>` either way and sees seam 7 only; it is handed no address of the
service or the reader. The truth is read by the face as by the thread (the host's truth reader,
connected again after a restart of the simulator); the face holds no truth token (the duck's body
server takes none, and the LEGO kinds have no camera socket, so no face).
**The image face (built 2026-12-25, RFC-0039's revision of that date, R5; RFC-0053 4.3).** For a
simulated robot whose profile declares a depth camera with `source: "image"`
(`robots/ev3-base-oak`, and no other robot today), the host service starts a second program beside
the face, `outpost-runner image-face --robot R --host-service URL` (`outpost_runner.image_face`;
its own pid file and log, `image-face.pid` and `image-face.log`, so the face's stop and adopt
never touch it), which serves `hello` (`methods: ["camera.image"]`) and `camera.image` on the
host's `image` socket. The row has it under `image: {socket}`, never `face`: a referee hands the
`face` socket to its navigator as `--camera`, and the LEGO host has no `camera` socket, so a
navigator is handed no camera and sees nothing of it. The answer is `{status: "answer", frame,
depth, intrinsics}` or `{status: "unavailable", reason}` with `no_camera` (the profile declares no
depth camera) or `render_failed`. `frame` is a PNG (`encoding: "png"`, the base64 of the file), id
`<sensor>-NNNNNN`, `captured_at_ns` the gate's own stamp, `origin: "sim"`; the id's `<sensor>` is
the profile's sensor page (`oak`); `depth` is `uint16-mm` (0 for no return, for a surface nearer
than the profile's `range_min_m`, which the renderer does not apply, and for one farther than its
`range_m`) with `impairment: {applied: false, preset: null}` (the depth is clean; Q23 is the
operator's to amend); `intrinsics` is `runfile.depthcamera.intrinsics`, the one place the focal
length is derived. The face renders nothing itself: it reads the gate's `GET /api/sim/render` (the
truth port, the truth token, which the service gives it by environment), where the render runs
under the gate's lock after the world is advanced, so the pose and the image are one instant; it
sends none of the pose. It is the runner's, not the navigator's (`scripts/check_boundaries.py`).
Renders are spaced at least 0.2 s apart (the face) and 0.1 s (the gate), and the gate lets go of
its lock before it draws and bounds the drawing with a timeout, so a GL driver that stalls fails a
request (`render_failed`) and never holds the drive, the brake or the deadman. A render that times
out abandons its thread (a daemon stuck in the driver, its context leaked) and the next one has a
fresh thread and renderer; after 3 abandonments every render is `render_failed` with the detail
"restart the gate", and so is every `camera.image` (`unavailable`, `render_failed`) until the gate
is restarted. Each render has its own copy of the world's state, so a hung thread shares nothing
with a new call. **A face that fails fails the `up`, and the robot is taken down with it:** the
host service starts it only for a robot whose profile asked for a depth camera, and waits for
`hello` and then for one `camera.image` that answers (a hello says the program is there, not that
the gate can render); a blind robot would look like a working one to a perception process that
depends on its camera. `CAMERA_CONTRACT` is not bumped by it (RFC-0053 Q14's bump is its own
commit): `hello` answers the constant.
**Counting (ADR-0022):** with a reader, the referee counts the navigator's connections to the
reader's three addresses (the row's `sensors`: stream, control seam, recordings) beside those to the
truth and to its own port, in `truth_connections`; expected 0. With no reader the addresses counted
are the ones counted before.
**Not built:** a real camera's face on a robot (`outpost_sensor.face` answers seam 7 and
`libs/sensor/tests/test_face.py` runs `check_face` over it with the fake device, but no launcher writes
its config from a profile and it has not run over a camera; corrected 2026-12-23), the one contract
test over both faces (each is checked by `check_face` in its own tests), a face for the LEGO robots,
the truth token for a face that needs one.
**Tests:** `libs/simhost/tests/test_face.py` (the service), `libs/runner/tests/test_navapi_face.py`
(the referee), `robots/duck/tests/test_face_program.py` (the program, against a fake body server).

`camera.image` takes an optional `max_age_ms` (additive, 2026-12-30): when the last good render is no
older, it is given again, the same picture under the same `id` and `captured_at_ns`, and no turn is
used; otherwise the call is a render at its turn, and a render that fails is `render_failed`. Without
it every call is a render, as before. Only the simulated camera's reader sends it (500), so somebody
watching the camera takes next to no views from the navigator; the perception process does so for
`runner.look` alone, never for a goal's ask.

## 1.18: `map_mode: live`, a map the robot draws itself (RFC-0069 step 4)

Additive, and the runner's: a navigator below 1.18 is never started with the new argument, because a
profile that names no own-map localisation is not asked for the mode. 1.17 is another change's and
is not in this tree.

- **The calibration procedure `turn_scale`** and its `check`: optional, described under 1.3.
- **`map_mode: "live"`** of `outpost-runner referee`'s `goal.start`: no map is given, and the robot
  draws its own. `scene` and `prior` are a known map; none is as before. A robot is asked for `live`
  only when its profile names an own-map localisation (`own_map@`): in `plugins.localisation_live`,
  else in `plugins.localisation`. For any other robot the answer is today's `bad_map_mode`
  ("map_mode is scene here, not 'live': ..."). A goal that also names a `map` is `bad_map_mode`.
  Every goal kind may ask for it, and a real robot (a host with no truth) too.
- **The profile** may name both localisations: `plugins.localisation` (the one used with a known
  map, as before) and the optional `plugins.localisation_live` (the one used with `map_mode: live`;
  it needs the first beside it). The navigator takes the one its launch asks for when it starts: a
  goal that changes the choice is a restart of the navigator and of the mapping process, and is
  refused `goal_running` while a goal runs. A goal with no `map_mode` is exactly what it was for
  every robot.
- **The navigator's launch argument `--map SOCKET`** (`navcore.generic`, `navcore.generic_payload`):
  the mapping process's socket, the navigator's `map` link; with it the localisation is the live
  one. A robot whose localisation for the run is `map_fix@` or `own_map@` is also given `--view
  SOCKET`.
- **The mapping process** (`apps/mapping`, `outpost-mapping serve`) is the referee's: started just
  before the navigator and stopped just after it, restarted by a placement (the simulator's restart
  begins a new map), and kept between goals that name no start pose. It is given the profile, the
  robot's socket and the view socket, and only the environment names a navigator is given
  (`runfile.childenv`); never the truth's address, the scene or the image socket. The referee counts
  its connections to the truth as it counts the perception process's (ADR-0022): `runner.json`
  `mapping_connections {checks, max}`, expected 0, and the official run's `map.mapping_connections`.
  A process that cannot start refuses the goal `mapper_refused`, with its own last line as the
  message, and the robot is left with a navigator as for a known map: a goal is never run on a map
  it has no process for.
- **The record**: the goal's answer, the official run's `map` and `runner.json` have `map {mode:
  "live", start, localisation, mapper {program, version, contract, mapper {command, sha256}}}`
  (`localisation`: `own_map@1`; `version`: the program's own `hello`; `mapper.command` and its
  checksum: the mapper behind it).
- **A `start_pose` is the simulator's, never the robot's.** A robot that draws its own map does
  not know where in the home it stands, so the runner takes `start_pose` off a `live` goal before
  it hands it to the navigator, and the answer has no `placed`. `map.start` in the record is where
  a simulated robot stood when its map began, read by the referee: with it the map can be laid on
  the home afterwards. It is null on a real robot.
- **A real robot is placed by hand and a new map is never a side effect.** While a map is being
  drawn on a host with no truth, a goal with a `start_pose`, a goal with no `map_mode: live` (which
  would end the map) and a `runner.place` with a `start_pose` are refused `new_map_not_asked`.
  `runner.place {new_map: true, start_pose?}` is the one act that begins a new map there: it
  restarts the navigator and the process and answers `by_hand` with `new_map: true`. `new_map` is
  true or false (`bad_place` otherwise), and `bad_place` when no map is being drawn. There is no way
  yet to leave a map on a real robot but a restart of the referee.
- **What the mapper was given** is kept in `mapping-in-<n>.jsonl` beside `mapping.log`, one file for
  each start of the process, in the referee's `--out` and not in a run's folder: goals that go on with
  the same map share one. About 220 kB a minute (6.7 MB for a tour of 30 minutes). A file that cannot
  be written is said once in `mapping.log`, and the map goes on.
- **`range.view`** (the view socket) asked with `{map: true}` adds to `points`: `free`, `low`,
  `low_clear`, `floor`, `floor_missing`, `floor_doubt`, `origin`, `sensor`, `sigma_m`, `level` and
  `field {fov_rad, near_m, far_m}`; see "The launch argument `--view`". Asked without, it answers as
  before.

## 1.16: `budget.usd` and `progress.spend`, what a goal may cost and what it did

Additive, and the runner's alone: no navigator changes. `goal.start`'s `budget` may carry `usd`, the
most the goal may spend on a remote model, in dollars, 0 or more. The runner takes it out before the
navigator is asked and gives it to the perception process with the goal's own time (the shortest of
`budget.minutes`, `done_when.within_s` and a `time_limit` guardrail). The process checks before each
call, with the dearest call so far as the price of the next: the limit can be passed only by the last
call, by what it costs above the dearest before it. A call still out when the goal ends is counted at
that price too: the provider may bill it.

- A goal that finds its object by perception must name `usd` when the gateway is a real one: without
  it the start is refused, and the message says so. Any other goal that names none pays for no picture.
- `usd` is what one run may spend. It is never part of a saved goal: Mission Control works it out from
  what its request has left (`spend_usd` there).
- `goal.status`'s `progress` carries `spend {usd, calls, unpriced}`, so far while the goal runs (a
  few seconds old, without the call that is out) and all of it once it has ended:
  `unpriced` counts the calls whose reply named no price, each taken to cost 0.01. The same is in
  `runner.json`, `perception_part.spend`.
- A search with nothing found when no further call is allowed ends `failed`, and its reason says whose
  limit it was: `perception_over_budget` (the goal's time), `perception_mission_budget` (`usd`) or
  `perception_key_budget` (the key's own budget at the gateway).

There is no fixed number of pictures per goal any more: the profile's `max_calls_per_goal` is gone.

### The launch argument `--view` (`map_fix@1`)

No method changes and no new version: nothing that speaks the contract sees it. For a robot whose
profile, in the variant it runs, names the localisation `map_fix@1`, the runner starts the
navigator with `--view <socket>`, the host's `<robot>-view.sock`. It answers one method,
`range.view`: the depth picture as a flat view of distances in the robot's frame, `{status:
"answer", captured_at_ns, points: [[x, y], ...]}`, or `{status: "unavailable", reason}` with
`no_camera` or `render_failed`.
(1.18) Asked with `{map: true}`, by the mapping process and by a navigator that draws its own map,
the answer also says what these need: `free`
(end points of the columns whose ray met nothing up to the profile's `range_m`), `low` and
`low_clear` (what lies lower than the band within 1.8 m, and how far the floor was seen clear in the
other columns), `origin` [x, y, z], `sensor`, `sigma_m` (when the profile names `noise.range_sd_m`)
and `field {fov_rad, near_m, far_m}`; `free` and `field` only when the profile names `range_m`.
It never gives a picture: the image socket is held by
the perception process and the simulated camera's reader, and never by the navigator (RFC-0053 Q15,
amended 2026-12-30).

`floor` and `floor_missing` say where, within the same 1.8 m, the camera saw the floor and where a
ray went through the floor's height and met something 5 cm or more under it (a stairwell), each
place once per 5 cm. A robot that draws its own map keeps away from a place that was missing in
three views in a row by its whole ring, and stops before its body would come over floor its camera
has not seen: it keeps its body off such a place, and no more, until the camera has seen it. Where
it was put down, floor nearer than its camera measures is taken as given. No command drives it
forward over floor not seen, whatever plan or recovery it comes from (`floor_held`). Held so for
two seconds, it backs over its own track by `locomotion.back.retrace_m`, looks, and tries the leg
again, twice at most; then the leg is refused and its tour looks all round before it goes
elsewhere. Its plans keep 5 cm farther from a hole and from unseen floor than that check does. Its
tour ends with `no_frontier_left` when nothing is left to see or when eight looks in a row added
less than 0.25 m²; a stand chosen three times without the map growing is given up
(`stand_given_up`); `budget.minutes` ends it in any case. A robot whose views say nothing of the
floor (a lidar alone) is not held to this, and nothing here keeps it from a stairwell.

`floor_doubt` is the strip behind a missing place of which the camera cannot tell. A camera 15 cm
above the floor meets the far side of a hole before it is 5 cm down, over the last quarter of the
way to that edge: 20 cm with the edge 0.8 m away, 46 cm at 1.8 m. Each column of the picture is in
doubt from its last missing place to the first floor beyond, or to what stands there, or as far as
it reaches. At a hole's corner no ray gets 5 cm down, so within 1.3 m the hole's two edges are
followed to where they meet and what lies between them is in doubt too.
A place in doubt is a hole to the navigator until three views in a row see floor there
with no hole or doubt of their own within 10 cm of it: in practice from the other side.

`low`, `floor` and `floor_missing` are read with the camera's tilt as the floor in the picture shows
it, at most 3 degrees from the profile's mount: a body leans on its wheels, and one degree moves a
stairwell's edge 1.7 m ahead by 0.3 m. `level {from, pitch_deg, roll_deg}` says which tilt was used:
the `picture`'s own, one `kept` from the last 5 seconds when the picture shows too little floor, or
the profile's `mount`; then `floor_missing` and `floor_doubt`
hold only places within 1 m of the camera. `why` says
what a picture without a tilt of its own lacked. A navigator records `view_level` when the source
changes and when a fit was refused for leaning too far.

In the LEGO robots' simulator a scene's `drop` hazard is a hole: the camera sees into it, and a
robot whose middle comes over it falls. A challenge room (`kind: challenge`) keeps its flat floor.

On a map it knows, the navigator asks for a view every 0.4 s and puts its position right on the
map's walls with it. What it remembers (boxes, obstacles) stays where it was put. Without a map or
a view it drives by its odometry, as `dead_reckoning@1` does; a view that fails is told once in
the run (`view_failed`). Built for the simulator's `ev3-base-oak` only.

## 1.15: `kinds`, several kinds in one search

Additive: a goal with one `kind` is what it was, and a navigator below 1.15 refuses `kinds` as a
goal with no kind. A `go_to_object` with `via: "perception"` and `search: true` may carry `kinds`,
a list of 2 to 8 different kinds, in the place of `kind`. The robot makes one tour. Each time an
object of a kind still wanted is confirmed it drives up to it, checks it as a goal for one object
does, and goes on from there with the kinds left; floor it has looked at is not looked at again.
An object confirmed on the way to another is kept. One object of each kind is found, not every one
there is.

An object that is not there on arrival, or that the robot cannot get to, is not tried again, and the
tour goes on. `result` is there however the tour ends:

- `found`: `[{object, stand}, ...]`, in the order they were reached, each as in the goal for one;
- `missing`: the kinds not found;
- `seen_share`: the share of the floor that can be seen that was, or null when no search was needed;
- `seen_but`: `{kind: why}`, a kind that was seen and not reached.

The end is `reached` when every kind was found, `not_found` only after a complete tour, and `failed`
when the time, the calls or five places the robot could not get to cut the tour short. A tour is
complete, for one kind as for several, with up to four places the robot could not get to: the reason
names how many, and `seen_share` says how much floor that left unseen.
`goal_check` then has `each`, one check per kind, with `closest_m`: how near the robot ever came to
an object of the kind. A kind that was missed has the goal's own state there, and `not_found` only when
the tour was complete.

## 1.14: `progress.looks` and `progress.seen_objects` (RFC-0061 step S4)

Additive: a navigator below 1.14 sends neither, and a reader treats their absence as "not reported".
For a goal that finds its object through perception on a map it was given, `goal.status`'s
`progress` carries, in the frame of `progress.pose`:

- `looks`: `[[[x, y], ...], ...]`, for each answered picture whose place is known the outline of the
  floor it covered: the camera's field out to the range at which an object is placed for certain,
  each ray ended at the first cell of the map that is not known floor. Oldest first, the latest 64
  kept, so on a long search the first ones drop out; none on a map the robot draws itself.
  It is the robot's own account from its believed pose, not what the model noticed.
- `seen_objects`: `[{kind, x, y}]`, the objects this goal has confirmed so far.

What a remote model saw is confirmed only when it was seen from two places the robot stood at, or by
the robot standing in front of it (RFC-0058 section 4, 2026-12-30). So `seen_objects`, and the
objects in the result of an `explore` or an `inventory` of such a robot, leave out a thing seen from
one place alone. `goal.status`'s `objects` has it, with `confirmed: false` and `places: 1`.

The navigator works both out (`navcore.viewpoints.outline`); Mission Control passes them through and
paints them on the home map.

## 1.13: the launch argument `--perception` (RFC-0053 section 3.4, RFC-0058 step a1)

Additive: no method changes. A runner starts a navigator with `--perception <socket>` when the
robot's perception process serves the perception seam (RFC-0053 section 3.2), and with exactly the
command of 1.12 otherwise. The socket is the `navigator_socket` of the host service's `perception`
row. The row's `socket` is the image socket, which the process and the simulated camera's reader
hold (RFC-0053 Q15): it is in neither the navigator's command nor its environment (ADR-0022). An
off or failed row hands nothing.

The generic navigator (`navcore.generic`, `navcore.generic_payload`) takes the option for a robot
whose profile, in the variant it runs, has a sensor of the kind `perception`, and refuses it for any
other. The duck's navigator does not take it.

`hello` cannot gate a launch argument: a navigator older than 1.13 ends in its parser before it
answers. The runner then says that it does not take `--perception`, and names the log.

**Built:** the option on both sides, and the seam (`outpost_perception.seam`, RFC-0058 step a2):
the host service has the process serve it on `<robot>-perception.sock`, beside the image socket,
readable by its owner only. `navcore.perception` reads it (step a3): an answer is placed
where the robot stood when the picture was taken. The batch courses pass no socket.

**The goal that uses it (step a5):** a `go_to_object` whose `params` have `via: "perception"` and a
`kind`. It alone opens the socket. It needs a `map` with a `start_pose`, and is the one kind of
those that explore which a given map, or `map_mode: scene`, is taken for. Refusals: `no_perception`
(a navigator with no such link) and `bad_map` (no map given). Its `result` is the one of
`go_to_object` with `candidates` (the others of the kind the robot knew, `[{id, kind, x, y, frame}]`)
and `seen_on_arrival` (true). Its failures' `reason` begins with `perception_over_budget`
(the goal's time), `perception_mission_budget` (its `budget.usd`), `perception_key_budget` (the key's),
`perception_<reason>`, `target_not_where_it_was` or `target_not_checked`.

**`search: true` (RFC-0061 step S1), beside `via`:** when the look round from the start finds nothing,
the robot goes on from place to place, each the one that shows the most unseen floor of the map for
the way to it, until the object is confirmed, no place is worth the drive, or the time or the calls
are spent. Its `not_found` says from how many places it looked and how much of the floor that can be
seen it saw. Without it the goal looks round from where it stands only.

## 1.12: `progress.plan` (acceptance D1)

Additive: a navigator below 1.12 sends no `plan`, and a reader treats its absence as "not reported".
`goal.status`'s `progress` may carry `plan`, `[[x, y], ...]`: the part of the path the goal is following
that is still ahead of the robot, in the frame of `progress.pose` (the site's: the navigator owns the
frames, 1.8), at most 200 points (thinned evenly, the last point kept), present only while a leg is
walking a path and gone when the goal ends. The navigator that plans (`Navigator.plan_ahead` in
`navcore.navigator`, the NXT's and the duck's alike) owns it; Mission Control passes it through
and draws it on the home map.

## 1.11: `senses` and the `scene` map source (RFC-0038 step 10)

Raised with the operator's go, 2026-12-09. Both changes are additive; a navigator below 1.11 sends
no `senses` and takes no `scene` source, so a reader treats a `hello` without `senses` as one that
did not say.

- `hello` answers `senses {drops}`: what the robot's plugin set senses. `drops` is true when the
  robot's range sensing reports drops (the duck's 8x8) and false when it cannot tell a drop from the
  floor (the LEGO robots' ultrasonic, `range1d@1`). The range plugin owns the fact
  (`navcore.contract.senses` reads `RangeSensing.drops`: a sensor that reports none gives
  `NO_DROPS`); no profile key and no table in a runner holds a second copy. Both the payload and
  the navigator API answer it, from the plugin set their goals run on.
- A `map`'s `source` may be `scene` (`MAP_SOURCES`): the file is the simulator's scene as its
  runner converted it (`map_mode: scene` below). The navigator reads it as any map and records its
  `map` event as `{mode: "scene", source: "scene", ...}`, where any other source is `mode:
  "prior"`.

### The free box, refused by the runner (RFC-0038 D19; no new navigator method)

A robot whose profile declares no live map (no `localisation.source`: the LEGO robots' dead
reckoning) plans, when a goal names neither a `map` nor a `map_mode`, on the core's all-free box
(RFC-0040 Q10). `outpost-runner referee` refuses such a `goal.start` on a host that has a truth (a
simulator, which simulates its `--scene`) when that scene holds a hazard the robot cannot sense:
a `drop` hazard, or a box that ends at or under the floor (`runfile.scenemap.hazards`, RFC-0040
Q3's definition), and the robot's navigator says in `hello` that it senses no drops
(`senses.drops` false, or no `senses` at all: a navigator below 1.11 did not say).

| Case | Answer |
| --- | --- |
| the goal would plan on the free box, the scene holds such a hazard, the robot senses no drops | `{error: {code: "free_box_blind_hazard", message}}`; the message names the robot, the scene, each kind of hazard with its names, and what to give (`map` or `map_mode: scene`) |
| the goal names a `map` or a `map_mode`; or the profile declares a live map; or the robot senses drops; or the scene has no such hazard | taken as before; the navigator is not asked `hello` unless the goal would plan on the free box |
| the host has no truth (a real robot) | taken: the runner's `--scene` is the runs' label there, not a world it knows |

The refusal comes before the last goal is closed, a file is written or the robot is leased, as the
`map_mode` refusals do. The navigator never reads the scene: what the runner asks of it is its
`hello`.

## 1.10: `map` (RFC-0040 step S1)

`goal.start` of the **navigator API** takes `map {path, sha256, source, anchor}`: a prior map to plan
on before the robot has been anywhere. Additive; a navigator below 1.10 ignores it, so a sender
checks `hello`'s `contract` first (raised with the operator's go, 2026-12-09). Mission Control sends
one for a run that names a stored map of its site (`map_mode: "prior"`, its CONTRACT.md "Goals"), and
refuses the run for a navigator below 1.10. The payload takes none.

- `path` is the grid file's YAML (a ROS `map_server` PGM + YAML pair; the PGM is the YAML's `image`,
  in the same folder); `sha256` the pair's (`runfile.gridfile.pair_sha256`: the YAML's bytes, a NUL,
  the PGM's bytes), 64 lower-case hex digits; `source` one of `floor_plan`, `scan`, `grid_file`,
  `live`, and from 1.11 `scene` (what the file is: recorded, and `scene` is the one that changes
  the record's `mode`); `anchor {x, y, yaw}` the pose of the
  file's frame (the frame its YAML `origin` is given in) in the site frame, metres and radians.
- A map is immutable: the navigator reads the pair once, from the bytes it hashed, and a pair that
  is not the `sha256` is refused, naming both. The file is read as RFC-0040 section 3.2.1 says: the
  trinary mode, a PGM of `P5`, a YAML subset of six flat keys, no turned `origin`; anything else is
  refused naming it.
- The navigator plans on the map in the site frame (the file resampled to the robot's cell, the
  profile's `localisation.grid_res_m`) and records a `map` event, once, at the first plan: `{mode:
  "prior", source, id, path, sha256, anchor, resolution_m, file_resolution_m, extent, frame:
  "site"}`.
- A goal with a `map` needs a `start_pose`, the robot placed on the map's frame: without one the
  answer is `{error: {code: "map_needs_start_pose"}}`.
- A map that cannot be taken answers `{error: {code: "bad_map", message}}`: the shape of the field,
  an unreadable or refused file, a `sha256` that is not the pair's, and a goal of kind `explore`,
  `inventory` or `go_to_object`, which need a map that grows while the robot moves (RFC-0040
  section 3.3: no prior plus live in v1).
- Both refusals come before the robot is leased and before a run exists.

### `map_mode: scene`, the runner's (RFC-0040 step S2)

`goal.start` of the **runner** (`outpost-runner referee`) takes `map_mode: "scene"`: plan on the simulator's
scene as a known map. The navigator never sees the mode or the scene: the runner converts the scene
(`runfile.scenemap`: the boxes in the robot's band, the boxes below the floor and the drops
occupied, the rest of the scene's bounds free; the cell is the profile's `localisation.grid_res_m`,
the band its `footprint.height_m`), writes the PGM + YAML pair under its own `scene-maps` folder,
removes `map_mode` and hands the navigator a `map` with `source: "scene"` (1.11; `"grid_file"`
before it) and the identity anchor. A start pose is needed, as for any `map`. The four conditions
of RFC-0040 section 3.5, each a refusal before the navigator is asked or a file written:

| Condition | Refused with |
| --- | --- |
| the host has a truth (a simulator): a real robot cannot be given the scene | `scene_map_needs_truth` |
| the goal is not `explore`, `inventory` or `go_to_object` (one with `via: "perception"` is taken) | `scene_map_explores` |
| the runner converts; the navigator is given a file, never the scene | (no refusal: `navcore` may not import the converter) |
| the run records the mode | (no refusal: below) |

A `map_mode` that is not `scene` and a goal that also names a `map` are refused `bad_map_mode`, as is
a robot whose profile has no cell or no height. The record: the answer to `goal.start`, the official
run's record and `runner.json` have `map {mode: "scene", scene, scene_sha256, map_path,
map_sha256, resolution_m, band_m, extent, frame: "site"}` (the scene's checksum is the one in
`evaluator_scene`); a goal with no `map_mode` has no such key. The navigator's own `map` event says
`mode: "scene"`, `source: "scene"` (before 1.11 it said `mode: "prior"`, `source: "grid_file"`); the
runner's record is the one that also names the scene and its checksum.

## 1.9

A point goal may name its own lethal ring, `conditions.clearance_m` (the `point` kind above), in
place of the robot profile's `footprint.lethal_m` for that goal: a mission or a lab sweep sets the
margin at run time, without a new profile. Additive; a navigator below 1.9 ignores it and plans at its
profile's ring, so a client reads `hello`'s `contract` before relying on it.

## 1.8

The **navigator API** owns the conversion from robotd's odometry to the site frame, so a client
(Mission Control; a ROS connector later) holds no frame and no scale of its own (technical review
2.b). Both changes are additive; a navigator below 1.8 answers neither, and a client that asked
and reads no `frame: "site"` or `units: "site"` was not heard (as for `placed`, 1.5).

- `site_pose {odom: {x, y, yaw}}` -> `{x, y, yaw, frame: "site", placed}`: robotd's odometry pose
  (unscaled, in the odometry's frame) as the site frame has it, in metres and radians. With `k` the
  `localisation.odometry.scale` of the profile the latest goal ran, and `F` the `placed.frame` that
  goal's `goal.start` answered (its start pose's change from mapd's frame, rounded as answered):
  `(x, y) = (F.x k, F.y k) + R(F.yaw) (odom.x k, odom.y k)` and `yaw = wrap(F.yaw + odom.yaw)`.
  `placed` says whether `F` was set; a goal with no `start_pose`, and a navigator before any goal,
  have no frame (identity), and then `k` is the scale of the profile the navigator was given. It
  is the odometry through the one scale, as the page has always shown it, not the navigator's
  belief (`goal.status`'s `progress.pose`: fixes, the by-speed steps). `odom` that is not three
  finite numbers is `{error: {code: "bad_pose", message}}`. The runner answers it on a connection of
  its own, as `map`, so a `goal.start` in progress never holds it.
- `map {units: "site"}` answers the grid as `map` does (the latest goal's placed frame, the same
  cells) with `res_m` and `origin` in true metres (times `k`) and `units: "site"`. `map` with no
  `units` is unchanged: mapd's own metres.

## 1.7

The **navigator API** records a `robot_guard` anomaly (source `robot`, in `goal.status`'s
`anomalies` as any other; phase 5 item 4e E2) when its robot's own sensors (`guardrails.RobotSide`:
`fall`, `contact`, `drop_clearance`) break a guardrail, with `values {guardrail, detail,
enforced}`:

- **`enforced` true, severity `critical`:** the runner has no truth for that name (`not_enforced`,
  1.4), so the robot's sensors are the only evaluator: the goal ends `stopped_by_guardrail` and Mission
  Control's alarm feed shows the stop as critical.
- **`enforced` false, severity `minor`:** the runner has the truth for that name. The robot's check
  runs beside it and only records what it would have done (once per name per goal); the goal is not
  stopped by it, the runner's evaluator evaluates, and where the truth agrees its `guardrail_broken`
  is the critical alarm. Minor, so a run where the robot's sensors and the truth part is visible
  without raising a second critical alarm for one event.

The navigator's own rules (`time_limit`, `stuck`, `max_speed`, `no_go_area`) are not `robot_guard`.
A goal also records a `guardrails_robot_record` event naming the names it records only. No new
method and no new field: a runner that does not know the kind reads it as any anomaly.

## 1.6

The **navigator API** answers `goal.anomaly {kind, summary, values?}`: an anomaly its runner
measured and the navigator cannot see, recorded once per kind in the run (source `harness`) and
served in `goal.status`'s `anomalies` as any other (phase 5 item 4b unit B8). The only kind is
`rtf_low`: the simulator's real-time factor (its simulated seconds per wall second since the
goal's first truth sample) read under the runner's threshold (`outpost_host.truth.RTF_LOW`, 0.95, a
guess; `outpost-runner referee --rtf-low`) after 5 s of wall time, with `values {sim_s, wall_s, rtf,
below}`. Severity `minor`: the robot is not unfit, the simulator is slow. The goal goes on; **the
run has no verdict**: the runner records `no_verdict` and the clock in the run's `runner.json`, and
Mission Control ends the run with `as_expected` null. Another kind is `{error: {code:
"bad_anomaly"}}`, and a goal that is not running ignores it. A runner tells a navigator only if its
`hello` names 1.6 or later; the payload answers none (`outpost-runner challenge` withholds the
verdict itself:
`pass` null and `no_verdict` in the row). A host with no simulated time (the NXT's) has no factor
and no check. The runner keeps the clock for every goal: `clock {sim_s, wall_s, rtf}` in
`runner.json`, and `sim_time` beside `wall_ns` in each line of the run's `truth.jsonl`.

## 1.5

`goal.start` of the **navigator API** takes `start_pose {x, y, yaw}`: where the operator says the
robot stands on the map when the goal starts (metres in the map's frame, which is the frame goals,
areas and objects are given in, and radians). A robot with no truth cannot read where it is placed,
so the word is taken and the frame is set by it (phase 5 item 4b unit B7):

- The navigator puts every pose and the grid of its localisation into that frame: the change is its
  localisation's pose now against `start_pose` (a localisation with no pose yet starts its map at
  the robot's first stop, which is here). It records a `placed` event, with a decision, in the run.
- The answer adds `placed {pose {x, y, yaw, frame}, frame {x, y, yaw}}`: the pose taken, and the
  change from mapd's frame to the map's, in mapd's own (unscaled) metres, as `map`'s grid is. A
  goal started with no `start_pose` is in mapd's frame, as before: the frame is per goal.
- `map` is answered in the frame of the latest goal's start pose (none: mapd's, as before).
- It checks only the word: `start_pose` must be three finite numbers, and not inside a `no_go_area`
  the goal carries (`outline`), else `{error: {code: "bad_start_pose", message}}`. It cannot tell a
  pose that is wrong; with a truth, the run's official copy is made as ever, and the truth shows
  where the robot stood (the run records both).
- A navigator below 1.5 ignores the field and answers no `placed`: a client sends `start_pose` only
  to one whose `hello` names 1.5 or later (`runfile.navcontract.speaks`) and refuses the goal for
  the others, since a goal run in the wrong frame is worse than none. The payload takes none.

## 1.4

A runner with no truth (a real robot's) lists `contact`, `fall` and `drop_clearance` in
`not_enforced`; from 1.4 the **navigator API** checks them by the robot's own sensors (phase 5
item 4b unit B3, `duck.nav.guardrails.RobotSide`), and a break ends the goal
`stopped_by_guardrail` with `broken` naming the guardrail, as a truth break does:

- `fall`: the IMU's tilt (the larger of pitch and roll) at or over the profile's
  `robot_guards.fall_tilt_deg` for `fall_s`, or mapd lost as `fell`. It cannot see a fall under the
  angle, or an IMU that went quiet (the stale-stream stop is the backstop).
- `contact`: mapd newly lost as `bumped` or `carried` after the goal began (the first account is
  the baseline). It cannot see a touch mapd did not feel.
- `drop_clearance {m}`: the belief's distance to the drops the forward sensor has seen (cliff
  stops' points, a glance's edges), under `m`. It cannot see a drop it has not seen: an unmapped
  rim approached from the side ([CH22-RIM.md](../../docs/wip/CH22-RIM.md)) is not covered.

For these names it records no `guardrail_unenforced` anomaly. It records one
`guardrails_robot_side` event naming them, its `goal.status` `progress` carries
`guardrails_robot_side`, and a break's `guardrail` event says `side: robot`. Every other name in
`not_enforced` (`no_go_area`) is raised as before. They are weaker than the truth and not armed
where the runner has it. A navigator of 1.3 or below still raises the anomaly for all; the payload
(the courses' navigator) does not check them.

## 1.3

The navigator API answers four methods for **calibration**: a short scripted motion that measures
one number of the robot (phase 5 item 4a unit A3, RFC-0023 D11). Mission Control starts it, the
operator keeps or discards what it measured. The navigator drives and reports what the robot's own
sensors said; it never sees the truth, so the **reference** (what the floor says) is its runner's
(the host's truth) or an operator's tape. One calibration at a time, and never with a goal: either
answers `{error: {code: "busy"}}` to the other.

| Method | Answer |
| --- | --- |
| `calibration.list` | `{procedures: [{id, params}]}`: what it drives, each with its parameters' defaults (the profile version it runs: `odometry_scale` takes `speed_mps`, `seconds`; `max_speed_mps` says the most) |
| `calibration.start {procedure, params?}` | `{ok, procedure, params}` (the parameters it runs with) at once, or `{error: {code, message, holder?}}`: `busy`, `held` (another client holds the robot: the gate's refusal, nothing began), `unknown_procedure`, `bad_params`, `start_failed` |
| `calibration.status` | `{state, procedure, step, reason, params, measured, marks}`, and from a runner `reference` |
| `calibration.cancel` | `{ok}`: the robot stands, the run ends `cancelled` |

`state` is `idle` (before the first), `running`, then one end: `done`, `refused`, `cancelled`,
`interrupted` or `failed`, with the goal's meanings (`runfile.navcontract.CALIBRATION_STATES`). It
holds the robot's lease from the start to its end, and a takeover or a STOP ends it as it ends a
goal (`interrupted`, `cancelled`). `step` names where a running one is. A finished run's answer is
kept until the next start.

`odometry_scale` (the one procedure so far) stands still, walks straight at `speed_mps` for
`seconds` (2 to 30; no wall, cliff or guardrail is checked: it walks blind), and stands still. Its
`measured` is `{odom_m, speed_mps, seconds}`: how far robotd's own odometry, unscaled, says the
robot went. `marks` are its two instants, `[{name: "start" | "end", wall_ns, odom}]`: the host's
wall clock, the one a runner pairs its truth by.

`turn_scale` (1.18, optional: a robot with a gyro whose navigator is given views of distances,
`navcore.turncal`) takes `yaw_rad_s`. The robot faces a flat wall; it stands and fits the wall,
turns on the spot by its own odometry, stands and fits it again: right 1, 3 and 10 turns, then
left the same. Its `measured` is `{right, left, yaw_rad_s, cw_short}`; each way is `{turns,
odom_deg, wall_deg, ratio, seconds}` of the last leg, `ratio` being turned by the wall over turned
by the odometry, and `cw_short` is the share the robot's connector put back meanwhile (its `hello`
says it as `gyro_cw_short`; one that does not is refused, `start_failed`). `marks` are each leg's
`<way>-<turns>-start` and `-end`. It is its own reference: a runner with a truth adds `check`,
`{by: "truth", turned_deg: {"<way>-<turns>": degrees, left positive}}`, and no `reference`. No
value is worked out from `check`; a client that does not know it ignores it.

**The reference** is added by the runner when a procedure is `done`: `reference` is `{by: "truth",
distance_m, from, to}`, the truth's distance between the marks (it samples the truth from the
start), or `null` when its host has no truth (a real robot's). With `null` the operator measures
with a tape and gives the distance to Mission Control. A navigator reached without a runner sends
no `reference`, which is read as `null`.

**What the numbers mean** is Mission Control's, not the navigator's (`mission_control.calibration`):
the procedure's step guide, the setting it sets, and how a measurement and a reference become its
value (`odometry_scale`: reference over `odom_m`, kept as `localisation.odometry.scale`, and the
`by_speed` entry at the speed walked, in the variant the robot runs).

A navigator of 1.2 or below answers none of this: a client asks only a navigator whose `hello`
names 1.3 or later (`runfile.navcontract.speaks`), and lists no procedures for the others.

## 1.2

`goal.start` takes `not_enforced`, a list of guardrail names its runner could not check (a runner on
a host with no truth cannot check `contact`, `fall`, `drop_clearance` or `no_go_area`). The navigator
records one anomaly of the harness for each, `guardrail_unenforced` (severity `minor`, the name in
`values.guardrail`), at the goal's start. A 1.1 navigator ignores the field and raises none; a runner
speaking 1.2 to a 1.1 navigator works as before, without the alarm.

## 1.1

The navigator API's `goal.status` takes `anomalies_since` and adds `anomalies` (the run's anomalies
since then, each RFC-0019's record with its `t` and its number `n`) and `anomalies_n`. A reader of
1.0 ignores them; a 1.0 navigator answers none, which a reader takes as none raised.

## Before 1.0

The payload answered `start`/`status`/`cancel` with `goal: [x, y]` and `time_s`, and its ends were
`reached`, `refused`, `timeout`, `stalled`, `aborted` and `failed`; the navigator API answered `ping`
with no version, and put a timeout and a stall under `failed`. The payload's `aborted` was only
ever its runner's own stop (the truth guard, a broken invariant): `goal.break` now, ending
`stopped_by_guardrail`. The navigator's own stop event was `aborted` too, for any stop, and a run
it ended had the verdict `aborted`. A run recorded then is read with its stop named now, by the
stop's recorded reason (`runfile.navcontract.stop_before`): a reason that says "cancelled ..." is
`cancelled`, every other `stopped_by_guardrail` (the 9 `aborted` events in the Observatory's index on
2026-11-22: 6 falls by an invariant, 2 truth guards at the staircase, 1 contact guardrail). The
reading is in `runfile.wire`, `runfile.store` and `runfile.adapters.duck` (and the duck's
`world.py` and the explore score, which read navigator logs themselves); the file is not changed.

# RFC-0053: The runner and host side of the model gateway

**Status:** Accepted, 2026-12-25, by the operator, after three review rounds with the computer
vision session (nothing open at `6bc5fa2f`). Part 2 is built (2026-12-25, the allowlist in
`runfile.childenv`); the rest is not. The questions were answered by the operator on 2026-12-25
(the "Answered" column of section 9).
**Date:** 2026-12-25
**From:** the operator, 2026-12-25: "a generic gateway and then segments per capability inside",
and the answers recorded in the arm plan's "Decided" section (Q11, Q12a, Q12b: "both ADRs are
written, and Mission Control's LLM planner moves onto the gateway", and Q13b).
**Builds on:** [ADR-0022](../adr/ADR-0022-the-truth-rule.md) (the truth rule; its amendment of
2026-12-17, the sources of the official run),
[ADR-0027](../adr/ADR-0027-simulator-first.md) (decision 5, a real goal needs a passing
simulator run), [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) (a model is its checksum;
decision 6, simulator only), [ADR-0042](../adr/ADR-0042-one-sensor-viewer.md) (the camera socket,
the reader, the sensor channels), [ADR-0040](../adr/ADR-0040-the-core-path.md) (the host service),
[RFC-0039](RFC-0039-lego-sensor-kits.md) section 2.2 (the LEGO cameras), AGENTS.md rules 1, 2, 3
and 5. The gateway: [RFC-0052](RFC-0052-the-model-gateway.md) and
[ADR-0044](../adr/ADR-0044-one-model-gateway-segmented-by-capability.md). The arm plan and its
steps: [the plan](../wip/ARM-PLAN.md), [the steps](../wip/ARM-STEPS.md).

## Summary

Two other sessions work on a model gateway: one library, `libs/modelgate`, through which a vision
or planning model such as Gemini Robotics-ER 2 is reached. The computer vision session owns that
library and its own RFC (the gateway RFC, RFC-0052) and ADR. This RFC is
the robotics lab session's part: what the **runner**, the **host service**, **Mission Control**
and the **camera contract** must do so that a model call can sit beside a navigator without
breaking the truth rule.

It has seven parts. Each has a design, the options that are open, the operator's questions,
build steps, the AGENTS.md rule 5 comparison and what was not verified:

1. H1: a sensor reader's recording enters the official run (the hand-off to `TruthCopy.add_part`),
   for the referee's goals, the batch courses and `bench run`.
2. The navigator's environment becomes an allowlist, with a canary test.
3. The perception process, the one program that talks to a model for a navigator.
4. The camera contract's second version: an image and its depth.
5. Mission Control's `LlmPlanner` moves onto the gateway.
6. The ADR-0028 amendment: what a remote model's identity is (this session's part).
7. Track C of the navigator v2 plan becomes a consumer of the gateway.

Build order after acceptance (section 8): **part 2** (independent of everything), then **part 5**,
whose first step is Mission Control's token scopes and then stage 1 (the operator's second use
case),
then **part 1**, then **parts 4, 3 and 7** (C1, C2) once the gateway's interfaces are frozen. Part 6
is a document, written with the other session.

## The gateway's interfaces: cited, not copied

The gateway's request and answer JSON, its call record and its key-file convention are the
computer vision session's, in [RFC-0052](RFC-0052-the-model-gateway.md) with ADR-0044. This RFC
does not copy their tables; it cites them by section, and where it needs one it says so.

| What this RFC needs | Where it is | Used by parts |
| --- | --- | --- |
| the request and answer, per segment (`vision.*`, `planning.propose`, and `language.goals`), the frame object (`captured_at_ns`, `origin`) and the seven `no_answer` reasons, `unavailable` and `goal_ended` among them | RFC-0052 sections 1 and 1.1 | 3, 4, 5, 7 |
| the call record, and how it reaches a run (stream `calls`, schema `outpost.ModelCall`, topic `/perception/calls`, sensor name `perception`) | RFC-0052 sections 2 and 2.1 | 1, 3 |
| the key-file convention (`OUTPOST_MODELGATE_KEY_FILE_<SEGMENT>`, a path only, mode 0600) | RFC-0052 section 3 | 2, 3 |
| the sealed cache, `remote@<sha8>` and replay | RFC-0052 section 4 | 6 |
| the perception process and the boundary rows | RFC-0052 sections 6 and 7 | 3 |
| the amendments it carries; the camera contract's version is left open to this RFC (9.2, 12.6) | RFC-0052 sections 9 and 12.6 | 4, 6 |
| the language segment, deferred; the proxy `modelgate serve` and its ledger | RFC-0052 sections 8, 2.2 and 12.1 | 5, 7 |
| the ownership, the part-merge changes, and the open questions (the camera contract's version is 12.6, left to this RFC) | RFC-0052 sections 11, 2.1 and 12 | 1, 4, 5 |

If an interface changes after this RFC, the change is raised with its owner, not papered over
here.

## 1. H1: a sensor reader's recording enters the official run

### 1.1 What is true today

- `TruthCopy.add_part` exists (`libs/runfile/src/runfile/truthcopy.py:271`) and merges a
  reader's MCAP recording into the official run. Its only callers are tests
  (`libs/runfile/tests/test_part_merge.py`, the runner's `tests/fake_reader.py`).
- Nothing in the runner or the host service hands it a recording, so **no goal run has a reader
  in its official run**. `libs/runner/CONTRACT.md:362` says so.
- The host service already starts the reader and puts its addresses in the robot's
  `/environments` row under `sensors`: `ws`, `control`, `recordings` and `recordings_dir`
  (`libs/simhost/src/outpost_host/reader.py:135-140`). The referee reads that row and counts the
  navigator's connections to those addresses (`hostsession.reader_routes`,
  `libs/runner/src/outpost_runner/hostsession.py:57`, called from `served_by_service`,
  `navapi.py:819-831`; counted in `_count_route`, `navapi.py:166-172`).
- The reader's own recording is capped at 300 s (`MAX_S`,
  `libs/sensor/src/outpost_sensor/recorder.py:39`; `record.start` refuses a longer `max_s`,
  `recorder.py:247-249`) and, with no rate named, records at 5 Hz (`DEFAULT_DECIMATE_HZ`,
  `recorder.py:40`). `libs/sensor` is the computer vision session's.

### 1.2 Design

An earlier session designed the hand-off and wrote it down before it was told to stop and write
this RFC first (commit `f96d4a7a` on branch `arm-h1-part-hand-off`: a `CONTRACT.md` section,
`libs/runner/src/outpost_runner/partrecord.py` and `libs/runner/tests/test_part_hand_off.py`).
That code is half-wired and its test is red. **This RFC takes its design and not its code**; the
build starts from the design below.

- **Who records: the referee**, as the reader's controller. It speaks the reader's control seam
  (`controller.acquire`, `streams.list`, `record.start`, `record.stop`) over the loopback address
  in the row's `sensors`. It imports nothing of `outpost_sensor` (`make check-boundaries`): the
  seam is a line of JSON each way.
- **The host service changes nothing** for the hand-off itself: the row already carries the
  control address. A new helper reads it beside `face` and `reader_routes` (`served_by_service`).
- **When:** at `goal.start`, before the navigator is asked, so the window covers the goal's first
  record. The referee takes the controller, records the streams the reader is running
  (`streams.list`'s `active`), and holds the connection until the goal ends (the controller *is*
  the connection).
- **The file goes to `TruthCopy.add_part` before the first pump**, so the run record names it
  under `parts`.
- **The end:** `GoalWatch.finish` stops the recording and releases the controller **before the
  copy's last pump**, so the file is whole when it is read.
- **No stream running:** no recording, the controller is released, the run has no `parts`, and
  `runner.json` says `part: {none: "no stream was running"}`.
- **Refused, never skipped.** A held controller, a recording that cannot start, or a merge refusal
  (a non-sensor topic, a snapshot, no metadata) is not worked around.
- **With no reader** (every robot in the repository today): no connection, no new field in
  `runner.json`, the official run as it was.
- **One helper, three callers (Q7, answered: no gap).** The recording client (`partrecord.py`) is
  used by the referee's `GoalWatch`, by the batch courses and by `bench run`, so a path that
  works only in the referee is not left (AGENTS.md, the core model). Where each calls it is in
  1.3a.
- **The navigator is given nothing new.** Its connections to the control seam stay counted
  (`reader_routes`). The referee's own connection is a different process id, and `truth_connections`
  counts one pid (`libs/runner/src/outpost_runner/remote.py:124`, called with
  `self.runner.proc.pid`, `navapi.py:172`), so it is not counted.

### 1.3 Options and the operator's questions

**Q1. Who starts the reader's streams for a goal?** Today the host service passes no `--start`
(`reader.py:189`), so a reader runs with no stream until a controller starts one. The stopped
design records only what runs and starts none. Starting a stream needs the controller
(`libs/sensor/src/outpost_sensor/control.py:256-258`).

| Option | What | Cost |
| --- | --- | --- |
| A (recommended) | the host service passes `--start <streams>` (`libs/sensor/src/outpost_sensor/cli.py:309`) from the profile's `sensors` when it brings the reader up | the host service changes (`reader.py`); the controller stays free for the referee |
| B | the referee starts the streams it needs when it takes the controller, and stops them at the end | the referee decides which streams, which is the Workshop's and the operator's choice today |
| C | nobody: the operator starts streams in the Workshop before a goal | no change; a goal run has a part only by the operator's remembering |

**Q2. A reader whose controller is held** (the Workshop's page, another client): does the goal
**refuse** (`reader_refused`, nothing starts), or **run without the part**, said in `runner.json`?
Answered: refuse. Reason: a run that is meant to carry a recording and silently lacks it is an
evaluation with a missing arm. **The cost:** the Workshop's server takes the controller before the
first `streams.start`, `streams.stop` or `settings.apply` and keeps it
(`apps/workshop/CONTRACT.md:373-376`),
so once a setting is changed the Workshop holds it, and goals are refused until it releases.
Two ways to lessen the cost, both the computer vision session's (`libs/sensor`, the Workshop):
a `record.start` that needs no controller when it starts no stream (today `record.*` sits under
`_hold`, `libs/sensor/src/outpost_sensor/control.py:253`), or the Workshop releasing the controller
when idle. Without either, refuse stands and the operator closes the Workshop's settings first.

**Q3. The 300 s cap** (`recorder.py:39`). `max_s` is already a `record.start` parameter
(`control.py:165`, `recorder.py:242-248`), but it is refused above the constant `MAX_S`, so a goal
longer than 300 s loses the records after the cap. Options: accept and say it in `runner.json`
(recommended, until a number is measured); ask the computer vision session to **raise `MAX_S`**;
chain recordings (a second `record.start` at the cap, two parts). `libs/sensor` is the other
session's, so this is a request, not a change here.

**Q4. The recording rate.** The hand-off sends no rate, so the reader's 5 Hz default applies,
which is a constant in `libs/sensor`, not a profile value. AGENTS.md rule 1 says a robot value
reaches the code only through the profile. Recommended: the rate is a profile key under the
reader's sensor entry, read by the referee and sent as `decimate_hz`; until then the default stays
and the run says it. This adds a profile key with provenance (RFC-0044).

**Q5. A mid-run refusal of the merge** (`ValueError` from `pump`, for a recording that breaks the
sensor rule): **cancel the goal** (the stopped design: said, `part_refused` in `runner.json`, run
not compacted) or **drop the part** and keep the run. Dropping needs `runfile`'s `TruthCopy` to
forget a part after it is named in the run record, which is a change to `libs/runfile`, and the
run record would name a file it does not hold. Recommended: cancel.

**Q6. Does the perception process (part 3) answer `record.start` and `record.stop` like a
reader?** If yes, it appears in the row's `sensors` and the hand-off needs no second path; it must
then implement the control seam's controller rules. If no, this section is amended to name a second
source of parts. Recommended: yes, so there is one hand-off. The call record's fit to the merge
(a stream `calls`, a topic `/perception/calls`, the sensor name `perception`) is RFC-0052 section
2.1; the two things that section says the merge does not yet fit are in 1.4.

**Q7. Batch courses and `bench run`: answered, include them.** The operator's word, 2026-12-25:
H1 covers the batch courses and `bench run`, with no gap. The design for them is 1.3a.

### 1.3a The batch courses and `bench run`

- **The batch courses** (`outpost-runner challenge` and the others) write their run through
  `Remote` (`libs/runner/src/outpost_runner/remote.py:209`). `Remote` builds the official run's
  `TruthCopy` in `__init__` when it is not handed one (`remote.py:256`) and otherwise moves the
  handed copy to the next source (`copy.next_source`, `remote.py:258`). **A course's seeds share
  one copy**, so the course, not a seed, is one official run with several payload runs
  (windows) in it.
- **What the merge allows.** `TruthCopy.add_part` raises once the run record is written
  (`libs/runfile/src/runfile/truthcopy.py:271-277`), and the run record is written at the copy's
  first source. `sensors.part_entry` refuses a sensor merged twice, and `_part_entries` passes one
  `names` set through the copy's parts (`truthcopy.py:294-298`, `libs/runfile/src/runfile/sensors.py:96-98`).
  So a second recording of the same sensor cannot be added for the next seed.
- **Decision: one recording per shared copy.** The course starts the recording before it builds
  the first `Remote`, hands the file to the copy that `Remote.__init__` builds (a `part`
  argument, used only when `copy` is None), before the first pump, and stops it when the course
  ends. The copy's windows, one per seed, place the records (`_part_head`, `truthcopy.py:336-346`).
  **`sensors.py` needs no change; `truthcopy.py` changes by Q29's window extension** (below). A
  later `Remote` that is handed `copy=` gets no part. The 300 s cap (Q3, accepted) truncates a long
  course's part, and the
  course says so in its output.
- **How it squares with Q21** ("per goal"): Q21's unit is the official run. A goal has its own
  copy, so a goal has its own recording; a course has one copy, so a course has one. The rule is
  one recording per copy.
- **The `truthcopy.py` change (Q29, answered).** `_part_head` cuts a part record after a closed
  window as `outside` (`truthcopy.py:336-346`). The change: **when the copy is finishing (`final`),
  a part record after the last window's end and not after the finish moves into the last window**
  (placed at its offset plus the record's time), where today it is cut. Only the last window is
  extended. In a shared copy with several payload windows (a course's seeds), a record in the gap
  between two windows stays `outside`, as it is today, and is counted; a record after the last
  seed, such as a `goal_ended` record written at the course's `record.stop`, is merged. A goal's
  own copy has one window, so for it the extension is the whole rule. The shape of the edit is
  inside `_part_head` and `finish`; its tests: a gap record is still `outside`, an after-last record
  up to the finish is merged, and one after the finish is `outside`.
- **The merge's digests must still hold, and that is a build-step test, not a claim.**
  `libs/runfile/tests/test_part_merge.py` ran on `origin/main` at `721290cb` and ended
  `PART MERGE PASS` (before any change). Because `truthcopy.py` now changes, the test is rerun
  after Q29's change and its digests must be unchanged (1.4 step 3c): a run with no part record
  after the last window takes the same path as before.
- **`bench run`** (`libs/runner/src/outpost_runner/bench_run.py:124-160`) reads a sensor through
  the gate and writes a finished run with `bench.write_run` (`bench.py:257-279`), which uses
  `mcapio.Recorder`, not `TruthCopy`. The helper records around `measure` (`bench_run.py:104`)
  and stops after the last step. **Its merge is not built:** `mcapio.Recorder` has no part merge,
  and the rules of the merge live in `TruthCopy`. The design is a shared part merge in
  `libs/runfile` that `TruthCopy` and the bench's writer both call; its shape is settled at
  build, and the digests in `test_part_merge.py` must not change.
- **Both stay refused-never-skipped** (1.2): a held controller refuses the course run or the
  bench, a merge refusal cancels it.

### 1.4 Build steps

1. `hostsession.reader_control(row)`: the one reader's control address; none for a failed reader.
   A second function reads the `perception` row's control address (3.3). **Two controllers per
   goal:** the referee records the reader and the perception process, each over its own control
   address, and either can refuse (`held`).
2. `partrecord.py` (the stopped design): the referee's controller client, standard library only.
3. `NavRunner` takes the control address from `served_by_service`; `goal.start` records before
   the navigator is asked; `GoalWatch` adds the part before the first pump, stops it before the
   last, and writes `part` and `part_refused` to `runner.json`.
3a. **The batch courses:** the course takes the control address from the session's row, records
   once per shared copy and adds the part to the copy `Remote` builds, before its first pump
   (1.3a). A test: a course run on the stand-in reader has the reader's topics in its official
   run, and `test_part_merge.py` still passes.
3c. **Q29's window extension in `libs/runfile/src/runfile/truthcopy.py`** (1.3a): the part's
   records after the last window's end, up to the copy's finish, are merged into it when `final`.
   The tests of 1.3a, **and `test_part_merge.py` rerun with its digests unchanged**, which is
   this step's gate.
3b. **`bench run`:** the helper around `measure`, and the shared part merge in `libs/runfile`
   (1.3a). A test: a bench run on the stand-in reader has the part in `run.mcap`; with no reader
   the run and its `report.json` are as before.
4. Test, in `libs/runner/tests`: the real host service starts a stand-in reader (the registration's
   temporary `reader` switch and the fake it started are gone,
   `libs/simhost/src/outpost_host/reader.py:9`
   and ADR-0042's amendment of 2026-12-22; the stopped branch's test used the sensor catalog's
   `fake` driver, and **that this still starts is not verified**, so the build names the device
   before it relies on it); a goal run
   ends with the reader's topics in the official run's MCAP and in its `parts`; a recording with a
   non-sensor topic is refused; a held controller refuses the goal (if Q2 is refuse).
5. **Test that the referee's own control connection is not counted in `truth_connections`:** with
   the controller held, the run's `truth_connections` is 0 and the navigator's own connection to
   the control address, made by a stand-in, is counted as 1.
6. Q1's option A in `libs/simhost/src/outpost_host/reader.py`, if chosen.
7. **The part's program name is not H1's.** `runfile.sensors.part_entry` writes
   `program: "outpost-sensor"` for every recording (`libs/runfile/src/runfile/sensors.py:100`),
   which misdescribes a perception process's part. RFC-0052 section 2.1 (required changes 1 to 4)
   gives that change, the schema and the stream to the computer vision session: `part_entry` reads
   `program` from the recording's metadata (`reader.program`), defaulting to `outpost-sensor`. H1
   depends on it and does not build it.

**Q7a. The viewers' reading of `/perception/calls`.** A viewer lists a `/<sensor>/<stream>` as a
sensor (RFC-0052 section 2.1, second bullet; ADR-0042 decision 8's table). Whether the Workshop and
the Observatory show it as calls or ignore it is theirs and the computer vision session's; H1
changes neither. Listed so it is not lost.

**Q21. One perception recording per goal, or one file for the process's life? Answered: per goal**
(per official run, 1.3a). The merge already
cuts a recording by the run's windows: a record before the first window or outside one is dropped
and counted (`outside`, `libs/runfile/src/runfile/truthcopy.py:336-346`, `_part_head`). So either
works. **Per goal** (the referee's `record.start` and `record.stop` at each goal, as for a reader):
one file per run, no cutting, the same hand-off as a reader. **One file for the process's life**:
the file is cut per window at merge, but a sensor is merged once per run (`part_entry`), the file
grows without end, and a goal's part would hold records of other goals' windows only as `outside`
counts. It needs the perception process to answer `record.start` and `record.stop` (Q6,
answered).

**Q22. Who writes the recording's metadata? Answered: the perception process.** `part_entry`
needs `outpost.recording` metadata with
`sensor`, `reader.version` and the program name. Today the writer is in `libs/sensor`. Options:
the writer moves into `libs/runfile` (both programs import it); or the perception process writes
its file itself and its own metadata. The operator's word was "with `runfile.mcapio`"; read the
code, the class that writes an official run is `mcapio.Recorder` (`mcapio.py:116`), not a part's
writer, so **the writer is the `mcap` library's with `runfile.schemas`** (the `outpost.ModelCall`
schema), and a test that `PartFollower` (`mcapio.py:520`) reads a half-written perception file
holds it (3.5). Recommended and chosen: the second, since the perception process may not
import `outpost_sensor` (RFC-0052 section 7) and a move of
`libs/sensor`'s writer is that session's change. RFC-0052 section 2.1 (required change 4)
recommends the same, with a test holding the keys equal to the recorder's. The program name is
the computer vision session's step (1.4, step 7).

### 1.5 Rule 5: before and after

The change can move a robot's behaviour only through the extra connection and a run that now
refuses. **Before:** the existing sensor-recording tests and the official run's digests in
`test_part_merge.py`, taken before the change; one batch course run (`outpost-runner challenge` on
each of the NXT and the EV3) and one `bench run` on a robot with no reader. **After:** the same
tests, the same course run and bench run (the bench's `run.mcap` and `report.json` unchanged), and
the same core-path run on a robot with no reader (`make test-core-path ROBOT=nxt-shooterbot
ENV=mujoco`, `ROBOT=ev3-base`,
`ROBOT=duck ENV=pollen`): the run must be byte for byte what it was, because nothing here runs
without a reader. A second run, with a stand-in reader attached (1.4 step 4), shows the reader's
records in the official run, placed by the navigator's clock.

### 1.6 Not verified

- The stopped branch's test is red; no part of the design has run to green.
- Whether the referee as controller conflicts with the Workshop's use of the controller in a real
  session is not measured.
- The merge's behaviour with a recording longer than 300 s, with two readers, and with a part
  that spans several windows of a shared copy, is not tested (one reader per robot is all that
  is built).
- Whether `mcapio.Recorder` can take a part's records at their clock (the bench's merge) is not
  read; 1.3a says only that the merge is shared.
- The control seam's behaviour when the referee dies while holding the controller (the connection
  drops; the reader releases it) is read from `control.py`, not run.
- The referee holds **two controllers per goal** (the reader and the perception process): a goal
  is refused if either is `held`; neither case has run.

## 2. The navigator's environment is an allowlist, with a canary test

### 2.1 What is true today

- A navigator is started with `navigator_env()`
(`libs/runner/src/outpost_runner/remote.py:119-121`):
  the whole environment of the starter, less four names in `NOT_INHERITED`
  (`remote.py:116`): `OUTPOST_INSTALLATION`, `OUTPOST_TRUTH_TOKEN`, `OUTPOST_HOST_TOKEN`,
  `OUTPOST_SENSOR_TOKEN`; plus `OUTPOST_EXIT_WITH_PARENT` (`runfile/parentwatch.py:15`, read at
  `:23`). It is called at `navapi.py:365` (the navigator API's process) and `remote.py:277` (a
  batch course's payload).
- **A denylist misses the next variable.** An API key for a model (`GEMINI_API_KEY`,
  `OPENAI_API_KEY`) set in the starter's environment today reaches every navigator.
- The host service's programs inherit its environment: `start_daemon` passes
  `{**lock.child_env(), **env}` (`libs/simhost/src/outpost_host/drivers.py:55-56`), the service's
  whole environment less the lock's `HELD` name, plus the caller's dict (the face adds
  `OUTPOST_INSTALLATION`, `libs/simhost/src/outpost_host/face.py:71-72`). Part 3 adds a replace
  mode for the perception process.
- A second denylist exists for programs the evaluation starts: `program_env` drops four names
  (`libs/runner/src/outpost_runner/privatehost.py:75-77`).
- **Names a navigator reads, from the code** (the grep of `os.environ` and `getenv` under
  `libs/navcore`, `libs/runfile` and `robots/*/src`): `OUTPOST_EXIT_WITH_PARENT`;
  `OUTPOST_SITES` (`robots/duck/src/duck/robot.py:15`, reached by
  `robots/duck/src/duck/payload.py:16`,
  the duck navigator's memory between runs: if it is dropped the default is a folder in the
  repository, not the operator's); `OUTPOST_SCRATCH` (`libs/runfile/src/runfile/scratch.py:16`, read
  at `:45`). **Unconfirmed for `OUTPOST_SCRATCH`:** the grep found callers only in the runner's
  `privatehost.py` and `evaluation_run.py`, no navigator code. The NXT's brick program also reads
  `OUTPOST_GATE_DATA`, `OUTPOST_DATA_OWNER` and `OUTPOST_FAKE_RANGE_CM`
  (`robots/nxt-shooterbot/src/outpost_brick/config.py:12`, `recorder.py:37`, `robot.py:402`), which
  is a brick program, not a navigator (confirm).
- The names the interpreter and the operating system need (`PATH`, `HOME`, `USER`, `LOGNAME`,
  `LANG`, `LC_*`, `TZ`, `TERM`, `TMPDIR`/`TEMP`/`TMP`, `PYTHON*`, `VIRTUAL_ENV`, `UV_*`, `XDG_*`,
  `LD_LIBRARY_PATH`, the thread counts of OpenMP, OpenBLAS and MKL) are **a guess**, to be
  confirmed by running the navigator tests under the allowlist (step 3).
- A red canary test exists, untracked, in another worktree
  (`.claude/worktrees/agent-ac363e00da6b1f72d/libs/runner/tests/test_navigator_env.py`): it sets a
  canary in every secret name and pattern, and fails today.

### 2.2 Design

`navigator_env()` becomes an **allowlist**: a name is inherited only if it is on a list, and a
secret pattern removes it even if it is.

1. **Exact names and prefixes.** A table in `remote.py`, one entry each with a reason, replacing
   `NOT_INHERITED`. Exact names for the interpreter and the system; the prefixes `LC_`, `PYTHON`,
   `UV_`, `XDG_` as the only prefix rules.
2. **`OUTPOST_*` listed one by one.** No `OUTPOST_` prefix rule: a new `OUTPOST_` variable is a
   secret or a path until someone says otherwise. The list starts with `OUTPOST_EXIT_WITH_PARENT`
   (set by the starter, not inherited) and whatever the confirmation run shows is read
   (`OUTPOST_SITES`, `OUTPOST_SCRATCH`).
3. **A secret pattern outranks the allowlist**, case-insensitive, on the name: `KEY`, `TOKEN`,
   `SECRET`, `PASSW`, `CREDENTIAL`, `COOKIE`, `AUTH`. `UV_PUBLISH_TOKEN` is on an allowed prefix
   and is refused. (The pattern is broad on purpose; a legitimate name it hits is added to the
   list's exceptions with a reason, not by loosening the pattern.)
4. **A value with URL credentials is refused**, whatever the name: `scheme://user:password@host`
   (`UV_INDEX_URL` with a password).
5. **The removed names are logged** (names only, never values), once per start, in the navigator's
   `payload.log` or the referee's log (Q11).
6. **`navigator_env()` itself drops `OUTPOST_MODELGATE_*`** (the gateway's key-file variables and
   any other name of that prefix), by name and by prefix, in the function and not only in a test:
   the allowlist has no `OUTPOST_MODELGATE_` entry, and the secret pattern removes the key-file
   names as well. The canary test then checks the function's answer, so a later edit that adds a
   prefix rule fails it.
7. **The canary test** (`libs/runner/tests/test_navigator_env.py`, from the untracked file) is the
   gate; its `LEGITIMATE` list is a starting point, cut by the confirmation run (2.4, step 3) to the
   names a navigator is shown to read. The test asserts: every secret name and pattern set to a
   canary is absent; every legitimate name is present;
   `OUTPOST_EXIT_WITH_PARENT` is the starter's pid; a child started with the result holds no
   secret name. The gateway's key-file variables (`OUTPOST_MODELGATE_KEY_FILE_<SEGMENT>`,
   RFC-0052 section 3) are one more row in it: they contain `KEY`, so the secret pattern already
   removes them, and the test asserts it by name. RFC-0052 section 3 notes that the names end in
   the segment (`_VISION`), not in `_KEY` or `_TOKEN`, so a suffix guard would miss them; the
   pattern above matches `KEY` anywhere in a name, and point 6 drops the prefix by name as well.

### 2.3 Options and the operator's questions

**Q8. `PYTHONPATH` and `LD_LIBRARY_PATH` at all?** They are how an environment loads other code and
native libraries. Today `privatehost.program_env` removes `PYTHONPATH`, `VIRTUAL_ENV` and
`UV_PROJECT_ENVIRONMENT` for programs the evaluation starts, so a navigator in an evaluation
already runs without the first. Recommended: neither is allowlisted until the confirmation run shows
a navigator that fails without it, and then that one name is added with its reason.

**Q9. `OUTPOST_SITES`, per robot.** It is the duck's, read at import by `duck.robot`. Options: the
allowlist is one list for every navigator (recommended: simple; the duck's variable is passed to
the LEGO navigators, which do not read it); or each robot's registration names the variables its
navigator reads (precise; a new registration field and a rule 1 decision). Dropping it silently
moves the duck's sites memory into the repository, which is why the confirmation run matters.

**Q10. `OUTPOST_SCRATCH` and `TMPDIR`.** Recommended: `TMPDIR`, `TEMP` and `TMP` pass (the global
rules put temp files under the scratchpad, and a navigator's working files follow `TMPDIR`);
`OUTPOST_SCRATCH` is listed only if the confirmation run shows a navigator reads it.

**Q11. Log the removed names?** Recommended: yes, names only, once per start. It makes a missing
variable a visible refusal and not a mystery. The cost is a line in every log.

**Q12. Fix `privatehost.py:77` in the same change?** It is a second denylist for the programs an
evaluation starts, with the same flaw. Answered: yes, one change, one rule, using the same
function. **This changes the evaluation host's environment, which is a change to a gate** (an
evaluation's programs now start with an allowlist); the operator's answer to Q12 is the go for
that change (AGENTS.md section 1a), and no other gate changes with it.

### 2.4 Build steps

1. Move the red canary test into `libs/runner/tests/` (it runs red).
2. The allowlist, the secret pattern, the URL-credential check and the log line in `remote.py`;
   `navigator_env()` returns the same shape. **The allowlist function itself lives in `runfile`**
   (a module beside `parentwatch.py`), and `remote.py` imports it, because the host service's
   replace-env mode (3.3) builds the perception process's environment from the same function and
   `outpost_host` imports nothing of the runner; the canary test calls it from `runfile`.
3. **Confirm the guessed names** (changed by the operator on 2026-12-25, after the stream 2
   review; the six core-path runs before and after are dropped): a **static test** in CI that
   every name read by `os.environ` or `getenv` under `libs/navcore`, `libs/runfile` and
   `robots/*/src` is on the allowlist or excluded with a reason, which is what answers "did a
   dropped variable change a navigator"; then `make test-runner-sim`, one short duck run
   (`make test-core-path ROBOT=duck ENV=pollen` on one scenario) and `make test-evaluation` for
   the NXT and the duck, the only path that runs `privatehost.program_env` (Q12). Read
   `payload.log` for a missing variable and add the names found with a reason.
4. The canary test green and listed in `LIBS_TESTS` (`Makefile:102`), so it runs in CI;
   `make check-boundaries`. Mission Control's test copy of the denylist
   (`apps/mission-control/tests/corepath.py:153-156`, `program_env`) uses the same function: Q12's
   one rule.
5. Update the documents that name `NOT_INHERITED`: `docs/architecture.md:105`,
   `docs/adr/ADR-0042-one-sensor-viewer.md:616`,
   `docs/rfc/RFC-0044-simulator-and-real-values.md:70`,
   `libs/sensor/src/outpost_sensor/entrance.py:14` (a docstring in the other session's library:
   a request to them),
   `libs/runner/tests/test_models_folder.py:3`. Five work-in-progress notes name it too
   (`docs/wip/NAVIGATOR-V2-PLAN.md:332`, `VIEWER-PLATFORM-PLAN.md:513,520,706,740,788`,
   `RFC-0044-PLAN.md:517`, `RFC-0044-REVIEW-2026-12-11.md:21`, `PHASE5-STEP1-DESIGN.md:239`, the
   last as `navigator_env`). Only `NAVIGATOR-V2-PLAN.md` is a live plan and is updated; the others
   record a past state and are left, with a grep to confirm none claims the denylist is current.
6. Q12: `privatehost.py:75-77` uses the same function (Q12, answered yes).

### 2.5 Rule 5: before and after

This is the part most likely to move a robot's behaviour without a trace: a navigator that read a
dropped variable falls back to a default. **Before and after:** a core-path run per robot on the
current `main` and on the allowlist, plus a **diff of the names dropped** (the log of Q11). A
full evaluation (RFC-0045 passes, `outpost-runner evaluation compare`, RFC-0051's comparison, pair
by pair) is run **only if a dropped name is found to be read** by a navigator; any difference is
opened run by run before the change lands. `payload.log` of every run is read for a
missing-variable line.

### 2.6 Not covered, not verified

- **Not covered:** a navigator running as the same user can read `/proc/<pid>/environ` of its
  starter and of the host service; a file under `HOME` (a key file, `~/.config`) is readable. The
  allowlist stops accidents, not code the operator's user runs. `privatehost.py:77`'s own denylist
  is Q12.
- **Not verified:** the interpreter and system names are a guess. `OUTPOST_SCRATCH` is
  unconfirmed. No run under an allowlist has been made; the canary file is red today and was read,
  not run, for this RFC. Whether `uv run` in a navigator's command needs `HOME` and `XDG_*`
  beyond those listed is not known.

## 3. The perception process

The process's behaviour toward the model (the request and answer, the key file, the call record)
is RFC-0052 sections 1, 3 and 2; its place beside the runner and the host service is this part.
The gateway's own description of it is RFC-0052 section 6.

### 3.1 Design

- **A host-service program, beside `outpost-runner face`**
  (`libs/runner/src/outpost_runner/face.py:1-10`): started by the host service with
  `start_daemon` (`libs/simhost/src/outpost_host/drivers.py:51`), after the face and before the
  referee, with its pid file and log in the entry's folder, adopted after a service restart as
  the face is (`libs/simhost/src/outpost_host/face.py`). Package `outpost_perception`,
  `apps/perception` (RFC-0052 section 6).
- **A sibling of the navigator, not its child.** `truth_connections` counts the connections of
  one process id (`remote.py:124-150`, called at `navapi.py:172` with the navigator's pid). A
  model call made from inside the navigator's process would be invisible to that count, and a
  child's connections are not counted under the parent's pid.
- **Three sockets in all, and the navigator is handed two** (Q13, answered: option A). The face
  keeps the navigator's camera socket (`--camera`, detections only); the face serves a third,
  **perception-only image socket** (Q15); the perception process serves a **second
  navigator-facing socket**, the perception seam (3.2), which the navigator is handed as
  `--perception` (3.4). The navigator never gets the image socket.
- **Its own control address, the same record commands** (Q6, answered). It answers `hello`,
  `controller.acquire`, `controller.release`, `record.start` and `record.stop` on a loopback TCP
  port, as a reader does, so the referee records it with the same client (1.2). Its row key is
  `perception`, not `sensors` (3.3, why).
- **Prompts and constraints come from the goal and the profile, never the scene file.** A
  keep-out zone read from the scene would leak the truth to the model and the navigator
  (ADR-0022, `FORBIDDEN_MODULES`).
- **It never imports `outpost_runner` or `outpost_host`** and never reads the truth; its frames
  come from the image socket (part 4).
- **Simulator only** (ADR-0028 decision 6): a goal that needs it cannot meet `sim_first`
  (ADR-0027 decision 5), because the simulator rehearsal that real runs require would be a run
  with a model a real robot may not use. It refuses a frame whose `origin` is not `sim`
  (ADR-0028 decision 6; a `recorded` frame also needs `people_checked`, RFC-0052 section 1).
  Mission Control must refuse a real goal whose robot declares a perception interface, and say
  why. The refusal's place is `goals.py` beside the other `validate` refusals
  (`apps/mission-control/src/mission_control/goals.py:42-49` for the recogniser gates).
- **The rehearsal rule.** The rehearsal matches a simulator run without looking at the model
  (`apps/mission-control/src/mission_control/core.py:944-966`), so a run with a remote model would
  count as a rehearsal of a real run that cannot use it. **Proposed rule:** a twin's simulator
  run rehearses only if the twin's `sim` profile names no remote model, checked inside
  `_rehearsal` from the robot's capabilities, with no new column in `goal_runs`. Recommended; it
  is also in the amendment's runner section (part 6).

### 3.2 The perception seam: the navigator-facing socket

The navigator reaches the model's detections through a seam of its own, **the perception
seam**, so that the camera seam (seam 7) keeps its shape. It is newline JSON-RPC 2.0 on a Unix
socket, as seam 7 is (`libs/runner/src/outpost_runner/camera.py`). It has its own version,
`PERCEPTION_CONTRACT`, an integer, 1 here, defined once in `runfile` beside `cameracontract.py`
and held by one check function, as seam 7 is (`check_face`).

| Method | Params | Result |
| --- | --- | --- |
| `hello` | none | `{name: "outpost-perception", version, contract: 1, labels}`: `labels` is the vocabulary the process can be asked for, from the profile (7: C2's gate reads it) |
| `perception.info` | none | `{period_s, range_m}`: how often an answer is fresh and the farthest range the depth gives, from the profile |
| `perception.detect` | none | `{wall_ns, status, reason?, detections}` |

- **`status` is `"answer"` or `"unavailable"`.** With `"answer"`, `detections` is a list that may
  be empty, and empty means the model saw none of the labels. With `"unavailable"`, `reason` is
  present, `detections` is `[]`, and **the navigator must read it as "no information", never as
  "nothing there"**. This is the camera seam's rule applied where the model can time out.
- **The mapping from the gateway.** Every gateway `no_answer` (`timeout`, `over_budget`,
  `parse_failure`, `cache_miss`, `refused`, `unavailable`, `goal_ended`, RFC-0052 section 1.1)
  becomes `status: "unavailable"` with `reason` set to the gateway's reason; a frame the image
  socket could not give (the face's own `unavailable`, 4.2) is `unavailable` with reason
  `no_frame`. A navigator needs no list of reasons: any `unavailable` is the same state.
- **A detection has exactly seam 7's keys** (`DETECTION_KEYS`, `cameracontract.py:13`):
  `kind, x, y, radius, z0, z1, range_m, confidence, source`. The process converts the model's
  pixel point to a robot-relative disc with the depth and the profile's camera mount, and sets
  `source` to `perception:<model alias>`. A key beyond the nine raises `TypeError` in
  `Detection(**d)` (`libs/navcore/src/navcore/camera.py:24`; the class is
  `libs/worldmodel/src/worldmodel/semantic_map.py:33`), so nothing is added to a detection; what
  more a navigator needs rides in `Detection.evidence`, which the class already has
  (`semantic_map.py:48`) and the contract check does not constrain.
- **Counting.** This socket is Unix, and `truth_connections` reads TCP only (3.3); the isolation
  rests on the unknown-method test (3.4) and on the socket's owner and folder mode.
- **What the navigator does with `unavailable`** (keep the last estimate, slow, or stop) is C2's
  design (part 7), not this seam's. **C2 is blocked on the navigator's client** (a
  `PerceptionClient` beside `CameraClient`), which this RFC does not write.

### 3.3 The environment, the host service and the count

**Its environment is a replacement, not a merge (H1).** `start_daemon` does not replace the
environment: it passes `{**lock.child_env(), **(env or {})}` (`drivers.py:55-56`), and
`child_env` is this process's whole environment less the lock's `HELD` name
(`libs/simhost/src/outpost_host/lock.py:87-89`). So the host service's own environment, with its
truth token, `OUTPOST_HOST_TOKEN` and installation path, reaches every program it starts today,
the face included. For the perception process:

- **A replace-env mode in simhost**: `start_daemon(..., replace_env=True)` passes only the
  dict it is given. The face and the reader keep the merge until they are changed on their own
  merits.
- **The dict** is built by the allowlist function of part 2 (the interpreter's and the system's
  names) plus the one key-file variable of the segment the process uses (vision, for the
  LEGO robots' C2). Because `outpost_host` imports nothing of the runner, the allowlist function
  lives in `runfile` and both import it (part 2 build step).
- **Where the host service gets the path:** from its own environment, where the operator who
  starts the service sets `OUTPOST_MODELGATE_KEY_FILE_VISION` (RFC-0052 section 3). The service
  reads that one name and passes it, and no other `OUTPOST_MODELGATE_*` name; the other
  segments' key files (the language proxy's) never reach this process.
- **No `OUTPOST_INSTALLATION`:** the process is given its profile path and the face's image
  socket as arguments, as the navigator is given its profile (`remote.py:112-116`).
- **The test** reads `/proc/<pid>/environ` of the running process and fails on the four names the
  navigator's denylist holds today (`OUTPOST_INSTALLATION`, `OUTPOST_TRUTH_TOKEN`,
  `OUTPOST_HOST_TOKEN`, `OUTPOST_SENSOR_TOKEN`) and on every key-file name of another segment
  (`OUTPOST_MODELGATE_KEY_FILE_LANGUAGE`, `_PLANNING`).

**What the runner counts.** `_count_route` (`navapi.py:166-172`) takes the navigator's pid and
sums its connections to each route (the truth's address, the referee's own port and
`reader_routes`), keeps the largest sum as `route["max"]`, and expects 0. `truth_connections`
(`remote.py:124-150`) matches **TCP ports only**, in the kernel's `net/tcp` and `net/tcp6`
tables (or `lsof`). So:

- The addresses counted are the perception process's **control and recordings TCP ports**, from
  its `perception` row (3.3 below), added to the routes by a `hostsession` function beside
  `reader_routes` (`hostsession.py:57`, which reads `sensors` only).
- **Both Unix sockets are not counted:** the perception seam and the image socket, as the face's
  camera socket is not today. Isolation rests on the unknown-method test (3.4) and on the
  sockets' owner and folder mode, not on the count.
- **A second count**, the perception process's own connections to the truth's address (a model
  process that held one would defeat the sibling design), is a new `runner.json` field and a
  build step (3.5); `_count_route` does not do it. The runner learns the pid from the pid file
  `start_daemon` writes (`<name>.pid`) or from the row.

**The host service's changes (`libs/simhost/src/outpost_host/service.py`, M4).** A perception
program is a new kind of entry beside the face and the reader, and each of these places changes:

| Place | Now | Change |
| --- | --- | --- |
| `Slot` (165-167) | holds `face` and `sensors` | a `perception` field |
| the row (315) | `face`, `sensors` | a `perception` key: `{socket, control, recordings, recordings_dir, pid?}` or `{state: "failed", reason}`; **a key of its own**, because `hostsession.reader_control` picks the one reader of `sensors` and takes none when there are two |
| `up.json` (474-475) | `reader`, `face` | a `perception` record, so a restarted service can adopt it |
| stop (498-506) | stops the face, then the reader | stops the perception process first |
| adopt (637-655) | adopts the reader and the face by their records | adopts the perception process, and counts it in `gone` when it does not answer |
| start order (537-548) | reader (a failure leaves the robot up, :540), then face (a failure fails `up`) | the perception process after the face and before the referee |

- **A perception failure does not fail `up`** (recommended), like the reader's (:540) and unlike
  the face's: the robot is up, the row says `state: "failed"`, and **a goal whose profile names the
  perception plugin is refused** while it says so, never run without it.
- **A `real` entry returns None**, as `Face.start` does: no perception process for a real robot
  (ADR-0028 decision 6).
- **Two controllers per goal.** The referee records the reader and the perception process, each
  over its own control address (1.4 step 2), so the control seam's `held` refusal can come from
  either.

### 3.4 The navigator's launch argument and the contract 1.13 (M1)

The navigator is started with `--camera <socket>` (`navapi.py:358`, `remote.py:272`) and no
argument for a second seam. **`--perception <socket>` is a launch argument, not a field of the
schema**, and the 1.13 minor of `libs/runner/CONTRACT.md` documents it (a minor "adds and never
changes", its line 132). The runner gives it only to a robot whose profile names a perception
plugin and whose `perception` row has a socket. A plugin setting was rejected: a socket path is a
runtime address, not a robot value (AGENTS.md rule 1).

- **The parsers refuse an unknown flag today.** `argparse` in `robots/duck/src/duck/payload.py:57`,
  `robots/duck/src/duck/nav/server.py:89` and `libs/navcore/src/navcore/generic_payload.py:96-100`
  (which refuses `--camera` explicitly: "this robot has no camera") exit on `--perception`. Each
  accepts it (the generic payload refuses it for a robot with no perception plugin, as it does
  `--camera`).
- **`speaks(hello, "1.13")` cannot gate a launch flag.** The runner reads `hello` after the
  process has started (`navapi.py:366-368`, `remote.py:283`), so an old navigator handed
  `--perception` has already died of its parser. The failure must be clear: the runner's
  `PayloadError` ("the payload ended before it answered", `remote.py`) names the log; the test
  below makes it say that the navigator does not take `--perception`.
- **Files that carry the 1.12 literal and move with the minor:**
  `libs/runfile/src/runfile/navcontract.py:6` (`CONTRACT`), `libs/runner/CONTRACT.md:3` and `:135`
  (the schema file's name), `libs/runfile/src/runfile/navschema.py:24`, `:196` and `:203`, with
  `libs/runfile/tests/test_navschema.py:16-17`; the test literals `"1.12"` in
  `libs/navcore/tests/test_generic.py:29`, `test_hello_senses.py:50` and `:64`, and
  `test_prior_goal.py:276`; and `make navigator-schema`, which rewrites
  `schemas/navigator-api-<contract>.json` (a version renames it; `make test-libs` fails while the
  file differs).
- **The tests:** (1) connect to every socket the navigator is handed (the face's camera socket and
  the perception seam) and assert each answers no image method (an unknown-method error), and
  that the image socket's path is in neither the navigator's command line nor its environment;
  (2) an old navigator with a perception profile fails to start, with the message above;
  (3) a robot with no perception plugin is started exactly as today (the command line is
  unchanged, byte for byte).

**Q13, answered:** option A, two navigator-facing sockets. (Option B, one socket with a proxy,
was recommended and not chosen.)

**Q27. A call in flight when `record.stop` arrives. Answered:** the perception process writes a
`no_answer` call record with the reason **`goal_ended`** for the call in flight and stops at once
(the alternative, waiting for the call's timeout of 20 to 45 s, RFC-0052 section 5, would delay
`GoalWatch.finish` and hold the controller). `goal_ended` is the seventh `no_answer` reason of
RFC-0052 section 1.1.

**Q29. Where does a `goal_ended` record fall in the run? Answered: extend the window** (option
(b), as recommended). The record's log time is its
completion time (RFC-0052 section 2.1), which is the stop. The merge cuts a part record after a
closed window as `outside` (`libs/runfile/src/runfile/truthcopy.py:336-346`, `_part_head`), and
the window closes at the navigator's last record, which comes before the referee stops the
recording. So the record may be cut, and an abandoned request may still be billed with no line
in the run. Options: **(a)** accept the cut and say it (the call is in the proxy's ledger when
it goes through the proxy; a perception call that goes direct has no other line); **(b)** extend
the window of a part to the copy's finish, a `libs/runfile` change; **(c)** write goal_ended
records to `runner.json` as well. **Chosen: (b):** the window of a part is extended to the copy's
finish (a `libs/runfile` change, in H1's change set), and the test of 3.5 step 6 holds it.

### 3.5 Build steps

1. `scripts/check_boundaries.py`: the rows of RFC-0052 section 7 for the perception unit (the
   computer vision session owns the rows and sends them for review first, RFC-0052 section 11).
2. `apps/perception`, a program with `serve`, the control seam of a reader (Q6), the perception
   seam (3.2), and the gateway client (the request and answer of RFC-0052 section 1; it writes
   the call record of section 2 as a part of its own: sensor name `perception`, its own
   program name in the metadata, 1.4 step 7).
3. The recording file is written with the **MCAP writer and `runfile.schemas`** (the
   `outpost.ModelCall` schema), not `runfile.mcapio.Recorder`, which writes an official run
   (`mcapio.py:116`); a test that `PartFollower` (`mcapio.py:520`) reads a half-written
   perception file, as it reads a reader's (it tolerates a file with no footer).
4. The host service: replace-env mode in `start_daemon`, the perception program (start, adopt,
   stop) and every place of the table in 3.3.
5. The runner: the `perception` row's addresses in the counted routes, the second count (3.3),
   and `--perception` in both command builders (3.4).
6. **Tests.** A stand-in model returns a fixed answer; the navigator reads it through the seam;
   `truth_connections` 0; the environment test of 3.3; the sockets' unknown-method test of 3.4;
   a call in flight at `record.stop` lands in `/perception/calls` with `late` and `outside` both
   0 (Q29), and the record's reason is `goal_ended`; a perception failure leaves the robot up and
   refuses the goal; the second count counts a connection the process makes.

### 3.6 Rule 5: before and after

No robot declares a perception interface today, so nothing moves until one does. A robot that
does is a new arm: before is the same goals on the navigator's own recognisers (or `sim_camera`,
`libs/runner/src/outpost_runner/sim_camera.py`); after is the perception arm, compared pair by
pair (RFC-0045, RFC-0051). **The navigators' parsers change for every robot** (3.4), so each
robot's core-path run is compared before and after the parser change as well (the command line is
unchanged without a perception plugin). A closed-loop run with a model is recorded live and is
never a promotion (part 6).

### 3.7 Not verified

Nothing here has run. Whether a model's latency (seconds) fits a navigator's camera period
(`camera.info`'s `period_s`) is not measured. Whether the host service's start order
(perception, then referee) holds after an adopt is read from the face's code, not run. The
perception seam's methods are a proposal of this RFC; the navigator's client and C2's use of
`unavailable` are not designed.

## 4. CAMERA_CONTRACT 2: an image and its depth

### 4.1 What is true today

- The camera seam (seam 7) has `hello`, `camera.info` and `camera.detect`
  (`libs/runfile/src/runfile/cameracontract.py:11`, `CAMERA_CONTRACT = 1`). A detection is exactly
  `kind, x, y, radius, z0, z1, range_m, confidence, source` (`DETECTION_KEYS`, line 13; the check
  at `:51-52` refuses any other key set).
- **A navigator refuses a face on another version** (`cameracontract.py:28-29`;
  `libs/navcore/src/navcore/camera.py:18-20`). `CameraClient.detect` builds
  `Detection(**d)` for each entry of `["detections"]` (`camera.py:24`), so a key beyond the nine
  raises `TypeError`.
- **The real face answers `detections: []` for a stale or missing frame**
  (`libs/sensor/src/outpost_sensor/face.py:140-147`). Today an empty list means both "nothing
  there" and "no frame".
- **The simulator's camera returns detections from the truth pose**, not an image
  (`libs/runner/src/outpost_runner/sim_camera.py:74`, `source` "sim_camera" at `:92`), and
  serves them from `CameraServer` (`libs/runner/src/outpost_runner/camera.py:45-50`).
- **The duck's camera is the only simulated one.** See 4.4: the LEGO robots have none.
- The sensor reader keeps a byte-equal copy of the contract
  (`libs/sensor/src/outpost_sensor/cameracontract.py`, held equal by
  `libs/sensor/tests/test_cameracontract_copy.py`).
- RFC-0039 section 2.2 puts the LEGO robots' cameras at the front, tilted down, rendered in MuJoCo
  from a camera at the mount; **nothing renders them yet** (4.4). Whether Pollen's simulator
  renders a frame is **unknown**.

### 4.2 Design

- **An image method, `camera.image`, on a new image socket** that the face serves and only the
  perception process holds (Q15, answered). It returns the frame, its depth and the intrinsics
  (4.3). **`camera.info` and `camera.detect` are unchanged**, and so is the seam-7 socket the
  navigator is handed.
- **`unavailable` lives in the image method and in the perception seam (3.2) only.** A face that
  times out, has no frame or cannot render answers `camera.image` with
  `{status: "unavailable", reason}`, never an empty frame. `camera.detect` keeps its answer:
  the real face still answers `detections: []` for a stale frame
  (`face.py:140-147`), and `CameraClient.detect` indexes `["detections"]`, so a new state there
  would break every navigator. This follows the reviewer's recommendation and keeps the camera
  seam's navigators untouched. `check_face` tests the image method's two answers.
- **The frame carries `captured_at_ns` and `origin`**, which RFC-0052 section 1 defines
  (`captured_at_ns` is echoed in the answer so a late answer pairs with the state at capture;
  `origin` is `sim`, `recorded` or `real`). The face stamps the capture time. **The perception
  process refuses every origin but `sim`** (ADR-0028 decision 6); a `recorded` frame would also
  need `people_checked` (RFC-0052 section 1), and a `real` one is the Workshop's use, not this
  process's.
- **The renderer is truth-side**: in MuJoCo, a camera at the mount (RFC-0039 section 2.2), in
  the face's process, because the render needs the simulator's world; and **the render path has no
  overlays**. The image is the camera's own view. It is not drawn by the Observatory's overlay
  engine (`apps/observatory/src/observatory/video/engines/overlay.py:126-129` draws wedges,
  object boxes and labels from the truth); a model that saw those would be handed the truth.
- **The depth carries the impairment** (Q23, answered): the image method applies the profile's
  depth impairment and says so in the frame (4.3). The face does not hold the preset today (the
  referee reads it at `navapi.py:123`, `impairment_in_force`); how it reaches the face is a build
  step.
- **The contract goes to version 2** (Q14, answered: bump). RFC-0052 leaves the version to this
  RFC (its section 9, item 2, and open question 6). A `hello` of another value is refused, so
  every reader of 1 refuses a face on 2; 4.5 lists them. The schema and an amendment of ADR-0042
  decision 4 are part of the change.

### 4.3 The image method

On the image socket (newline JSON-RPC 2.0, Unix, perception-only). Its `hello` answers
`{name, version, contract: 2, methods: ["camera.image"]}`. The result keys are the **proposal of
this RFC**, to settle with the sensor owner; the frame's keys are RFC-0052 section 1's.

| Item | Value |
| --- | --- |
| Method, params | `camera.image`, none: the latest frame, at the size the profile's camera names (the face does not resize) |
| Answer | `{status: "answer", frame, depth, intrinsics}` or `{status: "unavailable", reason}` |
| `frame` | `{id, width, height, encoding, data, captured_at_ns, origin}`: `encoding` `"png"` or `"jpeg"`, `data` base64, `origin` `"sim"` here |
| `depth` | `{width, height, encoding: "uint16-mm", data, impairment}`: row-major, base64, **millimetres, 0 for no return**, the same size as the frame; `impairment` is `{applied: true, preset}` (Q23), so a reader knows whether the numbers are clean |
| `intrinsics` | `{fx, fy, cx, cy, width, height}`, in pixels. **They need new profile keys (rule 1):** the profile's `sensors.camera` holds `hfov_deg`, `range_m` and `period_s` (`INFO_KEYS`, `cameracontract.py:12`), so the frame's `width` and `height` and the focal lengths `fx` and `fy` (or the vertical field of view that gives them) are new keys, each with a value, a source and a `measured` note; `cx` and `cy` default to the image centre |
| Who enforces 1,024 px and 4 MB | **the gateway**: RFC-0052 refuses an image over the model's limit and never resizes. The profile's camera size must fit, or every call is `refused`; the face and the perception process do not resize |
| Depth's consumer | C2's range: the perception process turns a pixel into a robot-relative disc with it (3.2). Without depth, a detection has a bearing and no range, and C2 would have to drop `range_m` |
| `origin` other than `sim` | refused by the perception process (4.2) |

### 4.4 Two kinds of LEGO robot: vanilla and augmented

This RFC assumed a render that does not exist for the LEGO robots. The operator's answer to Q28
(2026-12-25) splits them: "LEGO will get my depth cameras mounted later. For now they are as they
are, so we will have vanilla LEGO and augmented LEGO; approach it like that."

- **Vanilla LEGO** is today's bodies with no camera. **No perception, no image method, and nothing
  in this part applies to it.** Its runs and its goals are as they are.
- **Augmented LEGO** is a body with a depth camera mounted: the OAK-D Lite or the D435f kit of
  [RFC-0039](RFC-0039-lego-sensor-kits.md) section 2.1, which makes "a body with a kit" a robot
  file and a profile variant in Mission Control (for example "EV3 + OAK-D"). It is the only LEGO
  robot that has perception.
- **What the augmented LEGO's simulated camera needs** (not built; the facts are read in code):
  - `libs/simhost/src/outpost_host/face.py` says a host kind with no camera socket (the LEGO
    kinds) has no face yet. The `mujoco` kind's `socket_of` gives `robot` and `depth` only
    (`libs/simhost/src/outpost_host/mujoco.py:147-150`), and `kinds.socket` (`kinds.py:109-112`)
    says the LEGO kinds have `robot` and `depth` sockets only.
  - `outpost-runner face` exits when the host has no camera socket or no truth
    (`libs/runner/src/outpost_runner/face.py:32-35`), and the face's truth gives a pose only
    (`CameraServer._truth`), not an image.
  - So it needs a `camera` socket name for the `mujoco` kind (`kinds.py`, `mujoco.py`,
    `host.py:65`, whose `SOCKETS` has `camera` but the kind does not map it); a `Face.start` that
    serves two sockets, the navigator's and the perception-only image socket; both in the
    `/environments` row and `up.json` (`service.py:315`, `:474`, `:642`), with the new socket
    names in `host.py` (for example `image` and `perception`, beside `camera`); and, in the gate
    program, a render through the **truth protocol**, since the render needs the simulator's
    world and only the truth side has it. That is a feature of its own.
- **Where it is designed.** With RFC-0039's sensor kits: a **named revision of RFC-0039, or its
  own RFC**, decided when that work starts. **RFC-0053's part 4 covers the contract (the image
  method of 4.3) and the duck's and the face's side**; the augmented LEGO's render must meet 4.3.

**Q28. The LEGO camera. Answered: two kinds of LEGO robot** (the operator's word above): vanilla
LEGO gets nothing from this RFC; the augmented LEGO's simulated camera is designed with
RFC-0039's sensor kits (a named revision of it, or its own RFC) when that work starts. **C1 and
C2 on LEGO run only on augmented LEGO and depend on that work** (part 7, section 8).

### 4.5 Options and the operator's questions

**Q14. The camera contract's version. Answered: bump to 2** (the operator's word, 2026-12-25;
the recommendation was an addition under 1). **Re-answered the same day, "Bump to 2 anyway",** after
the image method moved to its own socket, which had removed the reason to avoid a bump: the version
marks the change, so a reader of 1 refuses a face that has a method it does not know. A `hello` of
another value is refused
(`cameracontract.py:28`), so **every camera client and server moves together**, in one change
with no interim state (`docs/process.md`, rule 5). They are:

| Role | Where | Owner |
| --- | --- | --- |
| the contract and its check | `libs/runfile/src/runfile/cameracontract.py:11` (`CAMERA_CONTRACT`), re-exported by `runfile/navcontract.py:4` | robotics lab |
| the contract's byte-equal copy | `libs/sensor/src/outpost_sensor/cameracontract.py`, held equal by `libs/sensor/tests/test_cameracontract_copy.py` | computer vision |
| a server: the simulated face | `libs/runner/src/outpost_runner/camera.py:44` (`hello`), run by `outpost-runner face` and the referee | robotics lab |
| a server: the real face | `libs/sensor/src/outpost_sensor/face.py:23,137`, and its options `libs/sensor/src/outpost_sensor/cli.py:154-220`, `:315-316` (the image socket is a second socket option) | computer vision |
| the host service's reader argument list | `libs/simhost/src/outpost_host/reader.py` near `:189` (the real reader's argv: a second socket option) | robotics lab |
| a client: the host service's adopt check | `libs/simhost/src/outpost_host/face.py:26,40` | robotics lab |
| a client: the navigators | `libs/navcore/src/navcore/camera.py:10-20` (`CameraClient`); its caller `libs/navcore/src/navcore/navigator.py:1767` | robotics lab |
| the detection class | `libs/worldmodel/src/worldmodel/semantic_map.py:33` (`Detection`: unchanged, 3.2) | robotics lab |
| tests that name the version | `libs/runfile/tests/test_cameracontract.py`, `libs/sensor/tests/test_face.py`, `libs/simhost/tests/test_face.py` (`:187`, `:291`, `:307`, `:335`), `robots/duck/tests/test_camera_server.py`, `test_face_program.py` | both |
| documents that say contract 1 | `docs/adr/ADR-0042-one-sensor-viewer.md:34`, `:78`, `:268`, `:270`; `docs/rfc/RFC-0033-seams-and-standards.md:69`, `:93`; `docs/architecture.md:550`; `libs/runner/CONTRACT.md:410`; `libs/sensor/CONTRACT.md:1152` | robotics lab, the sensor one reviewed by the computer vision session |

**The Workshop is not on this list.** Its `CONTRACT = 1` (`apps/workshop/src/outpost_workshop/api.py:23`)
is the Workshop's own API contract, not the camera seam's, so the bump does not move it and the
Workshop's owner is not a gate. **The other session still reviews the `libs/sensor` rows.**

**The order, inside one change set:** (1) the contract module and its sensor copy, with the
equality test; (2) the two servers answer 2; (3) the clients accept 2 (`navcore`, the host
service's adopt check); (4) the tests; (5) the contract documents. The operator's deployed
services (Mission Control, the host service, the reader) must run both sides of the bump at the
same time; deploying is the operator's (AGENTS.md section 1).

**Q15. Who may call the image method? Answered: a perception-only socket.** The face's image
socket is held by the perception process only; the navigator is handed two other sockets (3.4);
the alternative, the same socket with a caller check, was not chosen.

**Q23. Does rendered depth carry the depth impairment? Answered: yes, impaired, and the frame says
so** (the `impairment` field of 4.3). The simulator's depth is degraded to a real sensor's noise
(`tof@` preset in the run's identity, `libs/runfile/src/runfile/build.py`); rule 1: the numbers are
the profile's.

### 4.6 Build steps

Q14's bump is **one atomic commit, written by this session**, so no client or server is left on 1
while another is on 2 (`docs/process.md`, rule 5). **It lands together with the first camera
server that serves `camera.image`** (the duck's face render or the augmented LEGO's, whichever
is built first), **not before**: a bump with no server of the new method would move every face and
client to 2 for nothing. Until then its tests use a **stub image face**, and the perception
process's tests use the same stub. The commit changes the rows of Q14's table: the
contract and its sensor copy with their tests; the real face's `hello` and its test
(`libs/sensor/src/outpost_sensor/face.py:137`, `test_face.py`); the two clients; the simulated face
(`hello`, the image method, `unavailable`); the host service's adopt check and its tests; the
duck's tests; and the documents of the table's last row.

1. The image method's check in `check_face` (and the byte-equal copy), the `unavailable` answer,
   and the tests for 4.3's table.
2. The simulated face's image method **for a host that has a camera and a truth-side render**;
   today that is no robot (4.4, Q28: the duck's face is the only simulated camera). The renderer
   needs the depth impairment preset (Q23).
3. **The real reader's image method is built by the other session after the commit**, against
   this part's socket spec; until it exists the real face answers `camera.image` with
   `unavailable`, never an empty frame. It serves the Workshop's use (`origin: real`), not the
   perception process's.
4. The contract documents and ADR-0042 decision 4's amendment.

### 4.7 Rule 5: before and after

The bump moves every camera client's and server's `hello`. **Before:** the tests listed under
Q14 and a core-path run per robot. **After:** the same, with no change in the run (`camera.detect`
is unchanged, so a navigator that never calls the image method sees the same answers); each robot's
core-path run (`ROBOT=nxt-shooterbot ENV=mujoco`, `ROBOT=ev3-base`, `ROBOT=duck ENV=pollen`) is
compared before and after.

### 4.8 Not verified

Pollen's simulator may not render a frame: the duck's perception stays out until it is checked.
No render has been made. The image method's keys, the depth's `uint16-mm` encoding and the
intrinsics are a proposal; whether the real readers' depth matches it is not checked. Depth's
range and noise are not specified here.

## 5. Mission Control's `LlmPlanner` moves onto the gateway

The planner's move has a first build step and two stages. **Step 0** is Mission Control's token
scopes (Q19, answered: now), built before anything else of this part. **Stage 1** is a passthrough:
the key, the budget and a ledger
line leave `planner.json` and Mission Control, behind a proxy, and the prompt stays in
`planner.py`. **Stage 2** is a typed segment, **`language.goals`** with its own key and budget (Q26,
answered; RFC-0052 section 1 and 12 name it so). `planning.propose` is a pose proposal for an arm,
not text to goals.

### 5.1 What is true today

- `LlmPlanner` (`libs/missions/src/missions/planner.py:100-130`) is an OpenAI-compatible chat
  client. It records nothing and has no budget. `load_planner` (`planner.py:132-143`) reads
  `planner.json` (`base_url`, `model`, `api_key_env` or `api_key_file`, `timeout_s`, default
  30 s, `planner.py:25`); `api_key_env` is read from the environment at `planner.py:140-141`, a
  second route for a key to a process. **After the move `planner.json` is
  `{base_url, model, timeout_s, token_file}`**: `timeout_s` stays a Mission Control setting, and
  `token_file` is the proxy's shared token (5.2b), not the gateway's key.
- **`plan()` returns specs with no provenance** (`planner.py:158-173`: `source`, `goals`,
  `dropped`), and `Core.plan` adds only `site` (`core.py:1160-1162`).
- It is wired into Mission Control: `core.py:79` (`self.planner`), `planning.py:13` (the import
  of `LlmPlanner`, `load_planner`).
- **Mission Control may not import the gateway.** `ALLOWED["mission_control"]` is `robotgate`,
  `runfile` and `missions` (`scripts/check_boundaries.py:95`).
- The operator decided the planner moves (Q12b).

### 5.2 Design and options

Mission Control reaches the gateway **by a process or by HTTP**, never by import:

| Option | What | Cost |
| --- | --- | --- |
| A (recommended) | `planner.json` is `{base_url, model, timeout_s, token_file}` and loses the key; `base_url` points at the proxy of 5.2b (RFC-0052 sections 2.2 and 12.1), which adds the key and appends the ledger line | Mission Control's code barely changes; the proxy is the gateway owner's to build, and Mission Control reaches it over HTTP |
| B | `libs/missions` calls a gateway command as a process and reads its JSON | no network listener; a process per call; the gateway's command is the interface |
| C | `libs/missions` imports the gateway | refused by `check_boundaries`; would need an exception, which AGENTS.md rule 3 forbids |

Whichever is chosen, `api_key_env` and `api_key_file` leave `planner.json` and `load_planner`.

### 5.2b The proxy

Agreed with the gateway's owner and written in RFC-0052 as sections 2.2 (the ledger) and 12.1
(the proposal). It is `libs/modelgate`'s, so its build is theirs; Mission Control's use of it is
this RFC's.

- **`modelgate serve`**: a process on the compose network (Q25), an OpenAI-compatible
  `chat/completions` endpoint. It
  holds the key (RFC-0052 section 3), enforces the cap through LiteLLM (section 5) and appends every
  call to an **append-only call ledger** in its state folder (section 2.2, MCAP with the `calls`
  stream). The ledger is not a run part.
- **`planner.json` is `{base_url, model, timeout_s, token_file}`**: `api_key_env` and
  `api_key_file` are removed from the file and from `load_planner`, and a **test refuses a
  `planner.json` that holds a key** (any key field, or a header; `token_file`, a path to the
  proxy's shared token, is allowed).
- **Mission Control stores `request_sha256`**, which the proxy returns in a response header
  (RFC-0052 sections 2.3 and 12.1), with the goal the planner proposed, so a goal's text can be
  traced to
  its ledger line. **What carries it:** `plan()` gains a `provenance` field in its answer
  (`{source, request_sha256, prompt_sha256, model}`); the goal the operator reads back and runs
  keeps it in the `goal_runs` row beside the goal (the table `_rehearsal` reads,
  `core.py:955-960`). A build step (5.4), since neither exists today.
- **Stage 1, passthrough, on the `language.goals` key and budget** (Q26), not the `planning` key's:
  the `SYSTEM` prompt stays in `planner.py` (`planner.py:107`), and Mission Control records the
  **sha256 of that prompt** as `prompt_sha256`, so a goal names the prompt it was made under.
  The passthrough's record and hash are defined in **RFC-0052 section 2.3**:
  - the record is an `outpost.ModelCall` with `segment` `language.goals` and `parser_version`
    `passthrough`; the parse is Mission Control's, not the gateway's;
  - **`request_sha256`** is section 4's canonical document with `messages` in place of the query,
    and it is **an audit key, not a replay key**: a passthrough call is never replayed and never
    evaluated;
  - **`prompt_sha256` is the same value as the record's `prompt_template_version`**, which is
    `"sha256:"` followed by the SHA-256 of the system message as sent (the proxy computes it from
    `messages[0]`). Mission Control computes the hash of `LlmPlanner.SYSTEM` (`planner.py:107`) and
    stores it with the prefix, so the two are comparable by equality;
  - the ledger holds site text (the user message carries the site's areas and objects), and
    provider text is redacted before it is recorded.
- **Stage 2, a typed segment `language.goals`** (text and context in, goal specs out, no image),
  with the prompt moved into the adapter's versioned template, so the prompt has a version in the
  call record. Its **own key and budget** (Q26, answered): the key file is
  `OUTPOST_MODELGATE_KEY_FILE_LANGUAGE` by RFC-0052 section 3's convention, and the segment does not
  share the `planning` key's $5 cap (RFC-0052 section 5) with the arm's `planning.propose`.

**Q25. Where does `modelgate serve` run? Answered: a compose service beside Mission Control.**
Mission Control is a container whose compose file publishes its port and sets no `network_mode`
(`apps/mission-control/compose.yml:13-14`), so it is on a bridge network and the host's loopback is
not the container's. The proxy is a compose service beside it: `base_url` is the service's name on
the compose network, the key file is a mounted secret, and `docker compose up` starts both. (The
alternative, on the host with a host-gateway address, would need the proxy to listen beyond
loopback.) The operator starts the stack (the docker engine for Mission Control is the operator's,
AGENTS.md section 3), and `planner.json`'s `base_url` names the service. What the compose
service needs (proposed; none of it is built):

- **The proxy listens on the compose network only, with no published port**, unlike Mission
  Control's (`compose.yml:13-14`).
- **A shared token**, recommended **one** (Mission Control is the proxy's only caller): a file
  mounted into both, whose path `planner.json` names as `token_file`; the proxy refuses a call
  without it. It is not the gateway's key, and the test that refuses a key in `planner.json`
  refuses `api_key_env`, `api_key_file` and any inline secret, and allows `token_file`.
- **The key file is mode 0600** and owned by the user the proxy runs as; Mission Control runs as
  `MISSION_CONTROL_UID` (`compose.yml:12`), and **whether the two uids differ, and who owns the
  mounted key, is not verified**.
- **The ledger needs a volume** (the proxy's state folder), so it survives a restart.
- **Deploy goes through `scripts/deploy.py`**, which is the operator's (AGENTS.md section 1); this
  RFC changes neither the script nor the compose file.

**Q26. The segment's name and budget. Answered: `language.goals`, its own key and budget.**
RFC-0052 names it `language.goals` with its own key and budget (its sections 1 and 12.1); an
earlier text of it had `planning.goals` on the `planning` key's shared $5 cap.

### 5.2a Who writes the planner's call record

The library writes no record, and the calling process writes it (RFC-0052 section 2). Mission
Control is the calling process and may not import the gateway, so it cannot use the library's
record writer. A planner call is also made **before any goal run exists** (the operator reads the
goal back and presses Run), so there is no official run to carry it as a part.

**Q16a. Where does a planner call's record go?**

| Option | What | Cost |
| --- | --- | --- |
| A (recommended) | the endpoint of 5.2 option A is the caller of the library: it writes the record as a line of the call-record JSON (RFC-0052 section 2) in a calls file in the gateway's own state, outside every run | the record is not in a run; the Observatory shows it nowhere until a language segment says how |
| B | Mission Control writes the record itself from the answer | the answer's `call` object omits `response_raw` (RFC-0052 section 1), so the record would be incomplete; and Mission Control would write a format it does not own |
| C | the record enters the run the goal later makes, as a part | needs a hand-off of a file from before the run to the run: a design this RFC does not make |

Option A is the proxy's ledger (RFC-0052 section 2.2). Recommended A, because the planner's text
never reaches a robot and a calls file answers "what was sent, what did it cost" without
touching a run.

**Q24. The proxy, and the two stages. Answered: accept both stages.** The planner moves by the
proxy of 5.2b, as a passthrough first and a typed `language.goals` segment second; it gives the
planner a ledger line per call at once and a versioned prompt later.

### 5.3 The operator's question

**Q16. Does PRD-002 (Mission Control) need an amendment? Answered: no amendment for the move
itself.** (Mission Control's own question; the planner's call record is Q16a.) FR4.2 ("goals in
words go through a
planner that returns data: the operator reads the goal back and presses Run") is unchanged by a
change of route, and the PRD's non-goals say "a language model in the motion loop" is out
(`docs/prd/PRD-002-mission-control.md:81`). The move changes the how (this RFC), not the what.
The amendment is part 7's C3 (Q18, answered).

### 5.4 Build steps

0. **Mission Control's token scopes, first** (Q19, answered: now, and useful beyond the planner).
   `auth.py` stores a token's `client`, hash and creation time (`auth.py:31`) and no scope. A scope
   is a column in `tokens`, a check in each route that moves or changes something, a field in
   `POST /tokens` and `mission-control token create`, and a documented change to
   `apps/mission-control/CONTRACT.md`. The first scope is one that **cannot run a real goal**
   (7.2); any agent's token uses it (`mission-control mcp --token`), and so does the tool-calling
   form of C3 when it is built. The tests: a scoped token's call to a real-goal route is refused
   and the same token's simulator goal is not; STOP stays open to every token (`auth.py:4`).
   **Corrected 2026-12-25 (the stream 2 review):** steps 1 and 2 do not wait for it. The planner
   holds no Mission Control token: `LlmPlanner.plan` is an HTTP client of `base_url`
   (`libs/missions/src/missions/planner.py:100-130`), called from the `/plan` route under the
   operator's token, and the proxy's `token_file` is the proxy's token, not Mission Control's.
1. `planner.json`'s settings and `load_planner` lose the key (stage 1), with the test that refuses
   a key.
2. The call goes to the proxy (stage 1); `plan()` returns `provenance`, and the goal's run row
   stores `request_sha256` and `prompt_sha256` (5.2b). **Stage 2, the typed `language.goals`
   segment, waits for the language segment's own RFC** (RFC-0052 section 8), not for the name:
   the name is Q26, answered.
3. **The equality test:** the `prompt_sha256` Mission Control stores for a goal equals the
   `prompt_template_version` of the ledger line named by its `request_sha256` (RFC-0052 section
   2.3 holds the proxy's side: it equals the hash of `SYSTEM`).
   A test with a stand-in endpoint: the request is the gateway's, the answer is read back as before,
   and a failure is `planner_failed` as today (`planning.py:17`, `STATUS`).
4. Mission Control's CONTRACT and the operator's planner settings (a file beside the robot files)
   are updated.

### 5.5 Rule 5: before and after

The planner returns data the operator reads back, never a motion, so no robot's behaviour moves.
**Before and after:** `apps/mission-control`'s planner tests and the same phrases through the
phrase matcher and the LLM path against a stand-in, with the same goals out.

### 5.6 Not verified

The planner has never been called against a real endpoint (PRD-002 FR4.2 says so). The proxy does
not exist.

## 6. The joint ADR-0028 amendment

The other session (the computer vision session) owns the amendment's document, joint with the
navigator v2 plan's Track C (RFC-0052 section 9, item 1). This section is the robotics lab
session's part: what it asks of the amendment. **The runner-side text is folded into
[the amendment's
page](../adr/ADR-0028-the-learning-lifecycle.md#amendment-of-2026-12-25-remote-models)** (replay
evaluation in the
runner, where `remote@` appears in a run's identity, and what a simulator run with a remote model
means for the rehearsal a real run needs). The bullets here are its summary.

- **Replay-only evaluation for frozen-frame sets.** A remote model has no checksum of its own. Only
  a run replayed from a recorded-answer cache is evaluated or promoted. A cache keyed on an image
  hash misses in a real-time simulator (the next frame never repeats), so replay meets decision 2
  only for **frozen-frame sets**.
- **Closed-loop runs are recorded live and never promoted**, labelled `build.remote: live` (a run
  label, not a model name: there is no `remote@live`), until a lockstep simulator exists
  (the navigator v2 plan's B3).
- **The model's identity is the hash of its whole sealed cache**, including the parser and prompt
  versions, imported like an `.onnx` (`outpost-runner model import`). The cache's recording format
  is RFC-0052 section 4 (the bundle's layout is its open question 4). The changes to
  `runfile.profile` in four places (the `PLUGIN` pattern, the `learned@` exemption,
  `_check_models` and the real-variant refusal, RFC-0052 section 4) are the build of that
  amendment, not of this RFC.
- **Decision 6's consequence:** a remote model is the simulator's; a real profile naming one is
  refused, and part 3's `sim_first` refusal follows.

**Q17. Confirm the three points? Answered: confirmed, all three.** Replay-only for frozen-frame
sets; closed-loop never promoted; identity is the sealed cache's hash.

Not covered: the amendment's text, its numbering and the profile's schema change.

## 7. Track C of the navigator v2 plan as a consumer

`docs/wip/NAVIGATOR-V2-PLAN.md` Track C proposes Gemini Robotics-ER for the LEGO robots. This
RFC makes it a consumer of the gateway.

- **C1, C2 and C3 on LEGO**: C1 and C2 run **only on augmented LEGO** (4.4) and depend on its
  simulated camera, which is not built; vanilla LEGO has no camera, so neither applies to it. C3
  (the planner) does not need a camera and runs for every robot.
- **C1 becomes the gateway's accuracy experiment on LEGO renders.** Its script
  (`scripts/`, standard library HTTP, "outside every run") is replaced by the gateway's experiment
  command on rendered frames and the runner's scoring command (RFC-0052 section 7: the library's
  command calls the model; a runner command scores it, because the runner may not import the
  gateway). The plan's own warning stands: it is a probe, not the core path, so it never produces
  an evaluated run. The request and answer are RFC-0052 section 1.
- **C2 is a thin socket client of the perception process.** A plugin on the navigator's side reads
  the perception process's socket (part 3) and turns a detection into a goal; the model call is in
  the perception process. A `go_to_object` goal is gated on recognisers in Mission Control
  (`apps/mission-control/src/mission_control/goals.py:42-49`: `caps.get("recognisers")`); the
  gateway-fed recogniser declares a **vocabulary** (the labels it can be asked for) in its
  capability, so the gate checks the goal's label is in it. A plugin interface in the profile
  carries the model's name (the `perception` interface in `INTERFACES`, RFC-0052 section 4). The
  plugin's numbers (rate, timeout, minimum confidence) are **profile values with provenance**
  (AGENTS.md rule 1), not constants in the plugin.
- **C3 extends `LlmPlanner`'s text to goals, with a Mission Control token that cannot run real
  goals.** Tokens have no scopes today: `auth.py` stores `client`, a hash and a creation time
  (`apps/mission-control/src/mission_control/auth.py:31`). A scope is a change to Mission Control's
  API and its contract (`apps/mission-control/CONTRACT.md`), and the PRD's non-goal "a language
  model in the motion loop" (`PRD-002:81`) is touched, since C3 has a model start goals.
  **C3 is the operator's second use case** (7.2), so it does not wait for C2: it is built with
  part 5 stage 1. **Q18. Answered: amend PRD-002 with C3.** The amendment names the scoped token,
  and ADR-0026's "an LLM never moves the robot" stays true (the model proposes a goal; Mission
  Control's guards, the lease, STOP and `sim_first` still decide).

**Q19. Scoped tokens. Answered: build them now, first in part 5** (the recommendation was with
C3), because scopes are useful beyond the planner. They are part 5's step 0 (5.4); the PRD-002
amendment of Q18 is written with C3, and the scopes' contract change with the scopes.

### 7.1 Rule 5 and not verified

C2 is a new arm (the plugin against the scene's known object position, contacts as the stop rule).
**It is judged only once the lockstep simulator (B3) exists** (the operator, 2026-12-25): the
ADR-0028 amendment holds, a closed-loop run that calls a model live is never evaluated, so until
B3 a C2 run is labelled `build.remote: live` and read, not compared; C1 and C3 change no robot's
behaviour. Nothing in this part has run; the
vocabulary's declared form (a capability key beside `recognisers`,
`libs/runfile/src/runfile/profile.py:157`) is not specified here.

### 7.2 Planning's first use: plain-words missions for the robots that exist now

The operator agreed (recorded in [the arm plan](../wip/ARM-PLAN.md)) that planning's first use,
after the gateway's first vision use in the Workshop (W1), is **plain-words missions turned into
goals for the NXT, the EV3 and the duck, simulator first**. It is built by `LlmPlanner`'s move
(part 5) plus C3. Arm pick-and-place planning comes third, after the arm plan's A9, and is not in
this RFC.

- **Every proposed goal passes `capability_refusal`**
  (`apps/mission-control/src/mission_control/goals.py:27`) and the guardrails, as a goal typed by
  hand does. The planner returns data the operator reads back (PRD-002 FR4.2); that read-back stays.
- **The model never drives.** C3's Mission Control token has a scope that cannot run a real goal;
  the scope does not exist today (`auth.py:31`), so building it is part 5's step 0 (5.4), before
  stage 1 (section 8).
- **Simulator first.** `sim_first` and the rehearsal rule are unchanged (ADR-0027 decision 5); the
  model proposes goals, never a rehearsal's verdict.
- **Success is measured over a frozen set of mission texts**, in two steps: first the **share of
  texts that give a valid goal** (accepted by `capability_refusal` and the guardrails, no human
  edit), then the **share of goals run in the simulator that succeed by the referee's truth**
  (the evaluation path of RFC-0045, compared pair by pair as in RFC-0051). The thresholds are not
  set by the operator (Q20): **at least 90 percent of the mission texts give a valid goal with no
  human edit, and at least 80 percent of the goals run in the simulator succeed by the referee's
  truth**. The set is frozen by hash, as a dataset is, and a model change is a new arm.
- **Built in this order:** part 5's step 0 (the token scopes), then stage 1 (the passthrough proxy,
  the prompt in `planner.py`), then the measures above on it; stage 2 follows (section 8).
- **Not covered:** the typed text-to-goals request and answer (`language.goals`, Q26; RFC-0052
  section 1); the mission texts themselves; any real robot (AGENTS.md
  rule 6).

**Q20. The two measures and their thresholds. Answered, thresholds set now** (the recommendation
was to set them after a first run): at least 90 percent of the mission texts give a valid goal
with no human edit, and at least 80 percent of the simulator runs succeed by the referee's truth.
Neither number is measured yet, so a first run on the set may show that they are wrong; a change is
the operator's and is recorded here.

## 8. Order of build, once accepted

| Order | Part | Waits for |
| --- | --- | --- |
| 1 | 2, the environment allowlist | nothing |
| 2 | 5 step 0, Mission Control's token scopes | nothing of the gateway's |
| 3 | 1, H1: the referee first, the batch courses second, `bench run` last (only once a bench has a reader attached) | nothing: released by the operator on 2026-12-25 while milestone A is paused; it lands before A's final round, never during it |
| 4 | 5 stage 1 (the passthrough proxy) with C3 (the operator's second use case, 7.2) | the proxy (`modelgate serve`) and its wire contract (RFC-0052 section 2.2), the gateway owner's; not the token scopes (5.4 step 0, corrected) |
| 5 | 4, the camera contract 2 (the one atomic commit), **landing with the first camera server that serves `camera.image`**: the duck's face render or the augmented LEGO's (5a), not before | that server; the other session's review of the `libs/sensor` rows (Q14's table). Its tests use a stub image face until then |
| 5a | the augmented LEGO's simulated camera (Q28) | RFC-0039's sensor kits (a named revision or its own RFC), when that work starts |
| 6 | 3, the perception process, with navigator contract 1.13 | part 1 **and the first camera server that serves `camera.image`** (5 or 5a; deferred by the operator on 2026-12-25: no robot renders today, so it is not built on the stub). Its spec (3.2, 3.3) stays frozen as the interface. Its 3.4 edits the duck navigator's parsers (`robots/duck/src/duck/payload.py:57`, `nav/server.py:89`), milestone A's code. The arm's steps also claim navigator contract 1.13 (`docs/wip/ARM-STEPS.md`, A8): whichever lands second takes 1.14 |
| 7 | 7, C1 and C2 | parts 3 and 6, **and the augmented LEGO's simulated camera (Q28)**: C1 and C2 run only on augmented LEGO; C2 also waits for the navigator's perception client (3.2), and **C2 is judged only once the lockstep simulator (B3) exists** (7.1) |
| - | 5 stage 2, the typed `language.goals` | the language segment's own RFC (RFC-0052 section 8) |
| - | 6, the ADR-0028 amendment | the other session's draft |

Section 1's hand-off covers every path that writes an official run with a reader beside it (the
referee, the batch courses, `bench run`); this RFC knows of no second way left.

**Milestone A's instrument.** Part 2 (the navigator's environment, `remote.py:277`) and part 1
(`truthcopy.py`, `Remote.__init__`) change the path milestone A's runs are written on, and A's
final round compares against `b371fb51`. Each lands before that round starts or after it ends,
never during it, and the round's record names which were on main.

## 9. The operator's questions, numbered

The operator answered Q1 to Q27 on 2026-12-25, in the session that drafted this RFC. "Differs"
marks an answer that is not the recommendation; the text above agrees with the answer. **Q28 and
Q29 came from the computer vision session's review and were answered the same day.**

| Q | Part | Question | Recommended | Answered (the operator, 2026-12-25) |
| --- | --- | --- | --- | --- |
| Q1 | 1 | Who starts the reader's streams for a goal | the host service, from the profile (`--start`) | the host service, from the profile (`--start`) |
| Q2 | 1 | A held controller refuses the goal, or the goal runs without the part | refuse | refuse |
| Q3 | 1 | The 300 s cap on a recording | accept, say it in `runner.json`; ask for a raise later | accept the 300 s cap and say it |
| Q4 | 1 | The recording rate | a profile key; the default until then, said in the run | a profile key |
| Q5 | 1 | A mid-run merge refusal | cancel the goal | cancel the goal |
| Q6 | 1 | Does the perception process answer `record.start` and `record.stop` | yes | yes, the same record commands |
| Q7 | 1 | Batch courses and `bench run` record no reader | accept the gap for now | **differs:** include the batch courses and `bench run` in H1, no gap (1.3a) |
| Q8 | 2 | `PYTHONPATH` and `LD_LIBRARY_PATH` at all | no, until a run needs one | neither |
| Q9 | 2 | `OUTPOST_SITES` per robot | one list for every navigator | one list for every navigator |
| Q10 | 2 | `OUTPOST_SCRATCH` and `TMPDIR` | `TMPDIR` yes; `OUTPOST_SCRATCH` only if read | `TMPDIR` yes; `OUTPOST_SCRATCH` only if read |
| Q11 | 2 | Log the removed names | yes | yes |
| Q12 | 2 | Fix `privatehost.py:77` in the same change | yes | yes |
| Q13 | 3 | How the navigator reaches the perception process's detections | one socket, a proxy (option B) | **differs:** option A, two sockets, with navigator contract 1.13 and `--perception` (3.4) |
| Q14 | 4 | The camera contract's version (RFC-0052 leaves it to this RFC) | under 1, `hello` listing methods per socket | **differs:** bump to 2, every client and server together (4.5); **re-answered "Bump to 2 anyway" the same day** (the version marks the change); lands with the first server of `camera.image` (4.6) |
| Q15 | 4 | Who may call the image method | a second socket only the perception process holds | a perception-only socket |
| Q16 | 5 | Does PRD-002 need an amendment for the planner's move | no | no amendment for the move itself |
| Q16a | 5 | Where a planner call's record goes | the proxy's ledger | (not among the 27; unchanged) |
| Q17 | 6 | Replay-only, never-promoted closed loops, the cache hash as identity | confirm | confirmed, all three |
| Q18 | 7 | C3 is use case 2: does the PRD-002 amendment go with it | confirm | amend PRD-002 with C3 |
| Q19 | 7 | The token scope in Mission Control | built with C3 | **differs:** build the scopes now, first in part 5 (5.4, step 0) |
| Q20 | 7 | The two measures and their thresholds | confirm; set after a first run | **differs:** set now: at least 90 percent valid goals with no human edit, at least 80 percent of simulator runs succeed by the referee's truth |
| Q21 | 1 | One perception recording per goal, or one file for the process's life | per goal | per goal |
| Q22 | 1 | Who writes the recording's metadata | the perception process | the perception process, with `runfile.mcapio` (read as the `mcap` writer with `runfile.schemas`, 1.4) |
| Q23 | 4 | Does rendered depth carry the depth impairment | yes, and the frame says so | yes, impaired, and the frame says so |
| Q24 | 5 | The proxy, a passthrough first and a typed segment second | yes | accept both stages |
| Q25 | 5 | Where `modelgate serve` runs | a compose service beside Mission Control | a compose service beside Mission Control |
| Q26 | 5 | The typed segment's name and budget | `language.goals` | `language.goals`, its own key and budget |
| Q27 | 3 | A call in flight at `record.stop` | a `no_answer` record with a reason, and stop at once | a `no_answer` with reason `goal_ended`, stop at once; `goal_ended` is the seventh reason, in RFC-0052 section 1.1 |
| Q28 | 4 | The LEGO camera and truth-side render: its own RFC, or build steps here | its own RFC | **differs:** two kinds of LEGO robot: vanilla (no camera, nothing here applies) and augmented (a depth camera mounted); the augmented camera is designed with RFC-0039's sensor kits when that work starts; C1 and C2 run only on augmented LEGO (4.4) |
| Q29 | 3 | Where a `goal_ended` record falls in the run (3.4) | extend the part's window | extend the window |

## 10. Alternatives considered

- **The referee starts and records the reader in the host service instead** (the host service
  takes the controller and records for every robot's goal): rejected for H1, because the host
  service does not know when a goal starts or ends; the referee does.
- **A model called from inside the navigator** (a plugin with the key): rejected by
  ADR-0022's truth count (one pid) and the gateway's draft; a sibling process is counted and holds
  the key alone.
- **A denylist grown by a name each time**: rejected, it is how the first four names came to be and
  it misses the next.
- **Several parts as separate RFCs.** They share one boundary (a model beside a navigator) and one
  order of build; the operator can split them on request.

## 11. Not covered

- The gateway's library, registry, transport, recorder and cache, limits, adapters and the
  Workshop's route: the computer vision session's RFC.
- The arm's navigator, the arm's gate and the arm's scene (the arm plan's track A).
- Real-robot use of any remote model (ADR-0028 decision 6).
- The language segment (deferred by the gateway's draft).
- Keys and budgets (LiteLLM virtual keys, the operator's).
- A decision inventory row set: the acceptance is one line in
  [the decision inventory](../adr/INVENTORY.md), after the extraction, not rows.

## 12. Not verified

- Every file and line in this RFC was read on `main` at the head named in the commit, on
  2026-12-25; none of the designs was run. Where the design is from the stopped session, its test
  is red and its code is not built on.
- The allowlist's names are a guess until step 2.4.3 runs.
- The gateway's interfaces are cited from RFC-0052 as it is on `main`, read on 2026-12-25; none
  was run against this RFC's designs.
- Whether the Workshop's owner and the Observatory's owner accept the egress and keys the gateway
  brings to their servers is the gateway RFC's question, not this one.

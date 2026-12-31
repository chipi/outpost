# RFC-0053: The runner and host side of the model gateway

**Status:** Accepted, 2026-12-25, by the operator, after three review rounds with the computer
vision session (nothing open at `6bc5fa2f`). Part 2 is built (2026-12-25, the allowlist in
`runfile.childenv`); the rest is not. The questions were answered by the operator on 2026-12-25
(the "Answered" column of section 9).

**Revision 1 (2026-12-25, accepted by the operator the same day, every open question as
recommended).** The operator decided the slow loop's path on 2026-12-25:
**(c) first, then (a)**. (c) proves the slow loop without navigation: rendered frames, then
perception through the gateway, then a `Detection`, checked against the simulator's truth. (a)
then gives the generic LEGO navigator `go_to_object` in MuJoCo, on an augmented LEGO. (b), the
duck in Pollen, is not pursued now. The robot is the EV3 base as a separately registered
augmented robot, `ev3-base-oak` (the computer vision session's RFC-0039 revision, its Q-B and
Q-C). This revision writes that path into the RFC.

**It is a proposal inside the Accepted RFC.** A section or paragraph that says "Revision 1
(proposed)" is not accepted until the operator accepts it, and the accepted text it replaces is
the RFC as of commit `aba69537`. Nothing accepted is renumbered. The new questions are Q30 to Q44
(section 9); only Q30 is answered. The revision changes:

- **3.1, 3.2, 3.4, 3.5.** 3.1 says who passes `--camera`. 3.2 is rewritten: the result of one ask,
  its reasons and what the navigator does with each. 3.4 and 3.5 are split into stage (c) and stage
  (a), and 3.4 names which navigators take `--perception`.
- **3.6, 3.7.** Rule 5 and the not-verified list follow the two stages.
- **New 3.8 to 3.10.** How a model's answer becomes a `Detection` and where it is placed (3.8);
  rate, cost and budget (3.9); the goal-kind gate (3.10). 3.8.6 decides on paper where stage (c)'s
  detections live (Q42, Q43).
- **4.2 to 4.4, 4.6, 4.8.** The render runs in the gate program through the truth protocol (4.4),
  so 4.2 no longer says the face's process. 4.3 takes the 11 changes the computer vision session
  asked for after checking the keys against its renderer (`docs/wip/CAMERA-IMAGE-CHECK.md`, on its
  branch and not yet on `main`). The first server of `camera.image` is the augmented LEGO's. 4.4
  drops "a robot file and a profile variant": a kit robot is a separately registered robot. 4.8
  records that a render has been made.
- **Q23's first build (Q44).** The first build renders clean and says `applied: false`; that
  amends Q23's answer, so it is a question for the operator.
- **7.1, 8, 9, 11, 12.** C2 is stage (a); the order of build is (c) then (a); the table of
  questions gains Q30 to Q44; the not-covered and not-verified lists gain this revision's.

What does not change: parts 1, 2, 5, 6 and 7's C1 and C3; Q1 to Q29 and their answers; the
ADR-0028 amendment's rule. A goal run that calls a model live is labelled `build.remote: live` and
is never evaluated or compared as an arm until the lockstep simulator (B3).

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
  **image socket the navigator never gets** (Q15, amended 2026-12-30); the perception process
  serves a **second
  navigator-facing socket**, the perception seam (3.2), which the navigator is handed as
  `--perception` (3.4). The navigator never gets the image socket. **Revision 1: that
  is the duck's case.** A LEGO robot's host has no camera socket, so its navigator gets no
  `--camera`, and from stage (a) only `--perception`.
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
- **Revision 1: two stages, and who passes `--camera`.** The slow loop is built in two
  stages (3.5). Stage (c) builds and proves everything up to a `Detection` in the run's record:
  the navigator is handed neither `--perception` nor a new camera, and navigator contract 1.13 is
  not touched. Stage (a) adds the navigator's side: the perception seam of 3.2, `--perception`,
  the semantic map (3.8) and the goal-kind gate (3.10). The socket bullet above ("the face keeps
  the navigator's camera socket (`--camera`, detections only)") holds for the duck only. The
  runner hands a navigator `--camera` when the host has a camera socket
  (`libs/runner/src/outpost_runner/navapi.py:370-375` sets `camera_path` from
  `outpost_host.socket(host, "camera")`, `:402` passes it; a batch course's payload,
  `libs/runner/src/outpost_runner/remote.py:276`), and the generic LEGO payload refuses it
  (`libs/navcore/src/navcore/generic_payload.py:96` and `:99-100`). A LEGO host has no camera
  socket, so that lookup gets `None` and **no `--camera` is passed: no camera socket, no
  `--camera`, and no change to `navapi.py` is needed.** The augmented LEGO gets the image socket
  for perception only (4.4), then `--perception` from stage (a).
  **The face never builds a `SimCamera` for a LEGO robot**: `CameraServer` builds one from
  `sensors.camera` (`libs/runner/src/outpost_runner/camera.py:35`), and `SimCamera` reads the
  apartment's layout and objects and keeps defaults in code
  (`libs/runner/src/outpost_runner/sim_camera.py:22`, `:46-50`), which for a LEGO robot would be
  the apartment's truth and constants in code (rule 1).

### 3.2 The perception seam: the navigator-facing socket

**Revision 1 rewrites this section.** The result of one ask is fixed in stage (c),
where the process records it (3.8.6). The socket that serves it to a navigator is built in stage
(a).

The navigator reaches the model's detections through a seam of its own, **the perception seam**,
so that the camera seam (seam 7) keeps its shape. It is newline JSON-RPC 2.0 on a Unix socket, as
seam 7 is (`libs/runner/src/outpost_runner/camera.py:1-11`). Its version is
`PERCEPTION_CONTRACT`, an integer, **1**, defined once in
`libs/runfile/src/runfile/perceptioncontract.py` beside `cameracontract.py`, with one check
function, `check_perception(call)`, modelled on `check_face`
(`libs/runfile/src/runfile/cameracontract.py:89`). Nothing is built against it, so the fields
below are part of 1 and not a bump; the contract is frozen at the first build, and any later
change is 2 (Q31).

| Method | Params | Result |
| --- | --- | --- |
| `hello` | none | `{name: "outpost-perception", version, contract: 1, labels}`: `labels` is the vocabulary (3.8.2), a list of kind names, from the profile |
| `perception.info` | none | `{period_s, range_m, max_answer_age_s, segment, budget}`: the first four are the profile's (3.9); `budget` is `{spent_usd, max_usd}` from the gateway's `meta` (`key_spend_usd` and `key_max_budget_usd`, `libs/modelgate/src/outpost_modelgate/gateway.py:55-58`, filled into the dict `Gateway.call` is given, `:69-72`), or `null` until the first call has returned |
| `perception.detect` | none | `{wall_ns, seq, status, reason?, final, captured_at_ns, answered_at_ns, detections, dropped}` |

**Contract 2 (2026-12-28, the operator).** One method is added, and the rest is as in 1:
`perception.pace {moving: bool}` gives `{moving}` back. A navigator that looks for something says
when the robot drives and when it stands to look. The process then asks at the profile's
`moving_period_s` or at its `period_s`; a robot that comes to a stand is looked for at once if the
last picture is a period old. Why: about three quarters of the pictures of the searches that ran
out were taken on the way. It starts no ask, moves no cap and carries nothing else of the run. The
pace is standing until told otherwise, and again when the connection that said "driving" closes. A
profile without `moving_period_s` asks at one pace, as before.

**Beside contract 2 (2026-12-30): `too_near`.** `hello` also gives `also: ["too_near"]`, and
`perception.detect {too_near: true}` adds `too_near: [{kind, x, y}]` to the result. It names things
the goal asked for in its own words (`depth_only`) that have no depth because they stand nearer
than the camera measures. `(x, y)`, in the robot's frame, is the farthest it can be. It is a
direction and never a place. A navigator that does not ask gets the result it always got, so the
number stays 2. It is claimed only from a picture taken standing, since the mount's tilt is a
standing robot's, and only when the floor behind the thing's pixel is nearer than `range_min_m`, or
is within 0.9 of `range_m` and has no depth in a picture that has some. Not covered: a thing whose
middle is about as high as the camera or higher (in the simulator's home: the book, the bottle and
the teddy bear), and one on a table or a shelf, has no such floor behind it, and nothing is said of
it. Open before this runs on a real robot: a hole in a real camera's depth (glass, a black or shiny
thing) looks the same as a thing too near. The simulator's depth has no such holes, so its results
say nothing about them; each costs a needless drive, two a goal at most. It is not in the
recording; the navigator's `perception` event has each one's kind and point on the map with where
the robot stood (`stood`), and its counts have `too_near`. Why: in the drives of 2026-12-30 the
model named a ball four times from 0.33 m, and the navigator got an empty answer.

**One result, two carriers.** The result of `perception.detect` is the result of one finished ask.
In stage (c) the process writes it to its recording, one message per finished ask (3.8.6); in
stage (a) it also serves the latest one on the socket. Stage (c) therefore proves the object that
stage (a) serves.

**The result's fields.**

| Field | Meaning |
| --- | --- |
| `wall_ns` | the process's clock when it answered this request (on the socket; in the recording, the completion time) |
| `seq` | an integer: 0 before any ask has finished, then +1 for every finished ask, answer or no-answer. **A consumer takes a `seq` once.** `SemanticMap.integrate` adds one sighting per matched detection (`libs/worldmodel/src/worldmodel/semantic_map.py:189`, `o.n + 1`), so reading the same answer twice would confirm an object from one look (`CONFIRM_N` is 3, `:18`) |
| `status` | `"answer"` or `"unavailable"`. `"answer"`: `detections` may be empty, and empty means the model looked and returned none of the labels, which is weak evidence of absence (B2 T1: ER 2 returned empty answers in 20 % of calls). `"unavailable"`: `reason` is present, `detections` is `[]`, and it is read as **no information, never as nothing there** |
| `reason` | the gateway's reason for the ask (`timeout`, `over_budget`, `parse_failure`, `cache_miss`, `refused`, `unavailable`; `goal_ended` is written to the call record only, because the goal is over when it occurs, Q27), or one of the process's own: `no_frame`, `no_camera`, `goal_cap` (the goal's time), `mission_budget` (its money, 3.9.3) or `starting` (`seq` is 0) |
| `final` | boolean. True when the process will make no further ask in this goal (the table below). A navigator reads it as "no information, for good" |
| `captured_at_ns` | the frame's capture time, echoed from the gateway's answer (RFC-0052 section 1: `captured_at_ns` is echoed "so a late answer pairs with the state at capture"); `null` when no frame was captured |
| `answered_at_ns` | the process's clock when the ask finished; `null` while `seq` is 0 |
| `detections` | a list of seam 7's nine keys, plus an optional `evidence` object (3.8.1) |
| `dropped` | `[{label, n}]`: labels the model gave that are not in the vocabulary, counted for this answer (3.8.2); `[]` when none |

**A correction to the accepted text of 3.2.** It said the contract check "does not constrain"
`Detection.evidence`. `_check_detection` requires the key set to equal `DETECTION_KEYS` exactly
(`cameracontract.py:52`), so a detection with an `evidence` key fails `check_face`. The perception
seam has its own check, which accepts the nine keys and an optional `evidence` object and rejects
any other key. `Detection(**d)` accepts `evidence` (`semantic_map.py:48`) and rejects a key beyond
its fields (`libs/navcore/src/navcore/camera.py:24`).

**How each gateway reason reaches the navigator, and what the process does next.** A navigator
needs no list: every `unavailable` is one state, "no information". The process's own behaviour
differs by reason, and `final` tells a consumer when to stop waiting.

| Reason (RFC-0052 section 1.1) | `status`, `reason`, `final` | The process next | Why |
| --- | --- | --- | --- |
| `timeout` | unavailable, `timeout`, false | asks again at the next period | the model was slow; the gateway's vision timeout is 20 s (`libs/modelgate/src/outpost_modelgate/registry.py:9`), a number the registry proposes and nobody has measured |
| `parse_failure` | unavailable, `parse_failure`, false | as above | one bad reply |
| `unavailable` | unavailable, `unavailable`, false | asks again after a backoff: the period doubled per failure in a row, capped at 10 periods | includes a plain HTTP 429, which the library reads as a rate limit and not a budget (`transport.py:111-134`) |
| `refused` | unavailable, `refused`, false; **true after 3 in a row** | as stated | an image over the model's limit, or a frame origin not `sim`, refuses every call: a configuration error that retrying only repeats |
| `over_budget` | unavailable, `over_budget`, **true** | makes no further ask | LiteLLM's `budget_exceeded` reply (`transport.py:122`); another ask would be refused too |
| `cache_miss` | unavailable, `cache_miss`, **true** | makes no further ask | replay is never used by the live loop; a miss here is a bug, reported and not retried |
| `goal_ended` | not in a result | writes the call record, stops | Q27 |
| (own) `no_frame` | unavailable, `no_frame`, false | asks again at the next period | the image socket gave no frame: the face's `render_failed` (4.3) or no answer in time |
| (own) `no_camera` | unavailable, `no_camera`, **true** | makes no further ask | the face says the robot has no camera: no render will come |
| (own) `goal_cap` | unavailable, `goal_cap`, **true** | makes no further ask | the process's own per-goal cap (3.9.3), not a gateway reason |
| (own) `starting` | unavailable, `starting`, false | n/a | before the first ask finishes |

**What the navigator does** (stage (a); the client is C2's, part 7):

1. A `seq` it has not seen with `status: "unavailable"`: one `perception` run event with `seq`,
   `reason` and `final`, and a counter per reason in the goal's result. It does not touch the
   semantic map, does not call `SemanticMap.forget` and does not read the empty list as absence.
2. The same `seq` as the last poll: nothing.
3. `final: true` with no confirmed object of the goal's kind: the goal ends by Q39's rule.
4. No `status: "answer"` for `lost_after_s` (3.9): one `perception_lost` anomaly, once.
5. An RPC failure (the socket is gone or the process hung; `Rpc` times out at 5 s,
   `libs/navcore/src/navcore/camera.py:15`): handled as `watch()` handles a camera's failure
   today, said once (`libs/navcore/src/navcore/navigator.py:1817`, the `camera_failed` event). It
   is not a perception reason.
6. **A stale answer.** An `answer` whose capture is older than `max_answer_age_s` when it arrives,
   or that the pose trail cannot place (3.8.3), is dropped and counted (`perception_late` or
   `perception_unplaced` in the event). It was paid for and is in `/perception/calls`, and it is
   never placed with the current pose.

**Counting, unchanged.** The seam is a Unix socket and `truth_connections` reads TCP only (3.3);
isolation rests on the unknown-method test (3.4) and the socket's owner and folder mode.

**Tests of the contract:** `check_perception` accepts a stand-in's answer and refuses an unknown
key, a detection with the key `x` missing, a `status` of another value, a missing `seq` and a
`final` that is not a boolean. The stand-in is driven through every row of the table above. In
stage (c) the same check runs on every message the process writes to its recording.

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
  **Changed for stage (c)'s live run (c9, the operator's order of 2026-12-26: one gateway
  configuration):** the service reads the installation's `gateway` block (RFC-0055 section 1), the
  Workshop's, and not its own environment. The block's `key_file` is the value of
  `OUTPOST_MODELGATE_KEY_FILE_VISION` in the process's replaced environment (a path, as above);
  its `base_url`, the alias the profile names and that alias's coordinate convention are the
  arguments `--gateway-base`, `--model` and `--coords`. The service's own variable is not read.
  Built in `libs/simhost/src/outpost_host/perception.py` and
  `apps/perception/src/outpost_perception/gatewayconf.py`; the private model table that stood
  there is deleted. RFC-0055 section 8's "unchanged" for the perception process is changed with it.
  **Amended 2026-12-26 (the operator): the profile names the model, and a machine with no gateway
  runs without perception.** The alias is `variants.sim.sensors.perception.model` of the robot's
  profile (rule 1; provenance `chosen`), never the block's first alias. An installation with no
  `gateway` block, a profile that names no `model`, or a `model` that is not one of the block's
  aliases is an **off** `perception` row, `{state: "off", reason}`: no process starts, the
  reason names the block or the alias and the known ones (never another model), and a goal that
  does not need perception runs with no perception recording; its run record and `runner.json`
  carry `perception: {state: "off", reason}`. A goal that needs perception is refused
  `perception_off` with the reason (`hostsession.needs_perception` is the one place that says
  which; no goal kind needs it yet). A gateway block that is present with a process that fails
  to start (the key file, the program, the face) stays a **failed** row, and every goal on the
  robot is refused, as before. This replaces the failed row for a missing block, which refused
  every goal, `point` included, on any machine without a gateway (the nightly's
  `ev3-base-oak` payload check).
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

**Revision 1: stage (c) does not use this section; stage (a) does.** In stage (c) the
navigator is handed no new socket and no new flag, so there is no 1.13 and no parser change.
Stage (a) uses everything below, with these two corrections to the accepted text:

- **Which navigators take `--perception`.** The target is the generic LEGO navigator:
  `navcore.generic_payload` for the batch courses and `navcore.generic` for the navigator API.
  The duck's two parsers (`robots/duck/src/duck/payload.py:57`, `nav/server.py:89`) are named
  above for the day the duck is taken up, (b), which is not pursued now; the accepted line "each
  accepts it" is for that day. The generic payload accepts `--perception` for a robot whose
  profile has a perception recogniser and refuses it for any other robot, as it refuses
  `--camera` (`generic_payload.py:96`, `:99-100`).
- **What the generic LEGO navigator is today**, for the outcome "go to the red cube" in MuJoCo
  (ADR-0039 makes it a LEGO robot), read on `main`: its goal kind is `("point",)`
  (`libs/navcore/src/navcore/generic_payload.py:28`), the profiles list only `point`
  (`robots/ev3-base/profile.json:112`, `robots/nxt-shooterbot/profile.json:115`,
  `robots/ev3-track3r/profile.json:255-257`); it has no live map and plans on the prior or scene
  map it is given (`generic_payload.py:8-10`); Mission Control refuses `go_to_object` on a `scene`
  or `prior` map (`apps/mission-control/src/mission_control/goals.py:36-39`); the navigator API
  refuses a `go_to_object` goal when it has no camera link
  (`libs/navcore/src/navcore/server.py:733`); and `enable_objects` raises for a robot with no
  object limits or landmark numbers (`libs/navcore/src/navcore/navigator.py:1798-1799`). So the
  goal-kind gate of 3.10 alone does not make stage (a) run. Stage (a) is a change to the generic
  navigator, its LEGO profiles and Mission Control's refusal, **designed before it is built** (3.5,
  step a0).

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

**Revision 1 rewrites this section into the operator's order of 2026-12-25: stage (c),
then stage (a).** The accepted steps are kept in them, with their numbers in brackets.

#### Stage (c): the slow loop without navigation

**Stage (c) proves** that a rendered frame reaches a vision model through the gateway and comes
back as a `Detection` in the run's record, and that the record agrees with the simulator's truth.
The robot is `ev3-base-oak`, the EV3 base registered separately with a simulated depth camera
(4.4). The run is a goal the generic navigator already takes (a `point` goal), unchanged; the
perception process runs beside it and no detection reaches the navigator (3.8.6, Q42).

**Stage (c) builds:**

c0. **What it waits for, built by others or earlier in this RFC.** Part 1 (H1), so a part enters
    the official run; the renderer `outpost_mujoco.render` on `main` (4.6, step 0); the computer
    vision session's RFC-0039 revision accepted, which holds `ev3-base-oak`'s profile, mount and
    registration; the camera contract's bump (4.5, Q14), landing with the augmented LEGO's face
    (4.6).
c1. `scripts/check_boundaries.py`: the rows of RFC-0052 section 7 for the perception unit (the
    computer vision session owns the rows and sends them for review first, RFC-0052 section 11).
    [accepted step 1]
c2. `libs/runfile/src/runfile/perceptioncontract.py`: `PERCEPTION_CONTRACT = 1`,
    `check_perception` and the key tables of 3.2, with a stand-in driven through every row of the
    reason table. The new stream `answers` (3.8.6): an entry in `runfile.sensors.STREAMS`
    (`libs/runfile/src/runfile/sensors.py:31` is `calls`) and a branch in `schemas.schema_for`,
    with the descriptor-and-`.proto` equality test that `calls` has, and the stream lists of the
    Workshop's and the sensor reader's `CONTRACT.md`.
c3. `apps/perception`, a program with `serve`, the control seam of a reader (Q6), the image
    socket's client, the gateway client (the request and answer of RFC-0052 section 1), the
    converter of 3.8.1, the loop of 3.9, and a recording with two streams: `calls` (RFC-0052
    section 2) and `answers`. The file is written with the **MCAP writer and
    `runfile.schemas`**, not `runfile.mcapio.Recorder`, which writes an official run
    (`libs/runfile/src/runfile/mcapio.py:116`); a test that `PartFollower` (`mcapio.py:520`) reads
    a half-written file, as it reads a reader's. [accepted steps 2 and 3]
c4. The profile's `sensors.perception` block (3.9.1): a new sensor kind in
    `runfile.profile.SENSOR_KINDS`, refused in a real variant, with the provenance rules of
    RFC-0044. `ev3-base-oak`'s profile names it.
c5. The host service: replace-env mode in `start_daemon`, the perception program (start, adopt,
    stop) and every place of the table in 3.3, started for a robot whose sim profile has
    `sensors.perception`. The `mujoco` host kind gains the image socket (4.4). The face for an
    augmented LEGO serves the image socket and **no navigator-facing camera socket**, and never
    builds a `SimCamera` (3.1). [accepted step 4]
c6. The runner: the `perception` row's addresses in the counted routes, the second count (3.3),
    the referee records the process as a second controller (1.4, step 1). It passes no
    `--perception`, and no `--camera` either: a LEGO host has no camera socket (3.1), so
    `navapi.py:370-375` and `remote.py:276` need no change. [accepted step 5, less
    `--perception`]
c7. The referee's after-the-run check of 3.8.6: it reads the recording it holds and its own truth
    log, and writes `perception_check` to `runner.json`. It changes no verdict.
c8. **Tests.** A stand-in model returns a fixed answer and the process's records are in the
    official run's parts; `truth_connections` is 0; the environment test of 3.3; a call in flight
    at `record.stop` lands in `/perception/calls` with `late` and `outside` both 0 (Q29), its
    reason `goal_ended`; a perception failure leaves the robot up and refuses the goal; the
    second count counts a connection the process makes; the truth tests of 3.8.5 (2 and 3); and
    the check of c7 on a stand-in whose answers have known truth errors returns those errors.
    [accepted step 6]
c9. **The live run, simulator only:** `ev3-base-oak` in MuJoCo with a real model on the vision
    key, one goal, labelled `build.remote: live` (3.9.4). The check's numbers are read, not
    compared as arms (3.8.6). The depth in it is clean (Q44), so they are optimistic.

**Stage (c) does not build:** the seam socket, `--perception`, navigator contract 1.13,
`PerceptionClient`, the pose trail, the semantic map's integration, the catalogue entries (Q32),
the goal-kind gate (3.10), or anything in the navigators' parsers. The call to the model, the
conversion and the check are all there; the navigator is not.

#### Stage (a): the generic LEGO navigator's `go_to_object`

**Stage (a) waits for stage (c) to have run and been read.** Its steps:

a0. **Done 2026-12-26: [RFC-0058](RFC-0058-go-to-object-by-perception.md), accepted by the
    operator.** **The design of the generic navigator's `go_to_object`**, written before anything
    else of stage (a) and decided by the operator as an RFC or an ADR: a live map for a LEGO robot,
    the object limits and landmark numbers that `enable_objects` needs from the LEGO profiles
    (`navigator.py:1798-1799`), the goal kind in the LEGO profiles' `goal_kinds`, the navigator
    API's camera-link check (`server.py:733`) taking a perception link, and Mission Control's
    refusal of `go_to_object` on a `scene` or `prior` map (`goals.py:36-39`). This RFC fixes stage
    (a)'s interfaces (3.2, 3.4, 3.8, 3.10) and does not design that change.
a1. `--perception` in both command builders and in the generic payload's and the navigator API's
    parsers, with the 1.13 minor and its files (3.4); the three tests of 3.4.
a2. The seam socket on the process (3.2), driven by the contract's stand-in.
a3. The navigator's `PerceptionClient` beside `CameraClient`; the pose trail and the placement of
    3.8.3. Tests: a 3 s old answer is placed by interpolation between the bracketing states; a
    capture older than the trail, a bracket wider than the cap and an epoch change are dropped
    and never placed with the current pose; the same `seq` polled twice integrates once; an
    `unavailable` leaves the map and `forget` untouched; three answers confirm.
a4. The catalogue entries of the vocabulary (Q32), the recogniser's `interface` key and the
    goal-kind gate (3.10), with their tests in `apps/mission-control/tests/test_goals.py`.
a5. **The live run:** "go to the red cube" on `ev3-base-oak` in MuJoCo, a goal run's verdict
    labelled `build.remote: live`, with the `perception` summary of 3.9.4 in the result.

### 3.6 Rule 5: before and after

No robot declares a perception interface today, so nothing moves until one does. A robot that
does is a new arm: before is the same goals on the navigator's own recognisers (or `sim_camera`,
`libs/runner/src/outpost_runner/sim_camera.py`); after is the perception arm, compared pair by
pair (RFC-0045, RFC-0051). **The navigators' parsers change for every robot** (3.4), so each
robot's core-path run is compared before and after the parser change as well (the command line is
unchanged without a perception plugin). A closed-loop run with a model is recorded live and is
never a promotion (part 6).

**Revision 1.** Stage (c) changes no navigator, so it moves no robot's behaviour
through the navigator's code. What it can move is the load on the simulator machine (a render per
frame, a process beside the referee). Its before and after is the same `point` goal on
`ev3-base-oak` with and without the perception process, the navigator's own run compared as
`docs/wip/EV3-NOPATH.md` does, and every vanilla robot's core-path run (`make test-core-path
ROBOT=nxt-shooterbot ENV=mujoco`, `ROBOT=ev3-base`) identical in what it reports. Stage (a)
changes the generic navigator, so its runs on every LEGO robot are compared before and after as
well. The semantic map's code is unchanged (3.8), so every robot with no perception recogniser has
the same `integrate` path. The perception arm is a new arm; it is read, not judged, while a live
model is in the loop (the ADR-0028 amendment, rule 2). The run's label is `build.remote: live`.

### 3.7 Not verified

Nothing here has run. Whether a model's latency (seconds) fits a navigator's camera period
(`camera.info`'s `period_s`) is not measured. Whether the host service's start order
(perception, then referee) holds after an adopt is read from the face's code, not run. The
perception seam's methods are a proposal of this RFC; the navigator's client and C2's use of
`unavailable` are not designed.

**Revision 1 adds:**

- **Stage (c):** that the face's `captured_at_ns` and the pose the render used are one instant
  (`MjWorld` has no lock that the computer vision session found; the EV3 gate's hardware takes an
  `RLock` and advances the world before a read, `apps/ev3-gate/ev3_sim_mujoco.py:65`, `:111`
  to `:139`, which 4.2 asks the render to do too; the NXT's gate was not read); that the truth log
  (samples stamped `wall_ns`, looked up within 0.1 s, `libs/runfile/src/runfile/truthcopy.py:34`)
  and `captured_at_ns` are on one clock; how the referee reads a MuJoCo scene's objects for the
  check of 3.8.6 (not read); that a scene has objects a model can name (3.8.6, not covered); a
  1 to 2 MB answer on the face's socket; and the metric error of a point or a box, of which only
  pixel errors have been measured (B2 T1: ER 2 points 1.1 px median, Qwen3-VL points 3.2 px, 99.5
  percent inside the box).
- **Stage (a):** which clock stamps a simulated robot's states and what a simulator slower than
  real time does to the pairing (`libs/navcore/src/navcore/capture.py:13` says the stamps are
  about 1.8e18 ns, a wall clock; `CameraServer` stamps with `time.time_ns()`,
  `libs/runner/src/outpost_runner/camera.py:52`; the `rtf_low` anomaly is
  `libs/navcore/src/navcore/anomaly.py:57`); whether a `go_to_object` goal confirms an object from
  3 answers at a 3 s period within a goal's time; that the unscored confidence of 3.8.1 matters to
  anything; that `assoc_m` fits a 5 cm cube seen with the depth impairment; that the LEGO
  profiles can supply the limits `enable_objects` needs.

### 3.8 A model's answer into a `Detection` (Revision 1)

The semantic map's code does not change: `Detection`
(`libs/worldmodel/src/worldmodel/semantic_map.py:33-50`) and `SemanticMap.integrate` (`:169-203`)
are used as they are. This section fixes what the
perception process puts in a detection, and, for stage (a), how a navigator places and merges it.
3.8.1, 3.8.2 and 3.8.5 apply from stage (c); 3.8.3 and 3.8.4 are stage (a)'s; 3.8.6 is stage (c)'s.

#### 3.8.1 Which `Detection` fields come from what

The model's answer is `items[]` of `vision.point` (`{label, x, y, confidence}`, pixels) or
`vision.detect` (`{label, box{x0,y0,x1,y1}, confidence}`), top-left origin, in the frame's size
(RFC-0052 section 1; checked by `check_answer`,
`libs/modelgate/src/outpost_modelgate/contract.py:263`). The process converts it into a
robot-relative disc (x ahead, y left, the convention of
`libs/runner/src/outpost_runner/sim_camera.py:86-91`) at the pose of the capture. The conversion
is one function of the image method's intrinsics (4.3) and the profile's mount, whose orientation
the RFC-0039 revision's R3 fixes and tests.

| `Detection` field | Filled from | Notes |
| --- | --- | --- |
| `kind` | the item's `label`, matched to a vocabulary entry (3.8.2) | an item that matches no entry is dropped and counted in `dropped` |
| `x`, `y` | the item's pixel (point: the point; detect: the box's bottom centre), the intrinsics and the mount, with the depth at that pixel (z along the optical axis, 4.3) when `camera.image` gave one, else the ground-plane intersection (Q37). Amended 2026-12-26: a depth is the object's near face, so the place is the entry's `radius_m` behind it, level, away from the camera | robot frame at the capture time, never the map frame |
| `radius` | detect: half the box width converted to metres at the range, clamped to the vocabulary entry's `radius_m` range; point: the entry's nominal `radius_m` | a nominal size is a declared prior in the profile, never read from the scene |
| `z0`, `z1` | the entry's nominal height band, for point and detect alike (v1) | |
| `range_m` | `hypot(x, y)`, the planar distance to the disc's centre | |
| `confidence` | the model's, when it gives one; else the profile's `unscored_confidence` (Q34) | ER 2 gives none (RFC-0052 section 1); seam 7 requires a number in 0 to 1 (`cameracontract.py:61`), so `null` cannot pass |
| `source` | `perception:<model alias>` (3.2) | the alias is the registry's, from the answer's `model` |
| `evidence` | `{frame_id, answer_seq, captured_at_ns, request_sha256, px, scored, ranged_by}`, and `cut: true` for a thing the picture's side cuts | `px` is the point or the box in pixels; `scored` is false for an unscored model; `ranged_by` is `depth` or `ground_plane`; a `cut` one is a direction to look in and never a place (2026-12-30); `request_sha256` ties the sighting to its line in `/perception/calls`. **No image data**: the evidence is kept three deep per object (`EVIDENCE_KEEP`, `semantic_map.py:21`) and written to the run in the `semantic` event (`navigator.py:1871`) |

The process sends **at most one detection per kind within `assoc_m` of another in one answer**: it
merges its own duplicates, because `integrate` counts one sighting per detection (`:189`), so two
detections of one cube in one answer would count twice.

#### 3.8.2 The vocabulary: where it lives, and a label outside it

- **Where.** In the profile, rule 1. The nominal size of each kind (`radius_m`, `z0`, `z1`) is a
  number with provenance (3.9) in the sim variant's `sensors.perception.vocabulary`, keyed by
  kind. Mission Control reads the labels a robot can name from `capabilities.recognisers`, a list
  of `{name, kinds, frame}` (`robots/duck/profile.json:263`; `core.py:1166` collects the `kinds`),
  so the perception recogniser is one more entry there:
  `{"name": "perception:<alias>", "interface": "perception", "kinds": [...], "frame": "site"}`.
  `interface: "perception"` is new and is what the goal-kind gate reads (3.10). The two lists
  name the same kinds, and **a test holds them equal**, so there is one source.
- **Label to kind.** Lower case, trimmed, spaces to underscores (`red cube` is `red_cube`), then
  the entry's aliases: the rule of `SemanticMap.kind_of` (`semantic_map.py:155-160`). An unknown
  label is kept as the model gave it in the call record (RFC-0052 section 1: "an unknown label is
  kept as given") and dropped before the result.
- **A label outside the vocabulary** is not integrated: dropped, counted in `dropped`, and shown in
  the run's `perception` event. `go_to_object` refuses a name the navigator does not know
  (`libs/navcore/src/navcore/server.py:522-531`), the catalogue gives an unknown kind no hints,
  and a model's free text must not create kinds. `["*"]` (every object) is **not used** by the
  slow loop in v1.
- **What the navigator's catalogue needs** (stage (a)). `SemanticMap.kind_of` returns a kind only
  when the catalogue has it, and the navigator loads the catalogue from `kinds.json`
  (`libs/navcore/src/navcore/payload.py:187`, `worldmodel.objects.load_kinds`, `objects.py:35-36`;
  `server.py:308`). Q32 is where the entry comes from. Either way a perception kind **is never a
  landmark**: `landmark` 0.0 and `permanence` `movable`, so `is_landmark`
  (`semantic_map.py:137-140`, threshold `LANDMARK_MIN` 0.7) is false and it never feeds the
  relocaliser.
- **What the process asks for.** `query.labels` is the vocabulary from the profile, with the
  goal's target label first when the goal names one (RFC-0052 section 1: labels come "from the
  goal or the profile, never the scene"). Q33.

#### 3.8.3 Placing an answer that is 2 to 5 s old (stage (a))

The model answers 2 to 5 s after the frame was captured (B2 T1: ER 2 about 2 s, detect 2 to 5 s).
The detection is relative to the robot at the capture, so a navigator places it with **its own
pose estimate at the capture**, as it places depth frames
(`libs/navcore/src/navcore/navigator.py:1115-1158`, `_resolve`;
`libs/navcore/src/navcore/capture.py`). The navigator never uses the truth pose.

- **The state history is too short.** `STATE_KEEP` is 40 states, "two seconds at 20 Hz"
  (`navigator.py:133`, held in the deque at `:230`). A capture 3 s old is "earlier than the oldest
  state held" and is not placed (`navigator.py:1133`). So **the navigator keeps a second, longer
  trail** of `(t_ns, odometry pose, epoch)` for every state, over `max_answer_age_s + period_s`
  seconds (3.9), appended where the states are (`_on_state`, `navigator.py:997-1005`). At 20 Hz
  and the 8 s of 3.9 that is 160 small tuples.
- **The pose.** `capture.pose_at(trail, t_ns, max_bracket_ns=capture.bracket_cap_ns(trail))`
  (`capture.py:26`, `:38`): linear in x and y between the two states round the capture time, yaw
  by the shortest arc, `None` for a time outside the trail or a bracket wider than 2.5 median
  spacings (a state was lost). The two states must have the same `epoch`
  (`navigator.py:1138-1139`). Then `localisation.to_map(odom)` with the **current** belief
  (`:1147`), so a relocalisation correction made after the capture is applied, as for depth
  frames. `t_ns` is `capture.capture_ns(captured_at_ns, camera latency_ms)` (`capture.py:22`),
  the profile's `sensors.<id>.latency_ms` (default 0).
- **No fallback to the current pose.** A depth frame with no stamp falls back to the paired state
  (`navigator.py:1095-1113`, `_unstamped`); a perception answer has no such fallback, since 3 s at
  the LEGO robots' speeds is metres of error. An answer that cannot be placed is dropped and
  counted (3.2, point 6).
- **Where it is integrated.** `SemanticMap.integrate(found, pose_at_capture, now)` under
  `_sem_lock`, as the camera's look does (`navigator.py:1857-1858`). **Not** `forget` (below),
  **not** `reloc.observe` and **not** `_probe_closure` (`:1836`, `:1854`): perception kinds are no
  landmarks.
- **The sighting event** records the pose at the capture, with `seq` and the answer's age in ms,
  so the Observatory's eye view draws it from where it was taken.
- **A gate on the build, not verified:** that the states' `t_ns` and the face's `captured_at_ns`
  are on one clock (3.7). A build-step test with a stand-in answer captured at a known state
  stamp holds it.

#### 3.8.4 Confidence and repeated sightings (stage (a))

- **No decision reads `confidence` today.** `integrate` keeps the best
  (`o.confidence = max(...)`, `semantic_map.py:199`); an object is trusted by its **count**
  (`CONFIRM_N` 3, `:18`, `confirmed` at `:77-79`), not its confidence. So for the model, a
  repeated sighting is the confidence. `confidence` is reported (inventory, the `semantic` event)
  and is the model's own or the profile's `unscored_confidence` (Q34).
- **Merging.** A detection joins the nearest tracked object of the same kind within the robot's
  `assoc_m` (the profile's `error_budget.assoc_m`, `libs/worldmodel/src/worldmodel/objects.py:25`;
  0.5 m for the duck, `DUCK_LIMITS`, `:31`), and the position moves by `max(1/(n+1), 0.3)` of the
  difference (`semantic_map.py:178-189`; `RECENT` is `:17`). Two objects of one kind closer than
  `assoc_m` merge into one: a limit, said here and not fixed.
- **One sighting per answer.** An object is confirmed after three **answers** that contain it
  (three `seq`), so with a 3 s period it takes at least about 6 s after the first sighting, plus
  the model's latency, before `semantic.find` returns it (`find` reads confirmed objects only,
  `semantic_map.py:261-275`; the explorer calls it, `libs/navcore/src/navcore/explorer.py:240`).
  Q35 is whether a model's sighting may count for more.
- **No `forget` for perception, in v1.** `forget` counts a miss for a confirmed object expected in
  view that an answer did not contain, `FORGET_N` 8 in a row (`semantic_map.py:23`, `:205-235`).
  ER 2 returned an empty answer in 20 % of the calls of B2 T1, and `forget` reads the current
  pose and the camera's field (`navigator.py:1859`), not the capture's. Not forgetting means an
  object removed from the world stays in the map; for "go to the red cube" (static) that is
  acceptable, and it is a stated limit. Q35.

#### 3.8.5 What the truth rule forbids (ADR-0022, rule 2)

The navigator sees what a real robot gives it. A real robot with this stack has a camera, a depth
sensor and a model's answer. The rules, from stage (c):

1. **No segmentation, no body or geom identity, no object pose from the renderer** reaches the
   perception process's output or the navigator. The render in the gate program returns RGB and
   depth only (4.2); segmentation is available to tests in `libs/mujoco` and never on the truth
   protocol. A test: `check_image_face` asserts the answer's key set is exactly 4.3's.
2. **The only source of an object's label and place is the model's answer**, converted by the
   profile's camera model and the depth. The vocabulary's nominal sizes are profile values; **a
   test changes the scene's cube size and the point-mode detection's `radius` does not change.**
3. **The prompt carries the labels and nothing of the scene.** `query.labels` is the vocabulary
   and the goal's target (RFC-0052 section 1). A test fills the request from a goal whose scene
   file holds another object list and fails if any scene name appears in the call record's
   `request` (RFC-0052 section 1 holds the same for `surface_z_m`).
4. **The image has no overlay** (4.2): the Observatory's overlay engine is not on the render
   path.
5. **The depth is the sensor's** once an impairment exists (Q23). Until then it is the renderer's
   clean depth and every record says `applied: false` (Q44), so stage (c)'s numbers are
   optimistic.
6. **The navigator is handed `--perception` and, for a robot that declares `sensors.camera`,
   `--camera`**, never the image socket; the Unix sockets are uncounted by `truth_connections`
   (3.3), so the unknown-method test (3.4) and the folder mode are the isolation. In stage (c) it
   is handed neither.
7. **The judge is the referee's.** A goal's verdict comes from the simulator's truth read by
   `outpost-runner referee` (core model, 3). That truth never goes to the perception process or
   the navigator: this RFC adds no path for it. **Truth may judge; it never feeds back.**

#### 3.8.6 Stage (c): where the detections live, and how they are judged

The LEGO navigator holds no semantic map and refuses a camera
(`libs/navcore/src/navcore/generic_payload.py:8-10`, `:28`, `:96-100`: no live map, goal kind
`point` only, `--camera` refused), so in stage (c) a detection cannot enter a map. **Q42**
decides where it lives instead.

| Option | What | Cost |
| --- | --- | --- |
| (i) (recommended for (c)) | The perception process records each finished ask's result (3.2) as the run's perception part. The referee places each answer in the world frame and judges it against the truth after the run. No navigator change | a new stream `answers` (below); stage (c) proves camera, perception and `Detection` and nothing of navigation |
| (ii) | The generic navigator takes `--perception` and holds a semantic map in (c) already | stage (a)'s design (a live map, object limits, Mission Control's refusals) is needed first, and a failure cannot be told from the model's or the navigator's |

**Recommended (i)** for stage (c): it proves camera to perception to `Detection` with no
navigator change, and a miss there is the model's or the conversion's, not a map's. Stage (a)
then adds (ii).

**What (i) is.**

- **The stream.** The part holds two streams, `calls` (RFC-0052 section 2.1) and a new
  **`answers`**: topic `/perception/answers`, schema `outpost.PerceptionAnswer`, one message per
  finished ask, holding the result of 3.2 (without `wall_ns`) with the ask's `frame_id` and
  `request_sha256`, so a detection ties to its call. (`detections` is not free: it is the sensor
  reader's stream of image boxes, `foxglove.ImageAnnotations`,
  `libs/runfile/src/runfile/sensors.py:24`.) The log time is the completion time
  (`answered_at_ns`), as for `calls` (RFC-0052 section 2.1), so the merge places it the same way.
  A detection is in the **robot frame at the capture**, never in the world's.
- **The change it needs**, beside RFC-0052 2.1's changes 2 and 3 for `calls`: `STREAMS` gains
  `answers`, `schemas.schema_for` gains a branch and its equality test, and the stream lists
  of the Workshop's and the sensor reader's `CONTRACT.md` gain it. The computer vision session
  reviews it, as it wrote `calls`. The Observatory shows `perception` as a sensor with these two
  streams (Q7a).
- **The judge.** After the goal ends, the referee reads the recording it holds (1.2: it recorded
  it) and its own truth log (`TruthLog`, samples stamped `wall_ns`,
  `libs/runfile/src/runfile/truthcopy.py:38`). For each answer it takes the truth pose at
  `captured_at_ns` (between the samples on both sides, or the nearest when only one is within
  `MAX_GAP_NS`; amended 2026-12-26, before it was always the nearest, which a fast turn made up to
  0.46 m wrong at 4.4 m; with none the answer is counted `unplaced`), places each detection in the
  world frame, matches it to the nearest scene object of its kind and writes
  **`perception_check`** to `runner.json`: per answer and in total, the answers and detections
  counted, the matches with their error in metres (median and largest), the detections that match
  no object (false; since 2026-12-27 split into the right object at a poor position, a wrong object
  and unexplained), the objects in the camera's field and range at the capture that no detection
  matched (missed; occlusion is not modelled, so a miss is an upper bound), and the counters of
  3.2.
- **Truth judges, and never feeds back.** In (i) **any world placement for judging uses the truth
  pose, on the evaluator side only**, in the referee's process after the goal. The process, the
  gateway and the navigator receive no truth. **Stage (a)'s navigator-side placement uses the
  navigator's own pose estimate at `captured_at_ns`** (the pose trail, 3.8.3), and never the
  truth pose.
- **It is not a verdict and not an evaluation.** `as_expected`, `NO_VERDICT_ANOMALIES` and the
  guardrails are unchanged (a change to any is a change to a gate, AGENTS.md 1a). The run is a
  goal run labelled `build.remote: live` (3.9.4); `perception_check` is a check on the run's
  record, read and not compared as arms. It is never an evaluation or a comparison until B3.
- **How the referee reads the scene's objects for a MuJoCo world** (their kinds and places) is not
  designed here and was not read; it is a build step of c7. **A scene's objects need a visual
  identity a model can name** (a colour, a distinct shape): grey boxes give a model nothing to
  name, so the check proves nothing on them. That is a scene's property, not covered here (3.7,
  section 11).

**Q43. What counts as a correct detection in (c)?** A: the check reports and sets no threshold in
the first run, and the operator sets one after reading it (the numbers are unmeasured, and the
depth is clean, Q44). B: a threshold now, for example an error under the object's radius plus
`assoc_m`. **Recommended A**, because B would be a number with no measure behind it; the check's
fields are the same either way.
**Amended 2026-12-27 (the operator):** a detection matches within 0.25 m of an object of its kind,
else it is false. The first runs gave the number: right answers were at most 0.15 m off, and a
stand-in that called the green cube red had counted as matched up to 1.55 m off. The check still
changes no verdict.

### 3.9 Rate and budget (Revision 1)

Stage (c) builds all of it; stage (a) adds what the navigator does at `final` (3.9.4).

#### 3.9.1 How often, and the profile keys

The rate is a profile number, per robot, with provenance (rule 1; RFC-0044 section 4.1: a block
with `measured` has `why` and a `provenance` that names a kind for every number,
`libs/runfile/src/runfile/profile.py:197-201`, `:473-492`; the kinds are `real-measured`,
`sim-measured`, `datasheet`, `derived`, `chosen` and `assumed`). A remote model is the
simulator's (ADR-0028 decision 6), so the block is in the **sim variant only**, as the duck's
simulated camera is (`robots/duck/profile.json:386`); a real variant that names it is refused by
the loader, which is one of the amendment's four profile changes (RFC-0052 section 4). The block
is a new sensor kind, `perception`, in `profile.SENSOR_KINDS`.

Proposed block, `variants.sim.sensors.perception`:

| Key | Value (proposed) | Kind | Source |
| --- | --- | --- | --- |
| `segment` | `"vision.point"` | (text, no provenance entry) | Q33 |
| `period_s` | 3.0 | `chosen` | start-to-start spacing of asks; above the measured latency of a point call (about 2 s for ER 2) so asks do not queue; detect (2 to 5 s) needs 5 |
| `moving_period_s` (contract 2) | 9.0 | `chosen` | the spacing while the navigator says the robot drives; never under `period_s`; absent: one pace |
| `answer_delay_s` (RFC-0062) | 1.84 | `chosen` | how long an answer takes in a stepped run, where the clock stands while the model works: the median of 90 paid answers of 2026-12-28; read by no other run; absent: a stepped run is refused |
| `max_answer_age_s` | 8.0 | `chosen` | the oldest capture accepted when the answer arrives; above the longest measured detect (5 s) with margin; sets the length of the pose trail (3.8.3) |
| `lost_after_s` | 30.0 | `chosen` | no `answer` for this long raises `perception_lost` (stage (a)) |
| `unscored_confidence` | 0.5 | `chosen` | Q34 |
| `vocabulary.<kind>.radius_m`, `z0`, `z1` | per kind | `assumed` until the object's size is a declared fact | 3.8.1 |
| `vocabulary.<kind>.hue_deg` and the four `colour_*` | optional, all or none: the hues a kind's colour may have, and how much of the square round a point must show one, or the point is dropped with its reason in `dropped` | `chosen` | built 2026-12-29, `colour.py` |

`measured` says "not measured: B2 T1's latencies are one session's, on frames of the computer
vision session's renders"; `why` says what each number does. The numbers above are a
**proposal**. The only measured inputs are the other session's B2 T1 (200 frames): ER 2 points
1.1 px median error, empty answers in 20 % of calls, about 2 s; Qwen3-VL points 99.5 % inside the
box, 3.2 px median error; detect 2 to 5 s. Those are pixel errors, not metres: the metric error
follows the camera model and the depth and is not measured.

**The loop.** One ask in flight at a time. The process asks at `period_s` start to start, but
never starts an ask while one is in flight, so with a slow model the effective period is the
latency (Q38). It asks from the first moment of a goal (the referee's `record.start`) to its end
(`record.stop`, Q27). "Per goal" is the recording per goal of Q21: the process's counters and the
call record are the goal's.

#### 3.9.2 Cost per run

The figure is the operator's, from B2: about $0.0036 per ER 2 call. The cost of a Qwen3-VL call
and of a `vision.detect` call was not given and is not assumed here. The call record carries
`cost_usd` when the reply gave it (`libs/modelgate/src/outpost_modelgate/contract.py:28`,
`gateway.py:55-58`).

| Period | Calls per minute | Per minute | Per 10 minutes | Per 30 minutes |
| --- | --- | --- | --- | --- |
| 3 s | 20 | $0.072 | $0.72 | $2.16 |
| 5 s | 12 | $0.043 | $0.43 | $1.30 |

A goal that runs to its time limit pays for every ask, including empty answers and replies that
were billed and not parsed.

#### 3.9.3 The budget it draws on, and the per-goal cap

- **The vision segment's key**: one LiteLLM virtual key per segment, $5 to start (RFC-0052
  section 5; the key file `OUTPOST_MODELGATE_KEY_FILE_VISION`, section 3). $5 is about 1,388 ER 2
  calls, 69 minutes of one 3 s loop. **The same key serves the Workshop's first use (W1) and B2's
  experiments** (7.2), so a long slow-loop goal can spend the Workshop's budget. A key for the
  perception process alone is Q36.
- **Amended 2026-12-29 (the operator): no fixed number of calls; a goal's time and its money end its
  asks.** This replaces the answer to Q40 and the paragraph below. The operator: "replace the fixed
  picture number with the search's time plus a spending limit of $0.50 per mission that you can
  change". The process gets `max_s` and `max_usd` in `record.start`: it makes at most
  `max_s / period_s` asks (`goal_cap`), and none that would take the goal over `max_usd`
  (`mission_budget`), a new reason of its own, final. The price of the next call is the dearest so far;
  before a reply has named one, and for a reply that names none, 0.01 dollars. A process with a real
  gateway refuses a goal with no `max_usd` (`no_budget`). The runner takes the sum from
  `goal.start`'s `budget.usd` (navigator contract 1.16) and never sends it to the navigator; Mission
  Control gives each step what its request has left. `max_calls_per_goal` is out of the profile. The
  300 s cap is a sensor reader's: the perception process's recording has none, as a search takes minutes.
- **Added 2026-12-30: `names` in `record.start`** (RFC-0061 S5): at most eight things the goal looks
  for, in its own words, asked for beside the vocabulary for that goal only. One the vocabulary lists
  is its row. For any other the profile's optional `unlisted` size is needed (`cannot_name` without
  it), and only a depth gives it a range. The runner sends every perception goal's kinds.
- **The per-goal cap (as it was).** The process stops asking after `max_calls_per_goal` asks and answers
  `unavailable` with `final: true` and the reason **`goal_cap`**, the process's own (3.2).
  Recommended: the cap is the goal's own time limit divided by `period_s`, so there is no new
  constant. The process learns the limit from the `max_s` the referee sends in `record.start`
  (a parameter a reader's `record.start` already takes,
  `libs/sensor/src/outpost_sensor/control.py:165`); that call is refused above the 300 s cap
  (`recorder.py:39`, Q3), so a goal's cap is at most 100 asks at a 3 s period, $0.36 at ER 2's
  price. A profile number is a ceiling above that, not the rule. The goals' own `time_limit`
  guardrail is in the LEGO profiles' capabilities (`robots/ev3-base/profile.json:110`). Q40.
- **Visible spend.** `perception.info.budget` (3.2) gives the key's spend and cap after the first
  call; the run's `/perception/calls` part has every call's `cost_usd`. Mission Control may show
  them; the navigator does not act on them.

#### 3.9.4 What happens at `over_budget` mid-goal

`over_budget` is a gateway reason (RFC-0052 section 1.1), raised from LiteLLM's
`budget_exceeded` reply (`libs/modelgate/src/outpost_modelgate/transport.py:111-134`).

1. The process writes the call record, sets `final: true` and asks no more in this goal. There is
   no retry storm; a later goal asks again and gets `over_budget` at once, if the key is still at
   its cap.
2. **Stage (a):** the navigator keeps the map it has. A confirmed object of the goal's kind is
   still goaled to: `go_to_object` runs on the map, not on the model.
3. **Stage (a):** with **no** confirmed object of the goal's kind, the goal cannot find one by any
   means but exploring on with no sight of the label; Q39 decides whether it ends at once or
   continues to its time limit. In stage (c) there is no navigator rule: the run's record simply
   has no further detections.
4. **The run's label.** The run carries `build.remote: live` (ADR-0028 amendment, rule 2),
   because live calls were made. That text says it is "written only when a live remote call was
   made" and does not say whether a run whose only calls were no-answers carries it. This
   revision proposes that **any live `mode` record in the part sets it**, a no-answer included,
   and asks the computer vision session to confirm (Q40). A run that carries it is a goal run's
   verdict, labelled, and never an evaluation or a comparison until B3.
5. The result says why: `perception: {asks, answers, unavailable: {reason: n}, dropped_late,
   dropped_unplaced, final: reason}`, so a `not_found` is read as "the model was out of budget"
   and not as "the cube is not there".

### 3.10 The goal-kind gate (stage (a), Revision 1)

`capability_refusal` (`apps/mission-control/src/mission_control/goals.py:27`) gives a
`go_to_object` goal two ways in: a robot with a recogniser, or one localised in the site's frame
(`goals.py:42-47`). It refuses a `go_to_object` on a `scene` or `prior` map (`goals.py:36-39`:
"needs a map that grows while the robot moves").

**The gate this revision adds:** a `go_to_object` goal for a **perceived** object needs a robot
whose `capabilities.recognisers` has an entry with `interface: "perception"` that lists the goal's
kind in its `kinds`. Otherwise it is refused with `capability_refusal` and the text "this goal
looks for an object through perception and this robot has no perception recogniser naming
`<kind>`". It sits in `goals.py` beside the other recogniser refusals (`goals.py:42-49`), and the
refusal is a field a client can show.

What must be decided, because `go_to_object` already has a path with no recogniser at all: **how
a goal says it needs perception.** Q41:

- A: a goal parameter (`perceived: true`, or `via: "perception"`), so a goal that names a known
  site object keeps today's rule;
- B: the robot's navigator lists a new goal kind, `go_to_seen`, and the gate is that the kind is
  listed (no change to `go_to_object`'s rules).

Also in the gate: a real goal on a robot that declares perception is refused (3.1, `goals.py`),
and a perception failure refuses the goal while the row says `state: "failed"` (3.3). These two
hold from stage (c).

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

- **An image method, `camera.image`, on a new image socket** that the face serves and the
  perception process holds (Q15, answered; since 2026-12-30 the simulated camera's reader holds it
  too). It returns the frame, its depth and the intrinsics
  (4.3). **`camera.info` and `camera.detect` are unchanged**, and so is the seam-7 socket the
  navigator is handed.
- **`unavailable` lives in the image method and in the perception seam (3.2) only.** A face that
  times out, has no frame or cannot render answers `camera.image` with
  `{status: "unavailable", reason}`, never an empty frame. **Revision 1:** the
  simulated face's reasons are `no_camera` (a robot with no depth camera in its profile) and
  `render_failed`; the real face's are the other session's. `camera.detect` keeps its answer:
  the real face still answers `detections: []` for a stale frame
  (`face.py:140-147`), and `CameraClient.detect` indexes `["detections"]`, so a new state there
  would break every navigator. This follows the reviewer's recommendation and keeps the camera
  seam's navigators untouched. `check_face` tests the image method's two answers.
- **The frame carries `captured_at_ns` and `origin`**, which RFC-0052 section 1 defines
  (`captured_at_ns` is echoed in the answer so a late answer pairs with the state at capture;
  `origin` is `sim`, `recorded` or `real`). **Revision 1:** the face stamps
  `captured_at_ns` with the wall clock at the render call; the renderer has no clock. **The
  perception process refuses every origin but `sim`** (ADR-0028 decision 6); a `recorded` frame
  would also need `people_checked` (RFC-0052 section 1), and a `real` one is the Workshop's use,
  not this process's.
- **The renderer is truth-side. Revision 1, reconciling 4.2 with 4.4: the render runs
  in the gate program, through the truth protocol (4.4), not in the face's process.** Only the
  gate's `MjData` has the chassis's tilt and the track joints (the face reads a pose, which is x,
  y and yaw); the accepted text of this bullet said the face's process. The face asks the gate
  for the render, stamps the frame, encodes it and answers. The render returns **RGB and depth
  only**: segmentation is available to tests in `libs/mujoco` and never on the truth protocol
  (3.8.5, rule 1). The render takes the gate hardware's lock and advances the world first
  (`_advance()`), so the pose and the image are one instant, on one render thread, as the EV3
  gate's reads do (`apps/ev3-gate/ev3_sim_mujoco.py:65` is the `RLock`; `_advance` is called at
  `:111`, `:116`, `:122` and `:139`, and `sim_truth` is `:136-139`; the NXT's gate was not
  read). **The render path has no overlays**: the image is the camera's own view, not drawn by the
  Observatory's overlay engine (`apps/observatory/src/observatory/video/engines/overlay.py:126-129`
  draws wedges, object boxes and labels from the truth); a model that saw those would be handed
  the truth.
- **The depth carries the impairment when there is one** (Q23, answered; the first build is
  Q44): the image method applies the profile's depth impairment and says so in the frame (4.3).
  The face does not hold the preset today (the referee reads it at `navapi.py:123`,
  `impairment_in_force`); how it reaches the face is a build step.
- **The contract goes to version 2** (Q14, answered: bump). RFC-0052 leaves the version to this
  RFC (its section 9, item 2, and open question 6). A `hello` of another value is refused, so
  every reader of 1 refuses a face on 2; 4.5 lists them. The schema and an amendment of ADR-0042
  decision 4 are part of the change.

### 4.3 The image method

**Revision 1 rewrites this section.** It takes the 11 changes the computer vision
session asked for after checking the accepted keys against its renderer
(`docs/wip/CAMERA-IMAGE-CHECK.md`, section 3, on that session's branch and not yet on `main`).
The renderer is `libs/mujoco/src/outpost_mujoco/render.py`, built and tested on the `b2-vision`
branch (`3f291177`) and **not on `main`** (4.6, step 0).

On the image socket (newline JSON-RPC 2.0, Unix, its holders named in Q15). Its `hello` answers
`{name, version, contract: 2, methods: ["camera.image"]}`. The result keys are the **proposal of
this RFC**, to settle with the sensor owner; the frame's keys are RFC-0052 section 1's.

| Item | Value |
| --- | --- |
| Method, params | `camera.image`, none: **a render at the call**, at the size the profile's camera names (the face does not resize). The simulated face holds no frame and no buffer, and the renderer has no clock |
| Answer | `{status: "answer", frame, depth, intrinsics}` or `{status: "unavailable", reason}`; the simulated face's reasons are `no_camera` (a robot with no depth camera in its profile) and `render_failed` |
| `frame` | `{id, width, height, encoding, data, captured_at_ns, origin}`. `encoding` is `"png"` from the simulated face (a standard-library encoder on `zlib` and `struct`) and `"jpeg"` stays in the list for the real face; `data` is the base64 of the file's bytes; `origin` is `"sim"` here. **`id` is the sensor's name, a hyphen and a six-digit counter**, as RFC-0052's example `cam0-000123`. **`captured_at_ns` is the face's wall clock at the render call** |
| The camera frame | **OpenCV: x right, y down, z forward.** (The robot's frame is REP-103, x ahead and y left, as the profile's `mount` is; the conversion is the perception process's, 3.8.1) |
| Pixel convention | the origin is the image's top-left corner, so **the first pixel's centre is (0.5, 0.5)**; `cx = width / 2` and `cy = height / 2`; **`fx = fy`** (square pixels). An OpenCV calibration puts the first pixel's centre at (0, 0), half a pixel away; RFC-0052 section 1 uses the corner origin too |
| `depth` | `{width, height, encoding: "uint16-mm", data, impairment}`: row-major, base64, the same size as the frame and pixel-aligned with it (one simulated pinhole). **A value is `round(metres * 1000)`, clipped to 65,535, and 0 means no return.** **The depth is z along the optical axis, not the ray's length.** 0 is also a surface nearer than the profile's `range_min_m`: **the face applies that, the renderer does not** (it zeroes only what lies beyond its far plane). `impairment` is **`{applied: bool, preset: string or null}`**, `{applied: false, preset: null}` in the first build (Q44), so a reader knows whether the numbers are clean |
| `intrinsics` | `{fx, fy, cx, cy, width, height}`, in pixels, **derived in one place from the profile's `hfov_deg`, `width_px` and `height_px`**: `fovy = 2 * atan(tan(hfov / 2) * height / width)` (69 degrees at 640x480 gives 54.54), `fx = fy = (height / 2) / tan(fovy / 2)`. They equal the renderer's `Camera` properties of the same names |
| The profile keys | **No new key is needed except `impairment`.** The profile's sensor kind `depth_image` already has `width_px`, `height_px`, `hfov_deg`, `encoding`, `range_m`, `range_min_m`, `rate_hz`, `frame`, `sensor` and a `mount` with `pitch_deg` (`libs/runfile/src/runfile/profile.py`, `SENSOR_KINDS`; the `sensor` key names the sensor page, `oak` or `d435`, so no `kit` key: the loader refuses one). `impairment` is a field of `tof8x8` and not of `depth_image`, so it is the one new field, with its provenance. The accepted text said the width, height and focal lengths "need new profile keys"; that was wrong |
| Size | **the longest side is at most the gateway's limit** (1,024 px unless the registry says another, RFC-0052 section 1; 4 MB), and **the host sets the model's `offwidth` and `offheight` from the profile's size**: MuJoCo's default buffer is 640x480, and a render of 800x600 raises `ValueError` ("Image width 800 > framebuffer width 640"). **This is checked when the perception process starts**, from the registry and the profile, and is not a per-call `refused`: a profile that does not fit fails once, early. The gateway still refuses an oversize image at the call, as a backstop; the face and the process do not resize. Raw 640x480x3 is 921,600 bytes, under 4 MB before PNG |
| Depth's consumer | C2's range: the perception process turns a pixel into a robot-relative disc with it (3.8.1). Without depth, a detection has a bearing and no range, and C2 would have to drop `range_m` |
| `origin` other than `sim` | refused by the perception process (4.2) |

### 4.4 Two kinds of LEGO robot: vanilla and augmented

This RFC assumed a render that does not exist for the LEGO robots. The operator's answer to Q28
(2026-12-25) splits them: "LEGO will get my depth cameras mounted later. For now they are as they
are, so we will have vanilla LEGO and augmented LEGO; approach it like that."

- **Vanilla LEGO** is today's bodies with no camera. **No perception, no image method, and nothing
  in this part applies to it.** Its runs and its goals are as they are.
- **Augmented LEGO** is a body with a depth camera mounted: the OAK-D Lite or the D435f kit of
  [RFC-0039](RFC-0039-lego-sensor-kits.md) section 2.1. **Revision 1: it is a
  separately registered robot with its own profile, and it has no robot file.** The accepted
  text said a body with a kit is "a robot file and a profile variant in Mission Control"
  (RFC-0039 section 2.1 says the same, and so does this RFC's accepted 4.4); that contradicts the
  core model, in which a robot with environment entries has no robot file (AGENTS.md, core model
  3). The first augmented robot is **`ev3-base-oak`**: the EV3 base's body with a depth camera,
  in the simulator only (the operator, 2026-12-25; the computer vision session's RFC-0039
  revision, its Q-B and Q-C, which also holds the kit, the mount and the profile block). It is
  the only LEGO robot that has perception. The RFC-0039 revision is proposed and on that
  session's branch, not yet on `main`.
- **What the augmented LEGO's simulated camera needs** (not built; the facts are read in code):
  - `libs/simhost/src/outpost_host/face.py` says a host kind with no camera socket (the LEGO
    kinds) has no face yet. The `mujoco` kind's `socket_of` gives `robot` and `depth` only
    (`libs/simhost/src/outpost_host/mujoco.py:147-150`), and `kinds.socket` (`kinds.py:109-112`)
    says the LEGO kinds have `robot` and `depth` sockets only.
  - `outpost-runner face` exits when the host has no camera socket or no truth
    (`libs/runner/src/outpost_runner/face.py:32-35`), and the face's truth gives a pose only
    (`CameraServer._truth`), not an image.
  - So it needs, **Revision 1:** an **image socket** name for the `mujoco` kind
    (`kinds.py`, `mujoco.py`, `host.py:64-65`, whose `SOCKETS` has `camera` but not an image
    socket), given **only when the profile declares a `depth_image` sensor with
    `source: "image"` and the host has truth**, as the RFC-0039 revision's R5 words it; a face
    that serves that socket and **no navigator-facing camera socket** for a LEGO robot, so the
    runner hands the navigator no `--camera` (3.1); the socket in the `/environments` row and `up.json`
    (`service.py:315`, `:474`, `:642`); and, **in the gate program, a render through the truth
    protocol**, which is where the render runs (4.2), since only the gate's `MjData` has the
    chassis's tilt. That is a feature of its own.
- **Where it is designed.** With RFC-0039's sensor kits, in its revision of 2026-12-25 (proposed).
  **RFC-0053's part 4 covers the contract (the image method of 4.3) and the face's side**; the
  augmented LEGO's render must meet 4.3. **Revision 1:** the duck's face render is no
  longer named as a candidate first server; the duck in Pollen, (b), is not pursued now.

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

**The live look (built 2026-12-30, on stand-ins only).** For a person who watches the live picture
the perception process may ask a second model, one that costs nothing, what it sees
(`runner.look`, libs/runner/CONTRACT.md): at most once every 5 s, one ask at a time, and none when
nobody calls. With one model for both, the look gives way while a goal asks: measured 2026-12-30,
a goal's ask took 2.5 s with a look in flight and 1.6 s without. It is apart from the goal's asks:
not recorded, not scored, not remembered, and not given to the navigator.

**Amended 2026-12-31 (the operator): the live look has no model of its own.** It uses the one the
robot's profile names for its goals, and asks their question. While a goal asks, the picture shows
the goal's own latest answer and nothing more is asked. With no goal it asks when the view is
another than the one it has an answer for, at most once every 5 s, and only while somebody watches.
That model may cost money: each robot's live picture may spend `gateway.look_usd_per_day` of the
installation in a day (0.5 dollars unless it says otherwise), kept in the camera process's state
folder. The profile's `look_model` and `look_coords` are gone; no profile had them.

**Amended 2026-12-30: a second holder, the simulated camera's reader.** The host service starts
`outpost-sensor serve --device simcamera` on the image socket of a simulated robot whose depth
camera is rendered, so Mission Control can show the picture (`libs/sensor/CONTRACT.md`, "The
simulated camera"). What Q15 protects stands: the navigator gets neither the image socket nor the
reader. The reader's row keeps its `ws` address, so `reader_routes` counts a navigator that connects
to it (ADR-0022, expected 0), and names no `control`, so no goal records through it. The reader
asks for a picture only while somebody watches. Not measured: what watching costs a drive.

**Q23. Does rendered depth carry the depth impairment? Answered: yes, impaired, and the frame says
so** (the `impairment` field of 4.3). The simulator's depth is degraded to a real sensor's noise
(`tof@` preset in the run's identity, `libs/runfile/src/runfile/build.py`); rule 1: the numbers are
the profile's.

**Revision 1 to Q23: the first build renders clean, and the frame says so.** Q23's
answer is that rendered depth carries the depth impairment and the frame says so. The renderer's
depth is clean geometry, and the profile's `depth_image` kind has no `impairment` field today (4.3),
so `{applied: true}` cannot hold at the first build. The first build answers
`impairment: {applied: false, preset: null}`. That amends Q23's answer for the first build, so it
is a question for the operator:

**Q44. Does the first build render clean depth?** A: yes, clean first with `applied: false` in
every record, and impaired depth after stage (c) has proved the loop; stage (c)'s numbers are
optimistic until then. B: hold stage (c) until an impairment exists, which needs the new
`impairment` field, a fitted noise (the sensor pages hold `depth_noise_px` as null, "not fitted")
and its place on the render path. **Recommended A**: B delays proving camera to perception to
`Detection`, which does not depend on the noise; the check of 3.8.6 reports `applied` beside every
number, so no clean-depth result can be read as an impaired one.

### 4.6 Build steps

Q14's bump is **one atomic commit, written by this session**, so no client or server is left on 1
while another is on 2 (`docs/process.md`, rule 5). **It lands together with the first camera
server that serves `camera.image`, not before.** **Revision 1: that server is the
augmented LEGO's (`ev3-base-oak`, 4.4)**; the accepted text also named the duck's face render,
which is not pursued now. A bump with no server of the new method would move every face and
client to 2 for nothing. Until then its tests use a **stub image face**, and the perception
process's tests use the same stub. The commit changes the rows of Q14's table: the contract and
its sensor copy with their tests; the real face's `hello` and its test
(`libs/sensor/src/outpost_sensor/face.py:137`, `test_face.py`); the two clients; the simulated
face (`hello`, the image method, `unavailable`); the host service's adopt check and its tests; the
duck's tests; and the documents of the table's last row.

0. **Revision 1: `outpost_mujoco.render` lands on `main`**, from `b2-vision`
   (`3f291177`), by the computer vision session. It is truth-side code that no navigator, runner,
   duck or Mission Control unit may import (its own docstring and the boundary self-test in that
   commit); only the gate programs import it. 4.4's render and step 2 build on it, so its landing
   is a step before step 2.
1. The image method's check in `check_face` (and the byte-equal copy), the `unavailable` answer
   with the reasons of 4.3, and the tests for 4.3's table.
2. The simulated face's image method **for a host that has a camera and a truth-side render**:
   the gate program's render through the truth protocol (4.4), the host's `offwidth` and
   `offheight` from the profile, and the face's stamp, PNG encoding, millimetre conversion and
   `range_min_m`. Today that is no robot; **Revision 1: it is `ev3-base-oak`** (the
   RFC-0039 revision's R8 order). Its depth impairment is `applied: false` (Q44); a preset reaches
   the face when an impairment is built (Q23).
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

**Revision 1 updates this section.** A render has been made: the computer vision
session rendered the EV3 base in an empty 6 m square world with MuJoCo 3.10.0 and EGL on
2026-12-25, at 640x480 (and 800x600 and 1,024x768, which raised the buffer's `ValueError`), with a
15 degree downward pitch, and the floor's depth matched the analytic value to 1e-6 m for 0 to 2 m
(`docs/wip/CAMERA-IMAGE-CHECK.md`, the other session's, on its branch). A PNG encoder on `zlib`
took 2.5 ms at 640x480 and a colour and depth render 9.5 to 14.2 ms, on one machine whose GPU was
not identified.

Not verified:

- Pollen's simulator may not render a frame; the duck's perception stays out, and (b) is not
  pursued now.
- A render of a world with boxes and a colour check of the image (only the floor was compared);
  any render inside a gate program, or of the duck.
- That the pose and the image are one instant: the render takes the hardware lock and advances the
  world (4.2), which was read in the EV3 gate's code and not run for a render.
- The wire: a 1 to 2 MB JSON line on the face's Unix socket (the face's server code has no line
  limit that was found, and none was tried), and PNG size on a real scene.
- Whether a real OAK or D435f depth stream is millimetre `uint16` (from memory, not read), and
  whether a real depth is aligned to its colour image.
- Whether the gateway's 4 MB counts the decoded bytes or the base64 text (RFC-0052 does not say).
- The image method's keys are a proposal; depth's range and noise are not specified here.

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

**Revision 1:** C2 is stage (a) of the slow loop (3.5). Stage (c) is not C2: it has no
navigator, and its live run is read and labelled `build.remote: live`, never compared as arms.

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
| 5 (Revision 1) | 4, the camera contract 2 (the one atomic commit), **landing with the first camera server that serves `camera.image`: the augmented LEGO's (`ev3-base-oak`, 5a)**, not before | that server; `outpost_mujoco.render` on `main` (4.6, step 0); the other session's review of the `libs/sensor` rows (Q14's table). Its tests use a stub image face until then |
| 5a (Revision 1) | the augmented LEGO's simulated camera: `ev3-base-oak`'s profile and registration, the gate program's render through the truth protocol, the image socket (Q28; the RFC-0039 revision's R8 order) | RFC-0039's revision accepted; `outpost_mujoco.render` on `main`; Q44's answer |
| 6 (Revision 1) | **stage (c)**: 3, the perception process, the referee's check, and no navigator change (3.5, c0 to c9) | part 1 (H1) **and rows 5 and 5a**: the augmented LEGO's face (deferred by the operator on 2026-12-25: no robot renders today, so it is not built on the stub). Its spec (3.2, 3.3) stays frozen as the interface. Q42 to Q44, Q33, Q34, Q36 to Q38 and Q40 |
| 6a (Revision 1) | **stage (a)**: the generic LEGO navigator's `go_to_object` in MuJoCo on `ev3-base-oak`: its design (3.5, a0), navigator contract 1.13 and `--perception` (3.4), the seam socket, `PerceptionClient`, the pose trail, the catalogue and the goal-kind gate (3.5, a1 to a5). The arm's steps also claim navigator contract 1.13 (`docs/wip/ARM-STEPS.md`, A8): whichever lands second takes 1.14 | stage (c) run and read; a0's design accepted by the operator; Q31, Q32, Q35, Q39 and Q41 |
| 7 (Revision 1) | 7, C1 and C2: C2 is stage (a) | parts 3 and 6, **and the augmented LEGO's simulated camera (Q28)**: C1 and C2 run only on augmented LEGO; **C2 is judged only once the lockstep simulator (B3) exists** (7.1) |
| - | 5 stage 2, the typed `language.goals` | the language segment's own RFC (RFC-0052 section 8) |
| - | 6, the ADR-0028 amendment | the other session's draft |

Section 1's hand-off covers every path that writes an official run with a reader beside it (the
referee, the batch courses, `bench run`); this RFC knows of no second way left.

**Revision 1: the order inside the slow loop** (the operator, 2026-12-25: (c) first,
then (a); (b), the duck in Pollen, is not pursued now).

1. **Stage (c).** What it builds: the augmented robot and its render (rows 5 and 5a), the
   perception process, its two streams, the profile block, the host service's program, the
   runner's counts and the referee's check against the truth (3.5, c0 to c9). What it needs from
   others first: H1 (row 3), the renderer on `main`, the RFC-0039 revision accepted. The order
   inside it: the contract and checker (c2), the converter and the loop (c3) against the stub image
   face and a stand-in model; then the render, the host and the face (rows 5 and 5a); then the
   referee's check (c7) on the stand-in; then the live model with the budget of 3.9 (c9).
2. **Stage (a).** What waits for it: everything on the navigator's side. The seam socket and
   `--perception` (3.2, 3.4), navigator contract 1.13 and its files, `PerceptionClient`, the pose
   trail (3.8.3), the semantic map's integration (3.8.4), the catalogue's entries (Q32), the
   goal-kind gate (3.10) and the generic navigator's `go_to_object` itself (3.5, a0). It starts
   when stage (c) has run and its `perception_check` has been read, because the first measured
   errors decide the numbers stage (a) depends on: `assoc_m` against a cube's size, the period,
   and how many answers confirm an object.

**Milestone A's instrument.** Part 2 (the navigator's environment, `remote.py:277`) and part 1
(`truthcopy.py`, `Remote.__init__`) change the path milestone A's runs are written on, and A's
final round compares against `b371fb51`. Each lands before that round starts or after it ends,
never during it, and the round's record names which were on main.

## 9. The operator's questions, numbered

The operator answered Q1 to Q27 on 2026-12-25, in the session that drafted this RFC. "Differs"
marks an answer that is not the recommendation; the text above agrees with the answer. **Q28 and
Q29 came from the computer vision session's review and were answered the same day.**

**Revision 1 adds Q30 to Q44.** Q30 was answered by the operator on 2026-12-25 (the
path: (c) first, then (a)); Q31 to Q44 are open, each with options and a recommendation. A "(c)"
or "(a)" in the Part column says which stage the question belongs to.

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
| Q15 | 4 | Who may call the image method | a second socket only the perception process holds | a perception-only socket; amended 2026-12-30: also the simulated camera's reader, never the navigator |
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
| Q30 (Revision 1) | 3 | Which navigator and robot first runs "go to the red cube" in MuJoCo, and in what order? Options of the draft: (a) the generic LEGO navigator gains `go_to_object` on an augmented LEGO; (b) the duck in Pollen, if it renders a frame; (c) the slow loop without navigation first | none: the draft left it to the operator | **answered: (c) first, then (a); the robot is `ev3-base-oak`, the EV3 base registered separately with a simulated depth camera; (b) is not pursued now** |
| Q31 (Revision 1) | 3 | Do `seq`, `captured_at_ns`, `answered_at_ns`, `final` and `dropped` belong to PERCEPTION_CONTRACT 1? A: yes, nothing is built against it (3.2). B: leave them out and bump later | A | **answered (the operator, 2026-12-25): as recommended** |
| Q32 (Revision 1) | 3 (a) | Where does a perception kind get its catalogue entry? A: `kinds.json` gains the vocabulary's kinds by hand. B: the navigator builds an entry from the profile's recogniser `kinds` at start (`movable`, landmark 0.0), so `kinds.json` is not edited | B: one source (the profile, rule 1); a test that no perception kind is a landmark | **answered (the operator, 2026-12-25): as recommended** |
| Q33 (Revision 1) | 3 (c) | Which segment does the loop ask, and with which labels? A: `vision.point` (ER 2: 1.1 px, about 2 s; size from the profile's nominal). B: `vision.detect` (2 to 5 s, a box gives a size). C: point, and detect once on a new object. Labels: the vocabulary with the goal's target first, or the goal's target alone | A with the vocabulary; `segment` is a profile key, so B is a profile edit and a new arm | **answered (the operator, 2026-12-25): as recommended** |
| Q34 (Revision 1) | 3 (c) | A model with no confidence (ER 2): what number does `Detection.confidence` carry? A: `unscored_confidence`, a profile number (0.5, `chosen`), `evidence.scored: false`. B: 1.0. C: refuse the model's answers until it scores | A | **answered (the operator, 2026-12-25): as recommended** |
| Q35 (Revision 1) | 3 (a) | Does a model's sighting ever count for more than one, and does perception forget? A: one answer, one sighting; `forget` not called (3.8.4). B: a profile `confirm_n` for perception. C: call `forget` with the capture's pose and a miss counted only for an `answer` with at least one detection | A for v1; B if confirmation takes too long in a goal's time (measure) | **answered (the operator, 2026-12-25): as recommended** |
| Q36 (Revision 1) | 3 (c) | Which key pays for the loop? A: the vision segment's shared key ($5). B: a second key for the perception process (RFC-0052 section 3 names keys by segment, so a name is needed). C: raise the vision cap | B or C: the operator mints keys; A lets a goal spend the Workshop's budget | **answered (the operator, 2026-12-25): as recommended** |
| Q37 (Revision 1) | 3 (c) | How does a pixel become a range? A: the depth at the pixel from `camera.image`, the median of a small window. B: ground-plane intersection from the mount and tilt (a floor object only). C: A with B as the fallback when depth is 0 (no return) | C; the result says which it used (`evidence.ranged_by`) | **answered (the operator, 2026-12-25): as recommended** |
| Q38 (Revision 1) | 3 (c) | Is the period start to start with one ask in flight, or after the previous returns plus a gap? A: start to start, never two in flight (3.9.1). B: a gap after each reply | A | **answered (the operator, 2026-12-25): as recommended** |
| Q39 (Revision 1) | 3 (a) | At `over_budget` (or any `final`) mid-goal with no confirmed object of the goal's kind: A: continue exploring to the time limit. B: end the goal at once `failed`, reason `perception_over_budget`. C: B, and the run has no verdict (`as_expected` null, a new entry in `NO_VERDICT_ANOMALIES`, `goals.py:19`, as `rtf_low` has) | B; C only with the operator's go: the list decides verdicts, so adding to it is a change to a gate (AGENTS.md 1a) | **answered (the operator, 2026-12-25): as recommended** |
| Q40 (Revision 1) | 3 (c) | The per-goal cap, and what sets `build.remote: live`. Cap: A: derived from the `max_s` the referee sends in `record.start` divided by `period_s`, no constant. B: a profile `max_calls_per_goal`. Label: any live-mode record in the part sets it, a no-answer included (3.9.4); the computer vision session confirms | A with a profile ceiling, and "any live record" | **answered (the operator, 2026-12-25): as recommended** |
| Q41 (Revision 1) | 3 (a) | How does a goal say it needs perception? A: a goal parameter on `go_to_object` (`goals.py`'s gate reads it). B: a new goal kind in the navigator's `goal_kinds` | A: with Q30 answered, stage (a) is `go_to_object` itself | **answered (the operator, 2026-12-25): as recommended** |
| Q42 (Revision 1) | 3 (c) | Where do stage (c)'s detections live, since the LEGO navigator holds no semantic map and refuses a camera? (i) the perception process records each answer as the run's perception part, and the referee places and judges it against the truth after the run, with no navigator change; (ii) the generic navigator takes `--perception` and holds a semantic map in (c) already (3.8.6) | (i) for (c): it proves camera to perception to `Detection` with no navigator change; (a) then adds (ii). In (i) any world placement for judging uses the truth pose on the evaluator side only; (a)'s navigator-side placement uses the navigator's own pose estimate at `captured_at_ns` | **answered (the operator, 2026-12-25): as recommended** |
| Q43 (Revision 1) | 3 (c) | What counts as a correct detection in (c)? A: the check reports and sets no threshold in the first run. B: a threshold now (3.8.6) | A: the numbers are unmeasured and the depth is clean | **answered (the operator, 2026-12-25): as recommended** |
| Q44 (Revision 1) | 4 (c) | Does the first build render clean depth, amending Q23's first build? A: yes, `impairment: {applied: false}` in every record, impaired depth after (c) proves the loop. B: hold (c) until an impairment exists (4.5) | A | **answered (the operator, 2026-12-25): A, clean first, impaired after (c)** |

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
- **Revision 1:** stage (c)'s scene objects. A model can name an object only if it
  looks like something: a colour, a distinct shape. A scene of grey boxes gives it nothing to name,
  and the check of 3.8.6 then proves nothing. Which objects a MuJoCo scene holds, and what they
  look like, is not designed here; it is the scene's owner's. The referee's reading of a scene's
  objects for that check, the generic navigator's `go_to_object` design (3.5, a0), the cost of a
  `vision.detect` call and of Qwen3-VL, and the metric error of a point or a box are not covered.

## 12. Not verified

- Every file and line in this RFC was read on `main` at the head named in the commit, on
  2026-12-25; none of the designs was run. Where the design is from the stopped session, its test
  is red and its code is not built on.
- The allowlist's names are a guess until step 2.4.3 runs.
- The gateway's interfaces are cited from RFC-0052 as it is on `main`, read on 2026-12-25; none
  was run against this RFC's designs.
- Whether the Workshop's owner and the Observatory's owner accept the egress and keys the gateway
  brings to their servers is the gateway RFC's question, not this one.
- **Revision 1:** the file and line numbers of 3.1 to 3.10 and 4.2 to 4.8 were read on
  `origin/main` at `aba69537` on 2026-12-25, by reading the code; nothing was run, and the
  gateway's code was read, not called. The renderer is not on `main` and was not read by this
  session: what 4.3 says of it is the computer vision session's check
  (`docs/wip/CAMERA-IMAGE-CHECK.md`), run once on the EV3 base in an empty world on 2026-12-25.
  The RFC-0039 revision, `ev3-base-oak`'s profile and its registration are proposed on that
  session's branch and were read from it, not from `main`. The gate programs' render through the
  truth protocol, the stream `answers`, the `perception` sensor kind, the referee's check and
  every number of 3.9.1 are designs and proposals with no code. Whether `libs/modelgate` returns
  what 3.2's `perception.info.budget` needs after the first call was read in `gateway.py`, not run.

# RFC-0053: The runner and host side of the model gateway

**Status:** Proposed, 2026-12-25. A draft for the operator's decision. Nothing in it is built.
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
and 5. The arm plan, its steps and the gateway's draft contracts are on the `arm-plan` branch
(`docs/wip/ARM-PLAN.md`, `ARM-STEPS.md`, `ARM-MODELGATE.md`); they are not on `main` and are not
linked here.

## Summary

Two other sessions work on a model gateway: one library, `libs/modelgate`, through which a vision
or planning model such as Gemini Robotics-ER 2 is reached. The computer vision session owns that
library and its own RFC (the gateway RFC, RFC-0052 on the `arm-plan` branch) and ADR. This RFC is
the robotics lab session's part: what the **runner**, the **host service**, **Mission Control**
and the **camera contract** must do so that a model call can sit beside a navigator without
breaking the truth rule.

It has seven parts. Each has a design, the options that are open, the operator's questions,
build steps, the AGENTS.md rule 5 comparison and what was not verified:

1. H1: a sensor reader's recording enters the official run (the hand-off to `TruthCopy.add_part`).
2. The navigator's environment becomes an allowlist, with a canary test.
3. The perception process, the one program that talks to a model for a navigator.
4. The camera contract's second version: an image and its depth.
5. Mission Control's `LlmPlanner` moves onto the gateway.
6. The ADR-0028 amendment: what a remote model's identity is (this session's part).
7. Track C of the navigator v2 plan becomes a consumer of the gateway.

Build order after acceptance (section 8): **part 2** (independent of everything), then **part 5
stage 1 with the scoped token** (the operator's second use case), then **part 1**, then **parts 4,
3 and 7** (C1, C2) once the gateway's interfaces are frozen. Part 6 is a document, written with the
other session.

## The gateway's interfaces: cited, not copied

The gateway's request and answer JSON, its call record and its key-file convention are the
computer vision session's, in RFC-0052 (on the `arm-plan` branch, not yet on `main`, so cited by
number and never linked) with ADR-0044, as committed at `cbe7eb8e` on that branch. This RFC does
not copy their tables; it cites them by section, and where it needs one it says so.

| What this RFC needs | Where it is | Used by parts |
| --- | --- | --- |
| the request and answer, per segment (`vision.*`, `planning.propose`, and `planning.goals`, provisional), the frame object (`captured_at_ns`, `origin`) and the six `no_answer` reasons, `unavailable` among them | RFC-0052 sections 1 and 1.1 | 3, 4, 5, 7 |
| the call record, and how it reaches a run (stream `calls`, schema `outpost.ModelCall`, topic `/perception/calls`, sensor name `perception`) | RFC-0052 sections 2 and 2.1 | 1, 3 |
| the key-file convention (`OUTPOST_MODELGATE_KEY_FILE_<SEGMENT>`, a path only, mode 0600) | RFC-0052 section 3 | 2, 3 |
| the sealed cache, `remote@<sha8>` and replay | RFC-0052 section 4 | 6 |
| the perception process and the boundary rows | RFC-0052 sections 6 and 7 | 3 |
| the amendments it carries; the camera contract's version is left open to this RFC (9.2, 12.6) | RFC-0052 sections 9 and 12.6 | 4, 6 |
| the language segment, deferred; the loopback proxy `modelgate serve` and its ledger | RFC-0052 sections 8, 2.2 and 12.1 | 5, 7 |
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
- `libs/runner/CONTRACT.md:368-369` says ADR-0022's amendment of 2026-12-17 is "Proposed, not
  accepted". ADR-0022 says the operator accepted it on 2026-12-17. The ADR is right; the contract
  is stale and is corrected in this RFC's commit.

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
Recommended: refuse, because a run that is meant to carry a recording and silently lacks it is an
evaluation with a missing arm. **The cost:** the Workshop's server takes the controller before the
first `streams.start`, `streams.stop` or `settings.apply` and keeps it (`apps/workshop/CONTRACT.md:373-376`),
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

**Q7. Batch courses and `bench run` record no reader.** The runner's batch courses write their run
through `remote.py`, not the referee, and `bench run` has its own path. AGENTS.md says a path that
works only in the referee is a gap. Recommended: accept the gap for this step, name it in
`CONTRACT.md`, and add the batch courses' hand-off when a robot with a reader is evaluated by one.
This is the operator's to accept.

### 1.4 Build steps

1. Correct `libs/runner/CONTRACT.md:368-369` ("Proposed, not accepted" to accepted) (done in this
   RFC's commit).
2. `hostsession.reader_control(row)`: the one reader's control address; none for a failed reader.
3. `partrecord.py` (the stopped design): the referee's controller client, standard library only.
4. `NavRunner` takes the control address from `served_by_service`; `goal.start` records before
   the navigator is asked; `GoalWatch` adds the part before the first pump, stops it before the
   last, and writes `part` and `part_refused` to `runner.json`.
5. Test, in `libs/runner/tests`: the real host service starts a stand-in reader (the registration's
   temporary `reader` switch and the fake it started are gone, `libs/simhost/src/outpost_host/reader.py:9`
   and ADR-0042's amendment of 2026-12-22; the stopped branch's test used the sensor catalog's
   `fake` driver, and **that this still starts is not verified**, so the build names the device
   before it relies on it); a goal run
   ends with the reader's topics in the official run's MCAP and in its `parts`; a recording with a
   non-sensor topic is refused; a held controller refuses the goal (if Q2 is refuse).
6. **Test that the referee's own control connection is not counted in `truth_connections`:** with
   the controller held, the run's `truth_connections` is 0 and the navigator's own connection to
   the control address, made by a stand-in, is counted as 1.
7. Q1's option A in `libs/simhost/src/outpost_host/reader.py`, if chosen.
8. **The part's program name is not H1's.** `runfile.sensors.part_entry` writes
   `program: "outpost-sensor"` for every recording (`libs/runfile/src/runfile/sensors.py:100`),
   which misdescribes a perception process's part. RFC-0052 section 2.1 (required changes 1 to 4)
   gives that change, the schema and the stream to the computer vision session: `part_entry` reads
   `program` from the recording's metadata (`reader.program`), defaulting to `outpost-sensor`. H1
   depends on it and does not build it.

**Q7a. The viewers' reading of `/perception/calls`.** A viewer lists a `/<sensor>/<stream>` as a
sensor (RFC-0052 section 2.1, second bullet; ADR-0042 decision 8's table). Whether the Workshop and
the Observatory show it as calls or ignore it is theirs and the computer vision session's; H1
changes neither. Listed so it is not lost.

**Q21. One perception recording per goal, or one file for the process's life?** The merge already
cuts a recording by the run's windows: a record before the first window or outside one is dropped
and counted (`outside`, `libs/runfile/src/runfile/truthcopy.py:336-346`, `_part_head`). So either
works. **Per goal** (the referee's `record.start` and `record.stop` at each goal, as for a reader):
one file per run, no cutting, the same hand-off as a reader. **One file for the process's life**:
the file is cut per window at merge, but a sensor is merged once per run (`part_entry`), the file
grows without end, and a goal's part would hold records of other goals' windows only as `outside`
counts. Recommended: per goal. It needs the perception process to answer `record.start` and
`record.stop` (Q6).

**Q22. Who writes the recording's metadata?** `part_entry` needs `outpost.recording` metadata with
`sensor`, `reader.version` and the program name. Today the writer is in `libs/sensor`. Options:
the writer moves into `libs/runfile` (both programs import it); or the perception process writes
its file itself with `runfile.mcapio` and its own metadata. Recommended: the second, since the
perception process may not import `outpost_sensor` (RFC-0052 section 7) and a move of
`libs/sensor`'s writer is that session's change. RFC-0052 section 2.1 (required change 4)
recommends the same, with a test holding the keys equal to the recorder's. The program name is
the computer vision session's step (1.4, step 8).

### 1.5 Rule 5: before and after

The change can move a robot's behaviour only through the referee's extra connection and a goal
that now refuses. **Before:** the existing sensor-recording tests and the official run's digests in
`test_part_merge.py`, taken before the change. **After:** the same tests, and the same core-path
run on a robot with no reader (`make test-core-path ROBOT=nxt-shooterbot ENV=mujoco`, `ROBOT=ev3-base`,
`ROBOT=duck ENV=pollen`): the run must be byte for byte what it was, because nothing here runs
without a reader. A second run, with a stand-in reader attached (1.4 step 5), shows the reader's
records in the official run, placed by the navigator's clock.

### 1.6 Not verified

- The stopped branch's test is red; no part of the design has run to green.
- Whether the referee as controller conflicts with the Workshop's use of the controller in a real
  session is not measured.
- The merge's behaviour with a recording longer than 300 s, and with two readers, is not tested
  (one reader per robot is all that is built).
- The control seam's behaviour when the referee dies while holding the controller (the connection
  drops; the reader releases it) is read from `control.py`, not run.

## 2. The navigator's environment is an allowlist, with a canary test

### 2.1 What is true today

- A navigator is started with `navigator_env()` (`libs/runner/src/outpost_runner/remote.py:119-121`):
  the whole environment of the starter, less four names in `NOT_INHERITED`
  (`remote.py:116`): `OUTPOST_INSTALLATION`, `OUTPOST_TRUTH_TOKEN`, `OUTPOST_HOST_TOKEN`,
  `OUTPOST_SENSOR_TOKEN`; plus `OUTPOST_EXIT_WITH_PARENT` (`runfile/parentwatch.py:15`, read at
  `:23`). It is called at `navapi.py:365` (the navigator API's process) and `remote.py:277` (a
  batch course's payload).
- **A denylist misses the next variable.** An API key for a model (`GEMINI_API_KEY`,
  `OPENAI_API_KEY`) set in the starter's environment today reaches every navigator.
- The host service's programs are different: `start_daemon` gives a program an explicit
  environment, not a copy (`libs/simhost/src/outpost_host/drivers.py:55-56`: the lock's
  `child_env` plus the caller's dict), as `outpost-runner face` gets only `OUTPOST_INSTALLATION`
  (`libs/simhost/src/outpost_host/face.py:71-72`).
- A second denylist exists for programs the evaluation starts: `program_env` drops four names
  (`libs/runner/src/outpost_runner/privatehost.py:75-77`).
- **Names a navigator reads, from the code** (the grep of `os.environ` and `getenv` under
  `libs/navcore`, `libs/runfile` and `robots/*/src`): `OUTPOST_EXIT_WITH_PARENT`;
  `OUTPOST_SITES` (`robots/duck/src/duck/robot.py:15`, reached by `robots/duck/src/duck/payload.py:16`,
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
   removes them, and the test asserts it by name. RFC-0052 asks that no navigator holds a name
   ending in `_KEY` or `_TOKEN`; the pattern above is wider, and covers that.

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
evaluation starts, with the same flaw. Recommended: yes, one change, one rule, using the same
function. The cost is a wider review, since the evaluation's host service is the operator's data.

### 2.4 Build steps

1. Move the red canary test into `libs/runner/tests/` (it runs red).
2. The allowlist, the secret pattern, the URL-credential check and the log line in `remote.py`;
   `navigator_env()` returns the same shape.
3. **Confirm the guessed names:** run the navigator tests and one core-path run per robot under the
   allowlist (`make test-core-path ROBOT=nxt-shooterbot ENV=mujoco`, `ROBOT=ev3-base`,
   `ROBOT=duck ENV=pollen`), read `payload.log` for a missing variable, and add the names found
   with a reason. Remove what no run needs.
4. The canary test green; `make check-boundaries`.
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
6. Q12 if chosen.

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
is RFC-0052 sections 1, 3 and 2; its place beside the runner and the host service is this part. The
gateway's own description of it is RFC-0052 section 6.

### 3.1 Design

- **A host-service program, beside `outpost-runner face`** (`libs/runner/src/outpost_runner/face.py:1-10`):
  started by the host service with `start_daemon` (`libs/simhost/src/outpost_host/drivers.py:51`),
  before the referee, with its pid file and log in the entry's folder, adopted after a service
  restart as the face is (`libs/simhost/src/outpost_host/face.py`). Package `outpost_perception`,
  `apps/perception` (RFC-0052 section 6).
- **A sibling of the navigator, not its child.** `truth_connections` counts the connections of one
  process id (`remote.py:124-150`, called at `navapi.py:172` with the navigator's pid). A model
  call made from inside the navigator's process would be invisible to that count, and a child's
  connections are not counted under the parent's pid.
- **Its environment is one explicit dict, its own allowlist, not the host service's.** The host
  service's environment holds the truth token, `OUTPOST_HOST_TOKEN` and the installation path.
  `start_daemon` replaces the environment with the dict it is given (`drivers.py:55-56`), and the
  perception process's dict holds the interpreter's names and the segment's key-file path, a path
  only and never the key (RFC-0052 section 3). **It has no `OUTPOST_INSTALLATION`:** it is given
  its profile path and the face's image socket as arguments, as the navigator is given its profile
  (`remote.py:112-116`), and never reads the installation. A test reads its
  `/proc/<pid>/environ` and fails on the truth token, `OUTPOST_HOST_TOKEN` or
  `OUTPOST_INSTALLATION`.
- **The runner learns the process's pid and counts what it can count.** `_count_route`
  (`navapi.py:166-172`) takes the navigator's pid and sums its connections to each route
  (the truth's address, the referee's own port and `reader_routes`), keeps the largest sum as
  `route["max"]`, and expects 0. `truth_connections` (`remote.py:124-150`) matches **TCP ports
  only**, in the kernel's `net/tcp` and `net/tcp6` tables (or `lsof`). So:
  - The addresses counted are the perception process's **control, stream and recordings TCP
    ports**, from its row in `sensors` (`reader_routes`, `hostsession.py:57`): a navigator's
    connection to them is counted on the navigator's pid, as a reader's is.
  - The **navigator-facing camera socket is a Unix socket and is not counted** (`truth_connections`
    does not read Unix tables), as the face's is not today.
  - **A second count**, the perception process's own connections to the truth's address (a model
    process that held one would defeat the sibling design), is a new `runner.json` field and a new
    build step (3.3, step 6); `_count_route` does not do it.
  - For the Unix image socket, isolation rests on **the unknown-method test** (part 4) and on
    the socket's owner and folder mode, not on the count.
- **Prompts and constraints come from the goal and the profile, never the scene file.** A keep-out
  zone read from the scene would leak the truth to the model and the navigator
  (ADR-0022, `FORBIDDEN_MODULES`).
- **It never imports `outpost_runner` or `outpost_host`** and never reads the truth; its frames
  come from the camera seam's image method (part 4).
- **Simulator only** (ADR-0028 decision 6): a goal that needs it cannot meet `sim_first`
  (ADR-0027 decision 5), because the simulator rehearsal that real runs require would be a run with
  a model a real robot may not use. Mission Control must refuse a real goal whose robot declares a
  perception interface, and say why. The refusal's place is `goals.py` beside the other
  `validate` refusals (`apps/mission-control/src/mission_control/goals.py:42-49` for the recogniser
  gates). The rehearsal matches a simulator run without looking at the model
  (`apps/mission-control/src/mission_control/core.py:944-966`), so a run with a remote model would
  count as a rehearsal of a real run that cannot use it. **Proposed rule:** a twin's simulator run
  rehearses only if the twin's `sim` profile names no remote model, checked inside `_rehearsal`
  from the robot's capabilities, with no new column in `goal_runs`. Recommended; it is also in the
  runner-side file of part 6.

### 3.2 Open design points

**Q13. How does the navigator reach the perception process's detections?** The face serves the
navigator's camera socket (`--camera`, `navapi.py:332`). The perception process also needs the
image method, which only it may call (Q15). Options:

| Option | What | Cost |
| --- | --- | --- |
| A | the face keeps the navigator's socket (detections only); the perception process serves its own, second navigator-facing socket with the model's detections | the navigator must be handed a second address: a change to the navigator contract or to a plugin setting |
| B (recommended) | **one socket for the navigator**: the perception process serves it, proxies `camera.info` and `camera.detect` from the face, and never serves the image method; the image method is on the face's separate socket that only the perception process holds | the navigator contract is unchanged; the proxy must forward nothing but the two methods, which the unknown-method test checks |

RFC-0052 section 6 describes B ("it serves the camera socket, which the host service gives the
referee"). Recommended B, because the navigator is handed one camera address as today. This is the
operator's choice, with the Workshop's and the gateway's owners' views.

**Q27. A call in flight when `record.stop` arrives.** The perception process may be waiting on a
model (the timeouts are 20 to 45 s, RFC-0052 section 5) when the referee stops its recording at
a goal's end. Options: it **writes a `no_answer` call record with a reason** for the call in
flight and stops at once (recommended: the stop is prompt, the record says what happened, and
`unavailable` or `timeout` is a reason RFC-0052 section 1.1 already has); or **the stop waits
for the call's timeout**, which delays `GoalWatch.finish` by up to 45 s and holds the controller.

### 3.3 Build steps

1. `scripts/check_boundaries.py`: the rows of RFC-0052 section 7 for the perception unit
   (the computer vision session owns the rows and sends them for review first, RFC-0052 section
   11).
2. `apps/perception`, a program with `serve`, the control seam of a reader (Q6), and the gateway
   client (the request and answer of RFC-0052 section 1; it writes the call record of section 2 as
   a part of its own: sensor name `perception`, its own program name in the metadata, 1.4
   step 8).
3. The host service's program row and start/adopt/stop beside `face.py`.
4. The row's `sensors` or a new `perception` key carries its addresses; `hostsession.reader_routes`
   counts them.
5. Test: a stand-in model returns a fixed answer; the navigator reads it through the socket;
   `truth_connections` 0; the perception process's environment has none of the three names of 3.1
   (read from its `/proc/<pid>/environ` by the test).
6. The runner's second count: the perception process's pid, its connections to the truth's
   address, a new `runner.json` field (3.1), expected 0, and a test that a connection it makes is
   counted.

### 3.4 Rule 5: before and after

No robot declares a perception interface today, so nothing moves until one does. A robot that
does is a new arm: before is the same goals on the navigator's own recognisers (or `sim_camera`,
`libs/runner/src/outpost_runner/sim_camera.py`); after is the perception arm, compared
pair by pair (RFC-0045, RFC-0051). A closed-loop run with a model is recorded live and is never a
promotion (part 6).

### 3.5 Not verified

Nothing here has run. Whether a model's latency (seconds) fits a navigator's camera period
(`camera.info`'s `period_s`) is not measured. Whether the host service's start order (perception,
then referee) holds after an adopt is read from the face's code, not run.

## 4. CAMERA_CONTRACT 2: an image and its depth

### 4.1 What is true today

- The camera seam (seam 7) has `hello`, `camera.info` and `camera.detect`
  (`libs/runfile/src/runfile/cameracontract.py:11`, `CAMERA_CONTRACT = 1`). A detection is exactly
  `kind, x, y, radius, z0, z1, range_m, confidence, source` (`DETECTION_KEYS`, line 13).
- **A navigator refuses a face on another version** (`cameracontract.py:28-29`). The simulated
  face (`libs/runner/src/outpost_runner/camera.py`, methods at `:45-50`) and the real one
  (`libs/sensor/src/outpost_sensor/face.py`) answer it, and the sensor reader keeps a byte-equal
  copy of the contract (`libs/sensor/src/outpost_sensor/cameracontract.py`, held equal by
  `libs/sensor/tests/test_cameracontract_copy.py`).
- **The simulator's camera returns detections from the truth pose**, not an image
  (`libs/runner/src/outpost_runner/sim_camera.py:74`, `source` "sim_camera" at `:92`).
- RFC-0039 section 2.2 puts the LEGO robots' cameras at the front, tilted down, rendered in
  MuJoCo from a camera at the mount. Whether Pollen's simulator renders a frame is **unknown**.

### 4.2 Design

- **An image method** on the camera seam, returning an image **and its depth**, with the frame id
  and the intrinsics, **to the perception process only**. The navigator never receives an image.
- **The detection result gains pixel coordinates and the frame id**, so a consumer can
  back-project them with the profile's camera mount and a known surface height. The back-projection
  is the arm navigator's, not this RFC's.
- **The renderer is truth-side**: in MuJoCo, a camera at the mount (RFC-0039 section 2.2), in the
  host service's or the face's process, because the render needs the simulator's world. On a real
  robot the frame comes from the sensor reader.
- **The image method is not a method a navigator can call.** It is on **its own socket**, handed
  to the perception process only (Q15), and a test connects to the navigator's camera socket and
  asserts that it answers no image method (an unknown-method error), in every face that serves the
  seam.
- **An explicit `unavailable` state in the camera seam**, distinct from an empty detection list.
  A face that times out, has no frame or cannot render answers `unavailable` with a reason, never
  `detections: []`: a timeout must not read as "nothing is there". This is the face's own answer,
  not the gateway's `unavailable` reason (RFC-0052 section 1.1), which is a model transport
  failure. `check_face` tests both answers.
- **The frame carries `captured_at_ns` and `origin`**, which RFC-0052 section 1 defines
  (`captured_at_ns` is echoed in the answer so a late answer pairs with the state at capture;
  `origin` is `sim`, `recorded` or `real`). The camera face is their source, so the image method
  returns both, and the face stamps the capture time.
- **The render path has no overlays.** The image is the camera's own view. It is not drawn by the
  Observatory's overlay engine (`apps/observatory/src/observatory/video/engines/overlay.py:126-129`
  draws wedges, object boxes and labels from the truth); a model that saw those would be handed
  the truth.
- **Frame, encoding and size** conventions are the gateway's (the frame object, RFC-0052 section
  1); the image method returns what that frame object needs.
- **The contract's version, its schema and an amendment of ADR-0042 decision 4** are part of the
  change. **RFC-0052 leaves the version to this RFC** (its section 9, item 2, and open question
  6: `CAMERA_CONTRACT` is one integer and a `hello` of another value is refused, so a bump to 2
  makes every reader of 1 refuse the face). The contract's two copies (`runfile` and
  `outpost_sensor`) move together, and the Workshop's owner (the computer vision session) reviews
  the change, since the Workshop's detections view reads the same seam.

### 4.3 Options and the operator's questions

**Q14. A bump to 2, or an addition under 1?** RFC-0052 leaves the version to this RFC.
`cameracontract.py:28` refuses a `hello` whose `contract` is not `CAMERA_CONTRACT`, so a bump breaks
all four robots' navigators for a method one program uses. Options: **bump to 2**, with every face
and navigator moving together; **add the method under 1**, with `hello` listing the methods **per
socket** (the navigator's socket lists `info` and `detect`; the image socket lists `image`); or
**accept 1 and 2** in the navigator's `hello` check. The repository's rule for the navigator
contract is that a minor version "adds and never changes" (`libs/runner/CONTRACT.md`, which also says
the referee's own methods are additive and carry no version). Recommended: **under 1, with `hello`
listing methods per socket**.

**Q15. Who may call the image method?** Options: a second socket only the perception process holds
(the face's image socket, held by the perception process only, with Q13's option B in front); or
the same socket with a caller check. Recommended: a second socket, so the navigator cannot reach it
by any method name.

**Q23. Does rendered depth carry the depth impairment?** The simulator's depth can be degraded to
a real sensor's noise (`tof@` preset in the run's identity, `libs/runfile/src/runfile/build.py`).
Options: the image method returns clean depth (the model sees more than a real camera gives, and the
experiment overstates); or it applies the profile's impairment, so rendered depth is what the real
one would give (rule 1: the numbers are the profile's). Recommended: apply the impairment, and
record in the frame that it was applied.

### 4.4 Build steps

1. The contract text and schema, in `runfile.cameracontract` and its sensor copy together.
2. The simulated face's image method: the renderer at the mount (MuJoCo), a render call in the
   LEGO world (`libs/mujoco`), the depth channel. The renderer needs the depth impairment preset
   (Q23), which the referee reads at `navapi.py:123` (`impairment_in_force`) and the face does not
   hold today; how it reaches the face is part of this step.
3. The real face's image method, from the sensor reader (the computer vision session's).
4. `check_face` gains the method's check; the byte-equal test stays green.
5. The ADR-0042 decision 4 amendment.

### 4.5 Rule 5: before and after

A contract change moves every navigator's `hello`. **Before:** `libs/runfile/tests/test_cameracontract.py`,
`libs/sensor/tests/test_face.py` and a core-path run per robot. **After:** the same, with no change
in the run (a navigator that never calls the image method sees the same answers); an addition under
1 keeps this by construction, a bump does not.

### 4.6 Not verified

Pollen's simulator may not render a frame: the duck's perception stays out until it is checked. No
render has been made. Depth's units, range and noise are not specified here.

## 5. Mission Control's `LlmPlanner` moves onto the gateway

The planner's move has two stages. **Stage 1** is a passthrough: the key, the budget and a ledger
line leave `planner.json` and Mission Control, behind a loopback proxy, and the prompt stays in
`planner.py`. **Stage 2** is a typed segment, `planning.goals`, which RFC-0052 section 1 names
provisionally (its section 8 defers the language segment's own RFC, and `planning.propose` is a
pose proposal for an arm, not text to goals).

### 5.1 What is true today

- `LlmPlanner` (`libs/missions/src/missions/planner.py:100-130`) is an OpenAI-compatible chat
  client. It records nothing and has no budget. `load_planner` (`planner.py:132`) reads
  `planner.json` (`base_url`, `model`, `api_key_env` or `api_key_file`, `timeout_s`); `api_key_env`
  is read from the environment at `planner.py:140-141`, a second route for a key to a process.
- It is wired into Mission Control: `core.py:79` (`self.planner`), `planning.py:13` (the import
  of `LlmPlanner`, `load_planner`).
- **Mission Control may not import the gateway.** `ALLOWED["mission_control"]` is `robotgate`,
  `runfile` and `missions` (`scripts/check_boundaries.py:95`).
- The operator decided the planner moves (Q12b).

### 5.2 Design and options

Mission Control reaches the gateway **by a process or by HTTP**, never by import:

| Option | What | Cost |
| --- | --- | --- |
| A (recommended) | `planner.json` keeps `base_url` and `model` and loses the key; `base_url` points at the loopback proxy of 5.2b (RFC-0052 sections 2.2 and 12.1), which adds the key and appends the ledger line | Mission Control's code barely changes; the proxy is the gateway owner's to build, and Mission Control reaches it over HTTP |
| B | `libs/missions` calls a gateway command as a process and reads its JSON | no network listener; a process per call; the gateway's command is the interface |
| C | `libs/missions` imports the gateway | refused by `check_boundaries`; would need an exception, which AGENTS.md rule 3 forbids |

Whichever is chosen, `api_key_env` and `api_key_file` leave `planner.json` and `load_planner`.

### 5.2b The loopback proxy

Agreed with the gateway's owner and written in RFC-0052 as sections 2.2 (the ledger) and 12.1
(the proposal). It is `libs/modelgate`'s, so its build is theirs; Mission Control's use of it is
this RFC's.

- **`modelgate serve`**: a loopback process, an OpenAI-compatible `chat/completions` endpoint. It
  holds the key (RFC-0052 section 3), enforces the cap through LiteLLM (section 5) and appends every
  call to an **append-only call ledger** in its state folder (section 2.2, MCAP with the `calls`
  stream). The ledger is not a run part.
- **`planner.json` is `{base_url, model}`**: `api_key_env` and `api_key_file` are removed from the
  file and from `load_planner`, and a **test refuses a `planner.json` that holds a key** (any key
  field, or a header).
- **Mission Control stores `request_sha256`**, which the proxy returns in a response header, with
  the goal the planner proposed, so a goal's text can be traced to its ledger line.
- **Stage 1, passthrough:** the `SYSTEM` prompt stays in `planner.py` (`planner.py:107`), and
  Mission Control records the **sha256 of that prompt** with the goal, so a goal names the prompt it
  was made under.
- **Stage 2, a typed segment `planning.goals`** (text and context in, goal specs out, no image),
  with the prompt moved into the adapter's versioned template, so the prompt has a version in the
  call record. **Proposed to the gateway's owner** is the segment's name and budget (Q26): the
  segment sits under the `planning` key, which has one shared $5 cap (RFC-0052 section 5), and
  the arm's `planning.propose` would share it.

**Q25. Where does `modelgate serve` run?** Mission Control is a container whose compose file
publishes its port and sets no `network_mode` (`apps/mission-control/compose.yml:13-14`), so it
is on a bridge network and the host's loopback is not the container's. Options: **a compose service
beside Mission Control** (recommended: `base_url` is the service's name on the compose network,
the key file is a mounted secret, and `docker compose up` starts both); or **on the host**, with
`base_url` the host-gateway address (Mission Control then reaches a host loopback process only
if it listens beyond loopback, which weakens the proxy's "loopback" guard). Either way the
operator starts it (the docker engine for Mission Control is the operator's, AGENTS.md), and
`planner.json`'s `base_url` names it.

**Q26. The segment's name and budget.** Proposed to the gateway's owner: name the segment
`language.goals` (its own key and cap), or accept `planning.goals` under the `planning` key's one
shared $5 cap with the arm's proposals. Recommended: `language.goals`, so a planner loop cannot
spend the arm's budget. The segment RFC-0052 defers (its section 8) is then the language one.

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

**Q24. The proxy, and the two stages.** Does the operator want the planner to move by the proxy of
5.2b, as a passthrough first and a typed `planning.goals` segment second? Recommended: yes, because
it gives the planner a ledger line per call at once and a versioned prompt later.

### 5.3 The operator's question

**Q16. Does PRD-002 (Mission Control) need an amendment?** (Mission Control's own question; the
planner's call record is Q16a.) FR4.2 ("goals in words go through a
planner that returns data: the operator reads the goal back and presses Run") is unchanged by a
change of route, and the PRD's non-goals say "a language model in the motion loop" is out
(`docs/prd/PRD-002-mission-control.md:81`). The move changes the how (this RFC), not the what.
Recommended: no amendment for the move; an amendment for part 7's C3 (Q18). This is the operator's
to answer.

### 5.4 Build steps

1. `planner.json`'s settings and `load_planner` lose the key (stage 1), with the test that refuses
   a key.
2. The call goes to the proxy (stage 1); Mission Control stores `request_sha256` and the prompt's
   sha256 with the goal. Stage 2, the typed segment's request and answer, waits for its name
   (Q26) and RFC-0052 section 1.
3. A test with a stand-in endpoint: the request is the gateway's, the answer is read back as before,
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
session's part: what it asks of the amendment. **The runner-side text, written for them to fold
in, is a separate file:
`docs/wip/ADR-0028-AMENDMENT-RUNNER-SIDE.md`** (replay evaluation in the runner, where `remote@`
appears in a run's identity, and what a simulator run with a remote model means for the rehearsal
a real run needs). The bullets here are its summary.

- **Replay-only evaluation for frozen-frame sets.** A remote model has no checksum of its own. Only
  a run replayed from a recorded-answer cache is evaluated or promoted. A cache keyed on an image
  hash misses in a real-time simulator (the next frame never repeats), so replay meets decision 2
  only for **frozen-frame sets**.
- **Closed-loop runs are recorded live and never promoted**, until a lockstep simulator exists
  (the navigator v2 plan's B3).
- **The model's identity is the hash of its whole sealed cache**, including the parser and prompt
  versions, imported like an `.onnx` (`outpost-runner model import`). The cache's recording format
  is RFC-0052 section 4 (the bundle's layout is its open question 4). The changes to
  `runfile.profile` in four places (the `PLUGIN` pattern, the `learned@` exemption,
  `_check_models` and the real-variant refusal, RFC-0052 section 4) are the build of that
  amendment, not of this RFC.
- **Decision 6's consequence:** a remote model is the simulator's; a real profile naming one is
  refused, and part 3's `sim_first` refusal follows.

**Q17. Confirm the three points?** Replay-only for frozen-frame sets; closed-loop never promoted;
identity is the sealed cache's hash. Recommended: confirm; they are in the plan as recommendations
and not yet the operator's words.

Not covered: the amendment's text, its numbering and the profile's schema change.

## 7. Track C of the navigator v2 plan as a consumer

`docs/wip/NAVIGATOR-V2-PLAN.md` Track C proposes Gemini Robotics-ER for the LEGO robots. This
RFC makes it a consumer of the gateway.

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
  part 5 stage 1. **Q18.** Confirm that the PRD-002 amendment goes with C3. Recommended:
  confirm; the amendment names the scoped token, and ADR-0026's "an LLM never moves the robot"
  stays true (the model proposes a goal; Mission Control's guards, the lease, STOP and
  `sim_first` still decide).

**Q19. Scoped tokens.** The token scope in Mission Control (a column in `tokens`, a check in each
route) is **built with C3**, not later. Confirm. Recommended: confirm.

### 7.1 Rule 5 and not verified

C2 is a new arm (the plugin against the scene's known object position, contacts as the stop rule),
compared pair by pair; C1 and C3 change no robot's behaviour. Nothing in this part has run; the
vocabulary's declared form (a capability key beside `recognisers`,
`libs/runfile/src/runfile/profile.py:157`) is not specified here.

### 7.2 Planning's first use: plain-words missions for the robots that exist now

The operator agreed (recorded in the arm plan, on the `arm-plan` branch) that planning's first use,
after the gateway's first vision use in the Workshop (W1), is **plain-words missions turned into
goals for the NXT, the EV3 and the duck, simulator first**. It is built by `LlmPlanner`'s move
(part 5) plus C3. Arm pick-and-place planning comes third, after the arm plan's A9, and is not in
this RFC.

- **Every proposed goal passes `capability_refusal`**
  (`apps/mission-control/src/mission_control/goals.py:27`) and the guardrails, as a goal typed by
  hand does. The planner returns data the operator reads back (PRD-002 FR4.2); that read-back stays.
- **The model never drives.** C3's Mission Control token has a scope that cannot run a real goal;
  the scope does not exist today (`auth.py:31`, part 7 above), so building it is the first step,
  with part 5 stage 1 (section 8).
- **Simulator first.** `sim_first` and the rehearsal rule are unchanged (ADR-0027 decision 5); the
  model proposes goals, never a rehearsal's verdict.
- **Success is measured over a frozen set of mission texts**, in two steps: first the **share of
  texts that give a valid goal** (accepted by `capability_refusal` and the guardrails, no human
  edit), then the **share of goals run in the simulator that succeed by the referee's truth**
  (the evaluation path of RFC-0045, compared pair by pair as in RFC-0051). The thresholds are not
  set here (Q20). The set is frozen by hash, as a dataset is, and a model change is a new arm.
- **Built in this order:** part 5 stage 1 (the passthrough proxy, the prompt in `planner.py`) with
  the scoped token, then the measures above on it; stage 2 follows (section 8).
- **Not covered:** the typed text-to-goals request and answer (RFC-0052 section 1 names
  `planning.goals` provisionally; Q26); the mission texts themselves; any real robot (AGENTS.md
  rule 6).

**Q20. Confirm the two measures and set their thresholds?** The share of valid goals and the
simulator success share over a frozen set of mission texts. Recommended: confirm; set the thresholds
after a first run on the set, not before, because no number is measured.

## 8. Order of build, once accepted

| Order | Part | Waits for |
| --- | --- | --- |
| 1 | 2, the environment allowlist | nothing |
| 2 | 5 stage 1 with the scoped token (C3, the operator's second use case, 7.2) | the proxy (`modelgate serve`, the gateway owner's); Q18, Q19, Q24, Q25 |
| 3 | 1, H1 | Q1 to Q7, Q21, Q22; the plan's acceptance and the robotics session's milestone A |
| 4 | 4, the camera contract | Q14, Q15, Q23; the Workshop's owner's review |
| 5 | 3, the perception process | parts 1 and 4; Q13, Q27 |
| 6 | 7, C1 and C2 | parts 3 and 6 |
| - | 5 stage 2, the typed `planning.goals` | Q26; RFC-0052 section 1 |
| - | 6, the ADR-0028 amendment | the other session's draft |

**Q7 is the only second-way gap this RFC knows:** the batch courses and `bench run` record no
reader. The perception process and the planner add none.

## 9. The operator's questions, numbered

| Q | Part | Question | Recommended |
| --- | --- | --- | --- |
| Q1 | 1 | Who starts the reader's streams for a goal | the host service, from the profile (`--start`) |
| Q2 | 1 | A held controller refuses the goal, or the goal runs without the part | refuse |
| Q3 | 1 | The 300 s cap on a recording | accept, say it in `runner.json`; ask for a parameter later |
| Q4 | 1 | The recording rate | a profile key; the default until then, said in the run |
| Q5 | 1 | A mid-run merge refusal | cancel the goal |
| Q6 | 1 | Does the perception process answer `record.start` and `record.stop` | yes |
| Q7 | 1 | Batch courses and `bench run` record no reader | accept the gap for now |
| Q8 | 2 | `PYTHONPATH` and `LD_LIBRARY_PATH` at all | no, until a run needs one |
| Q9 | 2 | `OUTPOST_SITES` per robot | one list for every navigator |
| Q10 | 2 | `OUTPOST_SCRATCH` and `TMPDIR` | `TMPDIR` yes; `OUTPOST_SCRATCH` only if read |
| Q11 | 2 | Log the removed names | yes |
| Q12 | 2 | Fix `privatehost.py:77` in the same change | yes |
| Q13 | 3 | How the navigator reaches the perception process's detections | one socket, the perception process proxies detect and info (option B) |
| Q14 | 4 | The camera contract's version (RFC-0052 leaves it to this RFC) | under 1, `hello` listing methods per socket |
| Q15 | 4 | Who may call the image method | a second socket only the perception process holds |
| Q16 | 5 | Does PRD-002 need an amendment for the planner's move | no |
| Q17 | 6 | Confirm replay-only, never-promoted closed loops, the cache hash as identity | confirm |
| Q18 | 7 | C3 is use case 2: does the PRD-002 amendment go with it | confirm |
| Q19 | 7 | The token scope in Mission Control | built with C3 |
| Q20 | 7 | The two measures of plain-words missions and their thresholds | confirm; set the thresholds after a first run |
| Q21 | 1 | One perception recording per goal, or one file for the process's life cut per window | per goal |
| Q22 | 1 | Who writes the recording's metadata: `runfile`, or the perception process with `runfile.mcapio` | the perception process |
| Q23 | 4 | Does rendered depth carry the depth impairment | yes, and the frame says so |
| Q24 | 5 | The loopback proxy, a passthrough first and a typed `planning.goals` second | yes |
| Q25 | 5 | Where `modelgate serve` runs, who starts it, how `base_url` names it | a compose service beside Mission Control |
| Q26 | 5 | The typed segment's name and budget: `language.goals`, or `planning.goals` on the shared $5 cap | `language.goals` |
| Q27 | 3 | A call in flight at `record.stop` | a `no_answer` record with a reason, and stop at once |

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
- A decision inventory row set: rows are added when an RFC is accepted or revised
  ([the process](../process.md), "The decision inventory"), so none is written for a Proposed RFC.

## 12. Not verified

- Every file and line in this RFC was read on `main` at the head named in the commit, on
  2026-12-25; none of the designs was run. Where the design is from the stopped session, its test
  is red and its code is not built on.
- The allowlist's names are a guess until step 2.4.3 runs.
- The gateway's interfaces are cited from RFC-0052 as committed on the `arm-plan` branch
  (commit `edf1ef81`), read on 2026-12-25; none was run against this RFC's designs.
- Whether the Workshop's owner and the Observatory's owner accept the egress and keys the gateway
  brings to their servers is the gateway RFC's question, not this one.

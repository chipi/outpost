# The macro plan: from here to RFC-0044's reference runs

**Status:** Living plan, started 2026-12-11, updated 2026-12-19. Where it stands: A, B1, C and B2
are done (Gate C's by-hand goals were skipped by the operator, 2026-12-17); D's minimum and the
reference passes are built; E's steps 0 to 5, 6a and 7 are built, with 19 open bypasses in
`scripts/profile_sources.allow.json` (step 6b waits on two other repositories); F is unscheduled.
The Workshop runs in parallel (section 3).

**After phase F, the plan is [BEFORE-MVP2.md](BEFORE-MVP2.md).** The operator (2026-12-19): no MVP 2
yet; close A to F, then the learning arc, then LEGO v1, with MVP 1's leftovers where their
dependencies allow. That document also lists what is left of each phase, checked against the code
on that date.

Each phase has its own document; this one holds only the order, the dependencies, the gates and the
status. Update the tracker (section 4) when a phase moves.

## 1. The goal, and why we went backwards

**The goal:** a robot's values (speeds, turn rates, sensor cones, margins, the learned model) come
only from its profile, with simulator and real values kept apart
([RFC-0044](../rfc/RFC-0044-simulator-and-real-values.md)). Every change to a value is checked by
the same reference runs before and after, compared in the Observatory.

**The chain that brought us here,** each link needing the next:

```text
RFC-0044's changes                    need a before and after on the same runs
  └─ step 0: reference runs           need a repeatable set of runs: datasets, arms, passes
      └─ test runs (RFC-0045)          need every robot to run through the standard path
          └─ the core path (ADR-0040)  needs bring-up, placement and the LEGO robots fixed
              └─ one ecosystem         needs the architecture, the names and the seams settled first,
                                       so the fix is written once
```

So the plan runs the chain from the bottom up: settle the design, rename the global names, fix the
core path, rename the commands, build the test runs, then take the reference runs and make
RFC-0044's changes.

## 2. The phases

Each phase finishes with a **gate**: a check the operator can see. The next phase does not start
until the gate passes, except where it says "in parallel".

### Phase A. Settle the designs (documents only)

| Item | Document | Done when |
| --- | --- | --- |
| A1. The target architecture: concepts, components, naming, consolidations | [TARGET-ARCHITECTURE.md](TARGET-ARCHITECTURE.md) | the advisor's review is applied and the operator has answered its section 8 |
| A2. The naming and ecosystem decision | [ADR-0041](../adr/ADR-0041-one-ecosystem-one-naming.md), from A1 | the advisor's review is applied; Accepted |
| A3. The core path | [ADR-0040](../adr/ADR-0040-the-core-path.md), amended: decision 10 (one LEGO approach), decision 11 (the host service; Mission Control asks it) | the advisor's review is applied; Accepted |
| A4. The test runs | [RFC-0045](../rfc/RFC-0045-datasets-arms-and-passes.md), rewritten on the core path (its uncommitted LEGO edits are discarded) and the new names; passes go straight to the referee (the operator, 2026-12-11) | the advisor's review is applied; Accepted |
| A5. The values | RFC-0044 with [its review](RFC-0044-REVIEW-2026-12-11.md) applied, and [its plan](RFC-0044-PLAN.md) updated | Accepted 2026-12-18 |
| A6. Dependencies | `mcp` for the runner, pinned as in Mission Control and the Observatory | approved by the operator, 2026-12-11 |

**Gate A:** ADR-0040, ADR-0041 and RFC-0045 accepted. A5 can finish later, before phase E.

### Phase B1. The global names (before the core-path fix)

The names that live on every machine and in production, so they are changed once
(ADR-0041 decision 11):

- the packages: `labrunner` → `outpost_runner`, `simhost` → `outpost_host`, `legoconnect` →
  `outpost_connect`, `duck_lab` → `robots/duck/src/duck/`; one commit per package with its
  importers and the boundary table (and its text rule's self-test). `nxt_lab` moves in C2
  instead. Its split (the gate server to `outpost_gate`, the MuJoCo world to the host's adapter,
  the NXT-only parts to `robots/nxt-shooterbot/`) is the one-gate-app work, and renaming it in B1
  would rename it twice (2026-12-11);
- the variables `ROBOTICS_LAB_*` → `OUTPOST_*`, except `ROBOTICS_LAB_HOST` and
  `ROBOTICS_LAB_SIM_LOCK*`, which phase C removes; `MINIVIEW_*` dropped;
- the folders `~/.config/outpost/` and `~/.local/state/outpost/`, with the operator's go per
  machine (this workstation, the X3, is the only one with them; checked 2026-12-11);
- the production deploy (`scripts/deploy.py`, the compose files), with a rollback and the
  operator's go;
- other repos: none to change. robotics-evals, microduck-nav and the homelab only cite this
  repo's old module paths in comments and dated documents, and import nothing from it (checked
  2026-12-11);
- the retirements: `nav2/`, `robots/lego`, the `duck-*` aliases, `miniview`; the duplicate `Rpc`
  (consolidations 9 and 11);
- new optional run fields `environment`, `simulator` and `engine`, with no version change; old
  runs keep their strings (ADR-0041 decision 10).

Commands, Make targets and flags keep their names until B2.

**Gate B1:**

- `make ci` passes and `make check-boundaries` passes.
- A grep for `labrunner`, `duck_lab`, `nxt_lab`, `ROBOTICS_LAB` and `MINIVIEW` finds only recorded
  runs, history and the two exempt variables.
- The duck's simulated goal runs through Mission Control (`sim_duck.py` today) with the same outcome
  as before.
- The deployed stack on the X3 is redeployed under the new names and its smoke passes
  (`scripts/deploy.py smoke`).

### Phase C. The core path (the LEGO fix and bring-up)

From [CORE-PATH-PLAN.md](CORE-PATH-PLAN.md), on B1's package and folder names:

1. **C1, the failing test, written first.** In operator shape: pick a robot and an environment,
   bring it up, give a goal with a start pose, and see the run in the Observatory. It fails today:
   there is no bring-up, and the robot is placed 0.40 m off.
2. **C2, one LEGO approach** (ADR-0040 decision 10): one MuJoCo simulator adapter, one truth port
   off the gate, one Mission Control adapter. It also makes the gate programs one component, makes
   the MuJoCo world a library, and gives Mission Control's wire its own module (consolidations 2, 6
   and 10). The existing NXT and EV3 tests keep the same outcomes.
3. **C3, the host service** (ADR-0040 decision 11 and amendment 1, consolidation 1): `serve`, `environments`,
   `up`, `down`, `status`, `place`, with the simulator lock inside. The installation absorbs the
   host file.
4. **C4, placement:** the referee's asynchronous `place`, which asks the host service to restart
   the simulator at the start; a clean run per placed goal; the duck limited to its dock.
5. **C5, Mission Control:** two choices, robot then environment, from the host services, and it asks
   for `up` when the environment is not up. The robot files go (consolidation 3).
6. **C6, the tests on the core path:** the stack-assembling tests replaced by C1's path, and
   `TESTS_EXTRA` narrowed. The runner's courses bring robots up through the host.

**Gate C** comes only after [OPEN-ITEMS.md](OPEN-ITEMS.md)'s phase C leftovers and its "not happy
with" list are closed (the operator, 2026-12-13; the plan is its section 5). C1 passes for the NXT,
the EV3 and the duck. For each robot, the operator gives one goal
by hand from Mission Control's page and opens the run in the Observatory. `make check-boundaries`
passes with the narrowed table. Challenge outcomes on a few seeds are unchanged before and after.

**In parallel with C:**

- `docs/architecture.md` rewritten from A1 and dated.
- Docs hygiene: the index and handover links, the decision inventory up to RFC-0045, ADR-0027's
  list of kinds, the missing RFC numbers.

### Phase B2. The commands that survive (after the core-path fix)

- The commands per component (`outpost-runner`, `outpost-host`, `outpost-gate`,
  `outpost-connect`).
- The Make targets as `verb-component`, with `ROBOT=`.
- The flags, one meaning each.
- The ports, one default per role.
- The generic run tools moved to the Observatory, tool by tool (consolidation 8).
- `docs/guides/command-line.md` and AGENTS.md updated to the new names.

**Gate B2:**

- `make ci` passes.
- A grep for `lab-`, `duck-`, `nxt-` and `ev3-` in commands, targets and variables finds only
  recorded runs and history.
- C1's test still passes for the three robots.

### Phase D. The test runs (RFC-0045)

Datasets (a set of runs: robot, environment, goals or a course, seeds), arms (the system under test:
simulator, profile version, model, build), and passes (one arm run over one dataset). Runs are
tagged in the Observatory. A documented client and its MCP server. Everything goes through the core
path: the test runs are missions and courses, never a second way to run.

**Gate D:** a pass for each robot runs from the client and from MCP, and its runs are tagged and
shown together in the Observatory. Running the same pass twice gives the same outcomes within the
seeds' spread.

**Minimum scope (operator, 2026-12-16; RFC-0045 Amendment 1):** what phase E's step 0 needs and no
 more: the dataset file and loader, the tag hook, a private host service per arm, `evaluation run`,
 `evaluation compare`. The gate above is met in two stages: the minimum, then the reference passes
 on a quiet machine, the LEGO door-gap goal items, and the MCP server, `--json` and the
 Observatory's tag filter.

### Phase E. RFC-0044: the values

1. **Step 0, the reference pass:** the agreed dataset for each robot, on today's profiles: the
   "before".
2. **Steps 1 to 7:** each change with its tests written first, then the same pass again: the
   "after". Compare in the Observatory and record the reading.

**Gate E:** every bypass in RFC-0044's table is closed, each with its before and after recorded.

### The timeline around the real duck (the operator, 2026-12-18)

The real duck arrives in one to two weeks. Nothing in phase E needs it (every step is about the
simulators' values; the duck's `real` variant stays as it is until the duck exists), so:

1. **Until it arrives:** phase E steps 2 to 7, each with its evaluation against the reference;
   VIEWER-PLATFORM-PLAN step 4 (the operator's duck simulator down for about an hour); from
   2026-12-21, with the operator, the LEGO robots' real work (calibration, the hand-driven goal per
   robot, the real brick's deadman, the Track3r's speed).
2. **Prepared before it arrives:** a bring-up checklist (its `real` entry, what to measure for its
   real variant, the order of the first steps) and the learned controllers' real-robot safety
   review (ADR-0028 decision 6): until that review, learned controllers stay the simulator's.
   Both are drafts for the operator (2026-12-19): [the bring-up checklist](DUCK-BRINGUP.md) (it
   finds the duck's `real` environment and a navigator for it not built: its decision D1) and
   [the learned controllers' safety review](LEARNED-REAL-SAFETY-REVIEW.md).
3. **When it arrives:** the operator runs the checklist; each measured value is written by the
   operator (AGENTS.md rule 6) as RFC-0044 section 5 step 3 says: within tolerance, only its
   `provenance` changes; outside it, the real value goes into the **base** profile, the derived
   values are recomputed in the same change, and the simulator is retuned to follow; only a value
   the simulator cannot follow goes into `variants.sim`, with a `why` (D4, decided 2026-12-19:
   [DUCK-BRINGUP](DUCK-BRINGUP.md)).
4. **Then** phase F.

### Phase F. Afterwards (not scheduled)

These are the consolidations that need before and after runs, which phase D makes cheap:

- one gate rules implementation (nxt-web's gate on `robotgate`, consolidation 5);
- one scene model (consolidation 7);
- one run writer per run (consolidation 12).

Also after phase E:

- sensor calibration (the Workshop moved to its own track, below);
- real-robot calibration, not before 2026-12-21 (the operator's date).

**The Workshop runs in parallel** (the operator, 2026-12-16, relayed by the Computer vision session:
"the Workshop now goes in parallel with B2, D and E, and later we integrate"). Its MVP is new code
only (`outpost_sensor`, `libs/web/viewer`, `apps/workshop`, the sensor pages and units, their
schemas kept inside `apps/workshop`), on a branch of its own, with no edit to `libs/runfile`, the
runner, the host service, the Observatory or Mission Control
([`WORKSHOP-BUILD-PLAN.md`](WORKSHOP-BUILD-PLAN.md)). The integration is
[`VIEWER-PLATFORM-PLAN.md`](VIEWER-PLATFORM-PLAN.md)'s steps 1 to 7, queued after the active phase
it touches: step 1 after Gate C, steps 2 to 6 after B2, each released by the operator.

## 3. Rules that keep the plan honest

- **One active phase.** Work outside it goes to the tracker as a note, not into the code.
- **A newly found gap goes in the tracker with its phase,** never fixed on the side. A test or
  script that assembles a stack is a gap in phase C, not a workaround.
- **Every gate is shown to the operator** with the command and its output (global rule 0.2).
- **A design that changes during a later phase goes back to its document in phase A first.**

## 4. Tracker

| Phase | Item | Status | Where |
| --- | --- | --- | --- |
| A | A1 the target architecture | the advisor's review applied; the operator's seven decisions recorded | TARGET-ARCHITECTURE.md |
| A | A2 ADR-0041 | Accepted, 2026-12-11 | ADR-0041 |
| A | A3 ADR-0040 | Accepted, 2026-12-11, with decisions 10 and 11 | ADR-0040 |
| A | A4 RFC-0045 | revision 2 with the advisor's review applied; ADR-0040 amendment 1 accepted 2026-12-11; RFC-0045 accepted 2026-12-11 | |
| A | A5 RFC-0044 | accepted by the operator 2026-12-18 (review applied; RFC-0044 sections 10 and 11) | RFC-0044, RFC-0044-PLAN.md |
| A | A6 the `mcp` dependency | approved for the runner, 2026-12-11 | |
| B1 | the global names | done, gate B1 passed 2026-12-11: retirements (ca50b94a); packages (bc15dfc4, 768ae6f9, 6fbc4391, 05fa8069); variables and folders (f423cc7e); this machine's folders moved, old paths linked for rollback; the X3 stack redeployed at f423cc7e, smoke PASS. `make ci`: ci PASS; `make sim-duck`: 77 PASS, 0 FAIL, rtf 1.0, truth_copy unpaired 0, truth_connections max 0, no sudo failure, lock free. The old folder paths stay linked for rollback until phase C ends. Correction (the advisor's review, 2026-12-12): the gate's grep was not clean. Old names stayed in profile and calibration "why" texts (kept on purpose: they feed the profile checksum, an exception the gate did not allow), and `MINIVIEW_DIR` in two duck probes, which a filter in the grep hid (fixed after C2). Known-stale text, left as is (the checksum): the locomotion "why" of `robots/nxt-shooterbot/profile.json` and `robots/ev3-base/profile.json` still say a robot file's `full_speed_mps` and `full_turn_rps` win; after C-review item B no robot file sets them | |
| C | C1 the failing test | committed failing (4dec3ee5); the advisor found it under-specifies the installation entry, the duck's refusal shape and the placement read: revised after ADR-0040 amendment 2 | test_core_path.py |
| C | C2 one LEGO approach | partial: one MuJoCo adapter, the EV3's truth off its gate, one Mission Control adapter (e6a798a4, 3dc60020, 66475fe8; pushed with c7edf8d3, CI green). Not done: the NXT's read-only truth port (its truth port is still nxt-web's HTTP API), the adapter configured from the gate's hello, the gate programs as one component, the MuJoCo world as a library | CORE-PATH-PLAN.md |
| C | C3 the host service | built (464ee303, 1be02ccd, a89f2f03, 6492ec06, b22e70dd): ci-fast 241 PASS, sim-nxt 41, sim-ev3 22; a real `up` and `down` of the NXT through HTTP; C1 passes stage 1 and stops at stage 2 (C5). Not run: the duck through the service | CORE-PATH-PLAN.md |
| C | C4 placement | built (2cee8f83, 7cccf880, edc3e73c): ci-fast 243 PASS, sim-nxt 41, sim-ev3 22; a real placement of the NXT at (-0.4, 2.3): truth_pose 0.0001 m off, the goal from there reached, truth_connections max 0. `sim-duck`'s `placed` scenario now fails: it places the duck off its dock, which decision 3 refuses (for C6). The duck also refuses a start at its dock, against decision 3 (fixed in C5) | CORE-PATH-PLAN.md |
| C | C5 Mission Control's environments | built (see the commits of C5): C1 passes all five stages for the NXT and the EV3; ci-fast 244 PASS, sim-nxt 41, sim-ev3 22 | CORE-PATH-PLAN.md ("C5 as built") |
| C | C6 the tests on the core path + hardening | built; hardening 2026-12-13, final HEAD 0e7ba818 (+ docs): `make ci` EXIT 0 (332 PASS), test-control-page x3 EXIT 0 (20 PASS each), sim-nxt 53, sim-ev3 33, sim-savemap 29, sim-duck full 84 PASS (started at load 7.96), test-core-path nxt 16 / ev3 16 / duck 18, sim-core-goals nxt 20 / ev3 20, test-deploy, check-boundaries, docs-validate: all EXIT 0. The duck stands within tolerance by the host driver (Pollen._stand_up). Open: see CORE-PATH-PLAN.md "Hardening" | CORE-PATH-PLAN.md |
| C | review of phase C, 2026-12-13 | applied: host service cleanup and `_is_me`; the referee's place timeout; `OUTPOST_POLLEN_DIR`; ADR-0040 amendment 3 recorded and built (the truth port token, the measured start pose, `--no-truth` counting, the `real` driver); the real NXT and EV3 are entries on `nxt-shooterbot` and `ev3-track3r` (registered), no robot file sets a speed or a battery value. Gate C LEGO comparison at `0bdac141` and here: five goals, NXT and EV3, same outcomes (four reached, one refused "no path on the map"), final errors 0.02 to 0.11 m both sides, see CORE-PATH-PLAN.md "Gate C: the LEGO goal set". Rule-1 gaps left for phase E: no profile holds a battery limit (`lego.py` keeps two generic constants, 6000 and 8400 mV); `ev3-track3r`'s profile declares no speed, so its adapter is refused until one is measured; `libs/legoconnect` `settings.py` and the connector's `robot_file` still read a robot file's speeds; the profiles' locomotion "why" texts still say a robot file's speeds win (known-stale, the checksum) | CORE-PATH-PLAN.md |
| C | found 2026-12-12 | `sim-duck`'s speed scenario: diagnosed 2026-12-13, see CORE-PATH-PLAN.md "Hardening" (stand-up yaw, a marginal doorway, a cap equal to the caution pace) | |
| C | W1 to W10, the core path finished | built 2026-12-13 to 2026-12-15: see CORE-PATH-PLAN.md "W2" to "W7 as built" and OPEN-ITEMS.md (W8 to W10: the host service as a systemd unit on 127.0.0.1:8050, the nightly duck run, the old links removed) | CORE-PATH-PLAN.md |
| C | the advisor's review of all of phase C, 2026-12-15 | applied: 2cfc5740, d883ea79, e32fc6de, fefbaeb2, 1db17a8d, 4ab44129, c4d4f832, 6a42925e, a2dbf1ae; CI green on 895502e5 | |
| C | Gate C | the machine's part passed 2026-12-15 (b9f295aa): every gate on one HEAD, C1 for the three robots, the LEGO goal set and the duck's challenges 1 and 4 the same before and after, the operator's host service untouched. Closed 2026-12-17 by the operator: the goal per robot by hand is skipped, waiting for the viewer integration | CORE-PATH-PLAN.md "Gate C: the runs" |
| B2 | the commands that survive | built and switched over, 2026-12-16: merged 921c4c43, CI `VERDICT GREEN — success 7`; on the branch `ci-fast`, `check-boundaries` (the names guard with no B2 entry left), `docs-validate`, and `test-core-path` for nxt-shooterbot/mujoco, ev3-base/mujoco and duck/pollen, all EXIT 0 (the implementer's runs); `make ci`'s Docker targets ran in CI only. Switch-over: venvs synced, the host service restarted, the three robots brought up under the new names, 921c4c43 deployed (`DEPLOY PASS`, all four robots online), the nightly unit reloaded, not run by hand. Gate C's by-hand goals are still the operator's | B2-PLAN.md |
| D | the test runs | minimum scope decided 2026-12-16 (RFC-0045 Amendment 1), built on branch `phase-d`: the dataset file and loader (`datasets/profile-check.json`), the tag hook (`challenge --tag`), a private host service per arm, `evaluation run` and `evaluation compare`, `make test-evaluation` (the NXT live, EXIT 0; the duck and the EV3 not run); the LEGO door-gap goal items and challenges 2, 3 and 5 for the LEGO robots on branch `phase-d2` (`make test-evaluation-goals`, the NXT and the EV3 live). Reference passes done 2026-12-18 (RFC-0044 step 0; A `20261217-223004-rfc-0044-reference-1-main-6309ac75-2026-12-17`, B `20261217-233413-rfc-0044-reference-2-main-6309ac75-2026-12-17`, the `duck-ch1` rerun `20261218-074742-rfc-0044-reference-1-duck-ch1-again-main-6309ac75-2026-12-18`: 17 of 17 items within band; the per-seed load check, 6309ac75). Remains: the MCP server, `--json` and the Observatory's tag filter (BEFORE-MVP2.md, section 2) | RFC-0045 |
| E | step 0 and steps 1 to 7 | on main (2026-12-19): step 0, steps 1 to 5, 6a and 7 built (step 7 `412768fc`); step 6b waits on robotics-evals and microduck-nav; 19 `tracked` entries stay open, 10 of them 6b's, 9 for the operator's decisions (BEFORE-MVP2.md, section 2) | RFC-0044-PLAN.md |
| F | later consolidations | unscheduled | BEFORE-MVP2.md, section 2 |
| After F | the learning arc, then LEGO v1 (MVP 1's leftovers where their dependencies allow) | the operator's order, 2026-12-19: all of it before MVP 2 | [BEFORE-MVP2.md](BEFORE-MVP2.md) |
| W | the Workshop MVP (new code only), parallel to B2, D and E | in progress (the Computer vision session) | WORKSHOP-BUILD-PLAN.md, VIEWER-PLATFORM-PLAN.md |
| V | the viewer integration (VIEWER-PLATFORM-PLAN steps 1 to 7) | released by the operator 2026-12-17: steps 1 and 2 now (recording only); D's two reference passes next; then steps 3 and 4 (they move a robot's processes), each with its own before and after; 5b and 6 as their inputs land. Split: this session runfile, runner, host service, Observatory, Mission Control; the Computer vision session libs/sensor, libs/web/viewer, apps/workshop | VIEWER-PLATFORM-PLAN.md |

## 5. Decisions

Taken by the operator on 2026-12-11 (recorded in TARGET-ARCHITECTURE.md section 8):

1. the name **outpost**;
2. one command per component;
3. simulators named by program (`mujoco`, `pollen`, `gazebo`), with the engine recorded and old
   runs kept as history;
4. `nav2/` removed;
5. the rename split around the core-path fix;
6. `mcp` approved for the runner;
7. Mission Control asks the host service (ADR-0040 decision 11).

Waiting: the acceptance of ADR-0040 and ADR-0041 after the advisor's review.

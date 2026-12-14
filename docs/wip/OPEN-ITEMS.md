# Open items: what is not done, and what we are not happy with

**Status:** Living inventory, started 2026-12-13, at the end of phase C (HEAD 76ee11a6 pushed,
later commits local). It lists every item the macro plan, the ADRs, the reviews and the runs left
open, and every result we accepted without being satisfied with it. Each item names where it
belongs. When an item is closed, strike it with the commit that closed it.

## 1. The review of phase C (W1): done 2026-12-13

- ~~The truth-port token; `--no-truth` keeps counting~~ (f8225dca). The duck's body server takes
  no token (Pollen's code), so its connection stays counted only.
- ~~The real NXT and EV3 on their profiles, the Track3r registered~~ (f8225dca).
- ~~The navigator told the measured start pose~~ (f8225dca).
- ~~The LEGO before and after on a fixed goal set~~ (bd1468ed): the same outcomes on both sides
  (4 reached, 1 refused for the same reason), one run per cell.
- ~~`OUTPOST_POLLEN_DIR`~~ (ef62b0bb).
- ~~Every gate on the final HEAD~~: all EXIT 0 except `test-control-page`, which failed 2 of 3 runs
  at load 20 to 50 from other work and passed 3 of 3 at load 0.5 (in section 4).

## 2. Gate C, the operator's part

- One goal per robot (NXT, EV3, duck) given by hand from Mission Control's page, and its run opened
  in the Observatory. Not done yet.

## 3. Decided or planned, not built

**Phase C leftovers:**

- ~~C2's consolidations 2 and 6: the gate programs as one component (`outpost_gate`), the MuJoCo
  world as a library. `nxt_lab` is neither split nor renamed; `apps/ev3-gate/ev3_sim.py` still
  imports it through `ev3_sim_mujoco.py`.~~ Done (W2: b0987c0a, 3e18d417, 32eeb5c1).
- ~~The host file is not gone. `outpost-host init/show/reset/down` still read it, for
  `scripts/host-setup`, `scripts/host-check`, the sim-run skill and its preflight,
  `sim_deployed.py`, three runner tests and the operator's own duck simulator.~~ Done in the
  repository (W3: edf22b68, 788d0400); this machine's installation and `host.json` wait for
  `docs/wip/W3-MACHINE-STEPS.md` to be applied.
- ~~`ROBOTICS_LAB_HOST` and `ROBOTICS_LAB_SIM_LOCK*` remain, and `scripts/sim-lock` is not
  retired.~~ Done (W3: 788d0400).
- ~~`sim_deployed.py` and `robots.sim/duck-sim.json` still assemble their own stack, against the
  core model; the deploy does not mount the host service's gate socket.~~ Done (W4: f779733c); the
  Docker part of `sim_deployed.py` is written and not run.
- The gate, the truth and the referee listen on loopback with no token: decision 11's rule for
  them beyond loopback is not built.
- ~~`outpost-host up` and `down` as command-line clients~~ (W3: 788d0400); adopting orphans after a
  service crash (only pid files today); the referee's scene id when a scene is sent by content.
- Mission Control has no `down`, and does not keep the environment chosen across a restart.
- The NXT and the EV3 cannot run the runner's challenge course, before or after phase C.
- The real robots on the core path (bring-up beside the brick, placement by hand): named in
  ADR-0040, not built or run.

**Later phases, unchanged:**

- B2: the commands per component, the Make targets as `verb-component`, the flags, the ports
  (`lab-nav-server`, `lab-challenge`, `lab-gate` and the rest still carry their old names).
- In parallel with C, not started: `docs/architecture.md` rewritten and dated; the docs hygiene
  (index and handover links, the decision inventory, ADR-0027's kinds, the missing RFC numbers).
- A5: RFC-0044 with its review applied, before phase E.
- D (RFC-0045's test runs) and E (RFC-0044's values).

**This machine and production:**

- The old folders `~/.config/robotics-lab` and `~/.local/state/robotics-lab` are still links to the
  new ones, kept for rollback until phase C ends.
- The production stack on the X3 runs f423cc7e (B1). Phase C (environments, no robot files) is not
  deployed.
- A leftover duck `mapd` (pid 3421410) from the operator's simulator, which a baseline run in C6
  stopped; an `nxt-web --fake` (pid 2872985) of unknown origin. Both left alone.

## 4. Accepted, but we are not happy with it

**Tests and flakes:**

- `sim-nxt` failed 2 of 8 runs at load 8 to 12 (`link_lost`, a dropped request), and one duck run
  had 2 of 297 ticks unpaired at load 7.9. Both reproduced by loading the machine and called
  starvation, but not traced to a process: the logs have no timestamps and the sampler's reads are
  not timed.
- Duck goals to (1.5, 0.5) pass a doorway with no margin: one run had 0.146 m of room against a
  0.15 m floor. Only the speed scenario's goal was moved.
- The speed scenario walks its uncapped run again, up to three times, when the run never asked for
  more than the cap: a declared retry on a precondition, but a retry.
- The three page-race fixes and the SIGKILL escalation have no test seen failing first.
- The sim-first stand-in cannot exist on the core path (`allow_real_runs` is a robot-file key); the
  rule is tested only by `test_sim_first.py`.
- The simulator targets are not in CI: C2b broke `sim-ev3` and nobody saw it until a later run.
- W3's findings: `sim-duck` failed twice and passed on the third run (a stand-up yaw out of
  tolerance in six restarts; one unpaired tick of 299 at max gap 62.9 ms), the same classes as
  above, untraced. `host-check` has two red lines on this machine's Pollen checkouts that are not
  W3's (odometry patch files missing from its allowed list; the touches version it asks for is v2,
  the setup applies v4). The duck's probes need the duck up through the service. The Docker
  targets and `sim_deployed.py` were not run.

**Values and text:**

- Battery limits are generic constants in code: the profiles have none (rule 1, for phase E).
- Profile "why" texts still name `labrunner`, `duck_lab` and say a robot file's speeds win. They
  feed the profile checksum, so they stay until a profile version changes them.
- The referee waits up to 2640 s for a placement, to cover the duck driver's worst case (six
  stand-up tries). Correct, but long; progress reporting from the host service would be better.

**Process:**

- Gate B1 was reported clean when its grep was not, and its "77 PASS" was a run that happened to
  pass a flaky scenario.
- Commits were made with lint failing (the coordinating session three times, an implementer once),
  then amended.
- An implementer ran `pkill -f` once, against the rule; it matched only its own stubs.
- A baseline run stopped the operator's own duck simulator on port 7801.
- An implementer rewrote the takeover checks to expect the regression they should have caught;
  restored in the hardening pass.

## 4a. Found by the redeploy of 2026-12-14, and fixed

- ~~Mission Control answered 500 `internal` for `GET /robots/{id}/map` of a robot whose environment
  was not up or whose host service did not answer.~~ Now 503 `robot_offline`, the answer a drive
  gets, and the page does not ask an offline robot for its map, facts or actions (a3759b9e).
- ~~`deploy.py up` let Mission Control migrate its sqlite (schema 6 to 7) and kept no copy, so a
  rollback could not start.~~ `up` copies the store and the Observatory's index per commit before
  the new containers start; `rollback` restores the copy of the commit it returns to and says what
  that drops (e9d60725). Not covered: the profile store (files, no schema) is not copied; an
  `up --commit <older>` that is not a `rollback` does not restore.
- ~~The two offline tests passed here only by reading the operator's installation (they did not set
  `OUTPOST_INSTALLATION`); CI failed on 7d086c08.~~ Fixed in 2d87ff18, CI green.

**The redeploy itself (2026-12-14):** the installation's `environments` and `simulators` were
applied with the redeploy, as the operator chose. The first redeploy (59409931) failed its browser
smoke on the 500 above; the rollback could not run, because the store had been migrated and no copy
existed, and Mission Control was down for a few minutes; the coordinator rolled forward to 59409931
(healthy, smoke without the browser), then deployed 7d086c08 with the fixes: full smoke PASS.
**Process errors in it:** a rollback was promised without checking it could run; 7d086c08 was
deployed without reading its CI result, which was red (the tests above); the coordinator renamed
the operator's installation file for a few seconds to test with, and restored it.

**Naming leftovers found on the way (for B2):** the registration entry-point group
`robotics_lab.robots`; `NXT_LAB_DATA`; the `nxt-lab-nbc` image tag.

## 5. The plan to close sections 3 and 4, before Gate C

The operator, 2026-12-13: Gate C comes only after phase C's leftovers (section 3, its first part)
and everything in section 4 are closed. The later phases (B2, D, E) and the architecture and docs
work stay where the macro plan puts them. Each workstream below ends with its own check; Gate C's
full run comes last.

### W1. Finish the review (section 1): done

The token, the real robots on their profiles, the measured start pose, the LEGO comparison.
**Check:** the final gates on HEAD, as the review's brief lists them.

### W2. One gate component and the MuJoCo world as a library (C2's consolidations 2 and 6): done

- ~~`outpost_gate`: one package holding the two gate programs' shared server (lease, deadman,
  STOP, the JSON-RPC protocol), with nxt-web and `ev3_gate.py` as its two programs. `ev3_gate.py`
  stays Python 3.5 standard library for the brick, so the shared part is either 3.5-clean or the
  brick keeps its own copy, checked equal by a test (decide in the brief, from the code).~~
  (3e18d417: `libs/gateserver`, 3.5-clean, carried in `ev3_gate.py` as a vendored copy held equal
  by a test; the decision is in CORE-PATH-PLAN.md.)
- ~~The MuJoCo world (`nxt_lab.mj_world`) moves to a library the two simulator wrappers import;
  `nxt_lab`'s NXT-only parts go to `robots/nxt-shooterbot/` (ADR-0041); `nxt_lab` is gone.~~
  (b0987c0a: `libs/mujoco`, `outpost_mujoco`. 32eeb5c1: the NXT-only parts stay in `apps/nxt-web`
  as `outpost_brick`, not in `robots/nxt-shooterbot/`, because the operator's host entries name
  that path.)
- **Check:** the existing gate, simulator and core-path tests unchanged in outcome;
  `check-boundaries` with the new package. Run on 32eeb5c1: see CORE-PATH-PLAN.md, "C2's
  consolidations 2 and 6 as built".

### W3. The host file and the old variables go: done (the operator's go, 2026-12-13)

- ~~`outpost-host init/show/reset/down` replaced by the host service and its command-line clients
  (`outpost-host up`, `down`, `status`, `environments`, which call the service); the sim-run skill,
  its preflight, `scripts/host-setup` and `scripts/host-check` rewritten onto them.~~
  (788d0400: `outpost-host up|down|place|status|environments|lock`, `outpost_host.running()` for a
  tool that needs the simulator that is up; the runner's NXT and EV3 simulator tests and
  `test_no_navigator` stand a host service in, `libs/runner/tests/hostservice.py`; `sim_deployed.py`
  brings the duck up through a service of its own. edf22b68: the skill, its preflight,
  `host-setup` and `host-check` read the installation's `simulators.pollen` and its `environments`
  entry.)
- ~~`ROBOTICS_LAB_HOST` gone; `ROBOTICS_LAB_SIM_LOCK*` renamed `OUTPOST_SIM_LOCK*`;
  `scripts/sim-lock` retired (the lock is the library's).~~ (788d0400: `outpost-host lock -- CMD`
  is the wrapper Make uses; the lock file keeps its name, `robotics-lab-sim.lock`; the lock was
  free when the variables changed.)
- The operator's own duck simulator moves to an installation entry; this machine's host file is
  retired with the operator's go, a copy kept. **Written, not applied:**
  `docs/wip/W3-MACHINE-STEPS.md` (the entry, `simulators.pollen`, the one command; edf22b68). The
  coordinator applies it, and moves `host.json` aside afterwards.
- ~~With the host file gone, `outpost_brick` moves to `robots/nxt-shooterbot/` (ADR-0041).~~
  (8e0e90bd: the package, its tests, `pyproject.toml` and `uv.lock`; `apps/nxt-web` keeps the NXC
  programs, the toolchain, the Dockerfile and the brick's setup and recordings.)
- **Check:** a grep for `ROBOTICS_LAB` and `host.json` finds only history; the sim-run preflight
  green; `make sim-duck` and `test-core-path` for the three robots. Run on 8e0e90bd: see
  CORE-PATH-PLAN.md, "W3 as built".

### W4. Nothing assembles its own stack: done (f779733c)

- ~~`sim_deployed.py` and `robots.sim/duck-sim.json` onto the core path: the deploy mounts what the
  host service needs, or the test brings the duck up through the host service against the deployed
  Mission Control. Then the file goes.~~ (f779733c: the test brings the duck up through a host
  service over one installation with an `environments` entry; `scripts/deploy.py` mounts the gate
  socket that entry's service says is up; the robot is `duck`; `duck-sim.json` is gone. The Docker
  part has not been run: Docker is the operator's.)
- **Left, for the operator:** the adapter tests (`test_duck_adapter`, `test_duck_real`,
  `test_adapter_contract`, `test_nxt_adapter`, `test_ev3_adapter`, the real variant of
  `test_nxt_page`, `test_ev3_page`) still start a gate on stand-in hardware, in
  `tests/standin.py` only. They test Mission Control's adapter against a gate that can be made to
  misbehave, so they cannot be the runner's tests. **Decided by the operator, 2026-12-13: they stay
  in `tests/standin.py`**, the only module the guard allows besides `corepath.py`; the core path
  stays the only way a robot runs.
- **Check:** `scripts/check_test_stacks.py`, in `make check-boundaries`, fails a Mission Control
  test that starts a gate, a referee, a connector or a simulator itself (`corepath.py` and
  `standin.py` aside); its self-test plants each kind. Run on f779733c: `ci-fast` 250 `^PASS`
  lines, `test-control-page`, `sim-nxt` 53, `sim-ev3` 33, `test-core-path` 17, 17 and (duck) all
  stages, `sim-savemap`, `sim-duck` 84 on the third run (the first two failed: CORE-PATH-PLAN.md,
  "W4 as built"), `check-boundaries`, `docs-validate`.

### W5. Reach and robustness of the host service

- ~~The gate and the referee follow decision 11's rule beyond loopback (a token), as the host
  service does.~~ (7bdc956f: no start beyond loopback without `OUTPOST_HOST_TOKEN`; the gate's
  `hello {token}`, STOP open; the referee's `params.token`; loopback open. **For the operator:**
  the real EV3's gate started with `--host 0.0.0.0` needs the variable now: ADR-0040 amendment 4,
  proposed.)
- ~~Orphan adoption: a restarted host service finds the processes of its entries by their pid
  files and either adopts or stops them, never leaves them.~~ (47bdc1db: `Service.adopt`; tested
  with real processes, and shown on the NXT: SIGKILL of the service, the next one logs "adopted
  nxt-shooterbot in mujoco: 3 programs still running". Not run for the duck.)
- ~~The referee's scene id when a scene is sent by content (a checksum of the canonical JSON).~~
  (d19d1bc6: `scenefile.content_id`, `scene-` and 16 hex digits; `up` and `runner.place`.)
- ~~The host service reports placement progress (`placing`, try n of m), and the referee's wait
  follows progress, not one 2640 s bound.~~ (055fe4c4: `/status` `progress`, the wait per step,
  480 s without one; Mission Control's row, brief and card.)
- ~~Mission Control: `down` for an environment, and the chosen environment kept across a
  restart.~~ (775ca236, e2e2d587: the route, a Take down button, `robot_environments`, schema 8.)
- ~~The referee's token path: `/environments` gives the truth token to any loopback caller ...~~
  (64f7f01a: no `truth_token` in `/environments` for anyone; the referee reads it at launch;
  `runner.truth` for a reader. The challenge course, up with `referee: false`,
  had no way to a LEGO truth: closed by W6, 2c61bc83, `POST /truth-token`, ADR-0040 amendment 5,
  proposed.)
- ~~`real` entries take the simulator lock during `up`.~~ (538c5694: `starts_simulator = False`.)
- ~~`sim-duck` after W4: the STOP scenario found no truth address while the host service was
  placing the simulator.~~ (a37db6ad: the row says `restarting` and keeps its addresses, Mission
  Control takes them from it, the test reader waits and names the service's state. **Not
  reproduced:** the row had the addresses while placing already; a failed place, which has none,
  is W7's stand-up item.)
- ~~`test-core-path` (NXT) failed once at stage 5 after W2: `/down` refused 409 `goal_running`.~~
  (0efa1e6c: the referee finishes the goal's watch before it answers a `goal.status` that reads
  the end; the interleaving forced in `test_navapi_place.py`, red before, green after; the cause
  is inferred from the symptom, there is no timestamp of the original.)
- **Check:** unit tests for each; a restart of the host service with a robot up adopts it.
  Run on b3aac61b (the rest of the tree is documents): `make ci-fast` 255 `^PASS` lines (250
  before; five new test files), `test-control`, `test-control-page` (21), `sim-nxt` 53, `sim-ev3`
  33, `sim-savemap` 29, `sim-duck` 84 (first run, load under 8), `test-core-path` nxt-shooterbot
  17, 17 and 17 (a fourth, 17, before the last fix), ev3-base 17, duck 19, `check-boundaries`,
  `docs-validate`.

### W6. The LEGO robots run the challenge course

- ~~The course builds its seeds for any robot with a profile and a MuJoCo entry, through the host
  service's `up` and `place`; the NXT and the EV3 get a before and after like the duck's.~~
  (2c61bc83: seven causes, each found by running the course; CORE-PATH-PLAN "W6 as built". The
  course's truth route is `POST /truth-token`, ADR-0040 amendment 5, **proposed**. There is no
  "before" for this course: it could not run at `0bdac141` either; the goal-set comparison above
  stands for the LEGO robots' before and after, and this is their course table.)
- **Check:** ~~`lab-challenge` on five seeds for each LEGO robot, passing or failing for a stated
  reason.~~ Challenges 1 and 4, seeds 1 to 5, at 2c61bc83: NXT 10 of 10, EV3 10 of 10 reached by
  truth, the navigator's connections to the truth 0 in all 20; the duck's course on seeds 1 and 2
  of both challenges passes as before. `make ci-fast` EXIT 0, `sim-nxt` 53, `sim-ev3` 33,
  `test-core-path` nxt-shooterbot 17, 17, 17 and ev3-base 17, `check-boundaries`.
- **Left, for the operator:**
  - Amendment 5 is proposed, not accepted.
  - The NXT's and the EV3's profiles name no `footprint.overhead_clear_m`; the evaluator uses the
    robot's `footprint.height_m` for them (W8's new profile version could name it).
  - The NXT's two longest-detour seeds (challenge 4, seeds 4 and 5) ended 0.241 m and 0.293 m
    from the goal, against a reached radius of 0.30 m: a pass by 7 mm that another start of the
    same seed could miss.
  - Challenges 2, 3 and 5 to 20 were not run on the LEGO robots; 21 to 23 need a live map or were
    not run; 24 to 31 draw their seeds with the duck's footprint (`challenges.PATH_R_M`,
    `OVERHEAD_M`), a frozen draw.

### W7. The tests we are not happy with

- **From W6:** `lab-go` on the NXT is now refused (its registration's payload needs a map);
  `lab-explore` and `lab-eval` on the LEGO robots not checked: each runner command either works for
  a LEGO robot or refuses it with a stated reason, tested. The LEGO robots on the challenges W6 did
  not run (2, 3, 5 to 21), and challenges 24 to 31 drawing seeds from the duck's footprint constants
  instead of the robot's profile (rule 1). The NXT's challenge 4 margins (seed 5 inside the radius
  by 0.007 m; 0.1 m spread between starts of one seed) measured over repeated starts.
- **The load stalls:** timestamps in the logs of the gate, the referee and the sampler; the
  sampler's reads timed. Reproduce at load (the method the hardening pass used), find the stalled
  process, fix it if it is ours; if it is starvation, the evidence says so with numbers.
- **The doorway:** every duck goal through the 0.146 m doorway checked against the clearance model;
  either the goals move clear of the margin or the navigator's floor is shown right and the scenario
  set is changed with that reason.
- **The speed scenario's retry:** the precondition (a run that asks for more than the cap) made
  deterministic, so the retry goes.
- **Failing first:** the SIGKILL escalation tested with a stub that ignores SIGTERM; the page races
  forced with a delayed boot and seen failing on the old code; the truth-token tests seen failing
  against a server without the token.
- **robotd under load:** after W4, one `sim-duck` run at load about 6 (under the limit of 8) had
  robotd's control loop at 14.4 Hz against its 45 Hz floor.
- **The duck's stand-up after W3:** one `sim-duck` run failed because the duck did not stand within
  0.05 rad of its dock in six restarts. The driver's bound worked; the stand-up is unreliable.
- **`host-check` on this machine:** two red lines on Pollen's checkouts (patch files beyond its
  allowed list; the touches patch it asks for, v2, differs from the one setup applies, v4).
- **The page tests under load:** at load 20 to 50, `test_page_objects` timed out its 8 s page boot
  and `test_page_review` failed in `browser.close()` after all its checks. Diagnose with the load
  method, as for the stalls.
- **The sim-first stand-in on the core path:** `allow_real_runs` as an installation entry key, so
  the live check comes back.
- **Simulator targets in CI:** the MuJoCo targets (`sim-nxt`, `sim-ev3`, `test-core-path` for the
  LEGO robots) in a CI job; the duck's (Pollen's simulator) in a scheduled run on this machine.
- **Check:** each with its own run; then section 4's test items struck.

### W8. Values and text

- Battery limits into the profiles, and the stale "why" texts corrected, as a new profile version
  per robot (the checksums move; the operator's go).
- The NXT's and the EV3's profile "measured" texts still name `nxt_lab.world` (the package is
  gone; the texts feed the checksum), corrected in the same new version.
- `libs/legoconnect`'s `settings.py` and the connector's `robot_file` still read robot-file speeds:
  they read the profile instead (rule 1).
- The Track3r's profile declares no speed, so its Mission Control adapter is refused. Its speeds are
  a real measurement (RFC-0044, phase E); until then it stays refused, which is correct, and this
  item records why.
- **Check:** the profile tests; the runs record the new versions.

### W9. Process

- A pre-commit check that runs the Markdown lint on staged files, so a commit with lint failing
  cannot be made.
- A guard in the simulator start path that refuses the operator's default state folder and port
  unless named, so a test or a baseline cannot stop the operator's simulator.
- The implementer brief template gains the no-`pkill` rule and "a check is never rewritten to
  expect broken behaviour".

### W10. This machine and production (each with the operator's go)

- The links `~/.config/robotics-lab` and `~/.local/state/robotics-lab` removed.
- ~~Pids 3421410 and 2872985~~ (stopped 2026-12-13).
- The X3 stack redeployed from HEAD, with its smoke and a rollback ready: done once on 2026-12-14
  (7d086c08, section 4a); again at Gate C.
- `outpost-host serve` on this machine as a lasting service (a systemd user unit), so the duck's
  entry is reachable from the deployed Mission Control; until then it shows `unreachable`. Needs
  the operator's go.

### The operator's decisions (2026-12-13)

- W3: the host file is retired, the operator's copied first.
- W8: battery limits and corrected texts as a new profile version per robot.
- W7: the duck's tests run nightly on this machine; the MuJoCo ones join GitHub CI.
- W10: pids 3421410 and 2872985 stopped (done 2026-12-13, both confirmed gone).

### Then the review, then Gate C

When W2 to W10 are done (the operator, 2026-12-14): push everything as a check-in, the advisor's
review on Fable 5.1 of all of phase C's scope, its findings applied. Then Gate C: every gate on HEAD
in one run, C1 for the three robots, the before and after comparisons for the
three robots, and the operator's goal per robot by hand from Mission Control's page.

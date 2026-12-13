# Open items: what is not done, and what we are not happy with

**Status:** Living inventory, started 2026-12-13, at the end of phase C (HEAD 76ee11a6 pushed,
later commits local). It lists every item the macro plan, the ADRs, the reviews and the runs left
open, and every result we accepted without being satisfied with it. Each item names where it
belongs. When an item is closed, strike it with the commit that closed it.

## 1. In progress now (the review of phase C, being applied)

| Item | Belongs to |
| --- | --- |
| The truth ports answer only with a token the host service gives the referee, never the navigator; `--no-truth` keeps counting connections (the operator, 2026-12-13) | ADR-0040 amendment 3, ADR-0022 |
| The real NXT and EV3 on their profiles: the Track3r registered; the robot-file speeds and battery values removed | rule 1, the operator 2026-12-13 |
| The navigator told the measured start pose after a placement, for every kind | amendment 3 |
| The LEGO before and after comparison on a fixed goal set (0bdac141 against HEAD) | Gate C |
| `ROBOTICS_LAB_POLLEN_DIR` renamed `OUTPOST_POLLEN_DIR` | ADR-0041 decision 6 |
| Every gate, once, on the final HEAD | Gate C |

## 2. Gate C, the operator's part

- One goal per robot (NXT, EV3, duck) given by hand from Mission Control's page, and its run opened
  in the Observatory. Not done yet.

## 3. Decided or planned, not built

**Phase C leftovers:**

- C2's consolidations 2 and 6: the gate programs as one component (`outpost_gate`), the MuJoCo
  world as a library. `nxt_lab` is neither split nor renamed; `apps/ev3-gate/ev3_sim.py` still
  imports it through `ev3_sim_mujoco.py`.
- The host file is not gone. `outpost-host init/show/reset/down` still read it, for
  `scripts/host-setup`, `scripts/host-check`, the sim-run skill and its preflight,
  `sim_deployed.py`, three runner tests and the operator's own duck simulator. Retiring them needs
  the operator's go.
- `ROBOTICS_LAB_HOST` and `ROBOTICS_LAB_SIM_LOCK*` remain (exempt in B1, to go with phase C), and
  `scripts/sim-lock` is not retired.
- `sim_deployed.py` and `robots.sim/duck-sim.json` still assemble their own stack, against the core
  model; the deploy does not mount the host service's gate socket.
- The gate, the truth and the referee listen on loopback with no token: decision 11's rule for
  them beyond loopback is not built.
- `outpost-host up` and `down` as command-line clients; adopting orphans after a service crash
  (only pid files today); the referee's scene id when a scene is sent by content.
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

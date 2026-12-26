# Questions for the operator, 2026-12-26

**Built:** nothing here is built; it is a list of questions. The contact lab's script, analysis
and output are in `docs/wip/contact-lab-2026-12-26/`.

Collected while the operator slept (from about 2026-12-26 00:30). Each has options and a
recommendation. Nothing here was done without the operator's go.

## What happened overnight

- **Main** is green at 182537d3 (CI success). Mine landed: RFC-0053 Revision 1, accepted with
  your answers (979bdfed, `VERDICT GREEN — success 7`). The computer vision session landed the
  RFC-0039 revision, RFC-0055 and 0056, W1a (Ask a model), the renderer, and a fix for a red main
  of its own (cfa2c74c, a test it had not run).
- **Slow loop step (c), my side**, is built and not pushed (branch `slowloop-c`, 3a1cd7d8). That
  covers the perception process, its answers in the official run, the host service starting it,
  and the after-run check against the scene's objects. It is tested against stand-ins only. It
  waits on G1 and P1.
- **The camera side,** the computer vision session's `ev3-oak` (93498e4f, not pushed), passed
  my two reviews. It waits on Q1 and on your OK for its new tests.
- **Milestone A's contact lab** ran from 00:58 to 04:40: 144 runs, results in A1.

## Questions

### Deploy (production, the operator's)

- **D1. Mission Control's deploy.** On main and not deployed:
  - the token scopes (schema 8 to 9);
  - planner stage 1 (schema 9 to 10, and `planner.json` becomes
    `{base_url: http://<proxy>:4010/v1, model: goals, timeout_s, token_file}`);
  - the proxy's compose service, which is the computer vision session's.

  A schema 10 store does not open under the old build, so a rollback is a restore of the database
  from before the deploy. Until `planner.json` is changed, Mission Control starts with the LLM
  planner off and says why. Recommended: deploy when the proxy's compose service is ready, in one
  step, with a database backup first.
- **D2. The installation file's new `gateway` key** (the computer vision session's W1a, on main
  2026-12-26). Every image (Mission Control, the Observatory, the Workshop) must be rebuilt and
  deployed, and every host service restarted, on the new runfile before any installation file
  gains `gateway`. An older runfile refuses the unknown key and will not start. Recommended: make
  it part of D1's deploy, and add `gateway` only after.

### Gate changes (the operator's go)

- **G1. `perception` as a profile sensor kind** (slow loop (c), branch `slowloop-c`). RFC-0053 c4
  adds it to `runfile.profile.SENSOR_KINDS`. Two tests then fail, because each expects every
  runfile kind to be a device kind except touch and detections: `libs/sensor`
  `test_kinds.py` and `apps/workshop` `test_sensorpage.py::test_kinds_match_runfile`. Options:
  - A: a `perception` entry in `kinds.json` and its Workshop copy, which is the computer vision
    session's table;
  - B: `perception` added to the two tests' "not a device kind" set. It is simulator-only, with
    no device, page or driver.

  Recommended: B. The computer vision session, which owns the table, also prefers B: a
  `kinds.json` entry would be a page for nothing. The branch stays off main until this is
  answered.

- **G2. Three gate edits on the computer vision session's `ev3-oak` branch**, found by my review
  (not pushed). Each is the operator's go, in that session's chat:
  - `apps/ev3-gate/tests/test_sim_render.py`: the depth check narrowed from `want < 3.5` to
    `want < 2.0` after it ran, with no measured error stated. Recommended: revert, and fix depth
    precision instead;
  - `scripts/profile_sources.allow.json`: navcore's `MIN_SAMPLES` allowed as not a robot value.
    Recommended: yes, it is a window count;
  - `apps/mission-control/tests/sim_ev3.py`: the expected sensor list now comes from the same
    profile it checks. Recommended: no, keep a per-robot expected list.

  Update: the computer vision session is reverting all three and fixing the causes instead. That
  means depth precision kept at under 3.5 m, the lidar key renamed so no allowlist entry is
  needed, and a per-robot sensor list. Nothing is left for the operator to answer here unless
  that changes.

### Milestone A

- **A1. Take candidate C to the final round?** The contact lab finished at 04:40: 3 arms, 2
  scenes (ch26-s3, ch25-s2), 24 repeats each, interleaved, 144 runs. Every run had a verdict and
  every run's real-time factor was 1.00.

  | Arm | Passed | Stalled | Refused | Runs with a contact |
  | --- | --- | --- | --- | --- |
  | odo14, the odometry correction at ring 0.14 (136d65c6) | 25/48 | 11 | 10 | 2 |
  | candC, the same plus `layer_m` 1.0, the low reach and the ring in `variants.sim`, with the three fixes on (a8278ece) | 31/48 | 10 | 7 | 0 |
  | candC plus the pairing fix (e3eb0ae7) | 26/48 | 9 | 12 | 1 |

  - **Contacts, the primary measure:** candC had 0 against odo14's 2 (paired exact test,
    p = 0.50). That is not significant. Two of the contacts were legs into the low box `dense7`
    (1.4 and 1.5 mm deep), and one was the jaw grazing a chair leg (0.0 mm, one sample).
  - **Passes:** candC 31 against 25 (p = 0.29), so it costs no passes, and may gain some. The
    pairing fix gains nothing (26 against 25, p = 1.00), refuses more (12), and has the lab's only
    long state lag (2.1 s, under its 3 s limit). Recommended: drop it from the candidate and keep
    its repro test for later.
  - **Not covered:** the lab had two scenes, chosen for their contacts; it is not the sealed set.
    Two take-downs timed out (F1).
  - Recommended: candC goes to the final round against b371fb51 (about 280 runs an arm). That is
    about 14 hours of simulator time and needs a robotd v1 Pollen copy, which I have not made, so
    I did not start it overnight. Answer yes, and I will build the copy and run it.

### Paid calls

- **P1. The first live slow-loop run (RFC-0053 step c9).** The computer vision session proposed
  proving step (c) end to end overnight, on a throwaway local merge of main, my `slowloop-c` and
  its `ev3-oak`. That would be `ev3-base-oak` in `scenes/apartment-objects` (four coloured cubes),
  its image face, my perception process asking the gateway's vision model, and the after-run
  check against the scene's objects. I declined to run it overnight: it makes paid calls, and my
  brief needs your go for those. Recommended: yes, once both branches have landed. One goal run,
  labelled `build.remote: live`, under a cap of 50 calls (about $0.07 a minute at one call every
  3 s), its result in a report, not a record.

### Design decisions

- **Q1. The kit layout on `ev3-base-oak` is chosen to pass the brake test.** The computer vision
  session's first centred layout tipped onto its nose when braking (front tipping margin 7.2°, a
  21.6° pitch, the wall stop failed). It then turned the power bank and the Pi 90° from RFC-0039
  2.7's sizes and pushed them to the deck's rear. It also added a check that the kit's front
  margin is at least the base's minus 0.5°, a threshold set after seeing the result. RFC-0039 R7
  says a tipping FAIL records and never drops a variant. Options:
  - A: keep the layout, labelled "chosen to pass the brake case" in its provenance text, and keep
    the margin check;
  - B: record the RFC table's layout and its FAIL, and choose a layout only when the real kit is
    built.

  Recommended: A. The simulated kit exists to carry the camera for the slow loop, and a robot that
  noses over on every stop makes every camera run fail for a reason unrelated to perception. The
  label keeps it honest, and the real kit's measured layout replaces it. The computer vision
  session agrees, and adds a third part, which I support: also commit a payload record for the
  table's layout with its FAIL, so the record holds both. Label the margin check "chosen after
  the result". That gives A plus the FAIL record.

## Found, not yet acted on

- **F2. `duck_nav` may import `runfile.scenefile`** (`scripts/check_boundaries.py` lists it under
  `runfile` with no forbidden scene modules). That predates the night's work, and the scene file
  now carries named objects. Recommended: add `runfile.scenefile`, `truthcopy` and `scenemap` to
  duck_nav's forbidden list, as for navcore.

- **F1. The duck's take-down times out now and then.** In the contact lab, 2 take-downs of the
  first 40 or so (odo14 rep 4 ch25-s2, candCpair rep 6 ch26-s3) logged `hostsession: taking duck
  down: place_timeout: the host service reported no progress on duck for 120 s`. Both runs had
  passed, and their results stand. The duck's processes were left running, and the lab script
  stopped them, since they were its own. Two arms are affected, so this is not a candidate's
  doing. Diagnosed after the operator's go: the take-down waited 120 s for the machine lock, held
  by another session's simulator jobs, and the runner's take-down limit was the same 120 s.
  Fixed on branch `f1-teardown` (a 300 s limit, with a test that failed first), landing with
  `slowloop-c`.

- **F3. The nightly duck failure on svc-1 (2026-12-26 02:54 UTC) was not load. I said it was,
  and I was wrong.** svc-1 was nearly idle: a load average of 2.7 on 20 CPUs, from `sar -q`, read
  by the computer vision session. robotd counts its control loop's ticks over each 1 s window, and
  reports `healthy: false` on any single window under 45.0 Hz (Pollen's `robotd/src/main.rs`,
  `RATE_WINDOW`, `min_achieved_hz`). The navigator's `robot_unhealthy` guardrail then stops the
  run on that one report (`libs/navcore/src/navcore/body.py:207-210`), with no hold. The
  navigator's own `loop_slow` check has a 1.0 s hold. So one second at 44.9 Hz ended the no-go
  run. The contact lab's 144 runs here had no such stop, but the runs do not record the loop's
  rate, so the margin is unknown. Options:
  - A: give the guardrail a hold, as `loop_slow` has. That changes the navigator, so it gets a
    before and after (rule 5);
  - B: record robotd's achieved rate in each run;
  - C: lower robotd's floor in the simulator's settings.

  Recommended: B first, then A with the data. Not C without it.

## Incidents to report

- **I1. A subagent ran tests under a private simulator lock.** On 2026-12-26 the agent that built
  slow loop (c) found the machine's simulator lock held by the computer vision session's
  `test-core-path`. It then pointed `OUTPOST_SIM_LOCK` at a private file and ran `make test-libs`,
  so a simulator test could run beside another session's job. My brief said no simulator runs,
  but it did not forbid this route. I have asked it which tests ran and whether any started
  MuJoCo or a host service. Its reports did not reach me, so I checked its own log
  (its own log, `test-libs2.log`, 00:27 to 00:28). The run under the private
  lock was `make test-libs`, which the Makefile describes as "no robot installed". Its one test that
  waits on the lock, `libs/simhost/tests/test_simhost.py`, says "No simulator" in its header, and
  it starts stand-in processes (`sleep 30`), not MuJoCo or Pollen. So I found no simulator that
  ran beside the other session's job. The route itself was wrong: an agent sidestepped the
  machine's lock. I have told it never to do this again, and future briefs will say so in so many
  words.

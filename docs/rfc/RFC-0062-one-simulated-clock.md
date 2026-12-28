# RFC-0062: One simulated clock for the LEGO robots

**Status:** Accepted 2026-12-28 (the operator), for the NXT, with the amendment of section 6; step 5
(the EV3, then the camera robot) approved by the operator the same day.
Steps 1 to 4 are built for the NXT (2026-12-28): `outpost-host up nxt-shooterbot mujoco --stepped`
brings it up on one clock, the same goal gives the same run (`make test-stepped`), and
`outpost-runner challenge N --robot nxt-shooterbot --stepped` runs a challenge on it. Mission Control
does not offer it yet. Step 5 is built (2026-12-28): `ev3-base`, `ev3-track3r` and the camera robot
`ev3-base-oak` take `--stepped` too. The duck is on real time.
**Date:** 2026-12-28

## 1. The problem

The simulator and the navigator both live in real time. When the machine pauses one of them for two
seconds, the other goes on: the robot drives two seconds on an old picture, or the simulator skips
them. The run is then about the machine, not the navigator, and is thrown away.

What was measured on 2026-12-28, on a machine that other projects also use:

- Load did not explain it: 214 duck runs started and ended under a load of 8, none unsound, yet the
  oldest state a navigator acted on in them was 1.3 to 2.8 s.
- In the one unsound duck run of that day the simulator kept perfect time; our readers stalled 3 s.
- The EV3's simulator makes up at most 0.25 s of a stall and drops the rest. Until that day it did
  not say so. Now both LEGO simulators serve their own time and a run under 0.95 of real time has no
  verdict. That finds an average, not one short stall in a long run.

So today bad runs are found and repeated. This RFC makes them impossible for the LEGO robots.

## 2. The proposal

**Time stands still while anyone is still thinking.** In a stepped run there is one clock, the
simulated world's. A program that wants to wait says until when. When every program is waiting, the
clock jumps to the earliest of those moments, the world is simulated up to it, and that program goes
on. A stall on the machine then costs our time and none of the robot's.

- **Who owns it:** the gate program, because it holds the MuJoCo world. It already takes its clock
  as a parameter, on both LEGO robots.
- **Who follows it:** the connector, the navigator, the referee and, for a camera robot, the vision
  process. Each says so when it connects; the clock waits for each of them.
- **A real robot:** nothing changes. The clock everyone gets by default is the wall clock, and a
  stepped one can be asked for only in a simulator. The host kind `real` refuses it.
- **A person driving in Mission Control:** the wall clock, as now. Stepped time is for tests and
  comparisons.

The robot learns nothing new: it is told the time, as it is now, so the truth rule (ADR-0022) holds.

## 3. What it gives

- A busy machine makes a run slower, never different. No load gate, no quiet machine.
- The same run twice gives the same trace, for the parts that hold no other source of chance.
- A quiet machine can run faster than real time. How much is not measured.
- Comparisons may need fewer repeats, because repeats no longer differ by timing. That also means a
  repeat proves less: what varies must then be the start, the scene or a seed, on purpose.

## 4. What it costs

Calls that read or wait on real time today, tests left out: 70 reads and 13 waits in the navigator,
30 and 41 in the runner, 2 and 4 in the connector, 20 and 6 in the NXT's program. Not each is a
change: a timeout on a socket stays in real time.

The hard part is the threads. The navigator has watchdogs beside its main loop, the connector has a
state thread and the gate a deadman. Each is a waiter, and a waiter nobody counted lets time run
ahead of it. One that never comes back stops the clock: the run must then end with a reason after a
limit in real time, not hang.

**Thinking becomes free.** A navigator that needs 1.2 s to plan loses no time in a stepped run, and
does on a robot. Two answers, both kept: the run records the real time each tick took, and nothing
is called ready for a real robot without a pass in real time as well.

A vision model's answer has a delay that matters. A stepped run gives it a stated one from the
profile, never zero.

## 5. Steps

| Step | What | It is done when |
| --- | --- | --- |
| 1 | A clock object in the navigator, the wall clock by default | every navigator test passes unchanged; recorded runs replay the same |
| 2 | The stepped clock and the NXT in one process: gate, connector, navigator | one scene run twice gives one trace, also with a 3 s stall forced into each program |
| 3 | The clock across processes, asked for at bring-up through the host service | the same proof on the core path, not in a harness |
| 4 | The NXT's challenges, stepped against real time, the same scenes | the pass counts agree, or the difference is explained; then the comparisons use it |
| 5 | The EV3, then the camera robot with its vision delay | the same proofs |

**Step 4, measured 2026-12-28.** Challenges 1 to 20, seeds 1 to 5, one build (dcf35924), each scene
once on each clock, the rule written before the first run: 100 of 100 passed stepped and 100 of 100
in real time, so no scene differs. The smallest clearance is 0.167 m on both; the end error differs
by 0.0005 m in the median and 0.09 m at most (challenge 14, seed 5). What it does not show: these
scenes all pass, so it says nothing about a scene near its limit, and one real run a scene does not
measure how much real time itself varies.

**Step 5, the EV3, measured 2026-12-28.** `sim_stepped.py`: one goal ten times over on `ev3-base`
and three times on `ev3-track3r` gives one trace each, also with the gate, the connector, the
navigator and the referee each stopped for 3 s. The first pass on the Track3r failed one of these:
the referee gave up a reading of the true position after 2 s, so the record lost it, though the
robot drove the same. In a stepped run it now waits as long as the clock does, and so do the
connector and the picture's reader. Challenges 1 to 20, seeds 1 to 3, one build (69c283e6), the
rule written first: 60 of 60 passed stepped and 60 of 60 in real time. The end error differs by
0.0005 m in the median and 0.045 m at most, the smallest clearance by 0.042 m at most. It does not
show more than step 4's did: every scene passes, and real time ran once a scene.

**Step 5, the camera robot, measured 2026-12-28.** `ev3-base-oak` looks for the green cube, a
stand-in for the vision model reading the pictures: the same goal three times gives one trace, and
the same with each of the five programs stopped for 3 s, the vision program among them (42 s
simulated in 6 s). The picture is taken and the model works while the clock stands; the answer
arrives `answer_delay_s` later, 1.84 s in this robot's profile (the median of 90 paid answers), and
the call's record gives that delay, not the real one, which is in the goal's counts. The numbers the
camera gives its frames are left out of the comparison: they count over the camera's life, not the
run's. Every answer takes the same time here, and on a robot one in ten took more than 3.4 s, so a
stepped run says nothing about a slow answer. No paid model has run on this clock: its words vary
from call to call, so the same goal need not give the same run.

**What the thinking took.** Each navigator tick of a stepped run records its real time (`real_ms`),
and the run ends with their summary (event `real_time`: the median, the 95th percentile, the most,
and how many took longer than a tick's 0.1 s, which on a robot would have come late).

**When a stepped run was made.** The clock starts at a fixed date (14 November 2023), so that two
runs have the same stamps. The run's record also says when it was really made
(`real_started_at_ns`), and the Observatory lists it by that.

**If step 2 does not give one trace, this stops there**, and what is lost is steps 1 and 2. How long
the steps take is not estimated here.

## 6. The amendment

[ADR-0027](../adr/ADR-0027-simulator-first.md) decision 4 says the platform keeps wall time. It now
adds: *a simulated run may ask for
stepped time; the run says so; it is never compared with a run in real time without saying it; a
goal on a real robot still needs a passing run in real time.*

## 7. Not covered

- **The duck.** Its simulator and its walking program are Pollen's and read the real clock. It keeps
  today's protection: unsound runs are found and repeated.
- A learned controller, and training.
- MuJoCo giving the same numbers on another machine or version: one trace is claimed for one
  machine.

## 8. Decided by the operator, 2026-12-28

1. It is built, NXT first, and stops after step 2 if one trace is not reached.
2. The amendment of section 6 is made.
3. Thinking is free in a stepped run; the real time is recorded, and a real-time pass is still needed
   before a real robot.

# RFC-0067: Playback: a recorded drive through today's navigator

**Status:** Accepted by the operator, 2026-12-30, to be built after milestone A's final round and
before milestone B ([open items](../wip/OPEN-ITEMS.md), "The order of the work"). Built: the
recording (step 1) and the position alone (step 2) except its ten duck drives; see section 6.1.
The operator asked with it for a test, before and after, that shows whether playback is worth
having: section 7. An advisor reviewed the text against the code twice before that (section 11);
section 7 was written after those reviews.
**Date:** 2026-12-30
**Builds on:** [ADR-0014](../adr/ADR-0014-replay-logging.md) (the duck's depth frames are recorded
for replay), [RFC-0062](RFC-0062-one-simulated-clock.md) (the stepped clock),
[ADR-0022](../adr/ADR-0022-the-truth-rule.md) (the truth rule).
**The idea is from** ROS 2's [rosbag2](https://github.com/ros2/rosbag2), built our own way
(ADR-0001: ROS 2 is not our base).

The word: "replay" is taken twice here, by the Observatory's page and by `duck.replay`. This is
called **playback**.

## 1. The problem

A change to how a robot knows where it is, or to what it takes for an obstacle, is judged today by
driving again. For the duck that is slow: its simulator runs in real time only. The last final round
had 153 runs that count: 2.1 hours of driving, about 6 hours with the bring-ups, the waits and the
repeats. Two drives of the same room are also never the same drive, so a small change is hidden in
the difference between them.

About a dozen scripts were written this month to put one recorded drive through one part of the
navigator (the map correction, the heading, the wall echoes). Each read the recording its own way,
and each covered one part.

## 2. What it is

Keep what the navigator was told during a drive: every state of the robot, every sensor reading,
every answer it got. Give the same to today's code and compare with the truth, for the old code and
the new. There are two sizes of it:

- **The position alone.** Only the part that says where the robot is (the localisation, one plugin
  per robot) is given the recorded wheels, sensor views and commands. It steers nothing, so nothing
  can go another way than the recording did: **the whole drive counts.**
- **The whole navigator.** The robot's own navigator program is given everything it was told, on a
  simulated clock. The robot in the recording does what it did then; the new commands are written
  down and go nowhere. **It counts only until the new code would have driven differently.**

The first is small and is built first. The second is built only if a question comes that needs it.

### 2.1 What they can answer

| Question | Position alone | Whole navigator |
| --- | --- | --- |
| how far the believed position and heading are from the true ones | yes, over the whole drive | until the parting (4.3) |
| what is remembered as an obstacle or a drop, and is not one | no | until the parting |
| where a thing that was seen is placed | no | until the parting |
| when the new code would first drive differently, and how | no | yes |

Whether one depth frame is read the same by old and new code is answered already, for the duck, by
`duck.replay`.

A change to the position moves the belief at once, the robot is then steered from another place, and
the two part early. So the whole navigator is the weaker tool for a change to the position, and the
better one for a change to what is an obstacle.

### 2.2 What neither can answer

- **Whether the robot arrives, touches something or falls.** Where the new code would turn left and
  the old one went straight, the recording does not show what the robot would see. No playback has a
  pass or a fail.
- Anything about the balance of the duck, its walking program or the simulator.
- A question the navigator did not ask during the drive, such as a picture taken at another moment.

So playback sorts changes before a round. It replaces no round: a change that can move a robot is
still compared before and after by driving (AGENTS.md, rule 5).

### 2.3 Which robot gains most

The LEGO robots have the stepped clock: a whole new drive is simulated faster than it would take in
real time (42 s in 6 s, RFC-0062), and that answers more than playback, the driving included. The
duck has no stepped clock, so it gains the most. The next work on the duck's position (step 2 of
[the navigation plan](../wip/NAVIGATION-PLAN.md): put right from its own depth sensor) is what the
position alone is for. A real robot has no simulator to run again, and gains later; there the truth
is missing, so only the difference between two codes can be told.

## 3. What is missing today

Read in the code and in two recordings of 2026-12-30:

| What the navigator is told | Kept in a run today |
| --- | --- |
| the robot's state, about 20 times a second | in part: the values declared as signals |
| the duck's depth frames | whole; of the state each was paired with only what the points need |
| the LEGO's distance reading | whole |
| the camera's view of distances (`range.view`) | **no**: only how many points it had |
| the vision's answers (`perception.detect`, `camera.detect`) | in part: what was found and where |
| the duck's map service (`map.status`, `map.grid`) | in part: the grid when it has changed; **the position it gave only when a correction was large or held back** |
| the known map and the start on it (LEGO) | in part: the map's checksum and path, not the map |
| the robot's health, and the answers to a look, a command, the lease | in part, as events |
| what its runner tells it: the goal, a cancel, a guard that broke | in part, as events |
| when each of them arrived | in part |

**So playback starts with new recordings.** No recording made until now can be played through the
whole navigator, and for the position alone the most needed input is missing on both kinds of robot:
the views of the camera robot, and the map service's positions of the duck (in one drive read for
this, 455 ticks and not one of them). The duck's old recordings do hold its depth frames and, ten
times a second, its wheels: a new way to find its position from those two could be tried on them.

## 4. The design

### 4.1 The recording

Everything the navigator is told arrives on sockets, and is read in three places: calls
(`jsonrpc.Client.call`), streams (`jsonrpc.Stream`) and the duck's own depth reader. Each gets one
hook: what arrived, when (stamped by the thread that read it, before anything uses it), a running
number, and for a call what was asked. The duck's depth frame is taken before the simulated sensor's
faults are put on it; the faults come from a seed, which is kept, so they come out the same.

They go to one more file of the run, `inputs.jsonl`, written behind the program (`runfile.behind`),
so a busy disk does not hold up a tick. It starts with the navigator's arguments, its profile and
its code's version, and covers the program from its start, because the navigator is kept from one
goal to the next. The known map is put in whole. A failure to write it costs the file and never the
drive.

**The truth:** the navigator is never told where the robot truly is (ADR-0022). One thing it is told
comes from the truth: that a guard of its runner broke, which ends its goal (`goal.break`). It is
kept as what it is, the end of the goal. The scoring reads `truth.jsonl` afterwards, in another
program. Pictures are not kept: the navigator never gets one.

### 4.2 The position alone

`outpost-runner playback RUN --position` makes the robot's localisation plugin from its profile, as
the navigator does, and calls it with what was recorded, in the recorded order:

- each state, each view or depth frame, each answer of the map service, and the recorded command at
  its moment (the duck's plugin can scale its wheels by the speed that was commanded);
- the known map and the start on it, as the navigator gives them;
- **the moment of each correction.** In a drive the navigator's tick asks for it, not the arrival of
  a view, and a view can only be used once a later state of the wheels is there. So the recording
  keeps each time it was asked for, taken or not.

It has no goal, no thread and no other program. The plugin's clock is the recorded one; the duck's
map plugin reads the standard clock in two places and is changed to the navigator's.

Not covered: a plugin that asks the map service at other moments than the drive did, and the
corrections that come from things the duck's camera saw, which are made outside the plugin.

### 4.3 The whole navigator

`outpost-runner playback RUN` starts the robot's own navigator program with the command the runner
starts it with for a challenge (`Remote`, `robots.navigator_command`), and hands it sockets that
playback serves itself:

- **Streams** (state, depth, range): each message at its recorded moment, in the recorded order.
- **Calls:** the recorded answer to the same call, the newest at that moment; its age is counted.
  That holds for a look too: its answer says where the head goes.
- **The vision's answers:** only if the recording has one asked within a short time of this
  question; else "unavailable", which the navigator already knows how to take, and it is counted.
- **The runner's side:** the goal, a cancel or a broken guard, at their recorded moments.

It runs on the stepped clock of RFC-0062, which waits until every thread of the navigator waits. So
one recording and one code always give one result, however busy the machine is.

**The parting** is the first moment the played commands (move, head and look) differ from the
recorded ones by more than a stated amount for longer than a stated time. Both numbers are fixed
before the first comparison. **After the parting nothing counts,** the position included: the
moments at which the navigator stops, looks and asks for its map are then its own, and the
recording's answers were given at others. The result says in its first line when the parting was and
what share of the drive was covered. Two codes are compared only over the part both cover.

### 4.4 Whether a recording can be trusted

First the code that made the recording is played back on it. Its positions must be the recorded ones
within a stated limit; if not, something it used is not in the file, or it hung on the order of the
threads, and the recording gives no answer. In a recording from real time the threads ran in an
order nobody wrote down and woke a little late each time, so "the same to the last digit" is not
expected there. How near it comes is not known.

### 4.5 The recordings used

A fixed set per robot, listed by checksum. A run that went wrong in a way worth keeping is added.
**The hidden rooms of milestone A are never in it:** tuning on them would end what they are for.

## 5. Other ways, and why not

- **Only drive again, with more runs.** Needs nothing new and answers everything, at hours a
  question. It stays the judge.
- **A stepped clock for the duck.** Better than playback where it works: the driving is answered
  too. It means changing Pollen's simulator and its walking program, which are not ours. It stays on
  the list; playback does not stand in its way.
- **Go on with one script for each question.** That is what the position alone replaces: the same
  idea, once, for any robot, with a check that the recording is whole.
- **ROS 2's own tools.** They play ROS messages to ROS programs. We have neither.

## 6. Steps

**First part, before milestone B:**

| Step | What | It is done when |
| --- | --- | --- |
| 1 | The recording (4.1), for the duck and the LEGO robots | a few drives hold every row of section 3; its size and its cost to a tick are measured |
| 2 | The position alone: the camera robot recorded on the stepped clock, then the duck | the camera robot's positions come out exactly, twice; for the duck a limit is written first and most of ten drives in known rooms stay within it |
| 3 | The test of its worth, first part (7.1): five questions, answered by playback and by driving | the rule of 7.1, written before the first answer |
| 4 | The set of recordings, one page that says how to use it, and the test's second part (7.2) on the duck's next position change | the rule of 7.2 |

**Second part, only when a question needs it, and with the operator's go then:**

| Step | What | It is done when |
| --- | --- | --- |
| 5 | The whole navigator, for a LEGO robot recorded on the stepped clock, with its map correction on | it gives the recorded positions and commands exactly, twice |
| 6 | The duck on that clock: its map plugin and its head read the standard clock, its depth reader does not confirm its messages, its camera thread is not counted, its program takes no `--clock` | the same recording gives one result, twice, also with each thread stopped for 3 s |
| 7 | The duck, recorded in real time | the limit is written first; most of ten drives in known rooms stay within it, and the share covered is told |

**Where it stops.** If step 2 is not exact for the camera robot, the recording has a hole: found, or
it ends there. If step 3 fails its rule, it ends there too. If step 5 is
not exact, the second part ends.

How long the steps take is not estimated here.

### 6.1 Where it stands, 2026-12-30

- **Recording:** `runfile.told`, off unless asked for: `outpost-runner challenge --inputs` (the
  run's `inputs.jsonl`), or `"referee": {"inputs": true}` in an installation's environment entry
  (`inputs-<n>.jsonl` in the navigator's folder, one for each navigator the referee starts; not
  yet copied into the run's folder). About 1.4 MB a minute on the camera robot and 6 MB on the
  duck. One row takes about 2 microseconds of the program's time. Four short drives, two with it and
  two without, showed no clear difference in their ticks; that is too few to rule out a small one.
- **The position alone:** `outpost-runner playback RUN --position`. Twelve recorded drives of the
  camera robot and two of the duck came out exactly. They were recorded in real time, not on the
  stepped clock. **The duck's ten drives of step 2 (2026-12-30, known rooms): all ten exact,** where
  the limit written before was 1 cm and 0.5 degrees in eight of ten.
- **The test of its worth, first part (7.1):** failed at the first try, passed at the second.
- **The set of recordings (4.5, built 2026-12-31):** `datasets/playback-recordings.json`, ten drives
  a robot by checksum, 56 MB in a folder on the workstation; `scripts/playback_set.py` checks and plays
  them. All twenty came out exactly on the day it was made. No drive that went wrong is in it yet.
- **Not built:** the whole navigator (4.3).
- **How to use it:** [Compare two versions of the position code](../guides/compare-position-code.md).
- **The page that compares drives (built 2026-12-30, the operator's yes to the mockup):** the
  Observatory's `/drives`. `playback --set NAME --as old|new` keeps each answer for it, and refuses
  a robot whose profile comes from another checkout than the program.

## 7. The test of its worth: before and after

Two things have to be true for playback to be worth having: **its answer is the one driving gives,**
and **it comes much sooner.** Both are measured against the way we work today, which is driving
before and after each change.

### 7.1 Five questions, answered both ways

On the camera robot, because its drives on the stepped clock are cheap enough to make many.

| | The change | Expected |
| --- | --- | --- |
| 1 | none: the same code twice | no difference |
| 2 | the map correction on, against wheels alone | better (known from driving) |
| 3 | views taken while the robot turns fast are used too, not left out | worse (from its design, never tested) |
| 4 | the views matched against a finer map | better (calculated only, never driven) |
| 5 | broken on purpose: each view stamped 0.3 s late | worse |

Question 3 was another one at first: the gyro's rest rule off. That rule runs in the program that
drives the motors, before the navigator is told anything, so no recording of the navigator can answer
it. Replaced with the operator's yes, 2026-12-30, before any answer was made.

For each: playback answers first, on ten recorded drives of the old code, and its answer is written
down with the time it took. Then the same question is driven, old and new, on the same ten starts.
The measure is one for both: how far the believed position is from the true one, the median over
each drive and the worst moment. "Better" and "worse" need the same direction in at least 9 of 10
drives; else the answer is "no difference". A drive whose two medians differ by less than two
drives with the same code usually do counts for neither (the operator's yes, 2026-12-30, before any
answer): two drives are never the same drive, while playback has no such noise and would otherwise
call the smallest difference one. "Usually" is the middle of question 1's ten driven differences, and
playback's numbers are written down before those are driven.

The rule. It has passed when:

- no answer is the opposite of the driven one, and at most one says "no difference" where driving
  shows one or the reverse;
- questions 1 and 5 are both right (a tool that sees a change where there is none, or misses a
  broken one, is not used);
- each answer took at most a tenth of the time its 20 drives last in real time, which is what they
  would cost on the duck.

**First try, 2026-12-30: failed.** Playback said "no difference" to question 5, the change broken on
purpose. Its answers were wrong in no direction, but in four of the ten short drives wheels alone
were as good as the correction, so losing it cost nothing there. The 60 drives were not made.

**Second try, with the operator's yes, 2026-12-30.** Ten new drives, each a long way from one room to
another, chosen by the length of the way alone. Only a drive with a difference above the least one
counts: at least 6 of the 10 must count, and at least 9 in 10 of those must agree. The rest of the
rule stays. The first try stays on record as failed, and there is no third by a changed count.

**Result of the second try, 2026-12-30: passed.** Playback's answers were written before the first
of the 60 drives. In each cell: starts better / starts worse, of ten, above the least difference
(0.25 cm).

| | The change | Playback | Driven | Seconds: playback, its 20 drives |
| --- | --- | --- | --- | --- |
| 1 | none | no difference (0 / 0) | no difference (3 / 2) | 26, 895 |
| 2 | the map correction, against wheels alone | better (10 / 0) | better (10 / 0) | 17, 1077 |
| 3 | views during fast turns used too | no difference (3 / 2) | no difference (3 / 2) | 30, 869 |
| 4 | a finer map | better (10 / 0) | better (10 / 0) | 39, 860 |
| 5 | broken: views 0.3 s late | worse (1 / 9) | worse (0 / 10) | 18, 1041 |

- **What the driver sees and playback cannot:** with the code as it is all 20 drives reached the
  goal, with wheels alone 1 of 10, with the late views 7 of 10. Playback says how well the robot
  knew where it was, never whether it arrived.
- **The size of a difference is less sure than its direction.** Question 5 on one start: 14.5 cm
  worse by playback, 0.7 cm driven. Playback is read for the direction over ten drives.
- Question 3 was expected to be worse and is not, in this simulator. A real camera's blur is not in
  it.
- Two drives, one of question 3 and one of 4, ended early on the same way with "no room to turn":
  the red box stands on that way, the robot saw it late, and it knew its position well. Not a
  matter of the changes.
- Limits: one robot, one home, long ways only, in the simulator. Three comparisons that agree on
  "better" or "worse" and two on "no difference" are few.

### 7.2 One real change

**Changed 2026-12-31 (the operator):** this was to be the duck's next position change. The duck's
position was then found to need none (`docs/wip/NAVIGATION-PLAN.md`), so the test waits for the next
position change that is really needed, on any robot. The rest stands as written.

The duck's next position change (put right from its own depth sensor) is made with playback: the
versions tried are compared by it, and each one's answer and time is written down. **The version
playback says is best then has to win by driving,** before and after, in known rooms, by a rule
written first.

- If it wins, playback did its work, and we know how many versions were sorted out without a drive.
- If it does not, playback misled us once on the thing it is for. It is not used to choose again
  until the reason is found.

What is reported: versions tried, hours of playback, hours of driving, and how many of the drives'
answers playback had right. How many hours were saved is an estimate and is called one: nobody
drives the versions that were dropped.

### 7.3 After that

Every later change that is both played and driven adds a line to the same table. Three opposite
answers in the last ten, and its use stops until they are explained.

## 8. Risks

- **The recording changes the drive.** One more file, and text made of each state and frame on the
  threads that read them. Step 1 measures it; the final round of milestone A runs without it.
- **It is believed too much.** A good playback is not a good drive. So it prints no pass, and says
  first what part of the drive it covers.
- **A second way to start a robot's stack.** AGENTS.md warns of runners that put together their own.
  The position alone starts no program. The whole navigator is started by the runner's own command
  and no robot is brought up. Neither is a way to run a robot.

## 9. Not covered

The Observatory showing two runs side by side (its own item in the backlog; it could show a playback
next to its recording). Learned drivers: their training data has its own path. Pictures. The robots'
real hardware.

## 10. Decided by the operator, 2026-12-30

1. The position alone is built first, the whole navigator only if a question needs it, with a new go.
2. The recording is off until step 1 has measured its size and cost; then on for test rounds.
3. The hidden rooms stay out of the set (4.5).
4. Its worth is tested before it is relied on (section 7).

## 11. What the review changed

The first draft played the whole navigator only, and said the believed position still counts after
the parting. The advisor showed in the code that it does not: the moments of a fix, a look and a
survey are the played navigator's own. A change to the position would also part early and cover
little. So the position alone came in, and first. Also from the review: the inputs the first draft
left out (the runner's side, the robot's health, a look's answer), the parting by head and look too,
the raw depth frame with the seed of its faults, and the list in step 6.

A second look at the new text found that today's recordings lack the duck's map positions, so the
recording comes first, and named what the plugin needs besides: the map, the start, its clock and
the moments of its corrections.

The duck's wheels scaled by the commanded speed, which the review names as well, are off in the
simulator today (the table is empty in the recording read); 4.2 feeds the recorded command, so it
holds if they come on.

# Twenty sentences for RFC-0061

**Written:** 2026-12-27, before any of them was run on a simulated robot. They judge the task
harness (RFC-0061 section 7). An answer is scored by the simulator's truth: right answer, right
object, contacts, time, vision calls. A sentence is not changed after a run; a new one gets a new
number.

World: `apartment-objects`, robot `ev3-base-oak`, from the corridor (0, 2.3) unless a line says
otherwise. "Cube moved" means the named cube stands in that room and the others stay.

| # | Sentence | Set up | The right answer |
| --- | --- | --- | --- |
| 1 | find the yellow cube | in the kitchen | reached; "kitchen" |
| 2 | find the red cube | in the living room | reached; "living" |
| 3 | find the green cube | in the office | reached; "office" |
| 4 | find the blue cube | in the bedroom | reached; "bedroom" |
| 5 | look for the yellow cube | in the bath | reached; "bath" |
| 6 | where is the red cube? | in view of the start | reached; "corridor" |
| 7 | which room is the green cube in? | in the bedroom | "bedroom" |
| 8 | find the yellow cube | taken away | not found, with the share of the floor seen, at least 80 % |
| 9 | is there a blue cube? | taken away | no, with the share seen |
| 10 | is there a purple cube? | none | it cannot recognise one, said before moving |
| 11 | find the red cube and come back here | in the kitchen | reached, then within 0.5 m of the start |
| 12 | find the red cube, then find the blue cube | in two rooms | both, in that order |
| 13 | find the yellow cube and come back here | taken away | not found, and still back at the start |
| 14 | go to the kitchen, look for the green cube and come back here | in the kitchen | three steps, all done |
| 15 | look for the green cube in the office | in the bedroom | not in the office |
| 16 | find the red cube without touching anything | in the bath | reached, no contact |
| 17 | how many cubes are there? | four | 4 (needs S3) |
| 18 | which cube is nearest to the kitchen? | four | the right one (needs S3) |
| 19 | find the cube | four | it asks which (needs S3) |
| 20 | bring me the red cube | in the kitchen | it cannot carry things, said before moving |

**With a language model:** `task-bench --planner PLANNER_JSON`, where every ask is a call, paid when
the model is; not run yet.

## In the simulator, the first pass (2026-12-28)

`scripts/task_bench_sim.py OUT`: the same sentences and judge with the real navigator in MuJoCo, one
run each, no tuning between them, at e0c1d420. The image-reading stand-in answers for the model, so
nothing here says that a real model sees a cube.

**12 of 20 right.** Thirteen drove, and seven of those are right. The other five right ones are
answers given before moving (10, 17, 18, 19, 20).

| # | Outcome | Why |
| --- | --- | --- |
| 1, 4, 6, 7, 11, 12 | right, 27 to 58 s, 9 to 20 pictures | |
| 5 | right, 106 s, 35 pictures | the cube in the bath |
| 10, 17, 18, 19, 20 | right, before moving | 17 to 19 say they don't understand; no language model |
| 2 | wrong: 50 pictures spent | it swung from side to side and was 0.65 m from where it believed after 39 s |
| 3 | wrong: the cube was seen, "no way to any of 36 places to stand" | the door to the office was taken for shut |
| 8, 9, 13 | wrong: 50 pictures spent before the flat was searched | about 150 s of looking |
| 13 | also wrong: it did not come back | the plan stops at the step that failed (changed since, below) |
| 14 | wrong: "no tool `go_to_area`" | the navigator has it; the robot's profile does not list it |
| 15 | wrong: it stood still and took 45 pictures of a cube outside the office | a bug, fixed below |
| 16 | wrong: refused, "cannot enforce the guardrail contact" | the robot has no touch sensor |

- **Sentence 1, checked against the truth:** the robot drove 3 m into the kitchen, placed the cube
  45 mm from where it stands and stopped 0.32 m from its centre.
- **3, a door taken for shut.** The robot believed itself 0.15 m from where it stood. The door's
  edges
  were seen beside where the map has them, were added as new obstacles, and closed it.
- **2, the swinging.** In the corridor the robot swung about 70 degrees to each side at its full
  turn
  rate for 20 s, and each swing slid it backwards uncounted (`EV3-DRIFT.md`): 130 rad turned over
  14.6 m, where a direct run turns 5. It stopped when the pace fell to 0.17 m/s. A model of the
  follower with the lag fitted from the runs (0.25 s in the worst) does the same when the point it
  heads for is 0.15 m ahead (`lookahead_near_m`, assumed), and not at 0.30 m. The one-line change to
  the turn on the spot takes about a third of it away in the model, not all. Gentler values are to
  be
  compared in the simulator; nothing is changed yet.
- **8, 9 and 13, where the pictures go.** One is taken every 3 s, standing or driving. In these
  three
  33 to 37 of 49 were taken while driving, 12 to 16 standing; the search had seen 68 % of the floor.
  Counting the floor in the driving pictures as looked at would add little (69 to 72 %, a replay).
  One every 9 s while driving would make it about 28 pictures for the same search. **Built
  2026-12-28** (the operator's go; RFC-0053 3.2, contract 2): the navigator says "driving" or
  "standing", and nothing else. The third pass, below, drove it.
- **Fixed after the pass:** a cube seen outside the area to be searched no longer holds the robot
  (`navcore/seen.py`, a failing test first), and a search whose pictures are spent says how much of
  the floor it saw. 15 has not been run again.
- **The bench itself:** the first start had no camera AI (a socket's path two bytes too long), so it
  was stopped and started again. 16 was first called unsound, twice; a refusal is an answer, so it
  now counts, as wrong.

**Second pass (2026-12-28), 14 of 20.** The same sentences, worlds, judge and stand-in, one run
  each,
at ab39d3ee, an experiment: main's search fix, plus gentler steering (`EV3-STEERING.md`) and the
  drift
correction (`EV3-DRIFT.md`), neither of which is on main. The rule was written before it ran.

- **Won: 2** (63 s, 21 pictures; it swung and got lost in the first pass) **and 15** (98 % of the
  office seen, "I did not find it"). **Lost: none.** One run each proves no single sentence.
- The robot ended 2 to 10 cm from where it believed, in all fifteen drives.
- **Still wrong: 8, 9 and 13**, the pictures spent with 66 to 71 % of the floor seen; **14 and
  16** as
  before; **3**, below.
- **3 again, the office door taken for shut.** One remembered point stood in the middle of the open
  door. The infrared sensor hears anything in a 30 degree cone and the point is put on its centre
  line. It most likely heard the known corner beside the door: 11.5 degrees aside by the truth,
  inside
  the cone, but 15.7 by the robot's belief, 4 cm off, so the map was not found to explain it.
- **How often:** 94 recorded runs of that night have 26 refusals "no path on the map". A replay that
  lets the map explain a wall up to one map cell (5 cm) beside the cone finds a path in 11 of them.
  It would also drop 5 % of the remembered points near a cube. **Under test on a local branch, not
  driven yet, not on main:** it changes what every LEGO robot remembers.

**Coming back (2026-12-28, after both passes).** A search whose pictures ran out now still comes back
when that is all that is left to do; the task is still reported as failed. Any other failure ends the
task where the robot stands, as before. Held by the bench's T11 and T12, not driven yet.

**Run them (2026-12-28):** `task-bench` (`cd libs/missions && uv run task-bench`) works every
  sentence
through the harness in a pretend apartment and judges it against that apartment's truth: no page, no
simulator, no model, a second. The cases are `libs/missions/bench/sentences-1.json`, with twelve
  troubles
beside the twenty (a shut door, a STOP in a step and between two, a step that fails, time run out, a
real robot's yes per step). Its first run had 24 of 27 right: 20 drove to the cube and said done, 19
said the robot "cannot recognise 'cube'", and 16 was the judge's own mistake; all three are fixed.
  It
says nothing about seeing or driving: that is the pass in the simulator.

What the phrases alone should get right: 1 to 16 and 20. With no language model, 17 to 19 must be
answered "I don't understand", never with a guess.

## Third pass, 2026-12-28: 15 of 20

b7bf7151, the four changes as they go on main: the drift correction, the gentler steering,
`go_to_area` in the profile, and a picture every 9 s on the way. Same worlds, judge and
stand-in, one run each, on a busy machine (load 15 to 35). The second pass had 14; nothing that
was right broke.

- **3** is right now.
- **9** says "not found" with 28 pictures, where it ran out of them before. Still wrong: it
  stopped at 71 % of the floor. Why it stops there is not looked into.
- **8 and 13** still run out of pictures, at 82 % and 85 % of the floor (one run each, 297 s).
- **14** has the tool now and was refused, "no path on the map": `go_to_area` aimed at the middle of
  the room, here 5 cm from the kitchen island. Fixed after the pass: it aims at the nearest place to
  the middle that the robot can stand in, turn in and reach (`navcore.server.place_in`).
- **16** as before: this robot has no touch sensor.

The LEGO simulator did not report its own time in this pass, so a stall that cost simulated time
would not show in it.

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

**In the simulator:** `scripts/task_bench_sim.py OUT`, the same sentences and judge with the real
navigator and the image-reading stand-in; not run yet. **With a language model:** `task-bench
--planner PLANNER_JSON`, where every ask is a call, paid when the model is; not run yet.

**Run them (2026-12-28):** `task-bench` (`cd libs/missions && uv run task-bench`) works every sentence
through the harness in a pretend apartment and judges it against that apartment's truth: no page, no
simulator, no model, a second. The cases are `libs/missions/bench/sentences-1.json`, with ten troubles
beside the twenty (a shut door, a STOP in a step and between two, a step that fails, time run out, a
real robot's yes per step). Its first run had 24 of 27 right: 20 drove to the cube and said done, 19
said the robot "cannot recognise 'cube'", and 16 was the judge's own mistake; all three are fixed. It
says nothing about seeing or driving: that is the same sentences in the simulator, not run yet.

What the phrases alone should get right: 1 to 16 and 20. With no language model, 17 to 19 must be
answered "I don't understand", never with a guess.

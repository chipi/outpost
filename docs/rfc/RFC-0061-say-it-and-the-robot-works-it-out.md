# RFC-0061: Say it, and the robot works it out: a small agent harness over the robot's own tools

**Status:** Proposed, 2026-12-27. S1 to S4 are built (section 9), S3 tried with no real model yet
and S4 only against a fake robot.
**From:** the operator, 2026-12-27: "you put a yellow cube in some room and we use the navigator
and AI vision to find it"; "some sort of parser for the goal, then map to the tools we have, like a
mini agentic harness"; "think big from the start"; "make a plan, plan execution, and update as we
go, the same as when you give a goal to a coding harness"; "something we could run from the CLI".
**Builds on:** [RFC-0030](RFC-0030-missions.md) (auto mode: plan, review, one step at a time,
replan; accepted, not built), [RFC-0041](RFC-0041-language-models-in-the-lab.md) role 6,
[RFC-0058](RFC-0058-go-to-object-by-perception.md) (built),
[ADR-0026](../adr/ADR-0026-goals-are-the-unit-of-operation.md) (a model never moves the robot).
**Would settle:** RFC-0058 D2 (ii), the search beyond the first look.

## 1. The idea

It works like a coding agent. The operator writes one sentence. A model writes a short **plan**, a
list of steps, and works through it. Every step uses a **tool**: something the robot can already do,
with checked inputs and a plain result. After each result the model updates the plan (ticks a step
off, adds one, drops one, says why) and does the next, until the task is done, is shown to be
impossible, or the budget ends.

> **"Find the yellow cube."**
>
> 1. `find(yellow cube)`: looked round the corridor, not there; 18 % of the floor seen
> 2. `find` goes on: the kitchen, not there; the living room, seen from the door
> 3. `go_to(yellow cube)`: standing 0.4 m in front of it
> 4. `report`: "The yellow cube is in the living room, by the table. I am in front of it."

The same harness, with no new code per task, is meant to take:

- "Which room is the red cube in?" (a question: the answer is words, the robot need not go to it)
- "Go to the kitchen, look for the green cube, and come back here."
- "How many cubes are there?" (it must know when it has seen enough of the floor to say)
- "Is there a purple cube?" (the honest answer is no, with how much of the floor it saw)

## 2. Three layers, and what each may do

| Layer | Does | Speed | May not |
| --- | --- | --- | --- |
| **The planner** (a model; rules when there is none) | reads the sentence and the results, names the next tool | seconds, only between steps | move the robot, set a speed, loosen a guardrail, extend its budget |
| **The harness** (Mission Control) | checks each tool call, holds the budget and the STOP latch, runs one goal, writes the record | at step boundaries | invent a step |
| **The tools** (the navigator, AI vision) | drive, look, search, stop for obstacles | ten times a second | ask the planner anything while moving |

This keeps ADR-0026 as it is. A slow or wrong model costs time, never a collision: the robot stands
still between steps, and each step is an ordinary goal with the ordinary guardrails.

## 3. The tools

| Tool | Inputs | Gives back | Today |
| --- | --- | --- | --- |
| `go_to_area` | area | reached, or why not | built |
| `go_to` | an object already found, or a point | reached, distance | built |
| `look` | none | what is seen from here, and how much floor that covers | the look round is built inside `go_to_object`; not a tool of its own |
| `find` | what; optional area | where it is and which room; or not found, with the share of the floor seen | built (section 4; one area, not an order of them) |
| `inventory` | areas | objects and their rooms | built for the duck; not by AI vision |
| `explore` | area or site | a map | built, for a robot with a live map |
| `ask` | one question | the operator's answer | built with S3 |
| `report` | the answer, in words | ends the task | built |

The list the planner is given is made from the robot's own profile and capabilities, so a robot
without a camera is never offered `find`. An unknown tool or field is refused, and the refusal is
given back as that step's result: the model can correct itself, inside the budget.

A tool's result is facts with their source ("AI vision, 3 answers"; "not seen: 22 % of the floor"),
never the simulator's truth. The truth scores a task afterwards (ADR-0022).

## 4. `find`: the search is ours, not the model's

Choosing where to stand is geometry, and geometry is cheaper and safer in code:

1. Look round from where the robot stands (built).
2. On the known wall map, mark the floor that has been in the camera's view, near enough to place
   an object.
3. Choose the next place to stand: reachable, with room to turn, showing the most unseen floor for
   the distance driven. Go there. Face only the directions that show unseen floor.
4. Stop when the object is confirmed, when nothing worth seeing is left, or when the budget ends.

The planner adds what geometry can't know: which rooms to try first ("a kettle is likely in the
kitchen"). It gives an order of areas; the search does the rest.

A first calculation on the apartment's map (2026-12-27, no robot, a rough greedy choice): with
objects placed out to 3 m, 8 places to stand show 96 % of the floor that can be seen, after about
40 m of driving from the corridor. That is the worst case, an object that isn't there; half the
floor is seen after two stops. With a picture every 3 s while driving, a full search would pass the
50-call cap, so either pictures wait for the stops or the cap changes (Q3).

`not_found` always says how much of the reachable floor was seen. "I saw 96 % and it is not there"
and "I saw 40 % and ran out of time" are different answers.

## 5. One round of the harness

1. The planner gets: the sentence, the tools, the rooms, the plan as it stands, the results so far,
   what is left of the budget. It answers with one JSON object: `{plan, next: {tool, inputs}, why}`,
   where `plan` is the whole list, each step `done`, `now`, `next`, `dropped` or `failed`. (The
   proxy refuses the `tools` field of the API today, so the call is plain JSON checked here; no
   change to the proxy.)
2. The harness checks it: the tool's schema, the guardrails, the budget, and that no finished step
   was rewritten. What happened is the harness's to say, never the planner's.
3. It runs as a goal, with `why` on the run, so the Observatory shows the reason for each step.
4. The result goes back. Repeat.

RFC-0030's rules apply unchanged: the plan is shown before anything moves, a STOP latches the whole
task, nothing resumes by itself, and running with no confirmation per step is refused in code
unless the robot is simulated. For a sentence whose first step is all that can be known, the plan
shown is that step and what comes after it in words.

**With no model** the phrase matcher stays first (RFC-0030). It learns "find ...", "look for ..."
and "where is ...", so the yellow cube works with no language model at all.

**Budgets**, all shown while it runs: steps, minutes, vision calls, language-model cost. The
present cap is 50 vision calls a goal. A search of the apartment may need more; section 8 asks.

Every version of the plan is kept with its reason, so a task can be read back later step by step.

## 6. Two ways in, one harness

The harness is Mission Control's, behind its API: start a task, follow it, answer a question, stop
it. The command line and the page are two views of it, and an agent can use the same calls. None of
them holds any planning of its own.

**The command line comes first**, because it needs no page work. (The name is a suggestion.)

```text
$ outpost-do "find the yellow cube"
Understood: find the yellow cube, anywhere in the apartment. Robot: ev3-base-oak (simulated).

  [x] look round from here          not here; 18 % of the floor seen
  [x] search the kitchen            not there; 41 % seen
  [>] search the living room        driving to the doorway
  [ ] go to it and say where it is

  4 min left, 23 vision calls used                         Ctrl-C stops the robot
```

It ends with the answer and an exit code: 0 done, 1 not found or impossible, 2 stopped, 3 failed.
Ctrl-C sends STOP and waits for its confirmation; it doesn't only close the program.

**The page** has one box: "What should the robot do?". Under it, in this order:

- **How it understood you**, in one line, before anything moves, with Start.
- **The steps as they happen:** done, now, next; each with its reason and what it found.
- **The map**, filling in as floor is seen; the found object appears on it with its picture.
- **The answer**, in words, with the picture that proves it.

The present form stays, folded, for a goal by hand. A mockup comes before any page code.

## 7. How we know it works

Built (2026-12-28): `task-bench`, the sentences through the harness in a pretend apartment, judged
against its truth, for the phrases and for any planner that follows. The page (S4) comes after it.

Twenty sentences with their right answers, in [TASK-SENTENCES](../wip/TASK-SENTENCES.md), written
before any of them was run on a simulated robot: finds in each
room, an object that isn't there, a question, a two-part task, one impossible, one unclear (it must
ask). Cubes are moved between runs. Scored by the simulator's truth: right answer, right object,
time, calls, contacts. Free stand-ins first; the paid models on a part of it, with the operator's go.

## 8. Decisions for the operator

| | Question | Recommendation |
| --- | --- | --- |
| Q1 | A task in the simulator runs to its end after one Start, or asks at each step? | **Decided, 2026-12-27:** one Start, in the simulator only; a real robot asks at each step (RFC-0030's rule) |
| Q2 | Which model plans? | The language model already behind the proxy's `goals` alias; any other is a setting |
| Q3 | Vision calls allowed for one search | Decide from the free runs' count; no change before that |
| Q4 | Objects beyond the four cubes | After S3: any words the vision model knows, with sizes unknown and said so |

## 9. Steps: each ends in something to try

| Step | What | Try it |
| --- | --- | --- |
| S1 | `find` across rooms, free runs with the cube moved from room to room | a cube in a room the robot can't see into: found, or an honest "not there" |
| S2 | The harness: tools, the plan, budget, STOP latch, the record; the phrase matcher as planner; the command line | `outpost-do "find the yellow cube"` |
| S3 | The language model as planner, updating the plan; the twenty sentences | `outpost-do "which room is the red cube in?"` |
| S4 | The page: the box, the living plan, the map filling in (mockup first) | type it in Mission Control |
| S5 | Any object, by its words | "find my shoe" |
| S6 | A real robot, confirming each step | the operator's, in the room |

**S1, built 2026-12-27.** `find` goes from room to room (`navcore.viewpoints`, `navcore.seen`).
Eight searches in the apartment with a free stand-in for the vision model: 6 of 8 cubes reached,
with 19 to 46 of the 50 calls. The two misses: a timer stopped a legitimate detour, and position
drift put sensor echoes in a doorway. No search has run with the paid model.

**S2, built 2026-12-27.** The plan and its rules (`missions.tasks`), the runner and API in Mission
Control, and `outpost-do`. Tested on the fake robot only; a run in the simulator is next. Not in it:
`look` and `ask` as tools, a language-model planner, a budget of vision calls per task.

**S3, built 2026-12-28, tried only with models written in the tests.** The phrases still go first;
a sentence they do not understand goes to the language model of `planner.json` (off without one),
one step at a time (`missions.thinker`). It is asked between steps with no lock held, so a STOP
never waits for it and what it says after a STOP is not used. What it may not do is refused in
code: a tool, room or object the robot does not have, more than 3 refusals in a row, 3 questions or
20 thoughts. A report that claims an object, a room or a share of the floor that no step found, or
"done" when no step was, is replaced by what the steps found; other wrong words (a count, a
comparison) are not caught here, only by the bench. Open: the twenty sentences with a real model
(`task-bench --planner`, paid).

**S4, built 2026-12-28, checked in a browser against a fake robot only.** The box stands over the
map; the sentence is read back while it is typed; the Goal panel has the plan, a question of the
planner's, the ticks and the answer. The navigator reports the floor each answered picture covered
and the objects it confirmed (contract 1.14), and the map paints them. Not in it: the picture the
object was found in, which the mockup showed: no route serves it yet.

**S5, built 2026-12-30 and switched off on every registered robot.** "Find the red
ball" is a search for `red_ball`: the goal's `kind` (or `kinds`) carries the words. A word the
profile lists is that kind, with its size and its colour check. Any other is asked of the vision
model beside the listed kinds, for that goal only, and is placed by the depth camera or not at all,
with the profile's assumed `unlisted` size. A robot is offered it when its perception recogniser says
`any_name: true`; none does. Two things come first: the route must keep clear of what the depth
camera measures (today it does not use what a remote model saw), and then a comparison in the
simulator. First driven on 2026-12-30, on a copy of a profile with `any_name` on: 2 of 5 things found
in one home (RFC-0058 section 4).

## 10. Not covered

Speech, several robots on one task, picking things up, objects that move during a search, a floor
with no known map (S1 needs the wall map), and memory between tasks. The cost of a planner call and
of a full search is not measured.

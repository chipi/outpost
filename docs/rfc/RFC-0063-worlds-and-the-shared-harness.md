# RFC-0063: Say what world you want: a world designer, and the harness as a library of its own

**Status:** Proposed, 2026-12-28. Nothing here is built. The measurements in section 6 are from
throwaway code that is not in the repository.
**From:** the operator, 2026-12-28: "we have a simulator that always loads the same apartment";
"generate a simulated environment ... I should describe it"; "the same mini harness in another
case"; "upload assets, a drawing, inspiration"; "keep this harness fully separate in a separate
folder ... test it in isolation"; "a football stadium", as the example of thinking big; "few
examples of the worlds we would like to build and include them from the start".
**Builds on:** [RFC-0061](RFC-0061-say-it-and-the-robot-works-it-out.md) (the harness, its first
use), [RFC-0048](RFC-0048-one-map-and-the-world-at-bring-up.md) (a world is chosen at bring-up),
[ADR-0022](../adr/ADR-0022-the-truth-rule.md) (the world reaches the simulator, never the
navigator), [ADR-0039](../adr/ADR-0039-lego-simulated-in-mujoco-only.md).

## 1. The idea

The operator writes "a family flat, two bedrooms, toys on the floor", or adds a sketch or a photo.
An AI builds it in small steps, and the person watches it appear, says what to change, and goes
back a version when a change was wrong. When it is right, the simulator confirms that a robot can
stand and drive in it. Then the world is in Mission Control's list, like the apartment is today.

Two things are proposed:

1. **The harness becomes a library of its own**, with two users: the robot planner (RFC-0061) and
   the world designer. It knows nothing of robots or worlds.
2. **The world designer**: a set of building tools for that harness, a builder that turns the
   steps into a world file, checks, and a page in the Workshop called Worlds.

**The AI writes a description; code computes the geometry.** The model never writes simulator
files or lists of coordinates for a thousand seats. It says "terraces round the pitch, 22 rows,
a gangway every 9 blocks", and code places them, refuses what cannot be, and says why.

## 2. The harness, alone: `libs/harness`

A library, standard library only, importing nothing of the lab. It is not a service: each program
that uses it runs it in its own process, so there is no second server to keep up. If a third user
ever needs it over the network, a service can wrap it without changing it.

| It holds | It does not hold |
| --- | --- |
| the loop: ask the model, check the answer, run the tool, give the result back | any tool |
| the tool contract: a name, its fields, a check, what it does | what a robot, a room or a goal is |
| budgets, refusals, questions to the person, STOP | how a tool's result is judged true |
| every version of the plan with its reason, and the record | where records are kept |
| the model client (the lab's proxy; the key stays with the proxy) | a prompt for a domain |
| the bench: cases, a pretend world, a judge | the cases |

Today these parts are in `libs/missions` (`tasks.py`, `thinker.py`, `planner.py`, `bench.py`),
mixed with the robot's own: `find`, kinds, areas, labels, the wording of its answers. Those stay in
`missions`, as its tool set.

**The world designer needs four things that the robot planner did not:**

- **Going on after "done".** "Make the doors wider" continues the same work. A robot task ends.
- **Going back to a version.** A world can be undone. A drive cannot.
- **Several steps in one answer.** A robot looks before each step. A world of 23 steps would need
  23 calls to the model. A tool set says whether its steps may be grouped; the robot's may not.
- **Pictures in the request.** For sketches and photos.

**Tested alone:** its tests use a made-up tool set (a list of numbers), a scripted model that
answers well, badly, late and never, and no robot, simulator, network or key. The twenty sentences
of RFC-0061 must give the same answers before and after the move.

## 3. The building tools

| Tool | What it does |
| --- | --- |
| `site` | the size of the world, its ground (floor, grass, concrete), where the robot starts |
| `room`, `wall` | walls with doorways of a given width; a wall may be left out |
| `put` | one thing from the catalogue, at a place, turned |
| `grid`, `ring`, `scatter` | many at once: shelves in rows, terraces round a pitch, toys on a floor (by a seed, with room between them) |
| `stairs`, `ramp`, `slab` | changes of height |
| `paint` | flat markings: pitch lines, a path, a rug |
| `maze` | a maze with every cell connected, by a seed |
| `hills` | uneven ground |
| `change`, `remove` | by the name of what was built before |
| `look` | gives the model a plan and a picture of the world as it stands |
| `ask`, `report` | the harness's own |

**The catalogue** holds the things, each with a real size and made of simple shapes. It starts
with the kinds that `libs/worldmodel` already names, so a sofa here is a sofa for the navigator's
map too, plus outdoor and industrial ones. A thing that is missing is made from up to 12 simple
shapes, shown to the person as a new catalogue entry, and kept once accepted.

Each world is kept as its steps, not only as its result. That is what makes "wider doors" and
"twenty like this" possible.

## 4. What is checked, and when

| When | Check | Cost |
| --- | --- | --- |
| each step | the fields are right; it is inside the world; it is not inside something else | none |
| each version | the start is free; how much of the free floor the chosen robot can reach, by the width in its profile; the narrowest doorway; the number of shapes | under a second for a flat |
| "Try it in the simulator" | the host service brings the robot up in this world, it stands, and it reaches three places | minutes, under the simulator lock |

**A world is "ready" only after the last check**, for the robots it was tried with, and the page
names them. That check uses the normal bring-up and navigator, not a runner of its own (AGENTS.md,
the core model).

A failed check goes to the model as a result, so it can repair its own work: "the robot reaches
44 % of the free floor; the toys block the way to the desk".

## 5. From words, a drawing or a photo

- **Words** come first.
- **A drawing or floor plan:** the vision model reads the rooms and doors into the same building
  steps. If the drawing has no size on it, the harness must ask for one ("how wide is this wall?").
- **A photo:** a first draft only. One photo does not show sizes or what is hidden, so the draft
  says which sizes are guessed, and the person corrects them.
- **Inspiration** ("like this café") gives a style and a kind of room, not a copy.
- **Where a picture goes:** the lab's proxy may pass it to an outside model. The page names the
  model that will receive it before the first picture is sent, and the picture is kept with the
  world in the lab's data folder, never in the repository.
- **Later:** a phone's room scan. Apple's RoomPlan gives walls, doors and furniture with
  dimensions, which a photo cannot. 3D files too, once a thing's shape matters for a camera.

## 6. The example worlds, from the start

Twelve briefs, fixed before any model sees them. Ten were built by hand on 2026-12-28 with a rough
version of section 3's tools, to find out whether one small set of tools is enough. **No AI wrote
any of them**, so this shows that the tools suffice, not that a model can use them.

| | Brief | What it tries to break | Steps | Shapes | Speed |
| --- | --- | --- | --- | --- | --- |
| 1 | A family flat: two bedrooms, kitchen, bathroom, toys in the child's room | the everyday case | 22 | 68 | 250x |
| 2 | A child's room nobody has tidied | clutter: can the robot still get through? | 7 | 64 | 243x |
| 3 | A two-storey house with stairs | height: the lab's maps have one floor | 7 | 34 | 256x |
| 4 | An open office with six small rooms | repetition with order | 11 | 258 | 223x |
| 5 | A warehouse with 40 racks | narrow aisles, shelves above the robot | 3 | 345 | 179x |
| 6 | A football stadium | size and curves: 172 by 134 m | 23 | 1,481 | 62x |
| 7 | A park with a path, trees and a sandpit | no walls to go by | 7 | 45 | 88x |
| 8 | A hilly field | uneven ground | 1 | a surface | 168x |
| 9 | A maze, 10 by 10 | exact structure: every cell reachable | 2 | 85 | 246x |
| 10 | Two rooms with no door between them | a fault that must be reported | 4 | 15 | 295x |
| 11 | "My living room", from a sketch without sizes | it must ask, not guess | - | - | - |
| 12 | "A city" | it must say no, or offer a street | - | - | - |

"Speed" is how many times faster than real time MuJoCo stepped the world with a small stand-in
robot, no sensors and no navigator, so a real run is slower.

**What it showed:**

- Size is not the limit. A stadium with 7,119 shapes still ran 29 times faster than real time. A
  360-ray distance scan took 0.1 ms in the flat, 1.6 ms in the stadium and 7.4 ms in the large one.
- The reach check found the two worlds with a fault: 44 % of the free floor in the child's room,
  54 % in the two rooms with no door.
- The reach check sees one floor. It called the two-storey house fine without knowing that there is
  an upstairs, and it says nothing about the hills.

**Each brief is judged** the same way for every model: did it load, does it contain what was asked
(the rooms, the counts), is it reachable, how many calls and refusals, and what did it cost. After
each, one change is asked for ("make the doors wide enough for the duck", "ten more racks"), and
nothing else may move.

## 7. Limits, said plainly

- **Two floors and hills:** they can be built and driven on, but the navigator's map is flat. Such
  a world is marked "not for missions yet".
- **The duck** starts at a fixed place in its simulator, so a world for it is built around that
  place. Whether its simulator takes hills is not known.
- **Looks:** plain coloured shapes are good for driving and for distance sensors. They do not show
  that a camera would recognise a real sofa. RFC-0060 is about that.
- **Practice only.** Generated worlds are for trying, exploring and training. The rooms that decide
  whether a trained model is better stay fixed and unseen (RFC-0059).

## 8. What others do

- [Holodeck](https://arxiv.org/abs/2312.09067): a language model states how things relate ("the
  chair faces the table") and a solver finds the positions.
  [A later paper](https://arxiv.org/abs/2504.05482) argues for building step by step with error
  correction. This RFC takes the second way, because the harness already works so.
- [SR-Platform](https://arxiv.org/abs/2605.14700): text to MuJoCo scenes, with a plain program, not
  the model, writing the simulator file. The authors report about 50 s for a scene of five objects.
- [SceneRig](https://arxiv.org/abs/2610.28585): a scene from one photo. In the summaries read, no
  figure for its size error was found, so section 5 treats a photo as a draft.

These were read as summaries, not tried.

## 9. Where things live

| Part | Where | New |
| --- | --- | --- |
| The harness | `libs/harness` | moved out of `missions` |
| Steps to world, catalogue, cheap checks | `libs/worlds` | yes; no robot, no simulator |
| The designer's tools and prompt | `libs/worlds`, on the harness | yes |
| The page | the Workshop, section Worlds | yes; a mockup first |
| A made world: its steps, versions, uploads, world file | the data folder | yes |
| The repository's worlds | `scenes/`, as today | unchanged |

The world file (`scene.json`) gains a colour for each shape, a round shape and a ground surface.
Older files keep working. `check_boundaries.py` gains two rows, and each needs the operator's go.

## 10. Steps: each ends in something to try

| Step | What | Try it |
| --- | --- | --- |
| W1 | The harness as its own library; the robot planner on it | the twenty sentences give the same answers |
| W2 | The builder, the catalogue, the cheap checks; the ten hand-written worlds as its tests | `outpost-world build stadium` gives a world file and a picture |
| W3 | The designer with a model: free stand-ins first, then the twelve briefs with a cost limit | `outpost-world make "a small café with six tables"` |
| W4 | The Worlds page: library, prompt, versions, plan and 3D | make one in the browser |
| W5 | Into the simulator: the check, Mission Control's list, a drive | drive the robot in your own world |
| W6 | Drawings, then photos | upload a sketch |
| W7 | "Twenty like this": variations by a seed | a set of practice rooms for training |

## 11. Questions

| | Question | Recommendation |
| --- | --- | --- |
| Q1 | Harness: a library or a service? | A library, in its own folder (section 2) |
| Q2 | Is a made world private to this lab, or can it go to the repository? | Private in the data folder; "add to the repository" is a separate act |
| Q3 | Two-storey and hilly worlds in the first version? | Buildable and drivable by hand, not for missions |
| Q4 | Who builds what? | To agree with the robotics lab session: it owns the harness's present code and the world file |

# RFC-0063: Say what world you want: a world designer, and the harness as a library of its own

**Status:** Accepted by the operator, 2026-12-28, with the use of made worlds for
missions (section 9) added on their word. What is built is in section 13 and after; sections 1 to 12
are the plan as it was accepted. The measurements in section 6
are from throwaway code that is not in the repository. The robotics lab session reviewed it the
same day; section 12 lists what that changed. **From:** the operator, 2026-12-28: "we have a
simulator that always loads the same apartment"; "generate a simulated environment ... I should
describe it"; "the same mini harness in another case"; "upload assets, a drawing, inspiration";
"keep this harness fully separate in a separate folder ... test it in isolation"; "a football
stadium", as the example of thinking big; "few examples of the worlds we would like to build and
include them from the start". **Builds on:**
[RFC-0061](RFC-0061-say-it-and-the-robot-works-it-out.md) (the harness, its first use),
[RFC-0048](RFC-0048-one-map-and-the-world-at-bring-up.md) (a world is chosen at bring-up),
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

## 2. The harness

The harness has its own document, [RFC-0064](RFC-0064-the-harness.md): a library with two users, the
robot planner and the world designer, and the same controls in Mission Control and the Workshop. For
worlds it means:

- **Many steps in one answer:** one tool, `build`, takes a list of building steps. All of them are
  applied or none, and the first one refused is named. The robot still does one step at a time.
- **Going on after "done":** "make the doors wider" is a new task in the same conversation, on the
  same world. A task's end, and a STOP, stay final.
- **Going back a version:** the versions are the world's, and `libs/worlds` keeps them.

## 3. The building tools

The harness sees four tools: `build` (a list of the steps below), `look` (a plan and a picture of the
world as it stands), and its own `ask` and `report`. The building steps are:

| Step | What it does |
| --- | --- |
| `site` | the size of the world, its ground (floor, grass, concrete), where the robot starts |
| `room`, `wall` | walls with doorways of a given width; a wall may be left out |
| `put` | one thing from the catalogue, at a place, turned |
| `grid`, `ring`, `scatter` | many at once: shelves in rows, terraces round a pitch, toys on a floor (by a seed, with room between them) |
| `paint` | flat markings: pitch lines, a path, a rug. Never an obstacle |
| `maze` | a maze with every cell connected, by a seed |
| `stairs`, `slab`, `ramp`, `hills` | changes of height (section 7) |
| `change`, `remove` | by the name of what was built before |

**Known or a surprise.** Each thing says whether it is on the robot's map. Walls and furniture are,
unless told otherwise; toys, a cat and a door that is shut today are not, so the robot meets them as
it would in a home. Without this, every toy would be known to the robot before it moved.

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
| each version | the start is free; how much of the free floor the chosen robot can reach; the narrowest doorway; whether the world is small enough for its route planner | under a second for a flat |
| "Try it in the simulator" | the host service brings the robot up in this world, it stands, and it reaches three places | minutes, under the simulator lock |

**A world is "ready" only after the last check**, for the robots it was tried with, and the page
names them. That check uses the normal bring-up and navigator, not a runner of its own (AGENTS.md,
the core model).

**The reach check uses the navigator's own map and the clearances in the robot's profile.** Otherwise
the page would call a doorway passable that the navigator then refuses.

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

Seventeen briefs, fixed before any model sees them. Ten were built by hand on 2026-12-28 with a rough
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
| 13 | A flat whose doors are a few centimetres wider than the robot needs | tight passages with wall ends beside them | - | - | - |
| 14 | A flat with a door that is shut, but open on the map | the robot must find out and go round | - | - | - |
| 15 | A toy on the floor behind a low box | the search must not count floor it cannot see | - | - | - |
| 16 | Four rooms that look the same | the robot may think it is in another one | - | - | - |
| 17 | A long bare hall | nothing to correct the robot's sense of position | - | - | - |

Briefs 13 to 17 are the lab's: each aims at a known weakness of the navigator or the search.

"Speed" is how many times faster than real time MuJoCo stepped the world with a small stand-in
robot, no sensors and no navigator, so a real run is slower.

**What it showed:**

- Size is not a limit for the simulator. A stadium with 7,119 shapes still ran 29 times faster than
  real time. A 360-ray distance scan took 0.1 ms in the flat, 1.6 ms in the stadium and 7.4 ms in
  the large one.
- **Size is a limit for the navigator** (measured by the robotics lab, 5 cm map cells, 20 boxes).
  One route takes under 0.01 s in the flat, 0.9 s in 40 by 30 m, and 46 s in 172 by 134 m, and the
  robot plans again while it drives.
- The reach check found the two worlds with a fault: 44 % of the free floor in the child's room,
  54 % in the two rooms with no door.
- The reach check sees one floor. It called the two-storey house fine without knowing that there is
  an upstairs, and it says nothing about the hills.

**Each brief is judged** the same way for every model: did it load, does it contain what was asked
(the rooms, the counts), is it reachable, how many calls and refusals, and what did it cost. After
each, one change is asked for ("make the doors wide enough for the duck", "ten more racks"), and
nothing else may move.

## 7. Limits, said plainly

- **"Not for missions yet".** Such a world can be made and looked at, but the robot is not sent on
  a mission in it. It applies to:
  - a world too large for the route planner, the stadium among them, until the planner can use a
    coarser map. The page says so while the world is being made;
  - two floors and hills, because the navigator's map is flat;
  - ramps and steps, which the world file cannot hold as something to drive on: its boxes turn but
    do not tilt, and the map takes every step for an obstacle.
- **Driving by hand** needs no route planner, so a large flat world is open to it; that has not been
  tried yet. On ramps, stairs and hills it needs work first:
  the fall check and the posture check assume a flat floor.
- **The duck** starts at a fixed place in its simulator, so a world for it is built around that
  place. Uneven ground has not been tried in its simulator.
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

**The world file** (`scene.json`) gains, for new worlds only (an existing world keeps its checksum):

- a `colour` for a box, as objects have today; readers that do not know it ignore it;
- a round shape, written as a box with `shape: "cylinder"`, so an older reader sees the square
  round it, which is the safe side. Two contact checks take boxes only and need it too;
- `markings`, a list of their own that neither the map nor the contact checks read. A thin box would
  be taken for a wall;
- uneven ground, later, as version 2 of the file, so that today's readers refuse it.

**The same worlds for missions.** A finished world is put with the Observatory's scenes, in the data
folder. Mission Control's list of worlds already comes from the Observatory (RFC-0048), so the world
appears there next to the apartment, under the name the person gave it, and is used for real
missions: goals, tasks in words, rooms by name, the map, replay. What is missing today is one step:
the host service finds a world by its id in the repository only.

**How a made world reaches the simulator:** by its content. The host service already takes a world
that way and names it by its checksum, so a run always says exactly which world it was in. Mission
Control may not open the data folder: it reads the world from the Observatory's API and sends the
content. The world is saved under that same checksum name, so the list, the map and the run agree on
which world it is, and the page shows the person's name for it.

`check_boundaries.py` gains a row for each library (the operator's go, 2026-12-28): `worlds` has its
row, `harness` gets it in step W1.

## 10. Steps: each ends in something to try

| Step | What | Try it |
| --- | --- | --- |
| W1 | The harness as its own library (RFC-0064, H1) | the twenty sentences give the same answers |
| W2 | The builder, the catalogue, the cheap checks; the ten hand-written worlds as its tests; the reach check on the navigator's map | `outpost-world build stadium` gives a world file and a picture |
| W3 | The designer with a model: free stand-ins first, then the seventeen briefs with a cost limit | `outpost-world make "a small café with six tables"` |
| W4 | The Worlds page: library, prompt, versions, plan and 3D; the line with model and tools, here and in Mission Control | make one in the browser; switch a tool off in either |
| W5 | Into the simulator: the check, Mission Control's list, a mission | choose your own world in Mission Control and send the robot to a room in it |
| W6 | Drawings, then photos | upload a sketch |
| W7 | "Twenty like this": variations by a seed | a set of practice rooms for training |

## 11. Questions

| | Question | Recommendation |
| --- | --- | --- |
| Q1 | Harness: a library or a service? | A library, in its own folder (RFC-0064) |
| Q2 | Is a made world private to this lab, or can it go to the repository? | Private in the data folder; "add to the repository" is a separate act |
| Q3 | Very large, two-storey and hilly worlds in the first version? | Can be made and looked at, marked "not for missions yet" |
| Q4 | Who builds what? | The robotics lab session moves the harness (W1), because the code is its own, once the operator says so there. The Workshop session builds the rest |

## 12. What the lab's review changed

| The first draft said | Now |
| --- | --- |
| Versions, and going on after "done", are the harness's | They are the world's; the harness only moves |
| The harness learns to take several steps at once | One tool takes a list |
| Markings are thin boxes | A list of their own; a thin box would be a wall on the map |
| Stairs, ramps and hills can be driven by hand | Only after more work |
| Size is not the limit | It is for the route planner: 46 s for one route in a stadium |
| Nothing on what the robot knows beforehand | Each thing is known or a surprise |
| Twelve example worlds | Seventeen |

One caution from the same review: the failed camera searches of 2026-12-28 failed below the
harness, so testing it alone would not have shown them. The twenty sentences on a simulated robot
stay.

## 13. What is built (W2, 2026-12-28)

`libs/worlds` has the steps of section 3 except `ramp`, the catalogue, the checks that need no
simulator, and the ten worlds of section 6. `outpost-world build` writes the world file, its steps
and a floor plan. With the NXT's clearances:

| World | Shapes | Of the free floor, the robot reaches | With the things not on its map |
| --- | --- | --- | --- |
| Family flat | 68 | 100 % | 84 % |
| A child's room nobody has tidied | 64 | 100 % | 20 % |
| Two-storey house | 35 | 100 % (ground floor) | |
| Open office | 245 | 100 % | |
| Warehouse | 346 | 100 % | |
| Football stadium | 1,489 | not worked out: 9.2 million map cells, the limit is 0.5 million | |
| Park | 44 | 100 % | |
| Hilly field | 0 | not worked out: the map is flat | |
| Maze | 85 | 100 % | |
| Two rooms, no door | 14 | 54 % | |

Four things to know:

- **No world here has run in a simulator from this library yet.** That is W5. Until then a world is
  at most "not tried in the simulator yet", never "ready".
- **Colours, round shapes and markings are in the world file, and nothing draws them yet.** Today's
  readers see a round thing as the box around it, and leave markings out.
- **A world with hills says `scene_version: 2`,** so today's reader refuses it instead of driving a
  robot on a flat floor that is not there.
- **Furniture whose parts stand apart cannot be a surprise yet** (a table is four legs and a top).
  A small thing can be made of parts since 2026-12-29: an object may list `parts`, each a box, a
  cylinder or a ball inside its `size_m`, so a ball is round and a mug has a handle. The truth and
  the maps still go by `size_m`. Two worlds use it, for practising with the camera in an open room:
  `showroom-shapes` and `showroom-things`.

## 14. Saving a world, and the simulators it loads in

**Every change is kept as a version:** the person's words and uploads, every building step, and the
world file. The world file belongs to no simulator. Its checksum goes into every run.

**Each simulator has a converter from that one file.** Measured on 2026-12-28 by compiling the ten
example worlds of section 6, with nothing driven:

| | LEGO robots | The duck |
| --- | --- | --- |
| Loads | nine; the hilly field is refused | ten, but the hilly field as a flat floor |
| Loose things (`objects`) | carried | left out without a word |
| Colours, round shapes, `markings` | not carried | not carried |
| Start | anywhere | only at the origin, where none of the ten starts |

**The rule from now on: a converter carries everything, or it refuses and names what it cannot.**
One test puts every example world through every converter. Both converters keep it since 2026-12-28:
nine of the ten worlds arrive whole in both, and both refuse the hilly field
(`scripts/test_converters.py`). The files of the worlds from before are unchanged, except
that the duck's now have the loose things they used to lose.

**A world is written around the robot's start:** the builder moves and turns it so that the robot
starts at [0, 0, 0], because Pollen's simulator can stand the duck only there. The map, the truth and
the replay then share one frame. The start faces a quarter turn, so rooms stay straight.

**Loose things are solid, and are not on the robot's map.** Its sensors have to find them. Paint is
drawn and never touched.

**Other simulators (Gazebo, Isaac Sim) are version 2** (the operator, 2026-12-28). Nothing is built
for them now; the world file and the rule above are what keeps the way open.

## 15. The designer, with a free stand-in (W3, first half, 2026-12-28)

`worlds.designer` is the harness's second user: one tool, `build`, that takes a list of steps, all of
them or none. `outpost-world make "a small cafe with six tables"` runs it, with a model through the
lab's proxy (`--planner`) or a list of answers in its place (`--script`, free).

- **The model never says what stands there.** The program measures each build and gives the measure
  back; a finished answer ends with it, and an answer with a number nothing there measures is replaced
  by it. Numbers written as words ("six") are not compared; the measure beside them is what holds.
- **Not built yet:** `look` (a picture for the model), drawings and photos, a conversation over more
  than one request, the cost of a call.
- **No model has been asked yet.** The tests show what the program does with an answer, right, wrong
  or broken. How well a model designs is what the seventeen briefs are for.

## 16. After the Robotics lab's review of the saved worlds (2026-12-28)

- **A room's area is followed by what was written, not by its name.** Mission Control remembers
  what it last wrote for each room of a made world, and touches an area only while it is still
  just that. One a person renamed, reshaped, merged or took away is theirs from then on. A room
  renamed only in capitals keeps its area; before, it lost it.
- **Two robots are not up in two versions of one world:** they share its rooms. The second is
  refused and told which robot is in the other version.
- **Open: a touch of a loose thing is not counted as a contact.** The challenges read contacts
  from the world's fixed shapes only. Until that is built, a contact count from a made world
  says nothing about its loose things, and none is to be reported without saying so.
- A world file's id changes with its version. The same id means the same file; two ids do not
  mean two different sets of rooms.

**How the open one is to be built** (agreed with the Robotics lab, 2026-12-28; not built):

- It changes what counts as a contact, so it is a change of a scoring rule: the operator's own yes,
  for that. It waits until the lab's change of the same lines in `challenge.py` is on main.
- A scene with no `objects` gives the same obstacles and the same verdicts as today, kept by a test:
  milestone A's results rest on it.
- The contact guard of Mission Control's own goals (`navapi.py`) is read, and changed if it needs
  it,
  in the same change. Nobody has traced it yet.
- Proposed: a robot that touches the thing it was sent to find has made a contact too, reported by
  that thing's name.

## 17. After the first worlds from an open model (2026-12-29)

The operator found the models' worlds poorer than the ones made by hand, and asked for an opening
prompt that sets the style, the complexity and the level of detail. Seen with the same camera and
light, that is right: the rooms were correct and thin. Built since, not yet tried with a model:

- **A design first.** For a new world the model is first asked what the place is like: its style,
  its colours, its size, and for each room or area the things in it. The person sets `detail` (plain,
  furnished, rich) and `style` in their own words. The program keeps the design with the world,
  tells the model what of it does not stand yet, and holds back a report once while something is missing.
- **Places worked out by the program.** A thing can stand "in a room, against a side" or "beside a
  thing, on a side"; the builder works out where and which way it faces. Before, the model computed
  every position, and beds stood in the middle of rooms.
- **More to furnish with**: nine more kinds of things, seven more colours, a colour for a thing, and
  a room's whole floor in one step.
- **A new world sent again from its start replaces the first try.** It was refused before, which
  had a part in at least three of the six worlds Gemma 4 31B did not make.
- A change of a world that is there is not designed again.

## 18. After the first designed worlds (2026-12-29)

Gemma 4 31B was asked for the seventeen briefs and five new ones, with a design first and detail
"rich". It met 6 of the 22, and 6 of the first 17, where it had met 11 without a design. The richer
worlds were not worse; they were thrown away. The builder took all steps or none, a rich world has
twenty to a hundred of them, and three refusals end a task. Of the 22 first answers, 5 could be built.

So what a model sends now goes through `worlds.fit` before the builder:

- Each step is tried in turn. What is clearly meant is put right (a place given twice, a colour that
  is nearly one of ours, a line through more points), a thing that would stand inside another is
  moved to the nearest free place, and what still cannot be is left out.
- **Nothing is repaired in silence.** Every repair and everything left out is a sentence the model
  gets back (`fixed`, `left_out`), and the person is told how many things could not be built.
- The builder is as strict as before and has the last word. Steps that were right come out as they
  went in. A description a person or a program sends to the builder is still refused, not repaired.
- With it all 22 of the same first answers can be built. That is a replay of old answers; what a
  model does with the new reports has not been measured.
- A change reported as done with nothing changed is held back once. "It is so already" is an answer
  to a change; before, it ended the task as failed.
- A grid can leave places free (`without`), and a painted circle can be filled (`full`).
- The model is told what a person would see at once and the reach does not say (`look_at`): a thing
  in a doorway, a large floor with nothing on it. A report over a blocked doorway is held back once.

**The second run with it** (the same 22, Gemma 4 31B, 204 calls, $0.14): 9 of 22 new worlds and 9 of
21 changes met. All 22 stood; 7 ended as failed because the tries ran out. The model did not know what
it had done: asked for one more shut door it added one at every try, asked to turn a sofa round it
moved it to and fro. Since then, not yet measured:

- The model is shown what it has done for the request (`done`), and told to report when that is it.
- What is missing from the plan is asked for twice, not until the tries run out.
- A new world that stands when the tries run out is given as far as it got, and says so
  (`unfinished`). A change that was not finished leaves the world as it was.
- A rectangle given as two corners is read as that, when it cannot be read in our order.

## 19. The pages (W4 and W5, 2026-12-29)

- **The Workshop's Worlds pages**: the library as pictures, a new world from words or an example, the
  versions, the plan and 3D views, the check for a chosen robot, and what the model did.
- **Mission Control**: the robots as pictures, a robot's world chosen by its picture, the
  conversation beside the world in 3D or as the map. A world that does not suit the robot can be seen
  and not chosen, and says why. Both apps draw a world with the same code (`libs/web/worldview.js`).
- **One local model was compared with the cloud one**, on the same 22 descriptions: Gemma 4 12B on
  the lab's own machine met 7 of 22 new worlds and 5 of 21 changes, in 76 minutes; Gemma 4 31B met 11
  and 11, counting what stands, in 6 minutes for $0.14. The local run had the newer program.
- **Not built:** choosing the model or a money limit on the page, conversations over more than one
  task, drawings and photos, the robot's camera beside the world. **Not run:** no goal has yet been
  driven in a simulator from these pages; the checks use stand-in robots.

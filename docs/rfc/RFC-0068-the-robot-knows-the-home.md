# RFC-0068: The robot knows the home from the first day

**Status:** Proposed 2026-12-31. Nothing here is built. The operator asked for the whole goal at
once: "if I send my robot over my home, I want it to detect all kind of objects and understand what
they are, so that I can give specific commands. I want everything to work from day one." And: "I
don't want to maintain any file. If computer vision is turned on, I want this just to work
automatically, the best that the computer vision model can provide."
**Reviewed 2026-12-31** by the robotics lab and an advisor; this text has their findings in it.
**Follows:** [RFC-0065](RFC-0065-a-memory-of-things.md) (where a thing was seen) and
[RFC-0066](RFC-0066-what-things-are.md) (the note on a thing). It keeps their rules and replaces
RFC-0066's section 2 point 3, step T3, and the parts of its section 10 named in section 11.

## 1. What works on the first day

A person switches computer vision on and starts one drive (section 4). **Nobody fills in, names,
confirms or maintains anything.** After that a person can say, in their own words:

| Said | What it needs | With today's camera height |
| --- | --- | --- |
| "Go to the ball" | any name, not a list | what stands on the floor, or tall things on a table seen from afar |
| "Go to the red ball", "to Ana's bag" | one thing among several of its kind | the same |
| "Go to the chair by the window" | where things stand to each other | yes |
| "Find me something to sit on" | the planner's own knowledge, and what is in the home | yes |
| "What is in the kitchen?", "how many chairs?" | each thing once, by room | without what lies on tables and shelves, which it says |
| "What changed since yesterday?" | where things were before | the same |
| "Where are my keys?", "go to the mug" | seeing the top of a table | **no**, when they lie on a table (section 4) |

When two things fit, the system asks which, with their pictures. When none does, it says so and
offers to search. Fetching is not in this plan: no robot here has an arm.

## 2. What is missing today

- **The list.** 33 kinds in a file (`kinds.json`) and four coloured cubes in the camera robot's
  profile. Neither grows, and the mug and the ball are in neither.
- **The memory.** A thing enters it when a goal looked for it, was seen beside what a goal looked
  for, or was clicked by a person. Two sightings are one thing when the name is the same and they
  are within 0.15 m, which is too tight for a view from afar: a first sighting from 3 m can be
  0.26 m off. One picture is kept, of at most 96 pixels a side.
- **The map.** The camera robot draws none (`live_map` is False) and refuses to start without one. In
  the simulator it is given the scene's walls. **In a new home the tour cannot start** (section 4).
- **The rooms.** They come from a made world or from a person. Nothing finds them in a map.
- **Real pictures.** `ask.py` and `look.py` refuse every picture that is not the simulator's
  (ADR-0028). **In a real home no remote model is asked at all** until the person check of section 9
  is built and tested.

## 3. What others have shown

Read on 2026-12-31, the long papers partly through summaries; the numbers were not checked against
the papers' tables. They are from other robots and tests, and do not predict ours.

| Taken over | From | Measured there |
| --- | --- | --- |
| No list of kinds: everything that stands out becomes a thing, then gets words | ConceptGraphs (2309.16650) | about 30 % of the captions were wrong, so one answer is never trusted |
| A second model checks before the answer | DynaMem (2411.04999) | 70.6 % with it, 59.2 % without |
| A miss counts only where the place was in clear view | PBD-AG (2608.10449) | false "gone" 0.014 with it, 0.262 without |
| A thing is a guess until more views confirm it, and keeps several looks | SMART (2612.09451) | 95.1 % of 184 searches in an hour with 22 changes |
| How finely things are split depends on the task (a stove, or its knobs) | Clio (2404.13696) | |

Not taken: a hand-built dictionary of the world (KnowRob's way), since a language model has that
knowledge; and one cloud of points with features and no things in it (OK-Robot, DynaMem), since a
person cannot name, correct or count what has no record. In what was read, no system carries a
person's correction back into its memory. This one does.

## 4. The first day: one switch and one drive

A person switches **vision on** and starts the tour, as any drive is started: a switch never sets a
robot in motion. That is all a person does. Then, by itself:

1. The robot draws the map of the home while it drives, and finds the rooms in it.
2. It drives every room it can reach and looks from several places, until the floor has been seen.
3. Everything it sees becomes a thing, with a name, a place and what it is like.
4. Rooms get their names from what is in them (a bed: a bedroom).
5. What it is not sure of it goes to see again, from another side. It asks nobody to do it.
6. From then on every drive, whatever its goal, keeps the memory up to date.

What stays unsure is shown as unsure and can still be asked for. A person may rename or correct a
thing at any time, and that then wins, but nothing waits for it. A tour that is broken off goes on
from where it was. The page lists the places the robot could not get to or could not look at, so
that "not found" is not read as "not there".

### The map: SLAM

Drawing the map while finding the own place on it is SLAM. What there is, and what is missing:

| Part | Today |
| --- | --- |
| Finding the own place on a known map from what is measured | built: `scanmatch.py` and `map_fix`, for a depth picture or a lidar's turn alike |
| Drawing walls and free floor from the same views | missing on this robot; the duck's `mapd` does it for its own small sensor |
| Knowing a place again after a round, and putting the map right (loop closure) | missing |
| Finding the own place after being lifted, or on the next day | missing; a start is given by a person |
| Keeping the map, one for each home | built: a site holds its maps (RFC-0040) |

**The lidar first.** RFC-0039 (accepted) names the RPLIDAR C1 with SLAM Toolbox as the first map
source of the LEGO robots. The operator has one, and this robot's profile models it: a full turn,
12 m far. The depth picture is 69 degrees wide and here used from 0.8 to 4 m, so it sees too
little at once to be the only source. The two do different work: **the lidar draws the walls and
finds the place; the depth picture finds what stands lower or higher than the lidar's plane, at
0.205 m.**

**Known software before our own.** Loop closure is where a home-made mapper fails. The robotics
lab compares three on the same saved simulator drives, before anything is built: SLAM Toolbox
(needs ROS 2, which this robot's stack does not use), RTAB-Map (takes depth pictures, lidar and
wheels, also without ROS), and our own scan match taken further. The judge is the map's test in
section 10. New software is the operator's to allow. No version, licence or speed of either was
checked for this text.

**The simulator's lidar is no proof for the real one.** Glass, mirrors, black furniture and thick
carpet are not in the simulator. The first real map is a drive of its own, with the operator
there.

**The camera's height.** The lens is 0.146 m above the floor and looks down 13.8 degrees. Reckoned for
a table of 0.75 m, not measured:

| Camera | What stands on the table | What lies flat on it |
| --- | --- | --- |
| As today | from 2.5 m and further, near the edge | never |
| Level, same height | from about 1.2 m | never |
| 10 degrees up, same height | from about 0.8 m | never |
| About 1 m high | yes | yes |

No model repairs that. A level camera looks harmless for driving by the robotics lab's sums; it is a
profile value, so it needs the operator's yes and a comparison of driving and position first. A lens
above the table is the operator's hardware.

## 5. How one picture becomes knowledge

| Step | Who does it | What comes out |
| --- | --- | --- |
| 1. What is there? | The vision model names everything it sees, with boxes. The depth picture adds what stands on the floor and got no name | boxes, some with a name |
| 2. Where, how big? | The depth picture and the pose. Never a model | a place and a size, and how sure: less from afar |
| 3. Which thing is it? | The place first, with a distance that grows with range. The look decides between neighbours, and when one thing is missing and a like one appeared: the vision model gets both pictures and is asked "is this the same one?" | an old thing, or a new guess |
| 4. Is the name true? | Another view, from another side. In doubt the model is asked about the cut-out alone, "is this a mug?", and may say no. If the two answers differ it stays a guess | more or less sure |
| 5. What is it like? | The same question as 4: colour, and words written on it | words |
| 6. What is it on or beside? | Measured boxes | links between things |

**A step that fails leaves a true record.** A thing with no name stays "something, 12 cm high, by
the sofa" with its picture. It is never dropped and never given a made-up name.

**No second kind of model yet.** Others compare looks by a "fingerprint", numbers a small model makes
from a picture (DINOv2 small, SigLIP 2; both Apache 2.0). It is cheaper for each comparison, and is
new software. It comes in if test B fails without it, or if asking the vision model costs too much.

## 6. What is kept

Mission Control's site keeps everything, under one id for each thing. The navigator gets the small
part it has today: id, place, size, sure or not. So no picture and no word reaches it.

| Kept | Read by |
| --- | --- |
| Pictures from several sides, with the pose and the time. How many and how large are settings | steps 3 and 4, the card, a better model later |
| Names, how sure each is, who said it. A person's word wins | the request, the card |
| Place, room and how sure the place is; the measured size | step 3, the search, the map, "something, 12 cm high" |
| What it is on or beside | "the chair by the window" |
| Colour, words on it | "the red ball" |
| Each view for and against it being there | sure, guess, not there |
| Where it was before | "what changed?" |

That needs two new tables, the pictures and the history of places: version 17 of the store.

**Nothing here is a list somebody keeps.** New words come from the model and from what people say.
A correction works twice: the thing is renamed, and its picture goes along as an example the next
time step 4 asks about that word. General knowledge (a mug is for drinking, is usually in a kitchen)
is not stored: the planner's language model has it. `kinds.json` stays for the few kinds that driving
is tuned to, and is read for nothing else.

## 7. From the words to a thing

1. The request is first matched to the home's things without a model, as today. What is left goes to
   the planner with a short list: the things whose words or room could fit, how sure, how old.
2. One fits: the robot goes and looks. Several fit: the person is asked which, with pictures, unless
   the request takes any ("something to sit on"): then the sure one nearest to the robot that goes.
3. None fits: the robot searches, the likely rooms first (RFC-0066 section 3).
4. **"Found" needs a picture of this run.** For one thing among several it must also be that one. When
   two alike cannot be told apart, it says so.

## 8. What may block the way

Today everything the camera names is an obstacle from the first sighting (`sighted_costs`), and this
robot's depth picture blocks nothing: its obstacle sensor is one ultrasonic beam straight ahead. With
four cubes that is right. With everything in a home, one invented box can shut a doorway. So:

- **What the depth picture measures blocks,** when it stands on the floor and in the robot's height,
  named or not. An unnamed bag is driven round. The picture starts at 0.8 m, so what was seen is
  remembered on the way in.
- **A name, a guess or a thing on a table never blocks.**

The first is built before the second is switched: named things block as now until the depth picture
has passed its comparison, or a robot drives up to a box and has no room to turn, as it once did.
This changes how the robot drives, so the robotics lab compares before and after. As it was: a
remembered thing corrects no position, no meaning changes a distance or a stop, and no simulator
truth reaches the memory (ADR-0022). A thing is `not there` only when its place was in clear view
from two places without it (RFC-0065 section 4, step M2: decided, not in the main version yet; today
one look can drop an unsure thing).

## 9. The model, the money, and the pictures of a home

**The best model that is switched on does steps 1, 3, 4 and 5.** There is one choice, and one page to
make it. A better model later looks at the kept pictures again: better names without a new drive.

**Real pictures and people** (decided by the operator on 2026-12-31, ADR-0028's amendment). A
remote model may name what a real camera sees. It never drives. A detector on the lab's own
machines or on the camera looks first, and a picture with a person is not sent; with no answer
from it, nothing is. The OAK's own detector knows people, but has not been run on a camera here. A
person can still limit a home to its own machines, and then gets what the local model did in test
A.

**Money and time, reckoned.** The paid model we use was measured at $0.0024 a picture.

| | How many | Money | Time |
| --- | --- | --- | --- |
| Pictures of the tour | 300 | $0.72 | 15 to 45 minutes at today's pace of asking, beside the driving |
| Doubtful things asked again, and what they are like | about 150 | $0.36 | |
| "The same one?" | about 40 | $0.10 | |

The counts are guesses until the first tour. The spending limit is a setting, shown before the start.
Asking only for a view that changed, as the live picture does, comes first.

## 10. How we know that it works

The person sees one thing that works, or nothing. Inside, each part has its own pass, in this order,
so that a failure says where it is. All numbers, the rule for "nearly right" and the least share of
things that must get a sure name are fixed before the first run.

| Test | What | Passes when |
| --- | --- | --- |
| **A. Real pictures** | 300 pictures of real homes from a public set with labels and depth, its licence checked first; those taken low counted apart. Every candidate model, local and paid | of the things over 5 cm and nearer than 3 m, 80 % named right or nearly right; at least 70 % get a sure name, and at most 5 % of the sure names are wrong |
| **B. The same one?** | 60 things, each seen from other sides or in another place, and 40 pairs that look alike; real pictures | at least 54 of 60 joined; at most 2 of the 40 pairs taken for one |
| **People** | pictures with a person seen low, in part, from behind, lying down; and pictures without | the bar is fixed with the operator before the run; no real picture is sent before it passes |
| **Map** | three runs in each of three simulated homes, no map given; then ten drives between rooms in each home on the drawn map, and the same ten on the true one | every room is there; no doorway the robot fits through is shut and no opening drawn in a wall; at most 2 fewer of the 30 drives arrive, with no more touches. The largest position error is reported; its bar is fixed after a trial |
| **Tour** | the same homes | ends by itself within the time fixed beforehand; every reachable room seen; the rest listed |
| **C. The first day** | the same homes, 40 things or more in each | 85 % of the things that can be seen from where the robot can stand are there once, in the right room; the bar for doubles and inventions after a trial. Things on tables are reported apart |
| **D. What you can say** | 100 requests from patterns, judged by the simulator's truth, 20 of them for things that are not there | 85 right; no false "found"; "not there" for at least 18 of the 20 |
| **E. Things move** | the three homes, 50 changes | 40 said rightly; nothing called gone that was only hidden |
| **F. The operator's home** | 30 requests of the operator's own | a number the operator names before the start |

Tour, C, D and E run on the map the robot drew, never on the given one.

The simulator's things are simple shapes. A and B are therefore on real pictures, and C asks first
whether the model can name the simulator's things at all. If no model passes A, that is said and the
plan is changed, not the bar.

## 11. The parts

| Part | Where | Who |
| --- | --- | --- |
| **The map of a new home** (SLAM, section 4): the comparison first, then the map with the position while it is drawn. The largest part | `libs/navcore` | the robotics lab |
| Rooms from the map | `libs/worldmodel` | the robotics lab, which checks first whether the duck's room areas fit |
| The depth picture as an obstacle source, then names no longer blocking; before the tour | `libs/navcore` | the robotics lab |
| The tour, on the search that is there (`viewpoints.py`, `seen.py`), with an end, two sides, a list to see again, and going on after a stop | `libs/navcore` | the robotics lab |
| Name everything, ask about a cut-out, compare two: new questions of the gateway, each a frozen format | `libs/modelgate`, `apps/perception` | this session |
| The person check before a real picture is sent | `apps/perception`, `libs/modelgate` | this session |
| The record, joining and parting, its tables | `apps/mission-control` | this session |
| Free words in a goal: a new version of the navigator's contract | `libs/runner`, `libs/missions` | both |
| The pages: the tour, my home, one thing, what changed; the Observatory says what it knew | Mission Control, Observatory | this session |

## 12. Not covered

People and pets: they are not things and are not kept. Several robots filling one memory. A walk with
a phone in the hand, which would show table tops without new hardware but needs its place on the map.
Whether a thing is dangerous or dear. Inside closed cupboards. Outdoors. Taking things in the hand.

## 13. Open questions

1. How far off is the place of a thing after a whole home of 40? Nobody has driven one. In the
   simulator the pose was 0.026 m off at the end of a drive and 0.11 m at worst on the way.
2. Can the model name the simulator's simple objects well enough for C, D and E?
3. How many things can the planner be told at once?
4. Which public set of pictures fits A? Looked at on 2026-12-31: none is taken low and allows sending
   without doubt. Open Images has open licences, but no depth and not only homes. ARKitScenes is real
   homes with depth, but labels furniture only and is not clear on sending. The operator's own home,
   photographed low, would be the truest.
5. Which of the three mappers of section 4? And does the lidar stay on the robot for good, or only
   until the depth picture alone is good enough?

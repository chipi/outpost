# RFC-0068: The robot knows the home from the first day

**Status:** Proposed 2026-12-31. Nothing here is built. The operator asked for the whole goal at
once: "if I send my robot over my home, I want it to detect all kind of objects and understand what
they are, so that I can give specific commands. I want everything to work from day one." And: "I
don't want to maintain any file. If computer vision is turned on, I want this just to work
automatically, the best that the computer vision model can provide."
**Follows:** [RFC-0065](RFC-0065-a-memory-of-things.md) (where a thing was seen) and
[RFC-0066](RFC-0066-what-things-are.md) (the note on a thing). It keeps their rules and replaces
RFC-0066's section 2 point 3, step T3, and the parts of its section 10 named in section 11.

## 1. What works on the first day

Computer vision is switched on, and the robot drives through the home once by itself (section 4).
**Nobody fills in, names, confirms or maintains anything.** After that a person can say, in their
own words:

| Said | What it needs |
| --- | --- |
| "Go to the mug" | any name, not a list |
| "Go to Ana's mug", "the white one" | this one thing, among several of its kind |
| "Go to the chair by the window" | where things stand to each other |
| "Find me something to sit on" | what a thing is good for |
| "Where are my keys?" | an answer from memory, with a picture and how old it is |
| "What is in the kitchen?", "how many chairs are there?" | the whole home listed, each thing once |
| "What changed since yesterday?" | what was there before |

When two things fit, the system asks which, with their pictures. When none does, it says so and
offers to search. Fetching is not in this plan: no robot here has an arm.

## 2. What is wrong today

- 33 kinds in a file (`kinds.json`) and four coloured cubes in the camera robot's profile. The file
  does not grow, and the mug and the ball are not in it.
- A thing enters the memory only when a goal searched for it or a person clicked it.
- Two sightings are one thing when the name is the same and they are within 0.15 m. A mug that was
  moved, or called a bowl once, is a second thing.
- One picture for each thing, for people to look at. Nothing compares it.
- Nothing knows what a thing stands on or beside.

## 3. What others have shown

Read on 2026-12-31, the long papers partly through summaries. The numbers are from other robots
and tests, and do not predict ours.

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

1. The robot drives every room it can reach and looks from several places.
2. Everything it sees becomes a thing, with a name, a place and what it is like.
3. Rooms get their names from what is in them (a bed: a bedroom).
4. What it is not sure of it goes to see again, from another side. It does not ask a person
   to do it.
5. From then on every drive, whatever its goal, keeps the memory up to date.

What stays unsure is shown as unsure and can still be asked for. A person may rename or correct a
thing at any time, and that then wins, but nothing waits for it and no page asks for it.

**What the camera robot cannot see.** Its lens is 0.146 m above the floor and looks down 13.8
degrees, so the top of its picture is 13.5 degrees above level. The edge of a 0.75 m table comes
into view only from 2.5 m away, and the top of the table never does. Tall things that stand near a
table's edge are seen from afar; keys lying on it are not. No model repairs that. What does:

- a camera mounted higher or tilted up on the robot (the operator's hardware), or
- any other camera of the home that the system knows, if a person wants it: a walk with the iPhone
  or the OAK in the hand writes into the same memory. It is an extra and is never needed.

The page says which places the robot could not look at, so that "not found" is not read as "not
there".

## 5. How one picture becomes knowledge

| Step | Who does it | What comes out |
| --- | --- | --- |
| 1. What is there? | A model that names everything it sees with boxes, plus the depth picture for what stands there and got no name | boxes, some with a name |
| 2. Where, how big? | The depth picture and the pose. Never a model | a place and a size in the home |
| 3. Which thing is it? | The place, then the look (its fingerprint) against the things known there and those missing from their place | an old thing, or a new guess |
| 4. Is the name true? | Another view, and for a thing in doubt a second model that is asked "is this a mug?" and may say no | more or less sure |
| 5. What is it like? | One question on the best picture: colour, material, text on it, what it is for | words, each with who said them |
| 6. What is it on, in, beside? | Measured boxes: what is under it, what is around it. A model only for "in" | links between things |

**The fingerprint** is a list of numbers a small vision model makes from the cut-out picture. Two
pictures of one thing give near numbers. Two kinds are needed: one that compares picture with
picture (DINOv2 small, 22 million numbers, Apache 2.0), and one that compares picture with words
(SigLIP 2, Apache 2.0). Both can run without a paid service.

**A step that fails leaves a true record.** A thing with no name stays "something, 12 cm high, by
the sofa" with its picture. It is never dropped and never given a made-up name.

## 6. What is kept

**A thing** (one record in Mission Control's site, as today, with more in it):

| Kept | Read by |
| --- | --- |
| Up to eight pictures from different sides, each with its fingerprints, the pose and the time | "is it the same thing?", search by words, the card |
| Names with how sure each is and who said it. A person's word wins | the request, the card |
| Place, size, room, and how sure the place is | the search, the map |
| What it is on, in or beside | "the chair by the window", "on the table" |
| Colour, material, text, use | "the white one", "something to sit on" |
| How sure it is that it is there, with each view for and against | sure, guess, not there |
| Where it was before | "what changed?", where to look when it is gone |

**A kind** is what the home has taught about a word: the words used for it, the things that carry
it, and any corrections ("this is not a bowl"). It fills itself and is no file. It is made from
the things' own records and has no second copy. A correction works at once in two ways: the thing
is renamed, and its pictures become examples for and against the word, which step 3 and step 4
compare the next thing with.

**General knowledge** (a mug is for drinking, is usually in a kitchen, is also called a cup) is not
stored. The planner's language model is asked with the request and the list of things of this home.

**The file `kinds.json`** keeps the kinds that driving is tuned to, and is read for nothing else.

**Nothing here is a list somebody keeps.** New words come from the model and from what people say.

## 7. From the words to a thing

1. The planner gets the request and a short list of the home's things: name, words, room, links, how
   sure, how old. It answers with the things that fit and why, or with none.
2. One fits: the robot goes and looks. Several fit: the person is asked which,
   with pictures. Unless the
   request takes any ("something to sit on"): then the nearest sure one.
3. None fits by name: the words are compared with the fingerprints of all pictures. A hit is
   offered as a question, never taken as the answer.
4. Still none: the robot searches, the likely rooms first (RFC-0066 section 3).
5. **"Found" needs a picture of this run,** and now also that it is *this* thing: for "Ana's mug"
   the fingerprint must fit, not only the word. When it cannot tell two alike apart, it says so.

## 8. What stays as it was

- A remembered thing is a place to look. It is no obstacle and corrects no position.
- Distances, clearances and stops are measured. No meaning changes them.
- No simulator truth and no scene file reaches the memory (ADR-0022).
- Things are lost only by being looked for in clear view, from two places, and not seen.

## 9. Which models, and the pictures of a home

The models are chosen by one test, not by name (section 10, test A). The candidates for "what is
there": the paid `robot-er2` we use now, the free local Gemma 12B, SAM 3 (own licence of Meta, about
850 million numbers), and OWLv2 or Grounding DINO fed with a list of thousands of everyday words.
Each is a service the installation names. No machine is part of the design.

**The best model that is switched on is the one that is used,** without a choice in each step. The
cheap and local ones do what they are measured to do as well (fingerprints, boxes from depth), the
best one names and checks. A better model later is a changed setting: the kept pictures are looked
at again by it, and the home gets better names without a new drive.

**Pictures of a real home are private.** A paid model gets them over the internet. The switch says
so in one line beside the model's name, and an installation can be set to its own machines only.

**Cost of the first day** with the paid model at its measured $0.0024 a picture: 300 pictures are
$0.72. The limit is a setting, shown before the start.

## 10. How we know that it works

It is built as one system and switched on when all of this passes. The numbers are fixed before the
first run.

| Test | What | Passes when |
| --- | --- | --- |
| **A. Real pictures** | 300 pictures of real homes, taken low and at hand height, with all things in them listed by a person. No picture from the simulator | 80 % of the things larger than 5 cm and nearer than 3 m are named right or nearly right; under 5 % of the sure names are wrong |
| **B. Same thing again** | 60 things, each from 4 sides and in 2 places, with 20 pairs that look alike | 90 % joined rightly; under 2 % of different things made one |
| **C. The first day** | three simulated homes with 40 things or more, vision switched on and nothing else done by a person | 85 % of the things there once, in the right room; under 5 % twice or invented |
| **D. What you can say** | 100 requests of the kinds in section 1, 20 of them for things that are not there | 85 right; no false "found"; "not there" said for at least 18 of the 20 |
| **E. Things move** | 10 things moved, 5 taken away, 5 brought in, then the robot drives again | 16 of 20 changes said rightly; nothing called gone that was only hidden |
| **F. The operator's home** | vision switched on, the robot's tour, 30 requests of the operator's own | the operator says whether it works |

A comes first, since everything else rests on it, and it needs no robot. If no model passes A, the
result is said and the plan is changed, not the bar.

## 11. The parts

They are built side by side against the record of section 6, which is fixed first.

| Part | Where | Shared with |
| --- | --- | --- |
| The record, its states, joining and parting things | `apps/mission-control`, `libs/worldmodel` | the robotics lab |
| Naming everything, checking, describing, fingerprints | `apps/perception`, `libs/modelgate` | |
| The robot's tour, and a second look by itself | the runner's explore, `libs/navcore` | the robotics lab |
| Words to a thing, and asking back | `libs/missions` | |
| The pages: the first day, my home, one thing, what changed | Mission Control; the Observatory says what it knew | |

From RFC-0066's "not covered" this plan takes up: things on or in other things, and asking the
camera's model openly what it sees. Whom a thing belongs to is covered only as a person's own name
for it.

## 12. Not covered

People and pets: they are not things, and are not kept. Whether a thing is dangerous or dear.
Reading the inside of closed cupboards. Outdoors. Two homes sharing what they learned. Taking
things in the hand.

## 13. Open questions

1. Can the fingerprints tell the simulator's simple objects apart? If not, test C and E need better
   drawn things, or are judged on real pictures.
2. How high must the robot's camera be to see what lies on a table, and can this robot carry it?
3. How much of the home can the planner be told at once, before the list is too long for it?
4. Which new software the models need. Each is asked for before it is installed.

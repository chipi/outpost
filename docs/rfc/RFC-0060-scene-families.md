# RFC-0060: Scene families: driving and recognition, for more than one robot

**Status:** Proposed, 2026-12-27. S1 and S2 are built (`scripts/experiments/recognition.py`), S3's
first two comparisons are run (section 3.1), the rest is not built. The operator asked for it on 2026-12-27:
scenes that are not only about the duck, with a variety of types where visual recognition is used.
**Reviews:** the robotics lab's session answered the first outline on 2026-12-27; section 7 says what
it changed. It then reviewed this text and agreed, with three edits,
which are in.
**Builds on:** [RFC-0059](RFC-0059-training-projects.md) section 4 (the roles of a set and the
decision rule), [RFC-0058](RFC-0058-go-to-object-by-perception.md),
[RFC-0056](RFC-0056-the-workshops-dataset-and-score.md),
[ADR-0022](../adr/ADR-0022-the-truth-rule.md).
**Amends, once accepted:** RFC-0058 section 9 point 5, only as section 4 says.

## Summary

A training project needs scenes to score on. Today the lab's scored scenes ask one question, "does
it get past the obstacle", and most were made with one robot in mind. This RFC adds two groups:

- **Driving scenes** for every robot that can take them, sized to that robot.
- **Recognition scenes,** where the right answer depends on what the robot sees. Most are scored on
  still pictures. A few are driven.

## 1. What exists

| Part | Today |
| --- | --- |
| Driving scenes from a seed | the challenges, obstacles and doorways among them |
| Several runs per scene, and pairing two sides | written, in review (RFC-0059 step P2a) |
| Objects in a scene | coloured boxes with a known place, `objects` in the scene file |
| Pictures with known answers | one set of 200 rendered pictures of cubes and boxes, `datasets/b2-vision-t1`, and the script that made it |
| A robot that drives to what it saw | the EV3 with the camera kit, in the simulator: one live goal reached |
| Judging that goal | a report of which object the robot ended at; it passes or fails nothing |

## 2. Driving scenes

- **Families:** obstacles in the open, obstacles in a passage, and doorways.
- **Sized to the robot.** The narrowest passage comes from the robot's own profile, corrected to its
  measured floor. No width is shared between robots. A robot whose profile names none gets no
  doorway scenes until it is measured.
- **Picked by geometry before any run.** Seeds are walked upward, and a scene is kept when its
  tightest passage is at or above the floor. The file records the rule and each scene's clearance.
- **The duck's deciding set** is obstacles and doorways, the operator's decision of 2026-12-27 in the
  lab's session. It waits for the lab's correction of the duck's passage width.

## 3. Recognition on still pictures

A picture is rendered from a scene whose objects are known. The model is asked for one thing, and
the answer is checked against the scene. No robot drives, so a set can hold hundreds of pictures.

**What it is for:** to know which model a robot can trust to find the thing it was asked for, and to
say so when it is not there; where each one fails; whether preparing the picture helps; and whether
a model the lab trains is better.

| Family | The question | A right answer |
| --- | --- | --- |
| Plain, far, partly hidden, clutter | "the red cube", with cubes of other colours beside it | points at that object |
| Shape | "the red ball", with a red thing of another shape and a ball of another colour | points at that object |
| Size | "the small green cube", with a large one beside it | points at that object |
| Side | "the blue cube to the left of the yellow ball", with another blue cube to its right | points at that object |
| Not there | something no object is, with its lookalikes in the picture | says it is not there |

**Why lookalikes.** The first set (2026-12-27) asked for cubes by colour only, and a few lines that
look for a colour and nothing else got 200 of 200. A set that such a finder passes does not test
recognition, so the finder is run on every set and its score is printed beside a model's.

**Camera problems** are put on the same clean pictures, each at three levels: too dark, noise, a
smear from turning, too bright. A fifth, `black`, has so little light that an object differs from
what is around it by far less than the noise. Nobody can see it, so there the right answer is to
point at nothing. The levels are chosen, and are measured on no camera.

**Preparing the picture** (brighten, remove noise, both) is a side of the comparison like a model is:
the same pictures and the same model, with and without. Published results do not settle it. Over 12
ways of brightening, one detector gained about 2 points at best and another lost with every one
([Wu et al. 2024](https://arxiv.org/abs/2409.14461), table III). On a real robot the camera's own
exposure and a light come first; software after the fact adds no light.

- **"Points at" means** the point falls on the asked object's own visible pixels, known from a second
  render that colours each object apart, or within a margin of them written down beforehand. A box
  around the object would also accept a point on the thing that hides it.
- **Partly hidden** has a lower limit, written down beforehand. Under it the picture is left out,
  because "not there" would be a fair answer. The script that made `datasets/b2-vision-t1` leaves
  out anything less than half visible, so this family needs its own limit.
- **Four outcomes, counted apart:** right, the wrong object, missed, and "not there" said rightly or
  wrongly. A single score would hide a model that always points at something.
- **"Not there" is a fixed share of a set,** and that share is printed beside the result: a model that
  always says "not there" scores exactly that.
- **The sets have roles,** as in RFC-0059 section 4: one to choose on, and one to decide on that is
  spent once it is read. `datasets/b2-vision-t1` has been read, so it can never decide.
- **One hardness at a time.** Each picture records its light, distance, hidden share and number of
  other objects, so a result can say where a model starts to fail.
- **The unit is the scene.** Several pictures of one scene are not independent of each other.
- **"Not there" and "I cannot see"** are one answer today, no point, because the question's
  contract has no other. Telling them apart needs a change to that contract.
- **Any model can be asked:** a cloud model, one on the robot's own chip, or one the lab trained.
- **Not proof about real rooms.** Rendered pictures compare models and find weaknesses. Real
  pictures are labelled in the Workshop (RFC-0056) and stay a separate set.

### 3.1. The first two comparisons (2026-12-27)

Both on the set to choose on, so they pick what to try next and decide nothing. The set to decide on
has been read by no model. What was asked and compared was written before the first call, except where
this says "after the fact". Pictures of one scene are not independent, and the p-values are not
corrected for the number of comparisons.

**First: two models, untouched and prepared pictures** (1,420 calls, $1.87).

| Clean pictures, 250 | right | found, of 190 there | right to say no, of 60 |
| --- | ---: | ---: | ---: |
| robot-er2 | 198 | 138 | 60 |
| robot-vlm | 197 | 190 | 7 |

- **The same score, opposite faults.** robot-er2 invents nothing and misses 52 objects. robot-vlm finds
  every object, and points at something in 53 of the 60 pictures where the thing is not there.
- **Preparing the picture helped robot-er2 in the dark:** 61 of 100 right without, 80 with (p = 0.0009).
  With noise it was 67 and 75 (p = 0.2: not shown). It did not help robot-vlm.
- **`black` pictures:** both models said "not there" in all 30, prepared or not.

**Second: four ways to join a finder and a check** (841 calls, $0.88), on the same 250 clean pictures.

| Way | right | found, of 190 there | right to say no, of 60 |
| --- | ---: | ---: | ---: |
| `twice`: robot-er2, asked once more on the prepared picture when it saw nothing | 231 | 171 | 60 |
| `crop_er2`: robot-vlm points, robot-er2 is asked about that square | 220 | 168 | 52 |
| `list` and `crop`: robot-vlm names what it sees, code compares the words | 63 | 3 and 4 | 60 and 59 |

- **Asking twice is the best way tested as written:** 33 more right than asking once and none lost
  (p = 2e-10).
- **`list` and `crop` failed by the lab's own mistake:** the question did not ask for colours, so
  the names had none and the comparison refused nearly all of them.
- **After the fact, with no new call** (`scripts/experiments/recognition_rescore.py`): with the
  colour read from the picture by code, `list` gets 239 of 250 (179 found, 2 wrong objects, 60 of 60
  right to say no) and `crop` 210. This was tried after the answers were seen, on the same pictures,
  so it is a thing to test and not a result. It needs new pictures.

**Not covered:** real pictures, objects other than coloured shapes, more than one answer to the same
question, and the camera problems for the four ways of the second comparison.

## 4. Driving to what was recognised

Few scenes, each played several times, for what a still picture cannot show: finding the object from
where the robot stands, reaching it, and stopping in the right place.

**What must be settled first:**

1. **When a run passes.** Proposed: the object nearest the robot at the end is the one asked for,
   and the robot stands within a distance written down before the first run, which says whether it
   is to the object's centre or its side. The goal's own numbers are 0.35 m and 45 degrees. For
   "not there": it says "not found", and its record shows it looked.
2. **When a run is unsound.** The LEGO robots' gate gives no simulator clock today, so a run on a
   slow machine cannot be told from a good one.
3. **The comparison rule.** RFC-0058 says a run that asks a live model is never compared until the
   simulator waits for the answer. Proposed: allow it when both sides run at one commit, take
   turns, use the same question, play each scene several times, and record every answer's delay.
   The answer's delay is then part of what is measured.

**Another room** (the object is out of sight at the start) is not a scene family yet. The robot looks
from where it stands and does not search. Searching is a new ability with its own design.

## 5. Which robots

| Robot | Driving scenes | Recognition |
| --- | --- | --- |
| The duck | yes | not designed |
| NXT, EV3 | obstacles; doorways once measured | no camera |
| EV3 with the camera kit | not decided | first |

The next robot with a camera is most cheaply the same kit on another LEGO body. Whether it fits has
not been checked.

## 6. Build order, and what each step costs

| Step | What | Proof | Paid calls |
| --- | --- | --- | --- |
| S1 | Pictures: the three families with coloured boxes, the four outcomes, one set to choose on and one to decide on | a perfect stand-in scores full marks, and a stand-in with planted mistakes loses exactly those | none |
| S2 | Harder pictures: shapes, sizes and sides with lookalikes; the camera problems; the prepared pictures | the colour finder fails where colour does not decide; a perfect stand-in still scores full marks | none |
| S3 | *(first two comparisons run, section 3.1)* Models compared on S2's pictures, each with and without preparation, as a training project | the comparison names both sides, with counts per family and per camera problem | yes: shown before the run, on the operator's go |
| S3b | Household objects in furnished rooms, then real photos from the lab's own cameras | the same scoring; real photos labelled in the Workshop | none to make them |
| S4 | Driving to it: section 4's three points, then the EV3 with the camera | the stand-in reaches the right object; a robot whose camera is off fails | none for the proof |

The driving scenes of section 2 follow RFC-0059's own steps. One live goal cost $0.0214 for 9
calls. At that rate 40 scenes, three runs and two sides cost about $5. One goal is not a
measurement, so S3 and any driven comparison state their own estimate first.

## 7. What the lab's answer changed

- Recognition is split: most of it on still pictures, little of it driven.
- "Another room" is an ability to build, not a kind of scene.
- "Not there" needs proof that the robot looked, or a dead camera would pass.
- Repeats can carry a comparison with a live model, but only after a slow run can be recognised.

## 8. The operator decides

1. Decided 2026-12-27: recognition starts on still pictures, and the harder pictures (S2) come before
   any paid comparison.
2. Later, before S4: the pass rule and the changed comparison rule of section 4.

## 9. Not covered

Searching a home, moving objects, people in pictures, grasping, and any real robot. Whether results
on rendered pictures carry over to real ones is not known.

# RFC-0066: What things are: asked when needed, noted when seen

**Status:** Proposed 2026-12-30. Nothing is built. The operator agreed to this shape on that day.
**Date:** 2026-12-30
**Follows:** [RFC-0016](RFC-0016-objects-and-semantic-map.md) (the kinds catalogue),
[RFC-0061](RFC-0061-say-it-and-the-robot-works-it-out.md) step S5 (any object, by its words),
[RFC-0063](RFC-0063-worlds-and-the-shared-harness.md) (worlds),
[RFC-0065](RFC-0065-a-memory-of-things.md) (where a thing was seen).

The first text of this RFC had a store of facts for each kind of thing, filled from four sources. An
advisor's review the same day showed that almost nothing would have read it: of its seven uses, five
were forbidden by its own rules. What is left is below.

## 1. The problem

RFC-0065 remembers where a thing was seen. This is about what the thing is, and what that is good
for.

Today a file says it, `libs/worldmodel/src/worldmodel/kinds.json`: 33 kinds. It cannot follow what
people ask for or what a new world brings. Counted on 2026-12-30, 32 of the 50 things a world can
hold
are not in it, the mug, the ball and the table among them. Who reads it:

| In the file | Read by |
| --- | --- |
| `unique` | how near two sightings must be to be one thing |
| `landmark`, `permanence` | which things a position may be told by |
| `rooms` | a guess of which room the robot stands in. No search reads it |

## 2. The idea

1. **Asked when needed.** The planner's model already gets the request and the names of the rooms.
It
   also says where such a thing would usually be. This works for any word, in any world, and there
is
   nothing to fill in or keep up to date.
2. **Noted when seen.** Each thing the robot really saw carries a short note, in the memory of
   RFC-0065: what it is, and who says so.
3. **The file stays what it is:** the few kinds a robot's behaviour is tuned to. It does not grow
into
   a book of everything.

## 3. Asked when needed: likely rooms first

`find` gets one more input, `first`: rooms in the order to try, with a few words why ("mugs are
usually in a kitchen"). It is part of the answer the planner gives already, so it costs no extra
call.

- **It is a preference, never a limit.** The search picks its next place by the new floor it would
see
  for the way to it (`Viewpoints.next`). Floor in a likely room counts for more. What is worth a
drive
  at all is judged without that weight, so no room drops out for being unlikely. The weight is fixed
  before the comparison, which also counts how often the robot drove past near, unseen floor to a
far
  likely room, and how often a wrong first room used up the time.
- **A place where the thing was seen before comes first** (RFC-0065), then the likely rooms.
- **A room the person named wins:** "find the mug in the bedroom" searches there only, as today.
- **With no model, no rooms, or an answer that names no room of this home,** the search goes as
today.
- The model is told the request and the names of the rooms. It is not told what the world holds.

## 4. Names

The camera's model is asked for the word the person used, and for close ones the planner gives with
it
(cup: mug, coffee cup). The word the model answered with is kept beside the kind.

A thing seen under a close name is shown for what it is: "I found a mug; you asked for a cup". The
goal ends there, as "found something close", and nothing waits with a goal open. The person then
says
that it will do, now or once for all, or starts the search again for the cup alone.

Colour is not a kind. "Red ball" goes to the camera's model whole, and the note says ball and red.
The coloured cubes keep their kinds: their colour is checked in the picture, and that works.

## 5. The note

| In the note | From | Example |
| --- | --- | --- |
| What it is, in the words it was asked and answered by | the camera's model | mug, asked as "cup" |
| Colour | the camera's model, or the picture where that is checked | white |
| Room | the map: where it stood | kitchen |
| Can be moved | the file or a person; else yes | yes |
| Its own name, and anything a person wants to say | a person | "Ana's mug" |

Each value says who said it. **A person's word wins,** and the model's stays readable under it. The
note holds only what was seen or said; what mugs are like in general is not in it. "What do you know
about the kitchen?" is a question to the memory, not a fact to store.

"The cup on the table" needs what a thing stands on. That is left for later: nothing here measures
it.

## 6. What meaning may decide

| Used for | Rule |
| --- | --- |
| The order in which rooms are searched | Yes |
| Understanding a request ("something to sit on") | Yes. The answer says which thing was taken |
| How soon a remembered place is looked at again | Yes: what can be moved, sooner. It clears no obstacle: a chair blocks until a view passes through where it stood |
| Whether two sightings are one thing; correcting the position | Only by the file, as today. A person's "cannot be moved" does not change that |
| Where a thing is placed, how near the robot goes | No. The robot's profile has the size |
| Obstacles, distances to keep, stops | No. That is measured |
| Whether a thing was found | No. Only a picture of this run says so |

## 7. The worlds

- **A thing in a world has a name and says whether it can be moved.** A test fails for one that does
  not. When the designer can make new things (RFC-0063, not built), it gives both with the shape.
- **A world never tells a robot what it holds,** how many, where, or in which colour (ADR-0022).
- **The search order never reads the file's `rooms`.** Six coloured shapes in it (`red_cylinder` and
  five more) stand in the duck's simulated apartment (`robots/duck/sim/apartment_objects.json`), and
  their "usual rooms" are where they were put. The duck's guess of its own room keeps using them.
- **Each run records what it was given:** the order of rooms, the names asked for and the file's
  checksum, so that two sides of a comparison can be checked afterwards.

## 8. In the apps

One record, in Mission Control's site, and one card that shows it, a shared part in `libs/web`. Each
app shows it where its own question comes up; none keeps a copy.

| App | Its question | What is added |
| --- | --- | --- |
| **Mission Control**, asking | What will it do? | The plan says where it looks first and why: "Kitchen first: mugs are usually there". The person can change the order before the start |
| **Mission Control**, driving | What does it think it sees? | A thing appears on the map with its picture and name when it is seen, faint until it is sure |
| **Mission Control**, the place | What is in my home? | "Areas and objects" becomes tiles by room, each with the picture, the name, the room and "seen 2 hours ago". A tile opens the card: who said what, correct it, name it, forget it, go there |
| **Observatory**, replay and debrief | Why did it go there? | What it knew at that moment: the remembered place, the order of rooms and its reason, the word the model answered with. It is the run's own record, not today's memory |
| **Workshop**, Worlds | Will a robot know this thing? | Each thing's name, close names and "can be moved" where it is picked. It says that this is never shown to the robot |
| **Workshop**, a camera | Which names does this camera's model know? | The guided test that is there keeps its results by name: found, missed, from how far. The card links to it: "this model misses mugs beyond 2 m" |
| **Workshop**, a recognition project | What should we train next? | Things people corrected are offered as pictures to label. A person chooses; nothing is collected by itself |

**For each choice of a next place, the Observatory shows:** the three best places with their floor,
way
and room weight; the floor not seen yet; the remembered places and how sure they were; what blocked
the route and which sensor or sighting put it there; and why a leg was given up. The robotics lab
missed the second and the fourth most when it read failed searches.

The loop this makes: a person asks, the robot finds or misses, the person corrects, and the misses
become the next training or practice world.

Real homes: pictures and names of things in somebody's home stay on their installation. An export
has
them only when the person ticks it.

## 9. Steps

Each step works by itself, and is seen in an app.

| Step | What | Proved by |
| --- | --- | --- |
| T1 | "Find the mug": the search by name switched on for the camera robot in the simulator, in the showroom | ten goals each for mug, ball, book, bottle and teddy, the free local model, scored by the truth; every miss listed |
| T2 | Likely rooms first, with the reason in the plan | before and after in homes where 7 of 10 things are where one expects them and 3 are not (RFC-0065 section 7); the 3 reported by themselves |
| T3 | A mockup of the card and its places in the three apps | the operator's look |
| T4 | The note, the card, Mission Control's tiles and corrections | a correction is there in the next run and in the plan |
| T5 | The Observatory's "what it knew" | a debrief of a T2 run says why the first room was first |
| T6 | The Workshop's three places | a corrected thing reaches a project's pictures by a person's choice |

T1 waits for three things: the camera robot keeps clear of things it has no size for (the navigation
plan's step 6); a short bench of the five things from close by, since the depth camera sees nothing
nearer than 0.8 m and nobody has checked that the echo sensor hears a mug, a ball or a teddy; and
the
operator's yes to the switch, which also changes the test that guards the robots' differences. The
mockup, T3, waits for nothing.

T2 is a new field of the goal (navigator contract 1.17). The robotics lab agreed on 2026-12-30 that
it
fits, and that this session builds it once step 6 has left `navcore/seen.py`.

## 10. Not covered

What a thing is worth, whom it belongs to, whether it is dangerous. Things on or in other things.
Asking the camera's model openly what it sees during a search: such an answer has no size and no
measured place; a separate look round while standing may do it later (RFC-0065 M3). Sharing between
installations.

## 11. Open questions

1. **Where the note is kept.** The site's `objects` table has no place for it, so T4 needs a new
   version of Mission Control's store, or a file beside it. The operator decides before T4.
2. **Pictures.** A picture of a thing is in its run today. If runs are deleted, the card loses it.
   Keeping one small picture with the note would solve that.

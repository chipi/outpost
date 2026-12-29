# RFC-0065: A memory of things: what was seen, where, and whether it is still there

**Status:** Proposed 2026-12-29. Nothing in it is built.
**Date:** 2026-12-29
**Follows:** [RFC-0016](RFC-0016-objects-and-semantic-map.md) (the semantic map),
[RFC-0058](RFC-0058-go-to-object-by-perception.md) (a remote model's answers in it),
[RFC-0061](RFC-0061-say-it-and-the-robot-works-it-out.md) step S5 (any object, by its words).

## 1. The problem

Ask the camera robot for the red cube, then for it again, and it searches again from nothing. It
looks round, drives from room to room and pays for every picture, although it stood in front of the
cube a minute ago.

Most of a memory exists. Read in the code on 2026-12-29, not run:

| Part | Today |
| --- | --- |
| Mission Control keeps a site's objects between goals (`sites.merge_run_objects`) | Built |
| It hands the confirmed ones to the navigator at each goal (`sites.seed`) | Built |
| A search by the camera uses them | **No.** `navcore/server.py` `_prepare` makes the map from them and does not pass it to `enable_perception` |
| A thing outside `kinds.json` is kept in the seed | **No.** `seed_map` leaves it out, the coloured cubes included |
| A thing that is no longer there is marked | **No.** Mission Control ignores `gone`, and a camera search never calls `forget` |
| Which room a kind is likely in | For the 33 kinds of `kinds.json`, a guess of a home. A search does not read it |
| A picture after the arrival, before "reached" | Built (`Seeker.still_there`) |

## 2. The rules

1. **A remembered thing is a place to look, never a find.** A goal is `reached` only by an answer to
   a picture taken in this run. A wrong memory costs a short drive; it can never make a false find.
2. **A remembered thing is not an obstacle.** It reaches no cost map. What the robot must not touch
   is the depth camera's and the range sensors' to say.
3. **A remembered thing corrects no position.** Small things get moved. The walls do that work.
4. **The memory holds what a robot saw.** No simulator truth and no scene file reaches it (ADR-0022).
5. **One record for one thing.** Whoever needs a thing later reads this record and keeps no second.

## 3. What is remembered

One record in the site's frame, the one Mission Control has:

- the kind, the words it was asked by, and the operator's label if it has one;
- the centre, the size, and whether the size was measured or assumed;
- when it was last seen, how often, by which robot and which model, and the picture;
- the robot's pose at that sighting and how sure the position was. This cannot be recovered later,
  so it is kept from the first day;
- whether it is fixed or can be moved, when the catalogue says; else it can be moved;
- whether it was looked for and not seen since, and when.

The new values go into the record's `evidence`, which is JSON, so the store keeps its version.

**Things seen in passing cost nothing more.** A question names several things so that lookalikes
compete for a name. Every one the model points at is a sighting for the memory. Only the goal's own
things can end the search.

## 4. How a search uses it

1. The robot has a memory of the thing: it drives to where it can see that place and looks.
2. The model names it there: the robot goes up to it and checks on arrival, as today.
3. The place is in clear view and two answers do not have it: the thing is marked `not there`, with
   the time. The search goes on in that room, then in the likely rooms, then in the rest.
4. The place cannot be seen, because something is in the way: nothing is marked. The search goes on.
5. There is no memory: the likely rooms first, then the rest.

**Likely rooms change the order, never the end.** Each room gets a share from the catalogue's hint
for the kind; the planner may give one for a kind the catalogue does not have. The search still ends
with `not_found` only when all the floor was seen. An odd place costs time, not the find.

**Old memories.** Nothing is deleted by age. The page says when a thing was last seen. Of two
memories of one kind, the robot tries the newer first, unless the older is in the same room as it.

## 5. What you see

- Mission Control's map shows remembered things with their picture and "seen 2 hours ago". A thing
  that was not there on the last look is drawn faint.
- While it runs, the task says which it is doing: "I saw it by the window, looking there first", or
  "It is not there any more, searching the room".
- A thing can be named, and forgotten, by hand.

## 6. Steps

| Step | What | Files shared with the robotics lab |
| --- | --- | --- |
| M1 | A failing test, then the camera search gets the site's memory, coloured cubes included | `navcore/server.py` |
| M2 | Look at the remembered place first; mark `not there` | `navcore/seen.py`, `server.py` |
| M3 | The pose, its uncertainty and the size's source in the record; things seen in passing | `apps/perception` |
| M4 | The map and the task's words in Mission Control | |
| M5 | Likely rooms first | `navcore/seen.py` |

M1 waits for the lab's branch `map-fix` to be on main, and M3 for finding a thing by its words
(RFC-0061 S5). A shared file is changed by one session at a time, after asking.

## 7. How we know it helps

The rule is written here, before any run. Simulator only, the same world, start and model on both
sides, the free colour reader first.

- **The runs.** Five things asked for one after another, then the same five again: once with the
  memory and once with it switched off. Three layouts, so 30 goals a side.
- **A moved thing.** In each layout one of the five is moved between the rounds.
- **It helps** when the second round needs at most half the pictures and half the distance of the
  side without memory, with no fewer things found.
- **It is refused** by one false find, or by one moved thing that is found without the memory and
  not with it.
- **Likely rooms** (M5) are tried apart, in homes where 7 of 10 things are where one expects them
  and 3 are not. They stay only if the whole set needs less distance; the 3 are reported by
  themselves.

A drive that ends because the robot has no room to turn is reported as that. It is not repeated
until it passes.

## 8. Open questions

1. **How long is a sighting kept?** This text says: until it is looked for and not there, or
   forgotten by hand.
2. **Two alike.** Two red balls 0.1 m apart become one record at today's gate of 0.15 m. Accepted
   for now.
3. **Robots with different eyes.** A thing the camera robot remembers is offered to any robot at the
   site as a place to go to. Only a robot with a camera can check it. Not designed here.

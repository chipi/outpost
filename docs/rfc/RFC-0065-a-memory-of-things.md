# RFC-0065: A memory of things: what was seen, where, and whether it is still there

**Status:** Accepted 2026-12-30 (the operator: "close both plans and start building this"). Step
M1 is built: a camera search is told where the site last had what it looks for. M2, looking there
first, is built on a branch and not compared yet.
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
4. **The memory holds what a robot saw.** No simulator truth and no scene file reaches it
(ADR-0022).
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

What a camera sighting adds (where it was seen from, how sure that was) goes into the record's
`evidence`, which is JSON and keeps the last five. What must stay goes into a table of its own
(RFC-0066 section 11).

**Things seen in passing cost nothing more.** A question names several things so that lookalikes
compete for a name. Every one the model points at is a sighting for the memory. Only the goal's own
things can end the search.

## 4. How a search uses it

1. The robot has a memory of the thing: it drives to where it can see that place and looks.
2. The model names it there: the robot goes up to it and checks on arrival, as today. A thing the
   goal names and nobody listed is decided from about a metre first (RFC-0058 section 4, built
   2026-12-30 where the profile has `decide_m`).
3. The place is in clear view and two answers, from two different standing places, do not have it:
   the thing is marked `not there`, with the time. The search goes on in that room, then in the
   likely rooms, then in the rest. Two pictures from one place would repeat one mistake.
4. The place cannot be seen, because something is in the way: nothing is marked. The search goes on.
5. The robot cannot get to where it could look (no route, no room to turn, the drive failed):
   nothing is marked, and the search goes on. A failed drive is never `not there` and never ends the
   goal.
6. There is no memory: the likely rooms first, then the rest.

**In clear view** is the depth camera's answer; the map only picks where to stand, since it does not
know a bag put down there since. For the same frame as the picture, all of these hold:

- the place is inside the picture, with a margin for how unsure the position is plus the thing's
  size;
- it is within the distance at which the model has been shown to name such a thing;
- the depth measured there is at the place or behind it, not in front of it. No depth there counts
  as
  not clear.

**One remembered place gets few tries:** two standing places, and a third only when one of them had
no clear view. The robot's own recoveries (back out, turn, try again) run inside a drive; the search
sees one answer after they are used up and adds no tries of its own.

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
- A thing can be named, and forgotten, by hand (RFC-0066 step T1).

## 6. Steps

| Step | What | Files shared with the robotics lab |
| --- | --- | --- |
| M1 | A failing test, then the camera search gets the site's memory, coloured cubes included | `navcore/server.py` |
| M2 | Look at the remembered place first; mark `not there` | `navcore/seen.py`, `server.py` |
| M3 | The pose, its uncertainty and the size's source in the record; things seen in passing | `apps/perception` |
| M4 | The map and the task's words in Mission Control | |
| M5 | Likely rooms first | `navcore/seen.py` |

**M1, built 2026-12-30.** `navcore.server.places_of` takes the site's objects of the goal's own
kinds,
the coloured cubes and things outside `kinds.json` included. The run's log has them (`remembered`)
and
no robot drives differently. They are kept apart from the search's own map, where a confirmed object
counts as found. The table in section 1 is as it was before this step.

M3 waits for finding a thing by its words
(RFC-0061 S5). A shared file is changed by one session at a time, after asking.

## 7. How we know it helps

The rule is written here, before any run. Simulator only, the same world, start and model on both
sides, the free colour reader first.

- **The runs.** Five things asked for one after another, then the same five again: once with the
  memory and once with it switched off. Three layouts. Every goal has its own fixed start pose, the
  same on both sides, so one difference does not shift all that follows.
- **What counts.** Only the second round can differ: 15 goals a side, in 3 layouts, which is said
  beside the result. In each layout one of the five is moved between the rounds, so 12 stayed and 3
  moved, and the two are judged apart.
- **It helps** when the 12 that stayed need at most half the pictures and half the distance of the
  side without memory, with no fewer things found.
- **A moved thing** may cost one remembered place more: the drive to it and its looks. More than
  that
  fails it.
- **It is refused** by a false find at a remembered place, by more false finds than the side without
  memory, or by one moved thing found without the memory and not with it.
- **No result:** a run with a real-time factor under 0.95, or a gap over 1 s in the true positions.
  It is run again. The sides alternate, in an order written down before the first run.
- **First a trial** in one layout, which does not count. All of it waits until the robot can back
  out
  of a tight place, or having no room to turn would decide much of it.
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
3. **Seen often, from one place, and then never again.** Looking forgets a thing seen fewer than
   three times, or a sure one. One seen three times from a single place is neither: it stays listed
   as not sure until the robot goes to look, and then it is found or dropped (RFC-0058 section 4).
   Whether later views without it should also count against it is open.
   Compared before and after on 2026-12-30: one home, four starts, three boxes, a colour stand-in for
   the vision model. Both sides found 12 of 12 with no false "reached"; one box was listed twice
   before and none after. After was slower from all four starts, 979 s and 1153 s together. Start
   3's 105 s began with a look where a table leg hid the box; 23 s of start 4 are unexplained. The
   cost of the rule is not shown to be zero: if the next comparison is slower again, look at that
   first.
4. **Robots with different eyes.** A thing the camera robot remembers is offered to any robot at the
   site as a place to go to. Only a robot with a camera can check it. Not designed here.

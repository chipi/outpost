# RFC-0066: What things are: knowledge that grows, for the memory and the worlds

**Status:** Proposed 2026-12-30. Nothing is built.
**Date:** 2026-12-30
**Reviewed** by the robotics lab on 2026-12-30, against the code that reads `kinds.json`; its points
are in sections 2 to 7.
**Follows:** [RFC-0016](RFC-0016-objects-and-semantic-map.md) (the kinds catalogue),
[RFC-0061](RFC-0061-say-it-and-the-robot-works-it-out.md) step S5 (any object, by its words),
[RFC-0063](RFC-0063-worlds-and-the-shared-harness.md) (worlds),
[RFC-0065](RFC-0065-a-memory-of-things.md) (where a thing was seen).

## 1. The problem

RFC-0065 remembers where a thing was seen. This text is about what the thing is.

Today that is a file, `libs/worldmodel/src/worldmodel/kinds.json`: 33 kinds, each fixed or movable,
with the rooms it is usually in. It changes only with the code. Counted on 2026-12-30:

- of the 50 things a world can hold (`libs/worlds`, `catalogue.py`), 32 are not in it: the mug, the
  book, the ball, the table, the tree;
- the coloured cubes the camera robot searches for are not in it either;
- a thing asked for by name ("the red ball") has a name and nothing else;
- a camera search reads none of it.

The operator, 2026-12-30: go beyond the file, take in new things on the fly, and take in the worlds,
since they bring new things too.

## 2. The idea

One **book of things** for an installation. The file becomes its first pages. An entry is a kind of
thing, and it is a list of facts, each with where it came from.

| Fact | Example: mug |
| --- | --- |
| Names | mug, cup |
| What sort of thing | a container, a kitchen thing |
| Fixed or moved | is moved |
| Usual rooms | kitchen, office, living room |
| Usually on or in | a table, a counter, a shelf |
| Usual size | 8 to 12 cm |
| One of a place, or many (`unique`) | many |
| Good to tell a position by (`landmark`) | no |

The last two are in the file today. `unique` decides how near two sightings must be to be one thing,
and `landmark` what the position may be told by. So they come from the shipped catalogue or a
person only, as "fixed" does. A guessed "one of a place"
could turn two mugs into one.

What belongs to one thing and not to its kind stays with the memory (RFC-0065): its colour, the name
a person gave it, its room, what it was on or next to when it was seen.

**Four sources, and the stronger wins:** a person; the shipped catalogue; what the robots saw; a
language model's guess. A weaker source never replaces a stronger one. Both are kept, so a page can
show them. A guess is always shown as a guess.

## 3. How it grows on the fly

1. **A new name turns up:** somebody asks for it, or a model names it in a picture.
2. **The book is asked first,** by every name it has.
3. **If it is not there, a language model is asked once for the facts of the table,** in the
   background. Its answer is a fixed form; anything outside it is dropped. The search does not wait
   and does not fail when there is no model.
4. **The entry is kept.** The next search has it, and no kind is asked about twice.
5. **Seeing adds to it.** A thing confirmed in the kitchen on three days is a kitchen thing here,
   whatever the guess was. Only finds in real rooms of that site count, for that site.
6. **A person corrects it** in Mission Control, and that stays.

**Two names for one thing** are the likely mistake (mug, cup, coffee mug). A model may propose that
two entries are one. A person joins them; the program does not do it alone, and joining can be
undone.
Until then the other name may only help the search. The robot asked for a cup that sees a mug says
"I
found a mug; you asked for a cup", and the goal is not `reached` by it.

## 4. The worlds

A world needs a thing's shape. The robot needs its meaning. Today they are two lists that do not
know
each other. They become two halves of one entry, joined by the kind.

- **The shipped things:** the 32 get their meaning, and a test fails when a thing has a shape and no
  meaning.
- **A new thing in a world:** when the designer model makes a thing that is not there yet (RFC-0063
  plans this; it is not built), it gives the facts with the shape. The person accepts both at once.
- **The other way:** a kind the robots met and the worlds lack is offered to the designer as a thing
  worth making, so practice worlds follow what is met in real rooms.

**What must never pass from a world to a robot** (ADR-0022): that this world has such a thing, how
many, where, or in which colour. So a robot is given the whole book, never "the things of this
world",
and an entry that came with a world does not say which world. Knowing what a mug is, is knowledge.
Knowing that there is one here is the answer to the test. In a comparison both sides get the same
book, fixed before the first run: finds in one run must not help the next one.

Three more rules keep it so:

- **Which entries a robot gets depends on the goal's words alone,** never on the world. A choice
made
  by the world would itself tell what is there.
- **Usual rooms are written without the world's layout.** The model that placed a thing would else
  pass its place on as "usual". A robot is not scored in the world that brought the entry.
- **Each run records the book's checksum and the entries it was given,** so that "the same book on
  both sides" can be checked afterwards.

## 5. What it may decide

| Used for | Rule |
| --- | --- |
| The order in which rooms are searched | Yes. It never ends a search and strikes out no room. Under a time limit a wrong first room can still use up the time: K4 measures how often |
| Understanding a request ("the cup", "something to sit on") | Yes. The answer says which thing was taken |
| How soon a remembered place is doubted | Yes: a mug's sooner than a fridge's |
| Correcting the position; whether two sightings are one thing | Only by what the shipped catalogue or a person says, as today. Never by a guess |
| Where a thing is placed, how near the robot goes | No. The size for that is the profile's, as today. The usual size does not replace it without its own before and after |
| Obstacles, distances to keep, stops | No. That is measured |
| Whether a thing was found | No. Only a picture of this run says so, and only by the name asked for or one a person joined to it |

## 6. Where it lives

Mission Control keeps the book beside the sites' objects: it already has the sites, the planner and
the page. The navigator is handed the entries it needs with the goal, as it is handed the map, and
reads no store. A goal with no entries means `load_kinds()` as today, unchanged. The navigator's
contract gets a new version for them. `navcore/payload.py` is a path of its own (the duck's objects,
and its check that a kind exists) and gets its own test. The Workshop reads and offers entries over
the API. A robot's profile still says what
its own eyes can tell apart; the book says nothing of a robot.

## 7. Steps

| Step | What | Proved by |
| --- | --- | --- |
| K1 | The book with its sources, filled from `kinds.json`; the 32 missing things and the cubes added; the test that shape and meaning go together | old behaviour unchanged; the test fails with an entry taken out |
| K2 | A new name gets its entry from a language model, in the background | 30 things nobody wrote down, against answers a person wrote before; what is wrong is listed |
| K3 | The planner reads the book: "the cup", "something to sit on" | new sentences in the request bench, and none of the old ones worse |
| K4 | Likely rooms first (this is M5 of RFC-0065, with the book in place of the file) | before and after, by RFC-0065 section 7 |
| K5 | The page: what the robot knows of a thing, from where, and correcting it | a mockup first |
| K6 | New things of a world bring their meaning; kinds met by robots are offered to the designer | with RFC-0063's new catalogue entries |

K1 is first: everything else needs it. It comes after the memory can tell whether two sightings are
one thing: a description of the wrong thing is worse than none. The robotics lab would also keep it
behind the three-box test; the operator decides.

## 8. Cost

One small question to a language model for each new kind, once per installation. The planner's model
cost about 0.00013 dollars a call when it was measured. A free local model is tried first in K2.

## 9. Not covered

Photographs or sounds in the book. What a thing is worth, whom it belongs to, whether it is
dangerous.
Learning to recognise a new thing by training: this is about knowing, not seeing. Two installations
sharing a book.

# Product

<!-- impeccable:product-schema 1 -->

This is the product record for the design work on the lab's pages. The lab's own rules are in
[`AGENTS.md`](AGENTS.md) (its core model is ground truth here), the design decisions in
[`docs/uxs/`](docs/uxs/), and the design system as built in [`DESIGN.md`](DESIGN.md).

## Platform

web

## Users

- **The operator**, the one person who runs the lab: drives robots, reads runs, trains and
  evaluates controllers. Every page is designed for this user first.
- **Outside readers** of the public docs site (<https://chipi.github.io/outpost/>): they read the
  documentation only, not the apps.

## Product Purpose

A simulator-first lab for robot autonomy. A robot comes from a library, described by its
profile; it is driven in a simulator first and on the real robot last. Every run is recorded,
replayed and judged against the simulator's truth. Success is a navigator that a run shows to be
right, with the evidence for it, before the real robot moves.

## Positioning

Every number on a page comes from a recorded run or a rule over it, and the page says which
(the provenance footer's Real, Derived, Not shown, Example). The navigator sees only what a real
robot gives it; the pages, as the evaluator, may show the truth beside it.

## Operating Context

- **Where:** at a desk on a big screen (the main place); on a phone or a tablet next to the robot
  (STOP, a goal, a glance at a run); remotely, over the tailnet, from another machine or the phone.
- **The apps:** Mission Control operates the robots (a robot, an environment, a world, a goal,
  STOP); the Observatory records, replays and analyses every run (the run view, the watch page,
  the debrief); the Workshop is the bench for sensors and parts.
- **Agents** operate the lab too, through Mission Control's and the Observatory's MCP servers and
  HTTP APIs, under the operator's rules; the pages are not designed for them.
- **The robots:** a LEGO NXT and a LEGO EV3 in MuJoCo, Pollen's Microduck in Pollen's simulator,
  each also real. Robot hardware is the operator's alone.

## Capabilities and Constraints

- Static pages served by each app's own Python server (standard library first); no front-end
  framework, no build step; three.js for the 3D and plan views.
- A robot's values come only from its profile (AGENTS.md rule 1); a page never invents one.
- A document says whether what it describes is built (AGENTS.md rule 4); so does a page, through
  its footer.
- The product names (Observatory, Mission Control, Workshop) live in one file,
  `libs/web/brand.js`, to be renamed there.

## Evidence on Hand

- Real runs: the data folder (`/work/robotics-lab/data/runs`, about 2.6 GB: the duck, the NXT and
  the EV3), each with what produced it; the test fixtures under `apps/observatory/tests/fixtures`.
- No users other than the operator, and no testimonials, customers or benchmarks: none may be
  invented.

## Product Principles

1. Simulator first: nothing reaches a real robot that has not run in a simulator.
2. Evidence before claims: a sentence or a number on a page links to the record it came from.
3. One core path: tests, challenges and comparisons use the same bring-up and navigator as
   Mission Control.
4. Built and decided are kept apart, in documents and on pages.

## Accessibility & Inclusion

- A status is never colour alone: a glyph and a word with it (ADR-0021, `libs/web/status.js`).
- Text contrast 4.5:1 and controls 3:1 on every surface, both themes, held by
  `libs/web/tests/test_tokens.py`; data colours stay apart under deutan and protan simulation.
- Reduced motion is honoured (`libs/web/motion.js`).

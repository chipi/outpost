# PRD-010: training projects, from a problem to a conclusion

**Status:** Proposed, 2026-12-27. The operator agreed the direction and the split between the apps
on 2026-12-27; this text is under review. Nothing here is built.

- **Surfaces**: the Workshop (projects), Mission Control (the go, the winner on a robot), the
  Observatory (the evidence)
- **Design**: [RFC-0059](../rfc/RFC-0059-training-projects.md)
- **Extends**: [PRD-005](PRD-005-training-and-evaluation.md) (requests, evaluation, promotion) and
  [PRD-007](PRD-007-workshop.md) (the Workshop, which owns sensors, datasets and the model tools
  today)
- **Mockup**: <https://claude.ai/artifact/MfEnV142vcNAzSrk5M91xE>

## Summary

A training is one attempt at fixing a problem. Today the lab can run one safely and show its curves,
and nothing says why it was run, what it was compared with or what was decided. A training project
holds that: the problem, the goal, every attempt with its one change, the scores, and a conclusion.

## Background

- **The operator, 2026-12-27:** "there should be a goal statement. Why are we doing trainings? We're
  trying to fix a problem, make something better, so we have multiple runs until we reach a
  conclusion. We have a way to score and compare things, and then we choose a winner, and then we
  bring this to some kind of production". And of the apps: the Observatory for evidence, Mission
  Control for robots, the Workshop for the plans and the rest.
- **The duck's trainings** of November 2026 are the worked example. Seven were compared with the
  rules of that date on the same 40 hard scenes and none met the goal. The reasons are spread over
  two repositories.

## Goals

1. Anyone can open a project and read, on one page, why it exists, what was tried and how it ended.
2. A person can go from a problem to a launched attempt without a terminal, on a machine the lab can
   start.
3. A winner is chosen by a rule written before the results, on scenes kept aside for it.
4. "None good enough" is a normal ending, and what was learned stays findable.
5. The same page serves robot policies and vision models.

## Non-goals

- Launching many variants without a person (a sweep).
- A real robot. A learned model stays in the simulator (ADR-0028 decision 6).
- Replacing the evaluation project's own statistics and pre-registrations.
- Any machine-specific training code: where a job runs stays a trainer entry (RFC-0057).

## Who it is for

- **The operator** decides: writes the goal, gives each go, concludes.
- **An agent** prepares: proposes attempts, links scores, drafts a conclusion. It decides nothing.
- **Someone else with this lab** brings their own machine, problem and models.

## Requirements

### FR1: Projects

- **FR1.1** A project has a title, a problem, a kind (`policy` or `vision`), a goal, a baseline and
  its test sets.
- **FR1.2** The goal names one main measure, the limits no attempt may break, and the **decision
  rule**: which test, how many runs per scene, and how many candidates a deciding set may serve.
- **FR1.3** The goal locks at the first launch, or earlier by hand. A later change is added
  with its date and reason, and the old text stays visible.
- **FR1.4** The baseline names what is used today **and the version of the software it ran on**.
  When that version changes, the page says which scores can no longer be compared.
- **FR1.5** A project ends as `winner`, `none_good_enough` or `stopped`, with a reason and what was
  learned. Concluding is the operator's; an agent may draft it.

### FR2: Attempts

- **FR2.1** An attempt names its parent, its one change and what it is expected to do.
- **FR2.2** The page shows every difference between an attempt's job and its parent's, and marks
  more than one.
- **FR2.3** Failed and stopped attempts stay in the list with the reason.
- **FR2.4** An attempt can be run again from its recipe, with the same or another seed.

### FR3: Launching

- **FR3.1** Launch shows what will run, where, for how long at most, and what it costs if anything.
- **FR3.2** The go is given on Mission Control's own approval screen, opened with the job filled in,
  and the person returns to the project. The Workshop never holds an approver token.
- **FR3.3** Every launch runs contained (ADR-0045), on whichever trainer entry the person chose.
- **FR3.4** The project shows the job waiting, running, failed or done, says when an approval
  has expired, and shows how long a stop can take.
- **FR3.5** On a machine the lab cannot start (a `manual` trainer), the button says so: it records
  the request and shows what to give the machine's owner. No project, page or recipe names a
  particular machine: machines are entries in the installation file and can be swapped.
- **FR3.6** The result is fetched by a second approval. Importing it is one command at first.

### FR4: Scores and choosing

- **FR4.1** Each test set has one role: picking a checkpoint inside an attempt, comparing attempts,
  holding what already works, or deciding at the end.
- **FR4.2** The deciding set shares no scene with the other sets or with training, and the page
  counts how often it has been read; once read it is spent, unless the goal said beforehand how many
  candidates it serves. Training never uses its scenes.
- **FR4.3** Attempts and baseline are scored on the same version of the software.
- **FR4.4** A result says whether **this model** is better than the baseline: "better", "worse" or
  "not shown", with its counts. "Not shown" is never written as "equal". A claim about the change
  itself says how many training seeds it rests on.
- **FR4.5** An attempt over a limit is out, whatever its main score. A limit is counted against the
  baseline over the same scenes and repeats, and what already works may not get worse.
- **FR4.6** Training curves are shown and never choose between attempts.
- **FR4.7** Before a deciding set is played, the page says how large a gain it can show.

### FR5: Using a winner

- **FR5.1** A policy winner goes to a simulated robot through Mission Control's promotion record
  (PRD-005 FR6), which links back to the project.
- **FR5.2** The version before it can be made current again in one step.
- **FR5.3** A vision winner, named by its checksum, becomes a proposed setting of the camera
  (PRD-007 FR7 and FR11), accepted by the operator with the earlier one kept. On a robot it goes
  through the profile, as FR5.1. It follows in its own RFC.

### FR6: Agents

- **FR6.1** An agent can read everything in a project, and draft an attempt or a conclusion.
- **FR6.2** An agent is not given what it takes to lock or change a goal, give a go, or conclude.
  The Workshop's MCP server reads only. An agent with a shell on the operator's account is not
  stopped by this, the same limit as the import key (RFC-0057).

## How we know it works

| Check | Done when |
| --- | --- |
| The duck's history is on one page | the seven attempts, their scores and the conclusion match the evaluation project's records |
| One policy project, start to end | goal, two attempts launched from the page, scored, and concluded |
| Going back | a simulated robot runs a chosen model, then its earlier version |
| One vision project (its own RFC, after P4) | two detectors scored on one frozen set, and concluded |
| Someone else's machine | an attempt runs on a second trainer entry with no code change |

## Open questions

None blocks the design. The numbers inside a decision rule are set per project.

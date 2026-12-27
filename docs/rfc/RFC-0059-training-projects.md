# RFC-0059: Training projects: why we train, what we tried, and which one won

**Status:** Proposed, 2026-12-27. Nothing here is built.
**From:** the operator, 2026-12-27: "there should be a goal statement. Why are we doing trainings?
We're trying to fix a problem, make something better, so we have multiple runs until we reach a
conclusion. We have a way to score and compare things, and then we choose a winner", and that the
Workshop's second role is to be the place where trainings are organised, launched and read.
**Builds on:** [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md) (the learning lifecycle),
[ADR-0038](../adr/ADR-0038-apps-on-one-platform.md) (one writer for each kind of state),
[ADR-0045](../adr/ADR-0045-training-runs-contained.md) (training runs contained),
[RFC-0051](RFC-0051-before-and-after.md) (two evaluations compared),
[RFC-0056](RFC-0056-the-workshops-dataset-and-score.md) (Label and Score),
[RFC-0057](RFC-0057-where-training-runs-trainers-as-plug-ins.md) (trainers).

## Summary

A **training project** says what is wrong, what would count as better, and what is used today. It
holds every attempt, the one thing each changed, its scores on the same tests, and how it ended: a
winner, or none good enough, with what was learned. The Workshop owns it. Mission Control still
gives every go and is still the only app that changes a robot. The Observatory still shows the
evidence.

## 1. What exists, and what is missing

| Part | Today |
| --- | --- |
| Run a training, contained, and import its result | built; one tiny job has gone through it |
| A run's page with its curves | built (the Observatory) |
| Score a robot policy on a set of scenes, compare two | built (`outpost-runner evaluation`, RFC-0051); not linked to a training |
| Goals, hypotheses, rounds and statistics for the duck | kept in a private evaluation project with its own tool, by hand; no page of the lab shows them |
| Label pictures | built (the Workshop) |
| Score vision models | designed (RFC-0056 W1d), not built |
| Why a training was run, which belong together, what was concluded | **no place in the lab** |
| Putting a winner on a robot with a record of the choice | designed (PRD-005 FR6), not built |

**The duck's history shows the need.** Seven trainings were tested between 2026-11-26 and
2026-11-29. On the harder scenes today's rules reached 23 of 40 goals; the best training reached 21,
and none met the goal. M2b changed two things at once and fell to 10 of 40, so its loss could not be
assigned; M2e and M2f were trained to separate them. The useful conclusion was about something else:
all 17 of the rules' failures were the navigator's, so better training could not show its value yet.
That took several documents in two repositories to find again.

## 2. A project

| Field | Meaning |
| --- | --- |
| `title`, `problem` | what goes wrong, in a sentence or two, with links to runs that show it |
| `kind` | `policy` or `vision` |
| `goal` | one main measure, its direction and target; the limits no attempt may break |
| `baseline` | what is used today: the rules, a model by its sha256, or a remote model |
| `choose_on` | the test set used to pick among attempts |
| `decide_on` | a different test set, used once the best is chosen |
| `attempts` | in order: section 3 |
| `conclusion` | `winner`, `none_good_enough` or `stopped`, the reason, what was learned, by whom |

**The goal is fixed by the first launch.** Later it changes only by a dated amendment that keeps the
old text and says why. The project page shows the amendment beside the goal, since a goal changed
after a result was read is a weaker claim.

**`choose_on` and `decide_on` may not share an item.** The best of many attempts is partly luck on
the set it was picked on. The page counts how often `decide_on` has been read, because each reading
makes the next one worth less.

## 3. An attempt

An attempt names its **parent** (the baseline or an earlier attempt), the **one change**, and what
it is expected to do. It then holds references, never copies: the job id, the training run, the
model's sha256, the evaluation ids.

- **One change** is a rule the page helps with, not a lock: it shows the difference between the two
  jobs (commit, arguments, inputs, seed) and marks an attempt that changed more than one.
- **The recipe is the job**: a repository, a commit, arguments, inputs by checksum. "Train this
  again" makes a new attempt from it. The same recipe with another seed is a repeat, and the page
  shows the spread between repeats, since two attempts closer than that spread are not separated.
- **A failed or stopped attempt stays** in the list with its reason.

## 4. Choosing

1. **Curves do not choose.** They say whether learning happened.
2. **All attempts are scored on `choose_on`**, with the same settings. An attempt that breaks a limit
   is out whatever its main score.
3. **The best goes to `decide_on` against the baseline**, item by item.
4. **The page says what the numbers support**: "better", "worse" or "not shown", with the counts.
   Never "equal" for "not shown".
5. **The operator concludes.** An agent may propose a conclusion and never record one.

| Kind | Scored by | State |
| --- | --- | --- |
| Policy | an evaluation of the runner, read through the Observatory's API | built, not linked |
| Vision | the Workshop's Score, on a frozen dataset | not built; RFC-0056 section 3 says its score is not a bench and promotes nothing. A vision project's `decide_on` needs a frozen, blind-labelled set; until that exists a vision project can end only in `none_good_enough` or `stopped` |

## 5. Who owns what

This changes ADR-0028 decision 7 ("No third app") and RFC-0031's option A. ADR-0038 decision 7
already allows it: an app is given a feature by owning a kind of state.

| App | Owns | Does not |
| --- | --- | --- |
| **Workshop** | projects: goal, attempts, conclusion; datasets | give a go, change a robot, STOP |
| **Mission Control** | the go for a job (the approval, as now), the record that a winner was put on a robot, the robot's profile versions | hold the project |
| **Observatory** | training runs, evaluations and comparisons, read only | judge, or write to a project |
| **Trainer service** | the job while it runs | know what a project is |

**One screen, one authority.** The operator presses Launch in the Workshop, reads what will run and
approves it there. The page sends that approval to Mission Control's own route with the operator's
approver token; Mission Control records it and makes the one-use approval. The Workshop's server
never holds the token, and an agent's token cannot give the go, as now.

**Using a winner** opens Mission Control with the model and the comparison filled in. A model runs in
the simulator only (ADR-0028 decision 6).

## 6. Storage and API

`<state>/workshop/projects/<id>/events.jsonl`: one event per change, appended and never rewritten;
the project is what the events add up to. Routes under the Workshop's API: list, read, create, add
an attempt, attach an evaluation, amend the goal, conclude. The same content is available to an
agent as MCP tools, read only except proposing an attempt or a conclusion.

## 7. Build order

| Step | What | Proof |
| --- | --- | --- |
| P1 | Projects and attempts, read and written by hand; the page; the duck's history entered as the first project | the seven attempts and their conclusion on one page |
| P2 | Launch from the project: the job, the go through Mission Control, state, fetch, import | one contained job launched and imported from the page |
| P3 | Scores: evaluations linked to an attempt, the table, the limits, "better / worse / not shown" | one policy project scored end to end |
| P4 | The conclusion, and the winner's record in Mission Control (PRD-005 FR6) | a simulator robot runs a chosen model, and the earlier version is made current again |
| P5 | Vision: Score (W1d) and a frozen set | one vision project with two detectors in one table |

## 8. Not in this RFC

- Launching many variants by itself (a sweep). Each attempt is one decision and one go.
- Replacing the private evaluation project: its statistics stay there (question 2).
- A real robot.

## 9. Questions for the operator

1. **Do projects live in the Workshop, with the approval recorded by Mission Control?**
   Recommendation: yes, as section 5.
2. **The duck's existing records.** Link to the private evaluation project and enter only its
   results, or move its goals here? Recommendation: link. Its tool does statistics this lab should
   not copy, and it is private.
3. **P1 before vision scoring?** Recommendation: yes. Without a project a score has nowhere to go.

## 10. Not verified

- That the Workshop's server can reach Mission Control's approval route from the page in the deployed
  one-origin set-up. The route refuses a cross-site call, and this has not been tried.
- That the runner's evaluations can score a learned model named by its sha256 without a change.
- The page on a phone, beyond the mockup.

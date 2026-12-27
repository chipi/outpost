# RFC-0059: Training projects: why we train, what we tried, and which one won

**Status:** Proposed, revision 2, 2026-12-27. Nothing here is built. The operator agreed the split
between the apps on 2026-12-27 and asked for the reviews below before any build.
**Product document:** [PRD-010](../prd/PRD-010-training-projects.md).
**Reviews of revision 1:** the robotics lab's session and an independent reviewer, both 2026-12-27;
section 12 says what each changed.
**Builds on:** [ADR-0028](../adr/ADR-0028-the-learning-lifecycle.md),
[ADR-0038](../adr/ADR-0038-apps-on-one-platform.md),
[ADR-0045](../adr/ADR-0045-training-runs-contained.md),
[RFC-0051](RFC-0051-before-and-after.md), [RFC-0056](RFC-0056-the-workshops-dataset-and-score.md),
[RFC-0057](RFC-0057-where-training-runs-trainers-as-plug-ins.md).

## Summary

A **training project** says what is wrong, what would prove it better, and what is used today. It
holds every attempt, its one change, its scores, and how it ended: a winner, or none good enough,
with what was learned. The Workshop owns it. Mission Control gives every go and is the only app that
changes a robot. The Observatory shows the evidence.

## 1. What exists, and what is missing

| Part | Today |
| --- | --- |
| Run a training contained on this machine, and import its result | built; one tiny job has gone through it, with commands typed by hand at four points |
| A training's page with its curves | built (the Observatory) |
| Score a robot on a dataset, compare two evaluations | built (`outpost-runner evaluation`, RFC-0051); it cannot yet take a trained model without the four changes of section 7 |
| The duck's goals, rounds and statistics | in a private evaluation project, by hand; no page of the lab shows them |
| Label pictures | built (the Workshop) |
| Score vision models | designed (RFC-0056, W1d), not built |
| Why a training was run, which belong together, what was concluded | **no place in the lab** |
| A winner put on a robot, with a record of the choice | designed (PRD-005 FR6), not built |

**The duck's history is the worked example.** Seven trainings were compared with the rules on the
same 40 hard scenes, 2026-11-26 to 2026-11-30. The rules of that date reached 23. The best training
reached 21, with 2 collisions, and none met the goal. M2b changed two things at once, so its loss
could not be assigned, and two more trainings were needed to separate them. Each of the rules' 17
failures was placed in the navigator (one run per scene), which limits what a better controller can
show; it does not hide it, since the best training passed 6 scenes the rules failed and failed 8 they
passed. The navigator has changed since, so none of these scores says how a training would do on it
now.

## 2. A project

| Field | Meaning |
| --- | --- |
| `title`, `problem` | what goes wrong, with links to runs that show it |
| `kind`, `robot`, `environment` | `policy` or `vision`; a policy names the robot and the environment it is for |
| `baseline` | what is used today: the rules, or a model by its sha256, **and the repository commit it was scored at** |
| `goal` | one main measure and its direction; the limits no attempt may break; the **decision rule** (section 4) |
| `sets` | the test sets, each with one role (section 4) |
| `attempts` | section 3 |
| `conclusion` | `winner`, `none_good_enough` or `stopped`, the reason, what was learned, who and when |

**The goal locks at the first launch**, and its sha256 is written into the note of every request made
from the project, so Mission Control's own ledger holds an independent copy of which goal was in
force. A later change is a dated amendment that keeps the old text and is shown beside the goal.

**When the baseline's commit is no longer the one in use**, the page says so, and scores from
different commits are never put in one verdict. They can be shown, marked.

## 3. An attempt

An attempt names its **parent**, the **one change** and what it is expected to do. It then holds
references and never copies: Mission Control's request id, the job id, the training run, the model's
sha256, the evaluation ids. A job's state is read from Mission Control and not stored.

- **One change** is helped, not enforced. The page lists every difference from the parent's job:
  commit, arguments, inputs, seed, and **which checkpoint was picked**, and marks more than one.
- **The recipe is the job**: repository, commit, arguments, inputs by checksum. "Train this again"
  makes a new attempt from it; another seed makes a repeat, whose spread is shown.
- **A failed or stopped attempt stays** in the list with its reason.

## 4. Choosing

### 4.1 Each set has one role

| Role | Question it answers | The duck's |
| --- | --- | --- |
| `select_on` | which checkpoint inside this attempt | `avoidance_val` |
| `choose_on` | which attempt is most promising | `avoidance_v2` |
| `must_hold` | does what already works still work | `avoidance_v1` |
| `decide_on` | is the chosen one better than the baseline | **it never had one** |

No set shares a scene with another or with the training scenes. In a simulator new scenes are made
from new seeds, so a `decide_on` set costs run time and does not take scenes from the others.

### 4.2 The decision rule, written before the first launch

- **The test.** Attempt and baseline play the same scenes at the same commit, each scene several
  times. The unit is the scene: the difference in its share of passes. The test is an exact paired
  sign-flip test, two-sided, at 0.05.
- **Several attempts.** On `choose_on` the readings are corrected for the number of attempts (Holm).
  On `decide_on` one attempt faces the baseline, once.
- **The size.** The project says how many scenes and repeats, and the page says beforehand what such
  a set can show. With 40 scenes and one run each, an attempt has to win about seven scenes more than
  it loses. A smaller gain exists and will read "not shown".
- **A second reading.** Once a `decide_on` set has been read for a candidate it is spent. It becomes
  a `choose_on` set, and the next candidate needs a new one. The page enforces this.

### 4.3 The order

1. Curves show whether learning happened. They may shortlist checkpoints by a rule written first;
   `select_on` picks one. They never choose between attempts.
2. An attempt that breaks a limit, or loses on `must_hold`, is out whatever its main score.
3. The best on `choose_on` goes to `decide_on`.
4. A reading says "better", "worse" or "not shown", with counts. "Not shown" is never "equal".
5. The operator concludes. An agent may draft it.

## 5. Who owns what

| App | Owns | Does not |
| --- | --- | --- |
| **Workshop** | projects and datasets, in `<state>/workshop/`, which its container already mounts | give a go, change a robot, hold an approver token or a key |
| **Mission Control** | the request ledger, the go, the record that a winner is on a robot, profile versions | hold the project |
| **Observatory** | training runs, evaluations and comparisons, read only | judge, or write to a project |
| **Trainer service** | the job while it runs | know what a project is |

This amends ADR-0028 decision 7 (the Workshop gains projects) and keeps ADR-0038.

**Who may write.** Creating a project, adding an attempt and drafting a conclusion need nothing more
than the Workshop's other writes do. Locking or amending a goal and concluding always need the
Workshop's own token, on this machine too. That stops an accident and an agent that was not given the
token. It does not stop a process running as the operator, the same limit as the import key
(RFC-0057). A winner reaches a robot only through Mission Control's record under the operator's named
token, whatever the Workshop says.

**Agents.** The Workshop's MCP server stays read only (the operator, 2026-12-23) and gains reads of
projects. An agent proposes through the page's API, marked as a proposal.

## 6. Launching

### 6.1 The steps

1. The attempt's page builds the job and records it with Mission Control as a request.
2. **Launch opens Mission Control's approval screen.** It shows Mission Control's stored job, never
   the Workshop's text about it. The operator approves there and returns.
3. The trainer service collects the approved job and runs it, contained.
4. The project shows its state from Mission Control. When it is done, a second approval brings the
   result back.

### 6.2 How the go reaches the trainer

Today Mission Control shows the approval once and a person types it into `outpost-train submit`.
Mission Control never calls the trainer service (RFC-0057 step 5).

| Option | For | Against |
| --- | --- | --- |
| A. The browser carries it | no new server link | the service is on loopback; a phone cannot reach it |
| B. The Workshop's server carries it | simple | the Workshop then holds the service's token and every go |
| **C. The trainer service collects it** | no app gains a credential for a trainer; works for a machine nothing can connect to | Mission Control keeps an approval until it is collected; a new route |

**Recommendation: C.** The service asks Mission Control for approved work for its own entries, over
a route with its own token scope that can do nothing else. The approval stays what it is: signed, one
use, for one job and one action, with an expiry. Mission Control deletes it when it is collected or
expires. The service checks it exactly as now.

### 6.3 What Launch reaches

| Trainer kind | Launch |
| --- | --- |
| `local` | runs it; CPU only until GPU access is built |
| `ssh` | the same, once the ssh adapter exists |
| `manual` (the DGX today) | **records the request and shows what to give the machine's owner.** Nothing starts from the page, and the button says "Record request" |

### 6.4 Import

The import stays behind its own key. The second approval covers fetch only at first, and the page then
shows the one command to run. Import from the page is question 1.

### 6.5 The approval's safety

All apps share one origin, so a script on any page can read what another page stores. Mission Control
keeps the token it is given in the browser's storage today. Opening its own screen is therefore not
enough alone:

- an **approver** token is never stored in the browser: it is asked for on the approval screen and
  kept in that page's memory only;
- project text is always written as text and never as markup, and the Workshop's pages get a content
  security policy that allows no inline script;
- the Observatory's `/control/` mount passes on `Origin` and `Sec-Fetch-Site`, which it drops today,
  so that Mission Control's cross-site check works through it.

A script that already runs inside this origin can still act on an open approval screen. Only a
separate origin for approvals would stop that; it is not proposed here.

## 7. Scoring a trained model

`outpost-runner evaluation run` reaches a learned model through a stored profile version that names
it. Four changes make that usable from a project:

1. A dataset item can set `depth_impairment`, as the duck's tests did.
2. The evaluation's private installation carries the model file as it carries the profile version.
3. `evaluation compare` names the model on each side.
4. The duck's sets exist as runner datasets, and a new `decide_on` set is generated.

The test of section 4.2 is added to `evaluation compare`, in the standard library, and checked against
results the evaluation project has already computed. **Who runs an evaluation:** the operator or an
agent, by the runner's command under the simulator's lock; the project shows the exact command and
links the result. A page that starts evaluations is not in this RFC.

**Vision.** The Workshop's Score is not a bench and promotes nothing (RFC-0056 section 3). A vision
project can name a winner only on a frozen, blind-labelled `decide_on` set with its rule written
first, which is the detection bench RFC-0056 leaves unbuilt.

## 8. Storage and API

`<state>/workshop/projects/<id>/events.jsonl`: one event per change, appended, each carrying the
sha256 of the one before; the project is what they add up to. Routes: list, read, create, add an
attempt, attach a reference, lock or amend the goal, draft, conclude.

## 9. Build order

Each step is reviewed, green and on `main` before the next.

| Step | What | Proof |
| --- | --- | --- |
| P1 | Projects and attempts: create, read, write, conclude; the page; the duck's history as the first project; links to Mission Control's requests | the seven attempts match the evaluation project's records; a new project is made from the page |
| P2 | Scores: section 7, the roles and the decision rule on the page | one trained model scored against the rules from a project, at one commit |
| P3 | Launch: section 6, on the `local` trainer | one job launched and brought back with no terminal but the import |
| P4 | The winner's record in Mission Control (PRD-005 FR6), and going back | a simulated robot runs a chosen model, then its earlier version |
| P5 | Vision: Score (W1d), the frozen set, the detection bench | one vision project concluded |

P2 comes before P3: launching more trainings is worth little until they can be compared.

## 10. Not in this RFC

Sweeps; a real robot; replacing the evaluation project (its results are linked and entered, and its
statistics stay there); the ssh adapter and GPU access, which are RFC-0057's.

## 11. Questions

1. **Import from the page?** Recommendation: not until P3 has run for real. Then an approval for
   `import`, carried out by the host-side service, which can read the key.
2. **The page's own origin for approvals?** Recommendation: not now (section 6.5).

## 12. What the reviews changed

| Finding | From | Change |
| --- | --- | --- |
| "Today's rules" is a dated baseline; scores do not survive a navigator change | lab | the baseline's commit (section 2) |
| A target of "more than 23" would call luck a win | both | the decision rule (4.2) |
| Two sets are not enough; the duck never had a deciding one | both | four roles (4.1) |
| "Better training could not show its value" was too strong | both | section 1 |
| The approver token on a Workshop page | both | Mission Control's screen and section 6.5 |
| Nothing carried the go to the trainer; the DGX cannot be launched | reviewer | 6.2, 6.3 |
| Import cannot happen from the page | reviewer | 6.4 |
| Agent write tools contradict a decision; a conclusion had no identity | reviewer | section 5 |
| A trained model cannot be scored without changes | both | section 7 |

## 13. Not verified

Nothing here has been run. The `/control/` finding and the scoring path are read from the code. The
sign-flip test's agreement with the evaluation project's results is P2's first check.

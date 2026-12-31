# RFC-0059: Training projects: why we train, what we tried, and which one won

**Status:** Proposed, revision 4, 2026-12-27; steps P1, P2a, P2b and P3a are built (section 9), P3b
and P4 are not. The operator agreed the split
between the apps on 2026-12-27, asked for the reviews below, and said to build once they are done.
**Product document:** [PRD-010](../prd/PRD-010-training-projects.md).
**Reviews:** revision 1 by the robotics lab's session and an independent reviewer, revision 2 by the
lab again and by the advisor (build after changes), revision 3 by both (the lab: agree; the advisor:
build P1 now), all 2026-12-27. Section 12 says what they changed.
**Amends, once accepted:** ADR-0028 decision 7 (the Workshop gains projects); RFC-0057 section 4
("The Workshop shows and checks, never submits") and step 5 (how the go reaches the trainer);
PRD-005 FR1.3 (a request can also be made from a project), FR4.6 and FR4.9 (the decision rule for
projects runs in the lab; the evaluation project keeps the statistics of its own records).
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
| Score a robot on a dataset, compare two evaluations | built (`outpost-runner evaluation`, RFC-0051); it cannot yet do what a decision needs (section 7) |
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
show; it does not hide it, since the best training passed 6 scenes the rules failed and failed 8
they passed. The navigator has changed since, so none of these scores says how a training would do
on it now.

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

**The goal locks at the first launch**, or earlier when the operator locks it, and its sha256 is
written into the note of every request made from the project, so Mission Control's own ledger holds
an independent copy of which goal was in force. A later change is a dated amendment that keeps the
old text and is shown beside the goal.

**When the baseline's commit is no longer the one in use**, the page says so, and scores from
different commits are never put in one verdict. They can be shown, marked.

## 3. An attempt

An attempt names its **parent**, the **one change** and what it is expected to do. It then holds
references and never copies: Mission Control's request id, the job id, the training run, the model's
sha256, the evaluation ids. A record kept outside the lab is an `external` reference: a label, the
repository, the commit and the record's id, shown as text and marked "outside the lab". The duck's
seven attempts need it, since their scores are in the evaluation project. A job's state is read from
Mission Control and not stored.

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

It is applied on `decide_on`, to one candidate against the baseline.

- **The runs.** Both play the same scenes at the same commit, with the same seeds and sensor draw,
  each scene the same number of times. A repeat varies nothing but the simulator's own
  non-determinism. An unsound run (a real-time factor under 0.95) is redone, on either side, never
  for its outcome.
- **The test.** The unit is the scene, the number is the difference in its share of passes, and the
  statistic is the mean of those differences. The test flips signs, two-sided, at 0.05, and is
  always exact: with equal repeats each difference is a whole number of passes, so the distribution
  of the sum is built scene by scene. No sampling, no seed, the same answer everywhere. With one run
  per scene it is the exact sign test.
- **How much is enough**, one run per scene, by the number of scenes where the two differ:

  | Scenes that differ | 6 | 8 to 12 | 14 to 20 | 22 to 26 |
  | --- | --- | --- | --- | --- |
  | Wins needed over losses | 6 | 8 | 10 | 12 |

  These are the even counts; an odd one is within 1. The page computes the test and never reads the
  table.

- **What a set can show is said beforehand**, computed from the baseline's pass shares
  on `choose_on`, or on `decide_on` once the baseline has been played there. The
  advisor's simulation for 40 scenes like the duck's, a chance of seeing a real gain:

  | Runs per scene | about 3 more passes of 40 | about 6 more | about 8 more |
  | --- | --- | --- | --- |
  | 1 | 9 % | 29 % | 59 % |
  | 3 | 30 % | 80 % | 99 % |
  | 5 | 46 % | 95 % | 100 % |

  It assumes independent repeats and an even gain, so these are upper bounds. **Three runs per scene
  is the default.** At the duck's measured pace that is about 5.5 hours for a candidate and its
  baseline, plus about 2 hours for each to play `must_hold`.
- **A set is spent once read.** A project may declare before the first reading that a set serves up
  to k candidates, each then read at 0.05 / k, so that the baseline is played once. After that it is
  a `choose_on` set and a new one is made.
- **What the verdict is about** is this model, by its sha256. "The one change caused it" needs at
  least two training seeds; with one, the page says "one seed".

**Limits** are counts, not tests. On `must_hold` the candidate does no worse than the baseline over
the same scenes and repeats, and has no collision (ADR-0028 decision 5). On the harder sets a
contact limit is relative: no more than the baseline's over the same scenes and repeats, since the
rules themselves had 1 contact in 51 runs. A goal that allows any drop on `must_hold` says how much,
beforehand, and needs the operator's word, because it departs from ADR-0028. A limit has a cost,
chosen for safety: with counts this small a candidate exactly as safe as the baseline is thrown out
by chance, about 4 times in 10 at the rules' own contact rate. So the page shows both counts and
never calls a broken limit proof that the candidate is less safe.

**A `decide_on` set** goes on the training pool's exclusion list when it is made. It never uses a
sealed set of another purpose (challenges 29 to 31, seeds 501 to 508, are the navigator's). Scenes
narrower than the stack's measured floor at that commit are reported apart: they test the geometry
(0.203 m on 2026-12-27, `docs/wip/LEARNING-ARC-PLAN.md`).

### 4.2a "Good enough", for a goal that asks for no more than that

**Accepted 2026-12-31 (the operator), before any training of milestone B. The rule is built in the
project record; the page does not show it yet.** Section 4.2 answers "is it better". Milestone B
asks another question: is a driver we trained ourselves about as good as the rules. "Not shown" is
no answer to it, since a weak test gives the same words.

- **The rule:** the candidate reaches at most N goals fewer than the baseline over the same scenes
  and repeats, and is within the limits. N and the number of drives are fixed before the first
  launch. The scenes are a `decide_on` set: new ones, used for no choice before.
- **The words:** "Good enough: within the N goals agreed" or "Not good enough: M fewer, N agreed".
  Never "equal", and never "better": that stays section 4.2's.
- **What it can tell apart is shown beside it.** A count rule says yes by chance too. Simulated with
  the rules' own shares of 2026-12-31 (17 scenes, 8000 draws, a worse driver being worse by the same
  share in every scene), the chance that it says "good enough":

  | Drives a side | N | truly as good | worse by 6 in 100 | by 12 in 100 | by 20 in 100 |
  | --- | --- | --- | --- | --- | --- |
  | 51 | 3 | 88 % | 55 % | 24 % | 4 % |
  | 102 | 6 | 93 % | 54 % | 13 % | 1 % |
  | 170 | 10 | 97 % | 53 % | 6 % | 0 % |

- **For B: 102 drives a side and N = 6,** in place of 51 and 3. The share allowed is the same. It lets
  half as many clearly worse drivers through, and refuses fewer good ones. In 34 new scenes, three
  drives each, it also asks more rooms than today's 17, which November's trainings were ranked on.
- **Not covered:** a driver worse by 6 in 100 passes about every second time at any of these sizes,
  since that is the margin itself; touches are too rare for a test here and stay a limit.

### 4.3 The order

1. Curves show whether learning happened. They may shortlist checkpoints by a rule written first;
   `select_on` picks one. They never choose between attempts.
2. An attempt over a limit is out, whatever its main score.
3. `choose_on` **ranks** the attempts by their counts. It proves nothing, and the page says so.
4. The best goes to `decide_on`, where the rule reads "better", "worse" or "not shown", with counts.
   "Not shown" is never "equal".
5. The operator concludes. An agent may draft it.

A project's rule governs what the lab evaluates from here on. The duck's recorded history keeps the
rule it was read by (robotics-evals, `docs/R5-PREREGISTRATION.md`).

## 5. Who owns what

| App | Owns | Does not |
| --- | --- | --- |
| **Workshop** | projects and datasets, in `<state>/workshop/`, which its container already mounts | give a go, change a robot, hold an approver token or a key |
| **Mission Control** | the request ledger, the go, the record that a winner is on a robot, profile versions | hold the project |
| **Observatory** | training runs, evaluations and comparisons, read only | judge, or write to a project |
| **Trainer service** | the job while it runs | know what a project is |

**Who may write.** A project's writes carry the caller's own word for who it is, in the header
`X-Client` that Mission Control already reads: the page sends `operator`, an agent sends its name,
and a write without one is refused. It is a record, not a proof. Each event is chained to the one
before. Locking, amending and concluding ask for a confirmation on the page; from another machine
they need the Workshop's token, as its other remote writes do. No new credential is added: a process
running as the operator could read one, so it would promise more than it gives. What protects the
robot is Mission Control: a winner reaches one only through its record under the operator's named
token, whatever the Workshop says.

**Agents.** The Workshop's MCP server stays read only (the operator, 2026-12-23) and gains reads of
projects.

## 6. Launching

### 6.1 The steps

1. The attempt's page builds the job, checks it with the lab's own rules (`learning`, which the
   Workshop may not import today: a boundary change that needs the operator's go) and records it
   with Mission Control as a request.
2. **Launch opens Mission Control's approval screen.** It shows Mission Control's stored job, never
   the Workshop's text about it. The operator approves there and returns.
3. The job runs, contained. The project shows its state from Mission Control.
4. When it is done, a second approval fetches the result, and it is imported.

### 6.2 How the go reaches the trainer

Today Mission Control shows the approval once and a person types it into `outpost-train submit`.
Mission Control never calls the trainer service (RFC-0057 step 5).

| Option | For | Against |
| --- | --- | --- |
| A. The browser carries it | no new server link | the service is on loopback; a phone cannot reach it |
| B. The Workshop's server carries it | simple | the Workshop then holds the service's token and every go |
| **C. The trainer service collects it** | no app gains a credential for a trainer; works for a machine nothing can connect to | Mission Control keeps an approval until it is collected; a new route |

**Recommendation: C, after the page has run once with the typed step** (P3a, then P3b in section 9).
What C needs:

- **Collected in two steps.** The service asks for approvals for its entries; each is marked as its
  own, and stays until the service confirms it was spent or it expires (15 minutes by default, an
  hour at most). A crash in between loses nothing, and the service's own record of spent approvals
  still allows one use only.
- **An expired approval is shown** as "the approval expired, approve again", never as waiting.
- **Its own token**, made only on the host: it may call the two collecting routes and nothing else,
  and names the trainer entries it collects for. Two tokens cannot name the same entry. Stolen, it
  can hand an already approved job to a trainer; it can approve nothing and drive nothing.
- **A cancel is collected too**, so the time between two asks is how long a stop can take. It is set
  to 5 seconds and shown, with the service's own grace period on top. With Mission Control down no
  cancel is collected, and the job's time limit is the bound. The machine's own stop stays.
- **The service reports the job's state** on the same route, and Mission Control accepts it only for
  that token's entries and only along its allowed steps. Until P3b, and always for a `manual`
  trainer, a person enters the state, and the page says so.
- **Input files.** Mission Control stores the job and not its files. They go in a store named by
  their sha256, `<data>/inputs/`, filled by a command (`outpost-learn input add`); the service
  builds the job from there. The Workshop names inputs and writes none.
- **New exposure:** Mission Control holds a live approval until it is confirmed. Today it holds
  none.

### 6.3 What Launch reaches

| Trainer kind | Launch |
| --- | --- |
| `local` | runs it; CPU only until GPU access is built |
| `ssh` | the same, once the ssh adapter exists |
| `manual` (any machine the lab has no login for) | **records the request and shows what to give the machine's owner.** Nothing starts from the page, and the button says "Record request" |

### 6.4 Import

The import stays behind its own key. The second approval covers fetch only at first, and the page
then shows the one command to run. Import from the page is question 1.

### 6.5 The approval's safety

All apps share one origin, so a script on any page can read what another page stores. Mission
Control keeps the token it is given in the browser's storage today. Opening its own screen is
therefore not enough alone:

- **An approver token is never stored in the browser.** The approval screen asks for it and keeps it
  in the page's memory. Mission Control answers what scope a token has, the ordinary token box
  refuses an approver one, and one already stored is removed on load. On a phone a password manager
  fills it.
- **Project text is written as text**, never as markup, with a test that holds it, and the
  Workshop's pages get a content security policy that allows no inline script.
- **The cross-site check works through the Observatory's mount.** `/control/` drops `Origin` and
  `Sec-Fetch-Site` today. It passes them on, with the browser's own host in `X-Forwarded-Host` as
  `/workshop/` does, and Mission Control compares with that. Passing `Origin` alone would refuse
  every approval, since the forward changes the host. A test drives it with a matching and a foreign
  origin.

A script that already runs inside this origin can still act on an open approval screen. Only a
separate origin for approvals would stop that; it is not proposed here.

## 7. Scoring a trained model

`outpost-runner evaluation run` reaches a learned model through a stored profile version that names
it. What a decision still needs:

1. Each scene can be played several times. Today a challenge item plays each seed once.
2. A dataset item can set `depth_impairment`, as the duck's tests did.
3. `evaluation compare` names the model on each side.
4. The duck's sets exist as runner datasets, and a new `decide_on` set is generated.
5. The model file is found when the installation keeps its models outside the data folder. In the
   default layout it is already found, by reading; the first run checks this.

The rule of section 4.2 goes into `runfile.evaluation_pairs`, where the pairing already is, so the
command line, the Observatory's comparison and the project page say the same thing by construction.
The Workshop reads it from the Observatory's API and never recomputes it.

**Who runs an evaluation:** the operator or an agent, by the runner's command under the simulator's
lock. The project shows the exact command and links the result. A page that starts evaluations is
not in this RFC.

## 8. Storage and API

`<state>/workshop/projects/<id>/events.jsonl`: one event per change, appended, each carrying the
sha256 of the one before; the first names the format's version, and the project is what they add up
to. Routes: list, read, create, add an
attempt, attach a reference, lock or amend the goal, draft, conclude.
The goal's sha256 at the lock is kept in the event and in every request's note.

## 9. Build order

Each step is reviewed, green and on `main` before the next.

| Step | What | Proof |
| --- | --- | --- |
| P1 | The record: projects, attempts, lock and amend, conclude; the page; the duck's history as the first project, entered with links | the seven attempts match the evaluation project's records; a new project is made from the page |
| P2a | The runner: section 7's five points | one trained model and the rules scored at one commit, by command |
| P2b | *(built 2026-12-28)* The decision rule in `runfile`, in the Observatory's comparison and on the project page | it agrees with the evaluation project's recorded p-values within 0.01 (its tool samples); a planted gain is found and a planted null is not |
| P3a | *(built 2026-12-28)* Launch: the request from the page, Mission Control's approval screen, section 6.5; the go is still typed into `outpost-train` | one job launched from a project with one typed step to start it |
| P3b | *(on hold, 2026-12-28)* The trainer service collects (section 6.2). It would remove the one typed command P3a leaves; the operator tries launches with it first. Launching from a phone is not a goal | a lost collection, an expired approval and a cancel each tested |
| P4 | *(built 2026-12-28; not yet tried on the simulated duck)* The winner's record in Mission Control (PRD-005 FR6), and going back | a simulated robot runs a chosen model, then its earlier version |

**Vision** uses the same projects from P1 on. Naming a vision winner needs the detection bench,
which is RFC-0054's and not on `main`; the Workshop's Score promotes nothing (RFC-0056 section 3).
It follows as its own RFC, after P4. A vision winner is then a proposed setting of the camera
(PRD-007 FR11), and reaches a robot through its profile.

## 10. Not in this RFC

Sweeps; a real robot; replacing the evaluation project (its results are linked and entered, and its
statistics stay there); the ssh adapter and GPU access, which are RFC-0057's.

## 11. Questions

1. **Import from the page?** Recommendation: not until P3b has run for real. Then an approval for
   `import`, carried out by the host-side service, which can read the key.
2. **A separate origin for approvals?** Recommendation: not now (section 6.5).

**Where this sits in the Workshop's order** (the operator, 2026-12-22: the rebuild, then lessons,
then sensor by sensor): before the sensor-by-sensor work, on the operator's word of 2026-12-27 to
implement it once the reviews are done.

## 12. What the reviews changed

| Finding | From | Change |
| --- | --- | --- |
| "Today's rules" is a dated baseline; scores do not survive a navigator change | lab | the baseline's commit (2) |
| A target of "more than 23" would call luck a win | lab, reviewer | the decision rule (4.2) |
| Two sets are not enough; the duck never had a deciding one | lab, reviewer | four roles (4.1) |
| "Better training could not show its value" was too strong | lab, reviewer | section 1 |
| The approver token on a Workshop page | lab, reviewer | Mission Control's screen (6.1, 6.5) |
| Nothing carried the go to the trainer; a machine with no login cannot be launched | reviewer | 6.2, 6.3 |
| Import cannot happen from the page | reviewer | 6.4 |
| Agent write tools contradict a decision | reviewer | section 5 |
| "About seven scenes" was wrong; it is 6 to 12 | lab, advisor | the table in 4.2 |
| Zero contacts would throw out the baseline itself | lab | relative limits (4.2) |
| One run per scene sees almost nothing; three is the default | advisor | 4.2 |
| A corrected test on `choose_on` would block and prove nothing | advisor | it ranks (4.3) |
| Passing `Origin` alone would refuse every approval | advisor | 6.5 |
| Collecting could lose a go; input files had no route; the collector's token was undefined | advisor | 6.2 |
| A Workshop token for concluding promises more than it gives | advisor | section 5 |
| RFC-0057's "never submits" and PRD-007's camera settings were contradicted unnamed | advisor | the header, section 9 |
| P2 and P3 were two steps each; vision depends on an RFC not on `main` | advisor | section 9 |

## 13. Not verified

The power figures are a simulation, not a measurement, and rest on its stated assumptions. The
mount's headers, the model's path in an evaluation and the scoring gaps are read from the code and
not run. The pace of 5.5 hours is worked out from one earlier batch of 210 runs.

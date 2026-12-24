# RFC-0051: Before and after: two evaluations compared claim by claim, in the Observatory

**Status:** Accepted, 2026-12-23 (the operator took the four recommendations, section 7). Built:
C-0 to C-3 (section 4.1); C-4, the first real use, ran 2026-12-24 (section 7.1).
**Date:** 2026-12-23
**From:** the operator, 2026-12-23: "write that RFC now, this seems like a big gap", on RFC-0050's
hand-off ("a before-and-after page is its own RFC").
**Builds on:** [RFC-0045](RFC-0045-datasets-arms-and-passes.md) (datasets, arms and evaluations:
the paired runs, and `outpost-runner evaluation compare`, built),
[RFC-0050](RFC-0050-the-run-debrief.md) (the debrief: claims from versioned rules, and Ready for,
built), AGENTS.md rule 5 (a change that can move a robot's behaviour is compared before and after,
the same runs on both sides), [UXS-003](../uxs/UXS-003-the-instrument-look.md) (the look).

## 1. Problem

Rule 5 asks for a comparison before and after every change that can move a robot's behaviour.
The lab can run the two sides; it cannot yet say what changed between them.

- **The runs are paired** (RFC-0045, built): an evaluation is one arm playing every item of a
  dataset; two evaluations of the same dataset (name, rev and sha256) pair run for run by item and
  seed. 22 are on the operator's data folder, among them RFC-0044 step 6b's base and flags
  (2026-12-20, `profile-check` rev 2, 50 runs each).
- **The comparison is counts only.** `outpost-runner evaluation compare` prints a Markdown table:
  per item the passed, failed and no-verdict counts, the median and largest final error, and
  whether the passed counts differ by more than the item's band. The 6b pair says 50 passed, then
  47. It does not say which of the 47 got closer to the stairs, which refused more legs, whose
  belief drifted further: the table ends "whatever differs is opened run by run", and that
  opening is done by hand, run by run, in the Observatory.
- **The words for it now exist.** Since RFC-0050 every finished run has claims from versioned
  rules (`goals_reached v1`, `hazard_margin v1`, ...), each with its numbers and evidence, and a
  Ready for that says whether the run can serve a comparison. Nothing reads two of them side by
  side.
- **The hand comparisons said what they needed** (`docs/wip/EV3-NOPATH.md`, "What comparing two
  runs needed"): per-run numbers over the paired runs were essential; track overlays and decisions
  aligned by time were not used, because two closed-loop runs never take the same path. A
  comparison is of outcomes and measures, pair by pair, not of paths.

## 2. What the operator sees

A page in the Observatory, `/compare/<evaluation A>/<evaluation B>`:

- **The headline**: one sentence from rules, never freehand: "After the change, 3 of 50 runs no
  longer reached their goal; 2 claims got weaker over the pairs, none stronger."
- **What changed in the arm**: the two arms' differences (commit, profile versions and checksums,
  the build string, the model's checksum), from `arm.json`, as `evaluation compare` lists them.
- **The claims, rule by rule**: one row per rule that ran on both sides. For a rule with a verdict:
  how many pairs went held to weak, weak to held, and stayed, with the pass counts' band as today.
  For a fact (no verdict, RFC-0050 section 4.2): its number's median and range on each side.
  A row that changed is marked by the status ladder (weaker is a warning, stronger ok).
- **The pairs behind a row**: picking a row lists its pairs that changed; each pair is the two
  runs' sentences side by side, numbers underlined, with "Open in Debrief" for each run.
- **What cannot be compared**: the pairs left out and why, by the same rules as today's compare
  (a seed with no verdict on one side, a load at or over the limit) and by Ready for (a run that
  is not ready for a comparison is named with what it lacks).
- **The footer**: Real (the two evaluations, their dates, their loads), Derived (the rules and
  their versions, the counts), Not shown (what was left out).

## 3. Proposal

### 3.1 The unit is two evaluations

A comparison is two evaluations of one dataset, paired by item and seed, as RFC-0045 already
pairs them. Two loose runs are not a comparison: one pair says nothing a rate can carry. They are
compared by opening both debriefs (out of scope here, section 6).
Two evaluations of different datasets compare on the items they share, by item name and seed; the page
names the items each side has alone (decided, question 3).

### 3.2 Claims at one rule version

Both sides' debriefs are computed now, by the rules as they are now (RFC-0050's debrief is computed
from the run's records on request, and kept in its cache by rule version). A rule's verdict is then
compared at one version on both sides, so a rule change can never show as a behaviour change. The
comparison records the versions it used.

### 3.3 What a pair says

For each pair and each rule:

| Side A | Side B | The pair says |
| --- | --- | --- |
| held | weak | weaker |
| weak | held | stronger |
| held | held, or weak and weak | same |
| applied | not applied | not comparable, with the rule's not-applied reason |
| a fact | a fact | the two numbers (no verdict, no change word) |

The evaluator's own verdict (pass, fail, no verdict) is a row of its own, above the rules, so the
band that `evaluation compare` checks is on the page too, computed by the same function (3.5).

### 3.4 Small numbers say so

With 6 to 50 pairs, only a large change is visible. Every rule row gives its counts as counts
(weaker 3, stronger 0, same 47), never as a rate alone, and says how many pairs it rests on, with
an exact sign test's p-value over the pairs that changed (decided, question 1).

### 3.5 One comparison, three readers

- **The library**: the pairing, the band and the claim comparison are one function. The pairing
  and the band move from `outpost_runner.evaluation_compare` to `runfile` (which both the runner
  and the Observatory may import), so the CLI's exit status and the page agree by construction.
  The claim comparison lives in the Observatory, beside the debrief.
- **The API**: `GET /api/v1/evaluations` (the list, with dataset, label, arm commit, counts);
  `GET /api/v1/evaluations/{id}`; `GET /api/v1/compare/{a}/{b}`: `{headline, arm_diff, verdicts,
  rules: [{rule, version, weaker, stronger, same, not_comparable, pairs}], facts, excluded, how}`.
  The Observatory reads `<data>/evaluations/` read-only; it already owns the data folder.
- **The MCP tools**: `list_evaluations`, `compare_evaluations(a, b)`, the same answers.
- **The CLI**: `evaluation compare` keeps its Markdown and its exit status, and ends with the
  page's address when an Observatory is named.

### 3.6 Where it is reached

From an evaluations list in the Observatory (newest first, its dataset and label), by picking two
of one dataset; and from the CLI's last line. It is not on a run's page switch (Run, Debrief,
Watch): a run is one side of many comparisons.

## 4. Steps

| Step | Builds | Validation |
| --- | --- | --- |
| C-0 | The pairing and the band in `runfile`; `evaluation compare` uses them | `evaluation compare` gives the same Markdown and exit status as before on the five recorded evaluations |
| C-1 | The claim comparison and `GET /api/v1/compare/{a}/{b}`, `/evaluations` | Unit tests on two synthetic evaluations of the NXT debrief fixtures: each row of 3.3's table, a pair left out for load, a run not ready; an evaluation compared with itself shows no change |
| C-2 | The page and the evaluations list | Playwright at 1440 and 390 px, dark and light, as the debrief page's tests |
| C-3 | The MCP tools; the CLI's link | `test_mcp.py`; the CLI's last line |
| C-4 | The first real use: RFC-0044 6b's base against its flags | The page names the 3 runs that stopped passing and what their claims say; whatever the comparison needed and did not give is added to section 7 |

Each step passes `make ci-fast` and `make check-boundaries`.

### 4.1 C-0 to C-3 as built (2026-12-23)

- **C-0**: `runfile.evaluation_pairs` holds the record's reader, the dataset check, the tally, the
  seeds set aside for load, the band (`band(x, y)`) and the shared items; `evaluation compare` calls
  them. Validated: `tests/test_evaluation_compare_pinned.py` pins the Markdown and the exit status
  on four synthetic pairs (changed, itself, another arm with the same result, an old-kind record)
  and passed before the move and after it; the older `test_evaluation_compare.py` passed too
  (`make test-libs`: `PASS libs/runner/tests/test_evaluation_compare_pinned.py`, `test-libs PASS`).
  Not run: the five recorded evaluations the validation column names (they are on the operator's
  data folder, not on this machine); the pinned test is the stand-in.
- **C-1**: `observatory.compare` and `GET /api/v1/evaluations`, `.../evaluations/{id}` and
  `.../compare/{a}/{b}`. Each pair's two runs are read by the debrief's rules as they are now; a rule
  row has `weaker`, `stronger`, `same`, `not_comparable` (with its reasons), `pairs`, and an exact
  two-sided sign test (`p`, over `changed` pairs); a fact has medians and ranges and no threshold;
  two datasets compare on the shared items and `only_a`/`only_b` name the rest. Validated:
  `tests/test_compare.py` (synthetic NXT-shaped runs written by the recorder, not the two MuJoCo
  fixtures: the pairs needed eleven distinct runs, each with its own events and truth): weaker,
  stronger, same, a not-applied side, a fact's two numbers, a pair left out for load, a run not in
  the Observatory, a run not ready, an evaluation against itself (no change), two datasets, the
  routes (`make test-observatory`: `PASS apps/observatory/tests/test_compare.py`, `test-observatory
  PASS`).
- **C-2**: `/compare/<a>/<b>` and `/evaluations` (`web/compare/`, `web/evaluations/`): the headline
  in Serif, the arm's differences, the evaluator's bands, a row per rule marked by the status
  ladder, the pairs behind a picked row (both sentences, a link to each run's debrief), the facts,
  what cannot be compared and the footer. Validated: `tests/test_compare_pages.py` at 1440 and
  390 px, dark and light (`COMPARE PAGES PASS`, 106 checks).
- **C-3**: MCP tools `list_evaluations` and `compare_evaluations(a, b)` (the API's answers; a 600 s
  timeout for the first comparison), and `evaluation compare --observatory URL`, whose last line is
  `PAGE: <URL>/compare/<A>/<B>`. Validated: `test_mcp.py` (`OBSERVATORY MCP PASS`) and
  `test_evaluation_compare.py`.
- **Review fixes (2026-12-24)**: callers asking for one pair at once wait for the one computing;
  each run is read once by a debrief (the found anomalies get the run already read); the builds
  row drops the tof seed; a seed only one side has is an `excluded` entry; `how.ready` counts
  distinct runs; the id grammar is the contract's `[A-Za-z0-9_.-]+` with `.` and `..` refused; a
  malformed record is a 409 naming the id (`runfile.evaluation_pairs.shape`); the comparison keeps
  its own cache of readings and not the debrief's 32 whole answers, for the reason in
  `server.run_reading`.
- **Differences from the text above**: (1) the arm's differences come from the `arm` in
  `evaluation.json` (commit, branch, tree, the runner's commit, each robot's profile checksum and
  versions) and the runs' build strings; `arm.json` and the model's checksum are not read (the
  record keeps the build string, not the model's checksum). (2) A pair whose run Ready for says
  cannot serve a comparison (`no`: no goals) is left out of the rules and named; a `partly` run is
  compared. (3) The evaluator's own verdict is paired apart from the rules: pass against fail or
  refused is a change; no verdict and missing judge nothing. (4) A run's reading is kept in memory
  (4000 at most) and in the derived index (section 7.1), unlike the debrief, which is kept in
  memory only. (5) The CLI names the page only with
  `--observatory URL`, not from the environment, so its output stays what it was.

## 5. What this does not change

- **No gate.** The comparison is a tool for the operator. Making it a merge gate, or a required
  step in rule 5, is a separate decision.
- **No new run is made.** It reads evaluations that exist; running them stays RFC-0045's.
- **The truth rule holds** (ADR-0022): the comparison is the evaluator's, from records the
  navigator never sees.

## 6. Not in this RFC

- Comparing two loose runs: open both debriefs.
- Track overlays and decisions aligned by time (EV3-NOPATH.md: not used, closed-loop runs
  diverge).
- Real-robot evaluations (RFC-0045 has none).
- Statistics beyond counts (open question 1).
- Mission Control and the Workshop.

## 7. Questions, decided 2026-12-23

The operator took each recommendation:

1. **Counts and an exact sign test** over the pairs that changed, with its p-value and the number of
   pairs it rests on (3.4 changes accordingly).
2. **A fact's medians and ranges only**, no threshold, for now; a sign test on facts later.
3. **Two datasets compare on the items they share**, and the page names the items left out.
4. **The evaluations list is a page of its own.**

The questions as they were asked:

1. **A statistic.** Counts only (proposed), or also an exact sign test over the pairs that changed,
   with its p-value, for a rule row? The sign test needs no assumption about the runs beyond their
   pairing; it can still not see a small change in 50 pairs.
2. **When a fact has moved.** A fact (the closest approach to a drop, the belief's drift) has no
   threshold of its own. Show its medians and ranges only (proposed), or mark a move larger than a
   value the profile gives (rule 1 of AGENTS.md: a robot value comes only from the profile)?
3. **Different datasets.** Refuse two evaluations of different datasets (proposed, as `evaluation
   compare` does), or compare the items they share?
4. **The evaluations list's place.** A page of its own (proposed), or a filter on the scenes page?

### 7.1 What C-4 found (2026-12-24)

C-4 ran on RFC-0044 6b's two evaluations (`20261220-201602-rfc0044-6b-base` against
`20261220-205954-rfc0044-6b-6b-flags`), in an Observatory of this branch over a copy of the data
folder. The page says: "Over 49 paired runs, 2 no longer passed and none newly passed; 3 claims got
weaker over the pairs, none stronger." It names `duck-ch3` seed 3 and `duck-ch5` seed 2 (pass to
fail; both "Did not reach the one place it set out for.", and `duck-ch5` seed 2 also "Refused one
leg."); the sign test is p = 0.5 over 2 changed pairs.

What the comparison needed and did not give, now added:

- **The third run that stopped passing was only counted.** `duck-ch1` seed 2 went from pass to
  `no_verdict` (lag: the state was 3.123 s old at a decision, past the duck's 3 s), which judges
  nothing (4.1, item 3), so it is not comparable. The 6b record's "50
  passed, then 47" counts it, and the page showed "Not comparable: 1" with no run. The verdict row
  now lists its not-comparable pairs with both runs and the reason (`not_comparable_pairs`,
  `why_not_comparable`), and the page shows them under the changed pairs.
- **The first ask is slow:** 41.7 s and about 1.5 GB of memory in the Observatory for 50 pairs,
  on the X3 (40.5 s again after a restart). The answer was kept in memory, so a second ask took
  0.12 s; a restart lost it. **Built (2026-12-24):** each run's reading is also kept in the
  Observatory's derived index (the `readings` table: the run's key, the text of what the reading
  was made from, the reading as JSON). It is made from the run's files (name, size, mtime), the
  scene and judging-profile files, the debrief's and the detectors' rule versions and the
  comparison's own version (section 3.2): a reading made at another rule version, or from files
  that have since changed, is not reused and is made again. A finished run with a valid reading is
  not loaded at all. Measured on the same pair, on the X3 (a scratch Observatory of this branch
  over the data folder, its own index): first ask 52.5 s and 1.48 GB (the readings are made, as
  before; 57.3 s and 1.48 GB with the code before the change), second ask 0.15 s, and the first ask
  after a restart 0.007 s at 50 MB (without the index it takes as long as a first ask). The first
  ask of a pair whose runs have no reading yet is as slow as it was; making it faster is the
  debrief's reading of a whole run, not built here. A reading is also made again when the source
  of `debrief`, `anomalies` or `compare` changes (a sha256 of those files is part of what it was
  made from), so an edit without a version bump is not served from an old reading. The profile
  files the judging may fall back to (the recorded path and the robot's own `profile.json`) are
  part of it whether or not it took them.

# UXS-002: the lab's design concepts — one set for Mission Control, the Observatory, the Workshop

- **Status**: Accepted by the operator (2026-12-20). Written by the computer vision session from
  the operator's ask the same day ("align with Mission Control and the Observatory; we want a
  central set of design concepts and tokens; maybe the Workshop has things they could learn
  too"), corrected by the robotics lab against what shipped.
- **Decided with it (2026-12-20)**: the Workshop is compact (gap 11); the first components to
  move into `libs/web` are `rl-section`, `rl-fold` and `rl-state-badge` (gaps 1, 3 and 5); the
  Observatory's phone order is the robotics lab's to propose (section 7).
- **Related ADR**: [ADR-0021](../adr/ADR-0021-one-design-system-and-3d-stage.md) (the tokens,
  the status ladder, density, STOP, the stage; this page adds the concepts and components)
- **Built and decided are kept apart.** "Built" names a file that exists on `main`. "Shipped on
  `mc-goal`" is Mission Control's redesign branch, not yet on `main`. "Mockup" is the Mission
  Control home mockup of 2026-12-20. "Proposed" is this page's own.

## Summary

The three web apps share one token file, one status ladder and one small kit. What is missing is
the layer above them: the named pieces (bar, section header, row, fold, chip) that each app
builds again with its own class names. This page names the pieces, says where each lives today,
and lists the ones to move into `libs/web/`.

## 1. What is shared, and where

| Piece | File | Built |
| --- | --- | --- |
| Tokens: colour (dark, light), type, space, radius, elevation, z, motion, density | `libs/web/tokens.css` | yes |
| Kit: button, input, badge, stale value, top bar | `libs/web/ui.css` (`ui-` classes) | yes |
| Status ladder: ten statuses, each with a glyph and a word | `libs/web/status.js` | yes |
| Brand and top bar mount | `libs/web/brand.js` | yes |
| Motion, confirm (`arm`), lazy import, sheet, evidence link | `motion.js`, `confirm.js`, `lazy.js`, `sheet.js`, `evidence.js` | yes |
| Fonts (IBM Plex Sans, Mono; [UXS-003](UXS-003-the-instrument-look.md)) | `libs/web/fonts/` | yes |
| The 3D stage, time, layout store, palette | `libs/web/stage/`, `time/`, `layout/`, `palette/` | yes |
| The device header and the live-panel grid | `libs/web/viewer/viewer.css` (`vw-` classes) | yes |

The rule: **tokens only, never a local palette.** A page uses `var(--...)` from `tokens.css` and
declares none. `libs/web/tests/test_tokens.py` already fails an app that declares a token or uses
a name from before tokens v2. The Mission Control mockup broke the rule (it declared `--ok`,
`--warn`, `--err`, `--off`, `--live`, `--danger-text`, `--note`); the shipped page does not
(`mc-goal`, `style.css`: `--status-*`, `--danger-solid`). The mockup's `--note` has no token; a
colour that is needed and missing is added to `tokens.css`, not to a page.

## 2. Foundations

**Fonts.** IBM Plex Sans for text, Plex Mono for ids, numbers in tables and code
([UXS-003](UXS-003-the-instrument-look.md) replaced Inter and JetBrains Mono). A
number that changes is `.num` (Plex Sans with tabular figures, `ui.css`) so a column does not jitter.

**Token families** (`tokens.css`; the names are role-emphasis):

| Family | Tokens | Use |
| --- | --- | --- |
| Surfaces | `--surface-0` app, `-1` pane, `-2` raised, `-3` bar; `-field`, `-hover`, `-selected`, `-section` | what a thing sits on |
| Text | `--text-1` value, `-2` label, `-3` hint | never lower than the contrast the test checks |
| Lines | `--line-subtle`, `--line`, `--line-strong`, `--line-focus`; `--control-border` | a control's edge is `--control-border`, not `--line` |
| Accent | `--accent`, `-soft`, `-text`, `-on`, `-hover`, `-ring` | selection and the primary button |
| Status | `--status-<name>`, `-soft`, `-on` for ok, info, warn, alert, error, unknown, stale, offline, neutral, live | a state; never data |
| Scene and data | `--scene-*`, `--data-*`, `--axis-*`, `--ramp-*` | what is drawn on a map or stage; never a state |
| Action | `--danger-solid` | STOP only |

The short names of the ask map to the built ones: ok, warn and live are `--status-ok`,
`--status-warn`, `--status-live`; err is `--status-error`; off is `--status-offline`. Live is
yellow with a pulsing dot; red is error only (ADR-0021 decision 2).

**Light and dark.** Dark is the default; light follows the system or `data-theme` on `<html>`,
saved as `rl.theme`. Every page works in both.

**Density**, set by `data-density` on `<html>` (`tokens.css`):

| App | Density | Control height | Base type | Padding | Built |
| --- | --- | --- | --- | --- | --- |
| Mission Control | regular (the operator's choice) | 36 px (44 px tap target on a phone) | 13 px (UXS-003) | 12 px | yes |
| Observatory | compact | 24 px | 13 px (UXS-003) | 8 px | yes |
| Workshop | compact (decided) | 24 px | 13 px (UXS-003) | 8 px | **no: its pages set `regular`** |

The Workshop's six pages set `data-density="regular"` today; moving them to compact is a
decision to take with them (a table of numbers gains most). The type scale is
`--fs-1..5` = 11, 12, 14, 16, 20 px; the space scale `--sp-1..8` = 4 to 40 px.

## 3. Page structure

- **The bar** is one line: the brand mark and the app switcher, the app's nav, then the app's
  own controls and the theme switch. Mission Control carries STOP in it. The switcher
  (`libs/web/brand.js`, built from `APPS`, so all three apps get it from one file) lists the
  Observatory, Mission Control and the Workshop as links in a 24 px segmented control; the
  current one is `aria-current="page"` on `--surface-selected`. Under 720 px, or when the bar
  runs short of width, it collapses to the current app's name and a caret that opens the list
  as a menu (Escape closes it); STOP, STOP ALL and the alarm chip never move or shrink for it.
  Behind the Observatory the links resolve from its root; elsewhere a page passes the
  installation's Observatory address (loopback on this machine, so those links work only
  there), and with neither an entry is disabled with its reason as a title.
- **Hairline-ruled panes**: flush panes divided by a 1 px `--line`, not boxed cards with
  shadows. Source: the Observatory's shell, carried to Mission Control by the mockup.
- **Uppercase section headers**: 12 px (`--fs-2`), 600, `letter-spacing: .06em`, uppercase,
  `--text-2`, on `--surface-section`, with a `--line-subtle` rule under them (`mc-goal`
  `style.css`, `.page .panel > h2`).
- **One purpose per page.** A page that does two jobs is two pages.
- **Live data and status first; details folded.** What the reader needs now is open; the rest
  is a fold with a one-line summary (component below).
- **Wide layouts** put the list left, the picture middle, the actions right (Mission Control
  at 1300 px: 320, flexible, 400); the Observatory has its own resizable columns.

## 4. Components

Class names carry a prefix so one name means one thing. The prefix is `rl-` (proposed). A
generic name collided in Mission Control: `.sel` meant a select control and a chosen card
(`style.css` still has `.sel` as the control). The kit's `ui-` prefix (built) and the viewer's
`vw-` prefix (built) stay; new shared pieces take `rl-` until the three are merged under one.

| Component | Purpose and anatomy | States | Used by | Lives |
| --- | --- | --- | --- | --- |
| `rl-bar` | the top bar: brand, nav, app controls, theme | wraps on a phone | all three | `ui-topbar` in `libs/web` |
| `rl-section` | uppercase header over a pane: title, count, one action, optional fold caret | open, closed | Observatory `.sec`; MC home `.panel > h2` (an `h2`, not a button); MC robot page `.shead` (a button that folds its section) | per app |
| `rl-item` | one item of a list, a link to the thing's own page (a row chosen in a pane that stays open is `rl-row`): as a tile (a 16:9 picture with its state on it, name, one line, kinds), as a row (the same, facts and state at the right) or as a small tile | hover, focus | the Workshop's My devices, Projects, Sensors, Drivers and Learn | `libs/web/parts` |
| `rl-state` | a state as glyph, word and colour with no ground of its own: on a picture, at the end of a row, at a fold's right. A state that must be noticed by itself is a `ui-badge`; draft, verified and stale with their reason are `rl-state-badge`; `rl-light` is Mission Control's robot light until its words are in `status.js` (gap 2) | the ten statuses, or a plain word that is no status | with `rl-item` and `rl-fold` | `libs/web/parts` |
| `rl-kinds` | what a thing measures or is about: a dot in `--kind-*` and its word, never the dot alone | none | with `rl-item` | `libs/web/parts` |
| `rl-tools` | a list's tools: search, `rl-filter` chips with their counts, status, then the `rl-switch` (Grid or List, kept per page by `layout/store.js`) and the main action at the right | pressed, none left | the Workshop's My devices, Projects, Sensors, Drivers and Learn | `libs/web/parts` |
| `rl-head` | the head of an inner page: name in Sans 20/600, one line, actions at the right | none | the Workshop's Find devices, one driver, one lesson and one project; the Observatory's Training and Evaluations, Mission Control's Training panel | `libs/web/parts` |
| `rl-empty` | a list with nothing to show: what is so, one line, one action | none | the Workshop's My devices, Projects, Sensors, Drivers and Learn; the Observatory's Training and Evaluations | `libs/web/parts` |
| `rl-row` | one list item: picture or mark, name, status light with a word, one state line; choosing it opens its detail in the same pane | chosen, hover | MC robot rows (shipped); Observatory rows | per app |
| `rl-fold` | a closed section with a one-line summary on its right; opens to the detail | open, closed | MC goal pane `details.fold` (shipped: "Expect and limits", "Name and folder"); MC "More" (mockup only); Workshop `details`; Observatory `.sec` | `libs/web/parts`; the Workshop's Find devices, the others still have their own |
| `rl-chip` | a small read-only pair, 24 px: a name and a value, or a link-like filter | plain, alarm | MC `.chip` (shipped) | per app |
| `rl-pill` | a rounded status word: live, alarms, count | per status | MC mockup `.pill`; Observatory top bar | per app |
| `rl-light` | a dot with its word; the word is required | ok, run, held, off | MC `.rlight` (shipped; `data-light`, words from the page's `robotLight`, not `status.js`) | per app |
| `ui-badge` | status glyph, word, colour together | the ten statuses | MC, Workshop | `libs/web/ui.css` |
| buttons | `ui-btn`; `--primary` solid accent, one per pane; `--danger` for a risky act; `--icon`; `--touch` | hover, disabled, busy | all | `libs/web/ui.css` |
| `rl-stop` | the STOP block, see below | busy, failed | MC only (by rule) | per app |
| `rl-state-badge` | draft, verified, stale: a registration or page state, with its one-line reason | draft, verified, stale | MC env-status; Workshop sensor and unit | per app, two copies |
| `vw-header` | device header: maker, model, unit, link state on one line | live, closed | Workshop | `libs/web/viewer` |
| `vw-panels` | live-panel grid: a title and a picture or readout per sensor; `auto-fit` at 280 px | held, stale | Workshop | `libs/web/viewer` |
| `rl-compare` | table of what the page says against what the device reported | agree, differ, not reported, not checkable | Workshop | per app |

**STOP block.** One static element in the app's markup, never drawn by shared JS and never
behind `arm()`. Height `--stop-h`: 40 px, 56 px on a phone, on its own token `--z-stop` (60,
above the drawer, the scrim and the toast). On a phone it is pinned to the bottom with a safe
area. The robot's STOP is solid (`--danger-solid`), STOP ALL is outlined; on the phone bar the
robot's comes first, in the desk bar STOP ALL sits to its left (shipped). A failed STOP
raises a banner that stays until dismissed ("STOP did not reach the robot"). Source:
ADR-0021 decision 8; `mc-goal` `style.css` (`.stops`, `.stopfail`); the mockup's phone bar.

**Row.** Picture 48 px, the name, a status light with a word (never a colour alone), one state
line cut to the width. A click chooses the row and opens its detail under it: a labelled
list (state, lock, battery, pose, site; label in `--text-3`, value in `--text-1`), then the
environment row and the link to the robot's page, on the same surface. Shipped (`mc-goal`): the
light words are the page's own (`robotLight` in `app.js`: online, running, held,
offline); moving them to `status.js` is part of gap 2.

**Fold.** A native `<details>` with a summary line: a caret, the title, and on the right a
short state ("3 checks, all pass"). Closed by default when nothing needs attention; open when
something fails. Folding is how a control leaves the main view without being dropped.

**State badge (draft, verified, stale).** One shared piece, today two. Mission Control's
env-status (`app.js`, around line 487) says verified, or a warning: draft ("Not verified: the
core path has not passed in this environment; it can still be driven") or stale ("profile
changed since"). The Workshop's sensor and unit pages draw the same three words with `badge()`
(`common.js`: `u.badge`, `r.badge`, `lv.stale`). The rule both keep: a warning is never a lock;
a draft is never offered as known to work. The shared piece takes a state and a reason and draws
a `ui-badge` plus the reason on hover or in a fold; the status mapping is `status.js`'s
(draft is `warn`, verified `ok`, stale `stale`).

**Device header.** One line: `maker model`, unit, `key value` facts in mono, and the link
state at the right (live green, closed red, else grey). Built in `libs/web/viewer` and used
by the Workshop only; Mission Control's robot detail and the Observatory's run header carry the
same facts (robot, environment, holder) and should use it.

**Live-panel grid.** `repeat(auto-fit, minmax(280px, 1fr))`: one column on a phone, as many as
fit on a desk. A panel is a title, a picture or readout, a caption of its numbers; a held frame
spans the row.

**Compare table.** Each row: a fact, what the page says, what the device reported, and a
verdict badge: agree (ok), differ (error), not reported (warn), not checkable (neutral)
(`sensor.js`, `STATE`). On a phone a row becomes a card whose cells are labelled by their
column (`style.css`, `table.list`). Mission Control's before-after and the Observatory's
run comparison have the same shape and could use it.

## 5. Writing rules

- **Short labels.** A word or two; a verb for a button ("Plan", "Run this plan").
- **Explanations on request**: a "?" or a fold. Never paragraphs of rules on the page. The
  Workshop's control help is one line cut to the width, the full words under "More".
- **No internals on screen unless asked**: no internal ids, wire or format names (16UC1,
  `foxglove.*`), file paths, or full checksums. Show a readable title; the id is in the fold or
  a tooltip. (Runs get titles from the Observatory API, not the file name.)
- **A normal state never looks like an error.** A machine with no camera SDK shows "not
  installed" in the neutral or unknown status, not red. Error is for something that was
  expected to work and did not.
- **One name per thing across the apps.** Robot, environment, scene, site, run, unit,
  model. A word that means two things is renamed in one place. The list of names is not
  written yet; it is a gap for the robotics lab.
- **A status is a glyph, a word and a colour**; never a colour alone.

## 6. Rules from the advisor's review of Mission Control

From the mockup's notes (version 2, after the advisor's review) and the shipped page.

1. **STOP is one static element: 40 px, 56 px on a phone, on its own `--z-stop`.** A stop that
   can be covered, disabled or moved is a stop that fails when it is needed.
2. **Plan before run.** Nothing given in words runs until the plan is read back and the
   operator confirms it. Shipped: "Plan", then each goal it understood read back with its own
   "Run" (a real robot with simulator-first off needs a second press). The mockup's single
   "Run this plan" is not built.
3. **A site is not a scene.** A site is a place the lab knows; a scene is a drawing of it.
   The map draws the scene the robot's environment entry names; a robot whose entry names
   none shows why, not a guess. Decided, not built: redesign step 6.
4. **Never drop an existing control in a redesign; fold it.** Areas, Objects, Library and
   Events stay. On `mc-goal` they are still open panels; folding them (the operator's "keep,
   folded") is redesign step 7, not built.
5. **Tokens only** (section 1).
6. **Draw a pose only in a known frame.** The robot at its start or a placed pose; never a
   pose whose frame is unknown.
7. **Draw the scene through the Observatory API**, not from a file the page reads itself
   (Mission Control never opens the data folder: AGENTS.md, rule 3). Decided, not built (step 6).
8. **Titles come from the Observatory API** ("Challenge 5, seed 10", "Exploration of the
   apartment", "Goal run in the apartment"): `runfile.catalog.run_title`, the `title` of
   `GET /api/v1/runs`; shown on `mc-goal` in the Observatory's run list and Mission Control's
   runs pane.
9. **Pictures are registration assets**: the registration's `image` (a PNG beside it), served
   by `GET /robots/{id}/image`; a robot with none shows its initials (shipped).
10. **Phone order for Mission Control: robots, goal, map, runs** (shipped: alarms, robots,
    goal, map, the robot's runs, goal runs, then maps, library, areas, events; the last four
    fold in step 7).

## 7. Phone

One column, side gutters (`--sp-3`), no sideways scroll. Taps are at least 44 px (`--tap-min`);
`regular` density raises controls to it under 700 px. STOP is pinned to the bottom. A table
becomes cards (Workshop). Folds carry what a desk shows beside.

| App | Puts first on a phone |
| --- | --- |
| Mission Control | STOP (fixed), alarms, robots, goal, map, runs |
| Observatory | not stated anywhere: `shell.css` has `max-width: 1099px` and `600px` rules, and the robotics lab's redesign did not set an order (open; for the operator) |
| Workshop | the device header, then the live panels; tables as cards |

## 8. Gaps: what exists in one place and should move to `libs/web/` (proposals)

1. `rl-section`: the section header exists as the Observatory's `.sec`, Mission Control's
   home `.panel > h2`, its robot page's `.shead` and the mockup's `.sec`; four copies of one idea.
2. `rl-row` and `rl-light`: the robot row with a light and one state line is Mission Control
   only (shipped); the Observatory's rows and the Workshop's tables do not use it (not
   checked in depth).
3. `rl-fold`: built in `libs/web/parts` (2026-12-27). Mission Control's `details.fold`, the
   Workshop's bare `details` and the Observatory's section still have to move to it.
4. `rl-chip` and `rl-pill`: two sizes of a rounded read-only tag, defined in each app's CSS.
5. `rl-state-badge`: draft, verified and stale are drawn twice (Mission Control's env-status,
   the Workshop's badges); one component and one status mapping in `status.js`.
6. `rl-stop`: the STOP block, its banner and its phone bar are only in Mission Control's CSS;
   the Observatory's CSS has none. Extract the styles (not the markup: shared JS never
   renders STOP, ADR-0021 decision 8).
7. `rl-compare`: the compare table is the Workshop's; Mission Control and the Observatory
   compare runs without it.
8. The device header and live-panel grid are in `libs/web/viewer` but styled `vw-`; expose them
   so a robot or run header can use them without the viewer.
9. A table-to-cards rule for a phone (Workshop `table.list`) is per app; move it with the table.
10. Missing tokens: the mockup's `--note` (a user's note, purple) has no token; add it or drop it.
11. Workshop density: `regular` on every page today; decide compact (section 2).
12. One class prefix: `ui-`, `vw-` and the unprefixed names of Mission Control and the Workshop
    (`.btn`, `.chip`, `.card`, `.top`) should become one, with `test_tokens.py`-style test that
    no page defines a shared component's name.

## Not covered

Not checked: that the shipped class names and line references match `mc-goal` after it merges
(read from the branch at `38be02b0`); the Observatory's own classes beyond `shell.css`'s
section and phone rules; any rendered page or
screenshot (this page was written from source). The decided density for the Workshop and the
`rl-` prefix are this page's proposals, not the operator's.

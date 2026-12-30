---
name: The Lab Instrument
description: One IBM Plex, 13 px, dark-first look for Mission Control, the Observatory and the Workshop; a pro tool's restraint, status by glyph and word.
colors:
  surface-app: "#0b0d10"
  surface-pane: "#111419"
  surface-raised: "#161a21"
  surface-bar: "#262d3a"
  surface-field: "#1b2029"
  surface-hover: "#212734"
  surface-selected: "#16283d"
  text-value: "#e6e9ef"
  text-label: "#9aa1aa"
  text-hint: "#7a818b"
  line: "#212733"
  line-strong: "#2c3442"
  control-border: "#737c8e"
  accent: "#7cc4ff"
  accent-on: "#06121f"
  accent-hover: "#9ad2ff"
  danger-stop: "#c93a30"
  now: "#ffb36b"
  status-ok: "#3cc85a"
  status-info: "#4aa8e8"
  status-warn: "#e0a030"
  status-alert: "#f27a2a"
  status-error: "#e05a4f"
  status-unknown: "#8e929c"
  status-stale: "#a78bd8"
  status-offline: "#70747e"
  status-neutral: "#7f95b0"
  status-live: "#f5df2e"
  data-belief: "#4f8cff"
  data-truth: "#34c065"
  data-plan: "#e6b400"
  data-obstacle: "#f9601f"
  data-drop: "#be6fd0"
  light-surface-app: "#eef0f3"
  light-surface-pane: "#f8f9fb"
  light-surface-raised: "#ffffff"
  light-surface-bar: "#e1e3e8"
  light-text-value: "#161a21"
  light-text-label: "#4f5868"
  light-text-hint: "#68707f"
  light-accent: "#1a6fc4"
  light-danger-stop: "#c0392b"
  light-now: "#d9711c"
  light-data-plan: "#a88c00"
typography:
  body:
    fontFamily: "IBM Plex Sans, system-ui, -apple-system, Segoe UI, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.5
  caption:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "20px"
    fontWeight: 400
    lineHeight: 1.25
    letterSpacing: "-0.005em"
  label:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.25
  mono:
    fontFamily: "IBM Plex Mono, ui-monospace, SF Mono, Menlo, monospace"
    fontSize: "12px"
    fontWeight: 400
rounded:
  xs: "2px"
  sm: "4px"
  md: "8px"
  pill: "999px"
spacing:
  1: "4px"
  2: "8px"
  3: "12px"
  4: "16px"
  5: "20px"
  6: "24px"
  7: "32px"
  8: "40px"
components:
  button:
    backgroundColor: "{colors.surface-raised}"
    textColor: "{colors.text-value}"
    rounded: "{rounded.sm}"
    height: "36px"
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.accent-on}"
    rounded: "{rounded.sm}"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
  stop:
    backgroundColor: "{colors.danger-stop}"
    textColor: "#ffffff"
    rounded: "{rounded.md}"
    height: "40px"
  topbar:
    backgroundColor: "{colors.surface-bar}"
    textColor: "{colors.text-value}"
    height: "48px"
  badge:
    rounded: "{rounded.pill}"
    typography: "{typography.label}"
  input:
    backgroundColor: "{colors.surface-field}"
    textColor: "{colors.text-value}"
    rounded: "{rounded.sm}"
    height: "36px"
---

# Design System: The Lab Instrument

Recorded from the built code on 2026-12-23: `libs/web/tokens.css`, `ui.css`, `status.js`,
`brand.js`, `provenance.js`, `motion.js`, `fonts/`, `apps/observatory/web/shell/shell.css`,
`apps/mission-control/src/mission_control/web/style.css`. The decisions and their reasons are the
UXS pages and are cited, not restated: [UXS-003](docs/uxs/UXS-003-the-instrument-look.md) (accepted
2026-12-21), [UXS-002](docs/uxs/UXS-002-design-concepts.md),
[UXS-001](docs/uxs/UXS-001-miniview.md). Token values live in the frontmatter and in `tokens.css`;
where the two ever differ, `tokens.css` wins and `libs/web/tests/test_tokens.py` fails. Light values
are the `light-` entries and the table below; the rest of the light set is in `tokens.css`
(`:root[data-theme="light"]`).

Built and decided are kept apart, as in UXS-003: every item below is **built** unless it says
**decided, not built**.

## Overview

**Creative North Star: "The Instrument"** (UXS-003 title and summary). The three apps (Mission
Control, the Observatory, the Workshop) look like one pro tool: IBM Plex in three cuts, one 13 px
base, dark first, a raised bar, flush hairline panes, and a footer that says where each number comes
from. Colour is for state and for data, never for decoration.

**Key Characteristics:**

- Dark is the default; light applies with `data-theme="light"` or when the system is light and the
  page sets no theme. Both are held to the same tests.
- Density changes control height and padding only, never type size (UXS-003 section 1).
- A status is glyph plus word plus colour; a data colour never marks a state (UXS-003 section 2).
- Provenance is part of the page: the footer names Real/Live, Derived, Not shown, Example.

## Colors

Cool blue-grey neutrals with one blue accent, one orange time cursor, and a separate status ladder
and data palette that never trade roles.

### Neutral (surfaces and text)

- **App / pane / raised / bar** (`--surface-0..3`): four steps. In dark the bar (`--surface-3`) is
  the lightest surface; in light it is the darkest (UXS-003 section 1). `--surface-field` is inputs,
  `--surface-hover` and `--surface-selected` the states, `--surface-paper` is white in both themes
  (a floor plan is shown on white).
- **Text** (`--text-1` value, `--text-2` label, `--text-3` hint): the tests hold value and label at
  4.5:1 and hint at 3:1 on every surface and the field, both themes.
- **Lines**: `--line-subtle`, `--line`, `--line-strong`, `--line-hover`, `--line-focus` (dark
  `#7cc4ff`, light `#1a6fc4`). A control's edge is `--control-border`, held at 3:1 on every surface;
  `--line*` is for panes and dividers only.

### Primary

- **Accent** (`--accent`, dark `#7cc4ff`, light `#1a6fc4`): selection, the primary button, the focus
  ring, the brand mark's ring. Text on the solid fill is `--accent-on` (4.5:1 held in both themes);
  text in accent colour is `--accent-text` or `--accent-ink`.
- **Time cursor "now"** (`--now`, `-soft`, `-on`, `-ink`, `-line`; dark `#ffb36b`, light `#d9711c`):
  the Observatory's current moment and its card (`.mo[aria-current]`). Orange, Observatory only
  (UXS-003 section 1).

### Danger

- **STOP** (`--danger-solid`, dark `#c93a30`, light `#c0392b`): the STOP button and its failure
  banner only; white on it is held at 4.5:1. Danger text elsewhere is `--danger-ink` /
  `--status-error-on`. An armed non-STOP button is `--status-alert`, not STOP's red (UXS-003 section
  3).

### Status ladder

Ten statuses, each `--status-<name>`, `-soft` (an opaque tint, the badge ground) and `-on` (the
word's ink). Held by tests: `-on` reaches 4.5:1 on its `-soft` and on surfaces 0 to 3 and the field
in both themes; live is at least 0.08 OKLab from warn (normal, deutan, protan); offline is at least
0.05 from unknown and neutral.

| Status | Glyph | Word | Used for (from `status.js`) |
| --- | --- | --- | --- |
| ok | ✓ | ok | reached, done, evaluated |
| info | i | info | running, queued |
| warn | ▲ | warning | timeout, stalled, a refusal, minor severity |
| alert | ◆ | alert | stopped by guardrail, trapped, reflex stop |
| error | ✕ | error | failed, interrupted, cliff stop, critical or major |
| unknown | ? | unknown | anything the tables do not name |
| stale | ◔ | stale | a value that is old |
| offline | ⊘ | offline | does not answer at all (grey, not stale) |
| neutral | – | neutral | a correct end that is not a problem: ended, cancelled, refused |
| live | ● | live | a live connection; the dot pulses, yellow with its own glyph |

Mapping tables are in `status.js` (`verdict`, `goal_state`, `severity`, `event`, `conn`). `unsure`
(`--status-unsure`) exists as a colour for a pinned part's ring and has no glyph or table entry.

### Data colours (never a status)

- **Plan-view drawing** (`--scene-*`, `--view-glow`, `--view-edge`, `--grid-line`, `--veil-label`):
  the map's wall, box, room, floor, grid, halo, label.
- **Plan and map data** (`--data-*`): belief `#4f8cff`, truth `#34c065`, plan (dark `#e6b400`, light
  `#a88c00`), obstacle `#f9601f`, drop `#be6fd0`, plus floor, depth, box, occupied, free, gap,
  contact, ring, hazard, body (`--data-body`). The semantic map (`--data-object`, `-landmark`,
  `-seen`, `-wedge`, `-area`) is the same in both themes. Axes: `--axis-x`, `-y`, `-z`.
- **Ramps** (`--ramp-seq-1..9`, `--ramp-div-1..9`, `--ramp-cat-1..8`): measured for OKLab uniformity
  and colour-blind separation.
- **Chart series** (`--chart-1..5`, `--chart-other`; 2026-12-27): in that order, neighbours told
  apart by a colour-blind reader. The first is also what earned, the second what cost; a colour
  belongs to the thing, not to its place, and its word stands beside it. At night a chart is
  thin bright lines over a faint ground, never a solid block: `--chart-fill`, `--chart-edge` and
  `--chart-strip` are the theme's strengths.
- **HUD** (`--hud-*`) and **3D scene** (`--scene-bg`, `-sky`, `-sun`...): the robot's-eye HUD is the
  same in both themes.

### Named Rules

**The Glyph-and-Word Rule.** A status is never colour alone: its glyph differs in shape, and its
word is written (`status.js`, `ui.css` `.ui-badge`). **The Two Palettes Rule.** `--status-*` marks
state; `--data-*` marks things drawn. A frame drop is a warning, not the drop hazard's magenta. A
test fails a status used as a data colour. **The Token-Only Rule.** Pages take colour from tokens;
`test_tokens.py` fails an app that declares a token or uses a colour literal outside its allowed
places, and fails the pre-v2 token names.

## Typography

**UI and numbers:** IBM Plex Sans (400, 500, 600), fallback system-ui. `--font-num` is the same face
with `font-variant-numeric: tabular-nums` (`.num`). **Mono:** IBM Plex Mono (400, 500): ids, code,
numbers and units in label and value rows, keys (`.ui-kbd`). There is no third face: a
headline is Sans 600 at 20 px, a sentence Sans 400 at 14 px, the debrief's too (the operator,
2026-12-27).

Files are in `libs/web/fonts/`, OFL, latin and latin-ext, served by `fonts.css`.

### Hierarchy (sizes actually in the token file)

- **Base** (`--fs-base` 13 px, 400, line 1.5 body or 1.25 controls): every app, both densities.
- **Scale**: `--fs-1` 11 px (hints, keys, units), `--fs-2` 12 px (labels, pills, badges, footer,
  mono values), `--fs-3` 14 px, `--fs-4` 16 px, `--fs-5` 20 px.
- **Caption over a view** (20 px, 400, `--text-2`, subject in `<em>` 600 `--text-1`; one sentence
  under it in the base size): the Observatory's `.caption`, status glyph and word in the status's
  `-on` ink.
- **Section label**: 11 to 12 px, 600, uppercase, letter-spaced .06em, `--text-2`/`--text-3` (`h2`,
  `.rtitle`, `.pop h6`).

**The One Base Rule.** 13 px for every app; only `--ctl-h` (24 or 36 px) and `--pad` (8 or 12 px)
change with density (UXS-003 section 1). **The Two Faces Rule.** Plex Sans and Plex
Mono on every page, never a serif (UXS-003 section 2). **The Number Rule.** A value is
Sans; a number, unit or id
is Mono (`.kv .v.n`, `.kv .u`). Pills and counts use the tabular Sans `.num`.

## Layout

- **Density**: Observatory `data-density="compact"` (control 24 px, pad 8 px); Mission Control
  `regular` (36 px, 12 px). Under 700 px, regular controls take a 44 px minimum tap target
  (`--tap-min`); touch buttons 56 px.
- **Space**: 4 px base, steps `--sp-1..8` (4, 8, 12, 16, 20, 24, 32, 40). Some pages also use
  literal 6, 10 and 14 px gaps.
- **Observatory run view**: a grid of bar 48 px, panes, the timeline, and a 30 px footer (`.app`
  rows); side panes `--left` and `--right` 280 px by default (page-local sizes, `--row` 22 px).
  Panes are flush with hairlines, no gutters.
- **Mission Control**: bar 52 px minimum (it holds STOP); the robots as tiles; a robot at work is a
  360 px conversation or panel and the view; breakpoint at 900 px (the view first, then the talk);
   700 px is the phone line (STOP 56 px tall).
- **Chrome breakpoints**: the app switcher folds to a menu under 720 px or when the bar is short of
  width; Commands loses its word under 1500 px and its key under 1000 px; the footer wraps and hides
  its keys under 1000 px.
- **Layers** (`--z-*`): base 0, sticky 10, popover 20, drawer 30, palette 40, toast 50, STOP 60
  (above everything).

## Elevation & Depth

Flat and tonal: depth is surface steps and 1 px hairlines. Shadows are for floating layers only:
`--elev-1` `0 1px 2px`, `--elev-2` `0 2px 8px` (menus, the switcher list), `--elev-3` `0 8px 24px`
plus `0 2px 6px`, all in `--elev-shadow`. A backdrop blur is used on the view header (`.vhead`,
`--veil-1`).

**The Flat-Panes Rule.** Panes are `--surface-*` steps divided by `--line`; they carry no shadow
(UXS-003 section 2, "flush hairline panes").

## Shapes

Small corners, one pill. `--radius-1` 2 px (crumbs, tiny chips), `--radius-2` 4 px (buttons, inputs,
popovers, segments), `--radius-3` 8 px (STOP, cards, thumbnails), `--radius-pill` (badges, pills).
Borders are 1 px; a control's border is `--control-border`. Focus is a 2 px `--line-focus` outline
with a 1 px offset and a 4 px `--accent-ring` halo.

## Components

### Top bar (`.ui-topbar`)

`--surface-3` ground, 1 px `--line` bottom border, **48 px** in every app and density.
Slots in order: brand mark and app switcher, crumbs, the page's segments and pills, STOP where the
app has one, then **Commands** and the theme switch. The right end is the same in every app
(operator, 2026-12-30): those two, 32 px, 12 px apart, 16 px from the edge; anything a page adds
stands before them, towards the middle.
`brand.js` fills brand, nav, crumbs and commands and refuses a slot that holds STOP.

- **Brand mark**: a 16 px ring in `--accent` with a dot in `--text-1`.
- **App switcher**: Observatory, Mission Control, Workshop, each a 16 px icon and its name, 32 px
  tall, no frame; the current is `aria-current`, filled `--surface-0`, its icon in `--accent-text`.
  Short of width the other two keep their icon only (`data-tight`); collapsed (`data-compact`) it is
  the current app with a caret that opens the list.
- **Crumbs** (UXS-003 rule 1): `<section ▾> / <thing>`; the section opens a menu of the app's
  sections; the last part is the page, `--text-1` 500. Examples are in UXS-003.
- **Commands** (rule 2): one 32 px button, icon, word "Commands" and `Ctrl K`; word hidden under
  1500 px, key under 1000 px. The palette loads only on first ask (`lazy.js`).
- **Theme switch**: a 32 px icon button in the `theme` slot, always last.

### STOP

Static in the app's own markup, never a kit component. Solid `--danger-solid`, white text, 700,
`--radius-3`, 40 px tall (56 px under 700 px), z `--z-stop`. STOP ALL is a transparent outline
variant. A STOP the robot did not confirm says "STOP NOT CONFIRMED" in a persistent banner
(`.stopfail`) (UXS-003 section 3).

### Buttons and inputs (`.ui-btn`, `.ui-input`)

Height `--ctl-h`, 4 px radius, 1 px `--control-border`, base size. Default on `--surface-2`; hover
`--surface-hover` with `--line-hover`; active `--surface-press`; disabled 50 % opacity. Primary is
the solid accent fill (`.ui-btn--primary`, Mission Control's `.btn.primary`). Danger is `-soft`
ground, `-on` word, `--status-error` border (not STOP's fill). Inputs sit on `--surface-field`.

### Status badge (`.ui-badge`)

Pill, `--status-*-soft` ground, `-on` word, 12 px, the glyph in the solid colour; glyph then word
(`status.js`). The live glyph pulses (`ui-pulse`, 5 x `--dur-slow`).

### Pills (rule 4, built in both bars)

Number first, then the word: "169.2 s ended", "3 up in the apartment", "15 fps". 1 px `--line`
outline, pill radius, `--text-2`, the number `--text-1` 500 (`.pill .num`). Heights differ:
Observatory 22 px, Mission Control 24 px.

### Label and value rows (rule 3)

Observatory `.kv`: label `--text-2`, value right-aligned in Sans, a number in Mono (`.v.n`), its
unit in Mono 11 px `--text-3`; a "derived" row's label is prefixed with a delta sign. Mission
Control `.kv` and `.kvgrid`: label `--text-2`, value `--text-1` 500.

### Provenance footer (`.ui-prov`, `mountProvenance`)

`--surface-1` ground, top hairline, `--text-3` 12 px, 30 px tall in the Observatory. Four fixed
words in this order: **Real** (or **Live** on a live page), **Derived**, **Not shown**, **Example**;
a page names only the words it has, and the page's own keys sit at the end. Values are text, never
markup.

### Moments, lanes, segments (Observatory)

`.mo` cards: 172 px, 8 px radius, `--surface-0`; the current one has a `--now` border and
`--now-soft` wash. Lane rows are tinted by their lane colour. `.seg` segmented controls:
`aria-pressed` selected is `--accent-soft` with an inset `--accent-ring`.

### Motion

Tokens `--dur-fast` 90 ms, `--dur-base` 160 ms, `--dur-slow` 280 ms, `--ease` `cubic-bezier(.2, 0,
0, 1)`. Every transition uses a token. Under `prefers-reduced-motion: reduce` (unless the page chose
full) or `data-motion="reduce"`, all three durations are 0 ms and `--ease` is linear. `motion.js`
stores `rl.motion` (auto, reduce, full), exposes `reducedMotion()`, `ms(token)` and `onChange`. The
live dot's pulse is the one looping animation; the tests check it stops under reduced motion.

## Do's and Don'ts

### Do

- **Do** take every colour, size, radius and duration from `tokens.css`; read the status via
  `statusOf(kind, value)`.
- **Do** write a status as glyph and word together, in the `-on` ink on `-soft` or a surface.
- **Do** set numbers, units and ids in Mono and values in Sans; put the number first in a pill.
- **Do** end each page with the provenance footer naming what is Real, Derived and Not shown.
- **Do** keep STOP outside the kit, static, above every layer.

### Don't

- **Don't** mark state with a data colour, or with colour alone.
- **Don't** set a serif on any page, or add a type size beside the 13 px base.
- **Don't** declare a token in an app, or use a colour literal in a page.
- **Don't** put a control's boundary in `--line*`; use `--control-border` (3:1).
- **Don't** use `--now` outside the Observatory.

Defects and drift present in the build and **not canonized** as rules: uppercase letter-spaced
section labels (the `h2`, `.rtitle` and `.pop h6` pattern) are carried, not endorsed for new
surfaces; `.pop`'s literal `0 6px 20px` shadow and the kit's literal `4px`, `6px`, `10px`, `14px`
and `30px` values sit outside the token scales; Mission Control's older `.prov`, `.badge`, `.state`,
`.mono` classes exist beside the `ui-` kit (UXS-002 migration).

## Code and UXS disagree

Recorded as found; neither is fixed here.

1. **`libs/web/fonts/fonts.css` line 3** is bare text ("Plex Sans is one variable file per
   subset...") after the closing `*/` of the header comment. It prefixes the next at-rule's prelude,
   so a browser may drop the first `@font-face` (Plex Mono 400 latin-ext). UXS-003 says nothing on
   it.
2. **UXS-003 section 2's heading** says "no page uses them yet"; the code uses them:
   `mountProvenance` is called from `apps/observatory/web/shell/shell.js`,
   `apps/mission-control/src/mission_control/web/app.js` and `apps/workshop/.../common.js`, and
   Mission Control's `index.html` writes the Commands button by hand (same markup as `brand.js`).
   Section 3 of UXS-003 already says these are built.
3. **Pill and number faces.** UXS-003 rule 3 puts numbers in Mono (`.n`); pills and Mission
   Control's counts use `.num`, which is Sans with tabular figures (`--font-num`). Observatory pills
   are 22 px, Mission Control's 24 px.
4. **Test counts**: UXS-003 says "88 checks" and "20 added" tokens; not re-counted here.

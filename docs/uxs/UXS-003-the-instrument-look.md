# UXS-003: the instrument look — Plex, one type size, and one chrome for the three apps

- **Status**: Accepted by the operator (2026-12-21), in a dialogue over four mockups and three
  advisor reviews. Implementation started the same day: the foundation (this page's section 1)
  is on `main` (4de298f8), the chrome's parts too (section 2); the pages are not.
- **Builds on**: [UXS-002](UXS-002-design-concepts.md) (the concepts, components and writing
  rules, which stay) and [ADR-0021](../adr/ADR-0021-one-design-system-and-3d-stage.md) (the
  tokens, the status ladder, density, STOP). Where this page and UXS-002 differ, this page wins.
- **Inspired by** Recce's mockups (the photogrammetry project's run and debrief pages): a pro
  CAD or photo tool's restraint, a provenance footer, and a debrief written from evidence.
- **Built and decided are kept apart.** "Built" names a file on a branch or on `main`.
  "Mockup" is one of the four pages shown to the operator on 2026-12-21 (Mission Control, the
  Observatory's run view and debrief by the robotics lab; the Workshop's live unit page by the
  computer vision session). The mockups are not in the repository.

## Summary

The lab's three apps look like one instrument: IBM Plex in three cuts, one 13 px base size,
dark first with a light theme held to the same contrast rules, a raised bar, flush hairline
panes, and a footer on every page that says what is real, what is derived and what is not
shown. The status ladder, the data colours, the ramps and the HUD keep today's values.

## 1. Foundation (built)

**Fonts.** IBM Plex replaces Inter and JetBrains Mono (`libs/web/fonts/`, OFL, latin and latin
extended; Sans is one variable file per subset):

| Token | Face | Weights | Use |
| --- | --- | --- | --- |
| `--font-ui`, `--font-num` | IBM Plex Sans | 400, 500, 600 | everything; numbers with tabular figures |
| `--font-mono` | IBM Plex Mono | 400, 500 | ids, numbers in label and value rows, code |

**One base size.** `--fs-base` is 13 px for every app. Density changes only the control height
and the padding (`--ctl-h` 24 or 36 px, `--pad` 8 or 12 px). This changes Mission Control from
14 px (UXS-002 section 2, "the operator's choice") and the Observatory from 12 px; the operator
chose it on 2026-12-21 ("yes on one base").

**Surfaces and text, both themes** (dark first; the light theme is held to the same tests):

| Token | Dark | Light | Meaning |
| --- | --- | --- | --- |
| `--surface-0` | #0b0d10 | #eef0f3 | the app |
| `--surface-1` | #111419 | #f8f9fb | a pane |
| `--surface-2` | #161a21 | #ffffff | raised |
| `--surface-3` | #262d3a | #e1e3e8 | the bar, a toast, the phone STOP bar: the lightest surface in dark, as before |
| `--text-1`, `-2`, `-3` | #e6e9ef, #9aa1aa, #7a818b | #161a21, #4f5868, #68707f | value 4.5:1, label 4.5:1, hint 3:1 on every surface |
| `--accent` | #7cc4ff | #1a6fc4 | selection, the primary button (its text 5.1:1 in light) |
| `--danger-solid` | #c93a30 | #c0392b | STOP only (white on it 5.08:1 in dark) |
| `--control-border` | #737c8e | #727b8b | a control's edge, 3:1 on every surface |

**New roles** (all names of tokens v2 kept; 20 added):

- `--now`, `-soft`, `-on`, `-ink`, `-line`: the Observatory's time cursor and the moment under
  it. Orange. Used only in the Observatory.
- `--status-live-line`, `--status-live-glow`, `--status-warn-line`: the borders and glow of a
  live or warn element.
- `--accent-ink`, `--danger-on`, `--danger-ink`: text in the accent or danger colour.
- `--data-body`: the robot's body in a lane.
- `--scene-wall`, `-box`, `-box-line`, `-room`, `-halo`, `--view-glow`, `--view-edge`,
  `--grid-line`, `--veil-label`: the plan view's drawing.
- `--seg-shadow`, `--track-faint`: a pressed segment, a faded track.
- `--kind-depth`, `-picture`, `-detect`, `-range`, `-light`, `-motion`, `-touch`, `-robot`
  (2026-12-27): what a sensor measures or a project is about. A kind is never a status and is
  never shown by its colour alone: two of them can look alike to a colour-blind reader, so its
  word or icon stands beside it. `test_kinds.py` keeps each one clear of the coloured statuses,
  the accent, `--now` and the map's data colours, all but `--data-free`: that one is a fill
  under the other marks, never a mark to tell apart. The `--ramp-cat-*` colours do not serve: they
  are told apart from each other only, and two of them sit on the live yellow and the error red.
- `--chart-1` to `-5`, `--chart-other`, `--chart-fill`, `-edge`, `-strip` (2026-12-27): a chart's
  series and how strong its ground is. A chart answers one question in the form that fits it: a
  share is stacked, an amount is a column, a sum with a sign is a bar from zero. Night and day
  differ in more than colour: at night the ground is faint and the line carries the value.
  Charts on one page that share an axis stand at the same point of it. `test_kinds.py` keeps
  neighbours apart.
- `--photo-ground`, `--photo-veil`, `--photo-ink` and `--photo-ok`, `-info`, `-warn`, `-error`,
  `-live` (2026-12-27): a word on a photo and its glyph. The same in both themes, because the
  photo is.

**What the tests hold** (`libs/web/tests/test_tokens.py`, 88 checks): contrast of text,
controls, STOP and the accent; live apart from warn; status never the value of a data colour;
the 3D colours apart under deutan and protan simulation. New with this page: every status's
`-on` reaches 4.5:1 on every surface, because the mockups use it as the ink of a status word
on a plain surface, not only on its `-soft`.

## 2. The chrome: the same on every page (decided and built; which pages use it: section 3)

**Built** in `libs/web`, tested by `apps/observatory/tests/test_look_ui_pages.py`:
`mountTopBar` takes `crumbs` and `commands` (both optional, each with its own slot) and
returns `setCrumbs`; `provenance.js` has `mountProvenance` with the four words; `ui.css` has
the crumbs, the Commands button, the footer and the ring-and-dot mark. A page passes them when it
is rebuilt: the Observatory's run view, Mission Control and the Workshop do (section 3).

The operator chose these four rules on 2026-12-21:

1. **Crumbs** are `<section ▾> / <thing>`: "Runs ▾ / Microduck / Exploration of the
   apartment", "Robots ▾ / Microduck", "Inventory ▾ / OAK-1". The section opens a menu of the
   app's sections.
2. **One command affordance**: a "Commands" button with its `Ctrl K` key, in the bar before the
   theme switch; under 1500 px only the icon and the key show, under 1000 px only the icon.
3. **Label and value rows**: the value is in Sans; numbers, units and ids are in Mono (`.n`).
4. **Pills put the number first**: "169.2 s ended", "3 up in the apartment", "15 fps".

And with them:

- **The bar** is `--surface-3`, 48 px: the brand mark, the app switcher in every app, the
  crumbs, the page's own segments, the pills, STOP in Mission Control, then Commands and the
  theme switch, which end the bar at the same place in every app (operator, 2026-12-30).
- **The footer** says where every number on the page comes from, in four words: **Real** (or
  **Live** on a live page), **Derived**, **Not shown**, **Example**. A mockup lists every
  invented part under Example.
- **The caption** over a view: a 20 px Sans line in `--text-2` with its subject in `--text-1`
  600; one sentence under it.
- **No serif on any page.** The debrief, the comparison, the evaluations and the training pages had
  their headlines and sentences in IBM Plex Serif until 2026-12-27, when the operator had it
  removed: a headline is Sans 600 at 20 px, a sentence Sans 400 at 14 px.
- **Status by the ladder** (`libs/web/status.js`): a rule that stopped the robot is an error
  with its glyph and word; a refusal is a warning; a reached goal is ok. A data colour never
  marks a state (a frame drop is a warning, not the drop hazard's magenta).

## 3. The pages (mockups; not built)

- **The Observatory's run view**: the map in the middle under a caption that names the moment;
  a strip under it with two views, **Moments** (cards for what a rule or the analysis marked)
  and **Lanes** (World, Body, Senses, Mind against time); the moment's facts on the right.
  Every control of today's page stays (the operator, 2026-12-21): the scene and run pickers are
  the crumbs (`Scenes / <scene ▾> / <run ▾>`); Explorer and Watch join a page switch beside
  Run; the run's facts are number-first pills; Top, Three, 3D and World, Map are in the map's
  tools (on a phone, under 600 px, in Commands and on their keys only); Export, Help, the
  layouts and the overlays are behind Commands; the Streams tree becomes the Layers list with
  its search; the right pane keeps its four tabs. **Built: the bar, the caption, the footer and
  the Layers name** (`shell.js`, `shell.css`; the caption is the last event's rule, anomaly or
  kind and the reason or summary the run recorded, nothing written that the run did not record;
  each layer keeps its data-coloured icon, richer than the mockup's swatch) and **the right
  pane's rows** (a value in Sans, a number and its unit in Mono, `.kv .v.n`) and **the timeline's
  Moments | Lanes switch** (a card for each decision, anomaly or notable event, in the run's words;
  the timeline opens on Moments, the operator's choice of 2026-12-22, and the choice is not
  remembered; Loop moved into the speed menu to give the switch its room); the
  bar is 48 px and the footer 30 px. The rest is not.
  **An advisor's review against the mockup (2026-12-22) and its fixes, built:** the caption
  carries its moment's status, the ladder's glyph and the rule word in the status's ink, each
  stop by its own status (a cliff stop an error, a reflex stop or a trap an alert, a refusal a
  warning; the moments' dots were calling every stop an error); it sits under the 3D view's
  camera toolbar and gives way to the eye's HUD, which says the same moment; the time cursor is
  `--now`, as the current moment is; the view header's title gives way before its segments; the
  watch page's bar names the scene and the run as words and its switch has Watch current, Run
  the link back at the same moment. Kept as differences: the Layers tree for the mockup's flat
  rows, the right pane's four tabs, the pills without the mockup's derived counts (not built).
  The mockup's "Timeline follows" choices (decisions only, furthest from truth) are new
  features, not today's controls: not built, not decided.
- **The Observatory's debrief** (a new page): the run in sentences, each with its numbers
  underlined and its pin on the map; a sentence whose evidence rests on a scene the run did not
  record is dashed and says so; "What held", "What was weak", "Try next run".
  **Built (2026-12-23, RFC-0050 step D-2):** `/debrief/<robot>/<scene>/<run>`: the sentences
  left in Sans with their numbers underlined in Mono and a status mark (held ok, weak a warning,
  a fact neutral), the map (the run view's top view: the scene, the truth's track, numbered pins;
  claims at one place share a pin) in the middle, the evidence and "How this was written" right,
  one column on a tablet or a phone; the bar's switch Run, Debrief, Watch (the run view's has
  Debrief too); the footer's Real, Derived, Not shown. Kept as differences from Recce's mockup:
  no label over the headline, no coloured left border on a sentence (the craft floor's bans). The
  Commands button, the belief track, "Try next run" and "Ready for" built 2026-12-23 (D-3 and
  after).
- **Mission Control, since 2026-12-29 (RFC-0063 section 12)**: the first page is the robots as
  pictures with their state; a robot at work has the conversation at the left (360 px) and its world
  at the right, in 3D or as the map; where it runs is chosen from pictures of the worlds; the older
  sections are panels in the conversation's place, so the map stays beside them. On a phone the view
  comes first and the box to write in stays above STOP. What follows is the page before it; the bar,
  STOP and the folds are as described there.
- **Mission Control before that**: the robot list left, the map and its runs in the middle, the
  goal right;
  every control of today's page kept, the rare ones folded with a summary; previews of STOP not
  reaching the robot, a stale state and an offline robot.
  **Built: the bar** (`Robots / <robot ▾>` crumbs, the nav's link and the picker; pills for the
  connection, how many robots are online and the alarms; the one Commands button; STOP
  unchanged; on a phone a back chevron and no online pill), **the caption over the map** (the
  chosen robot and what it does, one sentence of its state), **the robot's runs under the map** as
  cards and **the provenance footer** (Live: the robots from this machine's gates; Not shown: an
  offline robot's state now, or the runs when no Observatory is named). The right column's folds
  were built before this page.
  **An advisor's review against the mockup (2026-12-22) and its fixes, built:** a STOP the robot
  did not confirm says "STOP NOT CONFIRMED" in the alert that stays until dismissed, as a STOP
  not sent does (it was a toast gone in 7 s; the per-robot STOP, STOP ALL and an alarm's STOP); an
  armed button is `--status-alert` under the pointer too (it took `--danger-solid`, STOP's red);
  the overview's crumbs are "Robots / Microduck"; on a desktop the map and goal lose their section
  bars (the caption and the question head them), empty hints take no room, the map leaves the
  first screen to the robot's runs and the footer stays at the bottom; the robot rows' labels are
  `--text-2` and their values right, regular, numbers in Mono; "Set it yourself" is folded under
  Plan, now the pane's primary, and a map tap, a start-pose tap or an object's "use" opens it; on a
  phone STOP ALL is left and the robot's STOP right, as on a desktop and in the mockup (the
  operator, 2026-12-22); STOP, its answers and an alarm's STOP name the robot by its label, with
  its id when two robots share one ("STOP Microduck", "STOP Fake robot (fake-2)"), the id in the
  tooltip. **Built 2026-12-22, the last of the mockup's list:** one fold in the goal column and
  under the map (a hairline above, the chevron, the title, the summary on the right: Set it
  yourself, Expect and limits, Name and folder, Library, Areas and objects, Events, Place and
  layers); the mockup's preview of the failure states as staged screenshots
  (`scripts/look_shots.py`: control-stopfail-staged, control-stopunconfirmed-staged,
  control-stale-staged, control-offline-staged), not as a switch on the live page, where a
  pretend STOP failure could be taken for a real one; and what those shots showed: a robot the
  page judged offline by its age still had the light "online", the bar's count and the caption
  "is idle". The light, the dot, the row's line, the count and the caption now follow the same
  freshness as the age ("Microduck is not answering", "Microduck's state is 13 s old").
- **The Workshop's device page** (rebuilt 2026-12-28; it was three columns, a row of tabs and a
  strip on one screen): the live picture is the page. Its card holds the live mark, the view
  switch and a sentence about what it sees, and is whole at 1440 x 900. Beside it stand what the
  sensor sees and four lines that open in place (Streams, Settings, Numbers now, Checks); under
  both, the recordings, presets, learning, what happened, how it works and the record, one line
  each. A line says what it holds before it is opened. Record and Snapshot are at the top. A device
  whose record differs opens with Checks first. Without a reader the picture is the model's and
  the page says why. A sensor's page has the same shape. The entries below about the unit page
  keep the layout of their day.
- **The Workshop's lists as picture tiles** (2026-12-27, the operator's direction; My devices,
  Projects, Sensors, Drivers and Learn built): a list page opens as tiles, a 16:9 picture with one
  state on it, the name, one line and the kinds in their colours, and switches to the list for
  sorting and comparing; the choice is kept. Little is on screen at once: the search and the
  kinds, the rest behind "More filters". A lesson's picture is a drawing of its idea on the
  tokens' colours. One driver and one lesson open as an inner view: the picture large at the left,
  what matters most at its right, the detail below. Find devices is a list of what was found, each
  with its model's picture, its state and its actions, and folds for what is missing and who
  looked. The parts are UXS-002's `rl-item`, `rl-tools`, `rl-head`, `rl-fold` and `rl-empty`. The
  names on screen changed with it: Inventory is My devices, Discover is Find devices, and the
  section menu starts with Projects. The entries below keep the names of their day.
- **The Workshop's shell** (built 2026-12-22, step 1 of its rebuild): on every Workshop page the
  bar (the brand and switcher, the crumbs `<section ▾> / <thing>` with the menu of Inventory,
  Sensors, Discover and Drivers, number-first pills, the Commands button with its `Ctrl K` before
  the theme icon: the word under 1500 px gone, the key under 1000 px gone), the provenance footer
  (Live, Derived, Not shown; no Example), flush hairline panes, and compact density on a desk,
  regular under 720 px. **The Commands palette
  (built 2026-12-22, the last of the mockup's list):** libs/web's palette, loaded the first time the
  button or Ctrl/Cmd+K asks for it and never by a first paint; its verbs go to Inventory, Sensors,
  Discover and Drivers, open a unit or a sensor page from the API's lists (asked for at each
  opening), switch the theme, and on a unit page press the page's own controls (each stream's
  switch, Record and Stop, Snapshot, Fit to screen, the four tabs, Re-record from the device, which
  asks for a second Enter) and on Discover "Look again"; a verb is listed only while its control
  can be pressed. Learn verbs built 2026-12-23 (Go to Learn, and Open lesson X for each lesson the API
  lists). Not built: Kinds
  verbs (Kinds is a tab of Sensors, not a page of its own), and the mockup's
  palette had no verbs of its own to carry over. **Discover, Drivers and the
  first run built (2026-12-22, steps 8 to 10):** Discover as four groups of rows with the API's
  counts, Drivers as a list of readers and the chosen reader's detail with the API's summary, a
  "Get started" panel on an empty Inventory with the reader's start command, and the empty states
  of Drivers, Sensors and Discover. Not built from the mockup there: a search and the groups'
  "Show more", "Start a draft page", place suggestions, a next-free label, the unreachable
  reader's "likeliest causes", the readers' count lines, and "step N of 10" (nothing in the
  Workshop knows it). **The lesson screens (built 2026-12-23, RFC-0049 step 6):** a Learn
  page (the bar's section menu gains Learn) stacks every lesson in `lessons/order.json`
  order, each with an anchor of its
  own, its sensors as links, a button for each sensor it covers (the numbers in its words are that
  sensor's), its sections one at a time, its numbers, its checks and its credits, all from
  `/lessons/{id}`; "How it works" is a fold of a sensor page and a tab of a unit page (a unit with
  no reader has the tab row with that one tab) for the lessons that cover the model, drawn for that
  sensor with a link to the lesson on Learn, and is absent when no lesson covers the model. It fits
  the unit page's one screen: the panel scrolls inside itself.
  **The unit page fits one screen (built 2026-12-22, steps 11 and
  12):** at 1440 x 900 the page does not scroll (the bar, three columns, the strip at 168 px and the
  footer have their heights, and a column that holds more scrolls inside itself), the centre shows
  one frame at a time with the viewer's own switch (Colour, Depth, Point cloud, Wipe, Side by side)
  and Overlays button in the view toolbar under the frame, and every Workshop page was audited at
  390 px for sideways scroll, 44 px targets and clipping. **The unit page's centre polished
  (built 2026-12-22):** the viewer is mounted with `chrome: false`, so the centre has no identity
  line (the Details column has those facts), no panel title and no Stats panel, and the depth
  range, the region form and the confidence floor are in the viewer's Depth controls and Overlays
  popovers; the frame has the stream's own aspect ratio and takes the centre's width or height,
  whichever binds (699 x 524 px for the fake's 4:3 at 1440 x 900, 854 px wide for a 16:10 camera,
  from 530 x 397); the tabs (Record, Presets, Learning the camera, Runs) are a compact row under
  the view toolbar, all closed until one is asked for, and the open one takes the room it needs
  (at most 40 % of the centre) from the frame; the caption is a sentence from the received values
  (the best box's label and distance, else the nearest, else the stream line); Fit to screen is
  the view's full screen; the newest Moment is the current card and says "now" for a minute; the
  footer wraps to two lines. A side-by-side review added (2026-12-22): a setting is its name in
  words (the reader's name, the vocabulary has no label), the control on the right and the
  sentence under it; the streams are round switches named from the kind table (the reader's name
  in the tooltip) with a note where the stream has one; the moment has the frame number, each
  stream's size and encoding as received, rows named in words and a Nearest row tagged
  "derived"; a unit with no reader keeps its Streams list, switches off and disabled, and says
  why once; a run's Moment is its kind and a short line, the run's key in the tooltip; on a phone
  the live, rate and dropped pills are a row under the bar's title. Not built from the mockup on
  that page: the viewer makes one element for each readout, so the nearest is in the stats line
  unless the caption already says it; the caption is not laid over the frame and the legend and
  scale row are not drawn; the Moment cards do not list a run's streams (the Observatory's run
  list does not give them); a setting's title is the reader's name made readable, so "Fake
  noise mm" where the mockup has "Depth preset" from a hand-written label; the tabs are the
  Workshop's, which the mockup has no place for; on a phone the frame is the page's width and
  the tabs open below it.

## Not covered

- Closed 2026-12-22: the light theme's plan yellow was #e6b400, 0.057 and 0.046 from live
  (#c9a800) under colour-blind simulation and 1.58:1 on the scene. It is now #a88c00, 3:1 on the
  scene's background and floor, at least 0.092 from live and 0.045 from every other 3D colour
  under both simulations (`libs/web/tests/test_tokens.py`, the plan against live). The dark
  theme's plan is unchanged. The live yellow itself stays under 3:1 on white, so since 2026-12-23
  the live badge's glyph and a 1 px edge take `--status-live-mark` (#635200 in light, 6.7:1 or more
  on every light surface; the dark theme's yellow in dark).
- The Workshop is integrated with the other two apps in look only. Its recordings are not runs,
  it reads its own installation file and there are no links to or from it; the decisions exist
  (RFC-0042, RFC-0043, ADR-0042, RFC-0046) and the work is the computer vision session's, after
  its science documents.
- Phone layouts were checked for Mission Control's STOP banner and, at 390 px, the Workshop's
  pages; 1920 px layouts were not
  reviewed. No page was tested by a person with a screen reader.

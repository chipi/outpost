# RFC-0048: One map, and the world chosen at bring-up

**Status:** Accepted and built (W1 to W5), 2026-12-21: the operator approved the build ("Go").
The model (section 2) is the operator's, accepted the same day ("Yea this is the right model"),
after asking: "What's the difference between the site and the stored map? … It's not clear … how
the map below the apartment maps to any of them", then "All of this looks very complex. We need to
simplify. Also, why would robot bring a scene in the installation file? That completely makes no
sense." Section 4 says what each step built. The advisor reviewed it the same day (verdict
"rework" on points 2, 4 and 6 and the steps; the model stands); its findings are folded into
points 2, 4 and 6, section 3, the steps and the questions.
**Date:** 2026-12-21
**Builds on:** [ADR-0040](../adr/ADR-0040-the-core-path.md) (decisions 4 and 11: a robot, then an
environment; the host service), [RFC-0040](RFC-0040-locations-and-prior-maps.md) (sites, stored
maps, the map a run plans on), [UXS-002](../uxs/UXS-002-design-concepts.md) (Mission Control's
redesign, steps 1 to 7).
**Amends:** ADR-0040 decision 11 (an installation entry no longer names a scene or a spawn),
RFC-0040 section 3.1 (sites are places for real robots; the run's map is the map shown), and the
redesign's step 6 (the scene comes from the bring-up, not from the entry).

## 1. The problem

Mission Control's home map has four sources of a map, in two places, and none says how they relate:

| Control | What it is | Where it comes from |
| --- | --- | --- |
| Site (map toolbar) | a place the operator defined: areas, objects, stored maps, a dock | `PUT /robots/{id}/site`, `sites.py` |
| Stored map (map toolbar) | one of the site's saved grids, drawn under areas and objects | `maps.js`, the site's maps |
| Scene (map toolbar, step 6) | the simulator's world, drawn under everything | the installation entry's `scene`, through the Observatory |
| Map (Goal pane) | the map a run plans on: live, the scene, a stored map | `GET /robots/{id}/map-choices` (`core.py:557-580`) |

The scene, the world a simulated robot runs in, is set in the machine's installation file, per
robot and environment (`runfile/installation.py:64`, `ENVIRONMENT_KEYS` `scene` and `spawn`;
`:278-282`). Changing the world a robot runs in means editing a configuration file by hand: the
duck had no apartment until its entry was edited on 2026-12-21. The host service's `up` already
takes a scene per bring-up (`outpost-host up --scene`, `simhost/cli.py:131`; ADR-0040 section
"interfaces": `up {robot, environment, scene?}`); the entry's is only the default it falls back to
(`simhost/drivers.py:92`).

## 2. The model (the operator's)

1. **Where a robot runs is chosen when it is not up, on its card, in two steps** (the operator
   asked how and when, 2026-12-21): first where, its simulator or the real robot (the simulators
   its registration names: one each today, Pollen for the duck, MuJoCo for the LEGO robots); then,
   for a simulator, which world. Bring up starts it there. While it is up the card shows both
   read-only; changing either is Take down, choose, Bring up. The worlds are the Observatory's
   scenes that are not a challenge's (`GET /api/v1/scenes`, `kind` not `challenge`). The
   installation file names no world.
2. **Where it starts is the world's.** A scene names a start per robot, with a default:
   `starts: {"duck": [0, 0, 0], "default": [0, 2.3, 1.5708]}` (metres, radians, the scene's
   frame). The installation file names no spawn. A scene with no `starts` starts every robot at its
   origin. `starts` replaces the content scene's single `start` (`outpost_runner/scene.py:120`, read
   by `simhost/drivers.py:99-106`), kept as an alias for one release: one start mechanism, read from
   a file or content alike. A start pairs a world and a robot, so it is the world's, not a profile
   value (rule 1 holds). `starts.duck` is Pollen's fixed dock (the duck cannot be placed:
   `drivers.py:309-320`, `:381`); a scene naming another start for the duck is refused `bad_scene`
   before the simulator restarts.
3. **A real robot has no world.** Its map is its live map, or the stored map of the place it is
   in.
4. **Places are chosen for real robots only.** "Site" is renamed "place" on the page. A real
   robot's place is chosen on its card. A simulated robot's place is derived, never chosen: one
   site per world id, created at bring-up, its areas seeded from the scene's `rooms`
   (`runfile/scenefile.py` reads them). Goals, areas, objects, no-go guardrails and docks keep
   working through the site as today (`missions/goals.py:52`, `core.py:468-483`, `sim_duck.py`'s
   site `home`); the card just has no Place chooser for a simulator. With no place defined, nothing
   about places is shown.
5. **One map, no dropdowns on it.** One line under the map says what is drawn: "The simulated
   apartment (MuJoCo)", "Live map", "Kitchen flat: stored map 'ground floor'". Layer checkboxes go;
   areas and objects are drawn when the robot's place has them.
6. **The map drawn and the map planned on are named together, and neither is a choice on the
   home page.** The map drawn is the world or the place's stored map, else the live map. The map a
   run plans on is the robot's live map when it builds one (the duck, `core.py:575`) or when the
   goal's kind needs one (`LIVE_MAP_KINDS`: explore, inventory, go_to_object,
   `runfile/navcontract.py:36`); otherwise the drawn map (the NXT and EV3 in a world,
   `core.py:577`; a real robot at a place with a default stored map). The line under the map says
   both: "The simulated apartment · the duck plans on its live map". The Goal pane's Map choice
   goes from the page; `map_mode` and `map` stay in the goal-runs API (MCP, tests).
7. **What stays:** the frame rule of step 6 (a robot's pose is drawn on the world only in the
   world's frame: a placed start, or the duck's dock); the truth rule (ADR-0022: the world reaches
   the simulator, never the navigator); the Observatory as the only reader of scene files for
   Mission Control (AGENTS.md rule 3).

## 3. What changes

| Piece | Today | After |
| --- | --- | --- |
| Installation entry | `robot, environment, host, scene, spawn, …` | `robot, environment, host, …`; `scene` and `spawn` read with a warning for one release, then refused |
| Scene format | a content scene's `start` | `starts`, an optional field, no version bump (`check_version`, `runfile/scenefile.py:94-98`, refuses any version but 1 in every reader; ADR-0034 decision 3); the apartment's checksum changes, so `changed_since` fires on old runs |
| Host service `up` | `scene?` defaults to the entry's | `scene` required for a simulator, by id from Mission Control (a content scene is renamed by checksum, `drivers.py:413-421`), by content from the batch courses; the start from `starts`; the referee's `"apartment"` fallback goes (`drivers.py:422`, `navapi.py:829`); the 409 `no_scene`/`no_spawn` texts reworded |
| Host service status | `{state, environment}` | adds `scene` (the id) while up, so Mission Control can say which world runs |
| Mission Control robot card | Environment chooser | "Environment · world" chooser (`real`, `mujoco · apartment`, …); Place chooser for a real robot |
| Mission Control map | Site, Stored map, Scene/Map/Objects/Areas | the map and one line saying what it is |
| Goal pane | Map choice | none |
| `GET /robots/{id}/scene` | the entry's scene and spawn (`robotscene.py:30-38`, `environments.py:227-230`) | the host service's status: the running world, and `starts[robot]` from the Observatory |
| Sites | chosen for any robot | derived per world for a simulated robot (point 4); `set_dock_if_unset` (`sites.py:153`) sets a world site's dock from `starts` |
| Documents | | `apps/mission-control/CONTRACT.md` (scene, map-choices, site routes), `docs/architecture.md`, ADR-0040, RFC-0040, AGENTS.md's core model |

The runner's batch courses keep sending their challenge scenes by content (ADR-0040 decision 6):
they never read the entry's scene.

## 4. Steps (each with its tests; mockup first)

- **M0** The mockup of the robot card and the map, for the operator's review (no code).
- **W1** `starts` in the scene format (optional, no version bump), `start` its alias; the apartment
  gets the duck's dock and the LEGO robots' corridor start; the Observatory serves `starts`.
  Tests: `runfile` scene tests, the Observatory's scene route.
- **W2** The host service: `up` takes a scene id or content and the start from `starts`; the duck's
  `bad_scene` refusal; its status names the scene; the referee's `"apartment"` fallback goes; the
  entry's `scene` and `spawn` read with a warning and still win when `up` names no scene. Tests:
  `libs/simhost/tests/test_service.py`, then `make test-core-path` for the duck and the NXT.
- **W3** Mission Control: the two-step card (run it in, world, Bring up; read-only while up);
  bring-up sends the world id; the scene route and `environments.py` read the service's status; a
  world's site derived at bring-up. Tests: `test_environments.py:141`, `test_robot_scene.py`,
  `corepath.py` (`S.spawn` from the status), `sim_duck.py`, `sim_savemap.py`, `sim_deployed.py`;
  `make test-core-path` again.
- **W4** Mission Control: places on a real robot's card; the toolbar's dropdowns and checkboxes
  go, the line names the map drawn and the map planned on; the Goal pane's Map choice goes.
  Tests: `test_environments_page.py:126-128` (`#layer-scene`), the page tests, CONTRACT.md.
- **W5** The installation file (this machine's; the lab does not run on the Mac mini, the operator,
  2026-12-20, so it has none): `scene` and
  `spawn` removed, each with the operator's go; then the warning becomes a refusal. ADR-0040
  amended (decision 12), AGENTS.md's core model point 3, RFC-0040, `docs/architecture.md`.

Rollback: W1 to W3 keep the entry's fields readable, so a revert of any step needs no edit of the
installation file until W5.

**Built:** W1 (2026-12-21): `starts` in `runfile.scenefile` (`start_of`, `Scene.start_for`,
checked in `from_dict`: a pose each, inside the bounds), the content scene's `start` read as every
robot's; the apartment's `starts` (the duck at its dock, every other robot at the corridor's
`[0, 2.3, 1.5708]`); `libs/runfile/tests/test_scenefile.py`. The Observatory serves a scene as its
data folder holds it, and `provide` never replaces a copy, so the deployed Observatory shows
`starts` only after `observatory scene apartment` copies the file again (W3, with the operator's
go: old runs of the apartment then read "changed since"). Nothing reads `starts` yet (W2).

**Built:** W2 (2026-12-21): the host service takes a scene by id (`service.scene_by_id`:
`scenes/<id>/scene.json`, 404 `no_such_scene` for an unknown one) in `up` and `place`; the start
of an `up` is worked out once (`service.start_of`): a named scene's `starts`, else the entry's
`spawn` (a line on stderr says to move it into the scene), else the entry's scene's `starts`;
`/environments` gives an up robot's `world` (the scene's id) and `start`; the duck's dock is the
job's start (`drivers._dock`, the entry's `spawn` for a job with none), and a scene that starts
the duck away from Pollen's dock, the scene's origin, is refused 400 `bad_scene` before anything
starts. Kept for W5: a duck brought up with no scene runs in Pollen's own world, the apartment,
and the referee's `--scene apartment` default stays right for it; both go when the entries lose
their scenes. Tested: `libs/simhost/tests/test_service.py`, `make ci-fast`, `make test-core-path`
for the NXT (pass) and the duck: the first duck run failed one of about 170 checks (sim_duck's
priming walk refused "no room to turn, 0.10 m", a goal with no placement and no host-service
call), the rerun passed every check; the main branch was not run for comparison.

**Built:** W3 (2026-12-21): Mission Control's card chooses in two steps while the robot is not
up ("Run it in": the simulator or the real robot; "World": the Observatory's worlds, the entry's
scene first), and says both read only while it starts or is up; Bring up sends the world, read
when it is pressed (`POST /robots/{id}/environment {world}`, `bad_world`, `world_for_real`);
`GET /robots/{id}/worlds` lists the Observatory's scenes that are not a challenge's seed, an
evaluation's copy or a scene sent by content (`worlds.py`); an environment row says the `world`
and `start` the host service gives; `GET /robots/{id}/scene` reads the running world (`running`);
bringing a robot up in a world puts it at the world's site, made the first time (kind
`world <id>`, the scene's rooms as areas, its dock where the scene starts the robot). Tests:
`test_environments.py`, `test_robot_scene.py`, `test_environments_page.py`; CONTRACT.md.

**Built:** W4 (2026-12-21): one line over Mission Control's map says what is drawn (the world
by name, the place's stored map, the given map, or the live map) and what a run plans on (the
Goal pane's choice, else the server's default). The place, its stored map and the four layers
moved from the toolbar into a fold under the map, "Place and layers", closed, its summary saying
how they are set ("no place · no stored map · all layers"); the Goal pane's map choice moved into
its "Expect and limits" fold as "Plans on". Folded, not removed as point 5 says: UXS-002 rule 4
(the operator: never drop an existing control in a redesign, fold it). "Site" reads "Place" on
the page; the API keeps `site`. Tests: the page tests open the folds through
`pageboot.open_map_more` and `open_limits`. Point 4's place chooser followed on 2026-12-21: a real
robot's card has a Place step (the operator's places, a world's left out), and the fold's place
chooser is read only for a robot up in a world; the card's World and Place selects are read by one
delegated handler, since the card is reconciled in place and an element keeps its listeners.

**Built:** W5 (2026-12-21, the operator's go for each live step): this machine's installation
lost its entries' `scene` and `spawn` (backed up first), the host service restarted on the W4
commit, `observatory scene apartment` gave the deployed Observatory the apartment with its
`starts` (its old runs now read "changed since"), the W4 commit was deployed (`DEPLOY PASS`,
`SMOKE PASS`), and the deployed Mission Control brought the duck (Pollen, `[0, 0, 0]`), the NXT
and the EV3 (MuJoCo, `[0, 2.3, 1.5708]`) up in the apartment. Then the code: an entry with `scene`
or `spawn` is refused (`runfile.installation`, `WORLD_KEYS`); a simulated `up` with no scene is
refused 409 `no_scene` (the referee's `apartment` default gone); the start is the world's alone,
kept in the up record for a restarted service; Mission Control's scene route and default world
read only the world a robot is up in, and the world list leaves out a scene of kind `no layout`
(an imported run's "unmapped", which the deployed list showed); `outpost-host up --scene` takes an
id; the runner's courses bring a robot up in their `--scene`, and an evaluation's private host
sends the arm's own apartment by content with its single `start`, which an arm from before this
RFC reads too. ADR-0040 amendment 7, AGENTS.md's core model, `docs/architecture.md`,
`apps/mission-control/CONTRACT.md` and `libs/simhost/README.md` say so.

## 5. Open questions

1. **Areas and objects in a simulated world.** Closed by point 4: a world's site, derived at
   bring-up, holds them; no second store.
2. **Which stored map a real robot's run uses** when its place has several. Recommended: the
   place's default; another is chosen on the robot's page, not on the home map.
3. **The world chooser's list.** Recommended: the Observatory's non-challenge scenes that the
   robot's simulator can build (the duck's needs `floors` or `bounds`; MuJoCo's any).

## Not covered

What W5 changes for an evaluation (RFC-0045): its arm's robot is brought up in the apartment sent
by content, so the run's scene is named by the content's checksum (`scene-…`) where it was
`apartment`, and the duck runs in a world built from the lab's apartment file where it ran in
Pollen's own; a comparison across W5 compares those too. Not run: an evaluation pass on an arm
from before RFC-0048. On `real` the referee runs in `unmapped`, the no-layout scene
(`scenes/unmapped/scene.json`: no rooms, boxes or hazards; the name the importer gives a real run
with no map), and its `--scene` has no default any more. How a real robot's place is set up
(RFC-0040's import of floor plans stays as it is, on the robot's page); several robots in one
world at once (ADR-0040 amendment 3: each its own simulator); Gazebo or other simulators' worlds.

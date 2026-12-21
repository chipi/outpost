# RFC-0048: One map, and the world chosen at bring-up

**Status:** Proposed, 2026-12-21. The model (section 2) is the operator's, accepted the same day
("Yea this is the right model"), after asking: "What's the difference between the site and the
stored map? … It's not clear … how the map below the apartment maps to any of them", then "All of
this looks very complex. We need to simplify. Also, why would robot bring a scene in the
installation file? That completely makes no sense." The mockup and the build steps (section 4) are
for the operator's review. Nothing in section 2 is built.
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

1. **A simulated robot is brought up in an environment and a world, chosen together.** "MuJoCo ·
   apartment" is one choice on the robot's card. The worlds are the Observatory's scenes that are
   not a challenge's (`GET /api/v1/scenes`, `kind` not `challenge`). The installation file names no
   world.
2. **Where it starts is the world's.** A scene names a start per robot, with a default:
   `starts: {"duck": [0, 0, 0], "default": [0, 2.3, 1.5708]}` (metres, radians, the scene's
   frame). The installation file names no spawn. A scene with no `starts` starts every robot at its
   origin.
3. **A real robot has no world.** Its map is its live map, or the stored map of the place it is
   in.
4. **Places are for real robots.** "Site" is renamed "place". A real robot's place is chosen on its
   card, beside its environment; a simulated robot has none (its world is its place). With no place
   defined, nothing about places is shown.
5. **One map, no dropdowns on it.** One line under the map says what is drawn: "The simulated
   apartment (MuJoCo)", "Live map", "Kitchen flat: stored map 'ground floor'". Layer checkboxes go;
   areas and objects are drawn when the robot's place has them.
6. **A run plans on what the map shows.** The Goal pane's Map choice goes: a simulated robot plans
   on its world (today's default, `core.py:577`), a real robot on its place's default stored map,
   else its live map.
7. **What stays:** the frame rule of step 6 (a robot's pose is drawn on the world only in the
   world's frame: a placed start, or the duck's dock); the truth rule (ADR-0022: the world reaches
   the simulator, never the navigator); the Observatory as the only reader of scene files for
   Mission Control (AGENTS.md rule 3).

## 3. What changes

| Piece | Today | After |
| --- | --- | --- |
| Installation entry | `robot, environment, host, scene, spawn, …` | `robot, environment, host, …`; `scene` and `spawn` read with a warning for one release, then refused |
| Scene format | no starts | `starts` (scene_version 2, `runfile/scenefile.py:19`, `check_version`) |
| Host service `up` | `scene?` defaults to the entry's | `scene` required for a simulator (by content, as the challenge courses send it); the start from the scene's `starts` |
| Host service status | `{state, environment}` | adds `scene` (the id) while up, so Mission Control can say which world runs |
| Mission Control robot card | Environment chooser | "Environment · world" chooser (`real`, `mujoco · apartment`, …); Place chooser for a real robot |
| Mission Control map | Site, Stored map, Scene/Map/Objects/Areas | the map and one line saying what it is |
| Goal pane | Map choice | none |
| `GET /robots/{id}/scene` | the entry's scene | the running bring-up's scene |

The runner's batch courses keep sending their challenge scenes by content (ADR-0040 decision 6):
they never read the entry's scene.

## 4. Steps (each with its tests; mockup first)

- **M0** The mockup of the robot card and the map, for the operator's review (no code).
- **W1** Scene format 2: `starts`; the apartment gets the duck's dock and the LEGO robots'
  corridor start; the Observatory serves `starts`; version 1 still reads (no starts).
- **W2** The host service: `up` takes a scene id or content and the start from it; its status
  names the scene; the entry's `scene` and `spawn` read with a warning.
- **W3** Mission Control: the "environment · world" chooser; bring-up sends the world; the scene
  route reads the bring-up's world.
- **W4** Mission Control: places for real robots on the card; the map toolbar's dropdowns and
  checkboxes go, one line says what is drawn; the Goal pane's Map choice goes.
- **W5** The operator's installation file: `scene` and `spawn` removed (with the operator's go);
  then the warning becomes a refusal. ADR-0040 amended (decision 12), AGENTS.md's core model
  point 3, RFC-0040.

Rollback: W1 to W3 keep the entry's fields readable, so a revert of any step needs no edit of the
installation file until W5.

## 5. Open questions

1. **Areas and objects in a simulated world.** Today they belong to a site, and a simulated robot
   can be put at a site (the tests' "go to the kitchen"). Recommended: a world's rooms are its
   areas (the scene's `rooms` already name them), and objects found in a world are kept per world.
   Alternative: a simulated robot may still be given a place.
2. **Which stored map a real robot's run uses** when its place has several. Recommended: the
   place's default; another is chosen on the robot's page, not on the home map.
3. **The world chooser's list.** Recommended: the Observatory's non-challenge scenes that the
   robot's simulator can build (the duck's needs `floors` or `bounds`; MuJoCo's any).

## Not covered

How a real robot's place is set up (RFC-0040's import of floor plans stays as it is, on the robot's
page); several robots in one world at once (ADR-0040 amendment 3: each its own simulator);
Gazebo or other simulators' worlds.
